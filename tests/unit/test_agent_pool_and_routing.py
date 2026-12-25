"""The engine's agent pool and router: what a restart keeps, what is counted together, what a keyword finds."""
from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from aria_engine import agent_pool, routing
from aria_engine.agent_pool import MAX_CONCURRENT_AGENTS, AgentPool, EngineAgent
from aria_engine.exceptions import EngineError
from aria_engine.routing import EngineRouter


class _Database:
    """aria_engine.agent_state as far as the pool and the router touch it; reads the real statements."""

    def __init__(self, scores=None, others=0):
        self.scores, self.others, self.inserted, self.updates = dict(scores or {}), others, [], []
        self.advisory = asyncio.Lock()

    def begin(self):
        return _Transaction(self)


class _Transaction:
    def __init__(self, database):
        self.database, self.holds_lock, self.pending = database, False, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, kind, *_):
        if kind is None:
            self.database.inserted += self.pending
        if self.holds_lock:
            self.database.advisory.release()
        return False

    async def execute(self, statement):
        from sqlalchemy.dialects import postgresql

        compiled = statement.compile(dialect=postgresql.dialect())
        sql, values = str(compiled), compiled.params
        await asyncio.sleep(0)
        if "pg_advisory_xact_lock" in sql:
            await self.database.advisory.acquire()
            self.holds_lock = True
        elif sql.startswith("INSERT"):
            self.pending.append(values["agent_id"])
        elif sql.startswith("UPDATE"):
            self.database.updates.append(values)
            if "pheromone_score" in values:
                self.database.scores[values["agent_id_1"]] = values["pheromone_score"]
        elif "count(" in sql:
            count = self.database.others + len(self.database.inserted)
            return SimpleNamespace(scalar_one=lambda: count)
        else:
            stored = self.database.scores.get(values["agent_id_1"])
            return SimpleNamespace(scalar_one_or_none=lambda: stored)


@pytest.fixture(autouse=True)
def _real_models(monkeypatch):
    """The real ORM: the unit tests stand on a stand-in for `db`."""
    for name in [name for name in sys.modules if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock)]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    from db.models import EngineAgentState

    for module in (agent_pool, routing):
        monkeypatch.setattr(module, "EngineAgentState", EngineAgentState)


# ── The router ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_the_first_result_after_a_restart_is_blended_into_the_stored_score():
    database = _Database({"analyst": 0.9})
    router = EngineRouter(database)

    first = await router.update_scores("analyst", success=False, duration_ms=30_000)
    second = await router.update_scores("analyst", success=False, duration_ms=30_000)

    assert 0.8 < first < 0.9 and second < first
    assert database.scores["analyst"] == round(second, 3)
    assert len(router._records["analyst"]) == 2  # what stands for the history is not counted as a result


@pytest.mark.asyncio
@pytest.mark.parametrize("scores", [{}, {"analyst": 0.5}])
async def test_an_agent_without_history_starts_with_its_first_result(scores):
    router = EngineRouter(_Database(scores))
    assert await router.update_scores("analyst", success=True, duration_ms=0) == pytest.approx(0.95)


@pytest.mark.asyncio
async def test_a_stored_score_of_zero_is_a_history():
    router = EngineRouter(_Database({"analyst": 0}))
    assert await router.update_scores("analyst", success=True, duration_ms=0) < 0.1


@pytest.mark.asyncio
async def test_the_tokens_of_an_answer_lower_its_score():
    router = EngineRouter(_Database())
    small = await router.update_scores("small", success=True, duration_ms=0, tokens=1000)
    large = await router.update_scores("large", success=True, duration_ms=0, tokens=100_000)
    assert (small, large) == pytest.approx((0.995, 0.9))


@pytest.mark.parametrize("focus, message", [
    ("devops", "a social decision"), ("data", "edit the html"), ("creative", "start the party"),
    ("devops", "a walk in the city"),
])
def test_a_keyword_is_not_found_inside_another_word(focus, message):
    assert routing.compute_specialty_match(message, focus) == 0.1


@pytest.mark.parametrize("focus, message", [
    ("devops", "fix the CI/CD"), ("data", "ML analysis"), ("data", "which statistics"), ("rpg_master", "two NPCs"),
])
def test_a_keyword_is_found_as_a_word_and_as_the_beginning_of_one(focus, message):
    assert routing.compute_specialty_match(message, focus) >= 0.6


@pytest.mark.asyncio
async def test_the_patterns_of_the_database_are_laid_over_the_fallback(monkeypatch):
    rows = [SimpleNamespace(focus_id="teacher", expertise_keywords=["teach", " "]),
            SimpleNamespace(focus_id="social", expertise_keywords=["fediverse"]),
            SimpleNamespace(focus_id="data", expertise_keywords=[])]
    connection = MagicMock()
    connection.__aenter__ = AsyncMock(return_value=connection)
    connection.__aexit__ = AsyncMock(return_value=False)
    connection.execute = AsyncMock(return_value=SimpleNamespace(all=lambda: rows))
    monkeypatch.setattr(routing, "SPECIALTY_PATTERNS", routing.SPECIALTY_PATTERNS)

    assert await EngineRouter(SimpleNamespace(begin=lambda: connection)).initialize_patterns() == 2

    match = routing.compute_specialty_match
    assert match("teaching", "teacher") == 0.6 and match("on the fediverse", "social") == 0.6
    assert match("a tweet", "social") == 0.1
    assert match("a metric", "data") == 0.6 and match("a portfolio", "trader") == 0.6


# ── The pool ─────────────────────────────────────────────────────────────────

def _pool(database):
    return AgentPool(SimpleNamespace(default_model="m"), database)


async def _spawned(*calls):
    done = await asyncio.gather(*calls, return_exceptions=True)
    assert all(isinstance(item, (EngineAgent, EngineError)) for item in done), done
    return sum(isinstance(item, EngineAgent) for item in done)


@pytest.mark.asyncio
async def test_two_processes_do_not_pass_the_ceiling_of_a_type_together():
    database = _Database(others=agent_pool.MAX_SUB_AGENTS_PER_TYPE["sub-aria"] - 1)
    one, other = _pool(database), _pool(database)

    assert await _spawned(one.spawn_agent("sub-aria-1"), other.spawn_agent("sub-aria-2")) == 1
    assert len(database.inserted) == 1


@pytest.mark.asyncio
async def test_the_last_place_of_a_pool_is_given_once():
    pool = _pool(_Database())
    pool._agents = {str(n): EngineAgent(agent_id=str(n)) for n in range(MAX_CONCURRENT_AGENTS - 1)}

    assert await _spawned(pool.spawn_agent("a"), pool.spawn_agent("b")) == 1
    assert len(pool._agents) == MAX_CONCURRENT_AGENTS


def _row(**fields):
    return SimpleNamespace(**{**dict.fromkeys((
        "display_name", "agent_type", "parent_agent_id", "fallback_model", "temperature", "max_tokens", "system_prompt",
        "focus_type", "status", "enabled", "skills", "capabilities", "timeout_seconds", "rate_limit", "current_session_id",
        "pheromone_score", "consecutive_failures", "last_active_at", "metadata_json")), "model": "m", **fields})


@pytest.mark.asyncio
async def test_a_stored_zero_stays_zero_where_it_means_something(monkeypatch):
    rows = [_row(agent_id="exact", temperature=0.0, pheromone_score=0), _row(agent_id="unset")]
    session = MagicMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    session.execute = AsyncMock(return_value=SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows)))
    monkeypatch.setitem(sys.modules, "sqlalchemy.ext.asyncio", SimpleNamespace(AsyncSession=lambda _engine: session))
    monkeypatch.setattr("aria_agents.scoring.get_performance_tracker", MagicMock())
    pool = _pool(None)

    await pool.load_agents()

    exact, unset = pool.get_agent("exact"), pool.get_agent("unset")
    assert (exact.temperature, exact.pheromone_score) == (0.0, 0.0)
    assert (unset.temperature, unset.pheromone_score, unset.max_tokens, unset.timeout_seconds) == (0.7, 0.5, 4096, 600)


@pytest.mark.asyncio
async def test_an_answer_does_not_write_the_score_of_the_last_load_back():
    database = _Database({"analyst": 0.9})
    pool = _pool(database)
    agent = pool._agents["analyst"] = EngineAgent(agent_id="analyst", model="m", pheromone_score=0.2)
    agent._llm_gateway = SimpleNamespace(complete=AsyncMock(return_value=MagicMock(content="ok")))

    await pool.process_with_agent("analyst", "hello")

    assert database.updates and database.scores == {"analyst": 0.9}


@pytest.mark.asyncio
async def test_the_context_of_an_agent_does_not_grow_without_end():
    agent = EngineAgent(agent_id="analyst", model="m")
    agent._llm_gateway = SimpleNamespace(complete=AsyncMock(return_value=MagicMock(content="ok")))

    for number in range(agent_pool.MAX_CONTEXT_MESSAGES):
        await agent.process(f"message {number}")

    assert len(agent._context) == agent_pool.MAX_CONTEXT_MESSAGES
    assert agent._context[-2:] == [
        {"role": "user", "content": f"message {number}"}, {"role": "assistant", "content": "ok"}]
    assert len(agent._llm_gateway.complete.await_args.kwargs["messages"]) == agent_pool.MAX_CONTEXT_MESSAGES


@pytest.mark.asyncio
async def test_the_default_synthesizer_of_a_roundtable_is_the_orchestrator():
    """"main" is its old name and no agent holds it: every synthesis by default ended in the list of turns."""
    pool = _pool(_Database())
    asked = AsyncMock(return_value={"content": "the synthesis"})
    for agent_id, parent in (("helper", "top"), ("top", None)):
        agent = EngineAgent(agent_id=agent_id, parent_agent_id=parent)
        agent.process = asked if agent_id == "top" else AsyncMock(side_effect=AssertionError)
        pool._agents[agent_id] = agent
    pool._persist_agent_state = AsyncMock()
    assert (await pool.process_with_agent("main", "synthesize"))["content"] == "the synthesis"
    with pytest.raises(EngineError, match="not found"):
        await pool.process_with_agent("nobody", "hello")


@pytest.mark.asyncio
@pytest.mark.parametrize("change, edited", [({"temperature": 0.0}, True), ({"focus_type": "data"}, False)])
async def test_an_edit_in_the_app_is_kept_at_the_next_start_and_a_focus_she_changes_is_no_edit(change, edited):
    database = _Database()
    pool = _pool(database)
    agent = pool._agents["analyst"] = EngineAgent(agent_id="analyst", model="m")
    agent.load_focus_profile = AsyncMock()

    await pool.update_agent_config("analyst", **change)

    assert ("app_managed" in database.updates[0]) is edited
    assert {name: agent.get_summary()[name] for name in change} == change


# ── A chat with an agent ─────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("own, asked, got", [
    ({"model": "litellm/other", "temperature": 0.0, "max_tokens": 900}, {}, ("other", 0.0, 900)),
    ({"model": "litellm/other", "temperature": 0.0, "max_tokens": 900},
     {"model": "main", "temperature": 0.4, "max_tokens": 50}, ("main", 0.4, 50)),
    ({"model": "litellm/off", "temperature": 0.2, "max_tokens": 900}, {}, ("main", 0.2, 900)),
    ({"model": "litellm/gone", "temperature": 0.2, "max_tokens": 900}, {}, ("main", 0.2, 900)),
    (None, {}, ("main", 0.7, 4096)),
])
async def test_a_chat_uses_what_the_agents_page_says_unless_it_names_something_else(monkeypatch, own, asked, got):
    from aria_engine.chat_engine import ChatEngine

    entries = {"litellm/other": {"model": "x"}, "litellm/off": {"model": "x", "enabled": False}}
    monkeypatch.setattr("aria_models.loader.get_model_entry", entries.get)
    monkeypatch.setattr("aria_models.loader.normalize_model_id", lambda model: model.split("/")[-1])
    db = MagicMock(commit=AsyncMock(), refresh=AsyncMock(), get=AsyncMock(return_value=own and SimpleNamespace(**own)))
    db.__aenter__, db.__aexit__ = AsyncMock(return_value=db), AsyncMock(return_value=False)
    engine = object.__new__(ChatEngine)
    engine.config = SimpleNamespace(default_model="main", default_temperature=0.7, default_max_tokens=4096)
    engine._db_factory, engine._session_to_dict = lambda: db, lambda session: session

    session = await engine.create_session("analyst", **asked)

    assert (session.model, session.temperature, session.max_tokens) == got
