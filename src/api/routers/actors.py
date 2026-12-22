"""Open, optional peer-actor task and activity contract.

Local Aria routes require the normal API key and a verified signed turn. Peer
routes use only a scoped actor token. Register this router without a router-wide
API-key dependency so the peer routes remain independently authenticated.
"""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from auth import require_admin_key, require_api_key
from db.models import (
    EngineChatSession,
    ExternalActorEvent,
    ExternalActorPrincipal,
    ExternalActorTask,
)
from deps import get_db, verified_caller, verified_external_actor
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/engine/actors", tags=["external-actors"])

PRIVATE_SESSION = "private"
ACTIVE_SESSION = "active"
TASK_TERMINAL = frozenset({"completed", "failed", "cancelled"})
TASK_STATES = frozenset({"pending", "running", "completed", "failed", "cancelled"})
EVENT_STATES = frozenset({"pending", "running", "completed", "failed", "cancelled", "partial", "unavailable"})
MAX_EVENT_PAYLOAD_BYTES = 64 * 1024
EVENT_SCHEMA_VERSION = 1
logger = logging.getLogger("aria.api.external_actors")


class PrincipalCreate(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    owner_session_id: uuid.UUID


class TaskCreate(BaseModel):
    principal_id: uuid.UUID
    request: str = Field(min_length=1, max_length=100_000)
    context: dict[str, Any] | None = None
    allow_aria_request: bool = False


class EventCreate(BaseModel):
    event_id: uuid.UUID
    kind: Literal["activity", "status", "result"]
    status: Literal["pending", "running", "completed", "failed", "cancelled", "partial", "unavailable"]
    payload: dict[str, Any] = Field(default_factory=dict)
    partial: bool = False


class MessageCreate(BaseModel):
    event_id: uuid.UUID
    content: str = Field(min_length=1, max_length=100_000)
    to_aria: bool = False


class CancelCreate(BaseModel):
    event_id: uuid.UUID


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _payload_size(payload: dict[str, Any]) -> None:
    try:
        size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, "Event payload must be JSON serializable") from exc
    if size > MAX_EVENT_PAYLOAD_BYTES:
        raise HTTPException(413, "Event payload exceeds 64 KiB")


async def _live_session(db: AsyncSession, session_id: uuid.UUID, *, owner_id: str | None = None) -> EngineChatSession:
    session = (await db.execute(
        select(EngineChatSession).where(EngineChatSession.id == session_id)
    )).scalar_one_or_none()
    if session is None:
        raise HTTPException(404, "Session not found")
    if session.privacy_mode == PRIVATE_SESSION:
        raise HTTPException(403, "Private sessions cannot be shared with external actors")
    if session.status != ACTIVE_SESSION:
        raise HTTPException(409, "Actor task scope is no longer active")
    if session.session_type != "interactive":
        raise HTTPException(403, "External actors may only be linked to interactive sessions")
    if owner_id is not None and session.owner_id != owner_id:
        raise HTTPException(403, "Actor and session have different owners")
    return session


async def _local_turn(request: Request, db: AsyncSession) -> tuple[Any, EngineChatSession]:
    caller = await verified_caller(request)
    if caller.operator or not caller.agent or not caller.session:
        raise HTTPException(403, "A registered agent's verified session is required")
    try:
        session_id = uuid.UUID(caller.session)
    except ValueError as exc:
        raise HTTPException(403, "A registered agent's verified session is required") from exc
    session = await _live_session(db, session_id)
    return caller, session


async def _peer_task(
    db: AsyncSession,
    task_id: uuid.UUID,
    principal: ExternalActorPrincipal,
    *,
    lock: bool = False,
) -> ExternalActorTask:
    query = select(ExternalActorTask).where(
        ExternalActorTask.id == task_id,
        ExternalActorTask.principal_id == principal.id,
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    task = (await db.execute(query)).scalar_one_or_none()
    if task is None:
        raise HTTPException(404, "Actor task not found")
    await _live_session(db, task.session_id, owner_id=task.owner_id)
    return task


async def _local_task(
    db: AsyncSession, task_id: uuid.UUID, caller: Any, *, lock: bool = False,
) -> ExternalActorTask:
    query = select(ExternalActorTask).where(
        ExternalActorTask.id == task_id,
        ExternalActorTask.initiated_by_session_id == uuid.UUID(caller.session),
        ExternalActorTask.initiated_by_agent_id == caller.agent,
    )
    if lock:
        query = query.with_for_update()
    task = (await db.execute(query)).scalar_one_or_none()
    if task is None:
        raise HTTPException(404, "Actor task not found")
    await _live_session(db, task.session_id, owner_id=task.owner_id)
    return task


def _principal_view(principal: ExternalActorPrincipal) -> dict[str, Any]:
    return {
        "principal_id": str(principal.id),
        "kind": "external_peer",
        "label": principal.label,
        "status": principal.status,
        "created_at": _iso(principal.created_at),
    }


def _task_view(task: ExternalActorTask, principal: ExternalActorPrincipal | None = None) -> dict[str, Any]:
    return {
        "task_id": str(task.id),
        "actor_principal_id": str(task.principal_id),
        "actor_kind": "external_peer",
        "actor_label": principal.label if principal else None,
        "owner_id": task.owner_id,
        "initiator_agent_id": task.initiated_by_agent_id,
        "initiator_session_id": str(task.initiated_by_session_id),
        "participant_principal_id": str(task.principal_id),
        "session_id": str(task.session_id),
        "run_id": str(task.run_id) if task.run_id else None,
        "parent_run_id": str(task.parent_run_id) if task.parent_run_id else None,
        "request": task.request_text,
        "context": task.context_snapshot,
        "allow_aria_request": task.allow_aria_request,
        "status": task.status,
        "result": task.result,
        "created_at": _iso(task.created_at),
        "updated_at": _iso(task.updated_at),
        "completed_at": _iso(task.completed_at),
        "cancelled_at": _iso(task.cancelled_at),
    }


def _event_view(event: ExternalActorEvent) -> dict[str, Any]:
    return {
        "schema_version": event.schema_version,
        "event_id": str(event.event_id),
        "sequence": event.sequence,
        "task_id": str(event.task_id),
        "session_id": str(event.session_id),
        "run_id": str(event.run_id) if event.run_id else None,
        "source": event.source,
        "principal_id": str(event.principal_id) if event.principal_id else None,
        "kind": event.kind,
        "status": event.status,
        "payload": event.payload,
        "partial": event.partial,
        "turn_status": event.turn_status,
        "turn_result": event.turn_result,
        "timestamp": _iso(event.created_at),
    }


async def _append_event(
    db: AsyncSession,
    task: ExternalActorTask,
    *,
    event_id: uuid.UUID,
    source: str,
    principal_id: uuid.UUID | None,
    kind: str,
    status: str,
    payload: dict[str, Any],
    partial: bool = False,
    turn_status: str = "not_requested",
) -> tuple[ExternalActorEvent, bool]:
    existing = (await db.execute(
        select(ExternalActorEvent).where(
            ExternalActorEvent.task_id == task.id,
            ExternalActorEvent.event_id == event_id,
        )
    )).scalar_one_or_none()
    if existing is not None:
        same = (
            existing.source == source
            and existing.principal_id == principal_id
            and existing.kind == kind
            and existing.status == status
            and existing.payload == payload
            and existing.partial == partial
        )
        if not same:
            raise HTTPException(409, "event_id was already used for a different event")
        return existing, True

    event = ExternalActorEvent(
        task_id=task.id,
        schema_version=EVENT_SCHEMA_VERSION,
        event_id=event_id,
        sequence=task.next_sequence,
        principal_id=principal_id,
        source=source,
        kind=kind,
        status=status,
        payload=payload,
        partial=partial,
        turn_status=turn_status,
        session_id=task.session_id,
        run_id=task.run_id or task.parent_run_id,
    )
    task.next_sequence += 1
    task.updated_at = datetime.now(UTC)
    db.add(event)
    return event, False


async def _existing_event(
    db: AsyncSession, task_id: uuid.UUID, event_id: uuid.UUID,
) -> ExternalActorEvent | None:
    return (await db.execute(
        select(ExternalActorEvent).where(
            ExternalActorEvent.task_id == task_id,
            ExternalActorEvent.event_id == event_id,
        )
    )).scalar_one_or_none()


async def _finalize_peer_turn(
    db: AsyncSession,
    task_id: uuid.UUID,
    principal: ExternalActorPrincipal,
    message_event_id: uuid.UUID,
    *,
    turn_status: str,
    turn_result: dict[str, Any],
) -> dict[str, Any]:
    task = await _peer_task(db, task_id, principal, lock=True)
    message_event = await _existing_event(db, task.id, message_event_id)
    if message_event is None:
        raise HTTPException(409, "Actor message event disappeared before turn finalization")

    message_event.turn_status = turn_status
    message_event.turn_result = turn_result
    completed = turn_status == "completed"
    result_event_id = uuid.uuid5(task.id, f"actor-result:{message_event_id}:{turn_status}")
    await _append_event(
        db,
        task,
        event_id=result_event_id,
        source="local_agent",
        principal_id=None,
        kind="result",
        status="completed" if completed else "failed",
        payload=turn_result,
    )

    # A peer cancellation or another terminal update may have won while the
    # model was running. Keep that state; the result event records what happened
    # to the already-started Aria turn without cancelling its parent run.
    if task.status == "running":
        task.status = "completed" if completed else "failed"
        task.result = turn_result
        task.completed_at = datetime.now(UTC)
    await db.commit()
    return _event_view(message_event)


async def _task_events(
    db: AsyncSession, task_id: uuid.UUID, after_sequence: int, limit: int,
) -> dict[str, Any]:
    rows = (await db.execute(
        select(ExternalActorEvent)
        .where(
            ExternalActorEvent.task_id == task_id,
            ExternalActorEvent.sequence > after_sequence,
        )
        .order_by(ExternalActorEvent.sequence)
        .limit(limit + 1)
    )).scalars().all()
    has_more = len(rows) > limit
    events = rows[:limit]
    return {
        "events": [_event_view(event) for event in events],
        "last_sequence": events[-1].sequence if events else after_sequence,
        "has_more": has_more,
    }


@router.post("/principals", dependencies=[Depends(require_admin_key)])
async def create_principal(body: PrincipalCreate, db: AsyncSession = Depends(get_db)):
    """Provision one peer credential; the token is returned once and never stored in cleartext."""
    session = await _live_session(db, body.owner_session_id)
    label = body.label.strip()
    if not label:
        raise HTTPException(422, "Actor label must not be blank")
    if not session.owner_id:
        raise HTTPException(403, "An owner-bound session is required")
    token = secrets.token_urlsafe(32)
    principal = ExternalActorPrincipal(
        label=label,
        owner_id=session.owner_id,
        credential_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        created_by_agent_id="operator",
        created_by_session_id=session.id,
    )
    db.add(principal)
    await db.commit()
    await db.refresh(principal)
    return {**_principal_view(principal), "credential": token}


@router.post("/principals/{principal_id}/revoke", dependencies=[Depends(require_admin_key)])
async def revoke_principal(
    principal_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    principal = (await db.execute(
        select(ExternalActorPrincipal).where(ExternalActorPrincipal.id == principal_id).with_for_update()
    )).scalar_one_or_none()
    if principal is None:
        raise HTTPException(404, "Actor principal not found")
    if principal.status != "revoked":
        principal.status = "revoked"
        principal.revoked_at = datetime.now(UTC)
        await db.commit()
    return {"principal_id": str(principal.id), "status": principal.status}


@router.get("/principals", dependencies=[Depends(require_api_key)])
async def list_principals(request: Request, db: AsyncSession = Depends(get_db)):
    _, session = await _local_turn(request, db)
    principals = (await db.execute(
        select(ExternalActorPrincipal)
        .where(ExternalActorPrincipal.owner_id == session.owner_id, ExternalActorPrincipal.status == "active")
        .order_by(ExternalActorPrincipal.created_at, ExternalActorPrincipal.id)
    )).scalars().all()
    return {"principals": [_principal_view(principal) for principal in principals]}


@router.post("/tasks", dependencies=[Depends(require_api_key)])
async def create_task(
    body: TaskCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    caller, session = await _local_turn(request, db)
    principal = (await db.execute(
        select(ExternalActorPrincipal).where(
            ExternalActorPrincipal.id == body.principal_id,
            ExternalActorPrincipal.owner_id == session.owner_id,
            ExternalActorPrincipal.status == "active",
            ExternalActorPrincipal.revoked_at.is_(None),
        )
    )).scalar_one_or_none()
    if principal is None:
        raise HTTPException(404, "Actor principal not found")
    if body.context is not None:
        _payload_size(body.context)

    from aria_engine.runs import current_run_id

    parent_run_id = current_run_id()
    task = ExternalActorTask(
        principal_id=principal.id,
        owner_id=session.owner_id,
        initiated_by_agent_id=caller.agent,
        initiated_by_session_id=session.id,
        session_id=session.id,
        run_id=None,
        parent_run_id=parent_run_id,
        request_text=body.request,
        context_snapshot=body.context,
        allow_aria_request=body.allow_aria_request,
        status="pending",
        next_sequence=2,
    )
    db.add(task)
    await db.flush()
    db.add(ExternalActorEvent(
        task_id=task.id,
        schema_version=EVENT_SCHEMA_VERSION,
        event_id=uuid.uuid4(),
        sequence=1,
        source="local_agent",
        kind="task_created",
        status="pending",
        payload={},
        session_id=task.session_id,
        run_id=task.run_id or task.parent_run_id,
    ))
    await db.commit()
    await db.refresh(task)
    return _task_view(task, principal)


@router.get("/tasks/{task_id}", dependencies=[Depends(require_api_key)])
async def get_local_task(task_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db)):
    caller, _ = await _local_turn(request, db)
    task = await _local_task(db, task_id, caller)
    principal = (await db.execute(
        select(ExternalActorPrincipal).where(ExternalActorPrincipal.id == task.principal_id)
    )).scalar_one_or_none()
    return _task_view(task, principal)


@router.get("/tasks/{task_id}/events", dependencies=[Depends(require_api_key)])
async def get_local_events(
    task_id: uuid.UUID,
    request: Request,
    after_sequence: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    caller, _ = await _local_turn(request, db)
    task = await _local_task(db, task_id, caller)
    return await _task_events(db, task.id, after_sequence, limit)


@router.post("/tasks/{task_id}/cancel", dependencies=[Depends(require_api_key)])
async def cancel_local_task(
    task_id: uuid.UUID,
    body: CancelCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    caller, _ = await _local_turn(request, db)
    task = await _local_task(db, task_id, caller, lock=True)
    if task.status in TASK_TERMINAL and await _existing_event(db, task.id, body.event_id) is None:
        raise HTTPException(409, "Actor task is already terminal")
    event, replay = await _append_event(
        db, task, event_id=body.event_id, source="local_agent", principal_id=None,
        kind="cancelled", status="cancelled", payload={},
    )
    if not replay:
        task.status = "cancelled"
        task.cancelled_at = datetime.now(UTC)
        await db.commit()
    return {"task": _task_view(task), "event": _event_view(event), "replayed": replay,
            "run_cancelled": False}


@router.get("/peer/tasks/{task_id}")
async def get_peer_task(
    task_id: uuid.UUID,
    principal: ExternalActorPrincipal = Depends(verified_external_actor),
    db: AsyncSession = Depends(get_db),
):
    task = await _peer_task(db, task_id, principal)
    return _task_view(task, principal)


@router.get("/peer/tasks")
async def list_peer_tasks(
    after_created_at: datetime | None = Query(default=None),
    after_task_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    principal: ExternalActorPrincipal = Depends(verified_external_actor),
    db: AsyncSession = Depends(get_db),
):
    """Discover only this principal's tasks attached to its owner's active sessions."""
    has_cursor = after_created_at is not None or after_task_id is not None
    if has_cursor and (after_created_at is None or after_task_id is None):
        raise HTTPException(422, "Both after_created_at and after_task_id are required for pagination")
    if after_created_at is not None and after_created_at.utcoffset() is None:
        raise HTTPException(422, "after_created_at must include a timezone")

    query = (
        select(ExternalActorTask)
        .join(
            EngineChatSession,
            and_(
                EngineChatSession.id == ExternalActorTask.session_id,
                EngineChatSession.owner_id == principal.owner_id,
                EngineChatSession.status == ACTIVE_SESSION,
                EngineChatSession.privacy_mode != PRIVATE_SESSION,
                EngineChatSession.session_type == "interactive",
            ),
        )
        .where(
            ExternalActorTask.principal_id == principal.id,
            ExternalActorTask.owner_id == principal.owner_id,
        )
    )
    if after_created_at is not None and after_task_id is not None:
        query = query.where(or_(
            ExternalActorTask.created_at > after_created_at,
            and_(
                ExternalActorTask.created_at == after_created_at,
                ExternalActorTask.id > after_task_id,
            ),
        ))
    rows = (await db.execute(
        query.order_by(ExternalActorTask.created_at.asc(), ExternalActorTask.id.asc()).limit(limit + 1)
    )).scalars().all()
    has_more = len(rows) > limit
    tasks = rows[:limit]
    if tasks:
        last_task = tasks[-1]
        cursor = {
            "after_created_at": _iso(last_task.created_at),
            "after_task_id": str(last_task.id),
        }
    elif has_cursor:
        cursor = {
            "after_created_at": _iso(after_created_at),
            "after_task_id": str(after_task_id),
        }
    else:
        cursor = None
    return {
        "tasks": [_task_view(task, principal) for task in tasks],
        "next_cursor": cursor,
        "has_more": has_more,
    }


@router.get("/peer/tasks/{task_id}/events")
async def get_peer_events(
    task_id: uuid.UUID,
    after_sequence: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    principal: ExternalActorPrincipal = Depends(verified_external_actor),
    db: AsyncSession = Depends(get_db),
):
    task = await _peer_task(db, task_id, principal)
    return await _task_events(db, task.id, after_sequence, limit)


@router.post("/peer/tasks/{task_id}/events")
async def append_peer_event(
    task_id: uuid.UUID,
    body: EventCreate,
    principal: ExternalActorPrincipal = Depends(verified_external_actor),
    db: AsyncSession = Depends(get_db),
):
    _payload_size(body.payload)
    if body.kind == "result" and body.status in {"pending", "running"}:
        raise HTTPException(422, "A result is final; send kind 'status' for work that goes on.")
    task = await _peer_task(db, task_id, principal, lock=True)
    if await _existing_event(db, task.id, body.event_id):
        event, replay = await _append_event(
            db, task, event_id=body.event_id, source="external_actor", principal_id=principal.id,
            kind=body.kind, status=body.status, payload=body.payload, partial=body.partial,
        )
        return {"event": _event_view(event), "replayed": replay}
    if task.status in TASK_TERMINAL:
        raise HTTPException(409, "Actor task is already terminal")
    event, replay = await _append_event(
        db, task, event_id=body.event_id, source="external_actor", principal_id=principal.id,
        kind=body.kind, status=body.status, payload=body.payload, partial=body.partial,
    )
    if not replay:
        if body.kind == "result":
            is_partial = body.partial or body.status == "partial"
            task.status = "running" if is_partial else (
                "failed" if body.status in {"failed", "unavailable"} else
                "cancelled" if body.status == "cancelled" else "completed"
            )
            if not is_partial:
                task.result = body.payload
                if task.status == "cancelled":
                    task.cancelled_at = datetime.now(UTC)
                else:
                    task.completed_at = datetime.now(UTC)
        elif body.kind == "status" and body.status in TASK_STATES:
            task.status = body.status
            if body.status in {"completed", "failed"}:
                task.completed_at = datetime.now(UTC)
            elif body.status == "cancelled":
                task.cancelled_at = datetime.now(UTC)
        await db.commit()
    return {"event": _event_view(event), "replayed": replay}


@router.post("/peer/tasks/{task_id}/messages")
async def append_peer_message(
    task_id: uuid.UUID,
    body: MessageCreate,
    principal: ExternalActorPrincipal = Depends(verified_external_actor),
    db: AsyncSession = Depends(get_db),
):
    task = await _peer_task(db, task_id, principal, lock=True)
    if body.to_aria and not task.allow_aria_request:
        raise HTTPException(403, "This task does not grant an explicit request to Aria")
    payload = {"content": body.content, "to_aria": body.to_aria}
    if await _existing_event(db, task.id, body.event_id):
        event, replay = await _append_event(
            db, task, event_id=body.event_id, source="external_actor", principal_id=principal.id,
            kind="message", status="received", payload=payload,
        )
        return {"event": _event_view(event), "replayed": replay}
    if task.status in TASK_TERMINAL:
        raise HTTPException(409, "Actor task is already terminal")
    event, replay = await _append_event(
        db, task, event_id=body.event_id, source="external_actor", principal_id=principal.id,
        kind="message", status="received", payload=payload,
        turn_status="running" if body.to_aria else "not_requested",
    )
    if replay:
        return {"event": _event_view(event), "replayed": True}
    if body.to_aria:
        task.status = "running"
    await db.commit()

    if not body.to_aria:
        return {"event": _event_view(event), "replayed": False}

    from aria_engine.exceptions import AllowanceRefusal, LLMError, SessionBusy
    from routers.engine_chat import _get_engine, send_actor_message

    try:
        result = await send_actor_message(
            str(task.session_id),
            body.content,
            principal.id,
            body.event_id,
            _get_engine(),
            external_actor_context={
                "request": task.request_text,
                "context": task.context_snapshot,
            },
        )
    except Exception as exc:
        model_error = exc if isinstance(exc, (AllowanceRefusal, LLMError)) else exc.__cause__
        if isinstance(model_error, AllowanceRefusal):
            turn_status = "refused"
            turn_result = {"status": "refused", "reason": "existing_allowance"}
            logger.info("External actor turn refused by the existing allowance")
        elif isinstance(model_error, LLMError):
            turn_status = "unavailable"
            turn_result = {"status": "unavailable", "reason": "model_call_failed"}
            logger.exception("External actor turn failed at the model gateway")
        elif isinstance(exc, SessionBusy):
            turn_status, turn_result = "unavailable", {"status": "unavailable", "reason": "session_busy"}
        else:
            turn_status, turn_result = "failed", {"status": "failed", "reason": "turn_failed"}
            logger.exception("External actor turn failed")

        result_event = await _finalize_peer_turn(
            db, task.id, principal, body.event_id,
            turn_status=turn_status, turn_result=turn_result,
        )
        return {"event": result_event, "replayed": False}

    turn_result = {
        "message_id": result.message_id,
        "content": result.content,
        "status": "completed",
    }
    result_event = await _finalize_peer_turn(
        db, task.id, principal, body.event_id,
        turn_status="completed", turn_result=turn_result,
    )
    return {"event": result_event, "replayed": False}


@router.post("/peer/tasks/{task_id}/cancel")
async def cancel_peer_task(
    task_id: uuid.UUID,
    body: CancelCreate,
    principal: ExternalActorPrincipal = Depends(verified_external_actor),
    db: AsyncSession = Depends(get_db),
):
    task = await _peer_task(db, task_id, principal, lock=True)
    if task.status in TASK_TERMINAL and await _existing_event(db, task.id, body.event_id) is None:
        raise HTTPException(409, "Actor task is already terminal")
    event, replay = await _append_event(
        db, task, event_id=body.event_id, source="external_actor", principal_id=principal.id,
        kind="cancelled", status="cancelled", payload={},
    )
    if not replay:
        task.status = "cancelled"
        task.cancelled_at = datetime.now(UTC)
        await db.commit()
    return {"event": _event_view(event), "replayed": replay, "run_cancelled": False}
