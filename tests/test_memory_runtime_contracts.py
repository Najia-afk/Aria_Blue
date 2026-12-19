"""Offline API memory contracts; database and embedding transport are mocked."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from aria_engine.memory_cache import MemoryCacheManager
from routers import memories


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
    monkeypatch.setattr(memories, "_EMBED_REMOTE_DISABLED_UNTIL", None)
    transport = AsyncMock(side_effect=httpx.ConnectError("controlled outage"))
    with patch.object(httpx.AsyncClient, "post", transport):
        with pytest.raises(RuntimeError, match="embedding"):
            await memories.generate_embedding("a durable decision")
    assert cache.get_embedding("a durable decision") is None


@pytest.mark.asyncio
async def test_embedding_cooldown_is_explicit_and_does_not_call_transport(monkeypatch):
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", MemoryCacheManager)
    monkeypatch.setattr(memories, "_EMBED_REMOTE_DISABLED_UNTIL", datetime.now(timezone.utc) + timedelta(minutes=1))
    with patch.object(httpx.AsyncClient, "post", AsyncMock()) as transport:
        with pytest.raises(RuntimeError, match="embedding"):
            await memories.generate_embedding("a durable decision")
    transport.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("vector", [[0.0] * 768, [1.0] * 4, [float("nan")] * 768])
async def test_invalid_remote_embedding_is_not_persistable(monkeypatch, vector):
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", MemoryCacheManager)
    monkeypatch.setattr(memories, "_EMBED_REMOTE_DISABLED_UNTIL", None)
    response = MagicMock()
    response.json.return_value = {"data": [{"embedding": vector}]}
    with patch.object(httpx.AsyncClient, "post", AsyncMock(return_value=response)):
        with pytest.raises(RuntimeError, match="embedding"):
            await memories.generate_embedding("a durable decision")


@pytest.mark.asyncio
async def test_search_decay_uses_previous_access_time(monkeypatch):
    old = datetime.now(timezone.utc) - timedelta(days=90)
    memory = SimpleNamespace(accessed_at=old, access_count=0, created_at=old, importance=0.8, to_dict=lambda: {"importance": 0.8})
    result = MagicMock()
    result.all.return_value = [(memory, 0.1)]
    database = SimpleNamespace(execute=AsyncMock(return_value=result), commit=AsyncMock())
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(return_value=[0.1] * 768))
    response = await memories.search_memories(query="a decision", limit=5, category=None, source=None, origin=None, min_importance=0, db=database)
    assert response["memories"][0]["effective_importance"] == round(0.8 * 0.95 ** 90, 4)
    assert memory.access_count == 1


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
