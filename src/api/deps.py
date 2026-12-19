"""
FastAPI dependencies for the Aria Brain API.
"""

from typing import AsyncGenerator

from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import AsyncSessionLocal, LiteLLMSessionLocal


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


def refuse_test_write(request: Request, source: str | None = None) -> None:
    """S-144: answer 422 when a write is explicitly marked as a test. Text is never inspected.

    The marker can only cause a refusal, never a grant: no code may read X-Aria-Test to allow
    something, to skip a check or to pick another code path. This function returns None or raises.
    """
    if request.headers.get("X-Aria-Test", "").strip().lower() in {"1", "true", "yes"}:
        marker = "header X-Aria-Test"
    elif (source or "").strip().lower() in {"pytest", "test", "test_runner", "sandbox_test"}:
        marker = f"source '{source}'"
    else:
        return
    raise HTTPException(422, f"Write refused, nothing was stored: the request is marked as a test ({marker}).")


# ── Who is calling (S-220a) ──────────────────────────────────────────────────
# The engine names the agent and the session whose turn is running on every API request of that
# turn (aria_skills/turn_identity.py). These two functions and names_a_turn (below) are the only
# readers. The names are not signed yet (S-220): use them to refuse, never to grant more than
# the API key grants.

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
        raise HTTPException(403, ISOLATED_SESSION_REFUSED)
