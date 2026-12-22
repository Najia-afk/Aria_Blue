"""Offline statement-order checks for sentiment queue and session retention coordination."""
import asyncio
import importlib
import sys
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.dialects import postgresql

SESSION_ID = uuid.UUID("11111111-0000-4000-8000-000000000176")


class _Result:
    def __init__(self, rows=(), rowcount=0):
        self.rows = list(rows)
        self.rowcount = rowcount

    def all(self):
        return list(self.rows)

    def first(self):
        return self.rows[0] if self.rows else None

    def scalars(self):
        return iter(row[0] for row in self.rows)


class _RecordingSession:
    def __init__(self, *, held_after_lock=False, ghost_has_messages=False):
        self.held_after_lock = held_after_lock
        self.ghost_has_messages = ghost_has_messages
        self.statements = []
        self.added = []

    def begin(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def scalar(self, statement, *_args, **_kwargs):
        assert "SHOW transaction_isolation" in str(statement)
        return "read committed"

    async def execute(self, statement, *_args, **_kwargs):
        sql = " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
        self.statements.append(sql)
        if "FOR UPDATE SKIP LOCKED" in sql:
            return _Result([(SESSION_ID,)])
        if sql.startswith("SELECT aria_engine.chat_sessions.id") and "FOR UPDATE" in sql:
            return _Result([(SESSION_ID,)])
        if sql.startswith("SELECT aria_engine.chat_sessions.id") and "ticket_queue" in sql:
            return _Result([] if self.held_after_lock else [(SESSION_ID,)])
        if sql.startswith("SELECT aria_engine.chat_sessions.id") and "EXISTS (SELECT" in sql:
            return _Result([(SESSION_ID,)] if self.ghost_has_messages else [])
        if sql.startswith("DELETE FROM aria_engine.chat_sessions"):
            return _Result([(SESSION_ID,)])
        if sql.startswith("DELETE FROM aria_engine.chat_messages"):
            return _Result([(uuid.UUID(int=42),)], rowcount=1)
        if sql.startswith("UPDATE aria_engine.chat_sessions"):
            return _Result()
        return _Result()

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        self.added[-1].id = uuid.UUID(int=42)
        self.added[-1].created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.fixture
def manager_class(monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.delitem(sys.modules, "aria_engine.session_manager", raising=False)
    return importlib.import_module("aria_engine.session_manager").NativeSessionManager


@pytest.mark.parametrize("method", ["prune_old_sessions", "prune_sessions_by_type"])
def test_bulk_prune_locks_sessions_and_rechecks_ticket_holds_before_archiving(
    monkeypatch, manager_class, method,
):
    session = _RecordingSession()
    manager = manager_class.__new__(manager_class)
    manager._async_session = lambda: session
    monkeypatch.setattr(manager, "_ensure_archive_tables", AsyncMock())

    if method == "prune_old_sessions":
        outcome = asyncio.run(manager.prune_old_sessions(days=30))
    else:
        outcome = asyncio.run(manager.prune_sessions_by_type("interactive", days=30))

    assert outcome["pruned_count"] == 1
    lock_index = next(i for i, sql in enumerate(session.statements) if "FOR UPDATE SKIP LOCKED" in sql)
    hold_index = next(
        i for i, sql in enumerate(session.statements)
        if i > lock_index and sql.startswith("SELECT aria_engine.chat_sessions.id") and "ticket_queue" in sql
    )
    archive_index = next(
        i for i, sql in enumerate(session.statements)
        if sql.startswith("INSERT INTO aria_engine.chat_sessions_archive")
    )
    assert "ORDER BY aria_engine.chat_sessions.id" in session.statements[lock_index]
    assert lock_index < hold_index < archive_index


@pytest.mark.parametrize("method", ["prune_old_sessions", "prune_sessions_by_type"])
def test_bulk_prune_does_not_archive_a_session_held_after_lock(monkeypatch, manager_class, method):
    session = _RecordingSession(held_after_lock=True)
    manager = manager_class.__new__(manager_class)
    manager._async_session = lambda: session
    monkeypatch.setattr(manager, "_ensure_archive_tables", AsyncMock())

    if method == "prune_old_sessions":
        outcome = asyncio.run(manager.prune_old_sessions(days=30))
    else:
        outcome = asyncio.run(manager.prune_sessions_by_type("interactive", days=30))

    assert outcome["pruned_count"] == 0
    assert not any(sql.startswith(("INSERT ", "DELETE FROM aria_engine.chat_")) for sql in session.statements)


def test_ghost_cleanup_locks_and_rechecks_hold_before_delete(monkeypatch, manager_class):
    session = _RecordingSession(held_after_lock=True)
    manager = manager_class.__new__(manager_class)
    manager._async_session = lambda: session
    manager.purge_orphaned_actor_tasks = AsyncMock(return_value=0)

    assert asyncio.run(manager.delete_ghost_sessions(older_than_minutes=60)) == 0
    lock_index = next(i for i, sql in enumerate(session.statements) if "FOR UPDATE SKIP LOCKED" in sql)
    hold_index = next(
        i for i, sql in enumerate(session.statements)
        if i > lock_index and sql.startswith("SELECT aria_engine.chat_sessions.id") and "ticket_queue" in sql
    )
    assert "privacy_mode" in session.statements[lock_index]
    assert lock_index < hold_index
    assert not any(sql.startswith("DELETE FROM aria_engine.chat_sessions") for sql in session.statements)


def test_add_and_delete_message_lock_the_parent_session(manager_class):
    session = _RecordingSession()
    manager = manager_class.__new__(manager_class)
    manager._async_session = lambda: session

    added = asyncio.run(manager.add_message(str(SESSION_ID), "user", "Synthetic message"))
    assert added["content"] == "Synthetic message"
    assert "FOR UPDATE" in session.statements[0]

    session.statements.clear()
    assert asyncio.run(manager.delete_message(uuid.UUID(int=42), str(SESSION_ID))) is True
    assert "FOR UPDATE" in session.statements[0]
    assert session.statements[1].startswith("DELETE FROM aria_engine.chat_messages")
