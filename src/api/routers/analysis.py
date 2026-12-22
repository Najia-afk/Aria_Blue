"""
Analysis endpoints — Patterns, Compression, Seed.

Provides REST endpoints that integrate with
aria_skills/{pattern_recognition,memory_compression}.
Compression is done in its skill. Pattern detection reads tables, so it runs here
(pattern_detection.py) and keeps its findings in their own store (pattern_findings.py).

Sentiment endpoints have been extracted to routers/sentiment.py.
"""

import hashlib
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from aria_engine import memory_scope
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import (
    ActivityLog,
    EngineCronJob,
    EngineChatMessageArchive,
    EngineChatSessionArchive,
    SemanticMemory,
    Thought,
    WorkingMemory,
)
from deps import get_db
import pattern_detection
import pattern_findings

# S-164: the one embedding function. A failure raises; nothing is stored in place of a vector.
from aria_engine.embeddings import embed_text as _generate_embedding, embedding_metadata
from aria_engine.job_attributes import ORIGIN_KEY
from aria_engine.seed_text import activity_record, is_tool_call_text

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/analysis", tags=["Analysis"])


def _compact_text(text: str | None, limit: int = 280) -> str:
    value = " ".join((text or "").split())
    if len(value) <= limit:
        return value
    return value[: max(0, limit - 1)].rstrip() + "…"


def _build_archived_session_memory(session, messages: list[Any]) -> tuple[str, str]:
    """Build a concise semantic-memory payload for an archived session.

    Captures a richer conversation excerpt so participant names and key
    exchanges survive into semantic memory (enables recall by name).
    """
    title = (session.title or "").strip()
    user_topics: list[str] = []
    assistant_excerpts: list[str] = []
    tool_names: list[str] = []
    seen_tools: set[str] = set()

    for msg in messages:
        if msg.role == "user" and msg.content and len(user_topics) < 5:
            user_topics.append(_compact_text(msg.content, 300))
        elif msg.role == "assistant" and msg.content and len(assistant_excerpts) < 3:
            assistant_excerpts.append(_compact_text(msg.content, 300))

        if isinstance(msg.tool_calls, list):
            for call in msg.tool_calls:
                if not isinstance(call, dict):
                    continue
                function = call.get("function") if isinstance(call.get("function"), dict) else {}
                name = call.get("name") or function.get("name")
                if not isinstance(name, str) or not name or name in seen_tools:
                    continue
                seen_tools.add(name)
                tool_names.append(name)
                if len(tool_names) >= 5:
                    break

    if not title and not user_topics and not assistant_excerpts:
        return "", ""

    label = title or f"{session.agent_id} {session.session_type} session"
    summary = _compact_text(f"Archived session: {label}", 100)

    parts = [
        f"Archived session: {label}",
        f"Agent: {session.agent_id}",
        f"Type: {session.session_type}",
        f"Messages: {session.message_count or len(messages)}",
    ]
    if session.model:
        parts.append(f"Model: {session.model}")
    if user_topics:
        parts.append("User messages:")
        parts.extend(f"- {topic}" for topic in user_topics)
    if assistant_excerpts:
        parts.append("Assistant responses:")
        parts.extend(f"- {excerpt}" for excerpt in assistant_excerpts)
    if tool_names:
        parts.append("Tools used: " + ", ".join(tool_names))

    return "\n".join(parts), summary








# ── Request / Response Schemas ──────────────────────────────────────────────

class PatternDetectionRequest(BaseModel):
    memories: list[dict[str, Any]] | None = None
    min_confidence: float = Field(0.3, ge=0, le=1)
    store: bool = True
    # What api_client__detect_patterns sends: only the memories of this category, at most this many.
    category: str | None = None
    limit: int | None = None


class CompressionRequest(BaseModel):
    memories: list[dict[str, Any]] = Field(..., min_items=5)
    store_semantic: bool = True


class SessionCompressionRequest(BaseModel):
    hours_back: int = Field(6, ge=1, le=48)


# ── Pattern Endpoints ──────────────────────────────────────────────────────

@router.post("/patterns/detect")
async def detect_patterns(req: PatternDetectionRequest, db: AsyncSession = Depends(get_db)):
    """Find what recurs in the tickets, the job runs, the tool calls and the memories (15-P).

    ``store`` keeps the findings in aria_data.pattern_findings, one row per kind and subject;
    nothing is written to semantic memory. ``memories``, ``category`` and ``limit`` change what
    the subject detector reads; its findings are then answered and not kept.
    """
    return await pattern_detection.detect(
        db, memories=req.memories, category=req.category, limit=req.limit,
        min_confidence=req.min_confidence, keep=req.store,
    )


@router.get("/patterns/findings")
@router.get("/patterns/history")  # the path the page asked before the store; the same answer
async def list_pattern_findings(
    kind: str | None = None,
    trend: str | None = None,
    min_frequency: float | None = Query(None, ge=0),
    min_growth_rate: float | None = Query(None, ge=0),
    limit: int = Query(100, ge=1),
    db: AsyncSession = Depends(get_db),
):
    """The findings store, ranked, with what it holds by kind and by trend and when detection last ran."""
    return await pattern_findings.listed(
        db, kind=kind, trend=trend, min_frequency=min_frequency, min_growth_rate=min_growth_rate, limit=limit,
    )


# ── Compression Endpoints ──────────────────────────────────────────────────

@router.post("/compression/run")
async def run_compression(req: CompressionRequest, db: AsyncSession = Depends(get_db)):
    """Run memory compression on provided memories."""
    from aria_skills.memory_compression import (
        MemoryEntry, MemoryCompressor, CompressionManager)

    mem_objects = [MemoryEntry.from_dict(m) for m in req.memories]
    compressor = MemoryCompressor()
    manager = CompressionManager(compressor)
    result = await manager.process_all(mem_objects)

    # Store compressed summaries
    stored_ids = []
    if req.store_semantic:
        for cm in manager.compressed_store:
            try:
                embedding = await _generate_embedding(cm.summary)
            except Exception:
                logger.warning("Embedding generation failed for compression — skipping")
                continue
            mem = SemanticMemory(
                content=cm.summary,
                summary=cm.summary[:100],
                category=f"compressed_{cm.tier}",
                embedding=embedding,
                importance=0.7 if cm.tier == "archive" else 0.5,
                source="compression_api",
                metadata_json={
                    **embedding_metadata(),
                    "tier": cm.tier,
                    "original_count": cm.original_count,
                    "key_entities": cm.key_entities,
                    "key_facts": cm.key_facts,
                },
            )
            db.add(mem)
        await db.commit()

    return {
        "compressed": result.success,
        "memories_processed": result.memories_processed,
        "compression_ratio": round(result.compression_ratio, 3),
        "tokens_saved_estimate": result.tokens_saved_estimate,
        "tiers_updated": result.tiers_updated,
        "summaries": [cm.to_dict() for cm in manager.compressed_store],
    }


@router.get("/compression/history")
async def get_compression_history(limit: int = 50, db: AsyncSession = Depends(get_db)):
    """Get stored compressed memories from semantic memory."""
    stmt = (
        select(SemanticMemory)
        .where(SemanticMemory.category.in_(["compressed_recent", "compressed_archive"]))
        .order_by(SemanticMemory.created_at.desc())
        .limit(limit)
    )
    result = await db.execute(stmt)
    items = result.scalars().all()
    return {
        "items": [
            {
                "id": str(m.id),
                "content": m.content,
                "category": m.category,
                "importance": m.importance,
                "metadata": m.metadata_json,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in items
        ],
        "total": len(items),
    }


# ── Compression Auto-Run (self-fetching, designed for cron calls) ────────────


class AutoCompressionRequest(BaseModel):
    raw_limit: int = Field(20, ge=5, le=100)
    store_semantic: bool = True
    dry_run: bool = False


@router.post("/compression/auto-run")
async def run_auto_compression(
    req: AutoCompressionRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Auto-compress working memory when count exceeds raw_limit.
    Self-fetches working memory — no memories payload needed.
    Designed for cron job invocation (every 6 hours).
    """
    from aria_skills.memory_compression import MemoryEntry, MemoryCompressor, CompressionManager

    stmt = select(WorkingMemory).order_by(WorkingMemory.updated_at.desc()).limit(200)
    rows = (await db.execute(stmt)).scalars().all()

    if len(rows) <= req.raw_limit:
        return {
            "skipped": True,
            "reason": f"Only {len(rows)} items (raw_limit={req.raw_limit}), no compression needed",
            "count": len(rows),
        }

    mem_objects = [
        MemoryEntry(
            id=str(r.id),
            content=str(r.value or r.key),
            category=r.category or "general",
            timestamp=r.updated_at or r.created_at,
            importance_score=float(r.importance if r.importance is not None else 0.5),
        )
        for r in rows
    ]

    if req.dry_run:
        return {
            "dry_run": True,
            "would_compress": len(mem_objects),
            "raw_limit": req.raw_limit,
        }

    compressor = MemoryCompressor(raw_limit=req.raw_limit)
    manager = CompressionManager(compressor)
    result = await manager.process_all(mem_objects)

    if req.store_semantic and manager.compressed_store:
        for cm in manager.compressed_store:
            try:
                embedding = await _generate_embedding(cm.summary)
            except Exception:
                logger.warning("Embedding generation failed for auto-compression — skipping")
                continue
            db.add(SemanticMemory(
                content=cm.summary,
                summary=cm.summary[:100],
                category=f"compressed_{cm.tier}",
                embedding=embedding,
                importance=0.7 if cm.tier == "archive" else 0.5,
                source="compression_auto",
                metadata_json={
                    **embedding_metadata(),
                    "tier": cm.tier,
                    "original_count": cm.original_count,
                    "key_entities": cm.key_entities,
                    "key_facts": cm.key_facts,
                },
            ))
        await db.commit()

    return {
        "skipped": False,
        "compressed": result.success,
        "memories_processed": result.memories_processed,
        "compression_ratio": round(result.compression_ratio, 3),
        "tokens_saved_estimate": getattr(result, "tokens_saved_estimate", 0),
        "tiers_updated": result.tiers_updated,
        "summaries_stored": len(manager.compressed_store),
    }


# ── Seed: backfill semantic_memories from activities + thoughts + archives ───


async def _already_stored(db: AsyncSession, source: str, content: str) -> bool:
    """S-153: whether this source already holds a row with exactly this text."""
    found = await db.execute(
        select(SemanticMemory.id)
        .where(SemanticMemory.source == source, func.md5(SemanticMemory.content) == func.md5(content))
        .limit(1)
    )
    return found.scalar_one_or_none() is not None


async def _refresh_memory_v2(db: AsyncSession) -> dict:
    """Memory v2 is in use: raw logs are not copied; new tickets, chats and days become snippets."""
    from aria_engine import knowledge_sources, memory_v2

    async def embed(texts: list[str]) -> list[list[float]]:
        return [await _generate_embedding(text) for text in texts]

    report = await memory_v2.refresh(db, embed, embedding_metadata())
    graph = await knowledge_sources.refresh(db)
    from aria_engine.memory_cache import get_memory_cache

    get_memory_cache().invalidate_semantic()
    return {"seeded": report["stored"], "skipped": report["snippets"] - report["stored"], "errors": 0,
            "reclassified": report["reclassified"], "removed": report["removed"], "near_copies": report["near_copies"],
            "old_cycle_notes": report["old_cycle_notes"], "knowledge_graph": graph, "memory_version": memory_v2.VERSION}


@router.post("/seed-memories")
async def seed_semantic_memories(
    limit: int = 200,
    skip_existing: bool = True,
    db: AsyncSession = Depends(get_db),
):
    """Backfill semantic_memories from activities, thoughts, and archives.

    Reads recent activities, thoughts, and concise archived-session summaries,
    generates embeddings via LiteLLM, and stores them in semantic_memories so pattern_recognition,
    sentiment_analysis, and unified_search have data to work with.

    An item whose text is already stored for its source is never stored again (S-153).
    ``skip_existing`` is still accepted and no longer switches that off; with ``false``
    the answer says so in ``note``.

    S-163: an activity is stored by its outcome (aria_engine.seed_text.activity_record); a bare
    label and a tool call printed as text are not stored; the answer then counts by reason, in
    ``not_stored``, what it did not store.
    """
    import logging

    from aria_engine import memory_v2

    if await memory_v2.active(db):
        return await _refresh_memory_v2(db)

    logger = logging.getLogger("aria.analysis.seed")
    seeded = 0
    skipped = already_stored = no_payload = tool_call_text = 0
    errors = 0
    batch_size = 10

        # ── 1. Thoughts → semantic_memories ──
    thought_stmt = (
        select(Thought)
        .order_by(Thought.created_at.desc())
        .limit(limit)
    )
    thoughts = (await db.execute(thought_stmt)).scalars().all()

    for i in range(0, len(thoughts), batch_size):
        batch = thoughts[i : i + batch_size]
        for t in batch:
            content = t.content.strip()
            if not content or len(content) < 10:
                skipped += 1
                continue
            if is_tool_call_text(content):
                tool_call_text += 1
                continue

            if await _already_stored(db, "seed_thoughts", content[:5000]):
                already_stored += 1
                continue

            try:
                embedding = await _generate_embedding(content[:2000])
            except Exception as e:
                logger.warning("Embedding failed for thought %s: %s — skipping", t.id, e)
                errors += 1
                continue

            cat = t.category or "general"
            # Derive origin: thoughts from user interactions vs autonomous cognition
            origin = "user" if cat in ("user_input", "security") else "autonomous"
            importance = 0.7 if origin == "user" else 0.6
            mem = SemanticMemory(
                content=content[:5000],
                summary=content[:100],
                category=f"thought_{cat}",
                embedding=embedding,
                importance=importance,
                source="seed_thoughts",
                metadata_json={
                    **embedding_metadata(),
                    "original_id": str(t.id),
                    "thought_category": cat,
                    "origin": origin,
                    "content_hash": hashlib.sha256(content.encode()).hexdigest(),
                    "created_at": t.created_at.isoformat() if t.created_at else None,
                },
            )
            db.add(mem)
            seeded += 1
        await db.commit()

        # ── 2. Activities → semantic_memories ──
    activity_stmt = (
        select(ActivityLog)
        .where(
            ActivityLog.action.notin_(["skill.health_check", "heartbeat"]),
            ActivityLog.error_message.is_(None),
        )
        .order_by(ActivityLog.created_at.desc())
        .limit(limit)
    )
    activities = (await db.execute(activity_stmt)).scalars().all()
    # Jobs whose skill logs an activity under the job's own name (cron_jobs.yaml, S-256)
    job_rows = (await db.execute(select(EngineCronJob.id, EngineCronJob.metadata_json))).all()
    job_actions = {job_id for job_id, metadata in job_rows if (metadata or {}).get(ORIGIN_KEY) == "cron"}

    for i in range(0, len(activities), batch_size):
        batch = activities[i : i + batch_size]
        for a in batch:
            details = a.details or {}
            content = activity_record(a.action, a.skill, details)
            if content is None:
                no_payload += 1
                continue
            if len(content) < 15:
                skipped += 1
                continue

            if await _already_stored(db, "seed_activities", content[:5000]):
                already_stored += 1
                continue

            try:
                embedding = await _generate_embedding(content[:2000])
            except Exception as e:
                logger.warning("Embedding failed for activity %s: %s — skipping", a.id, e)
                errors += 1
                continue

            # Classify origin from action name
            _cron_actions = {"cron_execution", "heartbeat"} | job_actions
            if a.action in _cron_actions or (a.action or "").startswith("cron_"):
                origin = "cron"
            elif a.action in ("goal_work", "goal_blocked") and (details.get("job") or details.get("cron")):
                origin = "cron"
            else:
                origin = "user"

            importance = 0.4
            if a.action.startswith("goal"):
                importance = 0.7 if origin == "user" else 0.55
            elif a.action == "cron_execution":
                importance = 0.3
            elif not a.success:
                importance = 0.6

            mem = SemanticMemory(
                content=content[:5000],
                summary=content[:100],
                category="activity",
                embedding=embedding,
                importance=importance,
                source="seed_activities",
                metadata_json={
                    **embedding_metadata(),
                    "original_id": str(a.id),
                    "action": a.action,
                    "skill": a.skill,
                    "success": a.success,
                    "origin": origin,
                    "content_hash": hashlib.sha256(content.encode()).hexdigest(),
                    "created_at": a.created_at.isoformat() if a.created_at else None,
                },
            )
            db.add(mem)
            seeded += 1
        await db.commit()

    # ── 3. Archived sessions → semantic_memories ──
    archived_limit = min(limit, 100)
    archive_stmt = (
        select(EngineChatSessionArchive)
        .where(
            EngineChatSessionArchive.message_count > 0,
            EngineChatSessionArchive.session_type.notin_(["cron", "swarm", "subagent"]),
        )
        .order_by(EngineChatSessionArchive.archived_at.desc())
        .limit(archived_limit)
    )
    archived_sessions = (await db.execute(archive_stmt)).scalars().all()

    archived_messages_by_session: dict[Any, list[EngineChatMessageArchive]] = {}
    if archived_sessions:
        archive_session_ids = [s.id for s in archived_sessions]
        archive_message_stmt = (
            select(EngineChatMessageArchive)
            .where(EngineChatMessageArchive.session_id.in_(archive_session_ids))
            .order_by(
                EngineChatMessageArchive.session_id.asc(),
                EngineChatMessageArchive.created_at.asc(),
            )
        )
        archive_messages = (await db.execute(archive_message_stmt)).scalars().all()
        for msg in archive_messages:
            archived_messages_by_session.setdefault(msg.session_id, []).append(msg)

    for i in range(0, len(archived_sessions), batch_size):
        batch = archived_sessions[i : i + batch_size]
        for s in batch:
            exists = await db.execute(
                select(func.count())
                .select_from(SemanticMemory)
                .where(SemanticMemory.source == "seed_archived_sessions")
                .where(
                    SemanticMemory.metadata_json["original_session_id"].astext == str(s.id)
                )
            )
            if (exists.scalar() or 0) > 0:
                already_stored += 1
                continue

            content, summary = _build_archived_session_memory(
                s,
                archived_messages_by_session.get(s.id, []),
            )
            if not content:
                skipped += 1
                continue

            # Two sessions can produce the same text: one row per (source, text) here too.
            if await _already_stored(db, "seed_archived_sessions", content[:5000]):
                already_stored += 1
                continue

            try:
                embedding = await _generate_embedding(content[:2000])
            except Exception as e:
                logger.warning("Embedding failed for archived session %s: %s — skipping", s.id, e)
                errors += 1
                continue

            # Classify origin — prefer metadata tag, fall back to session_type
            meta_origin = (s.metadata_json or {}).get("origin", "")
            if meta_origin == "auto":
                origin = "autonomous"     # auto_session (cron/system path)
            elif s.session_type == "interactive":
                origin = "user"
            elif s.session_type == "chat" and not meta_origin:
                origin = "mixed"          # legacy chat, no tag
            elif s.session_type == "roundtable":
                origin = "autonomous"
            else:
                origin = "autonomous"

            importance = 0.55
            if origin == "user":
                importance = 0.75
            elif origin == "mixed":
                importance = 0.6
            elif s.session_type == "roundtable":
                importance = 0.6
            if (s.message_count or 0) >= 20:
                importance = min(0.85, importance + 0.05)

            mem = SemanticMemory(
                content=content[:5000],
                summary=summary,
                category="archived_session",
                embedding=embedding,
                importance=importance,
                source="seed_archived_sessions",
                # S-175: a memory made of a session holds the class of that session.
                **memory_scope.inherited(s, s.id),
                metadata_json={
                    **embedding_metadata(),
                    "original_session_id": str(s.id),
                    "agent_id": s.agent_id,
                    "session_type": s.session_type,
                    "origin": origin,
                    "title": s.title,
                    "message_count": s.message_count,
                    "model": s.model,
                    "created_at": s.created_at.isoformat() if s.created_at else None,
                    "updated_at": s.updated_at.isoformat() if s.updated_at else None,
                    "archived_at": s.archived_at.isoformat() if s.archived_at else None,
                },
            )
            db.add(mem)
            seeded += 1
        await db.commit()

    answer = {
        "seeded": seeded,
        "skipped": skipped + already_stored + no_payload + tool_call_text,
        "errors": errors,
        "sources": {
            "thoughts": len(thoughts),
            "activities": len(activities),
            "archived_sessions": len(archived_sessions),
        },
    }
    if no_payload or tool_call_text:
        # Said only when it happened: a seed that withheld nothing answers with the keys it always had.
        answer["not_stored"] = {
            "already_stored": already_stored, "no_payload": no_payload,
            "tool_call_text": tool_call_text, "empty_or_too_short": skipped,
        }
    if not skip_existing:
        # The switch is still accepted and no longer switches anything: the answer says so.
        answer["note"] = (
            "skip_existing=false was accepted and has no effect: de-duplication is always on. "
            f"Items already stored and not stored again: {already_stored}."
        )
    return answer
