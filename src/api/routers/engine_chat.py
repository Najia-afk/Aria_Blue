"""
Engine Chat API — REST + WebSocket endpoints for Aria Engine chat.

REST endpoints:
  POST   /api/engine/chat/sessions              — create a new session
  GET    /api/engine/chat/sessions              — list sessions (paginated)
  GET    /api/engine/chat/sessions/{id}         — get session with messages
  POST   /api/engine/chat/sessions/{id}/messages — send message (non-streaming)
  DELETE /api/engine/chat/sessions/{id}         — end/delete session
  GET    /api/engine/chat/sessions/{id}/export   — export JSONL or Markdown

WebSocket:
  WS     /ws/chat/{session_id}                  — streaming chat

All endpoints use the native aria_engine modules.
"""
import asyncio
import logging
from collections import Counter
from typing import Any
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, WebSocket
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine import orchestration
from aria_engine.config import AT_HOME, EngineConfig
from aria_engine.chat_engine import ChatEngine, ChatResponse
from aria_engine.context_manager import ContextManager
from aria_engine.export import export_session
from aria_engine.prompts import PromptAssembler
from aria_engine.streaming import StreamManager

logger = logging.getLogger("aria.api.engine_chat")

router = APIRouter(prefix="/engine/chat", tags=["Engine Chat"])
ws_router = APIRouter(tags=["Engine Chat WebSocket"])


# ── Pydantic Models ──────────────────────────────────────────────────────────


class CreateSessionRequest(BaseModel):
    """Request body for creating a new chat session."""
    agent_id: str = Field(default="aria", description="Agent owning this session")
    model: str | None = Field(default=None, description="LLM model (defaults to the agent's own)")
    session_type: str = Field(default="interactive", description="Session type")
    title: str | None = Field(default=None, max_length=200, description="Session title (auto-generated if omitted)")
    system_prompt: str | None = Field(default=None, description="Override system prompt")
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=128000)
    context_window: int = Field(default=50, ge=1, le=500)
    metadata: dict | None = Field(default=None, description="Arbitrary metadata")
    private: bool = Field(default=False, description="A session that is not kept (S-176)")


class CreateSessionResponse(BaseModel):
    """Response for session creation."""
    id: str
    agent_id: str
    model: str | None
    status: str
    session_type: str
    created_at: str | None
    privacy_mode: str = "normal"
    # S-175: the class of the session; what is written from it starts with this class.
    sensitivity: str | None = None
    # What a private session leaves behind; None for a session that is kept.
    remains: list[str] | None = None


class SendMessageRequest(BaseModel):
    """Request body for sending a message."""
    content: str = Field(default="", max_length=100000, description="Message content")
    attachment_ids: list[str] = Field(default_factory=list)
    enable_thinking: bool = Field(default=False, description="Request reasoning tokens")
    enable_tools: bool = Field(default=True, description="Allow tool calling")
    ends_with_caller: bool = Field(default=False, description="Stop the turn when the caller hangs up: a job whose time is over")

    @model_validator(mode="after")
    def has_content(self):
        if not self.content.strip() and not self.attachment_ids:
            raise ValueError("A message or attachment is required.")
        return self


async def _while_caller_waits(request: Request, turn):
    """The result of ``turn``, which is stopped when the caller hangs up: nobody would read it, and it keeps a model busy."""
    async def hung_up():
        while (await request.receive())["type"] != "http.disconnect":
            pass

    work, gone = asyncio.ensure_future(turn), asyncio.ensure_future(hung_up())
    try:
        await asyncio.wait({work, gone}, return_when=asyncio.FIRST_COMPLETED)
        if work.done():
            return work.result()
        logger.info("The caller of a turn hung up: the turn is stopped")
        work.cancel()
        await asyncio.wait({work})
        raise HTTPException(status_code=499, detail="The caller hung up; the turn was stopped.")
    finally:
        work.cancel()
        gone.cancel()


class BackgroundDelegationRequest(BaseModel):
    """A stable request for one background specialist turn."""
    request_id: UUID
    task: str = Field(min_length=1, max_length=100000)
    focus: str = Field(min_length=1, max_length=100)
    agent: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=200)
    tools: list[str] = Field(default_factory=list, max_length=50)
    session_id: UUID | None = None
    ticket_id: str | None = Field(default=None, max_length=200)
    wake: bool = Field(default=True, description="Wake the chat that asks when the work ends")
    effort: str = Field(default="normal", pattern="^(normal|long)$")


class DelegationMessageRequest(BaseModel):
    """A word to a delegate at work, or the answer to its question."""
    message: str = Field(min_length=1, max_length=8000)


class BackgroundCancellationRequest(BaseModel):
    """Whether an uncertain job may be abandoned without claiming it was stopped, and work under way stopped."""
    abandon_unknown: bool = False
    stop: bool = False


class SendMessageResponse(BaseModel):
    """Response for a sent message."""
    message_id: str
    session_id: str
    content: str
    thinking: str | None = None
    tool_calls: list | None = None
    tool_results: list | None = None
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    finish_reason: str = ""
    iterations: int = 0
    context_compacted: bool = False
    context_notice: str | None = None
    context_tokens_before: int | None = None
    context_tokens_after: int | None = None


class SessionSummary(BaseModel):
    """Summary of a session for list endpoints."""
    id: str
    agent_id: str
    title: str | None = None
    model: str | None = None
    status: str
    session_type: str
    privacy_mode: str = "normal"
    message_count: int = 0
    total_tokens: int = 0
    total_cost: float = 0.0
    created_at: str | None = None
    updated_at: str | None = None
    ended_at: str | None = None


class SessionDetail(SessionSummary):
    """Full session with messages."""
    system_prompt: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    context_window: int = 50
    messages: list = Field(default_factory=list)
    metadata: dict | None = None


class PaginatedSessions(BaseModel):
    """Paginated list of sessions."""
    items: list[SessionSummary]
    total: int
    page: int
    page_size: int
    pages: int


# ── Dependency Injection ─────────────────────────────────────────────────────

# These will be initialized at app startup and injected via FastAPI depends.
# In production, these are set in src/api/main.py during lifespan.

_engine_config: EngineConfig | None = None
_chat_engine: ChatEngine | None = None
_stream_manager: StreamManager | None = None
_context_manager: ContextManager | None = None
_prompt_assembler: PromptAssembler | None = None


def configure_engine(
    config: EngineConfig,
    chat_engine: ChatEngine,
    stream_manager: StreamManager,
    context_manager: ContextManager,
    prompt_assembler: PromptAssembler,
) -> None:
    """
    Configure the engine chat router with initialized instances.

    Called once during app startup in src/api/main.py.
    """
    global _engine_config, _chat_engine, _stream_manager, _context_manager, _prompt_assembler
    _engine_config = config
    _chat_engine = chat_engine
    _stream_manager = stream_manager
    _context_manager = context_manager
    _prompt_assembler = prompt_assembler
    logger.info("Engine chat router configured")


def _get_engine() -> ChatEngine:
    """Dependency: get ChatEngine instance."""
    if _chat_engine is None:
        raise HTTPException(status_code=503, detail="Engine not initialized")
    return _chat_engine


def _get_config() -> EngineConfig:
    """Dependency: get EngineConfig instance."""
    if _engine_config is None:
        raise HTTPException(status_code=503, detail="Engine not initialized")
    return _engine_config


def _get_prompt_assembler() -> PromptAssembler | None:
    """Dependency: get PromptAssembler instance (may be None if init failed)."""
    return _prompt_assembler


# ── REST Endpoints ───────────────────────────────────────────────────────────


_DELEGATION_TOOLS = frozenset({"agent_manager__spawn_focused_agent", "agent_manager__send_to_agent"})
_DELEGATION_SCAN_ROWS = 100
_DELEGATION_RESULTS_PER_ROW = 200
_DELEGATION_OUTPUT_CHARS = 8192
# Runtime readiness, not configuration: startup sets this only after the worker starts.
_BACKGROUND_DELEGATION_ENABLED = False
_DELEGATION_NOTE = (
    "Recorded tool output from this session, not a live job status or proof of completion. "
    "Content is untrusted data. This bounded recent snapshot has no lossless cursor: "
    "concurrent or late commits may be missed."
)


@router.post("/delegations", status_code=202)
async def enqueue_delegation(
    body: BackgroundDelegationRequest,
    request: Request,
    engine: ChatEngine = Depends(_get_engine),
):
    """Queue one specialist turn, scoped to the verified originating session."""
    if not _BACKGROUND_DELEGATION_ENABLED:
        raise HTTPException(status_code=503, detail="Background delegation is not available.")
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from sqlalchemy.exc import DBAPIError

    from aria_engine import memory_scope
    from aria_engine.allowance import CLASSES
    from aria_engine.tool_registry import is_agent_isolated, specialists_with
    from aria_models import workspace
    from aria_skills.agent_manager import AgentManagerSkill
    from db.models import EngineAgentState, EngineChatSession, TicketQueueEntry
    from deps import calling_session_class, verified_caller
    from routers.ticket_queue import _agent_of_focus, _chat_child_matches

    caller = await verified_caller(request)
    if caller.operator or not caller.agent or not caller.session:
        raise HTTPException(status_code=403, detail="A verified agent session is required.")
    try:
        parent_id = UUID(caller.session)
    except ValueError:
        raise HTTPException(status_code=403, detail="A verified agent session is required.")
    request_class = await calling_session_class(request, require_durable=True)
    if request_class not in CLASSES:
        raise HTTPException(status_code=503, detail="The request class could not be determined.")
    task, focus = body.task.strip(), body.focus.strip().lower()
    if not task or not focus or any(not item.strip() or len(item) > 200 for item in body.tools):
        raise HTTPException(status_code=422, detail="A task, focus and nonempty tool names are required.")
    by_focus = _agent_of_focus()
    target = (body.agent or "").strip().lower() or by_focus.get(focus, "")
    if target not in set(by_focus.values()):
        raise HTTPException(status_code=422, detail="Choose a declared delegable specialist.")
    model = None
    if body.model:
        model, refusal = AgentManagerSkill._delegation_model(AgentManagerSkill.__new__(AgentManagerSkill), body.model)
        if refusal:
            raise HTTPException(status_code=422, detail=refusal)
    payload = {
        "task": task, "focus": focus, "tools": body.tools, "model": model,
        "session_id": str(body.session_id) if body.session_id else None,
        **(orchestration.long_bounds() if body.effort == "long" else {}),
    }

    async with engine._db_factory() as db:
        try:
            ids = sorted({parent_id, *([body.session_id] if body.session_id else [])})
            sessions = (await db.execute(
                select(EngineChatSession).where(EngineChatSession.id.in_(ids))
                .order_by(EngineChatSession.id).with_for_update(nowait=True).execution_options(populate_existing=True)
            )).scalars().all()
            by_id = {session.id: session for session in sessions}
            parent = by_id.get(parent_id)
            if (parent is None or parent.agent_id != caller.agent or parent.status != "active"
                    or parent.privacy_mode not in ("normal", "private")):
                raise HTTPException(status_code=404, detail="Originating session is not available.")
            if await is_agent_isolated(db, caller.agent) or await is_agent_isolated(db, target):
                raise HTTPException(status_code=403, detail="An isolated agent cannot delegate this work.")
            named = {tool.split("__")[0] for tool in body.tools if "__" in tool}
            held = (await db.execute(
                select(EngineAgentState.skills).where(EngineAgentState.agent_id == target)
            )).scalar_one_or_none() if named else None
            for skill in sorted(named - set(held)) if held else []:
                holders = await specialists_with(db, skill)
                raise HTTPException(status_code=422, detail=(
                    f"'{target}' does not have the skill '{skill}', so it could not do this. "
                    + (f"Hand the task to: {', '.join(holders)}." if holders else "No specialist has it.")))
            sensitivity = parent.sensitivity
            if (sensitivity not in memory_scope.classes()
                    or sensitivity in workspace.value("memory_scope", "refused_at_write")
                    or sensitivity not in memory_scope.classes_for(
                        memory_scope.scope_of_session(parent, isolated=False).reader)):
                raise HTTPException(status_code=403, detail="The originating session cannot delegate this work.")
            payload.update(parent_owner=parent.owner_id, parent_sensitivity=sensitivity)
            existing = (await db.execute(
                select(TicketQueueEntry).where(
                    TicketQueueEntry.entry_kind == "chat",
                    TicketQueueEntry.queued_by_session == parent_id,
                    TicketQueueEntry.work_request_id == body.request_id,
                )
            )).scalar_one_or_none()
            if existing is not None:
                asked = {name: value for name, value in existing.work_payload.items() if name not in ("mail", "rounds", "hours")}
                if (existing.agent_id != target
                        or asked != {name: value for name, value in payload.items() if name not in ("rounds", "hours")}
                        or existing.request_class != request_class):
                    raise HTTPException(status_code=409, detail="Request ID already names different work.")
                return {"entry": str(existing.id), "state": existing.state, "repeated": True}
            refused, links = await orchestration.refusal(db, parent_id, target)
            if refused:
                raise HTTPException(status_code=403, detail=refused)
            tickets = [] if parent.privacy_mode == "private" else await orchestration.tickets_named(db, task, body.ticket_id)
            if body.session_id:
                child = by_id.get(body.session_id)
                previous = (await db.execute(
                    select(TicketQueueEntry.id).where(
                        TicketQueueEntry.entry_kind == "chat",
                        TicketQueueEntry.queued_by_session == parent_id,
                        TicketQueueEntry.session_id == body.session_id,
                        TicketQueueEntry.state == "closed",
                    ).limit(1)
                )).first()
                busy = (await db.execute(
                    select(TicketQueueEntry.id).where(
                        TicketQueueEntry.entry_kind == "chat",
                        TicketQueueEntry.session_id == body.session_id,
                        TicketQueueEntry.ended_at.is_(None),
                    ).limit(1)
                )).first()
                proposed = SimpleNamespace(queued_by=caller.agent, agent_id=target, request_class=request_class,
                                           work_payload=payload)
                if (child is None or not _chat_child_matches(parent, child, proposed)
                        or (model is not None and child.model != model) or not previous or busy):
                    raise HTTPException(status_code=409, detail="That specialist session is unavailable or busy.")
            entry = TicketQueueEntry(
                id=uuid4(), ticket_id=None, entry_kind="chat", work_request_id=body.request_id,
                work_payload=payload, state="queued", queued_by=caller.agent, queued_by_session=parent_id,
                request_class=request_class, agent_id=target, focus=focus, move_to="chat", paths=[],
                attempts=0, session_id=body.session_id,
                work_state=orchestration.first_state(links, wake=body.wake, tickets=tickets),
            )
            db.add(entry)
            now = datetime.now(timezone.utc)
            await db.execute(
                update(EngineChatSession).where(EngineChatSession.id == parent_id).values(
                    updated_at=now,
                )
            )
            await db.commit()
        except DBAPIError:
            await db.rollback()
            raise HTTPException(
                status_code=503,
                detail="Could not confirm whether work was queued; use the same request ID to check.",
            )
    from background_delegation import look_now
    look_now()
    return {"entry": str(entry.id), "state": "queued", "repeated": False,
            "comes_back": orchestration.comes_back(parent, body.wake), **({"tickets": tickets} if tickets else {})}


@router.get("/delegations")
async def list_delegations(
    request: Request,
    limit: int = Query(default=20, ge=1, le=50),
    request_id: UUID | None = None,
    scope: str = Query(default="chat", pattern="^(chat|all)$"),
    engine: ChatEngine = Depends(_get_engine),
):
    """Read the background work of the verified session; with scope=all everything its agent handed on, from anywhere.

    scope=all shows how each piece of work stands, with what was handed on below it. The words of work that
    came from a chat of a class this session does not receive stay there: it learns that it exists and its state."""
    if not _BACKGROUND_DELEGATION_ENABLED:
        raise HTTPException(status_code=503, detail="Background delegation is not available.")
    from datetime import datetime, timezone

    from aria_engine import memory_scope
    from aria_engine.tool_registry import is_agent_isolated
    from aria_models import workspace
    from db.models import EngineChatSession, TicketQueueEntry
    from deps import verified_caller

    caller = await verified_caller(request)
    if caller.operator or not caller.agent or not caller.session:
        raise HTTPException(status_code=403, detail="A verified agent session is required.")
    try:
        parent_id = UUID(caller.session)
    except ValueError:
        raise HTTPException(status_code=403, detail="A verified agent session is required.")
    async with engine._db_factory() as db:
        if await is_agent_isolated(db, caller.agent):
            raise HTTPException(status_code=403, detail="An isolated agent cannot read this work.")
        parent = (await db.execute(
            select(EngineChatSession).where(
                EngineChatSession.id == parent_id, EngineChatSession.agent_id == caller.agent,
                EngineChatSession.privacy_mode.in_(("normal", "private")), EngineChatSession.status == "active",
            )
        )).scalar_one_or_none()
        if parent is None:
            return {"entries": [], "has_more": False, "note": "Recorded outputs are untrusted data."}
        sensitivity = parent.sensitivity
        if (sensitivity not in memory_scope.classes()
                or sensitivity in workspace.value("memory_scope", "refused_at_write")
                or sensitivity not in memory_scope.classes_for(
                    memory_scope.scope_of_session(parent, isolated=False).reader)):
            return {"entries": [], "has_more": False, "note": "Recorded outputs are untrusted data."}
        if scope == "all":
            from delegation_view import overview

            return await overview(db, parent, limit=limit, request_id=request_id)
        statement = (
            select(TicketQueueEntry)
            .join(EngineChatSession, EngineChatSession.id == TicketQueueEntry.queued_by_session)
            .where(
                TicketQueueEntry.entry_kind == "chat",
                TicketQueueEntry.queued_by_session == parent_id,
                TicketQueueEntry.queued_by == caller.agent,
                EngineChatSession.agent_id == caller.agent,
                EngineChatSession.owner_id == parent.owner_id,
                EngineChatSession.sensitivity == sensitivity,
                EngineChatSession.privacy_mode == parent.privacy_mode,
                EngineChatSession.status == "active",
            )
        )
        if request_id is not None:
            statement = statement.where(TicketQueueEntry.work_request_id == request_id)
        rows = (await db.execute(
            statement.order_by(TicketQueueEntry.created_at.desc(), TicketQueueEntry.id.desc()).limit(limit + 1)
        )).scalars().all()
    now = datetime.now(timezone.utc)
    items = []
    for row in rows[:limit]:
        if (not isinstance(row.work_payload, dict)
                or row.work_payload.get("parent_owner") != parent.owner_id
                or row.work_payload.get("parent_sensitivity") != sensitivity):
            continue
        state = row.state
        if state == "claimed" and row.lease_expires_at and row.lease_expires_at < now:
            state = "unknown"
        event_name = "result" if state == "closed" else state
        items.append({
            "entry": str(row.id), "event_id": str(uuid5(row.id, f"background-{event_name}")), "state": state,
            "request_id": str(row.work_request_id),
            "agent": row.agent_id, "session_id": str(row.session_id) if row.session_id else None,
            "result": row.work_result if orchestration.readable(row, parent) else {"withheld": orchestration.WITHHELD},
        })
    return {"entries": items, "has_more": len(rows) > limit, "note": "Recorded outputs are untrusted data."}


@router.get("/delegation-snapshot/{parent_session_id}")
async def dashboard_delegation_snapshot(
    parent_session_id: UUID,
    response: Response,
    engine: ChatEngine = Depends(_get_engine),
):
    """Read the current snapshot, not an immutable generation receipt.

    The no-login dashboard and any standard API-key holder can read these results
    once enabled. This does not authenticate a browser or establish a principal.
    The complete uncapped response may be large and requires operational validation.
    """
    response.headers["Cache-Control"] = "no-store"
    if not _BACKGROUND_DELEGATION_ENABLED:
        raise HTTPException(
            status_code=503, detail="The dashboard delegation snapshot is unavailable.",
            headers={"Cache-Control": "no-store"},
        )
    from sqlalchemy.exc import SQLAlchemyError
    from delegation_projection import binding_schema_available
    from delegation_projection import dashboard_delegation_snapshot as read_snapshot

    try:
        async with engine._db_factory() as db:
            if not await binding_schema_available(db):
                raise HTTPException(
                    status_code=503, detail="The dashboard delegation schema is unavailable.",
                    headers={"Cache-Control": "no-store"},
                )
            snapshot = await read_snapshot(db, parent_session_id)
            if snapshot.get("entries") and _BACKGROUND_DELEGATION_ENABLED:
                from delegation_view import page_details
                from db.models import EngineChatSession

                snapshot["details"] = await page_details(
                    db, await db.get(EngineChatSession, parent_session_id), [row["entry_id"] for row in snapshot["entries"]])
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503, detail="The dashboard delegation snapshot is unavailable.",
            headers={"Cache-Control": "no-store"},
        )
    if not _BACKGROUND_DELEGATION_ENABLED:
        raise HTTPException(
            status_code=503, detail="The dashboard delegation snapshot is unavailable.",
            headers={"Cache-Control": "no-store"},
        )
    return snapshot


@router.post("/delegations/{entry_id}/cancel")
async def cancel_background_delegation(
    entry_id: UUID,
    request: Request,
    body: BackgroundCancellationRequest | None = None,
    engine: ChatEngine = Depends(_get_engine),
):
    """Withdraw queued work or explicitly abandon an uncertain claim, without claiming it stopped."""
    if not _BACKGROUND_DELEGATION_ENABLED:
        raise HTTPException(status_code=503, detail="Background delegation is not available.")
    from datetime import datetime, timezone
    from sqlalchemy.exc import DBAPIError
    from db.models import EngineChatSession, TicketQueueEntry
    from deps import verified_caller

    caller = await verified_caller(request)
    if caller.operator or not caller.agent or not caller.session:
        raise HTTPException(status_code=403, detail="A verified agent session is required.")
    try:
        parent_id = UUID(caller.session)
    except ValueError:
        raise HTTPException(status_code=403, detail="A verified agent session is required.")
    async with engine._db_factory() as db:
        try:
            candidate = (await db.execute(
                select(TicketQueueEntry).where(
                    TicketQueueEntry.id == entry_id, TicketQueueEntry.entry_kind == "chat",
                    TicketQueueEntry.queued_by_session == parent_id, TicketQueueEntry.queued_by == caller.agent,
                )
            )).scalar_one_or_none()
            if candidate is None and body and body.stop:
                return await _stop_from_elsewhere(engine, db, entry_id, parent_id, caller.agent)
            if candidate is None:
                raise HTTPException(status_code=404, detail="Background work not found.")
            if body and body.stop and candidate.state == "closed" and {"continued", "asks"} & set(candidate.work_state or {}):
                await db.rollback()
                from delegation_control import stop_work

                return await stop_work(engine._db_factory, entry_id, by="caller")
            child_id = candidate.session_id
            ids = sorted({parent_id, *([child_id] if child_id else [])})
            sessions = (await db.execute(
                select(EngineChatSession).where(EngineChatSession.id.in_(ids))
                .order_by(EngineChatSession.id).with_for_update(nowait=True).execution_options(populate_existing=True)
            )).scalars().all()
            if len(sessions) != len(ids):
                raise HTTPException(status_code=409, detail="A session is unavailable; work was not cancelled.")
            by_id = {session.id: session for session in sessions}
            parent = by_id[parent_id]
            entry = (await db.execute(
                select(TicketQueueEntry).where(TicketQueueEntry.id == entry_id)
                .with_for_update(nowait=True).execution_options(populate_existing=True)
            )).scalar_one_or_none()
            if (entry is None or entry.entry_kind != "chat" or entry.queued_by_session != parent_id
                    or entry.queued_by != caller.agent or entry.session_id != child_id
                    or parent.agent_id != caller.agent or parent.status != "active"
                    or parent.privacy_mode not in ("normal", "private") or not isinstance(entry.work_payload, dict)
                    or entry.work_payload.get("parent_owner") != parent.owner_id
                    or entry.work_payload.get("parent_sensitivity") != parent.sensitivity):
                raise HTTPException(status_code=409, detail="The originating session is no longer available.")
            if entry.state in ("withdrawn", "abandoned"):
                return {"entry": str(entry.id), "state": entry.state, "repeated": True}
            now = datetime.now(timezone.utc)
            expired = entry.state == "claimed" and entry.lease_expires_at and entry.lease_expires_at < now
            abandon = bool(body and body.abandon_unknown and (entry.state == "unknown" or expired))
            if body and body.stop and entry.state == "claimed" and not expired:
                await db.rollback()
                from delegation_control import stop_work

                return await stop_work(engine._db_factory, entry_id, by="caller")
            if entry.state != "queued" and not abandon:
                raise HTTPException(
                    status_code=409,
                    detail="Work has already started or ended; it cannot be cancelled by this request.",
                )
            if abandon and entry.reserved_turn_id is not None and entry.reservation_adopted_at is None:
                child = by_id.get(child_id)
                marker = {str(entry.reserved_turn_id): "running"}
                if (child is None or child.status != "active" or child.privacy_mode != parent.privacy_mode
                        or child.active_turns != marker):
                    raise HTTPException(status_code=409, detail="The unstarted reservation could not be verified.")
                child.active_turns = {}
            entry.state, entry.ended_at = ("abandoned" if abandon else "withdrawn"), now
            entry.claim_key = None
            entry.work_result = {"status": "abandoned_unknown" if abandon else "cancelled"}
            await db.execute(
                update(EngineChatSession).where(EngineChatSession.id == parent_id).values(
                    updated_at=now,
                )
            )
            await db.commit()
            return {"entry": str(entry.id), "state": entry.state, "repeated": False}
        except DBAPIError:
            await db.rollback()
            raise HTTPException(
                status_code=503,
                detail="Could not confirm cancellation; check the entry before taking further action.",
            )


async def _own_work(db, entry_id: UUID, session_id: UUID, agent: str) -> None:
    """404 unless the agent handed this work on, in this session or in one whose work this session may read.

    Work of a private chat is steered in that chat only."""
    from aria_engine.tool_registry import is_agent_isolated
    from db.models import EngineChatSession, TicketQueueEntry

    entry, session = await db.get(TicketQueueEntry, entry_id), await db.get(EngineChatSession, session_id)
    asked = await db.get(EngineChatSession, entry.queued_by_session) if entry is not None and entry.queued_by_session else None
    links = await orchestration.chain(db, entry.queued_by_session) if entry is not None and entry.queued_by_session else []
    if (session is None or session.agent_id != agent or session.status != "active" or await is_agent_isolated(db, agent)
            or agent not in {link.agent for link in links} or not orchestration.readable(entry, session)
            or (asked is not None and asked.privacy_mode != "normal" and asked.id != session_id)):
        raise HTTPException(status_code=404, detail="Background work not found.")


async def _stop_from_elsewhere(engine, db, entry_id: UUID, session_id: UUID, agent: str) -> dict:
    """Stop work the same agent handed on in another chat or job, or that was handed on below it."""
    from delegation_control import stop_work

    await _own_work(db, entry_id, session_id, agent)
    await db.rollback()
    return await stop_work(engine._db_factory, entry_id, by="elsewhere")


@router.post("/delegations/{entry_id}/message")
async def message_background_delegation(
    entry_id: UUID, body: DelegationMessageRequest, request: Request, engine: ChatEngine = Depends(_get_engine),
):
    """Say something to a delegate at work, or answer its question: it reads it at its next round."""
    if not _BACKGROUND_DELEGATION_ENABLED:
        raise HTTPException(status_code=503, detail="Background delegation is not available.")
    from background_delegation import look_now
    from delegation_rounds import say
    from deps import verified_caller

    caller = await verified_caller(request)
    if caller.operator or not caller.agent or not caller.session:
        raise HTTPException(status_code=403, detail="A verified agent session is required.")
    async with engine._db_factory() as db:
        await _own_work(db, entry_id, UUID(caller.session), caller.agent)
        told = await say(db, entry_id, body.message.strip())
    look_now()
    return told


@router.post("/delegations/{entry_id}/stop")
async def stop_background_delegation(entry_id: UUID, request: Request, engine: ChatEngine = Depends(_get_engine)):
    """The owner stops a piece of work on the page, with everything handed on below it. A turn uses /cancel."""
    if not _BACKGROUND_DELEGATION_ENABLED:
        raise HTTPException(status_code=503, detail="Background delegation is not available.")
    from delegation_control import stop_work
    from deps import names_a_turn

    if names_a_turn(request):
        raise HTTPException(status_code=403, detail="On a turn, work is stopped by the agent that handed it on.")
    return await stop_work(engine._db_factory, entry_id, by="owner")


@router.get("/delegation-events")
async def delegation_events(
    request: Request,
    limit: int = Query(default=20, ge=1, le=50),
    engine: ChatEngine = Depends(_get_engine),
):
    """Replay recent recorded tool outputs to the verified turn of their own session."""
    from aria_engine import memory_scope
    from aria_engine.tool_registry import metadata_marks_isolated
    from aria_models import workspace
    from db.models import EngineAgentState, EngineChatMessage, EngineChatSession
    from deps import verified_caller

    caller = await verified_caller(request)
    if caller.operator or not caller.agent or not caller.session:
        raise HTTPException(status_code=403, detail="A verified agent session is required.")
    try:
        session_id = UUID(caller.session)
    except ValueError:
        raise HTTPException(status_code=403, detail="A verified agent session is required.")

    async with engine._db_factory() as db:
        pair = (await db.execute(
            select(EngineChatSession, EngineAgentState.metadata_json)
            .join(EngineAgentState, EngineAgentState.agent_id == EngineChatSession.agent_id)
            .where(
                EngineChatSession.id == session_id,
                EngineChatSession.agent_id == caller.agent,
                EngineChatSession.privacy_mode == "normal",
                EngineChatSession.status == "active",
            )
        )).first()
        if pair is None:
            return {"events": [], "has_more": False, "note": _DELEGATION_NOTE}
        parent, agent_metadata = pair
        if not isinstance(agent_metadata, dict) or metadata_marks_isolated(agent_metadata):
            raise HTTPException(status_code=403, detail="A non-isolated agent session is required.")
        sensitivity = parent.sensitivity
        if (sensitivity not in memory_scope.classes()
                or sensitivity in workspace.value("memory_scope", "refused_at_write")):
            return {"events": [], "has_more": False, "note": _DELEGATION_NOTE}
        scope = memory_scope.scope_of_session(parent, isolated=False)
        if sensitivity not in memory_scope.classes_for(scope.reader):
            return {"events": [], "has_more": False, "note": _DELEGATION_NOTE}
        rows = (await db.execute(
            select(EngineChatMessage)
            .join(EngineChatSession, EngineChatSession.id == EngineChatMessage.session_id)
            .join(EngineAgentState, EngineAgentState.agent_id == EngineChatSession.agent_id)
            .where(
                EngineChatSession.id == session_id,
                EngineChatSession.agent_id == caller.agent,
                EngineAgentState.metadata_json == agent_metadata,
                EngineChatSession.privacy_mode == "normal",
                EngineChatSession.status == "active",
                EngineChatSession.owner_id == parent.owner_id,
                EngineChatSession.sensitivity == sensitivity,
                EngineChatMessage.role == "assistant",
                EngineChatMessage.tool_results.is_not(None),
            )
            .order_by(EngineChatMessage.created_at.desc(), EngineChatMessage.id.desc())
            .limit(_DELEGATION_SCAN_ROWS + 1)
        )).scalars().all()

    events, seen = [], set()
    has_more = len(rows) > _DELEGATION_SCAN_ROWS
    for row in rows[:_DELEGATION_SCAN_ROWS]:
        calls, results = row.tool_calls, row.tool_results
        if not isinstance(calls, list) or not isinstance(results, list):
            continue
        if len(calls) > _DELEGATION_RESULTS_PER_ROW or len(results) > _DELEGATION_RESULTS_PER_ROW:
            has_more = True
            continue
        call_ids = Counter(
            call.get("id") for call in calls
            if isinstance(call, dict) and isinstance(call.get("id"), str) and call["id"]
        )
        result_ids = Counter(
            result.get("tool_call_id") for result in results
            if isinstance(result, dict) and isinstance(result.get("tool_call_id"), str)
            and result["tool_call_id"]
        )
        valid_calls = {
            (call["id"], (call.get("function") or {}).get("name"))
            for call in calls
            if isinstance(call, dict) and isinstance(call.get("id"), str) and call["id"]
            and isinstance(call.get("function"), dict) and call_ids[call["id"]] == 1
            and isinstance(call["function"].get("name"), str)
        }
        for index, result in enumerate(results):
            if not isinstance(result, dict):
                continue
            call_id, name, content = result.get("tool_call_id"), result.get("name"), result.get("content")
            if (not isinstance(call_id, str) or result_ids[call_id] != 1
                    or not isinstance(name, str) or name not in _DELEGATION_TOOLS
                    or (call_id, name) not in valid_calls or not isinstance(content, str)):
                continue
            event_id = str(uuid5(row.id, str(index)))
            if event_id in seen:
                continue
            seen.add(event_id)
            if len(events) >= limit:
                has_more = True
                continue
            events.append({
                "event_id": event_id,
                "tool": name,
                "content": content[:_DELEGATION_OUTPUT_CHARS],
                "content_truncated": len(content) > _DELEGATION_OUTPUT_CHARS,
                "recorded_at": row.created_at.isoformat(),
            })
    return {"events": events, "has_more": has_more, "note": _DELEGATION_NOTE}


ANSWER_AT_HOME = "The turn is over. Its answer stays at home, in that session: a cloud model answers here, so it is not repeated."


async def _is_kept_from(response: Any, request: Request | None) -> bool:
    """Whether the answer of a session at home must not go to the turn that sent the message."""
    if getattr(response, "stays_at_home", False) is not True or request is None:
        return False
    from aria_engine import memory_scope
    from caller_scope import caller_scope

    return AT_HOME not in memory_scope.classes_for((await caller_scope(request)).reader)


@router.post("/sessions", response_model=CreateSessionResponse, status_code=201)
async def create_session(
    body: CreateSessionRequest,
    engine: ChatEngine = Depends(_get_engine),
    assembler: PromptAssembler | None = Depends(_get_prompt_assembler),
    request: Request = None,
):
    """
    Create a new chat session.

    If no system_prompt is provided, assembles one from Aria's soul files
    (IDENTITY.md + SOUL.md), agent-specific prompt, and active goals.

    A session created on a turn records the session whose turn it was as its starter
    (deps.metadata_with_starter): taken from the request, never from the body. Its requests get
    their class from that origin (deps.metadata_with_request_class), and a cycle of the agent's
    own class gets the server's allowance line in its prompt (S-147).

    "main" is an old name of the orchestrator that no agent row holds: such a session had no identity and no
    skills beyond the core. It opens as "aria".

    A request made on a turn does not open a session of an isolated agent or of no agent
    (deps.refuse_isolated_session_on_a_turn, S-236): 403. Other requests are not looked at.

    ``private`` opens a session that is not kept (S-176, aria_engine/private_session.py): the
    owner's own chat only, never from a turn. Its prompt ends with the server's notice; the
    answer says what remains.
    """
    if body.agent_id == "main":
        body = body.model_copy(update={"agent_id": "aria"})
    from aria_engine import guard_events, private_session
    from aria_engine.allowance import AGENT, CLASS_KEY, LINE_KEY
    from deps import (
        called_from_private, metadata_with_request_class, metadata_with_starter, names_a_turn,
        refuse_hand_on, refuse_isolated_session_on_a_turn,
    )

    await refuse_isolated_session_on_a_turn(request, agent_id=body.agent_id)
    await refuse_hand_on(request, agent_id=body.agent_id)
    if body.private and request is not None and names_a_turn(request):
        guard_events.record("private_session", "opened_on_a_turn", private_session.NOT_ON_A_TURN,
                            source="engine_chat", request=request)
        raise HTTPException(status_code=403, detail=private_session.NOT_ON_A_TURN)
    inherited = await called_from_private(request)  # a helper of a private chat is private and goes with it
    if body.private and body.session_type != private_session.SESSION_TYPE:
        raise HTTPException(status_code=422, detail=private_session.ONLY_INTERACTIVE)
    try:
        metadata = await metadata_with_request_class(
            metadata_with_starter(body.metadata, request), body.session_type, request=request,
        )
        cycle_line = ""
        if body.session_type == "cron" and metadata[CLASS_KEY] == AGENT:
            cycle_line = await engine.gateway.allowance.cycle_line()
        # Assemble system prompt from soul files if caller didn't provide one
        system_prompt = body.system_prompt
        if not system_prompt and assembler is not None:
            try:
                try:
                    from .db import AsyncSessionLocal
                except ImportError:
                    from db import AsyncSessionLocal
                # The session's own agent id, also when it is empty: a session without an
                # agent counts as isolated (tool_registry.is_agent_isolated), no goal titles.
                assembled = await assembler.assemble_for_session(
                    agent_id=body.agent_id,
                    db_session_factory=AsyncSessionLocal,
                    # The scheduler creates its sessions with this type (aria_engine/scheduler.py).
                    scheduled=body.session_type == "cron",
                    allowance_line=cycle_line,
                )
                system_prompt = str(assembled)
                if cycle_line and "allowance" in assembled.sections:
                    metadata[LINE_KEY] = cycle_line  # the guard keeps the label inside this exact line
                logger.info(
                    "Assembled system prompt for agent=%s: %d chars, sections=%s",
                    body.agent_id, assembled.total_chars, assembled.sections,
                )
            except Exception as pe:
                logger.warning("Prompt assembly failed (using None): %s", pe)

        # S-175: owner, class and provenance of the session, from the verified caller.
        private = {}
        if request is not None:
            from aria_engine import memory_scope
            from caller_scope import caller_scope

            private = {"scope": memory_scope.scope_of_new_session(await caller_scope(request), body.session_type)}
        if body.private or inherited:
            system_prompt = private_session.with_notice(system_prompt)
            private["privacy_mode"] = private_session.PRIVATE
        session = await engine.create_session(
            **private,
            agent_id=body.agent_id,
            model=body.model,
            session_type=body.session_type,
            title=body.title,
            system_prompt=system_prompt,
            temperature=body.temperature,
            max_tokens=body.max_tokens,
            context_window=body.context_window,
            metadata=metadata,
        )
        return CreateSessionResponse(
            id=session["id"],
            agent_id=session["agent_id"],
            model=session.get("model"),
            status=session["status"],
            session_type=session["session_type"],
            created_at=session.get("created_at"),
            privacy_mode=session.get("privacy_mode") or private_session.NORMAL,
            sensitivity=session.get("sensitivity"),
            remains=list(private_session.REMAINS) if body.private or inherited else None,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to create session: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/private-session")
async def private_session_terms():
    """S-176: what a private session is and what it leaves behind, as the chat page says it."""
    from aria_engine import private_session
    from config import PRIVATE_SESSION_IDLE_HOURS

    return {
        "title": private_session.TITLE,
        "remains": list(private_session.REMAINS),
        "idle_hours": PRIVATE_SESSION_IDLE_HOURS,
    }


@router.get("/sessions", response_model=PaginatedSessions)
async def list_sessions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    agent_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    engine: ChatEngine = Depends(_get_engine),
):
    """
    List chat sessions with pagination and optional filtering.
    """
    from db.models import EngineChatSession
    from deps import get_db

    async for db in get_db():
        query = select(EngineChatSession).order_by(
            EngineChatSession.updated_at.desc()
        )

        if agent_id:
            query = query.where(EngineChatSession.agent_id == agent_id)
        if status:
            query = query.where(EngineChatSession.status == status)

        # Count total
        count_query = select(func.count()).select_from(query.subquery())
        total_result = await db.execute(count_query)
        total = total_result.scalar() or 0

        # Paginate
        offset = (page - 1) * page_size
        query = query.offset(offset).limit(page_size)
        result = await db.execute(query)
        sessions = result.scalars().all()

        items = [
            SessionSummary(
                id=str(s.id),
                agent_id=s.agent_id,
                title=s.title,
                model=s.model,
                status=s.status,
                session_type=s.session_type,
                privacy_mode=getattr(s, "privacy_mode", None) or "normal",
                message_count=s.message_count or 0,
                total_tokens=s.total_tokens or 0,
                total_cost=float(s.total_cost or 0),
                created_at=s.created_at.isoformat() if s.created_at else None,
                updated_at=s.updated_at.isoformat() if s.updated_at else None,
                ended_at=s.ended_at.isoformat() if s.ended_at else None,
            )
            for s in sessions
        ]

        pages = max(1, (total + page_size - 1) // page_size)

        return PaginatedSessions(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            pages=pages,
        )


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def get_session(
    session_id: str,
    engine: ChatEngine = Depends(_get_engine),
):
    """
    Get a session with its full message history.
    """
    from aria_engine.exceptions import SessionError

    try:
        session = await engine.resume_session(session_id)
        messages = session.pop("messages", [])

        return SessionDetail(
            id=session["id"],
            agent_id=session["agent_id"],
            title=session.get("title"),
            model=session.get("model"),
            status=session["status"],
            session_type=session["session_type"],
            privacy_mode=session.get("privacy_mode") or "normal",
            message_count=session.get("message_count", 0),
            total_tokens=session.get("total_tokens", 0),
            total_cost=session.get("total_cost", 0),
            system_prompt=session.get("system_prompt"),
            temperature=session.get("temperature"),
            max_tokens=session.get("max_tokens"),
            context_window=session.get("context_window", 50),
            messages=messages,
            metadata=session.get("metadata"),
            created_at=session.get("created_at"),
            updated_at=session.get("updated_at"),
            ended_at=session.get("ended_at"),
        )
    except SessionError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/sessions/{session_id}/messages")
async def get_session_messages(
    session_id: str,
    engine: ChatEngine = Depends(_get_engine),
):
    """
    Get all messages for a session (used by the chat UI to load history).

    Returns ``{"messages": [...]}`` with each message containing role, content,
    thinking, tool_calls, model, and timestamp fields.
    """
    import uuid as _uuid

    from aria_engine.exceptions import SessionError

    # Reject obviously invalid session IDs (e.g. "undefined" from JS)
    try:
        _uuid.UUID(session_id)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail=f"Invalid session ID: {session_id!r}")

    try:
        session = await engine.resume_session(session_id)
        messages = session.get("messages", [])
        return {"messages": messages}
    except SessionError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/sessions/{session_id}/messages", response_model=SendMessageResponse)
async def send_message(
    session_id: str,
    body: SendMessageRequest,
    engine: ChatEngine = Depends(_get_engine),
    request: Request = None,
):
    """
    Send a message to a session and get a non-streaming response.

    For streaming responses, use the WebSocket endpoint at /ws/chat/{session_id}.

    A request made on a turn does not drive a session of an isolated agent or of no agent
    (deps.refuse_isolated_session_on_a_turn, S-236): 403. Other requests are not looked at.

    A message sent on a turn starts a turn of the same class of requests as the turn it was sent
    from (S-147): the session id a tool names does not choose whose share is spent.
    A provider failure is reported as 502, not as a missing session.
    An allowance refusal is HTTP 429 with X-Aria-Error-Code: allowance_refused
    and the original detail. It must not be automatically replayed: earlier tool
    iterations may already have taken effect. Other 429 responses keep the existing retry policy.
    """
    from aria_engine.allowance import turn_started_from
    from aria_engine.chat_attachments import AttachmentError
    from aria_engine.exceptions import ALLOWANCE_REFUSED, ERROR_CODE_HEADER, AllowanceRefusal, LLMError, SessionBusy, SessionError
    from aria_engine.turns_in_progress import turn_running
    from deps import calling_session_class, refuse_from_private, refuse_hand_on, refuse_isolated_session_on_a_turn

    await refuse_isolated_session_on_a_turn(request, session_id=session_id)
    await refuse_hand_on(request, session_id=session_id)
    await refuse_from_private(request, into_session=session_id)
    try:
        if body.attachment_ids:
            from routers.chat_attachments import _session as attachment_session
            async with engine._db_factory() as db:
                await attachment_session(db, request, session_id, write=False)
        with turn_started_from(session_id, await calling_session_class(request)), turn_running(session_id):
            turn = engine.send_message(
                session_id=session_id,
                content=body.content,
                enable_thinking=body.enable_thinking,
                enable_tools=body.enable_tools,
                **({"attachment_ids": body.attachment_ids} if body.attachment_ids else {}),
            )
            response: ChatResponse = await (_while_caller_waits(request, turn) if body.ends_with_caller else turn)
        if await _is_kept_from(response, request):
            return SendMessageResponse(
                message_id=response.message_id, session_id=response.session_id, content=ANSWER_AT_HOME,
                model=response.model, finish_reason=response.finish_reason, iterations=response.iterations)
        return SendMessageResponse(
            message_id=response.message_id,
            session_id=response.session_id,
            content=response.content,
            thinking=response.thinking if body.enable_thinking else None,
            tool_calls=response.tool_calls,
            tool_results=response.tool_results,
            model=response.model,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            total_tokens=response.total_tokens,
            cost_usd=response.cost_usd,
            latency_ms=response.latency_ms,
            finish_reason=response.finish_reason,
            iterations=response.iterations,
            context_compacted=response.context_compacted,
            context_notice=response.context_notice,
            context_tokens_before=response.context_tokens_before,
            context_tokens_after=response.context_tokens_after,
        )
    except HTTPException:
        raise
    except AttachmentError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except SessionError as e:
        if isinstance(e.__cause__, AllowanceRefusal):
            raise HTTPException(status_code=429, detail=str(e.__cause__),
                                headers={ERROR_CODE_HEADER: ALLOWANCE_REFUSED})
        if isinstance(e.__cause__, LLMError):
            raise HTTPException(status_code=502, detail=str(e))
        raise HTTPException(status_code=409 if isinstance(e, SessionBusy) else 404, detail=str(e))
    except AllowanceRefusal as e:
        raise HTTPException(status_code=429, detail=str(e),
                            headers={ERROR_CODE_HEADER: ALLOWANCE_REFUSED})
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        logger.error("send_message failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


async def send_actor_message(
    session_id: str,
    content: str,
    actor_principal_id: UUID,
    actor_event_id: UUID,
    engine: ChatEngine,
    external_actor_context: dict[str, Any],
) -> ChatResponse:
    """Run an explicitly addressed peer message through Aria's normal chat path.

    Peer headers are not local turn identity; they cannot choose an allowance
    class, local agent, or signed session. The actor identity is persisted only
    as participant provenance on the incoming user message.
    """
    from aria_engine.allowance import turn_started_from
    from aria_engine.turns_in_progress import turn_running

    with turn_started_from(session_id, None), turn_running(session_id):
        return await engine.send_message(
            session_id=session_id,
            content=content,
            actor_principal_id=actor_principal_id,
            client_message_id=str(actor_event_id),
            external_actor_context=external_actor_context,
        )


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: str,
    engine: ChatEngine = Depends(_get_engine),
):
    """
    End (close) a session. Marks it as ended but preserves history.

    A private session loses its messages here (S-176): the answer says how many and what remains.
    """
    from aria_engine import private_session
    from aria_engine.exceptions import SessionBusy, SessionError

    try:
        session = await engine.end_session(session_id)
        answer = {"status": "ended", "session_id": session["id"]}
        if "messages_deleted" in session:
            answer.update(messages_deleted=session["messages_deleted"], remains=list(private_session.REMAINS))
        return answer
    except SessionBusy as e:
        raise HTTPException(status_code=409, detail=str(e))
    except SessionError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/sessions/{session_id}/export")
async def export_session_endpoint(
    session_id: str,
    format: str = Query(default="jsonl", pattern="^(jsonl|markdown|md)$"),
    config: EngineConfig = Depends(_get_config),
    engine: ChatEngine = Depends(_get_engine),
    request: Request = None,
):
    """
    Export a session as JSONL or Markdown.

    S-175: a session of a class the caller does not receive is not exported: 403 with the class.

    Query params:
      - format: 'jsonl' or 'markdown' (default: 'jsonl')

    Returns the export content as a downloadable response.
    """
    from fastapi.responses import Response
    from aria_engine import memory_scope
    from aria_engine.exceptions import SessionError

    if request is not None:
        from caller_scope import caller_scope
        from db.models import EngineChatSession, EngineChatSessionArchive

        scope = await caller_scope(request)
        reader = scope.reader
        if memory_scope.narrows(reader):
            async with engine._db_factory() as db:
                held = await memory_scope.withheld(db, EngineChatSession, reader, EngineChatSession.id == session_id)
                held_archive = await memory_scope.withheld(
                    db, EngineChatSessionArchive, reader, EngineChatSessionArchive.id == session_id,
                )
                held = {**held, **held_archive}
            if held:
                raise HTTPException(status_code=403, detail=memory_scope.WITHHELD.format(name=", ".join(held)))
        if reader != memory_scope.OPERATOR and str(scope.session_id) != str(session_id):
            from routers.chat_attachments import _references
            async with engine._db_factory() as db:
                if await _references(db, session_id) or await _references(db, session_id, archived=True):
                    raise HTTPException(status_code=403, detail="The caller cannot export attachments of this session.")
    try:
        content = await export_session(
            session_id=session_id,
            db_session_factory=engine._db_factory,
            config=config,
            format=format,
            save_to_disk=False,
        )

        if format == "jsonl":
            return Response(
                content=content,
                media_type="application/x-jsonlines",
                headers={
                    "Content-Disposition": f'attachment; filename="{session_id}.jsonl"'
                },
            )
        else:
            return Response(
                content=content,
                media_type="text/markdown",
                headers={
                    "Content-Disposition": f'attachment; filename="{session_id}.md"'
                },
            )
    except SessionError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── WebSocket Endpoint ───────────────────────────────────────────────────────


@ws_router.websocket("/ws/chat/{session_id}")
async def chat_websocket(
    websocket: WebSocket,
    session_id: str,
):
    """
    WebSocket endpoint for streaming chat.

    S-16: Validates API key from query param before accepting connection.

    Protocol:
      Client sends: {"type": "message", "content": "Hello!", "enable_thinking": false}
      Server sends: {"type": "token", "content": "Hi"}, ..., {"type": "done", ...}

    See aria_engine/streaming.py for full protocol documentation.
    """
    # S-16: WebSocket authentication — check API key from query param
    try:
        from auth import validate_ws_api_key
    except ImportError:
        from ..auth import validate_ws_api_key
    api_key = websocket.query_params.get("api_key")
    if not await validate_ws_api_key(api_key, session_id):
        await websocket.close(code=4401, reason="Unauthorized — invalid or missing API key")
        return

    if _stream_manager is None:
        await websocket.close(code=1013, reason="Engine not initialized")
        return

    try:
        await _stream_manager.handle_connection(websocket, session_id)
    except Exception as e:
        logger.error("WebSocket error for session %s: %s", session_id, e)
        try:
            await websocket.close(code=1011, reason=str(e))
        except Exception as e2:
            logger.debug("Failed to close WebSocket for session %s: %s", session_id, e2)


# ── Registration helper ──────────────────────────────────────────────────────


def register_engine_chat(app, dependencies: list | None = None) -> None:
    """
    Register the engine chat routers with the FastAPI app.

    Called from src/api/main.py:
        from routers.engine_chat import register_engine_chat, configure_engine
        register_engine_chat(app)
    """
    app.include_router(router, dependencies=dependencies)
    app.include_router(ws_router)
    logger.info(
        "Registered engine chat routes: %s + WS /ws/chat/{session_id}",
        router.prefix,
    )
