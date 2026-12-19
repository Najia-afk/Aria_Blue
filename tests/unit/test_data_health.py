"""DA-9: one data-health row a day: rows per store and the retrieval canary. Fake sessions: no database, no model."""
from __future__ import annotations

import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.dialects import postgresql

SYNTHETIC = Path(__file__).with_name("retrieval_eval_synthetic.json")
TABLE = "aria_data.data_health_daily"


@pytest.fixture
def health(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.delitem(sys.modules, "routers.data_health", raising=False)
    import routers.data_health as module
    return module


class _Session:
    """Records what it is sent. ``answers``: (text found in the SQL, the scalar or rows to answer, or an error to raise)."""

    def __init__(self, *answers):
        self.answers, self.sent, self.commits, self.rollbacks = answers, [], 0, 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement, params=None):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = " ".join(str(compiled).split())
        self.sent.append((sql, compiled.params))
        answer = next((value for marker, value in self.answers if marker in sql), 0)
        if isinstance(answer, Exception):
            raise answer
        result = MagicMock()
        result.scalar.return_value = answer
        result.scalars.return_value.all.return_value = answer if isinstance(answer, list) else []
        return result

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def test_every_store_of_the_orm_is_counted_and_a_count_that_failed_is_null(health):
    from db.models import Base

    session = _Session(
        ("FROM aria_data.semantic_memories", 37521), ("FROM aria_data.cache_metric_snapshots", RuntimeError("locked")),
    )
    counts = asyncio.run(health.store_counts(session))
    assert set(counts) == {table.fullname for table in Base.metadata.sorted_tables}
    assert counts["aria_data.semantic_memories"] == 37521 and counts[TABLE] == 0
    assert counts["aria_data.cache_metric_snapshots"] is None and session.rollbacks == 1


def test_the_canary_is_recall_on_the_evaluation_set_or_the_reason_it_was_not_measured(health, monkeypatch):
    monkeypatch.setattr(health, "eval_set_path", lambda: SYNTHETIC.with_name("no_such_set.json"))
    absent = asyncio.run(health.retrieval_canary(object()))
    assert absent == {"measured": False, "reason": f"no evaluation set at aria_memories/{health.EVAL_SET_FILE}"}

    async def only_the_quota_row(db, query, k):
        return [{"id": "m1"}] if "quota" in query else []

    monkeypatch.setattr(health, "eval_set_path", lambda: SYNTHETIC)
    monkeypatch.setattr(health, "semantic_search", only_the_quota_row)
    assert asyncio.run(health.retrieval_canary(object())) == {
        "measured": True, "k": 2, "queries": 4, "not_run": 0, "answered": 1, "recall_at_k": 0.25,
        "missed": ["souvenir", "two-rows", "missing"],
    }


def test_the_row_of_a_day_is_written_once_and_rows_past_the_kept_days_go(health, monkeypatch):
    monkeypatch.setattr(health, "store_counts", AsyncMock(return_value={"aria_data.memories": 3}))
    monkeypatch.setattr(health, "retrieval_canary", AsyncMock(return_value={"measured": False, "reason": "no set"}))
    opened = []

    def sessions():
        opened.append(_Session())
        return opened[-1]

    day = date(2026, 12, 19)
    written = asyncio.run(health.write_data_health(day, sessions))
    assert written == {"day": "2026-12-19", "counts": {"aria_data.memories": 3},
                       "canary": {"measured": False, "reason": "no set"}}
    reads, writes = opened
    assert reads.commits == 0 and writes.commits == 1
    (upsert, _), (clean_up, cut) = writes.sent
    assert upsert.startswith(f"INSERT INTO {TABLE} ") and "ON CONFLICT (day) DO UPDATE SET counts" in upsert
    assert clean_up.startswith(f"DELETE FROM {TABLE} WHERE {TABLE}.day < ")
    assert list(cut.values()) == [day - timedelta(days=health.DATA_HEALTH_KEEP_DAYS)]


def test_the_task_writes_only_when_the_day_has_no_row(health, monkeypatch):
    write = AsyncMock()
    monkeypatch.setattr(health, "write_data_health", write)
    assert asyncio.run(health.write_missing_day(lambda: _Session((f"FROM {TABLE}", date.today())))) is False
    write.assert_not_awaited()
    assert asyncio.run(health.write_missing_day(lambda: _Session((f"FROM {TABLE}", None)))) is True
    write.assert_awaited_once()


def test_the_table_is_in_the_schema_bootstrap_and_is_read_newest_first(health):
    from db.models import Base

    assert [column.name for column in Base.metadata.tables[TABLE].primary_key] == ["day"]
    row = SimpleNamespace(day=date(2026, 12, 19), counts={"aria_data.memories": 3}, canary={"measured": False},
                          created_at=None)
    session = _Session((f"FROM {TABLE}", [row]))
    answer = asyncio.run(health.get_data_health(days=7, db=session))
    assert answer["rows"] == [{"day": "2026-12-19", "counts": {"aria_data.memories": 3},
                               "canary": {"measured": False}, "written_at": None}]
    assert f"ORDER BY {TABLE}.day DESC" in session.sent[0][0]
    assert answer["kept_days"] == health.DATA_HEALTH_KEEP_DAYS


def test_the_tool_reads_the_rows():
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    client = AriaAPIClient(SkillConfig(name="api_client"))
    response = MagicMock()
    response.json.return_value = {"rows": []}
    client._request_with_retry = AsyncMock(return_value=response)
    answer = asyncio.run(client.get_data_health(days=3))
    assert answer.success and answer.data == {"rows": []}
    client._request_with_retry.assert_awaited_once_with("GET", "/data-health", params={"days": 3})
