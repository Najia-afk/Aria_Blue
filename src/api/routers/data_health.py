"""Data health (DA-9): one dated row a day with the row count of every store and the retrieval canary.

A task of the API writes the row of the (UTC) day the first time it looks and finds none. The
canary is the evaluation set of S-165 run on Aria's semantic search: its questions are embedded by
the local embedding model, no other model is called.

Clean-up of this store: writing a day's row deletes the rows older than DATA_HEALTH_KEEP_DAYS.
"""
import asyncio
import logging
import os
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Base, DataHealthDaily
from deps import get_db
from retrieval_eval import EVAL_SET_FILE, eval_set_path, evaluate_file, semantic_search

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Data health"])

DATA_HEALTH_INTERVAL_SECONDS = int(os.environ.get("DATA_HEALTH_INTERVAL_SECONDS", "3600"))
DATA_HEALTH_KEEP_DAYS = int(os.environ.get("DATA_HEALTH_KEEP_DAYS", "730"))
_MISSED_SHOWN = 50


async def store_counts(db) -> dict[str, int | None]:
    """Rows of every table the ORM declares, by ``schema.table``; None where the count failed."""
    counts: dict[str, int | None] = {}
    for table in Base.metadata.sorted_tables:
        try:
            counts[table.fullname] = (await db.execute(select(func.count()).select_from(table))).scalar()
        except Exception as exc:
            await db.rollback()
            logger.warning("Data health: %s was not counted (%s)", table.fullname, type(exc).__name__)
            counts[table.fullname] = None
    return counts


async def retrieval_canary(db) -> dict:
    """Recall at k of the semantic search on this instance's evaluation set, or why it was not measured."""
    try:
        report = await evaluate_file(eval_set_path(), lambda query, k: semantic_search(db, query, k))
    except FileNotFoundError:
        return {"measured": False, "reason": f"no evaluation set at aria_memories/{EVAL_SET_FILE}"}
    except (OSError, ValueError) as exc:
        why = exc if isinstance(exc, ValueError) else type(exc).__name__
        return {"measured": False, "reason": f"the evaluation set cannot be used: {why}"}
    canary = {key: report[key] for key in ("k", "queries", "not_run", "answered", "recall_at_k")}
    canary["measured"] = report["recall_at_k"] is not None
    # The questions that did not get all their rows, by the id the set gives them.
    canary["missed"] = [
        str(result["id"])[:80] for result in report["results"] if result.get("recall", 0.0) < 1.0
    ][:_MISSED_SHOWN]
    errors = [result["error"] for result in report["results"] if "error" in result]
    if errors:
        canary["reason"] = errors[0]
    return canary


async def write_data_health(day: date | None = None, sessions=None) -> dict:
    """Count the stores, run the canary and store the row of ``day`` (today, UTC). A second run replaces it."""
    if sessions is None:
        from db.session import AsyncSessionLocal as sessions
    day = day or datetime.now(timezone.utc).date()
    async with sessions() as db:
        counts = await store_counts(db)
        canary = await retrieval_canary(db)
    values = {"counts": counts, "canary": canary}
    async with sessions() as db:
        await db.execute(
            insert(DataHealthDaily).values(day=day, **values)
            .on_conflict_do_update(index_elements=[DataHealthDaily.day], set_={**values, "created_at": func.now()})
        )
        # The clean-up rule of this store.
        await db.execute(
            delete(DataHealthDaily).where(DataHealthDaily.day < day - timedelta(days=DATA_HEALTH_KEEP_DAYS))
        )
        await db.commit()
    return {"day": day.isoformat(), **values}


async def write_missing_day(sessions=None) -> bool:
    """Write today's row unless the day has one. True when a row was written."""
    if sessions is None:
        from db.session import AsyncSessionLocal as sessions
    today = datetime.now(timezone.utc).date()
    async with sessions() as db:
        there = (await db.execute(select(DataHealthDaily.day).where(DataHealthDaily.day == today))).scalar()
    if there is not None:
        return False
    await write_data_health(today, sessions)
    return True


async def data_health_loop(interval_seconds: int = DATA_HEALTH_INTERVAL_SECONDS) -> None:
    """Look every ``interval_seconds`` whether the day has its row and write it if not; 0 switches it off.

    Never at start-up: the first look is one interval after the API starts.
    """
    if interval_seconds <= 0:
        logger.warning("Data health is switched off: no daily row is written")
        return
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            if await write_missing_day():
                logger.info("Data health: the row of the day is written")
        except asyncio.CancelledError:
            break
        except Exception as exc:
            # The first line only: the lines after it can quote a stored value.
            logger.warning(
                "Data-health row not written, tried again at the next look: %s: %s",
                type(exc).__name__, str(exc).partition("\n")[0],
            )


def _row(row: DataHealthDaily) -> dict:
    return {
        "day": row.day.isoformat(),
        "counts": row.counts,
        "canary": row.canary,
        "written_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/data-health")
async def get_data_health(days: int = Query(7, ge=1, le=366), db: AsyncSession = Depends(get_db)):
    """The newest daily rows, newest first: rows per store and the retrieval canary."""
    rows = (
        await db.execute(select(DataHealthDaily).order_by(DataHealthDaily.day.desc()).limit(days))
    ).scalars().all()
    return {
        "rows": [_row(row) for row in rows],
        "kept_days": DATA_HEALTH_KEEP_DAYS,
        "evaluation_set": f"aria_memories/{EVAL_SET_FILE}",
    }


@router.post("/data-health/run")
async def run_data_health():
    """Write today's row now. It replaces the row the day already has."""
    return await write_data_health()
