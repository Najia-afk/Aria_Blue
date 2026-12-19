"""
Database engine & async session factory.

Driver: psycopg 3 (postgresql+psycopg)
ORM:    SQLAlchemy 2.0 async
"""

import logging
import os
import re
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.schema import CreateIndex, CreateTable

from config import DATABASE_URL, SCHEMA_LOCK_TIMEOUT_MS, SCHEMA_STATEMENT_TIMEOUT_MS
from .models import Base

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


def schema_report() -> dict:
    """Steps run by the last schema bootstrap and the steps that failed."""
    return {**_schema_report, "failed": list(_schema_report["failed"])}


async def _run_isolated(conn, label: str, sql):
    """Execute a DDL statement inside a SAVEPOINT so failures don't poison
    the outer transaction.  Returns True on success, False on error."""
    _schema_report["steps"] += 1
    sp_name = f"sp_{label.replace('.', '_').replace('-', '_')[:50]}"
    try:
        await conn.execute(text(f"SAVEPOINT {sp_name}"))
        if isinstance(sql, str):
            await conn.execute(text(sql))
        else:
            await conn.execute(sql)
        await conn.execute(text(f"RELEASE SAVEPOINT {sp_name}"))
        return True
    except Exception as e:
        await conn.execute(text(f"ROLLBACK TO SAVEPOINT {sp_name}"))
        cause = getattr(e, "orig", None) or e
        code = str(getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None) or "")
        # The catalog's own unique violation is read from the first line of the driver's message:
        # the lines after it can quote a stored value.
        first_line = str(cause).partition("\n")[0]
        if code in _ALREADY_THERE or (code == "23505" and 'constraint "pg_' in first_line):
            # The object exists (a catalog race with another creator): the step's goal is met.
            logger.info("Schema step [%s]: already there (%s)", label, code)
            return True
        try:
            statement = " ".join(str(sql).split())[:300]
        except Exception:
            statement = label
        # The log and /health/db (which needs no login) get the error class and its SQLSTATE,
        # never the text of a database error: it can quote a stored value.
        error = f"{type(cause).__name__} {code}".strip()
        logger.error("Schema step failed [%s]: %s | statement: %s", label, error, statement)
        _schema_report["failed"].append({"step": label, "error": error})
        return False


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

        bad = [step["step"] for step in _schema_report["failed"]]
        (logger.error if bad else logger.info)(
            "Schema bootstrap: %d steps ran, %d failed%s", _schema_report["steps"], len(bad),
            f": {bad}" if bad else f" ({len(created)} tables ensured)",
        )
    _schema_report.update(  # reached only when the transaction committed
        ran=True, lock_timeout_ms=SCHEMA_LOCK_TIMEOUT_MS, statement_timeout_ms=SCHEMA_STATEMENT_TIMEOUT_MS,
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
