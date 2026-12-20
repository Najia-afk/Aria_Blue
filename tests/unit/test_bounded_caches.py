"""S-245: the caches of the API process are bounded in size, not only in count."""
from __future__ import annotations

from array import array

from aria_engine.limits import LIMITS
from aria_engine.memory_cache import MemoryCacheManager
from aria_engine.tool_registry import ToolRegistry, ToolResult


def _result(call_id: str, chars: int) -> ToolResult:
    return ToolResult(tool_call_id=call_id, name="a_tool", content="x" * chars)


def test_tool_results_kept_for_a_replay_are_bounded_by_their_size():
    registry = ToolRegistry()
    registry._executed_cache_max_chars = 100
    for call_id in ("a", "b", "c"):
        registry._remember_executed(call_id, _result(call_id, 40))
    assert list(registry._executed_cache) == ["b", "c"] and registry._executed_cache_chars == 80
    registry._remember_executed("big", _result("big", 500))
    assert list(registry._executed_cache) == ["big"]  # the newest stays, whatever its size
    registry._remember_executed("d", _result("d", 10))
    assert list(registry._executed_cache) == ["d"] and registry._executed_cache_chars == 10


def test_tool_results_are_still_bounded_by_their_count():
    registry = ToolRegistry()
    for i in range(LIMITS.executed_cache_entries + 5):
        registry._remember_executed(f"id-{i}", _result(f"id-{i}", 1))
    assert len(registry._executed_cache) == LIMITS.executed_cache_entries
    assert "id-4" not in registry._executed_cache and "id-5" in registry._executed_cache


def test_tool_result_replay_is_scoped_to_a_session():
    registry = ToolRegistry()
    registry._remember_executed("call-1", _result("call-1", 10), "session-a")
    registry._remember_executed("call-1", _result("call-1", 20), "session-b")
    assert "session-a:call-1" in registry._executed_cache
    assert "session-b:call-1" in registry._executed_cache
    assert registry._executed_cache["session-a:call-1"].content == "x" * 10
    assert registry._executed_cache["session-b:call-1"].content == "x" * 20


def test_a_cached_vector_is_packed_and_comes_back_as_the_same_list():
    cache = MemoryCacheManager()
    vector = [0.1, -0.25, 1 / 3]
    cache.put_embedding("some text", vector)
    kept = cache._embeddings.get(cache._embedding_key("some text"))
    assert isinstance(kept, array) and kept.itemsize == 8
    assert cache.get_embedding("some text") == vector
    assert cache._embeddings.maxsize == LIMITS.embedding_cache_entries
