"""S-13S: one store. A goal or proposal route writes its ticket in its own transaction.

The real catalog, models, routes, mapping and write-through on a stand-in for the session: no database.
"""
import ast
import logging
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

ROOT = Path(__file__).resolve().parents[2]
ADMIN_KEY = "admin-key-of-the-test"
OPERATOR = {"X-Operator-Key": ADMIN_KEY}
EARLIER = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
# Every function of src/api that writes a goal or a proposal row.
WRITERS = {
    "routers/goals.py": {"create_goal", "settle_goal_board", "delete_goal", "update_goal", "move_goal"},
    "routers/proposals.py": {"create_proposal", "review_proposal", "delete_proposal"},
    "gql/resolvers.py": {"resolve_create_goal", "resolve_update_goal", "resolve_delete_goal"},
}
A_WRITE = re.compile(r"\b(update|delete)\((Goal|ImprovementProposal)\)|= (Goal|ImprovementProposal)\(|proposal\.status = |"
                     r"select\(\s*(Goal|ImprovementProposal)\b(.|\n)*db\.delete\(")


@pytest.fixture
def api(monkeypatch):
    """The real ORM, routes, mapping and write-through (other unit tests leave a MagicMock in place of `db`)."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    for name in ("routers.goals", "routers.proposals", "ticket_mirror", "tickets_migrate"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import auth
    import db.models as models
    import routers.goals as goals
    import routers.proposals as proposals
    import ticket_mirror as mirror
    import tickets_migrate as migration
    from aria_engine.tickets import catalog

    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", ADMIN_KEY)
    mirror.failures.clear()
    return SimpleNamespace(models=models, goals=goals, proposals=proposals, mirror=mirror, migration=migration,
                           catalog=catalog)


class _Result:
    def __init__(self, rows):
        self.rows, self.rowcount = rows, 1

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None

    scalar_one_or_none = first

    def scalars(self):
        return self

    mappings = scalars


class _Session:
    """Stands in for the session of a route: the old rows as the database holds them after the write, and the tickets."""

    def __init__(self, api, old=(), tickets=()):
        self.api, self.old, self.tickets = api, list(old), {ticket.id: ticket for ticket in tickets}
        self.events, self.sql, self.commits, self.written_before_commit = [], [], 0, None
        self.ticket_write_fails = self.own_row_refused = None

    def begin_nested(self):
        return self

    async def __aenter__(self):
        self._held = (dict(self.tickets), list(self.events))

    async def __aexit__(self, kind, error, trace):
        if kind:
            self.tickets, self.events = self._held
        return False

    async def flush(self):
        if self.own_row_refused:
            raise self.own_row_refused

    async def refresh(self, row):
        pass

    async def get(self, model, key):
        if self.ticket_write_fails:
            raise self.ticket_write_fails
        return self.tickets.get(key)

    def add(self, row):
        if isinstance(row, self.api.models.Ticket):
            self.tickets[row.id], self.written_before_commit = row, self.commits == 0
        elif isinstance(row, self.api.models.TicketEvent):
            self.events.append(row)
        else:  # the route's own row, as the database holds it once flushed
            row.id = row.id or uuid.uuid4()
            self.old.append({column.name: getattr(row, column.name) for column in row.__table__.c})

    async def delete(self, row):
        self.old = [old for old in self.old if old["id"] != row.id]

    async def execute(self, statement):
        sql = str(statement.compile(dialect=postgresql.dialect()))
        self.sql.append(sql)
        if "FROM aria_data.tickets" in sql and not sql.startswith("SELECT aria_data.goals"):
            mark = self.api.catalog.withdrawn()["mark"]
            return _Result([ticket for ticket in self.tickets.values() if mark not in (ticket.details or {})])
        return _Result(self.old)

    async def commit(self):
        self.commits += 1


def _client(router, db):
    import deps

    async def session():
        yield db

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[deps.get_db] = session
    return TestClient(app)


def _goal(**fields):
    return {"id": uuid.uuid4(), "goal_id": "goal-7", "title": "Write the note", "description": "d", "status": "active",
            "priority": 1, "progress": 40, "due_date": None, "created_at": EARLIER, "completed_at": None,
            "sprint": "sprint-7", "board_column": "doing", "position": 3, "assigned_to": None, "tags": ["a"],
            "updated_at": EARLIER, **fields}


def _copied(api, row, origin="legacy_goal", **written_since):
    """The ticket of an old row as the copy left it; ``written_since``: what a ticket route wrote after."""
    ticket = api.models.Ticket(**api.migration.ticket_of(origin, row, EARLIER + timedelta(days=1)))
    for name, value in written_since.items():
        setattr(ticket, name, value)
    if written_since:
        ticket.updated_at = ticket.migrated_at + timedelta(hours=1)
    return ticket


def _run(coroutine):
    import asyncio
    return asyncio.run(coroutine)


# ── Write-through ────────────────────────────────────────────────────────────

def test_every_function_that_writes_a_goal_or_a_proposal_brings_its_ticket_along():
    found = {}
    for path in sorted((ROOT / "src/api").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and A_WRITE.search(ast.get_source_segment(text, node)):
                found.setdefault(path.relative_to(ROOT / "src/api").as_posix(), {})[node.name] = ast.get_source_segment(text, node)

    assert {name: set(functions) for name, functions in found.items()} == WRITERS
    for functions in found.values():
        for name, source in functions.items():
            written = "ticket_mirror.withdraw(" if "delete" in name else "ticket_mirror.follow("
            assert written in source and source.index(written) < source.rindex("db.commit()"), name


def test_a_goal_she_creates_is_a_ticket_in_the_same_transaction(api):
    db = _Session(api)

    answer = _client(api.goals.router, db).post("/goals", json={"title": "Write the note", "status": "active", "goal_id": "goal-7"})

    assert answer.status_code == 200 and answer.json()["created"] is True and db.commits == 1
    (ticket,) = db.tickets.values()
    assert db.written_before_commit and str(ticket.id) == answer.json()["id"]
    assert (ticket.ticket_id, ticket.origin, ticket.kind, ticket.status, ticket.state) == ("goal-7", "legacy_goal", "goal", "active", "ready")
    assert [(event.event, event.to_state, event.details["through"]) for event in db.events] == [("created", "ready", "aria_data.goals")]


def test_a_changed_goal_gives_its_ticket_the_mapping_of_the_copy(api):
    goal = _goal()
    ticket = _copied(api, goal)
    done = {**goal, "status": "completed", "board_column": "done", "completed_at": EARLIER + timedelta(days=2)}
    db = _Session(api, [done], [ticket])

    _run(api.mirror.follow(db, "legacy_goal", "goal-7", {"status": "completed", "board_column": "done"}))

    mapped = api.migration.ticket_of("legacy_goal", done, ticket.migrated_at)
    assert {name: getattr(ticket, name) for name in mapped} == mapped  # the copy's mapping, not a second one
    assert (ticket.status, ticket.state, ticket.met_by_agent, ticket.verified) == ("completed", "done", True, "not_run_before_module")
    assert [(event.event, event.from_state, event.to_state) for event in db.events] == [("transition", "ready", "done")]
    assert "WHERE aria_data.goals.goal_id = " in db.sql[0] and api.mirror.failures == {}


def test_a_ticket_that_a_ticket_route_wrote_takes_what_the_goal_write_changed_and_keeps_the_rest(api):
    goal = _goal(progress=60)
    ticket = _copied(api, _goal(id=goal["id"]), state="running", title="Her title")
    db = _Session(api, [goal], [ticket])

    _run(api.mirror.follow(db, "legacy_goal", str(goal["id"]), {"progress": 60}))
    assert (ticket.progress, ticket.title, ticket.state) == (60, "Her title", "running")
    assert [(event.event, event.details["fields"]) for event in db.events] == [("edited", ["progress"])]
    assert ticket.updated_at > ticket.migrated_at  # still a row a ticket route wrote: the copy leaves it

    db.old = [{**goal, "status": "on_hold", "board_column": "on_hold"}]
    _run(api.mirror.follow(db, "legacy_goal", str(goal["id"]), {"status": "on_hold", "board_column": "on_hold"}))
    assert (ticket.status, ticket.state, ticket.block_kind, ticket.title) == ("on_hold", "blocked", "needs_operator", "Her title")
    assert db.events[-1].event == "transition" and (db.events[-1].from_state, db.events[-1].to_state) == ("running", "blocked")


def test_a_decided_proposal_gives_its_ticket_the_decision(api):
    proposal = api.models.ImprovementProposal(id=uuid.uuid4(), title="t", description="d", status="proposed", created_at=EARLIER)
    row = {column.name: getattr(proposal, column.name) for column in proposal.__table__.c}
    ticket = _copied(api, row, "legacy_proposal")
    db = _Session(api, [{**row, "status": "rejected", "decision_note": "not now", "reviewed_by": "operator", "reviewed_at": EARLIER}], [ticket])
    db.execute_route = db.execute

    async def execute(statement):  # the route loads its proposal; the write-through reads the row as it is stored
        found = await db.execute_route(statement)
        return _Result([proposal]) if db.sql[-1].startswith("SELECT aria_data.improvement_proposals.id, ") and len(db.sql) == 1 else found

    db.execute = execute
    answer = _client(api.proposals.router, db).patch(f"/proposals/{proposal.id}", json={"status": "rejected", "note": "not now"}, headers=OPERATOR)

    assert answer.status_code == 200 and db.commits == 1
    assert (ticket.status, ticket.state, ticket.details["decision_note"], ticket.details["reviewed_by"]) == ("rejected", "rejected", "not now", "operator")
    assert [event.event for event in db.events] == ["transition"] and api.mirror.failures == {}


def test_a_deleted_goal_keeps_its_ticket_which_moves_to_the_withdrawn_state_of_the_catalog(api):
    goal = _goal(status="completed", board_column="done", completed_at=EARLIER)
    ticket = _copied(api, goal)
    db = _Session(api, [goal], [ticket])

    answer = _client(api.goals.router, db).delete("/goals/goal-7")

    known = api.catalog.withdrawn()
    assert answer.json() == {"deleted": True} and db.commits == 1 and list(db.tickets) == [goal["id"]]
    assert (known["state"], ticket.state, ticket.status, ticket.met_by_agent) == ("archived", "archived", "completed", True)
    assert ticket.details[known["mark"]]["state"] == "done"
    assert [(event.event, event.from_state, event.to_state) for event in db.events] == [("transition", "done", "archived")]
    assert [sql.split()[0] for sql in db.sql] == ["DELETE", "SELECT"] and "aria_data.goals" in db.sql[0]
    # The goal and proposal reads and the counts of the copy leave a withdrawn ticket out.
    left_out = str(api.migration.not_withdrawn().compile(dialect=postgresql.dialect()))
    assert left_out.startswith("NOT (aria_data.tickets.details ? ") and left_out in db.sql[1]
    _run(api.mirror.withdraw(db, "legacy_goal", "goal-7"))  # a second delete finds no ticket to move
    assert len(db.events) == 1 and api.mirror.failures == {}


def test_a_ticket_write_that_fails_is_logged_and_counted_and_her_goal_is_written(api, caplog):
    db = _Session(api)
    db.ticket_write_fails = RuntimeError("a stored value that no log line may quote")

    with caplog.at_level(logging.WARNING, logger="aria.api.ticket_mirror"):
        answer = _client(api.goals.router, db).post("/goals", json={"title": "Write the note"})

    assert answer.status_code == 200 and answer.json()["created"] is True
    assert (db.commits, len(db.old), db.tickets, db.events) == (1, 1, {}, [])
    assert api.mirror.failures == {"legacy_goal": 1}
    assert "RuntimeError" in caplog.text and "tickets_migrate.py --compare" in caplog.text and "stored value" not in caplog.text


def test_a_goal_that_the_database_refuses_is_refused_as_before(api):
    db = _Session(api)
    db.own_row_refused = IntegrityError("INSERT", {}, Exception("duplicate goal_id"))

    with pytest.raises(IntegrityError):
        _client(api.goals.router, db).post("/goals", json={"title": "Write the note", "goal_id": "goal-7"})

    assert (db.commits, db.tickets, api.mirror.failures) == (0, {}, {})
