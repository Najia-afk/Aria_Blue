# Lessons

What earlier sessions learned, grouped by theme. Under its theme a lesson keeps the heading of the sprint or the day it came from, so its date stays with it; a day that taught several things appears under several themes. A new lesson goes under its theme, below the heading of its day.

A lesson is a record of its date: some name files, counts and tools that have changed since. The rules in force are the hard constraints of `prompts/PO_SCRUM_SPRINT.md` and the records in `docs/decisions/`.

## Themes

- [Architecture and standing rules](#architecture-and-standing-rules)
- [Code: correctness and failure handling](#code-correctness-and-failure-handling)
- [Database and schema](#database-and-schema)
- [API and dashboard](#api-and-dashboard)
- [Models, quota and context](#models-quota-and-context)
- [Sessions, schedules and memory](#sessions-schedules-and-memory)
- [Agents, prompts and guardrails](#agents-prompts-and-guardrails)
- [External services](#external-services)
- [Testing](#testing)
- [Operating the host](#operating-the-host)
- [Planning, reviews and sub-agents](#planning-reviews-and-sub-agents)

## Architecture and standing rules

### General

- Avoid writing secrets or tokens into repo files; prompt for them at runtime or keep them unset by default.

### Architecture

- **5-layer rule:** DB → SQLAlchemy ORM → FastAPI API → api_client (httpx) → Skills → ARIA. No exceptions.
- **9 skills bypass api_client** as of v1.1 — must be migrated (S-08).
- **models.yaml is single source of truth.** Found 3 places with hardcoded model names (S-09).
- **aria_memories/ is the ONLY writable path** for Aria. Code directories are read-only.

### Sprint v1.2 Execution (2026, historical)

- **Brain→API communication via shared DB table.** SkillStatusRecord pattern (S-40) — brain writes, API reads — is the correct cross-container data sharing approach.

### Sprint S-47 — Sentiment Pipeline (2026-02-16)

- **Cognition fire-and-forget pattern is a trap.** Computing analysis in `process()` and injecting into `context` dict without persistence means insights are lost. Any analysis step should persist results via api_client in a non-blocking try/except.
- **Dual storage creates ghost data.** Skill wrote to `semantic_memories` (category=sentiment), dashboard read from `sentiment_events`. Always verify the full read/write path end-to-end before marking a feature done.
- **api_client needs methods for every persistence path.** If a table exists in the DB, there must be a corresponding api_client method. The absence of `store_sentiment_event()` was the direct cause of the broken pipeline.
- **Backfill endpoints must write to the correct tables.** `backfill-sessions` wrote to `semantic_memories` only, while the dashboard reads from `sentiment_events`. Both tables need writes for the feature to work end-to-end.

### Sprint S-50→S-57 — Operation Integration (2026-02-19)

- **Heartbeat tables unused = dashboard shows nothing.** Two heartbeat systems existed but neither wrote to `heartbeat_log`. Always verify the full write→read→display pipeline end-to-end.
- **Skills layer was clean — audit confirmed it.** 0 SQLAlchemy violations, 33 skills registered. The architecture boundary between skills and DB held. 4 skills were unregistered due to missing __init__.py imports (not architecture violations, just wiring gaps).

### 2026-02-22 — Knowledge Graph Relationship Bug Fix

**Context:** Aria could not create relationships in the KG. Every `add_relation` call
from the skill returned a 422 — silently caught and swallowed by the in-memory cache
fallback. Six bugs found, all hidden by the same silent-failure pattern.

**Root Cause:** `RelationCreate` Pydantic schema declared `from_entity`/`to_entity`
as `uuid.UUID`, but the LLM/skill layer sends entity **names** (strings).
Every call hit `422 Unprocessable Entity` — Pydantic rejected the input before
the endpoint code even ran.

**Bugs Fixed (6):**

1. **API schema type mismatch (CRITICAL).** `RelationCreate.from_entity`/`to_entity`
   changed from `uuid.UUID` to `str`. Added `_resolve_entity_id()` helper with
   4-step resolution: UUID parse → exact name match → case-insensitive match →
   auto-create entity. This makes the API accept names, UUIDs, or mixed references.

2. **Skill `query()` method signature mismatch.** Accepted `entity_type`/`relation`
   but `skill.json` manifest defines `entity_name`/`depth`. Every LLM call got TypeError.
   Fixed to match manifest and route to new `/kg-traverse` endpoint.

3. **Skill `get_entity()` method signature mismatch.** Accepted `entity_id` but
   manifest defines `query`/`type`. Fixed to match manifest.

4. **Fallback cache key names wrong.** Used `r["from"]`/`r["relation"]` but
   API returns `r["from_entity"]`/`r["relation_type"]`. KeyError on every
   cache read — the fallback itself was broken.

5. **`Dict` type annotation without import.** Used `Dict` (capitalized) which requires
   `from typing import Dict`. Changed to `dict` (Python 3.9+ builtin).

6. **No traversal on organic KG tables.** Existing `/traverse` endpoint only worked
   on the skill-graph tables (`skill_graph_entities`/`skill_graph_relations`).
   Added `/kg-traverse` (BFS) and `/kg-search` (ILIKE) for organic KG tables
   (`knowledge_entities`/`knowledge_relations`).

**Lessons:**

1. **Silent exception swallowing is the #1 production killer.**
   The skill caught ALL exceptions with `except Exception` and fell back to an
   in-memory cache. This masked the 422 for months. The cache itself had wrong
   key names (bug #4), so even the fallback was broken — doubly silent.
   **Rule: every except block must log at WARNING minimum.**

2. **Always test the full 5-layer call chain, not individual layers.**
   The API worked fine with UUIDs. The skill worked fine with names. But the
   *combination* (skill sends name → API expects UUID) was never tested.
   Integration tests must cross layer boundaries.

3. **Pydantic schema types are API contracts.**
   Changing a field from `uuid.UUID` to `str` completely changes what the API accepts.
   Schema types should match what the *actual callers* send, not what the DB stores.

4. **skill.json manifest is the source of truth for LLM tool calls.**
   The LLM only knows what's in the manifest. If the Python method signature
   doesn't match the manifest parameters, every call fails with TypeError.
   **Rule: run a diff between skill.json params and Python method args on every skill change.**

5. **Auto-create on reference is essential for LLM ergonomics.**
   The LLM naturally says "add relation from X to Y" even when X/Y don't exist yet.
   The resolver auto-creates missing entities as `concept` type rather than failing.
   This converts 100% of LLM relation requests into successful operations.

6. **Two parallel graph subsystems need two sets of endpoints.**
   The organic KG (`knowledge_*`) and skill graph (`skill_graph_*`) share structure
   but have different tables. Traverse/search built only for skill graph left the
   organic KG without query capabilities. Always mirror endpoints for both systems.

### S-45 — Resilient Endpoint Pattern (2026-02-27)

**Lesson:** All specific endpoint methods in `api_client` must call `self._request_with_retry("METHOD", path, ...)` directly — never `self._client.METHOD()`.

**Pattern established:**
```python
# WRONG — bypasses retry + circuit breaker
resp = await self._client.get("/activities")
resp.raise_for_status()
return SkillResult.ok(resp.json())

# CORRECT — uses retry + circuit breaker
resp = await self._request_with_retry("GET", "/activities")
return SkillResult.ok(resp.json())  # raise_for_status() is internally called

# SPECIAL CASE — 404 as valid "not found" response
resp = await self._request_with_retry("GET", f"/memories/{key}")
return SkillResult.ok(resp.json())
# except:
#   if hasattr(e, "response") and e.response.status_code == 404:
#       return SkillResult.ok(None)
```

**LLM fallback chain pattern:**
- Create `LLMSkill` with `LLM_FALLBACK_CHAIN` list (model id, tier, priority).
- Per-model circuit breaker state in `_circuit_open_until[model]`.
- `complete_with_fallback()` iterates sorted by priority, skips open circuits.

**Health degradation pattern:**
- `HealthDegradationLevel` enum (HEALTHY / DEGRADED / CRITICAL / RECOVERY).
- Count failing subsystems → 0=HEALTHY, 1-2=DEGRADED, 3+=CRITICAL.
- `apply_degradation_mode()` returns suspension plan (never suspends heartbeat).

**Key constraint:** heartbeat and health_check are NEVER suspended at any degradation level.

### 2026-12-18 — Review day (Sprint 12 planning)

- **Check the licence before the feature.** The headless browser image in use
  since March is SSPL or commercial. Every new dependency, image, model and
  front-end library is checked against the open-source rule first.
- **What the config declares and what the code does can differ for months.**
  `routing.bypass: false` sat next to a gateway that calls providers directly.
  A catalog key without a reader is a finding.

## Code: correctness and failure handling

### General

- When refactoring skills, verify file content after edits to avoid duplicated blocks and syntax errors; re-read the file before running tests.

### Bugs & Patterns

- **import os missing** in input_guard — always check imports after refactoring.
- **SkillConfig.settings is a dict**, not an object with attributes. Use `config.settings.get()` not `config.settings.attr`.
- **Empty registries from constructors:** `PipelineExecutor(SkillRegistry())` creates a fresh empty registry instead of using the shared one. Pass the existing registry instance.

### Sprint v1.2 Execution (2026, historical)

- **Deprecated code removal (S-18) must happen before init cleanup (S-19).** Removing imports of deleted skills first prevents ImportError cascades.
- **Raw SQL→ORM migration requires reading actual code first.** Ticket diffs may reference stale line numbers. Always read-then-edit.

### Sprint 1 Execution (2026-02-11)

- **Dead code from API migrations lingers.** CNY_TO_USD constant survived months after Kimi switched to USD international API. Always grep for removed-feature references.

### Sprint S-47 — Sentiment Pipeline (2026-02-16)

- **Legacy JSONL `content` is a list, not a string.** The legacy gateway stores message content as `[{"type":"text","text":"..."}]`. Any parser that does `isinstance(content, str)` silently drops ALL messages. Always handle both `str` and `list[dict]` formats.
- **Lexicon word lists need common conversational words.** "better", "clean", "easy", "works" were missing — causing 0% confidence on obviously positive messages. Expand lexicon proactively with everyday language, not just strong emotion words.
- **Silent exception swallowing hides critical failures.** `except: pass` in the LLM sentiment fallback meant we had no idea the model calls were failing. Always log at least a warning on fallback paths.

## Database and schema

### Sprint v1.2 Execution (2026, historical)

- **Duplicate index=True + standalone Index() is common.** S-36 found 3 instances. Always check before adding standalone indexes whether inline `index=True` exists.
- **ForeignKey constraints need orphan cleanup first.** S-42 migration DELETEs orphan rows before adding FK to avoid constraint violations on existing data.
- **GIN indexes require pg_trgm extension.** Must `CREATE EXTENSION IF NOT EXISTS pg_trgm` before creating trigram indexes (S-44).

### Sprint 1 Execution (2026-02-11)

- **DB garbage cleanup via SQL file, not inline shell quotes.** Complex SQL with single quotes inside double-quoted docker exec commands causes shell escaping chaos. Use `docker cp` + `psql -f` instead.

### Sprint 3 Execution (2026-02-11)

- **Direct SQL ALTER TABLE for running containers beats Alembic rebuild.** When containers are up, adding columns via `docker compose exec aria-db psql -c "ALTER TABLE..."` is instant. Save Alembic for cold-start scenarios.

### Sprint 5 Execution (2026-02-11)

- **pgvector needs a dedicated Docker image.** `postgres:16-alpine` does not include pgvector. Use `pgvector/pgvector:pg16` instead. Init-scripts only run on first volume creation — use `patch/*.sql` + `docker cp`/`psql -f` for existing databases.
- **DB user comes from `.env`, not convention.** Don't assume `postgres` or `admin` — always check `stacks/brain/.env` for actual credentials (`aria_admin`).

### Sprint S-47 — Sentiment Pipeline (2026-02-16)

- **Alembic migrations for every new table.** Relying on `create_all()` is fragile in production with partial schemas. Always create an idempotent migration with `IF NOT EXISTS`.

### Sprint S-50→S-57 — Operation Integration (2026-02-19)

- **Alembic baseline migration is essential.** 29/36 tables had no migration — `ensure_schema()` at runtime is not enough for fresh installs or CI. Every ORM table needs a corresponding Alembic migration with IF NOT EXISTS for idempotency.
- **Disconnected Alembic heads break `upgrade head`.** s42 had `down_revision = None`, creating two heads. Always run `alembic heads` after adding migrations to verify single-head linear chain.

### Epic E10  Prototype Integration Audit (2026-02-19)

- **Alembic must be in requirements.txt for the container running migrations.** The deploy script runs `alembic upgrade head` in a container — if `alembic` isn't installed there, migration fails silently. Always check the target container's dependency list.

### 2026-02-24 — Chat Empty-Session Bug & LiteLLM Schema Consolidation

**Context:** Chat sessions were empty then pruned. Cron jobs worked fine.
Root cause: cascade failure in `ensure_schema()` + ghost session accumulation
from the scheduler + LiteLLM in a separate database.

**Bugs Fixed (4):**

1. **ensure_schema() cascade failure (CRITICAL).** All DDL ran in one transaction.
   First failure (e.g., missing pgvector extension → CREATE TABLE fails) poisoned
   the entire transaction with `InFailedSqlTransaction`. Result: ZERO application
   tables created. **Fix:** Added `_run_isolated(conn, label, sql)` helper using
   PostgreSQL SAVEPOINTs. Each DDL now isolated — one failure doesn't cascade.
   **Rule: never batch DDL in a single transaction. Use SAVEPOINTs.**

2. **Scheduler ghost sessions.** `_dispatch_to_agent()` creates a session per call.
   If the message POST fails, the empty session lingers with `message_count=0`.
   Each retry creates ANOTHER session. Ghost purge eventually deletes them but
   the accumulation pollutes the DB. **Fix:** Wrapped step 2 (message POST) in
   try/except that DELETEs the session on failure before re-raising.

3. **message_count never incremented via NativeSessionManager.** `add_message()`
   updated `updated_at` but not `message_count`. Sessions with real messages
   appeared as ghosts (count=0) and got purged. **Fix:** Added
   `message_count=EngineChatSession.message_count + 1` to the UPDATE.

4. **LiteLLM in separate database → consolidated to same DB with schema isolation.**
   LiteLLM had its own `litellm` database. Changed to `litellm` schema inside
   `aria_warehouse`. Init script creates schema + extensions. Docker compose
   passes `?options=-csearch_path%3Dlitellm,public` in LiteLLM's DATABASE_URL.
   API's `deps.py` sets `search_path` on each session. Survives multiple reboots.
   **Files changed:** `00-create-litellm-db.sh`, `docker-compose.yml`,
   `src/api/db/session.py`, `src/api/deps.py`.

**Verification:**
- `docker compose up -d --build` → 10/10 services healthy
- 3 schemas (aria_data: 26 tables, aria_engine: 13 tables, litellm: 49 tables)
- 4 extensions (uuid-ossp, pg_trgm, vector, plpgsql)
- Double restart → all data + schemas intact
- Session create → 201, ghost cleanup on LLM failure → working

**Lessons:**

1. **PostgreSQL SAVEPOINT is the correct isolation primitive for DDL.**
   A failed CREATE TABLE inside a transaction poisons ALL subsequent statements.
   SAVEPOINT + ROLLBACK TO SAVEPOINT isolates each DDL statement while keeping
   the outer transaction alive. This is idempotent and safe.

2. **Schema-based isolation > separate databases for co-located services.**
   Same PostgreSQL instance, same `aria_warehouse` DB, different schemas
   (aria_data, aria_engine, litellm). Benefits: single backup, single connection
   pool, cross-schema JOINs possible, simpler init scripts.

3. **`options=-csearch_path%3Dschema,public` in the URL is the PostgreSQL-native
   way to set schema per connection.** Works with Prisma, asyncpg, psycopg, and
   any driver that passes connection options. More reliable than ORM-level schema
   configuration.

4. **macOS port 5000 is reserved by ControlCenter.** Always remap containers using
   port 5000 to an alternative (5050) on macOS. Use `${ARIA_WEB_PORT:-5050}:5000`
   for configurability.

5. **Init scripts only run on first volume creation.** The PostgreSQL init-scripts
   directory (`/docker-entrypoint-initdb.d/`) executes only when the data volume
   is empty. For existing databases, use `ensure_schema()` or manual migration.

### 2026-12-18 — Review day (Sprint 12 planning)

- **Counts come from `count(*)`.** `pg_stat_user_tables.n_live_tup` on small tables
  that were never analysed was wrong by a factor of ten (17 against 184 entities,
  0 against 157 lessons, 1,401 against 902 goals).

## API and dashboard

### 2026-12-21 — Chat and actor review

- **A session owner is not every message's participant.** Preserve recorded per-message IDs through history merging and rendering; do not infer verified authority from a label.
- **Cache-hot is not durable-history acceptance.** Exercise cache loss, archive, legacy and unavailable outcomes; don't invent confidence or divergence for fields never stored.
- **Keep graph meanings explicit.** Organic KG, generated skill dependencies, measured route flow, RPG story state and execution traces are different contracts. Link by explicit provenance rather than a shared display name.
- **A running banner is not a live event feed.** Explain persistence delays honestly; reconstruct chronology only where real iteration boundaries exist. Call count alone does not demonstrate a harmful loop.
- **Check the emitted PostgreSQL lock mode.** SQLAlchemy `key_share=True` alone emits `FOR NO KEY UPDATE`; `read=True` is also needed for `FOR KEY SHARE`. Keep attachment claims separate from session updates that a turn's own tools may perform.
- **A longer cache lifetime needs truthful identity and age.** Preserve source timestamps across representations, reject stale in-flight refresh fills, and disclose cross-process staleness rather than implying distributed invalidation.
- **Test the permitted maximum in the real viewport.** Five long-named image previews overflowed a phone despite a working single-file preview. Mocked OCR proves transport, not an installed native OCR runtime.

### Sprint 1 Execution (2026-02-11)

- **API response shape changes need frontend + backend in same commit.** Changing from bare array to `{logs, total, offset, limit}` broke frontends until both sides deployed together.
- **Shared JS extraction (`aria-common.js`) eliminates template drift.** Balance/spend logic was duplicated across models.html and wallets.html with subtle differences. Centralizing into `fetchBalances()` / `fetchSpendSummary()` ensures consistency.
- **Deduplicate fetch with promise caching pattern.** Store the in-flight promise, return it for concurrent callers, expire after 30s. Reduced 3 `/litellm/spend` calls per page load to 1.
- **`console.log` in production templates leaks internal state.** Gate debug logs behind `window.ARIA_DEBUG` flag so developers can re-enable when needed.

### Sprint 3 Execution (2026-02-11)

- **Board column mapping must be canonical.** Sprint board uses 5 fixed columns (backlog, todo, doing, on_hold, done). Status-to-column mapping lives in the move endpoint, not the frontend.
- **Token-efficient endpoints save 10x context.** `sprint-summary` returns ~460 bytes vs ~5000 for `get_goals(limit=100)`. Always provide compact alternatives for Aria's cognitive loop.
- **Vanilla drag-and-drop is sufficient for Kanban.** HTML5 `draggable="true"` + `ondragstart/ondrop` events work cleanly without libraries. The `PATCH /goals/{id}/move` endpoint handles column + position + status sync atomically.
- **GraphQL pagination should default to 25, not 100.** Large default limits waste tokens and DB resources. Adding `offset: int = 0` to all resolvers enables cursor-free pagination matching REST endpoints.

### Sprint 5 Execution (2026-02-11)

- **FastAPI route order matters for parameterized paths.** `/memories/{key}` intercepted `/memories/search` because it was registered first. Always place specific-path routes BEFORE parameterized `{key}` or `{id}` routes.
- **No `/api` prefix in runtime.** Despite `root_path="/api"`, internal container requests use bare paths (`/goals`, `/memories`). The `/api` prefix is only for reverse-proxy rewriting.

### Sprint S-50→S-57 — Operation Integration (2026-02-19)

- **Routers exist ≠ Routers mounted.** `engine_chat`, `engine_agents`, `engine_agent_metrics` were fully implemented (800+ lines combined) but never added to `main.py`. Always verify new routers appear in the main app's include_router calls.
- **`configure_engine()` must be called in lifespan.** Dependency-injected routers that use module-level globals need explicit initialization during app startup. A mounted but unconfigured router returns 503 on every endpoint.

### 2026-12-13 — Recovery sprint

- **When a search returns nothing, check the response key before the index.**
  `memories` vs `results` cost about 660 work cycles.

### 2026-12-18 — Review day (Sprint 12 planning)

- **A GET is not always a read.** `/memories/search`, `/working-memory/context`,
  `/memory-cache/analytics` and `/goals/board` wrote on every call until S-181a;
  another handler may still. Read the handler before calling a route during a review.

## Models, quota and context

### Sprint v1.2 Execution (2026, historical)

- **Gateway abstraction (S-31) enables future LLM provider swaps.** GatewayInterface ABC + AriaGateway isolates vendor-specific logic.

### Sprint 1 Execution (2026-02-11)

- **Token counting formula: prefer `total_tokens || (prompt + completion)`.** Never add all three — `total_tokens` already equals `prompt + completion`. Copy-paste bugs made this 3× inflated in two locations.
- **`tool_calling: false` must be explicit in models.yaml.** Without it, the coordinator assigns tool-needing tasks to models that 404 on tool calls. Each catalog entry states whether it supports tool calling.

### Sprint S-47 — Sentiment Pipeline (2026-02-16)

- **Hardcoded model names accumulate silently.** Kimi was hardcoded at sentiment skill line 202, burning paid API credits on every call. models.yaml profiles must cover every use case — add profiles proactively.

### Session Hygiene & Model Routing (2026-02-22)

- **`routing.primary` in models.yaml is a global override, not a preference.** Setting `primary: "litellm/kimi"` means 100% of traffic goes to kimi regardless of tier_order fallback chain. Only failures trigger the fallback. Change primary to a free model to restore diversity.
- **agent_aliases in models.yaml are the source of display names.** Wire them into the chat model picker grouped by tier (local → free → paid).

### 2026-03-07 — Context Window Crash & Ghost Sessions Audit

**Context:** Production session crashed at 247,754 input tokens with Kimi
throwing `tool_call_id ":0" has no response message`.

**5 bugs found:**

1. **Partial tool-result orphan (P0 — crash cause).** `_build_context` in
   `streaming.py` lines 1376–1385: `if existing:` is truthy even when only 1
   of N tool results survive context window pruning. The assistant message is
   sent with ALL N tool_calls but only M results follow → Kimi throws `BadRequestError`.
   **Fix:** change to `if len(existing) == len(owned_ids):` and strip only the
   unmatched tool_calls when partial, instead of the all-or-nothing current logic.

2. **No token budget in `_build_context` (P0 — root enabling cause).** `streaming.py`
   limits context by MESSAGE COUNT only (`session.context_window or 50` messages).
   Verbose tool results (API responses, search dumps) can push 50 messages to 200K+
   tokens. `ContextManager.build_context()` has proper token-aware eviction but
   is never called from the streaming path. **Fix:** call `ContextManager.build_context()`
   at the end of `_build_context` as a token-ceiling pass.

3. **Token estimate is telemetry, not a guard (P0).** `iteration_input_tokens`
   is computed on line ~525 but never compared to any threshold. Aria never sees
   her own context size. **Fix:** add `_get_model_token_limits()` helper reading
   `safe_prompt_tokens` from models.yaml; inject `[CONTEXT MONITOR]` system message
   at 80% threshold; hard-abort and surface user message at 95%.

4. **`api_client.post()` missing `params=` → ghost sessions accumulate (P1).**
   `aria_skills/api_client/__init__.py` line 1169: `post(path, data=None)` has
   no `params` kwarg. `prune_stale_sessions` in `agent_manager` calls
   `self._api.post("/engine/sessions/cleanup", params={...})` → `TypeError: post()
   got an unexpected keyword argument 'params'` → caught silently → pruning NEVER
   runs → 72 ghost sessions. **Fix:** add `params: dict | None = None` to `post()`
   and forward to `_request_with_retry`.

5. **Memory compression has no auto-trigger (P1).** The `memory_compression` skill
   exists but is only called manually or via cron. Long conversations have no
   automatic compression before the token wall. **Fix:** call compression in
   `_build_context` at ~70% of model limit, replacing verbose middle messages
   with a summary stored in `aria_memories/`.

**Key patterns learned:**

- **Message count != token count.** Always enforce BOTH limits. Count-only windows
  fail catastrophically when tool results are verbose.
- **`if existing:` for partial collections means if ANY item exists.** When
  enforcing ALL items in a matching set, use `len(existing) == len(required)`.
- **`api_client.get()` has `params=` but `api_client.post()` does not.**
  This asymmetry silently killed session pruning. Always test all HTTP methods
  when adding params to an endpoint.
- **`dry_run=True` is the default on cleanup endpoints for safety.**
  If params are silently dropped, cleanup runs with `dry_run=True` default
  instead of `dry_run=False` as intended. Check Query param defaults.
- **Aria must know her own token count.** No self-awareness = no self-regulation.
  The token monitor pattern (soft warn at 80%, hard stop at 95%) should be
  standard across all long-running contexts.

### 2026-12-13 — Recovery sprint

- **A stored message is replayed forever.** Anything malformed the model emits
  once (truncated arguments, a missing field) fails every later turn. Repair at
  the single point where messages leave for the provider.
- **Model names live in `models.yaml` only.** Agents were configured with a paid
  model whose key had been removed; nothing failed loudly because ordinary turns
  use the default.

### 2026-12-18 — Review day (Sprint 12 planning)

- **Fixing one limit can worsen another.** Ending the quota cooldown at the reset
  moves exhaustion three hours earlier in the day; it ships with the budget.
- **The quota counts requests, not tokens.** A smaller prompt saves latency; only
  fewer iterations save quota. 70% of a work cycle's requests are bookkeeping.

### 2026-12-25 — A stand-in that did too much

- **Before a fallback is added, walk through every kind of failure.** A slow machine at home, meant for a used-up quota, also took over after every slow answer, and the second try at the fast model was lost without a word.
- **A setting nobody reads is worse than none.** `routing.timeout` and `routing.retries` stood in the catalog for months while the gateway used a number of its own. A new key gets its reader, and a test that changes it, in the same change.
- **Compare with the days before.** "After a timeout: who answered, how fast" for the last four days showed the cause in one query. Hours of explaining the slow machine had not.
## Sessions, schedules and memory

### Bugs & Patterns

- **Cron 6-field vs 5-field format** caused massive over-firing. Always validate cron expressions.

### Sprint S-50→S-57 — Operation Integration (2026-02-19)

- **Cron YAML→DB sync must be automatic.** Manual `scripts/migrate_cron_jobs.py` is a deployment trap. Auto-sync on startup with upsert logic (insert new, update changed, preserve runtime state) eliminates deployment drift.

### Epic E10  Prototype Integration Audit (2026-02-19)

- **Compression needs a cron, not just an endpoint.** A skill that is never invoked is the same as a skill that does not exist. For any background-processing skill, creating the cron job is part of the implementation  the endpoint alone is not enough.
- **Self-fetching endpoints simplify cron integration.** `POST /compression/auto-run` fetches its own data from the DB internally. Cron agents need zero payload knowledge  they just call the endpoint. This pattern (self-fetch + skip-if-not-needed guard) is reusable for any scheduled operation.

### Session Hygiene & Model Routing (2026-02-22)

- **Ghost sessions are created on every page load.** /chat page visit without typing creates a DB row instantly. Prune TTL of 30 days is useless for seconds-old ghosts. Fix: defer session creation to first message; add a 15-min ghost purge background task.
- **Archive endpoint is not physical archive.** `POST /archive` sets `status='archived'` (soft-delete). `EngineChatSessionArchive` only gets data from `prune_old_sessions`. Wire `archive_session` to the physical COPY+DELETE flow.
- **Cron sessions pollute chat UX.** Chat sidebar must use `?session_type=chat` to exclude cron/swarm sessions from conversation history.

### 2026-02-22 — v3 Production Audit Sprint (Roundtable with Aria as PO)

**Context:** SSH'd into production Mac Mini (`<host>`) and ran 10 live chat sessions
with Aria as PO. She responded with full acceptance criteria for each issue.

**Lessons:**

1. **Ghost sessions are created by page navigation, not just lazy creation.**
   Every /chat page load creates a DB row. Until lazy creation is implemented,
   the ghost purge loop (60-min TTL) is the mitigation.

2. **Aria's routing.primary = "litellm/kimi" in models.yaml is a global override.**
   It bypasses all tier_order logic. Other agents (analyst, devops, coder) won't fire
   until this override is removed or scoped by agent_type.

3. **"Archive" in the UI did not mean archive in the DB.**
   The POST /{id}/archive endpoint previously only set status='archived'.
   The physical copy to EngineChatSessionArchive was only done by prune_old_sessions.
   Fixed by routing the button through archive_session().

4. **TTL conflicts happen when the same concept is asked in different frames.**
   RT-01 (ghost-focused) said 1 hour. RT-05 (TTL list) said 15 minutes.
   Resolution: use the context-specific answer (RT-01 — ghost session discussion) 
   when the TTL was the primary topic.

5. **Cron sessions will always dominate session count if TTL == interactive TTL.**
   With 88/94 sessions being cron at 30-day retention, the DB is ~15x heavier than needed.
   Type-specific TTL (cron=7d, ghost=1h, interactive=30d) is the only sustainable path.

6. **SSH + Python scripts are more reliable than PowerShell one-liners for JSON payloads.**
   PS 5.1 lacks -SkipCertificateCheck. SCP the script then run via SSH.

7. **When Aria says "it's P0" in her own words, log it verbatim in the ticket.**
   The quote is the acceptance criterion — not a paraphrase.

8. **morning_checkin at 16:00 UTC = 4pm in most timezones — completely wrong.**
   Always verify cron times against user's actual timezone before deploying.
   The owner reads it in the morning; moved to 0 0 6 * * *.

### 2026-12-13 — Recovery sprint

- **A cron counter is not a log line.** `aria_engine.cron_jobs.fail_count` showed
  two-thirds of runs failing for months while every dashboard looked fine. The
  cause was one missing field (`"type": "function"` on tool calls) that only
  strict providers reject. Read the provider's error text before theorising:
  a first fix (history cleanup) was deployed on a guess and changed nothing.
- **"Success" on a scheduled job means the model answered, nothing more.** The
  weekly security scan reported success for months without reading a file. Each
  job's agent must hold the tools the job names, and a test now checks it.

## Agents, prompts and guardrails

### 2026-12-13 — Recovery sprint

- **What the prompt teaches is what the model does.** Documents showed a
  non-callable shorthand and a status (`in_progress`) no goal has; Aria wrote
  calls as text and created a new goal every cycle. Name the exact tool and argument.
- **Guardrails assume one path.** The consent gate was sound and still bypassable
  three ways (arguments, `../` in ids, sandbox to socket proxy). Review the
  network map and the generic client, not only the gate.
- **Isolation is not all-or-nothing.** Cutting the sandbox off the network also
  cut its internet, which the owner had asked for. A filtering egress proxy
  (public addresses only) and an allowlist for the browser kept both the use
  and the boundary. Ask what a capability is used for before removing it.
- **"Stop advertising it" is only right when nothing should exist.** The proposal
  tool had a working endpoint and a dashboard page; the fix was to register it,
  not to tell Aria to write files nobody reads. Before removing a tool name from
  the documents, check whether an API route and a UI already serve it.
- **The agent that reads strangers holds nothing else.** The publisher has only
  the public-channel tools, so text from the internet cannot reach goals, memory
  or the sandbox. The price is that it knows nothing, so it must never write
  answers itself: the first test produced three empty corporate replies.
- **Bound every delegated run in code.** The first real delegation ran eight
  minutes and filed three duplicate proposals while the orchestrator timed out.
  A prompt limit is not a limit; the engine's loop bound is.

## External services

### 2026-12-25 — Hands in the browser

- **The interception of a browser does not see everything.** `Fetch.enable` on the
  browser session catches pages, redirects, new windows, frames and workers. A test
  page still reached a closed address by WebSocket, by WebRTC and by the empty
  connection Chrome opens ahead of a navigation. A proxy script (`route.py`) closes
  all three, except for the browser's own machine, which Chrome never asks it about:
  that needs a resolver rule. Prove such a limit with a listener that writes down
  each connection.
- **A new window answers some commands only when it runs.** Waiting for each answer
  before `Runtime.runIfWaitingForDebugger` blocks for good: send them in one go.

### 2026-12-13 — Recovery sprint

- **A record is not a publication.** For nine months rows labelled `moltbook` were
  written to Aria's own database and logged as published. The API now refuses the
  label without the id the platform returned. When an agent reports an outside
  action, the proof is the outside system's answer, checked from outside.
- **Read the whole response of an external API.** Moltbook had been returning a
  verification question since March; the skill parsed it badly and said nothing.
  "Post created" with `verification_status: pending` is not a post.
- **Read the provider's current onboarding page before building against its API.**
  The first X skill signed requests with OAuth 1.0a, verified against X's own
  example, and was useless: X no longer issues those keys to new apps. The price
  list had been checked; the access rules had not.
- **Try the one real call before building the feature around it.** A daily
  "join one conversation" step was designed, priced and tested with doubles; the
  first live reply was refused, because X lets an API account answer only posts
  that mention it. One manual call would have shown it before any code.

## Testing

### Sprint 5 Execution (2026-02-11)

- **Integration tests must match actual API response shapes.** Don't guess — read the router to find exact payload format (`{key, value}` not `{content}`), response keys (`{created: true, id}` not the full object), and route prefixes (`/knowledge-graph/` not `/knowledge/`).
- **Embedding-dependent endpoints should accept 502 in tests.** When the embedding model isn't configured in LiteLLM, semantic endpoints return 502. Tests should `assert status in (200, 502)` rather than hard-failing.

### Sprint Final Review (2026-02-12)

- **Host Python and container Python can diverge hard.** Validate in-container paths (`/app`) before treating host interpreter mismatches as code failures.
- **`configure_python_environment` may return a stale venv path if the venv is missing.** Confirm executable exists before running test commands.

### Epic E10  Prototype Integration Audit (2026-02-19)

- **Import-test pattern for skill verification.** `mcp_pylance_mcp_s_pylanceRunCodeSnippet` with a simple import plus print (no emoji, no unicode) is the fastest way to confirm all exports resolve correctly. Emoji in print strings cause codec errors in some terminals.

### Test & CI Coverage (2026-02-20)

- **Route inventory must be automated.** Generate an endpoint-to-test audit from router decorators + test client calls and publish it in `docs/TEST_COVERAGE_AUDIT.md` to prevent blind spots.
- **Environment-dependent integrations should skip, not fail.** Endpoints guarded by missing keys/services (LLM, embeddings, admin token, external APIs) should assert expected statuses and `pytest.skip` when unavailable.
- **Security middleware can block realistic payloads.** For cron and similar endpoints, treat explicit security-filter responses as valid environment behavior and skip those paths in integration tests.
- **Vector endpoints require exact dimensions.** `search-by-vector` must use the model’s actual embedding size (768 here), otherwise tests induce avoidable 500s.
- **CI needs two lanes.** Keep a baseline lane for deterministic runs and an optional external-integration lane wired to secrets (`ARIA_TEST_API_URL`, etc.) so skipped paths can be exercised in managed environments.

### 2026-12-13 — Recovery sprint

- **Tests must not see production config.** `src/api/config.py` loads
  `stacks/brain/.env` when `DATABASE_URL` is unset; `tests/conftest.py` now sets a
  dummy one.
- **A test double must refuse what the real API refuses.** The X budget ledger was
  never saved in production: the memory API accepts text only, the mock accepted a
  dict, and the skill ignored the failed save. Spending controls must fail closed,
  and their first real call must be read back, not assumed.

### 2026-12-18 — Review day (Sprint 12 planning)

- **A unit test that passes on the host can break the nightly job.** `aria-engine`
  mounts `tests/` and the `aria_*` packages, not `stacks/`. A test that loaded a
  file from `stacks/` stopped collection, and the nightly job ran zero tests for
  four nights. After adding a test file, run the nightly command once in the
  container: `docker exec -w /app aria-engine python -m pytest tests/unit --tb=short`.
- **pytest on the whole `tests/` directory reaches the live API on this host.**
  Name the paths: the host suite is stated once, in `CONTRIBUTING.md` (Running Tests).

## Operating the host

### General

- Do not use SSH or remote commands unless explicitly requested; prefer local scripts that the user can run on the server.

### Architecture

- **Container mounts matter.** Verify docker-compose volumes mount aria_memories as rw before assuming file writes work.

### Sprint Final Review (2026-02-12)

- **Operational scripts need writable artifact targets.** Keep logs, state, backups, and alerts under `aria_memories/` to preserve write-boundary constraints.
- **Deployment verification should include both API and web probes.** Checking container status alone misses route regressions.

### Epic E10  Prototype Integration Audit (2026-02-19)

- **Docker compose is part of every code change.** New features touching env vars, volume mounts, container paths, or inter-service communication MUST update `docker-compose.yml`, `.env.example`, and `deploy_production.sh` in the same commit. Forgetting these causes "works locally, fails in Docker" bugs.
- **Container mount paths ≠ app paths.** `aria_mind/` is mounted at `/aria_mind` in the API container, NOT `/app/aria_mind`. Always verify volume mounts in compose before hardcoding paths in Python.
- **Env var naming collisions across containers.** `API_BASE_URL` meant `/api` (routing prefix) in `aria-api`/`aria-web` but `http://aria-api:8000` (full URL) in `aria-engine`. Use distinct env var names per purpose: `ENGINE_API_BASE_URL` for the engine's API client URL.
- **`depends_on` prevents race conditions.** `aria-engine` POSTs to `aria-api` for heartbeats but didn't depend on it. Add `condition: service_healthy` so the engine only starts after the API is ready.

### 2026-12-13 — Recovery sprint

- A successful local dump is not NAS delivery. Check launchd's own result,
  remote hashes, unmount and a disposable offline restore separately.
- The daily job covers databases, not the ignored memory tree or Git history.
  Keep those snapshots separate. Never promote a generated deployment script
  whose health checks are constants, or infer a failed index from one search.
- **Saving is deploying.** Source is bind-mounted; an OOM restart at any moment
  loads whatever is on disk. Keep every save importable; deploy with
  `docker restart`, never a bare `docker compose up -d`.
- **No test containers beside production.** The Docker VM has 2 GiB;
  `docker compose run` got `aria-api` OOM-killed. Use the host venv.
- **Restarting `aria-engine` resets interval timers.** Three restarts in a row
  meant no work cycle for 37 minutes; an API restart at 05:03 UTC failed the
  weekly memory consolidation. Batch restarts and check the cron schedule first.
- **Look for a second runtime.** The OpenClaw gateway ran beside Aria for months,
  firing a heartbeat every minute. `launchctl list` and `crontab -l` belong in
  every host review.
- **Do not restart the API while a job shows as running.** I waited, the status
  did not clear, and I restarted anyway: that work cycle was lost.

### 25 December 2026: a key that expired, a backup that did not run

- **A path in the environment is not a mount.** `aria-api` had `ARIA_INSTANCE_PATH=/instance` and no such folder, and a page of the
  documentation said it had. Reading a missing report as "none yet" hid it. Look with `docker inspect` before building on a mount.
- **A block that ends by itself is not the end of its cause.** A refused key was held back for an hour at a time; after the hour nothing said
  "refused" any more. What the owner has to repair is kept until it is seen to work again.
- **bash 3.2 ends with 0 after an unset variable when there is an EXIT trap.** A trap that is only meant to report has to keep the failure.

## Planning, reviews and sub-agents

### Sprint Planning (v1.2 — 2026-02-10, historical)

- **Read EVERYTHING before acting.** Full codebase read (200+ files) via parallel subagents is the fastest way. Never plan from summary alone.
- **Parallel subagents work well** for codebase ingestion. 6 subagents reading different directories simultaneously gives full context in minutes.
- **Filename consistency matters.** When a master index references ticket filenames, verify the actual filenames on disk match. Found 5 mismatches in first pass.
- **Dependencies between tickets must be explicit.** If S-17 reads fields that S-16 creates, that's a dependency — write it on the ticket header. Found 8 undocumented dependencies in first cross-review.
- **Watch for ticket overlaps.** S-10/S-11 (both touching DB credentials) and S-13/S-15 (both touching six_hour_review) had overlapping scope. Add cross-reference notes defining ownership boundaries.
- **Epic priority ≠ ticket priority.** An E2 (P0) epic can contain P2 tickets. Note this in sprint overview to avoid confusion during execution.
- **Verification sections are mandatory.** 20/35 tickets were created without explicit verification steps. Every ticket needs testable commands.
- **PO/Scrum prompt lives in prompts/.** Reusable sprint prompt template at `prompts/PO_SCRUM_SPRINT.md` — copy-paste to start any sprint session.

### Sprint v1.2 Execution (2026, historical)

- **Swarm execution works.** 44 tickets across 9 epics completed autonomously via parallel subagent dispatch. Tickets grouped into dependency waves avoid blocking.
- **Frontend tickets are independent once routes exist.** S-39/S-40/S-41 ran in parallel with zero conflicts because they touch separate templates and routes.
- **AA+ ticket format with Constraints table is essential.** Tickets without explicit constraint evaluation led to architecture violations in v1.1. The full template (Problem, Root Cause, Fix, Constraints, Dependencies, Verification, Prompt) is now the standard.

### Sprint S-50→S-57 — Operation Integration (2026-02-19)

- **Swarm execution with dependency waves works.** 8 tickets executed in 4 waves (parallel within wave, sequential between waves). S-52/S-53 combined since both touched main.py. Total: ~10 min wall-clock for 34 points.
- **Subagent also resolved S-51 inside S-50.** When a subagent sees adjacent work (fixing s42 chain while creating baseline), let it do both — saves a round trip.

### Epic E10  Prototype Integration Audit (2026-02-19)

- **Subagent file-existence audits can return false negatives.** Subagent reported `aria_skills/sentiment_analysis/` as missing  it existed with 962 lines. Always confirm with `read_file` or `grep_search` before creating a replacement file.
- **Real gaps are often operational, not architectural.** All 6 prototype skills were already implemented in production. The only true gap was that memory compression was never triggered (no cron job). Check the runtime path (cron/event/API call) before auditing the code.
- **"Stopped as over-engineered" in sprint notes does not mean not shipped.** The 2026-02-16 sprint note said `embedding_memory.py` and `pattern_recognition.py` were stopped  both ended up implemented anyway. Sprint decisions evolve; read the code, not only the docs.
- **Prototype folder should be archived, not deleted.** `aria_mind/prototypes/` contains design rationale and trade-off notes. Move to `aria_souvenirs/` to preserve the research lineage.

### Session Hygiene & Model Routing (2026-02-22)

- **Daily souvenir roundtables are effective PO/SM rituals.** 10 focused 5-min sessions produce actionable AA+ tickets faster than long planning ceremonies. Document in `aria_souvenirs/aria_vX_DDMMYY/roundtable/`.

### 2026-02-24 — Full Project Audit (P0 Comprehensive Review)

**Context:** Zero'd the entire project — SSH'd to production, read 21 work cycles +
19 memory/work files, dispatched 4 parallel subagents to audit Docker, APIs, Skills, Docs.
Created aria_souvenirs/aria_v3_240226 with 8 reports + 17 sprint ticket files (55 tickets).

**Key Findings:**

1. **ZERO authentication on 226 API endpoints.** No middleware, no API keys, no JWT.
   Anyone on the network can read/write/delete any resource. This is the single biggest
   security hole in the entire project.

2. **Docker socket mounted into aria-sandbox.** `/var/run/docker.sock:/var/run/docker.sock`
   gives the sandbox container full Docker daemon control — escape to host in one command.
   Combined with root containers and no read-only filesystems, this is a container escape
   waiting to happen.

3. **11 skills access private `_client` on ApiClientSkill.** The underscore convention
   means internal-only, but skills bypass public methods and call `_client.get/post`
   directly. This defeats the abstraction layer and couples skills to raw HTTP.

4. **14 ghost files in STRUCTURE.md.** Files referenced in documentation that don't exist
   on disk. 50+ code modules have zero documentation. 10 contradictions between documents.

5. **28 of 40 active skills have zero tests.** Only health, api_client, and a few others
   have any test coverage. No integration tests cross layer boundaries.

**Lessons:**

1. **Production Aria is stable but under-monitored.** 21 work cycles, 0 crashes, 49 active
   sessions, $38.92 spend. But no alerting, no SLA metrics, no automated health dashboards.
   Stability ≠ observability.

2. **Parallel subagent audits are the fastest way to review a large project.**
   4 subagents (Docker, API, Skills, Docs) running in parallel covered 14 services,
   226 endpoints, 42 skills, and 27 docs in minutes. Each subagent had a focused scope
   and returned structured findings.

3. **AA+ ticket format scales to 55 tickets.** Constraints table + dependencies +
   verification commands + Claude-ready prompts work at scale. Grouped into 5 sprints
   (Security → Architecture → Docs → Testing → Operations) with explicit dependency chains.

4. **Cross-layer violations cluster around api_client.** The skill that exists to abstract
   HTTP calls (api_client) is itself the most-bypassed component. 25+ public methods
   need to be added before the 11 bypassing skills can be fixed.

5. **Sprint ticket files should be grouped by theme, not 1:1.** For 55 tickets,
   individual files per ticket creates too many files. Combine related tickets into
   themed files (e.g., S-107-108-109 for network exposure, S-150-159 for testing).
   Keep individual files only for complex standalone tickets.

### 2026-12-13 — Recovery sprint

- **Parallel sub-agents need file ownership and a no-`git checkout` rule.** One
  reverted `DEPLOYMENT.md` anyway; diff the tree against expectations before commit.

### 2026-12-18 — Review day (Sprint 12 planning)

- **Read the code that records a metric before quoting it.** `latency_ms` is the
  time since the turn began, not the duration of a call (119.8 s recorded against
  17.1 s real).
- **Loading pages is load.** About a hundred dashboard page loads moved `aria-api`
  from 70% to 84% of its memory limit. Reviews of the UI use existing screenshots
  or a small, paced set of loads.
- **Sub-agents that review production are read-only by construction, not by
  promise.** Database sessions were forced read-only with a statement timeout;
  each reviewer wrote one named file; none was allowed to restart, build or
  call a model. Two rules were added during the day and sent to the running
  reviewers, who revised their reports.

### 19 December 2026: sprints 13 and 14, and the owner's day on the live pages

- **A skipped test is not a passed test.** Every browser test of the dashboard was
  skipped for weeks, by every agent and by the lead's own suite, because the web
  test environment had no browser driver. The first run with it found a real
  defect. The suite's summary line must be read for skips, not only for failures.
- **Generated pages are regenerated last.** A line added by hand to
  `aria_mind/CHANGES.md` after the generator ran made CI fail on the next push.
  The order is: every hand edit, then the generators, then the suite, then the tag.
- **A test reads the clock when it runs.** A constant `NOW` set at import was
  compared with a time computed minutes later; it passed in short runs and failed
  in CI's single long process.
- **A backfill that runs at every start is a writer.** `startup_skill_backfill`
  copied each activity into the table of tool calls, with no agent, at each start
  of the API: 5,438 rows since September, a phantom node on the diagram and
  inflated skill figures. Bound such code to the period it was written for.
- **Open the live pages with the real data.** Three pages were wider than the
  screen because of one long unbroken text each (Home on a phone by 8,248 px).
  No stub had such a text. Twenty pages at two widths took two minutes and one
  script; do it before saying a page is done.
- **A figure is read from what is stored and current.** "Last activity" came from
  a field of the agent pool that nothing updates, on two pages.
- **Parallel packages need named files, and a merged test file needs reading.**
  Nine packages ran at once with three small conflicts, all in the one test file
  every menu change touches; the merge kept both sides and broke it each time.
- **No heavy container on the production host.** Reproducing CI in a Linux
  container ran out of memory twice next to the running services. Stop there.
- **Never wait on a question while lanes run.** One question to the owner held
  every lane for eight hours overnight. State the default and go on.
- **What the owner sees outranks what the plan says.** Most of the day's work came
  from her screenshots of pages the plan called finished.
- **The local test environment runs CI's versions.** CI installs the newest pytest on
  every run; the lead's environments were one release behind, where a fixture's undone
  patch left the `db` stand-in intact. On pytest 9.2 it deleted a name from the stand-in
  and 17 later tests failed, in CI only, for two pushes. Upgrade the test tools before a
  push, and read the failed job's log itself (the GitHub tool returns it) instead of
  reasoning from a screenshot of its last lines.
- **A stand-in that answers every name must keep doing so.** A `MagicMock` remembers a
  deleted attribute for ever; a stub module shared by a whole test process needs a
  `__delattr__` that forgets instead.
