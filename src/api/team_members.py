"""Personas and agents Aria adds to her team herself.

The team she starts with is written in aria_mind/AGENTS.md and in the seeded personas; nobody changes those
here. She may add to it when three things hold, each checked by the server:

- nothing like it exists: its description is compared by meaning with what is there (``ALIKE``);
- her agents voted for it: a finished roundtable about it, in which more said yes than no and at least two
  said yes. The votes are counted from the stored messages, not from what the caller says;
- a new agent holds no skill that no delegate holds already, so adding one gives no new power.

An addition lives in aria_engine.agent_state.metadata (``added_focus`` of the agent a persona works with,
``added`` of an agent) and is merged into agents_sync.declared_agents(), so every reader knows it at once.
"""
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select

import agents_sync
from db.models import ActivityLog, EngineAgentState, EngineChatMessage, EngineChatSession, FocusProfileEntry
from who_can import _cosine, _persona_text

ALIKE = 0.82         # duplicates measured 0.84 to 0.89, different personas at most 0.78 (23 December 2026)
VOTE_KEPT = timedelta(days=2)
MOST_PERSONAS, MOST_AGENTS = 6, 4
MIND_FILES = ["IDENTITY.md", "SOUL.md", "TOOLS.md"]
_VOTE = re.compile(r"\bVOTE\W{0,4}\s*(yes|no)\b", re.I)
HOW_TO_VOTE = (
    "Ask your agents first: agent_manager__start_roundtable with a topic that begins 'New {kind}: {name}', says what it is "
    "for, how it differs from {near}, and asks each to end with the line 'VOTE: yes' or 'VOTE: no'. Then call this again "
    "with roundtable_id = the session_id it returned.")


def slug(name: str) -> str:
    found = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,39}", found):
        raise HTTPException(422, "name: 3 to 40 letters, digits or spaces, beginning with a letter.")
    return found


async def _nearest(text: str, others: dict[str, str]) -> tuple[str, float]:
    from aria_engine.embeddings import EmbeddingError, embed_text

    try:
        mine = await embed_text(text)
        near = [(_cosine(mine, await embed_text(other)), name) for name, other in others.items()]
    except EmbeddingError as exc:
        raise HTTPException(503, f"Whether something like it exists could not be checked, so nothing was added: {exc}") from exc
    score, name = max(near, default=(0.0, "nothing"))
    return name, score


async def _vote(db, roundtable_id: str | None, kind: str, name: str, near: str) -> dict[str, Any]:
    how = HOW_TO_VOTE.format(kind=kind, name=name, near=near)
    try:
        session_id = uuid.UUID(str(roundtable_id))
    except ValueError:
        raise HTTPException(409, f"Nothing was added: no roundtable is named. {how}") from None
    session = (await db.execute(select(EngineChatSession).where(EngineChatSession.id == session_id))).scalar_one_or_none()
    if session is None or session.session_type != "roundtable" or slug(name) not in re.sub(r"[^a-z0-9]+", "_", (session.title or "").lower()):
        raise HTTPException(409, f"Nothing was added: that is no roundtable about {name}. {how}")
    if session.created_at < datetime.now(timezone.utc) - VOTE_KEPT:
        raise HTTPException(409, f"Nothing was added: that vote is older than {VOTE_KEPT.days} days. {how}")
    votes: dict[str, str] = {}
    for message in (await db.execute(select(EngineChatMessage).where(
            EngineChatMessage.session_id == session_id, EngineChatMessage.role.like("round-%"),
            ).order_by(EngineChatMessage.created_at))).scalars().all():
        said = _VOTE.findall(message.content or "")
        if said:
            votes[str((message.metadata_json or {}).get("agent_id"))] = said[-1].lower()
    yes, no = (sorted(who for who, said in votes.items() if said == word) for word in ("yes", "no"))
    if len(yes) < 2 or len(yes) <= len(no):
        raise HTTPException(409, f"Nothing was added: {len(yes)} yes, {len(no)} no. It needs two yes and more yes than no; "
                                 "a missing vote counts for neither. Read why, change the idea or drop it.")
    return {"roundtable": str(session_id), "yes": yes, "no": no, "at": datetime.now(timezone.utc).isoformat()}


async def _row(db, agent_id: str):
    return (await db.execute(select(EngineAgentState).where(EngineAgentState.agent_id == agent_id).with_for_update())).scalar_one_or_none()


def _delegates() -> dict[str, dict[str, Any]]:
    return {name: agent for name, agent in agents_sync.declared_agents().items()
            if agent.get("delegate_focus") and not agent.get("isolated")}


async def _finish(db, action: str, details: dict[str, Any]) -> None:
    db.add(ActivityLog(action=action, skill="agent_manager", details=details, success=True))
    await db.commit()
    await agents_sync.load_added(db)
    from graph_sync import sync_skill_graph
    await sync_skill_graph()


async def add_persona(db, *, name: str, description: str, how_it_works: str, keywords: list[str], agent: str,
                      roundtable_id: str | None, emoji: str = "🎭") -> dict[str, Any]:
    focus_id, delegates = slug(name), _delegates()
    if agent not in delegates:
        raise HTTPException(422, f"agent: the one that works in it, one of {', '.join(delegates)}.")
    profiles = (await db.execute(select(FocusProfileEntry))).scalars().all()
    if any(row.focus_id == focus_id for row in profiles) or focus_id in agents_sync.declared_agents():
        raise HTTPException(409, f"{focus_id} exists already. Nothing was changed.")
    if sum(len(one.get("added_focus", [])) for one in delegates.values()) >= MOST_PERSONAS:
        raise HTTPException(409, f"You have added {MOST_PERSONAS} personas, the most there can be. Retire one first.")
    row = FocusProfileEntry(focus_id=focus_id, display_name=name.strip()[:100], emoji=emoji[:10], description=description.strip(),
                            expertise_keywords=[word.lower() for word in keywords], system_prompt_addon=how_it_works.strip(), enabled=True)
    near, score = await _nearest(_persona_text(row), {one.focus_id: _persona_text(one) for one in profiles if one.enabled})
    if score >= ALIKE:
        raise HTTPException(409, f"Nothing was added: {near} is almost the same (likeness {score:.2f}, the limit is {ALIKE}). Use it.")
    vote = await _vote(db, roundtable_id, "persona", name, near)
    holder = await _row(db, agent)
    db.add(row)
    kept = dict(holder.metadata_json or {})
    holder.metadata_json = {**kept, "added_focus": [*kept.get("added_focus", []), {"focus": focus_id, **vote}]}
    told = {"persona": focus_id, "agent": agent, "nearest": near, "likeness": round(score, 2), "yes": vote["yes"], "no": vote["no"]}
    await _finish(db, "team.persona_added", told)
    return {**told, "use": f"focus='{focus_id}' with agent='{agent}'"}


async def add_agent(db, *, name: str, good_for: str, focus: str, skills: list[str], roundtable_id: str | None) -> dict[str, Any]:
    agent_id, delegates = slug(name), _delegates()
    persona = await db.get(FocusProfileEntry, focus)
    if persona is None or not persona.enabled:
        raise HTTPException(422, "focus: an existing persona (focus__list). Add the persona first when it is new.")
    there = await _row(db, agent_id)
    if agent_id in agents_sync.declared_agents() or (there is not None and not (there.metadata_json or {}).get("added")):
        raise HTTPException(409, f"{agent_id} exists already. Nothing was changed.")
    if sum(1 for one in delegates.values() if one.get("added")) >= MOST_AGENTS:
        raise HTTPException(409, f"You have added {MOST_AGENTS} agents, the most there can be. Retire one first.")
    held = {row.agent_id: set(row.skills or []) for row in (await db.execute(
        select(EngineAgentState).where(EngineAgentState.agent_id.in_(delegates)))).scalars().all()}
    may_hold, core = set().union(*held.values()), set.intersection(*held.values())
    if refused := sorted(set(skills) - may_hold):
        raise HTTPException(422, f"skills: a new agent holds only what a delegate holds already, not {', '.join(refused)}. "
                                 f"Possible: {', '.join(sorted(may_hold - core))}.")
    near, score = await _nearest(f"{name}: {good_for}", {one: f"{agent['display_name']}: {agent.get('good_for', '')}" for one, agent in delegates.items()})
    if score >= ALIKE:
        raise HTTPException(409, f"Nothing was added: {near} is asked for almost the same (likeness {score:.2f}, the limit is {ALIKE}). "
                                 "Hand it the work, or add a persona to it.")
    vote = await _vote(db, roundtable_id, "agent", name, near)
    model = await _row(db, near)
    row = there or EngineAgentState(agent_id=agent_id, agent_type="sub_agent", parent_agent_id="aria")
    row.display_name, row.focus_type, row.enabled, row.app_managed = name.strip()[:100], focus, True, True
    row.skills, row.capabilities = sorted(core | set(skills)), []
    row.model, row.fallback_model, row.timeout_seconds, row.rate_limit = model.model, model.fallback_model, model.timeout_seconds, {}
    row.metadata_json = {"mind_files": MIND_FILES, "added": {"good_for": " ".join(good_for.split())[:300], **vote}}
    if there is None:
        db.add(row)
    told = {"agent": agent_id, "focus": focus, "skills": sorted(skills), "nearest": near, "likeness": round(score, 2),
            "yes": vote["yes"], "no": vote["no"]}
    await _finish(db, "team.agent_added", told)
    return {**told, "use": f"agent='{agent_id}', focus='{focus}'"}


async def retire(db, name: str) -> dict[str, Any]:
    """Take back a persona or an agent she added; what the project declares stays."""
    wanted = slug(name)
    for agent_id, agent in _delegates().items():
        if wanted == agent_id and agent.get("added"):
            row = await _row(db, agent_id)
            row.enabled = False
            await _finish(db, "team.agent_retired", {"agent": wanted})
            return {"retired": wanted, "kind": "agent"}
        if wanted in agent.get("added_focus", []):
            row = await _row(db, agent_id)
            kept = dict(row.metadata_json or {})
            row.metadata_json = {**kept, "added_focus": [one for one in kept.get("added_focus", []) if one["focus"] != wanted]}
            if profile := await db.get(FocusProfileEntry, wanted):
                await db.delete(profile)
            await _finish(db, "team.persona_retired", {"persona": wanted, "agent": agent_id})
            return {"retired": wanted, "kind": "persona"}
    raise HTTPException(404, f"{wanted} is no persona or agent you added.")
