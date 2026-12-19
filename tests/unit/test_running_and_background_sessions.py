"""The session list says which sessions have a turn running and how many sessions it leaves out. No database."""
import ast
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from aria_engine import turns_in_progress  # noqa: E402


class Engine:
    def __init__(self):
        self.seen = []

    @turns_in_progress.runs_a_turn
    async def send_message(self, session_id, content, *, fail=False):
        self.seen.append(turns_in_progress.is_running(session_id))
        if fail:
            raise RuntimeError("the turn failed")
        return content


def test_a_session_is_running_for_the_time_of_its_turn_and_no_longer_also_when_the_turn_fails():
    engine = Engine()

    assert asyncio.run(engine.send_message("s-1", "hello")) == "hello"
    with pytest.raises(RuntimeError):
        asyncio.run(engine.send_message(session_id="s-1", content="hello", fail=True))

    assert engine.seen == [True, True]
    assert not turns_in_progress.is_running("s-1") and not turns_in_progress._running


def test_both_entrances_of_a_turn_mark_its_session():
    """The socket's turn is decorated; the message route, which the scheduler and the delegations call, holds the mark."""
    from aria_engine.streaming import StreamManager

    assert StreamManager._handle_message.runs_a_turn
    tree = ast.parse((Path(__file__).resolve().parents[2] / "src/api/routers/engine_chat.py").read_text())
    route = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == "send_message")
    block = next(n for n in ast.walk(route) if isinstance(n, ast.With) and "engine.send_message(" in ast.unparse(n))
    assert "turn_running(session_id)" in [ast.unparse(item.context_expr) for item in block.items]


def _session_list(monkeypatch, query=""):
    """GET /engine/sessions on a manager that holds 50 sessions, 13 of them neither scheduled nor delegated."""
    import routers.engine_sessions as engine_sessions

    calls = []

    class Manager:
        async def list_sessions(self, **filters):
            calls.append(filters)
            rows = [{"session_id": "s-run", "created_at": "2026-12-19T01:20:00+00:00", "message_count": 0},
                    {"session_id": "s-idle", "created_at": "2026-12-19T01:00:00+00:00", "message_count": 0}]
            return {"sessions": rows[:filters["limit"]], "total": 13 if filters.get("exclude_types") else 50,
                    "limit": filters["limit"], "offset": 0, "has_more": False}

    async def manager():
        return Manager()

    monkeypatch.setattr(engine_sessions, "_get_manager", manager)
    app = FastAPI()
    app.include_router(engine_sessions.router)
    return TestClient(app).get(f"/engine/sessions{query}").json(), calls


def test_the_session_list_names_the_session_whose_turn_is_running(monkeypatch):
    monkeypatch.setitem(turns_in_progress._running, "s-run", 1)

    answer, _ = _session_list(monkeypatch)

    assert {s["session_id"]: s["turn_running"] for s in answer["sessions"]} == {"s-run": True, "s-idle": False}
    assert answer["hidden_count"] is None


def test_the_list_without_scheduled_and_delegated_sessions_says_how_many_it_leaves_out(monkeypatch):
    from deps import SESSION_STARTER_KEY

    answer, (listed, counted) = _session_list(monkeypatch, "?exclude_agent_sessions=true")

    assert (answer["total"], answer["hidden_count"]) == (13, 37)
    assert listed["exclude_metadata_key"] == SESSION_STARTER_KEY and "cron" in listed["exclude_types"]
    assert counted["limit"] == 1 and not counted.get("exclude_types") and not counted.get("exclude_metadata_key")


@pytest.fixture
def real_models(monkeypatch):
    """tests/unit/conftest.py puts a stub in place of `db`; the manager is loaded on the real models."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    absent = "aria_engine.session_manager" not in sys.modules
    monkeypatch.delitem(sys.modules, "aria_engine.session_manager", raising=False)
    yield
    if absent:
        sys.modules.pop("aria_engine.session_manager", None)


def test_the_manager_leaves_out_the_sessions_whose_metadata_holds_the_key(real_models):
    from sqlalchemy.dialects import postgresql

    from aria_engine.session_manager import NativeSessionManager

    statements = []

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def execute(self, statement):
            statements.append(" ".join(str(statement.compile(dialect=postgresql.dialect())).split()))
            return SimpleNamespace(scalar=lambda: 0, all=lambda: [])

    manager = NativeSessionManager.__new__(NativeSessionManager)
    manager._async_session = Session

    assert asyncio.run(manager.list_sessions(exclude_metadata_key="started_by_session"))["sessions"] == []
    assert len(statements) == 2 and all("chat_sessions.metadata ->> " in sql and " IS NULL" in sql for sql in statements)
