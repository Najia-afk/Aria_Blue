"""S-221, B-39: the ticket catalog, the copy of goals and proposals, and the routes' rules.

The real catalog, models, routes and migration on stand-ins for the session: no database.
"""
import asyncio
import copy
import re
import sys
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

ROOT = Path(__file__).resolve().parents[2]
ADMIN_KEY = "admin-key-of-the-test"
OPERATOR = {"X-Operator-Key": ADMIN_KEY}
SESSION = uuid.UUID("11111111-0000-4000-8000-000000000001")
EARLIER = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
MODULE_TABLES = {"sprints", "tickets", "ticket_criteria", "ticket_links", "ticket_runs", "ticket_events"}


@pytest.fixture
def api(monkeypatch):
    """The real ORM, routes and migration (other unit tests leave a MagicMock in place of `db`)."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    for name in ("routers.tickets", "tickets_migrate"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import auth
    import db.models as models
    import deps
    import routers.tickets as routes
    import tickets_migrate as migration
    from aria_engine.tickets import catalog

    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", ADMIN_KEY)
    held = SimpleNamespace(auth=auth, models=models, routes=routes, migration=migration, catalog=catalog,
                           agent="aria", session=str(SESSION))

    async def caller(request):  # what a good signature proves, set by the test; the operator by the key
        return deps.VerifiedCaller(operator=auth.is_operator_request(request), agent=held.agent, session=held.session)

    monkeypatch.setattr(routes, "verified_caller", caller)
    return held


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None

    def scalar(self):
        return self.rows[0][0] if self.rows else None

    scalar_one_or_none = first

    def scalars(self):
        return self


class _Db:
    """Stands in for the session: a read is answered by the table it reads first; what is added is kept."""

    def __init__(self, **tables):
        self.tables, self.added, self.commits, self.sql = tables, [], 0, []

    async def execute(self, statement):
        sql = str(statement.compile(dialect=postgresql.dialect()))
        self.sql.append(sql)
        table = sql.split("FROM ", 1)[1].split()[0].split(".")[-1] + ("_joined" if " JOIN " in sql else "")
        rows = self.tables.get(table, [])
        rows = list(rows(sql) if callable(rows) else rows)
        return _Result([(len(rows),)] if sql.startswith("SELECT count(") else rows)

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        pass

    async def refresh(self, row):
        pass

    async def rollback(self):
        pass

    async def commit(self):
        self.commits += 1


def _client(api, db):
    async def session():
        yield db

    app = FastAPI()
    app.include_router(api.routes.router)
    app.dependency_overrides[api.routes.get_db] = session
    return TestClient(app)


def _ticket(api, **fields):
    values = {"id": uuid.uuid4(), "ticket_id": "goal-1", "kind": "goal", "origin": "legacy_goal", "state": "ready",
              "title": "Write the note", "status": "active", "private": False, "met_by_agent": False}
    return api.models.Ticket(**{**values, **fields})


# ── The catalog ──────────────────────────────────────────────────────────────

def test_the_catalog_names_only_what_it_declares_and_says_that_every_row_is_kept(api):
    known = api.catalog.load_catalog()

    assert api.catalog.problems() == []
    made = {model.__tablename__ for model in (api.models.Sprint, api.models.Ticket, api.models.TicketCriterion,
                                              api.models.TicketLink, api.models.TicketRun, api.models.TicketEvent)}
    assert made == MODULE_TABLES and known["retention"] == dict.fromkeys(MODULE_TABLES, "kept")
    assert list(known["states"]) == ["triage", "ready", "running", "review", "blocked", "done", "rejected", "archived"]
    assert {"legacy_goal", "legacy_proposal"} <= set(known["origins"])
    assert known["marks"]["verified"]["written_by"] == "server"
    assert known["attention"]["automatic_transition"] == "none"  # B-43
    # What the code names is in the catalog: the events it writes, the origins it gives, every goal status.
    source = (ROOT / "src/api/routers/tickets.py").read_text() + (ROOT / "src/api/tickets_migrate.py").read_text()
    assert set(re.findall(r'_event\(ticket, actor, "(\w+)"', source)) | {"migrated"} == set(known["events"])
    assert {api.routes._ORIGIN_OPERATOR, api.routes._ORIGIN_AGENT, api.routes._ORIGIN_API} <= set(known["origins"])
    goal_statuses = re.search(r"^GOAL_STATUSES = \((.*)\)$", (ROOT / "src/api/routers/goals.py").read_text(), re.M)
    assert set(re.findall(r'"(\w+)"', goal_statuses[1])) == set(known["status_words"]["goal"]["to_state"])


def test_the_moves_of_a_caller_keep_the_gates_of_the_goal_and_proposal_routes(api):
    moves = api.catalog.moves_for

    assert moves("goal", "blocked", "needs_operator", "agent") == []  # the hold gate: the operator resumes
    assert moves("goal", "blocked", "needs_operator", "operator") == ["triage", "ready", "done", "rejected"]
    assert moves("goal", "blocked", "depends_on", "agent") == ["triage", "ready", "done", "rejected"]
    assert moves("goal", "triage", None, "agent") == ["ready", "blocked", "done", "rejected"]  # no veto on her own work
    assert moves("proposal", "triage", None, "agent") == []  # the operator decides a proposal
    assert moves("proposal", "ready", None, "agent") == ["done"]  # an agent carries an approved one out
    assert moves("proposal", "triage", None, "operator") == ["ready", "blocked", "done", "rejected"]
    assert not api.catalog.may_claim("proposal", "triage", "agent") and api.catalog.may_claim("proposal", "ready", "agent")
    assert not api.catalog.may_claim("goal", "blocked", "operator") and api.catalog.may_claim("goal", "triage", "agent")


# ── The copy of one old row (B-35) ───────────────────────────────────────────

@pytest.mark.parametrize("status, column, state, block_kind, met", [
    ("completed", "done", "done", None, True),
    ("completed", "archived", "done", None, True),
    ("cancelled", "done", "rejected", None, False),
    ("active", "doing", "ready", None, False),
    ("pending", "backlog", "triage", None, False),
    ("pending", "on_hold", "blocked", "needs_operator", False),  # held by its column
    ("on_hold", "on_hold", "blocked", "needs_operator", False),
    ("paused", "todo", "blocked", "needs_operator", False),
    ("a word of her own", "todo", "triage", None, False),
    (None, None, "triage", None, False),
])
def test_a_copied_goal_keeps_its_status_and_her_mark_and_gains_the_mark_that_no_check_ran(api, status, column, state, block_kind, met):
    goal = {"id": uuid.uuid4(), "goal_id": "goal-7", "title": "t", "description": "d", "status": status, "priority": 1,
            "progress": 40, "board_column": column, "sprint": "sprint-7", "position": 3, "tags": ["a"],
            "created_at": EARLIER, "updated_at": EARLIER, "completed_at": EARLIER if met else None}

    ticket = api.migration.ticket_of("legacy_goal", goal, EARLIER + timedelta(days=1))

    assert {name: ticket[name] for name in goal if name != "goal_id"} == {k: v for k, v in goal.items() if k != "goal_id"}
    assert (ticket["ticket_id"], ticket["origin"], ticket["kind"]) == ("goal-7", "legacy_goal", "goal")
    assert (ticket["state"], ticket["block_kind"]) == (state, block_kind)
    assert (ticket["met_by_agent"], ticket["met_at"]) == (met, EARLIER if met else None)
    assert ticket["verified"] == "not_run_before_module" and ticket["details"] == {}
    assert set(ticket) <= set(api.models.Ticket.__table__.c.keys())


def test_a_copied_proposal_keeps_its_id_its_status_and_every_field_a_ticket_lacks(api):
    proposal = {"id": uuid.uuid4(), "title": "t", "description": "d", "category": "cron", "risk_level": "low",
                "file_path": "a.py", "current_code": "x = 1", "proposed_code": "x = 2", "rationale": "r",
                "status": "implemented", "reviewed_by": "operator", "reviewed_at": EARLIER, "decision_note": "yes",
                "outcome_by": "devops", "outcome_at": EARLIER + timedelta(hours=1), "outcome_note": "done", "created_at": EARLIER}

    ticket = api.migration.ticket_of("legacy_proposal", proposal, EARLIER + timedelta(days=1))

    assert (ticket["id"], ticket["ticket_id"], ticket["kind"]) == (proposal["id"], str(proposal["id"]), "proposal")
    assert (ticket["status"], ticket["state"], ticket["verified"]) == ("implemented", "done", "not_run_before_module")
    assert (ticket["met_by_agent"], ticket["met_by"], ticket["completed_at"]) == (True, "devops", proposal["outcome_at"])
    assert ticket["details"]["proposed_code"] == "x = 2" and ticket["details"]["reviewed_at"] == EARLIER.isoformat()
    assert set(ticket["details"]) == set(proposal) - {"id", "title", "description", "status", "created_at"}
    approved = api.migration.ticket_of("legacy_proposal", {**proposal, "status": "approved", "outcome_by": None}, EARLIER)
    assert (approved["state"], approved["met_by_agent"], approved["completed_at"]) == ("ready", False, None)


# ── The command: counts before and after, a dry run, a second run ────────────

class _Store:
    """Stands in for the database of the command: the old rows, and the ticket rows it holds once committed."""

    def __init__(self, goals, proposals):
        self.old = {"goals": goals, "improvement_proposals": proposals}
        self.tickets, self.events, self.sql, self.commits, self._begun = {}, set(), [], 0, None

    def __call__(self):
        return self

    async def __aenter__(self):
        self._begun = (copy.deepcopy(self.tickets), set(self.events))
        return self

    async def __aexit__(self, *exc):
        return False

    async def rollback(self):
        self.tickets, self.events = self._begun

    async def commit(self):
        self.commits += 1

    async def execute(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql, params = str(compiled), compiled.params
        self.sql.append(sql)
        table = sql.split("FROM " if sql.startswith("SELECT") else "INTO ", 1)[1].split()[0].split(".")[-1]
        if sql.startswith("INSERT"):
            rows = defaultdict(dict)
            for key, value in params.items():
                name, _, number = key.rpartition("_m")
                rows[int(number)][name] = value
            return self._insert(table, sql, list(rows.values()))
        if table == "tickets":
            mine = [t for t in self.tickets.values() if t["origin"] == params["origin_1"]]
            if "count(" in sql:
                return _Result(list(Counter(t["status"] for t in mine).items()))
            return _Result([(t["id"], t["updated_at"] > t["migrated_at"]) for t in mine])
        if "count(" in sql:
            return _Result(list(Counter(row["status"] for row in self.old[table]).items()))
        return SimpleNamespace(mappings=lambda: _Result(self.old[table]))

    def _insert(self, table, sql, rows):
        if table == "ticket_events":
            assert sql.rstrip().endswith("ON CONFLICT (id) DO NOTHING")
            self.events |= {row["id"] for row in rows}
            return _Result([])
        assert table == "tickets" and "ON CONFLICT (id) DO UPDATE SET" in sql
        assert sql.rstrip().endswith(
            "WHERE aria_data.tickets.origin = excluded.origin AND aria_data.tickets.updated_at <= aria_data.tickets.migrated_at")
        for row in rows:
            there = self.tickets.get(row["id"])
            if there is None:
                self.tickets[row["id"]] = dict(row)
            elif there["origin"] == row["origin"] and there["updated_at"] <= there["migrated_at"]:
                there.update({name: value for name, value in row.items() if name not in ("id", "ticket_id", "origin")})
        return _Result([])


def _old_rows():
    goals = [{"id": uuid.uuid4(), "goal_id": f"goal-{n}", "title": f"goal {n}", "status": status, "board_column": "todo",
              "created_at": EARLIER, "updated_at": EARLIER, "completed_at": EARLIER if status == "completed" else None}
             for n, status in enumerate(["completed", "completed", "active", "pending", "on_hold", "cancelled"])]
    proposals = [{"id": uuid.uuid4(), "title": f"proposal {n}", "description": "d", "status": status, "created_at": EARLIER}
                 for n, status in enumerate(["proposed", "approved", "rejected"])]
    return goals, proposals


def test_the_dry_run_prints_the_counts_before_and_after_and_writes_no_row(api):
    store = _Store(*_old_rows())

    equal, lines = asyncio.run(api.migration.migrate(dry_run=True, session_factory=store))

    report = "\n".join(lines)
    assert equal and (store.tickets, store.events, store.commits) == ({}, set(), 0)
    assert "aria_data.goals by status, and the tickets of origin legacy_goal" in report
    assert re.search(r"^  completed +2 +2$", report, re.M) and re.search(r"^  total +6 +6$", report, re.M)
    assert "  completed: 2 before, 2 after: equal" in lines
    assert re.search(r"^  proposed +1 +1$", report, re.M) and "6 new, 0 read again, 0 left as written by a ticket route" in report
    assert lines[-1] == "Dry run: rolled back. No row was written."


def test_the_copy_reads_the_old_tables_only_and_a_second_run_changes_nothing(api):
    goals, proposals = _old_rows()
    store = _Store(goals, proposals)

    assert asyncio.run(api.migration.migrate(dry_run=False, session_factory=store))[0] and store.commits == 1
    first = copy.deepcopy(store.tickets)
    assert set(first) == {row["id"] for row in goals + proposals} and len(store.events) == 9
    assert Counter(t["status"] for t in first.values() if t["origin"] == "legacy_goal") == Counter(g["status"] for g in goals)
    assert all(t["verified"] == "not_run_before_module" for t in first.values())
    old_tables = [sql for sql in store.sql if "aria_data.goals" in sql or "improvement_proposals" in sql]
    assert old_tables and all(sql.startswith("SELECT") for sql in old_tables)

    equal, lines = asyncio.run(api.migration.migrate(dry_run=False, session_factory=store))
    assert equal and "0 new, 6 read again, 0 left as written by a ticket route" in "\n".join(lines)
    same = lambda rows: {key: {k: v for k, v in row.items() if k != "migrated_at"} for key, row in rows.items()}
    assert same(store.tickets) == same(first) and len(store.events) == 9


def test_a_goal_that_changed_is_read_again_and_a_ticket_written_since_its_copy_is_left_and_reported(api):
    goals, proposals = _old_rows()
    store = _Store(goals, proposals)
    asyncio.run(api.migration.migrate(dry_run=False, session_factory=store))

    goals[2]["status"] = "completed"  # her goal routes went on writing the goal
    assert asyncio.run(api.migration.migrate(dry_run=False, session_factory=store))[0]
    assert (store.tickets[goals[2]["id"]]["status"], store.tickets[goals[2]["id"]]["state"]) == ("completed", "done")

    written = store.tickets[goals[3]["id"]]  # a ticket route wrote this row
    written.update(status="active", state="ready", updated_at=written["migrated_at"] + timedelta(seconds=1))
    before, commits = copy.deepcopy(store.tickets), store.commits
    equal, lines = asyncio.run(api.migration.migrate(dry_run=False, session_factory=store))
    assert not equal and store.commits == commits and store.tickets == before
    assert "1 left as written by a ticket route" in "\n".join(lines) and lines[-1].startswith("The counts are NOT equal: rolled back")


# ── The routes ───────────────────────────────────────────────────────────────

def test_no_body_writes_the_servers_mark(api):
    from pydantic import ValidationError
    from schemas import requests

    for body, field in ((requests.UpdateTicket, "verified"), (requests.CreateTicket, "verified"),
                        (requests.UpdateCriterion, "verified"), (requests.UpdateCriterion, "evidence"),
                        (requests.CreateTicket, "origin"), (requests.UpdateTicket, "state")):
        with pytest.raises(ValidationError):
            body(title="t", **{field: "passed"})
    ticket = _ticket(api, verified="not_run_before_module")
    http = _client(api, _Db(tickets=[ticket]))
    assert http.patch("/tickets/goal-1", json={"verified": "passed"}).status_code == 422
    assert http.patch("/tickets/goal-1", json={"met_by_agent": True, "rank": 2}).status_code == 200
    assert (ticket.met_by_agent, ticket.met_by, ticket.rank, ticket.priority) == (True, "aria", 2, None)  # B-32
    assert ticket.verified == "not_run_before_module"  # neither mark overwrites the other


def test_a_move_follows_the_catalog_and_the_agents_mark_is_hers(api):
    held = _ticket(api, state="blocked", block_kind="needs_operator", status="on_hold")
    db = _Db(tickets=[held])
    http = _client(api, db)

    refused = http.post("/tickets/goal-1/transitions", json={"to": "ready"})
    assert refused.status_code == 403 and "Only the operator" in refused.json()["detail"] and db.added == []
    assert http.post("/tickets/goal-1/transitions", json={"to": "ready"}, headers=OPERATOR).json()["status"] == "active"
    assert (held.state, held.block_kind, held.met_by_agent) == ("ready", None, False)
    assert http.post("/tickets/goal-1/transitions", json={"to": "running"}).status_code == 409  # only a run
    assert http.post("/tickets/goal-1/transitions", json={"to": "archived"}).status_code == 409  # not from ready
    assert http.post("/tickets/goal-1/transitions", json={"to": "blocked"}).status_code == 422  # names no block kind

    done = http.post("/tickets/goal-1/transitions", json={"to": "done", "reason": "the note is written"}).json()
    assert (done["state"], done["status"], done["met_by_agent"], done["met_by"], done["verified"]) == (
        "done", "completed", True, "aria", None)
    assert held.completed_at is not None and done["transitions"] == ["triage", "ready", "archived"]
    event = db.added[-1]
    assert (event.event, event.from_state, event.to_state, event.actor, event.session_id) == (
        "transition", "ready", "done", "aria", SESSION)

    proposal = _ticket(api, kind="proposal", state="triage", status="proposed")
    http = _client(api, _Db(tickets=[proposal]))
    assert http.post("/tickets/goal-1/transitions", json={"to": "ready"}).status_code == 403  # the operator decides
    assert http.post("/tickets/goal-1/transitions", json={"to": "ready"}, headers=OPERATOR).json()["status"] == "approved"


def test_a_specialists_second_claim_is_refused_and_names_the_ticket_it_holds(api):
    ticket, other = _ticket(api), _ticket(api, ticket_id="goal-2", title="The other note", state="running")
    run = api.models.TicketRun(id=uuid.uuid4(), ticket_id=other.id, agent_id="creator", session_id=SESSION,
                               specialist=True, started_at=EARLIER)
    db = _Db(tickets=[ticket], agent_state=[("aria",)], ticket_runs_joined=[(run, other)])
    api.agent = "creator"

    refused = _client(api, db).post("/tickets/goal-1/runs", json={})

    assert refused.status_code == 409 and db.added == [] and ticket.state == "ready"
    assert f'this session holds ticket goal-2 "The other note" (run {run.id}' in refused.json()["detail"]
    assert f"PATCH /tickets/goal-2/runs/{run.id}" in refused.json()["detail"]

    api.agent = "aria"  # the coordinator: her registry row names no parent
    db = _Db(tickets=[ticket], agent_state=[(None,)], ticket_runs_joined=[(run, other)])
    opened = _client(api, db).post("/tickets/goal-1/runs", json={})
    assert opened.status_code == 200 and opened.json()["ticket"]["state"] == "running"
    assert (opened.json()["run"]["specialist"], opened.json()["run"]["session_id"]) == (False, str(SESSION))
    assert _client(api, db).post("/tickets/goal-1/transitions", json={"to": "done"}).status_code == 409  # close the run

    taken = _Db(tickets=[_ticket(api)], agent_state=[(None,)], ticket_runs=[run])
    answer = _client(api, taken).post("/tickets/goal-1/runs", json={})
    assert answer.status_code == 409 and f"has an open run ({run.id}, agent creator" in answer.json()["detail"]
    assert _client(api, taken).post("/tickets/goal-1/runs", json={"agent_id": "devops"}).status_code == 422


def test_a_sprint_with_its_dates_and_a_sub_ticket_with_its_parent_are_stored(api):
    db = _Db()
    http = _client(api, db)
    body = {"name": "sprint-8", "starts_on": "2026-12-21", "ends_on": "2026-12-27", "capacity": 20}

    assert http.post("/tickets/sprints", json=body).json()["name"] == "sprint-8"
    sprint = db.added[0]
    assert (sprint.name, sprint.starts_on.isoformat(), sprint.ends_on.isoformat(), sprint.capacity) == (
        "sprint-8", "2026-12-21", "2026-12-27", 20)
    assert http.post("/tickets/sprints", json={**body, "ends_on": "2026-12-01"}).status_code == 422
    again = _client(api, _Db(sprints=[sprint])).post("/tickets/sprints", json=body)
    assert again.status_code == 409 and "A sprint named 'sprint-8' is there (2026-12-21 to 2026-12-27, capacity 20)" in again.json()["detail"]

    parent = _ticket(api)
    one_column = lambda sql: [(parent.id,)] if "," not in sql.split("FROM")[0] else [parent]
    db = _Db(tickets=one_column)
    made = _client(api, db).post("/tickets", json={"title": "A step of the note", "parent_id": "goal-1", "sprint": "sprint-8"})
    child = db.added[0]
    assert made.status_code == 200 and (child.parent_id, child.sprint, child.state, child.status, child.origin) == (
        parent.id, "sprint-8", "triage", "pending", "agent")
    assert _client(api, db).patch("/tickets/goal-1", json={"parent_id": "goal-1"}).status_code == 422  # not its own parent
    assert _client(api, _Db()).post("/tickets", json={"title": "t", "parent_id": "no-such-ticket"}).status_code == 422
    assert _client(api, _Db()).post("/tickets", json={"title": "t"}).json()["parent_id"] is None  # the link is optional


def test_a_run_names_its_model_by_an_id_of_the_model_catalog_only(api):
    from fastapi import HTTPException
    from aria_models.loader import load_catalog

    model_id = next(iter(load_catalog()["models"]))
    assert api.routes._catalog_model(model_id) == model_id and api.routes._catalog_model(None) is None
    with pytest.raises(HTTPException) as refused:
        api.routes._catalog_model("a-provider/a-model-that-is-not-in-the-catalog")
    assert refused.value.status_code == 422 and "aria_models/models.yaml" in refused.value.detail


def test_unfinished_runs_are_information_and_her_threshold_changes_no_state(api):
    ended = lambda sql: [("released", 2), ("failed", 1), ("finished", 4)] if "count(" in sql else []
    ticket = _ticket(api, attention_after_runs=3)

    summary = asyncio.run(api.routes._runs_summary(_Db(ticket_runs=ended), ticket))

    assert summary == {"open": None, "ended": 7, "unfinished": 3, "attention_after_runs": 3, "needs_attention": True}
    assert ticket.state == "ready"
    ticket.attention_after_runs = None
    assert asyncio.run(api.routes._runs_summary(_Db(ticket_runs=ended), ticket))["needs_attention"] is False


def test_a_private_ticket_is_kept_from_a_turn_of_an_isolated_agent_and_read_by_everyone_else(api):
    db = _Db(tickets=[_ticket(api, private=True, assigned_to="aria")])
    http = _client(api, db)

    assert http.get("/tickets/goal-1/packet", headers={"X-Aria-Caller-Session": str(SESSION)}).status_code == 404
    packet = http.get("/tickets/goal-1/packet")
    assert packet.status_code == 200 and packet.json()["note"] == api.routes.PACKET_NOTE
    http.get("/tickets", headers={"X-Aria-Caller-Session": str(SESSION)})
    assert all("private IS false" in sql for sql in db.sql[-2:])
    http.get("/tickets")
    assert not any("private IS false" in sql for sql in db.sql[-2:])
