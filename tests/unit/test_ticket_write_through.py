"""S-13S: one store. A goal or proposal route writes its ticket in its own transaction.

The real catalog, models, routes, mapping and write-through on a stand-in for the session: no database.
"""
import ast
import logging
import re
import sys
import uuid
from collections import Counter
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
    for name in ("routers.goals", "routers.proposals", "ticket_mirror", "ticket_steps", "tickets_migrate"):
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

    def scalar(self):
        return self.rows[0][0] if self.rows else None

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


def test_every_function_that_moves_a_ticket_carries_it_to_its_goal_or_proposal_row_before_its_commit():
    carried = {}
    for path in sorted((ROOT / "src/api/routers").glob("ticket*.py")):
        text = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(text)):
            source = ast.get_source_segment(text, node) if isinstance(node, ast.AsyncFunctionDef) else ""
            if re.search(r"\b_enter\(|setattr\(ticket|ticket\.description = ", source):
                carried[node.name] = max(source.rfind(call) for call in ("ticket_mirror.carry(", "_saved(db, ticket", "_saved(db, run, ticket",
                                                                         "_saved(db, row, ticket", "_saved(db, entry, ticket"))
                assert carried[node.name] > max(source.rfind("_enter("), source.rfind("setattr(ticket")), node.name
    assert {"move_ticket", "update_ticket", "open_run", "close_run", "update_criterion", "claim_next", "close_entry", "_expire"} <= set(carried)


@pytest.mark.parametrize("text, criteria, expected", [
    (None, [("One", False)], "Acceptance criteria:\n- [ ] One"),
    ("Words.", [("One\nline", True)], "Words.\n\nAcceptance criteria:\n- [x] One line"),
    ("Words.\n**Acceptance criteria**\n- [ ] ONE\n\nEnd.", [("one", True), ("Two", False)],
     "Words.\n**Acceptance criteria**\n- [x] ONE\n- [ ] Two\n\nEnd."),
    ("* [X] kept as it is", [], "* [X] kept as it is"),
])
def test_a_criterion_is_one_line_of_the_text(text, criteria, expected):
    from aria_engine.tickets import checklist

    assert checklist.with_criteria(text, criteria) == expected
    assert checklist.with_criteria(expected, criteria) == expected


def test_a_goal_she_creates_is_a_ticket_in_the_same_transaction(api):
    db = _Session(api)

    answer = _client(api.goals.router, db).post("/goals", json={"title": "Write the note", "status": "active", "goal_id": "goal-7"})

    assert answer.status_code == 200 and answer.json()["created"] is True and db.commits == 1
    (ticket,) = db.tickets.values()
    assert db.written_before_commit and str(ticket.id) == answer.json()["id"]
    assert (ticket.ticket_id, ticket.origin, ticket.kind, ticket.status, ticket.state) == ("goal-7", "legacy_goal", "goal", "active", "ready")
    assert [(event.event, event.to_state, event.details["through"]) for event in db.events] == [("created", "ready", "aria_data.goals")]


def test_named_goal_owner_is_mirrored_on_create_and_update(api):
    db = _Session(api)
    answer = _client(api.goals.router, db).post(
        "/goals", json={"title": "Write the note", "goal_id": "goal-7", "assigned_to": "aria"}
    )
    assert answer.status_code == 200 and db.old[0]["assigned_to"] == "aria"
    ticket, = db.tickets.values()
    assert ticket.assigned_to == "aria"

    db.old[0]["assigned_to"] = "analyst"
    _run(api.mirror.follow(db, "legacy_goal", "goal-7", {"assigned_to": "analyst"}))
    assert ticket.assigned_to == "analyst"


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


def test_the_board_settling_follows_the_goals_whose_ticket_is_behind_in_what_it_stores(api):
    db = _Session(api)

    _run(api.mirror.follow(db, "legacy_goal", None, ("board_column", "completed_at")))

    assert "FROM aria_data.goals WHERE EXISTS (SELECT * FROM aria_data.tickets WHERE aria_data.tickets.id = aria_data.goals.id" in " ".join(db.sql[0].split())
    assert db.sql[0].count("IS DISTINCT FROM") == 2 and api.mirror.failures == {}


# ── The comparison command ───────────────────────────────────────────────────

class _Tables:
    """Stands in for the database of the command: the old rows and the ticket rows; it counts what is not a read."""

    def __init__(self, api, goals, proposals):
        copied = lambda origin, rows: [api.migration.ticket_of(origin, row, EARLIER + timedelta(days=1)) for row in rows]
        self.old = {"goals": goals, "improvement_proposals": proposals, "activity_log": []}  # S-15C reads a third table
        self.tickets = copied("legacy_goal", goals) + copied("legacy_proposal", proposals)
        self.sql, self.commits = [], 0

    def __call__(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *error):
        return False

    async def rollback(self):
        pass

    async def commit(self):
        self.commits += 1

    async def execute(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        self.sql.append(str(compiled))
        table = str(compiled).split("FROM ", 1)[1].split()[0].split(".")[-1]
        if table == "tickets":
            return _Result([ticket for ticket in self.tickets if ticket["origin"] == compiled.params["origin_1"]])
        return _Result(self.old[table])


def _proposal(**fields):
    return {"id": uuid.uuid4(), "title": "t", "description": "d", "category": "cron", "risk_level": "low", "file_path": "a.py",
            "current_code": "x = 1", "proposed_code": "x = 2", "rationale": "r", "status": "approved", "reviewed_by": "operator",
            "reviewed_at": EARLIER, "decision_note": "yes", "outcome_by": None, "outcome_at": None, "outcome_note": None,
            "created_at": EARLIER, **fields}


def test_the_comparison_is_equal_after_the_copy_and_only_reads(api, monkeypatch, capsys):
    store = _Tables(api, [_goal(), _goal(goal_id="goal-8", id=uuid.uuid4(), status="completed", completed_at=EARLIER)], [_proposal()])
    store.tickets[0].update(state="review", updated_at=EARLIER + timedelta(days=3))  # a ticket route moved it: no field of the goal differs

    equal, lines = _run(api.migration.compare(store))

    assert equal and lines[-1] == "Equal. Nothing was written." and store.commits == 0
    assert lines[0] == "aria_data.goals and the tickets of origin legacy_goal: 2 rows, 0 differ"
    assert len(store.sql) == 8 and all(sql.startswith("SELECT") for sql in store.sql)
    compare = api.migration.compare
    monkeypatch.setattr(api.migration, "compare", lambda: compare(store))
    assert api.migration.main(["--compare"]) == 0 and capsys.readouterr().out.splitlines()[-1] == "Equal. Nothing was written."


def test_the_comparison_names_each_row_whose_ticket_is_missing_or_differs_by_field_and_exits_1(api, monkeypatch, capsys):
    goals = [_goal(goal_id=f"goal-{n}", id=uuid.uuid4()) for n in range(4)]
    store = _Tables(api, goals, [_proposal()])
    del store.tickets[0]                                                       # never copied
    goals[1].update(status="completed", board_column="done")                    # written after the copy, by no route
    store.old["goals"] = goals[:3]                                             # goal-3 was deleted before the write-through
    store.old["improvement_proposals"][0]["decision_note"] = "no, " + "x" * 80
    compare = api.migration.compare
    monkeypatch.setattr(api.migration, "compare", lambda: compare(store))

    assert api.migration.main(["--compare"]) == 1

    printed = capsys.readouterr().out.splitlines()
    assert printed[0].endswith("3 rows, 3 differ") and "  goal-0: ticket 'expected' | ticket 'missing'" in printed
    assert "  goal-1: status 'completed' | ticket 'active'; board_column 'done' | ticket 'doing'" in printed
    assert "  goal-3: its old row is gone and the ticket is not withdrawn" in printed
    assert any("decision_note 'no, " in line and line.endswith("... | ticket 'yes'") for line in printed) and "x" * 60 not in "".join(printed)
    assert printed[-1].startswith("NOT equal: 4 rows. Nothing was written.") and store.commits == 0

    withdrawn = next(ticket for ticket in store.tickets if ticket["ticket_id"] == "goal-3")
    withdrawn["details"] = {api.catalog.withdrawn()["mark"]: {"state": "ready"}}
    assert "goal-3" not in "".join(_run(compare(store))[1])  # its goal was deleted through the route: nothing to compare


# ── The reads from tickets, behind a setting that is off ─────────────────────

class _Reads:
    """Stands in for the session of a read: the same old rows, answered as goals or as their tickets seen as goals,

    by what the statement selects from. It filters and orders nothing: both paths get every row.
    """

    def __init__(self, api, goals, proposals):
        self.api, self.old, self.sql = api, {"legacy_goal": goals, "legacy_proposal": proposals}, []

    def _rows(self, origin, from_tickets):
        if not from_tickets:
            return [self.api.migration.SOURCES[origin](**row) for row in self.old[origin]]
        tickets = [self.api.migration.ticket_of(origin, row, EARLIER + timedelta(days=1)) for row in self.old[origin]]
        return [self.api.mirror.seen_as(origin)(**self.api.migration.old_row_of(origin, ticket)) for ticket in tickets]

    async def execute(self, statement):
        sql = " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
        self.sql.append(sql)
        rows = self._rows("legacy_proposal" if "improvement_proposals" in sql else "legacy_goal", "aria_data.tickets" in sql)
        selected = sql.split(" FROM ")[0]
        if sql.startswith("SELECT count("):
            return _Result([(len(rows),)])
        if "GROUP BY" in sql:
            return _Result([SimpleNamespace(status=status, count=count, named=count)
                            for status, count in sorted(Counter(row.status for row in rows).items())])
        if "settled_column" in selected:
            return _Result([(row, row.board_column) for row in rows])
        if ".description" not in selected:
            return _Result([row for row in rows if row.status == "active"])
        return _Result(rows)


def _same_query(sql: str) -> str:
    """A statement of the ticket path with the tickets seen as an old table written as that table, parameters unnamed."""
    sql = re.sub(r"\(SELECT ((?!\(SELECT ).)* FROM aria_data\.tickets WHERE ((?!\) AS \w+_of_tickets).)*\) AS (\w+)_of_tickets",
                 r"aria_data.\3", sql)
    return re.sub(r"%\(\w+\)s", "?", re.sub(r"(\w+)_of_tickets\.", r"aria_data.\1.", sql))


def test_with_the_setting_on_every_goal_and_proposal_read_answers_from_tickets_what_it_answers_today(api, monkeypatch):
    goals = [_goal(), _goal(id=uuid.uuid4(), goal_id="goal-8", status="completed", board_column="done", progress=100,
                            completed_at=EARLIER + timedelta(days=9), due_date=EARLIER, assigned_to="aria", tags=[]),
             _goal(id=uuid.uuid4(), goal_id="goal-9", status="on_hold", board_column="on_hold", description=None)]
    proposals = [_proposal(), _proposal(id=uuid.uuid4(), status="implemented", outcome_by="devops", outcome_note="done",
                                        outcome_at=EARLIER + timedelta(hours=1))]
    db = _Reads(api, goals, proposals)
    app = FastAPI()
    app.include_router(api.goals.router)
    app.include_router(api.proposals.router)

    async def session():
        yield db

    import deps
    app.dependency_overrides[deps.get_db] = session
    client = TestClient(app)
    monkeypatch.delenv("GOALS_READ_FROM_TICKETS", raising=False)
    assert api.mirror.reads_from_tickets() is False  # off unless it is set

    for path in ("/goals?limit=5", "/goals?status=active", "/goals/board?sprint=sprint-7", "/goals/sprint-summary?sprint=sprint-7",
                 "/goals/goal-7", f"/goals/{goals[1]['id']}", "/proposals", "/proposals?lean=true&status=approved",
                 f"/proposals/{proposals[1]['id']}"):
        db.sql = []
        monkeypatch.delenv("GOALS_READ_FROM_TICKETS", raising=False)
        today = client.get(path)
        asked_today, db.sql = db.sql, []
        monkeypatch.setenv("GOALS_READ_FROM_TICKETS", "on")
        from_tickets = client.get(path)

        assert today.status_code == 200 and from_tickets.content == today.content, path  # the same keys and values, byte for byte
        assert asked_today and not any("aria_data.tickets" in sql for sql in asked_today), path
        assert all("NOT (aria_data.tickets.details ? " in sql and "aria_data.tickets.origin = " in sql for sql in db.sql), path
        assert not any(re.search(r"FROM aria_data\.(goals|improvement_proposals)\b", sql) for sql in db.sql), path
        assert [_same_query(sql) for sql in db.sql] == [re.sub(r"%\(\w+\)s", "?", sql) for sql in asked_today], path


def test_a_ticket_read_backwards_is_its_old_row_and_the_tickets_are_seen_under_the_names_of_the_old_table(api):
    for origin, row in (("legacy_goal", _goal(status="completed", completed_at=EARLIER)),
                        ("legacy_proposal", _proposal(outcome_at=EARLIER, outcome_by="devops", status="implemented"))):
        ticket = api.migration.ticket_of(origin, row, EARLIER + timedelta(days=1))
        assert api.migration.differences(origin, row, ticket) == {}
        seen, model = api.mirror.seen_as(origin), api.migration.SOURCES[origin]
        assert [column.name for column in seen.__table__.c] == [column.name for column in model.__table__.c]
    inner = " ".join(str(api.mirror.seen_as("legacy_proposal").__table__.element.compile(dialect=postgresql.dialect())).split())
    assert "aria_data.tickets.ticket_id AS goal_id" in " ".join(str(api.mirror.seen_as("legacy_goal").__table__.element.compile(dialect=postgresql.dialect())).split())
    assert re.search(r"CAST\(\(?aria_data\.tickets\.details ->> \S+ AS VARCHAR\(50\)\) AS category", inner)
    assert "AS TIMESTAMP WITH TIME ZONE) AS reviewed_at" in inner and "FROM aria_data.tickets WHERE aria_data.tickets.origin = " in inner
