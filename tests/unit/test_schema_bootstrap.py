"""S-282: schema steps at API start: one bootstrap at a time, time limits, visible failures. Fake connection, no database."""
import asyncio
import logging
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import TextClause
from sqlalchemy.schema import CreateIndex

INIT_SQL = Path(__file__).resolve().parents[2] / "stacks" / "brain" / "init-scripts"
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
    def __init__(self, fail_on=None, rows=(), answers=None):
        self.statements, self.fail_on, self.rows = [], fail_on or {}, list(rows)
        self.scripts = []  # the trigger scripts, which go to the driver whole
        self.raw, self.answers = [], answers or {}  # the statements as sent; the rows of a read, by marker

    async def execute(self, statement, params=None):
        sql = " ".join(str(statement).split())
        self.statements.append((sql, params))
        self.raw.append(statement)
        for marker, error in self.fail_on.items():
            if marker in sql:
                raise error
        for marker, rows in self.answers.items():
            if marker in sql:
                return SimpleNamespace(all=lambda: rows)
        return SimpleNamespace(all=lambda rows=(self.rows.pop(0) if self.rows else []): rows)

    async def get_raw_connection(self):
        async def execute(script):
            self.scripts.append(script)
        return SimpleNamespace(driver_connection=SimpleNamespace(execute=execute))

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _bootstrap(session, monkeypatch, fail_on=None, answers=None):
    conn = _Conn(fail_on, answers=answers)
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


# ── S-207: every step has a number and a line in aria_engine.schema_steps, and runs once ──

RECORD, CATALOG = "INSERT INTO aria_engine.schema_steps", "pg_catalog.pg_namespace"
NEW_HERE = {  # what the packages after the last deploy make: this host does not hold it yet
    ("relation", "aria_engine", "schema_steps", ""), ("relation", "aria_engine", "signing_keys", ""),
    ("relation", "aria_engine", "runs", ""), ("relation", "aria_engine", "operator_actions", ""),
    ("relation", "aria_engine", "external_actor_principals", ""),
    ("relation", "aria_engine", "external_actor_tasks", ""),
    ("relation", "aria_engine", "external_actor_events", ""),
    ("relation", "aria_data", "data_health_daily", ""), ("column", "aria_data", "model_usage", "run_id"),
    ("relation", "aria_engine", "idx_operator_actions_created", ""), ("relation", "aria_engine", "idx_runs_session", ""),
    ("relation", "aria_engine", "idx_runs_started", ""), ("relation", "aria_engine", "idx_runs_job_started", ""),
    ("relation", "aria_data", "idx_model_usage_run", ""),
    ("relation", "aria_engine", "idx_external_actor_principals_owner", ""),
    ("relation", "aria_engine", "idx_external_actor_principals_status", ""),
    ("relation", "aria_engine", "idx_external_actor_tasks_principal", ""),
    ("relation", "aria_engine", "idx_external_actor_tasks_session", ""),
    ("relation", "aria_engine", "idx_external_actor_tasks_run", ""),
    ("relation", "aria_engine", "idx_external_actor_events_task_sequence", ""),
    ("column", "aria_engine", "chat_messages", "participant_kind"),
    ("column", "aria_engine", "chat_messages", "actor_principal_id"),
    ("column", "aria_engine", "chat_messages_archive", "participant_kind"),
    ("column", "aria_engine", "chat_messages_archive", "actor_principal_id"),
}
_lines = lambda conn: [params for sql, params in conn.statements if sql.startswith(RECORD)]
_work = lambda conn: [sql for sql, _ in conn.statements
                      if sql.startswith(("CREATE", "ALTER", "INSERT")) and not sql.startswith(RECORD)]
_recorded = lambda lines: {"to_regclass": [(True,)],
                           "FROM aria_engine.schema_steps": [(line["number"], line["step"]) for line in lines]}


def test_every_step_runs_once_and_leaves_its_number_and_name_in_the_record(session, monkeypatch, caplog):
    # An empty database: every step runs and gets a line; the first step makes the record itself.
    caplog.set_level(logging.INFO)
    conn, report = _bootstrap(session, monkeypatch)
    sql, lines = [s for s, _ in conn.statements], _lines(conn)
    first = sql.index("SAVEPOINT sp_table_schema_steps")
    assert sql[first + 1] == "CREATE SCHEMA IF NOT EXISTS aria_engine"
    assert sql[first + 2].startswith("CREATE TABLE IF NOT EXISTS aria_engine.schema_steps (")
    assert sql[first + 3].startswith(RECORD) and sql[first + 4] == "RELEASE SAVEPOINT sp_table_schema_steps"
    assert lines[0] == {"number": 1, "step": "table_schema_steps", "outcome": "ran"}
    assert [line["number"] for line in lines] == list(range(1, len(lines) + 1))  # an order without gaps
    assert len({line["step"] for line in lines}) == len(lines) == report["steps"] == report["recorded"]
    assert sum(s.startswith("CREATE TABLE IF NOT EXISTS aria_engine.schema_steps") for s in sql) == 1
    assert "Schema step 1 [table_schema_steps]: ran" in caplog.messages

    # The next start: every name is in the record, so no step runs and no line is written.
    again, report = _bootstrap(session, monkeypatch, answers={"pg_trigger": [(1,)], **_recorded(lines)})
    assert _work(again) == [] and _lines(again) == []
    assert [s for s, _ in again.statements if s.startswith("SAVEPOINT")] == ["SAVEPOINT sp_schema_catalog"]
    assert report["steps"] == 0 and report["failed"] == [] and report["recorded"] == len(lines)
    assert any("Schema bootstrap: 0 steps ran, 0 failed" in m for m in caplog.messages)


def test_on_a_database_that_holds_the_objects_only_what_is_missing_runs(session, monkeypatch):
    # This host at its first start with the record: what is there counts as run and takes no lock;
    # what the last packages added runs once, in order.
    empty, _ = _bootstrap(session, monkeypatch)
    made = [session._made_by(str(raw) if isinstance(raw, TextClause) else raw) for raw in empty.raw]
    there = sorted({m for m in made if m and m not in NEW_HERE})
    conn, report = _bootstrap(session, monkeypatch, answers={CATALOG: there})
    missing = [sql for (sql, _), m in zip(empty.statements, made) if m in NEW_HERE or m is None]
    assert _work(conn) == ["CREATE SCHEMA IF NOT EXISTS aria_engine"] + [s for s in missing if s in _work(empty)]
    assert [s for s in _work(conn) if s.startswith("ALTER")] == [
        "ALTER TABLE aria_engine.chat_messages ADD COLUMN IF NOT EXISTS participant_kind VARCHAR(30)",
        "ALTER TABLE aria_engine.chat_messages ADD COLUMN IF NOT EXISTS actor_principal_id UUID",
        "ALTER TABLE aria_engine.chat_messages_archive ADD COLUMN IF NOT EXISTS participant_kind VARCHAR(30)",
        "ALTER TABLE aria_engine.chat_messages_archive ADD COLUMN IF NOT EXISTS actor_principal_id UUID",
        "ALTER TABLE aria_data.model_usage ADD COLUMN IF NOT EXISTS run_id UUID",
    ]
    assert any(s.startswith("INSERT INTO aria_engine.signing_keys") for s in _work(conn))
    lines = _lines(conn)
    assert len(lines) == len(_lines(empty)) and report["failed"] == []  # every step has its line
    assert report["steps"] == sum(line["outcome"] == "ran" for line in lines) < 30
    assert {line["outcome"] for line in lines} == {"ran", "present"}


def test_a_record_that_cannot_be_read_stops_the_bootstrap_before_any_step(session, monkeypatch):
    conn = _Conn({"FROM aria_engine.schema_steps": _db_error("InsufficientPrivilege", "42501", "permission denied")},
                 answers={"to_regclass": [(True,)]})
    monkeypatch.setattr(session, "async_engine", _engine(conn))
    with pytest.raises(RuntimeError):
        asyncio.run(session.ensure_schema())
    assert _work(conn) == [] and session.schema_report()["ran"] is False


def test_without_the_catalog_the_steps_run_as_before_and_the_failed_read_is_reported(session, monkeypatch):
    conn, report = _bootstrap(session, monkeypatch, {CATALOG: _db_error("UndefinedTable", "42P01", "no catalog")})
    assert conn.statements[5][0] == "ROLLBACK TO SAVEPOINT sp_schema_catalog"
    assert report["failed"] == [{"step": "schema_catalog", "error": "UndefinedTable 42P01"}] and report["steps"] > 200


def test_a_step_whose_line_cannot_be_written_is_rolled_back_and_reported(session, monkeypatch):
    conn, report = _bootstrap(session, monkeypatch, {RECORD: _db_error("UndefinedTable", "42P01", "no record")})
    assert report["failed"][0] == {"step": "table_schema_steps", "error": "UndefinedTable 42P01"}
    assert len(report["failed"]) == report["steps"] > 200 and report["recorded"] == 0
    released = [s for s, _ in conn.statements if s.startswith("RELEASE") and "sp_script_" not in s]  # those need no line
    assert released == ["RELEASE SAVEPOINT sp_schema_catalog"]


def test_a_destructive_step_and_a_name_used_twice_are_refused_and_reported(session, monkeypatch):
    # B-84: a drop or an index built CONCURRENTLY is an operator command, never a step of the start.
    conn, _ = _bootstrap(session, monkeypatch)
    run = lambda label, sql: asyncio.run(session._run_isolated(conn, label, sql))
    sent = len(conn.statements)
    assert run("drop_it", "DROP TABLE aria_data.goals") is False
    assert run("slow_index", "CREATE INDEX CONCURRENTLY IF NOT EXISTS i ON aria_data.goals (id)") is False
    assert run("turn_signing_key", "INSERT INTO aria_data.goals (id) VALUES (1)") is False
    assert len(conn.statements) == sent
    assert [failed["error"] for failed in session.schema_report()["failed"]] == [
        "not a start-up step (B-84)", "not a start-up step (B-84)", "name used by another step"]


def test_only_one_if_not_exists_statement_counts_as_run_when_its_object_is_there(session):
    made = session._made_by
    assert made("ALTER TABLE aria_data.goals ADD COLUMN IF NOT EXISTS a TEXT DEFAULT 'x'") == ("column", "aria_data", "goals", "a")
    assert made("ALTER TABLE aria_data.goals ADD COLUMN IF NOT EXISTS a TEXT, ADD COLUMN IF NOT EXISTS b TEXT") is None
    assert made("CREATE INDEX IF NOT EXISTS i ON aria_data.goals (id); DROP TABLE aria_data.goals") is None
    assert made("CREATE INDEX i ON aria_data.goals (id)") is None
    assert made('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"') == ("extension", "", "uuid-ossp", "")


def test_every_index_of_the_init_sql_is_made_by_ensure_schema_alone(session, monkeypatch):
    # DA-10: five indexes lived only in the init SQL, one of them the unique index behind message
    # de-duplication. An empty database gets them from the ORM; where they are, nothing is created.
    from sqlalchemy.dialects import postgresql

    plain = lambda sql: re.sub(r"\s*([(),])\s*", r"\1", " ".join(sql.split())).rstrip(";")
    name = lambda sql: sql.split(" ON ")[0].split()[-1]
    conn, _ = _bootstrap(session, monkeypatch)
    made = {plain(str(raw.compile(dialect=postgresql.dialect()))) for raw in conn.raw if isinstance(raw, CreateIndex)}
    made |= {plain(sql) for sql, _ in conn.statements if sql.startswith("CREATE INDEX")}  # the hand-written ones
    init = [plain(found.group(0)) for path in sorted(INIT_SQL.glob("*.sql"))
            for found in re.finditer(r"CREATE (?:UNIQUE )?INDEX [^;]+;", path.read_text())]
    assert len(init) > 100 and [sql for sql in init if name(sql) not in {name(sql) for sql in made}] == []
    only_there = [sql for sql in init if name(sql) in (
        "idx_heartbeat_job_name", "idx_agent_sessions_aria_sid", "idx_agent_sessions_external_sid",
        "idx_ecm_agent", "uq_ecm_session_client_message_id_user")]
    assert len(only_there) == 5 and [sql for sql in only_there if sql not in made] == []  # the same definition

    there = [("relation", sql.split(" ON ")[1].split(".")[0], name(sql), "") for sql in only_there]
    here, _ = _bootstrap(session, monkeypatch, answers={CATALOG: there})
    names = {name(sql) for sql in only_there}
    assert not names & {name(sql) for sql, _ in here.statements if sql.startswith("CREATE") and " ON " in sql}
    assert [line["outcome"] for line in _lines(here) if line["step"][4:] in names] == ["present"] * 5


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


def test_the_private_flag_of_a_session_is_one_added_column_with_a_default(session, monkeypatch):
    conn, report = _bootstrap(session, monkeypatch)
    sql = [statement for statement, _ in conn.statements]
    assert ("ALTER TABLE aria_engine.chat_sessions ADD COLUMN IF NOT EXISTS privacy_mode "
            "VARCHAR(20) NOT NULL DEFAULT 'normal'") in sql
    table = next(s for s in sql if s.startswith("CREATE TABLE IF NOT EXISTS aria_engine.chat_sessions "))
    archive = next(s for s in sql if s.startswith("CREATE TABLE IF NOT EXISTS aria_engine.chat_sessions_archive "))
    assert "privacy_mode VARCHAR(20) DEFAULT 'normal' NOT NULL" in table  # an empty database gets it from the table
    assert "privacy_mode" not in archive and report["failed"] == []  # a private session is never archived


def test_owner_class_and_provenance_are_added_columns_with_the_defaults_of_the_catalog(session, monkeypatch):
    conn, report = _bootstrap(session, monkeypatch)
    sql = [statement for statement, _ in conn.statements]
    for table in ("aria_engine.chat_sessions", "aria_engine.chat_sessions_archive",
                  "aria_data.memories", "aria_data.semantic_memories"):
        added = f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS "
        assert added + "owner_id VARCHAR(100) NOT NULL DEFAULT 'owner'" in sql
        assert added + "sensitivity VARCHAR(20) NOT NULL DEFAULT 'internal'" in sql
        assert added + "provenance VARCHAR(50) NOT NULL DEFAULT 'unknown'" in sql
        made = next(s for s in sql if s.startswith(f"CREATE TABLE IF NOT EXISTS {table} "))
        assert "sensitivity VARCHAR(20) DEFAULT 'internal' NOT NULL" in made  # an empty database: the table alone
    assert "ALTER TABLE aria_data.semantic_memories ADD COLUMN IF NOT EXISTS origin_session_id UUID" in sql
    rules = [rule for s in sql for rule in re.findall(r"(?:CONSTRAINT|CHECK)\b.*?(?=, CONSTRAINT|$)", s)]
    assert not [rule for rule in rules if "sensitivity" in rule]  # the route checks
    assert report["failed"] == []


def test_the_operator_log_table_is_made_at_start(session, monkeypatch):
    conn, report = _bootstrap(session, monkeypatch)
    table = next(s for s, _ in conn.statements if s.startswith("CREATE TABLE IF NOT EXISTS aria_engine.operator_actions "))
    assert all(f"{column} " in table for column in ("key_class", "action", "target", "created_at"))
    assert "REFERENCES" not in table and report["failed"] == []


def test_the_findings_store_is_made_at_start_with_one_row_per_kind_and_subject(session, monkeypatch):
    conn, report = _bootstrap(session, monkeypatch)
    made = [s for s, _ in conn.statements if "pattern_findings" in s]
    table = next(s for s in made if s.startswith("CREATE TABLE IF NOT EXISTS aria_data.pattern_findings "))
    columns = ("kind", "subject", "support", "recent", "period_days", "trend", "confidence", "evidence",
               "first_seen", "last_seen", "detected_at")
    assert all(f"{column} " in table for column in columns) and "REFERENCES" not in table and "vector" not in table.lower()
    unique = next(s for s in made if s.startswith("CREATE UNIQUE INDEX IF NOT EXISTS uq_pattern_findings_kind_subject "))
    assert " ".join(unique.split()).endswith("ON aria_data.pattern_findings (kind, subject)")
    # A new table and its indexes, nothing on a table that was there.
    assert not [s for s in made if s.startswith(("ALTER", "DROP", "DELETE", "UPDATE"))] and report["failed"] == []


def test_the_ticket_tables_are_made_at_start_beside_the_old_tables_which_no_step_touches(session, monkeypatch):
    conn, report = _bootstrap(session, monkeypatch)
    sql = [statement for statement, _ in conn.statements]
    for name in ("sprints", "tickets", "ticket_criteria", "ticket_links", "ticket_runs", "ticket_events"):
        table = next(s for s in sql if s.startswith(f"CREATE TABLE IF NOT EXISTS aria_data.{name} "))
        own = table.count("REFERENCES aria_data.tickets (id)") + table.count("REFERENCES aria_data.ticket_runs (id)")
        assert table.count("REFERENCES") == own  # no key to a table that was there
    tickets = next(s for s in sql if s.startswith("CREATE TABLE IF NOT EXISTS aria_data.tickets "))
    assert "parent_id UUID" in tickets and "parent_id UUID NOT NULL" not in tickets  # B-39
    assert "rank INTEGER" in tickets and "priority INTEGER" in tickets  # B-32
    sprints = next(s for s in sql if s.startswith("CREATE TABLE IF NOT EXISTS aria_data.sprints "))
    assert all(column in sprints for column in ("name VARCHAR(100) NOT NULL", "starts_on DATE", "ends_on DATE", "capacity INTEGER"))
    assert "UNIQUE (name)" in sprints  # B-39
    assert "met_by_agent BOOLEAN" in tickets and "verified VARCHAR(30)" in tickets  # B-31, B-41
    from sqlalchemy.dialects import postgresql  # the default dialect leaves out the WHERE of a partial index

    one_open_run = sorted(
        " ".join(str(step.compile(dialect=postgresql.dialect())).split()).split(" ON ", 1)[1] for step in conn.raw
        if str(getattr(getattr(step, "element", None), "name", "")).startswith("uq_ticket_runs_open"))
    assert one_open_run == [  # B-42
        "aria_data.ticket_runs (session_id) WHERE ended_at IS NULL AND specialist",
        "aria_data.ticket_runs (ticket_id) WHERE ended_at IS NULL",
    ]
    assert not [s for s in sql if "ticket" in s and ("aria_data.goals" in s or "improvement_proposals" in s)]
    assert report["failed"] == []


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


def test_the_trigger_scripts_run_only_where_the_triggers_are_missing(session, monkeypatch):
    conn, report = _bootstrap(session, monkeypatch)
    assert report["failed"] == [] and len(conn.scripts) == 2
    assert "CREATE TRIGGER protect_completed_chat_message" in conn.scripts[0]
    assert "CREATE TRIGGER bind_delegation_claim" in conn.scripts[1]
    assert not any(line.strip() in ("BEGIN;", "COMMIT;") for script in conn.scripts for line in script.splitlines())
    there, _ = _bootstrap(session, monkeypatch, answers={"pg_trigger": [(1,)]})
    assert there.scripts == []
