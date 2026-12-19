"""S-156: recall follows a policy by session type and agent, and logs what it sent, by ids.

Offline, like test_memory_runtime_contracts.py: database and embedding are mocked, the ORM is the real one."""
from __future__ import annotations

import inspect
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from aria_engine import memory_cache, recall_policy

CONTRACT = "WORK CYCLE CONTRACT. Step 1: read your goals. Step 2: pick one. " * 20
MESSAGE = "what did we decide about the release notes?"
GOAL = ("Ship the release notes", "Write them from the merged tickets.")


def _session(session_type="cron", agent_id="aria", **metadata):
    return SimpleNamespace(id=uuid.uuid4(), session_type=session_type, agent_id=agent_id, metadata_json=metadata)


def _recall(name, block, items):
    """A recall of memory_cache by its name: it notes the query it was asked and reports what it sent."""
    async def recall(db, query, sent=None):
        recall.asked.append(query)
        sent.extend(items)
        return block
    recall.__name__, recall.asked = name, []
    return recall


@pytest.fixture
def turn(monkeypatch):
    """What a turn sends through its savepoints, by name. The goal lookup answers ``turn.goal``."""
    monkeypatch.setattr(recall_policy, "_cleaned_up_at", None)
    monkeypatch.delenv("RECALL_POLICY", raising=False)
    sent = SimpleNamespace(statements=[], goal=GOAL)

    async def in_savepoint(db, name, statement):
        sent.statements.append((name, statement))
        return SimpleNamespace(first=lambda: sent.goal)

    monkeypatch.setattr(recall_policy, "in_savepoint", in_savepoint)
    sent.names = lambda: [name for name, _ in sent.statements]
    sent.rows = lambda: [statement.compile().params for name, statement in sent.statements if name == "recall_log_row"]
    return sent


@pytest.fixture
def recalls(monkeypatch):
    """What the recalls of memory_cache need besides the database; the agent is not isolated."""
    import sqlalchemy

    from aria_engine import tool_registry

    query = MagicMock()
    for step in ("join", "where", "order_by", "limit"):
        getattr(query, step).return_value = query
    monkeypatch.setattr(sqlalchemy, "select", MagicMock(return_value=query))
    embedding = AsyncMock(return_value=[0.1] * 768)
    monkeypatch.setattr("routers.memories.generate_embedding", embedding)
    monkeypatch.setattr(memory_cache, "get_memory_cache", memory_cache.MemoryCacheManager)
    isolated = AsyncMock(return_value=False)
    monkeypatch.setattr(tool_registry, "is_agent_isolated", isolated)
    return SimpleNamespace(embedding=embedding, isolated=isolated)


def test_the_policy_is_read_by_session_type_then_agent_and_a_setting_replaces_single_keys(monkeypatch):
    monkeypatch.delenv("RECALL_POLICY", raising=False)
    assert recall_policy.policy_for("interactive", "aria") == {"semantic": True, "archive": True, "query": "message"}
    assert recall_policy.policy_for("cron", "aria") == {"semantic": True, "archive": False, "query": "task"}
    assert recall_policy.policy_for("scoped", "analyst") == {"semantic": True, "archive": False, "query": "message"}
    monkeypatch.setenv("RECALL_POLICY", '{"cron": {"archive": true}, "agent:analyst": {"semantic": false}}')
    assert recall_policy.policy_for("cron", "aria") == {"semantic": True, "archive": True, "query": "task"}
    assert recall_policy.policy_for("cron", "analyst")["semantic"] is False
    monkeypatch.setenv("RECALL_POLICY", "not json")
    assert recall_policy.policy_for("cron", "aria") == {"semantic": True, "archive": False, "query": "task"}


@pytest.mark.asyncio
async def test_a_scheduled_turn_recalls_by_its_goal_gets_no_archive_and_the_log_holds_ids_and_no_text(turn):
    session = _session(job_name="work_cycle")
    semantic = _recall("retrieve_semantic_memories", "[block]", [{"id": "m-1", "similarity": 0.83}])
    archive = _recall("retrieve_archived_conversations", "[archive]", [{"id": "a-1"}])
    db = MagicMock()

    assert await recall_policy.recall_by_policy(db, session, CONTRACT, semantic) == "[block]"
    assert await recall_policy.recall_by_policy(db, session, CONTRACT, archive) is None

    goal = "Ship the release notes\nWrite them from the merged tickets."
    assert semantic.asked == [goal] and archive.asked == []
    turn_of = {"session_id": session.id, "session_type": "cron", "agent_id": "aria"}
    assert turn.rows() == [
        {**turn_of, "kind": "semantic", "outcome": "sent", "query_from": "goal", "query_chars": len(goal),
         "items": [{"id": "m-1", "similarity": 0.83}]},
        {**turn_of, "kind": "archive", "outcome": "off_by_policy", "query_from": None, "query_chars": None, "items": []},
    ]
    assert "Ship" not in str(turn.rows()) and "CONTRACT" not in str(turn.rows())
    turn.goal = None   # no goal in progress: the task is the job
    await recall_policy.recall_by_policy(db, session, CONTRACT, semantic)
    assert semantic.asked[-1] == "work cycle" and turn.rows()[-1]["query_from"] == "job"
    assert turn.names().count("recall_log_row") == 3 and turn.names().count("recall_log_clean_up") == 1


@pytest.mark.asyncio
async def test_an_isolated_agent_gets_no_memory_whatever_the_policy_says_and_the_log_says_so(turn, recalls, monkeypatch):
    monkeypatch.setenv("RECALL_POLICY", '{"agent:publisher": {"semantic": true, "archive": true}}')
    recalls.isolated.return_value = True
    session = _session("interactive", "publisher")
    db = SimpleNamespace(execute=AsyncMock())

    for recall in (memory_cache.retrieve_semantic_memories, memory_cache.retrieve_archived_conversations):
        assert await recall(db, session=session, user_message=MESSAGE, agent_id="publisher") is None

    recalls.embedding.assert_not_awaited()
    db.execute.assert_not_awaited()
    assert [(row["kind"], row["outcome"], row["items"]) for row in turn.rows()] == [
        ("semantic", "isolated_agent", []), ("archive", "isolated_agent", [])]


@pytest.mark.asyncio
async def test_an_interactive_turn_recalls_by_its_message_and_the_log_names_what_each_block_holds(turn, recalls, monkeypatch):
    memory, message = uuid.uuid4(), uuid.uuid4()
    monkeypatch.setattr(memory_cache, "_recall_rows", AsyncMock(return_value=[
        ("A decision", "decision", 0.9, 0.1, memory, None, None)]))
    archived = MagicMock()
    archived.all.return_value = [("user", "An earlier exchange", None, "a session", message)]
    db = SimpleNamespace(execute=AsyncMock(return_value=archived))
    session = _session("interactive")

    block = await memory_cache.retrieve_semantic_memories(db, session=session, user_message=MESSAGE, agent_id="aria")
    excerpt = await memory_cache.retrieve_archived_conversations(db, session=session, user_message=MESSAGE, agent_id="aria")

    assert "A decision" in block and "An earlier exchange" in excerpt
    recalls.embedding.assert_awaited_once_with(MESSAGE)
    assert [(row["kind"], row["outcome"], row["query_from"], row["query_chars"], row["items"]) for row in turn.rows()] == [
        ("semantic", "sent", "message", len(MESSAGE), [{"id": str(memory), "similarity": 0.9}]),
        ("archive", "sent", "message", len(MESSAGE), [{"id": str(message)}]),
    ]


def test_both_context_builders_name_the_session_of_the_turn():
    from aria_engine.chat_engine import ChatEngine
    from aria_engine.streaming import StreamManager

    for engine in (ChatEngine, StreamManager):
        source = inspect.getsource(engine._build_context)
        assert source.count("(db, session=session, user_message=current_content, agent_id=session.agent_id)") == 2


@pytest.mark.asyncio
async def test_she_can_read_the_log_with_how_long_a_row_is_kept():
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig
    from db.models import RecallLog
    from routers import recall_log

    row = RecallLog(kind="semantic", outcome="sent", query_from="goal", query_chars=57, items=[{"id": "m-1", "similarity": 0.83}])
    found = MagicMock()
    found.scalars.return_value.all.return_value = [row]
    db = SimpleNamespace(execute=AsyncMock(return_value=found))

    answer = await recall_log.read_recall_log(limit=5, session_id=None, agent_id=None, kind="semantic", outcome=None, db=db)

    assert answer["count"] == 1 and answer["kept_days"] == recall_policy.RECALL_LOG_KEEP_DAYS
    assert answer["entries"][0]["items"] == [{"id": "m-1", "similarity": 0.83}]
    assert not {"content", "query", "text", "message"} & set(answer["entries"][0])
    client = AriaAPIClient(SkillConfig(name="api_client"))
    client._request_with_retry = AsyncMock(return_value=SimpleNamespace(json=lambda: answer))
    assert (await client.get_recall_log(limit=5, kind="semantic")).success
    client._request_with_retry.assert_awaited_once_with("GET", "/recall-log", params={"limit": 5, "kind": "semantic"})
