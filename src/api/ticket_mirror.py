"""One list, two tables: a change of a goal or proposal row is a change of its ticket, and the other way round.

From the old row to its ticket (S-13S): a goal or proposal route writes the ticket of its row in its own transaction.

``follow`` after a create or a change, ``withdraw`` after a delete, both before the route's commit.
The mapping is the copy's (tickets_migrate.ticket_of), not a second set of rules: a row without a
ticket gets its whole ticket, and so does a ticket that only the copy wrote. A ticket that a ticket
route wrote since takes the columns this write changed, and moves only when the write changed the
state that the catalog reads from the status and the board column.

Her work is never refused here: a ticket write that fails is undone to its savepoint, logged and
counted, and the route's own write goes on. ``python tickets_migrate.py --compare`` names the row.
No row is removed: the ticket of a deleted row moves to the catalog's withdrawn state.

From the ticket to its row: ``hold`` when a ticket route loads the ticket it changes, ``carry`` before its
commit. The row is copied from the ticket in one statement, so the two are equal column by column. The status
is compared by its word (catalog.word_read): running, review and active are one word, paused and on_hold are
one, and a word that is right already is left as it is written. A ticket worded as a goal that has no goal row
gets one, with its id and its ticket_id; a private ticket has none, and loses the one it had. Neither side
calls the other's function, so nothing goes round. A row that cannot be written undoes the ticket's change too.

The reads, behind the setting GOALS_READ_FROM_TICKETS (off): ``source`` gives a read route its own
table's class, or ``seen_as``: the tickets of that origin under the names of the old table.
"""
import logging
import uuid
from collections import Counter
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import case, cast, delete, exists, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import registry

import ticket_steps
import tickets_migrate as migration
from aria_engine.env import env
from aria_engine.tickets import analysis, catalog, checklist
from db.models import Base, Ticket, TicketCriterion, TicketEvent
from tickets_migrate import LEGACY_GOAL, LEGACY_PROPOSAL  # noqa: F401  the origins a route names

logger = logging.getLogger("aria.api.ticket_mirror")
failures: Counter = Counter()  # ticket writes that failed, by origin, since this process started
_MOVED_WITH_THE_STATE = ("state", "block_kind", "completed_at", "met_by_agent", "met_by", "met_at")
_CLOCKS = ("updated_at", "migrated_at")
READS_SETTING, _ON = "GOALS_READ_FROM_TICKETS", ("1", "true", "yes", "on")
_seen: dict = {}


def _copied_from(origin: str) -> str:
    return catalog.load_catalog()["origins"][origin]["copied_from"]


def _named(columns, key, name: str):
    """The condition that names one row: by its id when the key is a UUID, else by ``name``."""
    try:
        return columns.id == uuid.UUID(str(key))
    except ValueError:
        return columns[name] == key


def _old_rows(origin: str, key, fields):
    """The old rows a write touched: the one a key or a loaded row names; without one, those whose ticket is behind in ``fields``."""
    old = migration.SOURCES[origin].__table__.c
    if key is None:
        differs = or_(*(Ticket.__table__.c[name].is_distinct_from(old[name]) for name in fields))
        return exists().where(Ticket.id == old.id, differs)
    return _named(old, key, "goal_id") if isinstance(key, (str, uuid.UUID)) else old.id == key.id


def _event(ticket_id, origin: str, event: str, fields: list | None = None, **states) -> TicketEvent:
    """The event of a write made through a goal or proposal route. It names the old table and no actor: the route proves none."""
    details = {"origin": origin, "through": _copied_from(origin), **({"fields": fields} if fields else {})}
    return TicketEvent(ticket_id=ticket_id, event=event, details=details, **states)


def _taken(ticket: Ticket, origin: str, values: dict, fields) -> dict:
    """What a ticket that is there takes from the mapping of its row."""
    if ticket.migrated_at is not None and ticket.updated_at <= ticket.migrated_at:
        # Only the copy wrote it: read again whole, as a second run of the copy reads it.
        return {name: value for name, value in values.items() if name not in migration._KEPT_ON_REFRESH}
    model = migration.SOURCES[origin]
    names = [column.name for column in model.__table__.c] if fields is None else list(fields)
    shared, own = migration._shared(model), values["details"]
    taken = {name: values[name] for name in names if name in shared}
    kept = {name: own[name] for name in names if name in own}
    if kept:
        taken["details"] = {**(ticket.details or {}), **kept}
    if catalog.state_of_status(ticket.kind, ticket.status, ticket.board_column) != (values["state"], values["block_kind"]):
        taken.update({name: values[name] for name in _MOVED_WITH_THE_STATE})
    return {**taken, "updated_at": values["migrated_at"]}


def _bring(db, ticket: Ticket, origin: str, taken: dict) -> None:
    """Write what the ticket takes, with one event that names what changed."""
    changed = sorted(name for name, value in taken.items() if name not in _CLOCKS and getattr(ticket, name) != value)
    if not changed and "migrated_at" not in taken:
        return
    left = ticket.state
    for name, value in taken.items():
        setattr(ticket, name, value)
    if "state" in changed:
        db.add(_event(ticket.id, origin, "transition", changed, from_state=left, to_state=ticket.state))
    elif changed:
        db.add(_event(ticket.id, origin, "edited", changed))


def _worded_as(origin: str) -> list[str]:
    """The kinds of the tickets that have a row in this old table, whoever made them: only the goals have some."""
    return catalog.kinds_worded_as(catalog.load_catalog()["origins"][origin]["kind"]) if origin == LEGACY_GOAL else []


def _stands_for(origin: str):
    """The tickets of an old table: those copied from it and, for the goals, those of every kind that has its row there."""
    kinds = _worded_as(origin)
    return or_(Ticket.origin == origin, Ticket.kind.in_(kinds)) if kinds else Ticket.origin == origin


async def criteria_of(db, ticket: Ticket) -> list[TicketCriterion]:
    rows = await db.execute(select(TicketCriterion).where(TicketCriterion.ticket_id == ticket.id).order_by(TicketCriterion.position))
    return list(rows.scalars().all())


async def tick(db, ticket: Ticket, by: str | None = None) -> None:
    """A criterion ticked or unticked in a new text carries that mark. ``by``: the name the route proves; a goal route proves none."""
    marks = {checklist.same(line.text): line.met for line in checklist.lines(ticket.description)}
    if not marks:
        return
    for row in await criteria_of(db, ticket):
        met = marks.get(checklist.same(row.criterion), row.met_by_agent)
        if met != row.met_by_agent:
            row.met_by_agent, row.met_by, row.met_at = met, by if met else None, datetime.now(timezone.utc) if met else None


async def _follow(db, origin: str, key, fields) -> None:
    now = datetime.now(timezone.utc)
    old = await db.execute(select(migration.SOURCES[origin].__table__).where(_old_rows(origin, key, fields)))
    for found in old.mappings().all():
        values = migration.ticket_of(origin, dict(found), now)
        ticket = await db.get(Ticket, values["id"])
        if ticket is not None:
            text = ticket.description
            _bring(db, ticket, origin, _taken(ticket, origin, values, fields))
            if ticket.description != text:
                await tick(db, ticket)
                analysis.note_new_text(ticket, text)
            if "progress" in (fields or ()) and await _progress_from_steps(db, ticket):
                await _carry_goal(db, ticket)
            await count_steps(db, ticket.parent_id)
            continue
        db.add(Ticket(**values))
        await db.flush()  # the ticket before its event
        db.add(_event(values["id"], origin, "created", to_state=values["state"]))


async def _withdraw(db, origin: str, key) -> None:
    known, now = catalog.withdrawn(), datetime.now(timezone.utc)
    named = _named(Ticket.__table__.c, key, "ticket_id")
    found = await db.execute(select(Ticket).where(_stands_for(origin), named, migration.not_withdrawn()))
    ticket = found.scalars().first()
    if ticket is None:
        return
    left = {"state": ticket.state, "block_kind": ticket.block_kind}
    ticket.details = {**(ticket.details or {}), known["mark"]: {"at": now.isoformat(), **left}}
    ticket.state, ticket.block_kind, ticket.updated_at = known["state"], None, now
    db.add(_event(ticket.id, origin, "transition", [known["mark"]], from_state=left["state"], to_state=known["state"]))
    await count_steps(db, ticket.parent_id)


async def _safely(db, origin: str, write, *arguments) -> None:
    """Run a ticket write in a savepoint of the route's transaction; a failure is undone, logged and counted."""
    flushed = False
    try:
        await db.flush()  # the route's own row first
        flushed = True
        async with db.begin_nested():
            await write(db, origin, *arguments)
    except Exception as exc:
        if not flushed and isinstance(exc, SQLAlchemyError):
            raise  # the route's own row was refused, as it would be at its commit
        failures[origin] += 1
        # The class of the error only: the text of a database error can quote a stored value.
        logger.warning(
            "The ticket of a row of %s was not brought up to date (%s); %d since the start. The row itself "
            "is written. `python tickets_migrate.py --compare` names it.",
            _copied_from(origin), type(exc).__name__, failures[origin],
        )


async def follow(db, origin: str, key, fields=None) -> None:
    """After a route created or changed old rows, before its commit: bring their tickets up to date.

    ``key``: the id or goal_id of one row, or the row itself; None for the rows whose ticket is
    behind in ``fields``. ``fields``: the columns the write changed; None for every column.
    """
    await _safely(db, origin, _follow, key, fields)


async def withdraw(db, origin: str, key) -> None:
    """After a route deleted an old row, before its commit: its ticket is kept and moves to the withdrawn state."""
    await _safely(db, origin, _withdraw, key)


async def _deliverable(db, origin: str, key, path: str, agent: str | None) -> None:
    ticket = (await db.execute(select(Ticket.id).where(_named(Ticket.__table__.c, key, "ticket_id")))).first()
    if ticket is not None:
        event = _event(ticket[0], origin, "deliverable")
        event.details = {**event.details, "path": path, "agent": agent}
        db.add(event)


async def deliverable(db, key, path: str, agent: str | None) -> None:
    """The file a goal update named and the gate found, kept as an event of its ticket: the page of results reads it."""
    try:
        key = uuid.UUID(str(key).removeprefix("goal-"))  # an agent joins the long id to goal-
    except ValueError:
        pass
    await _safely(db, LEGACY_GOAL, _deliverable, key, path, agent)


# ── From the ticket to its row ───────────────────────────────────────────────

def _origin_of(ticket: Ticket) -> str | None:
    """The old table a ticket has its row in, by its kind; None for a kind that never had a table."""
    return next((origin for origin in migration.SOURCES
                 if ticket.kind == catalog.load_catalog()["origins"][origin]["kind"] or ticket.kind in _worded_as(origin)), None)


def _columns_of(origin: str) -> dict:
    """What a ticket holds for each column of its old table, under that column's name and type."""
    tickets = Ticket.__table__.c
    return {name: tickets[key] if own else cast(tickets.details[key].astext, migration.SOURCES[origin].__table__.c[name].type)
            for name, (key, own) in migration.held(origin).items()}


async def hold(db, ticket: Ticket) -> None:
    """Before a ticket is changed: take the lock of its old row, then read the ticket as it is now.

    A goal route locks its goal first and its ticket after; a ticket route does the same, so two writes of one
    piece of work wait for each other and neither writes over what it has not read.
    """
    origin = _origin_of(ticket)
    if origin:
        old = migration.SOURCES[origin].__table__
        await db.execute(select(old.c.status).where(old.c.id == ticket.id).with_for_update())
        await db.refresh(ticket)


def _reworded(ticket: Ticket, old) -> None:
    """Give the ticket the status word of its state and the board column that fits it. A word that is right is kept as written."""
    kind = ticket.kind
    word = catalog.status_of_state(kind, ticket.state) or ticket.status
    if old is not None and catalog.word_read(kind, old.status, old.board_column) == word:
        ticket.status = old.status
        if catalog.word_read(kind, ticket.status, ticket.board_column) == word:
            return
    else:
        ticket.status = word
    ticket.board_column = catalog.column_for(kind, word, ticket.board_column)


def _fits(origin: str, ticket: Ticket) -> None:
    """422 for a text the old table has no room for: a proposal's title is shorter than a ticket's, and it needs a description."""
    for name in ("title", "description"):
        column, value = migration.SOURCES[origin].__table__.c[name], getattr(ticket, name)
        most = getattr(column.type, "length", None)
        if (value is None and not column.nullable) or (most and len(value or "") > most):
            raise HTTPException(422, (
                f"The {name} of a {catalog.load_catalog()['origins'][origin]['kind']} "
                f"{f'holds at most {most} characters' if value else 'cannot be empty'}. Nothing was stored."))


async def _progress_from_steps(db, ticket: Ticket) -> bool:
    """The progress of a ticket with steps is counted from them, whatever a write named. Returns whether it changed."""
    steps = await ticket_steps.of(db, ticket)
    if not steps or float(ticket.progress or 0) == ticket_steps.progress(steps):
        return False
    ticket.progress = ticket_steps.progress(steps)
    return True


async def count_steps(db, parent_id) -> None:
    """After a step changed: the progress of its ticket and, when every step is done, its move to review.

    Review is where handed-in work waits for its holder: she checks it and closes it, or goes on. A ticket that is
    held, being worked on or closed stays where it is.
    """
    if parent_id is None:
        return
    await db.flush()  # the step first: it is counted as it is now
    parent = (await db.execute(select(Ticket).where(Ticket.id == parent_id))).scalar_one_or_none()
    if parent is None or parent.id != parent_id or not ticket_steps.is_open(parent):
        return
    await hold(db, parent)
    steps = await ticket_steps.of(db, parent)
    changed, now = await _progress_from_steps(db, parent), datetime.now(timezone.utc)
    known, was = catalog.load_catalog(), parent.state
    review = known["run_outcomes"][known["executor"]["outcome_of_turn"]["done"]]["state"]
    if steps and all(map(ticket_steps.is_done, steps)) and was != review and catalog.may_claim(parent.kind, was, catalog.OPERATOR_ROLE):
        parent.state, parent.block_kind, changed = review, None, True
        db.add(TicketEvent(ticket_id=parent.id, event="transition", from_state=was, to_state=review,
                           details={"by": "steps", "done": len(steps), "total": len(steps)}))
    if changed:
        parent.updated_at = now
        await carry(db, parent)


async def _carry_goal(db, ticket: Ticket) -> None:
    goals = migration.SOURCES[LEGACY_GOAL].__table__
    if ticket.private:
        await db.execute(delete(goals).where(goals.c.id == ticket.id))
        return
    mark, details = catalog.withdrawn(), ticket.details or {}
    if mark["mark"] in details:
        if ticket.state == mark["state"]:
            return
        ticket.details = {name: value for name, value in details.items() if name != mark["mark"]}  # taken up again
    old = (await db.execute(select(goals.c.status, goals.c.board_column).where(goals.c.id == ticket.id))).first()
    _reworded(ticket, old)
    ticket.description = checklist.with_criteria(
        ticket.description, [(row.criterion, bool(row.met_by_agent)) for row in await criteria_of(db, ticket)])
    _fits(LEGACY_GOAL, ticket)
    await db.flush()
    columns = _columns_of(LEGACY_GOAL)
    row = insert(goals).from_select(list(columns), select(*columns.values()).where(Ticket.id == ticket.id))
    await db.execute(row.on_conflict_do_update(
        index_elements=[goals.c.id], set_={name: row.excluded[name] for name in columns if name != "id"}))


async def _carry_proposal(db, ticket: Ticket) -> None:
    """The proposal keeps its rules: the ticket routes let only the operator decide, and only an approved one is carried out."""
    proposals = migration.SOURCES[LEGACY_PROPOSAL].__table__
    old = (await db.execute(select(proposals.c.status).where(proposals.c.id == ticket.id))).first()
    if old is None or ticket.private:
        return
    if ticket.status != old.status and catalog.state(catalog.state_of_status(ticket.kind, ticket.status)[0]).get("met"):
        from routers.proposals import only_an_approved_one

        only_an_approved_one(old.status)
    _fits(LEGACY_PROPOSAL, ticket)
    await db.flush()
    held = migration.held(LEGACY_PROPOSAL)
    await db.execute(update(proposals).where(proposals.c.id == Ticket.id, Ticket.id == ticket.id).values({
        name: value if held[name][1] else case((Ticket.details.has_key(name), value), else_=proposals.c[name])
        for name, value in _columns_of(LEGACY_PROPOSAL).items() if name != "id"}))


async def carry(db, ticket: Ticket, count: bool = True) -> None:
    """After a ticket route created or changed a ticket, before its commit: write the same into its goal or proposal row,

    and count the steps it has and, unless ``count`` is false, those it is one of.
    """
    origin = _origin_of(ticket)
    await _progress_from_steps(db, ticket)
    if origin == LEGACY_GOAL:
        await _carry_goal(db, ticket)
    elif origin == LEGACY_PROPOSAL:
        await _carry_proposal(db, ticket)
    if count:
        await count_steps(db, ticket.parent_id)


# ── The reads from tickets, behind a setting that is off ─────────────────────

def reads_from_tickets() -> bool:
    """Whether the goal and proposal reads answer from ticket rows: only when the setting says so."""
    return (env(READS_SETTING) or "").strip().lower() in _ON


def seen_as(origin: str):
    """A class that reads the tickets of an origin as rows of its old table: its names, its types, its column order.

    ``tickets_migrate.held`` says where a ticket holds each column; a withdrawn ticket is left out.
    A private ticket is left out too, as it has no row in the old table. Made at its first use, so nothing of it is there while the setting is off. No route writes through it.
    """
    if origin not in _seen:
        model = migration.SOURCES[origin]
        columns = [value.label(name) for name, value in _columns_of(origin).items()]
        rows = select(*columns).where(_stands_for(origin), Ticket.private.is_(False), migration.not_withdrawn())
        rows = rows.subquery(f"{model.__tablename__}_of_tickets")
        seen = type(f"{model.__name__}OfTickets", (), {"to_dict": Base.to_dict})
        registry().map_imperatively(seen, rows, primary_key=[rows.c.id])
        _seen[origin] = seen
    return _seen[origin]


def source(origin: str, model):
    """What a read route selects from: the class of its own table, or its tickets seen as that table when the setting is on."""
    return seen_as(origin) if reads_from_tickets() else model
