"""Creative work items are tickets (S-15C): an experiment and a fact-check claim, written from their activity rows.

Neither has a table. The skill keeps its items in its own memory (an experiment also in
aria_memories/experiments/experiments.jsonl, which the skill alone reads) and reports each change
with POST /activities; ``details`` then carries the whole item under one key, with its id and its
status word. Those activity rows are the only store the API holds: they stay the source and are
never changed here.

``follow`` runs in the route's own transaction, as ticket_mirror does for a goal: the ticket of the
item is made or brought up to date; a failure is undone to its savepoint, logged and counted, and
the activity is written. The mapping is the copy's (tickets_migrate.ticket_of_item), which
``python tickets_migrate.py [--dry-run|--compare]`` runs. Which rows, which key and which words:
the catalog (origins.<name>.read, status_words). No ticket is removed: the ticket of an item whose
rows the clean-up command removed moves to the catalog's withdrawn state.
"""
from datetime import datetime, timezone

import ticket_mirror as mirror
import tickets_migrate as migration
from aria_engine.tickets import catalog
from db.models import Ticket

_KEPT = ("id", "ticket_id", "kind", "origin", "created_at")
origins, item_of, ticket_key, ticket_of = migration.read_origins, migration.item_of, migration.item_ticket_key, migration.ticket_of_item


def _taken(ticket: Ticket, values: dict) -> dict:
    """What a ticket that is there takes from the item, as its newest activity row gives it."""
    details = {**(ticket.details or {}), **values["details"]}
    if ticket.migrated_at is not None and ticket.updated_at <= ticket.migrated_at:
        # Only this module wrote it: the item is read again whole.
        return {**{name: value for name, value in values.items() if name not in _KEPT}, "details": details}
    # A ticket route wrote it since: it keeps what was written there, and moves only when the item's word changed.
    taken = {"details": details, "status": values["status"], "updated_at": values["migrated_at"]}
    if catalog.state_of_status(ticket.kind, ticket.status) != (values["state"], values["block_kind"]):
        taken.update({name: values[name] for name in mirror._MOVED_WITH_THE_STATE})
    return taken


async def _follow(db, origin: str, activity) -> None:
    now = datetime.now(timezone.utc)
    row = {"id": activity.id, "action": activity.action, "details": activity.details, "created_at": now}
    values = ticket_of(origin, [row], now)
    ticket = await db.get(Ticket, values["id"])
    if ticket is None:
        db.add(Ticket(**values))
        await db.flush()  # the ticket before its event
        db.add(mirror._event(values["id"], origin, "created", to_state=values["state"]))
    elif catalog.withdrawn()["mark"] not in (ticket.details or {}):  # a withdrawn ticket stays withdrawn
        mirror._bring(db, ticket, origin, _taken(ticket, values))


async def follow(db, activity) -> None:
    """After POST /activities added its row, before its commit: the ticket of the item that row carries, if it carries one."""
    for origin in origins():
        if item_of(origin, activity.action, activity.details):
            await mirror._safely(db, origin, _follow, activity)


def named_ticket(action: str | None, details) -> str | None:
    """The ticket an activity row speaks of: that of the item it carries, else the ticket or goal its details name."""
    for origin in origins():
        item = item_of(origin, action, details)
        if item:
            return migration.item_ticket_id(origin, item["id"])
    named = (details.get("ticket_id") or details.get("goal_id")) if isinstance(details, dict) else None
    return named if isinstance(named, str) and named else None


async def withdraw(db, origin: str, key) -> None:
    """After the clean-up removed the activity rows of an item, before its commit: its ticket is kept and withdrawn."""
    await mirror.withdraw(db, origin, ticket_key(origin, key))
