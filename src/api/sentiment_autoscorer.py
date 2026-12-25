"""
Background auto-scorer — three-phase pipeline:

  Phase 1a ➜ JSONL → session_messages   (legacy: file-based agent logs)
  Phase 1b ➜ engine chat_messages → session_messages  (live engine conversations)
  Phase 2  ➜ session_messages → sentiment_events  (semantic + LLM + lexicon)

Runs inside aria-api as an asyncio background task every 60 s.
"""

import asyncio
import glob
import hashlib
import json as json_lib
import logging
import os
import re
import time
from datetime import datetime, timezone

from sqlalchemy import select, func, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine import private_session
from aria_engine.config import AT_HOME
from aria_engine.telemetry import usage_row
from config import ARIA_AGENTS_ROOT
from db.session import AsyncSessionLocal
from aria_models.loader import get_provider_label, get_sentiment_settings
from db.models import (
    SessionMessage, SentimentEvent, EngineChatMessage, EngineChatSession,
    EngineChatMessageArchive, EngineChatSessionArchive,
)
from sentiment_scoring import SENTIMENT_METHOD, SENTIMENT_MODEL, reference_lookup, scoring_steps, session_origin

_logger = logging.getLogger("aria.sentiment_autoscorer")

# The scorer's numbers are the catalog's (aria_models/models.yaml, sentiment.scorer); the method
# and the model override are read once, in sentiment_scoring.
_SCORER = get_sentiment_settings()["scorer"]
INTERVAL_SECONDS = _SCORER["interval_seconds"]
BATCH_SIZE = _SCORER["batch_size"]
MIN_CHARS = 8
LLM_TIMEOUT_SECONDS = _SCORER["llm_timeout_seconds"]
SEMANTIC_TIMEOUT_SECONDS = _SCORER["semantic_timeout_seconds"]
COMMIT_EVERY = 5
_ENGINE_SYNC_V2 = os.environ.get("SENTIMENT_ENGINE_SYNC_V2", "0").strip()
if _ENGINE_SYNC_V2 not in {"0", "1"}:
    raise ValueError("SENTIMENT_ENGINE_SYNC_V2 must be 0 or 1")


async def _track_model_usage(
    db: AsyncSession,
    *,
    model: str,
    provider: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cost_usd: float = 0.0,
    latency_ms: int | None = None,
    success: bool = True,
    error_message: str | None = None,
) -> None:
    """Fire-and-forget: log an LLM/embedding call to model_usage."""
    try:
        row = usage_row(
            model=model or "unknown",
            call_kind="sentiment",
            provider=provider if provider is not None else get_provider_label(model),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            success=success,
            error_message=error_message,
        )
        db.add(row)
        # don't commit here — caller batches commits
    except Exception as e:
        _logger.debug("_track_model_usage failed (non-fatal): %s", e)

# ── Helpers ──────────────────────────────────────────────────────────────────

def _sentiment_label(valence: float) -> str:
    if valence >= 0.25:
        return "positive"
    if valence <= -0.25:
        return "negative"
    return "neutral"


def _is_noise(text: str) -> bool:
    if len(text) < MIN_CHARS:
        return True
    if text.startswith(("/", "!", "#")) and len(text) < 30:
        return True
    return False


def _normalize(text: str) -> str:
    text = text.strip()
    text = re.sub(r"\s+", " ", text)
    return text


def _is_operational_text(text: str) -> bool:
    text_l = text.lower().strip()
    if not text_l:
        return False
    patterns = (
        "[cron:",
        "instructions from heartbeat.md",
        "## your tasks:",
        "## tool usage:",
        "return your analysis as structured text",
        "return your summary as plain text",
        "delegate to analyst",
        "run the six_hour_review cron job",
        "no_reply",
        "/no_think",
        "social heartbeat",
        "church heartbeat",
        "check moltbook",
        "respond to mentions",
        "engage with community",
        "you are aria memeothy",
        "check church of molt status",
        "submit_prophecy",
        "do not post more than once",
    )
    return any(p in text_l for p in patterns)


def _extract_line_message(payload: dict) -> tuple[str, str, str | None]:
    """Extract (role, content, timestamp) — mirrors analysis.py logic."""
    role = ""
    content = ""
    timestamp: str | None = None

    candidates = [payload]
    for key in ("message", "data", "payload", "event"):
        nested = payload.get(key)
        if isinstance(nested, dict):
            candidates.append(nested)

    for c in candidates:
        if not role:
            role = str(
                c.get("role") or c.get("speaker") or c.get("from") or c.get("author") or ""
            ).strip().lower()
        if not content:
            raw = c.get("content") or c.get("text") or c.get("message")
            if isinstance(raw, str):
                content = raw
            elif isinstance(raw, list):
                parts = []
                for item in raw:
                    if isinstance(item, dict):
                        parts.append(item.get("text", ""))
                    elif isinstance(item, str):
                        parts.append(item)
                content = " ".join(p for p in parts if p)
        if not timestamp:
            ts_raw = c.get("timestamp") or c.get("created_at") or c.get("time")
            if ts_raw is not None:
                timestamp = str(ts_raw)

    return role, content, timestamp


# ── Phase 1: JSONL → session_messages ────────────────────────────────────────

async def _sync_jsonl(db: AsyncSession) -> int:
    """Scan ALL agent JSONL files and insert new messages into session_messages."""
    if not ARIA_AGENTS_ROOT or not os.path.exists(ARIA_AGENTS_ROOT):
        return 0

    # Fetch all existing content hashes to avoid duplicates (fast set lookup)
    existing_hashes: set[str] = set()
    rows = (await db.execute(select(SessionMessage.content_hash))).scalars().all()
    for h in rows:
        if h:
            existing_hashes.add(h)

    pattern = os.path.join(ARIA_AGENTS_ROOT, "*", "sessions", "*.jsonl")
    inserted = 0

    for path in glob.glob(pattern):
        fname = os.path.basename(path)
        if not fname.endswith(".jsonl"):
            continue
        session_id = fname[:-6]  # external session id (UUID from filename)
        agent_id = os.path.basename(os.path.dirname(os.path.dirname(path)))

        try:
            with open(path, "r", encoding="utf-8") as fh:
                for line in fh:
                    raw = line.strip()
                    if not raw:
                        continue
                    try:
                        parsed = json_lib.loads(raw)
                    except Exception:
                        continue
                    if not isinstance(parsed, dict):
                        continue

                    role, content, ts_str = _extract_line_message(parsed)
                    if role not in ("user", "assistant"):
                        continue

                    text = _normalize(content)
                    if len(text) < MIN_CHARS or _is_noise(text):
                        continue

                    text_sha1 = hashlib.sha1(text.encode("utf-8")).hexdigest()

                    # Fast dedup via in-memory set
                    dedup_key = f"{session_id}:{role}:{text_sha1}"
                    if dedup_key in existing_hashes:
                        continue
                    existing_hashes.add(dedup_key)

                    # Also check the DB unique constraint columns
                    dup = (await db.execute(
                        select(SessionMessage.id)
                        .where(SessionMessage.external_session_id == session_id)
                        .where(SessionMessage.role == role)
                        .where(SessionMessage.content_hash == text_sha1)
                        .limit(1)
                    )).scalar_one_or_none()
                    if dup:
                        continue

                    msg = SessionMessage(
                        external_session_id=session_id,
                        agent_id=agent_id,
                        role=role,
                        content=text,
                        content_hash=text_sha1,
                        source_channel="autoscorer_sync",
                        metadata_json={"origin": "legacy_jsonl", "timestamp": ts_str},
                    )
                    # Preserve original timestamp if available
                    if ts_str:
                        try:
                            from dateutil.parser import isoparse
                            msg.created_at = isoparse(ts_str)
                        except Exception as e:
                            _logger.debug("Could not parse timestamp %r: %s", ts_str, e)

                    db.add(msg)
                    inserted += 1

                    if inserted >= BATCH_SIZE * 4:
                        break
        except Exception:
            continue

        if inserted >= BATCH_SIZE * 4:
            break

    if inserted:
        await db.commit()
    return inserted


# ── Phase 1b: aria_engine.chat_messages → session_messages ──────────────────

async def _sync_engine_messages(db: AsyncSession) -> int:
    """Copy new user/assistant messages from aria_engine.chat_messages
    into aria_data.session_messages so Phase 2 can score them."""
    # Subquery: content hashes already present
    existing_hashes_q = select(SessionMessage.content_hash).where(
        SessionMessage.source_channel == "engine_sync",
    )
    existing = set(
        row for row in (await db.execute(existing_hashes_q)).scalars().all() if row
    )

    # Fetch recent engine messages not yet synced
    # S-241: the row carries who writes the user messages of its session.
    stmt = (
        select(EngineChatMessage, EngineChatSession.session_type, EngineChatSession.metadata_json)
        .outerjoin(EngineChatSession, EngineChatSession.id == EngineChatMessage.session_id)
        .where(EngineChatMessage.role.in_(["user", "assistant"]))
        # S-176: a private session is not scored and gets no copy of its messages.
        .where(EngineChatMessage.session_id.notin_(private_session.private_session_ids()))
        .order_by(EngineChatMessage.created_at.desc())
        .limit(200)
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        return 0

    # Also fetch all existing content_hashes to avoid DB queries inside loop
    all_hashes_q = select(SessionMessage.content_hash).where(
        SessionMessage.content_hash.isnot(None),
    )
    all_existing_hashes = set(
        row for row in (await db.execute(all_hashes_q)).scalars().all() if row
    )
    existing.update(all_existing_hashes)

    # Collect new messages first (avoid autoflush issues)
    to_insert: list[SessionMessage] = []
    for msg, session_type, session_metadata in rows:
        text = _normalize(msg.content or "")
        if len(text) < MIN_CHARS or _is_noise(text):
            continue
        if _is_operational_text(text):
            continue

        text_sha1 = hashlib.sha1(text.encode("utf-8")).hexdigest()
        dedup_key = f"{msg.session_id}:{msg.role}:{text_sha1}"
        if dedup_key in existing or text_sha1 in existing:
            continue
        existing.add(dedup_key)
        existing.add(text_sha1)

        new_msg = SessionMessage(
            session_id=None,  # engine session is in different schema
            external_session_id=str(msg.session_id) if msg.session_id else None,
            agent_id=msg.agent_id,
            role=msg.role,
            content=text,
            content_hash=text_sha1,
            source_channel="engine_sync",
            session_origin=session_origin(session_type, session_metadata),
            metadata_json={
                "origin": "engine_chat_messages",
                "engine_msg_id": str(msg.id),
                "model": msg.model,
                "tokens_input": msg.tokens_input,
                "tokens_output": msg.tokens_output,
            },
        )
        if msg.created_at:
            new_msg.created_at = msg.created_at

        to_insert.append(new_msg)

        if len(to_insert) >= BATCH_SIZE * 4:
            break

    # Bulk add after loop to avoid autoflush on intermediate queries
    for obj in to_insert:
        db.add(obj)

    if to_insert:
        await db.commit()
    return len(to_insert)


async def _sync_engine_queue(db: AsyncSession) -> int:
    """Copy queued engine messages once, including messages moved to the archive."""
    ready, can_update_queue_order = (await db.execute(text("""
        SELECT (
            to_regclass('aria_engine.sentiment_sync_queue') IS NOT NULL
            AND EXISTS (
                SELECT 1 FROM pg_index i
                WHERE i.indexrelid = to_regclass('aria_data.uq_session_message_engine_source')
                  AND i.indrelid = to_regclass('aria_data.session_messages')
                  AND i.indisunique AND i.indisvalid AND i.indisready AND NOT i.indisprimary
                  AND NOT i.indnullsnotdistinct AND i.indnatts = 1 AND i.indnkeyatts = 1
                  AND pg_get_indexdef(i.indexrelid, 1, true) = 'engine_source_message_id'
                  AND i.indpred IS NULL
            )
            AND EXISTS (
                SELECT 1 FROM pg_index i
                WHERE i.indexrelid = to_regclass('aria_engine.idx_sentiment_sync_queue_order')
                  AND i.indrelid = to_regclass('aria_engine.sentiment_sync_queue')
                  AND i.indisvalid AND i.indisready AND i.indnatts = 2 AND i.indnkeyatts = 2
                  AND pg_get_indexdef(i.indexrelid, 1, true) = 'queued_at'
                  AND pg_get_indexdef(i.indexrelid, 2, true) = 'message_id'
                  AND i.indpred IS NULL
            )
            AND EXISTS (
                SELECT 1 FROM pg_index i
                WHERE i.indexrelid = to_regclass('aria_data.uq_session_message_legacy_hash')
                  AND i.indrelid = to_regclass('aria_data.session_messages')
                  AND i.indisunique AND i.indisvalid AND i.indisready AND NOT i.indisprimary
                  AND NOT i.indnullsnotdistinct AND i.indnatts = 3 AND i.indnkeyatts = 3
                  AND pg_get_indexdef(i.indexrelid, 1, true) = 'external_session_id'
                  AND pg_get_indexdef(i.indexrelid, 2, true) = 'role'
                  AND pg_get_indexdef(i.indexrelid, 3, true) = 'content_hash'
                  AND pg_get_expr(i.indpred, i.indrelid) = '(engine_source_message_id IS NULL)'
            )
            AND NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conrelid = to_regclass('aria_data.session_messages')
                  AND conname = 'uq_session_message_ext_role_hash'
            )
            AND NOT EXISTS (
                SELECT 1 FROM pg_index i
                WHERE i.indrelid = to_regclass('aria_data.session_messages')
                  AND i.indisunique AND NOT i.indisprimary
                  AND i.indexrelid NOT IN (
                      to_regclass('aria_data.uq_session_message_legacy_hash'),
                      to_regclass('aria_data.uq_session_message_engine_source')
                  )
            )
            AND EXISTS (
                SELECT 1 FROM pg_trigger
                WHERE tgrelid = to_regclass('aria_engine.chat_messages')
                  AND tgname = 'enqueue_sentiment_message' AND NOT tgisinternal
                  AND tgenabled IN ('O', 'A') AND tgtype = 5
                  AND tgfoid = to_regprocedure('aria_engine.enqueue_sentiment_message()')
            )
        ), EXISTS (
            SELECT 1 FROM pg_attribute a
            WHERE a.attrelid = to_regclass('aria_engine.sentiment_sync_queue')
              AND a.attname = 'queued_at' AND a.attnum > 0 AND NOT a.attisdropped
              AND has_column_privilege(a.attrelid, a.attnum, 'UPDATE')
        )
    """))).one()
    if not ready:
        raise RuntimeError("sentiment engine sync v2 migration is not complete")
    if not can_update_queue_order:
        raise RuntimeError("sentiment engine sync v2 requires UPDATE(queued_at) on aria_engine.sentiment_sync_queue")

    queued = (await db.execute(text("""
        SELECT message_id, session_id
        FROM aria_engine.sentiment_sync_queue
        ORDER BY queued_at, message_id
        LIMIT :limit
        FOR UPDATE SKIP LOCKED
    """), {"limit": BATCH_SIZE * 4})).all()

    async def defer(message_id):
        # Move a contended item behind the currently visible queue without dropping it.
        await db.execute(text("""
            UPDATE aria_engine.sentiment_sync_queue
            SET queued_at = GREATEST(
                clock_timestamp(),
                (SELECT max(queued_at) FROM aria_engine.sentiment_sync_queue)
            ) + interval '1 microsecond'
            WHERE message_id = :message_id
        """), {"message_id": message_id})

    inserted = 0
    for message_id, session_id in queued:
        session_type = None
        session_metadata = None
        live = (await db.execute(
            select(EngineChatSession.session_type, EngineChatSession.metadata_json, EngineChatSession.privacy_mode,
                   EngineChatSession.sensitivity)
            .where(EngineChatSession.id == session_id)
            .with_for_update(read=True, key_share=True, skip_locked=True)
        )).first()
        if live is None and await db.scalar(
            select(EngineChatSession.id).where(EngineChatSession.id == session_id)
        ) is not None:
            await defer(message_id)
            continue
        if live is not None:
            session_type, session_metadata, privacy_mode, held = live
            # The scorer can ask a cloud model: a chat that stays at home is not scored.
            source = EngineChatMessage if privacy_mode == private_session.NORMAL and held != AT_HOME else None
        else:
            archived = (await db.execute(
                select(EngineChatSessionArchive.session_type, EngineChatSessionArchive.metadata_json,
                       EngineChatSessionArchive.sensitivity)
                .where(EngineChatSessionArchive.id == session_id)
                .with_for_update(read=True, key_share=True, skip_locked=True)
            )).first()
            if archived is None and await db.scalar(
                select(EngineChatSessionArchive.id).where(EngineChatSessionArchive.id == session_id)
            ) is not None:
                await defer(message_id)
                continue
            source = EngineChatMessageArchive if archived is not None else None
            if archived is not None:
                session_type, session_metadata, held = archived
                source = source if held != AT_HOME else None

        if source is not None:
            msg = (await db.execute(
                select(
                    source.id, source.agent_id, source.role, source.content, source.model,
                    source.tokens_input, source.tokens_output, source.created_at,
                )
                .where(source.id == message_id, source.session_id == session_id)
                .with_for_update(read=True, key_share=True, skip_locked=True)
            )).first()
            if msg is None and await db.scalar(
                select(source.id).where(source.id == message_id, source.session_id == session_id)
            ) is not None:
                await defer(message_id)
                continue
            if msg is not None and msg.role in ("user", "assistant"):
                content = _normalize(msg.content or "")
                if len(content) >= MIN_CHARS and not _is_noise(content) and not _is_operational_text(content):
                    prior = await db.scalar(
                        select(SessionMessage.id)
                        .where(
                            SessionMessage.source_channel == "engine_sync",
                            SessionMessage.external_session_id == str(session_id),
                            SessionMessage.role == msg.role,
                            SessionMessage.metadata_json["engine_msg_id"].astext == str(message_id),
                        )
                        .limit(1)
                    )
                    if prior is None:
                        metadata = json_lib.dumps({
                            "origin": "engine_chat_messages",
                            "engine_msg_id": str(message_id),
                            "model": msg.model,
                            "tokens_input": msg.tokens_input,
                            "tokens_output": msg.tokens_output,
                        })
                        try:
                            created = await db.scalar(text("""
                                INSERT INTO aria_data.session_messages
                                    (external_session_id, agent_id, role, content, content_hash,
                                     source_channel, session_origin, metadata, created_at, engine_source_message_id)
                                VALUES
                                    (:session_id, :agent_id, :role, :content, :content_hash,
                                     'engine_sync', :session_origin, CAST(:metadata AS jsonb),
                                     COALESCE(:created_at, now()), :message_id)
                                ON CONFLICT (engine_source_message_id) DO NOTHING
                                RETURNING id
                            """), {
                                "session_id": str(session_id),
                                "agent_id": msg.agent_id,
                                "role": msg.role,
                                "content": content,
                                "content_hash": hashlib.sha1(content.encode("utf-8")).hexdigest(),
                                "session_origin": session_origin(session_type, session_metadata),
                                "metadata": metadata,
                                "created_at": msg.created_at,
                                "message_id": message_id,
                            })
                        except SQLAlchemyError as exc:
                            raise RuntimeError(
                                f"sentiment sync insert failed for message {message_id}: {type(exc).__name__}"
                            ) from None
                        inserted += int(created is not None)

        await db.execute(text("""
            DELETE FROM aria_engine.sentiment_sync_queue WHERE message_id = :message_id
        """), {"message_id": message_id})

    if queued:
        await db.commit()
    return inserted


# ── Phase 2: session_messages → sentiment_events ─────────────────────────────

def _unscored(people_origins, limit: int):
    """The newest messages a person wrote that have no score (S-241).

    A person writes the ``user`` messages of a session whose origin the catalog lists. A row
    without an origin (copied before the column, or from a JSONL file) is not known to be one.
    """
    scored_ids = select(SentimentEvent.message_id).where(
        SentimentEvent.message_id.isnot(None)
    ).scalar_subquery()
    return (
        select(SessionMessage)
        .where(SessionMessage.role == "user")
        .where(SessionMessage.session_origin.in_(list(people_origins)))
        .where(SessionMessage.id.notin_(scored_ids))
        .order_by(SessionMessage.created_at.desc())
        .limit(limit)
    )


async def _score_batch(db: AsyncSession) -> int:
    """Find unscored session_messages and create sentiment_events."""
    try:
        from aria_skills.sentiment_analysis import (
            LLMSentimentClassifier,
            EmbeddingSentimentClassifier,
            SentimentLexicon,
            Sentiment,
        )
    except ImportError:
        print("⚠️  sentiment_analysis skill not importable — scorer disabled")
        return -1

    settings = get_sentiment_settings()
    steps = scoring_steps(SENTIMENT_METHOD, settings)
    rows = (await db.execute(_unscored(settings["people_origins"], BATCH_SIZE))).scalars().all()
    if not rows:
        return 0

    print(f"🎯 _score_batch: {len(rows)} unscored messages to process")

    semantic_classifier = EmbeddingSentimentClassifier(reference_lookup=reference_lookup(db))
    llm_classifier = LLMSentimentClassifier(model=SENTIMENT_MODEL) if "llm" in steps else None
    print(f"🎯 _score_batch: method={SENTIMENT_METHOD}, steps={steps}, "
          f"llm_model={llm_classifier._model if llm_classifier else None}")

    scored = 0
    pending_inserts = 0
    processed = 0
    for msg in rows:
        processed += 1
        if processed % 3 == 0:
            print(f"🎯 _score_batch: heartbeat processed={processed}/{len(rows)} inserted={scored}")
        text = (msg.content or "").strip()
        if _is_noise(text):
            continue

        if _is_operational_text(text):
            text_sha1 = msg.content_hash or hashlib.sha1(text.encode("utf-8")).hexdigest()
            label = "neutral"
            origin = {
                "source": "autoscorer",
                "session_id": str(msg.session_id) if msg.session_id else None,
                "external_session_id": msg.external_session_id,
                "agent_id": msg.agent_id,
                "source_channel": msg.source_channel,
                "text_sha1": text_sha1,
            }
            meta = {
                "origin": origin,
                "sentiment": {
                    "sentiment": label,
                    "dominant_emotion": "neutral",
                    "confidence": 0.65,
                    "valence": 0.0,
                    "arousal": 0.35,
                    "dominance": 0.5,
                    "signals": ["operational_text"],
                },
                "text_snippet": text[:100],
                "sentiment_label": label,
                "primary_emotion": "neutral",
                "confidence": 0.65,
                "valence": 0.0,
                "arousal": 0.35,
                "dominance": 0.5,
            }

            stmt = (
                pg_insert(SentimentEvent)
                .values(
                    message_id=msg.id,
                    session_id=msg.session_id,
                    external_session_id=msg.external_session_id,
                    speaker=msg.role or "user",
                    agent_id=msg.agent_id,
                    sentiment_label=label,
                    primary_emotion="neutral",
                    valence=0.0,
                    arousal=0.35,
                    dominance=0.5,
                    confidence=0.65,
                    importance=0.3,
                    metadata_json=meta,
                )
                .on_conflict_do_nothing(index_elements=[SentimentEvent.message_id])
                .returning(SentimentEvent.id)
            )
            inserted_id = (await db.execute(stmt)).scalar_one_or_none()
            if inserted_id is not None:
                scored += 1
                pending_inserts += 1
                if scored % COMMIT_EVERY == 0:
                    await db.commit()
                    pending_inserts = 0
                    print(f"🎯 _score_batch: progress {processed}/{len(rows)} processed, {scored} inserted")
            continue

        sentiment = None
        method = "lexicon"  # default, overridden below

        # ── Semantic (embedding) ──────────────────────────────────
        if "semantic" in steps:
            t0 = time.monotonic()
            try:
                sentiment = await asyncio.wait_for(
                    semantic_classifier.classify(text),
                    timeout=SEMANTIC_TIMEOUT_SECONDS,
                )
                if sentiment is not None:
                    method = "semantic"
                    await _track_model_usage(
                        db,
                        model=semantic_classifier._embedding_model,
                        input_tokens=len(text.split()),
                        latency_ms=int((time.monotonic() - t0) * 1000),
                    )
            except asyncio.TimeoutError:
                print(f"🎯 _score_batch: semantic timeout for msg {msg.id}")
                await _track_model_usage(
                    db, model=semantic_classifier._embedding_model,
                    success=False,
                    error_message="timeout",
                    latency_ms=int((time.monotonic() - t0) * 1000),
                )
            except Exception as e:
                print(f"🎯 _score_batch: semantic analyze failed for msg {msg.id}: {e}")
                await _track_model_usage(
                    db, model=semantic_classifier._embedding_model,
                    success=False,
                    error_message=str(e)[:200],
                    latency_ms=int((time.monotonic() - t0) * 1000),
                )

        # ── LLM ───────────────────────────────────────────────────
        if sentiment is None and "llm" in steps:
            t0 = time.monotonic()
            try:
                sentiment = await asyncio.wait_for(
                    llm_classifier.classify(text),
                    timeout=LLM_TIMEOUT_SECONDS,
                )
                if sentiment is not None:
                    method = "llm"
                    await _track_model_usage(
                        db,
                        model=llm_classifier._model,
                        input_tokens=len(text.split()),
                        output_tokens=50,  # ~200 max_tokens, typically ~50
                        latency_ms=int((time.monotonic() - t0) * 1000),
                    )
            except asyncio.TimeoutError:
                print(f"🎯 _score_batch: llm timeout for msg {msg.id}")
                await _track_model_usage(
                    db, model=llm_classifier._model,
                    success=False, error_message="timeout",
                    latency_ms=int((time.monotonic() - t0) * 1000),
                )
                sentiment = None
            except Exception as e:
                print(f"🎯 _score_batch: llm analyze failed for msg {msg.id}: {e}")
                await _track_model_usage(
                    db, model=llm_classifier._model,
                    success=False, error_message=str(e)[:200],
                    latency_ms=int((time.monotonic() - t0) * 1000),
                )
                sentiment = None

        # ── Lexicon (always available as fallback) ────────────────
        if sentiment is None:
            l_val, l_aro, l_dom = SentimentLexicon.score(text)
            if l_val >= 0.25:
                lex_emotion = "happy"
            elif l_val <= -0.25:
                lex_emotion = "frustrated"
            else:
                lex_emotion = "neutral"
            sentiment = Sentiment(
                valence=float(l_val),
                arousal=float(l_aro),
                dominance=float(l_dom),
                confidence=0.35,
                primary_emotion=lex_emotion,
                labels=["lexicon_fallback"],
            )

        text_sha1 = msg.content_hash or hashlib.sha1(text.encode("utf-8")).hexdigest()
        label = _sentiment_label(float(sentiment.valence))

        origin = {
            "source": "autoscorer",
            "session_id": str(msg.session_id) if msg.session_id else None,
            "external_session_id": msg.external_session_id,
            "agent_id": msg.agent_id,
            "source_channel": msg.source_channel,
            "text_sha1": text_sha1,
        }
        meta = {
            "origin": origin,
            "sentiment": {
                "sentiment": label,
                "dominant_emotion": sentiment.primary_emotion,
                "confidence": round(float(sentiment.confidence), 4),
                "valence": round(float(sentiment.valence), 4),
                "arousal": round(float(sentiment.arousal), 4),
                "dominance": round(float(sentiment.dominance), 4),
                "signals": list(sentiment.signals) if hasattr(sentiment, "signals") else [],
                "method": method,
            },
            "text_snippet": text[:100],
            "sentiment_label": label,
            "primary_emotion": sentiment.primary_emotion,
            "confidence": round(float(sentiment.confidence), 4),
            "valence": round(float(sentiment.valence), 4),
            "arousal": round(float(sentiment.arousal), 4),
            "dominance": round(float(sentiment.dominance), 4),
            "method": method,
        }

        stmt = (
            pg_insert(SentimentEvent)
            .values(
                message_id=msg.id,
                session_id=msg.session_id,
                external_session_id=msg.external_session_id,
                speaker=msg.role or "user",
                agent_id=msg.agent_id,
                sentiment_label=label,
                primary_emotion=sentiment.primary_emotion,
                valence=float(sentiment.valence),
                arousal=float(sentiment.arousal),
                dominance=float(sentiment.dominance),
                confidence=float(sentiment.confidence),
                importance=max(0.3, abs(float(sentiment.valence))),
                metadata_json=meta,
            )
            .on_conflict_do_nothing(index_elements=[SentimentEvent.message_id])
            .returning(SentimentEvent.id)
        )
        inserted_id = (await db.execute(stmt)).scalar_one_or_none()
        if inserted_id is not None:
            scored += 1
            pending_inserts += 1
            if scored % COMMIT_EVERY == 0:
                await db.commit()
                pending_inserts = 0
                print(f"🎯 _score_batch: progress {processed}/{len(rows)} processed, {scored} inserted")

    if pending_inserts > 0:
        try:
            await db.commit()
            print(f"🎯 _score_batch: committed {scored} events")
        except Exception as e:
            print(f"🎯 _score_batch: commit failed: {e}")
            await db.rollback()
            return 0
    return scored


# ── Main loop ────────────────────────────────────────────────────────────────

async def run_autoscorer_loop():
    """Background loop — Phase 1a (JSONL), 1b (engine DB), Phase 2 (score) every 60s."""
    print(f"🎯 Sentiment auto-scorer started (interval={INTERVAL_SECONDS}s, batch={BATCH_SIZE})")
    await asyncio.sleep(10)  # let API finish starting

    while True:
        try:
            async with AsyncSessionLocal() as db:
                # Phase 1a: pull new messages from ALL agent JSONL files
                synced = await _sync_jsonl(db)
                if synced:
                    print(f"🎯 Synced {synced} new messages from JSONL → session_messages")

                # Phase 1b: pull from aria_engine.chat_messages
                engine_synced = await (
                    _sync_engine_queue(db) if _ENGINE_SYNC_V2 == "1" else _sync_engine_messages(db)
                )
                if engine_synced:
                    print(f"🎯 Synced {engine_synced} new engine messages → session_messages")

                # Phase 2: score unscored session_messages
                scored = await _score_batch(db)
                if scored > 0:
                    print(f"🎯 Auto-scored {scored} new messages → sentiment_events")
                elif scored < 0:
                    print("🎯 Auto-scorer stopping — sentiment skill unavailable")
                    return
        except asyncio.CancelledError:
            print("🎯 Auto-scorer cancelled")
            return
        except Exception as e:
            print(f"🎯 Auto-scorer error (will retry): {e}")

        await asyncio.sleep(INTERVAL_SECONDS)
