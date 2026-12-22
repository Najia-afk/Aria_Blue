"""Synthetic private erasure cases; SQLite does not simulate PostgreSQL cascades or locks."""

import asyncio
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import Column, MetaData, Table, delete, select, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.exc import OperationalError

from aria_engine import durable_turns, private_session, recall_policy
from aria_engine.exceptions import SessionError
from db.models import (
    EngineChatDelegationBinding,
    EngineChatMessage,
    EngineChatMessageArchive,
    EngineChatSession,
    EngineChatSessionArchive,
    ExternalActorTask,
    RecallLog,
    TicketQueueEntry,
)
from tests.dashboard_delegation_snapshot_cases import _read, store  # noqa: F401


@pytest.fixture
def erasure_store(store):
    for model in (ExternalActorTask, EngineChatSessionArchive, EngineChatMessageArchive, RecallLog):
        original = model.__table__
        table = Table(
            original.name, MetaData(),
            *(Column(col.name, col.type, primary_key=col.primary_key, nullable=not col.primary_key)
              for col in original.columns),
            schema=original.schema,
        )
        table.create(store.connection)
        store.tables[model] = table
    sentiment_queue = Table(
        "sentiment_sync_queue", MetaData(), Column("session_id", UUID(as_uuid=True)), schema="aria_engine",
    )
    sentiment_queue.create(store.connection)
    store.tables["sentiment_sync_queue"] = sentiment_queue
    store.connection.commit()
    return store


def _erase(store, monkeypatch, *, enabled=True, root=None, preserve_roots=False):
    monkeypatch.setattr(private_session, "_DELETE_PRIVATE_DELEGATION_HISTORY", enabled)
    monkeypatch.setattr(durable_turns, "ensure_read_committed", AsyncMock())
    return asyncio.run(private_session.forget_messages(
        store.db, EngineChatSession.id == (root or store.parent), preserve_roots=preserve_roots,
    ))


def _insert(store, model, values):
    store.connection.execute(store.tables[model].insert(), values)
    store.connection.commit()
    store.db.session.expire_all()


@pytest.mark.parametrize("enabled", [False, True])
def test_archived_private_parent_and_child_are_removed_only_when_enabled(erasure_store, monkeypatch, enabled):
    store = erasure_store
    other = uuid.uuid4()
    _insert(store, EngineChatSessionArchive, [
        {"id": sid, "agent_id": agent, "owner_id": owner, "sensitivity": "personal"}
        for sid, agent, owner in (
            (store.parent, "aria", "owner"), (store.child, "creator", "owner"), (other, "aria", "other")
        )
    ])
    _insert(store, EngineChatMessageArchive, [
        {"id": uuid.uuid4(), "session_id": sid, "content": "synthetic"}
        for sid in (store.parent, store.child, other)
    ])
    _erase(store, monkeypatch, enabled=enabled)
    store.db.session.commit()
    remaining = set(store.connection.execute(select(store.tables[EngineChatSessionArchive].c.id)).scalars())
    message_sessions = set(
        store.connection.execute(select(store.tables[EngineChatMessageArchive].c.session_id)).scalars()
    )
    assert remaining == message_sessions == ({other} if enabled else {store.parent, store.child, other})


def test_mismatched_archived_scope_rolls_back_erasure(erasure_store, monkeypatch):
    store = erasure_store
    _insert(store, EngineChatSessionArchive, {
        "id": store.child, "agent_id": "creator", "owner_id": "other", "sensitivity": "personal",
    })
    with pytest.raises(SessionError, match="Archived session scope changed"):
        _erase(store, monkeypatch)
    store.db.session.rollback()
    assert store.db.session.get(TicketQueueEntry, store.entry) is not None
    assert store.db.session.get(EngineChatMessage, store.input_id) is not None
    assert store.db.session.get(EngineChatSessionArchive, store.child) is not None


@pytest.mark.parametrize("enabled", [False, True])
def test_erasure_removes_only_private_session_sentiment_queue_rows(erasure_store, monkeypatch, enabled):
    store = erasure_store
    other = uuid.uuid4()
    queue = store.tables["sentiment_sync_queue"]
    store.connection.execute(queue.insert(), [
        {"session_id": sid} for sid in (store.parent, store.child, other)
    ])
    store.connection.commit()
    _erase(store, monkeypatch, enabled=enabled)
    store.db.session.commit()
    remaining = set(store.connection.execute(select(queue.c.session_id)).scalars())
    assert remaining == ({other} if enabled else {store.parent, store.child, other})


@pytest.mark.parametrize("enabled", [False, True])
def test_erasure_removes_only_private_session_recall_rows(erasure_store, monkeypatch, enabled):
    store = erasure_store
    other = uuid.uuid4()
    _insert(store, RecallLog, [
        {"id": uuid.uuid4(), "session_id": sid, "kind": "semantic", "outcome": "sent", "items": []}
        for sid in (store.parent, store.child, other)
    ])
    _erase(store, monkeypatch, enabled=enabled)
    store.db.session.commit()
    remaining = set(store.connection.execute(select(store.tables[RecallLog].c.session_id)).scalars())
    assert remaining == ({other} if enabled else {store.parent, store.child, other})


@pytest.mark.parametrize("has_id", [False, True])
def test_recall_guard_fails_closed_when_privacy_lookup_fails(monkeypatch, has_id):
    monkeypatch.setattr(private_session, "_DELETE_PRIVATE_DELEGATION_HISTORY", True)
    lookup = AsyncMock(return_value=None)
    cleanup = AsyncMock()
    monkeypatch.setattr(recall_policy, "in_savepoint", lookup)
    monkeypatch.setattr(recall_policy, "_clean_up", cleanup)
    actor = SimpleNamespace(id=uuid.uuid4() if has_id else None, session_type="interactive", agent_id="aria")
    asyncio.run(recall_policy.log_recall(None, actor, "semantic", "sent"))
    assert lookup.await_count == int(has_id)
    if has_id:
        assert lookup.await_args.args[1] == "recall_session_privacy"
    cleanup.assert_not_awaited()


@pytest.mark.parametrize("enabled", [False, True])
def test_parent_erasure_is_gated_and_does_not_remove_unrelated_entries(erasure_store, monkeypatch, enabled):
    store = erasure_store
    other_parent, other_entry = uuid.uuid4(), uuid.uuid4()
    _insert(store, EngineChatSession, {
        "id": other_parent, "agent_id": "aria", "status": "active", "privacy_mode": "normal",
        "owner_id": "other", "sensitivity": "personal", "metadata": {}, "active_turns": {},
    })
    _insert(store, TicketQueueEntry, {
        "id": other_entry, "entry_kind": "chat", "queued_by_session": other_parent,
        "queued_by": "aria", "agent_id": "creator", "work_request_id": uuid.uuid4(),
        "work_payload": {"parent_owner": "other", "parent_sensitivity": "personal", "task": "unrelated"},
        "state": "queued", "created_at": store.now,
    })
    _erase(store, monkeypatch, enabled=enabled)
    store.db.session.commit()
    store.db.session.expire_all()
    parent = store.db.session.get(EngineChatSession, store.parent)
    child = store.db.session.get(EngineChatSession, store.child)
    queue = store.db.session.get(TicketQueueEntry, store.entry)
    assert parent.status == "ended"
    assert store.db.session.get(TicketQueueEntry, other_entry).work_payload["task"] == "unrelated"
    assert store.db.session.get(EngineChatMessage, store.input_id) is None
    assert _read(store)["scope_available"] is False
    if enabled:
        assert queue is None and child is None
    else:
        assert queue.work_payload == {} and queue.work_result is None
        assert child.status == "ended"


@pytest.mark.parametrize(
    "problem", ["unbound", "wrong-binding", "orphan-binding", "shared-parent", "ticket", "actor",
                "owned-actor", "external-child"],
)
def test_ambiguous_or_shared_data_aborts_without_deletion(erasure_store, monkeypatch, problem):
    store = erasure_store
    if problem == "unbound":
        store.connection.execute(delete(store.tables[EngineChatDelegationBinding]))
    elif problem == "wrong-binding":
        store.connection.execute(update(store.tables[EngineChatDelegationBinding]).values(turn_id=uuid.uuid4()))
    elif problem == "orphan-binding":
        _insert(store, EngineChatDelegationBinding, {
            "entry_id": uuid.uuid4(), "parent_session_id": uuid.uuid4(), "child_session_id": store.child,
            "claim_generation": uuid.uuid4(), "turn_id": uuid.uuid4(), "binding_version": 1,
        })
    elif problem == "shared-parent":
        _insert(store, TicketQueueEntry, {
            "id": uuid.uuid4(), "entry_kind": "chat", "queued_by_session": uuid.uuid4(),
            "queued_by": "aria", "agent_id": "creator", "session_id": store.child,
            "work_request_id": uuid.uuid4(),
            "work_payload": {"parent_owner": "owner", "parent_sensitivity": "personal"},
            "state": "claimed", "created_at": store.now,
        })
    elif problem == "ticket":
        _insert(store, TicketQueueEntry, {
            "id": uuid.uuid4(), "entry_kind": "ticket", "ticket_id": uuid.uuid4(),
            "session_id": store.child, "state": "queued", "created_at": store.now,
        })
    elif problem in ("actor", "owned-actor"):
        _insert(store, ExternalActorTask, {
            "id": uuid.uuid4(), "session_id": store.child, "owner_id": "owner",
            "initiated_by_session_id": store.parent if problem == "owned-actor" else uuid.uuid4(),
        })
    else:
        store.connection.execute(update(store.tables[EngineChatSession])
                                 .where(store.tables[EngineChatSession].c.id == store.child)
                                 .values(privacy_mode="normal"))
    store.connection.commit()
    store.db.session.expire_all()
    with pytest.raises(SessionError):
        _erase(store, monkeypatch)
    store.db.session.rollback()
    assert store.db.session.get(EngineChatSession, store.parent).status == "active"
    assert store.db.session.get(EngineChatSession, store.child) is not None
    assert store.db.session.get(TicketQueueEntry, store.entry) is not None
    assert store.db.session.get(EngineChatMessage, store.input_id) is not None
    if problem == "ticket":
        assert len(store.connection.execute(select(store.tables[TicketQueueEntry])).all()) == 2
    if problem in ("actor", "owned-actor"):
        assert len(store.connection.execute(select(store.tables[ExternalActorTask])).all()) == 1


def test_direct_child_with_unlocked_parent_is_not_removed(erasure_store, monkeypatch):
    store = erasure_store
    with pytest.raises(SessionError, match="External private delegation reference"):
        _erase(store, monkeypatch, root=store.child, preserve_roots=True)
    store.db.session.rollback()
    assert store.db.session.get(EngineChatSession, store.child) is not None
    assert store.db.session.get(TicketQueueEntry, store.entry) is not None


def test_missing_binding_schema_aborts_before_deletion(erasure_store, monkeypatch):
    store = erasure_store
    store.tables[EngineChatDelegationBinding].drop(store.connection)
    store.connection.commit()
    with pytest.raises(OperationalError):
        _erase(store, monkeypatch)
    store.db.session.rollback()
    assert store.db.session.get(EngineChatSession, store.parent).status == "active"
    assert store.db.session.get(TicketQueueEntry, store.entry) is not None
    assert store.db.session.get(EngineChatSession, store.child) is not None


@pytest.mark.parametrize("preserve_roots", [False, True])
def test_direct_session_delete_rejects_cyclic_delegation(erasure_store, monkeypatch, preserve_roots):
    store = erasure_store
    entry_id = uuid.uuid4()
    _insert(store, TicketQueueEntry, {
        "id": entry_id, "entry_kind": "chat", "queued_by_session": store.child,
        "queued_by": "creator", "agent_id": "aria", "session_id": store.parent,
        "work_request_id": uuid.uuid4(),
        "work_payload": {"parent_owner": "owner", "parent_sensitivity": "personal"},
        "state": "queued", "created_at": store.now,
    })
    with pytest.raises(SessionError, match="Cyclic private delegation"):
        _erase(store, monkeypatch, preserve_roots=preserve_roots)
    store.db.session.rollback()
    assert store.db.session.get(TicketQueueEntry, entry_id) is not None
    assert store.db.session.get(TicketQueueEntry, store.entry) is not None


def test_unclaimed_queue_does_not_remove_unrelated_child(erasure_store, monkeypatch):
    store = erasure_store
    store.connection.execute(delete(store.tables[EngineChatDelegationBinding]))
    store.connection.execute(
        update(store.tables[TicketQueueEntry]).values(
            state="queued", session_id=None, claim_generation=None, reserved_turn_id=None,
        )
    )
    store.connection.commit()
    store.db.session.expire_all()
    _erase(store, monkeypatch)
    store.db.session.commit()
    store.db.session.expire_all()
    assert store.db.session.get(TicketQueueEntry, store.entry) is None
    assert store.db.session.get(EngineChatSession, store.parent).status == "ended"
    assert store.db.session.get(EngineChatSession, store.child).status == "active"
    assert store.db.session.get(EngineChatMessage, store.input_id) is not None


def test_private_session_without_delegations_keeps_baseline_behavior(erasure_store, monkeypatch):
    store = erasure_store
    store.connection.execute(delete(store.tables[EngineChatDelegationBinding]))
    store.connection.execute(delete(store.tables[TicketQueueEntry]))
    store.connection.commit()
    _insert(store, ExternalActorTask, {
        "id": uuid.uuid4(), "session_id": store.parent, "initiated_by_session_id": uuid.uuid4(),
    })
    _erase(store, monkeypatch)
    store.db.session.commit()
    assert store.db.session.get(EngineChatSession, store.parent).status == "ended"
    assert store.connection.execute(select(store.tables[ExternalActorTask])).all() == []


def test_failure_after_queue_delete_rolls_back_whole_transaction(erasure_store, monkeypatch):
    store = erasure_store
    execute = store.db.execute

    async def fail_child_delete(statement):
        if str(statement).startswith("DELETE FROM aria_engine.chat_sessions"):
            raise RuntimeError("synthetic write failure")
        return await execute(statement)

    monkeypatch.setattr(store.db, "execute", fail_child_delete)
    with pytest.raises(RuntimeError, match="synthetic write failure"):
        _erase(store, monkeypatch)
    store.db.session.rollback()
    assert store.db.session.get(EngineChatSession, store.parent).status == "active"
    assert store.db.session.get(EngineChatSession, store.child) is not None
    assert store.db.session.get(TicketQueueEntry, store.entry) is not None
    assert store.db.session.get(EngineChatMessage, store.input_id) is not None


def test_actual_late_turn_and_queue_completion_are_fenced(erasure_store, monkeypatch):
    from fastapi import HTTPException
    from routers.ticket_queue import _finish_chat_entry
    from schemas.requests import ExecutorResult

    store = erasure_store
    _erase(store, monkeypatch)
    store.db.session.commit()
    reservation = durable_turns.QueueReservation(
        store.parent, store.entry, uuid.uuid4(), store.generation, store.turn,
    )
    turn = durable_turns.TrackedTurn(store.child, store.turn, store.input_id, "agent", reservation)
    with pytest.raises(SessionError, match="unavailable"):
        asyncio.run(durable_turns._validate_live_turn(store.db, turn, validate_delegation=True))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(_finish_chat_entry(
            store.db, store.entry, ExecutorResult(idempotency_key=str(uuid.uuid4()), status="unknown"),
        ))
    assert exc.value.status_code == 404
    assert store.db.session.get(EngineChatMessage, store.answer_id) is None


def test_pre_erase_private_observation_survives_deleted_child(erasure_store, monkeypatch):
    from delegation_privacy_producer import capture_session_facts, observe_new_delegation

    store = erasure_store
    parent = store.db.session.get(EngineChatSession, store.parent)
    child = store.db.session.get(EngineChatSession, store.child)
    facts = capture_session_facts(parent, child)
    observed = []
    monkeypatch.setitem(sys.modules, "request_log", SimpleNamespace(
        PRIVATE_DELEGATION="private-delegation", UNKNOWN="unknown",
        observe_delegation_privacy=lambda scope, value, ids: observed.append((value, ids)),
    ))
    _erase(store, monkeypatch)
    store.db.session.commit()
    observe_new_delegation({}, facts)
    assert observed == [("private-delegation", (store.parent, store.child))]
