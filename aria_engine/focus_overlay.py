"""Active focus (persona) overlay for an agent, resolved at prompt-build time.

The overlay is read from the database on every turn instead of being cached:
a focus switch (PATCH /engine/agents/{id} focus_type) then applies on the very
next message in every process and survives restarts, with nothing to invalidate.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("aria.engine.focus")

SEPARATOR = "\n\n---\n"


async def _lookup_addon(db, agent_id: str) -> tuple[str, str | None] | None:
    from db.models import EngineAgentState, FocusProfileEntry
    from sqlalchemy import select

    result = await db.execute(
        select(FocusProfileEntry.focus_id, FocusProfileEntry.system_prompt_addon)
        .join(
            EngineAgentState,
            EngineAgentState.focus_type == FocusProfileEntry.focus_id,
        )
        .where(
            EngineAgentState.agent_id == agent_id,
            FocusProfileEntry.enabled.is_(True),
        )
    )
    row = result.one_or_none()
    return (row[0], row[1]) if row else None


async def resolve_focus_addon(db, agent_id: str | None) -> str | None:
    """Return the prompt addon of the enabled focus profile assigned to *agent_id*.

    None means "no overlay" (no agent, no focus_type, unknown or disabled profile).
    A lookup error is logged and also yields None so the turn continues on the
    base prompt; the next turn retries.
    """
    if not agent_id:
        return None
    try:
        found = await _lookup_addon(db, agent_id)
    except Exception as exc:
        logger.warning("Focus overlay lookup failed for agent %s: %s", agent_id, exc)
        return None
    if not found:
        return None
    focus_id, addon = found
    addon = (addon or "").strip()
    if not addon:
        return None
    # One line per turn: the effective persona, as opposed to the configured label.
    logger.info("Focus overlay applied: agent=%s focus=%s (%d chars)", agent_id, focus_id, len(addon))
    return addon


def _delegated_focus(session) -> str | None:
    """The focus a delegated session was started with, or None for any other session."""
    held = getattr(session, "metadata_json", None)
    if not isinstance(held, dict) or not (held.get("started_by_session") or held.get("parent_id") == "agent_manager"):
        return None
    return str(held.get("focus") or "").strip().lower() or None


async def _persona_addon(db, focus: str) -> tuple[str, str] | None:
    """The enabled persona a focus names: by its id, else by one of its keywords ("analysis" is data)."""
    from db.models import FocusProfileEntry
    from sqlalchemy import select

    rows = (await db.execute(select(
        FocusProfileEntry.focus_id, FocusProfileEntry.system_prompt_addon, FocusProfileEntry.expertise_keywords,
    ).where(FocusProfileEntry.enabled.is_(True)).order_by(FocusProfileEntry.focus_id))).all()
    named = [row for row in rows if row[0] == focus] or [
        row for row in rows if any(len(word) > 3 and focus.startswith(word) for word in row[2] or [])]
    return (named[0][0], (named[0][1] or "").strip()) if len(named) == 1 else None


async def session_addon(db, session) -> str | None:
    """The persona of a turn: the one the task was handed on with; for every other session that of its agent.

    A delegated task whose focus names no persona (often the agent's own name) gets none: the agent's
    standing persona is made for its own work, and "never more than 280 characters" spoils a research task.
    """
    focus = _delegated_focus(session)
    if focus is None:
        return await resolve_focus_addon(db, session.agent_id)
    if focus == session.agent_id:
        return None
    try:
        found = await _persona_addon(db, focus)
    except Exception as exc:
        logger.warning("Persona of a delegated session not read (%s): %s", focus, type(exc).__name__)
        return None
    if not found:
        logger.info("Delegated session of %s works without a persona: %r names none", session.agent_id, focus)
        return None
    logger.info("Focus overlay applied: agent=%s focus=%s, named by the task", session.agent_id, found[0])
    return found[1] or None


def apply_focus_addon(base_prompt: str, addon: str | None) -> str:
    """Additive composition: base prompt is never replaced."""
    if not addon:
        return base_prompt
    return (base_prompt or "").rstrip() + SEPARATOR + addon
