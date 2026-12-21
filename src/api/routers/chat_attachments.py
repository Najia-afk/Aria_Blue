"""Authenticated session-bound attachment uploads, preview and download."""
from __future__ import annotations

import asyncio
import shutil
import uuid
from urllib.parse import unquote

from caller_scope import caller_scope
from deps import refuse_isolated_session_on_a_turn
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from aria_engine import chat_attachments as files
from aria_engine import memory_scope

router = APIRouter(prefix="/engine/chat", tags=["Engine Chat Attachments"])
_parsers = asyncio.Semaphore(files.limits()["max_parsers"])


def _engine():
    from routers.engine_chat import _get_engine
    return _get_engine()


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(files._id(value))
    except files.AttachmentError as exc:
        raise HTTPException(400, str(exc)) from exc


async def _session(db, request: Request, session_id: str, *, write: bool):
    from db.models import EngineChatSession, EngineChatSessionArchive

    sid = _uuid(session_id)
    await refuse_isolated_session_on_a_turn(request, session_id=session_id)
    statement = select(EngineChatSession).where(EngineChatSession.id == sid)
    if write:
        statement = statement.with_for_update()
    session = (await db.execute(statement)).scalar_one_or_none()
    archived = False
    if session is None and not write:
        session = (await db.execute(
            select(EngineChatSessionArchive).where(EngineChatSessionArchive.id == sid)
        )).scalar_one_or_none()
        archived = session is not None
    if session is None:
        raise HTTPException(404, "Session not found.")
    scope = await caller_scope(request)
    if (scope.reader != memory_scope.OPERATOR and str(scope.session_id) != str(sid)) or \
            memory_scope.is_withheld(session, scope.reader):
        raise HTTPException(403, "The caller cannot access attachments of this session.")
    if write and (session.status != "active" or session.session_type != "interactive"):
        raise HTTPException(409, "Attachments require an active interactive session.")
    return session, archived


async def _references(db, session_id: str, archived: bool = False) -> set[str]:
    from db.models import EngineChatMessage, EngineChatMessageArchive

    model = EngineChatMessageArchive if archived else EngineChatMessage
    rows = (await db.execute(select(model.metadata_json).where(model.session_id == _uuid(session_id)))).scalars().all()
    return files.referenced_ids(rows)


@router.get("/attachments/capabilities")
async def capabilities():
    return {
        "limits": files.limits(),
        "retention": files.retention(),
        "types": ["text/plain", "text/markdown", "text/csv", "application/json",
                  "application/pdf", "image/png", "image/jpeg", "image/webp"],
        "ocr_available": shutil.which("tesseract") is not None,
    }


@router.post("/sessions/{session_id}/attachments", status_code=201)
async def upload(session_id: str, request: Request, engine=Depends(_engine)):
    from chat_attachment_parse import parse

    policy = files.limits()
    _uuid(session_id)
    # Refuse inaccessible sessions before accepting/processing a body, then lock and
    # recheck after parsing so a private end cannot race the disk write.
    async with engine._db_factory() as db:
        await _session(db, request, session_id, write=False)
    length = request.headers.get("content-length")
    if length:
        try:
            if int(length) < 0 or int(length) > policy["max_file_bytes"]:
                raise HTTPException(413, "File exceeds the per-file size limit.")
        except ValueError as exc:
            raise HTTPException(400, "Invalid content length.") from exc
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > policy["max_file_bytes"]:
            raise HTTPException(413, "File exceeds the per-file size limit.")
    mime = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    raw_name = request.headers.get("x-attachment-name", "")
    if len(raw_name) > 2048:
        raise HTTPException(400, "Attachment name is too long.")
    name = unquote(raw_name, errors="replace")
    try:
        async with _parsers:
            parsed = await parse(bytes(data), mime)
        async with engine._db_factory() as db:
            await _session(db, request, session_id, write=True)
            saved = files.store(session_id, name, bytes(data), parsed)
            committed = False
            try:
                await db.commit()
                committed = True
            finally:
                if not committed:
                    files.remove(session_id, saved["id"])
        return {**saved, "preview": parsed["text"]}
    except files.AttachmentError as exc:
        raise HTTPException(400, str(exc)) from exc


class AttachmentSelection(BaseModel):
    attachment_ids: list[str]
    model: str | None = None
    client_message_id: str | None = Field(default=None, max_length=128)
    content: str = Field(default="", max_length=100000)


@router.post("/sessions/{session_id}/attachments/validate")
async def validate(session_id: str, body: AttachmentSelection, request: Request, engine=Depends(_engine)):
    async with engine._db_factory() as db:
        session, _ = await _session(db, request, session_id, write=True)
        try:
            from aria_models.loader import normalize_model_id
            selected = session.model or engine.config.default_model
            if body.model and normalize_model_id(body.model) != normalize_model_id(selected):
                raise files.AttachmentError("The selected model changed. Review the draft and send again.")
            items = files.prepare(session_id, body.attachment_ids, selected)
            already = await _references(db, session_id)
            if any(item["id"] in already for item in items):
                from db.models import EngineChatMessage
                existing = None
                if body.client_message_id:
                    existing = (await db.execute(select(EngineChatMessage).where(
                        EngineChatMessage.session_id == _uuid(session_id),
                        EngineChatMessage.role == "user",
                        EngineChatMessage.client_message_id == body.client_message_id,
                    ))).scalar_one_or_none()
                old_ids = [item.get("id") for item in (getattr(existing, "metadata_json", None) or {}).get("attachments", [])]
                if old_ids != [item["id"] for item in items] or getattr(existing, "content", None) != body.content.strip():
                    raise files.AttachmentError("An attachment was already sent.")
            return {"attachments": [files.public(item) for item in items]}
        except files.AttachmentError as exc:
            raise HTTPException(400, str(exc)) from exc


@router.get("/sessions/{session_id}/attachments/{attachment_id}")
async def download(session_id: str, attachment_id: str, request: Request, inline: bool = False, engine=Depends(_engine)):
    async with engine._db_factory() as db:
        _, archived = await _session(db, request, session_id, write=False)
        try:
            meta = files.load(session_id, attachment_id)
            if archived and meta["id"] not in await _references(db, session_id, archived=True):
                raise files.AttachmentError("Attachment is unavailable.")
            path = files._safe_path(session_id, attachment_id) / "original"
            return FileResponse(path, media_type=meta["mime"], filename=meta["name"],
                                content_disposition_type="inline" if inline and meta["mime"].startswith("image/") else "attachment",
                                headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
        except files.AttachmentError as exc:
            raise HTTPException(404, str(exc)) from exc


@router.delete("/sessions/{session_id}/attachments/{attachment_id}")
async def remove(session_id: str, attachment_id: str, request: Request, engine=Depends(_engine)):
    async with engine._db_factory() as db:
        await _session(db, request, session_id, write=True)
        try:
            meta = files.load(session_id, attachment_id)
            if meta["id"] in await _references(db, session_id):
                raise HTTPException(409, "Sent attachments remain until their session is purged.")
            files.remove(session_id, attachment_id)
            await db.commit()
            return {"removed": True}
        except files.AttachmentError as exc:
            raise HTTPException(404, str(exc)) from exc
