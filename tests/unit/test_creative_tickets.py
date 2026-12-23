"""S-15C: an experiment and a fact-check claim are tickets, written from the activity rows of their skill.

The real catalog, models, route, mapping and copy on a stand-in for the session: no database.
Every statement sent is compiled for PostgreSQL.
"""
import asyncio
import sys
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy.dialects import postgresql

ROOT = Path(__file__).resolve().parents[2]
EARLIER = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
EXPERIMENT, CLAIM = "activity_experiment", "activity_fact_check"


@pytest.fixture
def api(monkeypatch):
    """The real ORM, route, mapping and write-through (other unit tests leave a MagicMock in place of `db`)."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    for name in ("routers.activities", "routers.creative", "creative_tickets", "ticket_mirror", "ticket_steps", "tickets_migrate"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import creative_tickets as creative
    import db.models as models
    import routers.activities as activities
    import ticket_mirror as mirror
    import tickets_migrate as migration
    from aria_engine.tickets import catalog
    from schemas.requests import CreateActivity

    mirror.failures.clear()
    return SimpleNamespace(models=models, creative=creative, activities=activities, mirror=mirror, migration=migration,
                           catalog=catalog, body=CreateActivity)


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows

    def mappings(self):
        return self


class _Db:
    """Stands in for the session: a read is answered from the activity rows and the ticket rows it holds."""

    def __init__(self, activities=()):
        self.activities, self.ticket_rows, self.tickets = list(activities), [], {}
        self.added, self.sent, self.commits, self.rollbacks, self.broken = [], [], 0, 0, False

    def add(self, row):
        self.added.append(row)
        if type(row).__name__ == "Ticket":
            self.tickets[row.id] = row

    async def get(self, model, key):
        if self.broken:
            raise RuntimeError("the ticket table is away")
        return self.tickets.get(key)

    async def flush(self):
        pass

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1

    def begin_nested(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *error):
        return False

    def upserted(self, batch):
        there = {row["id"] for row in self.ticket_rows}
        self.ticket_rows += [dict(row) for row in batch if row["id"] not in there]

    async def execute(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        self.sent.append(sql)
        if not sql.startswith("SELECT"):
            return _Result([])
        if "FROM aria_data.activity_log" in sql:
            return _Result([row for row in self.activities if row["action"] in compiled.params["action_1"]])
        if "FROM aria_data.tickets" in sql:
            mine = [row for row in self.ticket_rows if row["origin"] == compiled.params["origin_1"]]
            if "count(" in sql:
                return _Result(list(Counter(row["status"] for row in mine).items()))
            if "updated_at >" in sql:
                return _Result([(row["id"], row["updated_at"] > row["migrated_at"]) for row in mine])
            return _Result(mine)
        return _Result([])


def _experiment(status="running", **more):
    return {"id": "1a2b3c4d", "name": "Shorter prompts", "hypothesis": "A shorter prompt costs less", "status": status, **more}


def _row(action, key, item, at=EARLIER):
    return {"id": uuid.uuid4(), "action": action, "details": {key: item}, "created_at": at}


def _post(api, db, action, skill, details):
    return asyncio.run(api.activities.create_activity(api.body(action=action, skill=skill, details=details), db))


def test_the_catalog_holds_the_kinds_and_the_words_the_skills_store(api):
    assert api.catalog.problems() == []
    state = api.catalog.state_of_status
    assert [state("experiment", word) for word in ("running", "completed")] == [("ready", None), ("done", None)]
    assert [state("fact_check", word) for word in ("unverified", "assessed")] == [("triage", None), ("done", None)]
    experiment = (ROOT / "aria_skills/experiment/__init__.py").read_text(encoding="utf-8")
    claims = (ROOT / "aria_skills/fact_check/__init__.py").read_text(encoding="utf-8")
    assert '"status": "running"' in experiment and 'exp["status"] = "completed"' in experiment
    assert '"status": "unverified"' in claims and 'claim["status"] = "assessed"' in claims
    read = api.creative.origins()
    assert set(read) == {EXPERIMENT, CLAIM}
    for how in read.values():  # the rows it reads are rows the creative page knows
        assert set(how["actions"]) <= set(api.activities.CREATIVE_DOMAIN_ACTION_TO_METHOD)


def test_a_ticket_is_read_from_the_activity_rows_of_its_item(api):
    rows = [_row("experiment_created", "experiment", _experiment()),
            _row("experiment_completed", "experiment", _experiment("completed", conclusion="It does"), EARLIER + timedelta(hours=1))]
    ticket = api.creative.ticket_of(EXPERIMENT, rows, NOW)
    assert (ticket["ticket_id"], ticket["kind"], ticket["origin"]) == ("experiment-1a2b3c4d", "experiment", EXPERIMENT)
    assert (ticket["state"], ticket["status"], ticket["met_by_agent"]) == ("done", "completed", True)
    assert (ticket["title"], ticket["description"]) == ("Shorter prompts", "A shorter prompt costs less")
    assert (ticket["created_at"], ticket["completed_at"]) == (EARLIER, EARLIER + timedelta(hours=1))
    assert ticket["details"]["conclusion"] == "It does" and "status" not in ticket["details"]
    assert ticket["details"]["activity_id"] == str(rows[-1]["id"])
    assert ticket["id"] == api.creative.ticket_of(EXPERIMENT, rows[:1], NOW)["id"]  # one item, one ticket
    assert api.models.Ticket(**ticket).state == "done"  # every name is a column of a ticket

    long = {"id": "9f8e7d6c", "text": "All of it. " * 40, "status": "unverified"}
    claim = api.creative.ticket_of(CLAIM, [_row("fact_check_claims_extracted", "claim", long)], NOW)
    assert (claim["state"], len(claim["title"]), claim["details"]["text"]) == ("triage", 255, long["text"])
    assert claim["completed_at"] is None and claim["description"] is None
    # A quick check is no work, an extraction that found nothing names no claim, and neither has a ticket.
    assert api.creative.item_of(CLAIM, "fact_check_quick_checked", {"claim": long}) is None
    assert api.creative.item_of(CLAIM, "fact_check_claims_extracted", {"claim": None, "claim_count": 0}) is None


def test_the_activity_route_writes_the_ticket_of_an_experiment(api):
    db = _Db()
    assert _post(api, db, "experiment_created", "experiment", {"experiment": _experiment()})["created"] is True
    activity, ticket, event = db.added
    assert [type(row).__name__ for row in db.added] == ["ActivityLog", "Ticket", "TicketEvent"]
    assert (ticket.state, ticket.status, event.event, event.to_state, db.commits) == ("ready", "running", "created", "ready", 1)

    _post(api, db, "experiment_completed", "experiment", {"experiment": _experiment("completed", conclusion="It does")})
    moved = db.added[-1]
    assert (ticket.state, ticket.status, ticket.met_by_agent) == ("done", "completed", True)
    assert (moved.event, moved.from_state, moved.to_state) == ("transition", "ready", "done")
    assert ticket.details["conclusion"] == "It does" and len(db.tickets) == 1

    _post(api, db, "brainstorm_idea_added", "brainstorm", {"idea": "A row that carries no work item"})
    assert len(db.tickets) == 1 and type(db.added[-1]).__name__ == "ActivityLog"


def test_a_ticket_that_a_ticket_route_wrote_keeps_its_title_and_follows_the_word(api):
    db = _Db()
    _post(api, db, "experiment_created", "experiment", {"experiment": _experiment()})
    ticket = db.added[1]
    ticket.title, ticket.updated_at = "Renamed on its ticket page", ticket.migrated_at + timedelta(seconds=5)
    _post(api, db, "experiment_completed", "experiment", {"experiment": _experiment("completed")})
    assert (ticket.title, ticket.state, ticket.status) == ("Renamed on its ticket page", "done", "completed")
    assert ticket.updated_at > ticket.migrated_at  # still a ticket that a ticket route wrote


def test_a_ticket_write_that_fails_does_not_stop_the_activity(api):
    db = _Db()
    db.broken = True
    assert _post(api, db, "experiment_created", "experiment", {"experiment": _experiment()})["created"] is True
    assert [type(row).__name__ for row in db.added] == ["ActivityLog"]
    assert (api.mirror.failures[EXPERIMENT], db.commits) == (1, 1)


def test_the_copy_and_the_comparison_cover_experiments_and_claims(api, monkeypatch):
    claim = {"id": "9f8e7d6c", "text": "Most of the cost is the prompt.", "status": "unverified"}
    db = _Db([_row("experiment_created", "experiment", _experiment()),
              _row("experiment_completed", "experiment", _experiment("completed"), EARLIER + timedelta(hours=1)),
              _row("fact_check_claims_extracted", "claim", claim),
              _row("skill.experiment.create_experiment", "args_preview", "a wrapper row carries no item")])
    upsert = api.migration.upsert
    monkeypatch.setattr(api.migration, "upsert", lambda batch: db.upserted(batch) or upsert(batch))

    equal, lines = asyncio.run(api.migration.compare(lambda: db))
    assert not equal and "  experiment-1a2b3c4d: ticket 'expected' | ticket 'missing'" in lines
    assert "aria_data.activity_log and the tickets of origin activity_fact_check: 1 items, 1 differ" in lines

    equal, lines = asyncio.run(api.migration.migrate(False, lambda: db))
    report = "\n".join(lines)
    assert equal and db.commits == 1 and "aria_data.activity_log by status, and the tickets of origin activity_experiment" in report
    assert "completed: 1 before, 1 after: equal" in report and "assessed: 0 before, 0 after: equal" in report
    assert {row["ticket_id"]: row["state"] for row in db.ticket_rows} == {"experiment-1a2b3c4d": "done", "fact_check-9f8e7d6c": "triage"}
    assert any("INSERT INTO aria_data.tickets" in sql and "ON CONFLICT (id) DO UPDATE" in sql for sql in db.sent)
    assert not any(sql.startswith(("DELETE", "UPDATE")) for sql in db.sent)  # the activity rows are only read

    equal, lines = asyncio.run(api.migration.compare(lambda: db))
    assert equal and lines[-1] == "Equal. Nothing was written."
    db.activities = []
    equal, lines = asyncio.run(api.migration.compare(lambda: db))
    assert not equal and "  fact_check-9f8e7d6c: its activity rows are gone and the ticket is not withdrawn" in lines


def test_the_page_reads_its_work_items_as_tickets_and_a_feed_row_names_its_ticket(api):
    import routers.creative as page

    ticket = api.models.Ticket(**api.creative.ticket_of(EXPERIMENT, [_row("experiment_created", "experiment", _experiment())], NOW))
    sent = []

    class _Reads:
        async def execute(self, statement):
            sent.append(str(statement.compile(dialect=postgresql.dialect())))
            return SimpleNamespace(all=lambda: [("experiment", "ready", 2), ("experiment", "done", 3)],
                                   scalars=lambda: SimpleNamespace(all=lambda: [ticket]))

    answer = asyncio.run(page.creative_work(limit=5, db=_Reads()))
    experiment, claims = answer["kinds"]
    assert (experiment["kind"], experiment["label"], experiment["open"], experiment["total"]) == ("experiment", "Experiment", 2, 5)
    assert (claims["kind"], claims["open"], claims["total"], claims["by_state"]) == ("fact_check", 0, 0, {})
    shown = answer["items"][0]
    assert (shown["ticket_id"], shown["state"], shown["title"], shown["updated_at"]) == (
        "experiment-1a2b3c4d", "ready", "Shorter prompts", EARLIER.isoformat())
    assert answer["states"]["ready"] == {"label": "Ready", "colour": "#58a6ff"} and answer["read_from"] == ["aria_data.activity_log"]
    assert len(sent) == 2 and all("aria_data.tickets.origin IN" in sql for sql in sent)

    named = api.creative.named_ticket
    assert named("experiment_completed", {"experiment": _experiment("completed")}) == "experiment-1a2b3c4d"
    assert named("brainstorm_idea_added", {"idea": "An idea for a goal", "goal_id": "goal-7"}) == "goal-7"
    assert named("brainstorm_idea_added", {"idea": "An idea that names none"}) is None
    merged = {"details": {"experiment": _experiment()}, "raw_actions": ["skill.experiment.create_experiment", "experiment_created"],
              "_richness": 3}
    assert api.activities._public_creative_activity_items([merged]) == [
        {"details": merged["details"], "raw_actions": merged["raw_actions"], "ticket_id": "experiment-1a2b3c4d"}]


def test_the_page_adds_no_innerhtml_and_works_out_no_figure_in_the_browser():
    page = (ROOT / "src/web/templates/creative_pulse.html").read_text(encoding="utf-8")
    assert page.count("innerHTML") == 0  # 15-U removed the three that were there: the page has none
    assert "/creative/work" in page and "NOT_AVAILABLE" in page and 'id="work-empty"' in page
    assert "creativeRecent.filter" not in page and "creativeTotal - creativeSuccess" not in page
    assert "overflow-wrap" in page  # long text stays in its card
