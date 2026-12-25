"""The team of an agent that can hand work on: who is there, what for, and who is at work now.

One short system message, read on every turn, so that the choice "do it myself or hand it on" is made with
the team in view. Who the agents are and what they are asked for is written in aria_mind/AGENTS.md
(``good_for``, ``delegate_focus``); the personas are aria_engine.focus_profiles. Only counts of the queue
are told, never a task: work may come from a chat this session must not read.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import func, select

from aria_engine.config import AT_HOME

logger = logging.getLogger("aria.engine.team")

HANDS_ON = "agent_manager"  # the skill of an agent that can hand work on
HEADING = (
    "## Your team\n"
    "You are adaptive: most things you can do yourself. The team is an offer, never a duty, for work side by side, for "
    "fewer tokens, or for a skill only one of them holds. To hand a step on and go on yourself: "
    " agent_manager__start_background_delegation, several at once; `focus` names the persona it works in. "
    "agent_manager__who_can says who fits. Checking what comes back and deciding stay with you.")


AT_HOME_NOTE = " Only a model at home answers for it: its words stay there, you are told that it is done."


def text(agents: dict[str, dict[str, Any]], personas: set[str], busy: dict[str, int],
         at_home: frozenset[str] | set[str] = frozenset()) -> str | None:
    lines = []
    for name, agent in agents.items():
        if agent.get("isolated") or not agent.get("delegate_focus"):
            continue
        takes = [focus for focus in agent["delegate_focus"] if focus in personas] or agent["delegate_focus"][:1]
        count = busy.get(name)
        state = f"at work on {count} {'task' if count == 1 else 'tasks'}" if count else "free"
        lines.append(f"- {name} ({state}): {agent.get('good_for') or agent['display_name']}. focus: {', '.join(takes)}"
                     + ("." + AT_HOME_NOTE if name in at_home else ""))
    return HEADING + "\n" + "\n".join(lines) if lines else None


async def context(db, session: Any) -> list[dict[str, str]]:
    """The message for a turn of ``session``; empty for an agent that hands nothing on. A failure costs only the message."""
    try:
        from agents_sync import declared_agents

        agents = declared_agents()
        if HANDS_ON not in agents.get(session.agent_id, {}).get("skills", []):
            return []
        from aria_engine.memory_cache import in_savepoint
        from db.models import EngineAgentState, FocusProfileEntry, TicketQueueEntry

        personas = await in_savepoint(db, "team_personas", select(FocusProfileEntry.focus_id).where(FocusProfileEntry.enabled.is_(True)))
        busy = await in_savepoint(db, "team_at_work", select(TicketQueueEntry.agent_id, func.count()).where(
            TicketQueueEntry.state == "claimed").group_by(TicketQueueEntry.agent_id))
        home = await in_savepoint(db, "team_at_home", select(EngineAgentState.agent_id).where(EngineAgentState.fallback_model == AT_HOME))
        told = text(agents, {row[0] for row in personas.all()} if personas is not None else set(),
                    {row[0]: row[1] for row in busy.all()} if busy is not None else {},
                    {row[0] for row in home.all()} if home is not None else set())
    except Exception as exc:
        logger.warning("Team not read, this turn goes on without it: %s", type(exc).__name__)
        return []
    return [{"role": "system", "content": told}] if told else []
