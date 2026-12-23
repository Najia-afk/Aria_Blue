"""
The analysis of a ticket: scope, risks, opportunities and references, for a reader who decides on it.

    POST /api/tickets/{ticket_id}/analysis — write or change it, say that none is needed, or remove it

It reaches a goal by its goal_id: goals and tickets are one list. The "must" items of the scope become criteria of the
ticket (rows of ticket_criteria) and are not stored a second time. What an analysis can hold and how much is the
catalog's (``analysis`` of aria_engine/tickets/tickets.yaml). It changes no state, no priority and none of the words
of the ticket, apart from the criteria that join its checklist. It is information: no route waits for it.
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import ticket_mirror
from aria_engine.tickets import analysis, catalog, checklist
from db.models import Ticket
from deps import get_db, refuse_test_write
from routers.goals import _deliverable_problem
from routers.tickets import _Actor, _actor, _by_id, _event, _new_criterion, _now, _private_kept_from, _saved, _ticket
from schemas.requests import AnalyseTicket
from ticket_evidence import NOTHING_STORED

router = APIRouter(tags=["Tickets"])


async def _references_are_there(db: AsyncSession, request: Request, references: list[dict]) -> None:
    """A named artifact is a file with content, a named ticket is stored. A web address is not opened here."""
    for at, reference in enumerate(references, 1):
        if path := reference.get("artifact"):
            problem, _, _ = _deliverable_problem(path)
            if problem:
                raise analysis.Refused(f"references[{at}].artifact {path!r} {problem}.")
        if named := reference.get("ticket"):
            found = (await db.execute(select(Ticket.ticket_id, Ticket.private).where(_by_id(named)))).first()
            if found is None or (found.private and await _private_kept_from(request, db)):
                raise analysis.Refused(f"references[{at}].ticket {named!r} is no ticket.")
            reference["ticket"] = found.ticket_id


async def _add_criteria(db: AsyncSession, ticket: Ticket, must, actor: _Actor) -> int:
    """The "must" items that are no criterion yet, as criteria. One that is there stays as it is, with its marks."""
    held = await ticket_mirror.criteria_of(db, ticket)
    there = {checklist.same(row.criterion) for row in held}
    new = {}
    for at, item in enumerate(analysis.items(must, "must", "criteria_per_ticket"), 1):
        words = analysis.text(item, f"must[{at}]")
        if checklist.same(words) not in there:
            new.setdefault(checklist.same(words), words)
    most = catalog.limit("criteria_per_ticket")
    if len(held) + len(new) > most:
        raise analysis.Refused(f"must would give the ticket {len(held) + len(new)} criteria; the most is {most}.")
    for position, words in enumerate(new.values(), len(held)):
        db.add(_new_criterion(ticket, position, words, actor))
    return len(new)


async def _write(db: AsyncSession, request: Request, ticket: Ticket, body: AnalyseTicket, actor: _Actor) -> dict:
    """Bring the analysis of the ticket to what the body says. Returns what the event tells."""
    sent = body.model_dump(exclude_none=True, exclude={"not_needed", "remove"})
    signed = {"written_by": actor.name or actor.key, "written_at": _now().isoformat()}
    if body.not_needed is not None:
        if sent:
            raise analysis.Refused("not_needed is the reason why the ticket needs no analysis; it goes with no other section.")
        reason = analysis.text(body.not_needed, "not_needed")
        ticket.details = {**(ticket.details or {}), analysis.KEY: {analysis.NOT_NEEDED: reason, **signed}}
        return {analysis.NOT_NEEDED: reason}
    if not sent:
        raise analysis.Refused(f"The body names no section. The sections: must, {', '.join(analysis.sections())}; or not_needed, or remove.")
    new = analysis.checked(sent)
    await _references_are_there(db, request, new.get("references") or [])
    added = await _add_criteria(db, ticket, sent["must"], actor) if "must" in sent else 0
    ticket.details = {**(ticket.details or {}), analysis.KEY: {**analysis.merged(analysis.of(ticket), new), **signed}}
    return {"sections": sorted(sent), "criteria_added": added}


@router.post("/tickets/{ticket_id}/analysis")
async def analyse_ticket(ticket_id: str, body: AnalyseTicket, request: Request, db: AsyncSession = Depends(get_db)):
    """Write the analysis of a ticket or change the sections that are sent; with ``not_needed`` say why it has none; ``remove`` it."""
    refuse_test_write(request)
    actor = await _actor(request)
    ticket = await _ticket(db, ticket_id, request)
    if body.remove:
        if analysis.of(ticket) is None:
            raise HTTPException(404, f"Ticket {ticket.ticket_id} holds no analysis. {NOTHING_STORED}")
        ticket.details = {name: value for name, value in ticket.details.items() if name != analysis.KEY}
        db.add(_event(ticket, actor, "analysis_removed"))
    else:
        try:
            told = await _write(db, request, ticket, body, actor)
        except analysis.Refused as refused:
            raise HTTPException(422, f"{refused} {NOTHING_STORED}") from refused
        db.add(_event(ticket, actor, "analysed", details=told))
    ticket.updated_at = _now()
    await _saved(db, ticket)
    criteria = [{"id": str(row.id), "criterion": row.criterion, "met_by_agent": bool(row.met_by_agent)}
                for row in await ticket_mirror.criteria_of(db, ticket)]
    return {"ticket_id": ticket.ticket_id, "analysis": analysis.of(ticket), "criteria": criteria}
