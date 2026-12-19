"""S-15K: each process keeps the counters of its memory cache in its own row, on a timer.

A stand-in for the session factory and for the cache: no database, no HTTP.
"""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from aria_engine import cache_snapshots, memory_cache

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def real_models(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models  # noqa: F401


class _Store:
    def __init__(self, away=False):
        self.added, self.updates, self.commits, self.away = [], [], 0, away

    def __call__(self):
        if self.away:
            raise RuntimeError("database away")
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def add(self, row):
        self.added.append(row)

    async def execute(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        self.updates.append((" ".join(str(compiled).split()), compiled.params))

    async def commit(self):
        self.commits += 1


def _counting(monkeypatch, hits=0, misses=0):
    stats = {"total_hits": hits, "total_misses": misses, "total_items": 2, "overall_hit_rate": 0.25,
             "started_at": "2026-12-19T13:03:00+00:00"}
    cache = SimpleNamespace(stats=stats, get_latency_stats=lambda: {}, get_vector_health=lambda: {},
                            get_timeseries=lambda last_n: [])
    monkeypatch.setattr(memory_cache, "get_memory_cache", lambda: cache)
    return stats


def test_a_process_writes_its_row_once_then_brings_it_up_to_date_only_when_the_counters_moved(monkeypatch):
    store = _Store()
    engine = cache_snapshots.CounterSnapshots(cache_snapshots.ENGINE, store)
    stats = _counting(monkeypatch)

    assert asyncio.run(engine.write_if_changed()) is False and store.commits == 0  # the cache was not read yet

    stats.update(total_hits=1, total_misses=3)
    assert asyncio.run(engine.write_if_changed()) is True
    (row,) = store.added
    assert (row.cache_type, row.total_hits, row.total_misses, row.details["process"]) == ("memory", 1, 3, "engine")
    assert row.details["cache_stats"]["started_at"] == "2026-12-19T13:03:00+00:00" and row.details["written_at"]

    assert asyncio.run(engine.write_if_changed()) is False and store.commits == 1  # nothing moved: nothing written

    stats.update(total_hits=2)
    assert asyncio.run(engine.write_if_changed()) is True
    assert len(store.added) == 1 and store.commits == 2  # the same row, no second one
    ((sql, params),) = store.updates
    assert sql.startswith("UPDATE aria_data.cache_metric_snapshots SET") and sql.endswith("WHERE aria_data.cache_metric_snapshots.id = %(id_1)s::UUID")
    assert params["id_1"] == row.id and params["total_hits"] == 2


def test_the_timer_goes_on_when_a_snapshot_cannot_be_written(monkeypatch, caplog):
    store = _Store(away=True)
    engine = cache_snapshots.CounterSnapshots(cache_snapshots.ENGINE, store)
    _counting(monkeypatch, hits=1, misses=1)

    async def two_periods():
        timer = asyncio.create_task(engine.run(interval=0.01))
        await asyncio.sleep(0.05)
        assert not timer.done()  # the failures did not end it
        store.away = False
        await asyncio.sleep(0.05)
        timer.cancel()

    with caplog.at_level("WARNING", logger="aria.engine.cache_snapshots"):
        asyncio.run(two_periods())
    assert "not kept: RuntimeError" in caplog.text
    assert len(store.added) == 1  # written as soon as the database answered


def test_the_engine_starts_the_timer_on_its_own_database_and_asks_nothing_of_the_api():
    entrypoint = (ROOT / "aria_engine/entrypoint.py").read_text()
    assert "cache_snapshots.CounterSnapshots(cache_snapshots.ENGINE, self._session_factory)" in entrypoint
    assert entrypoint.index("self._start_cache_snapshots()") < entrypoint.index("await self._shutdown_event.wait()")
    assert entrypoint.index("await self._stop_cache_snapshots()") < entrypoint.index("await self._db_engine.dispose()")
    module = (ROOT / "aria_engine/cache_snapshots.py").read_text()
    assert not any(word in module for word in ("httpx", "aiohttp", "api_client", "requests"))
