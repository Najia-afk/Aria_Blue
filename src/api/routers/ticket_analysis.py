"""
The analysis of a ticket: scope, risks, opportunities and references, for a reader who decides on it.

    POST /api/tickets/{ticket_id}/analysis — write or change it, say that none is needed, or remove it
    GET  /api/tickets/{ticket_id}/steps    — the parts a larger ticket was split into, and how far each is

It reaches a goal by its goal_id: goals and tickets are one list. The "must" items of the scope become criteria of the
ticket (rows of ticket_criteria) and are not stored a second time. What an analysis can hold and how much is the
catalog's (``analysis`` of aria_engine/tickets/tickets.yaml). It changes no state, no priority and none of the words
of the ticket, apart from the criteria that join its checklist. It is information: no route waits for it.

A larger ticket can name its steps in the same call: each becomes a sub-ticket with its own criteria, and a goal too.
The id of a step follows from its ticket and its title, so the same call again makes no second one.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import ticket_mirror
import ticket_steps
from aria_engine.tickets import analysis, catalog, checklist
from db.models import Ticket, TicketCriterion, TicketLink
from deps import get_db, refuse_test_write
from routers.goals import _deliverable_problem
from routers.tickets import (
    _Actor, _actor, _by_id, _event, _new_criterion, _now, _origin_made_by, _private_kept_from, _saved, _ticket,
)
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


def _step_id(ticket: Ticket, title: str) -> uuid.UUID:
    return uuid.uuid5(ticket.id, f"step:{checklist.same(title)}")


async def _add_steps(db: AsyncSession, ticket: Ticket, steps: list[dict], actor: _Actor) -> list[str]:
    """The steps that are not there yet, as sub-tickets in the order they are named. One that is there stays as it is."""
    if ticket.parent_id is not None:
        raise analysis.Refused("This ticket is itself a step of another, and steps go one level deep. Give it criteria instead.")
    if not ticket_steps.is_open(ticket):
        raise analysis.Refused(f"This ticket is closed ({ticket.state}): open it again to give it steps.")
    rows = (await db.execute(select(Ticket).where(Ticket.parent_id == ticket.id))).scalars().all()
    there = {name: row for row in rows if row.parent_id == ticket.id for name in (row.id, checklist.same(row.title))}
    known = [there.get(_step_id(ticket, step["title"])) or there.get(checklist.same(step["title"])) for step in steps]
    counted, most = len(await ticket_steps.of(db, ticket)), catalog.limit("analysis_steps")
    if counted + known.count(None) > most:
        raise analysis.Refused(f"The ticket would have {counted + known.count(None)} steps; this call makes at most {most}. "
                               "One more part is a ticket with parent_id (tickets__create_ticket).")
    rank, state, now, made = max([row.rank or 0 for row in there.values()], default=0), catalog.initial_state(), _now(), []
    for at, step in enumerate(steps):
        if known[at] is not None:
            continue
        rank, key = rank + 1, _step_id(ticket, step["title"])
        known[at] = child = Ticket(
            id=key, ticket_id=f"T-{key.hex[:10]}", kind=ticket.kind, origin=_origin_made_by(actor), state=state,
            status=catalog.status_of_state(ticket.kind, state), title=step["title"], description=step["description"],
            priority=ticket.priority, rank=rank, sprint=ticket.sprint, assigned_to=step["assigned_to"], private=ticket.private,
            parent_id=ticket.id, progress=0, details={}, created_at=now, updated_at=now)
        db.add(child)
        await db.flush()
        for position, words in enumerate(step["criteria"]):
            db.add(TicketCriterion(id=uuid.uuid4(), ticket_id=key, position=position, criterion=words, met_by_agent=False))
        for number in step["waits_for"]:
            db.add(TicketLink(id=uuid.uuid4(), ticket_id=known[number - 1].id, kind=ticket_steps.WAITS, target_id=key))
        db.add(_event(child, actor, "created", to_state=state, details={"step_of": ticket.ticket_id}))
        await ticket_mirror.carry(db, child, count=False)  # its ticket is counted once, when it is saved itself
        made.append(child.ticket_id)
    return made


async def _write(db: AsyncSession, request: Request, ticket: Ticket, body: AnalyseTicket, actor: _Actor) -> dict:
    """Bring the analysis of the ticket to what the body says. Returns what the event tells."""
    sent = body.model_dump(exclude_none=True, exclude={"not_needed", "remove", "reason"})
    signed = {"written_by": actor.name or actor.key, "written_at": _now().isoformat()}
    if body.not_needed is not None:
        if sent:
            raise analysis.Refused("not_needed is the reason why the ticket needs no analysis; it goes with no other section.")
        reason = analysis.text(body.not_needed, "not_needed")
        ticket.details = {**(ticket.details or {}), analysis.KEY: {analysis.NOT_NEEDED: reason, **signed}}
        return {analysis.NOT_NEEDED: reason}
    if not sent:
        raise analysis.Refused(f"The body names no section. The sections: must, {', '.join(analysis.sections())}, steps, "
                               "learned, risks_came_true; or not_needed, or remove.")
    new = analysis.checked(sent)
    if "learned" in sent:
        new[analysis.LEARNED] = analysis.text(sent["learned"], "learned") if sent["learned"] else ""
    if "risks_came_true" in sent:
        new["risks"] = analysis.came_true({**(analysis.of(ticket) or {}), **new}, sent["risks_came_true"])
    await _references_are_there(db, request, new.get("references") or [])
    added = await _add_criteria(db, ticket, sent["must"], actor) if "must" in sent else 0
    made = await _add_steps(db, ticket, analysis.checked_steps(sent["steps"]), actor) if "steps" in sent else []
    ticket.details = {**(ticket.details or {}), analysis.KEY: {**analysis.merged(analysis.of(ticket), new), **signed}}
    return {"sections": sorted(sent), "criteria_added": added, **({"steps_added": made} if made else {}),
            **({"reason": analysis.text(body.reason, "reason")} if body.reason else {})}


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
    await db.flush()
    await _saved(db, ticket)
    criteria = [{"id": str(row.id), "criterion": row.criterion, "met_by_agent": bool(row.met_by_agent)}
                for row in await ticket_mirror.criteria_of(db, ticket)]
    steps = await ticket_steps.summary(db, ticket, await _private_kept_from(request, db))
    return {"ticket_id": ticket.ticket_id, "analysis": analysis.of(ticket), "criteria": criteria, **({"steps": steps} if steps else {})}


@router.get("/tickets/{ticket_id}/steps")
async def ticket_steps_shown(ticket_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """The steps of a ticket in their order: state, who works on each, criteria met, the last result with its files, and the next."""
    ticket = await _ticket(db, ticket_id, request)
    return {"ticket_id": ticket.ticket_id, **await ticket_steps.shown(db, ticket, await _private_kept_from(request, db))}
