"""
Tests for the unified_search skill (Layer 3 — domain).

Covers:
- RRFMerger: merge, deduplication, weighting
- Backend wrappers (SemanticBackend, GraphBackend, MemoryBackend)
- UnifiedSearchSkill: initialize, search, semantic_search, graph_search, memory_search
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from aria_skills.base import SkillConfig, SkillResult, SkillStatus
from aria_skills.unified_search import (
    ArchiveBackend,
    GraphBackend,
    MemoryBackend,
    RRFMerger,
    SearchResult,
    SemanticBackend,
    UnifiedSearchSkill,
)

# ---------------------------------------------------------------------------
# RRFMerger tests
# ---------------------------------------------------------------------------

def _sr(content, score, source):
    return SearchResult(content=content, score=score, source=source)


def test_rrf_merge_basic():
    merger = RRFMerger(k=60)
    ranked = {
        "semantic": [_sr("doc A", 0.9, "semantic"), _sr("doc B", 0.8, "semantic")],
        "graph": [_sr("doc B", 0.7, "graph"), _sr("doc C", 0.6, "graph")],
    }
    merged = merger.merge(ranked, limit=10)
    assert len(merged) == 3
    # doc B appears in both → boosted score
    contents = [r.content for r in merged]
    assert "doc B" in contents


def test_rrf_merge_respects_limit():
    merger = RRFMerger(k=60)
    ranked = {
        "semantic": [_sr(f"doc {i}", 0.9 - i * 0.01, "semantic") for i in range(20)],
    }
    merged = merger.merge(ranked, limit=5)
    assert len(merged) == 5


def test_rrf_merge_deduplication():
    merger = RRFMerger(k=60)
    # Same content in both backends
    ranked = {
        "semantic": [_sr("duplicate content", 0.9, "semantic")],
        "memory": [_sr("duplicate content", 0.5, "memory")],
    }
    merged = merger.merge(ranked, limit=10)
    assert len(merged) == 1  # Deduplicated by content hash


def test_rrf_preserves_distinct_origins_without_changing_legacy_ranking():
    ranked = {
        "semantic": [
            SearchResult("same", 0.9, "semantic", original_id="s1"),
            SearchResult("same", 0.8, "semantic", original_id="s2"),
            SearchResult("same", 0.7, "semantic", original_id="s1"),
        ],
        "graph": [SearchResult("same", 0.6, "graph", original_id="g1")],
    }

    merged = RRFMerger().merge(ranked)

    assert len(merged) == 1
    result = merged[0].to_dict()
    assert result["id"] == "s1" and result["source"] == "semantic+graph"
    assert result["metadata"]["sources"] == ["semantic", "graph"]
    assert merged[0].score == pytest.approx(1 / 61 + 1 / 62 + 1 / 63 + 0.8 / 61)
    assert result["source_references"] == [
        {"source": "semantic", "id": "s1"},
        {"source": "semantic", "id": "s2"},
        {"source": "graph", "id": "g1"},
    ]


def test_rrf_does_not_invent_missing_identifiers_or_references_for_single_results():
    ranked = {
        "semantic": [SearchResult("same", 0.9, "semantic", original_id="")],
        "memory": [SearchResult("same", 0.5, "memory", original_id="m1")],
        "graph": [SearchResult("other", 0.8, "graph", original_id="g1")],
    }

    results = {r.content: r.to_dict() for r in RRFMerger().merge(ranked)}

    assert results["same"]["source_references"] == [{"source": "memory", "id": "m1"}]
    assert "source_references" not in results["other"]


def test_archive_typed_references_survive_fusion_without_changing_ranking():
    first = "11111111-1111-4111-8111-111111111111"
    second = "22222222-2222-4222-8222-222222222222"
    base = {"content": "same text", "created_at": "2026-01-02T03:04:05+00:00", "role": "user"}
    archive = ArchiveBackend(None)
    ranked = {
        "semantic": [SearchResult("same text", 0.9, "semantic", original_id="semantic-id")],
        "archive": [
            archive._result({**base, "id": first, "session_id": "session-one"}),
            archive._result({**base, "id": second, "session_id": "session-two"}),
            archive._result({**base, "id": first, "session_id": "session-one"}),
        ],
    }

    [result] = RRFMerger().merge(ranked)
    answer = result.to_dict()

    assert result.score == pytest.approx(1 / 61 + 0.7 / 61 + 0.7 / 62 + 0.7 / 63)
    assert answer["id"] == "semantic-id" and answer["source"] == "semantic+archive"
    assert answer["source_references"] == [
        {"source": "semantic", "id": "semantic-id"},
        {"source": "archive", "id": first},
        {"source": "archive", "id": second},
    ]
    assert answer["source_items"] == [
        {"type": "archived_conversation", "id": first, "href": f"/memory-search?type=archived_conversation&id={first}",
         "excerpt": "same text", "session_id": "session-one", "role": "user", "created_at": base["created_at"]},
        {"type": "archived_conversation", "id": second, "href": f"/memory-search?type=archived_conversation&id={second}",
         "excerpt": "same text", "session_id": "session-two", "role": "user", "created_at": base["created_at"]},
    ]


@pytest.mark.parametrize("source_id", [
    None, "", "not-an-id", 1, {"id": "bad"}, "11111111-1111-4111-8111-111111111111&x=1",
    "{11111111-1111-4111-8111-111111111111}", "AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA",
])
def test_archive_does_not_invent_openable_links_for_invalid_ids(source_id):
    result = ArchiveBackend(None)._result({"id": source_id, "content": "returned text"}).to_dict()
    assert "source_items" not in result
    assert result["content"] == "returned text"


def test_archive_single_reference_omits_unknown_context():
    source_id = "11111111-1111-4111-8111-111111111111"
    result = ArchiveBackend(None)._result({"id": source_id, "content": "a 🫖 memory"}).to_dict()
    assert result["source_items"] == [{
        "type": "archived_conversation", "id": source_id,
        "href": f"/memory-search?type=archived_conversation&id={source_id}",
        "excerpt": "a 🫖 memory",
    }]
    assert "source_references" not in result


@pytest.mark.parametrize(("backend", "item_type"), [
    (SemanticBackend, "semantic_memory"), (MemoryBackend, "kv_memory"),
])
def test_memory_source_item_uses_only_returned_identity_and_prefix(backend, item_type):
    source_id = "11111111-1111-4111-8111-111111111111"
    text = "🫖" * 301
    result = backend(None)._result({
        "id": source_id, "title": "tea", "content": text, "created_at": "2026-01-02T03:04:05+00:00",
    }).to_dict()

    assert result["source_items"] == [{
        "type": item_type, "id": source_id,
        "href": f"/memory-search?type={item_type}&id={source_id}",
        "excerpt": text[:300], "created_at": "2026-01-02T03:04:05+00:00",
    }]
    assert "source_references" not in result


@pytest.mark.parametrize(("backend", "item_type"), [
    (SemanticBackend, "semantic_memory"), (MemoryBackend, "kv_memory"),
])
def test_memory_source_item_omits_missing_or_nonstring_context(backend, item_type):
    source_id = "11111111-1111-4111-8111-111111111111"
    result = backend(None)._result({"id": source_id, "created_at": {"not": "a timestamp"}}).to_dict()
    assert result["source_items"] == [{
        "type": item_type, "id": source_id,
        "href": f"/memory-search?type={item_type}&id={source_id}",
    }]


@pytest.mark.parametrize("backend", [SemanticBackend, MemoryBackend])
@pytest.mark.parametrize("source_id", [
    None, "", "not-an-id", 1, {"id": "bad"}, "11111111-1111-4111-8111-111111111111&x=1",
    "{11111111-1111-4111-8111-111111111111}", "AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA",
])
def test_memory_source_item_omits_invalid_ids_without_changing_legacy_id(backend, source_id):
    item = {"id": source_id, "title": "tea", "content": "remember"}
    result = backend(None)._result(item).to_dict()
    assert "source_items" not in result
    assert result["id"] == (str(source_id) if isinstance(source_id, (str, int)) else "")


def test_memory_and_archive_source_items_survive_equal_text_fusion():
    shared = "11111111-1111-4111-8111-111111111111"
    second = "22222222-2222-4222-8222-222222222222"
    archive_id = "33333333-3333-4333-8333-333333333333"
    semantic = SemanticBackend(None)
    memory = MemoryBackend(None)
    archive = ArchiveBackend(None)
    ranked = {
        "semantic": [
            semantic._result({"id": shared, "content": "tea: remember", "similarity": 0.9}),
            semantic._result({"id": second, "content": "tea: remember", "similarity": 0.8}),
            semantic._result({"id": shared, "content": "tea: remember", "similarity": 0.7}),
        ],
        "memory": [memory._result({"id": shared, "title": "tea", "content": "remember"})],
        "archive": [archive._result({"id": archive_id, "content": "tea: remember"})],
    }

    [result] = RRFMerger().merge(ranked)
    answer = result.to_dict()
    assert result.score == pytest.approx(1 / 61 + 1 / 62 + 1 / 63 + 0.6 / 61 + 0.7 / 61)
    assert answer["id"] == shared and answer["source"] == "semantic+memory+archive"
    assert answer["source_references"] == [
        {"source": "semantic", "id": shared}, {"source": "semantic", "id": second},
        {"source": "memory", "id": shared}, {"source": "archive", "id": archive_id},
    ]
    assert [(item["type"], item["id"], item["excerpt"]) for item in answer["source_items"]] == [
        ("semantic_memory", shared, "tea: remember"), ("semantic_memory", second, "tea: remember"),
        ("kv_memory", shared, "remember"), ("archived_conversation", archive_id, "tea: remember"),
    ]


@pytest.mark.asyncio
async def test_memory_sources_disclose_failed_store_without_extra_requests(monkeypatch):
    monkeypatch.setattr("aria_skills.base._post_activity", AsyncMock())
    source_id = "11111111-1111-4111-8111-111111111111"
    api = AsyncMock()
    api.search_memories_semantic.return_value = SkillResult.ok({
        "memories": [{"id": source_id, "content": "kept memory"}],
    })
    api.search_memories_text.return_value = SkillResult.fail("key-value store unavailable")
    skill = UnifiedSearchSkill()
    skill._semantic, skill._memory, skill._merger = SemanticBackend(api), MemoryBackend(api), RRFMerger()

    answer = (await skill.search("memory", backends=["semantic", "memory"])).data

    assert answer["not_searched"] == {"memory": "key-value store unavailable"}
    assert answer["results"][0]["source_items"][0]["type"] == "semantic_memory"
    assert [call[0] for call in api.method_calls] == ["search_memories_semantic", "search_memories_text"]


@pytest.mark.asyncio
async def test_kv_source_survives_semantic_unavailability_without_extra_requests(monkeypatch):
    monkeypatch.setattr("aria_skills.base._post_activity", AsyncMock())
    source_id = "11111111-1111-4111-8111-111111111111"
    api = AsyncMock()
    api.search_memories_semantic.return_value = SkillResult.fail("embedding unavailable")
    api.search_memories_text.return_value = SkillResult.ok({
        "results": [{"id": source_id, "title": "tea", "content": "remember"}],
    })
    skill = UnifiedSearchSkill()
    skill._semantic, skill._memory, skill._merger = SemanticBackend(api), MemoryBackend(api), RRFMerger()

    answer = (await skill.search("tea", backends=["semantic", "memory"])).data

    assert answer["not_searched"] == {"semantic": "embedding unavailable"}
    assert answer["results"][0]["source_items"][0]["type"] == "kv_memory"
    assert [call[0] for call in api.method_calls] == ["search_memories_semantic", "search_memories_text"]


@pytest.mark.asyncio
async def test_archive_citation_is_returned_even_when_semantic_backend_is_unavailable(monkeypatch):
    monkeypatch.setattr("aria_skills.base._post_activity", AsyncMock())
    source_id = "11111111-1111-4111-8111-111111111111"
    api = AsyncMock()
    api.search_archived_conversations.return_value = SkillResult.ok({
        "results": [{"id": source_id, "content": "kept conversation"}],
    })
    api.search_memories_semantic.return_value = SkillResult.fail("embedding unavailable")
    skill = UnifiedSearchSkill()
    skill._semantic, skill._archive, skill._merger = SemanticBackend(api), ArchiveBackend(api), RRFMerger()

    answer = (await skill.search("conversation", backends=["semantic", "archive"])).data

    assert answer["not_searched"] == {"semantic": "embedding unavailable"}
    assert answer["results"][0]["source_items"][0]["id"] == source_id
    api.search_archived_conversations.assert_awaited_once_with(query="conversation", limit=20, role=None)
    assert [call[0] for call in api.method_calls] == [
        "search_memories_semantic", "search_archived_conversations",
    ]


def test_rrf_does_not_merge_different_text_on_hash_collision(monkeypatch):
    monkeypatch.setattr(SearchResult, "content_hash", property(lambda _: "collision"))
    results = RRFMerger().merge({
        "semantic": [SearchResult("first", 0.9, "semantic", original_id="s1")],
        "graph": [SearchResult("second", 0.8, "graph", original_id="g1")],
    })
    assert [r.content for r in results] == ["first", "second"]


@pytest.mark.parametrize("backend", [SemanticBackend, GraphBackend, MemoryBackend, ArchiveBackend])
def test_backend_does_not_turn_missing_id_into_a_source_reference(backend):
    assert backend(None)._result({"id": None}).original_id == ""
    assert backend(None)._result({"id": {"unexpected": "object"}}).original_id == ""


@pytest.mark.asyncio
async def test_fusion_retains_returned_ids_and_reports_unavailable_backend(monkeypatch):
    monkeypatch.setattr("aria_skills.base._post_activity", AsyncMock())
    api = AsyncMock()
    api.search_memories_semantic.return_value = SkillResult.ok({"memories": [
        {"id": "s1", "content": "shared"},
        {"id": "s2", "content": "shared"},
        {"id": None, "content": "shared"},
    ]})
    api.graph_search.return_value = SkillResult.ok({"results": [{"id": "g1", "name": "shared"}]})
    api.search_memories_text.return_value = SkillResult.fail("memory unavailable")
    skill = UnifiedSearchSkill()
    skill._semantic, skill._graph, skill._memory = SemanticBackend(api), GraphBackend(api), MemoryBackend(api)
    skill._merger = RRFMerger()

    answer = (await skill.search(query="shared", backends=["semantic", "graph", "memory", "archive"])).data

    assert answer["not_searched"] == {
        "memory": "memory unavailable",
        "archive": "the archive backend is unavailable",
    }
    assert answer["results"][0]["source_references"] == [
        {"source": "semantic", "id": "s1"},
        {"source": "semantic", "id": "s2"},
        {"source": "graph", "id": "g1"},
    ]
    assert (await SemanticBackend(api).search("shared"))[-1].original_id == ""


def test_rrf_merge_weights():
    # Semantic weight > memory weight → semantic results score higher
    merger = RRFMerger(k=60, weights={"semantic": 2.0, "memory": 0.5})
    ranked = {
        "semantic": [_sr("sem doc", 0.9, "semantic")],
        "memory": [_sr("mem doc", 0.9, "memory")],
    }
    merged = merger.merge(ranked, limit=10)
    # First result should be from semantic (higher weight)
    assert merged[0].content == "sem doc"


def test_rrf_merge_empty():
    merger = RRFMerger()
    merged = merger.merge({}, limit=10)
    assert merged == []


# ---------------------------------------------------------------------------
# Backend wrapper tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_semantic_backend(mock_api_client):
    mock_api_client.search_memories_semantic = AsyncMock(return_value=SkillResult.ok([
        {"content": "test memory", "similarity": 0.85, "category": "general", "id": "1"},
    ]))
    backend = SemanticBackend(mock_api_client)
    results = await backend.search("test query")
    assert len(results) == 1
    assert results[0].source == "semantic"


@pytest.mark.asyncio
async def test_semantic_backend_reads_the_real_api_shape(mock_api_client):
    # Shape returned by GET /memories/search (src/api/routers/memories.py).
    mock_api_client.search_memories_semantic = AsyncMock(return_value=SkillResult.ok({
        "memories": [{"content": "nas backup fixed", "similarity": 0.91, "category": "ops"}],
        "query": "backup",
    }))

    results = await SemanticBackend(mock_api_client).search("backup")

    assert [(r.content, r.score, r.source) for r in results] == [("nas backup fixed", 0.91, "semantic")]


@pytest.mark.asyncio
async def test_graph_backend(mock_api_client):
    mock_api_client.graph_search = AsyncMock(return_value=SkillResult.ok({
        "results": [{"name": "Entity A", "description": "Test entity", "id": "e1"}]
    }))
    backend = GraphBackend(mock_api_client)
    results = await backend.search("Entity A")
    assert len(results) == 1
    assert results[0].source == "graph"


@pytest.mark.asyncio
async def test_memory_backend(mock_api_client):
    # What GET /memory-search?types=kv answers for a key-value row; tests/test_search_contracts.py
    # holds this shape to the route (S-160: the backend read "content" rows no route answered).
    mock_api_client.search_memories_text = AsyncMock(return_value=SkillResult.ok({"query": "test", "results": [
        {"type": "kv_memory", "id": "m1", "title": "test_plan", "content": "some test data", "category": "general", "relevance": 0.5},
    ], "total": 1}))
    backend = MemoryBackend(mock_api_client)
    results = await backend.search("test")
    assert len(results) == 1
    assert results[0].source == "memory"
    assert results[0].content == "test_plan: some test data"


@pytest.mark.asyncio
async def test_semantic_backend_failure(mock_api_client):
    mock_api_client.search_memories_semantic = AsyncMock(return_value=SkillResult.fail("error"))
    backend = SemanticBackend(mock_api_client)
    results = await backend.search("query")
    assert results == []


# ---------------------------------------------------------------------------
# UnifiedSearchSkill tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_skill_initialize(mock_api_client):
    with patch("aria_skills.api_client.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = UnifiedSearchSkill(SkillConfig(name="unified_search"))
        ok = await skill.initialize()
    assert ok is True
    assert skill._status == SkillStatus.AVAILABLE


@pytest.mark.asyncio
async def test_skill_search(mock_api_client):
    mock_api_client.search_memories_semantic = AsyncMock(return_value=SkillResult.ok([
        {"content": "semantic result", "similarity": 0.9, "id": "s1"},
    ]))
    mock_api_client.graph_search = AsyncMock(return_value=SkillResult.ok({"results": []}))
    mock_api_client.search_memories_text = AsyncMock(return_value=SkillResult.ok({"results": []}))

    with patch("aria_skills.api_client.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = UnifiedSearchSkill(SkillConfig(name="unified_search"))
        await skill.initialize()
        result = await skill.search(query="test query")
    assert result.success
    assert result.data["total_results"] >= 1
    assert "semantic" in result.data["backends_used"]


@pytest.mark.asyncio
async def test_skill_search_no_query(mock_api_client):
    with patch("aria_skills.api_client.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = UnifiedSearchSkill(SkillConfig(name="unified_search"))
        await skill.initialize()
        result = await skill.search(query="")
    assert not result.success


@pytest.mark.asyncio
async def test_skill_search_not_initialized():
    skill = UnifiedSearchSkill(SkillConfig(name="unified_search"))
    skill._merger = None
    result = await skill.search(query="test")
    assert not result.success


@pytest.mark.asyncio
async def test_skill_semantic_search(mock_api_client):
    mock_api_client.search_memories_semantic = AsyncMock(return_value=SkillResult.ok([
        {"content": "hello", "similarity": 0.8, "id": "x1"},
    ]))
    with patch("aria_skills.api_client.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = UnifiedSearchSkill(SkillConfig(name="unified_search"))
        await skill.initialize()
        result = await skill.semantic_search(query="hello")
    assert result.success
    assert result.data["backend"] == "semantic"


@pytest.mark.asyncio
async def test_skill_graph_search(mock_api_client):
    mock_api_client.graph_search = AsyncMock(return_value=SkillResult.ok({
        "results": [{"name": "X", "description": "desc", "id": "g1"}]
    }))
    with patch("aria_skills.api_client.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = UnifiedSearchSkill(SkillConfig(name="unified_search"))
        await skill.initialize()
        result = await skill.graph_search(query="X")
    assert result.success
    assert result.data["backend"] == "graph"


@pytest.mark.asyncio
async def test_skill_memory_search(mock_api_client):
    mock_api_client.search_memories_text = AsyncMock(return_value=SkillResult.ok({"query": "coding", "results": [
        {"type": "kv_memory", "id": "m1", "title": "coding_notes", "content": "some memory about coding", "category": "general", "relevance": 0.5},
    ], "total": 1}))
    with patch("aria_skills.api_client.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = UnifiedSearchSkill(SkillConfig(name="unified_search"))
        await skill.initialize()
        result = await skill.memory_search(query="coding")
    assert result.success
    assert result.data["backend"] == "memory"
    assert result.data["total_results"] == 1


@pytest.mark.asyncio
async def test_skill_close(mock_api_client):
    with patch("aria_skills.api_client.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = UnifiedSearchSkill(SkillConfig(name="unified_search"))
        await skill.initialize()
        await skill.close()
    assert skill._status == SkillStatus.UNAVAILABLE
    assert skill._api is None


@pytest.mark.asyncio
async def test_a_semantic_search_that_was_not_run_says_so():
    """S-164: a failed embedding is not an empty result."""
    reason = "Semantic search was not run: Embedding generation failed: controlled"
    api = AsyncMock()
    api.search_memories_semantic.return_value = SkillResult.fail(reason)
    skill = UnifiedSearchSkill()
    skill._semantic = SemanticBackend(api)
    skill._merger = RRFMerger(k=60, weights={"semantic": 1.0})

    alone = await skill.semantic_search(query="a decision")
    assert not alone.success and alone.error == reason

    merged = await skill.search(query="a decision", backends=["semantic"])
    assert merged.success and merged.data["results"] == []
    assert merged.data["not_searched"] == {"semantic": reason}

    api.search_memories_semantic.return_value = SkillResult.ok({"memories": [{"id": "m1", "content": "kept"}]})
    again = await skill.search(query="a decision", backends=["semantic"])
    assert again.data["total_results"] == 1 and "not_searched" not in again.data
