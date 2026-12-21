"""Private, session-owned chat attachment files and provider content."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from aria_models import workspace

DIRECTORY = ".chat_attachments"
logger = logging.getLogger("aria.engine.chat_attachments")


class AttachmentError(ValueError):
    """An attachment is unavailable or cannot be sent."""


def limits() -> dict[str, int]:
    return dict(workspace.value("chat_attachments"))


def retention() -> dict[str, int]:
    return dict(workspace.value("retention", "chat_attachments"))


def _id(value: str) -> str:
    try:
        parsed = uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise AttachmentError("Invalid attachment or session ID.") from exc
    if str(parsed) != str(value).lower():
        raise AttachmentError("Invalid attachment or session ID.")
    return str(parsed)


def root() -> Path:
    configured = os.environ["ARIA_MEMORIES_PATH"] if "ARIA_MEMORIES_PATH" in os.environ else None
    default = Path("/aria_memories")
    if configured:
        base = Path(configured)
    elif default.is_dir():
        base = default
    else:
        base = Path(__file__).resolve().parent.parent / "aria_memories"
    if not base.is_dir():
        raise AttachmentError("Attachment storage is unavailable.")
    return base.resolve() / DIRECTORY


def _safe_path(session_id: str, attachment_id: str | None = None) -> Path:
    base = root()
    path = base / _id(session_id)
    if attachment_id is not None:
        path /= _id(attachment_id)
    for candidate in (base, base / _id(session_id), path):
        if candidate.is_symlink():
            raise AttachmentError("Attachment storage is unavailable.")
    return path


def _write(path: Path, data: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as file:
        file.write(data)


def store(session_id: str, name: str, data: bytes, parsed: dict[str, Any], *, now: float | None = None) -> dict:
    """Store an already validated upload under generated names, never the supplied name."""
    attachment_id = str(uuid.uuid4())
    directory = _safe_path(session_id, attachment_id)
    directory.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    directory.mkdir(mode=0o700)
    # A name is display data only; controls are never useful in a filename.
    safe_name = "".join(c for c in name if ord(c) >= 32 and ord(c) != 127)[:255] or "attachment"
    meta = {
        "id": attachment_id, "name": safe_name, "mime": parsed["mime"], "size": len(data),
        "pages": parsed.get("pages"), "outcome": parsed.get("outcome", "complete"),
        "details": list(parsed.get("details") or ()), "width": parsed.get("width"),
        "height": parsed.get("height"), "created": time.time() if now is None else now,
        "text": parsed.get("text") or "",
    }
    written = False
    try:
        _write(directory / "original", data)
        _write(directory / "metadata.json", json.dumps(meta, ensure_ascii=False).encode("utf-8"))
        written = True
    finally:
        if not written:
            try:
                shutil.rmtree(directory)
            except OSError as exc:
                logger.warning("Failed to remove an incomplete attachment: %s", exc)
    return public(meta)


def public(meta: dict) -> dict:
    return {key: meta.get(key) for key in
            ("id", "name", "mime", "size", "pages", "outcome", "details", "width", "height")}


def load(session_id: str, attachment_id: str) -> dict:
    directory = _safe_path(session_id, attachment_id)
    try:
        meta_path, original = directory / "metadata.json", directory / "original"
        if meta_path.is_symlink() or original.is_symlink() or not original.is_file():
            raise OSError("not a regular attachment")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta["id"] != _id(attachment_id) or not isinstance(meta.get("text"), str):
            raise ValueError("invalid metadata")
        if original.stat().st_size != meta["size"]:
            raise ValueError("invalid size")
        return meta
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise AttachmentError("Attachment is unavailable.") from exc


def remove(session_id: str, attachment_id: str) -> bool:
    directory = _safe_path(session_id, attachment_id)
    if not directory.is_dir():
        return False
    shutil.rmtree(directory)
    return True


def remove_session(session_id: str) -> None:
    directory = _safe_path(session_id)
    if directory.is_dir():
        shutil.rmtree(directory)


def referenced_ids(metadata_rows) -> set[str]:
    result = set()
    for metadata in metadata_rows:
        if not isinstance(metadata, dict):
            continue
        for item in metadata.get("attachments", []):
            if isinstance(item, dict):
                try:
                    result.add(_id(item.get("id")))
                except AttachmentError:
                    continue
    return result


def prepare(session_id: str, ids: list[str], model: str) -> list[dict]:
    """Validate a send against the owning session, aggregate limits and catalog."""
    policy = limits()
    if not isinstance(ids, list) or not ids or len(ids) > policy["max_files"]:
        raise AttachmentError("Invalid number of attachments.")
    normalized = [_id(item) for item in ids]
    if len(set(normalized)) != len(normalized):
        raise AttachmentError("An attachment was selected more than once.")
    items = [load(session_id, item) for item in normalized]
    if sum(item["size"] for item in items) > policy["max_send_bytes"]:
        raise AttachmentError("Attachments exceed the per-send size limit.")
    if sum(len(item["text"]) for item in items) > policy["max_text_chars"]:
        raise AttachmentError("Extracted text exceeds the per-send character limit.")
    from aria_models.loader import get_model_entry
    entry = get_model_entry(model)
    if not entry or entry.get("type") == "embedding":
        raise AttachmentError("The selected model is not a chat model in the catalog.")
    if any(item["mime"].startswith("image/") for item in items) and "image" not in entry.get("input", []):
        raise AttachmentError("The selected model does not accept images. Choose a catalog image-capable model.")
    return items


async def prepare_for_send(db, session, ids: list[str], model: str) -> list[dict]:
    from db.models import EngineChatMessage
    from sqlalchemy import func, select

    items = prepare(str(session.id), ids, model)
    # Reserve files, not session updates: a turn's tools may update this session.
    for attachment_id in sorted(item["id"] for item in items):
        key = int.from_bytes(uuid.UUID(attachment_id).bytes[:8], byteorder="big", signed=True)
        claimed = (await db.execute(select(func.pg_try_advisory_xact_lock(key)))).scalar_one()
        if not claimed:
            raise AttachmentError("An attachment is already being sent; retry after that turn finishes.")
    held = (await db.execute(
        select(EngineChatMessage.metadata_json).where(EngineChatMessage.session_id == session.id)
    )).scalars().all()
    existing = referenced_ids(held)
    if any(item["id"] in existing for item in items):
        raise AttachmentError("An attachment was already sent.")
    return items


def historical_content(session_id: str, text: str, metadata: Any, model: str):
    """Reconstruct attachments for history; never claim an unavailable image was read."""
    selection = metadata.get("attachments", []) if isinstance(metadata, dict) else []
    if not selection:
        return text
    from aria_models.loader import get_model_entry
    entry = get_model_entry(model) or {}
    items = []
    missing = []
    for item in selection:
        try:
            items.append(load(session_id, item["id"]))
        except (AttachmentError, KeyError, TypeError):
            missing.append("[An attachment is unavailable.]")
    suffix = "\n\n".join([text, *missing]) if missing else text
    return content(session_id, suffix, items, images="image" in entry.get("input", []))


def content(session_id: str, text: str, items: list[dict], *, images: bool = True) -> list[dict]:
    """Build the LiteLLM content blocks, with extracted text clearly labelled as data."""
    blocks = []
    prefix = [text]
    for item in items:
        description = f"Attachment {item['name']} ({item['mime']}; extraction {item['outcome']})"
        if item.get("text"):
            prefix.append(f"{description}:\n{item['text']}")
        elif item["mime"].startswith("image/") and not images:
            prefix.append(f"{description}: image unavailable to this text-only model.")
        elif not item["mime"].startswith("image/"):
            prefix.append(f"{description}: no extracted text available.")
    blocks.append({"type": "text", "text": "\n\n".join(prefix)})
    if images:
        for item in items:
            if item["mime"].startswith("image/"):
                path = _safe_path(session_id, item["id"]) / "original"
                raw = path.read_bytes()
                encoded = base64.b64encode(raw).decode("ascii")
                blocks.append({"type": "image_url", "image_url": {"url": f"data:{item['mime']};base64,{encoded}"}})
    return blocks


def remove_private_after_commit(db, session_ids) -> None:
    """Only erase files after the private-session transaction has committed."""
    sync_session = getattr(db, "sync_session", None)
    if sync_session is None:
        logger.warning("Cannot register private attachment cleanup without a SQLAlchemy sync session")
        return
    from sqlalchemy import event

    ids = tuple(str(value) for value in session_ids)
    state = {"valid": True}
    def remove_files(_session):
        if state["valid"]:
            for session_id in ids:
                remove_session(session_id)
    def cancelled(_session):
        state["valid"] = False
    event.listen(sync_session, "after_commit", remove_files, once=True)
    event.listen(sync_session, "after_rollback", cancelled, once=True)


async def sweep(db_factory, *, now: float | None = None) -> int:
    """Remove expired orphans and files of finally purged/private-ended sessions."""
    from db.models import (
        EngineChatMessage,
        EngineChatMessageArchive,
        EngineChatSession,
        EngineChatSessionArchive,
    )
    from sqlalchemy import select

    base = root()
    if not base.is_dir() or base.is_symlink():
        return 0
    clock = time.time() if now is None else now
    removed = 0
    for session_dir in list(base.iterdir()):
        if not session_dir.is_dir() or session_dir.is_symlink():
            continue
        try:
            sid = _id(session_dir.name)
        except AttachmentError:
            continue
        async with db_factory() as db, db.begin():
            session = (await db.execute(
                select(EngineChatSession).where(EngineChatSession.id == uuid.UUID(sid)).with_for_update()
            )).scalar_one_or_none()
            archived = False
            if session is None:
                session = (await db.execute(
                    select(EngineChatSessionArchive).where(EngineChatSessionArchive.id == uuid.UUID(sid))
                )).scalar_one_or_none()
                archived = session is not None
            if session is None or (
                getattr(session, "privacy_mode", None) == "private" and session.status == "ended"
            ):
                remove_session(sid)
                removed += 1
                continue
            model = EngineChatMessageArchive if archived else EngineChatMessage
            rows = (await db.execute(
                select(model.metadata_json).where(model.session_id == uuid.UUID(sid))
            )).scalars().all()
            referenced = referenced_ids(rows)
            for directory in list(session_dir.iterdir()):
                if not directory.is_dir() or directory.is_symlink():
                    continue
                try:
                    attachment_id = _id(directory.name)
                except AttachmentError:
                    continue
                if attachment_id in referenced:
                    continue
                try:
                    created = load(sid, attachment_id)["created"]
                except (AttachmentError, KeyError):
                    created = directory.stat().st_mtime
                if clock - created >= retention()["orphan_seconds"]:
                    removed += int(remove(sid, attachment_id))
    return removed


async def sweep_loop(db_factory) -> None:
    """Run at startup and once per catalog period."""
    from sqlalchemy.exc import SQLAlchemyError

    while True:
        try:
            await sweep(db_factory)
        except (OSError, AttachmentError, SQLAlchemyError) as exc:
            logger.warning("Attachment cleanup failed: %s", exc)
        await asyncio.sleep(retention()["sweep_seconds"])
