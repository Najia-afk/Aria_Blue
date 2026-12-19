"""S-282: schema steps at API start: one bootstrap at a time, time limits, visible failures. Fake connection, no database."""
import asyncio
import logging
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

SET = "SELECT set_config(:name, :value, true)"
_engine = lambda conn: SimpleNamespace(begin=lambda: conn, connect=lambda: conn)


@pytest.fixture
def session(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.session as module
    monkeypatch.setattr(module, "_schema_report", {"ran": False, "steps": 0, "failed": []})
    return module


def _db_error(name, sqlstate, text):  # shaped like a SQLAlchemy error: the driver's error is in ``orig``
    error = RuntimeError(text)
    error.orig = type(name, (Exception,), {"sqlstate": sqlstate})(text)
    return error


class _Conn:
    def __init__(self, fail_on=None, rows=()):
        self.statements, self.fail_on, self.rows = [], fail_on or {}, list(rows)

    async def execute(self, statement, params=None):
        sql = " ".join(str(statement).split())
        self.statements.append((sql, params))
        for marker, error in self.fail_on.items():
            if marker in sql:
                raise error
        return SimpleNamespace(all=lambda rows=(self.rows.pop(0) if self.rows else []): rows)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _bootstrap(session, monkeypatch, fail_on=None):
    conn = _Conn(fail_on)
    monkeypatch.setattr(session, "async_engine", _engine(conn))
    asyncio.run(session.ensure_schema())  # a failed step never raises
    return conn, session.schema_report()


def test_bootstrap_waits_for_another_one_then_limits_every_step(session, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    conn, report = _bootstrap(session, monkeypatch)
    assert conn.statements[:3] == [
        (SET, {"name": "statement_timeout", "value": "60000ms"}),
        ("SELECT pg_advisory_xact_lock(hashtext(:name))", {"name": "aria.ensure_schema"}),
        (SET, {"name": "lock_timeout", "value": "5000ms"}),
    ]
    assert conn.statements[3][0].startswith("SAVEPOINT")  # no step before the lock and the limits
    assert report["ran"] is True and report["failed"] == [] and report["steps"] > 200
    assert any("Schema bootstrap: %d steps ran, 0 failed" % report["steps"] in m for m in caplog.messages)


def test_no_step_runs_when_the_wait_for_another_bootstrap_runs_out(session, monkeypatch):
    conn = _Conn({"pg_advisory_xact_lock": _db_error(
        "QueryCanceled", "57014", "canceling statement due to statement timeout")})
    monkeypatch.setattr(session, "async_engine", _engine(conn))
    with pytest.raises(RuntimeError):
        asyncio.run(session.ensure_schema())  # the API's lifespan logs it and the start goes on
    assert session.schema_report() == {"ran": False, "steps": 0, "failed": []}
    assert len(conn.statements) == 2  # the statement limit and the lock: no step ran without them


def test_failed_step_is_an_error_with_its_statement_and_the_start_goes_on(session, monkeypatch, caplog):
    conn, report = _bootstrap(session, monkeypatch, {"ADD COLUMN IF NOT EXISTS agent_type": _db_error(
        "LockNotAvailable", "55P03", "canceling statement due to lock timeout")})
    assert report["ran"] is True
    assert report["failed"] == [{"step": "col_aria_engine.agent_state_agent_type", "error": "LockNotAvailable 55P03"}]
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert any("Schema step failed [col_aria_engine.agent_state_agent_type]: LockNotAvailable 55P03" in e
               and "ALTER TABLE aria_engine.agent_state ADD COLUMN" in e for e in errors)
    assert any("1 failed" in e and "col_aria_engine.agent_state_agent_type" in e for e in errors)
    # the steps after the failed one still ran
    assert any("ADD COLUMN IF NOT EXISTS parent_agent_id" in sql for sql, _ in conn.statements)


def test_already_there_is_not_a_failure_and_a_stored_value_is_shown_nowhere(session, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    _, report = _bootstrap(session, monkeypatch, {
        "CREATE TABLE IF NOT EXISTS aria_data.model_usage": _db_error("DuplicateTable", "42P07", "relation already exists"),
        "CREATE TABLE IF NOT EXISTS aria_data.goals": _db_error(
            "UniqueViolation", "23505", 'duplicate key value violates unique constraint "pg_type_typname_nsp_index"'),
        # A unique index that cannot be built: the database quotes the duplicated key after the first
        # line. This key imitates the catalog's own violation and must not make the step "already there".
        "CREATE INDEX IF NOT EXISTS idx_model_usage_model ON": _db_error(
            "UniqueViolation", "23505", 'could not create unique index "idx_model_usage_model"\n'
            'DETAIL:  Key (model)=(a stored value, constraint "pg_x") is duplicated.'),
    })
    assert report["failed"] == [{"step": "idx_idx_model_usage_model", "error": "UniqueViolation 23505"}]
    assert "a stored value" not in str(report) and "a stored value" not in caplog.text
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert any("Schema step failed [idx_idx_model_usage_model]: UniqueViolation 23505" in e for e in errors)


def test_the_signing_key_row_is_made_at_start_and_no_statement_text_or_log_holds_its_value(session, monkeypatch, caplog):
    from db.models import EngineSigningKey

    first, second = (session._signing_key_row().compile().params for _ in range(2))
    assert first["purpose"] == EngineSigningKey.TURN_IDENTITY and len(first["secret"]) == 64
    assert first["secret"] != second["secret"]  # a fresh value at every start; the stored row is kept

    monkeypatch.setattr("secrets.token_hex", lambda size: "ab" * size)
    conn, report = _bootstrap(session, monkeypatch, {"INSERT INTO aria_engine.signing_keys": _db_error(
        "InsufficientPrivilege", "42501", "permission denied for table signing_keys")})
    steps = [sql for sql, _ in conn.statements if "aria_engine.signing_keys" in sql]
    assert steps[0].startswith("CREATE TABLE IF NOT EXISTS aria_engine.signing_keys")
    assert steps[1].startswith("INSERT INTO aria_engine.signing_keys (purpose, secret) VALUES (")
    assert steps[1].endswith("ON CONFLICT (purpose) DO NOTHING")
    assert report["failed"] == [{"step": "turn_signing_key", "error": "InsufficientPrivilege 42501"}]
    assert "ab" * 32 not in caplog.text + "".join(sql for sql, _ in conn.statements)


def test_runs_table_and_the_run_of_a_usage_row_are_made_at_start_with_no_key_to_a_job_or_a_session(session, monkeypatch):
    conn, report = _bootstrap(session, monkeypatch)
    sql = [statement for statement, _ in conn.statements]
    table = next(s for s in sql if s.startswith("CREATE TABLE IF NOT EXISTS aria_engine.runs "))
    assert table.count("REFERENCES") == 1 and "REFERENCES aria_engine.runs (id)" in table  # its parent run only
    assert "ALTER TABLE aria_data.model_usage ADD COLUMN IF NOT EXISTS run_id UUID" in sql
    assert sql.index("ALTER TABLE aria_data.model_usage ADD COLUMN IF NOT EXISTS run_id UUID") < next(
        n for n, s in enumerate(sql) if s.startswith("CREATE INDEX IF NOT EXISTS idx_model_usage_run "))
    assert report["failed"] == []


def test_the_operator_log_table_is_made_at_start(session, monkeypatch):
    conn, report = _bootstrap(session, monkeypatch)
    table = next(s for s, _ in conn.statements if s.startswith("CREATE TABLE IF NOT EXISTS aria_engine.operator_actions "))
    assert all(f"{column} " in table for column in ("key_class", "action", "target", "created_at"))
    assert "REFERENCES" not in table and report["failed"] == []


def test_health_reports_missing_columns_and_a_bootstrap_that_did_not_run(session, monkeypatch):
    tables = session.Base.metadata.sorted_tables
    names, every = [(t.name,) for t in tables], [(t.schema, t.name, c.name) for t in tables for c in t.columns]

    def health(columns, report):
        monkeypatch.setattr(session, "async_engine", _engine(_Conn(rows=[names, [("vector",)], columns])))
        monkeypatch.setattr(session, "_schema_report", report)
        return asyncio.run(session.check_database_health())

    ran = {"ran": True, "steps": 5, "failed": []}
    assert health(every, dict(ran))["status"] == "ok"
    lacking = health([c for c in every if c[1:] != ("model_usage", "latency_ms")], dict(ran))
    assert lacking["missing_columns"] == ["aria_data.model_usage.latency_ms"] and lacking["missing"] == []
    assert lacking["status"] == "degraded" and lacking["schema_bootstrap"] == ran
    assert health(every, {"ran": False, "steps": 0, "failed": []})["status"] == "degraded"


def test_duplicate_lookup_index_is_one_plain_step_and_its_failure_is_reported_while_the_start_goes_on(session, monkeypatch):
    # S-153: built at the start like every other index; never unique, never a statement run by hand.
    statement = "CREATE INDEX IF NOT EXISTS idx_semantic_source_content_md5 ON aria_data.semantic_memories (source, md5(content))"
    conn, report = _bootstrap(session, monkeypatch, {statement: _db_error(
        "LockNotAvailable", "55P03", "canceling statement due to lock timeout")})
    assert [sql for sql, _ in conn.statements].count(statement) == 1
    assert report["ran"] is True
    assert report["failed"] == [{"step": "idx_idx_semantic_source_content_md5", "error": "LockNotAvailable 55P03"}]


def test_checkpoint_copies_table_is_created_at_start_and_working_memory_is_not_altered(session, monkeypatch):
    # S-158: one new table through the ORM; no column, constraint or index is added to the existing table.
    conn, report = _bootstrap(session, monkeypatch)
    created = [sql for sql, _ in conn.statements if sql.startswith("CREATE TABLE IF NOT EXISTS aria_data.working_memory_checkpoints")]
    assert len(created) == 1 and "PRIMARY KEY (id)" in created[0] and "rows JSONB NOT NULL" in created[0]
    assert not any("ALTER TABLE aria_data.working_memory" in sql for sql, _ in conn.statements)
    assert not any("working_memory_checkpoints" in sql for sql, _ in conn.statements if sql.startswith("CREATE INDEX"))
    assert report["ran"] is True and report["failed"] == []
