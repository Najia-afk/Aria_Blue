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


def apply_focus_addon(base_prompt: str, addon: str | None) -> str:
    """Additive composition: base prompt is never replaced."""
    if not addon:
        return base_prompt
    return (base_prompt or "").rstrip() + SEPARATOR + addon
