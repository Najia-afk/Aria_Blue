"""
Knowledge Graph Cache Layer

LRU cache with TTL for entity lookups and traversal queries.
Designed by Aria (kg_cache_design.md). Lives in api_client (L1) so both
api_client and the knowledge_graph skill (L3) can share one cache without
inverting the skill-layer dependency direction.

Benchmarked: 73% avg speedup, 85% hit rate (kg_cache_experiment_report.md).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

logger = logging.getLogger(__name__)

def _configured_ttl(name: str) -> int:
    raw = os.getenv(name, "86400")
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a non-negative integer number of seconds") from exc
    if value < 0:
        raise ValueError(f"{name} must be a non-negative integer number of seconds")
    return value


ENTITY_TTL_SECONDS = _configured_ttl("KG_ENTITY_CACHE_TTL_SECONDS")
TRAVERSAL_TTL_SECONDS = _configured_ttl("KG_TRAVERSAL_CACHE_TTL_SECONDS")


def query_key(namespace: str, *parts: Any) -> str:
    return json.dumps([namespace, *parts], ensure_ascii=False, separators=(",", ":"))


def cache_metadata(value: dict, ttl: int, *, cached: bool, source_time: float | None = None) -> dict:
    """Return a copy with age measured from the authoritative read, across cache layers."""
    now = datetime.now(timezone.utc).timestamp()
    existing = value.get("_cache", {})
    source_time = source_time if source_time is not None else existing.get("source_time", now)
    return {**value, "_cache": {
        "cached": cached, "source_time": source_time,
        "age_seconds": max(0.0, now - source_time), "ttl_seconds": ttl,
    }}


class LRUCache:
    """Thread-safe LRU cache with TTL-based expiration."""

    def __init__(self, maxsize: int = 1000, ttl_seconds: int = 600):
        if ttl_seconds < 0:
            raise ValueError("ttl_seconds must be non-negative")
        self.maxsize = maxsize
        self.ttl_seconds = ttl_seconds
        self._cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._lock = threading.RLock()
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._generation = 0

    @property
    def generation(self) -> int:
        with self._lock:
            return self._generation

    def begin_refresh(self) -> int:
        """Invalidate old entries and reject fills begun before this refresh."""
        with self._lock:
            self.clear()
            return self._generation

    def finish_refresh(self, expected_generation: int) -> int | None:
        """Reject intervening fills unless a newer refresh or write won."""
        with self._lock:
            if expected_generation != self._generation:
                return None
            self.clear()
            return self._generation

    def put_after_refresh(self, expected_generation: int, values: dict[str, Any]) -> None:
        """Publish the refreshed values atomically with the final generation change."""
        with self._lock:
            generation = self.finish_refresh(expected_generation)
            if generation is not None:
                for key, value in values.items():
                    self.put(key, value, expected_generation=generation)

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            if key not in self._cache:
                self._misses += 1
                return None
            entry = self._cache[key]
            if entry["expires_at"] <= datetime.now(timezone.utc):
                del self._cache[key]
                self._evictions += 1
                self._misses += 1
                return None
            self._cache.move_to_end(key)
            self._hits += 1
            return entry["value"]

    def get_with_metadata(self, key: str) -> Optional[Any]:
        with self._lock:
            value = self.get(key)
            if value is None or not isinstance(value, dict):
                return value
            entry = self._cache[key]
            return cache_metadata(value, self.ttl_seconds, cached=True,
                                  source_time=entry["source_time"])

    def put(self, key: str, value: Any, *, expected_generation: int | None = None) -> None:
        with self._lock:
            if expected_generation is not None and expected_generation != self._generation:
                return
            if self.ttl_seconds == 0:
                return
            if key in self._cache:
                self._cache.move_to_end(key)
            now = datetime.now(timezone.utc)
            source_time = now.timestamp()
            if isinstance(value, dict):
                source_time = value.get("_cache", {}).get("source_time", source_time)
            self._cache[key] = {
                "value": value,
                "source_time": source_time,
                "expires_at": datetime.fromtimestamp(source_time, timezone.utc) + timedelta(seconds=self.ttl_seconds),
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

    def delete_matching(self, substring: str) -> int:
        """Delete all entries whose key contains *substring* (case-insensitive)."""
        with self._lock:
            target = substring.lower()
            to_delete = [k for k in self._cache if target in k.lower()]
            for k in to_delete:
                del self._cache[k]
            return len(to_delete)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()
            self._generation += 1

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


class KGCacheManager:
    """
    Coordinates entity and traversal caches for the KnowledgeGraphSkill.

    Usage:
        cache = KGCacheManager()

        # entity lookup
        cached = cache.get_entity("person:najia")
        if cached is None:
            entity = await api_call(...)
            cache.put_entity(entity)

        # traversal
        cached = cache.get_traversal("najia", depth=2)
        if cached is None:
            result = await api_traverse(...)
            cache.put_traversal("najia", 2, result)

        # invalidation on write
        cache.invalidate("najia")
    """

    def __init__(
        self,
        entity_maxsize: int = 1000,
        entity_ttl: int = ENTITY_TTL_SECONDS,
        traversal_maxsize: int = 500,
        traversal_ttl: int = TRAVERSAL_TTL_SECONDS,
    ):
        self._entities = LRUCache(maxsize=entity_maxsize, ttl_seconds=entity_ttl)
        self._traversals = LRUCache(maxsize=traversal_maxsize, ttl_seconds=traversal_ttl)

    # ── Entity cache ────────────────────────────────────────────

    @staticmethod
    def _entity_key(entity_id: str) -> str:
        return f"ent:id:{entity_id}"

    @staticmethod
    def _entity_name_key(name: str, entity_type: str) -> str:
        return f"ent:{entity_type}:{name}".lower()

    def get_entity(self, entity_id: str, *, with_metadata: bool = False) -> Optional[dict]:
        key = self._entity_key(entity_id)
        return self._entities.get_with_metadata(key) if with_metadata else self._entities.get(key)

    def get_entity_by_name(self, name: str, entity_type: str, *, with_metadata: bool = False) -> Optional[dict]:
        key = self._entity_name_key(name, entity_type)
        return self._entities.get_with_metadata(key) if with_metadata else self._entities.get(key)

    def put_entity(self, entity: dict, *, expected_generation: int | None = None,
                   refresh: bool = False) -> None:
        eid = entity.get("id", "")
        name = entity.get("name", "")
        etype = entity.get("type", "")
        if not (eid and name and etype):
            return
        values = {self._entity_key(eid): entity, self._entity_name_key(name, etype): entity}
        if refresh:
            if expected_generation is None:
                raise ValueError("refresh requires an expected generation")
            self._entities.put_after_refresh(expected_generation, values)
        else:
            for key, value in values.items():
                self._entities.put(key, value, expected_generation=expected_generation)

    # ── Traversal cache ─────────────────────────────────────────

    @staticmethod
    def _traversal_key(
        entity_name: str,
        depth: int,
        relation: str | None = None,
        entity_type: str | None = None,
        *,
        namespace: str = "organic",
        direction: str = "both",
        representation: str = "api",
    ) -> str:
        raw = json.dumps([namespace, direction, representation, entity_name, depth, relation, entity_type], ensure_ascii=False)
        return f"trav:{hashlib.sha256(raw.encode()).hexdigest()}"

    def get_traversal(
        self,
        entity_name: str,
        depth: int,
        relation: str | None = None,
        entity_type: str | None = None,
        *,
        namespace: str = "organic",
        direction: str = "both",
        representation: str = "api",
        with_metadata: bool = False,
    ) -> Optional[dict]:
        key = self._traversal_key(entity_name, depth, relation, entity_type,
                                  namespace=namespace, direction=direction, representation=representation)
        return self._traversals.get_with_metadata(key) if with_metadata else self._traversals.get(key)

    def put_traversal(
        self,
        entity_name: str,
        depth: int,
        result: dict,
        relation: str | None = None,
        entity_type: str | None = None,
        *,
        namespace: str = "organic",
        direction: str = "both",
        representation: str = "api",
        expected_generation: int | None = None,
        refresh: bool = False,
    ) -> None:
        key = self._traversal_key(entity_name, depth, relation, entity_type,
                                  namespace=namespace, direction=direction, representation=representation)
        if refresh:
            if expected_generation is None:
                raise ValueError("refresh requires an expected generation")
            self._traversals.put_after_refresh(expected_generation, {key: result})
        else:
            self._traversals.put(key, result, expected_generation=expected_generation)

    # ── Invalidation ────────────────────────────────────────────

    def invalidate(self, entity_name: str) -> int:
        """Invalidate all cache entries related to *entity_name*."""
        # A mutation can affect aliases, searches, intermediate nodes and edges.
        # Conservatively clear both bounded caches rather than inspect hashed keys.
        count = self.stats["total_items"]
        self.clear()
        if count:
            logger.debug("KG cache: invalidated %d entries for %s", count, entity_name)
        return count

    def clear(self) -> None:
        self._entities.clear()
        self._traversals.clear()
        logger.info("KG cache: all entries cleared")

    # ── Stats ───────────────────────────────────────────────────

    @property
    def stats(self) -> dict[str, Any]:
        e = self._entities.stats
        t = self._traversals.stats
        return {
            "entity_cache": e,
            "traversal_cache": t,
            "total_items": e["size"] + t["size"],
        }


# ── Module-level singleton ──────────────────────────────────────
# All code paths (api_client, kernel_router, KG skill) share one cache.

_shared_cache: KGCacheManager | None = None
_shared_lock = threading.Lock()


def get_shared_cache() -> KGCacheManager:
    """Return the process-wide KGCacheManager singleton."""
    global _shared_cache
    if _shared_cache is None:
        with _shared_lock:
            if _shared_cache is None:
                _shared_cache = KGCacheManager()
                logger.info("KG cache: shared singleton created")
    return _shared_cache
