"""Write-through (S-13S): a goal or proposal route writes the ticket of its row in its own transaction.

``follow`` after a create or a change, ``withdraw`` after a delete, both before the route's commit.
The mapping is the copy's (tickets_migrate.ticket_of), not a second set of rules: a row without a
ticket gets its whole ticket, and so does a ticket that only the copy wrote. A ticket that a ticket
route wrote since takes the columns this write changed, and moves only when the write changed the
state that the catalog reads from the status and the board column.

Her work is never refused here: a ticket write that fails is undone to its savepoint, logged and
counted, and the route's own write goes on. ``python tickets_migrate.py --compare`` names the row.
No row is removed: the ticket of a deleted row moves to the catalog's withdrawn state.

The reads, behind the setting GOALS_READ_FROM_TICKETS (off): ``source`` gives a read route its own
table's class, or ``seen_as``: the tickets of that origin under the names of the old table.
"""
import logging
import uuid
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import cast, exists, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import registry

import tickets_migrate as migration
from aria_engine.env import env
from aria_engine.tickets import catalog
from db.models import Base, Ticket, TicketEvent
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
        return exists().where(Ticket.id == old.id, Ticket.origin == origin, differs)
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


async def _follow(db, origin: str, key, fields) -> None:
    now = datetime.now(timezone.utc)
    old = await db.execute(select(migration.SOURCES[origin].__table__).where(_old_rows(origin, key, fields)))
    for found in old.mappings().all():
        values = migration.ticket_of(origin, dict(found), now)
        ticket = await db.get(Ticket, values["id"])
        if ticket is not None:
            _bring(db, ticket, origin, _taken(ticket, origin, values, fields))
            continue
        db.add(Ticket(**values))
        await db.flush()  # the ticket before its event
        db.add(_event(values["id"], origin, "created", to_state=values["state"]))


async def _withdraw(db, origin: str, key) -> None:
    known, now = catalog.withdrawn(), datetime.now(timezone.utc)
    named = _named(Ticket.__table__.c, key, "ticket_id")
    found = await db.execute(select(Ticket).where(Ticket.origin == origin, named, migration.not_withdrawn()))
    ticket = found.scalars().first()
    if ticket is None:
        return
    left = {"state": ticket.state, "block_kind": ticket.block_kind}
    ticket.details = {**(ticket.details or {}), known["mark"]: {"at": now.isoformat(), **left}}
    ticket.state, ticket.block_kind, ticket.updated_at = known["state"], None, now
    db.add(_event(ticket.id, origin, "transition", [known["mark"]], from_state=left["state"], to_state=known["state"]))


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


# ── The reads from tickets, behind a setting that is off ─────────────────────

def reads_from_tickets() -> bool:
    """Whether the goal and proposal reads answer from ticket rows: only when the setting says so."""
    return (env(READS_SETTING) or "").strip().lower() in _ON


def seen_as(origin: str):
    """A class that reads the tickets of an origin as rows of its old table: its names, its types, its column order.

    ``tickets_migrate.held`` says where a ticket holds each column; a withdrawn ticket is left out.
    Made at its first use, so nothing of it is there while the setting is off. No route writes through it.
    """
    if origin not in _seen:
        model, tickets = migration.SOURCES[origin], Ticket.__table__.c
        columns = [(tickets[key] if own else cast(tickets.details[key].astext, column.type)).label(column.name)
                   for column, (key, own) in zip(model.__table__.c, migration.held(origin).values())]
        rows = select(*columns).where(Ticket.origin == origin, migration.not_withdrawn())
        rows = rows.subquery(f"{model.__tablename__}_of_tickets")
        seen = type(f"{model.__name__}OfTickets", (), {"to_dict": Base.to_dict})
        registry().map_imperatively(seen, rows, primary_key=[rows.c.id])
        _seen[origin] = seen
    return _seen[origin]


def source(origin: str, model):
    """What a read route selects from: the class of its own table, or its tickets seen as that table when the setting is on."""
    return seen_as(origin) if reads_from_tickets() else model
