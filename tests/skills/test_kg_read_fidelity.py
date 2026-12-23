"""Service-free regressions for the graph cache boundary."""
import asyncio
import multiprocessing
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from aria_skills.api_client import AriaAPIClient
from aria_skills.api_client.cache import KGCacheManager, get_shared_cache
from aria_skills.base import SkillConfig, SkillResult
from aria_skills.knowledge_graph import KnowledgeGraphSkill


def _other_process_cache(conn):
    cache = KGCacheManager()
    cache.put_traversal("A", 1, {"nodes": ["old"]})
    conn.send(cache.get_traversal("A", 1))
    conn.recv()
    conn.send(cache.get_traversal("A", 1))
    refreshed = conn.recv()
    cache.put_traversal("A", 1, refreshed)
    conn.send(cache.get_traversal("A", 1))
    conn.close()


def test_processes_have_bounded_independent_caches():
    parent, child = multiprocessing.get_context("fork").Pipe()
    process = multiprocessing.get_context("fork").Process(target=_other_process_cache, args=(child,))
    process.start()
    child.close()
    try:
        assert parent.poll(5)
        assert parent.recv()["nodes"] == ["old"]
        local = KGCacheManager()
        local.invalidate("A")
        parent.send("written")
        assert parent.poll(5)
        assert parent.recv()["nodes"] == ["old"]
        parent.send({"nodes": ["new"]})
        assert parent.poll(5)
        assert parent.recv()["nodes"] == ["new"]
        process.join(5)
        assert process.exitcode == 0
    finally:
        parent.close()
        if process.is_alive():
            process.terminate()
            process.join()


@pytest.mark.asyncio
async def test_client_and_skill_projections_do_not_collide():
    cache = get_shared_cache()
    cache.clear()
    client = AriaAPIClient(SkillConfig(name="api_client"))
    client._request_with_retry = AsyncMock(return_value=MagicMock(
        json=lambda: {"nodes": [{"id": "a", "type": "x"}], "edges": []},
    ))
    raw = await client.kg_traverse("A", max_depth=1)
    skill = KnowledgeGraphSkill(SkillConfig(name="knowledge_graph"))
    skill._api = MagicMock()
    skill._api.get = AsyncMock(return_value=SkillResult.ok(
        {"nodes": [{"id": "a", "type": "x"}], "edges": []},
    ))
    projected = await skill.query("A", depth=1)
    assert "nodes" in raw.data and "entities" not in raw.data
    assert "entities" in projected.data and "nodes" not in projected.data
    assert skill._api.get.await_count == 1
    cache.clear()


@pytest.mark.asyncio
async def test_client_graph_identity_and_refresh():
    cache = get_shared_cache()
    cache.clear()
    client = AriaAPIClient(SkillConfig(name="api_client"))
    async def request(method, url, params):
        return MagicMock(json=lambda: {"nodes": [url, params["direction"]], "edges": []})
    client._request_with_retry = AsyncMock(side_effect=request)
    a = await client.graph_traverse("A", max_depth=2, direction="outgoing")
    b = await client.kg_traverse("A", max_depth=2, direction="outgoing")
    c = await client.kg_traverse("A", max_depth=2, direction="incoming")
    assert a.data["nodes"] != b.data["nodes"] != c.data["nodes"]
    hit = await client.kg_traverse("A", max_depth=2, direction="incoming")
    assert hit.data["_cache"]["cached"]
    assert hit.data["_cache"]["age_seconds"] >= 0
    await client.kg_traverse("A", max_depth=2, direction="incoming", refresh=True)
    assert client._request_with_retry.call_args.kwargs["params"]["refresh"] is True
    cache.clear()


@pytest.mark.asyncio
async def test_client_list_relation_filter_and_error_are_not_empty_success():
    client = AriaAPIClient(SkillConfig(name="api_client"))
    client._request_with_retry = AsyncMock(return_value=MagicMock(json=lambda: {"entities": []}))
    empty = await client.kg_query(relation_type="knows")
    assert empty.success and empty.data == []
    assert client._request_with_retry.call_args.kwargs["params"]["relation_type"] == "knows"
    client._request_with_retry.return_value = MagicMock(json=lambda: {"error": "down"})
    assert not (await client.kg_query()).success


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["graph_traverse", "kg_traverse", "graph_search", "kg_search", "find_skill_for_task"])
async def test_client_refresh_rejects_an_older_inflight_fill(method):
    cache = get_shared_cache()
    cache.clear()
    client = AriaAPIClient(SkillConfig(name="api_client"))
    started, release = asyncio.Event(), asyncio.Event()
    calls = 0

    async def request(*args, **kwargs):
        nonlocal calls
        calls += 1
        old = calls == 1
        if old:
            started.set()
            await release.wait()
        marker = "old" if old else "new"
        return MagicMock(json=lambda: {"nodes": [marker], "edges": [], "results": [marker], "marker": marker})

    client._request_with_retry = AsyncMock(side_effect=request)
    read = getattr(client, method)
    old = asyncio.create_task(read("A"))
    await asyncio.wait_for(started.wait(), 2)
    fresh = await read("A", refresh=True)
    release.set()
    assert (await old).data["marker"] == "old"
    assert fresh.data["marker"] == "new"
    assert (await read("A")).data["marker"] == "new"
    assert calls == 2
    cache.clear()


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["graph_traverse", "kg_traverse", "graph_search", "kg_search", "find_skill_for_task"])
async def test_client_refresh_fails_if_cache_cannot_be_invalidated(monkeypatch, method):
    from aria_skills.api_client import cache
    monkeypatch.setattr(cache, "get_shared_cache", MagicMock(side_effect=RuntimeError("cache unavailable")))
    client = AriaAPIClient(SkillConfig(name="api_client"))
    client._request_with_retry = AsyncMock()
    result = await getattr(client, method)("A", refresh=True)
    assert not result.success and "cache unavailable" in result.error
    client._request_with_retry.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["entity", "traversal"])
async def test_skill_refresh_rejects_an_older_inflight_fill(kind):
    cache = get_shared_cache()
    cache.clear()
    skill = KnowledgeGraphSkill(SkillConfig(name="knowledge_graph"))
    started, release = asyncio.Event(), asyncio.Event()
    calls = 0

    async def get(*args, **kwargs):
        nonlocal calls
        calls += 1
        old = calls == 1
        if old:
            started.set()
            await release.wait()
        marker = "old" if old else "new"
        entity = {"id": "id", "name": marker, "type": "x"}
        return SkillResult.ok({"entities": [entity], "nodes": [entity], "edges": []})

    skill._api = MagicMock()
    skill._api.get = AsyncMock(side_effect=get)
    async def read(refresh=False):
        if kind == "entity":
            result = await skill.get_entity(entity_id="id", refresh=refresh)
            return result.data["entity"]["name"]
        result = await skill.query(entity_name="A", refresh=refresh)
        return result.data["entities"][0]["name"]

    old = asyncio.create_task(read())
    await asyncio.wait_for(started.wait(), 2)
    assert await read(refresh=True) == "new"
    release.set()
    assert await old == "old"
    assert await read() == "new"
    assert calls == 2
    cache.clear()


@pytest.mark.asyncio
async def test_server_refresh_rejects_an_older_inflight_fill(monkeypatch):
    from routers import knowledge
    monkeypatch.setattr(knowledge, "select", lambda *_args: MagicMock())
    monkeypatch.setattr(knowledge, "_log_query", AsyncMock())
    cache = get_shared_cache()
    cache.clear()
    entity_id = uuid4()
    started, release = asyncio.Event(), asyncio.Event()

    def database(name, delayed):
        db = AsyncMock()
        entity = MagicMock(id=entity_id, name=name)
        entity.to_dict.return_value = {"id": str(entity_id), "name": name, "type": "x"}
        resolved = MagicMock()
        resolved.scalar_one_or_none.return_value = entity
        no_edges = MagicMock()
        no_edges.scalars.return_value.all.return_value = []
        calls = 0
        async def execute(*args):
            nonlocal calls
            calls += 1
            if calls == 1:
                if delayed:
                    started.set()
                    await release.wait()
                return resolved
            return no_edges
        db.execute.side_effect = execute
        return db

    old_db, new_db = database("old", True), database("new", False)
    request = MagicMock()
    args = (request, str(entity_id), None, 1, "outgoing")
    old = asyncio.create_task(knowledge.kg_traverse(*args, False, old_db))
    await asyncio.wait_for(started.wait(), 2)
    fresh = await knowledge.kg_traverse(*args, True, new_db)
    release.set()
    assert (await old)["nodes"][0]["name"] == "old"
    assert fresh["nodes"][0]["name"] == "new"
    assert (await knowledge.kg_traverse(*args, False, new_db))["nodes"][0]["name"] == "new"
    assert new_db.execute.await_count == 2
    cache.clear()


@pytest.mark.asyncio
@pytest.mark.parametrize("route_name", ["graph_search", "kg_search", "find_skill_for_task"])
async def test_server_search_refresh_rejects_an_older_inflight_fill(monkeypatch, route_name):
    from routers import knowledge
    monkeypatch.setattr(knowledge, "select", lambda *_args: MagicMock())
    monkeypatch.setattr(knowledge, "word_match", lambda *_args: (MagicMock(), MagicMock()))
    monkeypatch.setattr(knowledge, "search_words", lambda *_args: [])
    monkeypatch.setattr(knowledge, "SkillGraphEntity", MagicMock())
    monkeypatch.setattr(knowledge, "KnowledgeEntity", MagicMock())
    monkeypatch.setattr(knowledge, "_log_query", AsyncMock())
    cache = get_shared_cache()
    cache.clear()
    started, release = asyncio.Event(), asyncio.Event()

    def database(name, delayed):
        db = AsyncMock()
        entity = MagicMock(id=uuid4(), name=name)
        entity.to_dict.return_value = {"id": str(entity.id), "name": name, "type": "x"}
        result = MagicMock()
        result.all.return_value = [(entity, 1)]
        result.scalars.return_value.all.return_value = [entity]
        empty = MagicMock()
        empty.scalars.return_value.all.return_value = []
        calls = 0
        async def execute(*args):
            nonlocal calls
            calls += 1
            if calls == 1 and delayed:
                started.set()
                await release.wait()
            return result if calls == 1 else empty
        db.execute.side_effect = execute
        return db

    old_db, new_db = database("old", True), database("new", False)
    route = getattr(knowledge, route_name)
    async def read(db, refresh=False):
        if route_name == "find_skill_for_task":
            data = await route(MagicMock(), "A", 5, refresh, db)
            return data["candidates"][0]["name"]
        data = await route(MagicMock(), "A", None, 25, refresh, db)
        return data["results"][0]["name"]

    old = asyncio.create_task(read(old_db))
    await asyncio.wait_for(started.wait(), 2)
    assert await read(new_db, refresh=True) == "new"
    release.set()
    assert await old == "old"
    assert await read(new_db) == "new"
    assert new_db.execute.await_count == (2 if route_name == "find_skill_for_task" else 1)
    cache.clear()


@pytest.mark.asyncio
async def test_refresh_rejects_fill_started_while_refresh_is_inflight():
    cache = get_shared_cache()
    cache.clear()
    client = AriaAPIClient(SkillConfig(name="api_client"))
    refresh_started, read_started, finish_refresh, finish_read = (asyncio.Event() for _ in range(4))

    async def request(*args, **kwargs):
        refresh = kwargs["params"].get("refresh", False)
        if refresh:
            refresh_started.set()
            await finish_refresh.wait()
        else:
            read_started.set()
            await finish_read.wait()
        marker = "new" if refresh else "old"
        return MagicMock(json=lambda: {"nodes": [marker], "edges": []})

    client._request_with_retry = AsyncMock(side_effect=request)
    fresh = asyncio.create_task(client.kg_traverse("A", refresh=True))
    await asyncio.wait_for(refresh_started.wait(), 2)
    old = asyncio.create_task(client.kg_traverse("A"))
    await asyncio.wait_for(read_started.wait(), 2)
    finish_refresh.set()
    assert (await fresh).data["nodes"] == ["new"]
    finish_read.set()
    assert (await old).data["nodes"] == ["old"]
    assert (await client.kg_traverse("A")).data["nodes"] == ["new"]
    cache.clear()


@pytest.mark.asyncio
@pytest.mark.parametrize("route_name", ["kg_traverse", "graph_search", "kg_search", "find_skill_for_task"])
async def test_server_cache_failure_is_not_silently_ignored(monkeypatch, route_name):
    from routers import knowledge
    monkeypatch.setattr(knowledge, "get_shared_cache", MagicMock(side_effect=RuntimeError("cache unavailable")))
    route = getattr(knowledge, route_name)
    with pytest.raises(RuntimeError, match="cache unavailable"):
        if route_name == "kg_traverse":
            await route(MagicMock(), "A", None, 1, "outgoing", False, AsyncMock())
        elif route_name == "find_skill_for_task":
            await route(MagicMock(), "A", 5, False, AsyncMock())
        else:
            await route(MagicMock(), "A", None, 25, False, AsyncMock())


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["entity", "relation"])
async def test_server_write_invalidation_failure_is_not_silent(monkeypatch, kind):
    from routers import knowledge
    monkeypatch.setattr(knowledge, "get_shared_cache", MagicMock(side_effect=RuntimeError("cache unavailable")))
    monkeypatch.setattr(knowledge, "refuse_test_write", lambda _request: None)
    monkeypatch.setattr(knowledge, "KnowledgeEntity", MagicMock())
    monkeypatch.setattr(knowledge, "KnowledgeRelation", MagicMock())
    monkeypatch.setattr(knowledge, "_resolve_entity_id", AsyncMock(return_value=uuid4()))
    monkeypatch.setattr(knowledge, "_same_entity", AsyncMock(return_value=None))
    db = AsyncMock()
    db.add = MagicMock()
    with pytest.raises(RuntimeError, match="cache unavailable"):
        if kind == "entity":
            body = knowledge.EntityCreate(name="A", type="x")
            await knowledge.create_knowledge_entity(body, MagicMock(), db)
        else:
            body = knowledge.RelationCreate(from_entity="A", to_entity="B", relation_type="knows")
            await knowledge.create_knowledge_relation(body, MagicMock(), db)
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_server_direction_and_refresh(monkeypatch):
    from routers import knowledge
    monkeypatch.setattr(knowledge, "select", lambda *_args: MagicMock())
    cache = get_shared_cache()
    cache.clear()
    entity_id = uuid4()
    entity = MagicMock(id=entity_id, name="A")
    entity.to_dict.return_value = {"id": str(entity_id), "name": "A", "type": "x"}
    db = AsyncMock()
    db.add = MagicMock()
    resolved = MagicMock()
    resolved.scalar_one_or_none.return_value = entity
    no_edges = MagicMock()
    no_edges.scalars.return_value.all.return_value = []
    db.execute.side_effect = [resolved, no_edges, resolved, no_edges, resolved, no_edges]
    request = MagicMock()
    request.headers = {}
    request.query_params = {}
    outgoing = await knowledge.kg_traverse(request, str(entity_id), None, 1, "outgoing", False, db)
    incoming = await knowledge.kg_traverse(request, str(entity_id), None, 1, "incoming", False, db)
    assert db.execute.await_count == 4
    assert not outgoing["_cache"]["cached"] and not incoming["_cache"]["cached"]
    hit = await knowledge.kg_traverse(request, str(entity_id), None, 1, "incoming", False, db)
    assert hit["_cache"]["cached"] and db.execute.await_count == 4
    await knowledge.kg_traverse(request, str(entity_id), None, 1, "incoming", True, db)
    assert db.execute.await_count == 6
    assert hit["_cache"]["source_time"] <= datetime.now(UTC).timestamp()
    cache.clear()
