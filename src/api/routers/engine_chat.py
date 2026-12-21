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
import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine.config import EngineConfig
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
    model: str | None = Field(default=None, description="LLM model (defaults to config)")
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

    @model_validator(mode="after")
    def has_content(self):
        if not self.content.strip() and not self.attachment_ids:
            raise ValueError("A message or attachment is required.")
        return self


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

    A request made on a turn does not open a session of an isolated agent or of no agent
    (deps.refuse_isolated_session_on_a_turn, S-236): 403. Other requests are not looked at.

    ``private`` opens a session that is not kept (S-176, aria_engine/private_session.py): the
    owner's own chat only, never from a turn. Its prompt ends with the server's notice; the
    answer says what remains.
    """
    from aria_engine import guard_events, private_session
    from aria_engine.allowance import AGENT, CLASS_KEY, LINE_KEY
    from deps import (
        metadata_with_request_class, metadata_with_starter, names_a_turn, refuse_isolated_session_on_a_turn,
    )

    await refuse_isolated_session_on_a_turn(request, agent_id=body.agent_id)
    if body.private and request is not None and names_a_turn(request):
        guard_events.record("private_session", "opened_on_a_turn", private_session.NOT_ON_A_TURN,
                            source="engine_chat", request=request)
        raise HTTPException(status_code=403, detail=private_session.NOT_ON_A_TURN)
    if body.private and body.session_type != private_session.SESSION_TYPE:
        raise HTTPException(status_code=422, detail=private_session.ONLY_INTERACTIVE)
    try:
        metadata = await metadata_with_request_class(
            metadata_with_starter(body.metadata, request), body.session_type,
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
        if body.private:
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
            remains=list(private_session.REMAINS) if body.private else None,
        )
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
    from aria_engine.exceptions import ALLOWANCE_REFUSED, ERROR_CODE_HEADER, AllowanceRefusal, SessionError, LLMError
    from aria_engine.turns_in_progress import turn_running
    from deps import calling_session_class, refuse_isolated_session_on_a_turn

    await refuse_isolated_session_on_a_turn(request, session_id=session_id)
    try:
        if body.attachment_ids:
            from routers.chat_attachments import _session as attachment_session
            async with engine._db_factory() as db:
                await attachment_session(db, request, session_id, write=False)
        with turn_started_from(session_id, await calling_session_class(request)), turn_running(session_id):
            response: ChatResponse = await engine.send_message(
                session_id=session_id,
                content=body.content,
                enable_thinking=body.enable_thinking,
                enable_tools=body.enable_tools,
                **({"attachment_ids": body.attachment_ids} if body.attachment_ids else {}),
            )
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
        raise HTTPException(status_code=404, detail=str(e))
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
    from aria_engine.exceptions import SessionError

    try:
        session = await engine.end_session(session_id)
        answer = {"status": "ended", "session_id": session["id"]}
        if "messages_deleted" in session:
            answer.update(messages_deleted=session["messages_deleted"], remains=list(private_session.REMAINS))
        return answer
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
