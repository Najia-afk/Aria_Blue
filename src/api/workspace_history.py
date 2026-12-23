"""History of Aria's own files (S-228): the API commits what the artifact routes write and delete.

One plain git repository over the workspace (aria_memories). The API makes every commit, with
the calling agent as author; nothing is pushed, there is no remote. git runs as a separate
program (a subprocess): no git library is linked.

The git directory lives outside the tree an agent may write (ARIA_WORKSPACE_GIT_DIR, default: a
sibling of the workspace named ``<workspace>.git``), so no agent can write hooks or configuration
that git would run; hooks are switched off on every call as well. A path with a ``.git`` part is
not committed.

What is committed: a file of a category whose lifetime in the workspace catalog is ``forever``,
up to ``artifacts.history.max_file_bytes``. History never refuses or delays a write: where git
or the directory is missing, or a commit fails, the write is done and only its history is absent.

Clean-up: no job removes a commit; the directory grows with the changes of her files. The
operator packs it with ``git --git-dir=<dir> gc`` and removes the whole history, never a file
of the workspace, by deleting the directory (it is made again at the next write).
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

from aria_models import workspace as workspace_catalog

logger = logging.getLogger("aria.api.workspace_history")

_HISTORY = workspace_catalog.value("artifacts", "history")
_NAME_RE = re.compile(r"[A-Za-z0-9_.-]{1,100}")
_COMMIT_RE = re.compile(r"[0-9a-f]{4,40}")
_lock = threading.Lock()

# Author of a commit the API makes for itself: the file as it was found before a write or a delete.
SERVER = "aria-api"
FOUND = "found"


def git_dir(root: Path) -> Path:
    """Where the history of the workspace at ``root`` is kept."""
    named = os.environ.get("ARIA_WORKSPACE_GIT_DIR", "").strip()
    return Path(named) if named else root.parent / f"{root.name}.git"


def unavailable(root: Path) -> str:
    """Why no history is kept for the workspace at ``root``; "" when it is."""
    if not shutil.which("git"):
        return "git is not installed where the API runs"
    directory = git_dir(root)
    try:
        if directory.resolve().is_relative_to(root.resolve()):
            return "the history directory is inside the workspace"
        directory.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return f"the history directory cannot be made ({exc.strerror or exc})"
    if not os.access(directory if directory.exists() else directory.parent, os.W_OK):
        return "the history directory is not writable by the API"
    return ""


def kept_for(path: str) -> bool:
    """True when changes of the workspace-relative ``path`` are committed."""
    parts = path.split("/")
    category = workspace_catalog.value("artifacts", "categories").get(parts[0]) or {}
    return category.get("lifetime") == "forever" and not any(p.casefold() == ".git" for p in parts)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    """Run git on the workspace with nothing but this repository's own settings."""
    directory = git_dir(root)
    env = {
        "PATH": os.environ.get("PATH", ""), "LC_ALL": "C", "HOME": str(directory),
        "GIT_DIR": str(directory), "GIT_WORK_TREE": str(root),
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
        "GIT_COMMITTER_NAME": SERVER, "GIT_COMMITTER_EMAIL": f"{SERVER}@localhost",
    }
    switches = ("core.hooksPath=" + os.devnull, "core.fsmonitor=false", "commit.gpgsign=false",
                "core.quotepath=false", "gc.auto=0")
    command = ["git", *(part for switch in switches for part in ("-c", switch)), *args]
    return subprocess.run(command, cwd=root, env=env, capture_output=True, text=True,
                          errors="replace", timeout=_HISTORY["seconds"])


def _ready(root: Path) -> bool:
    if unavailable(root):
        return False
    if (git_dir(root) / "HEAD").exists():
        return True
    return _git(root, "init", "-q").returncode == 0


def _commit(root: Path, path: str, agent: str, verified: bool, action: str) -> str | None:
    """Commit the state of ``path`` on disk; the short commit id, or None when nothing changed."""
    target = root / path
    if not kept_for(path) or (target.is_file() and target.stat().st_size > _HISTORY["max_file_bytes"]):
        return None
    with _lock:
        if not _ready(root) or _git(root, "add", "-A", "-f", "--", path).returncode != 0:
            return None
        name = agent if _NAME_RE.fullmatch(agent or "") else "unknown"
        done = _git(
            root, "commit", "-q", "--no-verify", f"--author={name} <{name}@aria.invalid>",
            "-m", f"{action} {path}", "-m", f"Agent: {name}\nVerified: {'yes' if verified else 'no'}",
            "--", path,
        )
        if done.returncode != 0:
            return None
        return _git(root, "rev-parse", "--short", "HEAD").stdout.strip() or None


async def record(root: Path, path: str, author: tuple[str, bool], action: str) -> str | None:
    """Commit ``path`` as the work of ``author`` (name, proven). Never raises: history adds no refusal."""
    try:
        return await asyncio.to_thread(_commit, root, path, author[0], author[1], action)
    except Exception as exc:  # a write is never undone or refused for its history
        logger.warning("History of %s not written (%s): %s", path, action, exc)
        return None


async def author_of(request) -> tuple[str, bool]:
    """Who makes this request, and whether that is proven: the agent of a signed turn, else the name sent, else the operator."""
    from aria_skills.turn_identity import AGENT_HEADER
    from deps import verified_caller

    try:
        caller = await verified_caller(request)
    except Exception as exc:
        logger.warning("Caller of an artifact write not established: %s", exc)
        caller = None
    if caller is not None and caller.agent:
        return caller.agent, True
    named = (request.headers.get(AGENT_HEADER) or "").strip()
    if named:
        return named, False
    return ("operator", True) if caller is not None and caller.operator else ("unknown", False)


_ENTRY = "%x1e%h%x1f%aI%x1f%an%x1f%s%x1f%(trailers:key=Verified,valueonly,separator=%x20)"


def entries(root: Path, path: str, limit: int) -> list[dict]:
    """The newest ``limit`` changes of ``path``: commit, when, agent, what was done, lines added and removed."""
    if not _ready(root):
        return []
    out = _git(root, "log", f"-n{int(limit)}", f"--format={_ENTRY}", "--numstat", "--", path)
    found: list[dict] = []
    for block in out.stdout.split("\x1e")[1:] if out.returncode == 0 else []:
        head, _, stat = block.strip().partition("\n")
        commit, when, agent, subject, proven = (head.split("\x1f") + [""] * 5)[:5]
        counts = stat.strip().split("\t")
        found.append({
            "commit": commit, "when": when, "agent": agent, "agent_proven": proven.strip() == "yes",
            "action": subject.split(" ", 1)[0],
            "lines_added": int(counts[0]) if counts[0].isdigit() else None,
            "lines_removed": int(counts[1]) if len(counts) > 1 and counts[1].isdigit() else None,
        })
    return found


def last_authors(root: Path, paths: list[str]) -> dict[str, str]:
    """path -> who wrote it last, for the paths the history knows. One call of git; never raises."""
    found: dict[str, str] = {}
    try:
        if not paths or not _ready(root):
            return found
        out = _git(root, "log", "-n500", "--format=%x1e%an", "--name-only", "--", *paths)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("Authors not read from the history: %s", type(exc).__name__)
        return found
    for block in out.stdout.split("\x1e")[1:] if out.returncode == 0 else []:
        author, *names = block.strip().split("\n")
        for name in filter(None, names):
            if author != SERVER:
                found.setdefault(name, author)
    return found


def change(root: Path, path: str, commit: str) -> str | None:
    """What ``commit`` changed in ``path``, as a unified diff; None when there is no such change."""
    if not _COMMIT_RE.fullmatch(commit or "") or not _ready(root):
        return None
    out = _git(root, "show", "--format=", "--unified=3", commit, "--", path)
    return out.stdout if out.returncode == 0 and out.stdout.strip() else None
