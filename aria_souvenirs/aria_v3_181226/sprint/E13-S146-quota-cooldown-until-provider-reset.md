# S-146: Quota cooldown ends at the provider's reset time and survives a restart
**Epic:** E13 — Sprint 12 | **Priority:** P0 | **Points:** 2 | **Phase:** 1
**Status:** Ready, not implemented (written 2026-12-18)

Baseline for every line number and BEFORE block: commit `9674b01`; none of the files named here has an uncommitted change. BEFORE blocks and table cells are exact text (a table cell is the line without its indentation, which is kept); a label or cell with two line numbers means the text occurs twice and both are changed. Evidence: `aria_souvenirs/aria_v3_181226/reviews/REVIEW-3-context-cache-quota.md` (REVIEW-3), section 6a and finding 2, re-checked on 2026-12-18 in `docker logs aria-api` and `aria_data.model_usage`.

**Deploy gate: this ticket goes live together with S-147 or after it, not before.** Reason under Dependencies.

## Problem
1. The gateway blocks a quota scope for a fixed time counted from the error. `_activate_quota_cooldown` (`aria_engine/llm_gateway.py:302-313`) reads `quota_cooldown_seconds`, which `aria_models/models.yaml:164` (`trinity`) and `:209` (`trinity_backup`) set to 21600, and stores `time.monotonic() + duration` (`aria_engine/llm_gateway.py:313`).
2. The provider states the reset time in the same error and nothing reads it. Log line of 2026-12-17 14:55:30 UTC: `Rate limit exceeded: free-models-per-day-high-balance. ","code":429,"metadata":{"headers":{"X-RateLimit-Limit":"1000","X-RateLimit-Remaining":"0","X-RateLimit-Reset":"1797552000000"},"limit_source":"openrouter_free_tier_daily"`. 1797552000000 ms is 2026-12-18 00:00:00 UTC.
3. Measured (REVIEW-3 6a): quota error at 14:55:31 UTC on 12-17, block until 20:55:31, the call at 21:00:05 reached the provider, failed and started a second 6 h block. Last refusal 03:00:04 on 12-18, first success 03:09:50: 3 h 10 of the new quota day lost. `aria_data.model_usage` holds 26 rows with `All configured LLM candidates are in quota cooldown` between 00:02 and 03:00 UTC on 12-18. On 12-16 the same pattern cost 1 h 25.
4. The deadline lives in one process: a dict (`aria_engine/llm_gateway.py:115`) compared with `time.monotonic()` (`:300`). `initialize()` (`:124-138`) restores the circuit breaker only. After `docker restart aria-api` the next call spends one request and starts a new full block. Both call paths are affected: `complete()` filters at `:470` and blocks at `:575-576`, `stream()` filters at `:626` and blocks at `:725-726`. The helpers are shared; the call sites exist twice.

## Root Cause
- `_activate_quota_cooldown(self, candidate: str) -> None` (`aria_engine/llm_gateway.py:302`) is not given the error. Both callers hold it as `e` (`:571`, `:712`) and pass only `candidate`, so the catalog constant is the only input.
- No fixed duration fits a quota that resets at a wall-clock time. For an error at T before 18:00 UTC, T + 6 h is still before 00:00 UTC, the probe fails, and the block ends at T + 12 h: 01:16 and 02:55 UTC for the two measured days, plus the wait for the next scheduled call.
- `time.monotonic()` has no meaning in another process, so the value cannot be stored as it is. The circuit breaker beside it is already durable: `CircuitBreaker.persist` and `restore` (`aria_engine/circuit_breaker.py:146-184`, `:186-221`) through the ORM model `EngineCircuitBreakerState` (`src/api/db/models.py:1258-1285`), called fire-and-forget from `_cb_persist` (`aria_engine/llm_gateway.py:140-147`).
- Correct and kept: one `quota_key` for both free models and marker matching (`:284-293`); no fallback attempt after a quota error (`:582`); `free-models-per-min` matches no marker and starts no long block.

## Fix
### 1. `aria_models/models.yaml`: the reset rule is catalog policy
**BEFORE** (lines 164 and 209)
```yaml
      quota_cooldown_seconds: 21600
```
**AFTER**
```yaml
      # provider_header: until X-RateLimit-Reset of the quota error, else the next 00:00 UTC |
      # utc_midnight: the next 00:00 UTC | fixed (default when absent): quota_cooldown_seconds.
      quota_reset: provider_header
      quota_reset_margin_seconds: 60
```
`quota_cooldown_seconds` stays a supported key, used only when `quota_reset` is `fixed` or absent (a scope that is not daily). No entry needs it after this change, so the two lines go instead of staying as dead configuration.

### 2. `aria_engine/llm_gateway.py`: deadline from the error, wall clock, persisted
**BEFORE** (line 95)
```python
class LLMGateway:
```
**AFTER**
```python
def quota_deadline_from_error(error_text: str, policy: dict[str, Any], now: float) -> tuple[float, str]:
    """Wall-clock end (epoch seconds) of a quota cooldown and the rule (retry_policy.quota_reset) that set it."""
    import re

    def _seconds(key: str) -> float:
        try:
            return max(0.0, float(policy.get(key, 0)))
        except (TypeError, ValueError):
            return 0.0

    mode = str(policy.get("quota_reset") or "fixed").strip().lower()
    if mode not in ("provider_header", "utc_midnight"):
        duration = _seconds("quota_cooldown_seconds")
        return (now + duration if duration else 0.0), "fixed"
    margin = _seconds("quota_reset_margin_seconds")
    match = re.search(r"X-RateLimit-Reset\W{1,6}(\d{10,13})(?!\d)", error_text or "", re.IGNORECASE)
    if match and mode == "provider_header":
        value = float(match.group(1))
        reset = value / 1000.0 if value >= 1e11 else value  # epoch ms; a smaller number is seconds
        if now < reset <= now + 25 * 3600:
            return reset + margin, "provider_header"
        if now - 3600 <= reset <= now:  # the provider says the quota has just reset
            return now + margin, "provider_header_past"
    return (now // 86400 + 1) * 86400 + margin, "utc_midnight"  # next 00:00 UTC


class LLMGateway:
```
**BEFORE** (line 138)
```python
            logger.warning("CB restore failed (non-fatal), using fresh CB: %s", exc)
```
**AFTER**
```python
            logger.warning("CB restore failed (non-fatal), using fresh CB: %s", exc)
        try:
            self._quota_blocked_until.update(await self._quota_restore())
            logger.info("Quota cooldown restored from DB: %d active", len(self._quota_blocked_until))
        except Exception as exc:
            logger.warning("Quota cooldown restore failed (non-fatal): %s", exc)
```
**BEFORE** (lines 308-313)
```python
        try:
            duration = max(0.0, float(policy.get("quota_cooldown_seconds", 0)))
        except (TypeError, ValueError):
            duration = 0.0
        if duration:
            self._quota_blocked_until[key] = time.monotonic() + duration
```
**AFTER**
```python
        now = time.time()
        deadline, rule = quota_deadline_from_error(str(error), policy, now)
        if deadline > now:
            self._quota_blocked_until[key] = deadline
            logger.warning("Quota %s exhausted; blocked until %s (%s)", key,
                           time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(deadline)), rule)
            if self._db_engine is not None:
                safe_fire_and_forget(self._quota_persist(key, deadline, rule), name="quota-persist")

    async def _quota_persist(self, key: str, deadline: float, rule: str) -> None:
        """Upsert the deadline into aria_engine.quota_cooldown_state (ORM, non-fatal)."""
        try:
            from datetime import datetime, timezone
            from sqlalchemy.dialects.postgresql import insert as pg_insert
            from db.models import EngineQuotaCooldownState
            values = {"blocked_until": datetime.fromtimestamp(deadline, tz=timezone.utc),
                      "source": rule, "updated_at": datetime.now(timezone.utc)}
            stmt = pg_insert(EngineQuotaCooldownState).values(quota_key=key, **values)
            async with self._db_engine.begin() as conn:
                await conn.execute(stmt.on_conflict_do_update(index_elements=["quota_key"], set_=values))
        except Exception as exc:
            logger.warning("Quota cooldown persist failed (non-fatal): %s", exc)

    async def _quota_restore(self) -> dict[str, float]:
        """Deadlines written by an earlier process that have not passed yet."""
        from datetime import datetime, timezone
        from sqlalchemy import select
        from db.models import EngineQuotaCooldownState as State
        async with self._db_engine.connect() as conn:
            rows = (await conn.execute(select(State.quota_key, State.blocked_until).where(
                State.blocked_until > datetime.now(timezone.utc)))).all()
        return {key: until.timestamp() for key, until in rows}
```
One-line edits; lines 576 and 726 are the `complete()` and the `stream()` call site. Lines 303-307 of `_activate_quota_cooldown` (docstring, `policy`, `key`, early return) stay.

| File:line | BEFORE | AFTER |
|---|---|---|
| `aria_engine/llm_gateway.py:300` | `return max(0, int(self._quota_blocked_until.get(key, 0.0) - time.monotonic()))` | `return max(0, int(self._quota_blocked_until.get(key, 0.0) - time.time()))` |
| `aria_engine/llm_gateway.py:302` | `def _activate_quota_cooldown(self, candidate: str) -> None:` | `def _activate_quota_cooldown(self, candidate: str, error: object = "") -> None:` |
| `aria_engine/llm_gateway.py:576,726` | `self._activate_quota_cooldown(candidate)` | `self._activate_quota_cooldown(candidate, e)` |

### 3. `src/api/db/models.py` and `stacks/brain/init-scripts/02-aria-engine.sql`: the table
The project has no Alembic directory. `ensure_schema()` runs at every API start (`src/api/main.py:111`) and creates each ORM table with `CreateTable(table, if_not_exists=True)` (`src/api/db/session.py:158-163`); `_column_migrations` (`src/api/db/session.py:166-181`) is for new columns of existing tables only. A new table therefore needs the ORM class and nothing else. The init script serves fresh database volumes.

**BEFORE** (`src/api/db/models.py` line 1289)
```python
Index("idx_ecb_updated", EngineCircuitBreakerState.updated_at.desc())
```
**AFTER**
```python
Index("idx_ecb_updated", EngineCircuitBreakerState.updated_at.desc())


class EngineQuotaCooldownState(Base):
    """Wall-clock end of a provider quota cooldown, one row per quota_key (LLMGateway._quota_persist)."""

    __tablename__ = "quota_cooldown_state"
    __table_args__ = {"schema": "aria_engine"}

    quota_key: Mapped[str] = mapped_column(String(100), primary_key=True)
    blocked_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str | None] = mapped_column(String(30))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
```
**BEFORE** (`stacks/brain/init-scripts/02-aria-engine.sql` line 357)
```sql
CREATE INDEX IF NOT EXISTS idx_ecb_updated ON aria_engine.circuit_breaker_state(updated_at DESC);
```
**AFTER**
```sql
CREATE INDEX IF NOT EXISTS idx_ecb_updated ON aria_engine.circuit_breaker_state(updated_at DESC);

-- Quota cooldown deadlines (S-146). Written by LLMGateway._quota_persist through the ORM.
CREATE TABLE IF NOT EXISTS aria_engine.quota_cooldown_state (
    quota_key     VARCHAR(100) PRIMARY KEY,
    blocked_until TIMESTAMP WITH TIME ZONE NOT NULL,
    source        VARCHAR(30),
    updated_at    TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);
```

### 4. `tests/unit/test_llm_gateway_fallback.py`: one test adapted, twelve cases added
| File:line | BEFORE | AFTER |
|---|---|---|
| `tests/unit/test_llm_gateway_fallback.py:123` | `async def test_catalog_quota_policy_uses_six_hour_cooldown():` | `async def test_quota_error_without_header_blocks_until_utc_midnight():` |
| `tests/unit/test_llm_gateway_fallback.py:150` | `assert gateway._quota_cooldown_remaining("trinity") >= (6 * 60 * 60) - 2` | `assert abs(gateway._quota_cooldown_remaining("trinity") - (_next_midnight() + 60 - time.time())) <= 2` |

`_next_midnight()` is a new helper in the test file (epoch seconds of the next 00:00 UTC); the file also gains `import asyncio` and `import time`. Notation for the new cases: `NOW` = 2026-12-17 14:55:31 UTC as epoch seconds; `M` = 1797552000.0; `DAILY` = `{"quota_reset": "provider_header", "quota_reset_margin_seconds": 60}`; `E(reset)` = `'litellm.RateLimitError: OpenrouterException - {"error":{"message":"Rate limit exceeded: free-models-per-day-high-balance. ","code":429,"metadata":{"headers":{"X-RateLimit-Limit":"1000","X-RateLimit-Reset":"<reset>"},"limit_source":"openrouter_free_tier_daily"}}}'`, without the `X-RateLimit-Reset` pair when `reset` is `None`. `test_quota_deadline_rules`, parametrized, asserts `quota_deadline_from_error(E(reset), policy, NOW) == expected`:

| policy | reset | expected | Case |
|---|---|---|---|
| `DAILY` | `1797552000000` | `(M + 60, "provider_header")` | header parsed, epoch ms as sent on 12-17 |
| `DAILY` | `1797552000` | `(M + 60, "provider_header")` | same instant in epoch seconds |
| `DAILY` | `None` | `(M + 60, "utc_midnight")` | no header: next 00:00 UTC |
| `DAILY` | `int((NOW + 26 * 3600) * 1000)` | `(M + 60, "utc_midnight")` | implausible: more than 25 h ahead |
| `DAILY` | `int((NOW - 2 * 3600) * 1000)` | `(M + 60, "utc_midnight")` | implausible: two hours in the past |
| `DAILY` | `int((NOW - 30) * 1000)` | `(NOW + 60, "provider_header_past")` | reset 30 s ago: margin only |
| `{"quota_reset": "utc_midnight"}` | `1797555600000` | `(M, "utc_midnight")` | header ignored by this rule |
| `{"quota_cooldown_seconds": 600}` | `1797552000000` | `(NOW + 600, "fixed")` | scope that is not daily |

Gateway cases. Each uses `LLMGateway(EngineConfig())` with the real `models.yaml` and patches `aria_engine.llm_gateway.acompletion` with a function that appends `kwargs["model"]` to `calls` and raises `Exception(text)`:

| Test | Arrange and act | Assert |
|---|---|---|
| `test_both_paths_block_both_free_models_until_the_provider_reset`, parametrized on `complete` and `stream` | `text = E(int((time.time() + 3 * 3600) * 1000))`; call the path twice with `model="trinity"` | first call raises `LLMError` matching `free-models-per-day`, second matches `quota cooldown`; `len(calls) == 1`; `_quota_cooldown_remaining` of `trinity` and of `trinity_backup` lies in [3 h + 50 s, 3 h + 60 s] |
| `test_quota_deadline_survives_a_new_gateway_instance` | a dict stands in for the table (`tests/unit/conftest.py` replaces `db` with a mock): on each gateway set `_quota_persist` to store `deadline` under `key`, `_quota_restore` to return a copy of the dict, and `_db_engine = object()`. First gateway: `complete` with `E(now + 1 h, in ms)`, then `await asyncio.sleep(0.01)`. Second gateway: `await initialize(object())`, then `complete` | stored value minus `time.time()` lies in (3600, 3660], which fails for a monotonic value; the second gateway raises `LLMError` matching `quota cooldown`; `len(calls) == 1` |
| `test_per_minute_limit_does_not_start_the_daily_cooldown` | `text` has the shape logged on 12-18 06:39:01: it contains `"X-RateLimit-Reset":"1797552000000"`, `"limit_source":"upstream_provider_shared_pool"` and `Rate limit exceeded: free-models-per-min. `; one `complete` with `model="trinity"` | raises `LLMError`; `len(calls) == 2` (rotated to `trinity_backup`); `_quota_cooldown_remaining("trinity") == 0` |

### Decisions
| Decision | Reason |
|---|---|
| `quota_reset` in `retry_policy` selects the rule (absent means `fixed`); margin of 60 s beside it | The policy stays in `models.yaml` (constraint 3) and a scope that is not daily keeps today's behaviour with no edit. The margin covers a clock difference and a late counter reset and costs one minute a day. |
| Header absent, later than now + 25 h, or older than 1 h: next 00:00 UTC | A block can never exceed 24 h plus the margin, whatever the provider sends. |
| Header up to 1 h in the past: wait the margin only | It says the quota has already reset. Falling back to the next midnight would block a whole day if the provider repeats the old value just after 00:00. This narrows the brief's rule that any header in the past falls back to midnight. |
| New table; `EngineCircuitBreakerState` is mirrored, not reused | That row is `failures`, `opened_at`, `state`; a future deadline fits none of them and a new column would need an `ALTER`. A new table is created by `ensure_schema()` at the restart that deploys the code. |
| Persist is fire-and-forget, restore is non-fatal | Same as `_cb_persist` and the breaker restore: a database fault must not fail a chat turn. |

Not changed: `src/api/db/MODELS.md` (it already omits `circuit_breaker_state` and states 37 tables where the ORM has 44); the refusal text `All configured LLM candidates are in quota cooldown` (`aria_engine/llm_gateway.py:472`, `:628`), which an existing test and Verification 5 match. Limits: the API runs one uvicorn worker (`API_WORKERS` defaults to 1, `stacks/brain/docker-compose.yml:497`); with more, each worker reads the table at its own start only. Rows are never deleted; `_quota_restore` ignores expired ones.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | No skill is touched. The gateway runs inside the API process and writes through the ORM model, the pattern `CircuitBreaker.persist` already uses (`aria_engine/circuit_breaker.py:146-184`). No raw SQL. |
| 2 | .env for secrets | ❌ | No secret and no new variable; `.env` and `.env.example` untouched. |
| 3 | models.yaml single source of truth | ✅ | The reset rule and the margin are catalog fields. Python holds the header name and two sanity bounds (25 h, 1 h); no model name. |
| 4 | Docker-first | ✅ | Tests run in the host venv with explicit paths. Deploy is `docker restart aria-api` only; `aria-engine` runs none of this code. No test container. |
| 5 | aria_memories only writable path | ❌ | Nothing is written there. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is touched. |

## Dependencies
- **S-147 (daily request budget: cadence, caps, reserves; Najia's decision): deploy gate.** Demand is about 1,700 requests a day against 1,000 (REVIEW-3 6c). Fixing the cooldown alone lets Aria start spending at 00:01 UTC instead of about 03:00 UTC, so the quota would run out about three hours earlier in the day and the social chain at 17:40–18:45 UTC would fail even more surely. The code may be merged first; `aria-api` must not be restarted with it before S-147 is live or goes live in the same restart.
- **S-166 (request recording)** edits other lines of `aria_engine/llm_gateway.py`. No BEFORE text of one ticket contains a line the other changes, so either order works; line numbers then shift and the text match decides. None on S-167, S-168, S-169, S-171, S-172.

## Verification
```bash
cd ~/aria
# 1. Unit tests, host venv, explicit paths.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x .venv/bin/python -m pytest tests/unit/test_llm_gateway_fallback.py tests/unit/test_llm_gateway_envelope.py tests/unit/test_circuit_breaker.py
# EXPECTED last line: 48 passed   (first file 9 + 12 new, then 10 and 17. No second -q: pyproject already sets one and two hide the count)
# 2. The catalog policy; no database, no provider.
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -c "from aria_models.loader import load_catalog as c; m = c()['models']; print([m[a]['retry_policy'].get('quota_reset') for a in ('trinity', 'trinity_backup')], sum('quota_cooldown_seconds' in str(v) for v in m.values()))"
# EXPECTED: ['provider_header', 'provider_header'] 0
# 3. The upsert compiles against the real ORM model (unit tests replace `db` with a mock); no database.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src/api .venv/bin/python -c "
from sqlalchemy.dialects import postgresql as pg
from db.models import EngineQuotaCooldownState as T
v = {'blocked_until': None, 'source': 'x', 'updated_at': None}
s = pg.insert(T).values(quota_key='k', **v).on_conflict_do_update(index_elements=['quota_key'], set_=v)
print(' '.join(str(s.compile(dialect=pg.dialect())).split()))" 2>/dev/null
# EXPECTED: INSERT INTO aria_engine.quota_cooldown_state (quota_key, blocked_until, source, updated_at) VALUES (%(quota_key)s, %(blocked_until)s, %(source)s, %(updated_at)s) ON CONFLICT (quota_key) DO UPDATE SET blocked_until = %(param_1)s, source = %(param_2)s, updated_at = %(param_3)s
# 4. AFTER THE OWNER'S RESTART (gate: S-147 live). Read-only SQL wrapper:
Q() { docker exec -e PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=20000" aria-db psql -U admin -d aria_warehouse -P pager=off -At -c "$1"; }
Q "SELECT count(*) FROM information_schema.columns WHERE table_schema='aria_engine' AND table_name='quota_cooldown_state'"
# EXPECTED: 4
docker logs aria-api --since 10m 2>&1 | grep -c "Quota cooldown restored from DB"
# EXPECTED: 1
# 5. On the first morning after a day on which the quota ran out:
Q "SELECT quota_key, to_char(blocked_until AT TIME ZONE 'UTC', 'HH24:MI:SS'), source FROM aria_engine.quota_cooldown_state LIMIT 5"
# EXPECTED: openrouter_free_tier_daily|00:01:00|provider_header
Q "SELECT count(*) FROM aria_data.model_usage WHERE model='trinity' AND NOT success AND error_message LIKE '%quota cooldown%' AND created_at >= date_trunc('day', now()) + interval '2 minutes' AND created_at < date_trunc('day', now()) + interval '6 hours'"
# EXPECTED: 0   (the same window of 2026-12-18 holds 26)
```

## Rollback
`git checkout 9674b01 -- aria_engine/llm_gateway.py aria_models/models.yaml src/api/db/models.py stacks/brain/init-scripts/02-aria-engine.sql tests/unit/test_llm_gateway_fallback.py`, after `git diff --stat` shows that these files carry no other ticket's edits (if S-166 is applied, reverse this ticket's blocks by hand instead). Then `docker restart aria-api` under the deploy rule. The table `aria_engine.quota_cooldown_state` may stay: the old code never reads it. The 6 h in-memory behaviour returns at once.

## Prompt for Agent
You implement S-146 in `~/aria`, a live production checkout. Change code and tests only; restart nothing.

**Read first**
- `aria_engine/llm_gateway.py` lines 85-147 (`StreamChunk`, `__init__`, `initialize`, `_cb_persist`), 277-324 (quota helpers), 465-472 and 571-606 (`complete()`), 621-628 and 712-757 (`stream()`).
- `aria_engine/circuit_breaker.py` lines 144-221 (the persistence pattern to mirror) and `src/api/db/models.py` lines 1258-1289.
- `aria_models/models.yaml` lines 137-216; `src/api/db/session.py` lines 133-196; `stacks/brain/init-scripts/02-aria-engine.sql` lines 345-357.
- `tests/unit/test_llm_gateway_fallback.py` (whole file) and `tests/unit/conftest.py` (it replaces `db` with a mock; this is why the restart test swaps `_quota_persist` and `_quota_restore`).

**Steps**
1. Apply Fix 1 to both `retry_policy` blocks of `aria_models/models.yaml`.
2. Apply the three blocks and the three table rows of Fix 2 to `aria_engine/llm_gateway.py` by exact text. The row for lines 576 and 726 changes two lines.
3. Apply Fix 3: the ORM class after `idx_ecb_updated` and the `CREATE TABLE` in the init script. Add nothing to `_column_migrations`.
4. Apply Fix 4: the two one-line edits, the helper `_next_midnight()`, and the twelve new cases exactly as listed (eight parametrized rows, two paths, restart, per-minute).
5. Run Verification 1, 2 and 3 and compare with the expected output. Report the diff. Verification 4 and 5 follow the owner's restart.

**Constraints that apply:** (1) persistence only through the ORM model, as `CircuitBreaker.persist` does; no raw SQL; no skill touched. (3) No model name, alias or duration in Python; the rule comes from `retry_policy` in `models.yaml`. (4) Tests in the host venv with the explicit paths above; never `pytest tests/`; no test container; no `docker compose up -d`. Never read or print `.env`, `stacks/brain/.env` or `stacks/brain/secrets/`. No LLM call, no request to the live API, no database write.

**Deploy rule and gate (owner's action):** S-147 is live, or goes live in the same restart; without it this fix moves the daily exhaustion about three hours earlier. `Q "SELECT count(*) FROM aria_engine.cron_jobs WHERE last_status = 'running'"` prints 0, then `docker restart aria-api` (never a bare `docker compose up -d`). `aria-engine` needs no restart for this ticket. Then Verification 4, and Verification 5 the next morning.
