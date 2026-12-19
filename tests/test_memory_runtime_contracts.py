"""Offline API memory contracts; database and embedding transport are mocked."""
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from aria_engine import embeddings
from aria_engine.memory_cache import MemoryCacheManager
from aria_models.loader import get_embedding_dimensions
from routers import memories


@pytest.fixture(autouse=True)
def embedding_state(monkeypatch):
    """Every test starts with the breaker closed and the model warm; a test that needs another state sets it."""
    monkeypatch.setattr(embeddings, "_breaker_until", 0.0)
    monkeypatch.setattr(embeddings, "_last_vector_at", time.monotonic())
    monkeypatch.setattr(embeddings, "_cold_start_spent", False)


def _timeout_of(call) -> float:
    return call.kwargs["timeout"].read


def _answer_with(vector):
    response = MagicMock()
    response.json.return_value = {"data": [{"embedding": vector}]}
    return response


def repair_session(rows):
    selection = MagicMock()
    selection.scalars.return_value.all.return_value = rows
    updated = SimpleNamespace(rowcount=1)
    database = SimpleNamespace(execute=AsyncMock(side_effect=[selection, updated]), commit=AsyncMock(), rollback=AsyncMock())
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=database)
    context.__aexit__ = AsyncMock(return_value=False)
    return database, lambda: context


@pytest.mark.asyncio
async def test_zero_vector_repair_defaults_to_nonwriting_inventory(monkeypatch):
    from aria_engine import memory_file_ingest as ingest

    row = SimpleNamespace(id="controlled-memory", content="Original durable observation", source="seed_thoughts", metadata_json={"original_id": "event-one"}, embedding=[0.0] * 768)
    database, factory = repair_session([row])
    embedding = AsyncMock()
    monkeypatch.setattr(ingest, "_generate_embedding_batch", embedding)
    stats = await ingest.repair_zero_embeddings(factory, limit=1)
    assert stats["dry_run"] and stats["candidates"] == 1
    assert stats["repaired"] == 0
    embedding.assert_not_awaited()
    database.commit.assert_not_awaited()
    assert database.execute.await_count == 1


@pytest.mark.asyncio
async def test_zero_vector_repair_requires_audit_and_preserves_content(monkeypatch, tmp_path):
    import json
    from aria_engine import memory_file_ingest as ingest

    row = SimpleNamespace(id="controlled-memory", content="Original durable observation", source="seed_thoughts", metadata_json={"original_id": "event-one"}, embedding=[0.0] * 768)
    database, factory = repair_session([row])
    monkeypatch.setattr(ingest, "_generate_embedding_batch", AsyncMock(return_value=[1.0] + [0.0] * 767))
    with pytest.raises(ValueError, match="audit"):
        await ingest.repair_zero_embeddings(factory, limit=1, dry_run=False)
    audit = tmp_path / "repair.jsonl"
    stats = await ingest.repair_zero_embeddings(factory, limit=1, dry_run=False, audit_path=audit)
    assert stats["repaired"] == 1 and stats["errors"] == 0
    saved = json.loads(audit.read_text().splitlines()[0])
    assert saved["id"] == row.id
    assert saved["embedding"] == [0.0] * 768
    assert saved["metadata"] == row.metadata_json
    assert row.content == "Original durable observation"
    assert audit.stat().st_mode & 0o077 == 0
    database.commit.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("vector", [[0.0] * 768, [1.0] * 4, [float("nan")] * 768])
async def test_zero_vector_repair_rejects_invalid_embeddings(monkeypatch, tmp_path, vector):
    from aria_engine import memory_file_ingest as ingest

    row = SimpleNamespace(id="controlled-memory", content="Original durable observation", source="seed_thoughts", metadata_json={}, embedding=[0.0] * 768)
    database, factory = repair_session([row])
    monkeypatch.setattr(ingest, "_generate_embedding_batch", AsyncMock(return_value=vector))
    stats = await ingest.repair_zero_embeddings(factory, limit=1, dry_run=False, audit_path=tmp_path / "repair.jsonl")
    assert stats["repaired"] == 0 and stats["errors"] == 1
    database.commit.assert_not_awaited()
    assert database.execute.await_count == 1


@pytest.mark.asyncio
async def test_zero_vector_repair_skips_concurrently_changed_rows(monkeypatch, tmp_path):
    from aria_engine import memory_file_ingest as ingest

    row = SimpleNamespace(id="controlled-memory", content="Original observation", source="seed_thoughts", metadata_json={}, embedding=[0.0] * 768)
    database, factory = repair_session([row])
    selection = MagicMock()
    selection.scalars.return_value.all.return_value = [row]
    database.execute.side_effect = [selection, SimpleNamespace(rowcount=0)]
    monkeypatch.setattr(ingest, "_generate_embedding_batch", AsyncMock(return_value=[1.0] + [0.0] * 767))
    stats = await ingest.repair_zero_embeddings(factory, limit=1, dry_run=False, audit_path=tmp_path / "repair.jsonl")
    assert stats["repaired"] == 0 and stats["skipped"] == 1
    database.commit.assert_not_awaited()
    database.rollback.assert_awaited_once()


def test_memory_library_aliases_reuse_read_only_handlers():
    from routers import admin

    routes = {route.path: route for route in admin.files_router.routes}
    assert routes["/files/memories"].endpoint is routes["/admin/files/memories"].endpoint
    assert routes["/files/memories/{path:path}"].endpoint is routes["/admin/files/memories/{path:path}"].endpoint
    assert routes["/files/memories"].methods == {"GET"}


def test_validated_engine_config_accepts_deployed_driver_without_leaking_secrets():
    from aria_engine.config import EngineConfig, HAS_PYDANTIC

    if not HAS_PYDANTIC:
        pytest.skip("pydantic-settings is required by the API image")
    database_url = "postgresql+psycopg://isolated:isolated@127.0.0.1:1/isolated"
    assert EngineConfig(DATABASE_URL=database_url).database_url == database_url
    with pytest.raises(ValueError) as error:
        EngineConfig(DATABASE_URL="unsupported://user:sensitive-password@localhost/database")
    assert "sensitive-password" not in str(error.value)


@pytest.mark.asyncio
async def test_embedding_outage_does_not_return_or_cache_a_substitute(monkeypatch):
    cache = MemoryCacheManager()
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", lambda: cache)
    transport = AsyncMock(side_effect=httpx.ConnectError("controlled outage"))
    with patch.object(httpx.AsyncClient, "post", transport):
        with pytest.raises(RuntimeError, match="embedding"):
            await memories.generate_embedding("a durable decision")
    assert cache.get_embedding("a durable decision") is None


@pytest.mark.asyncio
async def test_embedding_cooldown_is_explicit_and_does_not_call_transport(monkeypatch):
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", MemoryCacheManager)
    monkeypatch.setattr(embeddings, "_breaker_until", time.monotonic() + 60)
    with patch.object(httpx.AsyncClient, "post", AsyncMock()) as transport:
        with pytest.raises(RuntimeError, match="embedding"):
            await memories.generate_embedding("a durable decision")
    transport.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("vector", [[0.0] * 768, [1.0] * 4, [float("nan")] * 768])
async def test_invalid_remote_embedding_is_not_persistable(monkeypatch, vector):
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", MemoryCacheManager)
    response = MagicMock()
    response.json.return_value = {"data": [{"embedding": vector}]}
    with patch.object(httpx.AsyncClient, "post", AsyncMock(return_value=response)):
        with pytest.raises(RuntimeError, match="embedding"):
            await memories.generate_embedding("a durable decision")


@pytest.mark.asyncio
async def test_search_decay_uses_previous_access_time(monkeypatch):
    """S-181a: a search writes the access only when the caller passes touch_access=true, after the answer."""
    from fastapi import BackgroundTasks

    old = datetime.now(timezone.utc) - timedelta(days=90)
    memory = SimpleNamespace(id="memory-one", accessed_at=old, access_count=0, created_at=old, importance=0.8, to_dict=lambda: {"importance": 0.8, "access_count": 0})
    result = MagicMock()
    result.all.return_value = [(memory, 0.1)]
    database = SimpleNamespace(execute=AsyncMock(return_value=result), commit=AsyncMock())
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(return_value=[0.1] * 768))
    written = []

    async def record(ids, when):
        written.append(ids)

    monkeypatch.setattr(memories, "_record_semantic_access", record)
    search = dict(query="a decision", limit=5, category=None, source=None, origin=None, min_importance=0, db=database)
    decayed = round(0.8 * 0.95 ** 90, 4)

    tasks = BackgroundTasks()
    silent = (await memories.search_memories(**search, touch_access=False, background_tasks=tasks))["memories"][0]
    assert (silent["effective_importance"], silent["access_count"]) == (decayed, 0)
    assert tasks.tasks == []

    counted = (await memories.search_memories(**search, touch_access=True, background_tasks=tasks))["memories"][0]
    # The decay is computed from the access before this one; the answer shows this access as recorded.
    assert (counted["effective_importance"], counted["access_count"]) == (decayed, 1)
    assert written == [] and (memory.access_count, memory.accessed_at) == (0, old)
    await tasks()
    assert written == [["memory-one"]]
    database.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["pca", "tsne"])
async def test_projection_methods_return_finite_points(method):
    import math

    rows = [SimpleNamespace(id=str(index), embedding=[float(index + offset) for offset in range(8)], summary=f"item {index}", content="evidence", category="decision", importance=0.7, source="controlled", access_count=0, created_at=datetime.now(timezone.utc)) for index in range(12)]
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    database = SimpleNamespace(execute=AsyncMock(return_value=result))
    response = await memories.get_embedding_projection(limit=12, method=method, category=None, min_importance=0, dims=2, z_axis="pca", db=database)
    assert response["method"] == method
    assert len(response["points"]) == 12
    assert all(math.isfinite(point[coordinate]) for point in response["points"] for coordinate in ("x", "y"))
    assert response["sampling"] == "category_stratified"
    assert "row_number() OVER" in str(database.execute.await_args.args[0])


@pytest.mark.asyncio
async def test_delete_of_a_missing_key_answers_404_and_writes_nothing():
    from fastapi import HTTPException

    database = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(rowcount=0)), commit=AsyncMock())
    with pytest.raises(HTTPException) as refused:
        await memories.delete_memory("no-such-key", db=database)
    assert (refused.value.status_code, refused.value.detail) == (404, "No memory has this key")
    database.commit.assert_not_called()

    database.execute.return_value = SimpleNamespace(rowcount=1)
    assert await memories.delete_memory("a-key", db=database) == {"deleted": True, "key": "a-key"}
    database.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_delete_tool_says_that_nothing_was_deleted():
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    client = AriaAPIClient(SkillConfig(name="api_client"))
    missing = httpx.HTTPStatusError(
        "404", request=httpx.Request("DELETE", "http://api/memories/no-such-key"),
        response=httpx.Response(404, json={"detail": "No memory has this key"}),
    )
    client._request_with_retry = AsyncMock(side_effect=missing)
    answer = await client.delete_memory("no-such-key")
    assert not answer.success
    assert answer.error == "Nothing was deleted: the API answered HTTP 404: No memory has this key"


@pytest.mark.asyncio
async def test_first_embedding_after_idle_waits_and_its_timeout_leaves_the_breaker_closed(monkeypatch):
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", MemoryCacheManager)
    monkeypatch.setattr(embeddings, "_last_vector_at", time.monotonic() - embeddings.EMBED_IDLE_SECONDS - 1)
    transport = AsyncMock(side_effect=httpx.ReadTimeout("the model is loading"))
    with patch.object(httpx.AsyncClient, "post", transport):
        with pytest.raises(embeddings.EmbeddingError, match="did not answer in time"):
            await memories.generate_embedding("a question after a quiet hour")
        assert _timeout_of(transport.call_args) == embeddings.EMBED_COLD_START_TIMEOUT_SECONDS
        assert embeddings._breaker_until == 0.0
        # The wait is given once: the next call is a normal one, and its failure opens the breaker.
        with pytest.raises(embeddings.EmbeddingError):
            await memories.generate_embedding("a question after a quiet hour")
        assert _timeout_of(transport.call_args) == embeddings.EMBED_REMOTE_TIMEOUT_SECONDS
        assert embeddings._breaker_until > time.monotonic()
        with pytest.raises(embeddings.EmbeddingError, match="temporarily unavailable"):
            await memories.generate_embedding("a question after a quiet hour")
    assert transport.await_count == 2
    # When the breaker has closed, the wait is given again.
    monkeypatch.setattr(embeddings, "_breaker_until", 0.0)
    assert embeddings.is_cold()


@pytest.mark.asyncio
async def test_a_returned_vector_makes_the_next_call_a_warm_one(monkeypatch):
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", MemoryCacheManager)
    monkeypatch.setattr(embeddings, "_last_vector_at", float("-inf"))
    vector = [0.1] * get_embedding_dimensions()
    with patch.object(httpx.AsyncClient, "post", AsyncMock(return_value=_answer_with(vector))) as transport:
        assert await memories.generate_embedding("the first question after a start") == vector
        assert await memories.generate_embedding("the second question") == vector
    assert [_timeout_of(call) for call in transport.call_args_list] == [
        embeddings.EMBED_COLD_START_TIMEOUT_SECONDS, embeddings.EMBED_REMOTE_TIMEOUT_SECONDS,
    ]


@pytest.mark.asyncio
async def test_bulk_embedding_retries_and_stays_out_of_the_breaker(monkeypatch):
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", MemoryCacheManager)
    monkeypatch.setattr(embeddings, "EMBED_RETRY_BACKOFF_SECONDS", 0)
    monkeypatch.setattr(embeddings, "_breaker_until", time.monotonic() + 60)
    vector = [0.1] * get_embedding_dimensions()
    slow_then_there = AsyncMock(side_effect=[httpx.ReadTimeout("slow"), _answer_with(vector)])
    with patch.object(httpx.AsyncClient, "post", slow_then_there):
        assert await embeddings.embed_text("a souvenir file", timeout=30.0, retries=2) == vector
    assert slow_then_there.await_count == 2 and _timeout_of(slow_then_there.call_args) == 30.0
    assert embeddings._breaker_until == 0.0  # a vector came back: the service works
    with patch.object(httpx.AsyncClient, "post", AsyncMock(side_effect=httpx.ConnectError("down"))):
        with pytest.raises(embeddings.EmbeddingError, match="could not be reached"):
            await embeddings.embed_text("another file", timeout=30.0)
    assert embeddings._breaker_until == 0.0


@pytest.mark.asyncio
async def test_sentiment_is_stored_for_search_with_a_real_vector_or_not_at_all(monkeypatch):
    from routers import sentiment

    failure = embeddings.EmbeddingError("embedding failed and nothing was put in its place: controlled")
    monkeypatch.setattr(sentiment, "_generate_embedding", AsyncMock(side_effect=failure))
    failures: list[str] = []
    assert await sentiment._embedding_or_none("a reply", failures) is None
    assert failures == [str(failure)]


@pytest.mark.asyncio
async def test_sentiment_classifier_embeds_through_the_one_function(monkeypatch):
    from aria_skills.sentiment_analysis import EmbeddingSentimentClassifier

    one = AsyncMock(return_value=[0.1] * get_embedding_dimensions())
    monkeypatch.setattr(embeddings, "embed_text", one)
    assert await EmbeddingSentimentClassifier()._embed("x" * 3000) == one.return_value
    one.assert_awaited_once_with("x" * 2000)


@pytest.mark.asyncio
async def test_memory_search_says_that_its_semantic_part_was_not_run(monkeypatch):
    failure = embeddings.EmbeddingError("embedding failed and nothing was put in its place: controlled")
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(side_effect=failure))
    database = SimpleNamespace(execute=AsyncMock())
    answer = await memories.unified_memory_search(query="a decision", limit=5, types="semantic", db=database)
    assert answer["results"] == [] and answer["not_searched"] == {"semantic": str(failure)}
    database.execute.assert_not_called()


@pytest.mark.asyncio
async def test_semantic_search_and_store_tools_say_that_the_embedding_failed():
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    client = AriaAPIClient(SkillConfig(name="api_client"))
    detail = "Embedding generation failed: embedding failed and nothing was put in its place: controlled"
    failed = httpx.HTTPStatusError(
        "502", request=httpx.Request("GET", "http://api/memories/search"),
        response=httpx.Response(502, json={"detail": detail}),
    )
    client._request_with_retry = AsyncMock(side_effect=failed)
    answer = await client.search_memories_semantic(query="a decision")
    assert not answer.success and answer.error == f"Semantic search was not run: {detail}"
    refused = await client.store_memory_semantic(content="a durable decision")
    assert not refused.success
    assert refused.error == f"The semantic memory was NOT stored: {detail}. No copy of it was kept. Call again later."
