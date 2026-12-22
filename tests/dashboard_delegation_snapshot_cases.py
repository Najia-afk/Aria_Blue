"""Synthetic in-memory SQL cases; PostgreSQL constraints/triggers are not simulated."""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Column, MetaData, Table, create_engine, delete, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from aria_engine.turn_outcome import TURN_CUT
from db.models import (
    EngineAgentState,
    EngineChatDelegationBinding,
    EngineChatMessage,
    EngineChatSession,
    EngineChatTurnCompletion,
    EngineChatTurnOrigin,
    TicketQueueEntry,
)
from delegation_projection import dashboard_delegation_snapshot


@compiles(JSONB, "sqlite")
def _sqlite_json(_type, _compiler, **_kwargs):
    return "JSON"


class _DB:
    def __init__(self, session):
        self.session = session
        self.calls = 0

    async def execute(self, statement):
        self.calls += 1
        return self.session.execute(statement)


@pytest.fixture
def store():
    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)
    connection = engine.connect()
    connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS aria_engine")
    connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS aria_data")
    metadata = MetaData()
    tables = {}
    for model in (EngineChatSession, EngineChatMessage, EngineChatTurnOrigin,
                  EngineChatTurnCompletion, TicketQueueEntry, EngineAgentState,
                  EngineChatDelegationBinding):
        original = model.__table__
        table = Table(
            original.name, metadata,
            *(Column(col.name, col.type, primary_key=col.primary_key, nullable=not col.primary_key)
              for col in original.columns),
            schema=original.schema,
        )
        table.create(connection)
        tables[model] = table
    parent, child, turn, entry, generation, input_id, answer_id, request_id = (
        uuid.uuid4() for _ in range(8)
    )
    now = datetime.now(timezone.utc)
    connection.execute(tables[EngineAgentState].insert(), [
        {"agent_id": "aria", "metadata": {}}, {"agent_id": "creator", "metadata": {}},
    ])
    connection.execute(tables[EngineChatSession].insert(), [
        {"id": parent, "agent_id": "aria", "status": "active", "privacy_mode": "private",
         "owner_id": "owner", "sensitivity": "personal", "metadata": {}, "active_turns": {}},
        {"id": child, "agent_id": "creator", "status": "active", "privacy_mode": "private",
         "owner_id": "owner", "sensitivity": "personal",
         "metadata": {"started_by_session": str(parent)}, "active_turns": {}},
    ])
    connection.execute(tables[TicketQueueEntry].insert(), {
        "id": entry, "entry_kind": "chat", "queued_by_session": parent,
        "queued_by": "aria", "agent_id": "creator", "work_request_id": request_id,
        "work_payload": {"parent_owner": "owner", "parent_sensitivity": "personal", "task": "SECRET PROMPT"},
        "work_result": {"status": "done", "content": "answer", "content_truncated": False, "error": None},
        "state": "closed", "request_class": "agent", "session_id": child,
        "claim_key": uuid.uuid4(), "claim_generation": generation, "reserved_turn_id": turn,
        "reservation_adopted_at": now, "created_at": now, "ended_at": now,
    })
    connection.execute(tables[EngineChatMessage].insert(), [
        {"id": input_id, "session_id": child, "role": "user", "content": "SECRET PROMPT",
         "metadata": {"turn_id": str(turn), "turn_phase": "input"}},
        {"id": answer_id, "session_id": child, "role": "assistant", "content": "answer",
         "metadata": {"turn_id": str(turn), "turn_phase": "final",
                      "turn_completion": {"finish_reason": "stop"}}, "tool_results": [], "tool_calls": []},
    ])
    connection.execute(tables[EngineChatTurnOrigin].insert(), {
        "session_id": child, "turn_id": turn, "user_message_id": input_id,
        "agent_id": "creator", "request_class": "agent",
    })
    connection.execute(tables[EngineChatTurnCompletion].insert(), {
        "session_id": child, "turn_id": turn, "assistant_message_id": answer_id, "completed_at": now,
    })
    connection.execute(tables[EngineChatDelegationBinding].insert(), {
        "entry_id": entry, "parent_session_id": parent, "child_session_id": child,
        "claim_generation": generation, "turn_id": turn, "binding_version": 1,
    })
    connection.commit()
    session = Session(bind=connection)
    db = _DB(session)
    data = SimpleNamespace(engine=engine, connection=connection, tables=tables, db=db, parent=parent,
                           child=child, entry=entry, turn=turn, generation=generation,
                           input_id=input_id, answer_id=answer_id, now=now)
    yield data
    session.close()
    connection.close()
    engine.dispose()


def _read(store):
    return asyncio.run(dashboard_delegation_snapshot(store.db, store.parent))


def _update(store, model, where, **values):
    table = store.tables[model]
    store.connection.execute(update(table).where(where(table)).values(**values))
    store.connection.commit()
    store.db.session.expire_all()


def test_current_exact_completion_and_no_queue_secrets(store):
    snapshot = _read(store)
    assert store.db.calls == 1
    assert snapshot["parent_session_id"] == str(store.parent)
    assert snapshot["scope_available"] and snapshot["complete"]
    row, = snapshot["entries"]
    assert row["entry_id"] == str(store.entry)
    assert row["agent_id"] == "creator"
    assert row["state"] == "closed" and row["claim_generation"] == str(store.generation)
    assert row["reserved_turn_id"] == str(store.turn) and row["child_session_id"] == str(store.child)
    assert row["completion"] == {
        "session_id": str(store.child), "turn_id": str(store.turn),
        "assistant_message_id": str(store.answer_id),
        "completed_at": row["completion"]["completed_at"],
        "outcome": "done", "answer": {"content": "answer", "content_truncated": False},
    }
    assert "SECRET PROMPT" not in repr(snapshot) and "claim_key" not in repr(snapshot)


@pytest.mark.parametrize("state", ["queued", "claimed", "unknown", "withdrawn", "abandoned"])
def test_nonclosed_never_exposes_committed_answer(store, state):
    _update(store, TicketQueueEntry, lambda t: t.c.id == store.entry, state=state,
            lease_expires_at=store.now + timedelta(minutes=5))
    row, = _read(store)["entries"]
    assert row["state"] == state and row["completion"] is None


def test_expired_claim_is_unknown_not_final(store):
    _update(store, TicketQueueEntry, lambda t: t.c.id == store.entry,
            state="claimed", lease_expires_at=store.now - timedelta(seconds=1))
    row, = _read(store)["entries"]
    assert row["state"] == "unknown" and row["completion"] is None


@pytest.mark.parametrize("change", ["turn", "generation", "result", "input", "answer", "resolution",
                                    "missing_completion", "missing_binding"])
def test_closed_without_exact_provenance_is_unavailable(store, change):
    if change == "turn":
        _update(store, TicketQueueEntry, lambda t: t.c.id == store.entry, reserved_turn_id=uuid.uuid4())
    elif change == "generation":
        _update(store, TicketQueueEntry, lambda t: t.c.id == store.entry, claim_generation=uuid.uuid4())
    elif change == "result":
        _update(store, TicketQueueEntry, lambda t: t.c.id == store.entry,
                work_result={"status": "done", "content": "forged", "content_truncated": False})
    elif change == "input":
        _update(store, EngineChatMessage, lambda t: t.c.id == store.input_id, role="assistant")
    elif change == "answer":
        _update(store, EngineChatMessage, lambda t: t.c.id == store.answer_id,
                metadata={"turn_id": str(uuid.uuid4()), "turn_phase": "final"})
    elif change == "resolution":
        _update(store, EngineChatMessage, lambda t: t.c.id == store.answer_id,
                metadata={"turn_id": str(store.turn), "turn_phase": "final", "turn_resolution": "abandoned"})
    else:
        model = EngineChatDelegationBinding if change == "missing_binding" else EngineChatTurnCompletion
        store.connection.execute(delete(store.tables[model]))
        store.connection.commit()
        store.db.session.expire_all()
    row, = _read(store)["entries"]
    assert row["state"] == "unavailable" and row["completion"] is None


@pytest.mark.parametrize("state", ["claimed", "unknown", "abandoned", "closed"])
def test_legacy_unbound_started_entries_are_unavailable(store, state):
    store.connection.execute(delete(store.tables[EngineChatDelegationBinding]))
    store.connection.execute(update(store.tables[TicketQueueEntry]).values(state=state))
    store.connection.commit()
    store.db.session.expire_all()
    row, = _read(store)["entries"]
    assert row["state"] == "unavailable" and row["completion"] is None


def test_cut_and_bounded_content(store):
    content = "x" * 100001
    _update(store, EngineChatMessage, lambda t: t.c.id == store.answer_id, content=content,
            metadata={"turn_id": str(store.turn), "turn_phase": "final",
                      "turn_completion": {"finish_reason": TURN_CUT}})
    _update(store, TicketQueueEntry, lambda t: t.c.id == store.entry,
            work_result={"status": "cut", "content": content[:100000], "content_truncated": True})
    row, = _read(store)["entries"]
    assert row["state"] == "closed" and row["completion"]["outcome"] == "cut"
    assert row["completion"]["answer"] == {"content": content[:100000], "content_truncated": True}


def test_private_erasure_and_child_scope_do_not_resurrect_stored_result(store):
    _update(store, EngineChatSession, lambda t: t.c.id == store.child, owner_id="someone-else")
    snapshot = _read(store)
    assert snapshot["entries"] == [] and snapshot["complete"] is False
    _update(store, EngineChatSession, lambda t: t.c.id == store.parent, status="ended")
    snapshot = _read(store)
    assert snapshot == {"parent_session_id": str(store.parent), "scope_available": False,
                        "complete": True, "entries": []}


def test_erased_completion_and_tombstoned_payload_never_return_cached_answer(store):
    assert _read(store)["entries"][0]["completion"] is not None
    store.connection.execute(delete(store.tables[EngineChatMessage]).where(
        store.tables[EngineChatMessage].c.id == store.answer_id,
    ))
    store.connection.commit()
    store.db.session.expire_all()
    row, = _read(store)["entries"]
    assert row["state"] == "unavailable" and row["completion"] is None
    _update(store, TicketQueueEntry, lambda t: t.c.id == store.entry, work_payload={}, work_result=None)
    snapshot = _read(store)
    assert snapshot["entries"] == [] and snapshot["complete"] is False


def test_query_refreshes_previously_loaded_orm_identity(store):
    loaded = store.db.session.get(EngineChatMessage, store.answer_id)
    assert loaded.content == "answer"
    table = store.tables[EngineChatMessage]
    store.connection.execute(update(table).where(table.c.id == store.answer_id).values(content="changed"))
    store.connection.commit()
    row, = _read(store)["entries"]
    assert row["state"] == "unavailable" and row["completion"] is None


def test_snapshot_contains_more_than_fifty_active_tasks(store):
    table = store.tables[TicketQueueEntry]
    store.connection.execute(table.insert(), [
        {"id": uuid.uuid4(), "entry_kind": "chat", "queued_by_session": store.parent,
         "queued_by": "aria", "agent_id": "creator", "work_request_id": uuid.uuid4(),
         "work_payload": {"parent_owner": "owner", "parent_sensitivity": "personal"},
         "state": "queued", "created_at": store.now - timedelta(seconds=i + 1)}
        for i in range(50)
    ])
    store.connection.commit()
    snapshot = _read(store)
    assert snapshot["scope_available"] and snapshot["complete"]
    assert len(snapshot["entries"]) == 51


def test_snapshot_contains_all_agents_and_unresolved_abandoned(store):
    table = store.tables[TicketQueueEntry]
    rows = []
    for i in range(60):
        rows.append({
            "id": uuid.uuid4(), "entry_kind": "chat", "queued_by_session": store.parent,
            "queued_by": "aria", "agent_id": f"agent-{i}", "work_request_id": uuid.uuid4(),
            "work_payload": {"parent_owner": "owner", "parent_sensitivity": "personal"},
            "state": "queued", "created_at": store.now,
        })
    store.connection.execute(table.insert(), rows)
    for _ in range(2):
        entry_id, child_id, generation, turn = (uuid.uuid4() for _ in range(4))
        store.connection.execute(store.tables[EngineChatSession].insert(), {
            "id": child_id, "agent_id": "creator", "status": "active", "privacy_mode": "private",
            "owner_id": "owner", "sensitivity": "personal",
            "metadata": {"started_by_session": str(store.parent)}, "active_turns": {},
        })
        store.connection.execute(table.insert(), {
            "id": entry_id, "entry_kind": "chat", "queued_by_session": store.parent,
            "queued_by": "aria", "agent_id": "creator", "work_request_id": uuid.uuid4(),
            "work_payload": {"parent_owner": "owner", "parent_sensitivity": "personal"},
            "state": "abandoned", "created_at": store.now, "ended_at": store.now,
            "session_id": child_id, "claim_generation": generation, "reserved_turn_id": turn,
        })
        store.connection.execute(store.tables[EngineChatDelegationBinding].insert(), {
            "entry_id": entry_id, "parent_session_id": store.parent, "child_session_id": child_id,
            "claim_generation": generation, "turn_id": turn, "binding_version": 1,
        })
    store.connection.commit()
    snapshot = _read(store)
    assert snapshot["complete"]
    assert len(snapshot["entries"]) == 63
    assert len({row["agent_id"] for row in snapshot["entries"]}) == 61
    assert sum(row["state"] == "abandoned" for row in snapshot["entries"]) == 2


def test_latest_terminal_uses_end_time_and_includes_unknown_time(store):
    table = store.tables[TicketQueueEntry]
    previous = uuid.uuid4()
    unknown_time = uuid.uuid4()
    store.connection.execute(table.insert(), [
        {"id": previous, "entry_kind": "chat", "queued_by_session": store.parent,
         "queued_by": "aria", "agent_id": "creator", "work_request_id": uuid.uuid4(),
         "work_payload": {"parent_owner": "owner", "parent_sensitivity": "personal"},
         "state": "withdrawn", "created_at": store.now + timedelta(hours=1),
         "ended_at": store.now - timedelta(hours=1)},
        {"id": unknown_time, "entry_kind": "chat", "queued_by_session": store.parent,
         "queued_by": "aria", "agent_id": "creator", "work_request_id": uuid.uuid4(),
         "work_payload": {"parent_owner": "owner", "parent_sensitivity": "personal"},
         "state": "withdrawn", "created_at": store.now, "ended_at": None},
    ])
    store.connection.commit()
    rows = _read(store)["entries"]
    assert {row["entry_id"] for row in rows} == {str(store.entry), str(unknown_time)}
    assert next(row for row in rows if row["entry_id"] == str(unknown_time))["terminal_time_known"] is False


def test_route_requires_both_flags_and_never_queries_while_disabled(monkeypatch):
    from routers import engine_chat

    factory = Mock(side_effect=AssertionError("disabled route accessed database"))
    app = FastAPI()
    app.include_router(engine_chat.router)
    app.dependency_overrides[engine_chat._get_engine] = lambda: SimpleNamespace(_db_factory=factory)
    client = TestClient(app)
    path = f"/engine/chat/delegation-snapshot/{uuid.uuid4()}"
    for feed, worker in ((False, False), (False, True), (True, False)):
        monkeypatch.setattr(engine_chat, "_DASHBOARD_DELEGATION_SNAPSHOT_ENABLED", feed)
        monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", worker)
        response = client.get(path)
        assert response.status_code == 503 and response.headers["cache-control"] == "no-store"
    factory.assert_not_called()


def test_enabled_route_reads_once_and_disables_cache(monkeypatch):
    from unittest.mock import AsyncMock

    import delegation_projection
    from routers import engine_chat

    parent = uuid.uuid4()
    db = object()

    class Context:
        async def __aenter__(self):
            return db

        async def __aexit__(self, *_args):
            return False

    read = AsyncMock(return_value={
        "parent_session_id": str(parent), "scope_available": True, "complete": True, "entries": [],
    })
    monkeypatch.setattr(delegation_projection, "dashboard_delegation_snapshot", read)
    monkeypatch.setattr(delegation_projection, "binding_schema_available", AsyncMock(return_value=True))
    monkeypatch.setattr(engine_chat, "_DASHBOARD_DELEGATION_SNAPSHOT_ENABLED", True)
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    app = FastAPI()
    app.include_router(engine_chat.router)
    app.dependency_overrides[engine_chat._get_engine] = lambda: SimpleNamespace(_db_factory=Context)
    response = TestClient(app).get(f"/engine/chat/delegation-snapshot/{parent}")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json()["parent_session_id"] == str(parent)
    read.assert_awaited_once_with(db, parent)


def test_route_rejects_missing_binding_schema(monkeypatch):
    from unittest.mock import AsyncMock

    import delegation_projection
    from routers import engine_chat

    class Context:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, *_args):
            return False

    read = AsyncMock()
    monkeypatch.setattr(delegation_projection, "dashboard_delegation_snapshot", read)
    monkeypatch.setattr(delegation_projection, "binding_schema_available", AsyncMock(return_value=False))
    monkeypatch.setattr(engine_chat, "_DASHBOARD_DELEGATION_SNAPSHOT_ENABLED", True)
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    app = FastAPI()
    app.include_router(engine_chat.router)
    app.dependency_overrides[engine_chat._get_engine] = lambda: SimpleNamespace(_db_factory=Context)
    response = TestClient(app).get(f"/engine/chat/delegation-snapshot/{uuid.uuid4()}")
    assert response.status_code == 503
    read.assert_not_awaited()


def test_route_discards_snapshot_if_worker_stops_during_read(monkeypatch):
    from unittest.mock import AsyncMock

    import delegation_projection
    from routers import engine_chat

    class Context:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, *_args):
            return False

    async def read(_db, _parent):
        monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", False)
        return {"entries": [{"secret": "stale result"}]}

    monkeypatch.setattr(delegation_projection, "dashboard_delegation_snapshot", read)
    monkeypatch.setattr(delegation_projection, "binding_schema_available", AsyncMock(return_value=True))
    monkeypatch.setattr(engine_chat, "_DASHBOARD_DELEGATION_SNAPSHOT_ENABLED", True)
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    app = FastAPI()
    app.include_router(engine_chat.router)
    app.dependency_overrides[engine_chat._get_engine] = lambda: SimpleNamespace(_db_factory=Context)
    response = TestClient(app).get(f"/engine/chat/delegation-snapshot/{uuid.uuid4()}")
    assert response.status_code == 503 and "stale result" not in response.text


def test_ended_child_fences_late_real_writer(monkeypatch):
    from unittest.mock import AsyncMock

    from aria_engine import durable_turns
    from aria_engine.exceptions import SessionError

    parent, child, turn = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    reservation = durable_turns.QueueReservation(parent, uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), turn)
    tracked = durable_turns.TrackedTurn(child, turn, uuid.uuid4(), "agent", reservation)
    monkeypatch.setattr(durable_turns, "ensure_read_committed", AsyncMock())
    monkeypatch.setattr(durable_turns, "_lock_sessions", AsyncMock(return_value={
        parent: SimpleNamespace(id=parent, status="ended", active_turns={}),
        child: SimpleNamespace(id=child, status="ended", active_turns={str(turn): "unknown"}),
    }))
    db = SimpleNamespace(execute=AsyncMock(side_effect=AssertionError("fenced writer read origin")))
    with pytest.raises(SessionError, match="ended, withdrawn, or fenced"):
        asyncio.run(durable_turns._validate_live_turn(db, tracked))
    db.execute.assert_not_awaited()


def test_missing_queue_fences_late_real_closing_callback():
    from fastapi import HTTPException
    from routers.ticket_queue import _finish_chat_entry
    from schemas.requests import ExecutorResult

    class MissingQueue:
        async def execute(self, _statement):
            return SimpleNamespace(scalar_one_or_none=lambda: None)

    body = ExecutorResult(idempotency_key=str(uuid.uuid4()), status="unknown")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(_finish_chat_entry(MissingQueue(), uuid.uuid4(), body))
    assert exc.value.status_code == 404
