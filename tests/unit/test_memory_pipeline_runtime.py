"""Regression checks for production memory retrieval and bridge contracts."""
from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from aria_engine.memory_cache import MemoryCacheManager, retrieve_semantic_memories


def test_embedding_cache_uses_complete_case_sensitive_input():
    cache = MemoryCacheManager()
    prefix = "shared context " * 50
    first = prefix + "the change is approved"
    second = prefix + "the change is not approved"
    cache.put_embedding(first, [0.1] * 768)
    assert cache.get_embedding(first) == [0.1] * 768
    assert cache.get_embedding(second) is None
    assert cache._embedding_key("Aria") != cache._embedding_key("aria")


def test_semantic_cache_uses_complete_vector_without_rounding():
    cache = MemoryCacheManager()
    first = [0.0] * 8 + [0.1] * 760
    second = [0.0] * 8 + [-0.1] * 760
    near = first.copy()
    near[0] = 0.00000001
    cache.put_semantic_results(first, [{"content": "first"}])
    assert cache.get_semantic_results(first) == [{"content": "first"}]
    assert cache.get_semantic_results(second) is None
    assert cache.get_semantic_results(near) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("distance", "expected"),
    [(0.0, True), (0.00000001, True), (0.2, True), (0.8, False),
     (None, False), (float("nan"), False), (float("inf"), False)],
)
async def test_recall_handles_exact_missing_and_nonfinite_distances(monkeypatch, distance, expected):
    import sqlalchemy
    import aria_engine.memory_cache as memory_cache

    query = MagicMock()
    query.where.return_value = query
    query.order_by.return_value = query
    query.limit.return_value = query
    monkeypatch.setattr(sqlalchemy, "select", MagicMock(return_value=query))
    routers = ModuleType("routers")
    routers.__path__ = []
    memories = ModuleType("routers.memories")
    memories.generate_embedding = AsyncMock(return_value=[0.1] * 768)
    monkeypatch.setitem(sys.modules, "routers", routers)
    monkeypatch.setitem(sys.modules, "routers.memories", memories)
    cache = MemoryCacheManager()
    monkeypatch.setattr(memory_cache, "get_memory_cache", lambda: cache)
    result = MagicMock()
    result.all.return_value = [("Verified decision", "decision", 0.9, distance)]
    database = SimpleNamespace(execute=AsyncMock(return_value=result))
    block = await retrieve_semantic_memories.__wrapped__(database, "a controlled memory question")
    assert bool(block) is expected
    assert database.execute.await_count == 7  # the recall savepoint, a savepoint around two settings (S-145), the query, the release
    assert query.where.call_count >= 1


@pytest.mark.asyncio
async def test_recall_diversifies_duplicate_content(monkeypatch):
    import sqlalchemy
    import aria_engine.memory_cache as memory_cache

    query = MagicMock()
    query.where.return_value = query
    query.order_by.return_value = query
    query.limit.return_value = query
    monkeypatch.setattr(sqlalchemy, "select", MagicMock(return_value=query))
    routers = ModuleType("routers")
    routers.__path__ = []
    memories = ModuleType("routers.memories")
    memories.generate_embedding = AsyncMock(return_value=[0.1] * 768)
    monkeypatch.setitem(sys.modules, "routers", routers)
    monkeypatch.setitem(sys.modules, "routers.memories", memories)
    monkeypatch.setattr(memory_cache, "get_memory_cache", MemoryCacheManager)
    result = MagicMock()
    result.all.return_value = [("Repeated evidence", "decision", 0.9, 0.1)] * 6 + [("Independent evidence", "decision", 0.8, 0.2)]
    database = SimpleNamespace(execute=AsyncMock(return_value=result))
    block = await retrieve_semantic_memories.__wrapped__(database, "a controlled memory question")
    assert block.count("Repeated evidence") == 1
    assert "Independent evidence" in block


@pytest.mark.asyncio
async def test_semantic_recall_uses_weight_within_relevant_candidates(monkeypatch):
    import sqlalchemy
    import aria_engine.memory_cache as memory_cache

    query = MagicMock()
    query.where.return_value = query
    query.order_by.return_value = query
    query.limit.return_value = query
    monkeypatch.setattr(sqlalchemy, "select", MagicMock(return_value=query))
    routers = ModuleType("routers")
    routers.__path__ = []
    memories = ModuleType("routers.memories")
    memories.generate_embedding = AsyncMock(return_value=[0.1] * 768)
    monkeypatch.setitem(sys.modules, "routers", routers)
    monkeypatch.setitem(sys.modules, "routers.memories", memories)
    monkeypatch.setattr(memory_cache, "get_memory_cache", MemoryCacheManager)
    result = MagicMock()
    result.all.return_value = [
        ("Closer but unimportant", "general", 0.0, 0.1, None, None, None, None, None, None),
        ("Important and relevant", "general", 1.0, 0.12, None, None, None, None, None, None),
    ]
    database = SimpleNamespace(execute=AsyncMock(return_value=result))

    block = await retrieve_semantic_memories.__wrapped__(database, "a controlled memory question")

    assert block.index("Important and relevant") < block.index("Closer but unimportant")


@pytest.mark.asyncio
@pytest.mark.parametrize("envelope", ["items", "thoughts", "list"])
async def test_consolidation_bridge_accepts_current_and_legacy_thought_envelopes(monkeypatch, envelope):
    from aria_mind.heartbeat import Heartbeat
    from aria_skills.base import SkillResult
    import aria_skills.api_client as api_client
    import aria_mind.metacognition as metacognition

    thought = {"content": "A verified decision worth retaining", "category": "decision"}
    payload = [thought] if envelope == "list" else {envelope: [thought]}
    client = SimpleNamespace(
        get_activities=AsyncMock(return_value=SkillResult.ok({"items": []})),
        get_thoughts=AsyncMock(return_value=SkillResult.ok(payload)),
    )
    monkeypatch.setattr(api_client, "get_api_client", AsyncMock(return_value=client))
    monkeypatch.setattr(metacognition, "get_metacognitive_engine", MagicMock())
    memory = SimpleNamespace(consolidate=AsyncMock(return_value={"consolidated": False}))
    heartbeat = SimpleNamespace(
        _mind=SimpleNamespace(memory=memory, cognition=SimpleNamespace(_skills={})),
        logger=MagicMock(), _promote_surface_to_medium=AsyncMock(), _promote_medium_to_deep=AsyncMock(),
    )
    await Heartbeat._trigger_consolidation(heartbeat)
    forwarded = memory.consolidate.await_args.kwargs["extra_entries"]
    assert len(forwarded) == 1
    assert forwarded[0]["content"] == thought["content"]


def test_brain_compose_wires_authenticated_api_client():
    from pathlib import Path
    import yaml

    root = Path(__file__).resolve().parents[2]
    manifest = root / "stacks/brain/docker-compose.yml"
    if not manifest.is_file():
        pytest.skip("deployment manifest is not mounted in the unit-only runtime")
    compose = yaml.safe_load(manifest.read_text())
    environment = compose["services"]["aria-brain"]["environment"]
    assert environment["ARIA_API_KEY"] == "${ARIA_API_KEY:-}"
    assert environment["ARIA_API_URL"].endswith("/api")


def test_logging_redacts_credential_bearing_telegram_urls():
    import logging
    from aria_mind.logging_config import CredentialRedactingFormatter

    formatter = CredentialRedactingFormatter("%(message)s")
    record = logging.LogRecord("httpx", logging.WARNING, __file__, 1, "request %s", ("https://api.telegram.org/bot123:fake-secret/getUpdates",), None)
    rendered = formatter.format(record)
    assert "fake-secret" not in rendered
    assert "[REDACTED]/getUpdates" in rendered


@pytest.mark.asyncio
async def test_heartbeat_does_not_invent_goal_progress_without_verification(monkeypatch):
    from aria_mind.heartbeat import Heartbeat
    from aria_skills.base import SkillResult
    import aria_skills.api_client as api_client

    client = MagicMock()
    client.get_goals = AsyncMock(return_value=SkillResult.ok({"items": [{"goal_id": "controlled-goal", "title": "Review a bounded task", "progress": 40, "board_column": "doing"}]}))
    for method in ["move_goal", "update_goal", "create_activity", "seed_memories", "set_memory"]:
        setattr(client, method, AsyncMock(return_value=SkillResult.ok({})))
    monkeypatch.setattr(api_client, "get_api_client", AsyncMock(return_value=client))
    heartbeat = SimpleNamespace(
        _mind=SimpleNamespace(cognition=SimpleNamespace(_skills={"api_client": client}), memory=None),
        _get_focus_level=AsyncMock(return_value="L2"), FOCUS_ROUTING=Heartbeat.FOCUS_ROUTING,
        logger=MagicMock(),
    )
    await Heartbeat._check_goals(heartbeat)
    assert all(call.kwargs.get("progress", 40) <= 40 for call in client.update_goal.await_args_list)


@pytest.mark.asyncio
async def test_prompt_loads_live_goal_states_in_priority_order(monkeypatch):
    import sqlalchemy
    import db.models as models
    from aria_engine.prompts import PromptAssembler

    goal = SimpleNamespace(title=MagicMock(), status=MagicMock(), priority=MagicMock())
    monkeypatch.setattr(models, "Goal", goal)
    query = MagicMock()
    query.where.return_value = query
    query.order_by.return_value = query
    query.limit.return_value = query
    monkeypatch.setattr(sqlalchemy, "select", MagicMock(return_value=query))
    agent_result = MagicMock()
    agent_result.scalar_one_or_none.return_value = None
    goals_result = MagicMock()
    goals_result.fetchall.return_value = [("Verified current goal",)]
    database = SimpleNamespace(execute=AsyncMock(side_effect=[agent_result, goals_result]))
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=database)
    context.__aexit__ = AsyncMock(return_value=False)
    assembler = PromptAssembler(SimpleNamespace())
    assembler.assemble = MagicMock(return_value="assembled")
    await assembler.assemble_for_session("aria", lambda: context)
    goal.status.in_.assert_called_once_with(["active", "doing", "in_progress"])
    goal.priority.asc.assert_called_once()
    assert assembler.assemble.call_args.kwargs["goals"] == ["Verified current goal"]