"""S-272: her own schedule. A recurrence or one time on a ticket; the executor's tick queues it, in her class;
a wake-up that is not started is a row with its reason; a bound with a question; the archive.

The real catalog, models and routes on the stand-ins of the ticket core and of the queue: no database, no model.
"""
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.unit.test_ticket_queue import SPECIALIST_SESSION, _added, _Rows, queue  # noqa: F401  the stand-ins
from tests.unit.test_tickets_core import OPERATOR, SESSION, _ticket, api  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "src/api/routers/ticket_schedule.py").read_text()
NO_ROOM = "Allowance: cycle not started. Yours now: 0 requests; a cycle of yours uses 6 on average."


class _Tick(_Rows):
    """The stand-in at a tick: the queue answers each of the tick's reads from what was added."""

    def __init__(self, entry_model, open_entries=(), **tables):
        def entries(sql):
            if "lease_expires_at <" in sql:
                return []
            if "ended_at IS NULL" in sql:
                return list(open_entries)
            return [row for row in self.added if isinstance(row, entry_model) and row.state == "queued"]

        super().__init__(ticket_queue=entries, **tables)

    @asynccontextmanager
    async def begin_nested(self):
        yield self


@pytest.fixture
def world(queue, monkeypatch):  # noqa: F811
    monkeypatch.delitem(sys.modules, "routers.ticket_schedule", raising=False)
    import routers.ticket_schedule as schedule

    queue.schedule, queue.waits = schedule, ""

    async def waits(entry):
        return queue.waits

    monkeypatch.setattr(queue.queue, "_allowance_waits", waits)
    return queue


def _client(world, db):
    async def session():
        yield db

    app = FastAPI()
    for module in (world.schedule, world.queue, world.routes):
        app.include_router(module.router)
    app.dependency_overrides[world.routes.get_db] = session
    return TestClient(app)


def _schedule(world, ticket, **fields):
    values = {"id": uuid.uuid4(), "ticket_id": ticket.id, "state": "active", "every": "day", "at": "07:30",
              "next_due_at": datetime.now(timezone.utc) - timedelta(minutes=1), "agent_id": "aria", "move_to": "review",
              "paths": [], "created_by": "aria", "created_by_session": SESSION, "fired": 0, "skipped": 0}
    return world.models.TicketSchedule(**{**values, **fields})


def _tick(world, ticket, row, **more):
    db = _Tick(world.models.TicketQueueEntry, ticket_schedules=[row], tickets=[ticket], **more)
    answer = _client(world, db).post("/tickets/queue/claim")
    assert answer.status_code == 200, answer.text
    return db, answer.json()


# ── The catalog, the store and the times ─────────────────────────────────────

def test_the_catalog_declares_the_schedule_and_the_module_reads_no_job_no_payload_and_no_class_of_the_caller(world):
    known = world.catalog.load_catalog()
    settings, module = known["schedule"], world.schedule

    assert world.catalog.problems() == []
    assert set(settings["states"]) == {module.ACTIVE, module.ENDED} and set(settings["entry_states"]) == {module.SKIPPED}
    written = {"schedule_made", "schedule_ended", "wake_queued", "wake_skipped"}
    assert written <= set(known["events"]) and all(f'"{name}"' in SOURCE for name in written)
    assert known["retention"]["ticket_schedules"] == "kept" and int(settings["max_active"]) > 0  # bound and archive
    assert not any(word in SOURCE for word in ("EngineCronJob", "cron_sync", "payload_type", "calling_session_class"))
    from schemas.requests import ScheduleTicket
    assert set(ScheduleTicket.model_fields) == {"every", "at", "weekday", "on", "agent", "focus", "move_to", "note", "paths"}


def test_the_next_time_of_a_cadence_is_the_first_one_after_now_in_utc(world):
    from aria_engine.tickets.recurrence import next_due

    saturday = datetime(2026, 12, 19, 12, 43, tzinfo=timezone.utc)
    assert next_due("day", "07:30", None, saturday) == datetime(2026, 12, 20, 7, 30, tzinfo=timezone.utc)
    assert next_due("day", "13:00", None, saturday) == datetime(2026, 12, 19, 13, 0, tzinfo=timezone.utc)
    assert next_due("week", "06:00", "mon", saturday) == datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)
    assert next_due("week", "06:00", "sat", saturday) == datetime(2026, 12, 26, 6, 0, tzinfo=timezone.utc)
    due = datetime(2026, 12, 20, 7, 30, tzinfo=timezone.utc)
    assert next_due("day", "07:30", None, due) == due + timedelta(days=1)  # never the time that just passed


# ── She schedules, reads and ends ────────────────────────────────────────────

def test_she_schedules_a_daily_ticket_for_herself_and_a_weekly_one_for_an_agent_she_can_delegate_to(world):
    ticket = _ticket(world)
    db = _Rows(tickets=[ticket])
    client = _client(world, db)

    daily = client.post("/tickets/goal-1/schedule", json={"every": "day", "at": "07:30"})
    weekly = client.post("/tickets/goal-1/schedule", json={"every": "week", "weekday": "Mon", "at": "06:00", "focus": "data"})
    once = client.post("/tickets/goal-1/schedule", json={
        "on": (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat(), "agent": "creator", "move_to": "done"})

    assert (daily.status_code, weekly.status_code, once.status_code) == (200, 200, 200), daily.text + weekly.text + once.text
    first, second, third = _added(db, world.models.TicketSchedule)
    assert (first.agent_id, first.every, first.at, first.created_by, first.state) == ("aria", "day", "07:30", "aria", "active")
    assert first.next_due_at > datetime.now(timezone.utc) and (first.next_due_at.hour, first.next_due_at.minute) == (7, 30)
    assert (second.agent_id, second.weekday, second.next_due_at.weekday(), second.move_to) == ("analyst", "mon", 0, "review")
    assert (third.every, third.agent_id, third.move_to) == (None, "creator", "done")
    assert daily.json()["request_class"] == "agent" and daily.json()["schedule"]["ticket"] == "goal-1"
    assert len(_added(db, world.models.TicketEvent, event="schedule_made")) == 3 and ticket.state == "ready"


@pytest.mark.parametrize("body, status", [
    ({"every": "week", "at": "06:00"}, 422),                               # a weekly one names its weekday
    ({"every": "hour", "at": "06:00"}, 422),                               # a cadence the catalog does not hold
    ({"every": "day", "at": "25:00"}, 422),
    ({"every": "day", "at": "07:30", "move_to": "done"}, 422),             # a recurring ticket stays claimable
    ({"on": "2026-01-01T00:00:00Z"}, 422),                                 # not after now
    ({"every": "day", "at": "07:30", "request_class": "operator_jobs"}, 422),  # the class is not an argument
    ({"every": "day", "at": "07:30", "skill": "moltbook", "payload": {}}, 422),  # never a skill payload
    ({"every": "day", "at": "07:30", "agent": "publisher"}, 422),          # not an agent she can delegate to
    ({"every": "day", "at": "07:30", "agent": "creator"}, 403),            # isolated now
])
def test_a_schedule_that_is_not_hers_to_make_is_refused_and_nothing_is_stored(world, body, status):
    world.isolated = {"publisher", "creator"}
    db = _Rows(tickets=[_ticket(world)])

    answer = _client(world, db).post("/tickets/goal-1/schedule", json=body)

    assert answer.status_code == status, answer.text
    assert not db.added


def test_the_operator_makes_and_ends_no_schedule_of_hers(world):
    ticket = _ticket(world)
    row = _schedule(world, ticket)
    client = _client(world, _Rows(tickets=[ticket], ticket_schedules=[row]))

    made = client.post("/tickets/goal-1/schedule", json={"every": "day", "at": "07:30"}, headers=OPERATOR)
    ended = client.post(f"/tickets/schedules/{row.id}/end", headers=OPERATOR)

    assert (made.status_code, ended.status_code) == (403, 403) and row.state == "active"
    assert "cron_jobs.yaml" in made.json()["detail"]


def test_at_the_bound_she_is_asked_which_one_to_end_and_an_ended_one_stays_readable(world):
    ticket = _ticket(world)
    most = int(world.catalog.load_catalog()["schedule"]["max_active"])
    rows = [_schedule(world, ticket) for _ in range(most)]
    db = _Rows(tickets=[ticket], ticket_schedules=rows, ticket_schedules_joined=[(rows[0], ticket)])
    client = _client(world, db)

    full = client.post("/tickets/goal-1/schedule", json={"every": "day", "at": "07:30"})
    ended = client.post(f"/tickets/schedules/{rows[0].id}/end")
    archive = client.get("/tickets/schedules", params={"state": "ended"})

    assert full.status_code == 409 and "Which one do you end" in full.json()["detail"]
    assert all(str(row.id) in full.json()["detail"] for row in rows) and not _added(db, world.models.TicketSchedule)
    assert ended.status_code == 200 and (rows[0].state, rows[0].next_due_at, rows[0].ended_by) == ("ended", None, "aria")
    assert archive.json()["schedules"][0]["reason"] == "Ended by aria." and "state = " in db.sql[-1]


# ── The wake-up, at the executor's tick ──────────────────────────────────────

def test_a_due_schedule_queues_its_ticket_in_her_class_and_the_same_tick_starts_it(world):
    ticket = _ticket(world, state="review")  # where the run of the day before left it
    row = _schedule(world, ticket, note="Stand-up.")
    due = row.next_due_at

    db, answer = _tick(world, ticket, row)

    entry, = _added(db, world.models.TicketQueueEntry)
    assert (entry.request_class, entry.agent_id, entry.queued_by, entry.schedule_id, entry.due_at) == (
        "agent", "aria", "aria", row.id, due)
    assert answer["woken"][0]["entry"] == str(entry.id) and world.started == [entry.id]
    assert answer["claimed"]["session_id"] == str(SPECIALIST_SESSION) and entry.state == "claimed" and ticket.state == "running"
    assert world.queue.OCCURRENCE_TASK in answer["claimed"]["prompt"] and str(row.id) in answer["claimed"]["prompt"]
    assert (row.fired, row.skipped, row.last_entry_id, row.state) == (1, 0, entry.id, "active")
    assert timedelta(0) < row.next_due_at - due <= timedelta(days=1)  # once a day: the next 07:30
    assert len(_added(db, world.models.TicketEvent, event="wake_queued")) == 1


def test_without_room_in_her_allowance_the_wake_up_is_a_skipped_row_with_the_reason_and_the_schedule_goes_on(world):
    ticket = _ticket(world)
    row = _schedule(world, ticket, every="week", weekday="mon", at="06:00")
    world.waits = NO_ROOM

    db, answer = _tick(world, ticket, row)

    entry, = _added(db, world.models.TicketQueueEntry)
    assert entry.state == "skipped" and entry.ended_at is not None and entry.reason.startswith(NO_ROOM)
    assert answer["claimed"] is None and world.started == [] and ticket.state == "ready"  # no session, no run
    event, = _added(db, world.models.TicketEvent, event="wake_skipped")
    assert event.details["reason"] == entry.reason and event.details["request_class"] == "agent"
    assert (row.fired, row.skipped, row.state) == (0, 1, "active") and row.next_due_at.weekday() == 0
    listed = _client(world, _Rows(ticket_queue_joined=[(entry, ticket)])).get("/tickets/queue", params={"state": "skipped"})
    assert listed.json()["entries"][0]["reason"] == entry.reason and "skipped" in listed.json()["states"]


def test_a_wake_up_that_is_too_late_or_whose_ticket_is_queued_already_is_skipped_and_one_time_ends_its_schedule(world):
    ticket = _ticket(world)
    late = _schedule(world, ticket, next_due_at=datetime.now(timezone.utc) - timedelta(hours=5))
    once = _schedule(world, ticket, every=None, at=None)
    waiting = world.models.TicketQueueEntry(id=uuid.uuid4(), ticket_id=ticket.id, state="claimed", agent_id="creator")

    late_db, _ = _tick(world, ticket, late)
    once_db, _ = _tick(world, ticket, once, open_entries=[waiting])

    first, = _added(late_db, world.models.TicketQueueEntry)
    second, = _added(once_db, world.models.TicketQueueEntry)
    assert first.state == "skipped" and "minutes later" in first.reason and late.state == "active"
    assert second.state == "skipped" and str(waiting.id) in second.reason
    assert (once.state, once.next_due_at, once.reason) == ("ended", None, world.schedule.ONE_TIME_OVER)
    assert world.started == []


def test_a_schedule_whose_ticket_was_closed_ends_by_itself_and_one_switch_stops_every_wake_up(world, monkeypatch):
    ticket = _ticket(world, state="done")
    row = _schedule(world, ticket)

    db, answer = _tick(world, ticket, row)

    assert row.state == "ended" and "closed (done)" in row.reason and not _added(db, world.models.TicketQueueEntry)
    assert answer["woken"][0]["ended"] == row.reason and _added(db, world.models.TicketEvent, event="schedule_ended")
    still = _schedule(world, _ticket(world))
    settings = {**world.catalog.load_catalog()["schedule"], "enabled": False}
    monkeypatch.setattr(world.schedule, "_settings", lambda: settings)
    db, answer = _tick(world, ticket, still)
    assert "woken" not in answer and not db.added and still.fired == 0
