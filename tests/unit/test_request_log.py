"""16-R: every request the API serves leaves one row, queued at the end of the response and written outside it.

The middleware runs on a small application of its own; the collector on a real (SQLite) session;
the writer on a session that records what it is sent. No database, no live API.
"""
import asyncio
import copy
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from sqlalchemy import String, create_engine, delete, func, insert, select, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, aliased, mapped_column
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateIndex, CreateTable

API = str(Path(__file__).resolve().parents[2] / "src" / "api")
if API not in sys.path:
    sys.path.insert(0, API)

import request_log
from aria_models import workspace
from aria_skills import request_origin, turn_identity
from aria_skills.request_origin import CALLER_HEADER, SKILL_HEADER, TOOL_HEADER
from aria_skills.turn_identity import AGENT_HEADER, SESSION_HEADER

NOW = datetime.now(timezone.utc)
COLUMNS = {"at", "method", "route", "status", "duration_ms", "caller", "agent_id", "session_id", "signed",
           "skill", "tool", "tables_read", "tables_written", "raw_statements"}
TOOL = {SKILL_HEADER: "tickets", TOOL_HEADER: "tickets__read", AGENT_HEADER: "aria", SESSION_HEADER: "s-1"}


class _Base(DeclarativeBase):
    pass


class _Note(_Base):
    __tablename__ = "notes"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    body: Mapped[str] = mapped_column(String, default="")


class _Tag(_Base):
    __tablename__ = "tags"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    note_id: Mapped[str] = mapped_column(String)


class _Store:
    """A session of the writer that records what it is sent, as PostgreSQL would read it."""

    def __init__(self, *answers):
        self.answers, self.sent, self.commits = answers, [], 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement, rows=None):
        self.sent.append((" ".join(str(statement.compile(dialect=postgresql.dialect())).split()), rows))
        rows = next((rows for marker, rows in self.answers if marker in self.sent[-1][0]), [])
        return SimpleNamespace(rowcount=0, all=lambda: rows, scalar=lambda: rows[0] if rows else 0)

    async def commit(self):
        self.commits += 1


class _Down:
    async def __aenter__(self):
        raise OSError("no database")

    async def __aexit__(self, *exc):
        return False


@pytest.fixture
def log(monkeypatch):
    """The module with an empty queue, the catalog's settings and the real models; recording on."""
    for name in list(sys.modules):  # other unit tests leave a MagicMock in place of the `db` package
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(request_log, "recorder", request_log.Recorder())
    monkeypatch.setattr(request_log, "_settings", {**request_log.checked(workspace.value("request_log")), "enabled": True})
    monkeypatch.setattr(request_log, "_catalog_seen", workspace.CATALOG_PATH.stat().st_mtime)
    monkeypatch.setattr(request_log, "_said_once", set())
    monkeypatch.setattr(request_log, "_own", None)
    request_log.listen()
    return request_log


@pytest.fixture
def notes():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    _Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def _app(session=None):
    app = FastAPI()
    app.add_middleware(request_log.RequestLogMiddleware)

    @app.get("/tickets/{ticket_id}")
    async def ticket(ticket_id: str):
        if session is not None:
            session.execute(select(_Note)).all()
        return {"id": ticket_id}

    @app.post("/tickets/{ticket_id}/notes")
    async def note(ticket_id: str):
        session.add(_Note(id=ticket_id))
        session.flush()
        session.execute(text("SELECT 1"))
        return {}

    @app.get("/later")
    async def later(background: BackgroundTasks):
        background.add_task(lambda: session.execute(select(_Tag)).all())
        return {}

    @app.get("/stream")
    async def stream():
        def parts():
            yield b"a"
            time.sleep(0.05)
            yield b"b"
        return StreamingResponse(parts())

    @app.post("/engine/chat/sessions/{session_id}/messages")
    async def message(session_id: str):
        return {}

    @app.get("/locked")
    async def locked():
        raise HTTPException(status_code=401)

    @app.get("/broken")
    async def broken():
        raise RuntimeError("no")

    for path in ("/health", "/health/db", "/metrics", "/flow/measured", "/docs2"):
        app.get(path)(lambda: {})
    return app


def _collect(work):
    held = request_log.Collector()
    token = request_log._tables.set(held)
    try:
        work()
    finally:
        request_log._tables.reset(token)
    return held


# ── Which tables ─────────────────────────────────────────────────────────────

def _state(statement, kind="select"):
    """What do_orm_execute hands over, for a statement this test does not send to SQLite."""
    return SimpleNamespace(statement=statement, is_insert=kind == "insert", is_update=kind == "update", is_delete=kind == "delete")


def test_a_select_reads_an_add_and_a_flush_write_and_a_raw_statement_is_counted(log, notes):
    read = _collect(lambda: notes.execute(select(_Note).join(_Tag, _Tag.note_id == _Note.id)).all())
    assert (read.read, read.written, read.raw) == ({"notes", "tags"}, set(), 0)
    tag = aliased(_Tag)   # behind an alias, behind a column, inside a subquery
    assert log.tables_of(select(tag.id).where(tag.note_id.in_(select(_Note.id)))) == {"notes", "tags"}

    def add():
        notes.add(_Note(id="n-1", body="x"))
        notes.flush()
    assert (_collect(add).written, _collect(notes.flush).written) == ({"notes"}, set())
    assert _collect(lambda: notes.execute(insert(_Tag).values(id="t-1", note_id="n-1"))).written == {"tags"}

    def merge_then_delete():
        notes.merge(_Note(id="n-1", body="z"))
        notes.flush()
        notes.delete(notes.get(_Note, "n-1"))
        notes.flush()
    assert _collect(merge_then_delete).written == {"notes"}

    changed = _collect(lambda: log._on_execute(_state(
        update(_Note).where(_Note.id.in_(select(_Tag.note_id))).values(body="y"), "update")))
    assert (changed.read, changed.written) == ({"tags"}, {"notes"})

    raw = _collect(lambda: notes.execute(text("SELECT 1")))
    assert (raw.read, raw.written, raw.raw) == (set(), set(), 1)
    notes.execute(select(_Note)).all()   # outside a request there is no collector, and nothing fails


def test_the_log_never_shows_itself(log, notes):
    from db.models import RequestLog

    own = RequestLog.__table__.fullname
    row = {"at": NOW, "method": "GET", "route": "/status", "status": 200, "duration_ms": 1, "caller": "other"}

    def as_if_inside_a_request():   # the writer's insert, the removal and a read of the log, seen by a collector
        log._on_execute(_state(insert(RequestLog), "insert"))
        log._on_execute(_state(delete(RequestLog).where(RequestLog.id.in_(select(RequestLog.id))), "delete"))
        log._on_execute(_state(select(func.min(RequestLog.at), _Note.id)))
        log._on_flush(SimpleNamespace(new=[RequestLog(**row)], dirty=[], deleted=[]), None)
    seen = _collect(as_if_inside_a_request)
    assert own == log.own_table() == "aria_engine.request_log" and (seen.read, seen.written) == ({"notes"}, set())

    store = _Store()

    async def writer_and_removal():   # and they run outside any request: there is no collector at all
        await log.recorder._write(lambda: store, [row])
        await log._old_batch(store, 5, NOW)
        return log._tables.get()
    assert asyncio.run(writer_and_removal()) is None and len(store.sent) == 2
    assert not log.recorder.rows   # neither of the two is a request: nothing was queued
    assert log.left_out({"path": "/api/flow/measured", "root_path": "/api"})


def test_a_statement_of_an_async_session_is_seen_by_the_request_that_sent_it(log, notes):
    """AsyncSession runs its session in a greenlet that shares the context of the task that awaits it."""
    from sqlalchemy.util.concurrency import greenlet_spawn

    async def request():
        held = request_log.Collector()
        request_log._tables.set(held)
        await greenlet_spawn(notes.execute, select(_Note))
        return held
    assert asyncio.run(request()).read == {"notes"}


# ── One request, one row ─────────────────────────────────────────────────────

def test_a_request_is_stored_under_its_route_template_with_its_tables_and_nothing_of_its_path(log, notes):
    http = TestClient(_app(notes))
    asked = http.get("/tickets/secret-42?token=hidden", headers={"X-Forwarded-For": "10.0.0.9", "X-API-Key": "the-key"})
    http.post("/tickets/n-9/notes")
    read, wrote = log.recorder.rows

    assert asked.json() == {"id": "secret-42"} and set(read) == set(wrote) == COLUMNS
    assert (read["method"], read["route"], read["status"], read["caller"]) == ("GET", "/tickets/{ticket_id}", 200, "other")
    assert (read["tables_read"], read["tables_written"], read["raw_statements"]) == (["notes"], [], 0)
    assert (wrote["route"], wrote["tables_written"], wrote["raw_statements"]) == ("/tickets/{ticket_id}/notes", ["notes"], 1)
    assert not any(word in repr([read, wrote]) for word in ("secret-42", "hidden", "10.0.0.9", "the-key", "n-9"))


@pytest.mark.parametrize("classification", [
    "private", "missing", "unknown", "conflict", "unknown-then-normal", "mismatch", "unobserved",
    "unsealed-normal", "changed-after-seal", "invalid", "missing-id", "invalid-id", "string-ids",
])
def test_experimental_guard_redacts_unproven_or_private_delegation_before_buffer(log, monkeypatch, classification):
    monkeypatch.setattr(log, "_PRIVATE_DELEGATION_LOG_GUARD_ENABLED", True)
    sid = "11111111-0000-4000-8000-000000000001"
    other = "22222222-0000-4000-8000-000000000002"
    app = FastAPI()
    app.add_middleware(log.RequestLogMiddleware)

    @app.get("/engine/chat/sessions/{session_id}/messages")
    async def read(request: Request, session_id: str):
        if classification == "private":
            ids = [sid]
            log.observe_delegation_privacy(request.scope, log.PRIVATE_DELEGATION, ids)
            ids.clear()
        elif classification == "missing":
            log.observe_delegation_privacy(request.scope, log.UNKNOWN)
        elif classification == "unknown":
            log.observe_delegation_privacy(request.scope, log.UNKNOWN, (sid,))
        elif classification == "conflict":
            log.observe_delegation_privacy(request.scope, log.PRIVATE_DELEGATION, (sid,))
            log.observe_delegation_privacy(request.scope, log.OTHER, (sid,))
        elif classification == "unknown-then-normal":
            log.observe_delegation_privacy(request.scope, log.UNKNOWN)
            log.observe_delegation_privacy(request.scope, log.OTHER, (sid,))
        elif classification == "mismatch":
            log.observe_delegation_privacy(request.scope, log.OTHER, (other,))
        elif classification == "unsealed-normal":
            log.observe_delegation_privacy(request.scope, log.OTHER, (sid,))
        elif classification == "changed-after-seal":
            log.observe_delegation_privacy(request.scope, log.OTHER, (sid,))
            log.complete_delegation_privacy(request.scope)
            log.observe_delegation_privacy(request.scope, log.OTHER, (sid,))
        elif classification == "invalid":
            log.observe_delegation_privacy(request.scope, "browser-says-public", (sid,))
        elif classification == "missing-id":
            log.observe_delegation_privacy(request.scope, log.OTHER, (sid, None))
        elif classification == "invalid-id":
            log.observe_delegation_privacy(request.scope, log.OTHER, (sid, "not-a-session"))
        elif classification == "string-ids":
            log.observe_delegation_privacy(request.scope, log.OTHER, sid)
        if classification not in ("unobserved", "unsealed-normal", "changed-after-seal"):
            log.complete_delegation_privacy(request.scope)
        return {}

    headers = {**TOOL, SESSION_HEADER: sid, "X-Aria-Privacy": "normal"}
    assert TestClient(app).get(f"/engine/chat/sessions/{sid}/messages", headers=headers).status_code == 200
    row, = log.recorder.rows
    assert (row["session_id"], row["agent_id"], row["skill"], row["tool"], row["signed"]) == (None, None, None, None, False)
    assert row["route"] == log.PRIVATE_ROUTE
    assert row["tables_read"] == row["tables_written"] == []


def test_experimental_guard_preserves_proven_other_and_unrelated_telemetry(log, monkeypatch):
    monkeypatch.setattr(log, "_PRIVATE_DELEGATION_LOG_GUARD_ENABLED", True)
    sid = "11111111-0000-4000-8000-000000000001"
    app = FastAPI()
    app.add_middleware(log.RequestLogMiddleware)

    @app.get("/engine/chat/sessions/{session_id}/messages")
    async def normal(request: Request, session_id: str):
        log.observe_delegation_privacy(request.scope, log.OTHER, (sid,))
        log.complete_delegation_privacy(request.scope)
        return {}

    @app.get("/status")
    async def status():
        return {}

    @app.get("/unrelated")
    async def unrelated():
        return {}

    client = TestClient(app)
    assert client.get(f"/engine/chat/sessions/{sid}/messages", headers={**TOOL, SESSION_HEADER: sid}).status_code == 200
    assert client.get("/status", headers={CALLER_HEADER: "dashboard"}).status_code == 200
    assert client.get("/unrelated", headers={AGENT_HEADER: "aria", SKILL_HEADER: "tickets", TOOL_HEADER: "tickets__read"}).status_code == 200
    normal_row, unrelated_row, tool_row = log.recorder.rows
    assert (normal_row["session_id"], normal_row["agent_id"], normal_row["skill"], normal_row["tool"]) == (
        sid, "aria", "tickets", "tickets__read"
    )
    assert (unrelated_row["route"], unrelated_row["caller"]) == ("/status", "dashboard")
    assert (tool_row["route"], tool_row["agent_id"], tool_row["skill"], tool_row["tool"]) == (
        "/unrelated", "aria", "tickets", "tickets__read"
    )


def test_experimental_guard_is_off_by_default(log):
    sid = "11111111-0000-4000-8000-000000000001"
    app = FastAPI()
    app.add_middleware(log.RequestLogMiddleware)

    @app.get("/engine/chat/delegations")
    async def read(request: Request):
        log.observe_delegation_privacy(request.scope, log.PRIVATE_DELEGATION, (sid,))
        log.complete_delegation_privacy(request.scope)
        return {}

    assert TestClient(app).get("/engine/chat/delegations", headers={**TOOL, SESSION_HEADER: sid}).status_code == 200
    row, = log.recorder.rows
    assert (row["route"], row["session_id"], row["tool"]) == ("/engine/chat/delegations", sid, "tickets__read")


def test_experimental_guard_redacts_early_delegation_failure_and_ambiguous_tool_session(log, monkeypatch):
    monkeypatch.setattr(log, "_PRIVATE_DELEGATION_LOG_GUARD_ENABLED", True)
    app = FastAPI()
    app.add_middleware(log.RequestLogMiddleware)

    @app.get("/engine/chat/delegations")
    async def refused():
        raise HTTPException(status_code=403)

    @app.get("/unrelated")
    async def unrelated():
        return {}

    client = TestClient(app)
    assert client.get("/engine/chat/delegations").status_code == 403
    assert client.get("/unrelated", headers=TOOL).status_code == 200
    assert client.get("/unrelated", headers={SESSION_HEADER: TOOL[SESSION_HEADER]}).status_code == 200
    early, ambiguous, unsigned_session = log.recorder.rows
    assert early["route"] == log.PRIVATE_ROUTE
    assert (ambiguous["route"], ambiguous["session_id"], ambiguous["tool"]) == (log.PRIVATE_ROUTE, None, None)
    assert (unsigned_session["route"], unsigned_session["session_id"]) == (log.PRIVATE_ROUTE, None)


def test_experimental_guard_identifies_delegation_route_before_router_matching(log, monkeypatch):
    monkeypatch.setattr(log, "_PRIVATE_DELEGATION_LOG_GUARD_ENABLED", True)

    async def app(scope, receive, send):
        raise RuntimeError("before route matching")

    scope = {"type": "http", "method": "POST", "root_path": "/api", "path": "/api/engine/chat/delegations"}
    with pytest.raises(RuntimeError, match="before route matching"):
        asyncio.run(log.RequestLogMiddleware(app)(scope, None, None))
    row, = log.recorder.rows
    assert row["route"] == log.PRIVATE_ROUTE and row["status"] == 500


def test_experimental_guard_scopes_concurrent_requests_and_cleans_up_on_cancellation(log, monkeypatch):
    monkeypatch.setattr(log, "_PRIVATE_DELEGATION_LOG_GUARD_ENABLED", True)
    private_id = "11111111-0000-4000-8000-000000000001"
    normal_id = "22222222-0000-4000-8000-000000000002"

    def scope(sid):
        return {
            "type": "http", "method": "GET", "path": f"/engine/chat/sessions/{sid}/messages",
            "path_params": {"session_id": sid}, "route": SimpleNamespace(path="/engine/chat/sessions/{session_id}/messages"),
            "headers": [(name.lower().encode(), value.encode()) for name, value in {**TOOL, SESSION_HEADER: sid}.items()],
        }

    async def scenario():
        both_started = asyncio.Event()
        count = 0

        async def app(request_scope, receive, send):
            nonlocal count
            sid = request_scope["path_params"]["session_id"]
            log.observe_delegation_privacy(
                request_scope, log.PRIVATE_DELEGATION if sid == private_id else log.OTHER, (sid,)
            )
            log.complete_delegation_privacy(request_scope)
            count += 1
            if count == 2:
                both_started.set()
            await both_started.wait()
            if sid == private_id:
                raise asyncio.CancelledError
            await send({"type": "http.response.start", "status": 202, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        async def send(message):
            pass

        private_scope, normal_scope = scope(private_id), scope(normal_id)
        middleware = log.RequestLogMiddleware(app)
        results = await asyncio.gather(
            middleware(private_scope, None, send), middleware(normal_scope, None, send), return_exceptions=True
        )
        assert isinstance(results[0], asyncio.CancelledError) and results[1] is None
        assert log._PRIVACY_SCOPE_KEY not in private_scope and log._PRIVACY_SCOPE_KEY not in normal_scope

    asyncio.run(scenario())
    private_row = next(row for row in log.recorder.rows if row["status"] == 500)
    normal_row = next(row for row in log.recorder.rows if row["status"] == 202)
    assert (private_row["route"], private_row["session_id"], private_row["tool"]) == (log.PRIVATE_ROUTE, None, None)
    assert (normal_row["session_id"], normal_row["tool"]) == (normal_id, "tickets__read")


def test_experimental_guard_does_not_wait_for_a_late_background_classification(log, monkeypatch):
    monkeypatch.setattr(log, "_PRIVATE_DELEGATION_LOG_GUARD_ENABLED", True)
    sid = "11111111-0000-4000-8000-000000000001"
    app = FastAPI()
    app.add_middleware(log.RequestLogMiddleware)
    observed = []

    @app.get("/engine/chat/sessions/{session_id}/messages")
    async def read(request: Request, session_id: str, background: BackgroundTasks):
        def late():
            observed.append(log.recorder.rows[0]["route"])
            log.observe_delegation_privacy(request.scope, log.OTHER, (sid,))

        background.add_task(late)
        return {}

    assert TestClient(app).get(f"/engine/chat/sessions/{sid}/messages", headers={**TOOL, SESSION_HEADER: sid}).status_code == 200
    row, = log.recorder.rows
    assert observed == [log.PRIVATE_ROUTE]
    assert row["route"] == log.PRIVATE_ROUTE and row["session_id"] is None and row["tool"] is None


def test_a_streamed_answer_is_one_row_at_its_end_and_what_runs_after_the_response_is_not_counted(log, notes):
    http = TestClient(_app(notes))
    assert http.get("/stream").content == b"ab" and http.get("/later").status_code == 200
    streamed, later = log.recorder.rows
    assert streamed["route"] == "/stream" and streamed["duration_ms"] >= 40
    assert later["tables_read"] == []   # the background task read `tags` after the response had ended


@pytest.mark.parametrize("headers,expected", [
    ({}, ("other", None, None, None, None)),
    ({CALLER_HEADER: "dashboard"}, ("dashboard", None, None, None, None)),
    ({CALLER_HEADER: "Scheduler"}, ("scheduler", None, None, None, None)),
    ({CALLER_HEADER: "operator"}, ("other", None, None, None, None)),
    ({"Sec-Fetch-Mode": "cors"}, ("dashboard", None, None, None, None)),   # the browser, through the reverse proxy
    (TOOL, ("tool", "aria", "s-1", "tickets", "tickets__read")),
    ({**TOOL, CALLER_HEADER: "dashboard"}, ("tool", "aria", "s-1", "tickets", "tickets__read")),
    ({AGENT_HEADER: "aria", TOOL_HEADER: "bad\x00name"}, ("other", "aria", None, None, None)),
])
def test_the_kind_of_a_caller_is_what_its_headers_say(log, headers, expected):
    who = log.caller_of(headers)
    assert (who["caller"], who["agent_id"], who["session_id"], who["skill"], who["tool"]) == expected and who["signed"] is False


def test_a_good_signature_gives_the_agent_and_the_session_and_a_changed_name_is_only_what_was_said(log, monkeypatch):
    monkeypatch.setattr(turn_identity, "_signing_key", b"a-key-of-this-test")

    async def turn():
        turn_identity.begin_turn("aria", "s-1")
        with request_origin.running_tool("tickets", "tickets__read"):
            return {**turn_identity.turn_headers(), **request_origin.tool_headers()}
    sent = asyncio.run(turn())

    assert log.caller_of(sent) == {"caller": "tool", "agent_id": "aria", "session_id": "s-1", "signed": True,
                                   "skill": "tickets", "tool": "tickets__read"}
    forged = log.caller_of({**sent, AGENT_HEADER: "publisher"})
    assert (forged["agent_id"], forged["signed"], forged["caller"]) == ("publisher", False, "tool")


def test_the_operators_chat_a_refused_key_a_path_with_no_route_and_a_route_that_raises(log):
    http = TestClient(_app(), raise_server_exceptions=False)
    http.post("/engine/chat/sessions/s-1/messages", headers={CALLER_HEADER: "dashboard"})
    http.get("/tickets/1", headers={CALLER_HEADER: "dashboard"})
    http.get("/locked", headers=TOOL)
    http.get("/nowhere/at/all")
    assert http.get("/broken").status_code == 500
    chat, page, refused, nowhere, broken = log.recorder.rows

    assert (chat["caller"], chat["route"]) == ("operator_chat", "/engine/chat/sessions/{session_id}/messages")
    assert page["caller"] == "dashboard"
    assert (refused["status"], refused["caller"], refused["agent_id"], refused["tool"]) == (401, "other", None, None)
    assert (nowhere["route"], nowhere["status"]) == (log.NO_ROUTE, 404)
    assert (broken["route"], broken["status"]) == ("/broken", 500)


def test_health_metrics_and_the_logs_own_route_are_left_out(log):
    http = TestClient(_app())
    for path in ("/health", "/health/db", "/metrics", "/flow/measured"):
        assert http.get(path).status_code == 200
    assert not log.recorder.rows
    http.get("/docs2")
    assert [row["route"] for row in log.recorder.rows] == ["/docs2"]   # a prefix is a whole segment
    assert log.left_out({"path": "/api/health", "root_path": "/api"}) and log.left_out({"path": "/api/rpg/index.html", "root_path": "/api"})
    assert not log.left_out({"path": "/api/healthy", "root_path": "/api"})


def test_enabled_false_records_nothing_and_is_read_from_the_catalog_without_a_restart(log, monkeypatch):
    off = copy.deepcopy(workspace.load_workspace())
    off["request_log"]["enabled"] = False
    monkeypatch.setattr(log, "_load_yaml_or_json", lambda path: off)
    monkeypatch.setattr(log, "_catalog_seen", 0.0)   # the file changed since the writer last looked

    assert log.settings()["enabled"] is True and log.reread_catalog() and log.settings()["enabled"] is False
    assert TestClient(_app()).get("/tickets/1").status_code == 200 and not log.recorder.rows
    assert not log.reread_catalog()   # the same file is not read twice

    monkeypatch.setattr(log, "_catalog_seen", 0.0)
    monkeypatch.setattr(log, "_load_yaml_or_json", lambda path: {**off, "request_log": {"enabled": "yes"}})
    assert not log.reread_catalog() and log.settings()["enabled"] is False   # a bad section changes nothing


# ── The queue and its writer ─────────────────────────────────────────────────

def test_the_writer_writes_the_queue_in_batches_on_a_session_of_its_own_and_stops_cleanly(log, monkeypatch):
    monkeypatch.setitem(log._settings, "batch", 2)
    http = TestClient(_app())
    for number in range(5):
        http.get(f"/tickets/{number}", headers=TOOL)
    store = _Store()

    async def life():
        task = log.start(lambda: store)
        await asyncio.sleep(0.05)
        log.recorder.put({"late": True})
        await log.stop(task, lambda: store)
        return task
    task = asyncio.run(life())

    assert task.cancelled() and [len(rows) for _, rows in store.sent] == [2, 2, 1, 1] and store.commits == 4
    assert all(sql.startswith("INSERT INTO aria_engine.request_log (") for sql, _ in store.sent)
    assert set(store.sent[0][1][0]) == COLUMNS and store.sent[0][1][0]["tool"] == "tickets__read"
    assert log.recorder.stats() == {"enabled": True, "queued": 0, "written": 6, "dropped": 0, "failed": 0}


def test_a_writer_or_a_middleware_that_fails_changes_no_response_and_says_it_once(log, monkeypatch, caplog):
    http = TestClient(_app())
    assert [http.get(f"/tickets/{number}").json() for number in range(3)] == [{"id": "0"}, {"id": "1"}, {"id": "2"}]
    assert asyncio.run(log.recorder.flush(_Down)) == 0
    http.get("/tickets/3")
    assert asyncio.run(log.recorder.flush(_Down)) == 0
    assert (log.recorder.failed, log.recorder.written, len(log.recorder.rows)) == (4, 0, 0)

    monkeypatch.setattr(log.recorder, "put", MagicMock(side_effect=RuntimeError("the queue broke")))
    monkeypatch.setattr(log, "caller_of", MagicMock(side_effect=RuntimeError("the headers broke")))
    assert http.get("/tickets/4").json() == {"id": "4"}
    monkeypatch.undo()
    said = [record.getMessage() for record in caplog.records if record.name == "aria.request_log"]
    assert len(said) == 2 and "the write of a batch" in said[0] and "the start of a row" in said[1]


def test_a_full_queue_drops_its_oldest_rows_and_counts_them(log, monkeypatch):
    monkeypatch.setitem(log._settings, "queue", 3)
    for number in range(5):
        log.recorder.put({"n": number})
    assert [row["n"] for row in log.recorder.rows] == [2, 3, 4] and log.recorder.dropped == 2


# ── What was measured, read ──────────────────────────────────────────────────

SINCE = NOW - timedelta(hours=1)


def _measured(own):
    """A session that answers four groups of requests (some name the log's own table), one caller and the oldest row."""
    ticket = ("tickets", "tickets__read", "aria", "GET", "/tickets/{ticket_id}")
    groups = [
        (*ticket, ["aria_data.tickets", own], [], 4, 1, 80),
        (*ticket, ["aria_data.ticket_links", "aria_data.tickets"], [], 6, 0, 120),
        ("tickets", "tickets__note", "aria", "POST", "/tickets/{ticket_id}/notes",
         ["aria_data.tickets"], ["aria_data.ticket_notes", own], 2, 2, 30),
        (None, None, None, "GET", "/status", [], [own], 3, 0, 9),
    ]
    return _Store(("GROUP BY aria_engine.request_log.skill", groups),
                  ("GROUP BY aria_engine.request_log.caller", [("dashboard", "GET", "/status", 3, 0, 9)]),
                  ("min(aria_engine.request_log.at)", [SINCE]))


def test_measured_paths_split_the_groups_by_table_and_never_answer_the_logs_own_table(log):
    import request_flow

    db = _measured(log.own_table())
    rows = asyncio.run(request_flow.measured_paths(db, SINCE, NOW))
    assert rows[0] == {"skill": "tickets", "tool": "tickets__read", "agent": "aria", "method": "GET",
                       "route": "/tickets/{ticket_id}", "table": "aria_data.tickets", "access": "read",
                       "requests": 10, "failures": 1, "ms_avg": 20.0}
    assert [(row["tool"], row["table"], row["access"], row["requests"]) for row in rows[1:]] == [
        ("tickets__read", "aria_data.ticket_links", "read", 6),
        (None, None, None, 3),   # it touched no table but the log's own: the route is measured, the table is not answered
        ("tickets__note", "aria_data.ticket_notes", "write", 2),
        ("tickets__note", "aria_data.tickets", "read", 2),
    ]
    assert log.own_table() not in repr(rows)
    sent = db.sent[0][0]
    assert "count(*) FILTER (WHERE aria_engine.request_log.status >= " in sent and " LIMIT " in sent
    assert "aria_engine.request_log.at >= " in sent and "aria_engine.request_log.at < " in sent

    one, cut = asyncio.run(request_flow._paths(db, SINCE, NOW, 1, tool="tickets__read", session="s-1", table="aria_data.tickets"))
    asked = db.sent[-1][0]
    assert [row["table"] for row in one] == ["aria_data.tickets"] and cut is True
    assert "request_log.tool = " in asked and "request_log.session_id = " in asked and asked.count("@>") == 2
    assert asyncio.run(request_flow.measured_paths(db, SINCE, NOW, table=log.own_table())) == []

    assert asyncio.run(request_flow.measured_callers(db, SINCE, NOW)) == [
        {"caller": "dashboard", "method": "GET", "route": "/status", "requests": 3, "failures": 0, "ms_avg": 3.0}]


def test_get_flow_measured_answers_the_period_what_was_cut_and_since_when_the_measure_exists(log):
    from deps import get_db
    from routers import flow_measured

    db = _measured(log.own_table())

    async def _session():
        yield db
    app = FastAPI()
    app.include_router(flow_measured.router)
    app.dependency_overrides[get_db] = _session
    answer = TestClient(app).get("/flow/measured", params={"minutes": 999999, "tool": "tickets__read", "limit": 2}).json()
    limits = workspace.value("request_log", "read")

    assert answer["minutes"] == limits["max_minutes"]
    assert answer["cut"] == {"paths": True, "limit": 2, "max_minutes": limits["max_minutes"]}
    assert len(answer["paths"]) == 2 and answer["callers"][0]["caller"] == "dashboard"
    assert answer["recording_since"] == SINCE.isoformat() and answer["recording"]["enabled"] is True
    assert datetime.fromisoformat(answer["until"]) - datetime.fromisoformat(answer["since"]) == timedelta(minutes=limits["max_minutes"])
    assert TestClient(app).get("/flow/measured", params={"minutes": 0}).status_code == 422


# ── PostgreSQL: the table, its indexes, the removal ──────────────────────────

def test_the_table_its_indexes_and_the_removal_are_postgresql_statements(log):
    from db.models import RequestLog

    def sql(statement):
        return " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
    table = sql(CreateTable(RequestLog.__table__, if_not_exists=True))
    assert table.startswith("CREATE TABLE IF NOT EXISTS aria_engine.request_log ( id BIGSERIAL NOT NULL")
    assert "tables_read JSONB DEFAULT '[]'::jsonb NOT NULL" in table and "session_id VARCHAR(100)," in table
    indexes = {index.name: sql(CreateIndex(index, if_not_exists=True)) for index in RequestLog.__table__.indexes}
    assert set(indexes) == {"idx_request_log_at", "idx_request_log_tool", "idx_request_log_route", "idx_request_log_session"}
    assert indexes["idx_request_log_tool"].endswith("ON aria_engine.request_log (tool, at DESC)")

    store = _Store()
    asyncio.run(log._old_batch(store, 50, NOW))
    removal = store.sent[0][0]
    assert removal.startswith(
        "DELETE FROM aria_engine.request_log WHERE aria_engine.request_log.id IN (SELECT aria_engine.request_log.id "
        "FROM aria_engine.request_log WHERE aria_engine.request_log.at < ")
    assert " ORDER BY aria_engine.request_log.at LIMIT " in removal
    import cleanup_commands
    assert cleanup_commands.COMMANDS["request-log"][1] is log.prune
    assert "without an export" in log.prune_lines({"days": 14, "before": {"rows": 9, "old": 4}})[-1]
