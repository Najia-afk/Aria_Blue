"""The counters of the memory cache, kept by the process that counts them (S-15K).

``aria_engine/memory_cache.py`` counts in the memory of one process. Each process that holds a
cache (the API, the engine) keeps its counters in aria_data.cache_metric_snapshots: one row per
start of the process, written the first time the counters moved and brought up to date on a timer,
only when they changed. The row names its process and holds the time its counters started.
GET /memory-cache/analytics reads these rows; a look at the page writes nothing.

Clean-up: none added. A process adds one row per start (the row the API wrote when it stopped,
before); the timer updates that row and adds no other.

The timer needs the database only, not the API. Nothing here stops a session: ``keep`` and
``run`` log a failure and go on.
"""
import asyncio
import logging
import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import update

logger = logging.getLogger("aria.engine.cache_snapshots")

MEMORY = "memory"  # cache_type of the rows of the memory cache
API = "api"        # the processes that hold a memory cache
ENGINE = "engine"
PROCESSES = (API, ENGINE)
# keys of ``details`` beside the counters; a row written before S-15K has neither: the API wrote it
PROCESS_KEY = "process"
WRITTEN_KEY = "written_at"
SNAPSHOT_INTERVAL_SECONDS = int(os.getenv("CACHE_SNAPSHOT_INTERVAL_SECONDS", "300"))


def counted(stats: dict | None) -> int:
    """Hits and misses together: 0 while a cache was not read yet."""
    stats = stats or {}
    return (stats.get("total_hits") or 0) + (stats.get("total_misses") or 0)


def snapshot_values(process: str, cache, stats: dict) -> dict:
    """The columns of a snapshot row for the counters of ``cache`` as they are now."""
    latency = cache.get_latency_stats()
    embedding = (latency or {}).get("embedding", {}).get("all", {})
    return {
        "total_hits": stats.get("total_hits", 0),
        "total_misses": stats.get("total_misses", 0),
        "total_items": stats.get("total_items", 0),
        "hit_rate": stats.get("overall_hit_rate", 0.0),
        "latency_p50": embedding.get("p50"),
        "latency_p95": embedding.get("p95"),
        "latency_p99": embedding.get("p99"),
        "details": {
            "cache_stats": stats,
            "latency_stats": latency,
            "vector_health": cache.get_vector_health(),
            "timeseries_tail": cache.get_timeseries(last_n=60),
            PROCESS_KEY: process,
            WRITTEN_KEY: datetime.now(timezone.utc).isoformat(),
        },
    }


class CounterSnapshots:
    """Keeps the counters of this process's memory cache in its row of the snapshot table."""

    def __init__(self, process: str, db_factory):
        self.process = process
        self._db_factory = db_factory
        self._row_id = None  # the row of this start, once written
        self._kept = None    # (hits, misses) of the last write

    async def write_if_changed(self) -> bool:
        """Write the counters when they moved since the last write; False when there was nothing to write."""
        from aria_engine import memory_cache

        cache = memory_cache.get_memory_cache()
        stats = cache.stats
        mark = (stats.get("total_hits", 0), stats.get("total_misses", 0))
        if counted(stats) == 0 or mark == self._kept:
            return False
        from db.models import CacheMetricSnapshot

        values = snapshot_values(self.process, cache, stats)
        row_id = self._row_id or uuid.uuid4()
        async with self._db_factory() as db:
            if self._row_id is None:
                db.add(CacheMetricSnapshot(id=row_id, cache_type=MEMORY, **values))
            else:
                await db.execute(update(CacheMetricSnapshot).where(CacheMetricSnapshot.id == row_id).values(**values))
            await db.commit()
        self._row_id, self._kept = row_id, mark
        return True

    async def keep(self) -> bool:
        """``write_if_changed`` that never raises: a snapshot that cannot be written is logged."""
        try:
            return await self.write_if_changed()
        except Exception as exc:
            logger.warning("Memory-cache counters of the %s process not kept: %s", self.process, type(exc).__name__)
            return False

    async def run(self, interval: float | None = None) -> None:
        """The timer. The cache is created here, so its counters start when the process does."""
        try:
            from aria_engine import memory_cache

            memory_cache.get_memory_cache()
        except Exception as exc:
            logger.warning("Memory cache not created at start (%s process): %s", self.process, type(exc).__name__)
        while True:
            await asyncio.sleep(interval or SNAPSHOT_INTERVAL_SECONDS)
            await self.keep()
