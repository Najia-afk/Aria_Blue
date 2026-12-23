"""Reserved turns bind their input to the locked server-side claim before adoption."""
from __future__ import annotations

import asyncio
import sys
import uuid
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from aria_engine import durable_turns
from aria_engine.exceptions import SessionError


class _TurnOrigin:
    user_message_id = None

    def __init__(self, **values):
        self.__dict__.update(values)


class _Db:
    def __init__(self):
        self.added = []
        self.flushes = 0
        self.commits = 0
        self.rollbacks = 0
        self.duplicate_id = None

    def add(self, value):
        self.added.append(value)

    async def execute(self, _statement):
        return SimpleNamespace(scalar_one_or_none=lambda: self.duplicate_id)

    async def flush(self):
        self.flushes += 1

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _install_guard(monkeypatch, validator):
    package = ModuleType("aria_engine.tickets")
    package.__path__ = []
    guard = ModuleType("aria_engine.tickets.delegation_guard")

    class ReservationRefused(ValueError):
        pass

    guard.ReservationRefused = ReservationRefused
    guard.validate_reserved_claim = validator
    monkeypatch.setitem(sys.modules, "aria_engine.tickets", package)
    monkeypatch.setitem(sys.modules, "aria_engine.tickets.delegation_guard", guard)
    return ReservationRefused


def _turn_fixture(monkeypatch, validator):
    from db import models
    from aria_skills import turn_identity
    from sqlalchemy import column
    from sqlalchemy.dialects.postgresql import JSONB

    monkeypatch.setattr(models, "EngineChatTurnOrigin", _TurnOrigin, raising=False)
    monkeypatch.setattr(
        models,
        "EngineChatMessage",
        SimpleNamespace(
            id=column("id"),
            session_id=column("session_id"),
            role=column("role"),
            client_message_id=column("client_message_id"),
            metadata_json=column("metadata_json", JSONB),
            content=column("content"),
            created_at=column("created_at"),
        ),
        raising=False,
    )
    monkeypatch.setattr(turn_identity, "bind_turn_id", lambda _turn_id: object(), raising=False)
    monkeypatch.setattr(turn_identity, "reset_turn_id", Mock(), raising=False)
    monkeypatch.setattr(durable_turns, "ensure_read_committed", AsyncMock())
    monkeypatch.setattr(durable_turns, "_has_unfinished_origin", AsyncMock(return_value=False))

    parent_id, child_id = uuid.uuid4(), uuid.uuid4()
    turn_id = uuid.uuid4()
    reservation = durable_turns.QueueReservation(
        parent_session_id=parent_id,
        entry_id=uuid.uuid4(),
        claim_key=uuid.uuid4(),
        claim_generation=uuid.uuid4(),
        turn_id=turn_id,
    )
    parent = SimpleNamespace(
        id=parent_id, agent_id="aria", status="active", privacy_mode="private",
        active_turns={},
    )
    child = SimpleNamespace(
        id=child_id, agent_id="specialist", status="active", privacy_mode="private",
        active_turns={str(turn_id): "running"},
    )
    entry = SimpleNamespace(reservation_adopted_at=None)
    monkeypatch.setattr(
        durable_turns,
        "_lock_sessions",
        AsyncMock(return_value={parent_id: parent, child_id: child}),
    )
    monkeypatch.setattr(
        durable_turns, "_lock_queue_reservation", AsyncMock(return_value=entry),
    )
    refusal_type = _install_guard(monkeypatch, validator)
    return parent, child, entry, reservation, refusal_type


def test_guard_refusal_or_worker_prompt_mismatch_precedes_adoption_and_input(monkeypatch):
    async def exercise(mode):
        if mode == "drift":
            validator = AsyncMock()
        else:
            validator = AsyncMock(return_value="server-authorized prompt")

        parent, child, entry, reservation, refusal_type = _turn_fixture(monkeypatch, validator)
        if mode == "drift":
            validator.side_effect = refusal_type("model drift")
        db = _Db()
        user_message = SimpleNamespace(
            id=uuid.uuid4(), session_id=child.id, role="user",
            content="worker-supplied prompt", client_message_id=None, metadata_json={},
        )

        with pytest.raises(SessionError):
            await durable_turns.track_turn(
                db,
                session_id=child.id,
                user_message=user_message,
                request_class="agent",
                reservation=reservation,
            )

        assert entry.reservation_adopted_at is None
        assert db.added == [] and db.flushes == 0 and db.commits == 0
        validator.assert_awaited_once()
        assert validator.await_args.args[:4] == (db, parent, child, entry)

    asyncio.run(exercise("drift"))
    asyncio.run(exercise("mismatch"))


def test_exact_server_prompt_is_adopted_and_committed(monkeypatch):
    validator = AsyncMock(return_value="server-authorized prompt")
    _, child, entry, reservation, _ = _turn_fixture(monkeypatch, validator)
    db = _Db()
    from aria_skills import turn_identity

    token = object()
    events = []
    monkeypatch.setattr(
        turn_identity,
        "bind_turn_id",
        lambda turn_id: events.append(("bind", turn_id, db.commits)) or token,
    )
    reset = Mock(side_effect=lambda identity_token: events.append(("reset", identity_token)))
    monkeypatch.setattr(turn_identity, "reset_turn_id", reset, raising=False)
    monkeypatch.setattr(durable_turns, "settle_turn", AsyncMock())
    user_message = SimpleNamespace(
        id=uuid.uuid4(), session_id=child.id, role="user",
        content="server-authorized prompt", client_message_id=None, metadata_json={},
    )

    @durable_turns.reset_identity_after_turn
    async def run_turn(_self):
        tracked = await durable_turns.track_turn(
            db,
            session_id=child.id,
            user_message=user_message,
            request_class="agent",
            reservation=reservation,
        )
        durable_turns._lifecycle.get().completed = True
        return tracked

    tracked = asyncio.run(run_turn(object()))

    assert tracked.turn_id == reservation.turn_id
    assert entry.reservation_adopted_at is not None
    assert user_message.content == "server-authorized prompt"
    assert db.flushes == 2 and db.commits == 1
    assert events == [
        ("bind", reservation.turn_id, 1),
        ("reset", token),
    ]
    reset.assert_called_once_with(token)


def test_failed_start_does_not_bind_or_reset_turn_identity(monkeypatch):
    validator = AsyncMock()
    _, child, entry, reservation, refusal_type = _turn_fixture(monkeypatch, validator)
    validator.side_effect = refusal_type("stale claim")
    db = _Db()
    from aria_skills import turn_identity

    bind = Mock()
    reset = Mock()
    monkeypatch.setattr(turn_identity, "bind_turn_id", bind)
    monkeypatch.setattr(turn_identity, "reset_turn_id", reset, raising=False)
    settle_turn = AsyncMock()
    monkeypatch.setattr(durable_turns, "settle_turn", settle_turn)
    user_message = SimpleNamespace(
        id=uuid.uuid4(), session_id=child.id, role="user",
        content="worker prompt", client_message_id=None, metadata_json={},
    )

    @durable_turns.reset_identity_after_turn
    async def run_turn(_self):
        await durable_turns.track_turn(
            db,
            session_id=child.id,
            user_message=user_message,
            request_class="agent",
            reservation=reservation,
        )

    with pytest.raises(SessionError):
        asyncio.run(run_turn(object()))

    assert entry.reservation_adopted_at is None
    assert db.commits == 0
    bind.assert_not_called()
    reset.assert_not_called()
    settle_turn.assert_not_awaited()


def test_duplicate_start_does_not_bind_or_fence_a_reservation(monkeypatch):
    validator = AsyncMock(return_value="server-authorized prompt")
    _, child, _entry, reservation, _ = _turn_fixture(monkeypatch, validator)
    db = _Db()
    db.duplicate_id = uuid.uuid4()
    from aria_skills import turn_identity

    bind = Mock()
    reset = Mock()
    monkeypatch.setattr(turn_identity, "bind_turn_id", bind)
    monkeypatch.setattr(turn_identity, "reset_turn_id", reset, raising=False)
    settle_turn = AsyncMock()
    monkeypatch.setattr(durable_turns, "settle_turn", settle_turn)
    user_message = SimpleNamespace(
        id=uuid.uuid4(), session_id=child.id, role="user",
        content="server-authorized prompt", client_message_id="client-input-1", metadata_json={},
    )

    @durable_turns.reset_identity_after_turn
    async def run_turn(_self):
        await durable_turns.track_turn(
            db,
            session_id=child.id,
            user_message=user_message,
            request_class="agent",
            reservation=reservation,
        )

    with pytest.raises(durable_turns.DuplicateTurn):
        asyncio.run(run_turn(object()))

    assert db.rollbacks == 1 and db.commits == 0
    validator.assert_not_awaited()
    bind.assert_not_called()
    reset.assert_not_called()
    settle_turn.assert_not_awaited()


def test_adopted_claim_revalidates_current_context_and_prompt_not_lease(monkeypatch):
    from aria_engine import tool_registry
    from aria_skills import agent_manager

    guard = ModuleType("aria_engine.tickets.delegation_guard")
    current_context = {"snapshot": "current"}
    guard.claim_context = lambda _child, _payload: current_context
    guard.chat_child_matches = lambda _parent, _child, _entry: True
    guard.prompt_of = lambda payload: "Authorized rules: " + payload["task"]
    guard._declared_targets = lambda: {"specialist"}
    monkeypatch.setitem(sys.modules, "aria_engine.tickets.delegation_guard", guard)
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))

    class _AgentManager:
        DELEGATE_RULES = "Authorized rules: "

    monkeypatch.setattr(agent_manager, "AgentManagerSkill", _AgentManager)
    parent = SimpleNamespace(agent_id="aria")
    child = SimpleNamespace(id=uuid.uuid4(), agent_id="specialist", model="model")
    payload = {"task": "do the task", "focus": "review", "tools": [], "session_id": None}
    entry = SimpleNamespace(
        request_class="agent",
        work_payload=payload,
        claim_context={"snapshot": "current"},
        focus="review",
    )
    turn = SimpleNamespace(request_class="agent")
    user_message = SimpleNamespace(role="user", content="Authorized rules: do the task")

    asyncio.run(durable_turns._validate_adopted_claim(
        _Db(), parent, child, entry, turn, user_message,
    ))

    entry.claim_context = {"snapshot": "stale"}
    with pytest.raises(SessionError):
        asyncio.run(durable_turns._validate_adopted_claim(
            _Db(), parent, child, entry, turn, user_message,
        ))
    entry.claim_context = {"snapshot": "current"}
    user_message.content = "untrusted changed input"
    with pytest.raises(SessionError):
        asyncio.run(durable_turns._validate_adopted_claim(
            _Db(), parent, child, entry, turn, user_message,
        ))


def test_only_new_dispatches_repeat_full_delegation_validation(monkeypatch):
    class _ContextDb(_Db):
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

    db = _ContextDb()
    validate = AsyncMock()
    monkeypatch.setattr(durable_turns, "_validate_live_turn", validate)
    turn = SimpleNamespace(session_id=uuid.uuid4(), user_message_id=uuid.uuid4())

    asyncio.run(durable_turns.authorize_turn_work(lambda: db, turn))

    validate.assert_awaited_once_with(db, turn, validate_delegation=True)
    validate.reset_mock()
    message = SimpleNamespace(session_id=turn.session_id)
    asyncio.run(durable_turns.persist_turn_message(db, turn, message))

    validate.assert_awaited_once_with(db, turn)
    assert db.commits == 2
