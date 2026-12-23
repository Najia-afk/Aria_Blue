"""S-15C: the creative rows of tests are exported whole, then removed; a dry run writes nothing.

The command runs against rows held in memory: every statement it sends is compiled for PostgreSQL
and answered from those rows. The export is caught before the disk: no file is written.
"""
import json
import sys
import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from sqlalchemy.dialects import postgresql

EARLIER = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
EXPERIMENT = "activity_experiment"


class _Store:
    """The activity rows, the tickets and the command's lock. ``session`` stands where AsyncSessionLocal stands."""

    def __init__(self, rows, tickets=()):
        self.rows, self.tickets, self.exported, self.added = list(rows), list(tickets), [], []
        self.sql, self.commits, self.lock_free = [], 0, True

    def session(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *error):
        return False

    def begin_nested(self):
        return self

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        pass

    async def rollback(self):
        pass

    async def commit(self):
        self.commits += 1

    def append(self, name, lines):
        self.exported += [(name, json.loads(line)) for line in lines]

    async def execute(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql, result = str(compiled), MagicMock()
        self.sql.append(sql)
        if "pg_try_advisory_xact_lock" in sql:
            result.scalar.return_value = self.lock_free
        elif sql.startswith("DELETE"):
            named = set(compiled.params["id_1"])
            assert {str(key) for key in named} <= {line["id"] for _, line in self.exported}  # written before it is deleted
            self.rows = [row for row in self.rows if row.id not in named]
            result.scalars.return_value.all.return_value = list(named)
        elif "FROM aria_data.activity_log" in sql:
            result.scalars.return_value.all.return_value = list(self.rows)
        else:
            assert "FROM aria_data.tickets" in sql
            result.scalars.return_value.first.return_value = self.tickets[0] if self.tickets else None
        return result


@pytest.fixture
def cc(monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    for name in ("creative_cleanup", "cleanup_commands", "creative_tickets", "ticket_mirror", "ticket_steps", "tickets_migrate",
                 "routers.activities"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import creative_cleanup
    return creative_cleanup


def _store(cc, monkeypatch):
    from db.models import ActivityLog, Ticket

    def row(action, skill, **details):
        return ActivityLog(id=uuid.uuid4(), action=action, skill=skill, details=details, success=True, created_at=EARLIER)

    audit = {"id": "0a0a0a0a", "name": "audit_test", "description": "Audit smoke test", "status": "running"}
    real = {"id": "1a2b3c4d", "name": "Shorter prompts", "hypothesis": "A shorter prompt costs less", "status": "running"}
    rows = [row("experiment_created", "experiment", experiment=audit, experiment_id="0a0a0a0a"),
            row("brainstorm_session_started", "brainstorm", topic="test ideas", session_id="s1"),
            row("community_member_tracked", "community", member_name="dup_test_41"),
            row("experiment_created", "experiment", experiment=real, experiment_id="1a2b3c4d"),
            row("brainstorm_idea_added", "brainstorm", idea="Test the idea of shorter prompts", session_id="s2")]
    first = {"id": rows[0].id, "action": rows[0].action, "details": rows[0].details, "created_at": EARLIER}
    ticket = Ticket(**cc.creative_tickets.ticket_of(EXPERIMENT, [first], EARLIER))
    store = _Store(rows, [ticket])
    monkeypatch.setattr("routers.working_memory._append_lines", store.append)
    return store, rows, ticket


def test_a_dry_run_lists_the_rows_of_tests_and_writes_nothing(cc, monkeypatch, capsys):
    store, rows, ticket = _store(cc, monkeypatch)
    assert cc.main(["--dry-run"], sessions=store.session) == 0
    said = capsys.readouterr().out
    assert "DRY RUN" in said and "rows written by a test: 3; brainstorm 1; community 1; experiment 1" in said
    assert "experiment.name = 'audit_test'" in said and "member_name = 'dup_test_41'" in said and "Shorter prompts" not in said
    assert "a run with --apply writes 3 rows to aria_memories/exports/creative/test-rows-" in said
    assert (store.rows, store.exported, store.commits, store.added, ticket.state) == (rows, [], 0, [], "ready")
    assert all(sql.startswith("SELECT") and "FOR UPDATE" not in sql for sql in store.sql)
    with pytest.raises(SystemExit):
        cc.main([], sessions=store.session)  # it does nothing without one of the two words


def test_apply_exports_each_row_whole_then_deletes_it_and_keeps_the_ticket(cc, monkeypatch, capsys):
    store, rows, ticket = _store(cc, monkeypatch)
    assert cc.main(["--apply"], sessions=store.session) == 0
    assert store.rows == rows[3:] and store.commits == 1
    assert {name for name, _ in store.exported} == {f"exports/creative/test-rows-{datetime.now(timezone.utc):%Y-%m-%d}.jsonl"}
    lines = [line for _, line in store.exported]
    assert [line["id"] for line in lines] == [str(row.id) for row in rows[:3]]
    assert lines[0]["details"] == rows[0].details and lines[0]["action"] == "experiment_created" and lines[0]["exported_at"]
    assert (lines[1]["reason"], lines[1]["recognised_by"]) == ("written by a test", "topic = 'test ideas'")
    # The ticket of the test's experiment is kept and withdrawn, with an event; no ticket statement deletes.
    assert ticket.state == "archived" and ticket.details["withdrawn"]["state"] == "ready" and ticket.status == "running"
    assert [event.event for event in store.added] == ["transition"]
    assert sum(sql.startswith("DELETE") for sql in store.sql) == 1 and "aria_data.activity_log" in next(
        sql for sql in store.sql if sql.startswith("DELETE"))
    assert "then deleted: 3 rows" in capsys.readouterr().out

    assert cc.main(["--apply"], sessions=store.session) == 0  # a second run finds nothing
    assert len(store.exported) == 3 and store.rows == rows[3:] and store.commits == 1


def test_apply_stops_when_another_run_holds_the_lock(cc, monkeypatch, capsys):
    store, rows, _ = _store(cc, monkeypatch)
    store.lock_free = False
    assert cc.main(["--apply"], sessions=store.session) == 1
    assert store.rows == rows and store.exported == [] and "holds the lock" in capsys.readouterr().out
