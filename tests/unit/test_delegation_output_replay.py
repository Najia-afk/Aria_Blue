"""Replay recorded delegation tool outputs only to the verified originating session."""
from __future__ import annotations

import asyncio
import contextvars
import importlib
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

import auth
import deps
from aria_engine import turn_signing
from aria_engine.llm_gateway import LLMResponse
from aria_skills import turn_identity
from aria_skills.agent_manager import AgentManagerSkill
from aria_skills.base import SkillConfig, SkillResult
from routers import engine_chat
from tests.test_streaming_activity import _run_turn, _tool_delta, streaming
from tests.unit.test_delegated_turn_budget import _calls_a_tool, _Db, turn


PARENT = uuid.UUID("11111111-0000-4000-8000-000000000001")
OTHER = uuid.UUID("22222222-0000-4000-8000-000000000002")
EVENT = uuid.UUID("33333333-0000-4000-8000-000000000003")
OTHER_EVENT = uuid.UUID("44444444-0000-4000-8000-000000000004")
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
PATH = "/engine/chat/delegation-events"


def _row(session_id, event_id, name, content, role="assistant", *, call_id="call-1", created_at=NOW):
    return SimpleNamespace(
        id=event_id, session_id=session_id, role=role, content=content,
        tool_results=[{"name": name, "tool_call_id": call_id, "content": content}]
        if role == "assistant" else {"name": name, "tool_call_id": call_id},
        tool_calls=[{"id": call_id, "function": {"name": name, "arguments": '{"secret":"never return"}'}}]
        if role == "assistant" else None,
        created_at=created_at,
    )


class _Store:
    def __init__(self, rows):
        self.rows = rows
        self.reads = []
        self.sessions = {PARENT: ("aria", "normal", "personal"), OTHER: ("creator", "normal", "internal")}
        self.owners = {PARENT: "owner", OTHER: "owner"}
        self.isolated = False
        self.registered = True
        self.isolation_unknown = False
        self.isolate_before_message_read = False
        self.change_owner_before_message_read = False
        self.parent_select_error = False
        self.delete_before_message_read = False
        self.delete_after_message_read = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql, params = str(compiled), compiled.params
        session_id = next(v for v in params.values() if isinstance(v, uuid.UUID))
        if "JOIN aria_engine.chat_sessions" not in sql:
            assert "JOIN aria_engine.agent_state" in sql
            if self.parent_select_error:
                raise RuntimeError("fake registry read failed")
            row = self.sessions.get(session_id)
            if self.registered and row and row[0] in params.values() and row[1] == "normal" and "active" in params.values():
                parent = SimpleNamespace(
                    id=session_id, agent_id=row[0], privacy_mode=row[1], sensitivity=row[2],
                    owner_id=self.owners[session_id], status="active",
                )
                metadata = None if self.isolation_unknown else {"isolated": True} if self.isolated else {}
                pair = (parent, metadata)
            else:
                pair = None
            return SimpleNamespace(first=lambda: pair)

        assert "JOIN aria_engine.chat_sessions" in sql and "chat_messages.session_id" in sql
        assert "JOIN aria_engine.agent_state" in sql
        assert "chat_sessions.id =" in sql
        assert "chat_sessions.agent_id =" in sql
        assert "chat_sessions.privacy_mode =" in sql
        assert "chat_sessions.sensitivity =" in sql and "chat_sessions.owner_id =" in sql
        if self.delete_before_message_read:
            self.sessions.pop(session_id, None)
        if self.isolate_before_message_read:
            self.isolated = True
        if self.change_owner_before_message_read:
            self.owners[session_id] = "changed"
        row = self.sessions.get(session_id)
        limit = next(v for k, v in params.items() if k.startswith("param_") and isinstance(v, int))
        self.reads.append(session_id)
        rows = [r for r in self.rows if r.session_id == session_id and r.role == "assistant"]
        metadata = {"isolated": True} if self.isolated else {}
        if (not self.registered or not row or row[0] not in params.values() or row[1] != "normal"
                or row[2] not in params.values() or self.owners[session_id] not in params.values()
                or metadata not in params.values()):
            rows = []
        rows.sort(key=lambda r: (r.created_at, r.id), reverse=True)
        if self.delete_after_message_read:
            self.sessions.pop(session_id, None)
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows[:limit]))


@pytest.fixture
def api(monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    import db.models  # noqa: F401

    rows = [
        _row(PARENT, EVENT, "agent_manager__spawn_focused_agent", "original result"),
        _row(OTHER, OTHER_EVENT, "agent_manager__spawn_focused_agent", "other private result"),
        _row(PARENT, uuid.uuid4(), "other__tool", "not a delegation"),
        _row(PARENT, uuid.uuid4(), "agent_manager__spawn_focused_agent", "unpaired", role="tool"),
    ]
    store = _Store(rows)
    app = FastAPI()
    app.include_router(engine_chat.router)
    app.dependency_overrides[engine_chat._get_engine] = lambda: SimpleNamespace(_db_factory=lambda: store)
    monkeypatch.setattr(turn_identity, "_signing_key", b"test-signing-key")
    monkeypatch.setattr(turn_identity, "_used_signatures", set())
    monkeypatch.setattr(turn_signing, "ensure_signing_key", AsyncMock(return_value=True))
    monkeypatch.setattr(auth, "is_operator_request", lambda request: request.headers.get("X-Test-Operator") == "1")

    async def registered(session_id):
        return {str(PARENT): "aria", str(OTHER): "creator"}.get(session_id, "")

    monkeypatch.setattr(deps, "_registered_agent_of_session", registered)
    return SimpleNamespace(client=TestClient(app), store=store)


def _headers(agent="aria", session=PARENT):
    def signed():
        turn_identity.begin_turn(agent, session)
        return turn_identity.turn_headers()

    return contextvars.copy_context().run(signed)


def _delegation_statuses(api):
    return [
        api.client.post("/engine/chat/delegations", json={
            "request_id": str(EVENT), "task": "test", "focus": "test",
        }).status_code,
        api.client.get("/engine/chat/delegations").status_code,
        api.client.post(f"/engine/chat/delegations/{EVENT}/cancel", json={}).status_code,
    ]


@pytest.mark.parametrize("setting", [None, "", "false", "1", "yes"])
def test_background_delegation_is_off_without_explicit_true(api, monkeypatch, setting):
    import main

    if setting is None:
        monkeypatch.delenv("ARIA_BACKGROUND_DELEGATION_ENABLED", raising=False)
    else:
        monkeypatch.setenv("ARIA_BACKGROUND_DELEGATION_ENABLED", setting)
    constructor = MagicMock()
    monkeypatch.setitem(sys.modules, "background_delegation", SimpleNamespace(BackgroundDelegationWorker=constructor))
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)

    assert asyncio.run(main._start_background_delegation(None, None)) is None
    constructor.assert_not_called()
    assert _delegation_statuses(api) == [503, 503, 503]


def test_background_delegation_enabled_only_after_start_and_disabled_before_stop(api, monkeypatch):
    import main

    monkeypatch.setenv("ARIA_BACKGROUND_DELEGATION_ENABLED", " TrUe ")
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", False)
    engine, assembler = object(), object()
    worker = SimpleNamespace()

    async def start():
        assert _delegation_statuses(api) == [503, 503, 503]

    async def stop():
        assert _delegation_statuses(api) == [503, 503, 503]

    worker.start, worker.stop = AsyncMock(side_effect=start), AsyncMock(side_effect=stop)
    constructor = MagicMock(return_value=worker)
    monkeypatch.setitem(sys.modules, "background_delegation", SimpleNamespace(BackgroundDelegationWorker=constructor))

    async def lifecycle():
        started = await main._start_background_delegation(engine, assembler)
        assert started is worker
        assert _delegation_statuses(api) == [403, 403, 403]
        await main._stop_background_delegation(started)

    asyncio.run(lifecycle())
    constructor.assert_called_once_with(engine, assembler)
    worker.start.assert_awaited_once()
    worker.stop.assert_awaited_once()
    assert _delegation_statuses(api) == [503, 503, 503]


@pytest.mark.parametrize("stop_fails", [False, True])
def test_background_worker_start_failure_leaves_routes_unavailable_and_cleans_up(api, monkeypatch, stop_fails):
    import main

    monkeypatch.setenv("ARIA_BACKGROUND_DELEGATION_ENABLED", "true")
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    worker = SimpleNamespace(start=AsyncMock(side_effect=RuntimeError("startup failure")),
                             stop=AsyncMock(side_effect=RuntimeError("cleanup failure") if stop_fails else None))
    monkeypatch.setitem(sys.modules, "background_delegation", SimpleNamespace(BackgroundDelegationWorker=lambda *args: worker))
    assert asyncio.run(main._start_background_delegation(None, None)) is None
    worker.stop.assert_awaited_once()
    assert _delegation_statuses(api) == [503, 503, 503]


def test_background_worker_construction_failure_leaves_routes_unavailable(api, monkeypatch):
    import main

    monkeypatch.setenv("ARIA_BACKGROUND_DELEGATION_ENABLED", "true")
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    constructor = MagicMock(side_effect=RuntimeError("construction failure"))
    monkeypatch.setitem(sys.modules, "background_delegation", SimpleNamespace(BackgroundDelegationWorker=constructor))
    assert asyncio.run(main._start_background_delegation(None, None)) is None
    assert _delegation_statuses(api) == [503, 503, 503]


@pytest.mark.parametrize("setting,worker_fails,engine_fails,context_fails,stop_fails,start_cancelled,start_aborted", [
    (None, False, False, False, False, False, False),
    ("true", False, False, False, False, False, False),
    ("true", True, False, False, False, False, False),
    ("true", False, True, False, False, False, False),
    ("true", False, False, True, False, False, False),
    ("true", False, False, False, True, False, False),
    ("true", False, False, False, False, True, False),
    ("true", False, False, False, True, True, False),
    ("true", False, False, False, False, False, True),
])
def test_background_delegation_actual_api_lifespan(
    api, monkeypatch, setting, worker_fails, engine_fails, context_fails, stop_fails, start_cancelled, start_aborted,
):
    import main
    from aria_engine import turn_signing
    from aria_models import workspace

    if setting is None:
        monkeypatch.delenv("ARIA_BACKGROUND_DELEGATION_ENABLED", raising=False)
    else:
        monkeypatch.setenv("ARIA_BACKGROUND_DELEGATION_ENABLED", setting)
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(main, "ensure_schema", AsyncMock())
    monkeypatch.setattr(main, "async_engine", SimpleNamespace(dispose=AsyncMock()))
    monkeypatch.setattr(turn_signing, "load_signing_key", AsyncMock())
    monkeypatch.setattr(main, "_ensure_runtime_heartbeat_artifact", MagicMock())
    monkeypatch.setattr(main, "SKILL_BACKFILL_ON_STARTUP", False)
    for module, name, result in (
        ("models_sync", "sync_models_from_yaml", {"inserted": 0, "updated": 0, "total": 0}),
        ("agents_sync", "sync_agents_from_markdown", {}),
        ("graph_sync", "sync_skill_graph", {"entities": 0, "relations": 0}),
        ("cron_sync", "sync_cron_jobs_from_yaml", {}),
    ):
        monkeypatch.setitem(sys.modules, module, SimpleNamespace(**{name: AsyncMock(return_value=result)}))

    class Task:
        cancelled = False
        awaited = False

        def cancel(self):
            self.cancelled = True

        def __await__(self):
            self.awaited = True
            async def done():
                pass
            return done().__await__()

    tasks = []

    def create_task(coro):
        coro.close()
        task = Task()
        tasks.append(task)
        return task

    monkeypatch.setattr(main, "asyncio", SimpleNamespace(create_task=create_task, CancelledError=asyncio.CancelledError))
    monkeypatch.setitem(sys.modules, "sentiment_autoscorer", SimpleNamespace(run_autoscorer_loop=AsyncMock()))
    monkeypatch.setattr(workspace, "retention", lambda: {})
    monkeypatch.setattr(main, "request_log", SimpleNamespace(start=lambda sessions: Task(), stop=AsyncMock()))
    monkeypatch.setattr(main, "persist_memory_cache_snapshot", AsyncMock())
    monkeypatch.setattr(main, "configure_allowance", MagicMock())
    monkeypatch.setattr(main, "configure_engine", MagicMock())
    monkeypatch.setattr(importlib.import_module("config"), "SKILL_AUTO_WIRE", False)
    for module, name in (
        ("aria_engine.config", "EngineConfig"),
        ("aria_engine.tool_registry", "ToolRegistry"),
        ("aria_engine.chat_engine", "ChatEngine"),
        ("aria_engine.streaming", "StreamManager"),
        ("aria_engine.context_manager", "ContextManager"),
        ("aria_engine.prompts", "PromptAssembler"),
    ):
        monkeypatch.setattr(importlib.import_module(module), name, MagicMock())
    gateway = SimpleNamespace(initialize=AsyncMock())
    monkeypatch.setattr(importlib.import_module("aria_engine.llm_gateway"), "LLMGateway",
                        MagicMock(side_effect=RuntimeError("engine failed") if engine_fails else None,
                                  return_value=gateway))
    monkeypatch.setattr(importlib.import_module("aria_engine.session_protection"), "SessionProtection",
                        MagicMock(side_effect=RuntimeError("not used")))
    monkeypatch.setattr(importlib.import_module("aria_engine.agent_pool"), "AgentPool",
                        MagicMock(side_effect=RuntimeError("not used")))
    starting = asyncio.Event()

    async def blocked_start():
        starting.set()
        await asyncio.Event().wait()

    class StartupAbort(BaseException):
        pass

    start_effect = (blocked_start if start_cancelled else StartupAbort() if start_aborted
                    else RuntimeError("worker failed") if worker_fails else None)
    worker = SimpleNamespace(start=AsyncMock(side_effect=start_effect),
                             stop=AsyncMock(side_effect=RuntimeError("stop failed") if stop_fails else None))
    constructor = MagicMock(return_value=worker)
    monkeypatch.setitem(sys.modules, "background_delegation", SimpleNamespace(BackgroundDelegationWorker=constructor))

    async def run_lifespan():
        try:
            async with main.lifespan(FastAPI()):
                assert not start_cancelled and not start_aborted
                assert _delegation_statuses(api) == ([403, 403, 403] if setting and not worker_fails and not engine_fails
                                                    else [503, 503, 503])
                if context_fails:
                    raise ValueError("lifespan body failed")
        except ValueError:
            assert context_fails
        except RuntimeError as exc:
            assert stop_fails and str(exc) == "stop failed"
        else:
            assert not stop_fails
        assert _delegation_statuses(api) == [503, 503, 503]

    async def scenario():
        if start_aborted:
            with pytest.raises(StartupAbort):
                await run_lifespan()
            assert _delegation_statuses(api) == [503, 503, 503]
            return
        if not start_cancelled:
            await run_lifespan()
            return
        lifespan_task = asyncio.create_task(run_lifespan())
        await starting.wait()
        assert _delegation_statuses(api) == [503, 503, 503]
        lifespan_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await lifespan_task
        assert _delegation_statuses(api) == [503, 503, 503]

    asyncio.run(scenario())
    if setting and not engine_fails:
        constructor.assert_called_once()
        worker.start.assert_awaited_once()
        if start_aborted:
            worker.stop.assert_not_awaited()
        else:
            worker.stop.assert_awaited_once()
    else:
        constructor.assert_not_called()
        worker.stop.assert_not_awaited()
    assert all(task.cancelled for task in tasks)
    assert sum(task.awaited for task in tasks) == 7
    main.request_log.stop.assert_awaited_once()
    main.async_engine.dispose.assert_awaited_once()


def test_unsigned_and_forged_browser_or_operator_headers_cannot_read(api):
    for headers in ({}, {"X-API-Key": "shared"}, {"X-Aria-Caller-Session": str(PARENT)}):
        assert api.client.get(PATH, headers=headers).status_code == 403
    forged = _headers()
    forged[turn_identity.SESSION_HEADER] = str(OTHER)
    assert api.client.get(PATH, headers=forged).status_code == 403
    operator = _headers()
    operator["X-Test-Operator"] = "1"
    assert api.client.get(PATH, headers=operator).status_code == 403
    assert api.store.reads == []


def test_snapshot_is_own_session_only_and_replays_stable_event_ids(api):
    first = api.client.get(PATH, headers=_headers()).json()
    second = api.client.get(PATH, params={"session_id": str(OTHER)}, headers=_headers()).json()
    assert first == second
    assert first["events"] == [{
        "event_id": str(uuid.uuid5(EVENT, "0")), "tool": "agent_manager__spawn_focused_agent",
        "content": "original result", "content_truncated": False, "recorded_at": NOW.isoformat(),
    }]
    assert first["has_more"] is False
    assert "secret" not in str(first) and "completion" in first["note"]
    assert api.store.reads == [PARENT, PARENT]
    other = api.client.get(PATH, headers=_headers("creator", OTHER)).json()
    assert [event["event_id"] for event in other["events"]] == [str(uuid.uuid5(OTHER_EVENT, "0"))]


def test_real_chat_writer_final_aggregate_is_recognized(api, turn, monkeypatch):
    stored = []
    add = _Db.add

    def capture(db, row):
        stored.append(row)
        add(db, row)

    monkeypatch.setattr(_Db, "add", capture)
    turn([
        _calls_a_tool("Checking.", "agent_manager__spawn_focused_agent"),
        LLMResponse(content="Finished.", finish_reason="stop"),
    ], {"max_iterations": 3})
    stored = [row for row in stored if hasattr(row, "role")]
    for row in stored:
        row.session_id = PARENT
    api.store.rows = stored

    events = api.client.get(PATH, headers=_headers()).json()["events"]
    assert len(events) == 1
    assert events[0]["tool"] == "agent_manager__spawn_focused_agent"
    assert events[0]["content"] == "{}"


def test_real_streaming_writer_final_aggregate_is_recognized(api, streaming):
    chunk = streaming.StreamChunk
    _, row = _run_turn(streaming, [
        [_tool_delta(streaming, 0, "agent_manager__spawn_focused_agent", call_id="call-1"),
         chunk(finish_reason="tool_calls")],
        [chunk(content="Finished."), chunk(finish_reason="stop")],
    ])
    row.session_id = PARENT
    api.store.rows = [row]

    events = api.client.get(PATH, headers=_headers()).json()["events"]
    assert len(events) == 1
    assert events[0]["tool"] == "agent_manager__spawn_focused_agent"
    assert "agent_manager__spawn_focused_agent" in events[0]["content"]


class _QueueStore:
    def __init__(self):
        self.sessions = {
            PARENT: SimpleNamespace(id=PARENT, agent_id="aria", status="active", privacy_mode="normal",
                                    sensitivity="personal", owner_id="owner", delegation_request_class="agent"),
            OTHER: SimpleNamespace(id=OTHER, agent_id="creator", status="active", privacy_mode="normal",
                                   sensitivity="internal", owner_id="owner", delegation_request_class="agent"),
        }
        self.entries = []
        self.messages = []
        self.child_messages = []
        self.statements = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql, params = str(compiled), compiled.params
        self.statements.append(sql)
        if sql.startswith("UPDATE aria_engine.chat_sessions"):
            return SimpleNamespace()
        if "FROM aria_engine.chat_sessions" in sql:
            if "FOR UPDATE" in sql:
                assert "ORDER BY aria_engine.chat_sessions.id FOR UPDATE" in sql
                assert statement.get_execution_options().get("populate_existing") is True
            ids = next((value for value in params.values()
                        if isinstance(value, list) and all(isinstance(item, uuid.UUID) for item in value)), None)
            if ids is None:
                ids = [next(value for value in params.values() if isinstance(value, uuid.UUID))]
            rows = [self.sessions[value] for value in ids if value in self.sessions]
            if "agent_id_1" in params:
                rows = [row for row in rows if row.agent_id == params["agent_id_1"]]
        elif "FROM aria_engine.chat_messages" in sql:
            if "id_1" in params:
                rows = [message for message in self.messages if message.id == params["id_1"]]
            else:
                rows = [message for message in self.child_messages
                        if message.session_id == params["session_id_1"] and message.role == params["role_1"]
                        and message.metadata_json.get("turn_id") == params["param_1"]
                        and message.metadata_json.get("turn_phase") == params["param_2"]]
                if "JOIN aria_engine.chat_turn_completions" in sql:
                    rows = [message for message in rows if getattr(message, "has_completion", False)
                            and message.metadata_json["turn_id"] == str(params["turn_id_1"])]
                if "count(aria_engine.chat_messages.id)" in sql:
                    return SimpleNamespace(scalar_one=lambda: len(rows))
        else:
            assert "FROM aria_data.ticket_queue" in sql
            rows = [
                entry for entry in self.entries
                if entry.entry_kind == params.get("entry_kind_1", "chat")
                and ("id_1" not in params or entry.id == params["id_1"])
                and ("queued_by_session_1" not in params or entry.queued_by_session == params["queued_by_session_1"])
                and ("work_request_id_1" not in params or entry.work_request_id == params["work_request_id_1"])
                and ("session_id_1" not in params or entry.session_id == params["session_id_1"])
                and ("state_1" not in params or entry.state == params["state_1"])
                and ("ended_at IS NULL" not in sql or entry.ended_at is None)
            ]
            if sql.startswith("SELECT aria_data.ticket_queue.request_class"):
                rows = [entry.request_class for entry in rows]
        scalar = rows[0] if rows else None
        if scalar is not None and sql.startswith("SELECT aria_data.ticket_queue.entry_kind"):
            scalar = scalar.entry_kind
        return SimpleNamespace(
            scalars=lambda: SimpleNamespace(all=lambda: rows),
            scalar_one_or_none=lambda: scalar,
            first=lambda: (rows[0].id,) if rows else None,
        )

    def add(self, entry):
        if getattr(entry, "__tablename__", None) == "chat_sessions":
            if entry.active_turns is None:
                entry.active_turns = {}
            self.sessions[entry.id] = entry
        elif getattr(entry, "__tablename__", None) == "chat_messages":
            self.messages.append(entry)
        else:
            self.entries.append(entry)

    async def commit(self):
        pass

    async def rollback(self):
        pass


def _record_fake_durable_final(store, entry, content, artifacts=(), *, resolution=None):
    entry.reservation_adopted_at = datetime.now(timezone.utc)
    store.sessions[entry.session_id].active_turns = {}
    metadata = {"turn_id": str(entry.reserved_turn_id), "turn_phase": "final",
                "turn_completion": {"finish_reason": "stop"}}
    if resolution:
        metadata["turn_resolution"] = resolution
    store.child_messages.append(SimpleNamespace(
        id=uuid.uuid4(), session_id=entry.session_id, role="assistant", content=content,
        metadata_json=metadata, tool_calls=[], has_completion=True,
        tool_results=[{"name": AgentManagerSkill.ARTIFACT_WRITE_TOOL, "success": True,
                       "content": json.dumps({"data": {"path": path}})} for path in artifacts],
    ))


def test_final_metadata_without_committed_completion_is_not_an_outcome(api):
    from routers import ticket_queue

    store = _QueueStore()
    child, turn = uuid.uuid4(), uuid.uuid4()
    entry = SimpleNamespace(session_id=child, reserved_turn_id=turn,
                            reservation_adopted_at=datetime.now(timezone.utc))
    store.child_messages.append(SimpleNamespace(
        id=uuid.uuid4(), session_id=child, role="assistant", content="Unverified",
        metadata_json={"turn_id": str(turn), "turn_phase": "final"},
        tool_calls=[], tool_results=[], has_completion=False,
    ))
    assert asyncio.run(ticket_queue._durable_chat_final(store, entry)) is None


def test_background_enqueue_is_parent_bound_idempotent_and_does_not_run_provider(api, monkeypatch):
    from aria_engine import tool_registry
    from routers import ticket_queue

    store = _QueueStore()
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: SimpleNamespace(_db_factory=lambda: store)
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    request_id = str(uuid.uuid4())
    body = {"request_id": request_id, "task": "Check the facts.", "focus": "research"}

    response = api.client.post("/engine/chat/delegations", json=body, headers=_headers())
    assert response.status_code == 202
    assert response.json()["state"] == "queued" and not response.json()["repeated"]
    assert len(store.entries) == 1 and store.entries[0].queued_by_session == PARENT
    repeated = api.client.post("/engine/chat/delegations", json=body, headers=_headers())
    assert repeated.json()["repeated"] is True and repeated.json()["entry"] == response.json()["entry"]
    conflict = api.client.post("/engine/chat/delegations", json={**body, "task": "Something else"}, headers=_headers())
    assert conflict.status_code == 409 and len(store.entries) == 1
    assert api.client.post("/engine/chat/delegations", json=body).status_code == 403


@pytest.mark.parametrize(
    ("enabled", "stored_privacy", "claimed_privacy", "expected"),
    [(False, "private", "normal", None),
     (True, "private", "normal", "private-delegation"),
     (True, "normal", "private", "unknown")],
)
def test_new_delegation_privacy_uses_verified_server_session(
    api, monkeypatch, enabled, stored_privacy, claimed_privacy, expected,
):
    from aria_engine import tool_registry
    from routers import ticket_queue

    observations, completions = [], []
    log = SimpleNamespace(
        PRIVATE_DELEGATION="private-delegation", OTHER="other", UNKNOWN="unknown",
        observe_delegation_privacy=lambda scope, value, ids: observations.append((scope, value, ids)),
        complete_delegation_privacy=lambda scope: completions.append(scope),
    )
    monkeypatch.setitem(sys.modules, "request_log", log)
    store = _QueueStore()
    store.sessions[PARENT].privacy_mode = stored_privacy
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: SimpleNamespace(_db_factory=lambda: store)
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(engine_chat, "_DELEGATION_PRIVACY_PRODUCER_ENABLED", enabled)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    body = {"request_id": str(uuid.uuid4()), "task": "Check facts.", "focus": "research"}
    headers = {**_headers(), "X-Aria-Privacy": claimed_privacy}
    assert api.client.post("/engine/chat/delegations", json=body, headers=headers).status_code == 202
    if expected is None:
        assert observations == [] and completions == []
    else:
        assert len(observations) == 1 and completions == []
        assert observations[0][1:] == (expected, (PARENT,))
    assert api.client.post("/engine/chat/delegations", json=body).status_code == 403
    assert len(observations) == (expected is not None)
    assert api.client.post("/engine/chat/delegations", json=body, headers=_headers()).json()["repeated"]
    assert len(observations) == (expected is not None)


def test_delegation_commit_failure_does_not_seal_privacy(api, monkeypatch):
    from sqlalchemy.exc import DBAPIError
    from aria_engine import tool_registry
    from routers import ticket_queue

    observations = []
    monkeypatch.setitem(sys.modules, "request_log", SimpleNamespace(
        PRIVATE_DELEGATION="private-delegation", OTHER="other", UNKNOWN="unknown",
        observe_delegation_privacy=lambda *args: observations.append(args),
        complete_delegation_privacy=lambda *args: observations.append(args),
    ))
    store = _QueueStore()
    store.commit = AsyncMock(side_effect=DBAPIError("commit", {}, Exception("failed")))
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: SimpleNamespace(_db_factory=lambda: store)
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(engine_chat, "_DELEGATION_PRIVACY_PRODUCER_ENABLED", True)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    body = {"request_id": str(uuid.uuid4()), "task": "Check facts.", "focus": "research"}
    assert api.client.post("/engine/chat/delegations", json=body, headers=_headers()).status_code == 503
    assert observations == []


@pytest.mark.parametrize("failure", ["capture", "observation"])
def test_privacy_producer_failure_does_not_change_enqueue(api, monkeypatch, failure):
    from aria_engine import tool_registry
    from routers import ticket_queue

    def fail(*_args):
        raise RuntimeError("privacy producer failure")

    module = SimpleNamespace(
        capture_session_facts=fail if failure == "capture" else lambda *_: ((PARENT, "private"),),
        observe_new_delegation=fail,
    )
    monkeypatch.setitem(sys.modules, "delegation_privacy_producer", module)
    store = _QueueStore()
    store.commit = AsyncMock()
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: SimpleNamespace(_db_factory=lambda: store)
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(engine_chat, "_DELEGATION_PRIVACY_PRODUCER_ENABLED", True)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    body = {"request_id": str(uuid.uuid4()), "task": "Check facts.", "focus": "research"}
    assert api.client.post("/engine/chat/delegations", json=body, headers=_headers()).status_code == 202
    store.commit.assert_awaited_once()


@pytest.mark.parametrize(("privacy", "expected"), [("normal", "unknown"), ("private", "private-delegation")])
def test_reused_child_delegation_privacy_is_not_sealed(monkeypatch, privacy, expected):
    from delegation_privacy_producer import capture_session_facts, observe_new_delegation

    observations, completions = [], []
    monkeypatch.setitem(sys.modules, "request_log", SimpleNamespace(
        PRIVATE_DELEGATION="private-delegation", OTHER="other", UNKNOWN="unknown",
        observe_delegation_privacy=lambda scope, value, ids: observations.append((value, ids)),
        complete_delegation_privacy=lambda scope: completions.append(scope),
    ))
    parent = SimpleNamespace(id=PARENT, privacy_mode=privacy)
    child = SimpleNamespace(id=OTHER, privacy_mode=privacy)
    observe_new_delegation({}, capture_session_facts(parent, child))
    assert observations == [(expected, (PARENT, OTHER))]
    assert completions == []


def test_delegation_privacy_fact_survives_later_session_changes(monkeypatch):
    from delegation_privacy_producer import capture_session_facts, observe_new_delegation

    observations = []
    monkeypatch.setitem(sys.modules, "request_log", SimpleNamespace(
        PRIVATE_DELEGATION="private-delegation", UNKNOWN="unknown",
        observe_delegation_privacy=lambda scope, value, ids: observations.append((value, ids)),
    ))
    parent = SimpleNamespace(id=PARENT, privacy_mode="private")
    facts = capture_session_facts(parent)
    parent.id, parent.privacy_mode = OTHER, "normal"
    observe_new_delegation({}, facts)
    assert observations == [("private-delegation", (PARENT,))]


def test_background_enqueue_is_disabled_by_default(api):
    response = api.client.post("/engine/chat/delegations", json={
        "request_id": str(uuid.uuid4()), "task": "task", "focus": "research",
    }, headers=_headers())
    assert response.status_code == 503


def test_catalog_is_loaded_from_api_runtime_package(monkeypatch):
    from aria_engine.tickets.delegation_guard import _declared_targets

    monkeypatch.setitem(sys.modules, "src", None)
    monkeypatch.setitem(sys.modules, "agents_sync", SimpleNamespace(declared_agents=lambda: {
        "creator": {"delegate_focus": ["research"], "isolated": False},
        "isolated": {"delegate_focus": ["private"], "isolated": True},
    }))
    assert _declared_targets() == {"creator"}


def test_ambiguous_cancel_does_not_claim_it_was_not_recorded(api, monkeypatch):
    from aria_engine import tool_registry
    from routers import ticket_queue
    from sqlalchemy.exc import DBAPIError

    store = _QueueStore()
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: SimpleNamespace(_db_factory=lambda: store)
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    request_id = str(uuid.uuid4())
    response = api.client.post("/engine/chat/delegations", json={
        "request_id": request_id, "task": "Check the facts.", "focus": "research",
    }, headers=_headers())
    assert response.status_code == 202
    assert api.client.get("/engine/chat/delegations", headers=_headers()).json()["entries"][0]["request_id"] == request_id
    assert len(api.client.get("/engine/chat/delegations", params={"request_id": request_id},
                              headers=_headers()).json()["entries"]) == 1
    assert api.client.get("/engine/chat/delegations", params={"request_id": str(uuid.uuid4())},
                          headers=_headers()).json()["entries"] == []
    monkeypatch.setattr(store, "commit", AsyncMock(side_effect=DBAPIError("COMMIT", {}, OSError())))
    response = api.client.post(f"/engine/chat/delegations/{response.json()['entry']}/cancel", headers=_headers())
    assert response.status_code == 503
    assert "Could not confirm cancellation" in response.json()["detail"]


def test_queued_chat_claim_creates_one_scoped_child_before_any_model_call(api, monkeypatch):
    from aria_engine import tool_registry
    from db.models import TicketQueueEntry
    from routers import ticket_queue

    store = _QueueStore()
    entry = TicketQueueEntry(
        id=uuid.uuid4(), entry_kind="chat", ticket_id=None, queued_by="aria", queued_by_session=PARENT,
        state="queued", request_class="agent", agent_id="creator", focus="research", move_to="chat",
        work_request_id=uuid.uuid4(), work_payload={"task": "Check the facts.", "focus": "research",
                                                    "tools": [], "model": None, "session_id": None,
                                                    "parent_owner": "owner", "parent_sensitivity": "personal"},
        paths=[], attempts=0,
    )
    store.entries.append(entry)
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    async def allowance_before_locks(_entry):
        assert not any("FOR UPDATE" in sql for sql in store.statements)
        return ""
    monkeypatch.setattr(ticket_queue, "_allowance_waits", allowance_before_locks)
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    claimed = asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    assert claimed["entry_kind"] == "chat" and claimed["session_id"] == str(entry.session_id)
    assert entry.state == "claimed" and entry.attempts == 1
    child = store.sessions[entry.session_id]
    assert child.active_turns == {str(entry.reserved_turn_id): "running"}
    assert claimed["claim_generation"] == str(entry.claim_generation)
    assert claimed["reserved_turn_id"] == str(entry.reserved_turn_id)
    assert "Check the facts." not in json.dumps(entry.claim_context)
    assert child.agent_id == "creator" and child.metadata_json["started_by_session"] == str(PARENT)
    assert child.metadata_json["request_class"] == "agent"
    assert any("ticket_queue.id =" in sql and "FOR UPDATE SKIP LOCKED" in sql for sql in store.statements)
    assert asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None)) is None
    assert len(store.sessions) == 3


def test_private_claim_inherits_privacy_and_does_not_store_task_in_title(api, monkeypatch):
    from aria_engine import tool_registry
    from db.models import TicketQueueEntry
    from routers import ticket_queue

    store = _QueueStore()
    store.sessions[PARENT].privacy_mode = "private"
    entry = TicketQueueEntry(
        id=uuid.uuid4(), entry_kind="chat", ticket_id=None, queued_by="aria", queued_by_session=PARENT,
        state="queued", request_class="agent", agent_id="creator", focus="research", move_to="chat",
        work_request_id=uuid.uuid4(), work_payload={"task": "private task", "focus": "research",
                                                    "tools": [], "model": None, "session_id": None,
                                                    "parent_owner": "owner", "parent_sensitivity": "personal"},
        paths=[], attempts=0,
    )
    store.entries.append(entry)
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    claim = asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    assert claim is not None
    child = store.sessions[entry.session_id]
    assert child.privacy_mode == "private"
    assert child.title == "Private session"
    assert "private task" not in child.title
    assert child.metadata_json["started_by_session"] == str(PARENT)


@pytest.mark.parametrize("kind", ["unadopted", "no_final", "abandoned", "mismatched_content",
                                  "wrong_turn", "duplicate_final"])
def test_unproven_specialist_completion_cannot_be_recorded(api, monkeypatch, kind):
    from fastapi import HTTPException
    from aria_engine import tool_registry
    from db.models import TicketQueueEntry
    from routers import ticket_queue

    store = _QueueStore()
    entry = TicketQueueEntry(
        id=uuid.uuid4(), entry_kind="chat", ticket_id=None, queued_by="aria", queued_by_session=PARENT,
        state="queued", request_class="agent", agent_id="creator", focus="research", move_to="chat",
        work_request_id=uuid.uuid4(), work_payload={"task": "Check the facts.", "focus": "research",
                                                    "tools": [], "model": None, "session_id": None,
                                                    "parent_owner": "owner", "parent_sensitivity": "personal"},
        paths=[], attempts=0,
    )
    store.entries.append(entry)
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    claim = asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    if kind == "no_final":
        entry.reservation_adopted_at = datetime.now(timezone.utc)
    elif kind in ("abandoned", "mismatched_content", "wrong_turn", "duplicate_final"):
        _record_fake_durable_final(store, entry, "Actual.", resolution="abandoned" if kind == "abandoned" else None)
        if kind == "wrong_turn":
            store.child_messages[-1].metadata_json["turn_id"] = str(uuid.uuid4())
        elif kind == "duplicate_final":
            _record_fake_durable_final(store, entry, "Actual.")
    report = SimpleNamespace(idempotency_key=claim["idempotency_key"], status="done", content="Reported.",
                             artifacts=[], error=None)
    with pytest.raises(HTTPException) as error:
        asyncio.run(ticket_queue._finish_chat_entry(store, entry.id, report))
    assert error.value.status_code == 409 and entry.state == "claimed"
    assert store.messages == []


@pytest.mark.parametrize("change", ["none", "continuation", "parent_scope", "child_owner", "starter",
                                     "class", "focus", "child_link", "tools", "lease", "adopted",
                                     "undeclared", "isolated", "model_mismatch", "model_drift", "budget_drift",
                                     "prompt_drift", "payload_drift", "limit_drift", "missing_model"])
def test_reserved_claim_validation_reconstructs_prompt_and_fails_closed(api, monkeypatch, change):
    from aria_engine.tickets import delegation_guard as guard

    parent = SimpleNamespace(id=PARENT, agent_id="aria", status="active", privacy_mode="normal",
                             owner_id="owner", sensitivity="personal", delegation_request_class="agent")
    child_id = uuid.uuid4()
    child = SimpleNamespace(id=child_id, agent_id="creator", status="active", privacy_mode="normal",
                            owner_id="owner", sensitivity="internal", provenance="owner_chat", model="test",
                            session_type="scoped", temperature=0.2, max_tokens=1000, context_window=50,
                            delegation_request_class="agent",
                            system_prompt="system", metadata_json={"started_by_session": str(PARENT),
                                                                  "request_class": "agent", "tool_budget": {}})
    payload = {"task": "Check the facts.", "focus": "research", "tools": [], "model": None,
               "session_id": None, "parent_owner": "owner", "parent_sensitivity": "personal"}
    entry = SimpleNamespace(entry_kind="chat", ticket_id=None, state="claimed", queued_by_session=PARENT,
                            queued_by="aria", session_id=child_id, agent_id="creator", focus="research",
                            request_class="agent", lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
                            reservation_adopted_at=None, work_payload=payload)
    if change == "continuation":
        payload["session_id"] = str(child_id)
    entry.claim_context = guard.claim_context(child, payload)
    if change == "parent_scope":
        parent.sensitivity = "internal"
    elif change == "child_owner":
        child.owner_id = "other"
    elif change == "starter":
        child.metadata_json["started_by_session"] = str(OTHER)
    elif change == "class":
        entry.request_class = "other"
    elif change == "focus":
        payload["focus"] = "other"
    elif change == "child_link":
        payload["session_id"] = str(OTHER)
    elif change == "tools":
        payload["tools"] = ["x" * 201]
    elif change == "lease":
        entry.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    elif change == "adopted":
        entry.reservation_adopted_at = datetime.now(timezone.utc)
    elif change == "model_mismatch":
        payload["model"] = "allowed"
        entry.claim_context = guard.claim_context(child, payload)
        monkeypatch.setattr(AgentManagerSkill, "_delegation_model", lambda self, model: ("allowed", None))
    elif change == "model_drift":
        child.model = "different"
    elif change == "missing_model":
        child.model = None
    elif change == "budget_drift":
        child.metadata_json["tool_budget"] = {"max_seconds": 999}
    elif change == "prompt_drift":
        child.system_prompt = "changed"
    elif change == "payload_drift":
        payload["task"] = "Changed task."
    elif change == "limit_drift":
        child.max_tokens = 2000
    monkeypatch.setattr(guard, "_declared_targets", lambda: set() if change == "undeclared" else {"creator"})
    monkeypatch.setattr(guard, "is_agent_isolated", AsyncMock(return_value=change == "isolated"))
    coroutine = guard.validate_reserved_claim(object(), parent, child, entry, datetime.now(timezone.utc))
    if change in ("none", "continuation"):
        expected = payload["task"] if change == "continuation" else AgentManagerSkill.DELEGATE_RULES + payload["task"]
        assert asyncio.run(coroutine) == expected
    else:
        with pytest.raises(guard.ReservationRefused):
            asyncio.run(coroutine)


@pytest.mark.parametrize("status,expected_state", [("done", "closed"), ("unknown", "unknown")])
def test_chat_claim_result_is_recorded_once_without_parent_assistant_message(api, monkeypatch, status, expected_state):
    from aria_engine import tool_registry
    from db.models import TicketQueueEntry
    from routers import ticket_queue

    store = _QueueStore()
    entry = TicketQueueEntry(
        id=uuid.uuid4(), entry_kind="chat", ticket_id=None, queued_by="aria", queued_by_session=PARENT,
        state="queued", request_class="agent", agent_id="creator", focus="research", move_to="chat",
        work_request_id=uuid.uuid4(), work_payload={"task": "Check the facts.", "focus": "research",
                                                    "tools": [], "model": None, "session_id": None,
                                                    "parent_owner": "owner", "parent_sensitivity": "personal"},
        paths=[], attempts=0,
    )
    store.entries.append(entry)
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    claimed = asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    if status == "done":
        _record_fake_durable_final(store, entry, "<script>")
    report = SimpleNamespace(idempotency_key=claimed["idempotency_key"], status=status, content="<script>",
                             artifacts=[], error=None)
    first = asyncio.run(ticket_queue._finish_chat_entry(store, entry.id, report))
    repeated = asyncio.run(ticket_queue._finish_chat_entry(store, entry.id, report))
    assert first["state"] == expected_state and not first["repeated"] and repeated["repeated"]
    assert store.messages == []
    assert first["result"]["content"] == "<script>"
    assert (entry.ended_at is None) == (status == "unknown")
    if status == "unknown":
        _record_fake_durable_final(store, entry, "Finished.")
        late = SimpleNamespace(idempotency_key=claimed["idempotency_key"], status="done", content="Finished.",
                               artifacts=[], error=None)
        assert asyncio.run(ticket_queue._finish_chat_entry(store, entry.id, late))["state"] == "closed"
        assert store.messages == [] and entry.work_result["content"] == "Finished."


@pytest.mark.parametrize("scenario", [
    "expired_final", "unknown_final", "expired_missing", "unexpired_final", "expired_abandoned",
    "generation_changed", "turn_changed", "lease_renewed",
])
def test_chat_recovery_never_reexecutes_and_fences_stale_observations(api, monkeypatch, scenario):
    from fastapi import HTTPException
    from aria_engine import tool_registry
    from db.models import TicketQueueEntry
    from routers import ticket_queue

    store = _QueueStore()
    entry = TicketQueueEntry(
        id=uuid.uuid4(), entry_kind="chat", ticket_id=None, queued_by="aria", queued_by_session=PARENT,
        state="queued", request_class="agent", agent_id="creator", focus="research", move_to="chat",
        work_request_id=uuid.uuid4(), work_payload={"task": "Check the facts.", "focus": "research",
                                                    "tools": [], "model": None, "session_id": None,
                                                    "parent_owner": "owner", "parent_sensitivity": "personal"},
        paths=[], attempts=0,
    )
    store.entries.append(entry)
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    claim = asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    if scenario == "unknown_final":
        asyncio.run(ticket_queue._finish_chat_entry(store, entry.id, SimpleNamespace(
            idempotency_key=claim["idempotency_key"], status="unknown", content="", artifacts=[], error=None,
        )))
    if scenario != "expired_missing":
        _record_fake_durable_final(store, entry, "Finished.", artifacts=["artifact.md"],
                                   resolution="abandoned" if scenario == "expired_abandoned" else None)
    if scenario != "unexpired_final":
        entry.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    if scenario in ("generation_changed", "turn_changed", "lease_renewed"):
        original = ticket_queue._durable_chat_final

        async def change_after_read(db, current):
            final = await original(db, current)
            if scenario == "generation_changed":
                current.claim_generation = uuid.uuid4()
            elif scenario == "turn_changed":
                current.reserved_turn_id = uuid.uuid4()
            else:
                current.lease_expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
            return final

        monkeypatch.setattr(ticket_queue, "_durable_chat_final", change_after_read)
        with pytest.raises(HTTPException) as exc:
            asyncio.run(ticket_queue._recover_chat_entry(store, entry.id))
        assert exc.value.status_code == 409 and entry.state == "claimed"
        assert store.messages == []
        return
    result = asyncio.run(ticket_queue._recover_chat_entry(store, entry.id))
    if scenario == "unexpired_final":
        assert result is None and entry.state == "claimed" and store.messages == []
    elif scenario in ("expired_missing", "expired_abandoned"):
        assert result["state"] == "unknown" and entry.ended_at is None
        assert store.messages == []
    else:
        assert result["state"] == "closed" and result["result"]["content"] == "Finished."
        assert result["result"]["artifacts"] == ["artifact.md"]
        assert store.messages == []
        assert asyncio.run(ticket_queue._recover_chat_entry(store, entry.id)) is None


@pytest.mark.parametrize("scenario", [
    "unknown", "running", "running_refused", "no_ack", "not_abandoned", "unadopted",
    "wrong_generation", "wrong_turn", "existing_final",
])
def test_adopted_turn_recovery_requires_fenced_queue_and_explicit_ack(api, monkeypatch, scenario):
    from fastapi import HTTPException
    from aria_engine import tool_registry
    from db.models import TicketQueueEntry
    from routers import ticket_queue

    store = _QueueStore()
    entry = TicketQueueEntry(
        id=uuid.uuid4(), entry_kind="chat", ticket_id=None, queued_by="aria", queued_by_session=PARENT,
        state="queued", request_class="agent", agent_id="creator", focus="research", move_to="chat",
        work_request_id=uuid.uuid4(), work_payload={"task": "Check the facts.", "focus": "research",
                                                    "tools": [], "model": None, "session_id": None,
                                                    "parent_owner": "owner", "parent_sensitivity": "personal"},
        paths=[], attempts=0,
    )
    store.entries.append(entry)
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    child = store.sessions[entry.session_id]
    entry.state, entry.ended_at, entry.claim_key = "abandoned", datetime.now(timezone.utc), None
    entry.reservation_adopted_at = datetime.now(timezone.utc)
    if scenario not in ("running", "running_refused"):
        child.active_turns = {str(entry.reserved_turn_id): "unknown"}
    if scenario == "not_abandoned":
        entry.state = "unknown"
    elif scenario == "unadopted":
        entry.reservation_adopted_at = None
    elif scenario == "existing_final":
        _record_fake_durable_final(store, entry, "Already finished.")
        child.active_turns = {str(entry.reserved_turn_id): "unknown"}

    async def writer(db, session, turn, *, acknowledge_effects, allow_running):
        assert db is store and session is child and acknowledge_effects is True
        if session.active_turns == {str(turn): "running"} and allow_running is not True:
            raise RuntimeError("running turn needs acknowledgement")
        session.active_turns = {}

    writer_mock = AsyncMock(side_effect=writer)
    monkeypatch.setitem(sys.modules, "aria_engine.durable_turns", SimpleNamespace(abandon_locked_turn=writer_mock))
    kwargs = dict(
        parent_id=PARENT, entry_id=entry.id,
        claim_generation=uuid.uuid4() if scenario == "wrong_generation" else entry.claim_generation,
        turn_id=uuid.uuid4() if scenario == "wrong_turn" else entry.reserved_turn_id,
        acknowledge_effects=scenario != "no_ack", allow_running=scenario == "running",
    )
    if scenario in ("unknown", "running"):
        asyncio.run(ticket_queue._abandon_adopted_chat_turn(store, **kwargs))
        writer_mock.assert_awaited_once()
        assert child.active_turns == {} and entry.state == "abandoned"
    elif scenario == "running_refused":
        with pytest.raises(RuntimeError, match="acknowledgement"):
            asyncio.run(ticket_queue._abandon_adopted_chat_turn(store, **kwargs))
        assert child.active_turns == {str(entry.reserved_turn_id): "running"}
    else:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(ticket_queue._abandon_adopted_chat_turn(store, **kwargs))
        assert exc.value.status_code == (400 if scenario == "no_ack" else 409)
        writer_mock.assert_not_awaited()


def test_long_background_result_is_marked_truncated_in_status(api, monkeypatch):
    from aria_engine import tool_registry
    from db.models import TicketQueueEntry
    from routers import ticket_queue

    store = _QueueStore()
    entry = TicketQueueEntry(
        id=uuid.uuid4(), entry_kind="chat", ticket_id=None, queued_by="aria", queued_by_session=PARENT,
        state="queued", request_class="agent", agent_id="creator", focus="research", move_to="chat",
        work_request_id=uuid.uuid4(), work_payload={"task": "Check the facts.", "focus": "research",
                                                    "tools": [], "model": None, "session_id": None,
                                                    "parent_owner": "owner", "parent_sensitivity": "personal"},
        paths=[], attempts=0,
    )
    store.entries.append(entry)
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    claim = asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    _record_fake_durable_final(store, entry, "x" * 100001, artifacts=["a" * 10000])
    report = SimpleNamespace(idempotency_key=claim["idempotency_key"], status="done",
                             content="x" * 100001, artifacts=[], error=None)
    result = asyncio.run(ticket_queue._finish_chat_entry(store, entry.id, report))["result"]
    assert result["content_truncated"] and not result["error_truncated"] and result["artifacts_truncated"]
    assert len(result["content"]) == 100000
    assert store.messages == []


def test_background_status_is_bound_to_signed_parent(api, monkeypatch):
    from aria_engine import tool_registry
    from routers import ticket_queue

    store = _QueueStore()
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: SimpleNamespace(_db_factory=lambda: store)
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    body = {"request_id": str(uuid.uuid4()), "task": "Check the facts.", "focus": "research"}
    entry = api.client.post("/engine/chat/delegations", json=body, headers=_headers()).json()["entry"]
    own = api.client.get("/engine/chat/delegations", headers=_headers()).json()
    assert [(item["entry"], item["state"]) for item in own["entries"]] == [(entry, "queued")]
    other = api.client.get("/engine/chat/delegations", headers=_headers("creator", OTHER)).json()
    assert other["entries"] == []
    assert api.client.get("/engine/chat/delegations").status_code == 403
    store.sessions[PARENT].sensitivity = "internal"
    assert api.client.get("/engine/chat/delegations", headers=_headers()).json()["entries"] == []


@pytest.mark.parametrize("change", ["claim", "missing_child", "child_owner", "child_starter",
                                     "child_class", "child_ended", "parent_owner", "parent_class"])
def test_result_does_not_cross_changed_claim_or_session_boundaries(api, monkeypatch, change):
    from fastapi import HTTPException
    from aria_engine import tool_registry
    from db.models import TicketQueueEntry
    from routers import ticket_queue

    store = _QueueStore()
    child_id, claim_key = uuid.uuid4(), uuid.uuid4()
    child = SimpleNamespace(
        id=child_id, status="active", privacy_mode="normal", agent_id="creator",
        owner_id="owner", sensitivity="internal",
        metadata_json={"started_by_session": str(PARENT), "request_class": "agent"},
    )
    store.sessions[child_id] = child
    entry = TicketQueueEntry(
        id=uuid.uuid4(), entry_kind="chat", ticket_id=None, queued_by="aria", queued_by_session=PARENT,
        state="claimed", request_class="agent", agent_id="creator", focus="research", move_to="chat",
        work_request_id=uuid.uuid4(), work_payload={"parent_owner": "owner", "parent_sensitivity": "personal"},
        paths=[], attempts=1, session_id=child_id, claim_key=claim_key,
    )
    store.entries.append(entry)
    if change == "missing_child":
        del store.sessions[child_id]
    elif change == "child_owner":
        child.owner_id = "other"
    elif change == "child_starter":
        child.metadata_json["started_by_session"] = str(OTHER)
    elif change == "child_class":
        child.metadata_json["request_class"] = "other"
    elif change == "child_ended":
        child.status = "ended"
    elif change == "parent_owner":
        store.sessions[PARENT].owner_id = "other"
    elif change == "parent_class":
        store.sessions[PARENT].sensitivity = "internal"
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    report = SimpleNamespace(idempotency_key=str(uuid.uuid4() if change == "claim" else claim_key),
                             status="done", content="result", artifacts=[], error=None)
    with pytest.raises(HTTPException) as error:
        asyncio.run(ticket_queue._finish_chat_entry(store, entry.id, report))
    assert error.value.status_code == (503 if change == "missing_child" else 409)
    assert entry.state == "claimed" and store.messages == []


def test_internal_worker_runs_queued_chat_and_exposes_result_in_status(api, monkeypatch):
    from aria_engine import tool_registry
    from background_delegation import BackgroundDelegationWorker
    from routers import ticket_queue

    store = _QueueStore()
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: engine
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(engine_chat, "_get_engine", lambda: engine)
    monkeypatch.setattr(engine_chat, "_get_prompt_assembler", lambda: None)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    body = {"request_id": str(uuid.uuid4()), "task": "Check the facts.", "focus": "research"}
    api.client.post("/engine/chat/delegations", json=body, headers=_headers())
    context_marker = contextvars.ContextVar("test_marker", default="clean")
    context_marker.set("caller")
    monkeypatch.setitem(sys.modules, "aria_engine.durable_turns", SimpleNamespace(
        QueueReservation=lambda **kwargs: SimpleNamespace(**kwargs),
    ))

    async def fake_turn(*, session_id, content, reservation):
        assert context_marker.get() == "clean"
        assert session_id == store.entries[0].session_id and reservation.parent_session_id == PARENT
        assert reservation.turn_id == store.entries[0].reserved_turn_id
        assert content.endswith("Check the facts.")
        _record_fake_durable_final(store, store.entries[0], "Evidence found.")
        return SimpleNamespace(content="Evidence found.", finish_reason="stop", tool_calls=[], tool_results=[])

    engine.send_message = AsyncMock(side_effect=fake_turn)
    worker = BackgroundDelegationWorker(engine, None)
    worker._batch = AsyncMock(return_value=[(NOW, store.entries[0].id)])
    assert asyncio.run(worker.tick()) is True
    engine.send_message.assert_awaited_once()
    assert store.entries[0].state == "closed"
    assert store.messages == []
    status = api.client.get("/engine/chat/delegations", headers=_headers()).json()["entries"][0]
    assert status["state"] == "closed" and status["result"]["content"] == "Evidence found."


@pytest.mark.parametrize("missing_schema,capability,completion", [
    (None, 1, 1), (0, 1, 1), (1, 1, 1), (2, 1, 1), (3, 1, 1),
    (4, 1, 1), (None, None, 1), (None, 1, None),
])
def test_worker_start_requires_durable_origin_writer_and_schema(
    api, monkeypatch, missing_schema, capability, completion,
):
    import aria_engine
    from background_delegation import BackgroundDelegationWorker

    class Store:
        def __init__(self):
            self.reads = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def execute(self, statement):
            if self.reads == missing_schema:
                if self.reads == 4:
                    return SimpleNamespace(scalar_one=lambda: 4)
                raise RuntimeError("origin schema unavailable")
            self.reads += 1
            return SimpleNamespace(scalar_one=lambda: 5)

    async def send_message(*, reservation):
        pass

    writer = SimpleNamespace(
        QueueReservation=object, DURABLE_TURN_ORIGIN_VERSION=capability,
        DURABLE_TURN_COMPLETION_VERSION=completion,
    )
    monkeypatch.setitem(sys.modules, "aria_engine.durable_turns", writer)
    monkeypatch.setattr(aria_engine, "durable_turns", writer, raising=False)
    worker = BackgroundDelegationWorker(SimpleNamespace(_db_factory=Store, send_message=send_message), None)

    async def scenario():
        if missing_schema is None and capability == 1 and completion == 1:
            await worker.start()
            assert len(worker._tasks) == 2
            await worker.stop()
        else:
            expected = ("reservation writer" if capability != 1 or completion != 1 else
                        "provenance triggers" if missing_schema == 4 else "schema unavailable")
            with pytest.raises(RuntimeError, match=expected):
                await worker.start()
            assert worker._tasks == []

    asyncio.run(scenario())


def test_timed_out_worker_records_unknown_and_recovers_late_final(api, monkeypatch):
    from aria_engine import allowance, tool_registry, turns_in_progress
    from background_delegation import BackgroundDelegationWorker
    from routers import ticket_queue

    store = _QueueStore()
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: engine
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    monkeypatch.setitem(sys.modules, "aria_engine.durable_turns", SimpleNamespace(
        QueueReservation=lambda **kwargs: SimpleNamespace(**kwargs),
    ))
    api.client.post("/engine/chat/delegations", json={
        "request_id": str(uuid.uuid4()), "task": "Check the facts.", "focus": "research",
    }, headers=_headers())
    entry = store.entries[0]
    claim = asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    claim["timeout_seconds"] = 0.01

    async def scenario():
        release = asyncio.Event()

        async def fake_turn(*, session_id, content, reservation):
            assert allowance.class_of_running_turn(session_id) == "agent"
            assert turns_in_progress.is_running(session_id)
            entry.reservation_adopted_at = datetime.now(timezone.utc)
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                await release.wait()
                _record_fake_durable_final(store, entry, "Late answer.")
                return SimpleNamespace(content="Late answer.", finish_reason="stop", tool_calls=[], tool_results=[])

        engine.send_message = AsyncMock(side_effect=fake_turn)
        worker = BackgroundDelegationWorker(engine, None)
        await worker._execute(claim)
        assert entry.state == "unknown" and entry.attempts == 1
        assert await worker.tick() is False and engine.send_message.await_count == 1
        release.set()
        while worker._late_tasks:
            await asyncio.sleep(0)
        assert not turns_in_progress.is_running(entry.session_id)
        assert (await ticket_queue._recover_chat_entry(store, entry.id))["state"] == "closed"
        assert entry.attempts == 1 and store.messages == [] and entry.work_result["content"] == "Late answer."

    asyncio.run(scenario())


def test_legacy_executor_routes_do_not_access_chat_claims(api, monkeypatch):
    from fastapi import HTTPException
    from db.models import TicketQueueEntry
    from routers import ticket_queue
    from schemas.requests import ExecutorResult

    store = _QueueStore()
    entry = TicketQueueEntry(id=uuid.uuid4(), entry_kind="chat", ticket_id=None, state="queued")
    store.entries.append(entry)
    monkeypatch.setattr(ticket_queue, "_reclaim", AsyncMock(return_value=[]))
    monkeypatch.setattr(ticket_queue, "_woken", AsyncMock(return_value=[]))
    answer = asyncio.run(ticket_queue.claim_next(SimpleNamespace(headers={}), store))
    assert answer["claimed"] is None and entry.state == "queued"
    with pytest.raises(HTTPException) as exc:
        asyncio.run(ticket_queue.close_entry(
            str(entry.id), ExecutorResult(idempotency_key=str(uuid.uuid4()), status="unknown"),
            SimpleNamespace(headers={}), store,
        ))
    assert exc.value.status_code == 404


def test_expired_chat_lease_becomes_unknown_not_requeued_and_accepts_late_result(api, monkeypatch):
    from aria_engine import tool_registry
    from routers import ticket_queue
    from schemas.requests import ExecutorResult

    store = _QueueStore()
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: engine
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(engine_chat, "_get_engine", lambda: engine)
    monkeypatch.setattr(engine_chat, "_get_prompt_assembler", lambda: None)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(ticket_queue, "_reclaim", AsyncMock(return_value=[]))
    monkeypatch.setattr(ticket_queue, "_woken", AsyncMock(return_value=[]))
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    api.client.post("/engine/chat/delegations", json={
        "request_id": str(uuid.uuid4()), "task": "Check the facts.", "focus": "research",
    }, headers=_headers())
    entry = store.entries[0]
    claim = asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    entry.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    before = api.client.get("/engine/chat/delegations", headers=_headers()).json()["entries"][0]
    assert before["state"] == "unknown" and entry.state == "claimed"
    answer = asyncio.run(ticket_queue._recover_chat_entry(store, entry.id))
    assert answer["state"] == "unknown" and entry.state == "unknown" and entry.ended_at is None
    assert entry.attempts == 1 and store.messages == []
    _record_fake_durable_final(store, entry, "Finished.")
    late = ExecutorResult(idempotency_key=claim["idempotency_key"], status="done", content="Finished.")
    assert asyncio.run(ticket_queue._finish_chat_entry(store, entry.id, late))["state"] == "closed"
    assert entry.attempts == 1 and store.messages == [] and entry.work_result["content"] == "Finished."


def test_completed_specialist_can_be_continued_but_not_while_busy(api, monkeypatch):
    from aria_engine import tool_registry
    from routers import ticket_queue
    from schemas.requests import ExecutorResult

    store = _QueueStore()
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: engine
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    first = {"request_id": str(uuid.uuid4()), "task": "Check the facts.", "focus": "research"}
    assert api.client.post("/engine/chat/delegations", json=first, headers=_headers()).status_code == 202
    entry = store.entries[0]
    claim = asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    _record_fake_durable_final(store, entry, "Finished.")
    asyncio.run(ticket_queue._finish_chat_entry(store, entry.id, ExecutorResult(
        idempotency_key=claim["idempotency_key"], status="done", content="Finished.",
    )))
    followup = {"request_id": str(uuid.uuid4()), "task": "Please expand.", "focus": "research",
                "session_id": claim["session_id"]}
    assert api.client.post("/engine/chat/delegations", json=followup, headers=_headers()).status_code == 202
    competing = api.client.post("/engine/chat/delegations",
                                json={**followup, "request_id": str(uuid.uuid4())}, headers=_headers())
    assert competing.status_code == 409
    second = store.entries[-1]
    child = store.sessions[entry.session_id]
    child.active_turns = {str(uuid.uuid4()): "running"}
    assert asyncio.run(ticket_queue._claim_chat_entry(store, second.id, engine, None)) is None
    assert second.state == "queued" and second.attempts == 0
    child.active_turns = {}
    claim2 = asyncio.run(ticket_queue._claim_chat_entry(store, second.id, engine, None))
    assert claim2["session_id"] == claim["session_id"] and claim2["prompt"] == "Please expand."
    assert len(store.sessions) == 3


def test_blocked_background_claim_does_not_block_ticket_queue(api, monkeypatch):
    from aria_engine import tool_registry
    from routers import ticket_queue

    store = _QueueStore()
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: engine
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(engine_chat, "_get_engine", lambda: engine)
    monkeypatch.setattr(engine_chat, "_get_prompt_assembler", lambda: None)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(ticket_queue, "_reclaim", AsyncMock(return_value=[]))
    monkeypatch.setattr(ticket_queue, "_woken", AsyncMock(return_value=[]))
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    api.client.post("/engine/chat/delegations", json={
        "request_id": str(uuid.uuid4()), "task": "Check the facts.", "focus": "research",
    }, headers=_headers())
    monkeypatch.setattr(ticket_queue, "_claim_chat_entry", AsyncMock(return_value=None))
    next_ticket = AsyncMock(return_value=None)
    monkeypatch.setattr(ticket_queue, "_next_queued", next_ticket)
    asyncio.run(ticket_queue.claim_next(SimpleNamespace(headers={}), store))
    next_ticket.assert_awaited_once()
    ticket_queue._claim_chat_entry.assert_not_awaited()


def test_blocked_background_claim_does_not_block_next_background_job(api, monkeypatch):
    from aria_engine import tool_registry
    from background_delegation import BackgroundDelegationWorker
    from routers import ticket_queue

    store = _QueueStore()
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: engine
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(engine_chat, "_get_engine", lambda: engine)
    monkeypatch.setattr(engine_chat, "_get_prompt_assembler", lambda: None)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(ticket_queue, "_reclaim", AsyncMock(return_value=[]))
    monkeypatch.setattr(ticket_queue, "_woken", AsyncMock(return_value=[]))
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    for task in ("first", "second"):
        api.client.post("/engine/chat/delegations", json={
            "request_id": str(uuid.uuid4()), "task": task, "focus": "research",
        }, headers=_headers())
    claim = AsyncMock(side_effect=[None, {"entry": str(store.entries[1].id)}])
    monkeypatch.setattr(ticket_queue, "_claim_chat_entry", claim)
    worker = BackgroundDelegationWorker(engine, None)
    worker._batch = AsyncMock(return_value=[(NOW, row.id) for row in store.entries])
    worker._execute = AsyncMock()
    assert asyncio.run(worker.tick())
    assert worker._execute.await_args.args[0]["entry"] == str(store.entries[1].id) and claim.await_count == 2


@pytest.mark.parametrize("already_started", [False, True])
def test_cancel_only_withdraws_own_unstarted_work_once(api, monkeypatch, already_started):
    from aria_engine import tool_registry
    from routers import ticket_queue

    store = _QueueStore()
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: engine
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    queued = api.client.post("/engine/chat/delegations", json={
        "request_id": str(uuid.uuid4()), "task": "Check the facts.", "focus": "research",
    }, headers=_headers()).json()
    entry = store.entries[0]
    if already_started:
        asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    path = f"/engine/chat/delegations/{queued['entry']}/cancel"
    assert api.client.post(path, headers=_headers("creator", OTHER)).status_code == 404
    response = api.client.post(path, headers=_headers())
    if already_started:
        assert response.status_code == 409 and entry.state == "claimed" and entry.ended_at is None
    else:
        assert response.status_code == 200 and response.json()["state"] == "withdrawn"
        assert entry.ended_at is not None
        assert asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None)) is None
        assert api.client.post(path, headers=_headers()).json()["repeated"] is True
        assert store.messages == []


@pytest.mark.parametrize("kind", ["unknown", "expired"])
def test_explicit_abandonment_fences_late_result_without_claiming_work_stopped(api, monkeypatch, kind):
    from fastapi import HTTPException
    from aria_engine import tool_registry
    from routers import ticket_queue
    from schemas.requests import ExecutorResult

    store = _QueueStore()
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: engine
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    api.client.post("/engine/chat/delegations", json={
        "request_id": str(uuid.uuid4()), "task": "Check the facts.", "focus": "research",
    }, headers=_headers())
    entry = store.entries[0]
    claim = asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    path = f"/engine/chat/delegations/{entry.id}/cancel"
    assert api.client.post(path, json={"abandon_unknown": True}, headers=_headers()).status_code == 409
    if kind == "unknown":
        entry.state = "unknown"
    else:
        entry.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert api.client.post(path, headers=_headers()).status_code == 409
    response = api.client.post(path, json={"abandon_unknown": True}, headers=_headers())
    assert response.status_code == 200 and response.json()["state"] == "abandoned"
    assert entry.claim_key is None and entry.ended_at is not None
    assert store.sessions[entry.session_id].active_turns == {}
    assert store.messages == []
    assert api.client.post(path, json={"abandon_unknown": True}, headers=_headers()).json()["repeated"]
    before = len(store.messages)
    late = ExecutorResult(idempotency_key=claim["idempotency_key"], status="done", content="Finished.")
    with pytest.raises(HTTPException) as error:
        asyncio.run(ticket_queue._finish_chat_entry(store, entry.id, late))
    assert error.value.status_code == 409 and len(store.messages) == before


@pytest.mark.parametrize("adopted", [False, True])
def test_abandonment_never_clears_an_adopted_or_unmatched_turn_marker(api, monkeypatch, adopted):
    from aria_engine import tool_registry
    from routers import ticket_queue

    store = _QueueStore()
    engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                    default_max_tokens=1000), _db_factory=lambda: store)
    api.client.app.dependency_overrides[engine_chat._get_engine] = lambda: engine
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(ticket_queue, "_allowance_waits", AsyncMock(return_value=""))
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))
    api.client.post("/engine/chat/delegations", json={
        "request_id": str(uuid.uuid4()), "task": "Check the facts.", "focus": "research",
    }, headers=_headers())
    entry = store.entries[0]
    asyncio.run(ticket_queue._claim_chat_entry(store, entry.id, engine, None))
    child = store.sessions[entry.session_id]
    entry.state = "unknown"
    if adopted:
        entry.reservation_adopted_at = datetime.now(timezone.utc)
    else:
        child.active_turns = {str(uuid.uuid4()): "running"}
    marker = dict(child.active_turns)
    response = api.client.post(f"/engine/chat/delegations/{entry.id}/cancel",
                               json={"abandon_unknown": True}, headers=_headers())
    assert response.status_code == (200 if adopted else 409)
    assert child.active_turns == marker
    assert entry.state == ("abandoned" if adopted else "unknown")


def test_snapshot_bounds_and_untrusted_output_are_explicit(api):
    for i in range(3):
        created = NOW + timedelta(seconds=2 * i + 2)
        api.store.rows.append(_row(
            PARENT, uuid.uuid4(), "agent_manager__send_to_agent", "<script>" + "x" * 10000,
            call_id=f"call-{i}", created_at=created,
        ))
    result = api.client.get(PATH, params={"limit": 1}, headers=_headers()).json()
    assert result["has_more"] is True
    assert result["events"][0]["content_truncated"] is True
    assert result["events"][0]["content"].startswith("<script>")
    assert len(result["events"][0]["content"]) == 8192
    assert api.client.get(PATH, params={"limit": 0}, headers=_headers()).status_code == 422


def test_private_or_mismatched_stored_agent_returns_no_records(api):
    api.store.sessions[PARENT] = ("aria", "private", "personal")
    assert api.client.get(PATH, headers=_headers()).json()["events"] == []
    api.store.sessions[PARENT] = ("creator", "normal", "personal")
    assert api.client.get(PATH, headers=_headers()).json()["events"] == []
    api.store.sessions[PARENT] = ("aria", "normal", "secret")
    assert api.client.get(PATH, headers=_headers()).json()["events"] == []
    api.store.sessions[PARENT] = ("aria", "normal", "unknown")
    assert api.client.get(PATH, headers=_headers()).json()["events"] == []
    api.store.sessions[PARENT] = ("aria", "normal", None)
    assert api.client.get(PATH, headers=_headers()).json()["events"] == []


@pytest.mark.parametrize("sensitivity", ["public", "internal", "personal"])
def test_catalog_allows_parent_agent_work_and_owner_chat_classes(api, sensitivity):
    api.store.sessions[PARENT] = ("aria", "normal", sensitivity)
    assert len(api.client.get(PATH, headers=_headers()).json()["events"]) == 1


def test_isolated_agent_is_refused_before_reading_parent_messages(api):
    api.store.isolated = True
    assert api.client.get(PATH, headers=_headers()).status_code == 403
    assert api.store.reads == []


def test_unknown_isolation_or_missing_registry_is_fail_closed(api):
    api.store.isolation_unknown = True
    assert api.client.get(PATH, headers=_headers()).status_code == 403
    api.store.isolation_unknown = False
    api.store.registered = False
    assert api.client.get(PATH, headers=_headers()).json()["events"] == []
    assert api.store.reads == []


def test_isolation_change_between_reads_returns_no_events(api):
    api.store.isolate_before_message_read = True
    assert api.client.get(PATH, headers=_headers()).json()["events"] == []


def test_registry_read_error_does_not_read_messages(api):
    api.store.parent_select_error = True
    with pytest.raises(RuntimeError, match="fake registry read failed"):
        api.client.get(PATH, headers=_headers())
    assert api.store.reads == []


def test_parent_deleted_after_scope_read_returns_no_events(api):
    api.store.delete_before_message_read = True
    assert api.client.get(PATH, headers=_headers()).json()["events"] == []


def test_parent_owner_changed_after_scope_read_returns_no_events(api):
    api.store.change_owner_before_message_read = True
    assert api.client.get(PATH, headers=_headers()).json()["events"] == []


def test_inflight_read_can_observe_parent_before_concurrent_deletion(api):
    api.store.delete_after_message_read = True
    result = api.client.get(PATH, headers=_headers()).json()
    assert len(result["events"]) == 1
    assert api.client.get(PATH, headers=_headers()).json()["events"] == []


def test_signature_nonce_is_verified_once_and_cannot_be_replayed(api, monkeypatch):
    verify = AsyncMock(wraps=deps.verified_caller)
    monkeypatch.setattr(deps, "verified_caller", verify)
    headers = _headers()
    assert api.client.get(PATH, headers=headers).status_code == 200
    assert verify.await_count == 1
    assert api.client.get(PATH, headers=headers).status_code == 403
    assert verify.await_count == 2
    assert api.store.reads == [PARENT]


def test_spoofed_name_and_unmatched_call_id_are_excluded(api):
    spoofed = _row(PARENT, uuid.uuid4(), "other__tool", "spoofed",
                   call_id="unmatched", created_at=NOW + timedelta(seconds=4))
    spoofed.tool_results[0]["name"] = "agent_manager__send_to_agent"
    api.store.rows.append(spoofed)
    result = api.client.get(PATH, headers=_headers()).json()
    assert [event["event_id"] for event in result["events"]] == [str(uuid.uuid5(EVENT, "0"))]


def test_ambiguous_duplicate_tool_call_ids_are_not_attributed(api):
    ambiguous = _row(PARENT, uuid.uuid4(), "agent_manager__send_to_agent", "uncertain",
                     created_at=NOW + timedelta(seconds=1))
    ambiguous.tool_calls.append(dict(ambiguous.tool_calls[0]))
    api.store.rows.append(ambiguous)
    result = api.client.get(PATH, headers=_headers()).json()
    assert [event["event_id"] for event in result["events"]] == [str(uuid.uuid5(EVENT, "0"))]


def test_ambiguous_duplicate_result_ids_are_not_attributed(api):
    ambiguous = _row(PARENT, uuid.uuid4(), "agent_manager__send_to_agent", "uncertain",
                     created_at=NOW + timedelta(seconds=1))
    ambiguous.tool_results.append(dict(ambiguous.tool_results[0]))
    api.store.rows.append(ambiguous)
    result = api.client.get(PATH, headers=_headers()).json()
    assert [event["event_id"] for event in result["events"]] == [str(uuid.uuid5(EVENT, "0"))]


def test_missing_or_malformed_call_lineage_is_not_attributed(api):
    row = _row(PARENT, uuid.uuid4(), "agent_manager__send_to_agent", "unproved",
               created_at=NOW + timedelta(seconds=1))
    row.tool_calls = [{"id": "call-1", "function": None}]
    api.store.rows.append(row)
    result = api.client.get(PATH, headers=_headers()).json()
    assert [event["event_id"] for event in result["events"]] == [str(uuid.uuid5(EVENT, "0"))]


def test_oversized_result_list_is_omitted_and_reported(api):
    row = _row(PARENT, uuid.uuid4(), "agent_manager__send_to_agent", "uncertain",
               created_at=NOW + timedelta(seconds=1))
    row.tool_results *= 201
    api.store.rows.append(row)
    result = api.client.get(PATH, headers=_headers()).json()
    assert [event["event_id"] for event in result["events"]] == [str(uuid.uuid5(EVENT, "0"))]
    assert result["has_more"] is True


def test_scan_bound_is_reported_without_claiming_a_cursor(api):
    api.store.rows.extend(
        _row(PARENT, uuid.uuid4(), "other__tool", "not a delegation",
             created_at=NOW + timedelta(seconds=i + 1))
        for i in range(101)
    )
    result = api.client.get(PATH, headers=_headers()).json()
    assert result["events"] == [] and result["has_more"] is True
    assert "no lossless cursor" in result["note"] and "cursor" not in result


def test_duplicate_ids_are_returned_once(api):
    api.store.rows.append(api.store.rows[0])
    result = api.client.get(PATH, headers=_headers()).json()
    assert [event["event_id"] for event in result["events"]] == [str(uuid.uuid5(EVENT, "0"))]


def test_late_older_commit_does_not_claim_a_lossless_cursor(api):
    first = api.client.get(PATH, params={"limit": 1}, headers=_headers()).json()
    older = _row(PARENT, uuid.uuid4(), "agent_manager__send_to_agent", "late",
                 created_at=NOW - timedelta(seconds=1))
    api.store.rows.append(older)
    second = api.client.get(PATH, params={"limit": 1}, headers=_headers()).json()
    assert second["events"] == first["events"] and second["has_more"]
    assert "cursor" not in second


def test_skill_reads_only_the_server_derived_session():
    skill = AgentManagerSkill(SkillConfig(name="agent_manager"))
    skill._api = SimpleNamespace(get=AsyncMock(return_value=SkillResult.ok({"events": []})))
    result = asyncio.run(skill.read_delegation_events(limit=3))
    assert result.success and result.data == {"events": []}
    skill._api.get.assert_awaited_once_with(PATH, params={"limit": 3})


def test_background_skill_preserves_request_id_for_uncertain_submissions():
    skill = AgentManagerSkill(SkillConfig(name="agent_manager"))
    request_id, child_id = str(uuid.uuid4()), str(uuid.uuid4())
    skill._api = SimpleNamespace(
        post=AsyncMock(return_value=SkillResult.fail("connection lost")),
        get=AsyncMock(return_value=SkillResult.ok({"entries": []})),
    )
    result = asyncio.run(skill.start_background_delegation(
        "Continue the research.", "research", session_id=child_id, request_id=request_id,
    ))
    assert not result.success and request_id in result.error
    sent = skill._api.post.await_args.kwargs["data"]
    assert sent["request_id"] == request_id and sent["session_id"] == child_id
    assert asyncio.run(skill.list_background_delegations()).data == {"entries": []}
    assert asyncio.run(skill.list_background_delegations(request_id=request_id)).success
    skill._api.get.assert_awaited_with("/engine/chat/delegations", params={"limit": 20, "request_id": request_id})
