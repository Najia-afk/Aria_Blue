"""
Working Memory endpoints — persistent short-term memory that survives restarts.

Provides CRUD plus weighted-context retrieval and checkpoint/restore.
"""

import asyncio
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, delete, update, func
from sqlalchemy.ext.asyncio import AsyncSession

from config import WORKING_MEMORY_CHECKPOINTS_KEPT, WORKING_MEMORY_CLEANUP_INTERVAL_SECONDS
from db.models import WorkingMemory, WorkingMemoryCheckpoint
from db.session import AsyncSessionLocal
from deps import get_db
from pagination import paginate_query, build_paginated_response
from schemas.requests import CreateWorkingMemory, UpdateWorkingMemory

router = APIRouter(tags=["Working Memory"])
logger = logging.getLogger("aria.api.working_memory")

# S-158: one clean-up at a time holds this advisory lock for its transaction.
CLEANUP_LOCK = "aria.working_memory.cleanup"
# S-158: a row is appended to aria_memories/exports/working_memory/<reason>-<UTC day>.jsonl before
# it is deleted. "exports" is a category of the artifact routes, so the agent's read tool serves it.
EXPORT_FOLDER = ("exports", "working_memory")


def _not_expired_clause():
    # S-158: the TTL counts from the last write. A checkpoint is not a write and leaves updated_at.
    return (
        (WorkingMemory.ttl_hours.is_(None))
        | (
            func.coalesce(WorkingMemory.updated_at, WorkingMemory.created_at)
            + func.make_interval(0, 0, 0, 0, WorkingMemory.ttl_hours)
            > func.now()
        )
    )


async def _stamp_only_checkpoint(db: AsyncSession) -> str | None:
    """Id of the newest checkpoint when it is only a stamp on rows, else None.

    A checkpoint made before S-158 kept no copy: it is its id on the rows it covered. Ids sort by
    time (ckpt-<UTC time>-<random>), so the newest checkpoint is the greatest id among the stamps
    and the kept copies.
    """
    stamp = (await db.execute(select(func.max(WorkingMemory.checkpoint_id)))).scalar()
    copy = (await db.execute(select(func.max(WorkingMemoryCheckpoint.id)))).scalar()
    return stamp if stamp and (copy is None or stamp > copy) else None


async def _due_clause(db: AsyncSession):
    """Rows a clean-up removes: past their TTL, except the rows of a newest checkpoint without a copy."""
    stamp = await _stamp_only_checkpoint(db)
    due = ~_not_expired_clause()
    return due & WorkingMemory.checkpoint_id.is_distinct_from(stamp) if stamp else due


async def _cleanup_lock(db: AsyncSession) -> bool:
    """Take the clean-up lock until this transaction ends; False when another clean-up holds it."""
    taken = await db.execute(select(func.pg_try_advisory_xact_lock(func.hashtext(CLEANUP_LOCK))))
    return bool(taken.scalar())


async def _locked_rows(db: AsyncSession, statement) -> list:
    """The rows of a select, locked until this transaction ends, as the database holds them now.

    A row that another transaction is writing is left out: it stays for the next clean-up.
    """
    locked = statement.with_for_update(skip_locked=True).execution_options(populate_existing=True)
    return (await db.execute(locked)).scalars().all()


def _export_name(reason: str, now: datetime) -> str:
    """The export file of a reason and a UTC day, relative to aria_memories/."""
    return "/".join((*EXPORT_FOLDER, f"{reason}-{now:%Y-%m-%d}.jsonl"))


def _append_lines(name: str, lines: list[str]) -> None:
    """Append whole lines to an export file and force them to disk; raises when that fails."""
    from routers import artifacts

    target = artifacts._storage_root() / name
    if not artifacts._is_inside_root(target):
        raise OSError(f"the export file {name} resolves outside the storage root")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("ab+") as handle:
        if handle.tell():  # a line cut short by an earlier failure stays alone on its line
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) != b"\n":
                handle.write(b"\n")
        handle.write("".join(lines).encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())


async def _export_then_delete(db: AsyncSession, model, rows: list, reason: str, now: datetime) -> int:
    """Append each row, whole, to the day's export file of ``reason``; then delete exactly those rows.

    The only code that deletes a working-memory row or a checkpoint copy (S-158: no data is lost).
    ``rows`` are locked by this transaction (_locked_rows), so the row deleted is the row written.
    A file that cannot be written raises before any delete. Returns the number of lines written.
    """
    if not rows:
        return 0
    lines = [
        json.dumps({**row.to_dict(), "exported_at": now.isoformat(), "reason": reason}, default=str) + "\n"
        for row in rows
    ]
    _append_lines(_export_name(reason, now), lines)
    written = {row.id for row in rows}
    gone = await db.execute(
        delete(model).where(model.id.in_(written)).returning(model.id)
        .execution_options(synchronize_session=False)
    )
    if set(gone.scalars().all()) != written:
        raise RuntimeError("the rows deleted are not the rows exported: nothing is committed")
    return len(lines)


async def _export_or_refuse(db: AsyncSession, rows: list, reason: str) -> int:
    """_export_then_delete for a route: a file that cannot be written is answered, not raised."""
    try:
        return await _export_then_delete(db, WorkingMemory, rows, reason, datetime.now(timezone.utc))
    except OSError as exc:
        logger.error("Working-memory export failed, nothing deleted: %s", exc)
        raise HTTPException(
            status_code=500,
            detail=f"Nothing was deleted: the export file could not be written ({type(exc).__name__}).",
        )


async def purge_expired_working_memory() -> int | None:
    """Export, then delete, the rows past their TTL: the periodic clean-up of the API (S-158).

    Returns the number of rows removed, which is the number of lines written, or None when
    another clean-up holds the lock and this run is skipped. Checkpoint copies beyond the newest
    WORKING_MEMORY_CHECKPOINTS_KEPT leave in the same run, the same way.
    """
    now = datetime.now(timezone.utc)
    async with AsyncSessionLocal() as db:
        if not await _cleanup_lock(db):
            logger.info("Working-memory clean-up skipped: another clean-up holds the lock")
            return None
        rows = await _locked_rows(db, select(WorkingMemory).where(await _due_clause(db)))
        removed = await _export_then_delete(db, WorkingMemory, rows, "expired", now)
        newest = (
            select(WorkingMemoryCheckpoint.id)
            .order_by(WorkingMemoryCheckpoint.id.desc())
            .limit(WORKING_MEMORY_CHECKPOINTS_KEPT)
        )
        copies = await _locked_rows(
            db, select(WorkingMemoryCheckpoint).where(WorkingMemoryCheckpoint.id.notin_(newest))
        )
        pruned = await _export_then_delete(db, WorkingMemoryCheckpoint, copies, "checkpoint", now)
        await db.commit()
    if removed:
        logger.info(
            "Working-memory clean-up: exported and deleted %d rows past their TTL (%s)",
            removed, _export_name("expired", now),
        )
    if pruned:
        logger.info(
            "Working-memory clean-up: exported and deleted %d checkpoint copies beyond the newest %d (%s)",
            pruned, WORKING_MEMORY_CHECKPOINTS_KEPT, _export_name("checkpoint", now),
        )
    return removed


async def working_memory_cleanup_loop(interval_seconds: int = WORKING_MEMORY_CLEANUP_INTERVAL_SECONDS) -> None:
    """Run the clean-up every ``interval_seconds``; 0 switches it off.

    Never at start-up: the first run is one interval after the API starts, so the figures of
    "before" can still be read after a restart.
    """
    if interval_seconds <= 0:
        logger.warning("Working-memory clean-up is switched off: nothing is exported or deleted")
        return
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            await purge_expired_working_memory()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            # The first line only: the lines after it can quote a stored value.
            logger.warning(
                "Working-memory clean-up failed, the rows stay for the next run: %s: %s",
                type(exc).__name__, str(exc).partition("\n")[0],
            )


class CleanupRequest(BaseModel):
    category: str | None = None
    source: str | None = None
    delete_expired: bool = True
    dry_run: bool = False


# ── List / Filter ────────────────────────────────────────────────────────────

@router.get("/working-memory")
async def list_working_memory(
    page: int = 1,
    category: str = None,
    key: str = None,
    limit: int = 25,
    include_expired: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """List working memory items with optional category/key filters.

    Items past their TTL are left out unless ``include_expired`` is true (S-158).
    """
    base = select(WorkingMemory).order_by(WorkingMemory.created_at.desc())
    if not include_expired:
        base = base.where(_not_expired_clause())
    if category:
        base = base.where(WorkingMemory.category == category)
    if key:
        base = base.where(WorkingMemory.key == key)

    count_stmt = select(func.count()).select_from(base.subquery())
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt, _ = paginate_query(base, page, limit)
    rows = (await db.execute(stmt)).scalars().all()
    items = [r.to_dict() for r in rows]
    return build_paginated_response(items, total, page, limit)


# ── Weighted Context Retrieval ───────────────────────────────────────────────

async def _record_context_access(ids: list, when: datetime) -> None:
    """The access record of one context read: one statement, after the answer, in its own transaction (S-181a)."""
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(WorkingMemory).where(WorkingMemory.id.in_(ids))
                .values(access_count=func.coalesce(WorkingMemory.access_count, 0) + 1, accessed_at=when)
                .execution_options(synchronize_session=False)
            )
            await db.commit()
    except Exception as exc:
        logger.warning("Access record of a context read not written (%d rows): %s", len(ids), type(exc).__name__)


@router.get("/working-memory/context")
async def get_working_memory_context(
    limit: int = 20,
    weight_recency: float = 0.4,
    weight_importance: float = 0.4,
    weight_access: float = 0.2,
    touch_access: bool = False,
    category: str = None,
    background_tasks: BackgroundTasks = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieve working memory ranked by weighted relevance.

    relevance = (weight_recency * recency_score)
              + (weight_importance * importance)
              + (weight_access * access_score)

    where:
            recency_score = 1.0 / (1.0 + hours_since_updated)
      access_score  = min(1.0, access_count / 10)

    The read writes nothing (S-181a). With ``touch_access=true`` this route records the access:
    after the answer, one statement adds 1 to ``access_count`` and sets ``accessed_at`` on the
    rows returned, and the answer shows both as recorded. The access share of the ranking reads
    that count, so a caller whose reads should count asks for the record.
    """
    stmt = select(WorkingMemory)
    if category:
        stmt = stmt.where(WorkingMemory.category == category)
    # Exclude expired TTL items
    stmt = stmt.where(_not_expired_clause())
    # Cap SQL results to avoid loading entire table into memory
    stmt = stmt.order_by(WorkingMemory.importance.desc()).limit(200)
    result = await db.execute(stmt)
    rows = result.scalars().all()

    now = datetime.now(timezone.utc)
    scored = []
    for row in rows:
        updated = row.updated_at or row.created_at
        if updated.tzinfo is None:
            from datetime import timezone as tz
            updated = updated.replace(tzinfo=tz.utc)
        hours_since = max((now - updated).total_seconds() / 3600.0, 0.0)
        recency_score = 1.0 / (1.0 + hours_since)
        access_score = min(1.0, (row.access_count or 0) / 10.0)
        importance = row.importance if row.importance is not None else 0.5

        relevance = (
            weight_recency * recency_score
            + weight_importance * importance
            + weight_access * access_score
        )
        scored.append((relevance, row))

    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:limit]

    # Record the access only for a caller that asks, and only after the answer.
    # UI polling leaves touch_access false, so it does not distort relevance.
    record = bool(touch_access and top and background_tasks is not None)
    if record:
        background_tasks.add_task(_record_context_access, [row.id for _, row in top], now)

    def counted(row) -> dict:
        # The two columns as the record leaves them: the answer this route gave when it wrote first.
        return {"access_count": (row.access_count or 0) + 1, "accessed_at": now.isoformat()} if record else {}

    return {
        "context": [
            {**r.to_dict(), **counted(r), "relevance": round(score, 4)}
            for score, r in top
        ],
        "count": len(top),
    }


# ── Store ────────────────────────────────────────────────────────────────────

@router.post("/working-memory")
async def store_working_memory(
    body: CreateWorkingMemory,
    db: AsyncSession = Depends(get_db),
):
    """Store or upsert a working memory item."""
    key = body.key
    value = body.value
    category = body.category
    importance = body.importance
    ttl_hours = body.ttl_hours
    source = body.source

    if not key:
        raise HTTPException(status_code=400, detail="key is required")

    # Upsert by (category, key)
    result = await db.execute(
        select(WorkingMemory).where(
            WorkingMemory.category == category,
            WorkingMemory.key == key,
        )
    )
    existing = result.scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing:
        existing.value = value
        existing.importance = importance
        existing.ttl_hours = ttl_hours
        existing.source = source
        existing.updated_at = now
        existing.access_count = (existing.access_count or 0) + 1
        existing.accessed_at = now
        await db.commit()
        return {"id": str(existing.id), "key": key, "upserted": True}

    item = WorkingMemory(
        category=category,
        key=key,
        value=value,
        importance=importance,
        ttl_hours=ttl_hours,
        source=source,
        accessed_at=now,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return {"id": str(item.id), "key": key, "upserted": True}


# ── Update ───────────────────────────────────────────────────────────────────

@router.patch("/working-memory/{item_id}")
async def update_working_memory(
    item_id: str,
    body: UpdateWorkingMemory,
    db: AsyncSession = Depends(get_db),
):
    """Partial update of a working memory item (value, importance)."""
    try:
        uid = uuid.UUID(item_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid UUID")

    result = await db.execute(
        select(WorkingMemory).where(WorkingMemory.id == uid)
    )
    item = result.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Working memory item not found")

    if body.value is not None:
        item.value = body.value
    if body.importance is not None:
        item.importance = body.importance
    item.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return item.to_dict()


# ── Delete ───────────────────────────────────────────────────────────────────

@router.delete("/working-memory/{item_id}")
async def delete_working_memory(
    item_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Remove a working memory item."""
    try:
        uid = uuid.UUID(item_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid UUID")

    # The row is locked from here to the commit: a clean-up that holds it is waited for.
    result = await db.execute(
        select(WorkingMemory).where(WorkingMemory.id == uid).with_for_update()
    )
    item = result.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Working memory item not found")

    await _export_or_refuse(db, [item], "forgotten")
    await db.commit()
    return {"deleted": True, "id": item_id}


# ── Checkpoint ───────────────────────────────────────────────────────────────

@router.post("/working-memory/checkpoint")
async def create_checkpoint(
    db: AsyncSession = Depends(get_db),
):
    """
    Snapshot the current working memory state.
    Stamps every live item with a checkpoint_id and keeps a copy of their values.
    """
    now = datetime.now(timezone.utc)
    checkpoint_id = f"ckpt-{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}"

    result = await db.execute(select(WorkingMemory).where(_not_expired_clause()))
    rows = result.scalars().all()
    for row in rows:
        row.checkpoint_id = checkpoint_id
    # S-158: the copy keeps the values. updated_at is the last write, and a checkpoint is not one.
    db.add(WorkingMemoryCheckpoint(id=checkpoint_id, created_at=now, rows=[row.to_dict() for row in rows]))
    await db.commit()

    return {
        "checkpoint_id": checkpoint_id,
        "items_checkpointed": len(rows),
        "created_at": now.isoformat(),
    }


@router.get("/working-memory/checkpoint")
async def get_latest_checkpoint(
    db: AsyncSession = Depends(get_db),
):
    """Retrieve the latest checkpoint with the values it was taken with."""
    latest_id = await _stamp_only_checkpoint(db)
    if latest_id is None:
        newest = select(WorkingMemoryCheckpoint).order_by(WorkingMemoryCheckpoint.id.desc()).limit(1)
        copy = (await db.execute(newest)).scalar_one_or_none()
        if copy is not None:
            return {"checkpoint_id": copy.id, "items": copy.rows, "count": len(copy.rows)}

    if not latest_id:
        return {"checkpoint_id": None, "items": [], "count": 0}

    # A checkpoint made before S-158 has no copy: it is the stamp on its rows, as they are now.
    stmt = select(WorkingMemory).where(WorkingMemory.checkpoint_id == latest_id)
    result = await db.execute(stmt)
    rows = result.scalars().all()

    return {
        "checkpoint_id": latest_id,
        "items": [r.to_dict() for r in rows],
        "count": len(rows),
    }


@router.get("/working-memory/stats")
async def get_working_memory_stats(db: AsyncSession = Depends(get_db)):
    """Reliable aggregate stats across all working memory rows."""
    total = (await db.execute(select(func.count()).select_from(WorkingMemory))).scalar() or 0

    category_rows = (
        await db.execute(
            select(WorkingMemory.category, func.count().label("count"))
            .group_by(WorkingMemory.category)
            .order_by(func.count().desc())
        )
    ).all()

    avg_importance = (
        await db.execute(select(func.avg(WorkingMemory.importance)))
    ).scalar()
    avg_importance = float(avg_importance) if avg_importance is not None else 0.0

    checkpoint_count = (
        await db.execute(
            select(func.count(func.distinct(WorkingMemory.checkpoint_id)))
            .where(WorkingMemory.checkpoint_id.isnot(None))
        )
    ).scalar() or 0

    expired_count = (
        await db.execute(
            select(func.count())
            .select_from(WorkingMemory)
            .where(~_not_expired_clause())
        )
    ).scalar() or 0

    return {
        "total_items": total,
        "categories": len(category_rows),
        "avg_importance": round(avg_importance, 2),
        "checkpoint_count": checkpoint_count,
        "expired_count": expired_count,
        "by_category": [
            {"category": row[0], "count": row[1]}
            for row in category_rows
        ],
    }


@router.get("/working-memory/file-snapshot")
async def get_working_memory_file_snapshot():
    """Read file-based working memory snapshot from aria_memories/memory/context.json."""
    here = Path(__file__).resolve()
    canonical_candidates: list[Path] = []
    legacy_candidates: list[Path] = []

    for parent in [here.parent, *here.parents, Path.cwd()]:
        canonical_candidates.append(parent / "aria_memories" / "memory" / "context.json")
        legacy_candidates.append(
            parent / "aria_mind" / "skills" / "aria_memories" / "memory" / "context.json"
        )

    def _dedupe(paths: list[Path]) -> list[Path]:
        out: list[Path] = []
        seen: set[str] = set()
        for cand in paths:
            key = str(cand.resolve()) if cand.exists() else str(cand)
            if key in seen:
                continue
            seen.add(key)
            out.append(cand)
        return out

    canonical_candidates = _dedupe(canonical_candidates)
    legacy_candidates = _dedupe(legacy_candidates)

    canonical_existing = [cand for cand in canonical_candidates if cand.exists()]
    legacy_existing = [cand for cand in legacy_candidates if cand.exists()]

    candidates_to_read = canonical_existing if canonical_existing else legacy_existing
    path_mode = "canonical" if canonical_existing else ("legacy-fallback" if legacy_existing else "missing")

    if not candidates_to_read:
        seed_path = canonical_candidates[0] if canonical_candidates else Path("aria_memories/memory/context.json")
        return {
            "exists": False,
            "path": str(seed_path),
            "sources": [],
            "path_mode": path_mode,
            "snapshot": None,
        }

    unique_candidates: list[Path] = candidates_to_read
    seen: set[str] = set()

    picked_path = None
    picked_payload = None
    picked_last_updated = None
    source_meta = []

    try:
        for cand in unique_candidates:
            raw = cand.read_text(encoding="utf-8")
            payload = json.loads(raw) if raw.strip() else {}
            last_updated = payload.get("last_updated") if isinstance(payload, dict) else None

            source_meta.append(
                {
                    "path": str(cand),
                    "last_updated": last_updated,
                    "size_bytes": cand.stat().st_size,
                }
            )

            if picked_path is None:
                picked_path = cand
                picked_payload = payload
                picked_last_updated = last_updated
                continue

            if isinstance(last_updated, str) and isinstance(picked_last_updated, str):
                if last_updated > picked_last_updated:
                    picked_path = cand
                    picked_payload = payload
                    picked_last_updated = last_updated
            elif isinstance(last_updated, str) and not isinstance(picked_last_updated, str):
                picked_path = cand
                picked_payload = payload
                picked_last_updated = last_updated

        return {
            "exists": True,
            "path": str(picked_path),
            "sources": source_meta,
            "path_mode": path_mode,
            "legacy_sources_detected": len(legacy_existing),
            "snapshot": picked_payload,
        }
    except Exception as exc:
        logger.warning("File snapshot read failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Failed to read file snapshot: {exc}")


@router.post("/working-memory/cleanup")
async def cleanup_working_memory(
    payload: CleanupRequest,
    db: AsyncSession = Depends(get_db),
):
    """Smart cleanup for noisy data (e.g. test rows, expired rows).

    Every row is exported before it is deleted, and only one clean-up runs at a time (S-158).
    """
    filters = []
    if payload.category:
        filters.append(WorkingMemory.category == payload.category)
    if payload.source:
        filters.append(WorkingMemory.source == payload.source)

    if payload.delete_expired:
        filters.append(await _due_clause(db))

    if not filters:
        raise HTTPException(status_code=400, detail="Provide category/source or enable delete_expired")

    count_stmt = select(func.count()).select_from(WorkingMemory)
    for cond in filters:
        count_stmt = count_stmt.where(cond)
    matched = (await db.execute(count_stmt)).scalar() or 0

    if payload.dry_run:
        return {"matched": matched, "deleted": 0, "dry_run": True}

    if not await _cleanup_lock(db):
        raise HTTPException(
            status_code=409,
            detail="Another working-memory clean-up is running; nothing was deleted. Try again in a moment.",
        )
    rows = await _locked_rows(db, select(WorkingMemory).where(*filters))
    deleted = await _export_or_refuse(db, rows, "expired" if payload.delete_expired else "cleanup")
    await db.commit()

    return {
        "matched": matched,
        "deleted": deleted,
        "dry_run": False,
    }
