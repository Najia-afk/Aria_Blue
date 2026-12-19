"""
Source Read Access API — read-only view of Aria's own source code (E12-S124).

Exactly two endpoints, both GET, nothing that writes, deletes or executes:

    GET /source/tree?path=<dir>                           one directory, non-recursive
    GET /source/file?path=<file>&start_line=&max_lines=   numbered text lines

Paths are *logical* ("aria_skills/focus/__init__.py") and are mapped onto a
fixed allowlist of roots. Security model (each rule is covered by
tests/unit/test_source_access.py):

  1. Syntax: no absolute path, NUL byte, control character, backslash or ".."
     component; every component must match [A-Za-z0-9._-].
  2. Allowlist: the first component(s) must name one of SOURCE_ROOTS.
  3. Deny by name, checked on every component before the filesystem is
     touched and again on the resolved path: secrets, keys, databases,
     hidden files, .git, __pycache__, certs, node_modules, aria_memories,
     operator (the operator's own folder under aria_mind).
  4. Containment: the real path must stay inside the real root.
  5. No symlink is traversed when opening: the resolved path is walked
     component by component with O_NOFOLLOW, so a path swapped for a symlink
     after the check fails closed.
  6. Bounded output: entry cap, file-size cap, line cap, line-length cap,
     total-character cap; binary and non-UTF-8 files are refused.

Endpoints are plain ``def`` so the blocking file I/O runs in the threadpool.
"""
import errno
import fnmatch
import logging
import os
import re
import stat
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from aria_models import workspace as workspace_catalog

router = APIRouter(tags=["Source"])
logger = logging.getLogger("aria.api.source")

# ── Limits ───────────────────────────────────────────────────────────────────

# Written once, in the workspace catalog (aria_models/workspace.yaml, section `source`).
_CATALOG = workspace_catalog.value("source")
MAX_TREE_ENTRIES = _CATALOG["tree"]["max_entries"]
MAX_TREE_SCAN = _CATALOG["tree"]["max_scan"]
DEFAULT_MAX_LINES = _CATALOG["read"]["default_lines"]
MAX_LINES_CAP = _CATALOG["read"]["max_lines"]
MAX_FILE_BYTES = _CATALOG["read"]["max_file_bytes"]
MAX_LINE_CHARS = _CATALOG["read"]["max_line_chars"]
MAX_CONTENT_CHARS = _CATALOG["read"]["max_content_chars"]
MAX_PATH_CHARS = _CATALOG["max_path_chars"]

# ── Allowlist ────────────────────────────────────────────────────────────────

# Logical roots, in the order they are shown. Nothing else is reachable:
# not aria_memories (artifact API), stacks/, deploy/, scripts/, tests/, .env.
SOURCE_ROOTS: tuple[str, ...] = tuple(_CATALOG["roots"])

# This file is <api>/routers/source.py. In the aria-api container <api> is /app
# (stacks/brain/docker-compose.yml mounts ../../src/api there, read-only); in a
# checkout it is <repo>/src/api.
_API_DIR = Path(__file__).resolve().parent.parent
_REPO_DIR = _API_DIR.parent.parent


def _source_roots() -> dict[str, str]:
    """Map each logical root to its real directory, skipping roots that are absent.

    Resolution mirrors cron_sync._resolve_yaml_path: env override, then the
    Docker mount, then the repo-relative path for local/dev runs.
    ARIA_SOURCE_REPO_ROOT only moves the base directory; the root names are fixed.
    """
    base = os.environ.get("ARIA_SOURCE_REPO_ROOT", "").strip()
    roots: dict[str, str] = {}
    for logical in SOURCE_ROOTS:
        if base:
            candidates = [Path(base) / logical]
        elif logical == "src/api":
            candidates = [_API_DIR]
        else:
            candidates = [Path("/") / logical, _REPO_DIR / logical]
        for candidate in candidates:
            real = os.path.realpath(candidate)
            if real != os.sep and os.path.isdir(real):
                roots[logical] = real
                break
    return roots


# ── Deny rules ───────────────────────────────────────────────────────────────

# Matched case-insensitively against every path component (file or directory).
DENY_NAME_GLOBS: tuple[str, ...] = (
    ".env*", "*.pem", "*.key", "*.crt", "*.p12", "id_*",
    "*secret*", "*credential*", "*.sqlite*", "*.db",
    # Beyond the required list: every hidden name and other key stores.
    ".*", "*.pfx", "*.jks", "*.keystore", "*.kdbx",
)
DENY_DIR_NAMES: frozenset[str] = frozenset({
    ".git", "__pycache__", "certs", "node_modules", "aria_memories",
    # aria_mind/operator: the operator's notice, its archive, a file that was refused.
    "operator",
})

_COMPONENT_RE = re.compile(r"[A-Za-z0-9._-]{1,255}")

# Constraint 2 says no secret lives in code. If one slips in anyway, do not
# hand it to the model: private-key files are refused, token-shaped values
# are replaced. Best effort, not a substitute for the name rules above.
_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----(?:\\[nr]|\s)*[A-Za-z0-9+/=]{40,}"
)
_SECRET_VALUE_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}"),
)

_ROOTS_HINT = (
    "Readable roots: " + ", ".join(SOURCE_ROOTS) + ". "
    "Call list_source with path='' to see them."
)


def _is_denied_name(name: str) -> bool:
    lowered = name.lower()
    if lowered in DENY_DIR_NAMES:
        return True
    return any(fnmatch.fnmatchcase(lowered, pattern) for pattern in DENY_NAME_GLOBS)


def _refuse(status_code: int, reason: str, path: str, detail: str) -> HTTPException:
    logger.warning("source access refused: reason=%s path=%r", reason, str(path)[:200])
    return HTTPException(status_code=status_code, detail=detail)


# ── Path validation ──────────────────────────────────────────────────────────

def _split_logical(path: str) -> list[str]:
    """Validate the syntax of a logical path and return its components."""
    if len(path) > MAX_PATH_CHARS:
        raise _refuse(400, "too_long", path, f"path is longer than {MAX_PATH_CHARS} characters.")
    if "\x00" in path:
        raise _refuse(400, "nul_byte", path, "path contains a NUL byte. Pass a plain relative path.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in path):
        raise _refuse(400, "control_char", path, "path contains control characters. Pass a plain relative path.")
    if "\\" in path:
        raise _refuse(400, "backslash", path, "path contains a backslash. Use forward slashes, e.g. aria_skills/focus/__init__.py.")
    if path.startswith("/") or path.startswith("~"):
        raise _refuse(
            400, "absolute", path,
            "Absolute paths are not accepted. Pass a path relative to the repository, "
            "e.g. aria_skills/focus/__init__.py. " + _ROOTS_HINT,
        )
    parts = [part for part in path.split("/") if part not in ("", ".")]
    if ".." in parts:
        raise _refuse(
            400, "dotdot", path,
            "'..' is not accepted. Pass the full path from a readable root instead. " + _ROOTS_HINT,
        )
    for part in parts:
        if not _COMPONENT_RE.fullmatch(part):
            raise _refuse(
                400, "charset", path,
                "path components may only contain letters, digits, '.', '_' and '-'.",
            )
    return parts


def _resolve(path: str) -> tuple[str, list[str]]:
    """Return (real root, symlink-free components below it) for a logical path.

    Raises HTTPException for anything outside the allowlist, denied by name,
    or resolving outside its root.
    """
    parts = _split_logical(path)

    logical_root = ""
    for candidate in SOURCE_ROOTS:
        root_parts = candidate.split("/")
        if parts[: len(root_parts)] == root_parts:
            logical_root = candidate
            rel_parts = parts[len(root_parts):]
            break
    if not logical_root:
        raise _refuse(
            403, "not_allowlisted", path,
            f"'{path}' is not inside a readable source root. {_ROOTS_HINT} "
            "Files under aria_memories are read with list_artifacts / read_artifact, not with this tool.",
        )

    # Name rules run before any filesystem access, so a refusal says nothing
    # about whether the file exists.
    if any(_is_denied_name(part) for part in rel_parts):
        raise _refuse(
            403, "denied_name", path,
            f"'{path}' is blocked by the source read policy (secrets, keys, databases, hidden files, "
            ".git, __pycache__, certs, node_modules, aria_memories, operator). "
            "It cannot be read; do not retry.",
        )

    root_real = _source_roots().get(logical_root)
    if not root_real:
        raise _refuse(
            404, "root_unavailable", path,
            f"Source root '{logical_root}' is not available in this deployment. "
            "Call list_source with path='' to see the roots that are.",
        )

    target_real = os.path.realpath(os.path.join(root_real, *rel_parts))
    if target_real != root_real and not target_real.startswith(root_real + os.sep):
        raise _refuse(
            403, "escapes_root", path,
            f"'{path}' resolves outside the '{logical_root}' source root and cannot be read; do not retry.",
        )
    resolved_parts = [part for part in os.path.relpath(target_real, root_real).split(os.sep) if part != "."]
    if any(_is_denied_name(part) for part in resolved_parts):
        raise _refuse(
            403, "denied_target", path,
            f"'{path}' points at a file blocked by the source read policy and cannot be read; do not retry.",
        )
    return root_real, resolved_parts


# os.open() file descriptors are non-inheritable by default (PEP 446).
_O_BASE = os.O_RDONLY


def _open_beneath(root_real: str, parts: list[str], *, want_dir: bool) -> int:
    """Open ``parts`` below ``root_real`` read-only without following any symlink."""
    fd = os.open(root_real, _O_BASE | os.O_DIRECTORY)
    try:
        for index, part in enumerate(parts):
            if part in ("", ".", "..") or "/" in part or "\x00" in part:
                raise PermissionError(errno.EACCES, "unsafe path component")
            is_last = index == len(parts) - 1
            flags = _O_BASE | os.O_NOFOLLOW
            flags |= os.O_DIRECTORY if (want_dir or not is_last) else os.O_NONBLOCK
            next_fd = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        return fd
    except BaseException:
        os.close(fd)
        raise


def _parent_of(path: str) -> str:
    parts = [part for part in path.split("/") if part not in ("", ".")]
    return "/".join(parts[:-1])


def _not_found(path: str) -> HTTPException:
    parent = _parent_of(path)
    logger.info("source path not found: %r", path[:200])
    return HTTPException(
        status_code=404,
        detail=(
            f"Path not found: '{path}'. Do not guess file names: call list_source with "
            f"path='{parent}' to see what exists there."
        ),
    )


def _open_error(exc: OSError, path: str, *, want_dir: bool) -> HTTPException:
    if exc.errno == errno.ENOENT:
        return _not_found(path)
    if exc.errno == errno.ENOTDIR:
        if want_dir:
            return HTTPException(
                status_code=400,
                detail=f"'{path}' is not a directory. If it is a file, call read_source with this path.",
            )
        return _not_found(path)
    if exc.errno in (errno.ELOOP, errno.EMLINK):
        return _refuse(403, "symlink_on_open", path, f"'{path}' cannot be read (symbolic link); do not retry.")
    if exc.errno in (errno.EACCES, errno.EPERM):
        return _refuse(403, "permission", path, f"'{path}' is not readable by the API; do not retry.")
    logger.warning("source open failed: path=%r errno=%s", path[:200], exc.errno)
    return HTTPException(status_code=500, detail=f"Could not open '{path}' (errno {exc.errno}).")


def _join(*parts: str) -> str:
    return "/".join(part for part in parts if part)


# ── Walk and read for the workspace search (S-233) ───────────────────────────

def iter_source_files():
    """Yield (logical path, real root, components, stat) of every source file /source/file would read.

    The name rules of the two routes: a denied or oddly named directory is not entered; a
    denied name, a symlink (file or directory) and a file over the size cap are not yielded.
    Directories are opened as /source/tree opens them, without following a symlink.
    """
    for logical, root_real in _source_roots().items():
        pending: list[list[str]] = [[]]
        while pending:
            below = pending.pop()
            found: list[tuple] = []  # (name, stat without following a symlink)
            try:
                fd = _open_beneath(root_real, below, want_dir=True)
            except OSError:
                continue
            try:
                with os.scandir(fd) as iterator:
                    for entry in iterator:
                        if _is_denied_name(entry.name) or not _COMPONENT_RE.fullmatch(entry.name):
                            continue
                        try:
                            found.append((entry.name, entry.stat(follow_symlinks=False)))
                        except OSError:
                            continue
            finally:
                os.close(fd)
            for name, info in sorted(found, key=lambda item: item[0]):
                if stat.S_ISDIR(info.st_mode):
                    pending.append([*below, name])
                elif stat.S_ISREG(info.st_mode) and info.st_size <= MAX_FILE_BYTES:
                    yield _join(logical, *below, name), root_real, [*below, name], info


def read_source_text(root_real: str, parts: list[str]) -> str | None:
    """Text of one source file, opened without following a symlink; None when /source/file would refuse it."""
    try:
        fd = _open_beneath(root_real, parts, want_dir=False)
    except OSError:
        return None
    chunks: list[bytes] = []
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
            return None
        remaining = MAX_FILE_BYTES + 1
        while remaining > 0:
            chunk = os.read(fd, min(remaining, 65536))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
    except OSError:
        return None
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if len(data) > MAX_FILE_BYTES or b"\x00" in data:
        return None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    return None if _PRIVATE_KEY_RE.search(text) else text


# ── GET /source/tree ─────────────────────────────────────────────────────────

@router.get("/source/tree")
def source_tree(
    path: str = Query("", description="Logical directory, e.g. 'aria_skills/focus'. Empty lists the readable roots."),
):
    """List one directory of Aria's source (non-recursive, read-only)."""
    parts = _split_logical(path)
    normalized = "/".join(parts)

    if not parts or parts == ["src"]:
        available = _source_roots()
        names = [root for root in SOURCE_ROOTS if root in available]
        if parts:
            entries = [{"name": "api", "type": "dir", "path": "src/api"}] if "src/api" in names else []
        else:
            entries = [{"name": root, "type": "dir", "path": root} for root in names]
        return {
            "path": normalized, "entries": entries, "count": len(entries),
            "truncated": False, "hidden": 0,
        }

    root_real, rel_parts = _resolve(path)
    try:
        fd = _open_beneath(root_real, rel_parts, want_dir=True)
    except OSError as exc:
        raise _open_error(exc, path, want_dir=True)

    entries: list[dict] = []
    hidden = 0
    scanned = 0
    try:
        with os.scandir(fd) as iterator:
            for entry in iterator:
                scanned += 1
                if scanned > MAX_TREE_SCAN:
                    break
                if _is_denied_name(entry.name) or not _COMPONENT_RE.fullmatch(entry.name):
                    hidden += 1
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                except OSError:
                    hidden += 1
                    continue
                item: dict = {"name": entry.name, "path": _join(normalized, entry.name)}
                if stat.S_ISDIR(info.st_mode):
                    item["type"] = "dir"
                elif stat.S_ISREG(info.st_mode):
                    item["type"] = "file"
                    item["size"] = info.st_size
                elif stat.S_ISLNK(info.st_mode):
                    item["type"] = "symlink"
                else:
                    hidden += 1
                    continue
                entries.append(item)
    finally:
        os.close(fd)

    entries.sort(key=lambda item: (item["type"] != "dir", item["name"].lower()))
    truncated = scanned > MAX_TREE_SCAN or len(entries) > MAX_TREE_ENTRIES
    entries = entries[:MAX_TREE_ENTRIES]
    logger.info("source tree: path=%s entries=%d hidden=%d", normalized, len(entries), hidden)
    return {
        "path": normalized, "entries": entries, "count": len(entries),
        "truncated": truncated, "hidden": hidden,
    }


# ── GET /source/file ─────────────────────────────────────────────────────────

def _redact(line: str) -> tuple[str, bool]:
    redacted = line
    for pattern in _SECRET_VALUE_RES:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted, redacted != line


@router.get("/source/file")
def source_file(
    path: str = Query("", description="Logical file path, e.g. 'aria_skills/focus/__init__.py'."),
    start_line: int = Query(1, description="1-based first line to return."),
    max_lines: int = Query(DEFAULT_MAX_LINES, description=f"Lines to return (capped at {MAX_LINES_CAP})."),
):
    """Read a UTF-8 text file from Aria's source, as numbered lines (read-only)."""
    parts = _split_logical(path)
    if not parts:
        raise HTTPException(
            status_code=400,
            detail="path is required, e.g. aria_skills/focus/__init__.py. Call list_source to find files.",
        )
    if start_line < 1:
        raise HTTPException(status_code=400, detail="start_line must be 1 or greater (lines are 1-based).")
    if max_lines < 1:
        raise HTTPException(status_code=400, detail=f"max_lines must be between 1 and {MAX_LINES_CAP}.")
    max_lines = min(max_lines, MAX_LINES_CAP)
    normalized = "/".join(parts)

    root_real, rel_parts = _resolve(path)
    if not rel_parts:
        raise HTTPException(
            status_code=400,
            detail=f"'{normalized}' is a directory. Call list_source with this path to see its files.",
        )
    try:
        fd = _open_beneath(root_real, rel_parts, want_dir=False)
    except OSError as exc:
        raise _open_error(exc, path, want_dir=False)

    try:
        info = os.fstat(fd)
        if stat.S_ISDIR(info.st_mode):
            raise HTTPException(
                status_code=400,
                detail=f"'{normalized}' is a directory. Call list_source with this path to see its files.",
            )
        if not stat.S_ISREG(info.st_mode):
            raise _refuse(403, "not_regular", path, f"'{normalized}' is not a regular file and cannot be read.")
        too_large = HTTPException(
            status_code=413,
            detail=(
                f"'{normalized}' is larger than the {MAX_FILE_BYTES}-byte limit and cannot be read "
                "with read_source. Do not retry with other parameters."
            ),
        )
        if info.st_size > MAX_FILE_BYTES:
            raise too_large
        chunks: list[bytes] = []
        remaining = MAX_FILE_BYTES + 1
        while remaining > 0:
            chunk = os.read(fd, min(remaining, 65536))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) > MAX_FILE_BYTES:
            raise too_large
    except OSError as exc:
        logger.warning("source read failed: path=%r errno=%s", normalized, exc.errno)
        raise HTTPException(status_code=500, detail=f"Could not read '{normalized}' (errno {exc.errno}).")
    finally:
        os.close(fd)

    not_text = HTTPException(
        status_code=415,
        detail=f"'{normalized}' is not UTF-8 text (binary file). Only text source files can be read.",
    )
    if b"\x00" in data:
        raise not_text
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise not_text
    if _PRIVATE_KEY_RE.search(text):
        raise _refuse(
            403, "private_key_content", path,
            f"'{normalized}' contains private key material and is blocked by the source read policy.",
        )

    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    total = len(lines)
    if total and start_line > total:
        raise HTTPException(
            status_code=400,
            detail=f"start_line {start_line} is past the end of '{normalized}' (total_lines={total}). "
                   f"Use a start_line between 1 and {total}.",
        )

    out: list[str] = []
    used = 0
    redacted_lines = 0
    for number in range(start_line, min(total, start_line + max_lines - 1) + 1):
        line = lines[number - 1].rstrip("\r")
        line, changed = _redact(line)
        redacted_lines += int(changed)
        if len(line) > MAX_LINE_CHARS:
            line = f"{line[:MAX_LINE_CHARS]} …[line truncated: {len(line)} chars]"
        numbered = f"{number}\t{line}"
        if out and used + len(numbered) + 1 > MAX_CONTENT_CHARS:
            break
        out.append(numbered)
        used += len(numbered) + 1

    end_line = start_line + len(out) - 1 if out else 0
    truncated = bool(out) and end_line < total
    logger.info(
        "source read: path=%s lines=%s-%s of %d redacted=%d",
        normalized, start_line if out else 0, end_line, total, redacted_lines,
    )
    return {
        "path": normalized,
        "size": info.st_size,
        "total_lines": total,
        "start_line": start_line if out else 0,
        "end_line": end_line,
        "returned_lines": len(out),
        "truncated": truncated,
        "next_start_line": end_line + 1 if truncated else None,
        "redacted_lines": redacted_lines,
        "content": "\n".join(out),
    }
