"""E13-S145: a filtered vector search keeps scanning, within limits that come from configuration."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.exc import DBAPIError

import config
from aria_engine import memory_cache
from routers import memories
from schemas.requests import SearchByVector

NO_FILTER = {"category": None, "source": None, "origin": None, "min_importance": 0.0}
SET = "SELECT set_config(:name, :value, true)"
SAVEPOINT = "SAVEPOINT vector_scan_settings"
UNDO = "ROLLBACK TO SAVEPOINT vector_scan_settings"
RELEASE = "RELEASE SAVEPOINT vector_scan_settings"
SETTINGS = ["hnsw.iterative_scan", "hnsw.max_scan_tuples", "statement_timeout"]

def _row(name, distance):
    memory = SimpleNamespace(accessed_at=None, created_at=None, access_count=0, importance=0.5, to_dict=lambda: {"id": name})
    return memory, distance

@pytest.fixture
def db(monkeypatch):
    model = MagicMock()
    model.importance.__ge__ = MagicMock(return_value=True)
    monkeypatch.setattr(memories, "SemanticMemory", model)
    monkeypatch.setattr(memories, "select", MagicMock())
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(return_value=[0.1] * 768))
    monkeypatch.setattr(memory_cache, "VECTOR_FILTERED_MAX_SCAN_TUPLES", 777)
    monkeypatch.setattr(memory_cache, "VECTOR_FILTERED_STATEMENT_TIMEOUT_MS", 1234)
    result = MagicMock()
    result.all.return_value = [_row("far", 0.4), _row("near", 0.1)]
    return SimpleNamespace(execute=AsyncMock(return_value=result), commit=AsyncMock(), rollback=AsyncMock())

@pytest.fixture
def recall(db, monkeypatch):   # the recall of a chat turn, on the session that carries the turn
    import sqlalchemy
    query = MagicMock()
    query.where.return_value = query.order_by.return_value = query.limit.return_value = query
    monkeypatch.setattr(sqlalchemy, "select", MagicMock(return_value=query))
    monkeypatch.setattr(memory_cache, "get_memory_cache", memory_cache.MemoryCacheManager)
    # Recall asks first whether the agent is isolated (S-151): here it is not, and no statement is sent for it.
    from aria_engine import tool_registry
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    db.execute.return_value.all.return_value = [("far note", "decision", 0.9, 0.4), ("near note", "decision", 0.9, 0.1)]
    return lambda: memory_cache.retrieve_semantic_memories(db, "a controlled memory question", agent_id="aria")

def _settings(db):   # (SQL text, bound name, bound value) of every transaction setting sent, in order
    return [(str(c.args[0]), c.args[1]["name"], c.args[1]["value"]) for c in db.execute.await_args_list if len(c.args) == 2]

def _sent(db):   # every statement in order: a setting by its bound name, anything else by its SQL text
    return [c.args[1]["name"] if len(c.args) == 2 else str(c.args[0]) for c in db.execute.await_args_list]

def _refusal():   # what an older pgvector answers to a setting it does not have
    return DBAPIError(SET, {}, Exception('invalid configuration parameter name "hnsw.iterative_scan"'))

@pytest.mark.asyncio
@pytest.mark.parametrize("filters", [{"category": "lesson"}, {"source": "aria_souvenirs_file"}, {"origin": "user"}, {"min_importance": 0.7}])
async def test_filtered_search_binds_its_limits_from_configuration_and_logs_a_short_result(db, filters, caplog):
    with caplog.at_level("INFO", logger=memories.logger.name):
        found = await memories.search_memories(query="what did we learn", limit=5, db=db, **{**NO_FILTER, **filters})
    assert _settings(db) == [(SET, "hnsw.iterative_scan", "relaxed_order"), (SET, "hnsw.max_scan_tuples", "777"), (SET, "statement_timeout", "1234")]
    assert _sent(db)[:-1] == [SAVEPOINT, *SETTINGS, RELEASE]   # then the query
    assert [m["id"] for m in found["memories"]] == ["near", "far"]
    assert "returned 2 of the 5 rows asked" in caplog.text

@pytest.mark.asyncio
async def test_unfiltered_search_sends_only_the_query_and_answers_as_before(db):
    found = await memories.search_memories(query="what did we learn", limit=5, db=db, **NO_FILTER)
    by_vector = await memories.search_memories_by_vector(body=SearchByVector(embedding=[0.1] * 768, limit=5), db=db)
    statement = memories.select.return_value.order_by.return_value.limit.return_value   # nothing added to it
    assert [c.args for c in db.execute.await_args_list] == [(statement,), (statement,)]
    statement.where.assert_not_called()
    assert [m["id"] for m in found["memories"]] == [m["id"] for m in by_vector["memories"]] == ["far", "near"]   # the database's order
    # S-175: the answer also says how many rows the caller's class kept from it; a call in the process
    # reads as the operator, who receives every class: nothing is added to the statement, nothing is counted.
    assert (set(found), set(by_vector)) == ({"memories", "query", "withheld"}, {"memories", "count", "withheld"})
    assert found["withheld"] == by_vector["withheld"] == {}

@pytest.mark.asyncio
async def test_database_error_on_the_index_is_retried_once_as_an_exact_scan(db):
    good = db.execute.return_value   # savepoint, three settings, release, the query (fails); after the rollback three settings, the query
    db.execute.side_effect = [good] * 5 + [DBAPIError("SELECT", {}, Exception("index error"))] + [good] * 4
    body = SearchByVector(embedding=[0.1] * 768, category="sentiment_reference", limit=7)
    found = await memories.search_memories_by_vector(body=body, db=db)
    db.rollback.assert_awaited_once()
    assert _settings(db)[3:] == [(SET, "enable_indexscan", "off"), (SET, "plan_cache_mode", "force_custom_plan"), (SET, "statement_timeout", "1234")]
    assert [m["id"] for m in found["memories"]] == ["near", "far"]

@pytest.mark.asyncio
@pytest.mark.parametrize("refused", [0, 1, 2])
async def test_setting_refused_by_the_database_is_undone_and_the_search_answers_as_before(db, refused, caplog):
    good = db.execute.return_value   # savepoint, the settings up to the refused one; then undo, release, the query
    db.execute.side_effect = [good] * (1 + refused) + [_refusal(), good, good, good]
    with caplog.at_level("WARNING", logger=memory_cache.logger.name):
        found = await memories.search_memories(query="what did we learn", limit=5, db=db, **{**NO_FILTER, "category": "lesson"})
    assert _sent(db)[:-1] == [SAVEPOINT, *SETTINGS[:refused + 1], UNDO, RELEASE]
    assert db.execute.await_args.args == (memories.select.return_value.order_by.return_value.limit.return_value.where.return_value,)
    db.rollback.assert_not_awaited()
    assert [m["id"] for m in found["memories"]] == ["far", "near"]   # the database's order, as before the fix
    assert "refused" in caplog.text

@pytest.mark.asyncio
async def test_chat_recall_uses_the_same_setting_without_a_statement_timeout(db, recall):
    block = await recall()
    assert _settings(db) == [(SET, "hnsw.iterative_scan", "relaxed_order"), (SET, "hnsw.max_scan_tuples", "777")]
    assert block.index("near note") < block.index("far note")

@pytest.mark.asyncio
async def test_chat_recall_keeps_the_turn_when_the_database_refuses_the_setting(db, recall):
    good = db.execute.return_value
    db.execute.side_effect = [good, good, _refusal(), good, good, good, good]
    block = await recall()
    # then the recall query, on a usable transaction, and the release of the recall savepoint
    assert _sent(db)[:5] == ["SAVEPOINT recall_query", SAVEPOINT, "hnsw.iterative_scan", UNDO, RELEASE]
    assert _sent(db)[-1] == "RELEASE SAVEPOINT recall_query"
    db.rollback.assert_not_awaited()
    assert "near note" in block and "far note" in block

@pytest.mark.asyncio
async def test_chat_recall_undoes_a_failed_query_and_keeps_the_turn(db, recall, caplog):
    """A database error in the recall query must not abort the turn's transaction (the user's message is in it)."""
    good = db.execute.return_value
    failure = DBAPIError("SELECT ...", {}, Exception("could not scan the index"))
    #                  savepoint, settings savepoint, two settings, release, the query fails, undo, release
    db.execute.side_effect = [good, good, good, good, good, failure, good, good]
    with caplog.at_level("WARNING"):
        block = await recall()
    assert block is None
    assert _sent(db)[0] == "SAVEPOINT recall_query"
    assert _sent(db)[-2:] == ["ROLLBACK TO SAVEPOINT recall_query", "RELEASE SAVEPOINT recall_query"]
    db.rollback.assert_not_awaited()   # the turn's transaction is never rolled back
    assert "no memory block" in caplog.text and "could not scan" not in caplog.text

def test_the_scan_settings_have_one_definition():
    """The API route and chat recall read the same two values; the API's config no longer holds a copy."""
    assert not hasattr(config, "VECTOR_FILTERED_MAX_SCAN_TUPLES")
    assert memory_cache.VECTOR_FILTERED_MAX_SCAN_TUPLES > 0 and memory_cache.VECTOR_FILTERED_STATEMENT_TIMEOUT_MS > 0
