"""
FastAPI dependencies for the Aria Brain API.
"""

import logging
import hashlib
from dataclasses import dataclass
from typing import AsyncGenerator

from fastapi import Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import AsyncSessionLocal, LiteLLMSessionLocal

logger = logging.getLogger("aria.api.deps")


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async SQLAlchemy session, with automatic rollback on error."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def get_litellm_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield a read-only async session to the LiteLLM schema (same DB)."""
    async with LiteLLMSessionLocal() as session:
        try:
            # Ensure we're reading from the litellm schema
            await session.execute(text("SET search_path TO litellm"))
            yield session
        except Exception:
            await session.rollback()
            raise


# The sources a write names to say it is a test (S-144). routers/security.py adds its own to them.
TEST_WRITE_SOURCES = frozenset({"pytest", "test", "test_runner", "sandbox_test"})


def refuse_test_write(request: Request, source: str | None = None) -> None:
    """S-144: answer 422 when a write is explicitly marked as a test. Text is never inspected.

    The marker can only cause a refusal, never a grant: no code may read X-Aria-Test to allow
    something, to skip a check or to pick another code path. This function returns None or raises.
    """
    if request.headers.get("X-Aria-Test", "").strip().lower() in {"1", "true", "yes"}:
        marker = "header X-Aria-Test"
    elif (source or "").strip().lower() in TEST_WRITE_SOURCES:
        marker = f"source '{source}'"
    else:
        return
    raise HTTPException(422, f"Write refused, nothing was stored: the request is marked as a test ({marker}).")


def _guard_refused(guard: str, reason: str, preview: str, request: Request | None) -> None:
    """S-15S: a refusal as one security event (aria_engine/guard_events.py).

    Called after the decision. Never raises and is not waited for: the answer is the guard's.
    """
    try:
        from aria_engine import guard_events

        guard_events.record(guard, reason, preview, source="deps", request=request)
    except Exception as exc:
        logger.warning("Guard refusal not recorded (%s): %s", guard, type(exc).__name__)


# ── Who is calling (S-220a) ──────────────────────────────────────────────────
# The engine names the agent and the session whose turn is running on every API request of that
# turn (aria_skills/turn_identity.py). These two functions and names_a_turn (below) read the
# names as they were sent, signed or not: use them to refuse, never to grant more than the API
# key grants. What a route may grant on is verified_caller (S-220, below).

def calling_session_id(request: Request) -> str:
    """The chat session on whose turn this request was made, or "" when none was named."""
    import uuid

    from aria_skills.turn_identity import SESSION_HEADER

    try:
        return str(uuid.UUID((request.headers.get(SESSION_HEADER) or "").strip()))
    except ValueError:
        return ""


async def registered_caller(request: Request, db: AsyncSession) -> str:
    """The registered agent on whose turn this request was made, or "" when that is not established.

    A name without a row in aria_engine.agent_state counts as absent: a caller is a registered
    agent or nobody.
    """
    from sqlalchemy import select

    from aria_skills.turn_identity import AGENT_HEADER
    from db.models import EngineAgentState

    name = (request.headers.get(AGENT_HEADER) or "").strip()
    if not name or len(name) > 100:
        return ""
    found = await db.execute(select(EngineAgentState.agent_id).where(EngineAgentState.agent_id == name))
    return name if found.first() else ""


# ── Who is calling, proven (S-220) ───────────────────────────────────────────
# The engine signs the two names and the time with a key that only the engine and the API read
# (aria_engine/turn_signing.py); the operator is known by the operator key. A route may grant on
# a VerifiedCaller. A request with no signature, a bad one or an old one is nobody here, with no
# error: it is treated as before, and the readers above still serve to refuse.

@dataclass(frozen=True)
class VerifiedCaller:
    """Who made a request, as far as it is proven: the operator, an agent on a turn of a session, or nobody."""

    operator: bool = False
    agent: str = ""
    session: str = ""
    turn_id: str = ""


async def verified_caller(request: Request) -> VerifiedCaller:
    """The proven identity of a request. Never raises; what is not proven stays empty.

    ``agent`` is the signed name only when it is the stored agent of the signed session, as it
    is stored, and a registered agent. It is empty beside a session otherwise: the turn of a
    session that has no agent, or one whose agent has no row in aria_engine.agent_state.
    """
    from aria_skills import turn_identity
    from auth import is_operator_request

    operator = is_operator_request(request)
    if not (request.headers.get(turn_identity.SIGNATURE_HEADER) or "").strip():
        return VerifiedCaller(operator=operator)
    from aria_engine.turn_signing import ensure_signing_key

    await ensure_signing_key(AsyncSessionLocal)
    scope = getattr(request, "scope", None)
    if isinstance(scope, dict):
        turn = turn_identity.verified_turn_for_scope(scope, request.headers)
    else:
        if not hasattr(request, "_aria_verified_turn"):
            request._aria_verified_turn = turn_identity.verified_turn_details(request.headers)
        turn = request._aria_verified_turn
    if turn is None:
        logger.warning("Caller signature not accepted (bad, old, or no key in this process): the names only refuse")
        _guard_refused("signed_identity", "signature_not_accepted",
                       "A caller signature was not accepted (bad, old, or no key in this process): the names only refuse.",
                       request)
        return VerifiedCaller(operator=operator)
    session = calling_session_id(request)
    return VerifiedCaller(operator=operator, agent=await _proven_agent(turn[0], session),
                          session=session, turn_id=turn[2])


async def verified_external_actor(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Authenticate an external peer using its separate, task-scoped credential.

    The header is intentionally independent from the operator/API keys and from
    Aria's signed-turn identity. Only a stored active principal can authenticate.
    """
    from sqlalchemy import select

    from db.models import ExternalActorPrincipal

    token = (request.headers.get("X-Aria-Actor-Token") or "").strip()
    if not token or len(token) > 4096:
        raise HTTPException(status_code=401, detail="Invalid or missing actor credential")
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    principal = (await db.execute(
        select(ExternalActorPrincipal).where(
            ExternalActorPrincipal.credential_hash == digest,
            ExternalActorPrincipal.status == "active",
            ExternalActorPrincipal.revoked_at.is_(None),
        )
    )).scalar_one_or_none()
    if principal is None:
        raise HTTPException(status_code=401, detail="Invalid or missing actor credential")
    return principal


async def _proven_agent(signed: str, session_id: str) -> str:
    """``signed``, the agent of a good signature, when the signed session stores it and it is registered; else ""."""
    if not (signed and session_id):
        return ""
    try:
        return signed if await _registered_agent_of_session(session_id) == signed else ""
    except Exception as exc:
        logger.warning("Agent of the signed session not read, no agent is proven: %s", type(exc).__name__)
        return ""


async def _registered_agent_of_session(session_id: str) -> str:
    """The agent a stored chat session names, when it has a row in aria_engine.agent_state; else ""."""
    from sqlalchemy import select

    from db.models import EngineAgentState

    async with AsyncSessionLocal() as db:
        _, agent = await _agent_of_stored_session(db, session_id)
        if not agent:
            return ""
        found = await db.execute(select(EngineAgentState.agent_id).where(EngineAgentState.agent_id == agent))
        return agent if found.first() else ""


# ── Who started a session (S-167) ────────────────────────────────────────────
# A session created on a turn records the session whose turn it was, under this key of the
# existing column chat_sessions.metadata (the archive copies the column with the row). The key
# is written by metadata_with_starter only, from the caller named above: never from a body.

SESSION_STARTER_KEY = "started_by_session"


def metadata_with_starter(metadata: dict | None, request: Request | None) -> dict:
    """Session metadata that names the calling session as the starter, when the request names one.

    A value that ``metadata`` (a request body) holds under the key is dropped.
    """
    cleaned = {key: value for key, value in (metadata or {}).items() if key != SESSION_STARTER_KEY}
    starter = calling_session_id(request) if request is not None else ""
    return {**cleaned, SESSION_STARTER_KEY: starter} if starter else cleaned


def started_by_calling_session(metadata: dict | None, request: Request) -> bool:
    """Whether the session that holds ``metadata`` was started by the calling session of ``request``.

    False when the request names no session, and for a session that records no starter: one
    created outside a turn (the operator's chats, scheduled jobs) or before S-167.
    """
    caller = calling_session_id(request)
    return bool(caller) and isinstance(metadata, dict) and metadata.get(SESSION_STARTER_KEY) == caller


# ── Sessions that a turn may not open or drive (S-236) ───────────────────────
# A session of an isolated agent holds the public-channel tools, and a session without an agent
# is offered every tool. Their scheduled jobs and the operator's dashboard open and drive them,
# and those name no turn. A request that names one is refused: the names are used to refuse only.

ISOLATED_SESSION_REFUSED = (
    "Refused: a session of an isolated agent, or a session without an agent, is not opened or driven "
    "from an agent's turn; its scheduled jobs and the operator run it. Agents and their `isolated` flag "
    "are declared in aria_mind/AGENTS.md. An agent whose declaration cannot be read counts as isolated."
)


def names_a_turn(request: Request) -> bool:
    """Whether the request names a running turn: an agent or a session, in the headers of S-220a."""
    from aria_skills.turn_identity import AGENT_HEADER, SESSION_HEADER

    return any((request.headers.get(name) or "").strip() for name in (AGENT_HEADER, SESSION_HEADER))


async def _agent_of_stored_session(db: AsyncSession, session_id: str) -> tuple[bool, str | None]:
    """(True, its agent id) for a stored chat session; (False, None) when the id names none."""
    import uuid

    from sqlalchemy import select

    from db.models import EngineChatSession

    try:
        key = uuid.UUID(str(session_id))
    except ValueError:
        return False, None
    row = (await db.execute(select(EngineChatSession.agent_id).where(EngineChatSession.id == key))).first()
    return (True, row[0]) if row else (False, None)


async def _is_isolated_session(agent_id: str | None, session_id: str | None) -> bool:
    """Whether the session to open (for ``agent_id``) or to drive (``session_id``) is isolated or agentless.

    A session to drive is judged by the agent of its stored row; one that is not stored is left to
    the engine, which answers 404 as before. Isolation is the rule of S-151
    (aria_engine.tool_registry.is_agent_isolated: no agent and a failed lookup count as isolated).
    The lookup has a database session of its own, closed here, before the route runs a turn.
    """
    from aria_engine.tool_registry import is_agent_isolated

    async with AsyncSessionLocal() as db:
        if session_id is not None:
            stored, agent_id = await _agent_of_stored_session(db, session_id)
            if not stored:
                return False
        return await is_agent_isolated(db, agent_id)


async def refuse_isolated_session_on_a_turn(
    request: Request | None, *, agent_id: str | None = None, session_id: str | None = None,
) -> None:
    """Answer 403 when a turn opens or drives a session of an isolated agent or of no agent.

    ``agent_id`` is the agent of a session to open; ``session_id`` names a session to drive. A
    request that names no turn is not looked at: no query is made and nothing new can fail.
    """
    if request is not None and names_a_turn(request) and await _is_isolated_session(agent_id, session_id):
        _guard_refused("isolated_session", "opened" if session_id is None else "driven",
                       "A turn was refused a session of an isolated agent or of no agent.", request)
        raise HTTPException(403, ISOLATED_SESSION_REFUSED)


async def refuse_hand_on(
    request: Request | None, *, agent_id: str | None = None, session_id: str | None = None,
) -> None:
    """Answer 403 when a turn hands work further than the chain of its task may go (aria_engine/orchestration.py).

    ``agent_id`` is the agent of a session to open, ``session_id`` a session to send a message to. A
    request that names no session is not looked at. A chain that cannot be read starts nothing: 503.
    """
    caller = calling_session_id(request) if request is not None else ""
    if not caller or caller == str(session_id):
        return
    from aria_engine import orchestration

    try:
        async with AsyncSessionLocal() as db:
            if session_id is not None:
                stored, agent_id = await _agent_of_stored_session(db, session_id)
                if not stored:
                    return
            refused, _ = await orchestration.refusal(db, caller, agent_id or "", counted=session_id is None)
    except Exception as exc:
        logger.warning("Chain of the calling session not read: %s", type(exc).__name__)
        raise HTTPException(503, "How far this task was handed on could not be read; nothing was started.")
    if refused:
        _guard_refused("hand_on", "refused", refused, request)
        raise HTTPException(403, refused)


async def called_from_private(request: Request | None) -> bool:
    """Whether the request was made on a turn of a private session (S-176). 503 when that cannot be read."""
    from sqlalchemy import select

    from aria_engine import private_session
    from db.models import EngineChatSession

    caller = calling_session_id(request) if request is not None else ""
    if not caller:
        return False
    import uuid
    try:
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(EngineChatSession.privacy_mode).where(
                EngineChatSession.id == uuid.UUID(caller)))).first()
    except Exception as exc:
        logger.warning("Privacy of the calling session not read: %s", type(exc).__name__)
        raise HTTPException(503, "Whether the calling session is private could not be read; nothing was done.")
    return bool(row) and row[0] == private_session.PRIVATE


async def refuse_from_private(request: Request, *, into_session: str | None = None) -> None:
    """403 when a private session would leave text in a place that is kept.

    ``into_session`` names a session to write to: another private one is allowed.
    """
    from aria_engine import private_session

    if not await called_from_private(request):
        return
    if into_session is not None:
        import uuid

        from sqlalchemy import select

        from db.models import EngineChatSession

        try:
            key = uuid.UUID(str(into_session))
        except ValueError:
            return  # no session has it: the engine answers 404
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(EngineChatSession.privacy_mode).where(EngineChatSession.id == key))).first()
        if row is None or row[0] == private_session.PRIVATE:
            return
    _guard_refused("private_session", "kept_from_private", private_session.NOT_FROM_PRIVATE, request)
    raise HTTPException(403, private_session.NOT_FROM_PRIVATE)


# ── The class of a session's requests (S-147) ────────────────────────────────
# Three classes, named by role (aria_engine/allowance.py). The class is set here, from what the
# server knows of a session's origin: never from a body, a tool argument or text.

async def _class_of_session(session_id: str) -> str | None:
    """The class of what a session is doing now, or None when there is no such row.

    A turn that another turn started keeps that turn's class while it runs; otherwise it is the
    class the session was given when it was created.
    """
    import uuid

    from sqlalchemy import select

    from aria_engine.allowance import CLASS_KEY, CLASSES, class_of_running_turn, session_class
    from db.models import EngineChatSession

    running = class_of_running_turn(session_id)
    if running:
        return running
    async with AsyncSessionLocal() as db:
        row = (await db.execute(
            select(EngineChatSession.metadata_json, EngineChatSession.session_type)
            .where(EngineChatSession.id == uuid.UUID(str(session_id)))
        )).first()
    if not row:
        return None
    metadata, session_type = row
    if ((metadata is not None and not isinstance(metadata, dict))
            or (isinstance(metadata, dict) and CLASS_KEY in metadata and metadata[CLASS_KEY] not in CLASSES)
            or not isinstance(session_type, str) or not session_type.strip()):
        raise ValueError("The session class is malformed")
    return session_class(metadata, session_type)


async def calling_session_class(request: Request | None, *, require_durable: bool = False) -> str | None:
    """The class of the turn on which this request was made; None when it names no session.

    A turn the request starts runs in this class (aria_engine.allowance.turn_started_from), so a
    message sent from one turn into another session is not served from that session's share.
    """
    from aria_engine.allowance import CLASSES
    from aria_skills.turn_identity import SESSION_HEADER

    if request is None or not names_a_turn(request):
        return None
    if not require_durable:
        if not (request.headers.get(SESSION_HEADER) or "").strip():
            return None
        caller = calling_session_id(request)
        try:
            if not caller:
                raise ValueError("The session ID is malformed")
            value = await _class_of_session(caller)
            if value not in CLASSES:
                raise ValueError("The session class is unavailable")
            return value
        except Exception as exc:
            logger.warning("Class of the calling session not read: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="The calling session's request class is unavailable.")
    try:
        import uuid
        from sqlalchemy import select
        from db.models import EngineChatSession, EngineChatTurnOrigin

        caller = await verified_caller(request)
        if not caller.agent or not caller.session or not caller.turn_id:
            raise ValueError("A verified durable turn is required")
        async with AsyncSessionLocal() as db:
            row = (await db.execute(
                select(EngineChatTurnOrigin.request_class).join(
                    EngineChatSession, EngineChatSession.id == EngineChatTurnOrigin.session_id,
                ).where(
                    EngineChatTurnOrigin.session_id == uuid.UUID(caller.session),
                    EngineChatTurnOrigin.turn_id == uuid.UUID(caller.turn_id),
                    EngineChatTurnOrigin.agent_id == caller.agent,
                    EngineChatSession.agent_id == caller.agent,
                    ~((EngineChatSession.privacy_mode == "private") & (EngineChatSession.status == "ended")),
                )
            )).scalar_one_or_none()
        if row not in CLASSES:
            raise ValueError("The durable turn origin is unavailable")
        return row
    except Exception as exc:
        logger.warning("Class of the calling session could not be verified: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="The calling session's request class is unavailable.")


async def metadata_with_request_class(metadata: dict | None, session_type: str, request: Request | None = None) -> dict:
    """Session metadata with the class of its requests, from the session's origin.

    ``metadata`` comes from metadata_with_starter. A session started on a turn takes the class of
    the session that started it; a scheduled session takes the class of its job
    (aria_engine.cron_jobs.metadata, synced from aria_mind/cron_jobs.yaml); any other session is
    the operator's chat. What a body holds under the server's two keys is dropped. When the
    Legacy callers keep their previous class fallback. Durable origins fail closed.
    """
    from aria_engine.allowance import CLASS_KEY, LINE_KEY, job_class, session_class

    cleaned = {key: value for key, value in (metadata or {}).items() if key not in (CLASS_KEY, LINE_KEY)}
    found = None
    starter = cleaned.get(SESSION_STARTER_KEY)
    try:
        if starter:
            found = await calling_session_class(request) if request is not None else await _class_of_session(starter)
        elif session_type == "cron" and cleaned.get("cron_job_id"):
            from sqlalchemy import select

            from db.models import EngineCronJob

            async with AsyncSessionLocal() as db:
                row = (await db.execute(
                    select(EngineCronJob.metadata_json).where(EngineCronJob.id == str(cleaned["cron_job_id"]))
                )).first()
            found = job_class((row[0] or {}).get(CLASS_KEY)) if row else None
    except Exception as exc:
        from aria_skills.turn_identity import TURN_HEADER
        if starter and request is not None and request.headers.get(TURN_HEADER):
            logger.warning("Starting session class could not be verified: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="The starting session's request class is unavailable.")
        logger.warning("Request class not read, the session type decides: %s", type(exc).__name__)
    return {**cleaned, CLASS_KEY: found or session_class(None, session_type)}
