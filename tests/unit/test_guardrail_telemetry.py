"""E12-S106: every tool call reaches skill telemetry with the right label.

Drives the real tool loops of ``ChatEngine.send_message`` and
``StreamManager._handle_message`` with a scripted model, tool registry and
database, and the real ``GET /skills/stats`` handler with scripted rows —
no model, network or database.
"""
import asyncio
import json
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

# One model turn. Order matters: the cap and the delegation block only exist
# after the failures that precede them.
SCRIPTED_CALLS = [
    "sandbox__run",             # skill outside the agent's list
    "notes__flaky",             # fails with no label, three times ...
    "notes__flaky",
    "notes__flaky",
    "notes__flaky",             # ... so the fourth call is capped
    "agent_manager__delegate",  # fails with a blocking delegation error ...
    "agent_manager__delegate",  # ... so the next delegation is refused
    "notes__read",              # succeeds
]
EXPECTED_TELEMETRY = [
    ("sandbox__run", False, "CapabilityDenied"),
    ("notes__flaky", False, "UnclassifiedToolError"),
    ("notes__flaky", False, "UnclassifiedToolError"),
    ("notes__flaky", False, "UnclassifiedToolError"),
    ("notes__flaky", False, "FailureCapExceeded"),
    ("agent_manager__delegate", False, "SkillExecutionError"),
    ("agent_manager__delegate", False, "DelegationBlocked"),
    ("notes__read", True, None),
]
# Guardrail decisions never reach the tool.
EXPECTED_EXECUTED = ["notes__flaky"] * 3 + ["agent_manager__delegate", "notes__read"]


class _Result:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class _FakeDb:
    def __init__(self, session):
        self._pending = [session]  # first query loads the session row

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, _stmt):
        return _Result(self._pending.pop(0) if self._pending else None)

    def add(self, row):
        return None

    async def flush(self):
        return None

    async def commit(self):
        return None


def _import_real(monkeypatch, module_name):
    # Other test modules leave MagicMock stubs for these packages in sys.modules.
    for name in list(sys.modules):
        if name.split(".")[0] in {"db", "aria_engine"} and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    # src/api/config.py copies stacks/brain/.env (production settings and
    # credentials) into os.environ when DATABASE_URL is unset at its first import.
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    # litellm otherwise downloads its model price map when first imported.
    monkeypatch.setenv("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    return __import__(module_name, fromlist=["_"])


def _load(monkeypatch, module_name, recorded):
    """Import an engine module and capture its skill telemetry calls."""
    module = _import_real(monkeypatch, module_name)

    async def _no_model_telemetry(*args, **kwargs):
        return None

    async def _record(_db_factory, **kwargs):
        recorded.append((kwargs["tool_name"], kwargs["success"], kwargs.get("error_type")))

    # Only the streaming module still writes a usage row (the turn); the gateway writes the others.
    monkeypatch.setattr(module, "log_model_usage", _no_model_telemetry, raising=False)
    monkeypatch.setattr(module, "log_skill_invocation", _record)
    return module


def _fake_tools(tool_result_cls, executed):
    async def _execute(tool_call_id, function_name, arguments):
        executed.append(function_name)
        if function_name == "notes__read":
            return tool_result_cls(tool_call_id=tool_call_id, name=function_name, content="{}")
        if function_name == "notes__flaky":
            # A failure that arrives without a label.
            return tool_result_cls(
                tool_call_id=tool_call_id, name=function_name,
                content=json.dumps({"error": "boom"}), success=False,
            )
        return tool_result_cls(
            tool_call_id=tool_call_id, name=function_name,
            content=json.dumps({"error": "circuit open"}), success=False,
            error_type="SkillExecutionError",
        )

    async def _allowed(_db, _agent_id):
        return ["notes", "agent_manager"]

    return SimpleNamespace(
        get_allowed_skills=_allowed,
        get_tools_for_llm=lambda filter_skills=None: [],
        execute=_execute,
        canonical_name=lambda name: name,
    )


def _session():
    return SimpleNamespace(
        status="active", ended_at=None, model="test-model", temperature=0.2,
        max_tokens=256, agent_id="aria", title="t", message_count=0,
        total_tokens=0, total_cost=0.0,
    )


def _tool_calls():
    return [
        {"id": f"call_{i}", "type": "function", "function": {"name": name, "arguments": "{}"}}
        for i, name in enumerate(SCRIPTED_CALLS)
    ]


def test_chat_engine_labels_each_guardrail_decision_in_telemetry(monkeypatch):
    recorded, executed = [], []
    module = _load(monkeypatch, "aria_engine.chat_engine", recorded)
    from aria_engine.llm_gateway import LLMResponse

    replies = [
        LLMResponse(content="", tool_calls=_tool_calls()),
        LLMResponse(content="Done."),
        LLMResponse(content="Done."),  # summary forced once delegation is blocked
    ]

    async def _complete(**_kwargs):
        return replies.pop(0)

    engine = module.ChatEngine.__new__(module.ChatEngine)
    engine.config = SimpleNamespace(default_model="test-model")
    engine.gateway = SimpleNamespace(
        estimate_tokens_for_messages=lambda model, messages: 1, complete=_complete,
    )
    engine.tools = _fake_tools(module.ToolResult, executed)
    engine._db_factory = lambda: _FakeDb(_session())
    engine._protector = None
    engine._roundtable = engine._swarm = engine._escalation_router = None
    engine._get_model_token_limits = lambda model: (10**6, 10**6)

    async def _turn():
        await engine.send_message(
            uuid.uuid4(), "hi", context_messages=[{"role": "user", "content": "hi"}],
        )
        await asyncio.sleep(0)  # let the fire-and-forget telemetry tasks run

    asyncio.run(_turn())

    assert recorded == EXPECTED_TELEMETRY
    assert executed == EXPECTED_EXECUTED


def test_chat_engine_writes_no_usage_row_and_names_its_summary_call(monkeypatch):
    """S-166: the gateway records each attempt; a row from its caller would count a request twice."""
    module = _load(monkeypatch, "aria_engine.chat_engine", [])
    from aria_engine.llm_gateway import LLMResponse

    usage_rows, kinds = [], []

    def _model_telemetry(*_args, **row):
        usage_rows.append(row)
        return asyncio.sleep(0)

    monkeypatch.setattr(module, "log_model_usage", _model_telemetry, raising=False)
    replies = [LLMResponse(content=""), LLMResponse(content="Done.")]  # an empty answer forces the summary

    async def _complete(**kwargs):
        kinds.append(kwargs.get("call_kind"))
        return replies.pop(0)

    engine = module.ChatEngine.__new__(module.ChatEngine)
    engine.config = SimpleNamespace(default_model="test-model")
    engine.gateway = SimpleNamespace(
        estimate_tokens_for_messages=lambda model, messages: 1, complete=_complete,
    )
    engine.tools = _fake_tools(module.ToolResult, [])
    engine._db_factory = lambda: _FakeDb(_session())
    engine._protector = None
    engine._roundtable = engine._swarm = engine._escalation_router = None
    engine._get_model_token_limits = lambda model: (10**6, 10**6)

    response = asyncio.run(engine.send_message(
        uuid.uuid4(), "hi", context_messages=[{"role": "user", "content": "hi"}],
    ))

    assert response.content == "Done."
    assert kinds == [None, "summary"]
    assert usage_rows == []


def test_streaming_labels_each_guardrail_decision_in_telemetry(monkeypatch):
    from starlette.websockets import WebSocketState

    recorded, executed = [], []
    module = _load(monkeypatch, "aria_engine.streaming", recorded)
    from aria_engine.llm_gateway import LLMResponse

    chunk = module.StreamChunk
    streams = [
        [
            chunk(tool_call_delta={"index": i, "id": tc["id"], "function": tc["function"]})
            for i, tc in enumerate(_tool_calls())
        ] + [chunk(finish_reason="tool_calls")],
        [chunk(content="Done."), chunk(finish_reason="stop")],
    ]

    class _Gateway:
        def estimate_tokens_for_messages(self, model, messages):
            return 1

        def estimate_tokens_for_text(self, model, text):
            return len(text)

        async def stream(self, **_kwargs):
            for item in streams.pop(0):
                yield item

        async def complete(self, **_kwargs):
            return LLMResponse(content="Done.")  # summary forced once delegation is blocked

    db = _FakeDb(_session())
    manager = module.StreamManager.__new__(module.StreamManager)
    manager.config = SimpleNamespace(
        default_model="test-model", streaming_promised_action_repair=True,
    )
    manager.gateway = _Gateway()
    manager.tools = _fake_tools(module.ToolResult, executed)
    manager._db_factory = lambda: db
    manager._repair_stats = {"triggered": 0, "succeeded": 0, "skipped_disabled": 0}

    async def _build_context(*_args, **_kwargs):
        return [{"role": "user", "content": "hi"}]

    manager._build_context = _build_context
    manager._get_model_token_limits = lambda model: (10**6, 10**6)

    async def _send_text(_payload):
        return None

    websocket = SimpleNamespace(client_state=WebSocketState.CONNECTED, send_text=_send_text)

    async def _turn():
        await manager._handle_message(websocket, str(uuid.uuid4()), "hi", enable_thinking=False)
        await asyncio.sleep(0)  # let the fire-and-forget telemetry tasks run

    asyncio.run(_turn())

    assert recorded == EXPECTED_TELEMETRY
    assert executed == EXPECTED_EXECUTED


def test_skill_stats_reports_guardrail_blocks_apart_from_skill_errors(monkeypatch):
    from sqlalchemy.dialects import postgresql

    # Imported fresh so the query is built from the real ORM model.
    monkeypatch.delitem(sys.modules, "routers.skills", raising=False)
    module = _import_real(monkeypatch, "routers.skills")
    statements = []
    results = [
        [],  # token usage rows
        [SimpleNamespace(
            skill_name="api_client", total=10, avg_duration_ms=5, successes=6,
            failures=4, guardrail_blocks=3, total_tokens=0,
        )],
    ]

    class _Db:
        async def execute(self, stmt):
            statements.append(stmt)
            return SimpleNamespace(all=lambda rows=results.pop(0): rows)

    stats = asyncio.run(module.skill_stats(hours=24, db=_Db()))["stats"][0]

    # Blocked calls stay inside ``failures``; they are only reported apart.
    assert (stats["failures"], stats["error_rate"]) == (4, 0.4)
    assert (stats["guardrail_blocks"], stats["skill_error_rate"]) == (3, 0.1)

    counted = str(statements[1].selected_columns["guardrail_blocks"].compile(
        dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True},
    ))
    assert "success = false AND" in counted
    for label in ("ConsentRequired", "CapabilityDenied", "FailureCapExceeded", "DelegationBlocked"):
        assert f"'{label}'" in counted
    # An unlabelled failure is a skill error, never a guardrail decision.
    assert "UnclassifiedToolError" not in counted
