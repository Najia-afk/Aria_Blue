# S-282: Schema steps at API start have a time limit and fail visibly
**Epic:** E13 — Sprint 12 | **Priority:** P0 | **Points:** 2 | **Phase:** 1
**Status:** Ready, not implemented (written 2026-12-18; completed the same day after council round 2)

## What this changes for Aria
- None of her tools, prompts or results change.
- A table or column that a later ticket adds for her (usage kinds, checkpoint snapshots) can no longer be missing without anyone seeing it: the operator sees the failed step in the log and on `/health/db`, instead of her writes failing silently behind a start that looked normal.
- A start can no longer hang without limit behind a lock while her scheduled jobs wait.

Baseline for every line number and BEFORE block: tag `pre-s12-programme` (commit `a5456c1`). BEFORE blocks and table cells are exact text (a table cell is the line without its indentation, which is kept; an INSERT row adds its line directly after the quoted line, at the same indentation). Source of the finding: `aria_souvenirs/aria_v3_181226/council/COUNCIL-3-data-architecture.md`, "Schema change discipline", item A; conditions added by `council/SIGNOFF-3-data-architecture.md`, "First wave", points 1, 2 and 4. Every line re-verified on 2026-12-18.

**This ticket carries no schema statement of its own. It merges and is restarted before any ticket of the wave that carries one** (batch 2 and batch 3 of `council/RESOLUTION.md`, section 7).

## Problem
1. `ensure_schema()` runs every DDL statement of the start in one transaction (`src/api/db/session.py:142`) and no code sets a lock timeout (`grep -rn lock_timeout src/api aria_engine` finds nothing); the server default is 0, read on 2026-12-18 with `SELECT current_setting('lock_timeout')`. Each start issues 11 `ALTER TABLE … ADD COLUMN IF NOT EXISTS` on three tables (`:166-188`) and `CREATE INDEX IF NOT EXISTS` for the 160 indexes of the ORM (`:191-196`) and keeps their locks until the commit. If another session holds a conflicting lock, the start waits without limit while holding its own.
2. A failed step is a warning and nothing else: `_run_isolated` (`src/api/db/session.py:115-130`) logs `logger.warning("[%s] %s", label, e)` (`:129`) without the statement and returns `False`; the column loop looks at the result only to log success (`:186-188`) and the index loop ignores it (`:193-196`).
3. The only summary counts tables (`src/api/db/session.py:237-241`); failed column and index steps are in no summary.
4. A failure of the whole function is a `print` and the API starts (`src/api/main.py:110-114`).
5. The health route cannot show it: `check_database_health()` (`src/api/db/session.py:244-272`) compares table names only, so `GET /health/db` (`src/api/routers/health.py:301-306`) answers `ok` while a column the ORM declares is missing. With a missing column every ORM insert and select on that table fails; for `model_usage` that happens inside a handler that only logs (`aria_engine/telemetry.py:52-53`).
6. Two bootstraps can run at once. The entrypoint starts `${API_WORKERS:-2}` processes (`src/api/entrypoint.sh:24`; the compose file passes 1 by default, `stacks/brain/docker-compose.yml:497`, and one process runs today), and each runs `ensure_schema()` in its lifespan. Started together, the second can meet the first one's uncommitted `CREATE` and report "already exists" as a failed step.

## Root Cause
- `_run_isolated(conn, label, sql)` was written to keep one failure from poisoning the transaction (the savepoint), and its return value was never given a consumer: nothing collects the failures, and nothing tells "the object is already there" from a real failure.
- `async with async_engine.begin() as conn:` opens the transaction with the session defaults; the first statement is a `CREATE SCHEMA`, not a setting and not a lock that would make a second bootstrap wait.
- `check_database_health()` builds `expected_tables` from `Base.metadata.sorted_tables` and reads `pg_catalog.pg_tables`; it never reads `information_schema.columns`.

## Fix
### 1. `src/api/config.py`: the two limits, once
**BEFORE** (lines 105-107)
```python
SKILL_AUTO_WIRE = os.getenv(
    "ARIA_SKILL_AUTO_WIRE", "true"
).lower() in {"1", "true", "yes"}
```
**AFTER**
```python
SKILL_AUTO_WIRE = os.getenv(
    "ARIA_SKILL_AUTO_WIRE", "true"
).lower() in {"1", "true", "yes"}

# Schema steps at API start (S-282): how long one step may wait for a lock, and may run.
SCHEMA_LOCK_TIMEOUT_MS = int(os.getenv("SCHEMA_LOCK_TIMEOUT_MS", "5000"))
SCHEMA_STATEMENT_TIMEOUT_MS = int(os.getenv("SCHEMA_STATEMENT_TIMEOUT_MS", "60000"))
```
These defaults are the configuration. `aria-api` gets an explicit `environment:` list (`stacks/brain/docker-compose.yml:493`), so an override needs the variable there; no env file and no compose file is touched by this ticket.

### 2. `src/api/db/session.py`: one bootstrap at a time, limits, a report, errors with the statement
| File:line | BEFORE | AFTER |
|---|---|---|
| `src/api/db/session.py:19` | `from config import DATABASE_URL` | `from config import DATABASE_URL, SCHEMA_LOCK_TIMEOUT_MS, SCHEMA_STATEMENT_TIMEOUT_MS` |

**BEFORE** (lines 115-118)
```python
async def _run_isolated(conn, label: str, sql):
    """Execute a DDL statement inside a SAVEPOINT so failures don't poison
    the outer transaction.  Returns True on success, False on error."""
    sp_name = f"sp_{label.replace('.', '_').replace('-', '_')[:50]}"
```
**AFTER**
```python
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
```
**BEFORE** (lines 127-130)
```python
    except Exception as e:
        await conn.execute(text(f"ROLLBACK TO SAVEPOINT {sp_name}"))
        logger.warning("[%s] %s", label, e)
        return False
```
**AFTER**
```python
    except Exception as e:
        await conn.execute(text(f"ROLLBACK TO SAVEPOINT {sp_name}"))
        cause = getattr(e, "orig", None) or e
        code = str(getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None) or "")
        if code in _ALREADY_THERE or (code == "23505" and 'constraint "pg_' in str(e)):
            # The object exists (a catalog race with another creator): the step's goal is met.
            logger.info("Schema step [%s]: already there (%s)", label, code)
            return True
        try:
            statement = " ".join(str(sql).split())[:300]
        except Exception:
            statement = label
        logger.error("Schema step failed [%s]: %s | statement: %s", label, e, statement)
        # /health/db needs no login: it gets the error class, never the text (a text can quote a row value).
        _schema_report["failed"].append({"step": label, "error": f"{type(cause).__name__} {code}".strip()})
        return False
```
**BEFORE** (lines 142-143)
```python
    async with async_engine.begin() as conn:
        # Create named schemas — nothing in public
```
**AFTER**
```python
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
```
**BEFORE** (lines 237-241)
```python
        if failed:
            logger.warning("Schema bootstrap: %d tables created, %d failed: %s",
                           len(created), len(failed), failed)
        else:
            logger.info("Schema bootstrap: all %d tables ensured", len(created))
```
**AFTER**
```python
        bad = [step["step"] for step in _schema_report["failed"]]
        (logger.error if bad else logger.info)(
            "Schema bootstrap: %d steps ran, %d failed%s", _schema_report["steps"], len(bad),
            f": {bad}" if bad else f" ({len(created)} tables ensured)",
        )
    _schema_report.update(  # reached only when the transaction committed
        ran=True, lock_timeout_ms=SCHEMA_LOCK_TIMEOUT_MS, statement_timeout_ms=SCHEMA_STATEMENT_TIMEOUT_MS,
    )
```
**BEFORE** (lines 261-265)
```python
        missing = expected_tables - existing_tables
        table_status = {t: t in existing_tables for t in sorted(expected_tables)}

        return {
            "status": "ok" if not missing else "degraded",
```
**AFTER**
```python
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
```
- **Limits and one bootstrap at a time.** `set_config(name, value, true)` is `SET LOCAL` with bound values: both limits end with the bootstrap transaction and touch no other session. The savepoint logic is unchanged, so a step that times out is rolled back alone and the others still run. `pg_advisory_xact_lock` is released by the commit or the rollback of the bootstrap itself; nothing has to unlock it. It is taken after the statement limit and before the lock limit, so a second process waits for the first for at most 60 s (the bootstrap takes about 70 ms when nothing is built) and is not cut off after 5 s. If the wait does run out, the whole function fails, which Fix 3 reports. The key is the hash of a name (`hashtext('aria.ensure_schema')` is 1532826010 on the live server), not a typed number.
- **"Already there" is not a failure.** With the lock two bootstraps no longer race. A creator outside `ensure_schema()` still can (`aria_engine/session_manager.py:645` creates the archive tables on demand), so a step that ends with a duplicate-object SQLSTATE, or with the catalog's own unique violation, counts as done and is logged at INFO. Every other outcome is a failure: a lock timeout, a statement timeout, an invalid definition.
- **What the public route shows.** `GET /health/db` returns the dictionary of `check_database_health()` as it is (`src/api/routers/health.py:305-306`), so the two new keys appear there with no router change. The route is exempt from authentication (`src/api/main.py:638`), so each failed step is shown as its label and the error class with its SQLSTATE (`LockNotAvailable 55P03`), never as text: a database error text can quote a row value. Text and statement go to the log only. `GET /health` and the container health check are not changed.

### 3. `src/api/main.py`: the whole-function failure reaches the log
| File:line | AFTER THIS LINE | INSERT |
|---|---|---|
| `src/api/main.py:114` | `print(f"⚠️  Database init failed: {e}")` | `_logger.error("Schema bootstrap did not complete: %s", e)` |

In that case `schema_bootstrap.ran` stays `false` and `/health/db` answers `degraded`.
### 4. Tests
**NEW FILE `tests/unit/test_schema_bootstrap.py`**
```python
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

def test_failed_step_is_an_error_with_its_statement_and_the_start_goes_on(session, monkeypatch, caplog):
    conn, report = _bootstrap(session, monkeypatch, {"ADD COLUMN IF NOT EXISTS agent_type": _db_error(
        "LockNotAvailable", "55P03", "canceling statement due to lock timeout")})
    assert report["ran"] is True
    assert report["failed"] == [{"step": "col_aria_engine.agent_state_agent_type", "error": "LockNotAvailable 55P03"}]
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert any("Schema step failed" in e and "ALTER TABLE aria_engine.agent_state ADD COLUMN" in e for e in errors)
    assert any("1 failed" in e and "col_aria_engine.agent_state_agent_type" in e for e in errors)
    # the steps after the failed one still ran
    assert any("ADD COLUMN IF NOT EXISTS parent_agent_id" in sql for sql, _ in conn.statements)

def test_already_there_is_not_a_failure_and_error_text_stays_in_the_log(session, monkeypatch, caplog):
    _, report = _bootstrap(session, monkeypatch, {
        "CREATE TABLE IF NOT EXISTS aria_data.model_usage": _db_error("DuplicateTable", "42P07", "relation already exists"),
        "CREATE TABLE IF NOT EXISTS aria_data.goals": _db_error(
            "UniqueViolation", "23505", 'duplicate key value violates unique constraint "pg_type_typname_nsp_index"'),
        "CREATE INDEX IF NOT EXISTS idx_model_usage_model ON": _db_error(
            "UniqueViolation", "23505", "could not create unique index DETAIL: Key (model)=(a stored value) is duplicated."),
    })
    assert report["failed"] == [{"step": "idx_idx_model_usage_model", "error": "UniqueViolation 23505"}]
    assert "a stored value" not in str(report) and "a stored value" in caplog.text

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
```
**Decisions.** 5 s for a lock and 60 s for a statement: the bootstrap takes about 70 ms when nothing is built (COUNCIL-3, Q41), so five seconds outlasts a short writer and still ends a blocked start quickly, and sixty seconds covers a small index build with a wide margin; a step that fails is tried again at the next start. The savepoint per step is kept and no step runner is added: wave 1 is additive (new tables, nullable columns, small indexes; no constraint on an existing table) and the present mechanism expresses it. The version table and runner are S-207, which also replaces this in-memory report with a durable one.
**A dump and a restart do not go together.** `pg_dump` holds a lock on every table until it ends, and `ADD COLUMN` needs its table exclusively, even when the column exists. With the 5 s limit a restart during a dump reports the column steps as failed (11 today) although no column is missing: `missing_columns` stays empty and the next restart clears the report. So every restart that carries a schema statement checks first that no dump runs (Verification 2); the nightly backup jobs start at 11:15 and 12:00 UTC.

## Open question (for Najia)
Z-46: should `aria-api` refuse to start when a schema step fails? Until she answers, and after this ticket, it starts and reports `degraded` on `/health/db` (`council/RESOLUTION.md`, section 6). Refusing makes a failed step impossible to miss and keeps code away from a schema it does not match; it also takes chat, the dashboard and every scheduled job down for a failure that may concern one unused index. A middle form is possible: refuse only for steps a ticket marks as required. This ticket does not decide it.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Database and API layers only. The column check reads `information_schema` in the function that already reads `pg_tables`; no skill or engine code is touched. |
| 2 | .env for secrets | ❌ | No secret. Two non-secret settings with defaults in `src/api/config.py`; no env file is edited. The health route shows no credential and no row value: step label, error class and SQLSTATE only. |
| 3 | models.yaml single source of truth | ❌ | No model involved. |
| 4 | Docker-first | ✅ | Tests in the host venv with an explicit path. Deploy is `docker restart aria-api` only, and it is the first restart of the wave. No compose file changes. |
| 5 | aria_memories only writable path | ❌ | Nothing is written there. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is touched. |

## Dependencies
- None blocks this ticket. It adds no table, column, index or constraint.
- **Blocks every ticket of the wave that carries a schema statement**: batch 2 (S-166, S-153, S-158) and batch 3 (S-146 with S-147). None of them is restarted into production before this ticket is live, and each relies on `missing_columns` and `schema_bootstrap` to make a failed step visible.
- **S-183** (what the dashboard shows the operator) reads `schema_bootstrap` and `missing_columns` from `GET /health/db`. **S-207** (schema steps with a version table) replaces the in-memory report with a durable one.
- **S-281, S-167 and S-166** do not edit the lines of this ticket; S-166 inserts two rows into the `_column_migrations` list (`src/api/db/session.py:180`), which this ticket leaves as it is. Order of the four: S-282, S-281, S-167, S-166.

## Verification
```bash
# 1. In the clone: unit tests with the host venv, explicit path (no second -q: pyproject already sets one and two hide the count).
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/unit/test_schema_bootstrap.py
# EXPECTED last line: 4 passed
# 2. BEFORE THE OWNER'S RESTART (read-only wrapper): no job and no dump is running.
Q() { docker exec -e PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=20000" aria-db psql -U admin -d aria_warehouse -P pager=off -At -c "$1"; }
Q "SELECT (SELECT count(*) FROM aria_engine.cron_jobs WHERE last_status = 'running'), (SELECT count(*) FROM pg_stat_activity WHERE application_name LIKE 'pg_dump%')"
# EXPECTED: 0|0
# 3. AFTER THE OWNER'S RESTART. The start-up summary, once per API process (one today):
docker logs aria-api --since 10m 2>&1 | grep -c "Schema bootstrap: [0-9]* steps ran, 0 failed"
# EXPECTED: 1   (0, with a line "Schema bootstrap: N steps ran, K failed: [...]", means a step failed: read the "Schema step failed" lines above it)
# 4. Columns the ORM declares and the database lacks, computed as the health route does, without an HTTP request:
docker exec aria-api python -c "import asyncio; from db.session import check_database_health; h = asyncio.run(check_database_health()); print(h['missing'], h['missing_columns'])"
# EXPECTED: [] []   (on 2026-12-18 the live database lacked none of the 485 columns of the ORM)
```
`status` and `schema_bootstrap` are not printed in step 4 on purpose: `docker exec` starts a new process in which `ensure_schema()` has not run, so they would read `degraded` and `ran: false` there. The running API process reports them on `GET /health/db`, which the operator reads; the implementing agent makes no HTTP request.

## Rollback
`git checkout pre-s12-programme -- src/api/config.py src/api/db/session.py src/api/main.py && git rm -f tests/unit/test_schema_bootstrap.py` (after `git diff --stat` shows these files carry no other ticket's edits; otherwise reverse the blocks of this ticket by hand), then `docker restart aria-api` under the deploy rule. Nothing is stored; the two limits and the advisory lock end with their transaction.

## Prompt for Agent
You implement S-282 in your clone of the Aria repository (cut from the tag `pre-s12-programme`). Change code and tests only; restart nothing and touch no container.

**Read first**
- `src/api/db/session.py` lines 1-24 (imports), 113-131 (`_run_isolated`), 133-242 (`ensure_schema`), 244-272 (`check_database_health`); `src/api/config.py` lines 96-112; `src/api/main.py` lines 106-116 and 638; `src/api/routers/health.py` lines 301-312; `src/api/entrypoint.sh` lines 20-28.
- `tests/unit/conftest.py` (it replaces `db` with a mock; the new test file removes that mock for itself, as `tests/unit/test_guardrail_telemetry.py` lines 74-85 does).

**Steps**
1. Apply Fix 1 (`src/api/config.py`).
2. Apply Fix 2: the one-line import row and the five blocks of `src/api/db/session.py`, by exact text. Add no `CREATE`, `ALTER` or `DROP` statement: this ticket carries none.
3. Apply Fix 3 (`src/api/main.py`).
4. Create `tests/unit/test_schema_bootstrap.py` exactly as given.
5. Run Verification 1 and compare with the expected output. Report the diff. Verification 2 to 4 belong to the owner's restart.

**Constraints that apply:** (1) database and API layers only; no skill, no engine module. (2) No env file is edited; never read or print `.env`, `stacks/brain/.env` or `stacks/brain/secrets/`. (4) Tests in the clone, with the host venv and the explicit path above; never `pytest tests/`; no test container; no compose command. No error text and no statement text in what `check_database_health()` returns. No LLM call, no request to the live API, no database write.

**Deploy rule (owner's action):** this is the first restart of the wave and it carries no schema statement of another ticket. Verification 2 prints `0|0` (no job running, no dump running), then `docker restart aria-api` (never a bare `docker compose up -d`); `aria-engine` needs no restart. Then Verification 3 and 4.
