"""S-102: activity boundaries and corrected answer of a streamed chat turn.

Drives the real ``StreamManager._handle_message`` with a scripted gateway,
tool registry, database and WebSocket — no model, network or database.
"""
import asyncio
import json
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest


@pytest.fixture
def streaming(monkeypatch):
    # Other test modules leave MagicMock stubs for these packages in sys.modules.
    for name in list(sys.modules):
        if name.split(".")[0] in {"db", "aria_engine"} and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    import aria_engine.streaming as module

    async def _no_telemetry(*args, **kwargs):
        return None

    monkeypatch.setattr(module, "log_model_usage", _no_telemetry)
    monkeypatch.setattr(module, "log_skill_invocation", _no_telemetry)
    return module


def _llm_response(**fields):
    from aria_engine.llm_gateway import LLMResponse

    return LLMResponse(**fields)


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


class _FakeDb:
    """One stateful fake for every transaction in the durable streamed turn."""

    def __init__(self, session):
        if not hasattr(session, "id"):
            session.id = uuid.uuid4()
        if not isinstance(getattr(session, "active_turns", None), dict):
            session.active_turns = {}
        self._session = session
        self.added = []
        self.statements = []
        self.operations = []
        self._messages = {}
        self._origins = {}
        self._completions = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement):
        from db.models import EngineChatMessage, EngineChatSession, EngineChatTurnOrigin

        self.statements.append(statement)
        self.operations.append(("execute", statement))
        descriptions = getattr(statement, "column_descriptions", ())
        if not descriptions:
            return _Result()
        description = descriptions[0]
        entity = description.get("entity")
        name = description.get("name")
        if entity is EngineChatSession:
            return _Result(self._session, [self._session])
        if entity is EngineChatMessage and name == "EngineChatMessage":
            message = next(
                (value for value in self._messages.values() if value.role == "user"),
                None,
            )
            return _Result(message)
        if entity is EngineChatTurnOrigin and name == "EngineChatTurnOrigin":
            return _Result(next(iter(self._origins.values()), None))
        return _Result()

    async def scalar(self, statement):
        self.operations.append(("scalar", statement))
        if "SHOW transaction_isolation" in str(statement):
            return "read committed"
        from db.models import EngineChatSession, EngineChatTurnCompletion

        descriptions = getattr(statement, "column_descriptions", ())
        if not descriptions:
            return None
        description = descriptions[0]
        if description.get("entity") is EngineChatSession:
            return self._session.id
        if description.get("entity") is EngineChatTurnCompletion:
            completion = next(iter(self._completions.values()), None)
            return completion.turn_id if completion is not None else None
        return None

    def add(self, row):
        from db.models import EngineChatMessage, EngineChatTurnCompletion, EngineChatTurnOrigin

        self.added.append(row)
        self.operations.append(("add", row))
        if isinstance(row, EngineChatMessage):
            self._messages[row.id] = row
        elif isinstance(row, EngineChatTurnOrigin):
            self._origins[(row.session_id, row.turn_id)] = row
        elif isinstance(row, EngineChatTurnCompletion):
            self._completions[(row.session_id, row.turn_id)] = row

    async def flush(self):
        return None

    async def commit(self):
        self.operations.append(("commit", None))
        return None


class _FakeGateway:
    def __init__(self, streams, completions=()):
        self._streams = list(streams)
        self._completions = list(completions)

    def estimate_tokens_for_messages(self, model, messages):
        return 1

    def estimate_tokens_for_text(self, model, text):
        return len(text)

    async def stream(self, **_kwargs):
        for item in self._streams.pop(0):
            if isinstance(item, Exception):
                raise item
            yield item

    async def complete(self, **_kwargs):
        return self._completions.pop(0)


def _run_turn(
    streaming, streams, completions=(), repair_enabled=True, tool_result=None,
    executions=None, dbs=None,
):
    """Run one turn; return (WebSocket events, final assistant row)."""
    from starlette.websockets import WebSocketState

    session_id = uuid.uuid4()
    session = SimpleNamespace(
        id=session_id, active_turns={}, session_type="interactive",
        metadata_json={}, privacy_mode="normal",
        status="active", ended_at=None, model="test-model", temperature=0.2,
        max_tokens=256, agent_id=None, title="t", message_count=0,
        total_tokens=0, total_cost=0,
    )
    db = _FakeDb(session)
    if dbs is not None:
        dbs.append(db)

    async def _execute(tool_call_id, function_name, arguments):
        if executions is not None:
            executions.append(function_name)
        return streaming.ToolResult(
            tool_call_id=tool_call_id,
            name=function_name,
            content=tool_result or json.dumps({"tool": function_name}),
            success=tool_result is None and function_name != "y",
        )

    manager = streaming.StreamManager.__new__(streaming.StreamManager)
    manager.config = SimpleNamespace(
        default_model="test-model", streaming_promised_action_repair=repair_enabled,
    )
    manager.gateway = _FakeGateway(streams, completions)
    manager.tools = SimpleNamespace(get_tools_for_llm=lambda filter_skills=None: [], execute=_execute)
    manager._db_factory = lambda: db
    manager._repair_stats = {"triggered": 0, "succeeded": 0, "skipped_disabled": 0}
    manager._build_context = AsyncMock(return_value=[{"role": "user", "content": "hi"}])
    manager._get_model_token_limits = lambda model: (10**6, 10**6)

    events = []

    async def _send_text(payload):
        events.append(json.loads(payload))

    websocket = SimpleNamespace(client_state=WebSocketState.CONNECTED, send_text=_send_text)
    asyncio.run(manager._handle_message(websocket, str(session_id), "hi", enable_thinking=True))

    final_row = [row for row in db.added if getattr(row, "role", None) == "assistant"][-1]
    return events, final_row


def _tool_delta(streaming, index, name, arguments="{}", call_id=None):
    return streaming.StreamChunk(
        tool_call_delta={"index": index, "id": call_id, "function": {"name": name, "arguments": arguments}},
    )


@pytest.mark.parametrize("error_code, expected_calls", [("allowance_refused", 5), ("other", 1)])
def test_streamed_delegation_refusal_does_not_trigger_failure_circuits(streaming, error_code, expected_calls):
    chunk = streaming.StreamChunk
    name = "agent_manager__send_to_agent"
    streams = [
        [_tool_delta(streaming, 0, name, call_id=f"call_{i}"), chunk(finish_reason="tool_calls")]
        for i in range(5)
    ] + [[chunk(content="Done."), chunk(finish_reason="stop")]]
    payload = json.dumps({"success": False, "data": {"error_code": error_code}, "error": "task send failed"})
    executions = []
    _, row = _run_turn(streaming, streams, tool_result=payload, executions=executions)
    assert len(executions) == expected_calls
    assert row.content == "Done."


def test_activity_steps_mark_where_each_iteration_reasoning_and_tools_begin(streaming):
    chunk = streaming.StreamChunk
    events, final_row = _run_turn(streaming, [
        [
            chunk(thinking="a"), chunk(thinking="🌟"),
            chunk(content="Let me look at both sources before answering."),
            _tool_delta(streaming, 0, "x", call_id="call_x"),
            _tool_delta(streaming, 1, "y", call_id="call_y"),
            chunk(finish_reason="tool_calls"),
        ],
        [chunk(thinking="B"), chunk(content="OK"), chunk(finish_reason="stop")],
    ])

    assert final_row.metadata_json["activity_steps"] == [
        {"end": 2, "first_call": 0},
        {"end": 3, "first_call": 2},
    ]
    assert final_row.thinking == "a🌟B"
    assert final_row.content == "OK"
    assert [tc["id"] for tc in final_row.tool_calls] == ["call_x", "call_y"]
    assert [r["success"] for r in final_row.tool_results] == [True, False]
    assert [t["id"] for t in final_row.metadata_json["exec_trace"]["tools"]] == ["call_x", "call_y"]

    shown = [e["type"] for e in events if e["type"] != "iteration_end"]
    assert shown == [
        "stream_start", "iteration_start", "thinking", "thinking", "content",
        "tool_call", "tool_result", "tool_call", "tool_result",
        "iteration_start", "thinking", "content", "stream_end",
    ]
    # The last iteration streamed exactly the stored answer: nothing to correct.
    assert events[-1]["corrected_content"] is None


def test_activity_plain_answer_stores_no_boundaries(streaming):
    chunk = streaming.StreamChunk
    events, final_row = _run_turn(streaming, [[chunk(content="Hello"), chunk(finish_reason="stop")]])

    assert "activity_steps" not in final_row.metadata_json
    assert events[-1]["corrected_content"] is None


@pytest.mark.parametrize("context_fits", [True, False])
def test_attachment_turn_reaches_stream_with_strict_model_or_fails_explicitly(
    streaming, monkeypatch, tmp_path, context_fits,
):
    from starlette.websockets import WebSocketState
    from aria_engine import chat_attachments as files

    root = tmp_path / "aria_memories"
    root.mkdir()
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(root))
    sid = str(uuid.uuid4())
    item = files.store(sid, "picture.png", b"picture", {"mime": "image/png", "text": ""})
    meta = files.load(sid, item["id"])
    monkeypatch.setattr(files, "prepare_for_send", AsyncMock(return_value=[meta]))
    session = SimpleNamespace(
        id=uuid.UUID(sid), active_turns={},
        status="active", ended_at=None, model="test-model", temperature=0.2,
        max_tokens=256, agent_id=None, title="t", message_count=0,
        total_tokens=0, total_cost=0,
    )
    db = _FakeDb(session)
    manager = streaming.StreamManager.__new__(streaming.StreamManager)
    manager.config = SimpleNamespace(default_model="test-model", streaming_promised_action_repair=False)
    sent = []

    class Gateway(_FakeGateway):
        async def stream(self, **kwargs):
            sent.append(kwargs)
            yield streaming.StreamChunk(content="seen")
            yield streaming.StreamChunk(finish_reason="stop")

    manager.gateway = Gateway([])
    manager.tools = SimpleNamespace(get_tools_for_llm=lambda filter_skills=None: [])
    manager._db_factory = lambda: db
    manager._repair_stats = {"triggered": 0, "succeeded": 0, "skipped_disabled": 0}
    multimodal = files.content(sid, "describe", [meta])
    manager._build_context = AsyncMock(return_value=[
        {"role": "user", "content": multimodal if context_fits else "different"},
    ])
    manager._get_model_token_limits = lambda model: (10**6, 10**6)
    events = []
    async def send(payload):
        events.append(json.loads(payload))
    websocket = SimpleNamespace(client_state=WebSocketState.CONNECTED, send_text=send)
    asyncio.run(manager._handle_message(websocket, sid, "describe", attachment_ids=[item["id"]]))
    if context_fits:
        from sqlalchemy.dialects import postgresql

        assert "FOR KEY SHARE" in str(db.statements[0].compile(dialect=postgresql.dialect()))
        assert sent[0]["strict_model"] is True
        assert sent[0]["messages"][0]["content"] == multimodal
        assert any(event["type"] == "attachments_accepted" for event in events)
        user_message = next(row for row in db.added if getattr(row, "role", None) == "user")
        assert user_message.metadata_json["attachments"][0]["id"] == item["id"]
    else:
        assert sent == []
        assert any("context budget" in event.get("message", "") for event in events)


@pytest.mark.parametrize("fallback_thinking, expected_steps", [
    (None, [{"end": 1, "first_call": 0}]),  # streamed reasoning kept
    ("replaced", None),                     # boundaries no longer describe it
])
def test_activity_fallback_answer_replaces_live_text_without_tool_calls(
    streaming, fallback_thinking, expected_steps,
):
    chunk = streaming.StreamChunk
    events, final_row = _run_turn(
        streaming,
        [[
            chunk(thinking="t"), chunk(content="partial"),
            _tool_delta(streaming, 0, "x", arguments='{"unterminated'),
        ]],
        completions=[_llm_response(content="Real answer", thinking=fallback_thinking)],
    )

    assert final_row.tool_calls is None
    assert final_row.content == "Real answer"
    assert events[-1]["corrected_content"] == "Real answer"
    assert final_row.metadata_json.get("activity_steps") == expected_steps


def test_activity_summary_answer_replaces_live_text_when_repair_is_disabled(streaming):
    chunk = streaming.StreamChunk
    events, final_row = _run_turn(
        streaming,
        [[chunk(content="Executing now."), chunk(finish_reason="stop")]],
        completions=[_llm_response(content="Here is the result.")],
        repair_enabled=False,
    )

    assert events[-1]["repair_applied"] is False
    assert final_row.content == "Here is the result."
    assert events[-1]["corrected_content"] == "Here is the result."


def test_activity_steps_survive_a_stream_error_after_tools(streaming):
    chunk = streaming.StreamChunk
    stores = []
    events, partial_row = _run_turn(
        streaming,
        [
            [chunk(thinking="A"), _tool_delta(streaming, 0, "x", call_id="call_x")],
            [chunk(thinking="B"), streaming.LLMError("provider went away")],
        ],
        dbs=stores,
    )
    db = stores[0]
    partial_row = next(row for row in db._messages.values() if row.metadata_json.get("turn_phase") == "partial")

    assert [e["type"] for e in events if e["type"] == "error"] == ["error"]
    assert partial_row.thinking == "AB"
    assert partial_row.metadata_json["activity_steps"] == [
        {"end": 1, "first_call": 0},
        {"end": 2, "first_call": 1},
    ]
    assert partial_row.metadata_json["turn_phase"] == "partial"
    assert partial_row.metadata_json["turn_id"] == str(next(iter(db._origins.values())).turn_id)
    assert partial_row.tool_results is None
    assert "turn_completion" not in partial_row.metadata_json
    assert db._session.active_turns == {}  # the chat takes the next message
    (completion,) = db._completions.values()
    closing = db._messages[completion.assistant_message_id]
    assert closing.metadata_json["turn_resolution"] == "interrupted" and closing is not partial_row
    partial_add = next(
        index for index, (operation, row) in enumerate(db.operations)
        if operation == "add" and row is partial_row
    )
    previous_commit = max(
        index for index, (operation, _) in enumerate(db.operations[:partial_add])
        if operation == "commit"
    )
    from db.models import EngineChatSession

    assert any(
        operation == "execute"
        and statement.column_descriptions[0].get("entity") is EngineChatSession
        and statement._for_update_arg is not None
        for operation, statement in db.operations[previous_commit + 1:partial_add]
    )


def test_turn_usage_row_holds_only_what_the_gateway_rows_do_not(streaming, monkeypatch):
    """S-166: the gateway writes one usage row per attempt, with the tokens and cost of a complete()
    call. The row of the turn keeps the estimates of the streamed calls and is never a request."""
    rows, named = [], []

    async def _written():
        return None

    def _log_model_usage(_db_factory, **row):
        rows.append(row)
        return _written()

    complete = _FakeGateway.complete

    async def _complete(self, **kwargs):
        named.append(kwargs.get("call_kind"))
        return await complete(self, **kwargs)

    monkeypatch.setattr(streaming, "log_model_usage", _log_model_usage)
    monkeypatch.setattr(_FakeGateway, "complete", _complete)
    chunk = streaming.StreamChunk
    streamed = "Executing now."
    _, final_row = _run_turn(
        streaming,
        [[chunk(content=streamed), chunk(finish_reason="stop")]],
        completions=[_llm_response(content="Here is the result.", input_tokens=100, output_tokens=20, cost_usd=0.5)],
        repair_enabled=False,
    )

    from aria_engine.telemetry import OTHER_USAGE_KINDS

    (row,) = rows
    assert named == ["summary"]  # the forced summary call says what it is
    assert row["call_kind"] == "ws_turn" and row["call_kind"] in OTHER_USAGE_KINDS
    assert (row["input_tokens"], row["output_tokens"]) == (1, len(streamed))
    assert "cost_usd" not in row
    # The stored answer keeps the totals of the turn.
    assert (final_row.tokens_input, final_row.tokens_output, final_row.cost) == (101, len(streamed) + 20, 0.5)
