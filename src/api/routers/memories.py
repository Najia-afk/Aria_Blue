"""
Memories endpoints — CRUD with upsert by key + semantic memory (S5-01).
"""

import asyncio
import json as json_lib
import logging
import math
import os
import re
import time
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from sqlalchemy import cast, func, or_, select, delete, update, String
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Memory, SemanticMemory, WorkingMemory, Thought, LessonLearned, CacheMetricSnapshot, EngineChatMessageArchive, EngineChatSessionArchive
from deps import get_db, refuse_test_write
from pagination import paginate_query, build_paginated_response
from word_search import search_words, word_match
from schemas.requests import CreateMemory, CreateSemanticMemory, SearchByVector, SummarizeSession, UpdateMemory
from aria_engine import guard_events, memory_scope
from aria_engine.embeddings import EmbeddingError, embed_text, embedding_metadata
from aria_engine.env import env
from aria_engine.memory_v2 import in_use
from aria_engine.memory_weight import WEIGHT_KEY, effective_weight
from caller_scope import caller_scope

try:
    from aria_models.loader import (
        get_embedding_model as _get_embedding_model,
        get_embedding_space as _get_embedding_space,
        get_primary_model as _get_primary_model,
        get_sentiment_settings as _get_sentiment_settings,
        get_task_model as _get_task_model,
        normalize_temperature as _normalize_temperature,
    )
except ImportError:
    def _get_embedding_model() -> str:
        return ""
    def _get_embedding_space() -> str:
        return ""
    def _get_sentiment_settings() -> dict:
        return {}
    def _get_primary_model() -> str:
        return ""
    def _get_task_model(task: str) -> str:
        return ""
    def _normalize_temperature(model_id: str, temperature: float | None) -> float | None:
        return temperature

# LiteLLM connection of the session summary; embeddings go through aria_engine.embeddings
LITELLM_URL = env("LITELLM_URL")
LITELLM_KEY = env("LITELLM_MASTER_KEY")

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Memories"])

_NOISE_NAME_MARKERS = (
    "[test]",
    "pytest",
    "goal_test",
    "skill_test",
    "test_entry",
    "live test goal",
    "test goal",
    "testing skill functionality",
    "creative pulse ingestion test",
    "creative pulse full visualization test",
    "pulse-exp-",
    "live test post",
    "moltbook test",
    "abc123",
    "post 42",
    "x: 1",
    "\"x\": 1",
    "{\"x\": 1}",
    "{\"x\":1}",
    "x; 1",
)


def _contains_noise_name(text: str) -> bool:
    normalized = (text or "").lower()
    if any(marker in normalized for marker in _NOISE_NAME_MARKERS):
        return True
    if any(prefix in normalized for prefix in ("test-", "test_", "goal-test", "goal_test", "skill-test", "skill_test")):
        return True
    # token-aware fallback for standalone "test"
    return bool(re.search(r"\btest\b", normalized))


def _is_noise_activity_for_summary(action: str | None, skill: str | None, details: dict | None) -> bool:
    action_s = (action or "").lower()
    skill_s = (skill or "").lower()
    details_s = json_lib.dumps(details or {}, default=str).lower()

    hay = f"{action_s} {skill_s} {details_s}"
    if _contains_noise_name(hay):
        return True

    if action_s in {"heartbeat", "cron_execution"}:
        return True

    return "health_check" in hay


def _extract_message_text(message: dict | None) -> str:
    if not isinstance(message, dict):
        return ""

    content = message.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str) and text:
                    parts.append(text)
        return "".join(parts).strip()
    return ""


def _fallback_session_summary(activities: list) -> dict[str, Any]:
    skill_counts = Counter(
        (getattr(activity, "skill", None) or "system")
        for activity in activities
    )
    action_counts = Counter(
        (getattr(activity, "action", None) or "unknown")
        for activity in activities
    )

    top_skills = [
        skill for skill, _ in skill_counts.most_common(3)
        if skill and skill != "system"
    ]
    top_actions = [action for action, _ in action_counts.most_common(3) if action]

    summary_parts = []
    if top_skills:
        summary_parts.append(
            f"Recent work focused on {', '.join(top_skills)}"
        )
    if top_actions:
        summary_parts.append(
            f"with the most common actions being {', '.join(top_actions)}"
        )
    summary_parts.append(f"across {len(activities)} recorded activities.")

    return {
        "summary": " ".join(summary_parts),
        "decisions": [],
        "tone": "neutral",
        "unresolved": [],
    }


def _dt_iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    dt = value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat()


def _without_secrets(text: Any) -> tuple[Any, bool]:
    """S-175: a credential is not stored: its shape becomes [redacted] before the row and its embedding are made."""
    from aria_skills.outbound_guard import redact_secrets

    clean = redact_secrets(text) if isinstance(text, str) else text
    return clean, clean != text


def _class_of_write(scope: Any, asked: str | None, held: Any = None) -> str:
    """The class of a row being written (memory_scope.class_of_write); 422 when the write is refused."""
    try:
        return memory_scope.class_of_write(memory_scope.as_scope(scope), asked, held if isinstance(held, str) else None)
    except ValueError as refused:
        guard_events.record("memory_scope", "write_refused", str(refused), source="memories")
        raise HTTPException(status_code=422, detail=str(refused))


def _narrowed(category: str | None = None, source: str | None = None) -> list:
    return ([SemanticMemory.category == category] if category else []) + (
        [SemanticMemory.source == source] if source else [])


@router.get("/memories")
async def get_memories(
    page: int = 1,
    limit: int = 25,
    category: str = None,
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    # S-175: the answer holds the rows this caller receives and says how many it does not, by class.
    reader = memory_scope.as_scope(scope).reader
    narrowed = [Memory.category == category] if category else []
    base = select(Memory).where(memory_scope.readable(Memory, reader), *narrowed).order_by(Memory.updated_at.desc())

    count_stmt = select(func.count()).select_from(base.subquery())
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt, _ = paginate_query(base, page, limit)
    rows = (await db.execute(stmt)).scalars().all()
    items = [m.to_dict() for m in rows]
    answer = build_paginated_response(items, total, page, limit)
    answer["withheld"] = await memory_scope.withheld(db, Memory, reader, *narrowed)
    return answer


@router.post("/memories")
async def create_or_update_memory(
    body: CreateMemory, request: Request, scope: Any = Depends(caller_scope), db: AsyncSession = Depends(get_db)
):
    key = body.key
    value = body.value
    category = body.category
    refuse_test_write(request)
    value, redacted = _without_secrets(value)

    # Try update first
    result = await db.execute(select(Memory).where(Memory.key == key))
    existing = result.scalar_one_or_none()
    # S-175: the class comes from the caller the server verified; a row never gets a lower class by a rewrite.
    sensitivity = _class_of_write(scope, body.sensitivity, getattr(existing, "sensitivity", None))
    if memory_scope.is_public_key(key):
        sensitivity = memory_scope.classes()[0]
    said = {"sensitivity": sensitivity, **({"redacted": "credential"} if redacted else {})}

    if existing:
        existing.value = value
        existing.category = category
        existing.sensitivity = sensitivity
        await db.commit()
        return {"id": str(existing.id), "key": key, "upserted": True, **said}

    memory = Memory(key=key, value=value, category=category,
                    **memory_scope.provenance(memory_scope.as_scope(scope), sensitivity))
    db.add(memory)
    await db.commit()
    await db.refresh(memory)
    return {"id": str(memory.id), "key": key, "upserted": True, **said}


# ===========================================================================
# Semantic Memory (S5-01 — pgvector)
# Must be registered BEFORE /memories/{key} to avoid route collision
# ===========================================================================

async def generate_embedding(text: str, *, purpose: str = "document") -> list[float]:
    """The vector of ``text`` from the one embedding function (S-164), or its EmbeddingError."""
    return await embed_text(text, purpose=purpose)


@router.get("/memories/semantic/stats")
async def semantic_memory_stats(db: AsyncSession = Depends(get_db), scope: Any = Depends(caller_scope)):
    """Return aggregate statistics for the semantic memory store."""
    from sqlalchemy import case, cast, String, text as sa_text

    readable = memory_scope.readable(SemanticMemory, memory_scope.as_scope(scope).reader)
    total = (await db.execute(
        select(func.count()).select_from(SemanticMemory).where(readable)
    )).scalar() or 0

    # Breakdown by category
    cat_rows = (await db.execute(
        select(SemanticMemory.category, func.count())
        .where(readable)
        .group_by(SemanticMemory.category)
        .order_by(func.count().desc())
    )).all()
    by_category = {r[0] or "general": r[1] for r in cat_rows}

    # Breakdown by source
    src_rows = (await db.execute(
        select(SemanticMemory.source, func.count())
        .where(readable)
        .group_by(SemanticMemory.source)
        .order_by(func.count().desc())
    )).all()
    by_source = {r[0] or "unknown": r[1] for r in src_rows}

    # Average importance
    avg_imp = (await db.execute(
        select(func.avg(SemanticMemory.importance)).where(readable)
    )).scalar()

    # Most recent and oldest
    newest = (await db.execute(
        select(func.max(SemanticMemory.created_at)).where(readable)
    )).scalar()
    oldest = (await db.execute(
        select(func.min(SemanticMemory.created_at)).where(readable)
    )).scalar()

    # Most accessed
    top_accessed = (await db.execute(
        select(SemanticMemory.summary, SemanticMemory.category, SemanticMemory.access_count)
        .where(SemanticMemory.access_count > 0, readable)
        .order_by(SemanticMemory.access_count.desc())
        .limit(10)
    )).all()

    return {
        "total": total,
        "by_category": by_category,
        "by_source": by_source,
        "avg_importance": round(avg_imp or 0, 3),
        "newest": _dt_iso_utc(newest),
        "oldest": _dt_iso_utc(oldest),
        "top_accessed": [
            {"summary": r[0], "category": r[1], "access_count": r[2]}
            for r in top_accessed
        ],
    }


@router.get("/memories/semantic")
async def list_semantic_memories(
    category: str = None,
    source: str = None,
    origin: str = None,
    limit: int = 50,
    page: int = 1,
    min_importance: float = 0.0,
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """List semantic memories with optional category/source/origin filter. No embedding query needed."""
    reader = memory_scope.as_scope(scope).reader
    base = select(SemanticMemory).where(memory_scope.readable(SemanticMemory, reader), in_use(SemanticMemory)).order_by(
        SemanticMemory.created_at.desc())
    if category:
        base = base.where(SemanticMemory.category == category)
    if source:
        base = base.where(SemanticMemory.source == source)
    if min_importance > 0:
        base = base.where(SemanticMemory.importance >= min_importance)
    # ARIA-REV-104: Filter by origin metadata (user/autonomous/cron)
    if origin:
        base = base.where(
            SemanticMemory.metadata_json["origin"].astext == origin
        )

    count_stmt = select(func.count()).select_from(base.subquery())
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt, _ = paginate_query(base, page, limit)
    rows = (await db.execute(stmt)).scalars().all()
    items = [m.to_dict() for m in rows]
    answer = build_paginated_response(items, total, page, limit)
    answer["withheld"] = await memory_scope.withheld(db, SemanticMemory, reader, *_narrowed(category, source))
    return answer


@router.post("/memories/semantic")
async def store_semantic_memory(
    body: CreateSemanticMemory, request: Request,
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """Store a memory with its vector embedding for semantic search."""
    content, redacted = _without_secrets(body.content)

    category = body.category
    importance = body.importance
    source = body.source
    summary = _without_secrets(body.summary)[0] or content[:100]
    metadata = body.metadata
    if metadata and WEIGHT_KEY in metadata:
        raise HTTPException(status_code=422, detail="Weighting metadata is managed by the memory weight tool.")
    refuse_test_write(request, source=source)
    # S-175: the class and the provenance come from the caller the server verified, not from the body.
    sensitivity = _class_of_write(scope, body.sensitivity)

    # S-153: a repeat within the same owner and class is not embedded again.
    # The caller's metadata is part of what it stores (the text of a sentiment row is its scores, the
    # message is in the metadata): a row is a repeat only if it holds that metadata too.
    same = [SemanticMemory.source == source, func.md5(SemanticMemory.content) == func.md5(content),
            SemanticMemory.owner_id == memory_scope.as_scope(scope).owner_id,
            SemanticMemory.sensitivity == sensitivity]
    if metadata:
        same.append(SemanticMemory.metadata_json.contains(metadata))
    duplicate = (await db.execute(select(SemanticMemory.id).where(*same).limit(1))).scalar_one_or_none()
    if duplicate is not None:
        # S-175: a repeat is answered with the class the row holds, read by its key; the lookup is as it was.
        held = await db.get(SemanticMemory, duplicate)
        return {"id": str(duplicate), "stored": True, "sensitivity": getattr(held, "sensitivity", None),
                "duplicate": True}

    try:
        purpose = (
            "similarity"
            if category == _get_sentiment_settings().get("reference_category")
            else "document"
        )
        embedding = await generate_embedding(content, purpose=purpose)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Embedding generation failed: {e}")

    memory = SemanticMemory(
        content=content,
        summary=summary,
        category=category,
        embedding=embedding,
        importance=importance,
        source=source,
        **memory_scope.provenance(memory_scope.as_scope(scope), sensitivity),
        metadata_json={**(metadata or {}), "original_length": len(content), **embedding_metadata()},
    )
    db.add(memory)
    await db.commit()
    await db.refresh(memory)
    # Invalidate semantic/graph caches since new memory was added
    try:
        from aria_engine.memory_cache import get_memory_cache
        get_memory_cache().invalidate_semantic()
    except Exception:
        pass
    return {"id": str(memory.id), "stored": True, "sensitivity": sensitivity,
            **({"redacted": "credential"} if redacted else {})}


@router.post("/memories/ingest-souvenirs")
async def ingest_souvenir_memories(max_files: int | None = None):
    """Embed aria_souvenirs/*.md (Aria's curated 'keep this' archive) into
    semantic_memories so they show up in /memory-search and chat context
    recall. Idempotent — safe to call repeatedly; only new/changed files are
    re-embedded. Does NOT touch aria_memories/ (her working notes/logs/
    drafts), which stays out of this index deliberately.

    S-159: a file is stored whole, in chunks; a file of a folder held back in
    aria_souvenirs/ingest_include.yaml is never embedded; ``max_files`` bounds
    the new and changed files of one call (the rest is counted in ``remaining``).
    """
    from aria_engine.memory_file_ingest import ingest_markdown_memories
    from db.session import AsyncSessionLocal

    stats = await ingest_markdown_memories(AsyncSessionLocal, max_files=max_files)
    try:
        from aria_engine.memory_cache import get_memory_cache
        get_memory_cache().invalidate_semantic()
    except Exception:
        pass
    return stats


async def _vector_rows(db: AsyncSession, stmt, wanted: int, filtered: bool, what: str) -> list:
    """Rows of a nearest-neighbour query. A filtered query scans the index until `wanted` rows pass (S-145)."""
    if not filtered:
        return (await db.execute(stmt)).all()
    from sqlalchemy.exc import DBAPIError
    from aria_engine import memory_cache
    from aria_engine.memory_cache import allow_filtered_vector_scan, rows_by_distance, set_transaction_setting
    timeout_ms = memory_cache.VECTOR_FILTERED_STATEMENT_TIMEOUT_MS
    if not await allow_filtered_vector_scan(db, memory_cache.VECTOR_FILTERED_MAX_SCAN_TUPLES, timeout_ms):
        # The database refused a setting (a pgvector without iterative scans): same query and answer as before S-145.
        return (await db.execute(stmt)).all()
    try:
        rows = (await db.execute(stmt)).all()
    except DBAPIError as exc:
        # pgvector 0.8.2 predates the fix for iterative scans during HNSW vacuuming (1.0.0). Retry once
        # without the index, which is an exact scan of the filtered rows, under the same time limit.
        # The driver prepares a repeated statement and its cached plan may use the index: plan it again.
        logger.warning("Filtered vector search (%s) failed on the index; retrying as an exact scan: %s", what, exc)
        await db.rollback()
        await set_transaction_setting(db, "enable_indexscan", "off")
        await set_transaction_setting(db, "plan_cache_mode", "force_custom_plan")
        await set_transaction_setting(db, "statement_timeout", int(timeout_ms))
        rows = (await db.execute(stmt)).all()
    if len(rows) < wanted:
        logger.info("Filtered vector search (%s) returned %d of the %d rows asked", what, len(rows), wanted)
    return rows_by_distance(rows)


async def _record_semantic_access(ids: list, when: datetime) -> None:
    """The access record of one search: one statement, after the answer, in its own transaction (S-181a)."""
    from db.session import AsyncSessionLocal

    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(SemanticMemory).where(SemanticMemory.id.in_(ids))
                .values(accessed_at=when, access_count=func.coalesce(SemanticMemory.access_count, 0) + 1)
                .execution_options(synchronize_session=False)
            )
            await db.commit()
    except Exception as exc:
        logger.warning("Access record of a memory search not written (%d rows): %s", len(ids), type(exc).__name__)


@router.get("/memories/search")
async def search_memories(
    query: str,
    limit: int = 5,
    category: str = None,
    source: str = None,
    origin: str = None,
    min_importance: float = 0.0,
    touch_access: bool = False,
    background_tasks: BackgroundTasks = None,
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """Search memories by semantic similarity using pgvector cosine distance.

    The search writes nothing (S-181a). With ``touch_access=true`` this route records the access:
    after the answer, one statement sets ``accessed_at`` and adds 1 to ``access_count`` on the rows
    returned, and the answer shows both as recorded. ``effective_importance`` and the most-accessed
    lists read these two columns, so a caller whose reads should count asks for the record.
    """
    try:
        purpose = (
            "similarity"
            if category == _get_sentiment_settings().get("reference_category")
            else "query"
        )
        query_embedding = await generate_embedding(query, purpose=purpose)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Embedding generation failed: {e}")

    reader = memory_scope.as_scope(scope).reader
    distance_col = SemanticMemory.embedding.cosine_distance(query_embedding).label("distance")
    stmt = (select(SemanticMemory, distance_col)
            .where(SemanticMemory.metadata_json["embedding_space"].astext == _get_embedding_space())
            .order_by("distance").limit(limit))

    if category:
        stmt = stmt.where(SemanticMemory.category == category)
    if source:
        stmt = stmt.where(SemanticMemory.source == source)
    if min_importance > 0:
        stmt = stmt.where(SemanticMemory.importance >= min_importance)
    # ARIA-REV-104: Filter by origin metadata (user/autonomous/cron)
    if origin:
        stmt = stmt.where(
            SemanticMemory.metadata_json["origin"].astext == origin
        )

    # S-175: the class filter comes last and only for a reader it can keep a row from.
    stmt = memory_scope.filtered(stmt, SemanticMemory, reader)
    filtered = True
    rows = await _vector_rows(db, stmt, limit, filtered, "GET /memories/search")
    memories = []
    now = datetime.now(timezone.utc)
    record = bool(touch_access and rows and background_tasks is not None)
    for mem, dist in rows:
        d = mem.to_dict()
        if record:
            d.update(accessed_at=now.isoformat(), access_count=int(mem.access_count or 0) + 1)
        d["similarity"] = round(1 - dist, 4)
        weighting = (mem.metadata_json or {}).get(WEIGHT_KEY)
        d["effective_importance"] = round(effective_weight(
            mem.importance, weighting, mem.created_at, mem.accessed_at, now=now), 4)
        memories.append(d)
    if record:
        background_tasks.add_task(_record_semantic_access, [mem.id for mem, _ in rows], now)
    return {"memories": memories, "query": query,
            "withheld": await memory_scope.withheld(db, SemanticMemory, reader, *_narrowed(category, source))}


@router.post("/memories/search-by-vector")
async def search_memories_by_vector(
    body: SearchByVector,
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """Search memories by a pre-computed embedding vector (pgvector cosine distance).

    Used by the EmbeddingSentimentClassifier when it already has an embedding
    and wants to skip the redundant server-side embedding generation.
    """
    embedding = body.embedding

    category = body.category
    source = body.source
    limit = body.limit
    min_importance = body.min_importance

    reader = memory_scope.as_scope(scope).reader
    distance_col = SemanticMemory.embedding.cosine_distance(embedding).label("distance")
    stmt = (select(SemanticMemory, distance_col)
            .where(SemanticMemory.metadata_json["embedding_space"].astext == _get_embedding_space())
            .order_by("distance").limit(limit))

    if category:
        stmt = stmt.where(SemanticMemory.category == category)
    if source:
        stmt = stmt.where(SemanticMemory.source == source)
    if min_importance > 0:
        stmt = stmt.where(SemanticMemory.importance >= min_importance)

    stmt = memory_scope.filtered(stmt, SemanticMemory, reader)
    filtered = True
    memories = []
    for mem, dist in await _vector_rows(db, stmt, limit, filtered, "POST /memories/search-by-vector"):
        d = mem.to_dict()
        d["similarity"] = 0.0 if (dist is None or math.isnan(dist)) else round(1 - dist, 4)
        memories.append(d)

    return {"memories": memories, "count": len(memories),
            "withheld": await memory_scope.withheld(db, SemanticMemory, reader, *_narrowed(category, source))}


@router.post("/memories/summarize-session")
async def summarize_session(
    body: SummarizeSession,
    db: AsyncSession = Depends(get_db),
):
    """Summarize recent activity into an episodic semantic memory (S5-03)."""
    hours_back = body.hours_back

    from db.models import ActivityLog
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours_back)

    stmt = (
        select(ActivityLog)
        .where(ActivityLog.created_at >= cutoff)
        .order_by(ActivityLog.created_at.desc())
        .limit(100)
    )
    result = await db.execute(stmt)
    activities = [
        item
        for item in result.scalars().all()
        if not _is_noise_activity_for_summary(item.action, item.skill, item.details if isinstance(item.details, dict) else {})
    ]

    if not activities:
        return {"summary": "No recent activities to summarize.", "decisions": [], "stored": False}

    activity_text = "\n".join(
        f"- [{a.action}] {a.skill or 'system'}: {json_lib.dumps(a.details) if a.details else ''}"
        for a in activities[:50]
    )

    # Build summary via LLM
    import httpx
    summary_model = _get_task_model("conversation_summary") or _get_primary_model()
    fallback_model = _get_task_model("local_fast") or _get_primary_model()
    candidate_models = [summary_model]
    if fallback_model not in candidate_models:
        candidate_models.append(fallback_model)
    prompt = (
        "Summarize this work session in 2-3 sentences. Extract:\n"
        "1. What was the main task?\n2. What was decided?\n"
        "3. What was the emotional tone? (frustrated/satisfied/neutral)\n"
        "4. Any unresolved issues?\n\n"
        f"Activities:\n{activity_text}\n\n"
        'Format: JSON with keys: summary, decisions (list), tone, unresolved (list)'
    )
    try:
        async with httpx.AsyncClient() as client:
            raw = ""
            last_error: Exception | None = None
            for candidate_model in candidate_models:
                try:
                    resp = await client.post(
                        f"{LITELLM_URL}/v1/chat/completions",
                        json={
                            "model": candidate_model,
                            "messages": [{"role": "user", "content": prompt}],
                            "max_tokens": 1500,
                            "temperature": _normalize_temperature(candidate_model, 0.3),
                        },
                        headers={"Authorization": f"Bearer {LITELLM_KEY}"},
                        timeout=60,
                    )
                    resp.raise_for_status()
                    message = resp.json().get("choices", [{}])[0].get("message", {})
                    raw = _extract_message_text(message)
                    if raw:
                        break
                    last_error = ValueError(
                        f"{candidate_model} returned empty content"
                    )
                except Exception as exc:
                    last_error = exc

            if not raw:
                raise last_error or ValueError("empty summary response")

            # Try to parse JSON from response
            import re
            json_match = re.search(r'\{[^{}]*\}', raw, re.DOTALL)
            if json_match:
                parsed = json_lib.loads(json_match.group())
            else:
                parsed = {"summary": raw.strip(), "decisions": [], "tone": "neutral", "unresolved": []}
    except Exception as e:
        logger.warning("Conversation summary LLM failed, using heuristic fallback: %s", e)
        parsed = _fallback_session_summary(activities)

    summary_text = (parsed.get("summary") or "").strip() or f"Session with {len(activities)} activities."
    decisions = parsed.get("decisions", [])

    # Store episodic summary as semantic memory
    stored_ids = []
    try:
        emb = await generate_embedding(summary_text, purpose="document")
        mem = SemanticMemory(
            content=summary_text,
            summary=summary_text[:100],
            category="episodic",
            embedding=emb,
            importance=0.7,
            source="conversation_summary",
            metadata_json={"hours_back": hours_back, "activity_count": len(activities),
                           "tone": parsed.get("tone"), **embedding_metadata()},
        )
        db.add(mem)
        await db.flush()
        stored_ids.append(str(mem.id))
    except Exception as e:
        logger.error("Failed to store conversation summary: %s", e)

    for decision in decisions:
        if isinstance(decision, str) and decision.strip():
            try:
                emb = await generate_embedding(decision, purpose="document")
                dmem = SemanticMemory(
                    content=decision,
                    summary=decision[:100],
                    category="decision",
                    embedding=emb,
                    importance=0.8,
                    source="conversation_summary",
                    metadata_json=embedding_metadata(),
                )
                db.add(dmem)
                await db.flush()
                stored_ids.append(str(dmem.id))
            except Exception as e:
                logger.error("Failed to store decision memory: %s", e)

    await db.commit()
    return {"summary": summary_text, "decisions": decisions, "stored": bool(stored_ids), "ids": stored_ids}


# ===========================================================================
# Embedding projection — MUST be before /memories/{key} catch-all
# ===========================================================================


@router.get("/memories/embedding-projection")
async def get_embedding_projection(
    limit: int = Query(200, ge=10, le=1000, description="Default 200; >500 may be slow"),
    method: str = Query("pca", pattern="^(pca|tsne)$"),
    category: Optional[str] = Query(None),
    min_importance: float = Query(0.0, ge=0.0, le=1.0),
    dims: int = Query(2, ge=2, le=3, description="2 for 2D projection, 3 for 3D projection"),
    z_axis: str = Query("pca", pattern="^(pca|importance|access_count|age)$",
                        description="3D only: what to use as Z. 'pca' = 3rd component, "
                                    "'importance' = memory importance score, "
                                    "'access_count' = access frequency, "
                                    "'age' = time since creation (recent = high)"),
    db: AsyncSession = Depends(get_db),
    scope: Any = Depends(caller_scope),
):
    """Project semantic memory embeddings to 2D or 3D for scatter plot visualization."""
    import numpy as np

    stmt = select(SemanticMemory).where(
        SemanticMemory.embedding.isnot(None),
        SemanticMemory.importance >= min_importance,
        func.vector_norm(SemanticMemory.embedding) > 0,
        memory_scope.readable(SemanticMemory, memory_scope.as_scope(scope).reader),
    )
    if category:
        stmt = stmt.where(SemanticMemory.category == category)
    ranked = stmt.with_only_columns(
        SemanticMemory.id.label("memory_id"),
        func.row_number().over(
            partition_by=SemanticMemory.category,
            order_by=(SemanticMemory.importance.desc(), SemanticMemory.created_at.desc(), SemanticMemory.id),
        ).label("category_rank"),
    ).subquery()
    stmt = stmt.join(ranked, SemanticMemory.id == ranked.c.memory_id).order_by(
        ranked.c.category_rank, SemanticMemory.category, SemanticMemory.id,
    ).limit(limit)

    result = await db.execute(stmt)
    memories = result.scalars().all()

    if len(memories) < 3:
        return {"points": [], "method": method, "error": "Need at least 3 memories with embeddings"}

    embeddings = []
    valid_memories = []
    for m in memories:
        emb = m.embedding
        if (emb is not None and len(emb) > 0
            and all(math.isfinite(float(value)) for value in emb)
            and any(float(value) != 0 for value in emb)):
            embeddings.append(list(emb))  # cast Vector to plain list for numpy
            valid_memories.append(m)

    if len(embeddings) < 3:
        return {"points": [], "method": method, "error": "Not enough valid embeddings"}

    spaces = set()
    for memory in valid_memories:
        metadata = getattr(memory, "metadata_json", None)
        space = metadata.get("embedding_space") if isinstance(metadata, dict) else None
        spaces.add(space if isinstance(space, str) and space.strip() else None)
    if None in spaces:
        embedding_warning = ("Some embeddings have unverified model provenance; "
                             "their distances and clusters may not be comparable.")
    elif len(spaces) > 1:
        embedding_warning = ("This projection combines different embedding spaces; "
                             "distances and clusters across spaces are not comparable.")
    else:
        embedding_warning = None

    X = np.array(embeddings, dtype=np.float32)

    # For 3D with a semantic z_axis, only compute 2D XY projection; Z comes from the metric.
    proj_dims = 2 if (dims == 3 and z_axis != "pca") else min(dims, X.shape[1], X.shape[0] - 1)
    n_components = proj_dims  # actual PCA/t-SNE output dims

    if method == "tsne":
        try:
            from sklearn.manifold import TSNE
            perplexity = min(30, len(X) - 1)
            reducer = TSNE(n_components=n_components, perplexity=perplexity, random_state=42, max_iter=500)
            coords = await asyncio.to_thread(reducer.fit_transform, X)
        except ImportError:
            raise HTTPException(status_code=503, detail="t-SNE projection is unavailable")

    if method == "pca":
        from sklearn.decomposition import PCA
        coords = await asyncio.to_thread(PCA(n_components=n_components).fit_transform, X)

    coords_min = coords.min(axis=0)
    coords_max = coords.max(axis=0)
    coords_range = coords_max - coords_min
    coords_range[coords_range == 0] = 1
    coords_normalized = 2 * (coords - coords_min) / coords_range - 1

    # Build semantic Z array when z_axis != 'pca'
    z_values = None
    z_debug: dict = {}
    if dims == 3 and z_axis != "pca":
        try:
            import datetime as _dt
            now_utc = _dt.datetime.now(_dt.timezone.utc)
            raw_z = []
            for m in valid_memories:
                if z_axis == "importance":
                    raw_z.append(float(m.importance or 0.0))
                elif z_axis == "access_count":
                    raw_z.append(float(m.access_count or 0))
                elif z_axis == "age":
                    # recent memories = high Z; older = low Z
                    # always work in UTC-aware arithmetic to avoid tz mismatch
                    if m.created_at is None:
                        age_secs = 0.0
                    else:
                        if m.created_at.tzinfo is None:
                            # treat naive timestamps as UTC
                            created_utc = m.created_at.replace(tzinfo=_dt.timezone.utc)
                        else:
                            created_utc = m.created_at.astimezone(_dt.timezone.utc)
                        age_secs = max(0.0, (now_utc - created_utc).total_seconds())
                    raw_z.append(-age_secs)   # negate → recent = high
            if not raw_z:
                raise ValueError("z computation produced no values")
            z_arr = np.array(raw_z, dtype=np.float64)
            z_min, z_max = float(z_arr.min()), float(z_arr.max())
            z_range = (z_max - z_min) if z_max != z_min else 1.0
            z_values = 2 * (z_arr - z_min) / z_range - 1
            z_debug = {"z_min": z_min, "z_max": z_max, "z_range": z_range, "n": len(raw_z)}
        except Exception as _ze:
            import logging as _log
            _log.getLogger(__name__).error("z_axis=%s computation failed: %s", z_axis, _ze, exc_info=True)
            z_debug = {"error": str(_ze)}

    points = []
    for i, m in enumerate(valid_memories):
        pt = {
            "id": str(m.id),
            "x": round(float(coords_normalized[i][0]), 4),
            "y": round(float(coords_normalized[i][1]), 4),
            "label": (m.summary or m.content or "")[:80],
            "category": m.category,
            "importance": m.importance,
            "source": m.source,
            "access_count": m.access_count,
            "created_at": _dt_iso_utc(m.created_at),
        }
        if dims == 3:
            if z_values is not None:
                pt["z"] = round(float(z_values[i]), 4)
            elif n_components >= 3:
                pt["z"] = round(float(coords_normalized[i][2]), 4)
            else:
                pt["z"] = 0.0
        points.append(pt)

    categories: dict = {}
    for p in points:
        cat = p["category"]
        categories.setdefault(cat, {"count": 0, "avg_x": 0.0, "avg_y": 0.0, "avg_z": 0.0})
        categories[cat]["count"] += 1
        categories[cat]["avg_x"] += p["x"]
        categories[cat]["avg_y"] += p["y"]
        if dims == 3:
            categories[cat]["avg_z"] += p.get("z", 0.0)
    for cat in categories:
        n = categories[cat]["count"]
        categories[cat]["avg_x"] = round(categories[cat]["avg_x"] / n, 4)
        categories[cat]["avg_y"] = round(categories[cat]["avg_y"] / n, 4)
        if dims == 3:
            categories[cat]["avg_z"] = round(categories[cat]["avg_z"] / n, 4)
        else:
            del categories[cat]["avg_z"]

    actual_dims = 3 if dims == 3 else 2
    return {
        "points": points,
        "method": method,
        "dims": actual_dims,
        "sampling": "category_stratified",
        "z_axis": z_axis if actual_dims == 3 else None,
        "z_debug": z_debug if actual_dims == 3 else None,
        "embedding_warning": embedding_warning,
        "total": len(points),
        "categories": categories,
    }


# ===========================================================================
# Key-value memory by key (MUST be after /memories/search to avoid collision)
# ===========================================================================


@router.get("/memories/{key}")
async def get_memory_by_key(key: str, scope: Any = Depends(caller_scope), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Memory).where(Memory.key == key))
    memory = result.scalar_one_or_none()
    if not memory:
        raise HTTPException(status_code=404, detail="Memory not found")
    if memory_scope.is_withheld(memory, memory_scope.as_scope(scope).reader):
        guard_events.record("memory_scope", "read_withheld", "A read of one memory was withheld from its reader.",
                            source="memories")
        raise HTTPException(status_code=404, detail=memory_scope.withheld_row(memory))
    return memory.to_dict()


@router.delete("/memories/{key}")
async def delete_memory(
    key: str, scope: Any = Depends(caller_scope), db: AsyncSession = Depends(get_db),
):
    reader = memory_scope.as_scope(scope).reader
    result = await db.execute(select(Memory).where(Memory.key == key).with_for_update())
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="No memory has this key")
    if memory_scope.is_withheld(row, reader):
        guard_events.record("memory_scope", "write_withheld", "A delete of one memory was withheld from its reader.",
                            source="memories")
        raise HTTPException(status_code=404, detail=memory_scope.withheld_row(row))
    result = await db.execute(delete(Memory).where(Memory.id == row.id))
    if not result.rowcount:
        raise HTTPException(status_code=404, detail="No memory has this key")
    await db.commit()
    return {"deleted": True, "key": key}


@router.patch("/memories/{key}")
async def update_memory(
    key: str, body: UpdateMemory, scope: Any = Depends(caller_scope), db: AsyncSession = Depends(get_db),
):
    reader = memory_scope.as_scope(scope).reader
    result = await db.execute(select(Memory).where(Memory.key == key).with_for_update())
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Memory not found")
    if memory_scope.is_withheld(row, reader):
        guard_events.record("memory_scope", "write_withheld", "An update of one memory was withheld from its reader.",
                            source="memories")
        raise HTTPException(status_code=404, detail=memory_scope.withheld_row(row))
    updates = body.model_dump(exclude_unset=True)
    for k, value in updates.items():
        setattr(row, k, value)
    await db.commit()
    await db.refresh(row)
    return row.to_dict()


@router.get("/memory-graph")
async def get_memory_graph(
    limit: int = Query(200, ge=1, le=2000),
    include_types: str = Query(
        "all",
        description="Comma-separated types to include: semantic,working,kv,thought,lesson",
    ),
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """
    Build a vis-network graph of all memory types and inferred relationships.

    Node types: semantic_memory, working_memory, kv_memory, thought, lesson
    Edge types: same_category (star topology), shared_source (star topology)

    The limit is per store (thoughts and lessons are capped at 100). store_samples
    records each selected count and whether more rows were available. Expired
    working rows are excluded when the graph is generated.

    Results cached by MemoryCacheManager (Tier 3 — 60s TTL).
    """
    # ── Check memory graph cache ─────────────────────────────────────
    try:
        from aria_engine.memory_cache import get_memory_cache
        _mcache = get_memory_cache()
        cached = _mcache.get_graph(limit, include_types, scope=memory_scope.as_scope(scope).reader)
        if cached is not None:
            return cached
    except Exception:
        _mcache = None

    types = (
        ["semantic", "working", "kv", "thought", "lesson"]
        if include_types == "all"
        else [t.strip() for t in include_types.split(",")]
    )

    nodes: list[dict] = []
    edges: list[dict] = []
    category_index: dict[str, list[str]] = {}
    source_index: dict[str, list[str]] = {}
    store_samples: dict[str, dict] = {}
    edge_id = 0

    # ── Semantic Memories ──────────────────────────────────────────
    if "semantic" in types:
        stmt = (
            select(SemanticMemory)
            .where(memory_scope.readable(SemanticMemory, memory_scope.as_scope(scope).reader), in_use(SemanticMemory))
            .order_by(SemanticMemory.importance.desc())
            .limit(limit + 1)
        )
        rows = (await db.execute(stmt)).scalars().all()
        store_samples["semantic"] = {"limit": limit, "shown": min(len(rows), limit), "truncated": len(rows) > limit}
        rows = rows[:limit]
        for mem in rows:
            nid = f"sem_{mem.id}"
            nodes.append({
                "id": nid,
                "label": (mem.summary or mem.content or "")[:60],
                "type": "semantic_memory",
                "category": mem.category,
                "importance": float(mem.importance or 0),
                "source": mem.source,
                "access_count": mem.access_count,
                "created_at": _dt_iso_utc(mem.created_at),
            })
            category_index.setdefault(mem.category or "general", []).append(nid)
            if mem.source:
                source_index.setdefault(mem.source, []).append(nid)

    # ── Working Memory ─────────────────────────────────────────────
    if "working" in types:
        from routers.working_memory import _not_expired_clause

        stmt = (
            select(WorkingMemory)
            .where(_not_expired_clause())
            .order_by(WorkingMemory.importance.desc())
            .limit(limit + 1)
        )
        rows = (await db.execute(stmt)).scalars().all()
        store_samples["working"] = {"limit": limit, "shown": min(len(rows), limit), "truncated": len(rows) > limit}
        rows = rows[:limit]
        for wm in rows:
            nid = f"wm_{wm.id}"
            nodes.append({
                "id": nid,
                "label": f"{wm.category}/{wm.key}"[:60],
                "type": "working_memory",
                "category": wm.category,
                "importance": float(wm.importance or 0),
                "source": wm.source,
                "ttl_hours": wm.ttl_hours,
                "created_at": _dt_iso_utc(wm.created_at),
            })
            category_index.setdefault(wm.category or "general", []).append(nid)
            if wm.source:
                source_index.setdefault(wm.source, []).append(nid)

    # ── KV Memories ────────────────────────────────────────────────
    if "kv" in types:
        stmt = (select(Memory)
                .where(memory_scope.readable(Memory, memory_scope.as_scope(scope).reader))
                .order_by(Memory.updated_at.desc()).limit(limit + 1))
        rows = (await db.execute(stmt)).scalars().all()
        store_samples["kv"] = {"limit": limit, "shown": min(len(rows), limit), "truncated": len(rows) > limit}
        rows = rows[:limit]
        for m in rows:
            nid = f"kv_{m.id}"
            nodes.append({
                "id": nid,
                "label": (m.key or "")[:60],
                "type": "kv_memory",
                "category": m.category,
                "created_at": _dt_iso_utc(m.created_at),
            })
            category_index.setdefault(m.category or "general", []).append(nid)

    # ── Thoughts ───────────────────────────────────────────────────
    if "thought" in types:
        cap = min(limit, 100)
        stmt = (
            select(Thought)
            .order_by(Thought.created_at.desc())
            .limit(cap + 1)
        )
        rows = (await db.execute(stmt)).scalars().all()
        store_samples["thought"] = {"limit": cap, "shown": min(len(rows), cap), "truncated": len(rows) > cap}
        rows = rows[:cap]
        for t in rows:
            nid = f"th_{t.id}"
            nodes.append({
                "id": nid,
                "label": (t.content or "")[:60],
                "type": "thought",
                "category": t.category,
                "created_at": _dt_iso_utc(t.created_at),
            })
            category_index.setdefault(t.category or "general", []).append(nid)

    # ── Lessons Learned ───────────────────────────────────────────
    if "lesson" in types:
        cap = min(limit, 100)
        stmt = (
            select(LessonLearned)
            .order_by(LessonLearned.occurrences.desc())
            .limit(cap + 1)
        )
        rows = (await db.execute(stmt)).scalars().all()
        store_samples["lesson"] = {"limit": cap, "shown": min(len(rows), cap), "truncated": len(rows) > cap}
        rows = rows[:cap]
        for ll in rows:
            nid = f"ll_{ll.id}"
            nodes.append({
                "id": nid,
                "label": (ll.error_pattern or "")[:60],
                "type": "lesson",
                "category": ll.skill_name or "general",
                "occurrences": ll.occurrences,
                "effectiveness": float(ll.effectiveness or 0),
                "created_at": _dt_iso_utc(ll.created_at),
            })
            if ll.skill_name:
                category_index.setdefault(ll.skill_name, []).append(nid)

    # ── Build edges: same_category (star topology per category) ───
    for cat, nids in category_index.items():
        if len(nids) < 2:
            continue
        hub = nids[0]
        for spoke in nids[1 : min(len(nids), 9)]:  # max 8 spokes per hub
            edges.append({
                "id": f"e_{edge_id}",
                "from": hub,
                "to": spoke,
                "type": "same_category",
                "label": cat,
            })
            edge_id += 1

    # ── Build edges: shared_source ─────────────────────────────────
    for src, nids in source_index.items():
        if len(nids) < 2:
            continue
        hub = nids[0]
        for spoke in nids[1 : min(len(nids), 7)]:
            edges.append({
                "id": f"e_{edge_id}",
                "from": hub,
                "to": spoke,
                "type": "shared_source",
                "label": src,
            })
            edge_id += 1

    type_counts: dict[str, int] = {}
    for n in nodes:
        t = n["type"]
        type_counts[t] = type_counts.get(t, 0) + 1

    response = {
        "nodes": nodes,
        "edges": edges,
        "stats": {
            "total_nodes": len(nodes),
            "total_edges": len(edges),
            "by_type": type_counts,
            "categories": list(category_index.keys()),
            "store_samples": store_samples,
        },
    }

    # Store in Tier 3 cache
    if _mcache:
        _mcache.put_graph(limit, include_types, response, scope=memory_scope.as_scope(scope).reader)

    return response


# ===========================================================================
# Unified Memory Search — S-37
# ===========================================================================


@router.get("/memory-search")
async def unified_memory_search(
    query: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(10, ge=1, le=50),
    types: str = Query("all", description="Comma-separated: semantic,kv,working,thought,lesson,archive"),
    category: str | None = None,
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """Unified search across all memory types including conversation archives.

    The key-value part is searched by words (S-160, word_search.word_match) and ``category`` narrows
    that part to one category. The other text parts match the whole query as one substring.
    """
    search_types = (
        ["semantic", "kv", "working", "thought", "lesson", "archive"]
        if types == "all"
        else [t.strip() for t in types.split(",")]
    )
    results: list[dict] = []
    not_searched: dict[str, str] = {}
    reader = memory_scope.as_scope(scope).reader  # S-175: the parts that hold a class are filtered by it

    # 1. Semantic search (vector)
    if "semantic" in search_types:
        try:
            embedding = await generate_embedding(query, purpose="query")
            if embedding:
                from pgvector.sqlalchemy import Vector
                stmt = (
                    select(
                        SemanticMemory,
                        SemanticMemory.embedding.cosine_distance(embedding).label("distance"),
                    )
                    .where(SemanticMemory.embedding.isnot(None), memory_scope.readable(SemanticMemory, reader))
                    .where(SemanticMemory.metadata_json["embedding_space"].astext == _get_embedding_space())
                    .order_by("distance")
                    .limit(limit)
                )
                result = await db.execute(stmt)
                for row in result.all():
                    mem = row[0]
                    similarity = max(0.0, 1 - float(row[1]))
                    results.append({
                        "type": "semantic_memory",
                        "id": str(mem.id),
                        "title": mem.summary or (mem.content or "")[:80],
                        "content": (mem.content or "")[:300],
                        "category": mem.category,
                        "relevance": round(similarity, 4),
                        "importance": mem.importance,
                        "source": mem.source,
                        "sensitivity": mem.sensitivity,
                        "created_at": _dt_iso_utc(mem.created_at),
                        # S-155: a superseded memory shows its mark
                        **({"superseded_by": str(mem.superseded_by)} if getattr(mem, "superseded_by", None) else {}),
                    })
        except Exception as e:
            # S-164: an answer without its semantic part says so, with the reason when it is the embedding.
            not_searched["semantic"] = str(e) if isinstance(e, EmbeddingError) else type(e).__name__
            logger.warning("Semantic part of /memory-search not run: %s", not_searched["semantic"])

    # 2. KV Memory text search, by words
    if "kv" in search_types:
        matches, score = word_match(Memory.key, cast(Memory.value, String), search_words(query))
        stmt = select(Memory, score).where(matches, memory_scope.readable(Memory, reader))
        if category:
            stmt = stmt.where(Memory.category == category)
        stmt = stmt.order_by(score.desc(), Memory.updated_at.desc()).limit(limit)
        result = await db.execute(stmt)
        for m, _points in result.all():
            results.append({
                "type": "kv_memory",
                "id": str(m.id),
                "title": m.key,
                "content": str(m.value)[:300] if m.value else "",
                "category": m.category,
                "relevance": 0.5,
                "created_at": _dt_iso_utc(m.created_at),
            })

    # 3. Working Memory text search
    if "working" in search_types:
        pattern = f"%{query}%"
        stmt = (
            select(WorkingMemory)
            .where(or_(
                WorkingMemory.key.ilike(pattern),
                cast(WorkingMemory.value, String).ilike(pattern),
            ))
            .order_by(WorkingMemory.importance.desc())
            .limit(limit)
        )
        result = await db.execute(stmt)
        for wm in result.scalars().all():
            results.append({
                "type": "working_memory",
                "id": str(wm.id),
                "title": f"{wm.category}/{wm.key}",
                "content": str(wm.value)[:300] if wm.value else "",
                "category": wm.category,
                "relevance": 0.45,
                "importance": wm.importance,
                "created_at": _dt_iso_utc(wm.created_at),
            })

    # 4. Thoughts text search
    if "thought" in search_types:
        stmt = (
            select(Thought)
            .where(Thought.content.ilike(f"%{query}%"))
            .order_by(Thought.created_at.desc())
            .limit(limit)
        )
        result = await db.execute(stmt)
        for t in result.scalars().all():
            results.append({
                "type": "thought",
                "id": str(t.id),
                "title": (t.content or "")[:80],
                "content": (t.content or "")[:300],
                "category": t.category,
                "relevance": 0.4,
                "created_at": _dt_iso_utc(t.created_at),
            })

    # 5. Lessons text search
    if "lesson" in search_types:
        stmt = (
            select(LessonLearned)
            .where(or_(
                LessonLearned.error_pattern.ilike(f"%{query}%"),
                LessonLearned.resolution.ilike(f"%{query}%"),
            ))
            .order_by(LessonLearned.occurrences.desc())
            .limit(limit)
        )
        result = await db.execute(stmt)
        for ll in result.scalars().all():
            results.append({
                "type": "lesson",
                "id": str(ll.id),
                "title": (ll.error_pattern or "")[:80],
                "content": (ll.resolution or "")[:300],
                "category": ll.skill_name or "general",
                "relevance": 0.35,
                "occurrences": ll.occurrences,
                "created_at": _dt_iso_utc(ll.created_at),
            })

    # 6. Archive search (conversation history)
    if "archive" in search_types:
        pattern = f"%{query}%"
        stmt = (
            select(
                EngineChatMessageArchive,
                EngineChatSessionArchive.title.label("session_title"),
                EngineChatSessionArchive.session_type.label("session_type"),
            )
            .join(
                EngineChatSessionArchive,
                EngineChatMessageArchive.session_id == EngineChatSessionArchive.id,
            )
            .where(
                EngineChatMessageArchive.content.ilike(pattern),
                EngineChatMessageArchive.role.in_(["user", "assistant"]),
                memory_scope.readable(EngineChatSessionArchive, reader),
            )
            .order_by(EngineChatMessageArchive.created_at.desc())
            .limit(limit)
        )
        result = await db.execute(stmt)
        for row in result.all():
            msg = row[0]
            session_title = row[1] or "Untitled session"
            session_type = row[2] or "chat"
            results.append({
                "type": "archived_conversation",
                "id": str(msg.id),
                "title": f"[{msg.role}] {session_title}",
                "content": (msg.content or "")[:500],
                "category": session_type,
                "relevance": 0.65,
                "session_id": str(msg.session_id),
                "role": msg.role,
                "created_at": _dt_iso_utc(msg.created_at),
            })

    results.sort(key=lambda r: r.get("relevance", 0), reverse=True)
    type_counts: dict[str, int] = {}
    for r in results:
        type_counts[r["type"]] = type_counts.get(r["type"], 0) + 1

    return {
        "query": query,
        "results": results[:limit * 2],
        "total": len(results),
        "by_type": type_counts,
        "withheld": memory_scope.add_counts(*[
            await memory_scope.withheld(db, model, reader)
            for part, model in (("semantic", SemanticMemory), ("kv", Memory), ("archive", EngineChatSessionArchive))
            if part in search_types]),
        **({"not_searched": not_searched} if not_searched else {}),
    }


# ── One item of a /memory-search answer, whole (S-188) ───────────────────────

def _stored_text(value: Any) -> str:
    """A stored value as the text the item panel shows: a string as it is, anything else as JSON."""
    if value is None or isinstance(value, str):
        return value or ""
    return json_lib.dumps(value, ensure_ascii=False, indent=2, default=str)


def _known(**fields: Any) -> dict[str, Any]:
    return {key: value for key, value in fields.items() if value is not None}


def _item_readers() -> dict[str, tuple[Any, Any]]:
    """Type of a /memory-search result → the model that holds the row, and what the row shows."""
    return {
        "semantic_memory": (SemanticMemory, lambda m: dict(
            title=m.summary or (m.content or "")[:80], text=m.content, source=m.source, category=m.category,
            importance=m.importance, created_at=m.created_at, accessed_at=m.accessed_at,
            access_count=m.access_count, metadata=m.metadata_json or {})),
        "kv_memory": (Memory, lambda m: dict(
            title=m.key, text=_stored_text(m.value), category=m.category,
            created_at=m.created_at, updated_at=m.updated_at, metadata={})),
        "working_memory": (WorkingMemory, lambda m: dict(
            title=f"{m.category}/{m.key}", text=_stored_text(m.value), source=m.source, category=m.category,
            importance=m.importance, created_at=m.created_at, updated_at=m.updated_at, accessed_at=m.accessed_at,
            access_count=m.access_count, metadata=_known(ttl_hours=m.ttl_hours, checkpoint_id=m.checkpoint_id))),
        "thought": (Thought, lambda m: dict(
            title=(m.content or "")[:80], text=m.content, category=m.category,
            created_at=m.created_at, metadata=m.metadata_json or {})),
        "lesson": (LessonLearned, lambda m: dict(
            title=m.error_pattern, text=m.resolution, source=m.skill_name, category=m.skill_name or "general",
            created_at=m.created_at, updated_at=m.last_occurred,
            metadata=_known(error_type=m.error_type, occurrences=m.occurrences, effectiveness=m.effectiveness,
                            resolution_code=m.resolution_code, context=m.context or None))),
        "archived_conversation": (EngineChatMessageArchive, lambda m: dict(
            title=f"[{m.role}] message of an archived session", text=m.content, source=m.agent_id,
            created_at=m.created_at, metadata=_known(session_id=str(m.session_id), role=m.role, model=m.model))),
    }


_ITEM_FIELDS = ("title", "text", "source", "category", "importance", "created_at", "updated_at",
                "accessed_at", "access_count", "metadata")
_ITEM_DATES = ("created_at", "updated_at", "accessed_at")


@router.get("/memory-search/item")
async def read_memory_item(
    item_type: str = Query(..., alias="type", max_length=50, description="type of a /memory-search result"),
    item_id: uuid.UUID = Query(..., alias="id"),
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """One item of a /memory-search answer, whole: text, source, category, importance, dates, metadata.

    One SELECT and no write (S-181a). The operator opening an item is not an access by Aria:
    ``accessed_at`` and ``access_count`` are answered as stored and stay as they are. A field
    that the item's store does not hold is null.
    """
    readers = _item_readers()
    if item_type not in readers:
        raise HTTPException(status_code=400, detail=f"Unknown item type; known: {', '.join(readers)}")
    model, shown = readers[item_type]
    reader = memory_scope.as_scope(scope).reader
    stmt = select(model).where(model.id == item_id)
    if item_type == "archived_conversation":
        stmt = stmt.join(
            EngineChatSessionArchive,
            model.session_id == EngineChatSessionArchive.id,
        ).where(memory_scope.readable(EngineChatSessionArchive, reader))
    rows = (await db.execute(stmt.limit(1))).scalars().all()
    if not rows:
        raise HTTPException(status_code=404, detail="Item not found")
    if item_type != "archived_conversation" and memory_scope.is_withheld(rows[0], reader):
        raise HTTPException(status_code=404, detail=memory_scope.withheld_row(rows[0]))
    fields = shown(rows[0])
    item = {key: fields.get(key) for key in _ITEM_FIELDS}
    item.update({key: _dt_iso_utc(item[key]) for key in _ITEM_DATES})
    return {"type": item_type, "id": str(item_id), **item}


# ===========================================================================
# Archive Conversation Search — dedicated endpoint
# ===========================================================================


@router.get("/archive-search")
async def search_archived_conversations(
    query: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(20, ge=1, le=100),
    role: str | None = Query(None, description="Filter by role: user, assistant"),
    session_type: str | None = Query(None, description="Filter by session type"),
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """Search archived conversation messages by text content."""
    pattern = f"%{query}%"
    stmt = (
        select(
            EngineChatMessageArchive,
            EngineChatSessionArchive.title.label("session_title"),
            EngineChatSessionArchive.session_type.label("s_type"),
            EngineChatSessionArchive.agent_id.label("agent"),
        )
        .join(
            EngineChatSessionArchive,
            EngineChatMessageArchive.session_id == EngineChatSessionArchive.id,
        )
        .where(
            EngineChatMessageArchive.content.ilike(pattern),
            EngineChatMessageArchive.role.in_(["user", "assistant"]),
            memory_scope.readable(EngineChatSessionArchive, memory_scope.as_scope(scope).reader),
        )
    )
    if role:
        stmt = stmt.where(EngineChatMessageArchive.role == role)
    if session_type:
        stmt = stmt.where(EngineChatSessionArchive.session_type == session_type)

    stmt = stmt.order_by(EngineChatMessageArchive.created_at.desc()).limit(limit)
    result = await db.execute(stmt)

    messages = []
    for row in result.all():
        msg = row[0]
        messages.append({
            "id": str(msg.id),
            "session_id": str(msg.session_id),
            "session_title": row[1] or "Untitled",
            "session_type": row[2] or "chat",
            "agent": row[3],
            "role": msg.role,
            "content": (msg.content or "")[:1000],
            "created_at": _dt_iso_utc(msg.created_at),
        })

    return {
        "query": query,
        "results": messages,
        "total": len(messages),
        "withheld": await memory_scope.withheld(db, EngineChatSessionArchive, memory_scope.as_scope(scope).reader),
    }


@router.get("/archive-semantic-search")
async def semantic_search_archived_conversations(
    query: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(20, ge=1, le=100),
    role: str | None = Query(None, description="Filter by role: user, assistant"),
    session_type: str | None = Query(None, description="Filter by session type"),
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """Search indexed archive messages locally, without changing text-search behavior."""
    import httpx
    from aria_engine.local_embedding import embed_locally
    from aria_engine.memory_cache import SEMANTIC_MEMORY_MIN_SIMILARITY

    try:
        embedding = await embed_locally(query, purpose="query")
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Local archive embedding failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Local archive embedding is unavailable.") from exc

    reader = memory_scope.as_scope(scope).reader
    distance = EngineChatMessageArchive.embedding.cosine_distance(embedding).label("distance")
    stmt = (
        select(EngineChatMessageArchive, distance, EngineChatSessionArchive.title,
               EngineChatSessionArchive.session_type, EngineChatSessionArchive.agent_id)
        .join(EngineChatSessionArchive, EngineChatMessageArchive.session_id == EngineChatSessionArchive.id)
        .where(
            EngineChatMessageArchive.embedding.is_not(None),
            EngineChatMessageArchive.metadata_json["embedding_space"].astext == _get_embedding_space(),
            EngineChatMessageArchive.role.in_(["user", "assistant"]),
            memory_scope.readable(EngineChatSessionArchive, reader),
        )
    )
    if role:
        stmt = stmt.where(EngineChatMessageArchive.role == role)
    if session_type:
        stmt = stmt.where(EngineChatSessionArchive.session_type == session_type)
    stmt = stmt.order_by("distance").limit(limit)
    rows = await _vector_rows(db, stmt, limit, True, "GET /archive-semantic-search")
    messages = []
    for msg, dist, title, kind, agent in rows:
        if dist is None or not math.isfinite(dist) or 1 - dist < SEMANTIC_MEMORY_MIN_SIMILARITY:
            continue
        messages.append({
            "id": str(msg.id), "session_id": str(msg.session_id),
            "session_title": title or "Untitled", "session_type": kind or "chat",
            "agent": agent, "role": msg.role, "content": (msg.content or "")[:1000],
            "created_at": _dt_iso_utc(msg.created_at), "similarity": round(1 - dist, 4),
        })
    return {
        "query": query, "results": messages, "total": len(messages),
        "withheld": await memory_scope.withheld(db, EngineChatSessionArchive, reader),
    }


# ===========================================================================
# Memory Timeline — S-32
# ===========================================================================


@router.get("/memory-timeline")
async def get_memory_timeline(
    hours: int = Query(168, ge=1, le=720, description="Hours lookback (default 7 days)"),
    bucket_hours: int = Query(1, ge=1, le=24),
    db: AsyncSession = Depends(get_db),
    scope: Any = Depends(caller_scope),
):
    """Time-bucketed memory creation data for Chart.js timeline charts."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    readable = memory_scope.readable(SemanticMemory, memory_scope.as_scope(scope).reader)

    sem_stmt = (
        select(
            func.date_trunc("hour", SemanticMemory.created_at).label("bucket"),
            func.count().label("count"),
            func.avg(SemanticMemory.importance).label("avg_importance"),
        )
        .where(SemanticMemory.created_at >= cutoff, readable)
        .group_by("bucket")
        .order_by("bucket")
    )
    sem_result = await db.execute(sem_stmt)
    sem_buckets = [
        {"t": _dt_iso_utc(r.bucket), "count": r.count, "avg_imp": round(float(r.avg_importance or 0), 3)}
        for r in sem_result.all()
    ]

    wm_stmt = (
        select(
            func.date_trunc("hour", WorkingMemory.created_at).label("bucket"),
            func.count().label("count"),
        )
        .where(WorkingMemory.created_at >= cutoff)
        .group_by("bucket")
        .order_by("bucket")
    )
    wm_result = await db.execute(wm_stmt)
    wm_buckets = [{"t": _dt_iso_utc(r.bucket), "count": r.count} for r in wm_result.all()]

    th_stmt = (
        select(
            func.date_trunc("hour", Thought.created_at).label("bucket"),
            func.count().label("count"),
        )
        .where(Thought.created_at >= cutoff)
        .group_by("bucket")
        .order_by("bucket")
    )
    th_result = await db.execute(th_stmt)
    th_buckets = [{"t": _dt_iso_utc(r.bucket), "count": r.count} for r in th_result.all()]

    ttl_stmt = (
        select(WorkingMemory)
        .where(WorkingMemory.ttl_hours.isnot(None))
        .order_by(WorkingMemory.importance.desc())
        .limit(50)
    )
    ttl_result = await db.execute(ttl_stmt)
    ttl_items = []
    now = datetime.now(timezone.utc)
    for wm in ttl_result.scalars().all():
        expires_at = (
            wm.created_at + timedelta(hours=wm.ttl_hours)
            if wm.created_at and wm.ttl_hours
            else None
        )
        remaining_hours = (
            (expires_at - now).total_seconds() / 3600
            if expires_at and expires_at > now
            else 0
        )
        ttl_items.append({
            "id": str(wm.id),
            "key": f"{wm.category}/{wm.key}",
            "importance": wm.importance,
            "ttl_hours": wm.ttl_hours,
            "remaining_hours": round(remaining_hours, 1),
            "expired": remaining_hours <= 0,
            "created_at": _dt_iso_utc(wm.created_at),
        })

    heatmap_stmt = (
        select(
            func.extract("dow", SemanticMemory.created_at).label("dow"),
            func.extract("hour", SemanticMemory.created_at).label("hour"),
            func.count().label("count"),
        )
        .where(SemanticMemory.created_at >= cutoff, readable)
        .group_by("dow", "hour")
    )
    heatmap_result = await db.execute(heatmap_stmt)
    heatmap = [
        {"dow": int(r.dow), "hour": int(r.hour), "count": r.count}
        for r in heatmap_result.all()
    ]

    return {
        "semantic_timeline": sem_buckets,
        "working_memory_timeline": wm_buckets,
        "thoughts_timeline": th_buckets,
        "ttl_countdowns": ttl_items,
        "creation_heatmap": heatmap,
        "period_hours": hours,
        "bucket_hours": bucket_hours,
    }


# ===========================================================================
# Memory Consolidation Dashboard — S-35
# ===========================================================================


@router.get("/memory-consolidation")
async def get_memory_consolidation_dashboard(
    db: AsyncSession = Depends(get_db),
    scope: Any = Depends(caller_scope),
):
    """Memory consolidation dashboard: file tier counts, source distribution, promo candidates."""
    from pathlib import Path

    def _scan_tier(tier_path: Path) -> dict:
        if not tier_path.exists():
            return {"count": 0, "total_bytes": 0, "newest": 0, "oldest": 0}
        files = [f for f in tier_path.rglob("*") if f.is_file()]
        file_stats = [f.stat() for f in files]
        return {
            "count": len(file_stats),
            "total_bytes": sum(s.st_size for s in file_stats),
            "newest": max((s.st_mtime for s in file_stats), default=0),
            "oldest": min((s.st_mtime for s in file_stats), default=0),
        }

    base = Path(os.environ.get("ARIA_MEMORIES_PATH", "/aria_memories"))
    tier_names = ["surface", "medium", "deep"]
    candidate_roots = [base, base / "memory"]

    def _tier_dir_score(root: Path) -> int:
        return sum(1 for tier in tier_names if (root / tier).exists())

    tier_root = max(candidate_roots, key=_tier_dir_score)
    if _tier_dir_score(tier_root) == 0:
        tier_root = base / "memory" if (base / "memory").exists() else base
    tiers = {}
    for tier in tier_names:
        tiers[tier] = await asyncio.to_thread(_scan_tier, tier_root / tier)

    readable = memory_scope.readable(SemanticMemory, memory_scope.as_scope(scope).reader)
    source_stmt = select(
        SemanticMemory.source,
        func.count().label("count"),
        func.avg(SemanticMemory.importance).label("avg_importance"),
    ).where(readable).group_by(SemanticMemory.source)
    source_result = await db.execute(source_stmt)
    sources = {
        (r.source or "unknown"): {
            "count": r.count,
            "avg_importance": round(float(r.avg_importance or 0), 3),
        }
        for r in source_result.all()
    }

    cutoff_24h = datetime.now(timezone.utc) - timedelta(hours=24)
    recent_stmt = (
        select(SemanticMemory)
        .where(SemanticMemory.created_at >= cutoff_24h, readable)
        .order_by(SemanticMemory.created_at.desc())
        .limit(20)
    )
    recent_result = await db.execute(recent_stmt)
    recent_memories = [
        {
            "id": str(m.id),
            "summary": (m.summary or m.content or "")[:120],
            "category": m.category,
            "source": m.source,
            "importance": m.importance,
            "created_at": _dt_iso_utc(m.created_at),
        }
        for m in recent_result.scalars().all()
    ]

    promo_stmt = (
        select(WorkingMemory)
        .where(WorkingMemory.importance >= 0.7)
        .order_by(WorkingMemory.importance.desc())
        .limit(15)
    )
    promo_result = await db.execute(promo_stmt)
    promotion_candidates = [
        {
            "id": str(wm.id),
            "key": f"{wm.category}/{wm.key}",
            "importance": wm.importance,
            "access_count": wm.access_count,
            "created_at": _dt_iso_utc(wm.created_at),
        }
        for wm in promo_result.scalars().all()
    ]

    category_stmt = select(
        SemanticMemory.category,
        func.count().label("count"),
        func.avg(func.length(SemanticMemory.content)).label("avg_content_len"),
        func.avg(func.length(SemanticMemory.summary)).label("avg_summary_len"),
    ).where(readable).group_by(SemanticMemory.category)
    cat_result = await db.execute(category_stmt)
    compression_stats: dict = {}
    for r in cat_result.all():
        content_len = float(r.avg_content_len or 0)
        summary_len = float(r.avg_summary_len or 0)
        ratio = round(summary_len / content_len, 2) if content_len > 0 else 0
        compression_stats[r.category] = {
            "count": r.count,
            "avg_content_len": round(content_len),
            "avg_summary_len": round(summary_len),
            "compression_ratio": ratio,
        }

    semantic_total = (await db.execute(select(func.count()).select_from(SemanticMemory).where(readable))).scalar() or 0

    return {
        "file_tiers": tiers,
        "file_tier_root": str(tier_root),
        "semantic_total": int(semantic_total),
        "source_distribution": sources,
        "recent_consolidations": recent_memories,
        "promotion_candidates": promotion_candidates,
        "compression_stats": compression_stats,
    }


# ===========================================================================
# Memory Cache Analytics — AA++++ dashboard endpoint
# ===========================================================================

from aria_engine import cache_snapshots  # noqa: E402

# where the counters of a process in the answer come from
LIVE = "live"                    # the memory of this process
SNAPSHOT = "snapshot"            # the newest row the process wrote
NOT_AVAILABLE = "not_available"  # the process wrote no row yet


def _snapshot_session():
    from db.session import AsyncSessionLocal

    return AsyncSessionLocal()


_api_counters = cache_snapshots.CounterSnapshots(cache_snapshots.API, _snapshot_session)


async def persist_memory_cache_snapshot() -> bool:
    """Keep the cache counters of this process for the dashboard of the next start (S-181a, S-15K).

    Called when the API stops, and by ``memory_cache_snapshot_loop`` between two stops. The row of
    this start is written once and then brought up to date; GET /memory-cache/analytics writes
    nothing. Returns False when the counters did not move since the last write.
    """
    return await _api_counters.write_if_changed()


async def memory_cache_snapshot_loop() -> None:
    """The timer of the API process (S-15K): a failure is logged and the timer goes on."""
    await _api_counters.run()


def _process_counters(process: str, stats: dict | None, source: str, as_of: str | None) -> dict:
    """The counters of one process as the route answers them; None where there are none."""
    stats = stats or {}
    return {
        "process": process, "source": source, "started_at": stats.get("started_at"), "as_of": as_of,
        "total_hits": stats.get("total_hits"), "total_misses": stats.get("total_misses"),
        "total_items": stats.get("total_items"), "hit_rate": stats.get("overall_hit_rate"),
    }


def _snapshot_stats(row) -> dict:
    """The counters a snapshot row holds: its ``cache_stats``, or its columns for a row without them."""
    return (row.details or {}).get("cache_stats") or {
        "total_hits": row.total_hits, "total_misses": row.total_misses,
        "total_items": row.total_items, "overall_hit_rate": row.hit_rate,
    }


def _snapshot_counters(process: str, row) -> dict:
    written = (row.details or {}).get(cache_snapshots.WRITTEN_KEY)
    as_of = written or (row.created_at.isoformat() if row.created_at else None)
    return _process_counters(process, _snapshot_stats(row), SNAPSHOT, as_of)


def _sum_of(processes: list[dict]) -> dict:
    """The counters of the processes that have some, added."""
    known = [entry for entry in processes if entry["source"] != NOT_AVAILABLE]
    hits, misses = (sum(entry[name] or 0 for entry in known) for name in ("total_hits", "total_misses"))
    return {
        "total_hits": hits, "total_misses": misses,
        "total_items": sum(entry["total_items"] or 0 for entry in known),
        "hit_rate": round(hits / (hits + misses), 4) if hits + misses else 0.0,
        "processes": [entry["process"] for entry in known],
    }


def _of_process(process: str):
    """Filter: the snapshots of a process. A row written before S-15K names none: the API wrote it."""
    named = CacheMetricSnapshot.details[cache_snapshots.PROCESS_KEY].astext
    if process == cache_snapshots.API:
        named = func.coalesce(named, cache_snapshots.API)
    return named == process


async def _newest_snapshot(db: AsyncSession, process: str):
    """The newest snapshot of a process, whatever its age; None when it wrote none."""
    rows = (await db.execute(
        select(CacheMetricSnapshot)
        .where(CacheMetricSnapshot.cache_type == cache_snapshots.MEMORY, _of_process(process))
        .order_by(CacheMetricSnapshot.created_at.desc())
        .limit(1)
    )).scalars().all()
    return rows[0] if rows else None


@router.get("/memory-cache/analytics")
async def memory_cache_analytics(
    hours: int = Query(24, ge=1, le=720),
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """
    Return full memory cache analytics: live cache stats, access log,
    and memory store totals for the Memory Cache dashboard.
    Accepts ``hours`` query param to filter DB data (default 24h).
    """
    from datetime import timedelta
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    readable = memory_scope.readable(SemanticMemory, memory_scope.as_scope(scope).reader)
    # ── 1. Live cache stats (in-process) ─────────────────────────────────
    cache_stats = None
    access_log = []
    latency_stats = None
    vector_health = None
    timeseries = []
    try:
        from aria_engine.memory_cache import get_memory_cache
        _mcache = get_memory_cache()
        cache_stats = _mcache.stats
        access_log = _mcache.get_access_log(limit=200)
        latency_stats = _mcache.get_latency_stats()
        vector_health = _mcache.get_vector_health()
        timeseries = _mcache.get_timeseries(last_n=60)
    except Exception:
        pass

    # ── 1b. The counters are written by the process that counts them, when it stops and on its
    #        timer (aria_engine/cache_snapshots.py): a look at this page writes nothing (S-181a).

    # ── 1c. After a restart the counters of this process are empty: the newest snapshot of the
    #        API process is answered, and the answer says so (S-15K). The live counters are a
    #        dict of zeros, never None: testing them for None left the zeros in the answer.
    source = LIVE
    api_counters = _process_counters(cache_snapshots.API, cache_stats, LIVE, datetime.now(timezone.utc).isoformat())
    if cache_snapshots.counted(cache_stats) == 0:
        latest = await _newest_snapshot(db, cache_snapshots.API)
        if latest is not None:
            source = SNAPSHOT
            details = latest.details or {}
            cache_stats = _snapshot_stats(latest)
            latency_stats = details.get("latency_stats") or latency_stats
            vector_health = details.get("vector_health") or vector_health
            api_counters = _snapshot_counters(cache_snapshots.API, latest)
        elif cache_stats is None:
            source = NOT_AVAILABLE
            api_counters = _process_counters(cache_snapshots.API, None, NOT_AVAILABLE, None)
        fallback_rows = (await db.execute(
            select(CacheMetricSnapshot)
            .where(CacheMetricSnapshot.cache_type == cache_snapshots.MEMORY, _of_process(cache_snapshots.API))
            .where(CacheMetricSnapshot.created_at >= since)
            .order_by(CacheMetricSnapshot.created_at.desc())
            .limit(60)
        )).scalars().all()
        if fallback_rows and not timeseries:
            # Rebuild timeseries from snapshot history
            for row in reversed(fallback_rows):
                ts_tail = (row.details or {}).get("timeseries_tail", [])
                timeseries.extend(ts_tail)
            # Deduplicate by time key
            seen_times = set()
            deduped = []
            for entry in timeseries:
                t = entry.get("time", "")
                if t not in seen_times:
                    seen_times.add(t)
                    deduped.append(entry)
            timeseries = deduped[-60:]

    # ── 1d. The engine counts in its own process: its newest snapshot is all this process knows.
    engine_row = await _newest_snapshot(db, cache_snapshots.ENGINE)
    engine_counters = (
        _snapshot_counters(cache_snapshots.ENGINE, engine_row) if engine_row is not None
        else _process_counters(cache_snapshots.ENGINE, None, NOT_AVAILABLE, None)
    )
    processes = [api_counters, engine_counters]

    # ── 2. Memory store totals (within time window) ──────────────────────
    semantic_count = (await db.execute(
        select(func.count()).select_from(SemanticMemory).where(readable, SemanticMemory.created_at >= since)
    )).scalar() or 0
    working_count = (await db.execute(
        select(func.count()).select_from(WorkingMemory).where(WorkingMemory.created_at >= since)
    )).scalar() or 0
    kv_count = (await db.execute(
        select(func.count()).select_from(Memory).where(Memory.created_at >= since)
    )).scalar() or 0
    thought_count = (await db.execute(
        select(func.count()).select_from(Thought).where(Thought.created_at >= since)
    )).scalar() or 0
    lesson_count = (await db.execute(
        select(func.count()).select_from(LessonLearned).where(LessonLearned.created_at >= since)
    )).scalar() or 0

    # ── Memory creation timeline (hourly buckets) ────────────────────────
    bucket = func.date_trunc("hour", SemanticMemory.created_at)
    timeline_stmt = (
        select(bucket.label("bucket"), func.count().label("count"))
        .where(readable, SemanticMemory.created_at >= since)
        .group_by(bucket)
        .order_by(bucket)
    )
    timeline_rows = (await db.execute(timeline_stmt)).all()
    memory_timeline = [
        {"time": r.bucket.isoformat() if r.bucket else "", "count": r.count}
        for r in timeline_rows
    ]

    # ── 3. Semantic memory category breakdown (within time window) ───────
    cat_stmt = (
        select(SemanticMemory.category, func.count().label("count"))
        .where(readable)
        .where(SemanticMemory.created_at >= since)
        .group_by(SemanticMemory.category)
        .order_by(func.count().desc())
    )
    cat_rows = (await db.execute(cat_stmt)).all()
    category_distribution = [{"category": r.category or "uncategorized", "count": r.count} for r in cat_rows]

    # ── 4. Source distribution (within time window) ──────────────────────
    src_stmt = (
        select(SemanticMemory.source, func.count().label("count"))
        .where(readable)
        .where(SemanticMemory.created_at >= since)
        .group_by(SemanticMemory.source)
        .order_by(func.count().desc())
        .limit(20)
    )
    src_rows = (await db.execute(src_stmt)).all()
    source_distribution = [{"source": r.source or "unknown", "count": r.count} for r in src_rows]

    # ── 5. Access frequency (top-accessed semantic memories) ─────────────
    top_stmt = (
        select(
            SemanticMemory.id,
            SemanticMemory.summary,
            SemanticMemory.category,
            SemanticMemory.access_count,
            SemanticMemory.accessed_at,
        )
        .where(readable)
        .where(SemanticMemory.access_count > 0)
        .where(SemanticMemory.created_at >= since)
        .order_by(SemanticMemory.access_count.desc())
        .limit(20)
    )
    top_rows = (await db.execute(top_stmt)).all()
    top_accessed = [
        {
            "id": str(r.id),
            "summary": (r.summary or "")[:80],
            "category": r.category,
            "access_count": r.access_count,
            "last_accessed": r.accessed_at.isoformat() if r.accessed_at else None,
        }
        for r in top_rows
    ]

    # ── 6. Recent memories (last 20) ────────────────────────────────────
    recent_stmt = (
        select(SemanticMemory.id, SemanticMemory.summary, SemanticMemory.category, SemanticMemory.created_at)
        .where(readable)
        .where(SemanticMemory.created_at >= since)
        .order_by(SemanticMemory.created_at.desc())
        .limit(20)
    )
    recent_rows = (await db.execute(recent_stmt)).all()
    recent_memories = [
        {
            "id": str(r.id),
            "summary": (r.summary or "")[:80],
            "category": r.category,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in recent_rows
    ]

    # ── 7. Access log analytics ──────────────────────────────────────────
    tier_hits = {"embedding": 0, "semantic_search": 0, "memory_graph": 0}
    tier_misses = {"embedding": 0, "semantic_search": 0, "memory_graph": 0}
    for entry in access_log:
        tier = entry.get("tier", "")
        if entry.get("result") == "hit":
            tier_hits[tier] = tier_hits.get(tier, 0) + 1
        else:
            tier_misses[tier] = tier_misses.get(tier, 0) + 1

    tier_analytics = {}
    for tier in ("embedding", "semantic_search", "memory_graph"):
        h, m = tier_hits.get(tier, 0), tier_misses.get(tier, 0)
        total = h + m
        tier_analytics[tier] = {
            "hits": h,
            "misses": m,
            "total": total,
            "hit_rate": round(h / total, 4) if total else 0.0,
        }

    return {
        "cache_stats": cache_stats,
        "cache_stats_source": source,
        "processes": processes,
        "totals": _sum_of(processes),
        "tier_analytics": tier_analytics,
        "access_log_recent": access_log[-50:],
        "latency_stats": latency_stats,
        "vector_health": vector_health,
        "timeseries": timeseries,
        "memory_totals": {
            "semantic": semantic_count,
            "working": working_count,
            "kv": kv_count,
            "thought": thought_count,
            "lesson": lesson_count,
            "total": semantic_count + working_count + kv_count + thought_count + lesson_count,
        },
        "category_distribution": category_distribution,
        "source_distribution": source_distribution,
        "top_accessed": top_accessed,
        "recent_memories": recent_memories,
        "memory_timeline": memory_timeline,
        "period_hours": hours,
    }


@router.post("/memory-cache/invalidate")
async def invalidate_memory_cache():
    """Manually invalidate the full memory cache."""
    try:
        from aria_engine.memory_cache import get_memory_cache
        count = get_memory_cache().invalidate_all()
        return {"invalidated": count, "status": "ok"}
    except Exception as e:
        return {"invalidated": 0, "status": "error", "error": str(e)}


@router.post("/memory-cache/warmup")
async def warmup_memory_cache(
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    """
    Warm the embedding cache (Tier 1) by generating embeddings for
    recent semantic memories. Runs in the same worker process that
    will later serve analytics, so cached data is immediately visible.
    """
    stmt = (
        select(SemanticMemory.summary)
        .where(SemanticMemory.summary.isnot(None))
        .order_by(SemanticMemory.created_at.desc())
        .limit(min(limit, 200))
    )
    rows = (await db.execute(stmt)).scalars().all()

    cached = 0
    errors = 0
    for summary in rows:
        if not summary or not summary.strip():
            continue
        try:
            await generate_embedding(summary, purpose="document")
            cached += 1
        except Exception:
            errors += 1

    try:
        from aria_engine.memory_cache import get_memory_cache
        stats = get_memory_cache().stats
    except Exception:
        stats = None

    return {
        "warmed": cached,
        "errors": errors,
        "total_memories": len(rows),
        "cache_stats": stats,
        "status": "ok",
    }
