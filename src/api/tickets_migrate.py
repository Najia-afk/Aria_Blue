"""Copy the goals and the proposals into ticket rows (S-221). An operator command, never a start-up step.

    python tickets_migrate.py --dry-run    the whole copy in one transaction, then rolled back: no row is written
    python tickets_migrate.py              the same copy, committed when the counts are equal
    python tickets_migrate.py --compare    the goals and proposals whose ticket is missing or differs, by field;
                                           it writes nothing and exits 0 when every ticket answers as its old row

Run it in the API container, from the directory of main.py, after a start has made the ticket
tables. It only reads aria_data.goals and aria_data.improvement_proposals; it writes
aria_data.tickets and aria_data.ticket_events. It prints the goals by status and the proposals
by status, before (the old table) and after (the tickets copied from it).

S-15C: the same three commands cover the experiments and the fact-check claims, which have no
table: their tickets are read from aria_data.activity_log (ticket_of_item, below), which is only read.

A copied row keeps its id; a goal keeps its goal_id as ticket_id and every column of a goal as
it is. ``status`` is not rewritten (B-35): the state is read from it by the catalog. Each row
keeps the mark of who called it done and gains the server's mark "check not run, before the
module". Safe to run twice: a ticket that is there is read again from its old row, unless a
ticket route wrote it since the copy; such a row is left as it is and counted.
"""
import argparse
import asyncio
import uuid
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from aria_engine.tickets import catalog
from db.models import ActivityLog, Goal, ImprovementProposal, Ticket, TicketEvent

# The origins of a copied row (keys of the catalog's origins) and the table each is copied from.
LEGACY_GOAL, LEGACY_PROPOSAL = "legacy_goal", "legacy_proposal"
SOURCES = {LEGACY_GOAL: Goal, LEGACY_PROPOSAL: ImprovementProposal}
_KEPT_ON_REFRESH = ("id", "ticket_id", "origin")


def _shared(model) -> list[str]:
    """The columns an old table and the ticket table both have, the id apart: copied as they are."""
    return [column.name for column in model.__table__.c if column.name in Ticket.__table__.c and column.name != "id"]


def _plain(value):
    """A column value as JSON holds it."""
    if isinstance(value, datetime):
        return (value.astimezone(timezone.utc) if value.tzinfo else value).isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    return float(value) if isinstance(value, Decimal) else value


def not_withdrawn():
    """The tickets whose old row is there: one whose row was deleted through its route carries the catalog's mark."""
    return ~Ticket.details.has_key(catalog.withdrawn()["mark"])


def tickets_of(origin: str):
    """The tickets that stand for the rows of an old table: copied from it, or written there from a ticket (their ids are equal).

    A private ticket has no row there (ticket_mirror.carry): it counts only while an older row is still there.
    """
    if origin not in SOURCES:
        return Ticket.origin == origin
    return or_(and_(Ticket.origin == origin, Ticket.private.is_(False)), Ticket.id.in_(select(SOURCES[origin].id)))


def ticket_of(origin: str, row: dict, now: datetime) -> dict:
    """The ticket row of one old row.

    Shared columns as they are; the columns a ticket lacks go to ``details``; the state and its
    block kind are what the catalog reads from the status word and the board column.
    """
    known, shared = catalog.load_catalog(), _shared(SOURCES[origin])
    kind = known["origins"][origin]["kind"]
    state, block_kind = catalog.state_of_status(kind, row.get("status"), row.get("board_column"))
    entry = catalog.state(state)
    ended = row.get("completed_at") or row.get("outcome_at") or row.get("reviewed_at")
    met = bool(entry.get("met"))
    values = {name: row.get(name) for name in shared}
    values.update(
        id=row["id"], ticket_id=row.get("goal_id") or str(row["id"]), kind=kind, origin=origin,
        state=state, block_kind=block_kind,
        created_at=row.get("created_at") or now,
        updated_at=row.get("updated_at") or ended or row.get("created_at") or now,
        completed_at=row.get("completed_at") if "completed_at" in shared else (ended if entry.get("finished") else None),
        met_by_agent=met, met_by=row.get("outcome_by") if met else None, met_at=ended if met else None,
        verified=known["marks"]["legacy_verified"], migrated_at=now,
        details={name: _plain(value) for name, value in row.items() if name not in shared and name not in ("id", "goal_id")},
    )
    return values


def held(origin: str) -> dict[str, tuple[str, bool]]:
    """Where a ticket holds each column of an old row: (its name there, in a column of the ticket); else in ``details``.

    ``ticket_of`` read backwards: what the comparison and the reads from tickets (S-13S) answer from.
    """
    renamed = {"goal_id": "ticket_id"}
    own = {"id", *renamed, *_shared(SOURCES[origin])}
    return {column.name: (renamed.get(column.name, column.name), column.name in own) for column in SOURCES[origin].__table__.c}


def old_row_of(origin: str, ticket: dict) -> dict:
    """The old row that a ticket row stands for."""
    details = ticket.get("details") or {}
    return {name: ticket.get(key) if own else details.get(key) for name, (key, own) in held(origin).items()}


def differences(origin: str, row: dict, ticket: dict | None) -> dict:
    """The fields in which a ticket would answer a read of its old row differently: name -> (the row's value, the ticket's)."""
    if ticket is None:
        return {"ticket": ("expected", "missing")}
    stands_for = old_row_of(origin, ticket)
    found = {name: (_plain(value), _plain(stands_for[name])) for name, value in row.items()
             if _plain(value) != _plain(stands_for[name])}
    if row.get("updated_at") and ticket.get("updated_at") and ticket["updated_at"] >= row["updated_at"]:
        found.pop("updated_at", None)  # a ticket written after its row is not behind it
    if catalog.withdrawn()["mark"] in (ticket.get("details") or {}):
        found["ticket"] = ("expected", "withdrawn, and its old row is there")
    return found


def upsert(rows: list[dict]):
    """Insert the rows. A row that is there is read again from its old row, unless a ticket route wrote it since."""
    statement = insert(Ticket).values(rows)
    copied = {name: statement.excluded[name] for name in rows[0] if name not in _KEPT_ON_REFRESH}
    return statement.on_conflict_do_update(
        index_elements=[Ticket.id], set_=copied,
        where=and_(Ticket.origin == statement.excluded.origin, Ticket.updated_at <= Ticket.migrated_at),
    )


def copy_events(ticket_ids: list, origin: str):
    """One event per ticket at its first copy; its id follows from the ticket's, so a second run adds none."""
    copied_from = catalog.load_catalog()["origins"][origin]["copied_from"]
    rows = [{"id": uuid.uuid5(ticket_id, "migrated"), "ticket_id": ticket_id, "event": "migrated",
             "actor": "migration", "details": {"origin": origin, "copied_from": copied_from}}
            for ticket_id in ticket_ids]
    return insert(TicketEvent).values(rows).on_conflict_do_nothing(index_elements=[TicketEvent.id])


async def by_status(db, column, *where) -> dict:
    rows = await db.execute(select(column, func.count()).where(*where).group_by(column))
    return {row[0]: row[1] for row in rows.all()}


async def _copied_before(db, origin: str) -> dict:
    """The tickets of an origin that are there: id, and whether a ticket route wrote the row since its copy."""
    written = or_(Ticket.migrated_at.is_(None), Ticket.updated_at > Ticket.migrated_at)
    rows = await db.execute(select(Ticket.id, written).where(tickets_of(origin)))
    return {row[0]: bool(row[1]) for row in rows.all()}


async def copy(db, origin: str, now: datetime) -> dict:
    """Copy one old table. Returns how many rows are new, read again, and left as a ticket route wrote them."""
    old = (await db.execute(select(SOURCES[origin].__table__))).mappings().all()
    return await write(db, origin, [ticket_of(origin, dict(row), now) for row in old])


async def write(db, origin: str, rows: list[dict]) -> dict:
    """Write the ticket rows of one origin, in batches. Returns how many are new, read again, and left."""
    before, size = await _copied_before(db, origin), catalog.limit("migration_batch")
    for start in range(0, len(rows), size):
        batch = rows[start:start + size]
        await db.execute(upsert(batch))
        new = [row["id"] for row in batch if row["id"] not in before]
        if new:
            await db.execute(copy_events(new, origin))
    return {"new": sum(row["id"] not in before for row in rows),
            "read again": sum(before.get(row["id"]) is False for row in rows),
            "left as written by a ticket route": sum(before.get(row["id"]) is True for row in rows)}


# ── S-15C: the tickets read from activity rows (an experiment, a fact-check claim) ──
# Neither has a table: its skill reports each change with POST /activities, and `details` carries the
# whole item under one key. The catalog says which rows, which key and which words (origins.<name>.read).

_COMPARED = ("status", "state", "title", "description")


def read_origins() -> dict:
    """The origins whose tickets are read from activity rows, each with how it is read."""
    return {name: entry["read"] for name, entry in catalog.load_catalog()["origins"].items() if entry.get("read")}


def item_of(origin: str, action: str | None, details) -> dict | None:
    """The item an activity row carries for an origin; None when it is not one of its rows or names no id."""
    read = read_origins()[origin]
    item = details.get(read["item"]) if action in read["actions"] and isinstance(details, dict) else None
    return item if isinstance(item, dict) and item.get("id") else None


def item_ticket_key(origin: str, key) -> uuid.UUID:
    """The id of the ticket of an item: it follows from the origin and the item's id, so a second write finds it."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f"aria:{origin}:{key}")


def item_ticket_id(origin: str, key) -> str:
    """The ticket_id of the ticket of an item: its kind and the item's id."""
    return _text(f"{catalog.load_catalog()['origins'][origin]['kind']}-{key}", "ticket_id")


def _text(value, column: str) -> str | None:
    length = getattr(Ticket.__table__.c[column].type, "length", None)
    return None if value in (None, "") else str(value)[:length]


def ticket_of_item(origin: str, rows: list[dict], now: datetime) -> dict:
    """The ticket row of one item, from its activity rows, oldest first: the newest row says what the item is.

    The whole item stays in ``details`` (its status word apart), so a title cut to the column loses nothing.
    """
    entry, item = catalog.load_catalog()["origins"][origin], {}
    read, kind = entry["read"], entry["kind"]
    for row in rows:
        item.update(item_of(origin, row["action"], row["details"]))
    key = str(item["id"])
    state, block_kind = catalog.state_of_status(kind, item.get("status"))
    reached = catalog.state(state)
    ended = (rows[-1]["created_at"] or now) if reached.get("finished") else None
    return dict(
        id=item_ticket_key(origin, key), ticket_id=item_ticket_id(origin, key), kind=kind, origin=origin,
        state=state, block_kind=block_kind,
        title=_text(item.get(read["title"]), "title") or key, description=_text(item.get(read["description"]), "description"),
        status=_text(item.get("status"), "status"),
        created_at=rows[0]["created_at"] or now, updated_at=rows[-1]["created_at"] or now, completed_at=ended,
        met_by_agent=bool(reached.get("met")), met_by=None, met_at=ended if reached.get("met") else None,
        migrated_at=now,
        details={**{name: _plain(value) for name, value in item.items() if name != "status"},
                 "skill": read["skill"], "activity_id": str(rows[-1]["id"])},
    )


async def stored_items(db, origin: str) -> dict[str, list[dict]]:
    """The activity rows of an origin, by the id of the item each carries, oldest first."""
    log = ActivityLog.__table__.c
    rows = await db.execute(select(log.id, log.action, log.details, log.created_at)
                            .where(log.action.in_(read_origins()[origin]["actions"])).order_by(log.created_at, log.id))
    found: dict[str, list[dict]] = {}
    for row in rows.mappings().all():
        item = item_of(origin, row["action"], row["details"])
        if item:
            found.setdefault(str(item["id"]), []).append(dict(row))
    return found


async def copy_items(db, origin: str, now: datetime) -> tuple[dict, dict]:
    """Write the ticket of every stored item. Returns (the items by status word, what ``write`` counts)."""
    rows = [ticket_of_item(origin, of_item, now) for of_item in (await stored_items(db, origin)).values()]
    return dict(Counter(row["status"] for row in rows)), await write(db, origin, rows)


async def compared_items(db, origin: str) -> tuple[int, list[str]]:
    """(the items stored, one line per item whose ticket is missing or differs and per ticket whose rows are gone)."""
    items, now, mark = await stored_items(db, origin), datetime.now(timezone.utc), catalog.withdrawn()["mark"]
    found = await db.execute(select(Ticket.__table__).where(Ticket.origin == origin))
    tickets, lines = {ticket["id"]: dict(ticket) for ticket in found.mappings().all()}, []
    for of_item in items.values():
        expected = ticket_of_item(origin, of_item, now)
        ticket = tickets.pop(expected["id"], None)
        if ticket is None:
            lines.append(f"  {expected['ticket_id']}: ticket 'expected' | ticket 'missing'")
            continue
        differ = [f"{name} {_short(expected[name])} | ticket {_short(ticket[name])}"
                  for name in _COMPARED if expected[name] != ticket[name]]
        if mark in (ticket.get("details") or {}):
            differ.append("ticket 'expected' | ticket 'withdrawn, and its activity rows are there'")
        if differ:
            lines.append(f"  {expected['ticket_id']}: " + "; ".join(differ))
    lines += [f"  {ticket['ticket_id']}: its activity rows are gone and the ticket is not withdrawn"
              for ticket in tickets.values() if mark not in (ticket.get("details") or {})]
    return len(items), lines


def _report(origin: str, before: dict, after: dict, copied: dict) -> list[str]:
    known = catalog.load_catalog()
    source, kind = known["origins"][origin]["copied_from"], known["origins"][origin]["kind"]
    met_word = next(catalog.status_of_state(kind, name) for name, entry in known["states"].items() if entry.get("met"))
    lines = [f"{source} by status, and the tickets of origin {origin}", f"  {'status':<24}{'before':>8}{'after':>8}"]
    for status in sorted({*before, *after}, key=str):
        lines.append(f"  {str(status):<24}{before.get(status, 0):>8}{after.get(status, 0):>8}")
    lines.append(f"  {'total':<24}{sum(before.values()):>8}{sum(after.values()):>8}")
    same = "equal" if before.get(met_word, 0) == after.get(met_word, 0) else "NOT EQUAL"
    lines.append(f"  {met_word}: {before.get(met_word, 0)} before, {after.get(met_word, 0)} after: {same}")
    lines.append("  " + ", ".join(f"{count} {what}" for what, count in copied.items()))
    return lines


async def migrate(dry_run: bool, session_factory=None) -> tuple[bool, list[str]]:
    """Copy both old tables in one transaction. Returns (the counts are equal, the report).

    The transaction is committed only when it is not a dry run and every count is equal.
    """
    if session_factory is None:
        from db.session import AsyncSessionLocal as session_factory
    now, lines, equal = datetime.now(timezone.utc), [], True
    async with session_factory() as db:
        for origin, model in SOURCES.items():
            before = await by_status(db, model.status)
            copied = await copy(db, origin, now)
            after = await by_status(db, Ticket.status, tickets_of(origin), not_withdrawn())
            equal = equal and before == after
            lines += _report(origin, before, after, copied)
        for origin in read_origins():
            before, copied = await copy_items(db, origin, now)
            after = await by_status(db, Ticket.status, Ticket.origin == origin, not_withdrawn())
            equal = equal and before == after
            lines += _report(origin, before, after, copied)
        if dry_run or not equal:
            await db.rollback()
        else:
            await db.commit()
    if dry_run:
        lines.append("Dry run: rolled back. No row was written." + ("" if equal else " The counts are NOT equal."))
    elif equal:
        lines.append("Committed. The old tables were only read.")
    else:
        lines.append("The counts are NOT equal: rolled back, no row was written. A ticket that a ticket route "
                     "wrote since its copy is left as it is, so its status can differ from its old row.")
    return equal, lines


def _short(value) -> str:
    shown = repr(value)
    return shown if len(shown) <= 40 else shown[:40] + "..."


def _compared(origin: str, old: list[dict], tickets: dict) -> list[str]:
    """One line per old row whose ticket is missing or differs, and per ticket that is not withdrawn while its old row is gone."""
    lines = []
    for row in old:
        found = differences(origin, row, tickets.pop(row["id"], None))
        if found:
            fields = "; ".join(f"{name} {_short(ours)} | ticket {_short(theirs)}" for name, (ours, theirs) in found.items())
            lines.append(f"  {row.get('goal_id') or row['id']}: {fields}")
    mark = catalog.withdrawn()["mark"]
    lines += [f"  {ticket['ticket_id']}: its old row is gone and the ticket is not withdrawn"
              for ticket in tickets.values() if mark not in (ticket.get("details") or {})]
    return lines


async def compare(session_factory=None) -> tuple[bool, list[str]]:
    """Read both old tables and their tickets; write nothing. Returns (every ticket answers as its old row, the report)."""
    if session_factory is None:
        from db.session import AsyncSessionLocal as session_factory
    lines, differ = [], 0
    async with session_factory() as db:
        for origin, model in SOURCES.items():
            old = [dict(row) for row in (await db.execute(select(model.__table__))).mappings().all()]
            tickets = (await db.execute(select(Ticket.__table__).where(tickets_of(origin)))).mappings().all()
            found = _compared(origin, old, {ticket["id"]: dict(ticket) for ticket in tickets})
            copied_from = catalog.load_catalog()["origins"][origin]["copied_from"]
            lines += [f"{copied_from} and the tickets of origin {origin}: {len(old)} rows, {len(found)} differ", *found]
            differ += len(found)
        for origin in read_origins():
            stored, found = await compared_items(db, origin)
            copied_from = catalog.load_catalog()["origins"][origin]["copied_from"]
            lines += [f"{copied_from} and the tickets of origin {origin}: {stored} items, {len(found)} differ", *found]
            differ += len(found)
        await db.rollback()
    lines.append("Equal. Nothing was written." if not differ else
                 f"NOT equal: {differ} rows. Nothing was written. A second run of the copy reads again the tickets that "
                 "only the copy wrote; a ticket that a ticket route wrote since is decided by hand.")
    return not differ, lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copy the goals and the proposals into ticket rows.")
    parser.add_argument("--dry-run", action="store_true", help="do the whole copy, print the counts, write nothing")
    parser.add_argument("--compare", action="store_true",
                        help="print the goals and proposals whose ticket is missing or differs; write nothing")
    arguments = parser.parse_args(argv)
    try:
        equal, lines = asyncio.run(compare() if arguments.compare else migrate(arguments.dry_run))
    except Exception as exc:
        # The class of the error only: the text of a database error can quote a stored value.
        print(f"Stopped, no row was written: {type(exc).__name__}. "
              "If the ticket tables are missing, restart the API first: its start makes them.")
        return 2
    print("\n".join(lines))
    return 0 if equal else 1


if __name__ == "__main__":
    raise SystemExit(main())
