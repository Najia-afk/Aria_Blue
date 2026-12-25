"""S-160: each search backend reads what its route answers, graph and key-value search match by words,
a backend that did not search says why, and the row count of an answer reaches telemetry.
Offline: the database is mocked and no request leaves the process. Like test_memory_runtime_contracts.py
it builds real statements, so it needs the real ORM and a process of its own (tests/unit replaces db.models)."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import Column, MetaData, String, Table, create_engine, select
from sqlalchemy.dialects import postgresql

from aria_models.loader import get_embedding_dimensions
from aria_skills.base import SkillResult, result_count
from aria_skills.unified_search import (
    ArchiveBackend, GraphBackend, KnowledgeBackend, MemoryBackend, RRFMerger, SemanticBackend, UnifiedSearchSkill,
)
from routers import knowledge, memories, skills
from schemas.requests import CreateSkillInvocation
from word_search import search_words, word_match

NOW = datetime(2026, 12, 18, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def no_activity_post(monkeypatch):
    """A tool call posts its activity to the API: not from a test."""
    monkeypatch.setattr("aria_skills.base._post_activity", AsyncMock())


def _database(rows):
    answer = MagicMock()
    answer.all.return_value = rows
    answer.scalars.return_value.all.return_value = []
    return SimpleNamespace(execute=AsyncMock(return_value=answer), add=MagicMock(), commit=AsyncMock(), rollback=AsyncMock())


def _patterns(database) -> set:
    """The LIKE patterns of the first statement the route sent."""
    statement = database.execute.await_args_list[0].args[0]
    values = statement.compile(dialect=postgresql.dialect()).params.values()
    return {value for value in values if isinstance(value, str) and value.startswith("%")}


def _client(method: str, answer) -> SimpleNamespace:
    return SimpleNamespace(**{method: AsyncMock(return_value=SkillResult.ok(answer))})


def _entity(**fields):
    return SimpleNamespace(to_dict=lambda: dict(fields))


def test_search_words_are_the_words_of_the_question_each_once():
    assert search_words("Moltbook posting: the Moltbook schedule") == ["moltbook", "posting", "the", "schedule"]
    assert search_words("AI safety") == ["safety"]  # a short word is searched only when the question has no longer one
    assert search_words("AI") == ["ai"]
    assert search_words("aria_skills/api-client") == ["aria", "skills", "api", "client"]


def test_word_match_takes_a_word_in_the_name_or_half_of_the_words_in_the_text():
    table = Table("entity", MetaData(), Column("name", String), Column("text", String))
    rows = [
        {"name": "Posting schedule", "text": "moltbook cadence"},           # every word: first
        {"name": "Plan", "text": "The Moltbook posting schedule"},          # the whole phrase, as before S-160
        {"name": "Moltbook", "text": "where the posts go"},                 # one word in the name
        {"name": "Calendar", "text": "the posting schedule of the week"},   # two of three words in the text
        {"name": "Python", "text": "a language with a schedule library"},   # one of three in the text: not enough
    ]
    matches, score = word_match(table.c.name, table.c.text, search_words("moltbook posting schedule"))
    with create_engine("sqlite://").begin() as connection:
        table.create(connection)
        connection.execute(table.insert(), rows)
        found = connection.execute(select(table.c.name, score).where(matches).order_by(score.desc(), table.c.name)).all()
    assert [tuple(row) for row in found] == [("Posting schedule", 5), ("Plan", 3), ("Calendar", 2), ("Moltbook", 2)]


@pytest.mark.asyncio
async def test_knowledge_backend_reads_what_kg_search_answers_and_the_search_is_by_words():
    entity = _entity(id="e-1", name="Moltbook", type="platform", properties={"description": "where the posts go"})
    database = _database([(entity, 3)])
    answer = await knowledge.kg_search(request=None, q="Moltbook posting schedule", entity_type=None, limit=5, db=database)
    assert _patterns(database) == {"%moltbook%", "%posting%", "%schedule%"}
    assert (answer["words"], answer["count"]) == (["moltbook", "posting", "schedule"], 1)
    found = await KnowledgeBackend(_client("kg_search", answer)).search("Moltbook posting schedule", limit=5)
    assert [(r.content, r.source, r.category, r.score, r.original_id) for r in found] == [
        ("Moltbook: where the posts go", "knowledge", "platform", 3.0, "e-1")]


@pytest.mark.asyncio
async def test_graph_backend_reads_what_the_skill_graph_search_answers_and_skill_for_task_is_by_words():
    tool = _entity(id="t-1", name="create_post", type="tool", properties={"description": "Publish a post"})
    database = _database([(tool, 2)])
    answer = await knowledge.graph_search(request=None, q="create a post now", entity_type=None, limit=5, db=database)
    assert _patterns(database) == {"%create%", "%post%", "%now%"}
    found = await GraphBackend(_client("graph_search", answer)).search("create a post now", limit=5)
    assert [(r.content, r.source, r.category) for r in found] == [("create_post: Publish a post", "graph", "tool")]

    database = _database([])
    task = await knowledge.find_skill_for_task(request=None, task="send a message on telegram", limit=5, db=database)
    assert _patterns(database) == {"%send%", "%message%", "%telegram%"} and task["candidates"] == []
    assert task["matched_by"] == "words"


@pytest.mark.asyncio
async def test_skill_for_task_gives_the_measured_nearness_and_the_tool_it_was_measured_on(monkeypatch):
    import graph_sync
    from aria_engine import tool_finder

    skills = [{"_dir": "sandbox", "tools": [{"name": "run_code", "description": "Run code"}, {"name": "read_file"}]},
              {"_dir": "telegram", "tools": [{"name": "telegram__send"}]}, {"_dir": "gone", "tools": [{"name": "x"}]}]
    monkeypatch.setattr(graph_sync, "_read_skill_jsons", lambda: skills)
    near = {"sandbox__run_code": 0.6123, "sandbox__read_file": 0.3, "telegram__send": 0.4, "gone__x": 0.5}
    monkeypatch.setattr(tool_finder, "nearness", AsyncMock(return_value=near))
    rows = [SimpleNamespace(properties={"directory": name}, to_dict=lambda name=name: {"id": name, "name": f"aria-{name}"}) for name in ("telegram", "sandbox")]
    database = AsyncMock()
    database.execute.return_value.scalars = lambda: SimpleNamespace(all=lambda: rows)
    monkeypatch.setattr(knowledge, "_log_query", AsyncMock())
    answer = await knowledge.find_skill_for_task(request=None, task="run a small program", limit=5, refresh=True, db=database)
    assert answer["matched_by"] == "meaning"
    assert [(c["name"], c["score"], c["tool"]) for c in answer["candidates"]] == [
        ("aria-sandbox", 0.612, "sandbox__run_code"), ("aria-telegram", 0.4, "telegram__send")]


@pytest.mark.asyncio
async def test_memory_backend_reads_the_key_value_rows_memory_search_answers():
    row = SimpleNamespace(id="m-1", key="deploy_checklist", value={"steps": 3}, category="ops", created_at=NOW)
    database = _database([(row, 4)])
    answer = await memories.unified_memory_search(query="deploy checklist", limit=5, types="kv", category="ops", db=database)
    assert _patterns(database) == {"%deploy%", "%checklist%"}
    client = _client("search_memories_text", answer)
    found = await MemoryBackend(client).search("deploy checklist", limit=5, category="ops")
    client.search_memories_text.assert_awaited_once_with(query="deploy checklist", limit=5, types="kv", category="ops")
    assert [(r.content, r.source, r.category, r.original_id) for r in found] == [
        ("deploy_checklist: {'steps': 3}", "memory", "ops", "m-1")]


@pytest.mark.asyncio
async def test_semantic_backend_reads_the_memories_the_search_route_answers(monkeypatch):
    row = SimpleNamespace(accessed_at=NOW, created_at=NOW, importance=0.6, access_count=0, metadata_json={}, to_dict=lambda: {
        "id": "s-1", "content": "a decision", "category": "decision", "importance": 0.6, "metadata": {}})
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(return_value=[0.1] * get_embedding_dimensions()))
    answer = await memories.search_memories(
        query="a decision", limit=5, category=None, source=None, origin=None, min_importance=0,
        touch_access=False, background_tasks=None, db=_database([(row, 0.25)]))
    found = await SemanticBackend(_client("search_memories_semantic", answer)).search("a decision", limit=5)
    assert [(r.content, r.score, r.category, r.importance, r.original_id) for r in found] == [
        ("a decision", 0.75, "decision", 0.6, "s-1")]


@pytest.mark.asyncio
async def test_semantic_and_kv_items_flow_from_scoped_routes_to_fusion_and_recheck(monkeypatch):
    from aria_engine import memory_scope

    semantic_id = UUID("11111111-1111-4111-8111-111111111111")
    kv_id = UUID("22222222-2222-4222-8222-222222222222")
    scope = memory_scope.Scope(memory_scope.AGENT_WORK, "owner", "internal")
    semantic = SimpleNamespace(
        id=semantic_id, content="tea: remember", summary="tea", category="general",
        source="conversation", sensitivity="internal", importance=0.6, metadata_json={},
        created_at=NOW, accessed_at=NOW, access_count=0,
        to_dict=lambda: {
            "id": str(semantic_id), "content": "tea: remember", "category": "general",
            "importance": 0.6, "metadata": {}, "created_at": NOW.isoformat(),
        },
    )
    kv = SimpleNamespace(
        id=kv_id, key="tea", value="remember", category="general",
        sensitivity="internal", created_at=NOW, updated_at=NOW,
    )
    selected = []

    async def vector_rows(db, stmt, wanted, filtered, what):
        selected.append(stmt)
        return [(semantic, 0.2)]

    monkeypatch.setattr(memories, "_vector_rows", vector_rows)
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(return_value=[0.1] * get_embedding_dimensions()))
    monkeypatch.setattr(memory_scope, "withheld", AsyncMock(return_value={}))
    semantic_answer = await memories.search_memories(
        query="tea", limit=5, category=None, source=None, origin=None, min_importance=0,
        touch_access=False, background_tasks=None, scope=scope, db=_database([]),
    )
    kv_db = _database([(kv, 1)])
    kv_answer = await memories.unified_memory_search(
        query="tea", limit=5, types="kv", category=None, scope=scope, db=kv_db,
    )
    for statement, table in ((selected[0], "semantic_memories"), (kv_db.execute.await_args.args[0], "memories")):
        compiled = statement.compile(dialect=postgresql.dialect())
        assert f"{table}.sensitivity" in str(compiled)
        assert ["public", "internal"] in compiled.params.values()

    semantic_client = _client("search_memories_semantic", semantic_answer)
    kv_client = _client("search_memories_text", kv_answer)
    semantic_hits = await SemanticBackend(semantic_client).search("tea", limit=5)
    kv_hits = await MemoryBackend(kv_client).search("tea", limit=5)
    [fused] = RRFMerger().merge({"semantic": semantic_hits, "memory": kv_hits})
    assert fused.score == pytest.approx(1 / 61 + 0.6 / 61)
    references = fused.to_dict()["source_items"]
    assert [(ref["type"], ref["id"], ref["excerpt"]) for ref in references] == [
        ("semantic_memory", str(semantic_id), "tea: remember"),
        ("kv_memory", str(kv_id), "remember"),
    ]

    for reference, row in zip(references, (semantic, kv), strict=True):
        link = urlsplit(reference["href"])
        assert link.path == "/memory-search"
        assert parse_qs(link.query) == {"type": [reference["type"]], "id": [reference["id"]]}
        item_db = _database([])
        item_db.execute.return_value.scalars.return_value.all.return_value = [row]
        item = await memories.read_memory_item(
            item_type=reference["type"], item_id=UUID(reference["id"]), scope=scope, db=item_db,
        )
        assert item["id"] == reference["id"]
        item_db.add.assert_not_called()
        item_db.commit.assert_not_awaited()

        withheld_db = _database([])
        withheld_db.execute.return_value.scalars.return_value.all.return_value = [SimpleNamespace(sensitivity="personal")]
        with pytest.raises(HTTPException) as withheld:
            await memories.read_memory_item(
                item_type=reference["type"], item_id=UUID(reference["id"]), scope=scope, db=withheld_db,
            )
        assert withheld.value.status_code == 404


@pytest.mark.asyncio
async def test_archive_backend_reads_the_messages_archive_search_answers():
    message = SimpleNamespace(id="a-1", session_id="sess-1", role="user", content="keep the include list", created_at=NOW)
    answer = await memories.search_archived_conversations(
        query="include list", limit=5, role=None, session_type=None,
        db=_database([(message, "Souvenirs", "interactive", "aria")]))
    found = await ArchiveBackend(_client("search_archived_conversations", answer)).search("include list", limit=5)
    assert [(r.content, r.category, r.metadata["session_id"]) for r in found] == [
        ("[user] Souvenirs: keep the include list", "interactive", "sess-1")]


@pytest.mark.asyncio
async def test_archive_citation_uses_returned_prefix_and_parent_scope(monkeypatch):
    from aria_engine import memory_scope

    source_id = UUID("11111111-1111-4111-8111-111111111111")
    session_id = UUID("22222222-2222-4222-8222-222222222222")
    content = "🫖" * 1000 + " decision"
    message = SimpleNamespace(
        id=source_id, session_id=session_id, role="user", content=content, created_at=NOW,
        agent_id="aria", model=None,
    )
    database = _database([(message, "Chat", "interactive", "aria")])
    monkeypatch.setattr(memory_scope, "withheld", AsyncMock(return_value={"personal": 1}))
    scope = memory_scope.Scope(memory_scope.AGENT_WORK, "owner", "internal")

    answer = await memories.search_archived_conversations(
        query="decision", limit=5, role=None, session_type=None, scope=scope, db=database,
    )
    statement = database.execute.await_args.args[0].compile(dialect=postgresql.dialect())
    assert "chat_sessions_archive.sensitivity" in str(statement)
    assert ["public", "internal"] in statement.params.values()
    assert answer["withheld"] == {"personal": 1}

    client = _client("search_archived_conversations", answer)
    [result] = await ArchiveBackend(client).search("decision", limit=5)
    [reference] = result.to_dict()["source_items"]
    assert reference == {
        "type": "archived_conversation",
        "id": str(source_id),
        "href": f"/memory-search?type=archived_conversation&id={source_id}",
        "excerpt": content[:1000],
        "session_id": str(session_id),
        "role": "user",
        "created_at": NOW.isoformat(),
    }
    assert "decision" not in reference["excerpt"]

    link = urlsplit(reference["href"])
    assert link.path == "/memory-search"
    assert parse_qs(link.query) == {"type": ["archived_conversation"], "id": [str(source_id)]}
    item_db = _database([])
    item_db.execute.return_value.scalars.return_value.all.return_value = [message]
    item = await memories.read_memory_item(
        item_type=reference["type"], item_id=UUID(reference["id"]), scope=scope, db=item_db,
    )
    item_stmt = item_db.execute.await_args.args[0].compile(dialect=postgresql.dialect())
    assert "chat_sessions_archive.sensitivity" in str(item_stmt)
    assert ["public", "internal"] in item_stmt.params.values()
    assert item["id"] == str(source_id) and item["text"] == content
    item_db.add.assert_not_called()
    item_db.commit.assert_not_awaited()
    with pytest.raises(HTTPException) as missing:
        await memories.read_memory_item(
            item_type=reference["type"], item_id=source_id, scope=scope, db=_database([]),
        )
    assert missing.value.status_code == 404


def _skill(api) -> UnifiedSearchSkill:
    skill = UnifiedSearchSkill()
    skill._semantic, skill._graph, skill._knowledge = SemanticBackend(api), GraphBackend(api), KnowledgeBackend(api)
    skill._memory, skill._archive, skill._merger = MemoryBackend(api), ArchiveBackend(api), RRFMerger()
    return skill


@pytest.mark.asyncio
async def test_a_backend_that_did_not_search_or_cannot_read_the_answer_is_named_with_the_reason():
    skill = _skill(SimpleNamespace(
        search_memories_semantic=AsyncMock(return_value=SkillResult.ok({"memories": []})),
        graph_search=AsyncMock(return_value=SkillResult.ok({"entities_by_name": {}})),
        kg_search=AsyncMock(return_value=SkillResult.fail("Failed to search KG: down")),
        search_memories_text=AsyncMock(side_effect=RuntimeError("boom")),
        search_archived_conversations=AsyncMock(return_value=SkillResult.ok({"results": []})),
    ))
    answer = (await skill.search(query="anything", backends=["semantic", "graph", "knowledge", "memory", "archive", "kg"])).data
    assert answer["backend_counts"] == {"semantic": 0, "graph": 0, "knowledge": 0, "memory": 0, "archive": 0}
    assert answer["not_searched"] == {
        "graph": "the graph search answered without results or entities: nothing could be read",
        "knowledge": "Failed to search KG: down",
        "memory": "the memory search failed (RuntimeError)",
        "kg": "no such backend; the backends are semantic, graph, knowledge, memory, archive",
    }
    refused = await skill.memory_search(query="anything")
    assert not refused.success and refused.error == "the memory search failed (RuntimeError)"
    assert not (await skill.graph_search(query="anything")).success  # neither graph answered


@pytest.mark.asyncio
async def test_graph_search_tool_answers_the_knowledge_graph_and_the_skill_graph():
    skill = _skill(SimpleNamespace(
        kg_search=AsyncMock(return_value=SkillResult.ok({"results": [{"id": "e-1", "name": "Moltbook", "type": "platform"}]})),
        graph_search=AsyncMock(return_value=SkillResult.ok({"results": [{"id": "t-1", "name": "create_post", "type": "tool"}]})),
    ))
    answer = (await skill.graph_search(query="moltbook")).data
    assert [(r["content"], r["source"]) for r in answer["results"]] == [("Moltbook", "knowledge"), ("create_post", "graph")]
    assert answer["backend_counts"] == {"knowledge": 1, "graph": 1} and "not_searched" not in answer


def test_the_rows_of_a_search_or_read_answer_are_counted_and_a_write_has_none():
    from aria_engine.tool_registry import ToolResult, _rows_answered

    assert result_count({"query": "x", "results": [], "total_results": 0}) == 0
    assert result_count({"memories": [{}, {}], "query": "x"}) == 2
    assert result_count([{}, {}, {}]) == 3
    assert result_count({"stored": True, "id": "m-1"}) is None
    assert _rows_answered(SkillResult.ok({"items": [{}]})) == 1 and _rows_answered("done") is None
    assert ToolResult(tool_call_id="c-1", name="a__tool", content="{}").result_count is None


@pytest.mark.asyncio
async def test_an_invocation_is_stored_with_the_rows_its_answer_held(monkeypatch):
    recorded = AsyncMock()
    monkeypatch.setattr("aria_skills.api_client.get_api_client", AsyncMock(return_value=SimpleNamespace(record_invocation=recorded)))

    async def empty_search():
        return SkillResult.ok({"query": "x", "results": []})

    await UnifiedSearchSkill().execute_with_metrics(empty_search, "search")
    await asyncio.sleep(0)
    assert recorded.call_args.kwargs["result_count"] == 0

    database = SimpleNamespace(add=MagicMock(), commit=AsyncMock())
    body = CreateSkillInvocation(skill_name="unified_search", tool_name="search", result_count=0)
    assert await skills.record_invocation(body, db=database) == {"recorded": True}
    assert database.add.call_args.args[0].result_count == 0
