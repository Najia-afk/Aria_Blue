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
# turn (aria_skills/turn_identity.py). These two functions are the only readers. The names are
# not signed yet (S-220): use them to refuse, never to grant more than the API key grants.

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

