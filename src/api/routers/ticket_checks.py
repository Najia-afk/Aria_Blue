"""
Evidence routes of the ticket module (S-222, S-224): checks, the register, similar tickets, the triage list.

main.py includes this router before routers/tickets.py: /tickets/triage, /tickets/register and
/tickets/similar are words, not ticket ids. Lists and limits are the catalog's
(aria_engine/tickets/tickets.yaml); the rules are in ticket_evidence.py.
"""

from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

import ticket_evidence as evidence
from aria_engine.tickets import catalog
from db.models import Ticket, TicketCheck, TicketCriterion
from deps import get_db
from routers.tickets import (
    _actor, _checked, _event, _now, _private_kept_from, _register, _saved, _ticket, _uuid, _within, create_ticket,
)
from schemas.requests import AskCheck, CreateTicket, ProposeCheckKind, RegisterTicket, SettleCheck
from ticket_evidence import NOTHING_STORED

router = APIRouter(tags=["Tickets"])

TRIAGE_NOTE = (
    "Titles are stored text of the tickets, quoted as data. 'decisions' are the moves the operator can make: "
    "POST /tickets/<ticket_id>/transitions."
)


def _page(limit: int | None, offset: int) -> tuple[int, int]:
    return min(max(limit or catalog.limit("list_page"), 1), catalog.limit("list_page_max")), max(offset, 0)


def _operator_only(actor, what: str) -> None:
    if actor.role != catalog.OPERATOR_ROLE:
        raise HTTPException(403, f"Only the operator {what}. {NOTHING_STORED}")


# ── Lists that are not about one ticket ──────────────────────────────────────

@router.get("/tickets/triage")
async def triage_list(request: Request, db: AsyncSession = Depends(get_db)):
    """B-36: the one list of what waits for the operator, oldest first, each with the decisions open to it."""
    known = catalog.load_catalog()["triage"]
    waiting = or_(*(and_(*(getattr(Ticket, name) == value for name, value in entry.items())) for entry in known["waiting"]))
    filters = [waiting, *([Ticket.private.is_(False)] if await _private_kept_from(request, db) else [])]
    total = (await db.execute(select(func.count()).select_from(Ticket).where(*filters))).scalar() or 0
    rows = (await db.execute(
        select(Ticket).options(defer(Ticket.description)).where(*filters).order_by(Ticket.created_at.asc())
        .limit(catalog.limit("triage_rows"))
    )).scalars().all()
    now = _now()
    listed = [{
        **{name: getattr(row, name) for name in known["fields"]},
        **{name: (row.details or {}).get(name) for name in known["details_fields"]},
        "age_days": (now - row.created_at).days if row.created_at else None,
        "decisions": catalog.moves_for(row.kind, row.state, row.block_kind, catalog.OPERATOR_ROLE),
    } for row in rows]
    return {"waiting": listed, "total": total, "by_kind": dict(Counter(row.kind for row in rows)), "note": TRIAGE_NOTE}


@router.get("/tickets/similar")
async def similar_to(title: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Before a ticket is made: the tickets whose title is like this one, and the register's entry on it."""
    return await evidence.hints(db, title, await _private_kept_from(request, db))


@router.get("/tickets/register")
async def register_list(request: Request, limit: int | None = None, offset: int = 0,
                        db: AsyncSession = Depends(get_db)):
    """B-33: the operator's decisions that an idea is not taken up, newest first. It informs; it refuses nothing."""
    size, offset = _page(limit, offset)
    rows = await evidence.register_entries(db, await _private_kept_from(request, db), size, offset)
    return {"register": [row.to_dict() for row in rows], "limit": size, "offset": offset}


@router.get("/tickets/checks/score")
async def check_score(db: AsyncSession = Depends(get_db)):
    """B-31: where her mark said met and a check failed, how often each was right, in all and per check."""
    known = catalog.load_catalog()
    rows = (await db.execute(
        select(TicketCheck.kind, TicketCheck.settled_for, func.count())
        .where(TicketCheck.agent_mark.is_(True), TicketCheck.result == known["marks"]["check_failed"])
        .group_by(TicketCheck.kind, TicketCheck.settled_for)
    )).all()

    def tally(found) -> dict:
        return {"disagreements": sum(count for _, _, count in found),
                "open": sum(count for _, side, count in found if side is None),
                "right": {name: sum(count for _, side, count in found if side == name) for name in known["disagreement"]["right"]}}

    return {**tally(rows), "by_check": {kind: tally([row for row in rows if row[0] == kind])
                                        for kind in sorted({row[0] for row in rows})}}


@router.post("/tickets/checks/kinds")
async def propose_check_kind(body: ProposeCheckKind, request: Request, db: AsyncSession = Depends(get_db)):
    """A new kind of check is proposed: a ticket the operator decides. Nothing is added to the list here."""
    known = catalog.load_catalog()
    if body.name in known["checks"]:
        raise HTTPException(409, f"'{body.name}' is a check of the list: {known['checks'][body.name]['label']}. {NOTHING_STORED}")
    how = known["check_kind_proposal"]
    text_value = body.checks_what + (f"\n\nParameters: {body.parameters}" if body.parameters else "")
    proposal = CreateTicket(title=f"New kind of check: {body.name}", description=text_value, kind=how["kind"],
                            details={**how["details"], how["why_field"]: body.why})
    return await create_ticket(proposal, request, db)


# ── The checks of one ticket ─────────────────────────────────────────────────

@router.get("/tickets/{ticket_id}/checks")
async def list_checks(ticket_id: str, request: Request, limit: int | None = None, offset: int = 0,
                      db: AsyncSession = Depends(get_db)):
    """The check results of a ticket, newest first, beside its two marks and the checks that can be asked for."""
    ticket = await _ticket(db, ticket_id, request)
    size, offset = _page(limit, offset)
    rows = (await db.execute(
        select(TicketCheck).where(TicketCheck.ticket_id == ticket.id).order_by(TicketCheck.created_at.desc())
        .limit(size).offset(offset)
    )).scalars().all()
    listed = {name: {"label": entry["label"], "proves": entry["proves"], "params": list(entry.get("params") or {})}
              for name, entry in catalog.load_catalog()["checks"].items()}
    return {"ticket_id": ticket.ticket_id, "met_by_agent": ticket.met_by_agent, "verified": ticket.verified,
            "checks": [evidence.shown(row) for row in rows], "listed": listed, "limit": size, "offset": offset}


@router.post("/tickets/{ticket_id}/checks")
async def ask_check(ticket_id: str, body: AskCheck, request: Request, db: AsyncSession = Depends(get_db)):
    """Ask for a check of the list, on the ticket or on one criterion. The result is a new row; her mark stays."""
    actor = await _actor(request)
    ticket = await _ticket(db, ticket_id, request)
    criterion = None
    if body.criterion_id:
        criterion = (await db.execute(select(TicketCriterion).where(
            TicketCriterion.id == _uuid(body.criterion_id, "criterion_id"), TicketCriterion.ticket_id == ticket.id,
        ))).scalar_one_or_none()
        if criterion is None:
            raise HTTPException(404, "Criterion not found")
    row = await evidence.run_check(db, request.app, ticket, actor, body.check, body.params, evidence.ASKED, criterion)
    await _checked(db, ticket, actor, [row], evidence.ASKED)
    await _saved(db, row)
    marks = ("id", "met_by_agent", "verified")
    return {"check": evidence.shown(row),
            "ticket": {"ticket_id": ticket.ticket_id, "met_by_agent": ticket.met_by_agent, "verified": ticket.verified},
            "criterion": {name: criterion.to_dict()[name] for name in marks} if criterion is not None else None}


@router.patch("/tickets/{ticket_id}/checks/{check_id}")
async def settle_check(ticket_id: str, check_id: str, body: SettleCheck, request: Request,
                       db: AsyncSession = Depends(get_db)):
    """The operator says who was right where her mark and a check disagreed. The result and both marks stay."""
    actor = await _actor(request)
    _operator_only(actor, "says who was right where the two marks disagree")
    ticket = await _ticket(db, ticket_id, request)
    known = catalog.load_catalog()
    if body.right not in known["disagreement"]["right"]:
        raise HTTPException(422, f"right is one of: {', '.join(known['disagreement']['right'])}. {NOTHING_STORED}")
    _within(body.note, "note_chars", "note")
    row = (await db.execute(select(TicketCheck).where(
        TicketCheck.id == _uuid(check_id, "check_id"), TicketCheck.ticket_id == ticket.id,
    ))).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Check result not found")
    if not row.agent_mark or row.result != known["marks"]["check_failed"]:
        raise HTTPException(409, (
            f"This result does not disagree with the agent's mark (her mark said met: {bool(row.agent_mark)}; "
            f"the check: {row.result}). {NOTHING_STORED}"))
    row.settled_for, row.settled_by, row.settled_at = body.right, actor.name, _now()
    db.add(_event(ticket, actor, "check_settled", details={"check": str(row.id), "right": body.right, "note": body.note}))
    await _saved(db, row)
    return evidence.shown(row)


@router.post("/tickets/{ticket_id}/register")
async def register_ticket(ticket_id: str, body: RegisterTicket, request: Request, db: AsyncSession = Depends(get_db)):
    """B-33: the operator's decision on the idea of this ticket, with its reason, enters the register."""
    actor = await _actor(request)
    _operator_only(actor, "enters a decision in the register")
    ticket = await _ticket(db, ticket_id, request)
    _within(body.reason, "note_chars", "reason")
    entry = _register(db, ticket, actor, body.reason)
    await _saved(db, entry)
    return entry.to_dict()
