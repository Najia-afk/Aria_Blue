"""The index of her workspace files (S-237): one row per file under aria_memories/.

Path, category, size, time and hash come from the file. The artifact routes bring a row up to
date after they answer, and reconcile() makes the rows equal the files; a row goes when its file
goes. The mark ("keep" or "scratch") and the time of the last read are hers and stay.
"""
import hashlib
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import bindparam, delete, func, select, true, update
from sqlalchemy.dialects.postgresql import insert

from db.models import ArtifactIndex

logger = logging.getLogger("aria.api.artifact_index")

MARKS = (ArtifactIndex.KEEP, ArtifactIndex.SCRATCH)
# What a row holds of its file; the upsert sets these and nothing else.
FROM_THE_FILE = ("category", "size_bytes", "modified_at", "sha256")
_ROWS_PER_STATEMENT = 500


def _root() -> Path:
    from routers import artifacts

    return artifacts._storage_root()


def _when(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, tz=timezone.utc)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def files_below(prefix: str = "") -> list[tuple[str, os.stat_result]]:
    """(path relative to aria_memories/, stat) of each regular file at or below ``prefix``.

    The files the listing route would name (inside the storage root, no .gitkeep), hidden ones
    left out.
    """
    from routers import artifacts

    root = _root()
    target = root / prefix if prefix else root
    if not artifacts._is_inside_root(target, root):
        return []
    if target.is_file():
        found = [(target, target.stat())]
    else:
        found = artifacts._list_matches(target, "*") if target.is_dir() else []
    named = ((path.relative_to(root).as_posix(), info) for path, info in found)
    return [(name, info) for name, info in named if not any(part.startswith(".") for part in name.split("/"))]


def _rows(files: list) -> list[dict]:
    """The index rows of files; a file that went away since it was listed gets none."""
    root, rows = _root(), []
    for name, info in files:
        try:
            rows.append({
                "path": name, "category": name.split("/", 1)[0] if "/" in name else "",
                "size_bytes": info.st_size, "modified_at": _when(info.st_mtime), "sha256": _sha256(root / name),
            })
        except OSError:
            continue
    return rows


def _at_or_below(prefix: str):
    if not prefix:
        return true()
    return (ArtifactIndex.path == prefix) | (func.left(ArtifactIndex.path, len(prefix) + 1) == f"{prefix}/")


def _upsert():
    statement = insert(ArtifactIndex.__table__).values({name: bindparam(name) for name in ("path", *FROM_THE_FILE)})
    values = {name: statement.excluded[name] for name in FROM_THE_FILE}
    return statement.on_conflict_do_update(index_elements=["path"], set_={**values, "indexed_at": func.now()})


async def reconcile(db, prefix: str = "") -> dict:
    """Make the rows at or below ``prefix`` equal the files there; marks and read times stay.

    A file is hashed only when it is new or its size or time changed. The caller commits.
    """
    held = select(ArtifactIndex.path, ArtifactIndex.size_bytes, ArtifactIndex.modified_at)
    known = {path: (size, modified) for path, size, modified in (await db.execute(held.where(_at_or_below(prefix)))).all()}
    files = files_below(prefix)
    added = [file for file in files if file[0] not in known]
    changed = [
        (name, info) for name, info in files
        if name in known and known[name] != (info.st_size, _when(info.st_mtime))
    ]
    gone = sorted(set(known) - {name for name, _ in files})
    rows = _rows(added + changed)
    for start in range(0, len(rows), _ROWS_PER_STATEMENT):
        await db.execute(_upsert(), rows[start:start + _ROWS_PER_STATEMENT])
    for start in range(0, len(gone), _ROWS_PER_STATEMENT):
        await db.execute(delete(ArtifactIndex).where(ArtifactIndex.path.in_(gone[start:start + _ROWS_PER_STATEMENT])))
    return {"files": len(files), "added": len(added), "changed": len(changed), "removed": len(gone)}


async def set_mark(db, path: str, mark: str) -> dict:
    """Mark the file at ``path``, or every file below that folder; LookupError when there is none."""
    if mark not in MARKS:
        raise ValueError(f"a mark is one of {MARKS}")
    files = (await reconcile(db, path))["files"]
    if not files:
        raise LookupError(path)
    await db.execute(update(ArtifactIndex).where(_at_or_below(path)).values(mark=mark, marked_at=func.now()))
    return {"path": path, "mark": mark, "files": files}


async def marks_and_reads(db) -> dict:
    """path -> (mark, time of the last read) of every row that holds one of the two."""
    held = select(ArtifactIndex.path, ArtifactIndex.mark, ArtifactIndex.last_read_at).where(
        ArtifactIndex.mark.isnot(None) | ArtifactIndex.last_read_at.isnot(None))
    return {path: (mark, read) for path, mark, read in (await db.execute(held)).all()}


async def is_marked_keep(path: str) -> bool:
    from db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return (await db.execute(select(ArtifactIndex.mark).where(ArtifactIndex.path == path))).scalar() == ArtifactIndex.KEEP


async def note(path: str, read: bool = False) -> None:
    """Bring the row of one file up to date after a route wrote, read or deleted it.

    Runs after the answer, in a transaction of its own. A failure is logged and changes nothing
    for the caller: the next reconcile sets the row right.
    """
    from db.session import AsyncSessionLocal

    try:
        async with AsyncSessionLocal() as db:
            await reconcile(db, path)
            if read:
                await db.execute(
                    update(ArtifactIndex).where(ArtifactIndex.path == path).values(last_read_at=func.now()))
            await db.commit()
    except Exception as exc:
        logger.warning("Artifact index not updated for one file (%s); a reconcile sets it right", type(exc).__name__)
