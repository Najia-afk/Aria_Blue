"""Creative Pulse reads (S-15C): the work items of the page are tickets, counted from what is stored.

An experiment and a fact-check claim are tickets written from the activity rows of their skill
(creative_tickets.py). The other items of the page (ideas, community items, posts) are not work
and have no state: they are activity rows only, read by GET /activities/visualization.
"""
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import tickets_migrate as migration
from aria_engine.tickets import catalog
from db.models import Ticket
from deps import get_db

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
