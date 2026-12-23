"""A delegated session's tool loop is bounded by the budget carried in its metadata.

A turn that the engine ends at that budget says so in its response (S-167).
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import aria_engine.chat_engine as chat_engine
from aria_engine.chat_engine import ChatEngine
from aria_engine.exceptions import is_allowance_refusal_tool_result
from aria_engine.llm_gateway import LLMResponse
from aria_engine.tool_registry import ToolResult
from aria_engine.turn_outcome import TURN_CUT


def _budget(metadata):
    engine = ChatEngine.__new__(ChatEngine)
    return engine._turn_budget(SimpleNamespace(metadata_json=metadata))


def test_ordinary_sessions_keep_the_engine_limit():
    assert _budget({}) == (ChatEngine.MAX_TOOL_ITERATIONS, None)
    assert _budget(None) == (ChatEngine.MAX_TOOL_ITERATIONS, None)
    assert _budget({"tool_budget": "lots"}) == (ChatEngine.MAX_TOOL_ITERATIONS, None)


def test_delegated_budget_only_ever_lowers_the_limit():
    before = time.monotonic()
    iterations, deadline = _budget({"tool_budget": {"max_iterations": 10, "max_seconds": 150}})
    assert iterations == 10
    assert before + 149 < deadline < time.monotonic() + 151

    raised, _ = _budget({"tool_budget": {"max_iterations": 5000}})
    assert raised == ChatEngine.MAX_TOOL_ITERATIONS


# ── How the turn ended reaches the response (S-167) ───────────────────────────

class _Db:
    """A small stateful store for the durable input, origin, and completion of one turn."""

    def __init__(self, session):
        self._session = session
        self._messages = getattr(session, "_durable_messages", {})
        self._origins = getattr(session, "_durable_origins", {})
        self._completions = getattr(session, "_durable_completions", {})
        session._durable_messages = self._messages
        session._durable_origins = self._origins
        session._durable_completions = self._completions
        self._added = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement):
        from db.models import EngineChatMessage, EngineChatSession, EngineChatTurnOrigin

        descriptions = getattr(statement, "column_descriptions", ())
        if not descriptions:
            return _Result()
        description = descriptions[0]
        entity = description.get("entity")
        name = description.get("name")
        if entity is EngineChatSession:
            return _Result(self._session, [self._session])
        if entity is EngineChatMessage and name == "EngineChatMessage":
            message_id = next(
                (value for value in self._messages.values() if value.role == "user"),
                None,
            )
            return _Result(message_id)
        if entity is EngineChatTurnOrigin and name == "EngineChatTurnOrigin":
            origin = next(iter(self._origins.values()), None)
            return _Result(origin)
        return _Result()

    async def scalar(self, statement):
        if "SHOW transaction_isolation" in str(statement):
            return "read committed"
        from db.models import EngineChatTurnCompletion

        descriptions = getattr(statement, "column_descriptions", ())
        if not descriptions:
            return None
        description = descriptions[0]
        if description.get("entity") is EngineChatTurnCompletion:
            completion = next(iter(self._completions.values()), None)
            return completion.turn_id if completion is not None else None
        return None

    def add(self, row):
        from db.models import EngineChatMessage, EngineChatTurnCompletion, EngineChatTurnOrigin

        self._added.append(row)
        if isinstance(row, EngineChatMessage):
            self._messages[row.id] = row
        elif isinstance(row, EngineChatTurnOrigin):
            self._origins[(row.session_id, row.turn_id)] = row
        elif isinstance(row, EngineChatTurnCompletion):
            self._completions[(row.session_id, row.turn_id)] = row

    async def flush(self):
        return None

    async def commit(self):
        return None

    async def rollback(self):
        return None


def _capture_messages(monkeypatch, stored):
    original_add = _Db.add

    def record_messages(db, row):
        original_add(db, row)
        from db.models import EngineChatMessage

        if isinstance(row, EngineChatMessage):
            stored.append(row)

    monkeypatch.setattr(_Db, "add", record_messages)


class _Result:
    def __init__(self, value=None, scalar_rows=()):
        self._value = value
        self._scalar_rows = list(scalar_rows)

    def scalar_one_or_none(self):
        return self._value

    def scalar_one(self):
        if self._value is None:
            raise AssertionError("Expected exactly one row in the test store.")
        return self._value

    def scalars(self):
        return SimpleNamespace(all=lambda: self._scalar_rows)

def _calls_a_tool(text, name="notes__read"):
    call = {"id": f"call-{uuid.uuid4().hex[:8]}", "type": "function", "function": {"name": name, "arguments": "{}"}}
    return LLMResponse(content=text, tool_calls=[call], finish_reason="tool_calls")


@pytest.fixture
def turn(monkeypatch):
    """Run one turn of the real tool loop with a scripted model; return the response and the requests made."""
    # Other test modules leave MagicMock stubs of the ``db`` package: the loop needs the real models.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")

    async def _no_telemetry(*_args, **_kwargs):
        return None

    monkeypatch.setattr(chat_engine, "log_model_usage", _no_telemetry, raising=False)  # the gateway records usage since S-166
    monkeypatch.setattr(chat_engine, "log_skill_invocation", _no_telemetry)

    def _run(replies, budget, tool_seconds=0.0, tool_result=None, executions=None, asked=None):
        requests = []

        async def _complete(**kwargs):
            requests.append(kwargs["tools"])
            if asked is not None:
                asked.append(list(kwargs["messages"]))
            return replies.pop(0)

        async def _execute(tool_call_id, function_name, arguments):
            await asyncio.sleep(tool_seconds)
            if executions is not None:
                executions.append(function_name)
            return ToolResult(tool_call_id=tool_call_id, name=function_name,
                              content=tool_result or "{}", success=tool_result is None)

        async def _allowed(_db, _agent_id):
            return ["notes", "agent_manager"]

        session_id = uuid.uuid4()
        session = SimpleNamespace(
            id=session_id, active_turns={}, session_type="interactive",
            status="active", ended_at=None, model="test-model", temperature=0.2, max_tokens=256,
            agent_id="creator", title="t", message_count=0, total_tokens=0, total_cost=0.0,
            metadata_json={"tool_budget": budget},
        )
        engine = ChatEngine.__new__(ChatEngine)
        engine.config = SimpleNamespace(default_model="test-model")
        engine.gateway = SimpleNamespace(estimate_tokens_for_messages=lambda model, messages: 1, complete=_complete)
        engine.tools = SimpleNamespace(
            get_allowed_skills=_allowed, get_tools_for_llm=lambda filter_skills=None: [{"type": "function"}],
            execute=_execute,
        )
        engine._db_factory = lambda: _Db(session)
        engine._protector = None
        engine._roundtable = engine._swarm = engine._escalation_router = None
        engine._get_model_token_limits = lambda model: (10**6, 10**6)

        async def _turn():
            response = await engine.send_message(
                session_id, "TASK", context_messages=[{"role": "user", "content": "TASK"}],
            )
            await asyncio.sleep(0)  # let the fire-and-forget telemetry tasks run
            return response

        return asyncio.run(_turn()), requests

    return _run


def test_a_turn_cut_at_the_iteration_limit_says_so_even_with_text_in_its_last_answer(turn):
    replies = [_calls_a_tool("Read the first file."), _calls_a_tool("Read the second file.")]

    response, requests = turn(replies, {"max_iterations": 2, "max_seconds": 150})

    assert (response.finish_reason, response.iterations) == (TURN_CUT, 2)
    assert response.content == "Read the second file."  # its last text, in full
    assert len(requests) == 2 and len(response.tool_calls) == 2  # no model request is added to say so


def test_a_turn_cut_at_the_time_limit_says_so(turn):
    replies = [_calls_a_tool("Read the first file."), _calls_a_tool("never asked")]

    response, requests = turn(replies, {"max_iterations": 10, "max_seconds": 0.25}, tool_seconds=0.3)

    assert (response.finish_reason, response.iterations) == (TURN_CUT, 1)
    assert response.content == "Read the first file." and len(requests) == 1


def test_a_cut_turn_that_closes_with_a_summary_is_still_reported_as_cut(turn):
    replies = [_calls_a_tool(""), LLMResponse(content="Nothing is written yet.", finish_reason="stop")]

    response, requests = turn(replies, {"max_iterations": 1, "max_seconds": 150})

    assert (response.finish_reason, response.iterations) == (TURN_CUT, 1)
    assert response.content == "Nothing is written yet."
    assert requests[1] is None  # the closing summary of today: one request, without tools


def test_a_turn_the_model_ended_keeps_the_models_own_finish_reason(turn):
    replies = [_calls_a_tool("Read the file."), LLMResponse(content="Saved research/x.md.", finish_reason="stop")]

    response, requests = turn(replies, {"max_iterations": 2, "max_seconds": 150})

    assert (response.finish_reason, response.iterations) == ("stop", 1)
    assert response.content == "Saved research/x.md." and len(requests) == 2


@pytest.mark.parametrize("reason", ["stop", "length", "", None])
def test_final_message_records_its_user_message_and_available_finish_reason(turn, monkeypatch, reason):
    stored, commits = [], []
    _capture_messages(monkeypatch, stored)

    async def commit(db):
        commits.append(list(db._messages.values()))

    monkeypatch.setattr(_Db, "commit", commit)
    response, _ = turn([LLMResponse(content="Answer", finish_reason=reason)], {})

    user, final = stored
    assert user.role == "user" and final.role == "assistant"
    assert str(final.id) == response.message_id
    assert final.session_id == user.session_id
    assert final.metadata_json["turn_completion"] == {
        "user_message_id": str(user.id),
        **({"finish_reason": reason} if reason else {}),
    }
    assert commits[0] == [user]
    assert commits[-1] == [user, final]


def test_commit_failure_does_not_return_a_completed_turn(turn, monkeypatch):
    async def commit(_self):
        raise RuntimeError("commit failed")

    monkeypatch.setattr(_Db, "commit", commit)
    with pytest.raises(RuntimeError, match="commit failed"):
        turn([LLMResponse(content="Answer", finish_reason="stop")], {})


def test_cut_completion_records_cut_not_the_closing_summary_stop(turn, monkeypatch):
    stored = []
    _capture_messages(monkeypatch, stored)
    replies = [_calls_a_tool(""), LLMResponse(content="Summary", finish_reason="stop")]

    response, _ = turn(replies, {"max_iterations": 1})

    assistants = [row for row in stored if row.role == "assistant"]
    user = next(row for row in stored if row.role == "user")
    assert len(assistants) == 2
    assert "turn_completion" not in (assistants[0].metadata_json or {})
    assert assistants[-1].metadata_json["turn_completion"] == {
        "user_message_id": str(user.id), "finish_reason": TURN_CUT,
    }
    assert response.finish_reason == TURN_CUT


@pytest.mark.parametrize("error_code, expected_calls", [("allowance_refused", 5), ("other", 1)])
def test_delegation_refusal_does_not_trigger_failure_circuits(turn, error_code, expected_calls):
    name = "agent_manager__send_to_agent"
    payload = json.dumps({"success": False, "data": {"error_code": error_code}, "error": "task send failed"})
    executions = []
    replies = [_calls_a_tool("", name) for _ in range(5)] + [LLMResponse(content="Done.", finish_reason="stop")]
    response, _ = turn(replies, {"max_iterations": 8}, tool_result=payload, executions=executions)
    assert len(executions) == expected_calls
    assert response.content == "Done."


@pytest.mark.parametrize("content", [
    "not json", "[]", '{"success": false, "data": null}',
    '{"success": true, "data": {"error_code": "allowance_refused"}}',
    '{"success": false, "error": "allowance_refused"}',
])
def test_unstructured_results_are_not_allowance_refusals(content):
    assert not is_allowance_refusal_tool_result(content)


@pytest.mark.parametrize("last_thinking", ["C", None])
def test_non_streamed_turn_preserves_each_reasoning_step_and_its_tool_boundary(turn, monkeypatch, last_thinking):
    stored = []
    _capture_messages(monkeypatch, stored)
    first, second = _calls_a_tool("Checking."), _calls_a_tool("Checking again.")
    first.thinking, second.thinking = "A🌟", "B"
    response, requests = turn([
        first, second, LLMResponse(content="Finished.", thinking=last_thinking, finish_reason="stop"),
    ], {})

    final_row = [row for row in stored if row.role == "assistant"][-1]
    assert response.thinking == final_row.thinking == "A🌟B" + (last_thinking or "")
    assert final_row.metadata_json["activity_steps"] == [
        {"end": 2, "first_call": 0},
        {"end": 3, "first_call": 1},
        {"end": 3 + len(last_thinking or ""), "first_call": 2},
    ]
    assert len(requests) == 3 and len(final_row.tool_calls) == 2
    assert final_row.content == "Finished."


def test_tool_only_steps_have_boundaries_but_a_plain_answer_needs_none(turn, monkeypatch):
    stored = []
    _capture_messages(monkeypatch, stored)
    turn([_calls_a_tool("Checking."), LLMResponse(content="Finished.", finish_reason="stop")], {})
    final_row = [row for row in stored if row.role == "assistant"][-1]
    assert final_row.thinking is None
    assert final_row.metadata_json["activity_steps"] == [
        {"end": 0, "first_call": 0}, {"end": 0, "first_call": 1},
    ]

    stored.clear()
    turn([LLMResponse(content="Hello.", finish_reason="stop")], {})
    final_row = [row for row in stored if row.role == "assistant"][-1]
    assert "activity_steps" not in final_row.metadata_json
