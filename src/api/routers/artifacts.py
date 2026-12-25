"""
Artifact File API — read/write/list file-based memory artifacts in aria_memories/.

Exposes the MemoryManager's file artifact system as REST endpoints so that
Aria can save research, diary entries, plans, and other persistent files
via the API layer (respecting the 5-layer architecture constraint).
"""
import asyncio
import base64
import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from stat import S_ISLNK, S_ISREG
from urllib.parse import unquote

from aria_engine import guard_events
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from pydantic import BaseModel

import workspace_history
from aria_models import workspace as workspace_catalog
from aria_models import workspace_files

router = APIRouter(tags=["Artifacts"])
logger = logging.getLogger("aria.api.artifacts")

# Writable directory — aria_memories is the ONLY writable path
ARIA_MEMORIES_PATH = Path(os.environ.get("ARIA_MEMORIES_PATH", "/aria_memories"))
if not ARIA_MEMORIES_PATH.exists():
    # Local dev fallback
    _local = Path(__file__).resolve().parent.parent.parent.parent / "aria_memories"
    if _local.exists():
        ARIA_MEMORIES_PATH = _local

# Allowed categories (whitelist): the workspace catalog names them once, for this router
# and for MemoryManager.ALLOWED_CATEGORIES.
ALLOWED_CATEGORIES = frozenset(workspace_catalog.categories())


# Operator-controlled files, as paths relative to the storage root. The cron
# contracts load memory/HEARTBEAT.md as Aria's operating rules
# (aria_mind/cron_jobs.yaml: "category=memory, filename=HEARTBEAT.md"), and the
# read route falls back to the root-level HEARTBEAT.md when that copy is absent.
# The artifact API serves these read-only: write and delete answer 403 and
# changes go through the operator. Add a file here only when something loads it
# as instructions; the catalog's `artifacts.protected` is the single place the rule lives.
PROTECTED_ARTIFACTS = frozenset(workspace_catalog.value("artifacts", "protected"))

_LIST_DEFAULT = workspace_catalog.value("artifacts", "listing", "route")
_READ = workspace_catalog.value("artifacts", "read")
_RECEIPT = workspace_catalog.value("artifacts", "receipt")


def _storage_root() -> Path:
    """Resolved storage root.

    Reads the module-level ARIA_MEMORIES_PATH on every call, so tests point the
    router at a temporary directory by patching that one name.
    """
    return ARIA_MEMORIES_PATH.resolve()


def _validate_path_segment(segment: str) -> None:
    """Guard against path traversal attacks.

    Refuses absolute paths, NUL bytes and ``.``/``..`` components, both as
    received and after percent-decoding (``%2e%2e``, ``%252e%252e``).
    """
    decoded = segment
    while (once := unquote(decoded)) != decoded:
        decoded = once
    for value in (segment, decoded):
        if (
            ".." in value
            or "\x00" in value
            or value.startswith(("/", "\\"))
            or "." in value.replace("\\", "/").split("/")
        ):
            guard_events.record("memory_path", "invalid_segment",
                                "A path segment that leaves its folder was refused (absolute, NUL, '.' or '..').",
                                source="artifacts")
            raise HTTPException(status_code=400, detail=f"Invalid path segment: {segment}")


def _is_inside_root(path: Path, root: Path | None = None) -> bool:
    """True for workspace paths, excluding session-owned chat attachment storage."""
    try:
        from aria_engine.chat_attachments import DIRECTORY
        storage = (root or _storage_root()).resolve()
        resolved = path.resolve()
        return resolved.is_relative_to(storage) and not resolved.is_relative_to(storage / DIRECTORY)
    except (OSError, RuntimeError, ValueError):
        return False


def _refuse_if_protected(path: Path) -> None:
    """Raise 403 when ``path`` (already known to be inside the root) is operator-controlled."""
    root = _storage_root()
    resolved = path.resolve()
    relative = resolved.relative_to(root).as_posix()
    for protected in PROTECTED_ARTIFACTS:
        guarded = root / protected
        # Compare by name (the host volume is case-insensitive) and by identity
        # (hard links and any other alias of the same file).
        same = relative.casefold() == protected.casefold()
        if not same:
            try:
                same = guarded.exists() and resolved.exists() and os.path.samefile(guarded, resolved)
            except OSError:
                same = False
        if same:
            guard_events.record("memory_path", "operator_controlled",
                                f"A write or a delete of the operator-controlled file '{protected}' was refused.",
                                source="artifacts")
            raise HTTPException(
                status_code=403,
                detail=(
                    f"'{protected}' is operator-controlled: you can read it, but the artifact API "
                    "will not write or delete it. Do not retry. Write the change you want as a "
                    "proposal instead (a new artifact, for example category='plans') for the "
                    "operator to review."
                ),
            )


def _index_later(background: BackgroundTasks | None, path: str, read: bool = False) -> None:
    """After the answer, bring the index row of ``path`` up to date (S-237). Never fails the call."""
    if background is not None:
        import artifact_index

        background.add_task(artifact_index.note, path, read)


def _canonical_artifact_parts(category: str, subfolder: str | None, filename: str) -> list[str]:
    """Path of an artifact below its category, as one canonical list of segments.

    Callers split the same path between ``subfolder`` and ``filename`` in
    different ways, which used to create ``logs/EXP-038/EXP-038/`` and
    ``logs/logs/`` trees. Whatever the split, the same file gets the same path:
    a leading ``aria_memories/`` and a leading ``<category>/`` are dropped from
    both arguments, and directories that end ``subfolder`` and start
    ``filename`` are written once. A repeated directory is kept only when it is
    spelled out inside a single argument.
    """
    def _directories(parts: list[str]) -> list[str]:
        if parts and parts[0] == "aria_memories":
            parts = parts[1:]
        if parts and parts[0] == category:
            parts = parts[1:]
        return parts

    file_parts = [p for p in filename.split("/") if p]
    if not file_parts or filename.endswith("/"):
        raise HTTPException(status_code=400, detail=f"filename must name a file: {filename!r}")
    sub_dirs = _directories([p for p in (subfolder or "").split("/") if p])
    file_dirs = _directories(file_parts[:-1])

    overlap = 0
    for size in range(min(len(sub_dirs), len(file_dirs)), 0, -1):
        if sub_dirs[-size:] == file_dirs[:size]:
            overlap = size
            break
    return sub_dirs + file_dirs[overlap:] + [file_parts[-1]]


# ── Write Artifact ───────────────────────────────────────────────────────────

# How a write treats a file that exists. Without a mode it is overwritten, as it always was.
WRITE_MODES = ("create", "replace", "append")


class ArtifactWriteRequest(BaseModel):
    content: str
    filename: str
    category: str = "memory"
    subfolder: str | None = None
    mode: str | None = None
    ticket_id: str | None = None
    encoding: str | None = None


def _decoded(body: ArtifactWriteRequest) -> tuple[ArtifactWriteRequest, bytes | None]:
    """A body with ``encoding`` as a plain one. The bytes are given only for a file that is not UTF-8 text, such as a picture."""
    if body.encoding is None:
        return body, None
    if body.encoding != "base64":
        raise HTTPException(status_code=400, detail=f"Invalid encoding '{body.encoding}'. Allowed: base64; omit it for text.")
    try:
        data = base64.b64decode(body.content, validate=True)
    except ValueError:
        raise HTTPException(status_code=400, detail="content is not valid base64: nothing was written")
    most = workspace_catalog.value("artifacts", "encoded_max_bytes")
    if len(data) > most:
        raise HTTPException(status_code=413, detail=f"The file has {len(data)} bytes, at most {most} are taken: nothing was written")
    try:
        return body.model_copy(update={"content": data.decode("utf-8")}), None
    except UnicodeDecodeError:
        pass
    if body.mode == "append" or body.filename.lower().endswith(".json"):
        raise HTTPException(status_code=400, detail=f"'{body.filename}' is not UTF-8 text: it cannot be appended or kept as JSON")
    return body, data


async def _in_ticket_folder(body: ArtifactWriteRequest, request: Request) -> ArtifactWriteRequest:
    """The same write inside the folder of its ticket: tickets/<ticket_id>-<short-title>/[<subfolder>/]<filename>."""
    import ticket_folders

    folder = await ticket_folders.folder_of(body.ticket_id, request, _storage_root())
    filename = body.filename
    if body.subfolder:
        filename = f"{body.subfolder.strip('/')}/{filename.lstrip('/')}"
    return body.model_copy(update={"category": workspace_files.TICKETS, "subfolder": folder, "filename": filename})


def _write_receipt(filepath: Path, with_tail: bool = False, binary: bool = False) -> dict:
    """What is on disk after a write, so that the caller does not read the file back to check it.

    ``size`` is in bytes, as the read and list routes report it; ``head`` is the first lines of
    the file and, after an append, ``tail`` its last ones (counts from the workspace catalog).
    """
    data = filepath.read_bytes()
    if binary:
        return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    lines = data.decode("utf-8", errors="replace").splitlines()
    count, chars = _RECEIPT["head_lines"], _RECEIPT["head_chars"]
    receipt = {
        "size": len(data),
        "lines": len(lines),
        "sha256": hashlib.sha256(data).hexdigest(),
        "head": "\n".join(lines[:count])[:chars],
    }
    if with_tail:
        receipt["tail"] = "\n".join(lines[-count:])[-chars:]
    return receipt


@router.post("/artifacts")
async def write_artifact(body: ArtifactWriteRequest, request: Request, background: BackgroundTasks = None):
    """Write a file artifact to aria_memories/<category>/<subfolder>/<filename>.

    The returned ``path`` (relative to aria_memories/) and ``filename``
    (relative to the category) are canonical: however the caller splits the
    path between ``subfolder`` and ``filename``, the file lands in one place.

    The answer is a receipt of the file as it is on disk: ``size`` (bytes), ``lines``,
    ``sha256``, ``head`` and whether an existing file was ``replaced`` or ``appended`` to.
    ``mode`` is optional: ``create`` refuses to overwrite, ``append`` adds to the end,
    ``replace`` (and no mode at all) overwrites. With ``ticket_id`` the file goes into the folder of
    that ticket or goal, tickets/<ticket_id>-<short-title>/, and ``category`` is not needed:
    ``result.md`` there is the one file to read. ``commit`` is there when the change was recorded
    in the history of the file (GET /workspace/history), with the calling agent as author.
    ``encoding: base64`` hands a file over as it is, also a picture; the receipt of a file that is
    not text has no ``lines`` and no ``head``.
    """
    if body.mode is not None and body.mode not in WRITE_MODES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid mode '{body.mode}'. Allowed: {', '.join(WRITE_MODES)}; omit it to write or overwrite.",
        )
    body, binary = _decoded(body)
    if body.ticket_id and body.ticket_id.strip():
        for segment in filter(None, (body.filename, body.subfolder)):
            _validate_path_segment(segment)
        body = await _in_ticket_folder(body, request)
    if body.category not in ALLOWED_CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid category '{body.category}'. Allowed: {sorted(ALLOWED_CATEGORIES)}",
        )
    _validate_path_segment(body.category)
    _validate_path_segment(body.filename)
    if body.subfolder:
        _validate_path_segment(body.subfolder)

    parts = _canonical_artifact_parts(body.category, body.subfolder, body.filename)
    filepath = ARIA_MEMORIES_PATH / body.category / Path(*parts)
    folder = filepath.parent

    try:
        # Ensure base path exists and is writable.
        if not ARIA_MEMORIES_PATH.exists():
            logger.error("ARIA_MEMORIES_PATH does not exist: %s", ARIA_MEMORIES_PATH)
            raise HTTPException(
                status_code=500,
                detail=f"Storage path not configured: {ARIA_MEMORIES_PATH}",
            )

        # Guards run before anything is created: the resolved target (symlinks
        # followed) must stay inside aria_memories/ and must not be protected.
        if not _is_inside_root(filepath):
            guard_events.record("memory_path", "escapes_root",
                                "A path that resolves outside aria_memories/ was refused.", source="artifacts")
            raise HTTPException(status_code=400, detail="Path escapes storage root")
        _refuse_if_protected(filepath)

        existed = filepath.is_file()
        if existed and body.mode == "create":
            raise HTTPException(
                status_code=409,
                detail=(
                    f"'{filepath.relative_to(ARIA_MEMORIES_PATH).as_posix()}' already exists "
                    f"({filepath.stat().st_size} bytes) and mode='create' does not overwrite: nothing was "
                    "written. Pass mode='append' to add to it, mode='replace' to overwrite it, or another filename."
                ),
            )
        appending = existed and body.mode == "append"

        # Validate JSON payloads when filename ends with .json (after an append: the file as it will be)
        if parts[-1].lower().endswith(".json"):
            try:
                json.loads((filepath.read_text(encoding="utf-8") if appending else "") + body.content)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Invalid JSON content for '{body.filename}'"
                        f"{' once appended; nothing was written' if appending else ''}: {getattr(exc, 'msg', exc)}"
                    ),
                )

        # Create every parent directory (category, subfolder and any
        # directories carried in the filename).
        logger.debug("Creating folder: %s", folder)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except (OSError, PermissionError) as e:
            logger.error("Failed to create folder %s: %s", folder, e)
            raise HTTPException(
                status_code=500,
                detail=f"Permission denied creating folder: {folder.relative_to(ARIA_MEMORIES_PATH)}",
            )

        # Verify folder exists before write.
        if not folder.exists():
            logger.error("Folder does not exist after mkdir: %s", folder)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to create storage folder: {folder.relative_to(ARIA_MEMORIES_PATH)}",
            )

        rel_path = filepath.relative_to(ARIA_MEMORIES_PATH).as_posix()
        if existed:
            # What is on disk now goes into the history first, when a change outside this API left it unrecorded.
            await workspace_history.record(_storage_root(), rel_path, (workspace_history.SERVER, True), workspace_history.FOUND)

        logger.debug("Writing to filepath: %s", filepath)
        if binary is not None:
            filepath.write_bytes(binary)
        else:
            with open(filepath, "a" if appending else "w", encoding="utf-8") as f:
                f.write(body.content)

        commit = await workspace_history.record(
            _storage_root(), rel_path, await workspace_history.author_of(request),
            "append" if appending else "replace" if existed else "create",
        )
        result = {
            "success": True,
            "path": rel_path,
            **_write_receipt(filepath, with_tail=appending, binary=binary is not None),
            "replaced": existed and not appending,
            "appended": appending,
            "category": body.category,
            "filename": "/".join(parts),
        }
        if commit:
            result["commit"] = commit
        requested = Path(body.category, body.subfolder or "", body.filename).as_posix()
        if requested != rel_path:
            # Tell the caller the file is not where a plain join would put it.
            result["normalized_from"] = requested
        _index_later(background, rel_path)
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.warning("Artifact write failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Failed to write artifact: {e}")


def _moved(path: str) -> dict | None:
    """What the record of moves says about a path where no file is: {to, at, reason, removed_at}; None without an entry."""
    entry = workspace_files.moved_to(_storage_root(), path.removeprefix("aria_memories/"))
    return entry and {"to": entry["to"], "at": entry["at"], "reason": entry.get("reason") or None,
                      "removed_at": entry.get("purged_at")}


def _resolve_artifact_miss(category: str, filename: str) -> Path:
    """Resolve the two path mistakes LLM callers make most; otherwise raise 404.

    1. Storage-root prefix: "aria_memories/logs/x.json" -> "logs/x.json".
    2. Bare basename of a nested file (the ``name`` field of the listing):
       accepted only when exactly one file in the category has that name.

    Only files that resolve inside the storage root are ever returned.
    """
    _validate_path_segment(filename)
    root = _storage_root()
    folder = ARIA_MEMORIES_PATH / category

    stripped = filename.removeprefix("aria_memories/")
    if stripped != filename:
        for candidate in (ARIA_MEMORIES_PATH / stripped, folder / stripped):
            if candidate.is_file() and _is_inside_root(candidate, root):
                return candidate

    basename = Path(filename).name
    if (
        basename
        and not any(ch in basename for ch in "*?[")
        and folder.is_dir()
        and _is_inside_root(folder, root)
    ):
        matches = [
            p for p in folder.rglob(basename)
            if p.is_file() and _is_inside_root(p, root)
        ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            options = ", ".join(sorted(p.relative_to(folder).as_posix() for p in matches)[:5])
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Artifact not found: {category}/{filename}. "
                    f"Several files share that name; use one of: {options}"
                ),
            )
    raise HTTPException(status_code=404, detail=f"Artifact not found: {category}/{filename}")


def _list_matches(folder: Path, pattern: str) -> list[tuple[Path, os.stat_result]]:
    """Regular files below ``folder`` that match ``pattern`` and live inside the storage root.

    A symlink (file or directory) whose target leaves the root is skipped, so a
    listing can never name, size or date anything outside aria_memories/.
    """
    root = _storage_root()
    dir_inside: dict[Path, bool] = {}
    matched: list[tuple[Path, os.stat_result]] = []
    for f in folder.rglob(pattern):
        if f.name == ".gitkeep":
            continue
        inside = dir_inside.get(f.parent)
        if inside is None:
            inside = dir_inside[f.parent] = _is_inside_root(f.parent, root)
        if not inside:
            continue
        try:
            info = f.lstat()
            if S_ISLNK(info.st_mode):
                if not _is_inside_root(f, root):
                    continue
                info = f.stat()
        except OSError:
            continue
        if S_ISREG(info.st_mode):
            matched.append((f, info))
    return matched


def _line_range(content: str, start_line: int | None, max_lines: int | None, tail: int | None) -> dict:
    """Lines of an artifact, answered like /source/file: total_lines, truncated, next_start_line.

    ``tail`` counts from the end. The lines are returned as they are in the file (no number
    prefix); the line and character caps are those of the workspace catalog.
    """
    lines = content.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    total = len(lines)
    count = min(tail or max_lines or _READ["default_lines"], _READ["max_lines"])
    start = max(total - count, 0) + 1 if tail else (start_line or 1)
    out: list[str] = []
    used = 0
    for line in lines[start - 1:start - 1 + count]:
        if out and used + len(line) + 1 > _READ["max_chars"]:
            break
        out.append(line)
        used += len(line) + 1
    end = start + len(out) - 1 if out else 0
    truncated = bool(out) and end < total
    return {
        "content": "\n".join(out), "total_lines": total, "start_line": start if out else 0,
        "end_line": end, "returned_lines": len(out), "truncated": truncated,
        "next_start_line": end + 1 if truncated else None,
    }


# ── Read Artifact ────────────────────────────────────────────────────────────

@router.get("/artifacts/{category}/{filename:path}")
async def read_artifact(
    category: str,
    filename: str,
    offset: int | None = Query(None, ge=0, description="First character to return, from 0."),
    limit: int | None = Query(None, ge=1, description="Number of characters to return."),
    start_line: int | None = Query(None, ge=1, description="First line to return, from 1."),
    max_lines: int | None = Query(None, ge=1, description="Number of lines to return."),
    tail: int | None = Query(None, ge=1, description="Return the last N lines instead."),
    background: BackgroundTasks = None,
):
    """Read a file artifact from aria_memories/<category>/<filename>.

    Falls back to aria_memories/<filename> (root level) so that root files
    like HEARTBEAT.md are reachable via any category prefix, then to
    the record of moves (a file that was archived is read where it is now, and ``moved``
    says where and when it went), then to _resolve_artifact_miss. When the file was found anywhere other than the
    requested path, the response carries ``resolved_from`` (the requested path).

    With ``offset`` or ``limit`` (characters) ``content`` is that part of the
    file and the response adds ``total_chars``, ``offset``, ``returned_chars``
    and ``next_offset`` (None at the end of the file).

    With ``start_line``, ``max_lines`` or ``tail`` (lines) ``content`` is those lines and the
    response adds what /source/file answers: ``total_lines``, ``start_line``, ``end_line``,
    ``returned_lines``, ``truncated`` and ``next_start_line``.
    """
    _validate_path_segment(category)
    _validate_path_segment(filename)
    by_lines = start_line is not None or max_lines is not None or tail is not None
    if by_lines and (offset is not None or limit is not None):
        raise HTTPException(
            status_code=400,
            detail="Pass a range in characters (offset, limit) or in lines (start_line, max_lines, tail), not both.",
        )

    requested = f"{category}/{filename}"
    resolved_from = moved = None
    filepath = ARIA_MEMORIES_PATH / category / filename
    if not filepath.exists():
        resolved_from = requested
        # Root-level fallback — e.g. /aria_memories/HEARTBEAT.md
        root_filepath = ARIA_MEMORIES_PATH / filename
        if root_filepath.exists() and root_filepath.is_file():
            filepath = root_filepath
        elif (moved := _moved(requested)) and moved["removed_at"]:
            raise HTTPException(status_code=404, detail=(
                f"Artifact not found: {requested}. It was archived as {moved['to']} on {moved['at'][:10]} and removed on "
                f"{moved['removed_at'][:10]}, after its period. artifact_history may still show what it held."))
        elif moved and (ARIA_MEMORIES_PATH / moved["to"]).is_file():
            filepath = ARIA_MEMORIES_PATH / moved["to"]
        else:
            moved = None
            filepath = _resolve_artifact_miss(category, filename)
    # Symlinks are followed by the read below, so the resolved target decides.
    if not _is_inside_root(filepath):
        raise HTTPException(status_code=404, detail=f"Artifact not found: {requested}")
    if not filepath.is_file():
        raise HTTPException(status_code=400, detail="Not a file")

    try:
        content = filepath.read_text(encoding="utf-8")
        stat = filepath.stat()
        result = {
            "success": True,
            "content": content,
            "filename": filepath.name,
            "category": category,
            "path": str(filepath.relative_to(ARIA_MEMORIES_PATH)),
            "size": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
        }
        if resolved_from:
            result["resolved_from"] = resolved_from
        if moved:
            result["moved"] = {name: moved[name] for name in ("to", "at", "reason")}
        if offset is not None or limit is not None:
            # A range read (S-281). Without offset and limit the answer above is unchanged.
            start = min(offset or 0, len(content))
            end = len(content) if limit is None else min(start + limit, len(content))
            result.update(
                content=content[start:end], total_chars=len(content), offset=start,
                returned_chars=end - start, next_offset=end if end < len(content) else None,
            )
        if by_lines:
            result.update(_line_range(content, start_line, max_lines, tail))
        _index_later(background, Path(result["path"]).as_posix(), read=True)
        return result
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="File is not valid UTF-8 text")
    except Exception as e:
        logger.warning("Artifact read failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Failed to read artifact: {e}")


# ── List Artifacts ───────────────────────────────────────────────────────────

@router.get("/artifacts")
async def list_artifacts(
    category: str | None = None,
    pattern: str = "*",
    limit: int = _LIST_DEFAULT["limit"],
    sort: str = _LIST_DEFAULT["sort"],
):
    """
    List artifacts. If category provided, list files in that category.
    Otherwise, list all categories with file counts.

    ``sort=newest`` orders by modification time (newest first) before the
    limit is applied; the default ``name`` keeps the historical path order.
    Each file carries ``filename`` — its path relative to the category, the
    exact value GET /artifacts/{category}/{filename} expects.
    """
    if category:
        _validate_path_segment(category)
        pattern = pattern or "*"
        _validate_path_segment(pattern)
        folder = ARIA_MEMORIES_PATH / category
        if not folder.exists():
            return {"category": category, "files": [], "count": 0, "total": 0}
        if not _is_inside_root(folder):
            raise HTTPException(status_code=400, detail=f"Invalid path segment: {category}")

        try:
            matched = _list_matches(folder, pattern)
        except (ValueError, NotImplementedError) as exc:
            raise HTTPException(status_code=400, detail=f"Invalid pattern '{pattern}': {exc}")
        if sort == "newest":
            matched.sort(key=lambda m: (m[1].st_mtime, m[0]), reverse=True)
        else:
            matched.sort(key=lambda m: m[0])

        files = []
        for f, info in matched[:max(limit, 1)]:
            files.append({
                "name": f.name,
                "filename": f.relative_to(folder).as_posix(),
                "path": str(f.relative_to(ARIA_MEMORIES_PATH)),
                "size": info.st_size,
                "modified": datetime.fromtimestamp(
                    info.st_mtime, tz=timezone.utc
                ).isoformat(),
            })

        return {"category": category, "files": files, "count": len(files), "total": len(matched)}

    # List all categories with counts
    categories = []
    for d in sorted(ARIA_MEMORIES_PATH.iterdir()):
        if d.is_dir() and d.name in ALLOWED_CATEGORIES:
            file_count = len(_list_matches(d, "*")) if _is_inside_root(d) else 0
            categories.append({
                "name": d.name,
                "file_count": file_count,
            })
    return {"categories": categories, "count": len(categories)}


# ── Archive Artifact ─────────────────────────────────────────────────────────

class ArtifactArchiveRequest(BaseModel):
    category: str
    filename: str
    reason: str | None = None
    undo: bool = False


@router.post("/artifacts/archive")
async def archive_artifact(body: ArtifactArchiveRequest, request: Request, background: BackgroundTasks = None):
    """Move one working file to archive/<YYYY-MM>/, or with ``undo`` back to where it was. Nothing is deleted here.

    The old path keeps working for a read: the answer says where the file went. The clean-up removes an
    archived working file after ``retention.files.archived_working_days`` unless a ticket names it. The path
    is taken exactly as given. Refused: operator-controlled files, what the catalog keeps (``artifacts.kept``)
    and a file marked "keep".
    """
    _validate_path_segment(body.category)
    _validate_path_segment(body.filename)
    path = "/".join(part for part in f"{body.category}/{body.filename}".split("/") if part)
    root = _storage_root()
    if "/" not in path or not _is_inside_root(ARIA_MEMORIES_PATH / path):
        raise HTTPException(status_code=400, detail="category and filename must name a file inside aria_memories/")
    _refuse_if_protected(ARIA_MEMORIES_PATH / path)
    author = await workspace_history.author_of(request)
    now = datetime.now(timezone.utc)
    if body.undo:
        try:
            entry = await asyncio.to_thread(workspace_files.from_archive, root, path, author[0], now)
        except FileExistsError:
            raise HTTPException(status_code=409, detail=f"'{path}' exists again: nothing was moved. Archive or rename that file first.")
        except (LookupError, FileNotFoundError):
            raise HTTPException(status_code=404, detail=f"No archived file came from '{path}'. Pass the path the file had before it was archived.")
        left, there = entry["to"], path
    else:
        if path.startswith(f"{workspace_files.ARCHIVE}/"):
            raise HTTPException(status_code=400, detail=f"'{path}' is in the archive already.")
        if workspace_files.is_kept(path) or await _marked_keep(path):
            raise HTTPException(status_code=409, detail=(
                f"'{path}' stays where it is: it is marked keep, or it is a result, a letter, a diary, an identity file, a "
                "file of the operator, or one that code reads by its path. Nothing was moved; leave it."))
        if not workspace_files.is_plain_file(root, path):
            gone = _moved(path)
            where = f" It was moved to {gone['to']} on {gone['at'][:10]}." if gone else ""
            raise HTTPException(status_code=404, detail=f"Artifact not found: {path}.{where}")
        await workspace_history.record(root, path, (workspace_history.SERVER, True), workspace_history.FOUND)
        entry = await asyncio.to_thread(workspace_files.to_archive, root, path, author[0], (body.reason or "")[:300], now)
        left, there = path, entry["to"]
    for changed in (left, there):
        await workspace_history.record(root, changed, author, "restore" if body.undo else "archive")
        _index_later(background, changed)
    days = workspace_catalog.value("retention", "files", "archived_working_days")
    note = "The file is back at its path." if body.undo else (
        f"Nothing was deleted. The old path still reads the file for {days} days; then the clean-up removes it, unless a "
        "ticket names it. undo=true with the same category and filename moves it back.")
    return {"success": True, "from": left, "path": there, "restored": body.undo, "note": note}


async def _marked_keep(path: str) -> bool:
    """Whether the index holds the mark "keep" for the file. Without an answer of the index it is not marked."""
    import artifact_index

    try:
        return await artifact_index.is_marked_keep(path)
    except Exception as exc:
        logger.warning("The mark of a file was not read (%s); it is taken as not marked", type(exc).__name__)
        return False


# ── Delete Artifact ──────────────────────────────────────────────────────────

@router.delete("/artifacts/{category}/{filename:path}")
async def delete_artifact(category: str, filename: str, request: Request, background: BackgroundTasks = None):
    """Delete a file artifact from aria_memories.

    The path is taken exactly as given (no rescue of near misses): a delete
    must never land on a file the caller did not name.
    """
    _validate_path_segment(category)
    _validate_path_segment(filename)
    if not filename.strip("/"):
        raise HTTPException(status_code=400, detail="filename must name a file")

    filepath = ARIA_MEMORIES_PATH / category / filename
    if not _is_inside_root(filepath):
        guard_events.record("memory_path", "escapes_root",
                            "A path that resolves outside aria_memories/ was refused.", source="artifacts")
        raise HTTPException(status_code=400, detail="Path escapes storage root")
    _refuse_if_protected(filepath)
    if not filepath.exists():
        raise HTTPException(status_code=404, detail=f"Artifact not found: {category}/{filename}")
    if not filepath.is_file():
        raise HTTPException(status_code=400, detail="Not a file")

    try:
        rel_path = filepath.relative_to(ARIA_MEMORIES_PATH).as_posix()
        await workspace_history.record(_storage_root(), rel_path, (workspace_history.SERVER, True), workspace_history.FOUND)
        filepath.unlink()
        _index_later(background, filepath.relative_to(ARIA_MEMORIES_PATH).as_posix())
        commit = await workspace_history.record(
            _storage_root(), rel_path, await workspace_history.author_of(request), "delete")
        return {"success": True, "deleted": f"{category}/{filename}", **({"commit": commit} if commit else {})}
    except Exception as e:
        logger.warning("Artifact delete failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Failed to delete: {e}")
