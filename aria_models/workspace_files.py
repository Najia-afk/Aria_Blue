"""What happens to a file of aria_memories/ after it was written: the rules, without a database.

Which files are never touched, which are machine files and for how long, the folder of a ticket, the
record of what moved to archive/, and which files a text names. The lists are those of workspace.yaml.
The artifact routes, the clean-up of the API and scripts/tidy_workspace.py share this module.

Paths are relative to the storage root, with "/". Links are never followed.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from stat import S_ISREG
from typing import Any

from aria_models import workspace

ARCHIVE, TICKETS = "archive", "tickets"
MOVES = "archive/moves.jsonl"
# Kinds of an entry of the record. working: removed after its period; moved: only another place, for ever.
WORKING, MOVED, UNDONE, PURGED = "working", "moved", "undone", "purged"
_TITLE_CHARS = 40
_WORD = re.compile(r"[\w][\w./:\-]*")


# ── Patterns ─────────────────────────────────────────────────────────────────

@lru_cache(maxsize=512)
def _compiled(glob: str) -> re.Pattern:
    """A glob as a regular expression: * and ? stay inside one folder, ** crosses folders, {a,b} is one of the
    words (a word may hold *). Case is ignored."""
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif glob[i] == "?":
            out, i = out + "[^/]", i + 1
        elif glob[i] == "[" and "]" in glob[i + 1:]:
            end = glob.index("]", i + 1)
            out, i = out + glob[i:end + 1], end + 1
        elif glob[i] == "{" and "," in (words := glob[i + 1:].partition("}")[0]) and "}" in glob[i:]:
            out, i = out + f"(?:{'|'.join(_compiled(word).pattern for word in words.split(','))})", i + len(words) + 2
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out, re.IGNORECASE)


def matches(path: str, globs: Iterable[str]) -> bool:
    return any(_compiled(glob).fullmatch(path) for glob in globs)


@lru_cache(maxsize=1)
def _kept_globs() -> tuple[str, ...]:
    from aria_mind.operator_profile import load_operator_profile

    name = re.sub(r"\W+", "", load_operator_profile().operator_name.lower())
    globs = (*workspace.value("artifacts", "kept"), *workspace.value("artifacts", "protected"))
    return tuple(glob.replace("{operator}", name) for glob in globs if name or "{operator}" not in glob)


def is_kept(path: str) -> bool:
    """True for a file that no clean-up removes and nothing moves to archive/ (``artifacts.kept``)."""
    return matches(path, _kept_globs())


def machine_kind(path: str) -> tuple[str, int] | None:
    """(kind, days it lives) of a machine file, or None."""
    for name, kind in workspace.value("retention", "files", "kinds").items():
        if matches(path, kind["patterns"]):
            return name, kind["days"]
    return None


# ── The files ────────────────────────────────────────────────────────────────

def walk(root: Path) -> Iterator[tuple[str, os.stat_result]]:
    """(path, lstat) of every regular file, hidden ones left out; a link is not followed and not named."""
    for here, folders, names in os.walk(root, followlinks=False):
        folders[:] = sorted(name for name in folders if not name.startswith("."))
        for name in sorted(names):
            if name.startswith("."):
                continue
            file = Path(here) / name
            try:
                info = file.lstat()
            except OSError:
                continue
            if S_ISREG(info.st_mode):
                yield file.relative_to(root).as_posix(), info


def is_plain_file(root: Path, path: str) -> bool:
    """True when ``path`` is a regular file and no folder on the way to it is a link or leaves the root."""
    parts = path.split("/")
    if not path or path.startswith("/") or any(part in ("", ".", "..") for part in parts):
        return False
    here = root
    for part in parts[:-1]:
        here = here / part
        if here.is_symlink() or not here.is_dir():
            return False
    try:
        return S_ISREG((here / parts[-1]).lstat().st_mode)
    except OSError:
        return False


def _drop_empty_folders(root: Path, folder: Path) -> None:
    """Remove ``folder`` and the empty folders above it; a category folder stays."""
    while folder != root and folder.parent != root:
        try:
            folder.rmdir()
        except OSError:
            return
        folder = folder.parent


# ── What a text names ────────────────────────────────────────────────────────

def names_in(texts: Iterable[str]) -> set[str]:
    """Every word of the texts that could be a path, without what stands before aria_memories/."""
    found: set[str] = set()
    for text in texts:
        for word in _WORD.findall(text or ""):
            word = word.rstrip("./:-").rpartition("aria_memories/")[2]
            found.add(word)
    return found


def is_named(path: str, names: set[str]) -> bool:
    """True when a text names the file, by its path or the end of it, or a folder below a category it is in."""
    parts = path.split("/")
    if any("/".join(parts[start:]) in names for start in range(len(parts))):
        return True
    return any("/".join(parts[:end]) in names for end in range(2, len(parts)))


# ── The folder of a ticket ───────────────────────────────────────────────────

def ticket_prefix(ticket_id: str) -> str:
    """A ticket's id as the start of a folder name. An id that has to be changed for that gets a short hash of
    itself, so that two tickets never share a folder."""
    clean = re.sub(r"[^A-Za-z0-9_-]+", "-", ticket_id).strip("-")[:60]
    if clean == ticket_id:
        return clean
    return f"{clean or 'ticket'}-{hashlib.sha256(ticket_id.encode()).hexdigest()[:8]}"


def ticket_folder_name(ticket_id: str, title: str | None) -> str:
    """``<ticket_id>-<short-title>``: letters, digits, "-" and "_" only, whatever the two hold."""
    plain = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode().lower()
    short = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")
    if len(short) > _TITLE_CHARS:
        short = short[:_TITLE_CHARS + 1].rpartition("-")[0] or short[:_TITLE_CHARS]
    prefix = ticket_prefix(ticket_id)
    return f"{prefix}-{short}" if short else prefix


def ticket_folder(ticket_id: str, title: str | None, there: Iterable[str], others: Iterable[str] = ()) -> str:
    """The folder of a ticket below tickets/: the one it has in ``there``, also under an earlier title, else its new name.

    ``others``: ids that begin like this one; a folder that belongs to a longer id is not taken.
    """
    prefix = ticket_prefix(ticket_id)
    longer = [name for name in map(ticket_prefix, others) if name.startswith(f"{prefix}-")]
    for name in sorted(there):
        mine = name == prefix or name.startswith(f"{prefix}-")
        if mine and not any(name == other or name.startswith(f"{other}-") for other in longer):
            return name
    return ticket_folder_name(ticket_id, title)


def ticket_folders(root: Path) -> list[str]:
    folder = root / TICKETS
    if folder.is_symlink() or not folder.is_dir():
        return []
    return sorted(entry.name for entry in folder.iterdir() if entry.is_dir() and not entry.is_symlink())


# ── The record of what moved ─────────────────────────────────────────────────

def moves(root: Path) -> dict[str, dict[str, Any]]:
    """old path -> its latest entry in the record; a move that was undone is not in it."""
    found: dict[str, dict[str, Any]] = {}
    try:
        lines = (root / MOVES).read_text(encoding="utf-8").splitlines()
    except OSError:
        return found
    for line in lines:
        try:
            entry = json.loads(line)
            old, kind = entry["from"], entry["kind"]
        except (ValueError, KeyError, TypeError):
            continue
        if kind == UNDONE:
            found.pop(old, None)
        elif kind == PURGED and old in found:
            found[old] = {**found[old], "purged_at": entry.get("at")}
        elif kind in (WORKING, MOVED):
            found[old] = entry
    return found


def moved_to(root: Path, path: str) -> dict[str, Any] | None:
    """Where a file that is no longer at ``path`` went: the last entry of its chain, or None."""
    known, seen, entry = moves(root), set(), None
    while path in known and path not in seen:
        seen.add(path)
        entry = known[path]
        path = entry["to"]
    return entry


def record_moves(root: Path, entries: list[dict[str, Any]]) -> None:
    if not entries:
        return
    target = root / MOVES
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink() or target.parent.is_symlink():
        raise OSError("the record of moves is a link")
    with target.open("a", encoding="utf-8") as handle:
        handle.writelines(json.dumps(entry, ensure_ascii=False) + "\n" for entry in entries)
        handle.flush()
        os.fsync(handle.fileno())


def move(root: Path, old: str, new: str) -> None:
    """Rename one file inside the root. Nothing is overwritten, no link is followed."""
    if not is_plain_file(root, old):
        raise FileNotFoundError(old)
    target = root / new
    if target.exists() or target.is_symlink():
        raise FileExistsError(new)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.parent.resolve().is_relative_to(root.resolve()):
        raise OSError(f"{new} leaves the storage root")
    os.rename(root / old, target)
    _drop_empty_folders(root, (root / old).parent)


def archive_place(root: Path, path: str, now: datetime) -> str:
    """Where ``path`` goes in archive/<UTC month>/: its own path below it, with a number when that is taken."""
    base = Path(ARCHIVE, f"{now:%Y-%m}", path)
    place, number = base, 1
    while (root / place).exists() or (root / place).is_symlink():
        number += 1
        place = base.with_name(f"{base.stem}-{number}{base.suffix}")
    return place.as_posix()


def to_archive(root: Path, path: str, by: str, reason: str | None, now: datetime) -> dict[str, Any]:
    """Move one working file to the archive and write down where it went."""
    entry = {"from": path, "to": archive_place(root, path, now), "at": now.isoformat(), "by": by,
             "reason": reason or "", "kind": WORKING}
    move(root, path, entry["to"])
    record_moves(root, [entry])
    return entry


def from_archive(root: Path, path: str, by: str, now: datetime) -> dict[str, Any]:
    """Undo ``to_archive``: the file is back at ``path``. LookupError when the record holds no such move."""
    entry = moves(root).get(path)
    if entry is None or not entry["to"].startswith(f"{ARCHIVE}/") or entry.get("purged_at"):
        raise LookupError(path)
    move(root, entry["to"], path)
    back = {"from": path, "to": entry["to"], "at": now.isoformat(), "by": by, "kind": UNDONE}
    record_moves(root, [back])
    return back


# ── The clean-up ─────────────────────────────────────────────────────────────

def past_their_time(root: Path, now: datetime) -> list[dict[str, Any]]:
    """The machine files and the archived working files whose period is over, before anyone asks who names them."""
    found = []
    for path, info in walk(root):
        kind = None if path.startswith(f"{ARCHIVE}/") else machine_kind(path)
        written = datetime.fromtimestamp(info.st_mtime, tz=timezone.utc)
        if kind and not is_kept(path) and written < now - timedelta(days=kind[1]):
            found.append({"path": path, "kind": kind[0], "bytes": info.st_size, "since": written.isoformat()})
    oldest = now - timedelta(days=workspace.value("retention", "files", "archived_working_days"))
    for old, entry in moves(root).items():
        try:
            due = datetime.fromisoformat(entry["at"]) < oldest
        except (KeyError, ValueError, TypeError):
            continue
        # Only a file below archive/, whatever the record says.
        if (due and entry["kind"] == WORKING and not entry.get("purged_at") and not is_kept(old)
                and str(entry["to"]).startswith(f"{ARCHIVE}/") and not is_kept(entry["to"])
                and is_plain_file(root, entry["to"])):
            size = (root / entry["to"]).lstat().st_size
            found.append({"path": entry["to"], "kind": "archived_working", "bytes": size, "since": entry["at"], "from": old})
    return found


def unnamed(files: list[dict[str, Any]], names: set[str], keep: set[str]) -> list[dict[str, Any]]:
    """The files no ticket and no open experiment names and nobody marked "keep"."""
    return [file for file in files if not any(
        path in keep or is_named(path, names) for path in (file["path"], file.get("from")) if path)]


def remove(root: Path, files: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """Delete the files of a plan that are still plain files inside the root; the ones that went."""
    gone, purged = [], []
    for file in files:
        if not is_plain_file(root, file["path"]):
            continue
        (root / file["path"]).unlink()
        _drop_empty_folders(root, (root / file["path"]).parent)
        gone.append(file)
        if file.get("from"):
            purged.append({"from": file["from"], "to": file["path"], "at": now.isoformat(), "kind": PURGED})
    record_moves(root, purged)
    return gone
