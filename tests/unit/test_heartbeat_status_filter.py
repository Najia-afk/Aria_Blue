"""S-183: GET /heartbeat answers the rows of the statuses asked for, newest first. No database."""
import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")

from sqlalchemy.dialects import postgresql  # noqa: E402


class _Session:
    """Keeps the statement it is asked and answers no row."""

    def __init__(self):
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))


@pytest.fixture
def sql(monkeypatch):
    """The SQL the route asks the database for, given its arguments."""
    # Other unit tests leave a MagicMock in place of the `db` package; the filter needs the real model.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models as models
    import routers.operations as operations_router

    monkeypatch.setattr(operations_router, "HeartbeatLog", models.HeartbeatLog)

    def asked(**arguments):
        db = _Session()
        assert asyncio.run(operations_router.get_heartbeats(db=db, **arguments)) == {"heartbeats": [], "count": 0}
        [statement] = db.statements
        return str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))

    return asked


def test_only_rows_of_the_statuses_asked_for_are_selected(sql):
    asked = sql(limit=20, status="error, skipped")
    assert "heartbeat_log.status IN ('error', 'skipped')" in asked
    assert "ORDER BY aria_data.heartbeat_log.created_at DESC" in asked and asked.rstrip().endswith("LIMIT 20")


def test_without_a_status_every_row_is_selected_as_before(sql):
    for arguments in ({"limit": 50}, {"limit": 50, "status": ""}, {"limit": 50, "status": " , "}):
        asked = sql(**arguments)
        assert "WHERE" not in asked and asked.rstrip().endswith("LIMIT 50")
