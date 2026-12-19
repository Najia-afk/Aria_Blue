# S-145: A filtered semantic search returns nothing
**Epic:** E13 — Sprint 12 | **Priority:** P0 | **Points:** 2 | **Phase:** 1
**Status:** Ready, not implemented (written 2026-12-18; revised the same day after the council review and rule 0)

## What this changes for Aria
- `unified_search__semantic_search` and `unified_search__search` with a category, source or importance filter return the matching rows; today they often return none although rows exist. Calls without a filter are unchanged.
- Her chat recall gets memories for a message that resembles a sentiment reference sentence; today such a message can get none.
- No tool, argument or result key changes. More rows is not better rows: `lesson` rows are counters and the souvenirs end on 2026-09-26 (Dependencies).

Baseline: HEAD `a5456c1`, working tree of 2026-12-18; every line number was read from it. If a number has drifted, match the BEFORE text. Database figures: read-only wrapper, 2026-12-18.

## Problem
`GET /memories/search` builds a nearest-neighbour query ordered by cosine distance with `LIMIT` (`src/api/routers/memories.py:476-477`) and adds `category`, `source`, `min_importance` and `origin` as SQL filters (`:479-489`). `POST /memories/search-by-vector` does the same with three filters (`:527-535`). Chat recall excludes three kinds of rows the same way (`aria_engine/memory_cache.py:432-441`). When the planner answers through the HNSW index, the filter is applied to the 40 candidates the index returned, so a filter that removes most of them yields few or no rows.

Settings, verified with `SHOW` (pgvector 0.8.2 on PostgreSQL 17.9): `hnsw.ef_search` 40; `hnsw.iterative_scan` off; `hnsw.max_scan_tuples` 20000; `hnsw.scan_mem_multiplier` 1 with `work_mem` 4MB (the memory bound of an iterative scan). `SHOW hnsw.ef_search` in a fresh session answers `unrecognized configuration parameter` until a vector function has run in it.

Evidence:
- Review 1 finding 2, 20 probe vectors, `LIMIT 5`: `category = 'lesson'` returned 0 rows on 20 of 20 probes (627 rows exist); `source = 'aria_souvenirs_file'` 0 rows on 18 (581 exist); `importance >= 0.7` short on 4.
- Re-run with one probe (the vector of the newest `seed_thoughts` row): `lesson` 0 of 5, souvenirs 0 of 5; plan `Index Scan using idx_semantic_embedding_hnsw ... Filter: ((category)::text = 'lesson'::text)`. With the iterative scan switched on for the transaction: 5 of 5 for both; the `lesson` query took 18 ms and discarded 12,229 rows.
- Chat recall, measured with its own filters and `LIMIT 20`: 40 ordinary probes (seeded thoughts and sessions) always got 20 rows. 20 probes taken from the 369 `sentiment_reference` rows got fewer than 20 rows on 7, fewer than 5 on 5, and 0 on at least one.
- Callers that send filters: `unified_search` (`aria_skills/unified_search/__init__.py:148-150`), brain cognition with `min_importance=0.3` (`aria_mind/cognition.py:266-270`), the sentiment classifier (`aria_skills/sentiment_analysis/__init__.py:270-278`).

## Root Cause
1. **Post-filtering.** An HNSW scan returns at most `hnsw.ef_search` rows in distance order and PostgreSQL applies `WHERE` to them. With `hnsw.iterative_scan = off` the scan ends there. Neither route sets anything before `await db.execute(stmt)` (`memories.py:491`, `:537`); recall does not either (`memory_cache.py:442`).
2. **Whether a request is hit depends on the planner.** For a small subset with a larger limit it takes an exact plan (`Bitmap Index Scan on idx_semantic_category`, then a sort). Observed: `category = 'sentiment_reference'` with `LIMIT 7` returned 7 of 7 in 1.7 ms; `lesson` with `LIMIT 50` likewise. The failing zone is a subset of some hundreds to some thousands of rows with a small limit.
3. **No test sends a filter.** The offline test of the route calls it with `category=None` (`tests/test_memory_runtime_contracts.py:155`).

## Fix
Options considered: (A) switch the iterative scan on for the transaction of a filtered query; (B) count the filtered subset and run an exact scan when it is small. **Chosen: A**, with an exact scan as the one retry. A is one mechanism for every filter, needs no extra query and is correct whatever plan is chosen; B needs a second query, a threshold and a rewritten query. `relaxed_order` is used for recall and the rows are sorted in Python.

Conditions of the council, as designed:
- **Nothing hardcoded (rule 8).** The scan limit and the time limit are settings in `src/api/config.py`. Defaults: 100000 tuples (the measured worst case discarded 33,304 rows, above the default 20000; the table has 37,533 rows and grows by about 160 a day) and 3000 ms (that worst case took 282 ms).
- **No SQL text is built from a setting.** Every setting is applied with `SELECT set_config(:name, :value, true)`, name and value bound; `true` makes it local to the transaction, so a pooled connection never keeps it. Verified read-only on the live database, including before pgvector is loaded in the session.
- **A statement timeout** is set in the same call for the two routes, because a filtered search may visit the whole index and GET is not rate limited.
- **A short result is logged** at INFO (the scan is also bounded by 4 MB of memory, and a short result is otherwise silent).
- **A database error on the filtered path is retried once as an exact scan** (`enable_indexscan = off` for the transaction, the pattern the pgvector README gives for exact search; verified read-only: the plan becomes a sort over `idx_semantic_category`). pgvector 1.0.0 fixed an error of iterative scans during HNSW vacuuming; 0.8.2 predates it.
- **Chat recall: yes, it meets the same problem, and it uses the same helper** (measured above). It gets the scan setting but no statement timeout and no retry: recall runs on the session of the chat turn (`aria_engine/chat_engine.py:986-988`), where a local timeout would outlive the query and a rollback would undo the turn's work. A failure there stays what it is today: no memory block for that turn.

### 1. `src/api/config.py` — the two settings
**APPEND** — `src/api/config.py`
```python

# ── Semantic search (S-145) ───────────────────────────────────────────────────
# A filtered vector search may scan the whole HNSW index: how many tuples at most, and for how long.
VECTOR_FILTERED_MAX_SCAN_TUPLES = int(os.getenv("VECTOR_FILTERED_MAX_SCAN_TUPLES", "100000"))
VECTOR_FILTERED_STATEMENT_TIMEOUT_MS = int(os.getenv("VECTOR_FILTERED_STATEMENT_TIMEOUT_MS", "3000"))
```

### 2. `aria_engine/memory_cache.py` — the one helper, and chat recall uses it
**APPEND** — `aria_engine/memory_cache.py`
```python


# ── Filtered vector search (S-145) ───────────────────────────────────────────

async def set_transaction_setting(db, name: str, value) -> None:
    """Set a PostgreSQL setting for the current transaction only.

    Name and value are bound parameters: no SQL text is built from a setting.
    """
    from sqlalchemy import text
    await db.execute(text("SELECT set_config(:name, :value, true)"), {"name": name, "value": str(value)})


async def allow_filtered_vector_scan(db, max_scan_tuples: int, timeout_ms: int | None = None) -> None:
    """Let a filtered nearest-neighbour query keep scanning the HNSW index until LIMIT rows pass the filter.

    pgvector applies WHERE after the index returned hnsw.ef_search (40) rows; without this a rare
    category yields nothing. Pass timeout_ms only where the caller owns the transaction.
    """
    await set_transaction_setting(db, "hnsw.iterative_scan", "relaxed_order")
    await set_transaction_setting(db, "hnsw.max_scan_tuples", int(max_scan_tuples))
    if timeout_ms is not None:
        await set_transaction_setting(db, "statement_timeout", int(timeout_ms))


def rows_by_distance(rows: list, index: int = 1) -> list:
    """relaxed_order may return neighbours slightly out of order; restore the order by distance."""
    return sorted(rows, key=lambda row: float("inf") if row[index] is None or math.isnan(row[index]) else row[index])
```
**BEFORE** — `aria_engine/memory_cache.py` lines 440–442
```python
            .limit(SEMANTIC_MEMORY_LIMIT * 4)
        )
        rows = (await db.execute(stmt)).all()
```
**AFTER**
```python
            .limit(SEMANTIC_MEMORY_LIMIT * 4)
        )
        # S-145: the exclusion filters above are applied after the index returned its candidates; a message
        # close to the sentiment references then gets no memory. No statement timeout here: this session
        # carries the chat turn's transaction.
        import config
        await allow_filtered_vector_scan(db, config.VECTOR_FILTERED_MAX_SCAN_TUPLES)
        rows = rows_by_distance((await db.execute(stmt)).all(), 3)
```

### 3. `src/api/routers/memories.py` — one function runs both searches
**BEFORE** — `src/api/routers/memories.py` lines 460–461
```python
@router.get("/memories/search")
async def search_memories(
```
**AFTER**
```python
async def _vector_rows(db: AsyncSession, stmt, wanted: int, filtered: bool, what: str) -> list:
    """Rows of a nearest-neighbour query. A filtered query scans the index until `wanted` rows pass (S-145)."""
    if not filtered:
        return (await db.execute(stmt)).all()
    import config
    from sqlalchemy.exc import DBAPIError
    from aria_engine.memory_cache import allow_filtered_vector_scan, rows_by_distance, set_transaction_setting
    timeout_ms = config.VECTOR_FILTERED_STATEMENT_TIMEOUT_MS
    try:
        await allow_filtered_vector_scan(db, config.VECTOR_FILTERED_MAX_SCAN_TUPLES, timeout_ms)
        rows = (await db.execute(stmt)).all()
    except DBAPIError as exc:
        # pgvector 0.8.2 predates the fix for iterative scans during HNSW vacuuming (1.0.0). Retry once
        # without the index, which is an exact scan of the filtered rows, under the same time limit.
        logger.warning("Filtered vector search (%s) failed on the index; retrying as an exact scan: %s", what, exc)
        await db.rollback()
        await set_transaction_setting(db, "enable_indexscan", "off")
        await set_transaction_setting(db, "statement_timeout", int(timeout_ms))
        rows = (await db.execute(stmt)).all()
    if len(rows) < wanted:
        logger.info("Filtered vector search (%s) returned %d of the %d rows asked", what, len(rows), wanted)
    return rows_by_distance(rows)


@router.get("/memories/search")
async def search_memories(
```
**BEFORE** — `src/api/routers/memories.py` lines 486–494
```python
    if origin:
        stmt = stmt.where(
            SemanticMemory.metadata_json["origin"].astext == origin
        )

    result = await db.execute(stmt)
    memories = []
    now = datetime.now(timezone.utc)
    for mem, dist in result.all():
```
**AFTER**
```python
    if origin:
        stmt = stmt.where(
            SemanticMemory.metadata_json["origin"].astext == origin
        )

    filtered = bool(category or source or origin or min_importance > 0)
    rows = await _vector_rows(db, stmt, limit, filtered, "GET /memories/search")
    memories = []
    now = datetime.now(timezone.utc)
    for mem, dist in rows:
```
**BEFORE** — `src/api/routers/memories.py` lines 534–539
```python
    if min_importance > 0:
        stmt = stmt.where(SemanticMemory.importance >= min_importance)

    result = await db.execute(stmt)
    memories = []
    for mem, dist in result.all():
```
**AFTER**
```python
    if min_importance > 0:
        stmt = stmt.where(SemanticMemory.importance >= min_importance)

    filtered = bool(category or source or min_importance > 0)
    memories = []
    for mem, dist in await _vector_rows(db, stmt, limit, filtered, "POST /memories/search-by-vector"):
```
The settings end with the transaction: `search_memories` commits at `:506` (after S-181a it ends with the session, like the vector route) and `search_memories_by_vector` ends with the session of `get_db` (`src/api/deps.py:13-20`). A second failure in the retry is not caught: the request answers 500 and the session is rolled back by `get_db`.

### 4. Tests
| File:line | BEFORE | AFTER |
|---|---|---|
| `tests/unit/test_memory_pipeline_runtime.py`:64 | `assert database.execute.await_count == 1` | `assert database.execute.await_count == 3  # two transaction settings (S-145), then the query` |

**NEW FILE** — `tests/unit/test_filtered_vector_search.py`
```python
"""E13-S145: a filtered vector search keeps scanning, within limits that come from configuration."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.exc import DBAPIError

import config
from aria_engine import memory_cache
from routers import memories
from schemas.requests import SearchByVector

NO_FILTER = {"category": None, "source": None, "origin": None, "min_importance": 0.0}
SET = "SELECT set_config(:name, :value, true)"

def _row(name, distance):
    memory = SimpleNamespace(accessed_at=None, created_at=None, access_count=0, importance=0.5, to_dict=lambda: {"id": name})
    return memory, distance

@pytest.fixture
def db(monkeypatch):
    model = MagicMock()
    model.importance.__ge__ = MagicMock(return_value=True)
    monkeypatch.setattr(memories, "SemanticMemory", model)
    monkeypatch.setattr(memories, "select", MagicMock())
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(return_value=[0.1] * 768))
    monkeypatch.setattr(config, "VECTOR_FILTERED_MAX_SCAN_TUPLES", 777)
    monkeypatch.setattr(config, "VECTOR_FILTERED_STATEMENT_TIMEOUT_MS", 1234)
    result = MagicMock()
    result.all.return_value = [_row("far", 0.4), _row("near", 0.1)]
    return SimpleNamespace(execute=AsyncMock(return_value=result), commit=AsyncMock(), rollback=AsyncMock())

def _settings(db):   # (SQL text, bound name, bound value) of every transaction setting sent, in order
    return [(str(c.args[0]), c.args[1]["name"], c.args[1]["value"]) for c in db.execute.await_args_list if len(c.args) == 2]

@pytest.mark.asyncio
@pytest.mark.parametrize("filters", [{"category": "lesson"}, {"source": "aria_souvenirs_file"}, {"origin": "user"}, {"min_importance": 0.7}])
async def test_filtered_search_binds_its_limits_from_configuration_and_logs_a_short_result(db, filters, caplog):
    with caplog.at_level("INFO", logger=memories.logger.name):
        found = await memories.search_memories(query="what did we learn", limit=5, db=db, **{**NO_FILTER, **filters})
    assert _settings(db) == [(SET, "hnsw.iterative_scan", "relaxed_order"), (SET, "hnsw.max_scan_tuples", "777"), (SET, "statement_timeout", "1234")]
    assert [m["id"] for m in found["memories"]] == ["near", "far"]
    assert "returned 2 of the 5 rows asked" in caplog.text

@pytest.mark.asyncio
async def test_unfiltered_search_sends_only_the_query(db):
    await memories.search_memories(query="what did we learn", limit=5, db=db, **NO_FILTER)
    assert db.execute.await_count == 1

@pytest.mark.asyncio
async def test_database_error_on_the_index_is_retried_once_as_an_exact_scan(db):
    good = db.execute.return_value   # three settings, the query (fails); after the rollback two settings, the query
    db.execute.side_effect = [good, good, good, DBAPIError("SELECT", {}, Exception("index error")), good, good, good]
    body = SearchByVector(embedding=[0.1] * 768, category="sentiment_reference", limit=7)
    found = await memories.search_memories_by_vector(body=body, db=db)
    db.rollback.assert_awaited_once()
    assert _settings(db)[3:] == [(SET, "enable_indexscan", "off"), (SET, "statement_timeout", "1234")]
    assert [m["id"] for m in found["memories"]] == ["near", "far"]

@pytest.mark.asyncio
async def test_chat_recall_uses_the_same_setting_without_a_statement_timeout(db, monkeypatch):
    import sqlalchemy
    query = MagicMock()
    query.where.return_value = query.order_by.return_value = query.limit.return_value = query
    monkeypatch.setattr(sqlalchemy, "select", MagicMock(return_value=query))
    monkeypatch.setattr(memory_cache, "get_memory_cache", memory_cache.MemoryCacheManager)
    db.execute.return_value.all.return_value = [("far note", "decision", 0.9, 0.4), ("near note", "decision", 0.9, 0.1)]
    block = await memory_cache.retrieve_semantic_memories(db, "a controlled memory question")
    assert _settings(db) == [(SET, "hnsw.iterative_scan", "relaxed_order"), (SET, "hnsw.max_scan_tuples", "777")]
    assert block.index("near note") < block.index("far note")
```
The tests prove that the settings are sent, bound and taken from configuration, and that rows come back by distance. That the settings make pgvector return the rows is shown on the running database with read-only SQL (Verification 3–6).

### Note on the sentiment classifier (correction of Review 1 finding 2)
`EmbeddingSentimentClassifier._find_nearest_references` posts `category = "sentiment_reference"`, `limit = 7` to `search-by-vector` (`aria_skills/sentiment_analysis/__init__.py:270-278`). That filtered query already returns its rows: the planner takes the exact plan (7 of 7). The classifier "never decides" for another reason: its lookup is raw httpx without the `X-API-Key` header, and any non-200 answer becomes `[]` (`:270-282`), while the router requires the key (`src/api/main.py:640-644`). That is ticket **S-241** and is not fixed here. This ticket only removes the query's dependence on the planner's choice.

## Constraints
| # | Constraint | Applies | How |
|---|---|---|---|
| 1 | 5-layer architecture | Yes | Router, ORM session and the engine's recall, all inside the API process. No skill changes; no SQL in a skill. |
| 2 | Secrets in `.env` | No | Two non-secret settings with defaults in `src/api/config.py`; an override would be an environment entry in the compose file. `.env` is not touched. |
| 3 | `models.yaml` single source | No | No model name involved; the embedding model is not touched. |
| 4 | Docker-first | Yes | Code only: `docker restart aria-api` (recall runs in that process). No database configuration change (`ALTER SYSTEM`, `ALTER DATABASE` are not used), no index build. Tests run in the host venv. |
| 5 | Aria writes only under `aria_memories/` | No | No file write. |
| 6 | Soul and prompt files | No | No file under `aria_mind/` is edited. Tool results change: filtered searches return rows where they returned none. |

## Dependencies
- None blocking. **S-144** edits `memories.py` on lines 17, 22, 103–135, 224–230, 398–410; **S-153** on 412–415; **S-181a** on 496–497 and 506; this ticket on 460–461, 486–494, 534–539. **S-151** edits `memory_cache.py` at 396 and 502; this ticket at 440–442 and at the end of the file. `src/api/config.py` is appended to by S-158 as well. No shared line.
- **S-159** (souvenir ingest): council seat 1 asks that the souvenir of 2026-12-13 is ingested in the same wave, otherwise a filter on souvenirs still cannot find the record of the search bug. **S-154 / S-155**: a filtered search now returns rows that may be copies or outdated; this ticket makes the search complete and does not judge content.
- **S-156, S-155, S-175** will add filters to recall; they must keep calling `allow_filtered_vector_scan`. If recall later needs the time limit, it needs its own short transaction first.
- **S-241** (sentiment lookup without the API key), see the note above. **S-160**: the other response-shape mismatches of Review 1 finding 10.

## Verification
```bash
# Run from ~/aria.  1. New tests (network-free)
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x .venv/bin/python -m pytest \
  tests/unit/test_filtered_vector_search.py tests/unit/test_memory_pipeline_runtime.py -q -o addopts="" -p no:cacheprovider
# EXPECTED: 24 passed   (7 new tests; before the fix all 7 fail or error, the other 17 pass)
# 2. The existing offline test of the route, unfiltered path
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x .venv/bin/python -m pytest \
  tests/test_memory_runtime_contracts.py -k search_decay -q -o addopts="" -p no:cacheprovider
# EXPECTED: 1 passed, 15 deselected
# Read-only SQL against the running database. Q is the wrapper; P is a probe vector taken from an existing row.
Q() { docker exec -e PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=20000" aria-db psql -U admin -d aria_warehouse -P pager=off -c "$1"; }
P="(SELECT embedding FROM aria_data.semantic_memories WHERE source = 'seed_thoughts' ORDER BY created_at DESC LIMIT 1)"
# 3. Version and settings (the first SELECT loads pgvector into the session)
Q "SELECT extversion FROM pg_extension WHERE extname = 'vector' LIMIT 1"
Q "SELECT '[1,2]'::vector; SHOW hnsw.ef_search; SHOW hnsw.iterative_scan; SHOW hnsw.max_scan_tuples;"
# EXPECTED: 0.8.2, then [1,2], 40, off, 20000
# 4. The plan post-filters, and today's result
Q "EXPLAIN SELECT id FROM aria_data.semantic_memories WHERE category = 'lesson' ORDER BY embedding <=> $P LIMIT 5"
# EXPECTED: contains "Index Scan using idx_semantic_embedding_hnsw" and "Filter: ((category)::text = 'lesson'::text)"
Q "SELECT count(*) AS rows_off FROM (SELECT id FROM aria_data.semantic_memories WHERE category = 'lesson' ORDER BY embedding <=> $P LIMIT 5) s"
# EXPECTED: rows_off = 0
# 5. The same query with the three settings exactly as the fix sends them, rolled back
Q "BEGIN; SELECT set_config('hnsw.iterative_scan', 'relaxed_order', true); SELECT set_config('hnsw.max_scan_tuples', '100000', true); SELECT set_config('statement_timeout', '3000', true); SELECT count(*) AS rows_relaxed FROM (SELECT id FROM aria_data.semantic_memories WHERE category = 'lesson' ORDER BY embedding <=> $P LIMIT 5) s; ROLLBACK;"
# EXPECTED: BEGIN, three set_config rows (relaxed_order, 100000, 3s), rows_relaxed = 5, ROLLBACK
# 6. The retry path is an exact scan
Q "BEGIN; SELECT set_config('enable_indexscan', 'off', true); EXPLAIN (COSTS OFF) SELECT id FROM aria_data.semantic_memories WHERE category = 'lesson' ORDER BY embedding <=> $P LIMIT 5; ROLLBACK;"
# EXPECTED: a "Sort" over "Bitmap Index Scan on idx_semantic_category"; no line names idx_semantic_embedding_hnsw
```
Checks 3–6 give the same output before and after the deploy: they prove the mechanism on the live data, the unit tests prove the code uses it. Do not call `GET /memories/search` to check: it writes to the rows it returns until S-181a (`src/api/routers/memories.py:496-497`).

## Rollback
Restore the BEFORE text of Fix 2–4, remove the appended blocks in `src/api/config.py` and `aria_engine/memory_cache.py`, delete `tests/unit/test_filtered_vector_search.py`, then `docker restart aria-api`. Nothing persists in the database: every setting is transaction-local and no index or configuration was changed.

## Prompt for Agent
You are making filtered semantic search complete in `~/aria`. Do not restart containers, do not call the API, do not write to the database, do not commit.

**Read first:** `aria_souvenirs/aria_v3_181226/ARCHITECTURE_181226.md` (decisions 0 and 8); `src/api/routers/memories.py` lines 1–25 and 460–545; `aria_engine/memory_cache.py` lines 392–490; `src/api/config.py` (whole file); `src/api/deps.py` lines 13–20; `tests/unit/test_memory_pipeline_runtime.py` lines 36–66; `tests/unit/conftest.py` (models are stubs under `tests/unit`, which is why the tests patch `select` and `SemanticMemory`).

**Steps**
1. Apply the two appends (Fix 1 and 2), the BEFORE → AFTER blocks of Fix 2 and 3, and the Fix 4 row. If a BEFORE text does not match exactly, stop and report. Do not put a number or a setting name into SQL text; every setting goes through `set_transaction_setting`.
2. Create `tests/unit/test_filtered_vector_search.py` (Fix 4).
3. Run Verification 1–2. Run Verification 3–6 only through the wrapper `Q` as written (read-only).

**Constraints that apply:** 1 and 4 (host venv tests with explicit paths; never `pytest tests/`; no database configuration change).

**Deploy (owner):** `docker restart aria-api`; never a bare `docker compose up -d`; never while a cron job shows as running. `aria-engine` needs no restart: chat recall runs inside `aria-api`.

**Done when** Verification 1–2 print the expected counts and Verification 3–6 match EXPECTED.
