"""Durable lifecycle for committed chat turns."""
from __future__ import annotations

import asyncio
import functools
import logging
import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, or_, select, text

from aria_engine.exceptions import SessionBusy, SessionError
from aria_engine.turn_outcome import UNANSWERED

logger = logging.getLogger("aria.engine.durable_turns")

# Version 1 writes a linked input origin and a linked final completion in the
# respective turn transactions, including reserved background turns.
DURABLE_TURN_ORIGIN_VERSION = 1
DURABLE_TURN_COMPLETION_VERSION = 1

INTERRUPTED = "interrupted"
INTERRUPTED_ANSWER = (
    "This answer was interrupted before it was finished. What it had already started may still have taken "
    "effect. Send the message again if you still need it."
)
INTERRUPTED_WORK = (
    "The specialist's turn was interrupted before its final answer. What it had already started may still "
    "have taken effect; nothing was run again."
)
NOT_STARTED_WORK = "The specialist's turn did not start."
STOPPED_ANSWER = "This work was stopped before it was finished. What it had already started may still have taken effect."
STOPPED_WORK = "The work was stopped before its final answer. What it had already started may still have taken effect."

_REQUEST_CLASSES = frozenset({"agent", "operator_chat", "operator_jobs"})
_lifecycle: ContextVar["_TurnLifecycle | None"] = ContextVar(
    "aria_durable_turn_lifecycle", default=None,
)


@dataclass(frozen=True)
class QueueReservation:
    parent_session_id: uuid.UUID
    entry_id: uuid.UUID
    claim_key: uuid.UUID
    claim_generation: uuid.UUID
    turn_id: uuid.UUID

    def __post_init__(self):
        for name in (
            "parent_session_id", "entry_id", "claim_key", "claim_generation", "turn_id",
        ):
            object.__setattr__(self, name, uuid.UUID(str(getattr(self, name))))


@dataclass(frozen=True)
class TrackedTurn:
    session_id: uuid.UUID
    turn_id: uuid.UUID
    user_message_id: uuid.UUID
    request_class: str
    reservation: QueueReservation | None = None


class DuplicateTurn(SessionError):
    """The submitted client message already belongs to a durable turn."""

    def __init__(self, user_message_id: uuid.UUID, client_message_id: str | None = None):
        super().__init__("The user message already belongs to a turn.")
        self.user_message_id = uuid.UUID(str(user_message_id))
        self.client_message_id = client_message_id


@dataclass
class _TurnLifecycle:
    turn: TrackedTurn
    started: bool = False
    completed: bool = False
    identity_token: Any = None
    said: str | None = None  # why it has no answer, when that is known


def no_answer(said: str) -> None:
    """The running turn ends without an answer, and why: its last message says these words, not "interrupted"."""
    lifecycle = _lifecycle.get()
    if lifecycle is not None:
        lifecycle.said = said


async def ensure_read_committed(db) -> None:
    """Reject snapshot isolation because lifecycle rechecks rely on fresh statements."""
    isolation = await db.scalar(text("SHOW transaction_isolation"))
    if str(isolation).lower() != "read committed":
        raise SessionError("Durable chat turns require READ COMMITTED isolation.")


def _session_busy(message: str) -> SessionBusy:
    return SessionBusy(message)


def _active_turns(session: Any) -> dict[str, str]:
    if not hasattr(session, "active_turns") or not isinstance(session.active_turns, dict):
        raise SessionError("The durable active-turn schema is unavailable.")
    return session.active_turns


def _marker_is(session: Any, turn_id: uuid.UUID, state: str) -> bool:
    return _active_turns(session) == {str(turn_id): state}


async def _lock_sessions(db, ids: set[uuid.UUID]):
    from db.models import EngineChatSession

    ordered = sorted({uuid.UUID(str(item)) for item in ids}, key=str)
    rows = (await db.execute(
        select(EngineChatSession)
        .where(EngineChatSession.id.in_(ordered))
        .order_by(EngineChatSession.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )).scalars().all()
    if len(rows) != len(ordered):
        raise SessionError("A chat session required for this turn is unavailable.")
    by_id = {row.id: row for row in rows}
    for row in rows:
        _active_turns(row)
    return by_id


async def _has_unfinished_origin(db, session_id: uuid.UUID) -> bool:
    from db.models import EngineChatTurnCompletion, EngineChatTurnOrigin

    result = await db.execute(
        select(EngineChatTurnOrigin.turn_id)
        .outerjoin(
            EngineChatTurnCompletion,
            and_(
                EngineChatTurnCompletion.session_id == EngineChatTurnOrigin.session_id,
                EngineChatTurnCompletion.turn_id == EngineChatTurnOrigin.turn_id,
            ),
        )
        .where(
            EngineChatTurnOrigin.session_id == session_id,
            EngineChatTurnCompletion.turn_id.is_(None),
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def _work_was_stopped(db, session_id: uuid.UUID) -> bool:
    """Whether the claimed work of this session was stopped before its turn began."""
    TicketQueueEntry = _require_queue_schema()
    return (await db.execute(select(TicketQueueEntry.id).where(
        TicketQueueEntry.session_id == session_id, TicketQueueEntry.state == "claimed",
        TicketQueueEntry.work_state.has_key("stop"),
    ).limit(1))).first() is not None


async def require_idle_for_end(db, session) -> None:
    """Fail closed when an active or queued turn still owns the session."""
    from db.models import EngineChatSession

    await ensure_read_committed(db)
    sid = uuid.UUID(str(session.id))
    locked = (await db.execute(
        select(EngineChatSession)
        .where(EngineChatSession.id == sid)
        .with_for_update()
        .execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if locked is None:
        raise SessionError("The session is unavailable.")
    session = locked
    if _active_turns(session):
        raise _session_busy("A turn is active or uncertain; the session was not ended.")
    if await _has_unfinished_origin(db, sid):
        raise _session_busy("A turn is active or uncertain; the session was not ended.")
    try:
        from aria_engine.tickets.kept import sessions_not_held
    except ImportError as exc:
        raise SessionError("The durable chat queue hold schema is unavailable.") from exc
    held = await db.scalar(
        select(EngineChatSession.id).where(
            EngineChatSession.id == sid,
            sessions_not_held(),
        )
    )
    if held is None:
        raise _session_busy("Queued or claimed chat work still holds this session.")


def _require_queue_schema():
    from db.models import TicketQueueEntry

    required = (
        "entry_kind", "ticket_id", "state", "session_id", "queued_by_session",
        "claim_key", "claim_generation", "reserved_turn_id", "reservation_adopted_at",
        "request_class", "agent_id", "queued_by", "work_payload", "claim_context",
    )
    if any(not hasattr(TicketQueueEntry, field) for field in required):
        raise SessionError("The durable chat queue schema is unavailable.")
    return TicketQueueEntry


def _same_privacy_scope(parent, child) -> bool:
    return (
        parent.privacy_mode in ("normal", "private")
        and child.privacy_mode == parent.privacy_mode
    )


async def _lock_queue_reservation(
    db,
    reservation: QueueReservation,
    child,
    parent,
    request_class: str,
):
    TicketQueueEntry = _require_queue_schema()
    entry = (await db.execute(
        select(TicketQueueEntry)
        .where(TicketQueueEntry.id == reservation.entry_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )).scalar_one_or_none()
    payload = entry.work_payload if entry is not None else None
    context = entry.claim_context if entry is not None else None
    if (
        entry is None
        or entry.entry_kind != "chat"
        or entry.ticket_id is not None
        or entry.state != "claimed"
        or entry.session_id != child.id
        or entry.queued_by_session != parent.id
        or entry.claim_key != reservation.claim_key
        or entry.claim_generation != reservation.claim_generation
        or entry.reserved_turn_id != reservation.turn_id
        or entry.reservation_adopted_at is not None
        or entry.request_class != request_class
        or entry.agent_id != child.agent_id
        or entry.queued_by != parent.agent_id
        or not isinstance(payload, dict)
        or not isinstance(context, dict)
        or child.status != "active"
        or parent.status != "active"
        or not _same_privacy_scope(parent, child)
        or reservation.parent_session_id == child.id
    ):
        raise SessionError("The background reservation no longer owns this turn.")
    return entry


async def _lock_adopted_reservation(
    db,
    reservation: QueueReservation,
    child,
    parent,
    request_class: str,
):
    TicketQueueEntry = _require_queue_schema()
    entry = (await db.execute(
        select(TicketQueueEntry)
        .where(TicketQueueEntry.id == reservation.entry_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if (
        entry is None
        or entry.entry_kind != "chat"
        or entry.ticket_id is not None
        or entry.state != "claimed"
        or entry.session_id != child.id
        or entry.queued_by_session != parent.id
        or entry.claim_key != reservation.claim_key
        or entry.claim_generation != reservation.claim_generation
        or entry.reserved_turn_id != reservation.turn_id
        or entry.reservation_adopted_at is None
        or not isinstance(entry.work_payload, dict)
        or not isinstance(entry.claim_context, dict)
        or entry.request_class != request_class
        or entry.agent_id != child.agent_id
        or entry.queued_by != parent.agent_id
        or child.status != "active"
        or parent.status != "active"
        or not _same_privacy_scope(parent, child)
    ):
        raise SessionError("The background reservation changed before finalization.")
    return entry


async def _validate_adopted_claim(db, parent, child, entry, turn, user_message) -> None:
    """Recheck delegation authority before a new external dispatch, not while finalizing work."""
    try:
        from aria_engine.allowance import CLASSES
        from aria_engine.tickets.delegation_guard import (
            _declared_targets,
            chat_child_matches,
            claim_context,
        )
        from aria_engine.tool_registry import is_agent_isolated
        from aria_skills.agent_manager import AgentManagerSkill
    except ImportError as exc:
        raise SessionError("The delegation authorization schema is unavailable.") from exc

    payload = entry.work_payload
    if (
        entry.request_class not in CLASSES
        or entry.request_class != turn.request_class
        or not isinstance(child.model, str)
        or not child.model.strip()
        or not chat_child_matches(parent, child, entry)
        or not isinstance(payload.get("task"), str)
        or not payload["task"].strip()
        or not isinstance(payload.get("focus"), str)
        or payload["focus"] != entry.focus
        or not isinstance(payload.get("tools"), list)
        or any(not isinstance(tool, str) or not tool.strip() or len(tool) > 200 for tool in payload["tools"])
        or payload.get("session_id") not in (None, str(child.id))
    ):
        raise SessionError("The adopted delegation no longer matches its authorized request.")

    try:
        if entry.claim_context != claim_context(child, payload):
            raise SessionError("The adopted specialist configuration changed.")
    except (TypeError, ValueError) as exc:
        raise SessionError("The adopted specialist configuration changed.") from exc

    if await is_agent_isolated(db, parent.agent_id) or await is_agent_isolated(db, child.agent_id):
        raise SessionError("An isolated agent cannot continue this delegation.")
    try:
        declared = _declared_targets()
    except Exception as exc:
        raise SessionError("The specialist catalog could not be read.") from exc
    if child.agent_id not in declared:
        raise SessionError("The specialist is no longer declared delegable.")
    if payload.get("model"):
        skill = AgentManagerSkill.__new__(AgentManagerSkill)
        model, refusal = skill._delegation_model(payload["model"])
        if refusal or model != child.model:
            raise SessionError("The requested delegation model is no longer allowed or does not match.")

    authoritative_prompt = (
        payload["task"]
        if payload.get("session_id")
        else AgentManagerSkill.DELEGATE_RULES + payload["task"]
    )
    if user_message.role != "user" or user_message.content != authoritative_prompt:
        raise SessionError("The adopted turn input no longer matches its authorized task.")


def _request_class(session, requested: str | None) -> str:
    value = requested
    if value not in _REQUEST_CLASSES:
        from aria_engine.allowance import session_class

        value = session_class(
            getattr(session, "metadata_json", None),
            getattr(session, "session_type", None),
        )
    if value not in _REQUEST_CLASSES:
        raise SessionError("The turn has no valid server-owned request class.")
    return value


async def _validate_reserved_prompt(db, parent, child, entry, user_message) -> None:
    """Bind the submitted input to the server-authorized task before adoption."""
    from aria_engine.tickets.delegation_guard import (
        ReservationRefused,
        validate_reserved_claim,
    )

    try:
        authoritative_prompt = await validate_reserved_claim(
            db, parent, child, entry, datetime.now(timezone.utc),
        )
    except ReservationRefused as exc:
        raise SessionError("The reserved task is no longer authorized.") from exc
    if not isinstance(authoritative_prompt, str) or user_message.content != authoritative_prompt:
        raise SessionError("The submitted input does not match the reserved task.")


async def track_turn(
    db,
    *,
    session_id: uuid.UUID,
    user_message,
    request_class: str | None,
    reservation: QueueReservation | None = None,
    duplicate_window_seconds: int | None = None,
    update_session=None,
) -> TrackedTurn:
    """Commit input, origin, reservation adoption, active marker and counters atomically."""
    from db.models import EngineChatMessage, EngineChatTurnOrigin

    await ensure_read_committed(db)
    if not hasattr(EngineChatTurnOrigin, "user_message_id"):
        raise SessionError("The durable turn input-link schema is unavailable.")
    sid = uuid.UUID(str(session_id))
    if user_message.role != "user" or uuid.UUID(str(user_message.session_id)) != sid:
        raise SessionError("A durable turn requires its user input in the owning session.")
    user_message_id = uuid.UUID(str(user_message.id))
    ids = {sid}
    if reservation is not None:
        ids.add(reservation.parent_session_id)
    locked = await _lock_sessions(db, ids)
    session = locked[sid]
    turn_id = reservation.turn_id if reservation else uuid.uuid4()
    request_class = _request_class(session, request_class)
    tracked = TrackedTurn(
        session_id=sid,
        turn_id=turn_id,
        user_message_id=user_message_id,
        request_class=request_class,
        reservation=reservation,
    )
    lifecycle = _TurnLifecycle(tracked)
    _lifecycle.set(lifecycle)
    if session.status != "active":
        raise SessionError(f"Session {sid} has ended — create a new session")

    client_message_id = getattr(user_message, "client_message_id", None)
    if client_message_id:
        duplicate = await db.execute(
            select(EngineChatMessage.id)
            .where(
                EngineChatMessage.session_id == sid,
                EngineChatMessage.role == "user",
                or_(
                    EngineChatMessage.client_message_id == client_message_id,
                    and_(
                        EngineChatMessage.client_message_id.is_(None),
                        EngineChatMessage.metadata_json["client_message_id"].astext == client_message_id,
                    ),
                ),
            )
            .order_by(EngineChatMessage.created_at.desc(), EngineChatMessage.id.desc())
            .limit(1)
        )
        duplicate_id = duplicate.scalar_one_or_none()
        if duplicate_id is not None:
            await db.rollback()
            raise DuplicateTurn(duplicate_id, client_message_id)

    attachments = (getattr(user_message, "metadata_json", None) or {}).get("attachments")
    if duplicate_window_seconds and not attachments:
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=duplicate_window_seconds)
        duplicate = await db.execute(
            select(EngineChatMessage.id)
            .where(
                EngineChatMessage.session_id == sid,
                EngineChatMessage.role == "user",
                EngineChatMessage.content == user_message.content,
                EngineChatMessage.created_at >= cutoff,
            )
            .order_by(EngineChatMessage.created_at.desc(), EngineChatMessage.id.desc())
            .limit(1)
        )
        duplicate_id = duplicate.scalar_one_or_none()
        if duplicate_id is not None:
            await db.rollback()
            raise DuplicateTurn(duplicate_id)

    if reservation is None:
        if _active_turns(session):
            raise _session_busy("A turn is already active or uncertain in this session.")
    elif not _marker_is(session, reservation.turn_id, "running"):
        raise SessionError("The reserved active-turn marker is missing or changed.")

    if await _has_unfinished_origin(db, sid):
        raise _session_busy("A prior turn has an unknown or unfinished outcome.")
    if (getattr(session, "metadata_json", None) or {}).get("started_by_session") and await _work_was_stopped(db, sid):
        raise SessionError("This work was stopped; no further turn starts for it.")

    if reservation is not None:
        parent = locked[reservation.parent_session_id]
        if (
            parent.id == session.id
            or parent.status != "active"
            or not _same_privacy_scope(parent, session)
        ):
            raise SessionError("The originating session is no longer available.")
        entry = await _lock_queue_reservation(db, reservation, session, parent, request_class)
        await _validate_reserved_prompt(db, parent, session, entry, user_message)
        entry.reservation_adopted_at = datetime.now(timezone.utc)
    else:
        session.active_turns = {str(turn_id): "running"}

    message_metadata = dict(getattr(user_message, "metadata_json", None) or {})
    message_metadata.update({"turn_id": str(turn_id), "turn_phase": "input"})
    user_message.metadata_json = message_metadata
    db.add(user_message)
    await db.flush()
    db.add(EngineChatTurnOrigin(
        session_id=sid,
        turn_id=turn_id,
        user_message_id=user_message_id,
        agent_id=session.agent_id,
        request_class=request_class,
    ))
    await db.flush()
    if update_session is not None:
        update_session(session)
    await db.commit()
    lifecycle.started = True
    from aria_skills.turn_identity import bind_turn_id

    lifecycle.identity_token = bind_turn_id(turn_id)

    return tracked


async def _validate_live_turn(
    db,
    turn: TrackedTurn,
    *,
    validate_delegation: bool = False,
):
    from db.models import (
        EngineChatMessage,
        EngineChatSession,
        EngineChatTurnCompletion,
        EngineChatTurnOrigin,
    )

    await ensure_read_committed(db)
    ids = {turn.session_id}
    if turn.reservation is not None:
        ids.add(turn.reservation.parent_session_id)
    locked = await _lock_sessions(db, ids)
    session = locked[turn.session_id]
    if session.status != "active" or not _marker_is(session, turn.turn_id, "running"):
        raise SessionError("The turn was ended, withdrawn, or fenced.")
    origin = (await db.execute(
        select(EngineChatTurnOrigin)
        .where(
            EngineChatTurnOrigin.session_id == turn.session_id,
            EngineChatTurnOrigin.turn_id == turn.turn_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if (
        origin is None
        or origin.agent_id != session.agent_id
        or origin.request_class != turn.request_class
        or uuid.UUID(str(origin.user_message_id)) != turn.user_message_id
    ):
        raise SessionError("The durable turn origin is unavailable.")
    completed = await db.scalar(
        select(EngineChatTurnCompletion.turn_id).where(
            EngineChatTurnCompletion.session_id == turn.session_id,
            EngineChatTurnCompletion.turn_id == turn.turn_id,
        )
    )
    if completed is not None:
        raise SessionError("This turn already has a committed final answer.")
    if turn.reservation is None:
        return session
    parent = locked[turn.reservation.parent_session_id]
    entry = await _lock_adopted_reservation(
        db, turn.reservation, session, parent, turn.request_class,
    )
    if validate_delegation:
        user_message = (await db.execute(
            select(EngineChatMessage).where(
                EngineChatMessage.id == turn.user_message_id,
                EngineChatMessage.session_id == turn.session_id,
            )
        )).scalar_one_or_none()
        if user_message is None:
            raise SessionError("The adopted turn input is unavailable.")
        await _validate_adopted_claim(db, parent, session, entry, turn, user_message)
    return session


async def authorize_turn_work(db_factory, turn: TrackedTurn) -> None:
    """Validate one external dispatch, then release all database locks before it starts."""
    async with db_factory() as db:
        await _validate_live_turn(db, turn, validate_delegation=True)
        await db.commit()


async def persist_turn_message(db, turn: TrackedTurn, message, *, update_session=None) -> None:
    """Persist an intermediate/tool row only while the same turn still owns its session."""
    if uuid.UUID(str(message.session_id)) != turn.session_id:
        raise SessionError("A turn message must belong to its owning session.")
    session = await _validate_live_turn(db, turn)
    db.add(message)
    if update_session is not None:
        update_session(session)
    await db.flush()
    await db.commit()


async def complete_turn(
    db,
    turn: TrackedTurn,
    assistant_message,
    *,
    update_session=None,
) -> None:
    """Commit the exact final answer, completion lineage, and marker clear atomically."""
    from db.models import EngineChatTurnCompletion

    if (
        uuid.UUID(str(assistant_message.session_id)) != turn.session_id
        or assistant_message.role != "assistant"
    ):
        raise SessionError("A turn can only complete with an assistant message in its owning session.")
    metadata = dict(getattr(assistant_message, "metadata_json", None) or {})
    if metadata.get("turn_id") != str(turn.turn_id) or metadata.get("turn_phase") != "final":
        raise SessionError("The final assistant message is not bound to this turn.")
    session = await _validate_live_turn(db, turn)
    if update_session is not None:
        update_session(session)
    db.add(assistant_message)
    await db.flush()
    db.add(EngineChatTurnCompletion(
        session_id=turn.session_id,
        turn_id=turn.turn_id,
        assistant_message_id=assistant_message.id,
    ))
    session.active_turns = {}
    if (metadata.get("turn_completion") or {}).get("finish_reason") == UNANSWERED:
        from aria_engine.orchestration import take_back

        await take_back(db, turn.turn_id)
    await db.commit()
    lifecycle = _lifecycle.get()
    if lifecycle is not None and lifecycle.turn == turn:
        lifecycle.completed = True


async def settle_turn(db_factory, session_id: uuid.UUID, turn_id: uuid.UUID, said: str | None = None) -> bool:
    """Close a turn that no longer runs, so that its session takes the next message.

    The turn gets a final message that says it was interrupted; the work an agent handed on is closed
    as failed. Nothing is run again and nothing is said about what a provider or a tool still did.
    False when the turn was already closed. ``said``: the known reason, in place of "interrupted".
    """
    from db.models import (
        EngineChatMessage,
        EngineChatSession,
        EngineChatTurnCompletion,
        EngineChatTurnOrigin,
    )

    TicketQueueEntry = _require_queue_schema()
    sid, tid = uuid.UUID(str(session_id)), uuid.UUID(str(turn_id))
    async with db_factory() as db:
        await ensure_read_committed(db)
        reserved = (
            TicketQueueEntry.entry_kind == "chat",
            TicketQueueEntry.session_id == sid,
            TicketQueueEntry.reserved_turn_id == tid,
        )
        parent_id = await db.scalar(
            select(EngineChatSession.id)
            .join(TicketQueueEntry, TicketQueueEntry.queued_by_session == EngineChatSession.id)
            .where(*reserved)
        )
        if await db.scalar(select(EngineChatSession.id).where(EngineChatSession.id == sid)) is None:
            return False  # erased with its private chat
        locked = await _lock_sessions(db, {sid, *([parent_id] if parent_id else [])})
        session = locked[sid]
        if str(tid) not in _active_turns(session):
            await db.rollback()
            return False
        now = datetime.now(timezone.utc)
        from aria_engine import orchestration

        stopped = _active_turns(session)[str(tid)] == orchestration.STOPPED
        origin = (await db.execute(
            select(EngineChatTurnOrigin).where(
                EngineChatTurnOrigin.session_id == sid, EngineChatTurnOrigin.turn_id == tid,
            )
        )).scalar_one_or_none()
        completed = await db.scalar(
            select(EngineChatTurnCompletion.turn_id).where(
                EngineChatTurnCompletion.session_id == sid, EngineChatTurnCompletion.turn_id == tid,
            )
        )
        if origin is not None and completed is None:
            answer = EngineChatMessage(
                id=uuid.uuid4(), session_id=sid, role="assistant", created_at=now,
                content=STOPPED_ANSWER if stopped else said or INTERRUPTED_ANSWER,
                metadata_json={
                    "turn_id": str(tid), "turn_phase": "final", "turn_resolution": INTERRUPTED,
                    # what a client that sends the same message again is shown
                    "turn_completion": {"finish_reason": (orchestration.STOPPED if stopped else UNANSWERED if said else INTERRUPTED),
                                        "user_message_id": str(origin.user_message_id)},
                },
            )
            db.add(answer)
            await db.flush()
            db.add(EngineChatTurnCompletion(session_id=sid, turn_id=tid, assistant_message_id=answer.id))
            session.message_count = (session.message_count or 0) + 1
        entry = (await db.execute(
            select(TicketQueueEntry).where(*reserved)
            .with_for_update().execution_options(populate_existing=True)
        )).scalar_one_or_none()
        if entry is not None and completed is None and entry.state in ("claimed", "unknown"):
            adopted = entry.reservation_adopted_at is not None
            entry.state = "closed" if adopted else "not_started"
            entry.reason = None if adopted else NOT_STARTED_WORK
            entry.work_result = {
                "status": "failed", "content": "", "content_truncated": False, "artifacts": [],
                "artifacts_truncated": False,
                "error": STOPPED_WORK if stopped else said if said and adopted else INTERRUPTED_WORK if adopted else NOT_STARTED_WORK,
                "error_truncated": False,
            }
            entry.ended_at = now
        session.active_turns = {}
        for row in locked.values():
            row.updated_at = now
        if completed is None:
            await orchestration.take_back(db, tid)
        await db.commit()
        return True


async def settle_abandoned_turns(db_factory, *, quiet_seconds: float = 0) -> int:
    """Close the turns nobody runs any more: the process stopped, or closing them failed the first time.

    Only for the process that runs the turns. Work a worker holds a valid lease on is left to it: its
    turn may be about to start. ``quiet_seconds`` leaves sessions alone that changed since, for
    a deployment with more than one such process.
    """
    from aria_engine.turns_in_progress import is_running
    from db.models import EngineChatSession

    TicketQueueEntry = _require_queue_schema()
    now = datetime.now(timezone.utc)
    leased = select(TicketQueueEntry.session_id).where(
        TicketQueueEntry.entry_kind == "chat", TicketQueueEntry.state == "claimed",
        TicketQueueEntry.session_id.is_not(None), TicketQueueEntry.lease_expires_at >= now,
    )
    async with db_factory() as db:
        rows = (await db.execute(
            select(EngineChatSession.id, EngineChatSession.active_turns).where(
                EngineChatSession.active_turns != {},
                EngineChatSession.id.not_in(leased),
                EngineChatSession.updated_at <= now - timedelta(seconds=quiet_seconds),
            )
        )).all()
    settled = 0
    for session_id, turns in rows:
        for turn_id in turns if isinstance(turns, dict) else ():
            if is_running(session_id):
                continue
            try:
                settled += await settle_turn(db_factory, session_id, turn_id)
            except Exception:
                logger.exception("Could not close the abandoned turn of session %s", session_id)
    return settled


def reset_identity_after_turn(function):
    """Reset signed turn identity and close an unfinished turn on all exits."""
    @functools.wraps(function)
    async def wrapped(self, *args, **kwargs):
        token = _lifecycle.set(None)
        try:
            return await function(self, *args, **kwargs)
        finally:
            lifecycle = _lifecycle.get()
            try:
                if lifecycle is not None and lifecycle.started and not lifecycle.completed:
                    await asyncio.shield(settle_turn(
                        self._db_factory, lifecycle.turn.session_id, lifecycle.turn.turn_id,
                        *([lifecycle.said] if lifecycle.said else []),
                    ))
            except Exception:
                logger.exception("Could not close an unfinished turn; settle_abandoned_turns tries again")
            finally:
                from aria_skills.turn_identity import reset_turn_id

                if lifecycle is not None and lifecycle.identity_token is not None:
                    reset_turn_id(lifecycle.identity_token)
                _lifecycle.reset(token)
    return wrapped
