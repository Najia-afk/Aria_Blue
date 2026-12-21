"""Tests for the KG cache layer (cache.py)."""
from __future__ import annotations

import time
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
import pytest
import yaml
from aria_skills.api_client.cache import LRUCache, KGCacheManager


@pytest.mark.parametrize("service", ["aria-api", "aria-engine", "aria-brain"])
def test_compose_passes_kg_cache_ttls_without_shadow_defaults(service):
    root = Path(__file__).resolve().parents[2]
    compose = yaml.safe_load((root / "stacks/brain/docker-compose.yml").read_text())
    environment = compose["services"][service]["environment"]
    keys = ("KG_ENTITY_CACHE_TTL_SECONDS", "KG_TRAVERSAL_CACHE_TTL_SECONDS")
    assert all(key in environment and environment[key] is None for key in keys)

    base_env = {
        "HOME": os.environ.get("HOME", ""),
        "PATH": os.environ["PATH"],
        "PYTHONPATH": f"{root / 'src/api'}:{root}",
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",
    }
    for configured, expected in [({}, "86400 86400"),
                                 ({keys[0]: "17", keys[1]: "23"}, "17 23"),
                                 ({keys[0]: "0", keys[1]: "0"}, "0 0")]:
        passed = {key: configured[key] for key in keys if key in configured}
        output = subprocess.check_output(
            [sys.executable, "-c", "from aria_skills.api_client.cache import KGCacheManager; "
             "c=KGCacheManager(); print(c.stats['entity_cache']['ttl_seconds'], "
             "c.stats['traversal_cache']['ttl_seconds'])"],
            env={**base_env, **passed}, cwd=root, text=True,
        )
        assert output.strip() == expected


# ---------------------------------------------------------------------------
# LRUCache
# ---------------------------------------------------------------------------

class TestLRUCache:
    def test_put_get(self):
        c = LRUCache(maxsize=10, ttl_seconds=60)
        c.put("a", {"val": 1})
        assert c.get("a") == {"val": 1}

    def test_miss(self):
        c = LRUCache(maxsize=10, ttl_seconds=60)
        assert c.get("missing") is None
        assert c.stats["misses"] == 1

    def test_eviction_at_capacity(self):
        c = LRUCache(maxsize=2, ttl_seconds=60)
        c.put("a", 1)
        c.put("b", 2)
        c.put("c", 3)  # should evict "a"
        assert c.get("a") is None
        assert c.get("b") == 2
        assert c.get("c") == 3
        assert c.stats["evictions"] == 1

    def test_lru_order(self):
        c = LRUCache(maxsize=2, ttl_seconds=60)
        c.put("a", 1)
        c.put("b", 2)
        c.get("a")       # touch "a", making "b" least recent
        c.put("c", 3)    # should evict "b"
        assert c.get("a") == 1
        assert c.get("b") is None

    def test_ttl_expiry(self):
        c = LRUCache(maxsize=10, ttl_seconds=1)
        c.put("x", "val")
        assert c.get("x") == "val"
        time.sleep(1.1)
        assert c.get("x") is None

    def test_delete(self):
        c = LRUCache(maxsize=10, ttl_seconds=60)
        c.put("k", 42)
        assert c.delete("k") is True
        assert c.get("k") is None
        assert c.delete("nope") is False

    def test_delete_matching(self):
        c = LRUCache(maxsize=10, ttl_seconds=60)
        c.put("entity:python", 1)
        c.put("entity:rust", 2)
        c.put("traversal:python:1", 3)
        assert c.delete_matching("python") == 2
        assert c.get("entity:python") is None
        assert c.get("entity:rust") == 2

    def test_clear(self):
        c = LRUCache(maxsize=10, ttl_seconds=60)
        c.put("a", 1)
        c.put("b", 2)
        c.clear()
        assert c.stats["size"] == 0

    def test_hit_rate(self):
        c = LRUCache(maxsize=10, ttl_seconds=60)
        c.put("a", 1)
        c.get("a")   # hit
        c.get("a")   # hit
        c.get("b")   # miss
        assert c.stats["hits"] == 2
        assert c.stats["misses"] == 1
        assert c.stats["hit_rate"] == pytest.approx(2 / 3, abs=0.01)


# ---------------------------------------------------------------------------
# KGCacheManager
# ---------------------------------------------------------------------------

class TestKGCacheManager:
    def test_isolation_and_invalidation(self):
        m = KGCacheManager()
        assert m.stats["entity_cache"]["ttl_seconds"] == 86400
        assert m.stats["traversal_cache"]["ttl_seconds"] == 86400
        m.put_traversal("A", 2, {"nodes": ["B"]}, namespace="organic", direction="incoming", representation="api")
        for namespace, direction, representation in [
            ("skill", "incoming", "api"),
            ("organic", "outgoing", "api"),
            ("organic", "incoming", "skill"),
        ]:
            assert m.get_traversal("A", 2, namespace=namespace, direction=direction, representation=representation) is None
        m.put_entity({"id": "B", "name": "Beta", "type": "x"})
        m.invalidate("Beta")
        assert m.get_entity("B") is None
        assert m.get_traversal("A", 2, namespace="organic", direction="incoming", representation="api") is None

    def test_age_does_not_restart_when_a_second_cache_stores_response(self):
        source = datetime.now(timezone.utc).timestamp() - 86399
        first = LRUCache(ttl_seconds=86400)
        first.put("q", {"nodes": [], "_cache": {"source_time": source}})
        response = first.get_with_metadata("q")
        assert response["_cache"]["age_seconds"] >= 86399
        second = LRUCache(ttl_seconds=86400)
        second.put("q", response)
        assert second.get_with_metadata("q")["_cache"]["age_seconds"] >= 86399
        second.put("expired", {"_cache": {"source_time": source - 2}})
        assert second.get("expired") is None

    def test_inflight_read_cannot_repopulate_after_invalidation(self):
        manager = KGCacheManager()
        generation = manager._traversals.generation
        manager.invalidate("intermediate")
        manager.put_traversal("start", 2, {"nodes": []}, expected_generation=generation)
        assert manager.get_traversal("start", 2) is None

    def test_write_or_newer_refresh_wins_over_older_refresh(self):
        manager = KGCacheManager()
        old = manager._traversals.begin_refresh()
        manager.invalidate("changed")
        assert manager._traversals.finish_refresh(old) is None
        old = manager._traversals.begin_refresh()
        newer = manager._traversals.begin_refresh()
        assert manager._traversals.finish_refresh(old) is None
        assert manager._traversals.finish_refresh(newer) is not None

    def test_ttl_is_centrally_configurable_per_process(self):
        env = {**os.environ, "KG_ENTITY_CACHE_TTL_SECONDS": "17", "KG_TRAVERSAL_CACHE_TTL_SECONDS": "23"}
        output = subprocess.check_output(
            [sys.executable, "-c", "from aria_skills.api_client.cache import KGCacheManager; "
             "c=KGCacheManager(); print(c.stats['entity_cache']['ttl_seconds'], "
             "c.stats['traversal_cache']['ttl_seconds'])"],
            env=env, text=True,
        )
        assert output.strip() == "17 23"

    @pytest.mark.parametrize("variable", ["KG_ENTITY_CACHE_TTL_SECONDS", "KG_TRAVERSAL_CACHE_TTL_SECONDS"])
    def test_negative_ttl_is_rejected(self, variable):
        env = {**os.environ, variable: "-1"}
        result = subprocess.run(
            [sys.executable, "-c", "import aria_skills.api_client.cache"],
            env=env, text=True, capture_output=True,
        )
        assert result.returncode != 0
        assert variable in result.stderr and "non-negative" in result.stderr

    def test_zero_ttl_disables_cache(self):
        cache = LRUCache(ttl_seconds=0)
        cache.put("x", {"value": 1})
        assert cache.get("x") is None
        assert cache.stats["size"] == 0
        manager = KGCacheManager(entity_ttl=0, traversal_ttl=0)
        manager.put_entity({"id": "a", "name": "A", "type": "x"})
        manager.put_traversal("A", 1, {"nodes": []})
        assert manager.stats["total_items"] == 0
        with pytest.raises(ValueError, match="non-negative"):
            KGCacheManager(entity_ttl=-1)

    def test_entity_roundtrip(self):
        m = KGCacheManager()
        entity = {"id": "concept:python", "name": "Python", "type": "concept"}
        m.put_entity(entity)
        assert m.get_entity("concept:python") == entity
        assert m.get_entity_by_name("Python", "concept") == entity

    def test_traversal_roundtrip(self):
        m = KGCacheManager()
        result = {"entities": [{"id": "a"}], "relations": [], "total_entities": 1, "total_relations": 0}
        m.put_traversal("Python", 2, result)
        assert m.get_traversal("Python", 2) == result
        assert m.get_traversal("Python", 1) is None  # different depth = miss

    def test_traversal_with_filters(self):
        m = KGCacheManager()
        r1 = {"entities": [{"id": "a"}]}
        r2 = {"entities": [{"id": "b"}]}
        m.put_traversal("Python", 1, r1, relation="uses")
        m.put_traversal("Python", 1, r2, relation="knows")
        assert m.get_traversal("Python", 1, relation="uses") == r1
        assert m.get_traversal("Python", 1, relation="knows") == r2

    def test_traversal_directions_are_separate_and_default_to_both(self):
        m = KGCacheManager()
        results = {direction: {"direction": direction} for direction in ("incoming", "outgoing", "both")}
        for direction, result in results.items():
            m.put_traversal("Python", 2, result, "uses", "concept", direction=direction)
        for direction, result in results.items():
            assert m.get_traversal("Python", 2, "uses", "concept", direction=direction) == result
        assert m.get_traversal("Python", 2, "uses", "concept") == results["both"]

    def test_invalidate(self):
        m = KGCacheManager()
        m.put_entity({"id": "concept:python", "name": "Python", "type": "concept"})
        m.put_traversal("Python", 1, {"x": 1})
        count = m.invalidate("python")
        assert count >= 1
        assert m.get_entity("concept:python") is None

    def test_invalidate_clears_all_traversals_and_entities(self):
        m = KGCacheManager()
        m.put_entity({"id": "concept:python", "name": "Python", "type": "concept"})
        m.put_entity({"id": "concept:rust", "name": "Rust", "type": "concept"})
        m.put_traversal("Python", 1, {"x": 1})
        m.put_traversal("Rust", 2, {"x": 2})

        m.invalidate("python")
        assert m.get_entity("concept:python") is None
        assert m.get_entity_by_name("Python", "concept") is None
        assert m.get_entity("concept:rust") is None
        assert m.get_traversal("Python", 1) is None
        assert m.get_traversal("Rust", 2) is None

    def test_clear(self):
        m = KGCacheManager()
        m.put_entity({"id": "a:b", "name": "B", "type": "a"})
        m.put_traversal("B", 1, {"x": 1})
        m.clear()
        assert m.stats["total_items"] == 0

    def test_stats(self):
        m = KGCacheManager()
        m.put_entity({"id": "a:x", "name": "X", "type": "a"})
        m.get_entity("a:x")       # hit
        m.get_entity("missing")   # miss
        s = m.stats
        assert s["entity_cache"]["hits"] == 1
        assert s["entity_cache"]["misses"] == 1
        assert s["total_items"] == 2  # two cache keys for one entity (id + name:type)
