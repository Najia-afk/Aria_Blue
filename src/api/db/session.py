"""
Database engine & async session factory.

Driver: psycopg 3 (postgresql+psycopg)
ORM:    SQLAlchemy 2.0 async
"""

import logging
import os
import re
from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.schema import CreateIndex, CreateTable

from config import DATABASE_URL, SCHEMA_LOCK_TIMEOUT_MS, SCHEMA_STATEMENT_TIMEOUT_MS
from .models import Base, SchemaStep, _SCOPE_CLASS, _SCOPE_OWNER

logger = logging.getLogger("aria.db")


# ── URL helpers ──────────────────────────────────────────────────────────────

def _as_psycopg_url(url: str) -> str:
    """Convert any PostgreSQL URL to the runtime async dialect.

    Windows: asyncpg (psycopg async has Proactor loop limitations)
    Others:  psycopg
    """
    target_prefix = (
        "postgresql+asyncpg://"
        if os.name == "nt"
        else "postgresql+psycopg://"
    )
    for prefix in (
        "postgresql+psycopg://",
        "postgresql+asyncpg://",
        "postgresql://",
    ):
        if url.startswith(prefix):
            return url.replace(prefix, target_prefix, 1)
    return url


def _litellm_url_from(url: str) -> str:
    """Derive LiteLLM connection URL from the main DATABASE_URL.

    Same host/credentials/database, but with search_path set to the
    ``litellm`` schema so LiteLLM tables are transparently isolated.
    """
    # Strip any existing query params, then add search_path
    base = url.split("?")[0]
    return f"{base}?options=-csearch_path%3Dlitellm"


# ── Engine + session factory ─────────────────────────────────────────────────

async_engine = create_async_engine(
    _as_psycopg_url(DATABASE_URL),
    pool_size=10,
    max_overflow=20,
    pool_timeout=30,
    pool_recycle=3600,
    pool_pre_ping=True,
    echo=False,
)

AsyncSessionLocal = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


# ── LiteLLM database (separate DB, same PG instance) ────────────────────────

litellm_engine = create_async_engine(
    _as_psycopg_url(_litellm_url_from(DATABASE_URL)),
    pool_size=3,
    max_overflow=5,
    pool_timeout=15,
    pool_recycle=3600,
    pool_pre_ping=True,
    echo=False,
)

LiteLLMSessionLocal = async_sessionmaker(
    litellm_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

# ── Validation helpers ───────────────────────────────────────────────────────

_VALID_TABLE_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def _validate_table_name(name: str) -> str:
    """Return *name* unchanged if it is a safe SQL identifier, else raise ValueError.

    Only lowercase letters, digits, and underscores are allowed (no schema
    prefix, no quotes).  This is defense-in-depth against SQL injection when
    table names are interpolated into raw SQL (e.g. ANALYZE).
    """
    if not _VALID_TABLE_RE.match(name):
        raise ValueError(f"Invalid table name: {name!r}")
    return name


# ── Schema bootstrapping ────────────────────────────────────────────────────

# What the last ensure_schema() of this process did; shown by GET /health/db (S-282).
_schema_report: dict = {"ran": False, "steps": 0, "failed": []}
# SQLSTATE of "it is already there" (schema, relation, column, object): another creator was first.
_ALREADY_THERE = frozenset({"42P06", "42P07", "42701", "42710"})
# The record of schema steps as this bootstrap sees it (S-207): the names in the record and the
# highest number there, what the database held when the bootstrap began, what each name stands for.
_steps: dict = {"recorded": set(), "last": 0, "there": frozenset(), "seen": {}}
# What the database holds, as (kind, schema, name, column): schemas, extensions, relations, columns.
_WHAT_IS_THERE = (
    "SELECT 'schema', '', CAST(nspname AS text), '' FROM pg_catalog.pg_namespace "
    "UNION ALL SELECT 'extension', '', CAST(extname AS text), '' FROM pg_catalog.pg_extension "
    "UNION ALL SELECT 'relation', CAST(n.nspname AS text), CAST(c.relname AS text), '' "
    "FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname NOT IN ('pg_catalog', 'pg_toast', 'information_schema') "
    "UNION ALL SELECT 'column', CAST(n.nspname AS text), CAST(c.relname AS text), CAST(a.attname AS text) "
    "FROM pg_catalog.pg_attribute a JOIN pg_catalog.pg_class c ON c.oid = a.attrelid "
    "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
    "WHERE a.attnum > 0 AND NOT a.attisdropped "
    "AND n.nspname NOT IN ('pg_catalog', 'pg_toast', 'information_schema')"
)
# A hand-written step that says IF NOT EXISTS, by the shape of its one statement: what it makes.
_IF_NOT_EXISTS = re.compile(
    r'CREATE (?P<kind>SCHEMA|EXTENSION) IF NOT EXISTS "?(?P<name>[\w-]+)"?'
    r"|CREATE (?:UNIQUE )?INDEX IF NOT EXISTS (?P<index>\w+) ON (?P<index_schema>\w+)\.\w+ [^;]*"
    r"|ALTER TABLE (?P<schema>\w+)\.(?P<table>\w+) ADD COLUMN IF NOT EXISTS (?P<column>\w+) "
    r"(?:(?!\b(?:ADD|ALTER|DROP)\b)[^;])*"
)
# B-84: what is never a start-up step: a statement that destroys, or an index built CONCURRENTLY
# (the bootstrap is one transaction). Such a step is an operator command with a dry run.
_NOT_AT_START = re.compile(
    r"^\s*(?:DROP|TRUNCATE|DELETE|UPDATE)\b|^\s*ALTER\b.*\b(?:DROP|RENAME)\b|\bCONCURRENTLY\b", re.I | re.S)


def schema_report() -> dict:
    """Steps run by the last schema bootstrap and the steps that failed."""
    return {**_schema_report, "failed": list(_schema_report["failed"])}


def _made_by(sql):
    """The object a step makes when its statement says IF NOT EXISTS, as (kind, schema, name, column).

    Where that object is there the statement does nothing, so the step counts as run without
    the lock the statement takes. None for any other statement: it runs once.
    """
    if isinstance(sql, (CreateTable, CreateIndex)):
        table = sql.element if isinstance(sql, CreateTable) else sql.element.table
        return ("relation", table.schema, sql.element.name, "") if sql.if_not_exists else None
    found = _IF_NOT_EXISTS.fullmatch(sql) if isinstance(sql, str) else None
    if not found:
        return None
    if found["kind"]:
        return (found["kind"].lower(), "", found["name"], "")
    if found["index"]:
        return ("relation", found["index_schema"], found["index"], "")
    return ("column", found["schema"], found["table"], found["column"])


def _driver_error(e) -> tuple:
    """The driver's error under a SQLAlchemy error, its SQLSTATE, and the name the report gets."""
    cause = getattr(e, "orig", None) or e
    code = str(getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None) or "")
    # The log and /health/db (which needs no login) get the error class and its SQLSTATE,
    # never the text of a database error: it can quote a stored value.
    return cause, code, f"{type(cause).__name__} {code}".strip()


def _step_failed(label: str, error: str, statements) -> bool:
    """Put a failed step into the log and the report; it gets no line in the record and runs again."""
    try:
        statement = " ".join(" ".join(str(part) for part in statements).split())[:300]
    except Exception:
        statement = label
    logger.error("Schema step failed [%s]: %s | statement: %s", label, error, statement)
    _schema_report["failed"].append({"step": label, "error": error})
    return False


def _refusal_event(label: str) -> None:
    """S-15S: a refused step is one security event. Never raises and is not waited for."""
    try:
        from aria_engine import guard_events

        guard_events.record("schema_step", label, f"Schema step {label} was refused: not a start-up step (B-84).",
                            source="schema")
    except Exception as exc:
        logger.warning("Refused schema step not recorded: %s", type(exc).__name__)


async def _run_isolated(conn, label: str, sql):
    """Run one schema step, once, inside a SAVEPOINT so failures don't poison
    the outer transaction.  Returns True on success, False on error.

    A step whose name is in the record is not run again (S-207). A step that says IF NOT EXISTS
    about an object the database already held gets its line without its statement, so it takes
    no lock. Statement and line share the SAVEPOINT: both stay or neither.
    """
    statements = sql if isinstance(sql, list) else [sql]
    made = _made_by(statements[-1])
    what = made or " ".join(str(statements[-1]).split())
    if _steps["seen"].setdefault(label, what) != what:
        return _step_failed(label, "name used by another step", statements)
    if label in _steps["recorded"]:
        return True
    if any(isinstance(part, str) and _NOT_AT_START.search(part) for part in statements):
        refused = _step_failed(label, "not a start-up step (B-84)", statements)
        _refusal_event(label)
        return refused
    present = made in _steps["there"]
    _schema_report["steps"] += 0 if present else 1
    sp_name = f"sp_{label.replace('.', '_').replace('-', '_')[:50]}"
    try:
        await conn.execute(text(f"SAVEPOINT {sp_name}"))
        for part in [] if present else statements:
            await conn.execute(text(part) if isinstance(part, str) else part)
        line = {"number": _steps["last"] + 1, "step": label,
                "outcome": SchemaStep.PRESENT if present else SchemaStep.RAN}
        await conn.execute(insert(SchemaStep), line)
        await conn.execute(text(f"RELEASE SAVEPOINT {sp_name}"))
        _steps["recorded"].add(label)
        _steps["last"] = line["number"]
        if not present:
            logger.info("Schema step %d [%s]: ran", line["number"], label)
        return True
    except Exception as e:
        await conn.execute(text(f"ROLLBACK TO SAVEPOINT {sp_name}"))
        cause, code, error = _driver_error(e)
        # The catalog's own unique violation is read from the first line of the driver's message:
        # the lines after it can quote a stored value.
        first_line = str(cause).partition("\n")[0]
        if code in _ALREADY_THERE or (code == "23505" and 'constraint "pg_' in first_line):
            # The object exists (a catalog race with another creator): the step's goal is met.
            logger.info("Schema step [%s]: already there (%s)", label, code)
            return True
        return _step_failed(label, error, statements)


# Tables whose guarantees are triggers: script -> a trigger that shows it ran.
_TRIGGER_SCRIPTS = {
    "chat_turn_provenance.sql": "protect_completed_chat_message",
    "chat_delegation_binding.sql": "bind_delegation_claim",
}


async def _run_trigger_scripts(conn) -> None:
    """Install the triggers of durable turns and handed-on work where they are missing.

    Without them the worker of handed-on work does not start. A database that has them is not
    touched: no lock is taken on its chat tables.
    """
    from pathlib import Path

    for script, trigger in _TRIGGER_SCRIPTS.items():
        label = f"script_{script.removesuffix('.sql')}"
        if await _rows(conn, text("SELECT 1 FROM pg_trigger WHERE tgname = :name AND NOT tgisinternal"), {"name": trigger}):
            continue
        source = (Path(__file__).with_name("sql") / script).read_text(encoding="utf-8")
        body = "\n".join(line for line in source.splitlines() if line.strip() not in ("BEGIN;", "COMMIT;"))
        try:
            await conn.execute(text(f"SAVEPOINT sp_{label}"))
            # Several statements at once: only the driver itself takes them, and only without parameters.
            raw = await conn.get_raw_connection()
            await raw.driver_connection.execute(body)
            await conn.execute(text(f"RELEASE SAVEPOINT sp_{label}"))
            logger.info("Schema script [%s]: ran", script)
        except Exception as e:
            await conn.execute(text(f"ROLLBACK TO SAVEPOINT sp_{label}"))
            _step_failed(label, _driver_error(e)[2], [script])


async def _rows(conn, statement, params=None) -> list:
    """The rows a read returns; none where the connection gives no result."""
    result = await conn.execute(statement, params)
    return list(result.all()) if result is not None else []


async def _open_step_record(conn) -> None:
    """Read what the database holds and which steps ran here; the first step makes the record (S-207).

    A record that is there and cannot be read stops the bootstrap: no step runs a second time
    because its line was not seen.
    """
    record = SchemaStep.__table__
    _steps.update(recorded=set(), last=0, there=frozenset(), seen={})
    try:
        await conn.execute(text("SAVEPOINT sp_schema_catalog"))
        there = await _rows(conn, text(_WHAT_IS_THERE))
        await conn.execute(text("RELEASE SAVEPOINT sp_schema_catalog"))
        _steps["there"] = frozenset(tuple(row) for row in there)
    except Exception as e:
        # Without the catalog a new step runs its IF NOT EXISTS statement, as every step did before the record.
        await conn.execute(text("ROLLBACK TO SAVEPOINT sp_schema_catalog"))
        _step_failed("schema_catalog", _driver_error(e)[2], [_WHAT_IS_THERE])
    known = await _rows(conn, text("SELECT to_regclass(:name) IS NOT NULL"), {"name": record.fullname})
    if known and known[0][0]:
        lines = await _rows(conn, select(SchemaStep.number, SchemaStep.step))
        _steps.update(recorded={row[1] for row in lines}, last=max((row[0] for row in lines), default=0))
    await _run_isolated(conn, f"table_{record.name}", [
        f"CREATE SCHEMA IF NOT EXISTS {record.schema}", CreateTable(record, if_not_exists=True)])


def _signing_key_row():
    """The step that makes the key signing the caller identity (S-220): a fresh random value.

    A row that is there is kept as it is. The value travels as a parameter: the text of the
    statement, which a failed step logs, does not hold it.
    """
    import secrets

    from sqlalchemy.dialects.postgresql import insert

    from .models import EngineSigningKey

    return insert(EngineSigningKey).values(
        purpose=EngineSigningKey.TURN_IDENTITY, secret=secrets.token_hex(32),
    ).on_conflict_do_nothing(index_elements=["purpose"])


async def ensure_schema() -> None:
    """Create all tables and indexes if they don't exist.

    Installs required extensions (uuid-ossp, pg_trgm, pgvector) first,
    then creates each table individually.

    Every DDL runs inside a SAVEPOINT so one failure doesn't cascade and
    poison the whole transaction (fixes InFailedSqlTransaction cascade).

    Every step runs once (S-207): it gets a number and a line in aria_engine.schema_steps, and
    a step with a line is not run again. A step added later runs at the next start: a new ORM
    table or index, a line in the column list, or a `_run_isolated` call under a name of its own.
    B-84: this is one transaction at API start, so a long or destructive step is never one of
    these: no drop, rename or rewrite, no index built CONCURRENTLY, no index or constraint on
    a large existing table. Such a step is an operator command with a dry run.
    """
    _schema_report.update(ran=False, steps=0, failed=[])
    async with async_engine.begin() as conn:
        # One bootstrap at a time: a second API process waits here, at most the statement limit,
        # instead of racing the first one's CREATE statements. Then every step gets the lock limit:
        # a step that cannot get its lock fails, is reported and is tried again at the next start.
        setting = text("SELECT set_config(:name, :value, true)")
        await conn.execute(setting, {"name": "statement_timeout", "value": f"{int(SCHEMA_STATEMENT_TIMEOUT_MS)}ms"})
        await conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:name))"), {"name": "aria.ensure_schema"})
        await conn.execute(setting, {"name": "lock_timeout", "value": f"{int(SCHEMA_LOCK_TIMEOUT_MS)}ms"})
        await _open_step_record(conn)
        # Create named schemas — nothing in public
        for schema_name in ("aria_data", "aria_engine", "litellm"):
            await _run_isolated(conn, f"schema_{schema_name}",
                                f"CREATE SCHEMA IF NOT EXISTS {schema_name}")

        # Extensions — pgvector MUST be installed before SemanticMemory table
        for ext in ("uuid-ossp", "pg_trgm", "vector"):
            ok = await _run_isolated(conn, f"ext_{ext}",
                                     f'CREATE EXTENSION IF NOT EXISTS "{ext}"')
            if ok:
                logger.info("Extension '%s' ensured", ext)

        # Tables — create each individually with SAVEPOINT isolation
        created = []
        failed = []
        for table in Base.metadata.sorted_tables:
            ok = await _run_isolated(
                conn, f"table_{table.name}",
                CreateTable(table, if_not_exists=True),
            )
            (created if ok else failed).append(table.name)

        # The signing key of the caller identity (S-220): one row, made at the first start.
        await _run_isolated(conn, "turn_signing_key", _signing_key_row())

        # ── Column migrations (add columns to existing tables) ─────────
        _column_migrations = [
            # (table, column, type_sql, default)
            ("aria_data.sentiment_events", "speaker", "VARCHAR(20)", None),
            ("aria_data.sentiment_events", "agent_id", "VARCHAR(100)", None),
            # Agent state new columns for agent management
            ("aria_engine.agent_state", "agent_type", "VARCHAR(30)", "'agent'"),
            ("aria_engine.agent_state", "parent_agent_id", "VARCHAR(100)", None),
            ("aria_engine.agent_state", "fallback_model", "VARCHAR(200)", None),
            ("aria_engine.agent_state", "enabled", "BOOLEAN", "true"),
            ("aria_engine.agent_state", "skills", "JSONB", "'[]'::jsonb"),
            ("aria_engine.agent_state", "capabilities", "JSONB", "'[]'::jsonb"),
            ("aria_engine.agent_state", "timeout_seconds", "INTEGER", "600"),
            ("aria_engine.agent_state", "rate_limit", "JSONB", "'{}'::jsonb"),
            # improvement_proposals — the reason of a decision and the outcome of an approved proposal
            ("aria_data.improvement_proposals", "decision_note", "TEXT", None),
            ("aria_data.improvement_proposals", "outcome_by", "TEXT", None),
            ("aria_data.improvement_proposals", "outcome_at", "TIMESTAMP WITH TIME ZONE", None),
            ("aria_data.improvement_proposals", "outcome_note", "TEXT", None),
            # skill_invocations — track which agent invoked a skill
            ("aria_data.skill_invocations", "agent_id", "VARCHAR(100)", None),
            # skill_invocations — rows a search or read tool answered; NULL when the answer is not a list (S-160)
            ("aria_data.skill_invocations", "result_count", "INTEGER", None),
            # chat_sessions — 'private': a session that is not kept (S-176)
            ("aria_engine.chat_sessions", "privacy_mode", "VARCHAR(20) NOT NULL", "'normal'"),
            ("aria_engine.chat_sessions", "active_turns", "JSONB NOT NULL", "'{}'::jsonb"),
            # External peer provenance is separate from the local execution agent (E16-S306).
            ("aria_engine.chat_messages", "participant_kind", "VARCHAR(30)", None),
            ("aria_engine.chat_messages", "actor_principal_id", "UUID", None),
            ("aria_engine.chat_messages_archive", "participant_kind", "VARCHAR(30)", None),
            ("aria_engine.chat_messages_archive", "actor_principal_id", "UUID", None),
            # session_messages — who writes the user messages of the session a row came from (S-241)
            ("aria_data.session_messages", "session_origin", "VARCHAR(50)", None),
            # S-175: owner, class and provenance of a session, an archived session and a memory;
            # the defaults are the catalog's. Existing rows take them: no row is rewritten.
            *[(table, column, kind, default)
              for table in ("aria_engine.chat_sessions", "aria_engine.chat_sessions_archive",
                            "aria_data.memories", "aria_data.semantic_memories")
              for column, kind, default in (
                  ("owner_id", "VARCHAR(100) NOT NULL", _SCOPE_OWNER.text),
                  ("sensitivity", "VARCHAR(20) NOT NULL", _SCOPE_CLASS.text),
                  ("provenance", "VARCHAR(50) NOT NULL", "'unknown'"))],
            ("aria_data.memories", "origin_session_id", "UUID", None),
            ("aria_data.semantic_memories", "origin_session_id", "UUID", None),
            # semantic_memories — the memory that replaced this one (S-155); no key, the row stays
            ("aria_data.semantic_memories", "superseded_by", "UUID", None),
            # ticket_queue — the schedule and the time of a wake-up (S-272); NULL for an entry an agent queued
            ("aria_data.ticket_queue", "schedule_id", "UUID", None),
            ("aria_data.ticket_queue", "due_at", "TIMESTAMP WITH TIME ZONE", None),
            # ticket_queue — whether a result came back and what was said to the work; {} for an older entry
            ("aria_data.ticket_queue", "work_state", "JSONB NOT NULL", "'{}'::jsonb"),
            # model_usage — one row per provider attempt: the answering model and the kind of row
            ("aria_data.model_usage", "response_model", "VARCHAR(200)", None),
            ("aria_data.model_usage", "call_kind", "VARCHAR(30)", None),
            # model_usage — the run the row belongs to (DA-4); no key: run and usage row outlive each other
            ("aria_data.model_usage", "run_id", "UUID", None),
            # model_usage — the class of the request, set from the session's origin (S-147)
            ("aria_data.model_usage", "request_class", "VARCHAR(20)", None),
        ]
        for tbl, col, col_type, default in _column_migrations:
            ddl = f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS {col} {col_type}"
            if default is not None:
                ddl += f" DEFAULT {default}"
            ok = await _run_isolated(conn, f"col_{tbl}_{col}", ddl)
            if ok:
                logger.info("Column '%s.%s' ensured", tbl, col)

        # Indexes — same per-index error isolation
        for table in Base.metadata.sorted_tables:
            for index in table.indexes:
                await _run_isolated(
                    conn, f"idx_{index.name}",
                    CreateIndex(index, if_not_exists=True),
                )

        # HNSW vector indexes (pgvector 0.5+) — not in ORM metadata, added manually
        # vector_cosine_ops matches the cosine_distance() calls in memories.py
        await _run_isolated(
            conn, "hnsw_semantic_embedding",
            "CREATE INDEX IF NOT EXISTS idx_semantic_embedding_hnsw "
            "ON aria_data.semantic_memories USING hnsw (embedding vector_cosine_ops) "
            "WITH (m = 16, ef_construction = 64)",
        )
        await _run_isolated(
            conn, "hnsw_session_messages_embedding",
            "CREATE INDEX IF NOT EXISTS idx_session_messages_embedding_hnsw "
            "ON aria_engine.chat_messages USING hnsw (embedding vector_cosine_ops) "
            "WITH (m = 16, ef_construction = 64) "
            "WHERE embedding IS NOT NULL",
        )
        # HNSW vector index on archived messages (P1-4)
        await _run_isolated(
            conn, "hnsw_archive_messages_embedding",
            "CREATE INDEX IF NOT EXISTS idx_archive_messages_embedding_hnsw "
            "ON aria_engine.chat_messages_archive USING hnsw (embedding vector_cosine_ops) "
            "WITH (m = 16, ef_construction = 64) "
            "WHERE embedding IS NOT NULL",
        )
        # GIN trigram index for archive content text search (P0-1)
        await _run_isolated(
            conn, "gin_archive_content_trgm",
            "CREATE INDEX IF NOT EXISTS idx_ecma_content_trgm "
            "ON aria_engine.chat_messages_archive USING gin (content gin_trgm_ops)",
        )
        # GIN trigram index for knowledge-graph entity name search — kg-search
        # does an ILIKE '%q%' scan, which a plain B-tree can't accelerate at
        # all (leading wildcard); trigram is what keeps that fast as the
        # graph grows well past what fits comfortably in a browser tab.
        await _run_isolated(
            conn, "gin_kg_entity_name_trgm",
            "CREATE INDEX IF NOT EXISTS idx_kg_entity_name_trgm "
            "ON aria_data.knowledge_entities USING gin (name gin_trgm_ops)",
        )

        # What is still to be scored, filled by a trigger once scripts/sentiment_sync_v2_cutover.sql ran. It is
        # made here because the end of a private session clears it.
        await _run_isolated(conn, "sentiment_sync_queue", [
            "CREATE TABLE IF NOT EXISTS aria_engine.sentiment_sync_queue (message_id uuid PRIMARY KEY, "
            "session_id uuid NOT NULL, queued_at timestamptz NOT NULL DEFAULT now())",
            "COMMENT ON TABLE aria_engine.sentiment_sync_queue IS 'aria sentiment sync v2:1'",
        ])
        await _run_trigger_scripts(conn)

        bad = [step["step"] for step in _schema_report["failed"]]
        (logger.error if bad else logger.info)(
            "Schema bootstrap: %d steps ran, %d failed%s", _schema_report["steps"], len(bad),
            f": {bad}" if bad else f" ({len(created)} tables ensured, {len(_steps['recorded'])} steps in the record)",
        )
    _schema_report.update(  # reached only when the transaction committed
        ran=True, lock_timeout_ms=SCHEMA_LOCK_TIMEOUT_MS, statement_timeout_ms=SCHEMA_STATEMENT_TIMEOUT_MS,
        recorded=len(_steps["recorded"]),
    )


async def check_database_health() -> dict:
    """Return database health info: existing tables, missing tables, extensions."""
    expected_tables = {t.name for t in Base.metadata.sorted_tables}
    async with async_engine.connect() as conn:
        # Existing tables across both schemas
        result = await conn.execute(text(
            "SELECT tablename FROM pg_catalog.pg_tables "
            "WHERE schemaname IN ('aria_data', 'aria_engine')"
        ))
        existing_tables = {row[0] for row in result.all()}

        # Extensions
        result = await conn.execute(text(
            "SELECT extname FROM pg_extension"
        ))
        extensions = [row[0] for row in result.all()]

        missing = expected_tables - existing_tables
        table_status = {t: t in existing_tables for t in sorted(expected_tables)}

        # Columns the ORM declares and the database lacks: a failed ADD COLUMN step (S-282).
        result = await conn.execute(text(
            "SELECT table_schema, table_name, column_name FROM information_schema.columns "
            "WHERE table_schema IN ('aria_data', 'aria_engine')"
        ))
        existing_columns = {tuple(row) for row in result.all()}
        missing_columns = sorted(
            f"{table.schema}.{table.name}.{column.name}"
            for table in Base.metadata.sorted_tables if table.name in existing_tables
            for column in table.columns if (table.schema, table.name, column.name) not in existing_columns
        )
        bootstrap = schema_report()
        degraded = missing or missing_columns or bootstrap["failed"] or not bootstrap["ran"]

        return {
            "missing_columns": missing_columns,
            "schema_bootstrap": bootstrap,
            "status": "degraded" if degraded else "ok",
            "tables": table_status,
            "missing": sorted(missing),
            "existing_count": len(existing_tables & expected_tables),
            "expected_count": len(expected_tables),
            "pgvector_installed": "vector" in extensions,
            "extensions": extensions,
        }
