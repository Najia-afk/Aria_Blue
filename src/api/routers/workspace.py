"""
Workspace API — what Aria's workspace is, and one search over all of it.

    GET /workspace/config    the workspace catalog (aria_models/workspace.yaml), as the API loaded it
    GET /workspace/search    text or file names in her artifacts and in the source she may read

Read-only. The catalog is the one place categories, protected files, source roots, limits and
periods are written; the artifact and source routes read the same values.

The search adds no reach: in aria_memories/ it reads regular files below a category folder and
never enters or opens a symlink; in the source it walks and opens files through
routers/source.py, so the allowlist, the deny rules (secrets, hidden files, the operator
folder …), the no-symlink open and the redaction of token-shaped values are those of
/source/file. No regular expressions; a time cap, a match cap and an output budget from the
catalog, and the answer says which one cut it.

Endpoints are plain ``def`` so the blocking file I/O runs in the threadpool.
"""
import fnmatch
import json
import logging
import os
import time
from datetime import datetime, timezone
from itertools import zip_longest
from stat import S_ISREG

from fastapi import APIRouter, HTTPException, Query

from aria_models import workspace as workspace_catalog

from . import artifacts, source

router = APIRouter(tags=["Workspace"])
logger = logging.getLogger("aria.api.workspace")

_SEARCH = workspace_catalog.value("search")
SCOPES = ("both", "memories", "source")
WHERE = ("content", "name")
_SPOKEN = {"memories": "your workspace (aria_memories)", "source": "your source code"}


@router.get("/workspace/config")
def workspace_config():
    """The workspace catalog: categories, protected files, source roots, limits and periods."""
    return workspace_catalog.load_workspace()


# ── Files of each scope ──────────────────────────────────────────────────────

def _under(path: str, prefix: str) -> bool:
    return not prefix or path == prefix or path.startswith(prefix + "/")


def _memory_files(prefix: str) -> list[tuple[str, str, os.stat_result]]:
    """(path below aria_memories/, real path, stat) of the regular files in category folders, newest first.

    A symlink is neither entered nor listed, so nothing outside aria_memories/ is named or read.
    Files at the root belong to no category and are left to read_artifact.
    """
    root = os.fspath(artifacts._storage_root())
    found = []
    for folder, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(folder, d))]
        if folder == root:
            continue
        for name in files:
            if name.startswith("."):
                continue
            full = os.path.join(folder, name)
            try:
                info = os.lstat(full)
            except OSError:
                continue
            relative = os.path.relpath(full, root).replace(os.sep, "/")
            if S_ISREG(info.st_mode) and _under(relative, prefix):
                found.append((relative, full, info))
    found.sort(key=lambda item: item[2].st_mtime, reverse=True)
    return found


def _memory_text(full: str) -> str | None:
    """Text of one artifact, or None for a symlink, a file over the size cap or one that is not UTF-8 text."""
    try:
        fd = os.open(full, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not S_ISREG(info.st_mode) or info.st_size > _SEARCH["max_file_bytes"]:
            return None
        with os.fdopen(os.dup(fd), "rb") as handle:
            data = handle.read(_SEARCH["max_file_bytes"] + 1)
    except OSError:
        return None
    finally:
        os.close(fd)
    if len(data) > _SEARCH["max_file_bytes"] or b"\x00" in data:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _candidates(scope: str, prefix: str) -> list[tuple[str, os.stat_result, object]]:
    """(path, stat, reader) of every file of one scope below ``prefix``; the reader returns text or None."""
    if scope == "memories":
        return [(path, info, lambda full=full: _memory_text(full)) for path, full, info in _memory_files(prefix)]
    return [
        (path, info, lambda root=root, parts=parts: source.read_source_text(root, parts))
        for path, root, parts, info in source.iter_source_files() if _under(path, prefix)
    ]


def _home_of(path: str) -> tuple[str, str]:
    """(scope, path inside it) of a path filter, validated by the router that owns the scope."""
    if path == "aria_memories" or path.startswith("aria_memories/"):
        path = path[len("aria_memories"):].strip("/")
        if path:
            artifacts._validate_path_segment(path)
        return "memories", path
    parts = [part for part in path.split("/") if part]
    in_source = parts == ["src"] or any(
        parts[: len(root.split("/"))] == root.split("/") for root in source.SOURCE_ROOTS
    )
    if not in_source:
        artifacts._validate_path_segment(path)
        return "memories", "/".join(parts)
    if parts != ["src"]:
        source._resolve(path)  # refuses a denied name exactly as /source/file does
    return "source", "/".join(source._split_logical(path))


# ── Matching ─────────────────────────────────────────────────────────────────

def _name_matches(path: str, query: str) -> bool:
    """A glob is tried on the file name (on the whole path when it holds a '/'); plain text anywhere in the path."""
    path, query = path.casefold(), query.casefold()
    if any(ch in query for ch in "*?["):
        return fnmatch.fnmatchcase(path if "/" in query else path.rsplit("/", 1)[-1], query)
    return query in path


def _entry(scope: str, path: str, info: os.stat_result) -> dict:
    entry = {"scope": scope, "path": path}
    if scope == "memories":
        # the two arguments read_artifact takes
        entry["category"], _, entry["filename"] = path.partition("/")
    entry["size"] = info.st_size
    entry["modified"] = datetime.fromtimestamp(int(info.st_mtime), tz=timezone.utc).isoformat()
    return entry


def _cut(line: str, around: int | None = None) -> str:
    """One line within the snippet size; a long matching line is cut around the match."""
    line = source._redact(line.rstrip("\r"))[0]
    size = _SEARCH["snippet_chars"]
    if len(line) <= size:
        return line
    start = 0 if around is None else max(min(around - size // 2, len(line) - size), 0)
    return ("… " if start else "") + line[start:start + size] + (" …" if start + size < len(line) else "")


def _context(lines: list[str], index: int, needle: str) -> str:
    """The matching line and the lines around it, each prefixed with its 1-based number and a tab."""
    around = _SEARCH["context_lines"]
    numbered = []
    for number in range(max(index - around, 0), min(index + around, len(lines) - 1) + 1):
        at = lines[number].casefold().find(needle) if number == index else None
        numbered.append(f"{number + 1}\t{_cut(lines[number], at)}")
    return "\n".join(numbered)


def _scan(scope: str, prefix: str, query: str, where: str, limit: int, deadline: float) -> dict:
    """Matches of one scope: the first ``limit`` in detail, every one counted, until ``deadline``."""
    needle = query.casefold()
    found = {"matches": [], "total": 0, "files": 0, "timed_out": False}
    for path, info, read in _candidates(scope, prefix):
        if time.monotonic() > deadline:
            found["timed_out"] = True
            break
        if where == "name":
            if _name_matches(path, query):
                found["total"] += 1
                found["files"] += 1
                if len(found["matches"]) < limit:
                    found["matches"].append(_entry(scope, path, info))
            continue
        text = read()
        if text is None or needle not in text.casefold():
            continue
        found["files"] += 1
        lines = text.split("\n")
        shown = 0
        for index, line in enumerate(lines):
            if needle not in line.casefold():
                continue
            found["total"] += 1
            if shown < _SEARCH["matches_per_file"] and len(found["matches"]) < limit:
                shown += 1
                found["matches"].append(
                    {**_entry(scope, path, info), "line": index + 1, "context": _context(lines, index, needle)}
                )
    return found


def _within_budget(groups: list[list[dict]], limit: int) -> list[dict]:
    """Matches of the scopes in turn, up to ``limit`` and to the output budget of the catalog."""
    merged = [match for row in zip_longest(*groups) for match in row if match is not None][:limit]
    kept, used = [], 0
    for match in merged:
        cost = len(json.dumps(match, ensure_ascii=False))
        if kept and used + cost > _SEARCH["max_chars"]:
            break
        kept.append(match)
        used += cost
    return kept


# ── GET /workspace/search ────────────────────────────────────────────────────

@router.get("/workspace/search")
def workspace_search(
    q: str = Query("", description="Text to find: a literal, not a regular expression. With where=name, a glob such as 'work_cycle_*.json' or part of a path."),
    scope: str = Query("both", description="memories (aria_memories), source (her own code) or both."),
    path: str = Query("", description="Only below this folder or file, e.g. 'logs' or 'aria_skills/focus'."),
    where: str = Query("content", description="content: lines of the files. name: file names and paths."),
    limit: int | None = Query(None, description="Matches to return; the catalog gives the default and the maximum."),
):
    """Find text, or file names, in Aria's artifacts and in the source she may read."""
    query = q.strip()
    if not query or len(query) > _SEARCH["max_query_chars"]:
        raise HTTPException(
            status_code=400,
            detail=f"q is the text to find: 1 to {_SEARCH['max_query_chars']} characters, a literal (no regular expression).",
        )
    if scope not in SCOPES or where not in WHERE:
        raise HTTPException(
            status_code=400,
            detail=f"scope is one of {', '.join(SCOPES)}; where is one of {', '.join(WHERE)}.",
        )
    limit = min(max(limit or _SEARCH["default_limit"], 1), _SEARCH["max_limit"])

    note = None
    prefix = path.strip().strip("/")
    if prefix:
        home, prefix = _home_of(prefix)
        if scope not in ("both", home):
            note = f"'{path}' is in {_SPOKEN[home]}, not in {_SPOKEN[scope]}: the search ran there."
        scope = home
    scopes = ["memories", "source"] if scope == "both" else [scope]

    end = time.monotonic() + _SEARCH["seconds"]
    results: dict[str, dict] = {}
    for position, name in enumerate(scopes):
        # each scope gets an equal share of the time that is left
        now = time.monotonic()
        results[name] = _scan(name, prefix, query, where, limit, now + (end - now) / (len(scopes) - position))
    if len(scopes) == 1 and not prefix and not results[scope]["total"] and not results[scope]["timed_out"]:
        other = "source" if scope == "memories" else "memories"
        elsewhere = _scan(other, "", query, where, limit, end)
        if elsewhere["total"]:
            results[other] = elsewhere
            note = (
                f"Nothing in {_SPOKEN[scope]} matches. It is in {_SPOKEN[other]}: "
                "the matches below are from there."
            )

    matches = _within_budget([found["matches"] for found in results.values()], limit)
    total = sum(found["total"] for found in results.values())
    timed_out = any(found["timed_out"] for found in results.values())
    answer = {
        "query": query, "where": where,
        "matches": matches, "count": len(matches), "total": total,
        "totals": {name: found["total"] for name, found in results.items()},
        "files": sum(found["files"] for found in results.values()),
        "truncated": timed_out or len(matches) < total,
        "timed_out": timed_out,
        "limit": {
            "matches": limit, "matches_per_file": _SEARCH["matches_per_file"],
            "chars": _SEARCH["max_chars"], "seconds": _SEARCH["seconds"],
        },
    }
    if note:
        answer["note"] = note
    logger.info(
        "workspace search: scopes=%s where=%s total=%d returned=%d timed_out=%s",
        ",".join(results), where, total, len(matches), timed_out,
    )
    return answer
