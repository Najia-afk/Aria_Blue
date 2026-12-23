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
MODULE_TABLES = {"sprints", "tickets", "ticket_criteria", "ticket_links", "ticket_runs", "ticket_events", "ticket_queue",
                 "ticket_schedules",
                 "ticket_checks", "ticket_register"}


@pytest.fixture
def api(monkeypatch):
    """The real ORM, routes and migration (other unit tests leave a MagicMock in place of `db`)."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    for name in ("routers.tickets", "routers.ticket_checks", "ticket_evidence", "ticket_mirror", "ticket_steps", "tickets_migrate"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import auth
    import db.models as models
    import deps
    import routers.tickets as routes
    import routers.ticket_checks as checks
    import ticket_evidence as evidence
    import tickets_migrate as migration
    from aria_engine.tickets import catalog

    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", ADMIN_KEY)
    held = SimpleNamespace(auth=auth, models=models, routes=routes, migration=migration, catalog=catalog,
                           checks=checks, evidence=evidence,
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
                                              api.models.TicketLink, api.models.TicketRun, api.models.TicketEvent,
                                              api.models.TicketQueueEntry, api.models.TicketSchedule,
                                              api.models.TicketCheck, api.models.TicketRegisterEntry)}
    assert made == MODULE_TABLES and known["retention"] == dict.fromkeys(MODULE_TABLES, "kept")
    assert list(known["states"]) == ["triage", "ready", "running", "review", "blocked", "done", "rejected", "archived"]
    assert {"legacy_goal", "legacy_proposal"} <= set(known["origins"])
    assert known["marks"]["verified"]["written_by"] == "server"
    assert known["attention"]["automatic_transition"] == "none"  # B-43
    # What the code names is in the catalog: the events it writes, the origins it gives, every goal status.
    source = "".join((ROOT / "src/api" / name).read_text()
                     for name in ("routers/tickets.py", "routers/ticket_checks.py", "routers/ticket_queue.py",
                                  "routers/ticket_schedule.py", "routers/ticket_analysis.py", "tickets_migrate.py"))
    assert 'event="delegation_result"' in (ROOT / "src/api/delegation_wake.py").read_text()
    assert set(re.findall(r'_event\(ticket, actor, "(\w+)"', source)) | {"migrated", "deliverable", "delegation_result"} == set(known["events"])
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
        self.old = {"goals": goals, "improvement_proposals": proposals, "activity_log": []}  # S-15C reads a third table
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


def test_a_discovery_link_points_from_followup_to_source_and_duplicate_is_returned(api):
    followup, source = _ticket(api, ticket_id="follow-up"), _ticket(api, ticket_id="source")

    class LinkDb(_Db):
        async def execute(self, statement):
            compiled = statement.compile(dialect=postgresql.dialect())
            if "FROM aria_data.tickets " in str(compiled):
                requested = next(iter(compiled.params.values()))
                return _Result([ticket for ticket in (followup, source) if ticket.ticket_id == requested])
            return await super().execute(statement)

    db = LinkDb()
    http = _client(api, db)
    body = {"kind": "discovered_from", "target": "source"}
    first = http.post("/tickets/follow-up/links", json=body)
    assert first.status_code == 200
    link, event = db.added
    assert isinstance(link, api.models.TicketLink)
    assert (link.ticket_id, link.kind, link.target_id) == (followup.id, "discovered_from", source.id)
    assert (event.ticket_id, event.event, event.details) == (
        followup.id, "link_added", {"kind": "discovered_from", "target": "source"})

    db.tables["ticket_links"] = [link]
    again = http.post("/tickets/follow-up/links", json=body)
    assert again.status_code == 200 and again.json() == first.json()
    assert db.added == [link, event] and db.commits == 1


def test_link_route_refuses_unknown_kind_self_link_and_private_target(api, monkeypatch):
    from unittest.mock import AsyncMock

    followup, source = _ticket(api, ticket_id="follow-up"), _ticket(api, ticket_id="source", private=True)

    class LinkDb(_Db):
        async def execute(self, statement):
            compiled = statement.compile(dialect=postgresql.dialect())
            if "FROM aria_data.tickets " in str(compiled):
                requested = next(iter(compiled.params.values()))
                return _Result([ticket for ticket in (followup, source) if ticket.ticket_id == requested])
            return await super().execute(statement)

    monkeypatch.setattr(api.routes, "_private_kept_from", AsyncMock(return_value=True))
    db = LinkDb()
    http = _client(api, db)
    assert http.post("/tickets/follow-up/links", json={"kind": "unknown", "target": "source"}).status_code == 422
    assert http.post("/tickets/follow-up/links", json={"kind": "discovered_from", "target": "follow-up"}).status_code == 422
    assert http.post("/tickets/follow-up/links", json={"kind": "discovered_from", "target": "source"}).status_code == 404
    assert db.added == [] and db.commits == 0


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


def test_parent_filter_accepts_visible_human_ids_without_changing_uuid_privacy(api, monkeypatch):
    parent = _ticket(api, ticket_id="goal-parent")
    hidden = _ticket(api, ticket_id="goal-hidden", private=True)
    public_child = _ticket(api, ticket_id="T-public", parent_id=parent.id)
    private_child = _ticket(api, ticket_id="T-private", parent_id=parent.id, private=True)
    hidden_child = _ticket(api, ticket_id="T-hidden-parent", parent_id=hidden.id)
    grandchild = _ticket(api, ticket_id="T-grandchild", parent_id=public_child.id)
    rows = [parent, hidden, public_child, private_child, hidden_child, grandchild]

    class FilteredDb(_Db):
        async def execute(self, statement):
            compiled = statement.compile(dialect=postgresql.dialect())
            sql, params = str(compiled), compiled.params
            self.sql.append(sql)
            if "parent_id_1" not in params:
                return _Result([row for row in rows if row.ticket_id == params.get("ticket_id_1")])
            matching = [row for row in rows if row.parent_id == params["parent_id_1"]]
            if "private IS false" in sql:
                matching = [row for row in matching if not row.private]
            if sql.startswith("SELECT count("):
                return _Result([(len(matching),)])
            offset, limit = params["param_2"], params["param_1"]
            return _Result(matching[offset:offset + limit])

    async def isolated(request, db):
        return request.headers.get("X-Isolated") == "yes"

    monkeypatch.setattr(api.routes, "_private_kept_from", isolated)
    db, headers = FilteredDb(), {"X-Isolated": "yes"}
    http = _client(api, db)
    by_name = http.get("/tickets", params={"parent_id": parent.ticket_id}, headers=headers)
    by_uuid = http.get("/tickets", params={"parent_id": str(parent.id)}, headers=headers)
    assert by_name.status_code == by_uuid.status_code == 200
    assert by_name.json() == by_uuid.json()
    assert [row["ticket_id"] for row in by_name.json()["tickets"]] == ["T-public"]
    assert http.get("/tickets", params={"parent_id": "missing"}, headers=headers).status_code == 422
    assert http.get("/tickets", params={"parent_id": hidden.ticket_id}, headers=headers).json() == \
        http.get("/tickets", params={"parent_id": "missing"}, headers=headers).json()
    visible_by_uuid = http.get("/tickets", params={"parent_id": str(hidden.id)}, headers=headers).json()
    assert [row["ticket_id"] for row in visible_by_uuid["tickets"]] == ["T-hidden-parent"]
    assert http.get("/tickets", params={"parent_id": hidden.ticket_id}).json() == visible_by_uuid
    assert http.get("/tickets", params={"parent_id": str(uuid.uuid4())}, headers=headers).json()["total"] == 0
    all_children = http.get("/tickets", params={"parent_id": parent.ticket_id}).json()
    assert [row["ticket_id"] for row in all_children["tickets"]] == ["T-public", "T-private"]
    page = http.get("/tickets", params={"parent_id": parent.ticket_id, "limit": 1, "offset": 1}).json()
    assert (page["total"], page["limit"], page["offset"], page["tickets"][0]["ticket_id"]) == (2, 1, 1, "T-private")
    assert page == http.get("/tickets", params={"parent_id": str(parent.id), "limit": 1, "offset": 1}).json()
    assert db.commits == 0 and db.added == []


def test_ticket_list_orders_newest_before_priority_only_when_requested(api):
    db = _Db(tickets=[_ticket(api)])
    http = _client(api, db)

    assert http.get("/tickets").status_code == 200
    assert "ORDER BY aria_data.tickets.rank ASC NULLS LAST, aria_data.tickets.priority ASC, aria_data.tickets.created_at DESC" in db.sql[-1]
    assert http.get("/tickets?sort=newest&state=ready&limit=1&offset=1").status_code == 200
    assert "ORDER BY aria_data.tickets.created_at DESC, aria_data.tickets.id DESC" in db.sql[-1]
    assert "tickets.state =" in db.sql[-1] and "LIMIT" in db.sql[-1] and "OFFSET" in db.sql[-1]
    assert http.get("/tickets?sort=unknown").status_code == 422


# ── Evidence, checks, the register and proposals (S-222, S-224) ──────────────

def _both(api, db):
    async def session():
        yield db

    app = FastAPI()
    app.include_router(api.checks.router)  # first, as in main.py: /tickets/triage is no ticket id
    app.include_router(api.routes.router)
    app.dependency_overrides[api.routes.get_db] = session
    return TestClient(app)


def _of(db, model):
    return [row for row in db.added if isinstance(row, model)]


def _failed_check(api, ticket, **fields):
    values = {"id": uuid.uuid4(), "ticket_id": ticket.id, "kind": "artifact_exists", "params": {"path": "missing.md"},
              "result": "failed", "occasion": "asked", "created_at": EARLIER}
    return api.models.TicketCheck(**{**values, **fields})


@pytest.fixture
def memories(monkeypatch):
    """A directory that is there stands in for aria_memories: the catalog's own, which holds tickets.yaml."""
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(ROOT / "aria_engine/tickets"))


def test_the_evidence_router_is_included_first_and_its_tables_are_made_from_the_models(api):
    main = (ROOT / "src/api/main.py").read_text()
    assert main.index("include_router(ticket_checks_router") < main.index("include_router(tickets_router")
    for model in (api.models.TicketCheck, api.models.TicketRegisterEntry):  # ensure_schema() makes every table of the metadata
        assert api.models.Base.metadata.tables[f"aria_data.{model.__tablename__}"] is model.__table__
        assert {key.column.table.name for key in model.__table__.foreign_keys} <= MODULE_TABLES
    known = api.catalog.load_catalog()
    assert {api.evidence.ASKED, api.evidence.AT_CLOSE, api.evidence.DELIVERABLE} == set(known["check_occasions"])
    assert {api.evidence.EXACT, api.evidence.CHANGED} == set(known["register"]["matches"])
    # B-45: nothing in the module starts a program or runs text.
    source = "".join((ROOT / "src/api" / name).read_text()
                     for name in ("routers/tickets.py", "routers/ticket_checks.py", "ticket_evidence.py"))
    assert not re.search(r"subprocess|os\.system|\bexec\(|\beval\(|importlib|httpx|requests\.", source)


def test_a_check_is_one_of_a_closed_list_and_its_result_is_a_new_row_that_leaves_her_mark(api, memories):
    assert set(api.evidence._RUNNERS) == set(api.catalog.load_catalog()["checks"])  # the list is what the server runs
    ticket = _ticket(api, met_by_agent=True, met_by="aria")
    criterion = api.models.TicketCriterion(id=uuid.uuid4(), ticket_id=ticket.id, criterion="The note is there",
                                           met_by_agent=False)
    db = _Db(tickets=[ticket], ticket_criteria=[criterion])
    http = _both(api, db)
    ask = lambda **body: http.post("/tickets/goal-1/checks", json=body)

    for body in ({"check": "run_a_command", "params": {"command": "ls"}},
                 {"check": "artifact_exists", "params": {"path": "tickets.yaml", "mode": "r"}},
                 {"check": "artifact_exists", "params": {"path": "../catalog.py"}},
                 {"check": "api_route_served", "params": {"method": "TRACE", "path": "/tickets"}},
                 {"check": "api_route_served", "params": {"method": "GET", "path": "http://127.0.0.1:8000/tickets"}}):
        refused = ask(**body)
        assert refused.status_code == 422 and "Nothing was stored" in refused.json()["detail"], body
    assert "POST /tickets/checks/kinds" in ask(check="run_a_command").json()["detail"]  # she can propose a kind
    assert db.added == [] and db.commits == 0

    first = ask(check="artifact_exists", params={"path": "tickets.yaml"}).json()
    again = ask(check="artifact_exists", params={"path": "aria_memories/tickets.yaml"}).json()
    assert first["check"]["result"] == again["check"]["result"] == "passed" and first["check"]["id"] != again["check"]["id"]
    assert first["ticket"] == {"ticket_id": "goal-1", "met_by_agent": True, "verified": "passed"}
    missing = ask(check="artifact_exists", params={"path": "missing.md"}).json()
    assert (missing["check"]["result"], missing["check"]["agent_mark"]) == ("failed", True)
    assert len(_of(db, api.models.TicketCheck)) == 3  # each result is a new row
    assert (ticket.met_by_agent, ticket.met_by, ticket.verified) == (True, "aria", "failed")  # her mark is as it was

    held = ask(check="artifact_contains", params={"path": "tickets.yaml", "text": "schema_version"},
               criterion_id=str(criterion.id)).json()
    assert held["criterion"] == {"id": str(criterion.id), "met_by_agent": False, "verified": "passed"}
    assert "holds the text" in criterion.evidence and criterion.met_by is None
    assert ask(check="api_route_served", params={"method": "GET", "path": "/tickets/metadata"}).json()["check"]["result"] == "passed"
    assert ask(check="api_route_served", params={"method": "DELETE", "path": "/tickets/metadata"}).json()["check"]["result"] == "failed"
    ticket.created_at = datetime.now(timezone.utc) + timedelta(days=1)
    assert ask(check="artifact_written_since", params={"path": "tickets.yaml"}).json()["check"]["result"] == "failed"
    assert {event.event for event in _of(db, api.models.TicketEvent)} == {"check_run"}

    made = _Db()
    proposed = _both(api, made).post("/tickets/checks/kinds", json={"name": "tool_listed", "checks_what": "A tool is in a manifest"})
    assert proposed.status_code == 200 and (made.added[0].kind, made.added[0].state) == ("proposal", "triage")
    assert made.added[0].details == {"category": "check_kind"} and "tool_listed" not in api.catalog.load_catalog()["checks"]


def test_a_ticket_that_promises_a_live_change_and_holds_a_document_stays_not_verified_and_closes_all_the_same(api, memories):
    ticket = _ticket(api, kind="code")
    db = _Db(tickets=[ticket])
    http = _both(api, db)

    document = http.post("/tickets/goal-1/checks", json={"check": "artifact_exists", "params": {"path": "tickets.yaml"}})
    assert document.json()["check"]["result"] == "passed" and document.json()["ticket"]["verified"] == "not_verified"  # S-173
    db.tables["ticket_checks"] = _of(db, api.models.TicketCheck)
    closed = http.post("/tickets/goal-1/transitions", json={"to": "done"})
    answer = closed.json()
    assert closed.status_code == 200 and (answer["state"], answer["met_by_agent"], answer["verified"]) == ("done", True, "not_verified")
    assert (answer["checks"]["ran"], answer["checks"]["passed"]) == (1, 1) and "not_verified" in answer["checks"]["note"]
    events = [event.event for event in _of(db, api.models.TicketEvent)]
    assert events == ["check_run", "check_run", "transition"]  # the checks report before the close is stored

    live = _both(api, _Db(tickets=[_ticket(api, kind="code")])).post(
        "/tickets/goal-1/checks", json={"check": "api_route_served", "params": {"method": "GET", "path": "/tickets/metadata"}})
    assert live.json()["ticket"]["verified"] == "passed"

    own = _ticket(api)  # a check that fails is information: the close is hers
    db = _Db(tickets=[own], ticket_checks=[_failed_check(api, own)])
    answer = _both(api, db).post("/tickets/goal-1/transitions", json={"to": "done"}).json()
    assert (answer["state"], answer["met_by_agent"], answer["verified"], answer["checks"]["failed"]) == ("done", True, "failed", 1)
    assert _of(db, api.models.TicketCheck)[0].agent_mark is True  # counted as a disagreement of the two marks


def test_close_as_is_is_the_operators_and_only_on_a_claim_that_a_change_is_live(api, memories):
    move = lambda ticket, db=None, **kw: _both(api, db or _Db(tickets=[ticket])).post("/tickets/goal-1/transitions", **kw)
    goal, code = _ticket(api), _ticket(api, kind="code", met_by_agent=True, met_by="aria")

    assert move(code, json={"to": "done", "close_as": "as_is"}).status_code == 403
    refused = move(goal, json={"to": "done", "close_as": "as_is"}, headers=OPERATOR)
    assert refused.status_code == 422 and goal.state == "ready"  # B-31: not on a ticket that claims no live change
    assert move(goal, json={"to": "triage", "close_as": "met"}).status_code == 422

    disagreed = _failed_check(api, code, agent_mark=True)
    closed = move(code, _Db(tickets=[code], ticket_checks=[disagreed]),
                  json={"to": "done", "close_as": "as_is", "reason": "Seen running."}, headers=OPERATOR).json()
    assert (closed["state"], closed["details"]["closed_as"], closed["verified"]) == ("done", "as_is", "failed")
    assert (disagreed.settled_for, disagreed.settled_by, disagreed.result) == ("agent", api.auth.OPERATOR, "failed")

    own = _ticket(api, kind="code")
    spec = move(own, json={"to": "done", "close_as": "specified_not_live"}).json()
    assert (spec["state"], spec["met_by_agent"], spec["details"]["closed_as"], spec["verified"]) == (
        "done", False, "specified_not_live", "not_verified")


def test_the_ticket_routes_hold_the_deliverable_gate_of_the_goal_route(api, memories):
    ticket = _ticket(api)
    run = api.models.TicketRun(id=uuid.uuid4(), ticket_id=ticket.id, agent_id="aria", started_at=EARLIER)
    db = _Db(tickets=[ticket], ticket_runs=[run])
    http = _both(api, db)

    for method, path, body in (("post", "/tickets/goal-1/transitions", {"to": "done"}),
                               ("patch", "/tickets/goal-1", {"progress": 50}),
                               ("patch", f"/tickets/goal-1/runs/{run.id}", {"outcome": "finished"})):
        refused = getattr(http, method)(path, json={**body, "deliverable_path": "deliverables/not-written.md"})
        assert refused.status_code == 422, path
        assert "does not exist under aria_memories. Ticket not updated." in refused.json()["detail"]
    assert db.added == [] and db.commits == 0 and (ticket.state, ticket.progress, run.ended_at) == ("ready", None, None)
    alone = http.patch("/tickets/goal-1", json={"deliverable_path": "tickets.yaml"})
    assert alone.status_code == 422 and db.commits == 0
    assert "deliverable_path was checked and is not stored by itself" in alone.json()["detail"]

    db = _Db(tickets=[ticket], ticket_runs=[run])
    http = _both(api, db)
    moved = http.post("/tickets/goal-1/transitions", json={"to": "done", "deliverable_path": "aria_memories/tickets.yaml"}).json()
    assert moved["deliverable"]["path"] == "tickets.yaml" and moved["deliverable"]["size"] > 0 and moved["state"] == "done"
    assert [(row.kind, row.occasion, row.result) for row in _of(db, api.models.TicketCheck)] == [
        ("artifact_exists", "deliverable", "passed")]
    assert "deliverable" not in http.post("/tickets/goal-1/transitions", json={"to": "ready"}).json()  # none named: not checked
    edited = http.patch("/tickets/goal-1", json={"progress": 50, "deliverable_path": "tickets.yaml"}).json()
    assert edited["deliverable"]["path"] == "tickets.yaml" and ticket.progress == 50
    handed = http.patch(f"/tickets/goal-1/runs/{run.id}", json={"outcome": "finished", "deliverable_path": "tickets.yaml"}).json()
    assert handed["deliverable"]["path"] == "tickets.yaml" and handed["ticket"]["state"] == "review"


def test_only_an_operators_decision_enters_the_register_and_a_changed_idea_passes_and_is_flagged(api):
    Entry, title = api.models.TicketRegisterEntry, "Rewrite the heartbeat every cycle"
    own = _ticket(api, title=title)
    db = _Db(tickets=[own])
    assert _both(api, db).post("/tickets/goal-1/transitions", json={"to": "rejected"}).status_code == 200  # her own move
    assert _both(api, db).post("/tickets/goal-1/register", json={"reason": "Not again."}).status_code == 403
    assert _of(db, Entry) == []

    decided = _ticket(api, title=title)
    db = _Db(tickets=[decided])
    reason = "It is read every cycle on purpose."
    _both(api, db).post("/tickets/goal-1/transitions", json={"to": "rejected", "reason": reason}, headers=OPERATOR)
    (entry,) = _of(db, Entry)
    assert (entry.decision, entry.reason, entry.decided_by, entry.ticket_ref) == ("rejected", reason, api.auth.OPERATOR, "goal-1")
    assert entry.idea_hash == api.evidence.idea_hash("rewrite the HEARTBEAT,  every cycle!") != api.evidence.idea_hash(title + " twice")

    def create(new_title):
        made = _Db(ticket_register=[entry])
        return _both(api, made).post("/tickets", json={"title": new_title}), made.added[0]

    exact, stored = create("rewrite the HEARTBEAT,  every cycle!")
    assert exact.status_code == 200 and stored.state == "triage"  # the register informs: it refuses nothing
    assert (exact.json()["register"]["match"], exact.json()["register"]["reason"]) == ("exact", reason)
    assert stored.details == {"register": {"match": "exact", "entry_id": str(entry.id)}}
    changed, stored = create("Rewrite the heartbeat every second cycle")
    assert changed.status_code == 200 and stored.state == "triage"  # a changed idea passes
    assert changed.json()["register"]["match"] == "changed"  # and is flagged
    assert stored.details == {"register": {"match": "changed", "entry_id": str(entry.id)}}
    other, stored = create("Plan the garden beds")
    assert other.status_code == 200 and other.json()["register"] is None and stored.details is None

    alike = _ticket(api, ticket_id="goal-9", title="Rewrite the heartbeat every other cycle", state="blocked")
    hint = _both(api, _Db(tickets=[alike, _ticket(api)])).get("/tickets/similar", params={"title": title}).json()
    assert [row["ticket_id"] for row in hint["similar"]] == ["goal-9"] and hint["register"] is None
    listed = _both(api, _Db(ticket_register=[entry])).get("/tickets/register").json()
    assert [row["reason"] for row in listed["register"]] == [reason]


def test_a_proposal_ticket_keeps_the_decision_and_the_outcome_with_who_and_when(api):
    proposal = _ticket(api, kind="proposal", state="triage", status="proposed", details={"proposed_code": "x = 2"})
    db = _Db(tickets=[proposal])
    http = _both(api, db)
    move = lambda **kw: http.post("/tickets/goal-1/transitions", **kw)

    no_note = move(json={"to": "rejected"}, headers=OPERATOR)
    assert no_note.status_code == 422 and "needs a reason" in no_note.json()["detail"] and proposal.state == "triage"
    approved = move(json={"to": "ready", "reason": "Go ahead."}, headers=OPERATOR).json()["details"]
    assert (approved["decision_note"], approved["reviewed_by"], approved["proposed_code"]) == ("Go ahead.", api.auth.OPERATOR, "x = 2")
    assert datetime.fromisoformat(approved["reviewed_at"]) and approved["outcome_by"] is None
    assert move(json={"to": "done", "done_by": "devops"}).status_code == 422  # only the operator names another
    done = move(json={"to": "done", "reason": "Merged by hand."}).json()
    assert (done["status"], done["details"]["outcome_by"], done["details"]["outcome_note"]) == ("implemented", "aria", "Merged by hand.")
    assert done["details"]["decision_note"] == "Go ahead." and datetime.fromisoformat(done["details"]["outcome_at"])
    assert done["verified"] == "not_verified" and done["details"]["proposed_code"] == "x = 2"  # stored, never applied
    assert db.added[-1].details["written_back"] == ["outcome_at", "outcome_by", "outcome_note"]

    by_hand = _ticket(api, kind="proposal", state="ready", status="approved")
    named = _both(api, _Db(tickets=[by_hand])).post(
        "/tickets/goal-1/transitions", json={"to": "done", "done_by": "devops"}, headers=OPERATOR).json()
    assert named["details"]["outcome_by"] == "devops"

    create = lambda **body: _both(api, _Db()).post("/tickets", json={"title": "t", **body})
    assert create(kind="proposal", details={"file_path": "aria_mind/soul/values.md"}).status_code == 403  # the December gate
    assert create(kind="proposal", details={"risk_level": "low"}).json()["details"] == {"risk_level": "low"}
    assert create(details={"risk_level": "low"}).status_code == 422  # a goal keeps no such field


def test_one_list_holds_what_waits_for_the_operator(api):
    waiting = _ticket(api, ticket_id="p-1", kind="proposal", state="triage", status="proposed", created_at=EARLIER,
                      details={"risk_level": "low", "proposed_code": "x = 2"})
    parked = _ticket(api, state="blocked", block_kind="needs_operator", status="on_hold", created_at=EARLIER)
    db = _Db(tickets=[waiting, parked])

    answer = _both(api, db).get("/tickets/triage").json()

    assert answer["total"] == 2 and answer["by_kind"] == {"proposal": 1, "goal": 1}
    first, second = answer["waiting"]
    assert (first["ticket_id"], first["risk_level"], first["decisions"]) == ("p-1", "low", ["ready", "blocked", "done", "rejected"])
    assert second["decisions"] == ["triage", "ready", "done", "rejected"] and isinstance(first["age_days"], int)
    assert "proposed_code" not in first and "description" not in first
    where = " ".join(db.sql[-1].split("WHERE", 1)[1].split())
    assert "tickets.kind = " in where and "tickets.block_kind = " in where and " OR " in where
    assert db.added == [] and db.commits == 0  # the list decides nothing


def test_a_disagreement_of_the_two_marks_is_counted_for_whoever_was_right(api):
    ticket = _ticket(api, met_by_agent=True, met_by="aria")
    row = _failed_check(api, ticket, agent_mark=True)
    http = _both(api, _Db(tickets=[ticket], ticket_checks=[row]))

    assert http.patch(f"/tickets/goal-1/checks/{row.id}", json={"right": "agent"}).status_code == 403
    assert http.patch("/tickets/goal-1", json={"met_by_agent": False}).status_code == 200  # she takes her mark back
    assert (row.settled_for, row.settled_by, row.result) == ("check", "aria", "failed")
    settled = http.patch(f"/tickets/goal-1/checks/{row.id}", json={"right": "agent", "note": "The file was moved."}, headers=OPERATOR)
    assert settled.json()["settled_for"] == "agent" and row.result == "failed" and ticket.met_by_agent is False

    counted = _Db(ticket_checks=[("artifact_exists", "agent", 2), ("artifact_exists", None, 1), ("api_route_served", "check", 3)])
    score = _both(api, counted).get("/tickets/checks/score").json()
    assert (score["disagreements"], score["open"], score["right"]) == (6, 1, {"agent": 2, "check": 3})
    assert score["by_check"]["api_route_served"] == {"disagreements": 3, "open": 0, "right": {"agent": 0, "check": 3}}
