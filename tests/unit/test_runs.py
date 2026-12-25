"""DA-4: one run per attempt of a scheduled job and per turn of a delegated session.

The scheduler and the engine write through aria_engine/runs.py. The usage rows of a run carry
its id, and its provider requests are counted from them when it ends. A stand-in for the
session factory: no database, no HTTP.
"""
import ast
import asyncio
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from aria_engine import runs
from aria_engine.turn_outcome import TURN_CUT

ROOT = Path(__file__).resolve().parents[2]
SESSION = "3f2b1c9e-8d47-4c1a-9b6e-0a1d2c3e4f50"
STARTER = "11111111-0000-4000-8000-000000000001"
PARENT = uuid.UUID("99999999-0000-4000-8000-000000000009")


@pytest.fixture(autouse=True)
def real_models(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models  # noqa: F401


class _Store:
    """Stands in for a session factory: keeps the rows added and the updates, answers the two reads."""

    def __init__(self, counted=0, open_run=None, away=False):
        self.rows, self.updates, self.reads = [], [], []
        self.counted, self.open_run, self.away = counted, open_run, away

    def __call__(self):
        if self.away:
            raise RuntimeError("database away")
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def add(self, row):
        self.rows.append(row)

    async def commit(self):
        pass

    async def execute(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = " ".join(str(compiled).split())
        (self.updates if sql.startswith("UPDATE") else self.reads).append((sql, compiled.params))
        return SimpleNamespace(scalar_one=lambda: self.counted, scalar_one_or_none=lambda: self.open_run)


def _session(session_type="scoped", metadata=None, agent_id="creator"):
    return SimpleNamespace(id=uuid.UUID(SESSION), session_type=session_type, agent_id=agent_id, metadata_json=metadata or {})


# ── A run, from its start to its end ──────────────────────────────────────────

def test_a_run_is_written_at_its_start_and_ended_with_the_requests_counted_from_its_usage_rows():
    from aria_engine.telemetry import PROVIDER_REQUEST_KINDS

    store = _Store(counted=7)

    async def attempt():
        run_id = await runs.open_run(store, kind=runs.CRON, job_id="work_cycle", agent_id="aria")
        during = runs.current_run_id()
        await runs.attach_session(store, SESSION)
        await runs.end_run(store, runs.SUCCESS)
        await runs.end_run(store, runs.FAILED, "a second end changes nothing")
        return run_id, during, runs.current_run_id()

    run_id, during, after = asyncio.run(attempt())
    row = store.rows[0]
    assert (row.id, row.kind, row.job_id, row.agent_id, row.session_id, row.ended_at, row.outcome) == (
        run_id, "cron", "work_cycle", "aria", None, None, None)
    assert during == run_id and after is None
    (_, attached), (end_sql, ended) = store.updates
    assert attached["session_id"] == uuid.UUID(SESSION) and attached["id_1"] == run_id
    (count_sql, counted), = store.reads
    assert "FROM aria_data.model_usage" in count_sql and counted["run_id_1"] == run_id
    assert sorted(counted["call_kind_1"]) == sorted(PROVIDER_REQUEST_KINDS)
    assert "ended_at IS NULL" in end_sql and ended["id_1"] == run_id
    assert (ended["outcome"], ended["provider_requests"], ended["error"]) == ("success", 7, None)


def test_usage_rows_written_during_a_run_carry_its_id_also_from_a_task_started_in_it():
    from aria_engine.telemetry import usage_row

    def written():
        return usage_row(model="some-alias", call_kind="final").run_id

    async def later():  # the gateway writes its rows from a task of its own
        return written()

    async def turn():
        before = written()
        run_id = await runs.open_run(_Store(), kind=runs.CRON, job_id="work_cycle")
        in_task = await asyncio.ensure_future(later())
        await runs.end_run(_Store(), runs.SUCCESS)
        return before, run_id, in_task, written()

    before, run_id, in_task, after = asyncio.run(turn())
    assert run_id is not None and (before, in_task, after) == (None, run_id, None)
    assert usage_row(model="some-alias", call_kind="final", run_id=PARENT).run_id == PARENT


def test_a_run_that_cannot_be_written_stops_nothing():
    away = _Store(away=True)

    async def attempt():
        run_id = await runs.open_run(away, kind=runs.CRON, job_id="work_cycle")
        await runs.attach_session(away, SESSION)
        await runs.end_run(away, runs.SUCCESS)
        await runs.record_skipped(away, job_id="work_cycle", agent_id="aria", reason="spent")
        await runs.end_open_runs(away, runs.CRON)
        await runs.end_open_runs(None, runs.CRON)  # a scheduler without a session factory
        await runs.begin_turn(away, _session(runs.SCHEDULED_SESSION_TYPE))
        return run_id, runs.current_run_id()

    assert asyncio.run(attempt()) == (None, None)


# ── The scheduler: one run per attempt, and a cycle it did not start ──────────

def _scheduler(store, dispatch=None, skip=""):
    from aria_engine.scheduler import EngineScheduler

    scheduler = EngineScheduler.__new__(EngineScheduler)
    scheduler._job_semaphore = asyncio.Semaphore(1)
    scheduler._session_factory = store
    for name in ("_update_job_state", "_write_heartbeat_log", "_run_redo_steps"):
        setattr(scheduler, name, AsyncMock())
    scheduler._allowance_skip = AsyncMock(return_value=skip)
    scheduler._dispatch_to_agent = dispatch or AsyncMock()
    return scheduler


def _execute(scheduler, retries=0):
    asyncio.run(scheduler._execute_job("work_cycle", "aria", "prompt", "go", "isolated", 30, retries, job_name="work_cycle"))


def test_the_scheduler_writes_a_run_for_an_attempt_and_ends_it_with_the_outcome_of_the_turn():
    store, during = _Store(counted=4), []

    async def dispatch(**job):
        during.append(runs.current_run_id())
        return {"model": "some-alias", "finish_reason": TURN_CUT}

    _execute(_scheduler(store, dispatch))

    (row,) = store.rows
    assert (row.kind, row.job_id, row.agent_id) == ("cron", "work_cycle", "aria") and during == [row.id]
    ((_, ended),) = store.updates
    assert (ended["id_1"], ended["outcome"], ended["provider_requests"]) == (row.id, "cut", 4)


def test_every_failed_attempt_is_a_run_of_its_own_with_its_error(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())  # the pause before the second attempt
    store = _Store()
    dispatch = AsyncMock(side_effect=RuntimeError("Job work_cycle message failed: HTTP 500"))

    _execute(_scheduler(store, dispatch), retries=1)

    assert [row.job_id for row in store.rows] == ["work_cycle"] * 2 and dispatch.await_count == 2
    assert [(ended["id_1"], ended["outcome"], ended["error"]) for _, ended in store.updates] == [
        (row.id, "failed", "Job work_cycle message failed: HTTP 500") for row in store.rows]


def test_a_cycle_that_was_not_started_is_a_run_that_ends_at_once_with_the_reason():
    store = _Store()
    scheduler = _scheduler(store, skip="the daily allowance is spent")

    _execute(scheduler)

    (row,) = store.rows
    assert (row.kind, row.job_id, row.agent_id, row.session_id) == ("cron", "work_cycle", "aria", None)
    assert (row.outcome, row.provider_requests, row.error) == ("skipped", 0, "the daily allowance is spent")
    assert row.ended_at == row.started_at and row.ended_at is not None
    scheduler._dispatch_to_agent.assert_not_awaited()
    assert store.updates == []


def _response(status, data):
    response = MagicMock(status=status)
    response.json = AsyncMock(return_value=data)
    response.text = AsyncMock(return_value="")
    response.__aenter__ = AsyncMock(return_value=response)
    response.__aexit__ = AsyncMock(return_value=False)
    return response


def test_the_run_names_its_session_before_the_scheduler_sends_the_message(monkeypatch):
    store, posted = _Store(), []
    scheduler = _scheduler(store)
    del scheduler._dispatch_to_agent  # the real one
    scheduler._agent_is_isolated = AsyncMock(return_value=True)  # no working memory is fetched

    def post(url, **request):
        posted.append((url.split("/api/", 1)[1], request["json"].get("session_type"), len(store.updates)))
        return _response(201, {"id": SESSION}) if url.endswith("/sessions") else _response(200, {"content": "ok"})

    http = MagicMock()
    http.post.side_effect = post
    http.delete.return_value = _response(204, {})
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=http)
    client.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr("aiohttp.ClientSession", MagicMock(return_value=client))

    async def attempt():
        run_id = await runs.open_run(store, kind=runs.CRON, job_id="nightly_check", agent_id="aria")
        await scheduler._dispatch_to_agent(
            job_id="nightly_check", agent_id="aria", payload_type="prompt", payload="go", session_mode="isolated")
        return run_id

    run_id = asyncio.run(attempt())
    assert posted == [
        ("engine/chat/sessions", runs.SCHEDULED_SESSION_TYPE, 0),
        (f"engine/chat/sessions/{SESSION}/messages", None, 1),  # the session was recorded before this request
    ]
    assert store.updates[0][1]["session_id"] == uuid.UUID(SESSION) and store.updates[0][1]["id_1"] == run_id


# ── The engine: a turn and its run ────────────────────────────────────────────

def _turn(store, session, fail=None, finish_reason="stop"):
    class Engine:
        _db_factory = store

        @runs.ends_its_run
        async def send_message(self):
            await runs.begin_turn(self._db_factory, session)
            during = runs.current_run_id()
            if fail:
                raise fail
            return SimpleNamespace(finish_reason=finish_reason, during=during)

    async def turn():
        response = await Engine().send_message()
        return response, runs.current_run_id()

    return asyncio.run(turn())


def test_the_turn_of_a_scheduled_session_takes_the_run_the_scheduler_wrote_and_leaves_its_end_to_the_scheduler():
    store = _Store(open_run=PARENT)

    response, after = _turn(store, _session(runs.SCHEDULED_SESSION_TYPE, agent_id="aria"))

    assert (response.during, after) == (PARENT, None)
    ((sql, read),) = store.reads
    assert read["session_id_1"] == uuid.UUID(SESSION) and read["kind_1"] == "cron" and "ended_at IS NULL" in sql
    assert store.rows == [] and store.updates == []


@pytest.mark.parametrize("finish_reason, outcome", [("stop", "success"), (TURN_CUT, "cut")])
def test_a_delegated_turn_is_a_run_under_the_run_that_started_it_and_the_engine_ends_it(finish_reason, outcome):
    import deps

    store = _Store(counted=2, open_run=PARENT)

    response, after = _turn(store, _session(metadata={deps.SESSION_STARTER_KEY: STARTER}), finish_reason=finish_reason)

    (row,) = store.rows
    assert (row.kind, row.job_id, row.agent_id, row.session_id, row.parent_run_id) == (
        "delegation", None, "creator", uuid.UUID(SESSION), PARENT)
    assert store.reads[0][1]["session_id_1"] == uuid.UUID(STARTER)  # the open run of the session that delegated
    assert (response.during, after) == (row.id, None)
    ((_, ended),) = store.updates
    assert (ended["id_1"], ended["outcome"], ended["provider_requests"], ended["error"]) == (
        row.id, outcome, 2, "ended by its limit of the turn" if outcome == "cut" else None)


def test_a_delegated_turn_that_fails_ends_its_run_as_failed_and_the_error_still_reaches_the_caller():
    import deps

    store = _Store()

    with pytest.raises(RuntimeError, match="the model gave no answer"):
        _turn(store, _session(metadata={deps.SESSION_STARTER_KEY: STARTER}), fail=RuntimeError("the model gave no answer"))

    ((_, ended),) = store.updates
    assert (ended["id_1"], ended["outcome"]) == (store.rows[0].id, "failed")
    assert ended["error"] == "RuntimeError: the model gave no answer"


def test_a_session_that_nobody_scheduled_or_delegated_has_no_run():
    store = _Store(open_run=PARENT)

    response, _ = _turn(store, _session("interactive", {"origin": "api"}, agent_id="aria"))

    assert response.during is None and (store.rows, store.reads, store.updates) == ([], [], [])


def test_the_engine_ties_its_turn_to_a_run_and_ends_the_run_it_opened():
    tree = ast.parse((ROOT / "aria_engine/chat_engine.py").read_text())
    turn = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == "send_message")
    assert [ast.unparse(decorator) for decorator in turn.decorator_list] == [
        "reset_identity_after_turn", "ends_its_run"]
    calls = [ast.unparse(n) for n in ast.walk(turn) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "begin_run_turn"]
    assert calls == ["begin_run_turn(self._db_factory, session)"]


# ── Run rows are kept ─────────────────────────────────────────────────────────

def test_only_the_runs_module_writes_run_rows_and_nothing_deletes_them():
    users = sorted(
        str(path.relative_to(ROOT)) for folder in ("src", "aria_engine", "aria_skills")
        for path in (ROOT / folder).rglob("*.py") if "EngineRun" in path.read_text(encoding="utf-8", errors="ignore")
    )
    # they select run rows and write none
    readers = ["src/api/pattern_detection.py", "src/api/routers/digests.py", "src/api/routers/flow.py", "src/api/routers/identity_flow.py",
               "src/api/routers/lessons.py", "src/api/routers/memory_flow.py", "src/api/routers/reviews.py", "src/api/routers/ticket_queue.py"]
    assert users == sorted(["aria_engine/runs.py", "src/api/db/models.py", *readers])
    for reader in readers:
        text = (ROOT / reader).read_text()
        assert not any(mark in text for mark in ("EngineRun(", "update(EngineRun", "delete(EngineRun", "insert(EngineRun"))
    source = (ROOT / "aria_engine/runs.py").read_text()
    assert "delete(" not in source and "DELETE" not in source
