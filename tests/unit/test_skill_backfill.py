"""The startup backfill copies activities only from the time before tool calls carried their agent."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "api"))

import startup_skill_backfill as backfill  # noqa: E402


class _Answer:
    def scalar(self):
        return 0


class _Connection:
    def __init__(self):
        self.calls = []

    async def execute(self, statement, values=None):
        self.calls.append((statement, values))
        return _Answer()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


class _Engine:
    def __init__(self):
        self.connection = _Connection()

    def begin(self):
        return self.connection


def test_an_activity_newer_than_the_bound_is_not_copied_as_a_tool_call(monkeypatch):
    engine = _Engine()
    monkeypatch.setattr(backfill, "async_engine", engine)
    assert asyncio.run(backfill.run_skill_invocation_backfill())["total"] == 0
    by_statement = {id(statement): values for statement, values in engine.connection.calls}
    assert by_statement[id(backfill._ACTIVITY_LOG_SQL)] == {"until": backfill.ACTIVITY_COPY_UNTIL}
    assert "created_at < :until" in str(backfill._ACTIVITY_LOG_SQL)
    assert backfill.ACTIVITY_COPY_UNTIL.tzinfo is not None
