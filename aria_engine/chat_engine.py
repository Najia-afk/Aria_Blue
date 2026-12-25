"""
Chat Engine — Native session lifecycle management.

PostgreSQL-backed session lifecycle management.
Features:
- Create/resume/end sessions with full state tracking
- Send messages with LLM completion and tool calling
- Auto-generate session titles from first user message
- Track token counts and costs per message and per session
- Context window integration for conversation history
- Tool call loop: LLM → tool → result → LLM until done

Uses:
- EngineChatSession / EngineChatMessage ORM models (S1-05)
- LLMGateway for completions (S1-02)
- ToolRegistry for function calling (S1-04)
- ThinkingHandler for reasoning tokens (S1-03)
"""
import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, update, func, text
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine import conversation_summary, orchestration
from aria_engine.config import AT_HOME, EngineConfig
from aria_engine.context_manager import make_room, running_task, shorten_result, tool_result_cap, tool_schema_tokens
from aria_engine.deferred import tools_for_turn
from aria_engine.durable_turns import (
    DuplicateTurn,
    QueueReservation,
    authorize_turn_work,
    complete_turn,
    no_answer,
    persist_turn_message,
    require_idle_for_end,
    reset_identity_after_turn,
    track_turn,
)
from aria_engine.exceptions import AllowanceRefusal, SessionError, LLMError, is_allowance_refusal_tool_result
from aria_engine.llm_gateway import LLMGateway, LLMResponse, only_at_home, slow_start_of_agent
from aria_engine.runs import ends_its_run
from aria_engine.session_protection import SessionProtection
from aria_engine.telemetry import log_skill_invocation, _parse_skill_from_tool
from aria_engine.tool_registry import ToolRegistry, ToolResult, capability_refusal
from aria_engine.thinking import extract_thinking_from_response, strip_thinking_from_content
from aria_engine.turn_outcome import (
    ASK_AGAIN, LAST_ROUND, LAST_ROUND_SECONDS, TURN_CUT, UNANSWERED, fault_of, model_failed, unanswered,
)

logger = logging.getLogger("aria.engine.chat")


@dataclass
class ChatResponse:
    """Response from a chat message."""
    message_id: str
    session_id: str
    content: str
    thinking: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    tool_results: list[dict[str, Any]] | None = None
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    finish_reason: str = ""
    iterations: int = 0  # rounds of the tool loop that called tools
    context_compacted: bool = False
    context_notice: str | None = None
    context_tokens_before: int | None = None
    context_tokens_after: int | None = None
    cut_by: str = ""  # which limit of the turn ended it: "time" or "rounds"
    stays_at_home: bool = False  # the session is of class home: no cloud model may be given the answer

    def to_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.message_id,
            "session_id": self.session_id,
            "content": self.content,
            "thinking": self.thinking,
            "tool_calls": self.tool_calls,
            "tool_results": self.tool_results,
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": self.cost_usd,
            "latency_ms": self.latency_ms,
            "finish_reason": self.finish_reason,
            "iterations": self.iterations,
            "context_compacted": self.context_compacted,
            "context_notice": self.context_notice,
            "context_tokens_before": self.context_tokens_before,
            "context_tokens_after": self.context_tokens_after,
        }


async def settings_of_agent(
    db: AsyncSession, config: EngineConfig, agent_id: str | None, *,
    model: str | None = None, temperature: float | None = None, max_tokens: int | None = None,
) -> dict[str, Any]:
    """The model, temperature and length of answer of a new session: what is asked for here, else what
    the Agents page says of the agent, else the defaults. Every place that opens a session asks this."""
    from aria_models.loader import get_model_entry, normalize_model_id
    from db.models import EngineAgentState

    own = await db.get(EngineAgentState, agent_id) if agent_id else None
    if own is not None:
        entry = get_model_entry(own.model)
        if model is None and entry and entry.get("enabled", True):
            model = normalize_model_id(own.model)
        temperature = own.temperature if temperature is None else temperature
        max_tokens = max_tokens or own.max_tokens
    return {
        "model": model or config.default_model,
        "temperature": config.default_temperature if temperature is None else temperature,
        "max_tokens": max_tokens or config.default_max_tokens,
    }


async def budget_with(db: AsyncSession, config: EngineConfig, budget: dict[str, Any], agent_id: str, model: str) -> dict[str, Any]:
    """The bounds of a delegated turn for the model that does it."""
    seconds, at_home = await slow_start_of_agent(db, config, agent_id, model)
    return {**budget, "max_seconds": budget["max_seconds"] + (seconds if at_home else 0)}


class ChatEngine:
    """
    Native chat session lifecycle manager.

    Usage:
        engine = ChatEngine(config, gateway, tool_registry, db_session_factory)

        # Create a new session:
        session = await engine.create_session(agent_id="main", model="configured-model-id")

        # Send a message and get a response:
        response = await engine.send_message(session.id, "Hello, Aria!")

        # Resume an existing session:
        session = await engine.resume_session(session_id)

        # End a session:
        await engine.end_session(session_id)
    """

    # Maximum tool call iterations to prevent infinite loops
    MAX_TOOL_ITERATIONS = EngineConfig.limits.max_tool_iterations

    def _turn_budget(self, session: Any) -> tuple[int, float | None]:
        """Tool-loop bound for this turn: (max iterations, monotonic deadline or None).

        A delegated session carries ``tool_budget`` in its metadata so a specialist
        cannot outlast the orchestrator that is waiting for it.
        """
        budget = (getattr(session, "metadata_json", None) or {}).get("tool_budget")
        if not isinstance(budget, dict):
            return self.MAX_TOOL_ITERATIONS, None
        try:
            iterations = int(budget.get("max_iterations") or self.MAX_TOOL_ITERATIONS)
            seconds = float(budget.get("max_seconds") or 0)
        except (TypeError, ValueError):
            return self.MAX_TOOL_ITERATIONS, None
        return (
            max(1, min(iterations, self.MAX_TOOL_ITERATIONS)),
            time.monotonic() + seconds if seconds > 0 else None,
        )

    # Per-tool consecutive failure cap — after this many failures of the
    # *same* tool in one turn, we inject a rejection so the LLM stops retrying.
    MAX_PER_TOOL_FAILURES = EngineConfig.limits.max_per_tool_failures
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

    # Window (seconds) for deduplicating identical user messages
    DEDUP_WINDOW_SECONDS = 5

    # Messages answered without an agent turn: multi-agent orchestration, and the commands of the chat itself
    SLASH_COMMANDS = {"/roundtable", "/swarm", *conversation_summary.COMMANDS}

    def __init__(
        self,
        config: EngineConfig,
        gateway: LLMGateway,
        tool_registry: ToolRegistry,
        db_session_factory,
        session_protection: SessionProtection | None = None,
    ):
        self.config = config
        self.gateway = gateway
        self.tools = tool_registry
        self._db_factory = db_session_factory
        self._protector = session_protection  # injection + rate-limit guard
        # Optional multi-agent orchestration (set by main.py after init)
        self._roundtable: Any | None = None
        self._swarm: Any | None = None
        self._escalation_router: Any | None = None
        from aria_engine.context_manager import ContextManager
        self._ctx_manager = ContextManager(config)

    def set_roundtable(self, roundtable: Any) -> None:
        """Inject Roundtable instance for /roundtable slash command."""
        self._roundtable = roundtable

    def set_swarm(self, swarm: Any) -> None:
        """Inject SwarmOrchestrator instance for /swarm slash command."""
        self._swarm = swarm

    def set_escalation_router(self, router: Any) -> None:
        """Inject EngineRouter for auto-escalation detection."""
        self._escalation_router = router  # async sessionmaker

    async def create_session(
        self,
        agent_id: str = "main",
        model: str | None = None,
        session_type: str = "interactive",
        title: str | None = None,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        context_window: int = 50,
        metadata: dict[str, Any] | None = None,
        privacy_mode: str = "normal",
        scope: Any = None,
    ) -> dict[str, Any]:
        """
        Create a new chat session.

        Args:
            agent_id: Agent owning this session.
            model: LLM model to use (defaults to the agent's own, then config.default_model).
            session_type: 'interactive', 'cron', 'subagent', etc.
            system_prompt: Override system prompt (normally assembled by PromptAssembler).
            temperature: Override temperature (defaults to the agent's own).
            max_tokens: Override max tokens (defaults to the agent's own).
            context_window: Number of messages to keep in context.
            metadata: Arbitrary JSON metadata.
            privacy_mode: 'private' for a session that is not kept (S-176); it gets the fixed title.
            scope: owner, class and provenance of the session (S-175, memory_scope.Scope); the
                column defaults when None.

        Returns:
            Dict with session fields (id, agent_id, model, status, …).
        """
        from aria_engine import private_session
        from db.models import EngineChatSession

        session_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        scoped = {} if scope is None else {
            "owner_id": scope.owner_id, "sensitivity": scope.sensitivity, "provenance": scope.reader}
        async with self._db_factory() as db:
            settings = await settings_of_agent(
                db, self.config, agent_id, model=model, temperature=temperature, max_tokens=max_tokens)
            if isinstance(budget := (metadata or {}).get("tool_budget"), dict) and budget.get("max_seconds"):
                metadata = {**metadata, "tool_budget": await budget_with(db, self.config, budget, agent_id, settings["model"])}
            if await only_at_home(db, agent_id):
                scoped["sensitivity"] = AT_HOME
            session = EngineChatSession(
                **scoped,
                id=session_id,
                agent_id=agent_id,
                session_type=session_type,
                privacy_mode=privacy_mode,
                title=private_session.TITLE if privacy_mode == private_session.PRIVATE else title,
                **settings,
                context_window=context_window,
                system_prompt=system_prompt,
                status="active",
                message_count=0,
                total_tokens=0,
                total_cost=0,
                metadata_json={"origin": "api", **conversation_summary.without_summary(metadata or {})},
                created_at=now,
                updated_at=now,
            )
            db.add(session)
            await db.commit()
            await db.refresh(session)

            logger.info(
                "Created session %s for agent=%s model=%s",
                session_id, agent_id, session.model,
            )

            return self._session_to_dict(session)

    async def resume_session(self, session_id: str | uuid.UUID) -> dict[str, Any]:
        """
        Resume an existing session by ID.

        Raises SessionError if session not found or already ended.
        Returns session dict with message history.
        """
        from db.models import EngineChatSession, EngineChatMessage

        sid = uuid.UUID(str(session_id)) if not isinstance(session_id, uuid.UUID) else session_id

        async with self._db_factory() as db:
            result = await db.execute(
                select(EngineChatSession).where(EngineChatSession.id == sid)
            )
            session = result.scalar_one_or_none()

            if session is None:
                raise SessionError(f"Session {sid} not found")

            if session.status == "ended":
                raise SessionError(f"Session {sid} has already ended")

            # Load messages ordered by creation time
            msg_result = await db.execute(
                select(EngineChatMessage)
                .where(EngineChatMessage.session_id == sid)
                .order_by(EngineChatMessage.created_at.asc())
            )
            messages = msg_result.scalars().all()

            session_dict = self._session_to_dict(session)
            session_dict["messages"] = [self._message_to_dict(m) for m in messages]
            return session_dict

    async def end_session(self, session_id: str | uuid.UUID) -> dict[str, Any]:
        """
        End (close) a session. Marks status='ended' and sets ended_at.

        A private session loses its messages here (S-176): the dict then says how many.

        Returns the final session dict.
        """
        from aria_engine import private_session
        from db.models import EngineChatSession

        sid = uuid.UUID(str(session_id)) if not isinstance(session_id, uuid.UUID) else session_id
        now = datetime.now(timezone.utc)

        async with self._db_factory() as db:
            result = await db.execute(
                select(EngineChatSession).where(EngineChatSession.id == sid)
            )
            session = result.scalar_one_or_none()

            if session is None:
                raise SessionError(f"Session {sid} not found")

            deleted = None
            if private_session.is_private(session):
                _, deleted = await private_session.forget_messages(db, EngineChatSession.id == sid)
                await db.commit()
            else:
                session = (await db.execute(
                    select(EngineChatSession)
                    .where(EngineChatSession.id == sid)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )).scalar_one_or_none()
                if session is None:
                    raise SessionError(f"Session {sid} not found")
                if session.status == "ended":
                    raise SessionError(f"Session {sid} has already ended")
                await require_idle_for_end(db, session)
                session.status = "ended"
                session.ended_at = now
                session.updated_at = now
                await db.commit()
            await db.refresh(session)

            logger.info("Ended session %s", sid)
            ended = self._session_to_dict(session)
            if deleted is not None:
                ended["messages_deleted"] = deleted
            return ended

    @reset_identity_after_turn
    @ends_its_run
    async def send_message(
        self,
        session_id: str | uuid.UUID,
        content: str,
        *,
        enable_thinking: bool = False,
        enable_tools: bool = True,
        context_messages: list[dict[str, str]] | None = None,
        actor_principal_id: uuid.UUID | str | None = None,
        client_message_id: str | None = None,
        external_actor_context: dict[str, Any] | None = None,
        attachment_ids: list[str] | None = None,
        reservation: QueueReservation | None = None,
        server_notice: dict[str, Any] | None = None,
    ) -> ChatResponse:
        """
        Send a user message and get an assistant response.

        Flow:
        1. Persist user message to DB
        2. Build message list (system prompt + context window)
        3. Call LLMGateway.complete() with tools
        4. If tool_calls returned — execute each, append results, re-call LLM
        5. Persist assistant message (and tool messages) to DB
        6. Update session counters (message_count, total_tokens, total_cost)
        7. Auto-generate title from first user message if none set
        8. Return ChatResponse

        Args:
            session_id: Target session.
            content: User message text.
            enable_thinking: Request reasoning tokens from the model.
            enable_tools: Whether to provide tool definitions to the LLM.
            context_messages: Pre-built context (from ContextManager). If None,
                              loads last N messages from DB.
            external_actor_context: Explicit task request/context for a peer turn;
                                    excludes parent-session history and memory recall.
            reservation: One server-owned durable chat queue claim.
            server_notice: The server starts this turn itself and wrote ``content``; what it is about.

        Returns:
            ChatResponse with assistant content, thinking, tool_calls, usage.
        """
        from db.models import EngineChatSession, EngineChatMessage

        sid = uuid.UUID(str(session_id)) if not isinstance(session_id, uuid.UUID) else session_id
        external_actor_id = uuid.UUID(str(actor_principal_id)) if actor_principal_id else None
        if external_actor_id is not None:
            enable_tools = False  # the answer goes to the peer: it cannot ask her to read or do anything for it
        overall_start = time.monotonic()

        async with self._db_factory() as db:
            # ── 1. Load session ───────────────────────────────────────────
            statement = select(EngineChatSession).where(EngineChatSession.id == sid)
            if attachment_ids:
                statement = statement.with_for_update(read=True, key_share=True)
            result = await db.execute(statement)
            session = result.scalar_one_or_none()
            if session is None:
                raise SessionError(f"Session {sid} not found")
            # S-220a: the API calls made by this turn's tools name the agent and the session.
            from aria_skills.turn_identity import begin_turn
            begin_turn(session.agent_id, sid)
            # S-147: the provider requests of this turn carry the class of its session.
            from aria_engine.allowance import begin_turn as begin_allowance_turn
            begin_allowance_turn(session)
            from aria_engine.llm_gateway import begin_turn as begin_model_turn
            await begin_model_turn(db, session.agent_id, getattr(session, "sensitivity", None))
            # DA-4: the turn of a scheduled or a delegated session belongs to a run.
            from aria_engine.runs import begin_turn as begin_run_turn
            await begin_run_turn(self._db_factory, session)
            if session.status == "ended":
                raise SessionError(f"Session {sid} has ended — create a new session")
            attachments = []
            if attachment_ids:
                from aria_engine import chat_attachments
                if content.strip().lower().startswith(("/roundtable", "/swarm")) or conversation_summary.command_of(content):
                    raise chat_attachments.AttachmentError("Send slash commands separately from attachments.")
                attachments = await chat_attachments.prepare_for_send(
                    db, session, attachment_ids, session.model or self.config.default_model,
                )

            # ── 1b. Session protection: injection check + rate limiting ───────────
            if self._protector is not None and (content or attachments):
                from aria_engine.session_protection import is_job_text
                protected_content = (
                    chat_attachments.content(str(sid), content, attachments, images=False)[0]["text"]
                    if attachments else content
                )
                await self._protector.validate_and_check(
                    session_id=str(sid),
                    agent_id=session.agent_id or "unknown",
                    role="user",
                    content=protected_content,
                    # S-15S.2: only a job's text is sent with the argument; any other call is as before.
                    **({"job_text": True} if is_job_text(session) else {}),
                )
            elif self._protector is None:
                logger.critical(
                    "SessionProtection is NOT configured — injection checks "
                    "and rate limiting are DISABLED for session %s",
                    sid,
                )

            # ── 2. Atomically persist the input and durable turn origin. ─
            now = datetime.now(timezone.utc)
            user_msg_id = uuid.uuid4()
            user_msg = EngineChatMessage(
                id=user_msg_id,
                session_id=sid,
                role="user",
                participant_kind=("external_actor" if external_actor_id else
                                  orchestration.SERVER_NOTICE if server_notice else None),
                actor_principal_id=external_actor_id,
                client_message_id=client_message_id,
                content=content,
                metadata_json={
                    **({"attachments": [chat_attachments.public(item) for item in attachments]} if attachments else {}),
                    **({"server_notice": server_notice} if server_notice else {}),
                },
                created_at=now,
            )

            from aria_engine.allowance import turn_class

            def update_start(locked_session):
                if not locked_session.title and (locked_session.message_count or 0) == 0:
                    locked_session.title = self._generate_title(content)
                locked_session.message_count = (locked_session.message_count or 0) + 1
                locked_session.updated_at = now

            try:
                tracked_turn = await track_turn(
                    db,
                    session_id=sid,
                    user_message=user_msg,
                    request_class=turn_class(),
                    reservation=reservation,
                    duplicate_window_seconds=(
                        self.DEDUP_WINDOW_SECONDS if not attachments else None
                    ),
                    update_session=update_start,
                )
            except DuplicateTurn as exc:
                raise SessionError(
                    "Duplicate message — same content or client message ID was already used"
                ) from exc

            user_msg_id = tracked_turn.user_message_id
            session = (await db.execute(
                select(EngineChatSession)
                .where(EngineChatSession.id == sid)
                .execution_options(populate_existing=True)
            )).scalar_one()
            await authorize_turn_work(self._db_factory, tracked_turn)

            # ── 2b. Slash command ─────────────────────────────────────────
            slash_result = await self._handle_slash_command(
                db, session, sid, content, overall_start
            ) if not attachments and external_actor_id is None else None
            if slash_result is not None:
                assistant_msg = EngineChatMessage(
                    id=uuid.UUID(slash_result.message_id),
                    session_id=sid,
                    role="assistant",
                    content=slash_result.content,
                    thinking=slash_result.thinking,
                    model=slash_result.model,
                    tokens_input=slash_result.input_tokens,
                    tokens_output=slash_result.output_tokens,
                    cost=slash_result.cost_usd,
                    latency_ms=slash_result.latency_ms,
                    metadata_json={
                        "turn_id": str(tracked_turn.turn_id),
                        "turn_phase": "final",
                        "turn_completion": {
                            "user_message_id": str(tracked_turn.user_message_id),
                            "finish_reason": slash_result.finish_reason,
                        },
                    },
                    created_at=datetime.now(timezone.utc),
                )

                def update_slash_result(locked_session):
                    locked_session.message_count = (locked_session.message_count or 0) + 1
                    locked_session.total_tokens = (
                        (locked_session.total_tokens or 0) + slash_result.total_tokens
                    )
                    locked_session.total_cost = (
                        float(locked_session.total_cost or 0) + slash_result.cost_usd
                    )
                    locked_session.updated_at = datetime.now(timezone.utc)

                await complete_turn(
                    db,
                    tracked_turn,
                    assistant_msg,
                    update_session=update_slash_result,
                )
                return slash_result

            # ── 3. Build conversation context ─────────────────────────────
            # The tools come first: their schemas go with every request and count against the budget (S-172).
            # Filter tools by agent's allowed skills (capability matching)
            allowed_skills = None
            if enable_tools and session.agent_id:
                allowed_skills = await self.tools.get_allowed_skills(db, session.agent_id)

            tools_for_llm = (
                self.tools.get_tools_for_llm(filter_skills=allowed_skills)
                if enable_tools
                else None
            )
            # S-271: what this turn carries. The registry's own list, skills and execute while the setting is off.
            turn_tools = await tools_for_turn(
                self.config, self.tools, self._db_factory, session.agent_id, tools_for_llm, allowed_skills,
                getattr(session, "system_prompt", None),
                scope_id=str(
                    getattr(session, "id", getattr(session, "session_id", "")) or ""
                ),
            )
            tools_for_llm, allowed_skills = turn_tools.carried, turn_tools.allowed_skills
            if external_actor_id is not None:
                messages = await self._build_actor_context(
                    db, session, content, external_actor_context or {},
                )
            elif context_messages is not None:
                messages = list(context_messages)
                if attachments:
                    messages.append({"role": "user", "content": chat_attachments.content(str(sid), content, attachments)})
            else:
                messages = await self._build_context(
                    db, session, content,
                    tool_tokens=tool_schema_tokens(
                        self.gateway, session.model or self.config.default_model,
                        turn_tools.for_model(session.model or self.config.default_model),
                    ),
                    turn=tracked_turn,
                )
            if attachments:
                expected = chat_attachments.content(str(sid), content, attachments)
                if not any(item.get("role") == "user" and item.get("content") == expected for item in messages):
                    raise chat_attachments.AttachmentError("Attachments exceed the selected model's context budget.")

            if external_actor_id is None:
                messages = orchestration.with_results(
                    messages, await orchestration.results_for_turn(self._db_factory, session, tracked_turn))

            # The task of this turn stays whatever happens to the rest; one tool result cannot fill the model.
            # What is stored and shown stays whole.
            task = running_task(messages)
            result_cap = tool_result_cap(self._get_model_token_limits(session.model or self.config.default_model)[1])

            # ── 4. LLM completion with tool-call loop ─────────────────────
            accumulated_tool_calls: list[dict[str, Any]] = []
            accumulated_tool_results: list[dict[str, Any]] = []
            # Per-tool failure tracking (P0 — prevent infinite retry loops)
            tool_failure_counts: dict[str, int] = {}
            delegation_failures = 0
            delegation_blocked_reason: str | None = None
            delegation_guidance_added = False
            intermediate_assistant_count = 0
            total_input_tokens = 0
            total_output_tokens = 0
            total_cost = 0.0
            answered_by = session.model
            accounted_input_tokens = 0
            accounted_output_tokens = 0
            accounted_cost = 0.0
            final_content = ""
            final_thinking = None
            thinking_parts: list[str] = []
            thinking_length = 0
            activity_steps: list[dict[str, int]] = []
            final_finish_reason = ""
            context_compaction_meta: dict[str, Any] | None = None
            # Execution trace for UI graph reconstruction
            _exec_trace: dict[str, Any] = {
                "iterations": 0,
                "tools": [],
                "nodes": [],
                "edges": [],
            }

            max_iterations, turn_deadline = self._turn_budget(session)
            budget_exhausted, cut_by = False, ""
            asked_again = False

            for iteration in range(max_iterations):
                if turn_deadline is not None and time.monotonic() > turn_deadline:
                    budget_exhausted = True
                    break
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
                                "available in this session and provide a concrete final answer now."
                            ),
                        })
                        delegation_guidance_added = True

                # ── ST-15: Pre-flight token guard ─────────────────────────────
                # S-172: the schemas sent with this request count against the limits.
                _tool_tokens = tool_schema_tokens(
                    self.gateway, session.model or self.config.default_model,
                    active_tools if turn_tools.for_model(session.model or self.config.default_model) is turn_tools.carried else light_tools,
                )
                _iter_tokens = self.gateway.estimate_tokens_for_messages(
                    model=session.model or self.config.default_model,
                    messages=messages,
                ) + _tool_tokens
                _soft_lim, _hard_lim = self._get_model_token_limits(
                    session.model or self.config.default_model
                )
                if _iter_tokens > _hard_lim:
                    _tokens_before = _iter_tokens
                    # Try one emergency shrink pass before aborting the turn.
                    messages, _iter_tokens = await self._shrink_context_to_fit_hard_limit(
                        db=db,
                        session=session,
                        messages=messages,
                        hard_limit=_hard_lim - _tool_tokens,  # what the schemas leave to the messages
                        token_count=_iter_tokens - _tool_tokens,
                        allow_session_compression=external_actor_id is None,
                        turn=tracked_turn,
                        task=task,
                    )
                    _iter_tokens += _tool_tokens
                    if _iter_tokens > _hard_lim:
                        logger.error(
                            "Pre-flight hard limit: session=%s tokens=%d > hard_limit=%d — aborting turn",
                            sid, _iter_tokens, _hard_lim,
                        )
                        final_content = (
                            "This conversation has grown too long for me to continue reliably "
                            f"({_iter_tokens:,} tokens). Please start a new session "
                            "or send /compact to fold its older part into a summary."
                        )
                        break
                    model_name = session.model or self.config.default_model
                    context_compaction_meta = {
                        "mode": "hard_limit_shrink",
                        "tokens_before": _tokens_before,
                        "tokens_after": _iter_tokens,
                        "hard_limit": _hard_lim,
                        "model": model_name,
                        "notice": (
                            "Auto-compacted context to fit model limit "
                            f"({_tokens_before:,} -> {_iter_tokens:,} tokens)."
                        ),
                    }
                    logger.warning(
                        "Hard limit avoided via emergency context shrink: session=%s tokens=%d <= %d",
                        sid,
                        _iter_tokens,
                        _hard_lim,
                    )
                if _iter_tokens > _soft_lim and iteration == 0:
                    _pct = int(_iter_tokens / _hard_lim * 100)
                    messages.append({
                        "role": "system",
                        "content": (
                            f"[CONTEXT MONITOR] This conversation is at {_pct}% of your "
                            f"memory capacity ({_iter_tokens:,} / {_hard_lim:,} tokens). "
                            "You MUST: (1) keep your response concise, (2) avoid unnecessary "
                            "tool calls that produce large outputs, (3) consider informing the "
                            "user that starting a new session would give you a fresh memory."
                        ),
                    })
                    logger.warning(
                        "Soft token limit reached: session=%s tokens=%d (%d%% of %d)",
                        sid, _iter_tokens, _pct, _hard_lim,
                    )

                try:
                    await db.commit()
                    await authorize_turn_work(self._db_factory, tracked_turn)
                    # A budgeted turn waits for the model until its time is over: the last round needs what is left.
                    llm_response: LLMResponse = await asyncio.wait_for(self.gateway.complete(
                        messages=messages,
                        model=session.model,
                        temperature=session.temperature,
                        max_tokens=session.max_tokens,
                        tools=active_tools,
                        **({"tools_at_home": light_tools} if light_tools is not None else {}),
                        enable_thinking=enable_thinking,
                        **({"strict_model": True} if attachments or any(
                            isinstance(m.get("content"), list) for m in messages) else {}),
                    ), None if turn_deadline is None else max(1.0, turn_deadline - time.monotonic()))
                except asyncio.TimeoutError:
                    budget_exhausted = True
                    break
                except AllowanceRefusal as e:  # kept back by the allowance: its own text, no failure of a model
                    logger.warning("Request not sent in session %s: %s", sid, e)
                    raise SessionError(str(e)) from e
                except LLMError as e:
                    logger.error("LLM call failed in session %s: %s", sid, e)
                    no_answer(model_failed(e))
                    raise SessionError(f"LLM call failed: {e}") from e

                total_input_tokens += llm_response.input_tokens
                total_output_tokens += llm_response.output_tokens
                total_cost += llm_response.cost_usd
                answered_by = getattr(llm_response, "answered_by", "") or answered_by
                final_content = llm_response.content
                final_thinking = llm_response.thinking or final_thinking
                if llm_response.thinking:
                    thinking_parts.append(llm_response.thinking)
                    thinking_length += len(llm_response.thinking)
                activity_steps.append({
                    "end": thinking_length,
                    "first_call": len(accumulated_tool_calls),
                })
                final_finish_reason = llm_response.finish_reason

                # Telemetry → aria_data.model_usage: the gateway writes one row per attempt
                # (LLMGateway._record_attempt); nothing is written here.

                # No tool calls — done, unless what is there is no answer: then it is asked once more.
                if not llm_response.tool_calls:
                    fault = fault_of(final_content)
                    if fault and not asked_again and iteration + 1 < max_iterations:
                        logger.warning("Session %s: no answer (%s), asked once more", sid, fault)
                        asked_again = True
                        messages += [{"role": "assistant", "content": final_content or "(empty)"},
                                     {"role": "user", "content": ASK_AGAIN[fault]}]
                        continue
                    break

                # ── 4a. Execute tool calls ────────────────────────────────
                _exec_trace["iterations"] = iteration + 1
                # Add LLM node to trace
                _llm_nid = f"llm_{iteration + 1}"
                _exec_trace["nodes"].append({
                    "id": _llm_nid, "label": f"LLM #{iteration + 1}",
                    "shape": "box", "level": iteration + 1,
                    "color": {"background": "#1e2d3a", "border": "#4a9eed"},
                    "font": {"color": "#4a9eed", "size": 12},
                })
                if iteration > 0:
                    # Connect previous iteration's tool nodes → this LLM node
                    prev_tools = [n["id"] for n in _exec_trace["nodes"] if n["id"].startswith("tool_") and n.get("_iter") == iteration]
                    for pt in prev_tools:
                        _exec_trace["edges"].append({"from": pt, "to": _llm_nid, "label": "result", "arrows": "to", "font": {"size": 10, "color": "#888"}})
                accumulated_tool_calls.extend(llm_response.tool_calls)

                # Append assistant message with tool_calls to conversation
                assistant_entry: dict[str, Any] = {
                    "role": "assistant",
                    "content": llm_response.content or "",
                    "tool_calls": llm_response.tool_calls,
                }
                # Include thinking so models that require reasoning_content
                # on tool-call messages (e.g. Kimi) don't reject the request
                if llm_response.thinking or final_thinking:
                    assistant_entry["reasoning_content"] = llm_response.thinking or final_thinking
                messages.append(assistant_entry)

                # Persist intermediate assistant message so tool results
                # aren't orphaned if the session ends mid-iteration.
                intermediate_msg = EngineChatMessage(
                    id=uuid.uuid4(),
                    session_id=sid,
                    role="assistant",
                    content=llm_response.content or "",
                    thinking=llm_response.thinking or None,
                    tool_calls=llm_response.tool_calls,
                    model=session.model,
                    tokens_input=llm_response.input_tokens,
                    tokens_output=llm_response.output_tokens,
                    cost=llm_response.cost_usd,
                    latency_ms=int((time.monotonic() - overall_start) * 1000),
                    metadata_json={
                        "turn_id": str(tracked_turn.turn_id),
                        "turn_phase": "intermediate",
                    },
                    created_at=datetime.now(timezone.utc),
                )

                def update_intermediate(locked_session):
                    locked_session.message_count = (locked_session.message_count or 0) + 1
                    locked_session.total_tokens = (
                        (locked_session.total_tokens or 0)
                        + int(llm_response.input_tokens or 0)
                        + int(llm_response.output_tokens or 0)
                    )
                    locked_session.total_cost = (
                        float(locked_session.total_cost or 0)
                        + float(llm_response.cost_usd or 0)
                    )
                    locked_session.updated_at = datetime.now(timezone.utc)

                await persist_turn_message(
                    db,
                    tracked_turn,
                    intermediate_msg,
                    update_session=update_intermediate,
                )
                accounted_input_tokens += int(llm_response.input_tokens or 0)
                accounted_output_tokens += int(llm_response.output_tokens or 0)
                accounted_cost += float(llm_response.cost_usd or 0)
                intermediate_assistant_count += 1

                for tc in llm_response.tool_calls:
                    fn_name = tc["function"]["name"]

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

                    # ── Per-tool failure cap ──────────────────────────────
                    elif tool_failure_counts.get(fn_name, 0) >= self.MAX_PER_TOOL_FAILURES:
                        logger.warning(
                            "Tool %s failed %d times in session %s — blocking further calls",
                            fn_name, tool_failure_counts[fn_name], sid,
                        )
                        tool_result = ToolResult(
                            tool_call_id=tc["id"],
                            name=fn_name,
                            content=json.dumps({
                                "error": f"Tool '{fn_name}' has failed "
                                f"{tool_failure_counts[fn_name]} consecutive times "
                                "this turn. Do NOT call it again — use an "
                                "alternative approach or inform the user."
                            }),
                            success=False,
                            error_type="FailureCapExceeded",
                        )
                    # Capability enforcement: reject tools outside agent's skills
                    elif allowed_skills:
                        skill_part = fn_name.split("__")[0] if "__" in fn_name else ""
                        if skill_part and skill_part not in allowed_skills:
                            logger.warning(
                                "Agent %s blocked from tool %s (skill %s not in %s)",
                                session.agent_id, fn_name, skill_part, allowed_skills,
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
                        await db.commit()
                        await authorize_turn_work(self._db_factory, tracked_turn)
                        tool_result = await turn_tools.execute(
                            tool_call_id=tc["id"],
                            function_name=fn_name,
                            arguments=tc["function"]["arguments"],
                        )

                    # Track tool in exec trace
                    _tn_id = f"tool_{tc['id']}"
                    _tcolor = {"background": "#1e3a2f", "border": "#2ea86f"} if tool_result.success else {"background": "#3a1e1e", "border": "#d44a4a"}
                    _exec_trace["tools"].append({
                        "name": fn_name, "id": tc["id"],
                        "success": tool_result.success,
                        "duration_ms": tool_result.duration_ms,
                    })
                    _exec_trace["nodes"].append({
                        "id": _tn_id, "label": fn_name.replace("_", "\n"),
                        "shape": "diamond", "level": iteration + 1.5,
                        "color": _tcolor,
                        "font": {"color": _tcolor["border"], "size": 11},
                        "_iter": iteration + 1,
                    })
                    _exec_trace["edges"].append({"from": f"llm_{iteration + 1}", "to": _tn_id, "label": "call", "arrows": "to", "font": {"size": 10, "color": "#888"}})

                    # Track per-tool failures for circuit-break
                    if tool_result.success:
                        tool_failure_counts.pop(fn_name, None)
                    elif not (self._is_delegation_tool(fn_name)
                              and is_allowance_refusal_tool_result(tool_result.content)):
                        tool_failure_counts[fn_name] = tool_failure_counts.get(fn_name, 0) + 1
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
                                    "Session %s delegation blocked after %d failure(s): %s",
                                    sid,
                                    delegation_failures,
                                    delegation_blocked_reason,
                                )

                    # Telemetry → aria_data.skill_invocations
                    asyncio.ensure_future(log_skill_invocation(
                        self._db_factory,
                        skill_name=_parse_skill_from_tool(fn_name),
                        tool_name=fn_name,
                        agent_id=session.agent_id,
                        duration_ms=tool_result.duration_ms,
                        success=tool_result.success,
                        error_type=(tool_result.error_type or "UnclassifiedToolError") if not tool_result.success else None,
                        model_used=session.model,
                        result_count=getattr(tool_result, "result_count", None),
                    ))

                    # Append tool result to conversation for next LLM turn
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_result.tool_call_id,
                        "content": shorten_result(tool_result.content, result_cap),
                    })

                    # Persist tool result as a message
                    tool_msg = EngineChatMessage(
                        id=uuid.uuid4(),
                        session_id=sid,
                        role="tool",
                        content=tool_result.content,
                        tool_results={"tool_call_id": tc["id"], "name": tc["function"]["name"]},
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
                        db, tracked_turn, tool_msg, update_session=update_tool_result,
                    )
                    accumulated_tool_results.append({
                        "tool_call_id": tool_result.tool_call_id,
                        "name": tool_result.name,
                        "content": tool_result.content,
                        "success": tool_result.success,
                        "duration_ms": tool_result.duration_ms,
                    })

            # ── 4b. The loop ended at its bound, or there is no answer yet: a plain last round without tools ──
            if intermediate_assistant_count >= max_iterations:
                budget_exhausted = True
            fault = fault_of(final_content)
            if (
                delegation_blocked_reason is not None
                or (fault and (budget_exhausted or not asked_again))
                or (final_content.rstrip().endswith(":") and accumulated_tool_calls)
                or self._looks_like_promised_action_without_execution(final_content)
            ):
                logger.warning(
                    "Session %s: last round without tools (content=%r, iterations=%d, budget=%s, delegation_blocked=%s)",
                    sid, final_content[:60], iteration + 1, budget_exhausted, bool(delegation_blocked_reason),
                )
                if budget_exhausted:
                    messages.append({"role": "user", "content": LAST_ROUND})
                elif fault:
                    messages += [{"role": "assistant", "content": final_content or "(empty)"},
                                 {"role": "user", "content": ASK_AGAIN[fault]}]
                if delegation_blocked_reason:
                    messages.append({
                        "role": "system",
                        "content": (
                            "End this turn now with a direct answer. "
                            "Delegation is unavailable. "
                            "State limits explicitly and do not promise future actions."
                        ),
                    })
                for last_try in range(2 if budget_exhausted else 1):
                    try:
                        await db.commit()
                        await authorize_turn_work(self._db_factory, tracked_turn)
                        summary_response: LLMResponse = await asyncio.wait_for(self.gateway.complete(
                            messages=messages,
                            model=session.model,
                            temperature=session.temperature,
                            max_tokens=session.max_tokens,
                            tools=None,  # No tools — force a plain text answer
                            enable_thinking=False,
                            call_kind="summary",
                            **({"strict_model": True} if attachments or any(
                                isinstance(m.get("content"), list) for m in messages) else {}),
                        ), None if turn_deadline is None else LAST_ROUND_SECONDS)
                    except SessionError:
                        raise
                    except Exception as e:
                        logger.error("Last round failed in session %s: %s", sid, type(e).__name__)
                        continue
                    total_input_tokens += summary_response.input_tokens
                    total_output_tokens += summary_response.output_tokens
                    total_cost += summary_response.cost_usd
                    fault = fault_of(summary_response.content)
                    if not fault:
                        final_content = summary_response.content
                        final_finish_reason = summary_response.finish_reason
                        break
                    messages += [{"role": "assistant", "content": summary_response.content or "(empty)"},
                                 {"role": "user", "content": ASK_AGAIN[fault]}]
                if not final_content.strip() and delegation_blocked_reason:
                    final_content = (
                        "I could not delegate this task because the sub-agent channel is unavailable "
                        f"({delegation_blocked_reason}). I continued with direct tools in this session. "
                        "Please retry delegation in a new turn after the agent channel recovers."
                    )
            fault = fault_of(final_content)

            if fault:
                final_content = unanswered(fault, bool(accumulated_tool_calls))
                final_finish_reason = UNANSWERED
            elif budget_exhausted:
                # The engine ended the tool loop (time limit, or every allowed round called tools):
                # the answer is not the model's own end of the turn, and the response says so (S-167).
                final_finish_reason = TURN_CUT
                cut_by = "rounds" if intermediate_assistant_count >= max_iterations else "time"

            final_content = self._apply_tool_result_consistency_guards(
                final_content,
                accumulated_tool_results,
            )

            # ── 5. Persist assistant message ──────────────────────────────
            elapsed_ms = int((time.monotonic() - overall_start) * 1000)

            # Finalize exec trace
            _trace_meta: dict[str, Any] = {}
            if context_compaction_meta:
                _trace_meta["context_compaction"] = context_compaction_meta
            if _exec_trace["tools"]:
                _resp_label = f"Response\n{(elapsed_ms / 1000):.1f}s" if elapsed_ms else "Response"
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
                    _from = f"llm_{_exec_trace['iterations']}" if _exec_trace["iterations"] else "llm_1"
                    _exec_trace["edges"].append({"from": _from, "to": "response", "arrows": "to"})
                _exec_trace["latency_ms"] = elapsed_ms
                _exec_trace["total_tools"] = len(_exec_trace["tools"])
                # Strip internal _iter tag from nodes before serializing
                for n in _exec_trace["nodes"]:
                    n.pop("_iter", None)
                _trace_meta = {"exec_trace": _exec_trace}

            final_thinking = "".join(thinking_parts) or None
            if activity_steps and (final_thinking or accumulated_tool_calls):
                _trace_meta["activity_steps"] = activity_steps

            # This links the turn's messages; it is not executor or claim authentication.
            _trace_meta["turn_completion"] = {"user_message_id": str(user_msg_id)}
            _trace_meta["turn_id"] = str(tracked_turn.turn_id)
            _trace_meta["turn_phase"] = "final"
            if isinstance(final_finish_reason, str) and final_finish_reason:
                _trace_meta["turn_completion"]["finish_reason"] = final_finish_reason

            assistant_msg_id = uuid.uuid4()
            assistant_msg = EngineChatMessage(
                id=assistant_msg_id,
                session_id=sid,
                role="assistant",
                content=final_content,
                thinking=final_thinking,
                tool_calls=accumulated_tool_calls if accumulated_tool_calls else None,
                tool_results=accumulated_tool_results if accumulated_tool_results else None,
                model=answered_by,
                tokens_input=total_input_tokens,
                tokens_output=total_output_tokens,
                cost=total_cost,
                latency_ms=elapsed_ms,
                metadata_json=_trace_meta if _trace_meta else {},
                created_at=datetime.now(timezone.utc),
            )

            # ── 6. Update session counters ────────────────────────────────
            input_token_delta = total_input_tokens - accounted_input_tokens
            output_token_delta = total_output_tokens - accounted_output_tokens
            cost_delta = total_cost - accounted_cost

            def update_final(locked_session):
                locked_session.message_count = (locked_session.message_count or 0) + 1
                locked_session.total_tokens = (
                    (locked_session.total_tokens or 0)
                    + input_token_delta
                    + output_token_delta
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

            logger.info(
                "Message in session %s: in=%d out=%d cost=%.6f latency=%dms tools=%d",
                sid, total_input_tokens, total_output_tokens,
                total_cost, elapsed_ms, len(accumulated_tool_calls),
            )
            conversation_summary.after_turn(self, session, messages, tools_for_llm, shrunk=bool(context_compaction_meta))

            return ChatResponse(
                message_id=str(assistant_msg_id),
                session_id=str(sid),
                content=final_content,
                thinking=final_thinking,
                tool_calls=accumulated_tool_calls if accumulated_tool_calls else None,
                tool_results=accumulated_tool_results if accumulated_tool_results else None,
                model=answered_by or "",
                input_tokens=total_input_tokens,
                output_tokens=total_output_tokens,
                total_tokens=total_input_tokens + total_output_tokens,
                cost_usd=total_cost,
                latency_ms=elapsed_ms,
                finish_reason=final_finish_reason,
                iterations=intermediate_assistant_count,
                cut_by=cut_by,
                stays_at_home=getattr(session, "sensitivity", None) == AT_HOME,
                context_compacted=bool(context_compaction_meta),
                context_notice=(
                    context_compaction_meta.get("notice")
                    if context_compaction_meta
                    else None
                ),
                context_tokens_before=(
                    int(context_compaction_meta.get("tokens_before"))
                    if context_compaction_meta
                    and context_compaction_meta.get("tokens_before") is not None
                    else None
                ),
                context_tokens_after=(
                    int(context_compaction_meta.get("tokens_after"))
                    if context_compaction_meta
                    and context_compaction_meta.get("tokens_after") is not None
                    else None
                ),
            )

    # ── Private helpers ───────────────────────────────────────────────────

    async def _build_actor_context(
        self,
        db: AsyncSession,
        session,
        current_content: str,
        external_actor_context: dict[str, Any],
    ) -> list[dict[str, str]]:
        """Build a peer-triggered turn from Aria's prompt and only the task grant."""
        from aria_engine.focus_overlay import apply_focus_addon, resolve_focus_addon

        system_prompt = apply_focus_addon(
            session.system_prompt or "",
            await resolve_focus_addon(db, session.agent_id),
        )
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({
            "role": "system",
            "content": (
                "This is an external collaboration turn. Use only this task request, its explicitly "
                "granted context, and the peer's message for this turn. Do not rely on prior messages "
                "or recalled conversations from the parent session."
            ),
        })
        messages.append({
            "role": "system",
            "content": "Explicit external actor task context:\n" + json.dumps(
                external_actor_context, ensure_ascii=False, sort_keys=True, default=str,
            ),
        })
        messages.append({"role": "user", "content": current_content})
        return messages

    async def _build_context(
        self,
        db: AsyncSession,
        session,
        current_content: str,
        tool_tokens: int = 0,
        turn=None,
    ) -> list[dict[str, str]]:
        """
        Build conversation context from DB messages.

        Always includes:
        - System prompt (if set on session)
        - The summary of the older messages of this chat, when there is one
        - Last N messages up to context_window limit
        - Current user message
        """
        from db.models import EngineChatMessage

        messages: list[dict[str, str]] = []

        # System prompt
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

        # ── Semantic memory injection (shared with streaming path) ────────
        try:
            from aria_engine.memory_cache import retrieve_semantic_memories
            memory_block = await retrieve_semantic_memories(db, session=session, user_message=current_content, agent_id=session.agent_id)
            if memory_block:
                messages.append({"role": "system", "content": memory_block})
        except Exception:
            pass

        # ── Archive conversation recall ───────────────────────────────────
        # Search past archived conversations for content relevant to the
        # current user message, so Aria can recall prior exchanges.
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

        # Load recent messages from DB.
        # Fetch MORE than context_window so we can guarantee a minimum number
        # of user/assistant turns survive even when tool messages dominate.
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

        # ── ST-14: Token budget enforcement ──────────────────────────────────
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

    # ── Slash commands & auto-escalation ──────────────────────────────

    async def _handle_slash_command(
        self,
        db,
        session,
        sid: uuid.UUID,
        content: str,
        overall_start: float,
    ) -> ChatResponse | None:
        """
        Detect and handle the slash commands. Any other text is a normal message.

        Returns a ChatResponse if a command was handled, None otherwise.

        Usage in chat:
            /roundtable <topic> — start a roundtable with available agents
            /swarm <topic>      — start a swarm decision with available agents
            /summary, /compact, /help — see aria_engine/conversation_summary.py
        """
        from aria_engine import private_session

        stripped = content.strip()
        lower = stripped.lower()

        command = conversation_summary.command_of(content)
        if command:
            await db.commit()  # no connection is held while a model answers
            return self._make_slash_response(
                sid, overall_start, await conversation_summary.answer_command(self, session, command),
            )

        orchestrator = None
        mode = None

        if lower.startswith("/roundtable"):
            orchestrator = self._roundtable
            mode = "roundtable"
            topic = stripped[len("/roundtable"):].strip()
        elif lower.startswith("/swarm"):
            orchestrator = self._swarm
            mode = "swarm"
            topic = stripped[len("/swarm"):].strip()
        else:
            return None  # Not a slash command

        if private_session.is_private(session):
            return self._make_slash_response(
                sid,
                overall_start,
                "Slash orchestration is unavailable in private sessions. "
                "Use direct tools or a normal session instead.",
            )
        if orchestrator is None:
            return None  # Fall through to normal LLM flow

        if not topic:
            return self._make_slash_response(
                sid, overall_start,
                f"Usage: /{mode} <topic>\n\n"
                f"Example: /{mode} Should we migrate to microservices?",
            )

        # Auto-select agents: get top 3-4 available agents by pheromone score
        agent_ids = await self._get_auto_agents(db, session.agent_id)
        if len(agent_ids) < 2:
            return self._make_slash_response(
                sid, overall_start,
                f"⚠️ Need at least 2 active agents for /{mode}. "
                f"Only found: {agent_ids or 'none'}",
            )

        try:
            if mode == "roundtable":
                result = await orchestrator.discuss(
                    topic=topic,
                    agent_ids=agent_ids,
                    rounds=3,
                    synthesizer_id=session.agent_id or "main",
                )
                content_out = (
                    f"## 🔄 Roundtable: {topic}\n\n"
                    f"**Participants:** {', '.join(result.participants)}\n"
                    f"**Rounds:** {result.rounds} | "
                    f"**Turns:** {result.turn_count} | "
                    f"**Duration:** {result.total_duration_ms}ms\n\n"
                    f"### Synthesis\n{result.synthesis}\n\n"
                    f"---\n*Session: {result.session_id}*"
                )
            else:  # swarm
                result = await orchestrator.execute(
                    topic=topic,
                    agent_ids=agent_ids,
                )
                content_out = (
                    f"## 🐝 Swarm Decision: {topic}\n\n"
                    f"**Participants:** {', '.join(result.participants)}\n"
                    f"**Iterations:** {result.iterations} | "
                    f"**Votes:** {result.vote_count} | "
                    f"**Consensus:** {result.consensus_score:.0%}\n"
                    f"**Converged:** {'✅ Yes' if result.converged else '❌ No'}\n\n"
                    f"### Consensus\n{result.consensus}\n\n"
                    f"---\n*Session: {result.session_id}*"
                )

            return self._make_slash_response(sid, overall_start, content_out)

        except Exception as e:
            logger.error("/%s command failed: %s", mode, e)
            return self._make_slash_response(
                sid, overall_start,
                f"⚠️ /{mode} failed: {e}",
            )

    async def _get_auto_agents(
        self, db, current_agent_id: str
    ) -> list[str]:
        """
        Auto-select agents for a roundtable/swarm based on pheromone score.

        Returns top 4 enabled agents (including current agent). An isolated agent is
        never selected, and nobody is selected for the session of an isolated agent.
        """
        from db.models import EngineAgentState

        from aria_engine.tool_registry import is_agent_isolated, metadata_marks_isolated

        if current_agent_id and await is_agent_isolated(db, current_agent_id):
            return []

        result = await db.execute(
            select(EngineAgentState.agent_id, EngineAgentState.metadata_json)
            .where(
                EngineAgentState.enabled == True,
                EngineAgentState.status != "disabled",
                EngineAgentState.status != "terminated",
            )
            .order_by(EngineAgentState.pheromone_score.desc())
            .limit(6)
        )
        candidates = [r[0] for r in result if not metadata_marks_isolated(r[1])]

        # Ensure current agent is included
        if current_agent_id and current_agent_id not in candidates:
            candidates.insert(0, current_agent_id)

        # Return top 4
        return candidates[:4]

    def _make_slash_response(
        self,
        sid: uuid.UUID,
        overall_start: float,
        content: str,
    ) -> ChatResponse:
        """Build a ChatResponse for slash command output."""
        elapsed_ms = int((time.monotonic() - overall_start) * 1000)
        return ChatResponse(
            message_id=str(uuid.uuid4()),
            session_id=str(sid),
            content=content,
            model="orchestration",
            latency_ms=elapsed_ms,
            finish_reason="slash_command",
        )

    @staticmethod
    def _generate_title(first_message: str) -> str:
        """
        Generate a short session title from the first user message.
        Truncates to 80 chars and adds ellipsis if needed.
        """
        # Strip whitespace and newlines
        title = first_message.strip().replace("\n", " ").replace("\r", "")
        # Remove excessive whitespace
        title = " ".join(title.split())
        if len(title) > 80:
            title = title[:77] + "..."
        return title

    @staticmethod
    def _extract_schedule_job_total(tool_results: list[dict[str, Any]]) -> int | None:
        """Best-effort extraction of schedule total jobs from tool result payloads."""
        total: int | None = None
        for item in tool_results:
            name = str(item.get("name", ""))
            if "schedule__list_jobs" not in name and "schedule" not in name:
                continue

            raw = item.get("content")
            payload: Any = raw
            if isinstance(raw, str):
                try:
                    payload = json.loads(raw)
                except Exception:
                    continue

            if isinstance(payload, dict):
                data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
                candidate = data.get("total") if isinstance(data, dict) else None
                if isinstance(candidate, int):
                    total = candidate
                elif isinstance(candidate, str) and candidate.isdigit():
                    total = int(candidate)
        return total

    def _apply_tool_result_consistency_guards(
        self,
        content: str,
        tool_results: list[dict[str, Any]],
    ) -> str:
        """Apply lightweight factual guards so summaries don't contradict tool outputs."""
        if not content or not tool_results:
            return content

        schedule_total = self._extract_schedule_job_total(tool_results)
        if schedule_total is None:
            return content

        lowered = content.lower()
        contradiction_markers = (
            "0 scheduled jobs",
            "zero scheduled jobs",
            "registry: empty",
            "empty job registry",
            "0 jobs total",
        )
        if schedule_total > 0 and any(marker in lowered for marker in contradiction_markers):
            return (
                f"{content}\n\n"
                f"⚠️ Correction: tool results report {schedule_total} scheduled job(s), "
                "so the scheduler registry is not empty."
            )

        return content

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

    def _get_model_token_limits(self, model: str) -> tuple[int, int]:
        """Return (soft_limit, hard_limit) for the model.

        soft_limit = 80% of safe_prompt_tokens → inject self-awareness notice
        hard_limit = safe_prompt_tokens → refuse the provider call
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
        allow_session_compression: bool = True,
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
            summarize=summarize if allow_session_compression else None,
        )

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

    @classmethod
    def _looks_like_promised_action_without_execution(cls, text: str) -> bool:
        if not text:
            return False
        lowered = " ".join(text.strip().lower().split())
        if not lowered:
            return False
        markers = (
            "let me",
            "i will",
            "i'll",
            "checking",
            "trying",
            "searching",
            "getting",
        )
        return any(m in lowered for m in markers) and lowered.endswith((":", "..."))

    @staticmethod
    def _session_to_dict(session) -> dict[str, Any]:
        """Convert ORM session to plain dict."""
        return {
            "id": str(session.id),
            "agent_id": session.agent_id,
            "session_type": session.session_type,
            "privacy_mode": getattr(session, "privacy_mode", None) or "normal",
            "sensitivity": getattr(session, "sensitivity", None),
            "title": session.title,
            "model": session.model,
            "system_prompt": session.system_prompt,
            "temperature": session.temperature,
            "max_tokens": session.max_tokens,
            "context_window": session.context_window,
            "status": session.status,
            "message_count": session.message_count,
            "total_tokens": session.total_tokens,
            "total_cost": float(session.total_cost or 0),
            "created_at": session.created_at.isoformat() if session.created_at else None,
            "updated_at": session.updated_at.isoformat() if session.updated_at else None,
            "ended_at": session.ended_at.isoformat() if session.ended_at else None,
            "metadata": conversation_summary.without_summary(getattr(session, "metadata_json", {})),
        }

    @staticmethod
    def _message_to_dict(msg) -> dict[str, Any]:
        """Convert ORM message to plain dict."""
        return {
            "id": str(msg.id),
            "session_id": str(msg.session_id),
            "role": msg.role,
            "agent_id": getattr(msg, "agent_id", None),
            "participant_kind": getattr(msg, "participant_kind", None),
            "actor_principal_id": (
                str(msg.actor_principal_id) if getattr(msg, "actor_principal_id", None) else None
            ),
            "content": msg.content,
            "thinking": msg.thinking,
            "tool_calls": msg.tool_calls,
            "tool_results": msg.tool_results,
            "model": msg.model,
            "tokens_input": msg.tokens_input,
            "tokens_output": msg.tokens_output,
            "cost": float(msg.cost) if msg.cost else None,
            "latency_ms": msg.latency_ms,
            "metadata": getattr(msg, "metadata_json", None),
            "created_at": msg.created_at.isoformat() if msg.created_at else None,
        }
