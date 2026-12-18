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
