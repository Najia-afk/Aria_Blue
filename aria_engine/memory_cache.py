"""
Memory Cache Layer — AAA++++ cache for Aria's memory retrieval.

Three-tier LRU + TTL cache sitting in front of every DB-bound memory query:
  1. **Embedding cache** — memoizes generate_embedding() calls (biggest latency win)
  2. **Semantic search cache** — caches pgvector cosine-distance results per query hash
  3. **Memory graph cache** — caches the full /memory-graph vis-network payload

Plus: embedding latency tracking, vector health monitoring,
access-pattern analytics with per-tier time-series.

Thread-safe, process-local. Modelled after aria_skills/api_client/cache.py.
"""
from __future__ import annotations

import hashlib
import logging
import math
import os
import struct
import threading
import time
from array import array
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

logger = logging.getLogger("aria.memory_cache")

# S-145: a filtered vector search may scan the whole HNSW index: how many tuples at most, and for how
# long (the time limit applies only where the caller owns the transaction).
VECTOR_FILTERED_MAX_SCAN_TUPLES = int(os.getenv("VECTOR_FILTERED_MAX_SCAN_TUPLES", "100000"))
VECTOR_FILTERED_STATEMENT_TIMEOUT_MS = int(os.getenv("VECTOR_FILTERED_STATEMENT_TIMEOUT_MS", "3000"))


# ── Generic LRU + TTL cache (reusable building block) ────────────────────────

class LRUCache:
    """Thread-safe LRU cache with per-entry TTL expiration."""

    def __init__(self, maxsize: int = 500, ttl_seconds: int = 300):
        self.maxsize = maxsize
        self.ttl_seconds = ttl_seconds
        self._cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._lock = threading.RLock()
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            if key not in self._cache:
                self._misses += 1
                return None
            entry = self._cache[key]
            if entry["expires_at"] < datetime.now(timezone.utc):
                del self._cache[key]
                self._evictions += 1
                self._misses += 1
                return None
            self._cache.move_to_end(key)
            self._hits += 1
            return entry["value"]

    def put(self, key: str, value: Any) -> None:
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            self._cache[key] = {
                "value": value,
                "expires_at": datetime.now(timezone.utc) + timedelta(seconds=self.ttl_seconds),
            }
            while len(self._cache) > self.maxsize:
                self._cache.popitem(last=False)
                self._evictions += 1

    def delete(self, key: str) -> bool:
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                return True
            return False

    def invalidate_matching(self, substring: str) -> int:
        with self._lock:
            target = substring.lower()
            to_delete = [k for k in self._cache if target in k.lower()]
            for k in to_delete:
                del self._cache[k]
            return len(to_delete)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    @property
    def stats(self) -> dict[str, Any]:
        with self._lock:
            total = self._hits + self._misses
            return {
                "size": len(self._cache),
                "maxsize": self.maxsize,
                "hits": self._hits,
                "misses": self._misses,
                "evictions": self._evictions,
                "hit_rate": round(self._hits / total, 4) if total else 0.0,
                "ttl_seconds": self.ttl_seconds,
            }


# ── Memory Cache Manager ─────────────────────────────────────────────────────

class MemoryCacheManager:
    """
    Three-tier cache for Aria's memory pipeline.

    Tier 1 — Embeddings:
        Key: sha256(complete text)  →  list[float]
        TTL: 1800s (30 min) — embeddings don't change for the same text.
        Max: 2000 entries

    Tier 2 — Semantic search results:
        Key: sha256(complete embedding + query parameters)  →  list[dict]
        TTL: 120s (2 min) — balance freshness with latency savings.
        Max: 500 entries

    Tier 3 — Memory graph payload:
        Key: f"graph:{limit}:{types}"  →  dict (full vis-network response)
        TTL: 60s — the graph changes less frequently but users expect freshness.
        Max: 20 entries
    """

    def __init__(self):
        self._embeddings = LRUCache(maxsize=LIMITS.embedding_cache_entries, ttl_seconds=1800)
        self._semantic_results = LRUCache(maxsize=500, ttl_seconds=120)
        self._graph_payloads = LRUCache(maxsize=20, ttl_seconds=60)
        self._access_log: list[dict] = []
        self._access_log_lock = threading.Lock()
        self._max_log_entries = 2000
        # ── Latency tracking ────────────────────────────────────────
        self._embedding_latencies: deque[dict] = deque(maxlen=500)
        self._semantic_latencies: deque[dict] = deque(maxlen=500)
        self._latency_lock = threading.Lock()
        # ── Time-series buckets (per-minute hit/miss counts) ────────
        self._timeseries: deque[dict] = deque(maxlen=1440)  # 24h of minutes
        self._ts_lock = threading.Lock()
        self._ts_current_minute: str = ""
        self._ts_current: dict = {}
        # ── Vector health tracking ──────────────────────────────────
        self._embedding_dims_seen: dict[int, int] = {}  # dim → count
        self._fallback_count = 0
        self._remote_count = 0
        self._started_at = datetime.now(timezone.utc)

    # ── Tier 1: Embedding cache ──────────────────────────────────

    @staticmethod
    def _embedding_key(text: str) -> str:
        return f"emb:v2:{hashlib.sha256(text.encode('utf-8')).hexdigest()}"

    def get_embedding(self, text: str) -> Optional[list[float]]:
        result = self._embeddings.get(self._embedding_key(text))
        self._log_access("embedding", "hit" if result is not None else "miss")
        return result.tolist() if result is not None else None

    def put_embedding(self, text: str, embedding: list[float]) -> None:
        # S-245: the same numbers packed, 6 KB a vector instead of 25 KB of Python float objects.
        self._embeddings.put(self._embedding_key(text), array("d", embedding))

    def record_embedding_latency(self, latency_ms: float, source: str = "remote") -> None:
        """Record an embedding generation latency Sample (called from generate_embedding)."""
        entry = {
            "latency_ms": round(latency_ms, 2),
            "source": source,  # "remote", "fallback", "cached"
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        with self._latency_lock:
            self._embedding_latencies.append(entry)
            if source == "fallback":
                self._fallback_count += 1
            elif source == "remote":
                self._remote_count += 1

    def record_embedding_dims(self, dims: int) -> None:
        """Track vector dimensionality for health monitoring."""
        with self._latency_lock:
            self._embedding_dims_seen[dims] = self._embedding_dims_seen.get(dims, 0) + 1

    def record_semantic_latency(self, latency_ms: float, result_count: int, cached: bool = False) -> None:
        """Record a semantic search operation latency."""
        entry = {
            "latency_ms": round(latency_ms, 2),
            "result_count": result_count,
            "cached": cached,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        with self._latency_lock:
            self._semantic_latencies.append(entry)

    # ── Tier 2: Semantic search results ──────────────────────────

    # S-175: the reader is part of the key of every cached read of memories: what one reader was
    # given is never served to another. A caller that names none shares with no reader.
    UNSCOPED = "unscoped"

    @staticmethod
    def _semantic_key(embedding: list[float], limit: int = 5, min_sim: float = 0.3, scope: str = UNSCOPED) -> str:
        payload = struct.pack(f"!{len(embedding)}d", *embedding)
        payload += struct.pack("!qd", limit, min_sim)
        return f"sem:v3:{scope}:{hashlib.sha256(payload).hexdigest()}"

    def get_semantic_results(
        self, embedding: list[float], limit: int = 5, min_sim: float = 0.3, scope: str = UNSCOPED
    ) -> Optional[list[dict]]:
        result = self._semantic_results.get(self._semantic_key(embedding, limit, min_sim, scope))
        self._log_access("semantic_search", "hit" if result is not None else "miss")
        return result

    def put_semantic_results(
        self, embedding: list[float], results: list[dict], limit: int = 5, min_sim: float = 0.3,
        scope: str = UNSCOPED,
    ) -> None:
        self._semantic_results.put(self._semantic_key(embedding, limit, min_sim, scope), results)

    # ── Tier 3: Memory graph cache ───────────────────────────────

    @staticmethod
    def _graph_key(limit: int, include_types: str, scope: str = UNSCOPED) -> str:
        return f"graph:{scope}:{limit}:{include_types}"

    def get_graph(self, limit: int, include_types: str, scope: str = UNSCOPED) -> Optional[dict]:
        result = self._graph_payloads.get(self._graph_key(limit, include_types, scope))
        self._log_access("memory_graph", "hit" if result is not None else "miss")
        return result

    def put_graph(self, limit: int, include_types: str, payload: dict, scope: str = UNSCOPED) -> None:
        self._graph_payloads.put(self._graph_key(limit, include_types, scope), payload)

    # ── Invalidation ─────────────────────────────────────────────

    def invalidate_semantic(self) -> int:
        """Call after new memories are written to DB."""
        count = self._semantic_results.invalidate_matching("")
        count += self._graph_payloads.invalidate_matching("")
        if count:
            logger.info("Memory cache: invalidated %d semantic/graph entries", count)
        return count

    def invalidate_all(self) -> int:
        count = 0
        for tier in (self._embeddings, self._semantic_results, self._graph_payloads):
            count += tier.stats["size"]
            tier.clear()
        logger.info("Memory cache: full clear, %d entries evicted", count)
        return count

    # ── Access log (for analytics) ───────────────────────────────

    def _log_access(self, cache_tier: str, result: str) -> None:
        now = datetime.now(timezone.utc)
        entry = {
            "tier": cache_tier,
            "result": result,
            "timestamp": now.isoformat(),
        }
        with self._access_log_lock:
            self._access_log.append(entry)
            if len(self._access_log) > self._max_log_entries:
                self._access_log = self._access_log[-self._max_log_entries:]

        # ── Time-series bucketing (per-minute) ──────────────────────
        minute_key = now.strftime("%Y-%m-%dT%H:%M")
        with self._ts_lock:
            if minute_key != self._ts_current_minute:
                if self._ts_current:
                    self._timeseries.append(self._ts_current)
                self._ts_current_minute = minute_key
                self._ts_current = {
                    "time": minute_key,
                    "embedding_hits": 0, "embedding_misses": 0,
                    "semantic_hits": 0, "semantic_misses": 0,
                    "graph_hits": 0, "graph_misses": 0,
                }
            key = f"{cache_tier.replace('_search', '')}_{result}s"
            # normalize tier names to match bucket keys
            if cache_tier == "semantic_search":
                key = f"semantic_{result}s"
            elif cache_tier == "memory_graph":
                key = f"graph_{result}s"
            else:
                key = f"{cache_tier}_{result}s"
            self._ts_current[key] = self._ts_current.get(key, 0) + 1

    def get_access_log(self, limit: int = 100) -> list[dict]:
        with self._access_log_lock:
            return list(self._access_log[-limit:])

    # ── Latency stats helpers ────────────────────────────────────

    @staticmethod
    def _percentiles(values: list[float]) -> dict[str, float]:
        if not values:
            return {"p50": 0, "p95": 0, "p99": 0, "avg": 0, "min": 0, "max": 0, "count": 0}
        s = sorted(values)
        n = len(s)
        return {
            "p50": round(s[n // 2], 2),
            "p95": round(s[int(n * 0.95)], 2),
            "p99": round(s[int(n * 0.99)], 2),
            "avg": round(sum(s) / n, 2),
            "min": round(s[0], 2),
            "max": round(s[-1], 2),
            "count": n,
        }

    def get_latency_stats(self) -> dict[str, Any]:
        """Return latency percentiles for embedding and semantic search."""
        with self._latency_lock:
            emb_vals = [e["latency_ms"] for e in self._embedding_latencies]
            sem_vals = [e["latency_ms"] for e in self._semantic_latencies]
            emb_remote = [e["latency_ms"] for e in self._embedding_latencies if e["source"] == "remote"]
            emb_fallback = [e["latency_ms"] for e in self._embedding_latencies if e["source"] == "fallback"]
            emb_cached = [e["latency_ms"] for e in self._embedding_latencies if e["source"] == "cached"]
            sem_uncached = [e["latency_ms"] for e in self._semantic_latencies if not e["cached"]]
            sem_cached = [e["latency_ms"] for e in self._semantic_latencies if e["cached"]]
        return {
            "embedding": {
                "all": self._percentiles(emb_vals),
                "remote": self._percentiles(emb_remote),
                "fallback": self._percentiles(emb_fallback),
                "cached": self._percentiles(emb_cached),
            },
            "semantic": {
                "all": self._percentiles(sem_vals),
                "uncached": self._percentiles(sem_uncached),
                "cached": self._percentiles(sem_cached),
            },
        }

    def get_vector_health(self) -> dict[str, Any]:
        """Return vector dimensionality and source health metrics."""
        from aria_models.loader import get_embedding_dimensions

        expected = get_embedding_dimensions()
        total_source = self._fallback_count + self._remote_count
        return {
            "dimensions_seen": dict(self._embedding_dims_seen),
            "expected_dims": expected,
            "dimension_consistent": len(self._embedding_dims_seen) <= 1
                                    and expected in self._embedding_dims_seen or not self._embedding_dims_seen,
            "remote_count": self._remote_count,
            "fallback_count": self._fallback_count,
            "remote_ratio": round(self._remote_count / total_source, 4) if total_source else 1.0,
            "fallback_ratio": round(self._fallback_count / total_source, 4) if total_source else 0.0,
        }

    def get_timeseries(self, last_n: int = 60) -> list[dict]:
        """Return last N minutes of per-tier hit/miss timeseries."""
        with self._ts_lock:
            result = list(self._timeseries)
            if self._ts_current:
                result.append(self._ts_current)
        return result[-last_n:]

    # ── Stats (combined) ─────────────────────────────────────────

    @property
    def stats(self) -> dict[str, Any]:
        emb = self._embeddings.stats
        sem = self._semantic_results.stats
        graph = self._graph_payloads.stats
        total_hits = emb["hits"] + sem["hits"] + graph["hits"]
        total_misses = emb["misses"] + sem["misses"] + graph["misses"]
        total = total_hits + total_misses
        uptime = (datetime.now(timezone.utc) - self._started_at).total_seconds()
        return {
            "embedding_cache": emb,
            "semantic_cache": sem,
            "graph_cache": graph,
            "total_items": emb["size"] + sem["size"] + graph["size"],
            "total_hits": total_hits,
            "total_misses": total_misses,
            "overall_hit_rate": round(total_hits / total, 4) if total else 0.0,
            "uptime_seconds": round(uptime, 1),
            "started_at": self._started_at.isoformat(),
        }


# ── Singleton ────────────────────────────────────────────────────────────────

_shared_cache: Optional[MemoryCacheManager] = None
_shared_lock = threading.Lock()


def get_memory_cache() -> MemoryCacheManager:
    """Return the process-wide memory cache singleton."""
    global _shared_cache
    if _shared_cache is None:
        with _shared_lock:
            if _shared_cache is None:
                _shared_cache = MemoryCacheManager()
                logger.info("Memory cache manager initialized")
    return _shared_cache


# ── Shared semantic memory retrieval (used by both REST + WS paths) ──────────

from aria_engine.limits import LIMITS

SEMANTIC_MEMORY_LIMIT = LIMITS.semantic_memory_limit
SEMANTIC_MEMORY_MIN_SIMILARITY = LIMITS.semantic_memory_min_similarity
# S-155: the mark on a semantic memory is `superseded_by` on its row; under this key of its metadata
# are who put the mark, when and why, and every contest of the mark with its evidence.
VALIDITY_KEY = "validity"
CONTESTS_KEY = "contests"
# A correction can itself be corrected: how many marks are followed from one row.
SUPERSEDED_CHAIN_MAX = 5


def mark_is_contested(validity) -> bool:
    """Whether the mark described by a row's metadata.validity was contested."""
    return isinstance(validity, dict) and bool(validity.get(CONTESTS_KEY))


def no_memory_for_isolated_agents(recall):
    """Recall decorator: the caller must name the agent; an isolated one gets nothing.

    An isolated agent reads text written by strangers and writes to public
    platforms, so no recalled memory enters its context and no query is issued.

    S-156: a caller that names the session of the turn gets the recall its policy says
    (aria_engine.recall_policy) and a row in the recall log. The policy is read after this
    rule: no setting gives memory to an isolated agent.
    """
    import functools

    @functools.wraps(recall)
    async def guarded(db, user_message: str, *, agent_id: str | None, session=None) -> str | None:
        from aria_engine.tool_registry import is_agent_isolated

        if await is_agent_isolated(db, agent_id):
            logger.info("Recall skipped: agent %s is isolated", agent_id)
            if session is not None:
                from aria_engine.recall_policy import ISOLATED, KINDS, log_recall
                await log_recall(db, session, KINDS[recall.__name__], ISOLATED)
            return None
        if session is None:
            return await recall(db, user_message)
        try:
            from aria_engine import memory_scope
            from aria_engine.recall_policy import recall_by_policy
            # S-175: the recall reads as the session of the turn: the owner's own chat, or agent work.
            with memory_scope.reading_as(memory_scope.scope_of_session(session).reader):
                return await recall_by_policy(db, session, user_message, recall)
        except Exception as exc:
            logger.warning("Recall by policy failed (%s), this turn gets no block of it: %s", recall.__name__, type(exc).__name__)
            return None
    return guarded


def _report(sent: list | None, entries) -> None:
    """S-156: tell the caller what a block holds: ids and similarities, never text."""
    for entry in entries if sent is not None else ():
        item = {key: entry[key] for key in ("id", "similarity", "replaces") if entry.get(key) is not None}
        if "similarity" in item:
            item["similarity"] = round(item["similarity"], 4)
        sent.append(item)


@no_memory_for_isolated_agents
async def retrieve_semantic_memories(db, user_message: str, sent: list | None = None) -> Optional[str]:
    """Query pgvector for memories similar to *user_message*.

    Returns a formatted system-message string, or ``None``.
    Both ``ChatEngine`` (REST / cron) and ``StreamingChatEngine`` (WS)
    call this so every path benefits from the cache.
    ``sent``, when given, receives the id and similarity of every memory of the block.
    """
    if not user_message or len(user_message.strip()) < 10:
        return None

    try:
        from db.models import SemanticMemory
        from aria_engine.memory_weight import WEIGHT_KEY, recall_score
        from aria_models.loader import get_embedding_space
        from sqlalchemy import select
        from routers.memories import generate_embedding
        import time as _time

        _mcache = get_memory_cache()

        # Tier 1 — embedding cache
        query_embedding = await generate_embedding(user_message, purpose="query")

        # Tier 2 — semantic-result cache
        _sem_t0 = _time.monotonic()
        from aria_engine import memory_scope
        reader = memory_scope.current_reader()
        cached = _mcache.get_semantic_results(
            query_embedding, SEMANTIC_MEMORY_LIMIT, SEMANTIC_MEMORY_MIN_SIMILARITY, scope=reader,
        )
        if cached is not None:
            _mcache.record_semantic_latency(
                (_time.monotonic() - _sem_t0) * 1000,
                result_count=len(cached), cached=True,
            )
            if not cached:
                return None
            _report(sent, cached)
            return _format_memory_block(cached)

        # DB query (pgvector cosine distance)
        distance_col = SemanticMemory.embedding.cosine_distance(query_embedding).label("distance")
        stmt = (
            select(SemanticMemory.content, SemanticMemory.category,
                   SemanticMemory.importance, distance_col,
                   SemanticMemory.id, SemanticMemory.superseded_by,
                   SemanticMemory.metadata_json[VALIDITY_KEY],
                   SemanticMemory.metadata_json[WEIGHT_KEY],
                   SemanticMemory.created_at, SemanticMemory.accessed_at)
            .where(memory_scope.readable(SemanticMemory, reader))
            .where(SemanticMemory.category != "sentiment_reference")
            .where(SemanticMemory.metadata_json["is_reference"].astext.is_distinct_from("true"))
            .where(SemanticMemory.metadata_json["is_fallback_embedding"].astext.is_distinct_from("true"))
            .where(SemanticMemory.metadata_json["embedding_space"].astext == get_embedding_space())
            .order_by("distance")
            .limit(SEMANTIC_MEMORY_LIMIT * 4)
        )
        # S-145: the exclusion filters above are applied after the index returned its candidates; a message
        # close to the sentiment references then gets no memory. No statement timeout here: this session
        # carries the chat turn's transaction.
        rows = await _recall_rows(db, stmt)
        if rows is None:
            return None

        if not rows:
            _mcache.put_semantic_results(
                query_embedding, [], SEMANTIC_MEMORY_LIMIT, SEMANTIC_MEMORY_MIN_SIMILARITY, scope=reader,
            )
            return None

        relevant: list[dict] = []
        seen_content: set[str] = set()
        for content, category, importance, distance, *mark in rows:
            if (distance is None or not math.isfinite(distance)
                    or 1 - distance < SEMANTIC_MEMORY_MIN_SIMILARITY
                    or content in seen_content):
                continue
            seen_content.add(content)
            relevant.append(_recall_entry(content, category, importance, 1 - distance, *mark))
        relevant = await _in_force(db, relevant)
        relevant.sort(key=lambda entry: recall_score(entry["similarity"], entry["effective_weight"]), reverse=True)
        relevant = relevant[:SEMANTIC_MEMORY_LIMIT]

        if not relevant:
            _mcache.put_semantic_results(
                query_embedding, [], SEMANTIC_MEMORY_LIMIT, SEMANTIC_MEMORY_MIN_SIMILARITY, scope=reader,
            )
            _mcache.record_semantic_latency(
                (_time.monotonic() - _sem_t0) * 1000, result_count=0, cached=False,
            )
            return None

        cache_entries = relevant
        _mcache.put_semantic_results(
            query_embedding, cache_entries, SEMANTIC_MEMORY_LIMIT, SEMANTIC_MEMORY_MIN_SIMILARITY, scope=reader,
        )
        _mcache.record_semantic_latency(
            (_time.monotonic() - _sem_t0) * 1000, result_count=len(relevant), cached=False,
        )

        logger.info(
            "Semantic memory injection: %d memories retrieved (top similarity=%.3f)",
            len(relevant), relevant[0]["similarity"] if relevant else 0,
        )
        _report(sent, cache_entries)
        return _format_memory_block(cache_entries)

    except Exception as exc:
        logger.warning("Semantic memory retrieval failed, this turn gets no memory block: %s", type(exc).__name__)
        return None


def _format_memory_block(memories: list[dict]) -> str:
    lines = ["[Recalled Memories — relevant context from past experience]"]
    for mem in memories:
        text = mem["content"]
        truncated = text[:500] + "..." if len(text) > 500 else text
        lines.append(f"- [{mem['category']}]{_mark_label(mem)} {truncated}")
    return "\n".join(lines)


def _mark_label(memory: dict) -> str:
    """S-155: what a recalled line says about a mark on its memory; nothing for a memory without one."""
    if not memory.get("superseded_by"):
        return ""
    return " (marked superseded, the mark is contested)" if memory.get("contested") else " (marked superseded)"


def _recall_entry(content, category, importance, similarity, memory_id=None, superseded_by=None, validity=None,
                  weighting=None, created_at=None, accessed_at=None) -> dict:
    """One recalled memory as it is cached, sent and logged."""
    from aria_engine.memory_weight import effective_weight

    entry = {"id": str(memory_id) if memory_id else None, "content": content, "category": category,
             "importance": float(importance) if importance is not None else 0.5, "similarity": float(similarity),
             "effective_weight": effective_weight(importance, weighting, created_at, accessed_at)}
    if superseded_by is not None:
        entry.update(superseded_by=str(superseded_by), contested=mark_is_contested(validity))
    return entry


def _held_back(entry: dict) -> bool:
    return bool(entry.get("superseded_by")) and not entry.get("contested")


async def _in_force(db, entries: list[dict]) -> list[dict]:
    """S-155: a memory marked superseded is not sent; the memory that replaced it is, in its place.

    A contested mark holds nothing back: that memory is sent, labelled. No memory is sent twice. A
    marked memory whose replacement cannot be read is sent, labelled.
    """
    pointers = {entry["superseded_by"] for entry in entries if _held_back(entry)}
    replacements = await _rows_in_force(db, pointers) if pointers else {}
    sent: list[dict] = []
    for entry in entries:
        if _held_back(entry) and entry["superseded_by"] in replacements:
            entry = {**replacements[entry["superseded_by"]], "similarity": entry["similarity"], "replaces": entry["id"]}
        if entry["id"] is None or all(entry["id"] != other["id"] for other in sent):
            sent.append(entry)
    return sent


async def _rows_in_force(db, pointers: set[str]) -> dict[str, dict]:
    """For each id a mark points to: the memory in force, behind the marks of corrected corrections."""
    import uuid

    from db.models import SemanticMemory
    from aria_engine.memory_weight import WEIGHT_KEY
    from sqlalchemy import select

    found: dict[str, dict] = {}
    pending = {pointer: [pointer] for pointer in pointers}   # row to read → the pointers it answers
    for _ in range(SUPERSEDED_CHAIN_MAX):
        if not pending:
            break
        result = await in_savepoint(db, "recall_corrections", select(
            SemanticMemory.content, SemanticMemory.category, SemanticMemory.importance,
            SemanticMemory.id, SemanticMemory.superseded_by, SemanticMemory.metadata_json[VALIDITY_KEY],
            SemanticMemory.metadata_json[WEIGHT_KEY], SemanticMemory.created_at, SemanticMemory.accessed_at,
        ).where(SemanticMemory.id.in_([uuid.UUID(row_id) for row_id in pending]),
                _readable_now(SemanticMemory)))
        following: dict[str, list[str]] = {}
        for content, category, importance, memory_id, superseded_by, validity, *weight_fields in (result.all() if result is not None else []):
            answers = pending.get(str(memory_id), [])
            if superseded_by is not None and not mark_is_contested(validity):
                following.setdefault(str(superseded_by), []).extend(answers)
                continue
            for pointer in answers:
                found[pointer] = _recall_entry(
                    content, category, importance, 0.0, memory_id, superseded_by, validity, *weight_fields)
        pending = following
    return found


def _readable_now(model):
    """S-175: the one filter, for the reader of the recall that runs now."""
    from aria_engine import memory_scope

    return memory_scope.readable(model, memory_scope.current_reader())


async def in_savepoint(db, name: str, statement):
    """Run one statement on the session of a chat turn; None when the database refused it.

    The turn's transaction holds the user's message. An error outside a savepoint aborts that
    transaction and loses the turn, so the statement is undone alone and the turn goes on.
    """
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    await db.execute(text(f"SAVEPOINT {name}"))
    try:
        result = await db.execute(statement)
    except DBAPIError as exc:
        await db.execute(text(f"ROLLBACK TO SAVEPOINT {name}"))
        await db.execute(text(f"RELEASE SAVEPOINT {name}"))
        logger.warning("A statement of the turn was refused and undone (%s): %s", name, type(exc.orig).__name__)
        return None
    await db.execute(text(f"RELEASE SAVEPOINT {name}"))
    return result


@no_memory_for_isolated_agents
async def retrieve_archived_conversations(db, user_message: str, sent: list | None = None) -> Optional[str]:
    """Search archived conversations for messages matching *user_message*.

    Returns a formatted system-message string with matching archived
    conversation excerpts, or ``None`` if nothing relevant is found.
    ``sent``, when given, receives the id of every archived message of the block.
    """
    if not user_message or len(user_message.strip()) < 10:
        return None

    try:
        from db.models import EngineChatMessageArchive, EngineChatSessionArchive
        from sqlalchemy import select

        # Extract meaningful keywords from the user message for search.
        # Use the first 200 chars as a search heuristic.
        search_text = user_message.strip()[:200]

        stmt = (
            select(
                EngineChatMessageArchive.role,
                EngineChatMessageArchive.content,
                EngineChatMessageArchive.created_at,
                EngineChatSessionArchive.title,
                EngineChatMessageArchive.id,
            )
            .join(
                EngineChatSessionArchive,
                EngineChatMessageArchive.session_id == EngineChatSessionArchive.id,
            )
            .where(
                EngineChatMessageArchive.content.ilike(f"%{search_text[:80]}%"),
                EngineChatMessageArchive.role.in_(["user", "assistant"]),
                _readable_now(EngineChatSessionArchive),
            )
            .order_by(EngineChatMessageArchive.created_at.desc())
            .limit(5)
        )
        rows = (await db.execute(stmt)).all()

        if not rows:
            return None

        lines = ["[Recalled Past Conversations — excerpts from archived sessions]"]
        for role, content, created_at, title, *message_id in rows:
            _report(sent, [{"id": str(message_id[0])}] if message_id else [])
            ts = created_at.strftime("%Y-%m-%d") if created_at else "unknown"
            session_label = title or "untitled session"
            truncated = (content or "")[:400]
            if len(content or "") > 400:
                truncated += "..."
            lines.append(f"- [{ts} / {session_label}] {role}: {truncated}")

        logger.info(
            "Archive conversation injection: %d messages retrieved",
            len(rows),
        )
        return "\n".join(lines)

    except Exception as exc:
        logger.debug("Archive conversation retrieval failed (non-fatal): %s", exc)
        return None


# ── Filtered vector search (S-145) ───────────────────────────────────────────

async def set_transaction_setting(db, name: str, value) -> None:
    """Set a PostgreSQL setting for the current transaction only.

    Name and value are bound parameters: no SQL text is built from a setting.
    """
    from sqlalchemy import text
    await db.execute(text("SELECT set_config(:name, :value, true)"), {"name": name, "value": str(value)})


async def allow_filtered_vector_scan(db, max_scan_tuples: int, timeout_ms: int | None = None) -> bool:
    """Let a filtered nearest-neighbour query keep scanning the HNSW index until LIMIT rows pass the filter.

    pgvector applies WHERE after the index returned hnsw.ef_search (40) rows; without this a rare
    category yields nothing. Pass timeout_ms only where the caller owns the transaction.

    Answers False when the database refuses a setting (pgvector before 0.8.0 has no iterative scan).
    The savepoint then undoes the settings together and keeps the caller's transaction usable, so
    the query runs as it did without them.
    """
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    await db.execute(text("SAVEPOINT vector_scan_settings"))
    try:
        await set_transaction_setting(db, "hnsw.iterative_scan", "relaxed_order")
        await set_transaction_setting(db, "hnsw.max_scan_tuples", int(max_scan_tuples))
        if timeout_ms is not None:
            await set_transaction_setting(db, "statement_timeout", int(timeout_ms))
        allowed = True
    except DBAPIError as exc:
        logger.warning("The database refused a vector scan setting; the filtered search runs without these settings: %s", exc)
        await db.execute(text("ROLLBACK TO SAVEPOINT vector_scan_settings"))
        allowed = False
    await db.execute(text("RELEASE SAVEPOINT vector_scan_settings"))
    return allowed


async def _recall_rows(db, stmt) -> list | None:
    """Rows of the chat-recall query by distance, or None when the database refused it.

    The query runs on the session that carries the chat turn, after the user's message was flushed. A
    database error there aborts that transaction and loses the turn, so the settings and the query run
    inside a savepoint that is undone on error: the turn then goes on without a memory block.
    """
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    await db.execute(text("SAVEPOINT recall_query"))
    try:
        await allow_filtered_vector_scan(db, VECTOR_FILTERED_MAX_SCAN_TUPLES)
        rows = (await db.execute(stmt)).all()
    except DBAPIError as exc:
        await db.execute(text("ROLLBACK TO SAVEPOINT recall_query"))
        await db.execute(text("RELEASE SAVEPOINT recall_query"))
        logger.warning("Semantic recall query failed, this turn gets no memory block: %s", type(exc.orig).__name__)
        return None
    await db.execute(text("RELEASE SAVEPOINT recall_query"))
    return rows_by_distance(rows, 3)


def rows_by_distance(rows: list, index: int = 1) -> list:
    """relaxed_order may return neighbours slightly out of order; restore the order by distance."""
    return sorted(rows, key=lambda row: float("inf") if row[index] is None or math.isnan(row[index]) else row[index])
