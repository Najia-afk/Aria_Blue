"""Who can do a task: the persona it needs, the agent that works in it, and the skills that agent holds.

Nothing is listed here. Agents and the personas they take come from aria_mind/AGENTS.md, personas from
aria_engine.focus_profiles, skills and their tools from the skill graph (graph_sync.py), what an agent
holds from its row, how its work ended from the queue, and lessons from lessons_learned. The task is
compared by meaning with the local embedding model; when that is not available, by words, and the
answer says so. It is advice: what to hand on, and to whom, stays the choice of the one who asks.
"""
import asyncio
import hashlib
import logging
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_, select

from agents_sync import declared_agents
from db.models import (
    EngineAgentState, FocusProfileEntry, LessonLearned, SkillGraphEntity, TicketQueueEntry,
)

logger = logging.getLogger("aria.api.who_can")

DAYS = 14
# Part of the score of an agent that comes from its persona or its own description; the rest is the best skill it holds.
PERSONA_SHARE = 0.6
_TEXT_CHARS = 700
_vectors: dict[str, list[float]] = {}


def _cosine(a: list[float], b: list[float]) -> float:
    size = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b, strict=True)) / size if size else 0.0


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z]{3,}", text.lower())}


def _overlap(task: set[str], text: str) -> float:
    """The part of the task's words that a text holds, a word counting for its longer forms too."""
    held = _words(text)
    return sum(1 for word in task if any(word.startswith(h) or h.startswith(word) for h in held)) / max(1, len(task))


async def _scores(task: str, texts: dict[Any, str]) -> tuple[dict[Any, float], str]:
    from aria_engine.embeddings import EmbeddingError, embed_text

    async def vector(text: str) -> list[float]:
        key = hashlib.sha256(text.encode()).hexdigest()
        if key not in _vectors:
            _vectors[key] = await embed_text(text)
        return _vectors[key]

    try:
        asked = await embed_text(task, purpose="query")
        return {key: _cosine(asked, await vector(text)) for key, text in texts.items()}, "meaning"
    except (EmbeddingError, asyncio.TimeoutError) as exc:
        logger.info("who_can compares by words: %s", exc)
        words = _words(task)
        return {key: _overlap(words, text) for key, text in texts.items()}, "words"


def _persona_text(profile: Any) -> str:
    return f"{profile.display_name}: {profile.description or ''} {', '.join(profile.expertise_keywords or [])}"[:_TEXT_CHARS]


async def _record(db, agents: list[str]) -> dict[str, dict[str, int]]:
    """How the work handed to each agent ended lately, and what it is doing now."""
    status = TicketQueueEntry.work_result["status"].astext
    rows = (await db.execute(
        select(TicketQueueEntry.agent_id, TicketQueueEntry.state, status, func.count())
        .where(TicketQueueEntry.agent_id.in_(agents), or_(
            TicketQueueEntry.created_at > datetime.now(timezone.utc) - timedelta(days=DAYS),
            TicketQueueEntry.state.in_(("queued", "claimed"))))
        .group_by(TicketQueueEntry.agent_id, TicketQueueEntry.state, status))).all()
    told = {agent: {"at_work": 0, "waiting": 0, "done": 0, "not_done": 0} for agent in agents}
    for agent, state, ended, count in rows:
        if state == "claimed":
            told[agent]["at_work"] += count
        elif state == "queued":
            told[agent]["waiting"] += count
        elif state == "closed":
            told[agent]["done" if ended == "done" else "not_done"] += count
    return told


async def who_can(db, task: str, limit: int = 3) -> dict[str, Any]:
    declared = {name: agent for name, agent in declared_agents().items() if agent.get("delegate_focus") and not agent.get("isolated")}
    profiles = {row.focus_id: row for row in (await db.execute(
        select(FocusProfileEntry).where(FocusProfileEntry.enabled.is_(True)))).scalars().all()}
    held = dict((await db.execute(
        select(EngineAgentState.agent_id, EngineAgentState.skills).where(EngineAgentState.enabled.is_(True)))).all())
    skills: dict[str, Any] = {}
    tools: dict[str, list[Any]] = {}
    for entity in (await db.execute(
            select(SkillGraphEntity).where(SkillGraphEntity.type.in_(("skill", "tool"))))).scalars().all():
        if entity.type == "skill":
            skills[entity.name] = entity
        else:
            tools.setdefault((entity.properties or {}).get("skill"), []).append(entity)

    texts: dict[Any, str] = {("persona", name): _persona_text(profile) for name, profile in profiles.items()}
    for name, entity in skills.items():
        names = ", ".join(sorted(tool.name.replace("_", " ") for tool in tools.get(name, [])))
        texts["skill", name] = f"{(entity.properties or {}).get('description', '')} Tools: {names}"[:_TEXT_CHARS]
    texts |= {("agent", name): f"{agent['display_name']}: {agent.get('good_for', '')}"[:_TEXT_CHARS] for name, agent in declared.items()}
    scores, matched_by = await _scores(task, texts)

    folder = {name: (entity.properties or {}).get("directory", name) for name, entity in skills.items()}
    ranked = sorted(((scores["skill", name], folder[name]) for name in skills), reverse=True)
    # What nearly every agent holds says nothing about who is meant.
    common = {skill for skill in folder.values() if all(skill in (held.get(name) or []) for name in declared)} if declared else set()
    telling = [(score, skill) for score, skill in ranked if skill not in common]

    record = await _record(db, list(declared))
    agents = []
    for name, agent in declared.items():
        personas = [focus for focus in agent["delegate_focus"] if focus in profiles] or (
            [agent["focus_type"]] if agent.get("focus_type") in profiles else [])
        best = max(personas, key=lambda focus: scores["persona", focus], default=None)
        own = [(score, skill) for score, skill in telling if skill in (held.get(name) or [])][:3]
        persona_score = max(scores["persona", best] if best else 0.0, scores["agent", name])
        agents.append({
            "agent": name, "focus": best or agent["delegate_focus"][0],
            "score": round(PERSONA_SHARE * persona_score + (1 - PERSONA_SHARE) * (own[0][0] if own else 0.0), 3),
            "skills": [skill for _, skill in own], "now": {key: record[name][key] for key in ("at_work", "waiting")},
            f"last_{DAYS}_days": {key: record[name][key] for key in ("done", "not_done")},
        })
    agents.sort(key=lambda row: row["score"], reverse=True)

    top = [{"skill": skill, "score": round(score, 3),
            "held_by": sorted(name for name, own in held.items() if skill in (own or []) and (name in declared or name == "aria"))}
           for score, skill in telling[:5]]
    lessons = (await db.execute(
        select(LessonLearned.skill_name, LessonLearned.resolution).where(
            LessonLearned.skill_name.in_([row["skill"] for row in top]),
            LessonLearned.resolution.not_ilike("No resolution recorded yet%"))
        .order_by(LessonLearned.last_occurred.desc()).limit(3))).all()
    return {
        "task": task, "matched_by": matched_by, "agents": agents[:limit], "skills": top,
        "lessons": [{"skill": skill, "lesson": " ".join((text or "").split())[:240]} for skill, text in lessons],
        "note": ("Advice from the stored profiles, skills and results; you decide. Hand a part on with "
                 "agent_manager__start_background_delegation(task, focus, agent): the focus is the persona it works in. "
                 "A skill no delegate holds is yours to use."),
    }
