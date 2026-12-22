"""E16-S306: service-free request/auth, visibility, replay and turn-boundary tests."""
from __future__ import annotations

import copy
import hashlib
import sys
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import BinaryExpression, BooleanClauseList, Grouping

from aria_skills import turn_identity
from aria_skills.turn_identity import begin_turn, turn_headers

SESSION_ID = uuid.UUID("11111111-0000-4000-8000-00000000a306")
OTHER_SESSION_ID = uuid.UUID("22222222-0000-4000-8000-00000000a306")
PRIVATE_SESSION_ID = uuid.UUID("77777777-0000-4000-8000-00000000a306")
PRINCIPAL_ID = uuid.UUID("33333333-0000-4000-8000-00000000a306")
OTHER_PRINCIPAL_ID = uuid.UUID("44444444-0000-4000-8000-00000000a306")
TASK_ID = uuid.UUID("55555555-0000-4000-8000-00000000a306")
OTHER_TASK_ID = uuid.UUID("66666666-0000-4000-8000-00000000a306")
TOKEN = "actor-token-one"
OTHER_TOKEN = "actor-token-two"


@pytest.fixture(autouse=True)
def clear_turn_context():
    turn_identity.begin_turn("", "")
    yield
    turn_identity.begin_turn("", "")


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None

    def scalars(self):
        return self

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None


def _literal(value):
    if value.__class__.__name__ == "Null":
        return None
    return getattr(value, "value", value)


def _matches(row, expression):
    if expression is None:
        return True
    if isinstance(expression, Grouping):
        return _matches(row, expression.element)
    if isinstance(expression, BooleanClauseList):
        checks = [_matches(row, clause) for clause in expression.clauses]
        return all(checks) if expression.operator is operators.and_ else any(checks)
    if isinstance(expression, BinaryExpression):
        name = getattr(expression.left, "key", None) or getattr(expression.left, "name", None)
        actual = getattr(row, name, None)
        expected = _literal(expression.right)
        if expression.operator is operators.eq:
            return actual == expected
        if expression.operator is operators.is_:
            return actual is expected
        if expression.operator is operators.gt:
            return actual > expected
    return True


class _MemoryDB:
    """A tiny query-aware async session so FastAPI exercises the real dependencies and routes."""

    def __init__(self, *, private=False):
        from db.models import ExternalActorPrincipal, ExternalActorTask

        self.sessions = {
            SESSION_ID: SimpleNamespace(
                id=SESSION_ID, agent_id="aria", owner_id="owner-one", privacy_mode="private" if private else "normal",
                session_type="interactive", status="active",
            ),
            OTHER_SESSION_ID: SimpleNamespace(
                id=OTHER_SESSION_ID, agent_id="aria", owner_id="owner-two", privacy_mode="normal",
                session_type="interactive", status="active",
            ),
            PRIVATE_SESSION_ID: SimpleNamespace(
                id=PRIVATE_SESSION_ID, agent_id="aria", owner_id="owner-one", privacy_mode="private",
                session_type="interactive", status="active",
            ),
        }
        self.principals = [
            ExternalActorPrincipal(
                id=PRINCIPAL_ID, label="peer one", owner_id="owner-one",
                credential_hash=hashlib.sha256(TOKEN.encode()).hexdigest(),
                created_by_agent_id="operator", created_by_session_id=SESSION_ID,
                status="active", revoked_at=None, created_at=datetime.now(UTC),
            ),
            ExternalActorPrincipal(
                id=OTHER_PRINCIPAL_ID, label="peer two", owner_id="owner-two",
                credential_hash=hashlib.sha256(OTHER_TOKEN.encode()).hexdigest(),
                created_by_agent_id="operator", created_by_session_id=OTHER_SESSION_ID,
                status="active", revoked_at=None, created_at=datetime.now(UTC),
            ),
        ]
        self.tasks = [
            ExternalActorTask(
                id=TASK_ID, principal_id=PRINCIPAL_ID, owner_id="owner-one",
                initiated_by_agent_id="aria", initiated_by_session_id=SESSION_ID,
                session_id=SESSION_ID, run_id=None, parent_run_id=None,
                request_text="Review the public release notes", context_snapshot={"topic": "release"},
                allow_aria_request=True, status="pending", result=None, next_sequence=2,
                created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
                completed_at=None, cancelled_at=None,
            ),
            ExternalActorTask(
                id=OTHER_TASK_ID, principal_id=OTHER_PRINCIPAL_ID, owner_id="owner-two",
                initiated_by_agent_id="aria", initiated_by_session_id=OTHER_SESSION_ID,
                session_id=OTHER_SESSION_ID, run_id=None, parent_run_id=None,
                request_text="Other owner's task", context_snapshot={"topic": "other"},
                allow_aria_request=False, status="pending", result=None, next_sequence=2,
                created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
                completed_at=None, cancelled_at=None,
            ),
        ]
        self.events = []
        self.executions = []
        self.rollback_count = 0

    async def execute(self, statement, _params=None):
        from db.models import (
            EngineChatSession,
            EngineRun,
            ExternalActorEvent,
            ExternalActorPrincipal,
            ExternalActorTask,
        )

        descriptor = statement.column_descriptions[0]
        expression = descriptor["expr"]
        model = descriptor.get("entity")
        if model is ExternalActorPrincipal:
            source = self.principals
        elif model is ExternalActorTask:
            source = self.tasks
        elif model is ExternalActorEvent:
            source = self.events
        elif model is EngineChatSession:
            source = list(self.sessions.values())
        elif model is EngineRun:
            source = []
        else:
            source = []

        rows = [row for row in source if _matches(row, statement.whereclause)]
        if model is ExternalActorTask and getattr(statement, "_setup_joins", ()):
            rows = [
                row for row in rows
                if (session := self.sessions.get(row.session_id)) is not None
                and session.owner_id == row.owner_id
                and session.status == "active"
                and session.privacy_mode != "private"
                and session.session_type == "interactive"
            ]
        if not isinstance(expression, type):
            if model is EngineRun and getattr(expression, "key", None) == "parent_run_id":
                rows = [None]
            else:
                rows = [getattr(row, getattr(expression, "key", ""), None) for row in rows]
        order_by = getattr(statement, "_order_by_clauses", ())
        if order_by and isinstance(expression, type):
            for order in reversed(order_by):
                name = getattr(order, "key", None)
                if name:
                    rows.sort(key=lambda row: getattr(row, name, None))
        limit = getattr(statement, "_limit_clause", None)
        if limit is not None:
            rows = rows[:_literal(limit)]
        self.executions.append((str(statement), list(rows)))
        return _Result(rows)

    def add(self, row):
        from db.models import ExternalActorEvent, ExternalActorPrincipal, ExternalActorTask

        if not getattr(row, "id", None):
            row.id = uuid.uuid4()
        if not getattr(row, "created_at", None):
            row.created_at = datetime.now(UTC)
        if isinstance(row, ExternalActorPrincipal):
            self.principals.append(row)
        elif isinstance(row, ExternalActorTask):
            self.tasks.append(row)
        elif isinstance(row, ExternalActorEvent):
            self.events.append(row)

    async def flush(self):
        pass

    async def commit(self):
        pass

    async def rollback(self):
        self.rollback_count += 1

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def refresh(self, row):
        pass


@pytest.fixture
def api(monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            sys.modules.pop(name, None)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")

    import auth
    import deps
    import routers.actors as actors

    import aria_engine.turn_signing as turn_signing

    db = _MemoryDB()
    monkeypatch.setattr(auth, "ARIA_API_KEY", "local-api-key")
    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", "local-admin-key")
    monkeypatch.setattr(turn_identity, "_signing_key", b"test-signing-key")
    turn_identity._used_signatures.clear()
    monkeypatch.setattr(turn_signing, "ensure_signing_key", _async_true)
    monkeypatch.setattr(deps, "_registered_agent_of_session", _async_agent)
    app = FastAPI()
    app.include_router(actors.router)
    app.dependency_overrides[actors.get_db] = lambda: db
    return SimpleNamespace(client=TestClient(app), app=app, db=db, actors=actors)


async def _async_true(_store):
    return True


async def _async_agent(_session_id):
    return "aria"


def _signed_headers(session_id=SESSION_ID):
    begin_turn("aria", session_id)
    return turn_headers()


def _local_headers(session_id=SESSION_ID):
    return {"X-API-Key": "local-api-key", **_signed_headers(session_id)}


def _peer_headers(token=TOKEN):
    return {"X-Aria-Actor-Token": token}


def _new_event():
    return str(uuid.uuid4())


def test_peer_token_is_independent_and_task_scope_is_not_display_name(api):
    valid = api.client.get(f"/engine/actors/peer/tasks/{TASK_ID}", headers=_peer_headers())
    assert valid.status_code == 200, valid.text
    task = valid.json()
    assert task["actor_principal_id"] == str(PRINCIPAL_ID)
    assert task["participant_principal_id"] == str(PRINCIPAL_ID)
    assert task["actor_label"] == "peer one"
    assert task["context"] == {"topic": "release"}
    assert "messages" not in task

    # A display label and the standard API key are not external authentication.
    missing = api.client.get(
        f"/engine/actors/peer/tasks/{TASK_ID}",
        headers={"X-API-Key": "local-api-key", "X-Actor-Label": "peer one"},
    )
    assert missing.status_code == 401

    # A different valid principal cannot infer another task from its display name.
    wrong_scope = api.client.get(
        f"/engine/actors/peer/tasks/{TASK_ID}",
        headers=_peer_headers(OTHER_TOKEN),
    )
    assert wrong_scope.status_code == 404


def test_registered_app_peer_route_uses_actor_auth_without_router_wide_api_key(api):
    import main

    get_db = api.actors.get_db
    previous = main.app.dependency_overrides.get(get_db)
    main.app.dependency_overrides[get_db] = lambda: api.db
    try:
        client = TestClient(main.app)
        allowed = client.get(
            f"/engine/actors/peer/tasks/{TASK_ID}",
            headers=_peer_headers(),
        )
        discovered = client.get(
            "/engine/actors/peer/tasks",
            headers=_peer_headers(),
        )
        denied = client.get(
            f"/engine/actors/peer/tasks/{TASK_ID}",
            headers={"X-API-Key": "local-api-key"},
        )
        memory_denied = client.get("/memories/example", headers=_peer_headers())
    finally:
        if previous is None:
            main.app.dependency_overrides.pop(get_db, None)
        else:
            main.app.dependency_overrides[get_db] = previous

    assert allowed.status_code == 200, allowed.text
    assert discovered.status_code == 200, discovered.text
    assert [task["task_id"] for task in discovered.json()["tasks"]] == [str(TASK_ID)]
    assert denied.status_code == 401
    assert memory_denied.status_code == 401


def test_peer_task_discovery_is_scoped_active_private_safe_and_cursor_paged(api):
    task_one = next(task for task in api.db.tasks if task.id == TASK_ID)
    task_one.created_at = datetime(2026, 1, 1, tzinfo=UTC)
    task_two = copy.copy(task_one)
    task_two.id = uuid.UUID("88888888-0000-4000-8000-00000000a306")
    task_two.request_text = "Second authorized assignment"
    task_two.context_snapshot = {"topic": "second"}
    task_two.created_at = datetime(2026, 1, 2, tzinfo=UTC)
    private_task = copy.copy(task_two)
    private_task.id = uuid.UUID("99999999-0000-4000-8000-00000000a306")
    private_task.session_id = PRIVATE_SESSION_ID
    private_task.created_at = datetime(2026, 1, 3, tzinfo=UTC)
    other_owner_task = copy.copy(task_two)
    other_owner_task.id = uuid.UUID("aaaaaaaa-0000-4000-8000-00000000a306")
    other_owner_task.principal_id = OTHER_PRINCIPAL_ID
    other_owner_task.owner_id = "owner-two"
    other_owner_task.session_id = OTHER_SESSION_ID
    other_owner_task.created_at = datetime(2026, 1, 4, tzinfo=UTC)
    api.db.tasks.extend([task_two, private_task, other_owner_task])

    first = api.client.get(
        "/engine/actors/peer/tasks?limit=1",
        headers=_peer_headers(),
    )
    assert first.status_code == 200, first.text
    first_page = first.json()
    assert [task["task_id"] for task in first_page["tasks"]] == [str(TASK_ID)]
    assert first_page["has_more"] is True
    assert first_page["tasks"][0]["context"] == {"topic": "release"}
    assert "messages" not in first_page["tasks"][0]

    second = api.client.get(
        "/engine/actors/peer/tasks",
        params=first_page["next_cursor"],
        headers=_peer_headers(),
    )
    assert second.status_code == 200, second.text
    second_page = second.json()
    assert [task["task_id"] for task in second_page["tasks"]] == [str(task_two.id)]
    assert second_page["has_more"] is False

    partial_cursor = api.client.get(
        "/engine/actors/peer/tasks",
        params={"after_task_id": str(TASK_ID)},
        headers=_peer_headers(),
    )
    assert partial_cursor.status_code == 422


def test_local_creation_uses_verified_session_and_rejects_private_context(api, monkeypatch):
    private_db = _MemoryDB(private=True)
    api.app.dependency_overrides[api.actors.get_db] = lambda: private_db
    headers = _local_headers()
    denied = api.client.post(
        "/engine/actors/tasks",
        headers=headers,
        json={"principal_id": str(PRINCIPAL_ID), "request": "Use this private transcript"},
    )
    assert denied.status_code == 403, denied.text
    assert len(private_db.tasks) == 2

    api.app.dependency_overrides[api.actors.get_db] = lambda: api.db
    created = api.client.post(
        "/engine/actors/tasks",
        headers=_local_headers(),
        json={
            "principal_id": str(PRINCIPAL_ID),
            "request": "Summarize the release notes",
            "context": {"selected_excerpt": "Public release notes only"},
            "allow_aria_request": True,
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["session_id"] == str(SESSION_ID)
    assert body["initiator_agent_id"] == "aria"
    assert body["owner_id"] == "owner-one"
    assert body["context"] == {"selected_excerpt": "Public release notes only"}
    assert body["parent_run_id"] is None


def test_status_events_do_not_start_turns_and_event_replay_is_ordered(api, monkeypatch):
    import routers.engine_chat as engine_chat

    async def unexpected_engine(*_args, **_kwargs):
        raise AssertionError("activity/status events must not start Aria")

    monkeypatch.setattr(engine_chat, "_get_engine", unexpected_engine)
    event_id = _new_event()
    status = api.client.post(
        f"/engine/actors/peer/tasks/{TASK_ID}/events",
        headers=_peer_headers(),
        json={
            "event_id": event_id,
            "kind": "status",
            "status": "running",
            "payload": {"phase": "reading"},
        },
    )
    assert status.status_code == 200, (status.text, api.db.executions)
    first = status.json()["event"]
    assert first["sequence"] == 2 and first["source"] == "external_actor"
    assert first["schema_version"] == 1
    assert first["session_id"] == str(SESSION_ID)
    assert first["run_id"] is None

    duplicate = api.client.post(
        f"/engine/actors/peer/tasks/{TASK_ID}/events",
        headers=_peer_headers(),
        json={
            "event_id": event_id,
            "kind": "status",
            "status": "running",
            "payload": {"phase": "reading"},
        },
    )
    assert duplicate.status_code == 200 and duplicate.json()["replayed"] is True
    assert duplicate.json()["event"]["sequence"] == first["sequence"]

    conflict = api.client.post(
        f"/engine/actors/peer/tasks/{TASK_ID}/events",
        headers=_peer_headers(),
        json={
            "event_id": event_id,
            "kind": "status",
            "status": "running",
            "payload": {"phase": "different"},
        },
    )
    assert conflict.status_code == 409

    replay = api.client.get(
        f"/engine/actors/peer/tasks/{TASK_ID}/events?after_sequence=1",
        headers=_peer_headers(),
    )
    assert replay.status_code == 200
    assert [event["sequence"] for event in replay.json()["events"]] == [2]
    assert replay.json()["last_sequence"] == 2


def test_only_explicit_peer_message_to_aria_starts_a_turn_once(api, monkeypatch):
    import routers.engine_chat as engine_chat

    class Engine:
        def __init__(self):
            self.calls = []

        async def send_message(self, **kwargs):
            self.calls.append(kwargs)
            return SimpleNamespace(message_id="assistant-message-id", content="Aria's response")

    engine = Engine()
    monkeypatch.setattr(engine_chat, "_get_engine", lambda: engine)
    message_url = f"/engine/actors/peer/tasks/{TASK_ID}/messages"

    ordinary = api.client.post(
        message_url,
        headers=_peer_headers(),
        json={"event_id": _new_event(), "content": "Here is an observation", "to_aria": False},
    )
    assert ordinary.status_code == 200, ordinary.text
    assert engine.calls == []

    request_id = _new_event()
    explicit = {
        "event_id": request_id,
        "content": "Aria, please review this result",
        "to_aria": True,
    }
    response = api.client.post(message_url, headers=_peer_headers(), json=explicit)
    assert response.status_code == 200
    assert len(engine.calls) == 1
    assert engine.calls[0]["actor_principal_id"] == PRINCIPAL_ID
    assert engine.calls[0]["client_message_id"] == request_id
    assert engine.calls[0]["external_actor_context"] == {
        "request": "Review the public release notes",
        "context": {"topic": "release"},
    }
    assert response.json()["event"]["turn_status"] == "completed"
    assert response.json()["event"]["turn_result"]["message_id"] == "assistant-message-id"

    replay = api.client.post(message_url, headers=_peer_headers(), json=explicit)
    assert replay.status_code == 200 and replay.json()["replayed"] is True
    assert len(engine.calls) == 1


def test_peer_turn_finalization_reloads_task_after_concurrent_cancel(api, monkeypatch):
    import routers.engine_chat as engine_chat

    class Engine:
        async def send_message(self, **_kwargs):
            stale = next(task for task in api.db.tasks if task.id == TASK_ID)
            fresh = copy.copy(stale)
            fresh.status = "cancelled"
            fresh.cancelled_at = datetime.now(UTC)
            cancellation = api.actors.ExternalActorEvent(
                task_id=fresh.id,
                schema_version=1,
                event_id=uuid.uuid4(),
                sequence=fresh.next_sequence,
                principal_id=PRINCIPAL_ID,
                source="external_actor",
                kind="cancelled",
                status="cancelled",
                payload={},
                partial=False,
                turn_status="not_requested",
                session_id=fresh.session_id,
                run_id=None,
                created_at=datetime.now(UTC),
            )
            fresh.next_sequence += 1
            api.db.tasks[api.db.tasks.index(stale)] = fresh
            api.db.add(cancellation)
            return SimpleNamespace(message_id="assistant-message-id", content="Completed response")

    monkeypatch.setattr(engine_chat, "_get_engine", lambda: Engine())
    response = api.client.post(
        f"/engine/actors/peer/tasks/{TASK_ID}/messages",
        headers=_peer_headers(),
        json={"event_id": _new_event(), "content": "Please review", "to_aria": True},
    )

    assert response.status_code == 200, response.text
    task = next(task for task in api.db.tasks if task.id == TASK_ID)
    sequences = [event.sequence for event in api.db.events if event.task_id == TASK_ID]
    assert task.status == "cancelled" and task.result is None
    assert len(sequences) == len(set(sequences))
    assert response.json()["event"]["turn_status"] == "completed"
    result_event = max(
        (event for event in api.db.events if event.task_id == TASK_ID),
        key=lambda event: event.sequence,
    )
    assert result_event.payload["status"] == "completed"


def test_model_gateway_failure_produces_unavailable_event(api, monkeypatch, caplog):
    import routers.engine_chat as engine_chat

    from aria_engine.exceptions import LLMError, SessionError

    async def model_failure(*_args, **_kwargs):
        raise SessionError("LLM call failed: upstream unavailable") from LLMError("upstream unavailable")

    monkeypatch.setattr(engine_chat, "_get_engine", lambda: object())
    monkeypatch.setattr(engine_chat, "send_actor_message", model_failure)
    response = api.client.post(
        f"/engine/actors/peer/tasks/{TASK_ID}/messages",
        headers=_peer_headers(),
        json={"event_id": _new_event(), "content": "Please review", "to_aria": True},
    )

    assert response.status_code == 200, response.text
    assert response.json()["event"]["turn_status"] == "unavailable"
    assert response.json()["event"]["turn_result"] == {
        "status": "unavailable",
        "reason": "model_call_failed",
    }
    assert any("External actor turn failed at the model gateway" in record.message for record in caplog.records)
    assert next(task for task in api.db.tasks if task.id == TASK_ID).status == "failed"


def test_turn_finalization_commit_failure_rolls_back_without_provider_failure(api, monkeypatch):
    import deps
    import routers.engine_chat as engine_chat

    snapshot = None
    commit_calls = 0
    original_commit = api.db.commit

    async def fail_final_commit():
        nonlocal snapshot, commit_calls
        commit_calls += 1
        if commit_calls == 1:
            await original_commit()
            snapshot = (copy.deepcopy(api.db.tasks), copy.deepcopy(api.db.events))
            return
        raise RuntimeError("database commit failed")

    async def rollback_to_last_commit():
        api.db.rollback_count += 1
        api.db.tasks, api.db.events = copy.deepcopy(snapshot)

    async def model_response(*_args, **_kwargs):
        return SimpleNamespace(message_id="assistant-message-id", content="Completed response")

    monkeypatch.setattr(api.db, "commit", fail_final_commit)
    monkeypatch.setattr(api.db, "rollback", rollback_to_last_commit)
    monkeypatch.setattr(deps, "AsyncSessionLocal", lambda: api.db)
    monkeypatch.setattr(engine_chat, "_get_engine", lambda: object())
    monkeypatch.setattr(engine_chat, "send_actor_message", model_response)
    api.app.dependency_overrides.pop(api.actors.get_db, None)

    response = TestClient(api.app, raise_server_exceptions=False).post(
        f"/engine/actors/peer/tasks/{TASK_ID}/messages",
        headers=_peer_headers(),
        json={"event_id": _new_event(), "content": "Please review", "to_aria": True},
    )

    assert response.status_code == 500
    assert api.db.rollback_count == 1
    task = next(task for task in api.db.tasks if task.id == TASK_ID)
    assert task.status == "running"
    assert all(event.turn_status != "unavailable" for event in api.db.events)
    assert not any(event.kind == "result" for event in api.db.events)


@pytest.mark.asyncio
async def test_actor_context_limit_never_compresses_parent_session_history(monkeypatch):
    from aria_engine.chat_engine import ChatEngine

    messages = [
        {"role": "system", "content": "Aria"},
        {"role": "system", "content": "Granted task snapshot"},
        {"role": "user", "content": "Peer request"},
    ]

    class ContextManager:
        def build_context(self, **kwargs):
            assert kwargs["all_messages"] == messages
            return messages

    engine = ChatEngine.__new__(ChatEngine)
    engine.config = SimpleNamespace(default_model="test", default_max_tokens=100)
    engine.gateway = SimpleNamespace(estimate_tokens_for_messages=lambda **_: 9)
    engine._ctx_manager = ContextManager()

    async def parent_history_must_not_be_compressed(**_kwargs):
        raise AssertionError("actor context attempted parent-session memory compression")

    monkeypatch.setattr(engine, "_maybe_compress_context", parent_history_must_not_be_compressed)
    shrunk, token_count = await engine._shrink_context_to_fit_hard_limit(
        db=object(),
        session=SimpleNamespace(model="test", max_tokens=100),
        messages=messages,
        hard_limit=10,
        token_count=11,
        allow_session_compression=False,
    )

    assert shrunk == messages
    assert token_count == 9


@pytest.mark.asyncio
async def test_peer_turn_context_excludes_parent_history_and_recall(api, monkeypatch):
    from aria_engine import focus_overlay
    from aria_engine.chat_engine import ChatEngine

    async def no_focus(_db, _agent_id):
        return None

    monkeypatch.setattr(focus_overlay, "resolve_focus_addon", no_focus)
    engine = ChatEngine.__new__(ChatEngine)
    messages = await engine._build_actor_context(
        object(),
        SimpleNamespace(agent_id="aria", system_prompt="Aria's existing system prompt"),
        "A peer's explicitly addressed message",
        {
            "request": "Review the public release notes",
            "context": {"topic": "release"},
        },
    )

    text = "\n".join(message["content"] for message in messages)
    assert [message["role"] for message in messages] == ["system", "system", "system", "user"]
    assert "Aria's existing system prompt" in text
    assert "Review the public release notes" in text and '"topic": "release"' in text
    assert "A peer's explicitly addressed message" in text
    assert "prior messages or recalled conversations" in text
    assert "unshared parent transcript" not in text


def test_actor_cancellation_is_idempotent_and_does_not_cancel_parent_run(api):
    event_id = _new_event()
    url = f"/engine/actors/tasks/{TASK_ID}/cancel"

    cancelled = api.client.post(url, headers=_local_headers(), json={"event_id": event_id})
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["task"]["status"] == "cancelled"
    assert cancelled.json()["run_cancelled"] is False

    replay = api.client.post(url, headers=_local_headers(), json={"event_id": event_id})
    assert replay.status_code == 200 and replay.json()["replayed"] is True

    second_cancel = api.client.post(
        url,
        headers=_local_headers(),
        json={"event_id": _new_event()},
    )
    assert second_cancel.status_code == 409


def test_task_permission_does_not_allow_aria_request_without_grant(api, monkeypatch):
    import routers.engine_chat as engine_chat

    async def unexpected_engine(*_args, **_kwargs):
        raise AssertionError("an ungranted peer message must not invoke Aria")

    monkeypatch.setattr(engine_chat, "_get_engine", unexpected_engine)
    denied = api.client.post(
        f"/engine/actors/peer/tasks/{OTHER_TASK_ID}/messages",
        headers=_peer_headers(OTHER_TOKEN),
        json={"event_id": _new_event(), "content": "Please answer", "to_aria": True},
    )
    assert denied.status_code == 403


def test_principal_provisioning_returns_a_one_time_token_and_stores_only_digest(api):
    created = api.client.post(
        "/engine/actors/principals",
        headers={"X-API-Key": "local-admin-key"},
        json={"label": "optional peer", "owner_session_id": str(SESSION_ID)},
    )
    assert created.status_code == 200, created.text
    result = created.json()
    row = next(item for item in api.db.principals if str(item.id) == result["principal_id"])
    assert row.credential_hash == hashlib.sha256(result["credential"].encode()).hexdigest()
    assert row.credential_hash != result["credential"]
    assert result["kind"] == "external_peer"

    revoked = api.client.post(
        f"/engine/actors/principals/{result['principal_id']}/revoke",
        headers={"X-API-Key": "local-admin-key"},
    )
    assert revoked.status_code == 200 and revoked.json()["status"] == "revoked"
    denied = api.client.get(
        f"/engine/actors/peer/tasks/{TASK_ID}",
        headers=_peer_headers(result["credential"]),
    )
    assert denied.status_code == 401


def test_actor_session_lineage_survives_live_session_archival():
    from db.models import ExternalActorEvent, ExternalActorTask

    # Session IDs also identify rows in the existing archive tables; these columns
    # must not cascade away actor history when archive_session deletes a live row.
    assert not ExternalActorTask.__table__.c.session_id.foreign_keys
    assert not ExternalActorEvent.__table__.c.session_id.foreign_keys
    assert next(iter(ExternalActorEvent.__table__.c.task_id.foreign_keys)).ondelete == "CASCADE"


@pytest.mark.parametrize("error, status", [("busy", "unavailable"), ("crash", "failed")])
def test_no_failed_turn_leaves_the_message_running(api, monkeypatch, error, status):
    import routers.engine_chat as engine_chat
    from aria_engine.exceptions import SessionBusy

    async def fails(*_args, **_kwargs):
        raise SessionBusy("busy") if error == "busy" else RuntimeError("synthetic")

    monkeypatch.setattr(engine_chat, "_get_engine", lambda: object())
    monkeypatch.setattr(engine_chat, "send_actor_message", fails)
    answer = api.client.post(f"/engine/actors/peer/tasks/{TASK_ID}/messages", headers=_peer_headers(),
                             json={"event_id": _new_event(), "content": "Please review", "to_aria": True})
    assert answer.status_code == 200 and answer.json()["event"]["turn_status"] == status


@pytest.mark.parametrize("said, code, stored", [("cancelled", 200, "cancelled"), ("running", 422, "pending")])
def test_a_result_is_stored_as_what_it_says(api, said, code, stored):
    answer = api.client.post(f"/engine/actors/peer/tasks/{TASK_ID}/events", headers=_peer_headers(),
                             json={"event_id": _new_event(), "kind": "result", "status": said, "payload": {}})
    assert answer.status_code == code, answer.text
    task = next(task for task in api.db.tasks if task.id == TASK_ID)
    assert task.status == stored and (getattr(task, "cancelled_at", None) is not None) is (said == "cancelled")
