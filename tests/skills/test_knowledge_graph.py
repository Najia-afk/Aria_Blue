"""
Tests for the knowledge_graph skill (Layer 3 — domain).

Covers:
- Entity creation (stored, and the failure when the API did not confirm it)
- Relation management
- Entity querying / search
- Graph traversal
- Error paths and read fallbacks
"""
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from aria_skills.base import SkillConfig, SkillResult, SkillStatus


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_api():
    """Build a mock API client with knowledge-graph endpoints."""
    api = AsyncMock()

    # POST responses
    api.post = AsyncMock(return_value=MagicMock(
        data={"id": "concept:python", "name": "Python", "type": "concept"},
        error=None,
        __bool__=lambda self: True,
    ))

    # GET responses (entities list)
    api.get = AsyncMock(return_value=MagicMock(
        data={"entities": [
            {"id": "concept:python", "name": "Python", "type": "concept"},
        ]},
        error=None,
        __bool__=lambda self: True,
    ))

    return api


async def _make_skill(api=None):
    api = api or _mock_api()
    with patch("aria_skills.knowledge_graph.get_api_client", new_callable=AsyncMock, return_value=api):
        from aria_skills.knowledge_graph import KnowledgeGraphSkill
        skill = KnowledgeGraphSkill(SkillConfig(name="knowledge_graph"))
        await skill.initialize()
    return skill, api


# ---------------------------------------------------------------------------
# Tests — Lifecycle
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_initialize():
    skill, _ = await _make_skill()
    assert await skill.health_check() == SkillStatus.AVAILABLE


@pytest.mark.asyncio
async def test_close():
    skill, _ = await _make_skill()
    await skill.close()
    assert skill._api is None


# ---------------------------------------------------------------------------
# Tests — Entity Creation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_add_entity():
    skill, api = await _make_skill()
    result = await skill.add_entity(name="Python", entity_type="concept")
    assert result.success
    api.post.assert_awaited_once()
    call_args = api.post.call_args
    assert "/knowledge-graph/entities" in call_args.args[0]


@pytest.mark.asyncio
async def test_add_entity_with_properties():
    skill, api = await _make_skill()
    result = await skill.add_entity(
        name="FastAPI", entity_type="framework",
        properties={"language": "python", "version": "0.100"}
    )
    assert result.success


# S-284: an entity or relation the API did not confirm is a failure that names it; no copy stays in the process.
NOT_CONFIRMED = [
    AsyncMock(side_effect=Exception("API down")),
    AsyncMock(return_value=MagicMock(
        __bool__=lambda self: False,
        error="POST /knowledge-graph/entities failed: the API answered HTTP 409: Entity creation failed",
    )),
    AsyncMock(return_value=MagicMock(
        __bool__=lambda self: True, error=None,
        data={"created": False, "skipped": True, "reason": "test_or_noise_payload"},
    )),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("post", NOT_CONFIRMED)
async def test_add_entity_not_stored_is_a_failure(post):
    api = _mock_api()
    api.post = post
    skill, _ = await _make_skill(api)

    result = await skill.add_entity(name="LocalOnly", entity_type="person")

    assert result.success is False and result.data is None
    assert result.error.startswith("Entity 'LocalOnly' (person) was NOT stored: ")
    assert "What you can do" in result.error and "/knowledge-graph" not in result.error
    assert skill._entities == {}


@pytest.mark.asyncio
async def test_add_entity_success_answer_is_the_api_answer():
    skill, _ = await _make_skill()

    result = await skill.add_entity(name="Python", entity_type="concept")

    assert result.success and result.data == {"id": "concept:python", "name": "Python", "type": "concept"}


# ---------------------------------------------------------------------------
# Tests — Relation Management
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_add_relation():
    skill, api = await _make_skill()
    result = await skill.add_relation(
        from_entity="concept:python", relation="uses", to_entity="concept:pip"
    )
    assert result.success


@pytest.mark.asyncio
@pytest.mark.parametrize("post", NOT_CONFIRMED)
async def test_add_relation_not_stored_is_a_failure(post):
    api = _mock_api()
    api.post = post
    skill, _ = await _make_skill(api)

    result = await skill.add_relation(from_entity="a", relation="related", to_entity="b")

    assert result.success is False and result.data is None
    assert result.error.startswith("Relation a -[related]-> b was NOT stored: ")
    assert skill._relations == []


@pytest.mark.asyncio
async def test_add_relation_success_answer_is_the_api_answer():
    api = _mock_api()
    api.post = AsyncMock(return_value=MagicMock(
        __bool__=lambda self: True, error=None, data={"id": "rel-1", "created": True},
    ))
    skill, _ = await _make_skill(api)

    result = await skill.add_relation(from_entity="a", relation="related", to_entity="b")

    assert result.success and result.data == {"id": "rel-1", "created": True}


# ---------------------------------------------------------------------------
# Tests — Entity Querying
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_entity():
    skill, api = await _make_skill()
    result = await skill.get_entity(query="Python")
    assert result.success
    assert result.data["entity"]["name"] == "Python"


@pytest.mark.asyncio
async def test_get_entity_not_found():
    api = _mock_api()
    api.get = AsyncMock(return_value=MagicMock(
        data={"entities": []},
        error=None,
        __bool__=lambda self: True,
    ))
    skill, _ = await _make_skill(api)
    result = await skill.get_entity(query="Nonexistent")
    assert not result.success


@pytest.mark.asyncio
async def test_get_entity_no_query():
    skill, _ = await _make_skill()
    result = await skill.get_entity()
    assert not result.success


# ---------------------------------------------------------------------------
# Tests — Graph Traversal / Query
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_query_by_entity_name():
    api = _mock_api()
    api.get = AsyncMock(return_value=MagicMock(
        data={"nodes": [{"id": "python"}], "edges": [{"from": "python", "to": "pip"}],
              "total_nodes": 1, "total_edges": 1},
        error=None,
        __bool__=lambda self: True,
    ))
    skill, _ = await _make_skill(api)
    result = await skill.query(entity_name="Python", depth=2)
    assert result.success
    assert "entities" in result.data


@pytest.mark.asyncio
async def test_query_by_type_failure_is_not_an_empty_success():
    api = _mock_api()
    api.get = AsyncMock(side_effect=Exception("Offline"))
    skill, _ = await _make_skill(api)
    # Pre-populate fallback
    skill._entities["concept:test"] = {"id": "concept:test", "name": "Test", "type": "concept"}
    result = await skill.query(entity_type="concept")
    assert not result.success
    assert "unavailable" in result.error


@pytest.mark.asyncio
async def test_get_entities_alias():
    """get_entities is a real, registered tool (alias for query()'s list mode)
    so agents that hallucinate this plural name don't hard-fail."""
    skill, api = await _make_skill()
    result = await skill.get_entities(type="concept", limit=10)
    assert result.success
    assert "entities" in result.data


@pytest.mark.asyncio
async def test_ack_is_not_cached_and_exact_id_is_not_a_name_search():
    skill, api = await _make_skill()
    skill._cache.clear()
    api.post.return_value = SkillResult.ok({"id": "123", "created": True})
    assert (await skill.add_entity("Alpha", "concept")).success
    api.get.return_value = SkillResult.ok({"entities": [{"id": "123", "name": "Alpha", "type": "concept"}]})
    result = await skill.get_entity(entity_id="123")
    assert result.data["entity"]["name"] == "Alpha"
    assert api.get.call_args.kwargs["params"]["entity_id"] == "123"
    api.get.reset_mock()
    cached = await skill.get_entity(entity_id="123")
    assert cached.data["_cached"] and cached.data["_cache"]["age_seconds"] >= 0
    assert not api.get.called
    await skill.get_entity(entity_id="123", refresh=True)
    assert api.get.called


@pytest.mark.asyncio
async def test_cold_name_lookup_paginates_and_failure_is_not_not_found():
    skill, api = await _make_skill()
    skill._cache.clear()
    first = [{"id": str(i), "name": "other", "type": "concept"} for i in range(500)]
    api.get.side_effect = [
        SkillResult.ok({"entities": first}),
        SkillResult.ok({"entities": [{"id": "last", "name": "Unique", "type": "concept"}]}),
    ]
    assert (await skill.get_entity(query="Unique")).data["entity"]["id"] == "last"
    assert api.get.call_args.kwargs["params"]["offset"] == 500
    api.get.side_effect = RuntimeError("offline")
    failed = await skill.get_entity(entity_id="missing", refresh=True)
    assert not failed.success and "unavailable" in failed.error


@pytest.mark.asyncio
async def test_relation_only_and_empty_vs_failure():
    skill, api = await _make_skill()
    skill._cache.clear()
    api.get.side_effect = [
        SkillResult.ok({"entities": [{"id": "a", "name": "A", "type": "x"}]}),
        SkillResult.ok({"relations": [{"relation_type": "knows"}]}),
    ]
    result = await skill.query(relation="knows")
    assert result.success and result.data["total_relations"] == 1
    assert all(call.kwargs["params"]["relation_type"] == "knows" for call in api.get.call_args_list)
    api.get.side_effect = None
    api.get.return_value = SkillResult.ok({"entities": []})
    empty = await skill.query()
    assert empty.success and empty.data["entities"] == []
    api.get.side_effect = RuntimeError("down")
    failed = await skill.query(entity_name="A", refresh=True)
    assert not failed.success and "unavailable" in failed.error


@pytest.mark.asyncio
async def test_skill_projection_refresh_bypasses_server_and_own_cache():
    skill, api = await _make_skill()
    skill._cache.clear()
    api.get.return_value = SkillResult.ok({"nodes": [{"id": "a", "type": "x"}], "edges": [], "total_edges": 0})
    first = await skill.query(entity_name="A", entity_type="x")
    assert first.data["entities"][0]["id"] == "a"
    assert (await skill.query(entity_name="A", entity_type="x")).data["_cached"]
    api.get.reset_mock()
    await skill.query(entity_name="A", entity_type="x", refresh=True)
    assert api.get.call_args.kwargs["params"]["refresh"] is True


@pytest.mark.asyncio
async def test_successful_relation_write_invalidates_intermediate_and_aliases():
    skill, api = await _make_skill()
    skill._cache.clear()
    skill._cache.put_entity({"id": "id-b", "name": "Beta", "type": "x"})
    skill._cache.put_traversal("A", 2, {"nodes": ["A", "id-b"]})
    api.post.return_value = SkillResult.ok({"id": "edge", "created": True})
    assert (await skill.add_relation("id-b", "knows", "C")).success
    assert skill._cache.get_entity_by_name("Beta", "x") is None
    assert skill._cache.get_entity("id-b") is None
    assert skill._cache.get_traversal("A", 2) is None


@pytest.mark.asyncio
async def test_malformed_and_application_error_are_not_empty():
    skill, api = await _make_skill()
    skill._cache.clear()
    for data in ({}, {"error": "backend unavailable"}):
        api.get.return_value = SkillResult.ok(data)
        result = await skill.query(entity_name="A", refresh=True)
        assert not result.success and "unavailable" in result.error
