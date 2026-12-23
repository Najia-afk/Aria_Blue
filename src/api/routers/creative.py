"""Creative Pulse reads (S-15C): the work items of the page are tickets, counted from what is stored.

An experiment and a fact-check claim are tickets written from the activity rows of their skill
(creative_tickets.py). An idea has no state of its own: it is an activity row, and what became of it is
one more row that names the ticket, the post or the file (creative_ideas.py).
"""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import creative_ideas as follow
import tickets_migrate as migration
from aria_engine.tickets import catalog
from db.models import ActivityLog, Ticket
from deps import get_db, verified_caller
from routers import activities, artifacts
from routers.tickets import _by_id, _private_kept_from

router = APIRouter(tags=["Creative"])
_MOST = 200  # as GET /activities/visualization bounds its own list
_FIELDS = ("ticket_id", "kind", "title", "description", "state", "block_kind", "status")
_TIMES = ("created_at", "updated_at", "completed_at")


def _shown(ticket: Ticket) -> dict:
    times = {name: getattr(ticket, name).isoformat() if getattr(ticket, name) else None for name in _TIMES}
    return {**{name: getattr(ticket, name) for name in _FIELDS}, **times}


@router.get("/creative/work")
async def creative_work(limit: int = 20, db: AsyncSession = Depends(get_db)):
    """The experiments and the fact-check claims as their tickets: how many by kind and state, and the newest."""
    known, read = catalog.load_catalog(), migration.read_origins()
    mine = (Ticket.origin.in_(sorted(read)), migration.not_withdrawn())
    counted = await db.execute(select(Ticket.kind, Ticket.state, func.count()).where(*mine).group_by(Ticket.kind, Ticket.state))
    by_kind: dict[str, dict] = {known["origins"][origin]["kind"]: {} for origin in read}
    for kind, state, count in counted.all():
        by_kind.setdefault(kind, {})[state] = int(count)
    newest = await db.execute(select(Ticket).where(*mine).order_by(Ticket.updated_at.desc()).limit(max(1, min(limit, _MOST))))
    states = known["states"]
    return {
        "kinds": [{"kind": kind, "label": (known["kinds"].get(kind) or {}).get("label", kind),
                   "total": sum(by_state.values()),
                   "open": sum(count for state, count in by_state.items() if (states.get(state) or {}).get("open")),
                   "by_state": by_state} for kind, by_state in by_kind.items()],
        "items": [_shown(ticket) for ticket in newest.scalars().all()],
        "states": {name: {"label": entry["label"], "colour": entry["colour"]} for name, entry in states.items()},
        "read_from": sorted({known["origins"][origin]["copied_from"] for origin in read}),
    }


class IdeaOutcome(BaseModel):
    """What became of an idea, as the one who had it says."""
    became: str
    ref: str = Field("", max_length=400)
    note: str = Field("", max_length=follow.NOTE_CHARS)


@router.get("/creative/ideas")
async def creative_ideas(request: Request, days: int = 30, limit: int = 50, db: AsyncSession = Depends(get_db)):
    """The brainstormed ideas of a period and what became of each, and when each creative skill was last used.

    ``days`` 0 is the whole history. ``unsaid`` are the ideas nobody said anything about: that is not known, not nothing.
    """
    since = follow.since_days(max(0, min(days, 3650)))
    kept = await _private_kept_from(request, db)
    answer = await follow.ideas(db, since, max(1, min(limit, _MOST)), artifacts._storage_root(), kept)
    names = activities.CREATIVE_SKILL_TARGETS
    answer["tools"] = await follow.tools(
        db, since, names, activities._creative_skill_candidates(names), activities._normalize_skill_name)
    return answer


@router.post("/creative/ideas/{idea_id}/outcome")
async def follow_idea(idea_id: str, body: IdeaOutcome, request: Request, db: AsyncSession = Depends(get_db)):
    """Say what became of an idea: chosen, ticket, post, file or dropped. The ticket, the post or the file must be there."""
    became, ref = body.became.strip().lower(), body.ref.strip()
    if became not in follow.BECAME:
        raise HTTPException(422, f"became is one of: {', '.join(follow.BECAME)}. Nothing was stored.")
    if not await follow.idea_is_there(db, idea_id):
        raise HTTPException(404, f"No idea '{idea_id}'. An idea_id is <session_id>-<number>, as brainstorm__add_idea answers it. Nothing was stored.")
    if became in follow.NEEDS_REF and not ref:
        raise HTTPException(422, f"A {became} needs ref: {follow.NEEDS_REF[became]}. Nothing was stored.")
    if became == follow.TICKET:
        ticket = (await db.execute(select(Ticket).where(_by_id(ref)))).scalar_one_or_none()
        if ticket is None or (ticket.private and await _private_kept_from(request, db)):
            raise HTTPException(404, f"No ticket or goal '{ref}'. Nothing was stored.")
        if ticket.private:
            raise HTTPException(409, "That ticket is private, and what is said of an idea is not. Nothing was stored.")
        ref = ticket.ticket_id
    elif became == follow.POST:
        post = await follow.post_of(db, ref)
        if post is None:
            raise HTTPException(404, f"No social post '{ref}'. Nothing was stored.")
        ref = str(post.id)      # the row keeps its id when a draft is sent
    elif became == follow.FILE:
        ref = await asyncio.to_thread(follow.file_of, artifacts._storage_root(), ref)
        if ref is None:
            raise HTTPException(404, f"No file '{body.ref.strip()}' in aria_memories/. Nothing was stored.")
    else:
        ref = ""
    said = {"idea_id": idea_id, "session_id": idea_id.partition("-")[0], "became": became, "ref": ref or None,
            "note": body.note.strip() or None, "by": (await verified_caller(request)).agent or None}
    if became == follow.TICKET:
        said["ticket_id"] = ref
    db.add(ActivityLog(action=follow.FOLLOWED, skill="brainstorm", details=said, success=True))
    await db.commit()
    return said
