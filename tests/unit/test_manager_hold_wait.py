"""Synthetic lifecycle-wait ordering tests; no database or provider."""
import asyncio
import importlib
import sys
import types
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.dialects import postgresql

SID = uuid.UUID("11111111-0000-4000-8000-000000000176")


class Result:
    def __init__(self, found=True):
        self.found = found
        self.rowcount = int(found)

    def first(self):
        return (SID,) if self.found else None


class FakeSession:
    def __init__(self, state):
        self.state = state
        self.transaction = False

    def begin(self):
        return self

    async def __aenter__(self):
        if self.transaction:
            raise AssertionError("nested transaction")
        self.transaction = True
        self.state["open_transactions"] += 1
        return self

    async def __aexit__(self, *_args):
        self.transaction = False
        self.state["open_transactions"] -= 1
        if self.state["checked_hold"]:
            self.state["unlocked"].set()
        return False

    async def execute(self, statement):
        sql = " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
        self.state["statements"].append(sql)
        if sql.startswith(("INSERT ", "UPDATE ", "DELETE ")):
            self.state["writes"].append(sql)
        return Result(not (self.state.get("missing") and "FOR UPDATE" in sql))


class SessionContext:
    def __init__(self, state):
        self.session = FakeSession(state)

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *_args):
        return False


@pytest.fixture
def manager_and_state(monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.delitem(sys.modules, "aria_engine.session_manager", raising=False)
    module = importlib.import_module("aria_engine.session_manager")
    manager = module.NativeSessionManager.__new__(module.NativeSessionManager)
    state = {
        "held": True, "open_transactions": 0, "statements": [], "writes": [],
        "checked_hold": False, "unlocked": asyncio.Event(),
    }
    manager._async_session = lambda: SessionContext(state)
    monkeypatch.setattr(manager, "_ensure_archive_tables", AsyncMock())
    monkeypatch.setattr(module.private_session, "forget_messages", AsyncMock(return_value=(0, 0)))

    async def unheld(session, session_id):
        assert session.transaction
        assert session_id == str(SID)
        assert state["statements"] and "FOR UPDATE" in state["statements"][-1]
        state["checked_hold"] = True
        return not state["held"]

    state["actual_unheld"] = module._normal_lifecycle_unheld
    state["module"] = module
    monkeypatch.setattr(module, "_normal_lifecycle_unheld", unheld)
    module_stub = types.ModuleType("aria_engine.durable_turns")
    module_stub.ensure_read_committed = AsyncMock()
    monkeypatch.setitem(sys.modules, "aria_engine.durable_turns", module_stub)
    state["isolation_check"] = module_stub.ensure_read_committed
    return manager, state


@pytest.mark.parametrize("operation", ["end_session", "delete_session", "archive_session"])
def test_held_normal_operation_releases_transaction_before_retry(manager_and_state, operation):
    manager, state = manager_and_state

    async def run():
        task = asyncio.create_task(getattr(manager, operation)(str(SID)))
        try:
            await asyncio.wait_for(state["unlocked"].wait(), 1)
            assert state["open_transactions"] == 0
            assert not state["writes"] and not task.done()
            state["held"] = False
            assert await asyncio.wait_for(task, 2) is True
            assert state["writes"]
            assert state["isolation_check"].await_count == 2
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())


@pytest.mark.parametrize("operation", ["end_session", "delete_session", "archive_session"])
def test_missing_normal_session_returns_false(manager_and_state, operation):
    manager, state = manager_and_state
    state["missing"] = True
    assert asyncio.run(getattr(manager, operation)(str(SID))) is False
    assert not state["writes"] and state["open_transactions"] == 0


@pytest.mark.parametrize("operation", ["end_session", "delete_session", "archive_session"])
def test_isolation_failure_does_not_mutate(manager_and_state, operation):
    manager, state = manager_and_state
    state["isolation_check"].side_effect = RuntimeError("requires READ COMMITTED")
    with pytest.raises(RuntimeError, match="READ COMMITTED"):
        asyncio.run(getattr(manager, operation)(str(SID)))
    assert not state["writes"] and state["open_transactions"] == 0


@pytest.mark.parametrize("operation", ["end_session", "delete_session"])
def test_private_erasure_bypasses_normal_hold_checks(manager_and_state, operation):
    manager, state = manager_and_state
    state["module"].private_session.forget_messages.return_value = (2, 1)
    assert asyncio.run(getattr(manager, operation)(str(SID))) is True
    state["isolation_check"].assert_not_awaited()
    assert not state["checked_hold"]
    assert bool(state["writes"]) is (operation == "delete_session")


def test_fresh_hold_query_uses_both_integrated_predicates(manager_and_state, monkeypatch):
    from sqlalchemy import literal_column
    from aria_engine.tickets import kept

    _, state = manager_and_state
    monkeypatch.setattr(state["module"], "sessions_not_held", lambda: literal_column("queue_hold_clear"))
    monkeypatch.setattr(kept, "session_has_no_active_turns", lambda: literal_column("turn_hold_clear"),
                        raising=False)

    async def run():
        session = FakeSession(state)
        async with session:
            assert await state["actual_unheld"](session, str(SID))

    asyncio.run(run())
    assert "queue_hold_clear" in state["statements"][-1]
    assert "turn_hold_clear" in state["statements"][-1]


@pytest.mark.parametrize("operation", ["end_session", "delete_session", "archive_session"])
def test_cancellation_while_waiting_does_not_mutate(manager_and_state, operation):
    manager, state = manager_and_state

    async def run():
        task = asyncio.create_task(getattr(manager, operation)(str(SID)))
        try:
            await asyncio.wait_for(state["unlocked"].wait(), 1)
            assert state["open_transactions"] == 0
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert state["open_transactions"] == 0 and not state["writes"]
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
