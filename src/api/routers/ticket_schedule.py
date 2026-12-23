"""
The agent's own schedule (S-272): a recurrence, or one time, on a ticket of hers.

    POST /api/tickets/{ticket_id}/schedule         — wake this ticket every day or week at a time, or once
    GET  /api/tickets/schedules                    — her schedules; state=ended is the archive
    POST /api/tickets/schedules/{schedule_id}/end  — end one

No second scheduler: the executor's tick (POST /tickets/queue/claim) calls wake_due() first. A
schedule that is due becomes an entry of the executor's queue, made as she makes one with
POST /tickets/<id>/queue, and the executor starts it as it starts any entry. So a wake-up starts
a session of the agent that made the schedule or of one it can delegate to, with the ticket
packet: never a skill payload, an isolated agent or a job of aria_mind/cron_jobs.yaml, which this
module does not read. Every wake-up is charged to the agent's own class of the allowance. One
that is not started is an entry in the state `skipped`, with its reason, and the schedule goes on.
Only an agent writes here, on a signed turn of its own; the operator's switch is the catalog's
schedule.enabled. Cadences, bounds and states are the catalog's (``schedule`` of
aria_engine/tickets/tickets.yaml). Nothing here removes a row.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine import orchestration
from aria_engine.allowance import AGENT
from aria_engine.tickets import catalog, recurrence
from db.models import Ticket, TicketQueueEntry, TicketSchedule
from deps import get_db, refuse_test_write
from routers import ticket_queue as queue
from routers.tickets import _Actor, _actor, _event, _now, _private_kept_from, _saved, _ticket, _uuid, _within
from schemas.requests import ScheduleTicket
from ticket_evidence import NOTHING_STORED

router = APIRouter(tags=["Tickets"])
logger = logging.getLogger("aria.api.ticket_schedule")

ACTIVE, ENDED = "active", "ended"  # keys of the catalog's schedule.states
SKIPPED = "skipped"                # key of the catalog's schedule.entry_states
SCHEDULE = "schedule"              # `by` of what a wake-up writes
SCHEDULE_NOTE = (
    "At next_due_at the executor queues the ticket for the agent, charged to your own share of the allowance, and "
    "records the result as an event of the ticket (executor_result). A wake-up that is not started is an entry of "
    f"the queue in the state '{SKIPPED}', with its reason (GET /tickets/queue?state={SKIPPED}); the schedule goes "
    "on to its next time. A schedule ends when you end it, after its one time, or when its ticket is closed."
)
SKIP_ADVICE = "Nothing failed. You can queue the ticket yourself (POST /tickets/<id>/queue)."
ONE_TIME_OVER = "Its one time has passed."


def _settings() -> dict:
    return catalog.load_catalog()["schedule"]


def _shown(row: TicketSchedule, ticket: Ticket) -> dict:
    return {**row.to_dict(), "ticket": ticket.ticket_id, "title": ticket.title, "ticket_state": ticket.state}


# ── When ─────────────────────────────────────────────────────────────────────

def _when(body: ScheduleTicket, now: datetime) -> tuple[str | None, str | None, str | None, datetime]:
    """(every, at, weekday, first wake-up) of a body: a cadence of the catalog with its time, or one time (``on``)."""
    known = _settings()
    cadences, days = known["cadences"], known["weekdays"]
    how = (f"Give `every` ({', '.join(cadences)}) with `at` (HH:MM, UTC; a weekly one also `weekday`: "
           f"{', '.join(days)}), or `on` (one time, ISO, UTC) and nothing else. {NOTHING_STORED}")
    if body.on is not None:
        once = body.on if body.on.tzinfo else body.on.replace(tzinfo=timezone.utc)
        if body.every or body.at or body.weekday or not now < once <= now + timedelta(days=int(known["once_within_days"])):
            raise HTTPException(422, f"`on` is a time after now, at most {known['once_within_days']} days ahead. {how}")
        return None, None, None, once
    weekday = (body.weekday or "").strip().lower() or None
    needs_day = cadences.get(body.every or "", {}).get("needs") == "weekday"
    if body.every not in cadences or not body.at or needs_day != (weekday is not None) or (weekday and weekday not in days):
        raise HTTPException(422, how)
    return body.every, body.at, weekday, recurrence.next_due(body.every, body.at, weekday, now)


async def _active(db: AsyncSession) -> list[TicketSchedule]:
    return list((await db.execute(
        select(TicketSchedule).where(TicketSchedule.state == ACTIVE).order_by(TicketSchedule.created_at)
    )).scalars().all())


def _at_the_bound(active: list[TicketSchedule]) -> HTTPException:
    """The size bound of the store: the new schedule is not stored and she is asked which one to end."""
    held = "; ".join(
        f"{row.id} ({row.every or 'once'} {row.at or ''}{' ' + row.weekday if row.weekday else ''}, agent "
        f"{row.agent_id}, started {row.fired}, skipped {row.skipped})".replace("  ", " ") for row in active)
    return HTTPException(409, (
        f"You hold {len(active)} active schedules, which is the bound ({_settings()['max_active']}). Which one do "
        f"you end to make room (POST /tickets/schedules/<id>/end)? Yours: {held}. Ended schedules stay readable "
        f"(GET /tickets/schedules?state={ENDED}). {NOTHING_STORED}"))


# ── She schedules, reads and ends ────────────────────────────────────────────

async def _own_turn(request: Request) -> _Actor:
    actor = await _actor(request)
    if actor.role == catalog.OPERATOR_ROLE or not actor.name:
        raise HTTPException(403, (
            "Only an agent writes its own schedule, on a signed turn of its own. The operator's jobs are those of "
            f"aria_mind/cron_jobs.yaml; the operator stops every wake-up with schedule.enabled of the ticket catalog. "
            f"{NOTHING_STORED}"))
    return actor


@router.post("/tickets/{ticket_id}/schedule")
async def schedule_ticket(ticket_id: str, body: ScheduleTicket, request: Request, db: AsyncSession = Depends(get_db)):
    """Put a recurrence, or one time, on a ticket. Only an agent does, on a signed turn of its own."""
    refuse_test_write(request)
    actor = await _own_turn(request)
    ticket = await _ticket(db, ticket_id, request)
    if not catalog.state(ticket.state).get("open"):
        raise HTTPException(409, f"Ticket {ticket.ticket_id} is closed ({ticket.state}): no run is opened on it. {NOTHING_STORED}")
    # Neither an agent nor a focus named: the wake-up starts a session of the agent that schedules it.
    agent = await queue._target(db, body if body.agent or body.focus else body.model_copy(update={"agent": actor.name}), actor)
    if actor.session:
        await queue._links_to(db, actor, agent)
    every, at, weekday, due = _when(body, _now())
    if every and body.move_to not in (None, queue._handed_in()):
        raise HTTPException(422, (
            f"A recurring ticket stays where a finished run leaves it ('{queue._handed_in()}'), so that its next "
            f"wake-up can open a run: leave move_to out. A wake-up at one time (`on`) takes a move_to. {NOTHING_STORED}"))
    move_to = queue._asked_move(ticket, body.move_to, actor)
    _within(body.note, "note_chars", "note")
    paths = queue._paths(body.paths)
    active = await _active(db)
    if len(active) >= int(_settings()["max_active"]):
        raise _at_the_bound(active)
    row = TicketSchedule(
        id=uuid.uuid4(), ticket_id=ticket.id, state=ACTIVE, every=every, at=at, weekday=weekday, next_due_at=due,
        agent_id=agent, focus=(body.focus or "").strip() or None, move_to=move_to, note=body.note, paths=paths,
        created_by=actor.name, created_by_session=actor.session, created_at=_now(), fired=0, skipped=0,
    )
    db.add(row)
    ticket.updated_at = _now()
    db.add(_event(ticket, actor, "schedule_made", details={
        "schedule": str(row.id), "every": every, "at": at, "weekday": weekday, "next_due_at": due.isoformat(),
        "agent": agent, "request_class": AGENT}))
    await _saved(db, row)
    return {"schedule": _shown(row, ticket), "request_class": AGENT, "active": len(active) + 1,
            "max_active": _settings()["max_active"], "note": SCHEDULE_NOTE}


@router.get("/tickets/schedules")
async def list_schedules(request: Request, state: str | None = None, ticket_id: str | None = None,
                         limit: int | None = None, db: AsyncSession = Depends(get_db)):
    """The schedules, the next wake-up first; with state=ended the archive, newest end first."""
    known = _settings()
    filters = [TicketSchedule.state == (state or ACTIVE)]
    if ticket_id:
        filters.append(TicketSchedule.ticket_id == (await _ticket(db, ticket_id, request)).id)
    if await _private_kept_from(request, db):
        filters.append(Ticket.private.is_(False))
    size = min(max(limit or catalog.limit("list_page"), 1), catalog.limit("list_page_max"))
    order = TicketSchedule.ended_at.desc() if state == ENDED else TicketSchedule.next_due_at
    rows = (await db.execute(
        select(TicketSchedule, Ticket).join(Ticket, Ticket.id == TicketSchedule.ticket_id).where(*filters)
        .order_by(order).limit(size)
    )).all()
    return {"schedules": [_shown(row, ticket) for row, ticket in rows], "limit": size, "enabled": known["enabled"],
            "max_active": known["max_active"], "states": known["states"], "cadences": known["cadences"],
            "weekdays": known["weekdays"], "request_class": AGENT, "note": SCHEDULE_NOTE}


def _end(row: TicketSchedule, now: datetime, by: str, reason: str) -> None:
    row.state, row.next_due_at, row.ended_at, row.ended_by, row.reason = ENDED, None, now, by, reason


@router.post("/tickets/schedules/{schedule_id}/end")
async def end_schedule(schedule_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """End a schedule: it wakes nothing any more and stays readable. An entry it queued already runs to its result."""
    refuse_test_write(request)
    actor = await _own_turn(request)
    row = (await db.execute(
        select(TicketSchedule).where(TicketSchedule.id == _uuid(schedule_id, "schedule_id")).with_for_update()
    )).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Schedule not found")
    ticket = await _ticket(db, str(row.ticket_id), request)
    if row.state != ACTIVE:
        raise HTTPException(409, f"Schedule {row.id} ended already ({row.reason or row.ended_by}). {NOTHING_STORED}")
    _end(row, _now(), actor.name, f"Ended by {actor.name}.")
    ticket.updated_at = _now()
    db.add(_event(ticket, actor, "schedule_ended", details={"schedule": str(row.id), "reason": row.reason}))
    await _saved(db, row)
    return {"schedule": _shown(row, ticket)}


# ── The wake-up: what the executor's tick does first ─────────────────────────

async def _not_now(db: AsyncSession, ticket: Ticket, entry: TicketQueueEntry, now: datetime) -> str:
    """Why this wake-up is not started, or "": too late, the ticket is in the queue already, or no room in the allowance."""
    late = int(_settings()["late_minutes"])
    if now - entry.due_at > timedelta(minutes=late):
        return (f"It was due at {entry.due_at.isoformat()} and the executor reached it more than {late} minutes "
                f"later. {SKIP_ADVICE}")
    if (there := await queue._open_entry(db, ticket)) is not None:
        return (f"The ticket is in the queue already (entry {there.id}, {there.state}, for agent {there.agent_id}): "
                f"one entry is open per ticket. {SKIP_ADVICE}")
    waits = await queue._allowance_waits(entry)
    return f"{waits} {SKIP_ADVICE}" if waits else ""


async def _wake(db: AsyncSession, request: Request, row: TicketSchedule, now: datetime) -> dict:
    """One wake-up of one schedule: an entry of the queue (queued, or skipped with its reason), then its next time."""
    ticket = (await db.execute(select(Ticket).where(Ticket.id == row.ticket_id))).scalar_one_or_none()
    due, told = row.next_due_at, {"schedule": str(row.id), "by": SCHEDULE, "due_at": row.next_due_at.isoformat()}
    entry = TicketQueueEntry(
        id=uuid.uuid4(), ticket_id=row.ticket_id, state=queue.QUEUED, queued_by=row.created_by,
        queued_by_session=row.created_by_session, request_class=AGENT, agent_id=row.agent_id, focus=row.focus,
        move_to=row.move_to, note=row.note, paths=list(row.paths or []), attempts=0, created_at=now,
        schedule_id=row.id, due_at=due,
    )
    actor = queue._on_behalf(entry, request)
    refused = ""
    if row.created_by_session is not None:
        refused, links = await orchestration.refusal(db, row.created_by_session, row.agent_id, counted=False)
        entry.work_state = orchestration.first_state(links, wake=False)
    if ticket is None or not catalog.state(ticket.state).get("open"):
        _end(row, now, SCHEDULE, f"Its ticket is closed ({ticket.state if ticket else 'not found'}): no run is opened on it.")
        if ticket is not None:
            db.add(_event(ticket, actor, "schedule_ended", details={**told, "reason": row.reason}))
        return {**told, "ended": row.reason}
    reason = f"{refused} {SKIP_ADVICE}" if refused else await _not_now(db, ticket, entry, now)
    if reason:
        entry.state, entry.ended_at, entry.reason = SKIPPED, now, reason
    db.add(entry)
    row.last_due_at, row.last_entry_id, ticket.updated_at = due, entry.id, now
    row.fired, row.skipped = (row.fired or 0) + (not reason), (row.skipped or 0) + bool(reason)
    if row.every:
        row.next_due_at = recurrence.next_due(row.every, row.at, row.weekday, now)
    else:
        _end(row, now, SCHEDULE, ONE_TIME_OVER)
    told.update(entry=str(entry.id), agent=row.agent_id, request_class=AGENT,
                next_due_at=row.next_due_at.isoformat() if row.next_due_at else None, **({"reason": reason} if reason else {}))
    db.add(_event(ticket, actor, "wake_skipped", details=told) if reason else
           _event(ticket, actor, "wake_queued", details=told))
    return {**told, "ticket_id": ticket.ticket_id, "state": entry.state}


async def wake_due(db: AsyncSession, request: Request) -> list[dict]:
    """Queue the tickets whose schedule is due. Called by the executor's tick, in its transaction; chooses no work."""
    known = _settings()
    if not known["enabled"]:
        return []
    now = _now()
    rows = (await db.execute(
        select(TicketSchedule).where(TicketSchedule.state == ACTIVE, TicketSchedule.next_due_at <= now)
        .order_by(TicketSchedule.next_due_at).limit(int(known["due_per_tick"])).with_for_update(skip_locked=True)
    )).scalars().all()
    return [await _wake(db, request, row, now) for row in rows]
