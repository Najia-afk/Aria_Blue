"""An isolated agent is given no memory, and its isolation survives an edit.

The isolated agent reads text written by strangers and writes to public platforms.
The engine puts nothing of Aria's memory into its context (working memory, recall,
goal titles, the activity summary of a compressed context), and neither the update
route nor the sync lets the ``isolated`` flag or its skills drift from
aria_mind/AGENTS.md. Agents that are not isolated receive what they received before.
"""
from __future__ import annotations

import copy
import inspect
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from aria_engine.chat_engine import ChatEngine
from aria_engine.memory_cache import (
    MemoryCacheManager,
    retrieve_archived_conversations,
    retrieve_semantic_memories,
)
from aria_engine.prompts import PromptAssembler
from aria_engine.scheduler import EngineScheduler
from aria_engine.streaming import StreamManager
from aria_engine.tool_registry import ToolRegistry, ToolResult, is_agent_isolated

ROOT = Path(__file__).resolve().parents[2]
ENGINES = [ChatEngine, StreamManager]
CONTRACT = "CONTRACT"
MESSAGE = "what did we decide about the release notes?"
# A row of the isolation lookup: the agent's metadata, as the sync writes it.
ISOLATED = ({"isolated": True, "mind_files": ["SOUL.md"]},)
NOT_ISOLATED = ({"mind_files": ["SOUL.md"]},)
SEMANTIC = (
    retrieve_semantic_memories,
    [("A private decision", "decision", 0.9, 0.1)],
    "[Recalled Memories — relevant context from past experience]\n- [decision] A private decision",
)
ARCHIVE = (
    retrieve_archived_conversations,
    [("user", "A private exchange", None, "private session")],
    "[Recalled Past Conversations — excerpts from archived sessions]\n"
    "- [unknown / private session] user: A private exchange",
)


def _database(agent_row, recalled=()):
    """A session whose every query answers: the agent's metadata row, the recalled rows."""
    result = MagicMock()
    result.first.return_value = agent_row
    result.all.return_value = list(recalled)
    return SimpleNamespace(execute=AsyncMock(return_value=result))


def _broken_database():
    return SimpleNamespace(execute=AsyncMock(side_effect=RuntimeError("database is away")))


def _entering(value):
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=value)
    context.__aexit__ = AsyncMock(return_value=False)
    return context


# ── The one rule: aria_engine.agent_state.metadata.isolated ──────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("agent_row, isolated", [
    (ISOLATED, True),
    (({"isolated": True},), True),
    (NOT_ISOLATED, False),
    (({},), False),
    ((None,), False),
    (None, False),  # no row: core infrastructure only, see the test on exclusive skills
])
async def test_isolation_is_read_from_agent_state_metadata(agent_row, isolated):
    db = _database(agent_row)

    with patch("sqlalchemy.select", MagicMock()):
        assert await is_agent_isolated(db, "an-agent") is isolated

    assert db.execute.await_count == 1


@pytest.mark.asyncio
async def test_a_failed_isolation_lookup_counts_as_isolated():
    with patch("sqlalchemy.select", MagicMock()):
        assert await is_agent_isolated(_broken_database(), "an-agent") is True


@pytest.mark.asyncio
@pytest.mark.parametrize("agent_id", [None, ""])
async def test_a_session_without_an_agent_counts_as_isolated(agent_id):
    db = _database(NOT_ISOLATED)

    assert await is_agent_isolated(db, agent_id) is True

    db.execute.assert_not_awaited()


# ── Recall ───────────────────────────────────────────────────────────────────

@pytest.fixture
def embeddings(monkeypatch):
    """What recall needs besides the database: a query builder and an embedding service."""
    import sqlalchemy

    import aria_engine.memory_cache as memory_cache

    query = MagicMock()
    for step in ("join", "where", "order_by", "limit"):
        getattr(query, step).return_value = query
    monkeypatch.setattr(sqlalchemy, "select", MagicMock(return_value=query))
    memories = ModuleType("routers.memories")
    memories.generate_embedding = AsyncMock(return_value=[0.1] * 768)
    monkeypatch.setitem(sys.modules, "routers.memories", memories)
    monkeypatch.setattr(memory_cache, "get_memory_cache", MemoryCacheManager)
    return memories.generate_embedding


@pytest.mark.asyncio
@pytest.mark.parametrize("recall, rows, block", [SEMANTIC, ARCHIVE], ids=["semantic", "archive"])
async def test_isolated_agent_gets_no_recall_and_no_recall_query_is_issued(embeddings, recall, rows, block):
    db = _database(ISOLATED, rows)

    assert await recall(db, MESSAGE, agent_id="an-agent") is None

    assert db.execute.await_count == 1  # the isolation lookup, nothing after it
    embeddings.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("recall, rows, block", [SEMANTIC, ARCHIVE], ids=["semantic", "archive"])
async def test_other_agents_recall_is_unchanged(embeddings, recall, rows, block):
    db = _database(NOT_ISOLATED, rows)

    assert await recall(db, MESSAGE, agent_id="an-agent") == block
    assert await recall.__wrapped__(db, MESSAGE) == block  # the query itself, below the guard
    assert recall.__wrapped__.__name__ == recall.__name__


@pytest.mark.asyncio
@pytest.mark.parametrize("recall", [retrieve_semantic_memories, retrieve_archived_conversations])
async def test_recall_cannot_be_called_without_naming_the_agent(recall):
    with pytest.raises(TypeError):
        await recall(_database(NOT_ISOLATED), MESSAGE)


@pytest.mark.parametrize("engine", ENGINES, ids=lambda engine: engine.__name__)
def test_both_context_builders_name_the_agent_on_every_recall(engine):
    source = inspect.getsource(engine._build_context)

    assert source.count("await retrieve_") == 2
    assert source.count("current_content, agent_id=session.agent_id)") == 2


# ── Working memory in a scheduled prompt ─────────────────────────────────────

def _response(code, data):
    response = MagicMock(status=code)
    response.json = AsyncMock(return_value=data)
    return _entering(response)


async def _cron_message(scheduler):
    """Run one prompt job against a scripted API: the message sent, and the HTTP client."""
    http = MagicMock()
    http.get.return_value = _response(200, {"context": [{"category": "note", "key": "k", "value": "private"}]})
    http.post.side_effect = [_response(201, {"id": "session"}), _response(200, {"content": "ok"})]
    http.delete.return_value = _response(204, {})
    with patch("aiohttp.ClientSession", return_value=_entering(http)), patch("sqlalchemy.select", MagicMock()):
        await scheduler._dispatch_to_agent("test_job", "an-agent", "prompt", CONTRACT, "isolated")
    return http.post.call_args_list[1].kwargs["json"]["content"], http


def _scheduler(db):
    scheduler = EngineScheduler.__new__(EngineScheduler)
    scheduler._session_factory = lambda: _entering(db)
    return scheduler


@pytest.mark.asyncio
async def test_isolated_agents_cron_prompt_has_no_working_memory_block():
    message, http = await _cron_message(_scheduler(_database(ISOLATED)))

    assert message == CONTRACT
    http.get.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("agent_row", [NOT_ISOLATED, None], ids=["row", "no row"])
async def test_other_agents_cron_prompt_keeps_the_working_memory_block(agent_row):
    message, _ = await _cron_message(_scheduler(_database(agent_row)))

    assert message == CONTRACT + "\n\n## Working Memory (recent context)\n- [note/k] private\n"


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduler", [
    lambda: EngineScheduler.__new__(EngineScheduler),  # no session factory
    lambda: _scheduler(_broken_database()),
], ids=["no database", "failed lookup"])
async def test_unanswered_isolation_question_means_no_working_memory_block(scheduler):
    message, http = await _cron_message(scheduler())

    assert message == CONTRACT
    http.get.assert_not_called()


# ── Goal titles in the system prompt ─────────────────────────────────────────

def _agent(metadata):
    return SimpleNamespace(system_prompt=None, metadata_json=metadata)


@pytest.mark.asyncio
@pytest.mark.parametrize("agent_id, agent, goals", [
    ("an-agent", _agent(ISOLATED[0]), None),
    ("an-agent", _agent(NOT_ISOLATED[0]), ["A private goal"]),
    ("", None, None),
    ("an-agent", RuntimeError("database is away"), None),
], ids=["isolated", "not isolated", "no agent", "failed lookup"])
async def test_isolated_agent_gets_no_goal_titles_in_its_system_prompt(monkeypatch, agent_id, agent, goals):
    import sqlalchemy

    monkeypatch.setattr(sqlalchemy, "select", MagicMock())
    agent_result = MagicMock()
    agent_result.scalar_one_or_none.return_value = agent
    goals_result = MagicMock()
    goals_result.fetchall.return_value = [("A private goal",)]
    lookup = agent if isinstance(agent, Exception) else agent_result
    database = SimpleNamespace(execute=AsyncMock(side_effect=[lookup, goals_result]))
    assembler = PromptAssembler(SimpleNamespace())
    assembler.assemble = MagicMock(return_value="assembled")

    await assembler.assemble_for_session(agent_id, lambda: _entering(database))

    assert assembler.assemble.call_args.kwargs["goals"] == goals
    if isinstance(agent, SimpleNamespace):  # the agent's own prompt files are still its own
        assert assembler.assemble.call_args.kwargs["mind_files"] == ["SOUL.md"]


@pytest.mark.asyncio
async def test_prompt_of_a_session_without_an_agent_is_not_assembled_for_another_agent():
    from routers.engine_chat import CreateSessionRequest, create_session

    assembled = SimpleNamespace(total_chars=0, sections=[])
    assembler = SimpleNamespace(assemble_for_session=AsyncMock(return_value=assembled))
    created = {"id": "session", "agent_id": "", "status": "active", "session_type": "interactive"}
    engine = SimpleNamespace(create_session=AsyncMock(return_value=created))

    await create_session(CreateSessionRequest(agent_id=""), engine=engine, assembler=assembler)

    assert assembler.assemble_for_session.await_args.kwargs["agent_id"] == ""


# ── The summary that replaces the middle of a long session ───────────────────

def _long_session():
    """System prompt, the contract, 15 tool exchanges and a closing note: 33 messages.

    The last 20 start with the result of a call that lies in the part to be replaced.
    """
    messages = [{"role": "system", "content": "SYSTEM"}, {"role": "user", "content": CONTRACT}]
    for i in range(15):
        call = {"id": f"call_{i}", "type": "function", "function": {"name": "t__read", "arguments": "{}"}}
        messages.append({"role": "assistant", "content": f"step {i}", "tool_calls": [call]})
        messages.append({"role": "tool", "tool_call_id": f"call_{i}", "content": f"result {i}"})
    return messages + [{"role": "assistant", "content": "so far"}]


async def _compress(engine, db, agent_id="an-agent"):
    summary = ToolResult("call", "memory_compression__compress_session", json.dumps({"summary": "EVERY AGENT'S ACTIVITY"}))
    tools = SimpleNamespace(execute=AsyncMock(return_value=summary))
    session = SimpleNamespace(id="session", agent_id=agent_id)
    with patch("sqlalchemy.select", MagicMock()):
        messages = await engine._maybe_compress_context(
            SimpleNamespace(tools=tools), db=db, session=session,
            messages=_long_session(), token_count=2, soft_threshold=1,
        )
    return messages, tools.execute


@pytest.mark.asyncio
@pytest.mark.parametrize("engine", ENGINES, ids=lambda engine: engine.__name__)
@pytest.mark.parametrize("database, agent_id", [
    (lambda: _database(ISOLATED), "an-agent"),
    (_broken_database, "an-agent"),
    (lambda: _database(NOT_ISOLATED), ""),
], ids=["isolated", "failed lookup", "no agent"])
async def test_isolated_agents_long_session_is_cut_without_a_summary(engine, database, agent_id):
    before = _long_session()

    messages, summarise = await _compress(engine, database(), agent_id)

    summarise.assert_not_awaited()
    notice = "[11 earlier messages of this session were dropped to stay within the context limit. No summary was added.]"
    assert messages[:3] == before[:2] + [{"role": "system", "content": notice}]
    assert messages[3:] == before[14:]  # the last 20, without the result whose call was dropped


@pytest.mark.asyncio
@pytest.mark.parametrize("engine", ENGINES, ids=lambda engine: engine.__name__)
@pytest.mark.parametrize("agent_row", [NOT_ISOLATED, None], ids=["row", "no row"])
async def test_other_agents_long_session_keeps_its_summary(engine, agent_row):
    before = _long_session()

    messages, summarise = await _compress(engine, _database(agent_row))

    assert summarise.await_args.kwargs["function_name"] == "memory_compression__compress_session"
    summary = "[CONVERSATION SUMMARY — earlier context compressed]\nEVERY AGENT'S ACTIVITY"
    assert messages == before[:2] + [{"role": "system", "content": summary}] + before[13:]


# ── The flag and the skills survive an edit ──────────────────────────────────

class _Column:
    """A column of the agent table in a query: ``column == value`` stands for the value."""

    def __init__(self, name):
        self.name = name

    def __eq__(self, value):
        return value

    __hash__ = None


class _AgentRow:
    """A row of aria_engine.agent_state; as a class, the columns a query names."""

    agent_id, skills, metadata_json = _Column("agent_id"), _Column("skills"), _Column("metadata_json")
    temperature = max_tokens = system_prompt = status = current_session_id = current_task = None
    consecutive_failures = pheromone_score = last_active_at = created_at = updated_at = None
    app_managed = False

    def __init__(self, **fields):
        vars(self).update(fields)


class _Query:
    """Stands for select(...): the columns asked for and the agent they are asked of."""

    def __init__(self, *columns):
        self.columns, self.agent_id = columns, None

    def where(self, agent_id):
        self.agent_id = agent_id
        return self

    def select_from(self, _table):
        return self


class _AgentTable:
    """aria_engine.agent_state as a dict, with the session methods the code under test uses."""

    def __init__(self):
        self.rows, self.commits = {}, 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, query):
        row = self.rows.get(query.agent_id)
        return SimpleNamespace(
            scalar_one_or_none=lambda: row,
            first=lambda: row and tuple(copy.deepcopy(getattr(row, c.name)) for c in query.columns),
            scalar=lambda: len(self.rows),
        )

    def add(self, row):
        self.rows[row.agent_id] = row

    async def commit(self):
        self.commits += 1

    async def refresh(self, _row):
        return None


@pytest.fixture
def agents(monkeypatch):
    """An empty agent table behind the sync, the update route and the engine's lookups."""
    import agents_sync
    import db.models as models
    import routers.agents_crud as agents_crud
    import sqlalchemy

    table = _AgentTable()

    async def _get_db():
        yield table

    monkeypatch.setattr(models, "EngineAgentState", _AgentRow)
    for module in (sqlalchemy, agents_sync, agents_crud):
        monkeypatch.setattr(module, "select", _Query)
    monkeypatch.setattr(agents_sync, "_find_agents_md", lambda: ROOT / "aria_mind" / "AGENTS.md")
    monkeypatch.setattr(agents_crud, "_get_db", _get_db)
    return table


@pytest.fixture(scope="module")
def registry():
    registry = ToolRegistry()
    registry.discover_from_manifests(ROOT / "aria_skills")
    return registry


async def _sync(agents):
    """Run the sync from aria_mind/AGENTS.md; return its entries by isolation."""
    import agents_sync

    await agents_sync.sync_agents_from_markdown(lambda: agents)
    declared = agents_sync._parse_agents_md((ROOT / "aria_mind" / "AGENTS.md").read_text(encoding="utf-8"))
    isolated = [a for a in declared if a["isolated"]]
    others = [a for a in declared if not a["isolated"]]
    assert isolated and others
    return isolated, others


async def _update(agent_id, **fields):
    from routers.agents_crud import AgentUpdate, update_agent_db

    return await update_agent_db(agent_id, AgentUpdate(**fields))


@pytest.mark.asyncio
async def test_the_engine_reads_isolation_as_agents_md_declares_it(agents):
    isolated, others = await _sync(agents)

    assert [await is_agent_isolated(agents, a["agent_id"]) for a in isolated] == [True] * len(isolated)
    assert [await is_agent_isolated(agents, a["agent_id"]) for a in others] == [False] * len(others)


@pytest.mark.asyncio
async def test_update_route_then_sync_keeps_the_isolated_flag_and_the_skills(agents):
    isolated, _ = await _sync(agents)

    for agent in isolated:
        row = agents.rows[agent["agent_id"]]
        # an ordinary edit: the form sends the skills as the wiring at API start lists them
        listed = [*ToolRegistry.ALLOWED_L0_SKILLS, *row.skills]
        answer = await _update(row.agent_id, display_name="Edited", skills=listed, metadata={"note": "edited"})
        assert row.app_managed and answer.metadata == {"note": "edited", "isolated": True}
        assert answer.skills == agent["skills"]

        await _sync(agents)

        assert row.metadata_json == {"note": "edited", "isolated": True}
        assert row.skills == agent["skills"]
        assert row.display_name == "Edited"  # the rest of an app-managed row is still skipped
        assert await is_agent_isolated(agents, row.agent_id) is True


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    lambda _row: {"metadata": {"isolated": False}},
    lambda _row: {"metadata": {"isolated": None, "note": "edited"}},
    lambda row: {"skills": [*row.skills, "another_skill"]},
    lambda row: {"skills": row.skills[1:]},
    lambda _row: {"skills": []},
    lambda _row: {"skills": None},
], ids=["flag off", "flag null", "skill added", "skill removed", "no skills", "skills null"])
async def test_update_route_refuses_to_change_the_isolation_of_an_isolated_agent(agents, change):
    isolated, _ = await _sync(agents)
    commits = agents.commits

    for agent in isolated:
        row = agents.rows[agent["agent_id"]]
        stored = copy.deepcopy(vars(row))
        with pytest.raises(HTTPException) as refused:
            await _update(row.agent_id, display_name="Edited", **change(row))

        assert refused.value.status_code == 409 and "AGENTS.md" in refused.value.detail
        assert vars(row) == stored and agents.commits == commits  # nothing was saved


@pytest.mark.asyncio
async def test_update_route_does_not_make_another_agent_isolated(agents):
    _, others = await _sync(agents)
    row = agents.rows[others[0]["agent_id"]]

    with pytest.raises(HTTPException) as refused:
        await _update(row.agent_id, metadata={"isolated": True})
    assert refused.value.status_code == 409

    await _update(row.agent_id, skills=["one_skill"], metadata={"note": "edited", "isolated": False})
    assert (row.skills, row.metadata_json, row.app_managed) == (["one_skill"], {"note": "edited"}, True)


@pytest.mark.asyncio
async def test_sync_writes_the_flag_and_the_skills_of_an_isolated_agent_on_an_app_managed_row(agents):
    isolated, others = await _sync(agents)
    for agent in isolated + others[:1]:  # rows as an edit could have left them before this rule
        row = agents.rows[agent["agent_id"]]
        row.app_managed, row.display_name = True, "Edited"
        row.metadata_json, row.skills = {"note": "edited"}, ["another_skill"]

    await _sync(agents)

    for agent in isolated:
        row = agents.rows[agent["agent_id"]]
        assert row.metadata_json == {"note": "edited", "isolated": True}
        assert row.skills == agent["skills"] and row.display_name == "Edited"
    other = agents.rows[others[0]["agent_id"]]  # not isolated: skipped whole, as before
    assert (other.metadata_json, other.skills, other.display_name) == ({"note": "edited"}, ["another_skill"], "Edited")


# ── What the isolated agent can call ─────────────────────────────────────────

def _tool_names(registry, skills):
    return sorted(tool["function"]["name"] for tool in registry.get_tools_for_llm(filter_skills=skills))


def _exclusive_skills(registry):
    exclusive = {name for name, manifest in registry._manifests.items() if manifest.get("exclusive") is True}
    assert exclusive
    return exclusive


@pytest.mark.asyncio
async def test_isolated_agent_holds_the_same_tools_after_an_update_and_a_sync(agents, registry):
    isolated, others = await _sync(agents)
    wired = registry.build_agent_skill_map([  # the wiring at API start, which this rule leaves alone
        {"agent_id": a["agent_id"], "focus_type": a["focus_type"], "skills": a["skills"], "isolated": a["isolated"]}
        for a in isolated + others
    ])

    async def held(agent_id):
        return _tool_names(registry, await registry.get_allowed_skills(agents, agent_id))

    for agent in isolated:
        row = agents.rows[agent["agent_id"]]
        before = _tool_names(registry, wired[row.agent_id])
        assert before and await held(row.agent_id) == before

        await _update(row.agent_id, display_name="Edited", skills=list(row.skills), metadata={})
        await _sync(agents)

        assert await held(row.agent_id) == before


@pytest.mark.asyncio
async def test_only_a_session_without_an_agent_holds_an_exclusive_skill_without_a_row(agents, registry):
    exclusive = _exclusive_skills(registry)
    unfiltered = {registry._tools[name].skill_name for name in _tool_names(registry, None)}

    assert exclusive <= unfiltered  # no agent: every tool, so such a session counts as isolated
    assert not exclusive & set(await registry.get_allowed_skills(agents, "an-agent-without-a-row"))
