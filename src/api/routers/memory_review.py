"""S-189: the Memory area of the dashboard, read only: browse by class, source and time, and the review queue.

  GET /memory-browse   — the rows of one store by class, source and time, newest first, a page at a time
  GET /memory-review   — what the operator looks at: the rows of the owner's own class, the marks
                         (superseded) with their contests, and how many rows each reader is not given

Both read through THE filter of aria_engine.memory_scope, as every listing does: a caller receives
the rows of its reader and is told how many it does not. Neither writes, counts an access or changes
a class: a class is changed by PATCH /memory-scope/{kind}/{id} (routers/memory_scope.py, operator key).
"""
import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine import memory_scope
from aria_engine.memory_cache import CONTESTS_KEY, VALIDITY_KEY
from aria_engine.memory_v2 import in_use
from aria_models import workspace
from caller_scope import caller_scope
from db.models import Memory, SemanticMemory
from deps import get_db
from pagination import build_paginated_response, paginate_query
from routers.memory_scope import _ROWS

router = APIRouter(tags=["Memory scope"])

SEMANTIC = "semantic_memory"
# kind (as PATCH /memory-scope names it) → the time a row is listed and narrowed by, and its type in /memory-search/item
_BROWSED = {
    SEMANTIC: (SemanticMemory.created_at, "semantic_memory"),
    "memory": (Memory.updated_at, "kv_memory"),
}
PREVIEW_CHARS = 240
SOURCES_SHOWN = 50
CHANGE_CLASS = {"method": "PATCH", "path": "/memory-scope/{kind}/{id}", "body": {"sensitivity": "<class>"},
                "key": "operator"}


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def _aware(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def _shown(kind: str, row: Any) -> dict:
    """One row as a list shows it: its scope columns, where it came from and the start of its text."""
    if kind == SEMANTIC:
        text = row.summary or row.content or ""
    else:
        text = f"{row.key}: {json.dumps(row.value, ensure_ascii=False, default=str)}"
    at, item_type = _BROWSED[kind]
    return {
        "kind": kind, "item_type": item_type, "id": str(row.id),
        "text": text[:PREVIEW_CHARS], "cut": len(text) > PREVIEW_CHARS,
        "category": row.category, "source": getattr(row, "source", None),
        "sensitivity": row.sensitivity, "provenance": row.provenance, "owner_id": row.owner_id,
        "origin_session_id": str(row.origin_session_id) if row.origin_session_id else None,
        "at": _iso(getattr(row, at.key)),
        "superseded_by": str(row.superseded_by) if getattr(row, "superseded_by", None) else None,
    }


def _narrowed(kind: str, sensitivity: str | None, source: str | None,
              since: datetime | None, until: datetime | None) -> list:
    """The conditions of a browse; 422 for a class the catalog does not hold or a filter the store has no column for."""
    model, at = _ROWS[kind], _BROWSED[kind][0]
    where = []
    if sensitivity:
        try:
            where.append(model.sensitivity == memory_scope.check_class(sensitivity))
        except ValueError as unknown:
            raise HTTPException(status_code=422, detail=str(unknown))
    if source:
        if kind != SEMANTIC:
            raise HTTPException(status_code=422, detail="Only a semantic memory holds a source.")
        where.append(model.source == source)
    if since is not None:
        where.append(at >= _aware(since))
    if until is not None:
        where.append(at <= _aware(until))
    return where


async def _sources(db, kind: str, reader: str) -> list[dict]:
    """The sources of the semantic memories this reader receives, with their rows, the largest first."""
    if kind != SEMANTIC:
        return []
    counted = await db.execute(
        select(SemanticMemory.source, func.count()).where(memory_scope.readable(SemanticMemory, reader), in_use(SemanticMemory))
        .group_by(SemanticMemory.source).order_by(func.count().desc()).limit(SOURCES_SHOWN))
    return [{"source": row[0], "rows": int(row[1])} for row in counted.all() if row[0]]


@router.get("/memory-browse")
async def browse_memories(
    kind: str = SEMANTIC,
    sensitivity: str | None = None,
    source: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """The rows of one store by class, source and time, newest first. Read only: no access is counted."""
    if kind not in _BROWSED:
        raise HTTPException(status_code=400, detail=f"Unknown kind; known: {', '.join(_BROWSED)}")
    model, at = _ROWS[kind], _BROWSED[kind][0]
    reader = memory_scope.as_scope(scope).reader
    narrowed = _narrowed(kind, sensitivity, source, since, until)
    base = select(model).where(memory_scope.readable(model, reader), *narrowed).order_by(at.desc())
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar() or 0
    stmt, _ = paginate_query(base, page, limit)
    rows = (await db.execute(stmt)).scalars().all()
    answer = build_paginated_response([_shown(kind, row) for row in rows], total, page, limit)
    answer.update(
        kind=kind, kinds=list(_BROWSED), reader=reader, classes=list(memory_scope.classes()),
        sources=await _sources(db, kind, reader),
        withheld=await memory_scope.withheld(db, model, reader, *narrowed),
    )
    return answer


async def _owners_own(db, reader: str, limit: int) -> dict:
    """The rows of the class of the owner's own chats, newest first: the ones he keeps or classes otherwise."""
    name = memory_scope.owner_chat_class()
    answer: dict = {"class": name, "rows": [], "total": {}, "withheld": {}}
    for kind, (at, _) in _BROWSED.items():
        model = _ROWS[kind]
        where = (memory_scope.readable(model, reader), model.sensitivity == name)
        answer["total"][kind] = (await db.execute(select(func.count()).select_from(model).where(*where))).scalar() or 0
        rows = (await db.execute(select(model).where(*where).order_by(at.desc()).limit(limit))).scalars().all()
        answer["rows"] += [_shown(kind, row) for row in rows]
        answer["withheld"][kind] = await memory_scope.withheld(db, model, reader, model.sensitivity == name)
    return answer


def _mark(row: Any) -> dict:
    validity = (row.metadata_json or {}).get(VALIDITY_KEY) or {}
    said = {key: validity.get(key) for key in ("marked_at", "marked_by", "reason")}
    return {**_shown(SEMANTIC, row), "mark": said, "contests": list(validity.get(CONTESTS_KEY) or [])}


async def _marks(db, reader: str, limit: int) -> dict:
    """The semantic memories marked as superseded, the contested ones first, then the newest."""
    marked = (memory_scope.readable(SemanticMemory, reader), SemanticMemory.superseded_by.isnot(None))
    contested = SemanticMemory.metadata_json[VALIDITY_KEY].has_key(CONTESTS_KEY)
    counts = [(await db.execute(select(func.count()).select_from(SemanticMemory).where(*where))).scalar() or 0
              for where in (marked, (*marked, contested))]
    rows = (await db.execute(
        select(SemanticMemory).where(*marked)
        .order_by(contested.desc().nulls_last(), SemanticMemory.created_at.desc()).limit(limit)
    )).scalars().all()
    return {"total": counts[0], "contested": counts[1], "rows": [_mark(row) for row in rows],
            "withheld": await memory_scope.withheld(db, SemanticMemory, reader, SemanticMemory.superseded_by.isnot(None))}


async def _withheld_by_reader(db) -> dict:
    """For every reader of the catalog: the classes it receives and the rows of each store it is not given."""
    answer = {}
    for reader in workspace.value("memory_scope", "readers"):
        answer[reader] = {
            "receives": list(memory_scope.classes_for(reader)),
            "withheld": {kind: await memory_scope.withheld(db, model, reader) for kind, model in _ROWS.items()},
        }
    return answer


@router.get("/memory-review")
async def memory_review(
    limit: int = Query(50, ge=1, le=200),
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """The review queue of the operator, read only: at most ``limit`` rows of each list, with the totals."""
    reader = memory_scope.as_scope(scope).reader
    return {
        "reader": reader,
        "classes": list(memory_scope.classes()),
        "owners_own": await _owners_own(db, reader, limit),
        "marks": await _marks(db, reader, limit),
        "readers": await _withheld_by_reader(db),
        "change_class": CHANGE_CLASS,
    }
