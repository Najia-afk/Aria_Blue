"""The steps of a larger ticket: its sub-tickets, one level deep, in the order of their rank.

A step is a ticket like any other (tickets.parent_id), so it is a goal too and the work cycle can take it. What is
said here is read from the steps, never typed: how many are done, which is the next, who works on one, what came of
it. A step that waits for another is the target of its "blocks" link. Nothing here starts, orders, blocks or closes
work: the one thing that follows from the steps is the progress of their ticket and, when the last one is done, its
way to review, where its holder decides (ticket_mirror.count_steps).
"""
from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.orm import aliased

from aria_engine.tickets import analysis, catalog
from db.models import Ticket, TicketCheck, TicketCriterion, TicketEvent, TicketLink, TicketQueueEntry, TicketRun

WAITS = "blocks"  # key of the catalog's relation_kinds
_LAST = 2_000_000_000  # where a step without a rank stands
_ARTIFACTS_SHOWN = 3


def is_done(step: Ticket) -> bool:
    """Whether a step was done; one that was archived after that still is."""
    if catalog.state(step.state).get("open"):
        return False
    return any(catalog.state(state).get("met") for state in (
        step.state, catalog.state_of_status(step.kind, step.status)[0] if step.status else ""))


def is_open(step: Ticket) -> bool:
    return bool(catalog.state(step.state).get("open"))


async def of(db, ticket: Ticket) -> list[Ticket]:
    """The steps of a ticket that count: a dropped one (closed without being done) is left out."""
    rows = (await db.execute(
        select(Ticket).where(Ticket.parent_id == ticket.id)
        .order_by(func.coalesce(Ticket.rank, _LAST), Ticket.created_at, Ticket.id)
    )).scalars().all()
    return [row for row in rows if row.parent_id == ticket.id and (is_open(row) or is_done(row))]


def progress(steps: list[Ticket]) -> float:
    return round(100 * sum(map(is_done, steps)) / len(steps), 2)


async def _waits_for(db, steps: list[Ticket]) -> dict:
    """For each step, the numbers of the steps it waits for (all of them, done or not)."""
    numbers = {step.id: at for at, step in enumerate(steps, 1)}
    links = (await db.execute(
        select(TicketLink).where(TicketLink.kind == WAITS, TicketLink.ticket_id.in_(numbers), TicketLink.target_id.in_(numbers))
    )).scalars().all()
    waits: dict = {step.id: [] for step in steps}
    for link in links:
        waits[link.target_id].append(numbers[link.ticket_id])
    return {step: sorted(found) for step, found in waits.items()}


def _next(steps: list[Ticket], waits: dict) -> Ticket | None:
    """The first open step that can be worked on now; the first open one where every one waits."""
    can = [step for step in steps if is_open(step) and catalog.state(step.state).get("claimable", True) and
           catalog.state(step.state).get("needs") != "block_kind" and all(is_done(steps[at - 1]) for at in waits[step.id])]
    return next(iter(can), next((step for step in steps if is_open(step)), None))


async def summary(db, ticket: Ticket, kept_private: bool = False) -> dict | None:
    """What an answer says about the steps of a ticket; None for a ticket that has none. A private step is counted, not named."""
    steps = await of(db, ticket)
    if not steps:
        return None
    after, done = _next(steps, await _waits_for(db, steps)), sum(map(is_done, steps))
    told = {"done": done, "total": len(steps), "text": f"{done} of {len(steps)} steps done",
            "next": {"ticket_id": after.ticket_id, "title": after.title, "state": after.state}
            if after and not (kept_private and after.private) else None}
    learned = (analysis.of(ticket) or {}).get(analysis.LEARNED)
    if done == len(steps) and is_open(ticket) and not learned:
        told["hint"] = analysis.known()["steps_done_hint"]
    return told


async def _newest(db, model, ids: list, moment, *where) -> dict:
    """The newest row of each ticket."""
    rows = (await db.execute(select(model).where(model.ticket_id.in_(ids), *where).order_by(moment.desc()))).scalars().all()
    newest: dict = {}
    for row in rows:
        newest.setdefault(row.ticket_id, row)
    return newest


async def shown(db, ticket: Ticket, kept_private: bool) -> dict:
    """The steps for the page of their ticket: state, who works on it, criteria met, last result and its files."""
    steps = [step for step in await of(db, ticket) if not (kept_private and step.private)]
    ids = [step.id for step in steps]
    if not ids:
        return {"steps": [], "summary": None}
    runs = await _newest(db, TicketRun, ids, TicketRun.started_at)
    results = await _newest(db, TicketEvent, ids, TicketEvent.created_at, TicketEvent.event == "executor_result")
    queued = await _newest(db, TicketQueueEntry, ids, TicketQueueEntry.created_at, TicketQueueEntry.ended_at.is_(None))
    files = (await db.execute(
        select(TicketCheck.ticket_id, TicketCheck.params).where(
            TicketCheck.ticket_id.in_(ids), TicketCheck.params.has_key("path"),
            TicketCheck.result == catalog.load_catalog()["marks"]["check_passed"]).order_by(TicketCheck.created_at.desc())
    )).all()
    criteria = {row[0]: (row[1], row[2]) for row in (await db.execute(
        select(TicketCriterion.ticket_id, func.count().filter(TicketCriterion.met_by_agent), func.count())
        .where(TicketCriterion.ticket_id.in_(ids)).group_by(TicketCriterion.ticket_id)
    )).all()}
    waits, listed = await _waits_for(db, steps), []
    for at, step in enumerate(steps, 1):
        run, told = runs.get(step.id), (results[step.id].details or {}) if step.id in results else {}
        at_work = run.agent_id if run is not None and run.ended_at is None else None
        artifacts = [*(told.get("artifacts") or []), *(params["path"] for owner, params in files if owner == step.id)]
        listed.append({
            "number": at, "id": str(step.id), "ticket_id": step.ticket_id, "title": step.title, "state": step.state,
            "block_kind": step.block_kind, "done": is_done(step), "waits_for": waits[step.id],
            "worked_on_by": at_work, "queued_for": queued[step.id].agent_id if step.id in queued and not at_work else None,
            "assigned_to": step.assigned_to,
            "criteria_met": criteria.get(step.id, (0, 0))[0], "criteria": criteria.get(step.id, (0, 0))[1],
            "last_run": {"agent_id": run.agent_id, "outcome": run.outcome, "ended_at": run.ended_at, "note": run.note} if run is not None else None,
            "result": told.get("answer") or None, "artifacts": list(dict.fromkeys(artifacts))[:_ARTIFACTS_SHOWN],
        })
    return {"steps": listed, "summary": await summary(db, ticket, kept_private)}


def to_do() -> list:
    """The work a holder can go on with: open, not blocked, waiting for no other ticket; of a split ticket only its next step.

    A suggestion: what is left out can be worked on all the same.
    """
    known = catalog.load_catalog()
    states = known["states"]
    open_states = [name for name, entry in states.items() if entry.get("open")]
    workable = [name for name in open_states if states[name].get("claimable") and states[name].get("needs") != "block_kind"]
    step, before, blocker = aliased(Ticket), aliased(Ticket), aliased(Ticket)
    order = lambda row: tuple_(func.coalesce(row.rank, _LAST), row.created_at, row.id)
    waits = select(TicketLink.id).join(blocker, blocker.id == TicketLink.ticket_id).where(
        TicketLink.target_id == Ticket.id, TicketLink.kind == WAITS, blocker.state.in_(open_states))
    earlier = select(before.id).where(before.parent_id == Ticket.parent_id, before.state.in_(workable), order(before) < order(Ticket))
    return [
        Ticket.state.in_(workable), Ticket.kind.in_(catalog.kinds_worded_as(known["default_kind"])),
        ~select(step.id).where(step.parent_id == Ticket.id, step.state.in_(open_states)).exists(),
        ~waits.exists(), or_(Ticket.parent_id.is_(None), ~earlier.exists()),
    ]
