"""The session list says which sessions have a turn running and how many sessions it leaves out. No database."""
import ast
import asyncio
import sys
from datetime import datetime, timezone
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


def test_one_session_and_its_sub_sessions_say_whether_and_how_long_a_turn_runs(monkeypatch):
    import routers.engine_sessions as engine_sessions

    asked = []

    class Manager:
        async def get_session(self, session_id):
            return {"session_id": session_id, "created_at": "2026-12-19T01:20:00+00:00"}

        async def get_messages(self, session_id, **how):
            asked.append(how)
            return []

        async def list_sessions_started_by(self, parents, metadata_key):
            return {"children": [{"session_id": "s-run"}, {"session_id": "s-idle"}], "truncated": False}

    async def manager():
        return Manager()

    monkeypatch.setattr(engine_sessions, "_get_manager", manager)
    app = FastAPI()
    app.include_router(engine_sessions.router)
    client = TestClient(app)
    with turns_in_progress.turn_running("s-run"):
        monkeypatch.setitem(turns_in_progress._started, "s-run", turns_in_progress._started["s-run"] - 127)
        detail = client.get("/engine/sessions/s-run").json()
        children = client.get("/engine/sessions/children?parent=11111111-2222-3333-4444-555555555555").json()["children"]
    idle = client.get("/engine/sessions/s-run").json()
    assert (detail["turn_running"], detail["turn_seconds"]) == (True, 127)
    assert [(c["turn_running"], c["turn_seconds"]) for c in children] == [(True, 127), (False, None)]
    assert (idle["turn_running"], idle["turn_seconds"]) == (False, None) and not turns_in_progress._started

    client.get("/engine/sessions/s-run/messages?limit=200&latest=true")
    client.get("/engine/sessions/s-run/messages?limit=200")
    assert asked[-2]["latest"] is True and "latest" not in asked[-1]


def test_the_newest_messages_of_a_long_session_come_in_the_order_they_were_written(real_models):
    from sqlalchemy.dialects import postgresql

    from aria_engine.session_manager import NativeSessionManager

    statements = []
    rows = [SimpleNamespace(id=n, session_id="s", role="user", content=str(n), metadata_json=None,
                            created_at=datetime(2026, 12, 19, 1, n, tzinfo=timezone.utc)) for n in (3, 2)]

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def execute(self, statement):
            statements.append(str(statement.compile(dialect=postgresql.dialect())))
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))

    manager = NativeSessionManager.__new__(NativeSessionManager)
    manager._async_session = Session
    messages = asyncio.run(manager.get_messages("11111111-2222-3333-4444-555555555555", limit=2, latest=True))
    assert [m["content"] for m in messages] == ["2", "3"] and "created_at DESC" in statements[0]


@pytest.mark.parametrize("held_by", ["a turn of another connection", "a turn started through the API"])
def test_a_busy_session_answers_a_socket_message_at_once_and_keeps_the_socket_open(held_by):
    import json

    from starlette.websockets import WebSocketDisconnect, WebSocketState

    from aria_engine.exceptions import SessionBusy
    from aria_engine.streaming import StreamManager

    said, taken = [], []

    class Socket:
        client_state = WebSocketState.CONNECTED
        incoming = [{"type": "message", "content": "hello", "client_message_id": "m-1"}, {"type": "ping"}]

        async def accept(self):
            pass

        async def receive_text(self):
            if not self.incoming:
                raise WebSocketDisconnect()
            return json.dumps(self.incoming.pop(0))

        async def send_text(self, text):
            said.append(json.loads(text))

    manager = StreamManager.__new__(StreamManager)
    manager._active_connections, manager._session_locks = {}, {}
    manager.config = SimpleNamespace(ws_ping_interval=60)

    async def valid(_session_id):
        pass

    async def turn(**message):
        taken.append(message["content"])
        raise SessionBusy("A turn is already active or uncertain in this session.")

    manager._validate_session, manager._handle_message = valid, turn

    async def run():
        if held_by == "a turn of another connection":
            manager._session_locks["s-1"] = asyncio.Lock()
            await manager._session_locks["s-1"].acquire()
        await asyncio.wait_for(manager.handle_connection(Socket(), "s-1"), 5)

    asyncio.run(run())
    assert [(m["type"], m.get("code"), m.get("client_message_id")) for m in said] == [
        ("error", "session_busy", "m-1"), ("pong", None, None)]
    assert taken == ([] if held_by == "a turn of another connection" else ["hello"])


@pytest.mark.parametrize("code, kept", [(1001, True), (1006, True), (4000, False)], ids=["reloaded", "lost", "stop-button"])
def test_a_closed_page_does_not_end_the_answer_and_the_stop_button_does(code, kept):
    import json

    from starlette.websockets import WebSocketDisconnect, WebSocketState

    from aria_engine.streaming import StreamManager

    stored = []

    class Socket:
        client_state = WebSocketState.CONNECTED
        waiting = [{"type": "message", "content": "hello"}]

        async def accept(self):
            pass

        async def receive_text(self):
            return json.dumps(self.waiting.pop(0))

        async def send_text(self, text):
            raise WebSocketDisconnect(code=1006)

        async def receive(self):
            return {"type": "websocket.disconnect", "code": code}

    manager = StreamManager.__new__(StreamManager)
    manager._active_connections, manager._session_locks = {}, {}
    manager.config = SimpleNamespace(ws_ping_interval=60)

    async def valid(_session_id):
        pass

    async def turn(websocket, **_message):
        for word in ("a", "b"):
            await manager._send_json(websocket, {"type": "content", "content": word})
        stored.append("the whole answer")

    manager._validate_session, manager._handle_message = valid, turn
    asyncio.run(asyncio.wait_for(manager.handle_connection(Socket(), "s-1"), 5))
    assert stored == (["the whole answer"] if kept else []) and not manager._session_locks["s-1"].locked()


@pytest.mark.parametrize("hangs_up", [True, False])
def test_the_turn_of_a_job_whose_time_is_over_is_stopped(hangs_up):
    from fastapi import HTTPException

    from routers.engine_chat import _while_caller_waits

    ended = []

    async def turn():
        try:
            await asyncio.sleep(0.05 if not hangs_up else 30)
            return "the answer"
        except asyncio.CancelledError:
            ended.append("stopped")
            raise

    async def receive():
        await asyncio.sleep(0.01 if hangs_up else 30)
        return {"type": "http.disconnect"}

    async def ask():
        return await asyncio.wait_for(_while_caller_waits(SimpleNamespace(receive=receive), turn()), 5)

    if hangs_up:
        with pytest.raises(HTTPException) as said:
            asyncio.run(ask())
        assert said.value.status_code == 499 and ended == ["stopped"]
    else:
        assert asyncio.run(ask()) == "the answer" and ended == []
