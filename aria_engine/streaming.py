"""
Stream Manager — WebSocket streaming for chat responses.

Bridges LLMGateway.stream() to FastAPI WebSocket connections with:
- Structured JSON protocol (token, thinking, tool_call, tool_result, done, error)
- Full response accumulation for DB persistence after stream completes
- Graceful disconnection handling (saves partial response)
- Ping/pong keepalive every 30 seconds
- Connection lifecycle management

Protocol:
  Client → Server:
    {"type": "message", "content": "Hello!", "enable_thinking": false}
        {"type": "message", "content": "Hello!", "client_message_id": "uuid-or-key"}
    {"type": "ping"}

  Server → Client:
        {"type": "stream_start"}
        {"type": "content", "content": "Hello"}
    {"type": "thinking", "content": "Let me consider..."}
    {"type": "tool_call", "name": "search", "arguments": {"q": "..."}, "id": "tc_1"}
    {"type": "tool_result", "name": "search", "content": "...", "id": "tc_1", "success": true}
        {"type": "stream_end", "message_id": "uuid", "finish_reason": "stop"}
    {"type": "idempotent_replay", "client_message_id": "uuid-or-key"}
    {"type": "error", "message": "..."}
    {"type": "error", "code": "session_busy", "message": "...", "client_message_id": "..."}
        (a turn is running: nothing was stored, the socket stays open, send the message again later)
    {"type": "pong"}

    Note: all typed events include `protocol_version`; per-turn events include `trace_id`.
"""
import asyncio
import json
import logging
import re
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState

from aria_engine import conversation_summary, orchestration
from aria_engine.config import EngineConfig
from aria_engine.context_manager import make_room, running_task, shorten_result, tool_result_cap, tool_schema_tokens
from aria_engine.deferred import tools_for_turn
from aria_engine.exceptions import SessionBusy, SessionError, LLMError, is_allowance_refusal_tool_result, safe_fire_and_forget
from aria_engine.durable_turns import (
    DuplicateTurn,
    authorize_turn_work,
    no_answer,
    complete_turn,
    persist_turn_message,
    reset_identity_after_turn,
    track_turn,
)
from aria_engine.llm_gateway import LLMGateway, StreamChunk, unwrap_json_message_envelope
from aria_engine.telemetry import log_model_usage, log_skill_invocation, _parse_skill_from_tool
from aria_engine.tool_registry import ToolRegistry, ToolResult, capability_refusal
from aria_engine.turn_outcome import ASK_AGAIN, LAST_ROUND, UNANSWERED, fault_of, model_failed, unanswered
from aria_engine.turns_in_progress import runs_a_turn

logger = logging.getLogger("aria.engine.stream")
STREAM_PROTOCOL_VERSION = "2.0"
# How often a running stream checks that its turn was not ended meanwhile.
STREAM_CHECK_SECONDS = 1.0
_stream_trace_id_ctx: ContextVar[str] = ContextVar("stream_trace_id", default="")


STOPPED_BY_OWNER = 4000  # the close code of the Stop button (engine_chat.html); any other close is a page that went away


class _Page:
    """The page a turn speaks to. When it is closed or reloaded the turn goes on, and its answer is stored for the next look."""

    client_state = WebSocketState.CONNECTED

    def __init__(self, socket: WebSocket):
        self._socket, self.gone = socket, False

    async def send_text(self, text: str) -> None:
        if self.gone:
            return
        try:
            await asyncio.wait_for(self._socket.send_text(text), timeout=3.0)
        except (RuntimeError, WebSocketDisconnect, asyncio.TimeoutError):
            self.gone = True
            if await self._was_stopped():
                raise WebSocketDisconnect(code=STOPPED_BY_OWNER, reason="stopped by the owner")
            logger.info("The page was closed while Aria answers; the turn goes on")

    async def _was_stopped(self) -> bool:
        try:
            async with asyncio.timeout(1.0):
                while (message := await self._socket.receive())["type"] != "websocket.disconnect":
                    pass  # a ping sent before the page closed
                return message.get("code") == STOPPED_BY_OWNER
        except (RuntimeError, TimeoutError):
            return False


@dataclass
class StreamAccumulator:
    """Accumulates a full response from stream chunks for DB persistence."""
    content: str = ""
    thinking: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    finish_reason: str = ""
    started_at: float = 0.0
    model: str = ""
    # Tokens of the turn's complete() calls: the gateway wrote them on its own usage rows.
    recorded_input_tokens: int = 0
    recorded_output_tokens: int = 0

    @property
    def latency_ms(self) -> int:
        if self.started_at:
            return int((time.monotonic() - self.started_at) * 1000)
        return 0


@dataclass
class TurnStateMachine:
    """Deterministic turn-state tracker for streaming orchestration."""
    current: str = "accepted"
    history: list[str] = field(default_factory=lambda: ["accepted"])

    _ALLOWED_TRANSITIONS: dict[str, set[str]] = field(default_factory=lambda: {
        "accepted": {"streaming", "finalized"},
        "streaming": {"tool_requested", "finalized"},
        "tool_requested": {"tool_executing", "finalized"},
        "tool_executing": {"followup_generation", "finalized"},
        "followup_generation": {"streaming", "finalized"},
        "finalized": set(),
    })

    def transition(self, next_state: str) -> None:
        if next_state == self.current:
            return
        if next_state not in self._ALLOWED_TRANSITIONS.get(self.current, set()):
            raise RuntimeError(
                f"Invalid turn state transition: {self.current} -> {next_state}"
            )
        self.current = next_state
        self.history.append(next_state)


class StreamManager:
    """
    Manages WebSocket streaming chat sessions.

    Usage:
        manager = StreamManager(config, gateway, tool_registry, db_factory)

        # In a FastAPI WebSocket endpoint:
        @app.websocket("/ws/chat/{session_id}")
        async def chat_ws(websocket: WebSocket, session_id: str):
            await manager.handle_connection(websocket, session_id)
    """

    def __init__(
        self,
        config: EngineConfig,
        gateway: LLMGateway,
        tool_registry: ToolRegistry,
        db_session_factory,
    ):
        self.config = config
        self.gateway = gateway
        self.tools = tool_registry
        self._db_factory = db_session_factory
        self._active_connections: dict[str, WebSocket] = {}
        # Per-session locks to serialize message handling and prevent DB deadlocks
        # when multiple WS connections target the same session simultaneously.
        self._session_locks: dict[str, asyncio.Lock] = {}
        self._repair_stats: dict[str, int] = {
            "triggered": 0,
            "succeeded": 0,
            "skipped_disabled": 0,
        }
        # Context window manager for token-budget-aware message eviction
        from aria_engine.context_manager import ContextManager
        self._ctx_manager = ContextManager(config)

    MAX_DELEGATION_FAILURES = EngineConfig.limits.max_delegation_failures
    DELEGATION_TOOL_PREFIXES = ("agent_manager__",)
    DELEGATION_FAILURE_MARKERS = (
        "circuit open",
        "temporarily unavailable",
        "no response",
        "timed out",
        "connection refused",
        "task send failed",
    )

    _PROMISED_ACTION_PATTERN = re.compile(
        r"\b("
        r"making the call now|"
        r"getting goals now|"
        r"trying .* now|"
        r"executing now|"
        r"no commentary"
        r")\b",
        re.IGNORECASE,
    )

    @classmethod
    def _looks_like_promised_action_without_execution(cls, text: str) -> bool:
        """Detect empty/procedural assistant replies that promise action but do not execute it."""
        if not text:
            return False
        compact = " ".join(text.strip().split())
        if not compact:
            return False
        return bool(cls._PROMISED_ACTION_PATTERN.search(compact))

    @classmethod
    def _is_delegation_tool(cls, tool_name: str) -> bool:
        return any(tool_name.startswith(prefix) for prefix in cls.DELEGATION_TOOL_PREFIXES)

    @staticmethod
    def _extract_tool_error(tool_content: str) -> str:
        if not tool_content:
            return ""
        try:
            parsed = json.loads(tool_content)
            if isinstance(parsed, dict):
                err = parsed.get("error")
                if isinstance(err, str):
                    return err
        except Exception:
            pass
        return tool_content[:200]

    @classmethod
    def _is_blocking_delegation_failure(cls, error_text: str) -> bool:
        lowered = (error_text or "").lower()
        return any(marker in lowered for marker in cls.DELEGATION_FAILURE_MARKERS)

    @classmethod
    def _filter_tools_for_turn(
        cls,
        tools: list[dict[str, Any]] | None,
        *,
        delegation_blocked: bool,
    ) -> list[dict[str, Any]] | None:
        if not tools or not delegation_blocked:
            return tools
        filtered: list[dict[str, Any]] = []
        for tool in tools:
            function = tool.get("function") if isinstance(tool, dict) else None
            name = function.get("name") if isinstance(function, dict) else ""
            if isinstance(name, str) and cls._is_delegation_tool(name):
                continue
            filtered.append(tool)
        return filtered

    def _get_model_token_limits(self, model: str) -> tuple[int, int]:
        """Return (soft_limit, hard_limit) token counts for the given model.

        soft_limit = 80% of safe_prompt_tokens → inject self-awareness notice
        hard_limit = safe_prompt_tokens → refuse the provider call

        Falls back to conservatively safe defaults if models.yaml lookup fails.
        """
        try:
            from aria_models.loader import load_catalog, normalize_model_id
            catalog = load_catalog()
            model_def = catalog.get("models", {}).get(normalize_model_id(model), {})
            hard = model_def.get("safe_prompt_tokens") or model_def.get("contextWindow", 0)
            if not hard:
                hard = 100_000
            soft = int(hard * 0.80)
            return soft, hard
        except Exception:
            return 80_000, 100_000

    async def _maybe_compress_context(
        self,
        db,
        session,
        messages: list[dict[str, Any]],
        token_count: int,
        soft_threshold: int,
        turn=None,
        task: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Put the summary of this chat in the place of the older messages of a turn that outgrew its model."""
        if token_count <= soft_threshold:
            return messages
        return await conversation_summary.shorten(self, db, session, messages, turn, task)

    async def _shrink_context_to_fit_hard_limit(
        self,
        db,
        session,
        messages: list[dict[str, Any]],
        hard_limit: int,
        token_count: int,
        turn=None,
        task: dict[str, Any] | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Make room in a turn that outgrew its model while it ran (context_manager.make_room)."""
        if token_count <= hard_limit:
            return list(messages), token_count

        async def summarize(current, tokens):
            return await self._maybe_compress_context(
                db=db, session=session, messages=current, token_count=tokens,
                soft_threshold=int(hard_limit * 0.70), turn=turn, task=task,
            )

        # An eighth below the limit when the answer may be long: the next tool result fits without another pass.
        reserve = min(int(session.max_tokens or self.config.default_max_tokens), hard_limit // 8)
        return await make_room(
            messages,
            hard_limit - reserve,
            lambda current: self.gateway.estimate_tokens_for_messages(
                model=session.model or self.config.default_model, messages=current,
            ),
            task=task,
            summarize=summarize,
        )

    async def handle_connection(
        self,
        websocket: WebSocket,
        session_id: str,
    ) -> None:
        """
        Handle a WebSocket connection for a chat session.

        Lifecycle:
        1. Accept connection
        2. Validate session exists and is active
        3. Start keepalive task
        4. Listen for messages and stream responses
        5. Clean up on disconnect
        """
        try:
            await self._validate_session(session_id)
        except SessionError as e:
            logger.info("Rejected websocket for invalid session %s: %s", session_id, e)
            await websocket.close()
            return
        except (ValueError, TypeError) as e:
            logger.info("Rejected websocket for malformed session id %s: %s", session_id, e)
            await websocket.close()
            return
        except Exception as e:
            # Catch-all: DB import errors, connection issues, etc.
            # Accept the WS anyway — the first message will fail gracefully.
            logger.warning(
                "Session validation failed for %s (non-fatal, accepting WS): %s",
                session_id, e,
            )

        await websocket.accept()

        connection_id = f"{session_id}:{uuid.uuid4().hex[:8]}"
        self._active_connections[connection_id] = websocket

        logger.info("WebSocket connected: %s", connection_id)

        # Start keepalive task
        keepalive_task = asyncio.create_task(
            self._keepalive(websocket, connection_id)
        )

        try:
            # Listen for messages
            while True:
                try:
                    raw = await websocket.receive_text()
                    data = json.loads(raw)

                    msg_type = data.get("type", "")

                    if msg_type == "ping":
                        await self._send_json(websocket, {"type": "pong"})

                    elif msg_type == "message":
                        raw_content = data.get("content", "")
                        attachment_ids = data.get("attachment_ids") or []
                        if not isinstance(raw_content, str) or not isinstance(attachment_ids, list) or not all(
                            isinstance(value, str) for value in attachment_ids
                        ):
                            await self._send_json(websocket, {"type": "error", "message": "Invalid message or attachments."})
                            continue
                        content = raw_content.strip()
                        if not content and not attachment_ids:
                            await self._send_json(websocket, {
                                "type": "error",
                                "message": "Empty message content",
                            })
                            continue

                        enable_thinking = data.get("enable_thinking", False)
                        enable_tools = data.get("enable_tools", True)
                        raw_client_message_id = data.get("client_message_id")
                        client_message_id = (
                            str(raw_client_message_id).strip()
                            if raw_client_message_id is not None
                            else None
                        )
                        if client_message_id == "":
                            client_message_id = None
                        if client_message_id and len(client_message_id) > 128:
                            await self._send_json(websocket, {
                                "type": "error",
                                "message": "client_message_id too long (max 128)",
                            })
                            continue

                        # Acquire per-session lock to prevent concurrent DB
                        # mutations (FK ShareLock + UPDATE deadlock pattern).
                        lock = self._session_locks.setdefault(
                            session_id, asyncio.Lock()
                        )
                        # The lock is held by a turn of another connection: as busy as a turn
                        # started through the API, and said at once instead of a silent wait.
                        try:
                            if lock.locked():
                                raise SessionBusy("A turn is already running in this session.")
                            page = _Page(websocket)
                            async with lock:
                                await self._handle_message(
                                    websocket=page,
                                    session_id=session_id,
                                    content=content,
                                    enable_thinking=enable_thinking,
                                    enable_tools=enable_tools,
                                    client_message_id=client_message_id,
                                    **({"attachment_ids": attachment_ids, "requested_model": data.get("model")}
                                       if attachment_ids else {}),
                                )
                            if page.gone:
                                raise WebSocketDisconnect(code=1006)
                        except SessionBusy as busy:
                            # The WebSocket form of the 409 of the message route.
                            await self._send_json(websocket, {
                                "type": "error",
                                "code": "session_busy",
                                "message": str(busy),
                                "client_message_id": client_message_id,
                            })

                    else:
                        await self._send_json(websocket, {
                            "type": "error",
                            "message": f"Unknown message type: {msg_type}",
                        })

                except json.JSONDecodeError:
                    await self._send_json(websocket, {
                        "type": "error",
                        "message": "Invalid JSON",
                    })

        except WebSocketDisconnect:
            logger.info("WebSocket disconnected: %s", connection_id)
        except Exception as e:
            logger.error("WebSocket error in %s: %s", connection_id, e)
            try:
                await self._send_json(websocket, {
                    "type": "error",
                    "message": str(e),
                })
            except Exception as e:
                logger.debug("Failed to send error to WS: %s", e)
        finally:
            keepalive_task.cancel()
            self._active_connections.pop(connection_id, None)
            logger.info("WebSocket cleaned up: %s", connection_id)

    @reset_identity_after_turn
    @runs_a_turn
    async def _handle_message(
        self,
        websocket: WebSocket,
        session_id: str,
        content: str,
        enable_thinking: bool = False,
        enable_tools: bool = True,
        client_message_id: str | None = None,
        attachment_ids: list[str] | None = None,
        requested_model: str | None = None,
    ) -> None:
        """
        Handle a single chat message: persist user msg, stream LLM response,
        handle tool calls, persist assistant msg.
        """
        from db.models import EngineChatSession, EngineChatMessage

        attachment_ids = attachment_ids or []
        accumulator = StreamAccumulator(started_at=time.monotonic())

        trace_token = None
        async with self._db_factory() as db:
            # Load session
            from sqlalchemy import select, and_, or_
            statement = select(EngineChatSession).where(EngineChatSession.id == uuid.UUID(session_id))
            if attachment_ids:
                statement = statement.with_for_update(read=True, key_share=True)
            result = await db.execute(statement)
            session = result.scalar_one_or_none()
            if session is None:
                await self._send_json(websocket, {
                    "type": "error",
                    "message": f"Session {session_id} not found",
                })
                return

            # S-220a: the API calls made by this turn's tools name the agent and the session.
            from aria_skills.turn_identity import begin_turn
            begin_turn(session.agent_id, session_id)
            # S-147: the provider requests of this turn carry the class of its session.
            from aria_engine.allowance import begin_turn as begin_allowance_turn
            begin_allowance_turn(session)
            from aria_engine.llm_gateway import begin_turn as begin_model_turn
            await begin_model_turn(db, session.agent_id, getattr(session, "sensitivity", None))

            from aria_engine import guard_events, private_session
            if private_session.is_over(session):
                guard_events.record("private_session", "continued_after_end", private_session.OVER, source="streaming")
                raise SessionError(private_session.OVER)
            if session.status == "ended":
                if attachment_ids:
                    await self._send_json(websocket, {"type": "error", "message": "The session has ended."})
                    return
                # Auto-reactivate ended sessions (matches _validate_session behaviour)
                session.status = "active"
                session.ended_at = None

            accumulator.model = session.model or self.config.default_model
            trace_id = f"tr_{uuid.uuid4().hex[:12]}"
            trace_token = _stream_trace_id_ctx.set(trace_id)

            if client_message_id:
                existing_user_result = await db.execute(
                    select(EngineChatMessage)
                    .where(
                        EngineChatMessage.session_id == uuid.UUID(session_id),
                        EngineChatMessage.role == "user",
                        or_(
                            EngineChatMessage.client_message_id == client_message_id,
                            and_(
                                EngineChatMessage.client_message_id.is_(None),
                                EngineChatMessage.metadata_json["client_message_id"].astext == client_message_id,
                            ),
                        ),
                    )
                    .order_by(EngineChatMessage.created_at.desc())
                    .limit(1)
                )
                existing_user = existing_user_result.scalar_one_or_none()
                if existing_user is not None:
                    if attachment_ids:
                        existing_ids = [
                            item.get("id") for item in (existing_user.metadata_json or {}).get("attachments", [])
                        ]
                        if existing_ids != attachment_ids or existing_user.content != content:
                            await self._send_json(websocket, {
                                "type": "error", "message": "Message ID was already used for a different draft.",
                            })
                            if trace_token is not None:
                                _stream_trace_id_ctx.reset(trace_token)
                            return
                    if attachment_ids:
                        await self._send_json(websocket, {"type": "stream_start"})
                    logger.info(
                        "Idempotent replay for session=%s client_message_id=%s",
                        session_id,
                        client_message_id,
                    )
                    await self._send_json(websocket, {
                        "type": "idempotent_replay",
                        "client_message_id": client_message_id,
                    })
                    replayed = await self._replay_existing_turn(
                        db=db,
                        websocket=websocket,
                        session_id=session_id,
                        user_message=existing_user,
                        model=session.model or self.config.default_model,
                    )
                    if not replayed:
                        await self._send_json(websocket, {
                            "type": "error",
                            "message": "Duplicate message is still processing; retry shortly",
                        })
                    elif attachment_ids:
                        await self._send_json(websocket, {
                            "type": "attachments_accepted", "client_message_id": client_message_id,
                        })
                    if trace_token is not None:
                        _stream_trace_id_ctx.reset(trace_token)
                    return

            attachments = []
            if attachment_ids:
                from aria_engine import chat_attachments
                from aria_models.loader import normalize_model_id
                try:
                    if content.strip().lower().startswith(("/roundtable", "/swarm")) or conversation_summary.command_of(content):
                        raise chat_attachments.AttachmentError("Send slash commands separately from attachments.")
                    selected = session.model or self.config.default_model
                    if requested_model and normalize_model_id(requested_model) != normalize_model_id(selected):
                        raise chat_attachments.AttachmentError("The selected model changed. Review the draft and send again.")
                    attachments = await chat_attachments.prepare_for_send(db, session, attachment_ids, selected)
                except (chat_attachments.AttachmentError, TypeError) as exc:
                    await self._send_json(websocket, {"type": "error", "message": str(exc)})
                    if trace_token is not None:
                        _stream_trace_id_ctx.reset(trace_token)
                    return
            # Commit the input and active-turn marker before context work or dispatch.
            now = datetime.now(timezone.utc)
            user_msg_id = uuid.uuid4()
            user_msg = EngineChatMessage(
                id=user_msg_id,
                session_id=uuid.UUID(session_id),
                role="user",
                content=content,
                client_message_id=client_message_id,
                metadata_json={
                    **({"client_message_id": client_message_id} if client_message_id else {}),
                    **({"attachments": [chat_attachments.public(item) for item in attachments]} if attachments else {}),
                },
                created_at=now,
            )

            def update_start(locked_session):
                if not locked_session.title and (locked_session.message_count or 0) == 0:
                    title = " ".join(content.strip().replace("\n", " ").split())
                    locked_session.title = title if len(title) <= 80 else title[:77] + "..."
                locked_session.message_count = (locked_session.message_count or 0) + 1
                locked_session.updated_at = now

            try:
                from aria_engine.allowance import turn_class

                tracked_turn = await track_turn(
                    db,
                    session_id=uuid.UUID(session_id),
                    user_message=user_msg,
                    request_class=turn_class(),
                    duplicate_window_seconds=5 if not attachment_ids else None,
                    update_session=update_start,
                )
            except DuplicateTurn as exc:
                if client_message_id and exc.client_message_id == client_message_id:
                    existing = await db.get(EngineChatMessage, exc.user_message_id)
                    if existing is not None:
                        existing_ids = [
                            item.get("id")
                            for item in (existing.metadata_json or {}).get("attachments", [])
                        ]
                        if existing.content != content or existing_ids != attachment_ids:
                            await self._send_json(websocket, {
                                "type": "error",
                                "message": "Message ID was already used for a different draft.",
                            })
                            return
                        await self._send_json(websocket, {
                            "type": "idempotent_replay",
                            "client_message_id": client_message_id,
                        })
                        if await self._replay_existing_turn(
                            db=db,
                            websocket=websocket,
                            session_id=session_id,
                            user_message=existing,
                            model=session.model or self.config.default_model,
                        ):
                            if attachment_ids:
                                await self._send_json(websocket, {
                                    "type": "attachments_accepted",
                                    "client_message_id": client_message_id,
                                })
                            return
                await self._send_json(websocket, {
                    "type": "error",
                    "message": "Duplicate message is still processing; retry shortly",
                })
                return

            # A replay above is the only pre-turn response; every new accepted turn
            # now has a committed origin and marker before the UI or provider sees it.
            await authorize_turn_work(self._db_factory, tracked_turn)
            await self._send_json(websocket, {"type": "stream_start"})

            command = None if attachments else conversation_summary.command_of(content)
            if command:
                await self._answer_command(db, websocket, session, tracked_turn, command, accumulator)
                _stream_trace_id_ctx.reset(trace_token)
                return

            # Per-agent skill filtering (mirrors ChatEngine logic)
            allowed_skills = None
            if enable_tools and session.agent_id:
                allowed_skills = await self.tools.get_allowed_skills(db, session.agent_id)

            tools_for_llm = self.tools.get_tools_for_llm(filter_skills=allowed_skills) if enable_tools else None
            # S-271: what this turn carries. The registry's own list, skills and execute while the setting is off.
            turn_tools = await tools_for_turn(
                self.config, self.tools, self._db_factory, session.agent_id, tools_for_llm, allowed_skills,
                getattr(session, "system_prompt", None),
                scope_id=str(
                    getattr(session, "id", getattr(session, "session_id", "")) or ""
                ),
            )
            tools_for_llm, allowed_skills = turn_tools.carried, turn_tools.allowed_skills

            # Build conversation context. The tools come first: their schemas go with every request
            # and count against the budget (S-172).
            messages = await self._build_context(
                db, session, content,
                tool_tokens=tool_schema_tokens(
                    self.gateway, session.model or self.config.default_model,
                    turn_tools.for_model(session.model or self.config.default_model),
                ),
                turn=tracked_turn,
            )
            if attachments:
                expected = chat_attachments.content(session_id, content, attachments)
                if not any(item.get("role") == "user" and item.get("content") == expected for item in messages):
                    await self._send_json(websocket, {
                        "type": "error", "message": "Attachments exceed the selected model's context budget.",
                    })
                    if trace_token is not None:
                        _stream_trace_id_ctx.reset(trace_token)
                    return
            messages = orchestration.with_results(
                messages, await orchestration.results_for_turn(self._db_factory, session, tracked_turn))
            # The task of this turn stays whatever happens to the rest; one tool result cannot fill the model.
            # What is stored and shown stays whole.
            task = running_task(messages)
            result_cap = tool_result_cap(self._get_model_token_limits(session.model or self.config.default_model)[1])
            turn_state = TurnStateMachine()
            turn_state.transition("streaming")
            context_compaction_meta: dict[str, Any] | None = None

            # ── Stream LLM response ───────────────────────────────────────
            max_tool_iterations = 20
            max_per_tool_failures = 3
            promise_repair_used = False
            asked_again = False
            promise_repair_triggered = False
            tool_failure_counts: dict[str, int] = {}
            delegation_failures = 0
            delegation_blocked_reason: str | None = None
            delegation_guidance_added = False
            total_tool_failures = 0
            max_total_tool_failures = 8
            intermediate_assistant_count = 0
            accounted_input_tokens = 0
            accounted_output_tokens = 0
            accounted_cost = 0.0
            # S-102: per-iteration boundaries so the UI can replay reasoning and
            # tool cards in order. Step i owns thinking[previous end:end] and the
            # tool calls from first_call up to the next step's first_call.
            activity_steps: list[dict[str, int]] = []
            iteration_stream_content = ""
            # Execution trace for UI graph reconstruction
            _exec_trace: dict[str, Any] = {
                "iterations": 0,
                "tools": [],   # [{name, id, success, duration_ms}]
                "nodes": [],   # vis.js compatible node list
                "edges": [],   # vis.js compatible edge list
            }
            for iteration in range(max_tool_iterations):
                active_tools, light_tools = tools_for_llm, turn_tools.at_home
                if delegation_blocked_reason:
                    active_tools = self._filter_tools_for_turn(
                        tools_for_llm,
                        delegation_blocked=True,
                    )
                    light_tools = self._filter_tools_for_turn(light_tools, delegation_blocked=True)
                    if not delegation_guidance_added:
                        messages.append({
                            "role": "system",
                            "content": (
                                "Delegation/sub-agent channel is unavailable in this turn. "
                                f"Reason: {delegation_blocked_reason}. "
                                "Do not call agent_manager tools again. Continue with direct tools "
                                "and provide a concrete final answer now."
                            ),
                        })
                        delegation_guidance_added = True

                saw_tool_call_delta = False
                streamed_tool_calls: dict[int, dict[str, Any]] = {}
                iteration_stream_content = ""
                iteration_stream_thinking = ""
                iteration_input_tokens = 0

                def _apply_tool_call_delta(delta: dict[str, Any]) -> None:
                    idx_raw = delta.get("index")
                    try:
                        idx = int(idx_raw) if idx_raw is not None else 0
                    except (TypeError, ValueError):
                        idx = 0

                    existing = streamed_tool_calls.setdefault(
                        idx,
                        {
                            "id": None,
                            "function": {
                                "name": "",
                                "arguments": "",
                            },
                        },
                    )

                    if delta.get("id"):
                        existing["id"] = delta["id"]

                    fn = delta.get("function") or {}
                    fn_name = fn.get("name")
                    if fn_name:
                        existing["function"]["name"] = fn_name

                    fn_args = fn.get("arguments")
                    if isinstance(fn_args, str) and fn_args:
                        existing["function"]["arguments"] += fn_args

                def _finalize_streamed_tool_calls() -> list[dict[str, Any]]:
                    calls: list[dict[str, Any]] = []
                    for idx in sorted(streamed_tool_calls.keys()):
                        item = streamed_tool_calls[idx]
                        fn_name = (item.get("function") or {}).get("name") or ""
                        fn_args = (item.get("function") or {}).get("arguments") or "{}"
                        if not fn_name:
                            continue

                        # Keep arguments as JSON string for ToolRegistry.execute.
                        # Validate to catch clearly incomplete fragments.
                        try:
                            json.loads(fn_args)
                        except Exception:
                            continue

                        call_id = item.get("id") or f"stream_tc_{iteration}_{idx}"
                        calls.append(
                            {
                                "id": call_id,
                                "function": {
                                    "name": fn_name,
                                    "arguments": fn_args,
                                },
                            }
                        )
                    return calls

                # Notify frontend: iteration starting
                await self._send_json(websocket, {
                    "type": "iteration_start",
                    "iteration": iteration + 1,
                    "tool_calls_so_far": len(accumulator.tool_calls),
                })
                # S-172: the schemas sent with this request count against the limits and in the turn's estimate.
                _tool_tokens = tool_schema_tokens(
                    self.gateway, session.model,
                    active_tools if turn_tools.for_model(session.model or self.config.default_model) is turn_tools.carried else light_tools)
                iteration_input_tokens = self.gateway.estimate_tokens_for_messages(
                    model=session.model,
                    messages=messages,
                ) + _tool_tokens

                # ── Pre-flight token guard ────────────────────────────────────────
                _model_soft_limit, _model_hard_limit = self._get_model_token_limits(
                    session.model or self.config.default_model
                )
                if iteration_input_tokens > _model_hard_limit:
                    _tokens_before = iteration_input_tokens
                    messages, iteration_input_tokens = await self._shrink_context_to_fit_hard_limit(
                        db=db,
                        session=session,
                        messages=messages,
                        hard_limit=_model_hard_limit - _tool_tokens,  # what the schemas leave to the messages
                        token_count=iteration_input_tokens - _tool_tokens,
                        turn=tracked_turn,
                        task=task,
                    )
                    iteration_input_tokens += _tool_tokens
                    if iteration_input_tokens > _model_hard_limit:
                        logger.error(
                            "Pre-flight hard limit: session=%s tokens=%d > hard_limit=%d — aborting turn",
                            session_id, iteration_input_tokens, _model_hard_limit,
                        )
                        await self._send_json(websocket, {
                            "type": "error",
                            "message": (
                                "This conversation has grown too long for me to continue reliably "
                                f"({iteration_input_tokens:,} tokens). Please start a new session "
                                "or send /compact to fold its older part into a summary."
                            ),
                        })
                        break
                    model_name = session.model or self.config.default_model
                    context_compaction_meta = {
                        "mode": "hard_limit_shrink",
                        "tokens_before": _tokens_before,
                        "tokens_after": iteration_input_tokens,
                        "hard_limit": _model_hard_limit,
                        "model": model_name,
                        "notice": (
                            "Auto-compacted context to fit model limit "
                            f"({_tokens_before:,} -> {iteration_input_tokens:,} tokens)."
                        ),
                    }
                    logger.warning(
                        "Hard limit avoided via emergency context shrink: session=%s tokens=%d <= %d",
                        session_id,
                        iteration_input_tokens,
                        _model_hard_limit,
                    )
                if iteration_input_tokens > _model_soft_limit and iteration == 0:
                    _pct = int(iteration_input_tokens / _model_hard_limit * 100)
                    messages.append({
                        "role": "system",
                        "content": (
                            f"[CONTEXT MONITOR] This conversation is at {_pct}% of your "
                            f"memory capacity ({iteration_input_tokens:,} / {_model_hard_limit:,} tokens). "
                            "You MUST: (1) keep your response concise, (2) avoid unnecessary "
                            "tool calls that produce large outputs, (3) consider informing the "
                            "user that starting a new session would give you a fresh memory."
                        ),
                    })
                    await self._send_json(websocket, {
                        "type": "context_warning",
                        "used_tokens": iteration_input_tokens,
                        "limit_tokens": _model_hard_limit,
                        "percent_full": _pct,
                        "message": f"Conversation memory {_pct}% full",
                    })
                    logger.warning(
                        "Soft token limit reached: session=%s tokens=%d (%d%% of %d)",
                        session_id, iteration_input_tokens, _pct, _model_hard_limit,
                    )

                stream_error: LLMError | None = None
                try:
                    await db.commit()
                    await authorize_turn_work(self._db_factory, tracked_turn)
                    check_at = 0.0  # the first output is always checked
                    async for chunk in self.gateway.stream(
                        messages=messages,
                        model=session.model,
                        temperature=session.temperature,
                        max_tokens=session.max_tokens,
                        tools=active_tools,
                        **({"tools_at_home": light_tools} if light_tools is not None else {}),
                        enable_thinking=enable_thinking,
                        **({"strict_model": True} if attachments or any(
                            isinstance(m.get("content"), list) for m in messages) else {}),
                    ):
                        if not await self._is_connected(websocket):
                            logger.warning("Client disconnected during stream")
                            break

                        if (chunk.thinking or chunk.content or chunk.tool_call_delta) and time.monotonic() >= check_at:
                            await authorize_turn_work(self._db_factory, tracked_turn)
                            check_at = time.monotonic() + STREAM_CHECK_SECONDS

                        accumulator.model = getattr(chunk, "answered_by", "") or accumulator.model
                        # Stream thinking tokens
                        if chunk.thinking:
                            accumulator.thinking += chunk.thinking
                            iteration_stream_thinking += chunk.thinking
                            await self._send_json(websocket, {
                                "type": "thinking",
                                "content": chunk.thinking,
                            })

                        # Stream content tokens
                        if chunk.content:
                            accumulator.content += chunk.content
                            iteration_stream_content += chunk.content
                            await self._send_json(websocket, {
                                "type": "content",
                                "content": chunk.content,
                            })

                        # Capture finish reason
                        if chunk.finish_reason:
                            accumulator.finish_reason = chunk.finish_reason

                        # Some providers stream tool-call deltas but do not set
                        # finish_reason="tool_calls" reliably.
                        if chunk.tool_call_delta:
                            saw_tool_call_delta = True
                            _apply_tool_call_delta(chunk.tool_call_delta)

                except LLMError as e:
                    no_answer(model_failed(e))
                    await self._send_json(websocket, {
                        "type": "error",
                        "message": model_failed(e),
                    })
                    stream_error = e
                finally:
                    # Recorded even when the stream fails part-way, so reasoning
                    # already shown to the client keeps its position.
                    activity_steps.append({
                        "end": len(accumulator.thinking),
                        "first_call": len(accumulator.tool_calls),
                    })

                if stream_error is not None:
                    if accumulator.content or accumulator.thinking or accumulator.tool_calls:
                        partial_metadata: dict[str, Any] = {
                            "turn_id": str(tracked_turn.turn_id),
                            "turn_phase": "partial",
                        }
                        if (
                            activity_steps
                            and (accumulator.thinking or accumulator.tool_calls)
                            and activity_steps[-1]["end"] == len(accumulator.thinking)
                        ):
                            partial_metadata["activity_steps"] = activity_steps
                        partial_msg = EngineChatMessage(
                            id=uuid.uuid4(),
                            session_id=uuid.UUID(session_id),
                            role="assistant",
                            content=accumulator.content,
                            thinking=accumulator.thinking or None,
                            tool_calls=accumulator.tool_calls or None,
                            model=accumulator.model,
                            latency_ms=accumulator.latency_ms,
                            metadata_json=partial_metadata,
                            created_at=datetime.now(timezone.utc),
                        )

                        def update_partial(locked_session):
                            locked_session.message_count = (locked_session.message_count or 0) + 1
                            locked_session.updated_at = datetime.now(timezone.utc)

                        await persist_turn_message(
                            db,
                            tracked_turn,
                            partial_msg,
                            update_session=update_partial,
                        )
                    return

                # Provider streaming usage is often unavailable; estimate so
                # telemetry/session totals are not reported as zero.
                accumulator.input_tokens += max(0, iteration_input_tokens)
                iteration_generated = f"{iteration_stream_content}{iteration_stream_thinking}"
                accumulator.output_tokens += self.gateway.estimate_tokens_for_text(
                    model=session.model,
                    text=iteration_generated,
                )

                # Notify frontend: iteration result
                await self._send_json(websocket, {
                    "type": "iteration_end",
                    "iteration": iteration + 1,
                    "has_tool_calls": accumulator.finish_reason == "tool_calls" or saw_tool_call_delta,
                    "tool_count": len(streamed_tool_calls),
                })

                # Check for tool calls in accumulated content
                # If the model requested tool calls, we re-call non-streaming
                if accumulator.finish_reason == "tool_calls" or saw_tool_call_delta:
                    turn_state.transition("tool_requested")
                    resolved_tool_calls = _finalize_streamed_tool_calls()

                    # Fallback only when streamed deltas were present but incomplete.
                    if not resolved_tool_calls:
                        try:
                            await db.commit()
                            await authorize_turn_work(self._db_factory, tracked_turn)
                            llm_response = await self.gateway.complete(
                                messages=messages,
                                model=session.model,
                                temperature=session.temperature,
                                max_tokens=session.max_tokens,
                                tools=active_tools,
                                **({"tools_at_home": light_tools} if light_tools is not None else {}),
                                enable_thinking=enable_thinking,
                                **({"strict_model": True} if attachments or any(
                                    isinstance(m.get("content"), list) for m in messages) else {}),
                            )
                        except LLMError as e:
                            no_answer(model_failed(e))
                            await self._send_json(websocket, {
                                "type": "error",
                                "message": model_failed(e),
                            })
                            return

                        if not llm_response.tool_calls:
                            # No tool calls after all — use the response content
                            accumulator.content = llm_response.content
                            accumulator.input_tokens += int(llm_response.input_tokens or 0)
                            accumulator.output_tokens += int(llm_response.output_tokens or 0)
                            accumulator.cost_usd += float(llm_response.cost_usd or 0.0)
                            accumulator.recorded_input_tokens += int(llm_response.input_tokens or 0)
                            accumulator.recorded_output_tokens += int(llm_response.output_tokens or 0)
                            if llm_response.thinking:
                                # Replaced reasoning no longer matches the streamed boundaries
                                activity_steps.clear()
                                accumulator.thinking = llm_response.thinking
                            break

                        resolved_tool_calls = llm_response.tool_calls
                        fallback_thinking = llm_response.thinking
                        fallback_content = llm_response.content or ""
                        fallback_tokens_in = llm_response.input_tokens if hasattr(llm_response, "input_tokens") else 0
                        fallback_tokens_out = llm_response.output_tokens if hasattr(llm_response, "output_tokens") else 0
                        fallback_cost = llm_response.cost_usd if hasattr(llm_response, "cost_usd") else 0.0
                    else:
                        fallback_thinking = ""
                        fallback_content = accumulator.content or ""
                        fallback_tokens_in = 0
                        fallback_tokens_out = 0
                        fallback_cost = 0.0

                    # Execute tool calls
                    turn_state.transition("tool_executing")
                    accumulator.tool_calls.extend(resolved_tool_calls)
                    accumulator.input_tokens += int(fallback_tokens_in or 0)
                    accumulator.output_tokens += int(fallback_tokens_out or 0)
                    accumulator.cost_usd += float(fallback_cost or 0.0)
                    accumulator.recorded_input_tokens += int(fallback_tokens_in or 0)
                    accumulator.recorded_output_tokens += int(fallback_tokens_out or 0)

                    # Track LLM iteration node in exec trace
                    _exec_trace["iterations"] += 1
                    _llm_node_id = f"llm_{_exec_trace['iterations']}"
                    _exec_trace["nodes"].append({
                        "id": _llm_node_id,
                        "label": f"LLM #{_exec_trace['iterations']}",
                        "shape": "box",
                        "level": iteration + 1,
                        "color": {"background": "#1e2d3a", "border": "#4a9eed"},
                        "font": {"color": "#4a9eed", "size": 12},
                    })
                    # Connect from previous iteration's tools (if any) or from start
                    if _exec_trace["iterations"] > 1:
                        # Link previous tool nodes → this LLM node
                        prev_iter = _exec_trace["iterations"] - 1
                        prev_tools = [n["id"] for n in _exec_trace["nodes"] if n["id"].startswith("tool_") and n.get("_iter") == prev_iter]
                        for pt in prev_tools:
                            _exec_trace["edges"].append({"from": pt, "to": _llm_node_id, "label": "result", "arrows": "to", "font": {"size": 10, "color": "#888"}})

                    assistant_entry: dict[str, Any] = {
                        "role": "assistant",
                        "content": fallback_content,
                        "tool_calls": resolved_tool_calls,
                    }
                    # Include thinking so models that require reasoning_content
                    # on tool-call messages (e.g. Kimi) don't reject the request
                    if fallback_thinking or accumulator.thinking:
                        assistant_entry["reasoning_content"] = fallback_thinking or accumulator.thinking
                    messages.append(assistant_entry)

                    # Persist intermediate assistant message so tool results
                    # aren't orphaned if the session ends mid-iteration.
                    intermediate_msg = EngineChatMessage(
                        id=uuid.uuid4(),
                        session_id=uuid.UUID(session_id),
                        role="assistant",
                        content=fallback_content,
                        thinking=fallback_thinking or None,
                        tool_calls=resolved_tool_calls,
                        model=accumulator.model,
                        tokens_input=fallback_tokens_in,
                        tokens_output=fallback_tokens_out,
                        cost=fallback_cost,
                        latency_ms=accumulator.latency_ms,
                        metadata_json={
                            "turn_id": str(tracked_turn.turn_id),
                            "turn_phase": "intermediate",
                        },
                        created_at=datetime.now(timezone.utc),
                    )

                    input_delta = accumulator.input_tokens - accounted_input_tokens
                    output_delta = accumulator.output_tokens - accounted_output_tokens
                    cost_delta = accumulator.cost_usd - accounted_cost

                    def update_intermediate(locked_session):
                        locked_session.message_count = (locked_session.message_count or 0) + 1
                        locked_session.total_tokens = (
                            (locked_session.total_tokens or 0) + input_delta + output_delta
                        )
                        locked_session.total_cost = (
                            float(locked_session.total_cost or 0) + cost_delta
                        )
                        locked_session.updated_at = datetime.now(timezone.utc)

                    await persist_turn_message(
                        db,
                        tracked_turn,
                        intermediate_msg,
                        update_session=update_intermediate,
                    )
                    accounted_input_tokens = accumulator.input_tokens
                    accounted_output_tokens = accumulator.output_tokens
                    accounted_cost = accumulator.cost_usd
                    intermediate_assistant_count += 1

                    for tc in resolved_tool_calls:
                        fn_name = tc["function"]["name"]

                        # Notify client about tool call
                        await authorize_turn_work(self._db_factory, tracked_turn)
                        await self._send_json(websocket, {
                            "type": "tool_call",
                            "name": fn_name,
                            "arguments": tc["function"]["arguments"],
                            "id": tc["id"],
                        })

                        # Per-tool failure cap
                        if delegation_blocked_reason and self._is_delegation_tool(fn_name):
                            tool_result = ToolResult(
                                tool_call_id=tc["id"],
                                name=fn_name,
                                content=json.dumps({
                                    "error": (
                                        "Delegation is disabled for this turn due to previous failures: "
                                        f"{delegation_blocked_reason}. Use direct tools and conclude."
                                    )
                                }),
                                success=False,
                                error_type="DelegationBlocked",
                            )
                        elif tool_failure_counts.get(fn_name, 0) >= max_per_tool_failures:
                            logger.warning(
                                "Tool %s failed %d times in stream %s — blocking",
                                fn_name, tool_failure_counts[fn_name], session_id,
                            )
                            tool_result = ToolResult(
                                tool_call_id=tc["id"],
                                name=fn_name,
                                content=json.dumps({
                                    "error": f"Tool '{fn_name}' has failed "
                                    f"{tool_failure_counts[fn_name]} consecutive "
                                    "times this turn. Do NOT call it again — "
                                    "use an alternative or inform the user."
                                }),
                                success=False,
                                error_type="FailureCapExceeded",
                            )
                        elif allowed_skills:
                            # Capability enforcement: reject tools outside agent's skills
                            skill_part = fn_name.split("__")[0] if "__" in fn_name else ""
                            if skill_part and skill_part not in allowed_skills:
                                logger.warning(
                                    "Stream agent %s blocked from tool %s (skill %s not in allowed set)",
                                    session.agent_id, fn_name, skill_part,
                                )
                                tool_result = ToolResult(
                                    tool_call_id=tc["id"],
                                    name=fn_name,
                                    content=json.dumps({
                                        "error": await capability_refusal(self._db_factory, session.agent_id, skill_part)
                                    }),
                                    success=False,
                                    error_type="CapabilityDenied",
                                )
                            else:
                                await db.commit()
                                await authorize_turn_work(self._db_factory, tracked_turn)
                                tool_result = await turn_tools.execute(
                                    tool_call_id=tc["id"],
                                    function_name=fn_name,
                                    arguments=tc["function"]["arguments"],
                                )
                        else:
                            # No capability filtering configured — execute directly
                            await db.commit()
                            await authorize_turn_work(self._db_factory, tracked_turn)
                            tool_result = await turn_tools.execute(
                                tool_call_id=tc["id"],
                                function_name=fn_name,
                                arguments=tc["function"]["arguments"],
                            )

                        # Track failures
                        if tool_result.success:
                            tool_failure_counts.pop(fn_name, None)
                        elif not (self._is_delegation_tool(fn_name)
                                  and is_allowance_refusal_tool_result(tool_result.content)):
                            tool_failure_counts[fn_name] = tool_failure_counts.get(fn_name, 0) + 1
                            total_tool_failures += 1
                            if self._is_delegation_tool(fn_name):
                                delegation_failures += 1
                                err_text = self._extract_tool_error(tool_result.content)
                                if (
                                    delegation_blocked_reason is None
                                    and (
                                        delegation_failures >= self.MAX_DELEGATION_FAILURES
                                        or self._is_blocking_delegation_failure(err_text)
                                    )
                                ):
                                    delegation_blocked_reason = (
                                        err_text
                                        or "delegation/sub-agent communication unavailable"
                                    )
                                    logger.warning(
                                        "Streaming session %s delegation blocked after %d failure(s): %s",
                                        session_id,
                                        delegation_failures,
                                        delegation_blocked_reason,
                                    )

                        # Track tool in exec trace
                        tool_node_id = f"tool_{tc['id']}"
                        _exec_trace["tools"].append({
                            "name": fn_name, "id": tc["id"],
                            "success": tool_result.success,
                            "duration_ms": tool_result.duration_ms,
                        })
                        _color = {"background": "#1e3a2f", "border": "#2ea86f"} if tool_result.success else {"background": "#3a1e1e", "border": "#d44a4a"}
                        _label = fn_name.replace("_", "\n")
                        _exec_trace["nodes"].append({
                            "id": tool_node_id, "label": _label,
                            "shape": "diamond", "level": iteration + 1.5,
                            "color": _color,
                            "font": {"color": _color["border"], "size": 11},
                            "_iter": _exec_trace["iterations"],
                        })
                        _exec_trace["edges"].append({"from": f"llm_{_exec_trace['iterations']}", "to": tool_node_id, "label": "call", "arrows": "to", "font": {"size": 10, "color": "#888"}})

                        # Telemetry → aria_data.skill_invocations
                        safe_fire_and_forget(log_skill_invocation(
                            self._db_factory,
                            skill_name=_parse_skill_from_tool(fn_name),
                            tool_name=fn_name,
                            agent_id=session.agent_id,
                            duration_ms=tool_result.duration_ms,
                            success=tool_result.success,
                            error_type=(tool_result.error_type or "UnclassifiedToolError") if not tool_result.success else None,
                            model_used=accumulator.model,
                            result_count=getattr(tool_result, "result_count", None),
                        ), name=f"telemetry-stream-skill-{fn_name}")

                        # Commit before notifying the client so erasure/fencing wins.
                        tool_msg = EngineChatMessage(
                            id=uuid.uuid4(),
                            session_id=uuid.UUID(session_id),
                            role="tool",
                            content=tool_result.content,
                            tool_results={
                                "tool_call_id": tc["id"],
                                "name": fn_name,
                            },
                            latency_ms=tool_result.duration_ms,
                            metadata_json={
                                "turn_id": str(tracked_turn.turn_id),
                                "turn_phase": "tool_result",
                            },
                            created_at=datetime.now(timezone.utc),
                        )

                        def update_tool_result(locked_session):
                            locked_session.message_count = (locked_session.message_count or 0) + 1
                            locked_session.updated_at = datetime.now(timezone.utc)

                        await persist_turn_message(
                            db,
                            tracked_turn,
                            tool_msg,
                            update_session=update_tool_result,
                        )
                        accumulator.tool_results.append({
                            "tool_call_id": tool_result.tool_call_id,
                            "name": tool_result.name,
                            "content": tool_result.content,
                            "success": tool_result.success,
                            "duration_ms": tool_result.duration_ms,
                        })

                        # Notify client about tool result
                        parsed_content = None
                        content_error = None
                        try:
                            parsed_content = json.loads(tool_result.content)
                            if isinstance(parsed_content, dict):
                                content_error = parsed_content.get("error")
                        except Exception:
                            parsed_content = tool_result.content

                        status = "success" if tool_result.success else "error"
                        await self._send_json(websocket, {
                            "type": "tool_result",
                            "name": tool_result.name,
                            "content": tool_result.content,
                            "result": parsed_content,
                            "status": status,
                            "error": content_error,
                            "duration_ms": tool_result.duration_ms,
                            "tool_call_id": tool_result.tool_call_id,
                            "id": tool_result.tool_call_id,
                            "success": tool_result.success,
                        })

                        # Add to messages for next LLM turn
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_result.tool_call_id,
                            "content": shorten_result(tool_result.content, result_cap),
                        })

                    # Reset accumulator content for next stream
                    accumulator.content = ""
                    accumulator.finish_reason = ""
                    if total_tool_failures >= max_total_tool_failures:
                        logger.warning(
                            "Streaming session %s reached %d tool failures; stopping tool loop",
                            session_id,
                            total_tool_failures,
                        )
                        break
                    turn_state.transition("followup_generation")
                    turn_state.transition("streaming")
                    continue  # Re-stream with tool results

                # No tool calls — done
                if (
                    enable_tools
                    and not promise_repair_used
                    and self._looks_like_promised_action_without_execution(accumulator.content)
                ):
                    if not self.config.streaming_promised_action_repair:
                        self._repair_stats["skipped_disabled"] += 1
                        break

                    promise_repair_used = True
                    promise_repair_triggered = True
                    self._repair_stats["triggered"] += 1
                    logger.warning(
                        "Repairing promised-action turn without tool execution for session %s",
                        session_id,
                    )
                    messages.append({
                        "role": "assistant",
                        "content": accumulator.content,
                    })
                    messages.append({
                        "role": "user",
                        "content": (
                            "You said you are executing now. Execute the relevant tool call in this turn "
                            "or provide the concrete final result immediately. Do not promise future actions."
                        ),
                    })
                    accumulator.content = ""
                    accumulator.finish_reason = ""
                    continue

                fault = fault_of(accumulator.content)
                if fault and not asked_again and iteration + 1 < max_tool_iterations:
                    logger.warning("Streaming session %s: no answer (%s), asked once more", session_id, fault)
                    asked_again = True
                    messages += [{"role": "assistant", "content": accumulator.content or "(empty)"},
                                 {"role": "user", "content": ASK_AGAIN[fault]}]
                    accumulator.content = ""
                    accumulator.finish_reason = ""
                    continue
                break

            fault = fault_of(accumulator.content)

            if (
                delegation_blocked_reason is not None
                or total_tool_failures >= max_total_tool_failures
                or (fault and not asked_again)
                or self._looks_like_promised_action_without_execution(accumulator.content)
            ):
                try:
                    await db.commit()
                    await authorize_turn_work(self._db_factory, tracked_turn)
                    if fault and not delegation_blocked_reason:
                        messages += [*([{"role": "assistant", "content": accumulator.content}] if accumulator.content else []),
                                     {"role": "user", "content": LAST_ROUND if not accumulator.content else ASK_AGAIN[fault]}]
                    if delegation_blocked_reason:
                        messages.append({
                            "role": "system",
                            "content": (
                                "End this turn now with a direct answer. "
                                "Delegation is unavailable. "
                                "State limits explicitly and do not promise future actions."
                            ),
                        })
                    summary_response = await self.gateway.complete(
                        messages=messages,
                        model=session.model,
                        temperature=session.temperature,
                        max_tokens=session.max_tokens,
                        tools=None,
                        enable_thinking=False,
                        call_kind="summary",
                        **({"strict_model": True} if attachments or any(
                            isinstance(m.get("content"), list) for m in messages) else {}),
                    )
                    if summary_response.content:
                        accumulator.content = summary_response.content
                    if summary_response.thinking:
                        activity_steps.clear()
                        accumulator.thinking = summary_response.thinking
                    accumulator.finish_reason = summary_response.finish_reason or accumulator.finish_reason
                    accumulator.input_tokens += int(summary_response.input_tokens or 0)
                    accumulator.output_tokens += int(summary_response.output_tokens or 0)
                    accumulator.cost_usd += float(summary_response.cost_usd or 0.0)
                    accumulator.recorded_input_tokens += int(summary_response.input_tokens or 0)
                    accumulator.recorded_output_tokens += int(summary_response.output_tokens or 0)
                except SessionError:
                    raise
                except Exception as summary_err:
                    logger.warning("Streaming summary fallback failed for %s: %s", session_id, summary_err)

            if not (accumulator.content or "").strip() and delegation_blocked_reason:
                accumulator.content = (
                    "I could not delegate this task because the sub-agent channel is unavailable "
                    f"({delegation_blocked_reason}). I continued with direct tools in this session. "
                    "Please retry delegation in a new turn after the agent channel recovers."
                )

            if fault := fault_of(accumulator.content):
                accumulator.content = unanswered(fault, bool(accumulator.tool_calls))
                accumulator.finish_reason = UNANSWERED

            # ── Persist assistant message ─────────────────────────────────
            # Finalize exec trace
            if turn_state.current != "finalized":
                turn_state.transition("finalized")
            _trace_meta: dict[str, Any] = {}
            if context_compaction_meta:
                _trace_meta["context_compaction"] = context_compaction_meta
            if _exec_trace["tools"]:
                _total_ms = accumulator.latency_ms or 0
                # Add response node
                _resp_label = f"Response\n{(_total_ms / 1000):.1f}s" if _total_ms else "Response"
                _exec_trace["nodes"].append({
                    "id": "response", "label": _resp_label,
                    "shape": "star", "level": _exec_trace["iterations"] + 1,
                    "color": {"background": "#2a1a3e", "border": "#9b59d4"},
                    "font": {"color": "#9b59d4", "size": 12},
                })
                # Connect last iteration's tool nodes → response
                last_tools = [n["id"] for n in _exec_trace["nodes"] if n["id"].startswith("tool_") and n.get("_iter") == _exec_trace["iterations"]]
                if last_tools:
                    for lt in last_tools:
                        _exec_trace["edges"].append({"from": lt, "to": "response", "arrows": "to"})
                else:
                    _from_node = f"llm_{_exec_trace['iterations']}" if _exec_trace["iterations"] else "llm_1"
                    _exec_trace["edges"].append({"from": _from_node, "to": "response", "arrows": "to"})
                _exec_trace["latency_ms"] = _total_ms
                _exec_trace["total_tools"] = len(_exec_trace["tools"])
                # Strip internal _iter tag from nodes before serializing
                for n in _exec_trace["nodes"]:
                    n.pop("_iter", None)
                _trace_meta = {"exec_trace": _exec_trace}
            _trace_meta.setdefault("turn_state", {
                "current": turn_state.current,
                "history": turn_state.history,
            })
            if (
                activity_steps
                and (accumulator.thinking or accumulator.tool_calls)
                and activity_steps[-1]["end"] == len(accumulator.thinking)
            ):
                _trace_meta["activity_steps"] = activity_steps
            _trace_meta["turn_id"] = str(tracked_turn.turn_id)
            _trace_meta["turn_phase"] = "final"
            _trace_meta["turn_completion"] = {
                "user_message_id": str(tracked_turn.user_message_id),
                "finish_reason": accumulator.finish_reason,
            }

            assistant_msg_id = uuid.uuid4()
            # Some free-tier models leak a stray {"message": "..."} JSON
            # envelope instead of plain text under heavy tool-calling context
            # (see llm_gateway.unwrap_json_message_envelope). The streaming
            # path can't retroactively un-stream already-sent chunks, but we
            # can at least store the clean version so history/reloads never
            # show the raw JSON, and tell the frontend to self-correct below.
            _clean_content = (
                accumulator.content if accumulator.tool_calls
                else unwrap_json_message_envelope(accumulator.content)
            )
            accumulator.content = _clean_content
            assistant_msg = EngineChatMessage(
                id=assistant_msg_id,
                session_id=uuid.UUID(session_id),
                role="assistant",
                content=accumulator.content,
                thinking=accumulator.thinking or None,
                tool_calls=accumulator.tool_calls if accumulator.tool_calls else None,
                tool_results=accumulator.tool_results if accumulator.tool_results else None,
                model=accumulator.model,
                tokens_input=accumulator.input_tokens,
                tokens_output=accumulator.output_tokens,
                cost=accumulator.cost_usd,
                latency_ms=accumulator.latency_ms,
                metadata_json=_trace_meta if _trace_meta else {},
                created_at=datetime.now(timezone.utc),
            )

            input_delta = accumulator.input_tokens - accounted_input_tokens
            output_delta = accumulator.output_tokens - accounted_output_tokens
            cost_delta = accumulator.cost_usd - accounted_cost

            def update_final(locked_session):
                locked_session.message_count = (locked_session.message_count or 0) + 1
                locked_session.total_tokens = (
                    (locked_session.total_tokens or 0) + input_delta + output_delta
                )
                locked_session.total_cost = (
                    float(locked_session.total_cost or 0) + cost_delta
                )
                locked_session.updated_at = datetime.now(timezone.utc)

            await complete_turn(
                db,
                tracked_turn,
                assistant_msg,
                update_session=update_final,
            )
            conversation_summary.after_turn(self, session, messages, tools_for_llm, shrunk=bool(context_compaction_meta))
            if attachments:
                await self._send_json(websocket, {
                    "type": "attachments_accepted", "client_message_id": client_message_id,
                })

            # Telemetry → aria_data.model_usage. The gateway writes one row per attempt; this row
            # is the turn (never counted as a request) and holds what no attempt row holds: the
            # token estimates of the streamed calls. Tokens and cost of the turn's complete()
            # calls are on their own rows.
            safe_fire_and_forget(log_model_usage(
                self._db_factory,
                model=accumulator.model or "unknown",
                call_kind="ws_turn",
                input_tokens=accumulator.input_tokens - accumulator.recorded_input_tokens,
                output_tokens=accumulator.output_tokens - accumulator.recorded_output_tokens,
                latency_ms=accumulator.latency_ms,
                success=True,
            ), name="telemetry-stream-model-usage")

            if promise_repair_triggered and (accumulator.tool_calls or accumulator.tool_results or accumulator.content.strip()):
                self._repair_stats["succeeded"] += 1

            # ── Send stream_end (combines usage + done for frontend) ────
            await self._send_json(websocket, {
                "type": "stream_end",
                "message_id": str(assistant_msg_id),
                "finish_reason": accumulator.finish_reason,
                "model": accumulator.model,
                "tokens_input": accumulator.input_tokens,
                "tokens_output": accumulator.output_tokens,
                "cost": accumulator.cost_usd,
                "repair_applied": promise_repair_triggered,
                "usage_estimated": True,
                # Only set when the stored answer differs from the text streamed in
                # the last iteration (JSON-envelope fix, non-streaming fallback or
                # summary, tool loop ended without an answer) — tells the frontend
                # to replace the bubble text with the stored version.
                "corrected_content": (
                    accumulator.content
                    if accumulator.content != iteration_stream_content
                    else None
                ),
                "context_compacted": bool(context_compaction_meta),
                "context_notice": (
                    context_compaction_meta.get("notice")
                    if context_compaction_meta
                    else None
                ),
                "context_tokens_before": (
                    int(context_compaction_meta.get("tokens_before"))
                    if context_compaction_meta
                    and context_compaction_meta.get("tokens_before") is not None
                    else None
                ),
                "context_tokens_after": (
                    int(context_compaction_meta.get("tokens_after"))
                    if context_compaction_meta
                    and context_compaction_meta.get("tokens_after") is not None
                    else None
                ),
            })
            if trace_token is not None:
                _stream_trace_id_ctx.reset(trace_token)

    async def _answer_command(self, db, websocket: WebSocket, session, turn, command: str, accumulator) -> None:
        """Answer /summary, /compact or /help and store the exchange, as ChatEngine does for its slash commands."""
        from db.models import EngineChatMessage

        await db.commit()  # no connection is held while a model answers
        accumulator.content = await conversation_summary.answer_command(self, session, command)
        accumulator.model, accumulator.finish_reason = "orchestration", "slash_command"
        answer = EngineChatMessage(
            id=uuid.uuid4(),
            session_id=turn.session_id,
            role="assistant",
            content=accumulator.content,
            model=accumulator.model,
            latency_ms=accumulator.latency_ms,
            metadata_json={
                "turn_id": str(turn.turn_id),
                "turn_phase": "final",
                "turn_completion": {
                    "user_message_id": str(turn.user_message_id),
                    "finish_reason": accumulator.finish_reason,
                },
            },
            created_at=datetime.now(timezone.utc),
        )

        def count(locked_session):
            locked_session.message_count = (locked_session.message_count or 0) + 1
            locked_session.updated_at = datetime.now(timezone.utc)

        await complete_turn(db, turn, answer, update_session=count)
        await self._send_json(websocket, {"type": "content", "content": accumulator.content})
        await self._send_json(websocket, {
            "type": "stream_end",
            "message_id": str(answer.id),
            "finish_reason": accumulator.finish_reason,
            "model": accumulator.model,
            "tokens_input": 0,
            "tokens_output": 0,
            "cost": 0.0,
            "repair_applied": False,
            "usage_estimated": False,
            "corrected_content": None,
            "context_compacted": False,
            "context_notice": None,
            "context_tokens_before": None,
            "context_tokens_after": None,
        })

    async def _replay_existing_turn(
        self,
        db,
        websocket: WebSocket,
        session_id: str,
        user_message,
        model: str,
    ) -> bool:
        """Replay a previously completed turn for idempotent client retries."""
        from db.models import (
            EngineChatMessage,
            EngineChatTurnCompletion,
            EngineChatTurnOrigin,
        )
        from sqlalchemy import select

        sid = uuid.UUID(session_id)
        turn_id = await db.scalar(
            select(EngineChatTurnOrigin.turn_id).where(
                EngineChatTurnOrigin.session_id == sid,
                EngineChatTurnOrigin.user_message_id == user_message.id,
            )
        )
        if turn_id is None:
            return False
        assistant_msg = await db.scalar(
            select(EngineChatMessage)
            .join(
                EngineChatTurnCompletion,
                EngineChatTurnCompletion.assistant_message_id == EngineChatMessage.id,
            )
            .where(
                EngineChatTurnCompletion.session_id == sid,
                EngineChatTurnCompletion.turn_id == turn_id,
                EngineChatMessage.session_id == sid,
                EngineChatMessage.role == "assistant",
            )
        )
        if assistant_msg is None:
            return False
        metadata = assistant_msg.metadata_json or {}
        completion = metadata.get("turn_completion") if isinstance(metadata, dict) else None
        if (
            not isinstance(metadata, dict)
            or metadata.get("turn_id") != str(turn_id)
            or metadata.get("turn_phase") != "final"
            or not isinstance(completion, dict)
            or completion.get("user_message_id") != str(user_message.id)
        ):
            return False

        if assistant_msg.content:
            await self._send_json(websocket, {
                "type": "content",
                "content": assistant_msg.content,
            })

        if assistant_msg.thinking:
            await self._send_json(websocket, {
                "type": "thinking",
                "content": assistant_msg.thinking,
            })

        _meta = assistant_msg.metadata_json or {}
        _context_meta = (
            _meta.get("context_compaction")
            if isinstance(_meta, dict)
            else None
        )

        await self._send_json(websocket, {
            "type": "stream_end",
            "message_id": str(assistant_msg.id),
            "finish_reason": "idempotent_replay",
            "model": assistant_msg.model or model,
            "tokens_input": assistant_msg.tokens_input or 0,
            "tokens_output": assistant_msg.tokens_output or 0,
            "cost": float(assistant_msg.cost or 0.0),
            "repair_applied": False,
            "usage_estimated": bool((assistant_msg.metadata_json or {}).get("usage_estimated", True)),
            "context_compacted": bool(_context_meta),
            "context_notice": (
                _context_meta.get("notice")
                if isinstance(_context_meta, dict)
                else None
            ),
            "context_tokens_before": (
                int(_context_meta.get("tokens_before"))
                if isinstance(_context_meta, dict)
                and _context_meta.get("tokens_before") is not None
                else None
            ),
            "context_tokens_after": (
                int(_context_meta.get("tokens_after"))
                if isinstance(_context_meta, dict)
                and _context_meta.get("tokens_after") is not None
                else None
            ),
        })
        return True

    async def _validate_session(self, session_id: str) -> None:
        """Validate that a session exists and is active.

        If the session status is 'ended', it is automatically reactivated so the
        user can reconnect without creating a new session.
        """
        from db.models import EngineChatSession
        from sqlalchemy import select, update

        async with self._db_factory() as db:
            # Select id+status so a NULL status doesn't look like "row not found"
            result = await db.execute(
                select(EngineChatSession.id, EngineChatSession.status, EngineChatSession.privacy_mode).where(
                    EngineChatSession.id == uuid.UUID(session_id)
                )
            )
            row = result.one_or_none()
            if row is None:
                raise SessionError(f"Session {session_id} not found")
            status = row[1]  # may be None
            from aria_engine import guard_events, private_session
            if status == "ended" and row[2] == private_session.PRIVATE:
                guard_events.record("private_session", "continued_after_end", private_session.OVER, source="streaming")
                raise SessionError(private_session.OVER)  # S-176: its messages are gone
            if status == "ended":
                # Auto-reactivate ended sessions so users can reconnect
                await db.execute(
                    update(EngineChatSession)
                    .where(EngineChatSession.id == uuid.UUID(session_id))
                    .values(status="active", ended_at=None)
                )
                await db.commit()
                logger.info("Reactivated ended session %s for WS reconnect", session_id)

    async def _build_context(
        self,
        db,
        session,
        current_content: str,
        tool_tokens: int = 0,
        turn=None,
    ) -> list[dict[str, Any]]:
        """Build conversation context from DB messages + semantic memory."""
        from db.models import EngineChatMessage
        from sqlalchemy import select

        messages: list[dict[str, Any]] = []

        # Active focus (persona) of the session's agent, re-read every turn so a
        # focus switch takes effect on the next message.
        from aria_engine.focus_overlay import apply_focus_addon, session_addon
        system_prompt = apply_focus_addon(
            session.system_prompt or "",
            await session_addon(db, session),
        )
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        from aria_engine import directions, team
        messages += await directions.context(db, session)
        messages += await team.context(db, session)

        # ── ARIA-REV-001: Inject semantic memory into context ────────────
        # Shared retrieval function — same cache for REST + WS paths.
        from aria_engine.memory_cache import retrieve_semantic_memories
        memory_block = await retrieve_semantic_memories(db, session=session, user_message=current_content, agent_id=session.agent_id)
        if memory_block:
            messages.append({"role": "system", "content": memory_block})

        # ── Archive conversation recall ───────────────────────────────────
        try:
            from aria_engine.memory_cache import retrieve_archived_conversations
            archive_block = await retrieve_archived_conversations(db, session=session, user_message=current_content, agent_id=session.agent_id)
            if archive_block:
                messages.append({"role": "system", "content": archive_block})
        except Exception:
            pass

        # What the messages said that are not sent any more.
        summary = await conversation_summary.before_turn(self, db, session, messages, tool_tokens, turn)
        if summary:
            messages.append(summary.as_message())

        window = session.context_window or 50
        MIN_CONVERSATION_TURNS = EngineConfig.limits.min_conversation_turns  # always keep at least this many user+assistant msgs
        fetch_limit = max(window * 3, 200)  # over-fetch so we have room to pick
        result = await db.execute(
            select(EngineChatMessage)
            .where(EngineChatMessage.session_id == session.id, *conversation_summary.still_sent(summary))
            .order_by(EngineChatMessage.created_at.desc())
            .limit(fetch_limit)
        )
        all_db_messages = list(reversed(result.scalars().all()))

        # Split into conversation (user/assistant) and tool/system messages
        conversation_msgs = [m for m in all_db_messages if m.role in ("user", "assistant")]
        tool_msgs = [m for m in all_db_messages if m.role not in ("user", "assistant")]

        # Always keep at least MIN_CONVERSATION_TURNS of conversation history
        # plus the most recent tool messages that fit within the window
        keep_conv = conversation_msgs[-max(MIN_CONVERSATION_TURNS, window // 2):]
        keep_conv_ids = {id(m) for m in keep_conv}

        # Budget remaining window slots for tool messages (most recent first)
        tool_budget = max(window - len(keep_conv), 10)
        keep_tools = tool_msgs[-tool_budget:]
        keep_tool_ids = {id(m) for m in keep_tools}

        # Merge back in original chronological order
        # What fits the window is sent whole; the choice is for a chat whose summary could not be made.
        db_messages = [
            m for m in all_db_messages
            if len(all_db_messages) <= window or id(m) in keep_conv_ids or id(m) in keep_tool_ids
        ]

        if len(all_db_messages) > window:
            logger.info(
                "Context protection: %d total msgs → kept %d conversation + %d tool "
                "(window=%d, fetched=%d)",
                len(all_db_messages), len(keep_conv), len(keep_tools),
                window, fetch_limit,
            )

        result_cap = tool_result_cap(self._get_model_token_limits(session.model or self.config.default_model)[1])
        for msg in db_messages:
            entry: dict[str, Any] = {"role": msg.role, "content": msg.content or ""}
            if msg.role == "user" and (getattr(msg, "metadata_json", None) or {}).get("attachments"):
                from aria_engine.chat_attachments import historical_content
                entry["content"] = historical_content(
                    str(session.id), entry["content"], msg.metadata_json, session.model or self.config.default_model,
                )
            if msg.tool_calls:
                entry["tool_calls"] = msg.tool_calls
            # Include thinking as reasoning_content for models that require it
            # (e.g. Kimi/Moonshot rejects assistant tool-call msgs without it)
            if msg.role == "assistant" and hasattr(msg, "thinking") and msg.thinking:
                entry["reasoning_content"] = msg.thinking
            # Tool messages MUST have a valid tool_call_id or the provider rejects them
            if msg.role == "tool":
                tc_id = (msg.tool_results or {}).get("tool_call_id", "") if msg.tool_results else ""
                if tc_id:
                    entry["tool_call_id"] = tc_id
                    entry["content"] = shorten_result(entry["content"], result_cap)
                else:
                    continue  # Skip orphan / corrupt tool messages
            messages.append(entry)

        # Pair each tool call with its result, per exchange: the DB can hold a result
        # before the assistant message that requested it, the final row of a turn
        # repeats its intermediate calls, and call ids repeat across turns.
        from aria_engine.transcript import normalize_tool_transcript
        messages = normalize_tool_transcript(messages)

        # NOTE: user message is already persisted (flush) before _build_context
        # is called, so the DB query above includes it — do NOT append again.

        # ── Token budget enforcement ───────────────────────────────────────────────────────────
        # Apply ContextManager's token-aware eviction after the structural
        # cleanup above so that the final context fits within the model's limit.
        model_name = session.model or self.config.default_model
        reserve = session.max_tokens or self.config.default_max_tokens
        max_prompt_tokens = conversation_summary.prompt_limit(session, model_name)
        messages = self._ctx_manager.build_context(
            all_messages=messages,
            max_tokens=max_prompt_tokens,
            model=model_name,
            reserve_tokens=reserve + tool_tokens,  # S-172: the tool schemas go with the messages
        )
        logger.info(
            "Context budget applied: session=%s model=%s max_prompt=%d reserve=%d → %d messages",
            session.id, model_name, max_prompt_tokens, reserve, len(messages),
        )

        # Last step: eviction above can separate tool calls from results.
        return normalize_tool_transcript(messages)

    # ── ARIA-REV-001: Semantic Memory Retrieval ─────────────────────────────
    SEMANTIC_MEMORY_LIMIT = EngineConfig.limits.semantic_memory_limit
    SEMANTIC_MEMORY_MIN_SIMILARITY = EngineConfig.limits.semantic_memory_min_similarity

    async def _retrieve_semantic_memories(
        self,
        db,
        user_message: str,
    ) -> str | None:
        """Query pgvector for memories semantically similar to user_message.

        Returns a formatted string to inject as a system message, or None
        if no relevant memories are found.

        Results are cached by MemoryCacheManager (Tier 2 — 2 min TTL).
        """
        if not user_message or len(user_message.strip()) < 10:
            return None

        try:
            from db.models import SemanticMemory
            from sqlalchemy import select

            # ── Memory cache integration ────────────────────────────────
            try:
                from aria_engine.memory_cache import get_memory_cache
                _mcache = get_memory_cache()
            except Exception:
                _mcache = None

            # Generate embedding for the user message (Tier 1 cached)
            from routers.memories import generate_embedding
            query_embedding = await generate_embedding(user_message, purpose="query")

            # ── Check Tier 2 cache for semantic results ─────────────────
            if _mcache:
                import time as _time
                _sem_t0 = _time.monotonic()
                cached_results = _mcache.get_semantic_results(
                    query_embedding, self.SEMANTIC_MEMORY_LIMIT, self.SEMANTIC_MEMORY_MIN_SIMILARITY
                )
                if cached_results is not None:
                    _mcache.record_semantic_latency(
                        (_time.monotonic() - _sem_t0) * 1000,
                        result_count=len(cached_results),
                        cached=True,
                    )
                    if not cached_results:
                        return None
                    lines = ["[Recalled Memories — relevant context from past experience]"]
                    for mem in cached_results:
                        truncated = mem["content"][:500] + "..." if len(mem["content"]) > 500 else mem["content"]
                        lines.append(f"- [{mem['category']}] {truncated}")
                    logger.info(
                        "Semantic memory injection (cached): %d memories",
                        len(cached_results),
                    )
                    return "\n".join(lines)
            else:
                import time as _time
                _sem_t0 = _time.monotonic()

            distance_col = SemanticMemory.embedding.cosine_distance(query_embedding).label("distance")
            from aria_models.loader import get_embedding_space
            stmt = (
                select(SemanticMemory.content, SemanticMemory.category, SemanticMemory.importance, distance_col)
                .where(SemanticMemory.metadata_json["embedding_space"].astext == get_embedding_space())
                .order_by("distance")
                .limit(self.SEMANTIC_MEMORY_LIMIT)
            )
            result = await db.execute(stmt)
            rows = result.all()

            if not rows:
                if _mcache:
                    _mcache.put_semantic_results(query_embedding, [], self.SEMANTIC_MEMORY_LIMIT, self.SEMANTIC_MEMORY_MIN_SIMILARITY)
                return None

            # Filter by minimum similarity threshold
            relevant = []
            for content, category, importance, distance in rows:
                similarity = 1 - (distance or 1.0)
                if similarity >= self.SEMANTIC_MEMORY_MIN_SIMILARITY:
                    relevant.append((content, category, importance, similarity))

            if not relevant:
                if _mcache:
                    _mcache.put_semantic_results(query_embedding, [], self.SEMANTIC_MEMORY_LIMIT, self.SEMANTIC_MEMORY_MIN_SIMILARITY)
                    _mcache.record_semantic_latency(
                        (_time.monotonic() - _sem_t0) * 1000,
                        result_count=0, cached=False,
                    )
                return None

            # Store results in Tier 2 cache
            if _mcache:
                cache_entries = [
                    {"content": c, "category": cat, "importance": float(imp), "similarity": float(sim)}
                    for c, cat, imp, sim in relevant
                ]
                _mcache.put_semantic_results(query_embedding, cache_entries, self.SEMANTIC_MEMORY_LIMIT, self.SEMANTIC_MEMORY_MIN_SIMILARITY)
                _mcache.record_semantic_latency(
                    (_time.monotonic() - _sem_t0) * 1000,
                    result_count=len(relevant), cached=False,
                )

            # Format as a context block
            lines = ["[Recalled Memories — relevant context from past experience]"]
            for content, category, importance, similarity in relevant:
                # Truncate long memories to keep context manageable
                truncated = content[:500] + "..." if len(content) > 500 else content
                lines.append(f"- [{category}] {truncated}")

            logger.info(
                "Semantic memory injection: %d memories retrieved (top similarity=%.3f)",
                len(relevant),
                relevant[0][3] if relevant else 0,
            )
            return "\n".join(lines)

        except Exception as exc:
            logger.debug("Semantic memory retrieval failed (non-fatal): %s", exc)
            return None

    async def _keepalive(self, websocket: WebSocket, connection_id: str) -> None:
        """Send ping every ws_ping_interval seconds to keep connection alive."""
        try:
            while True:
                await asyncio.sleep(self.config.ws_ping_interval)
                if await self._is_connected(websocket):
                    await self._send_json(websocket, {"type": "pong"})
                else:
                    break
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.warning("Keepalive loop error: %s", e)

    @staticmethod
    async def _is_connected(websocket: WebSocket) -> bool:
        """Check if WebSocket is still connected."""
        return websocket.client_state == WebSocketState.CONNECTED

    @staticmethod
    async def _send_json(websocket: WebSocket, data: dict[str, Any]) -> None:
        """Send JSON data over WebSocket; raise WebSocketDisconnect if socket is gone.

        ARIA-REV-109: 5s send timeout prevents slow/dead clients from blocking.
        """
        if "type" in data:
            data.setdefault("protocol_version", STREAM_PROTOCOL_VERSION)
            trace_id = _stream_trace_id_ctx.get("")
            if trace_id:
                data.setdefault("trace_id", trace_id)
        if websocket.client_state != WebSocketState.CONNECTED:
            raise WebSocketDisconnect(code=1006, reason="client disconnected")
        try:
            await asyncio.wait_for(
                websocket.send_text(json.dumps(data)),
                timeout=5.0,
            )
        except asyncio.TimeoutError:
            raise WebSocketDisconnect(code=1006, reason="send timeout — client too slow")
        except (RuntimeError, WebSocketDisconnect):
            raise WebSocketDisconnect(code=1006, reason="client disconnected during send")
        except Exception as e:
            logger.debug("WS send_json failed: %s", e)

    @property
    def active_connections(self) -> int:
        """Number of active WebSocket connections."""
        return len(self._active_connections)
