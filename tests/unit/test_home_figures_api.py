"""15-H: GET /stats answers the cron runs of today by outcome and the size of the database.

The route is called over HTTP on a session that records what it is sent, in the form PostgreSQL
gets it: it only reads, and a source that fails leaves its own figure empty and no other.
"""
import sys
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

RUNS, SIZE = "GROUP BY", "pg_database_size"
COUNTED = [("success", 40), ("failed", 2), ("skipped", 3), ("open", 1)]
BYTES = 1288490188


class _Session:
    """Answers a SELECT by a text of its PostgreSQL form, or fails it; records what it is sent."""

    def __init__(self, failing=()):
        self.failing, self.sent, self.added, self.commits = failing, [], [], 0

    def begin_nested(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement, params=None):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = " ".join(str(compiled).split())
        self.sent.append((sql, compiled.params))
        if any(mark in sql for mark in self.failing):
            raise RuntimeError("the source does not answer")
        result = MagicMock()
        result.all.return_value = COUNTED if RUNS in sql else []
        result.scalar.return_value = BYTES if SIZE in sql else None
        return result

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        self.commits += 1


@pytest.fixture
def stats(monkeypatch):
    """GET /stats on the real models, read through the session it is given."""
    for name in list(sys.modules):  # other unit tests leave a MagicMock in place of the `db` package
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models as models
    from deps import get_db
    from routers import health

    for name in ("ActivityLog", "Thought", "Memory"):
        monkeypatch.setattr(health, name, getattr(models, name))

    def read(session):
        async def _db():
            yield session

        app = FastAPI()
        app.include_router(health.router)
        app.dependency_overrides[get_db] = _db
        answer = TestClient(app).get("/stats")
        assert answer.status_code == 200
        return answer.json()

    return read


def test_stats_counts_the_cron_runs_since_midnight_utc_by_outcome_and_reads_the_size_of_this_database(stats):
    session = _Session()
    answer = stats(session)
    midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    assert answer["cron_runs_today"] == {
        "since": midnight.isoformat(), "total": 46, "by_outcome": {"success": 40, "failed": 2, "skipped": 3, "open": 1}}
    assert answer["database_size_bytes"] == BYTES
    runs, params = next((sql, params) for sql, params in session.sent if RUNS in sql)
    assert runs.startswith("SELECT coalesce(") and ".kind = " in runs and ".started_at >= " in runs
    assert runs.endswith(".outcome") and "cron" in params.values() and midnight in params.values()
    # The size is read once, of the database the session is connected to.
    assert [sql for sql, _ in session.sent if SIZE in sql] == ["SELECT pg_database_size(current_database()) AS pg_database_size_1"]
    assert all(sql.startswith("SELECT ") for sql, _ in session.sent) and not session.added and not session.commits


@pytest.mark.parametrize("failing, empty, held", [
    (SIZE, "database_size_bytes", "cron_runs_today"), (RUNS, "cron_runs_today", "database_size_bytes")])
def test_a_source_that_fails_leaves_its_own_figure_empty_and_no_other(stats, failing, empty, held):
    answer = stats(_Session(failing=(failing,)))
    assert answer[empty] is None and answer[held] is not None
    assert answer["activities_count"] == 0 and answer["last_activity"] is None
