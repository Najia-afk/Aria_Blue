# Council round 1 — Data architecture seat (2026-12-18)

**Position.**
1. The stores work; the model around them is thin: 44 tables carry 11 foreign keys, 0 check constraints and 0 triggers, and the links that matter (session, agent, goal, run) are strings or JSON keys [Q8, Q9, Q38].
2. Schema discipline comes first, in two sizes: a lock timeout and a visible failure in `ensure_schema()` before any wave-1 restart that carries DDL; a version table with ordered steps (hand-rolled, no new dependency) before the ticket module, the duplicate removal, the unique index and provenance.
3. One `runs` table must serve tickets, scheduled jobs, delegations, cost and telemetry. Without it the ticket module adds a fifth partial record of "who ran what".
4. Seven written tickets need a condition before merge (S-146, S-151, S-152, S-153, S-158, S-166, S-167); two board designs must change (the prompt de-duplication of S-178, S-154 on pgvector 0.8.2). Nothing is rejected. After the owner's decisions D-11 and D-0 no verdict here withdraws a tool or adds a refusal; the last section says how each was restated.
5. Every catalog table becomes an always-overwritten projection of its file, and one retention list covers every table and is enforced by a test.
6. Secrets: the goal is right. From this seat the first step is an encrypted backup set that contains the secrets and a restore drill that repeats, before any change in how containers receive secrets.

**Method.** Read-only. Code was read at the cited lines. The database was read through the mandated wrapper, one SELECT or EXPLAIN per call; the two archive tables only with a `created_at` filter of four days. No HTTP request to the API or the dashboard, no model call, no write except this file. Also used: `docker inspect`, `docker logs aria-api` filtered to the schema-bootstrap lines, `docker system df -v`, `ls -l` of the newest backup run and of `stacks/brain/secrets/` (one file name, mode and size; no content), `ollama show` for the metadata of the embedding model, a static AST scan of `src/api/routers`, and a stand-alone import of `src/api/db/models.py` (no bytecode written, `.env` not loaded). No personal content was read into this report: figures are counts, sizes and hashes. Round 1 was written without reading another seat's report.

**Queries (short form).**
- [Q1] `version()`, `pg_extension`, `pg_database_size`: PostgreSQL 17.9, vector 0.8.2, pg_trgm 1.6, 2,023 MB. [Q2] `pg_settings` for 47 names: defaults except `shared_buffers` 128 MB, `max_connections` 100, `max_wal_size` 1 GB; `lock_timeout` 0, `idle_in_transaction_session_timeout` 0, `maintenance_work_mem` 64 MB, `effective_cache_size` 4 GB, `jit` on, `data_checksums` off, `log_lock_waits` off.
- [Q3] `pg_stat_user_tables` joined with `pg_class`: sizes, counters, last analyse and vacuum. [Q4] `pg_class` grouped by schema and kind. [Q5] `count(*)`, first and last date per table, 42 tables in two `UNION ALL` statements (archives excluded).
- [Q6] `pg_stat_user_indexes` joined with `pg_index`: size, scans, unique, valid. [Q7] its totals. [Q16] the same per table. [Q44] exact duplicates by table, columns, operator class and predicate.
- [Q8] `pg_constraint` for foreign keys and checks. [Q9] constraint and trigger counts per schema. [Q10] `pg_attribute` for columns of type `vector`. [Q11] large tables of `litellm` and `public`. [Q12] `pg_stat_database`. [Q36] `pg_roles`.
- [Q13] ORM against live: metadata of `models.py` compared with `pg_attribute` and `pg_indexes`. [Q14] `docker inspect aria-db`. [Q41] timestamps of the bootstrap lines in `docker logs -t aria-api`. [Q43] `docker system df -v`. [Q40] `ls -l` of the newest backup run. [Q42] `ollama show nomic-embed-text`.
- [Q15] `SELECT created_at … ORDER BY created_at DESC OFFSET n_tup_ins` on three tables. [Q17] `seq_scan`, `seq_tup_read`. [Q18] `model_usage` by model and provider. [Q19] rows per day over 7 days for 12 stores.
- [Q20] archive messages of 4 days: rows and bytes by role. [Q21] archive sessions of 4 days: `count(DISTINCT md5(system_prompt))`. [Q22] the same on `left()` and `right()` slices per agent. [Q37] tool rows of 4 days: distinct `md5(content)`, bytes above 20,000.
- [Q23] `semantic_memories`: duplicates by `(source, md5(content))`, NULL sources, metadata keys. [Q24] suite residue and `api_key_rotations` by service. [Q25] `llm_models`: class and length of `litellm_api_key` through a `CASE` (no value selected). [Q26] `count(*)` of the proxy's model, key and config tables; date range of its spend log.
- [Q27] goal shape: id pattern, NULL counts, lengths. [Q28] status, priority and proposal distributions. [Q29] `agent_state`: `app_managed`, `metadata->>'isolated'`.
- [Q30] `current_setting('hnsw.…')`. [Q31] `EXPLAIN` of a filtered vector query. [Q32] `EXPLAIN` of the md5 lookup. [Q33] `TimeZone` source, collation, column type census.
- [Q34] `heartbeat_log` by job name and status, 7 days. [Q35] live sessions by metadata keys. [Q38] non-NULL counts of declared and string links. [Q39] AST scan: GET handlers that contain `db.add`, `commit` or a writing helper.
- [Q45] `skill_invocations` by tool family: calls of all time, 30 days, 7 days, last call. [Q46] scan of the 46 `aria_skills/*/skill.json` manifests (316 tools) by tool name.

**Pages read on 2026-12-18.**
- [U1] pgvector README, https://github.com/pgvector/pgvector (raw `master/README.md`). [U2] its `CHANGELOG.md`.
- PostgreSQL 17: [U3] https://www.postgresql.org/docs/17/sql-createindex.html, [U4] `/sql-altertable.html`, [U5] `/runtime-config-custom.html`, [U6] `/runtime-config-client.html`, [U8] `/app-pgdump.html`, [U9] `/sql-select.html`, [U10] `/routine-vacuuming.html`, [U11] `/pgtrgm.html`. [U7] https://www.postgresql.org/support/versioning/ (17.12 is the current minor; 19.0 was released 2026-11-19).
- [U12] https://docs.sqlalchemy.org/en/20/core/selectable.html. [U13] https://pypi.org/pypi/alembic/json, https://alembic.sqlalchemy.org/en/latest/changelog.html and `/api/runtime.html`. [U14] PyPI JSON for sqlalchemy (2.1.10), psycopg (3.3.10, LGPL-3.0-only), asyncpg (0.32.0, Apache-2.0).
- [U15] https://docs.litellm.ai/docs/proxy/spend_logs_deletion, `/docs/proxy/config_settings`, `/docs/secret`. [U16] age README, https://github.com/FiloSottile/age. [U17] https://huggingface.co/nomic-ai/nomic-embed-text-v1.5 and `docs/api.md` of github.com/ollama/ollama.

## The data model today, in one picture

| Domain | Tables (rows by `count(*)` [Q5], sizes [Q3]) | Declared foreign keys [Q8] | Links that are strings or JSON keys [Q35, Q38] |
|---|---|---|---|
| Conversation | `aria_engine.chat_sessions` 93, `chat_messages` 1,816; `chat_sessions_archive` about 9,500 (327 MB) and `chat_messages_archive` about 237,000 (830 MB), both planner figures because the archives were not counted; `aria_data.session_messages` 50,287 (65 MB), `sentiment_events` 50,287 (62 MB), `agent_sessions` 14,370 (last row 2026-03-07) | messages → sessions, live and archive (CASCADE); `sentiment_events` → `session_messages` (CASCADE); `session_messages`, `sentiment_events`, `model_usage` → `agent_sessions` (SET NULL), set on 140, 182 and 0 rows | `session_messages.external_session_id` on 50,297 rows and `metadata.engine_msg_id` on 46,435 point at engine rows; `agent_id` on every table; cron sessions carry `metadata.cron_job_id`, delegated sessions `metadata.parent_id` and `task`; no session carries a goal id |
| Memory | `memories` 241, `working_memory` 346, `semantic_memories` 37,527 (246 MB), `thoughts` 5,233, `knowledge_entities` 184, `knowledge_relations` 118, `skill_graph_*` 361 and 376, `lessons_learned` 157 (last 2026-02-24), `knowledge_query_log` 1,596 | relations → entities, in both graphs | `semantic_memories.metadata.original_id` on 28,325 rows, `original_session_id` on 3,927, `file_path` for souvenirs; goal ids inside key names of `memories` and `working_memory` |
| Work | `goals` 902, `improvement_proposals` 51, `hourly_goals` 34 (last 2026-02-25), `pending_complex_tasks` 0, `activity_log` 18,231, `cron_jobs` 21, and the work-cycle files | none | `activity_log.details.goal_id` on 5,466 rows; `heartbeat_log.job_name`; `goals.assigned_to` set on 0 rows [Q27]; `improvement_proposals.reviewed_by` is text sent by the client (`src/api/routers/proposals.py:114`) |
| Telemetry | `model_usage` 184,953, `skill_invocations` 193,047, `heartbeat_log` 25,526, `cache_metric_snapshots` 180, `security_events` 13, `rate_limit_windows` 35,309, `circuit_breaker_state` 1; `litellm."LiteLLM_SpendLogs"` about 124,500 (289 MB) [Q11] | none in use | `skill_invocations.agent_id` on 117,711 rows; nothing links a usage row to a session, a job or a goal |
| Social | `social_posts` 524, `website_sources` 5 | `reply_to` → `post_id` | draft or published is encoded in the `platform` value; `visibility` is `public` on all 524 rows |
| Catalog projections and engine state | `llm_models` 6, `agent_state` 12, `cron_jobs` 21, `focus_profiles` 8, `skill_status` 44 (last 2026-03-12), `schedule_tick` 1, `rate_limits` 13, `api_key_rotations` 13; empty: `config`, `agent_tools`, `scheduled_jobs` | none | `agent_state.model`, `cron_jobs.model`, `focus_profiles.model_override` → model id; `agent_state.parent_agent_id`, `current_session_id` |

Outside the ORM, in the same database: schema `litellm` (47 tables, 270 MB) and schema `public` with 5 tables (`schedules`, `jobs`, `tasks`, `job_results`, `metadata`) that received no insert since the counters began [Q4, Q11].

Duplicated concepts:
- **Message text.** Full text twice: the engine message tables and `session_messages`, copied every minute (`src/api/sentiment_autoscorer.py:264-330`). Partial copies: a snippet in each `sentiment_events` row (review 4, row 8), session excerpts in `semantic_memories` (`src/api/routers/analysis.py:686-705`), and the first 500 characters of each productive cron answer in `thoughts` (`aria_engine/scheduler.py:818`), which seeding copies again into `semantic_memories` (`analysis.py:495-510`).
- **Work items.** `goals`, `improvement_proposals`, `pending_complex_tasks`, `hourly_goals`: four tables with no key between them.
- **Sessions.** `aria_engine.chat_sessions` is live. `aria_data.agent_sessions` stopped on 2026-03-07 and is still the target of three foreign keys (`src/api/db/models.py:535, :564, :608`).
- **Runs.** No table holds one row per run. The pieces: `heartbeat_log` rows with job name, status and duration (652 "Work Cycle" rows in 7 days [Q34]); `cron_jobs.last_*` (latest run only); the session row (tokens); `model_usage` (no session on any of 184,953 rows [Q18]); `skill_invocations` (agent, no session).
- **Model calls.** `aria_data.model_usage` and `litellm."LiteLLM_SpendLogs"` both log calls. The spend log holds 9,107 rows for the last 7 days; its oldest row dates from 2026-03-01 and no delete was counted since the counters began [Q26, Q11].
- **Who wrote a row.** Six spellings: `agent_id`, `assigned_to`, `reviewed_by`, `details.done_by`, `security_events.user_id` (filled with an agent id, review 4) and, after S-152, `metadata.author_agent`.

Drift between ORM, init SQL and the live schema [Q13]:
- Tables: ORM 44, live 44, init SQL 43 (`cache_metric_snapshots`, `models.py:817`, is not in `stacks/brain/init-scripts/`). Columns: 485 on both sides.
- 2 type differences: `chat_messages.embedding` and `chat_messages_archive.embedding` are `vector(1536)` live [Q10] and `Vector(768)` in the ORM (`models.py:918, :995`) and in init SQL (`02-aria-engine.sql:53, :334`). No archived message of the last four days has a value [Q20].
- 9 nullability differences: six on `cache_metric_snapshots`, `heartbeat_log.details`, and `app_managed` on both catalog tables.
- Indexes: 160 names in the ORM, all present; 223 live. Of the other 63, 55 belong to primary keys and unique constraints. 8 come from other paths: three hand-written statements in `src/api/db/session.py:206-235`, and five that exist only in init SQL (`01-aria-data.sql:118, :157-158`; `02-aria-engine.sql:58, :63`). One of the five is the partial unique index on `(session_id, client_message_id)` that `aria_engine/streaming.py:632` relies on to recognise a repeated user message. `models.py:527-528` declares two indexes from a text expression only; they belong to no table object, so `ensure_schema()` never issues them.
- Correction to review 1, finding 16: `idx_session_messages_embedding_hnsw` and `idx_archive_messages_embedding_hnsw` are defined in `src/api/db/session.py:206-220`.
- Statistics: the table counters began on about 2026-11-16 [Q15], and 21 of 44 tables have no automatic analyse since [Q3]. That is why `n_live_tup` showed 17 entities where 184 exist. "Never scanned" for an index therefore means 32 days.

## Ticket review

| ID | Verdict | One line from the data seat |
|---|---|---|
| **Track 0** | | |
| S-143 | — | Test collection only. |
| **Track 1** | | |
| S-144 | APPROVE | Marker-based refusal is the right rule; the suite's old rows stay and go into the audited delete of S-154; say how a rehearsal stack runs the suite with writes allowed. |
| S-145 | APPROVE | `SET LOCAL` is correct with the request session; log short results; retry once as an exact scan on a database error (changelog 1.0.0 [U2]). |
| S-146 | CONDITIONS | Decide the table together with S-147 (one quota state, not two stores); write the retention rule "one row per quota key"; UTC day computed explicitly. |
| S-147 | CONDITIONS | The allowance is a balance per class computed from per-attempt usage rows (S-166) and shown to her; two protected reserves; no second stored count and no cap per turn (D-0). |
| S-148 | CONDITIONS | The login must yield an operator id that the API stores as the actor of decisions, ticket events and rotation rows; today `reviewed_by` is client text. |
| S-149 | CONDITIONS | A file that leaves git must stay in the nightly set: `aria_memories` is in the tar (`scripts/aria_backup.sh:164`), `aria_souvenirs` and uncommitted files are not. |
| S-150 | — | No storage. |
| S-151 | CONDITIONS | The `isolated` flag must survive `app_managed` and `PUT /agents/db/{id}` (section "The written tickets"). |
| S-152 | CONDITIONS | The header reader lives in `deps.py` and is the one S-220 extends; S-175 adopts the key `author_agent`; publish-once is not atomic (D-5). |
| S-216 | APPROVE | One-line sort fix (`src/api/routers/goals.py:131`); do it before the migration, it decides which goals are worked. |
| S-203 | — | Removing GraphQL also removes an ungated write path to goals. |
| S-243 | — | No storage. |
| S-181 | CHANGE | 11 GET handlers write, not 4 [Q39]; split the code part (now) from index and column drops (after S-207); no `onupdate` on `working_memory.updated_at`. |
| **Track 2** | | |
| S-220 | CONDITIONS | One header and one reader (the one of S-152); identity stored in typed columns (agent, session, run), not in JSON; one name for "who wrote this row". |
| S-221 | CHANGE | `runs` is one table for tickets, jobs and delegations; sprint as a table; `T-` ids plus `legacy_ref`; her goal and sprint tools stay as adapters onto the one store (D-0); needs S-207 first. |
| S-222 | CONDITIONS | Two marks per criterion, neither overwriting the other: met according to Aria, and the result of a check; a contradiction is an event for her and the operator, not a refusal (D-0); revisions kept as events. |
| S-223 | — | Reads `allowed` and events; lists page by event sequence. |
| S-224 | CONDITIONS | Status mapping in section 6; `reviewed_by` labelled "identity not verified"; the 7 proposals with code stay readable in the old table. |
| S-225 | CONDITIONS | No schema is withdrawn (D-0): old tools stay loadable and write through adapters; an identical repeated call returns the first answer (D-5); a long text is kept in full by reference. |
| S-226 | CONDITIONS | The dispatcher starts only what she or the operator queued, in her order (D-0); the claim is a compare-and-set update with its event; one open run per ticket by a partial unique index. |
| S-227 | CHANGE | Not "runs linked to sessions": `run_id` on `model_usage` and `skill_invocations`, the dead key to `agent_sessions` dropped; sums come from run rows that outlive transcripts. |
| S-228 | CONDITIONS | The bundle is part of the encrypted set and is checked with `git bundle verify` in the restore drill. |
| S-229 | CONDITIONS | A table goes only when no loadable tool reads or writes it, or an adapter replaced it, and her usage shows no call for the agreed window or she says so (D-0); then an operator step after one export. |
| S-230 | — | Reports read daily roll-ups, not raw scans. |
| S-231 | DEFER | A forge with its own database is one more store to back up and restore; only after tickets are stable. |
| S-157 | — | Absorbed; the 11 copies of the goal pointer are deleted in the same audited step. |
| S-168 | — | Absorbed. |
| S-173 | — | Absorbed. |
| S-174 | — | Absorbed. |
| **Track 3** | | |
| S-153 | CONDITIONS | Index at start is acceptable (about 1 MB, under a second) once the lock timeout exists; the unique-index follow-up becomes a ticket; the old argument is accepted and answered, and a repeat raises a counter on the kept row (D-0). |
| S-158 | CONDITIONS | Delete predicate is correct; the purge must not shrink the newest checkpoint she can restore (D-11): skip rows that carry its id, or store checkpoints as snapshots; first run after a NAS-verified dump. |
| S-165 | CONDITIONS | Expected results named by content key or file anchor, not by row id; include filtered probes and an exact-against-index comparison; stored as rows. |
| S-154 | CHANGE | Frozen victim list, audit export, batches; the kept row carries the count of merged copies and she gets a notice; on pgvector 0.8.2 rebuild the HNSW index around the delete, or run after S-209; restore drill first. |
| S-155 | CONDITIONS | Typed columns; recall follows `superseded_by` and returns the current row with a note, the old row stays readable on demand; she can mark and contest with evidence (D-0); after S-154. |
| S-156 | CONDITIONS | Recall log holds ids and the message id, no query text; what a policy no longer injects stays reachable by a tool and is counted for her (D-0); deleted with its session. |
| S-159 | CONDITIONS | Key (source, file path, chunk number); chunk text starts with file and heading; whole-file hash for re-ingest; chunk under 2,048 tokens [Q42]. |
| S-160 | APPROVE | Contract tests are the missing guard between response keys and readers; `result_count` is a nullable column added by a step. |
| S-161 | CONDITIONS | Provenance required (agent, session, run); retract means supersede; idempotency key. |
| S-162 | APPROVE | Stop the template rows once the derived lesson rows of D-11 exist; none of the 627 template lessons surfaced in review 2's lesson query, so nothing she reads disappears. |
| S-163 | CONDITIONS | The structured record needs columns or a validated metadata schema; labels without payload are not seeded. |
| S-164 | CONDITIONS | Typed `embedding_space` on every vector row; start-up check of catalog dimension against the live column type; the 1536 columns dropped by a step. |
| **Track 4** | | |
| S-166 | CONDITIONS | Every writer sets `call_kind`, so NULL means "before S-166"; one definition of a provider request; retention stated; a failed ALTER must be visible. |
| S-167 | CONDITIONS | The transcript stays stored under the returned `session_id`, but no registered tool reads a session's messages [Q46]: add a paged, capped read, or she loses what she can see today (D-0). |
| S-210 | CONDITIONS | Name the system of record for usage (`model_usage`); set the proxy's spend-log retention (289 MB, never pruned [Q11]); pass one request id to both logs; a database role limited to schema `litellm`. |
| S-169 | CONDITIONS | The carried tool set is derived from her own usage and pins and stored in `aria_engine.agent_tools`, empty today; every other tool stays loadable (D-0). |
| S-170 | CONDITIONS | A document she no longer carries stays loadable; record the path on file-tool calls so the carried set can follow her usage (D-0). |
| S-171 | — | Catalog keys only. |
| S-172 | — | No storage. |
| **Track 5** | | |
| S-202 | — | No storage. |
| S-212 | — | No storage. |
| S-213 | CONDITIONS | One inventory: the generated file is the source, the table its projection, licence fields on the same row. |
| S-214 | CONDITIONS | Advisories reference components with ON DELETE CASCADE, unique per advisory and component; scan runs 90 days; advisory text never seeded into memory. |
| S-204 | — | No storage. |
| S-205 | — | No storage; keep one driver per process. |
| S-206 | CONDITIONS | Contract tests (S-160) first: a framework upgrade can change response serialisation. |
| S-207 | CHANGE | Move earlier, in two sizes: lock timeout and visible failure before wave-1 DDL; version table and step runner before S-221, S-154, S-175 and the drops; a hand-rolled list, not Alembic. |
| S-208 | — | No storage. |
| S-209 | CONDITIONS | From 17.9 and 0.8.2 [Q1] to the current 17.12 [U7]: keep the bookworm image variant or reindex text indexes (collation version 2.36 [Q33]); enable data checksums; rebuild the HNSW index once after the extension update; measure restore time in a rehearsal. |
| S-211 | CONDITIONS | Before removing duties, confirm no table loses its only writer (172 heartbeat rows without job name in 7 days [Q34]). |
| S-215 | CONDITIONS | The database moves by dump and restore drill (D-1), not by copying a VM disk. |
| S-217 | — | No storage. |
| **Track 6** | | |
| S-240 | CONDITIONS | Primary key (resolution, time); `ON CONFLICT DO NOTHING` for re-sent samples; UTC hour buckets; an ingest-only key; entry in the retention list. |
| S-241 | CONDITIONS | Remove the two full table reads per minute (87,115 and 28,808 sequential scans in 32 days [Q17]); decide whether `session_messages` stays. |
| S-242 | — | No storage. |
| S-244 | CONDITIONS | One row per open condition under a unique key; add the rules "restore drill older than 35 days" and "schema step failed". |
| S-245 | CONDITIONS | Add the purge of `rate_limit_windows` (35,095 stale rows [Q5]) and persist the breaker on state change only. |
| S-246 | CONDITIONS | Add `ANALYZE` of both schemas, `effective_cache_size`, `jit`, parallel workers, `log_lock_waits`, an idle-in-transaction timeout ("Housekeeping"). |
| S-247 | CONDITIONS | With a larger database limit also raise its shared memory size to at least `maintenance_work_mem` [U1]; data checksums in the same window. |
| S-248 | — | Removes two unused volume declarations. |
| **Track 7** | | |
| S-175 | CHANGE | Scope columns on session rows and memory tables, not on message tables; one search function; rows withheld by scope are counted and reported to her; the policy itself is for Najia (no incident observed). |
| S-176 | CONDITIONS | State whether a private session can be inside the 03:15 dump; derived rows need the origin keys of S-175. |
| S-177 | CONDITIONS | The cascade includes the recall log, semantic rows by origin session, exports and run text; a tombstone she can read says that something was forgotten and when, not what; tombstones are replayed after a restore. |
| S-178 | CHANGE | Whole-prompt hashing removes 6 of 437 copies [Q21]: store prompt parts; no partitioning; one retention list; runs, events and lessons exist before a transcript expires, and she can place a hold (D-0). |
| S-179 | — | A catalog key. |
| S-180 | DEFER | Needs the owner columns and the scope filter of S-175. |
| **Track 8** | | |
| S-182 | — | No storage. |
| S-183 | CONDITIONS | Reads the run rows and the quota state; no third status source. |
| S-184 | — | Reads alert state. |
| S-185 | CONDITIONS | "Requests" and "latency" use the definition of S-166 and show the cut-over date. |
| S-186 | — | No storage. |
| S-187 | — | No storage. |
| S-188 | — | Uses the one search function; must not call a GET that writes. |
| S-189 | CONDITIONS | The review queue writes through the validity columns of S-155; the health view reads the data-health row (D-9). |
| S-190 | — | Needs the recall log of S-156 keyed by message id. |
| S-191 | — | No storage. |
| S-192 | — | No storage. |
| S-193 | — | No storage. |
| **Track 9** | | |
| S-232 | CONDITIONS | Follows the catalog pattern; its periods go into the single retention list. |
| S-233 | CONDITIONS | If a search index is stored, it names its key, its re-index rule and its retention. |
| S-234 | APPROVE | The receipt's hash is the evidence hash that S-222 needs. |
| S-235 | — | Digests are aggregates. |
| S-236 | CONDITIONS | Her habitual names (`in_progress`, `paused`, the `model` argument) are catalog aliases: accepted and answered with the canonical name (D-0). |
| S-237 | CONDITIONS | The artifact index is a projection rebuilt from disk, keyed by path, with hash and ticket id. |
| S-238 | — | No storage; under D-0 a dead tool is repaired or left loadable, not dropped. |
| S-239 | DEFER | Needs a read-only database role first; today one superuser serves everything [Q36]. |
| **Track 10** | | |
| S-194 | — | No storage. |
| S-195 | — | No storage. |
| S-196 | CONDITIONS | The process module for schema changes carries the rules of "Schema change discipline". |
| S-197 | — | No storage. |
| S-198 | CONDITIONS | The data-model page is generated from the ORM and the live catalog, with writers, retention and a drift check (D-3). |
| S-199 | — | No storage. |
| S-200 | — | No storage. |
| S-201 | — | No storage. |
| **Track 11** | | |
| S-250 | CONDITIONS | The guard stays; the three tools are repaired with rows behind them (a child ticket or a criterion, a `sprints` row) instead of being removed (D-0). |
| S-251 | — | No storage. |
| S-252 | — | No storage. |
| S-253 | CONDITIONS | The projection rule is stated once for all catalogs; `litellm_api_key` accepts references only; record the three frozen rows before and after. |
| S-254 | — | The one reader per variable is where the secrets accessor belongs. |
| S-255 | CONDITIONS | Same projection rule; security attributes always from the file; an agent row is disabled, never deleted, because tickets will reference it. |
| S-256 | — | The sync also disables rows that left the file. |
| S-257 | CONDITIONS | The limits group holds the retention list and length limits; a text over a limit is kept in full by reference and she is told, never cut silently (D-0). |
| S-258 | — | No storage. |
| S-259 | — | No storage. |
| S-260 | — | State names come from the catalog route. |

## The written tickets

- **S-145 — OK as written.** Today's plan is still an HNSW index scan with the filter applied afterwards [Q31]. The setting and the search run in one transaction: the session begins it on the first `db.execute` and no engine option sets autocommit (`src/api/db/session.py:61-75`); the embedding is requested before any database statement (`src/api/routers/memories.py:472`); `search_memories` commits at `:506` and the vector route ends with the session of `get_db` (`src/api/deps.py:13-20`), so a pooled connection never keeps the setting. PostgreSQL accepts the setting before pgvector is loaded in a session and converts it at load [U5]; the README shows the same `SET LOCAL` pattern [U1]. Sorting the rows in Python is equivalent to the materialised CTE the README gives for relaxed order. Three notes, none blocking: (a) the scan is also bounded by `work_mem` times `hnsw.scan_mem_multiplier`, 4 MB here [U1, Q30], and a short result is silent, so log when a filtered search returns fewer rows than asked; (b) pgvector 1.0.0 lists "Fixed possible error with iterative index scans during HNSW vacuuming" [U2] and 0.8.2 predates it, so a database error on the filtered path should be retried once as an exact scan; (c) chat recall (`aria_engine/memory_cache.py:432-441`) meets the same post-filtering once S-155 and S-175 add filters, so the helper has to become the one search function.
- **S-153 — OK for what it changes; the follow-up is not.** The index has 37,527 entries with 10,849 distinct keys [Q23]; with B-tree de-duplication it is about 1 MB (the ticket's 3 MB is an upper bound), the build takes well under a second and far less memory than `maintenance_work_mem`. It is built inside the start-up transaction (`session.py:142, :191-196`), so not concurrently [U3]: writes to `semantic_memories` wait until that transaction commits, which takes about 70 ms when nothing is built [Q41]. The lookup is correct: `md5(content) = md5($1)` matches the index expression, today's plan is a sequential scan [Q32], the stored text is the slice the lookup hashes (`analysis.py:496, :584`), and the 11,963 rows without `content_hash` [Q23] are covered because the key is computed from the text. S-154 can use the index for its grouping; afterwards it holds 10,849 entries and the unique index replaces it. Conditions: (1) the lock timeout of the next section, because this statement waits while the transaction already holds the locks of the column loop (`session.py:182-188`); (2) `source` is nullable (`models.py:742`) and never NULL today [Q23]: make it NOT NULL with the unique index, or NULL sources escape it; (3) "run by the owner after S-154, then mirrored in `models.py`" becomes a written ticket: a unique index turns the check-then-insert race into an `IntegrityError` in four insert paths (`memories.py:417-428`, `analysis.py:495`, `:583`, `:686`; the last one checks by session id and can produce the same text for two sessions), a failed concurrent build leaves an invalid index that `IF NOT EXISTS` then skips [U3], and DDL run by hand leaves no record; (4) S-159 chunks carry their file and heading in the text, otherwise identical sections of two files collapse into one row; (5) S-155 says what a write equal to a superseded row returns, because this check answers `stored: true` for it. Under D-0 the old argument is accepted and answered with what happened instead of failing the call, and a repeat raises a counter on the kept row, so her repeated observation is recorded as a number, not as a copy.
- **S-158 — SQL correct; one condition from D-11.** The delete predicate is `NOT (ttl_hours IS NULL OR last_write + ttl > now())`; `created_at` is NOT NULL, so the expression is never NULL and rows without TTL are never matched. Counting from the last write is right once the checkpoint stops setting `updated_at` (`src/api/routers/working_memory.py:278`); the upsert already sets it (`:176`). The first run removes about 206 of 346 rows; take the NAS-verified dump of that day first. From a plain SQL dump one table comes back only by cutting its COPY block out (D-2). Caution for S-181: an `onupdate` on this column would bring defect 1 back through the checkpoint write. Condition: a checkpoint is a stamp on live rows and `restore_checkpoint` returns the rows that carry the newest id (`working_memory.py:288-313`); the purge would remove such rows when they expire later, and she asked that her checkpoints be preserved. The purge skips rows with the newest checkpoint id, or checkpoints become snapshots (last section).
- **S-146 — a separate table is right; fix its shape with S-147.** A deadline is not a breaker state (`models.py:1258-1285`); the table holds one row per quota key and is created without touching an existing table. A `timestamptz` written from an aware UTC value and compared with `time.time()` is correct, both clocks are the same VM clock, and the next-midnight arithmetic is correct for epoch seconds. Conditions: (1) S-147 needs per-day counters for the same quota key: decide now whether they live in this table (then name it for quota state, not for the cooldown) or are derived from `model_usage` after S-166; (2) write the retention rule into the ticket: one row per quota key, overwritten, never more rows than quota keys in `models.yaml`; (3) the morning check uses `date_trunc('day', now())`, which is UTC only because the server zone is `Etc/UTC` in the configuration file [Q33]: write `now() AT TIME ZONE 'UTC'`. The empty key-value table `aria_engine.config` (`models.py:1182`) should not be reused: it would hold a timestamp inside JSON.
- **S-166 — the schema change is safe; the meaning needs one rule.** Two nullable columns without default are a catalog-only change [U4] on 184,953 rows. The defect: after the deploy `call_kind IS NULL` means two things, a row written before S-166 (its `latency_ms` is the age of the turn: 90,459 `trinity` rows average 132,797 ms [Q18]) and a row from another writer, the sentiment scorer (`src/api/sentiment_autoscorer.py:46-75`, about 517 rows a day [Q19]) or `POST /model-usage` (`src/api/routers/model_usage.py:111-113`). `model` changes too, from the session's alias to the alias of the candidate that was tried, so history before the cut-over cannot tell which model answered. Condition 1: every writer sets a kind (`sentiment`, `external`); NULL then means exactly "before S-166", old rows need no backfill and no marker column, and the cut-over time is the row of the schema step. Dashboards average latency over rows with a kind only; the ticket's own note that the 24-hour window mixes both meanings for one day then no longer applies. Condition 2: "counts as a provider request" is defined once, beside the kinds in `aria_engine/telemetry.py`, and read by S-147, S-183, S-185 and S-227; `not_sent` and `ws_turn` rows are not requests. Condition 3: if the ALTER fails, `ensure_schema()` logs a warning and the API starts (`session.py:115-130`, `src/api/main.py:111-114`); each usage insert then fails inside a handler that only logs (`aria_engine/telemetry.py:52-53`), so recording goes dark while S-147 budgets on it. Condition 4: a retention rule for the table. Six of the eight indexes on it were not scanned in 32 days (22 of 30 MB [Q16]); add none.
- **S-144 — OK as written.** Three notes. The rows the suite wrote stay: 7 semantic rows, 10 `invalid_fk` relations, 4 `integration-test` usage rows [Q23, Q24]; 13 `api_key_rotations` and 13 `rate_limits` rows carry the suite's dates (HYPOTHESIS that they are fixtures [Q5, Q24]). `integration-suite` is not in the reserved source set, so the header is the only barrier for that client. The goal routes keep the same silent refusal on text (`src/api/routers/goals.py:161, :484, :601`); the ticket migration must not inherit it.
- **S-151 — condition before merge.** The ticket makes `agent_state.metadata.isolated` the single gate. Two write paths can clear it: `PUT /agents/db/{agent_id}` replaces `metadata_json` with the body's value and sets `app_managed` (`src/api/routers/agents_crud.py:246-249`), and the sync then skips the whole row (`src/api/agents_sync.py:168`), so the flag in `AGENTS.md` no longer reaches the table. Today the publisher row is correct (isolated, not `app_managed`) and 9 of 12 rows are `app_managed` [Q29]. Condition: the sync writes `isolated`, and the skills of an isolated agent, before the `app_managed` test, and the update route never changes that key. Better, with S-255: a boolean column that only the sync writes.
- **S-152 — OK with one condition.** Authorship as `metadata.author_agent` is acceptable on 524 rows and needs no index. Condition: the reader of `X-Aria-Agent` lives in `src/api/deps.py`, beside the helper of S-144, because S-220 extends exactly this header. Notes: S-175 adopts or migrates the key and does not add a third name; "a draft goes out once" is not enforced by the data, since check, send and PATCH are three steps and the ticket itself lists the double send (D-5); its Verification 4 depends on the condition of S-151.
- **S-167, S-150, S-143 — no storage change.** S-167 also reduces what is stored: 152 delegation results of 45,809 bytes on average in three days (ticket figures) are about 2.3 MB a day less in the archive. Condition for S-167 from D-0: the delegate's transcript stays in `chat_messages` under the `session_id` that the result returns, but none of the 316 registered tools reads a session's messages, apart from the role-play transcript tool [Q46]. Without a paged, capped read she loses the tool output she can see today.

## Schema change discipline

How DDL is issued today: one transaction for the whole bootstrap (`src/api/db/session.py:142`), each statement in a savepoint whose failure is logged as a warning and ignored (`:115-130`), and the caller ignores a failure of the whole function (`src/api/main.py:111-114`). No code sets a lock timeout and the server default is 0 [Q2]. Consequences:
1. `CREATE INDEX CONCURRENTLY` cannot be used there: it cannot run inside a transaction block [U3].
2. Every start issues 11 `ADD COLUMN IF NOT EXISTS` statements on three tables (ACCESS EXCLUSIVE [U4]) and `CREATE INDEX IF NOT EXISTS` for 160 indexes, and keeps its locks until the commit. That takes about 70 ms when nothing is built [Q41]. If another session holds a conflicting lock, the start waits without limit while it holds its own locks on `agent_state`, `sentiment_events` and `skill_invocations`. HYPOTHESIS for "the table lock is taken even when the object already exists"; the unlimited wait follows from `lock_timeout = 0`.
3. Nothing records what ran, and a type change, a drop, a constraint on an existing table, a data migration and an undo cannot be expressed. The 2 type differences, 9 nullability differences and 8 indexes outside the ORM are the result.
4. Three containers load the same bind-mounted ORM (`src/api/db` is mounted as `/db` in aria-engine, `docker inspect`) and only the API applies changes.

**When S-207 must come.** Wave 1 adds one table, two nullable columns and one small index. All three are additive and the present mechanism can express them, so wave 1 does not need the version table. It needs item A first. The version table and step runner (item B) must exist before the unique index, S-154, S-221 (five tables with foreign keys, partial unique indexes, a trigger and a data migration of 953 rows), S-175 and the drops of S-181, S-164 and S-229. That places S-207 at the end of Sprint 12, not in Sprint 14.

**A. Before any wave-1 restart that carries DDL (size S, about 20 lines).** `SET LOCAL lock_timeout = '5s'` as the first statement of the bootstrap transaction [U6]; the list of failed statements logged at ERROR; `check_database_health()` (`session.py:244-272`) extended from tables to columns, so `/health` shows a column that the ORM declares and the database lacks.

**B. The smallest mechanism that fits (size M, no new dependency).**
- Table `aria_engine.schema_steps`: `step_id` (primary key, for example `0007_model_usage_kinds`), `applied_at`, `duration_ms`, checksum of the step text, application commit, note.
- An ordered list of steps in one module beside `session.py`. A step has SQL or a function, a flag `transactional`, a lock timeout and a statement timeout, a verification query that must return true, an undo statement as text, and a class: `additive` (runs at API start) or `operator` (never runs at start).
- The runner takes one advisory lock, runs each pending additive step in its own transaction, verifies it and records it. A failed required step stops the start with a clear message. Steps that cannot run in a transaction (`CREATE INDEX CONCURRENTLY`, `REINDEX CONCURRENTLY`) run on an autocommit connection and are verified through `pg_index.indisvalid`.
- Operator steps (bulk deletes, drops, backfills above 5,000 rows) are started through an admin-key route that takes the name of the verified backup run and the path of the audit file, and stores both in the step row.
- Step 0 records today's differences as the baseline. Fresh installs run the same list, so each step is idempotent. Forward only.
- Alembic for comparison: 1.20.1, released 2026-10-21, MIT [U13]. It brings a version table, ordering, branch detection, generated diffs and `autocommit_block()` for concurrent index builds. Here it costs a new package in an image that has no lock yet (S-202), an environment for the async engine and a second owner of table creation beside `CreateTable`; it failed twice in this project (two heads, a missing package: `tasks/lessons.md:89, :104`). For about ten steps a year written by one person the list is enough. Move to Alembic when two people write steps in parallel or the list passes about 50 steps; the step table can be stamped into it.

**Rules for every schema-changing ticket on this host.**
1. Additive first. The destructive half (drop, rename, NOT NULL, type change) is a later step, after one release has run without the old shape.
2. New columns are nullable or have a constant default, which rewrites nothing [U4]; never a volatile default; backfills run in batches of at most 5,000 rows per transaction, by key range.
3. An index is built at start only on a table under about 100,000 rows and 50 MB. Otherwise it is built concurrently as a non-transactional step, checked with `indisvalid`, and an invalid index is dropped before a retry [U3]. A unique index is preceded by a query that proves zero duplicates.
4. Every step sets `lock_timeout` (5 s) and `statement_timeout`. A step that cannot get its lock fails and is tried again at the next start.
5. Memory: builds use `maintenance_work_mem`, 64 MB, in a container of 512 MiB with 64 MiB of shared memory [Q2, Q14]. pgvector asks for a shared memory size of at least `maintenance_work_mem` for parallel HNSW builds [U1]; raise neither alone. No build during the 03:15 dump or while a job runs.
6. Order of restarts: the API first, check the step row, then the other containers. Nothing else restarts between saving the files and that restart.
7. Destructive or bulk steps: operator step only; a NAS-verified dump of the same day; an audit file with ids and all non-vector columns written to the vault before the delete; a frozen table of victim ids; row counts before and after in the step row; a restore drill no older than 35 days.
8. Constraints on large tables are added `NOT VALID` and validated in a second step.
9. Each ticket carries a read-only verification query with expected values, and the undo statement.
10. `ANALYZE` after every bulk change. No DDL by hand; an emergency statement is recorded as a step afterwards.
11. A new table or column names its retention in the retention list; a table without an entry fails a test.

## Designs not yet written

**S-220, S-221, S-222 — the ticket module.**

| Table | Key | Foreign keys | Notes |
|---|---|---|---|
| `tickets` | `id` (identity); `public_id` unique, `T-` plus the sequence in base 36; `legacy_ref` unique and nullable | `assignee` → `aria_engine.agent_state(agent_id)` with ON DELETE RESTRICT; `parent_id` → `tickets`; `sprint_id` → `sprints` | `status`, `type`, `block_kind` are strings validated against the catalog; `claim_run_id`, `lease_expires_at`; `queue_rank`, `dispatch_state`; `progress_by_agent`; `dedupe_key`; `origin` (`native`, `legacy_goal`, `legacy_proposal`) |
| `ticket_criteria` | (`ticket_id`, `n`) | `ticket_id`; `met_run_id` → `runs` | two marks that never overwrite each other: `met_by_agent` (who, when) and `check_result` (`not_run`, `pass`, `fail`, `error`) with evidence reference and content hash; `revision`; details in the last section |
| `ticket_links` | (`from_id`, `to_id`, `kind`) | both → `tickets` | CHECK that the two ids differ |
| `ticket_events` | `seq` (identity) | `ticket_id` with RESTRICT; `run_id`; `actor_agent_id` → `agent_state` | append-only: a trigger refuses UPDATE and DELETE; `actor_kind`, `actor_operator`, type, payload of at most 1,000 characters |
| `runs`, not `ticket_runs` | `id` (identity) | `agent_id` → `agent_state`; `ticket_id` nullable; `parent_run_id` → `runs`; `job_id` → `cron_jobs`, nullable | `kind` (`cron`, `ticket`, `delegation`, `interactive`); `session_id` without a key, because sessions move to the archive and expire; model alias, start, end, outcome, requests, tokens, cost, error |

- **One run concept.** The scheduler writes a `runs` row for every job execution from the first slice, the dispatcher for every claim, the delegation tool for every child with `parent_run_id`. `model_usage.run_id` and `skill_invocations.run_id` (nullable, SET NULL) replace the unused key to `agent_sessions`. Cost per ticket, requests per job (review 3, section 6c), failed jobs with their reason (S-183) and the job history that `heartbeat_log` approximates become sums over one table. Run rows are small and outlive the transcripts that retention removes.
- **History.** `tickets` holds the current state and `ticket_events` is the only history. Each transition is `UPDATE … WHERE id = :id AND status = :expected` plus the event insert in one transaction. A check query, "state of the last event equals state of the row", must return no difference.
- **States.** Validated strings, not PostgreSQL enums and not CHECK constraints, so that adding a state stays a catalog change. The loader refuses a catalog that lacks a value present in rows. The catalog also holds aliases for the names she uses today.
- **Ids.** Both. Every ticket gets a `T-` id; a migrated row keeps its old id in `legacy_ref` and lookups accept either. 888 of 902 goal ids are `goal-` plus 8 hex digits; 14 have other shapes of up to 32 characters [Q27].
- **Migration of 902 goals and 51 proposals** [Q5, Q28]. `completed` (829) → `done`, recorded as met according to Aria with the check not run; no label that downgrades her work. `on_hold` (64) and `paused` (9) → `blocked`, kind `needs_operator`, without a block time, because none is stored. Proposals: `proposed` (26) → waiting for the operator; `approved` (15) → `triage` with a decision event; `rejected` (6) → `rejected`; `implemented` (4) → `done`, legacy. Priority keeps today's integers 1 to 5 with 1 highest. `due_date` (191 rows) and tags (33) carry over. `progress` stays a column she sets; `position` becomes the queue rank; `sprint` becomes a `sprints` row; `board_column` is derived from the state. The 74 checklists become criteria whose ticks are her mark, with the check not run.
- **What cannot be migrated honestly.** The actor of any change (`assigned_to` is NULL on 902 of 902), the time of any change except creation and completion (`updated_at` equals `created_at` on 866), evidence, the sessions that did the work, and cost [Q27]. Label: the `origin` column and exactly one event of type `migrated` with actor `system` per ticket. No invented `created`, `claimed` or `closed` events. `reviewed_by` on 25 proposals is stored as "recorded by the client, identity not verified". The work-cycle files are referenced by path and not imported as events: the model wrote them, with 44 different key sets (review 9, section B).
- **Length.** Titles reach 146 characters and descriptions 1,934 [Q27], above the 120 and 1,500 of the reference design. Caps bound what enters a prompt; a longer text is kept in full by reference and she is told; the migration never truncates. Two titles are empty. The 7 proposals with code fields stay readable in the old table through `legacy_ref` until S-229.
- **Duplicates.** `dedupe_key` is the normalised title, with a GIN trigram index; the threshold comes from the catalog and is applied with `SET LOCAL pg_trgm.similarity_threshold` and the `%` operator [U11]. An exact re-submission of a rejected ticket is answered with the earlier decision and its reason; a similar one is created and linked to the earlier ticket with the score, for the operator; an appeal is one event per rejected ticket.
- **Queue and claim.** Partial index `(assignee, queue_rank) WHERE dispatch_state = 'queued'`: the dispatcher starts only what she queued, in her order; partial index `(lease_expires_at) WHERE status = 'running'`; partial unique index on `runs (ticket_id) WHERE ended_at IS NULL`, which makes "one writer per ticket" a fact of the database. `FOR UPDATE SKIP LOCKED` is available through `with_for_update(skip_locked=True)` [U9, U12]; with one dispatcher the compare-and-set update is what protects.
- **Retention.** Tickets, events and runs are never deleted; rejected tickets are never compacted. Events: about 600 a day at 100 runs, roughly 80 MB a year with indexes (an estimate). Closed tickets are summarised in reads, not rewritten.

**S-175 — provenance, sensitivity, owner.**
- Where: the session rows (93 live, about 9,500 archived), `semantic_memories`, `memories`, `working_memory`, `thoughts`, `knowledge_entities`. Not on `chat_messages_archive` (830 MB): a message inherits from its session through the existing key. Not on `session_messages` and `sentiment_events` before S-241 decides whether that copy stays.
- Columns: `sensitivity` and `owner_id` with constant defaults; `origin_session_id`, `origin_agent_id`, `origin_run_id` nullable. A constant default rewrites nothing [U4]; the cost is one short ACCESS EXCLUSIVE lock per table.
- Backfill: choose the default class so that most rows need no update. Rows to update come from interactive sessions: 1,488 semantic rows (review 2) and the sessions themselves. Use the session type, not `metadata.origin`, which says `user` on 10,266 rows (review 2, finding 19). Vectors are stored out of line (heap 32 MB of 246 MB [Q3]) and are not rewritten, but every updated row gets a new entry in each index, the HNSW index included; a few thousand rows take seconds. `ANALYZE` afterwards.
- Index: one B-tree on `(owner_id, sensitivity)`. It serves the small classes, which is the case that matters (the publisher's public rows).
- Composition with vector search: one function in the API layer builds the scope filter and chooses the path. For a small subset (count under a catalog limit) it runs an exact search through a materialised CTE; otherwise the HNSW index with the iterative scan of S-145. The same function serves the search routes and chat recall, and also applies the validity rule of S-155 and the embedding-space id. Rows withheld by scope are counted and the count is returned to her. The recall cache key includes the scope.

**S-154 and S-155 — duplicates and validity.**
- Shape: (1) audit export to the vault with id, text columns, metadata and counters, no vector; (2) a frozen victim table, written once:
```sql
INSERT INTO aria_audit.s154_victims (id, keeper_id)
SELECT id, keeper_id FROM (
  SELECT id, first_value(id) OVER w AS keeper_id, row_number() OVER w AS rn
  FROM aria_data.semantic_memories
  WINDOW w AS (PARTITION BY source, md5(content) ORDER BY access_count DESC, created_at, id)) r
WHERE rn > 1;   -- expected today: 26,678 rows [Q23]
```
  (3) the keeper records how many copies were merged; (4) `DELETE … USING aria_audit.s154_victims` in batches of 2,000; (5) `VACUUM (ANALYZE)`; (6) the unique index, concurrently; (7) verification: zero duplicates, index valid.
- pgvector 0.8.2: the changelog lists "Fixed possible index corruption with HNSW vacuuming" (0.8.3) and "Fixed `hnsw graph not repaired` error with HNSW vacuuming" (0.8.4) [U2]. Deleting 71% of an HNSW-indexed table and vacuuming it is that path. Either S-209 runs first, or S-154 drops the HNSW index before the delete and builds it again on the remaining 10,849 rows; searches are exact scans in between, inside a window.
- Order: S-165 → S-153 → S-154 → unique index → S-155 → S-156. The evaluation set names its expected results by content key or file anchor, never by row id, or S-154 deletes its answers. S-155 after S-154 marks 887 distinct rows instead of 3,548 (review 2, section D). Columns: `superseded_at`, `superseded_by` (self reference, SET NULL), `superseded_reason`. By default a search returns the superseding row in place of a superseded one, with a note; the old row stays readable on demand and she can contest the mark (D-0).
- Restore drill before the delete (D-1), and one more test: a deleted row is rebuilt from the audit file alone (insert, embed locally, compare the text hash).

**S-156 — recall log.** One row per recall: message id, session, agent, run, ids and similarities of the returned rows, latency. No query text; it is the message, already stored. About 365 rows a day today (154 memory and 211 archive injections in 24 hours, review 4), under 0.2 MB a day. It is a derived store of a conversation: no foreign key to memories, deleted with its session by S-177, same retention class as the session.

**S-178 — retention.** Measured rates [Q19, Q20, Q21] and proposed windows:

| Store | Per day | Proposal |
|---|---|---|
| `chat_messages_archive` | 2,078 rows; 6.5 MB of text, 92% of it in tool rows | cron and delegated sessions (436 of 437 in four days): messages kept 30 days; interactive: 12 months; if Najia agrees, stored tool results older than the window are cut to head and tail above the cap of S-167 (the part above 20,000 bytes was 7.9 of 24 MB [Q37]) |
| `chat_sessions_archive` | 109 rows; 5.5 MB of system prompt | same windows; prompt stored by parts (below) |
| `session_messages`, `sentiment_events` | 517 rows each | 90 days plus daily aggregates, or remove the copy (S-241) |
| `model_usage`, `skill_invocations` | 1,607 and 1,246 rows | 90 days of rows plus one daily roll-up table without limit |
| `heartbeat_log`, `knowledge_query_log`, `cache_metric_snapshots` | 142, 12 and 2 rows | 90 days; job rows are replaced by `runs` |
| `rate_limit_windows` | 197 rows touched | delete rows not updated for 24 hours (35,095 of 35,309 today [Q5]) |
| `litellm."LiteLLM_SpendLogs"` | 1,301 rows, about 3 MB | 30 days through `maximum_spend_logs_retention_period`, documented as working without a licence [U15]; not confirmed for the installed 1.81.12 |
| `activity_log`, `thoughts` | 91 and 62 rows | 12 months |

- The system prompt cannot be "stored once by hash": of 437 sessions archived in four days, 431 have a distinct prompt [Q21]. The difference is at the end: for every agent whose prompt is longer than 10,000 characters (all but the publisher) the first 10,000 characters are identical in every session, and the last 2,000 characters are distinct in all but five sessions [Q22]. Store the prompt as an ordered list of part hashes plus the variable tail, with one small table of parts, or do not archive the static parts at all, since they are files in git.
- Partitioning: no. The largest table has about 237,000 rows; a range delete of 2,000 rows a day uses the existing index on `created_at`; the bootstrap cannot create partitions; the archive's foreign key would have to span them. Reconsider above about 5 GB per table.
- Deletes run in batches of 5,000 ids per transaction. After the first purge the 208 MB trigram index [Q6] needs one `REINDEX CONCURRENTLY`, or goes away if S-156 ends archive recall for cron sessions.

**S-159 — chunked souvenirs.** Key `(source, file_path, chunk_no)`. Each chunk text begins with its file and heading. A whole-file hash decides the re-ingest: unchanged, skip; changed, delete the file's rows and insert the new chunks in one transaction; file gone, rows removed. Chunks stay under the model's context: `ollama show` reports 2,048 tokens for the installed model while `aria_models/models.yaml:123` says 8,192 [Q42], and Ollama truncates an over-long input by default [U17].

**S-164 and the embedding dimension as a catalog value.** (a) Drop the two `vector(1536)` columns and their four indexes (16 kB each, 0 scans [Q16]) by an operator step, after a count of non-NULL values in a window; until then the ORM declares a width the database would refuse. (b) The catalog value sizes a new column; it cannot resize an existing one. At start the API compares the catalog dimension with the type of each live vector column and refuses to write embeddings on a mismatch. (c) Every row gets a typed `embedding_space` (model, runtime, quantisation, prefix convention, dimension): 31,165 of 37,527 rows record no model and the others record the alias `embedding` [Q23].

**Decision 13 — moving the embedding model to another runtime.** The stored vectors come from the Ollama build: nomic-bert, 137 M parameters, F16, 768 dimensions [Q42]. The same weights in another runtime are not guaranteed to give the same vectors: quantisation, tokenizer and truncation, pooling, normalisation and the task prefixes that the model card requires (`search_document:`, `search_query:` [U17]; not sent today, review 1 finding 12) can each differ. Test before a switch: (1) embed 500 stored texts of mixed length in the new runtime and compare with the stored vectors, accepting only a minimum cosine similarity of 0.999; (2) run the S-165 set with new query vectors against the old stored vectors and require the same top-5 results as old against old. If either fails, or if prefixes are adopted, every vector is embedded again. Mechanics: a second vector column and index, backfill in batches, switch by `embedding_space`, drop the old column one release later; never two spaces in one index. Cost: one local call per row; at the median of 139 ms (review 1) about 87 minutes for 37,527 rows or 25 minutes after S-154, plus an index build of seconds. This is arithmetic, not a measurement.

**S-240 — resource samples.** One row per minute (1,440 a day) with typed host columns and one JSON document is the smaller form here; a row per value would be about 60 values a minute, 86,000 rows a day (an estimate). Primary key `(res, ts)`, no other index; inserts use `ON CONFLICT DO NOTHING` because the collector re-sends its spool; hour buckets are computed in UTC; minute rows 14 days and hour rows 13 months, both in the retention list. Alert state is one row per condition under a unique key. The collector holds an ingest-only key, not the admin key.

**S-214 and S-213 — inventory.** One inventory. The host script writes one generated file; `stack_components` is its projection, with the licence fields on the same row; advisories reference components with ON DELETE CASCADE and are unique per advisory and component; notices and reference pages are generated from the file with a check mode. Scan runs are kept 90 days.

**S-166 and S-227 — usage rows per attempt.** 1,607 rows a day now [Q19], about 1,900 with summary, rotated and refused rows; roughly 0.5 MB a day with the present eight indexes. S-227 adds `run_id` with one partial index and drops the unused indexes in the same step. Rows 90 days, daily roll-up kept.

## Catalogs and configuration

One pattern for the existing and the proposed catalogs:
1. **Three kinds of facts.** A fact the operator writes and reviews lives in a file under version control. A fact the system produces lives in a table. What Aria authors (her schedule, queue order, pins, tool set, subscriptions) lives in tables she writes through tools, with history, and no file sync overwrites it. No fact has two editable homes.
2. **One file per module**, in the module's directory, in the style of `models.yaml`: models, jobs, agents (the blocks of `AGENTS.md`), tools (`skill.json`), tickets, workspace, resources and alerts. No global catalog file. Engine limits and the retention list are one group in the engine configuration.
3. **One loader contract.** Each catalog has a schema and a `schema_version`; an invalid file stops the API start; the loader keeps the SHA-256 of the file it loaded.
4. **Serving: both, with different jobs.** One metadata route per module serves the content (`/tickets/meta`, `/resources/meta`, `/engine/limits`, the existing `/models/config`). One registry route, `GET /meta/catalogs`, lists every catalog with path, hash, load time, projection table and projection state. The module route answers "what are the values"; the registry answers "which sources exist and are they in sync". Guards and the dashboard read the registry.
5. **Projections are always overwritten.** At start the sync writes every row from the file and disables rows that left it; today the cron sync never removes a row (review 11, section 4). Each projection table declares which columns the file owns and which hold run-time state (`last_run_at`, counters, scores). The sync never touches the second set and nothing else writes the first. `app_managed` is removed: it froze 9 of 12 agent rows and 3 of 6 model rows [Q29, Q25]. The dashboard shows file-owned columns read-only. Security attributes (isolation, operator-only transitions) always come from the file.
6. **Values** from catalogs are stored as validated strings; the loader refuses a catalog that drops a value still present in rows.
7. **Retention is one list.** Every table of `Base.metadata` and every file family has an entry: keep period, basis column, action, owner module; "kept without limit" is allowed and explicit. One job applies it and replaces the separate loops of `src/api/main.py:325, :396-398` and the fifth that S-158 adds. A unit test fails when a table has no entry.

## Housekeeping found on the way

| Finding | Recommendation | Ticket |
|---|---|---|
| Counters began about 2026-11-16; 21 of 44 tables have no automatic analyse since [Q3, Q15]: the threshold of 50 rows plus 10% of the table [Q2, U10] is not reached by small tables | `ANALYZE` both schemas once and after each bulk change; re-enable the disabled maintenance job as a skill payload that only analyses | S-246 |
| `effective_cache_size` 4 GB in a 512 MiB container; `jit` on; 2 parallel workers on one CPU; `log_lock_waits` off; no idle-in-transaction timeout [Q2] | 256 to 384 MB; off; 0; on; 5 minutes for the application role | S-246 |
| `data_checksums` off on a single disk without a replica [Q2] | enable in the database window | S-209, S-247 |
| One role, `admin`, superuser, used by every service and by the proxy (26 sessions [Q36]) | roles per service | D-7 |
| 126 of 223 indexes not scanned in 32 days, 73 MB; 89 of them non-unique, 53 MB [Q7]. Largest: `idx_model_usage_model_created` 8.9 MB, `idx_thoughts_content_trgm` 5.8 MB, `idx_session_messages_ext_created` 4.3 MB [Q6] | drop by a step together with the ORM line, or `ensure_schema()` creates them again | S-181 after S-207 |
| 9 exact duplicate pairs, about 5 MB [Q44]; four HNSW indexes on two empty columns [Q10] | drop the non-unique twin; drop with the columns | S-181, S-164 |
| Tables with no rows and no insert since the counters began: `agent_performance`, `scheduled_jobs`, `config`, `agent_tools` (reused in the last section) and `pending_complex_tasks`, whose tools are still called (23 calls in 30 days [Q45]). Stopped: `agent_sessions`, `hourly_goals`, `performance_log`, `lessons_learned` (reused in the last section), `skill_status`, `website_sources`. Five tables in `public` [Q5, Q3, Q11] | export once, then drop by operator step; a table behind a tool she can load goes only under the usage rule of the last section | S-229 |
| `rate_limit_windows`: 35,095 stale rows, 15 MB [Q5, Q3] | purge rows older than a day | S-245 |
| GET handlers that write: 11 by static scan [Q39]. Beyond the four named: five knowledge-graph reads that insert a query-log row (`src/api/routers/knowledge.py:431, :516, :559, :683, :811`), `/knowledge-graph/cache-analytics` (`:854`) and `GET /skills` (`src/api/routers/skills.py:175`) | decide which are declared access logs; add a test with a baseline | S-181 |
| `goals`: 242,142 updates for 219 inserts [Q3], from `GET /goals/board` (`src/api/routers/goals.py:185-244`) | set the column once | S-181 |
| A search updates `accessed_at`, an indexed column (`memories.py:496`, `models.py:753`), so each returned row gets a new entry in the HNSW index and the old one waits for the vacuum path repaired in 0.8.3 and 0.8.4 [U2] | count outside the row (the recall log), so the information stays | S-181 before S-209 |
| The scorer reads all of `session_messages` twice a minute: 87,115 sequential scans and 3.66 billion rows read in 32 days; `sentiment_events` 28,808 scans [Q17] (`src/api/sentiment_autoscorer.py:268-292`) | an anti-join on the newest messages | S-241 |
| `circuit_breaker_state`: 33,666 updates of one row [Q3] | persist on state change | S-245 |
| All 84 timestamp columns are `timestamptz` [Q33]; day boundaries rely on the server zone: `date_trunc('day', NOW())` in `aria_engine/llm_gateway.py:233-236`, which is raw SQL although `src/api/db/MODELS.md:7` states there is none | explicit UTC; correct the statement in the generated page | S-147, S-198 |
| 44 `text` columns without limit [Q33]; request schemas without `max_length` (`src/api/schemas/requests.py:97`); the largest stored tool result has 453,616 characters (S-167) | limits from the limits group; the full text is kept by reference | S-257 |
| The nightly set writes the same database three times (686 MB each, 2.06 GB in all [Q40]); the dump of a `litellm` database fails every night because none exists (`scripts/aria_backup.sh:147-161`, [Q12]); `pg_dump` errors go to `/dev/null` (`:95-102`) | one dump | D-2 |
| Collation `en_US.utf8`, libc, version 2.36 [Q33]; pgvector's default image tags moved to Debian trixie with 1.0.0 [U2] | keep the bookworm variant or reindex text indexes | S-209 |

## Missing tickets

- **D-1 Restore drill as a scheduled check.** One marker file dated 2026-12-13 releases local rotation for ever (`scripts/aria_backup.sh:330-334`). The dumps are plain SQL whose replay builds a 208 MB trigram index and the HNSW index again in 512 MiB; the restore time is unknown; a cold start was never rehearsed. Change: a monthly restore on a second machine, counts of all tables against a manifest, `indisvalid`, five fixed queries; the marker carries a date and expires after 35 days; one alert rule in S-244. Size M. Before S-154, S-178 and S-209.
- **D-2 One dump in custom format.** 2.06 GB a night, of which 1.37 GB repeats the same data [Q40]; no single-table restore; one step that fails every night. Change: `pg_dump -Fc` [U8] plus globals; a manifest with row counts for 44 tables (today 10: `aria_backup.sh:169-182`). Size S. With D-1.
- **D-3 Data dictionary generated from the ORM and the live catalog.** `MODELS.md` lists 37 models of 44 and no place states writers, retention, keys or drift. Change: one generated page with a check mode that compares ORM and live (2 + 9 + 8 differences today [Q13]). Size S. Inside S-198, with S-207.
- **D-4 A `runs` table written by the scheduler.** Problem and design above. Size M. With S-220, before S-221.
- **D-5 Idempotent repeats of a call.** The client re-sends any request, a POST included, after an error or a lost answer (`aria_skills/api_client/__init__.py:1297-1326`); publishing is check, send, patch (S-152). Change: the engine derives a key from run, tool-call id and arguments and sends it as a header; the API keeps keys for 24 hours under a unique constraint, returns the first answer for an identical repeat and says so. A new call with other content is never blocked. Size M. With S-220.
- **D-6 Delete policy per store.** "Delete" means four things today: one route marks a session ended and removes nothing (review 4), goals can be deleted by any caller, memories need consent, archives cannot be deleted. Change: one table, in the retention list and the documentation: archived with a reason and restorable (her `delete_goal` keeps working this way); superseded; expired by retention; forgotten on request with a tombstone that is replayed after a restore. Size S. Before S-155 and S-177.
- **D-7 Database roles per service.** One superuser serves the API, the scheduler and the proxy [Q36]; an append-only table and a read-only reviewer cannot be enforced. Change: an owner role for the two Aria schemas, a role limited to `litellm`, a read-only role. Size M. In the database window.
- **D-8 Export of everything held about a person.** Export exists for one session only (review 4). Change: one traversal by owner and session over every store that carries the scope columns; forgetting (S-177) is the same traversal with a delete. Size M. After S-175.
- **D-9 Data-health row and retrieval canary.** See "Making Aria better", item 1. Size S. After S-165.
- **D-10 Constraints that exist only in init SQL.** Five indexes exist only there, one of them the unique index behind message de-duplication (`02-aria-engine.sql:63`, `aria_engine/streaming.py:632`). Change: declare them in the ORM before review 11's proposal to shrink init SQL is applied. Size S. With S-207.
- Considered and not listed, because a board ticket carries them: contract tests between response keys and their readers (S-160, with guard G13 of review 11) and the analyse and autovacuum settings (S-246).

## Order and gates

Data dependencies, "X before Y":
- Item A (lock timeout, visible failure) before the restarts of S-166, S-153 and S-146: they carry DDL into a transaction that waits without limit and hides failures.
- S-166 before S-147, and S-146 with S-147: the budget counts requests that only per-attempt rows show.
- S-220 before S-221, S-175, S-156, S-227 and D-5: without the caller's identity no actor, origin or key can be trusted. S-152's header is that identity.
- S-207 (item B) before the unique index, S-154, S-221, S-175 and every drop: none can be expressed today.
- D-1 and D-2 before S-154, S-178 and S-209: a delete or an upgrade needs a restore that has been proved.
- S-165 before S-154, S-155, S-156, S-159, S-164 and the runtime move of decision 13: each changes what search returns.
- S-153 → S-154 → unique index → S-159; S-154 before S-155.
- S-209 before S-154's delete, or S-154 rebuilds the HNSW index around it [U2].
- S-181's code part before S-209: it stops the per-search index churn on the version with the vacuum defects.
- S-216 before the migration in S-221; S-229 only after the adapters work, and under the usage rule.
- S-175 before S-176, S-177, S-180 and D-8. S-241's decision on `session_messages` before S-175 touches that table.
- S-164 before the runtime move; S-210 names the system of record for usage before it adds a second log of every call.
- D-4 (runs), the ticket events and the lesson rows before the first transcript purge of S-178; the adapters for her goal and sprint tools before any old table goes (D-0).

Wave 1, from this seat:
- Restart batch 1, no DDL: S-144, S-145, S-167 (with its read tool), S-150, S-151 (with its condition), S-152 (with its condition), S-216, S-236, S-250, S-251, S-252.
- Restart batch 2, after item A: S-166 (with its conditions), S-153 without the hand-run follow-up, S-158 with its checkpoint condition on a day with a NAS-verified dump, S-253 (the three frozen rows recorded first), and the code part of S-181. Hold back the index and column drops of S-181 until S-207.
- Restart batch 3: S-146 with S-147, after the quota table is decided and S-166 has run for some days.

Read-only verification after the deploy (each returns one row):
1. `SELECT count(*) FROM information_schema.columns WHERE table_schema = 'aria_data' AND table_name = 'model_usage' AND column_name IN ('response_model','call_kind')` → 2.
2. `SELECT count(*) FROM pg_index WHERE NOT indisvalid` → 0, and `SELECT indisvalid FROM pg_index WHERE indexrelid = 'aria_data.idx_semantic_source_content_md5'::regclass` → true.
3. `SELECT count(*) FROM pg_stat_activity WHERE state = 'idle in transaction' AND xact_start < now() - interval '1 minute'` → 0.
4. `SELECT count(*) FILTER (WHERE call_kind IS NULL) FROM aria_data.model_usage WHERE created_at > '<restart>'` → 0, once every writer sets a kind.
5. `SELECT count(*) - count(DISTINCT (source, md5(content))) FROM aria_data.semantic_memories` → 26,678 and no longer rising.
6. The S-158 statement: `to_delete` 0 two hours after the restart, `cron_output` at least 1.
7. `SELECT count(*) FILTER (WHERE app_managed), count(*) FILTER (WHERE NOT enabled) FROM aria_engine.llm_models` → equal to the catalog (today 3 and 2 [Q25]).
8. `SELECT string_agg(agent_id, ',') FROM aria_engine.agent_state WHERE (metadata->>'isolated')::boolean` → the agents that `AGENTS.md` declares isolated (today one [Q29]).
9. `SELECT n_tup_upd FROM pg_stat_user_tables WHERE relname = 'goals'`, read twice ten minutes apart with the board page open → the same value.
10. `EXPLAIN` of the S-153 lookup names the new index (today a sequential scan [Q32]).

## Objections

1. **S-221 with `ticket_runs` as a ticket-only table.** It would be the fifth partial record of a run. Lifted by one `runs` table with a nullable ticket and `run_id` on the two telemetry tables.
2. **S-178 "system prompt stored once by hash".** Measured effect: 6 of 437 [Q21]. Lifted by storing parts, or by not archiving the static parts.
3. **S-154 as a plain bulk delete on pgvector 0.8.2.** Two defects of the HNSW vacuum path were fixed later [U2]. Lifted by S-209 first, or by dropping and rebuilding the index around the delete.
4. **The unique index of S-153 as a statement the owner runs by hand.** It changes the behaviour of four insert paths and can leave an invalid index. Lifted by a written ticket after S-207 and S-154.
5. **S-151 on a flag that an update route replaces and the sync then skips.** Lifted by the two small changes named above.
6. **Any DDL at API start without a lock timeout and with failures hidden**, S-166 first, because the budget of S-147 reads the table it alters. Lifted by item A.
7. **S-175 with scope columns on the message tables.** Lifted by putting them on the session rows.
8. **S-210 without a retention setting for the proxy's spend log and without naming which usage table is the record.** Lifted by two lines in the ticket.
9. **S-225 and S-229 as written on the board (37 schemas removed, old paths retired).** Three of the families are in use [Q45]. Lifted by adapters onto the one store, deferred loading and the usage rule of the last section.

## Making Aria better

1. **A daily data-health row and a retrieval canary.** One job without a model call writes about 20 numbers a day (rows per store, duplicate share, expired rows, schema differences, age of the last verified dump and of the last restore drill, share of the S-165 questions answered) and Aria reads them with one tool. First step: the ten queries of this report as one saved statement.
2. **A content-addressed table for repeated text.** In four days 4,320 archived tool results had 2,265 distinct contents, 16 MB instead of 24 MB [Q37]; system prompts repeat their first 10,000 characters [Q22]. First step: the prompt parts of S-178.
3. **Lineage rows for derived data.** One table `derived_from` (source table and id → target table and id) makes "forget", "export" and "supersede" a walk instead of a rule per pipeline. First step: write it in the seeding pipeline, where `original_id` already exists on 28,325 rows [Q38].
4. **`run_id` on every row an agent writes** (thoughts, activities, memories, posts), filled from the identity header. First step: a nullable column on `activity_log`.
5. **A read-only role and a versioned query pack for reviews.** Today's review needed more than a hundred ad hoc statements through the superuser, and three early figures were wrong. First step: a role with SELECT only and a statement timeout, and this report's queries in `scripts/`.

## Questions only Najia can answer

1. Retention: are 30 days for cron and delegated transcripts, 12 months for your own sessions and 90 days of raw telemetry acceptable?
2. Are tool results in archived cron transcripts needed after 30 days, and may stored tool results be cut above the engine cap?
3. May Aria place a hold on sessions and memories she wants kept beyond the windows, and up to what size?
4. Should the dashboard stop editing agents and models, so that the file always wins?
5. May the unused 1536-dimension embedding columns be dropped?
6. May `agent_sessions` (14,370 rows, behind no tool), the five tables in `public` and the volume `brain_openclaw_data` (198 MB [Q43]) be exported once and then dropped? For `hourly_goals` (no call in 30 days [Q45]) the question goes to Aria first.
7. Is it acceptable that the API does not start when a required schema step fails, instead of starting with a partial schema?
8. Which second machine can run the monthly restore drill?
9. Who holds the private key of the backups, where is the offline copy, and is a second holder wanted?
10. The unencrypted dumps already on the NAS: delete them, or encrypt them again, after the first verified encrypted month?
11. Can the NAS keep snapshots or a share on which the Mac can add files and not delete them?
12. If the compatibility test of decision 13 fails, is a full local re-embedding of every memory accepted?
13. D-0 names the December gates as the only hard stops. Do S-152 (the publisher sends only a writer's draft) and the scope policy of S-175 (personal rows withheld from scheduled sessions) stand beside them?

## Secrets management proposal

**From the data seat: the goal is right, the first step is a different one.** A secrets-manager container is one more stateful store: it needs its own backup, and its unseal key becomes the new single point of loss. The data risks that exist today are two: the only copy of every secret is one file that is in no backup (`scripts/aria_backup.sh:20-34` reads a few named keys from it and `:164` archives only `aria_memories`), and every backup is clear text on the NAS. Both are closed by a host script, without recreating a container and without a window. The order I ask for: encrypted backup set and restore drill first; then the lead's steps 1 to 3; rotation after that. The lead's step 4 moves to the front because it is the rollback of every later step.

**What an encrypted set must contain for a full restore.**

| Item | Where it lives | In tonight's set | Note for the restore |
|---|---|---|---|
| Database: schemas `aria_data`, `aria_engine`, `litellm`, `public`, and the roles | volume `brain_aria_pg_data`, 2.23 GB [Q43] | yes, three times, clear text [Q40] | one custom-format dump plus globals; the globals file holds the role password verifiers |
| `aria_memories` | bind mount | yes (6.2 MB tar) | unchanged |
| Secrets file | `stacks/brain/.env` | no | a separate small encrypted file in the set, so a data-only restore never opens it |
| X OAuth token file | `stacks/brain/secrets/` (one file, mode 600) | no | include it; the refresh token rotates, so a copy older than the last refresh may be refused: the runbook says "authorise again" |
| TLS key and certificate | `stacks/brain/certs/` | no | HYPOTHESIS: created again by the one-shot certificate container; if so, not needed |
| Proxy state | schema `litellm` and the generated `litellm-config.yaml` | yes, inside the dump | today log rows only: 0 stored models, 0 virtual keys, 0 config rows [Q26]. If S-210 adds virtual keys or stored credentials, the dump is readable only with the proxy's key: dump and secrets file are then restored as a pair of the same night |
| Other volumes | `brain_aria_data` and `brain_aria_logs` (0 B), `brain_certs` (unused), `brain_openclaw_data` (198 MB, attached to no container; by its name the retired gateway's) [Q43] | no | nothing to include; decide once about the last one |
| Repository working tree | this disk | no | committed code is on the remote; uncommitted and untracked files are not, including today's review folder and `aria_souvenirs`, which is mounted into the API and is not in the tar: add a git bundle and the list `git ls-files -m -o --exclude-standard` |
| Host job definitions and the key the NAS job uses to log in | `deploy/mac/`, the user's launch agents | no | definitions are in the repository; the login key belongs in the secrets file |
| Local model files | Ollama and MLX stores | no | they can be downloaded again; record their digests, because another build of the embedding model invalidates stored vectors (decision 13) |
| Manifest | new | no | file list with SHA-256 and sizes, `count(*)` of all 44 tables, schema step, versions of PostgreSQL and pgvector, repository commit, model digests; stays in clear so integrity is checked without the key |

**Encrypting so that the Mac can write and a reader of the NAS cannot read.** Public-key encryption to recipients: `pg_dump -Fc … | age -R recipients.txt > aria_warehouse.dump.age` [U16, U8]. The Mac holds only the public recipients. It can produce a set and cannot open an old one, so a process that reads the backup script or the vault gains nothing, and a reader of the NAS sees ciphertext. Two recipients: the owner's identity, kept off the Mac and off the NAS, and a second recovery identity in another place; age encrypts one file to several recipients and accepts passphrase-protected identity files [U16]. The nightly SHA-256 comparison keeps working on the encrypted files (`aria_backup.sh:288-291`). A passphrase stored beside the backups would repeat today's pattern, where the NAS password sits in the file that the job reads. If the secrets become one file encrypted with SOPS and age, as the lead proposes, that file is the backup item: the same recipients, no second mechanism. What the owner must hold outside the Mac and the NAS to restore everything is then one thing, the private identity.

**Retention on the NAS.** One encrypted set a night is about 0.7 GB today instead of 2.06 GB [Q40]. Keep 30 daily and 12 monthly sets (review 4): 42 sets, about 29 GB at today's size, against about 62 GB added every month now. Prune only after the newest set is verified. The NAS user can delete, so a compromised Mac can remove backups: prefer snapshots or pruning on the NAS side (question 11). The window also bounds what "forget" means: a forgotten conversation stays in older sets until the last monthly set that contains it expires. Old secrets files in old sets stay usable until the key they hold is revoked at the provider; the rotation runbook must say "revoke", not only "replace".

**Restore drill as a scheduled check (D-1).** Monthly, on a machine that is not production: fetch the newest set; compare hashes with the manifest; decrypt with the identity; `pg_restore` into an empty PostgreSQL of the same major version with the recorded pgvector image; `ANALYZE`; compare `count(*)` of all tables with the manifest; check `indisvalid`; run five fixed queries, one of them a vector search with expected results; unpack `aria_memories` and compare the file count; open the secrets file and check that the expected names are present, names only; start the API against the restored database with dummy provider keys and read `/health`. Record date, set, duration and result where the collector of S-240 can read them; alert when the last success is older than 35 days. The drill is also the first rehearsal of a cold start and the first measurement of restore time. The drill needs the private identity, so it cannot run unattended on the Mac; that is intended.

**What a secrets store adds to the data model.**
- Nothing secret in PostgreSQL. One column allows it today: `llm_models.litellm_api_key` is documented as "'os.environ/VAR' or raw key" (`src/api/db/models.py:1237`). Its six rows hold three environment references, two empty strings and one ten-character literal on the local model row (classes and lengths only [Q25]). Rule for S-253: references only, checked on write and by the data-health row.
- An audit of rotations exists and is unused: `aria_engine.api_key_rotations` (`models.py:640`), with a route (`src/api/routers/operations.py:300-329`) and a page (`src/web/app.py:511`). Its 13 rows all name one service, were written by `system` between 2026-02-24 and 2026-03-10, the dates of the integration suite, and record no real rotation (HYPOTHESIS for "fixtures" [Q24]). Use it: one row per rotation with the secret's name, reason, operator and time; never a value or a hash of a value.
- A names-only secrets catalog in the repository: name, which containers need it, rotation interval. It follows the catalog pattern, generates the per-container delivery and is the least-privilege map; it has no database projection.
- The database half of least privilege is D-7: one superuser role serves 26 sessions of every service [Q36], so one password opens every table to every container that holds it. Rotating it is an `ALTER ROLE` plus a recreation of every client, in the window.
- A vault container would add a storage volume to the backup set and an unseal key that must not be in it, inside a VM with about 33 MiB free (lead's figure). From this seat: not yet.

**On the lead's order.** (a) Step 4 (encrypted backups, retention, drill) moves to the front: it needs no container change and it is the rollback of every other step. (b) Step 2: the X token is state that the application rewrites; its mount is read-write (`stacks/brain/docker-compose.yml:571`), so it does not fit a read-only secret mount. Treat it as a small store with its own line in the backup set and the retention list. Secret files also stay outside `aria_memories` and outside every path that the tar includes. (c) Step 5: "exposed" includes what is inside the clear-text dumps: the role password verifiers in the globals file, and any key that was ever written into stored text; review 4 counted one key-like string in `session_messages`, which is then in every dump since. (d) Step 6: with FileVault off, the seven local sets and the live database volume are readable from a removed disk. Ticket 1 below protects the sets; only disk encryption protects the live volume.

**Rewording of constraint 2, data part.** "No secret value is stored in code, in the repository tree, in a database table, in `aria_memories/` or in clear in any backup. Every secret has one name in the secrets catalog and one encrypted source; `.env` holds settings that are safe to read."

**Verdict: SUPPORT WITH CHANGES.** Tickets I would write:
1. *Encrypted backup set: one custom-format dump, secrets file, token file, git bundle, manifest, age recipients, NAS retention 30 daily and 12 monthly.* Size M. First: before S-154 and before any change in secret delivery. It contains D-2.
2. *Restore drill as a scheduled check, with an expiring approval marker and an alert.* Size M. Directly after ticket 1; gate for S-154, S-178, S-209 and the secrets migration. It is D-1.
3. *Names-only secrets catalog, rotation rows in `api_key_rotations`, references only in `llm_models`.* Size S. With the lead's step 2 and S-253.
4. *Database roles per service.* Size M. In the maintenance window with S-209. It is D-7.

## Autonomy and capabilities (owner decisions D-11 and D-0)

"D-11" and "D-0" here are the owner's decisions; the missing tickets of this report are D-1 to D-10. From the data seat both decisions make the model larger, not stricter: eight small tables and about thirty nullable columns, no refusal. Each item below is a tool or a record for her; she keeps working as today without any of them.

| Requirement | Shape | Cost |
|---|---|---|
| Two marks on a criterion | `ticket_criteria` holds `met_by_agent` with agent, run, time and note, and `check_result` (`not_run`, `pass`, `fail`, `error`) with evidence reference, hash and time. Neither overwrites the other. A check runs on request or at close; its result goes back to her before the close is final, and the close event stores both marks as they stood. A contradiction is an event for her and for the operator. Close outcomes include `specified_not_live`. A migrated tick is "met according to Aria, check not run", so no legacy state is needed | about eight nullable columns; one event per check |
| History of criteria | every add, reword and removal is a `ticket_events` row with old and new text, actor and run. A criterion has a `revision`; a mark records the revision it refers to; removal is a flag, so numbers and evidence stay. The coordinator revises; a worker cannot reword a ticket assigned to it, which is a rule on workers, not on her | two integers; events |
| Sprint and epic | `sprints` (name, aim, dates, state, review note, created by) and `tickets.sprint_id`; an epic is a ticket of type `epic` that its children point to. `sprint_create`, which posts to a missing route today (review 8a), gets a row behind it. Changes of membership are events | one table of tens of rows a year; one key |
| Her order and her queue | `tickets.queue_rank` (a sparse number, so a move updates one row; the present board read rewrites the archived goals on every call, review 8a and [Q3]), `pinned_at`, `dispatch_state` (`none`, `queued`), `dispatch_mode` (`now`, `when_room`), `queued_by_run`; `agent_queue_state` (agent, paused, reason, by whom). The dispatcher's query has no fallback to priority: what she did not queue is not started. `progress_by_agent` stays a column she sets | six columns; one table of at most 12 rows |
| Her schedule and her wake-ups | `agent_schedules` (owner agent, kind `recurring_ticket` or `wake_up`, rule, template, enabled, `next_fire_at`), separate from `cron_jobs`, which stays the projection of the operator's file. A fire writes a ticket or a wake under a unique key (schedule, fire time), so a restart cannot fire twice. `wake_subscriptions` (agent, event type, scope, delivery) and `wake_queue` (subscription, event, delivered run and time): delivered once, kept across a restart, several events become one wake. A fire without room in her allowance waits, with that reason visible. `runs.schedule_id` gives the cost of each schedule | three tables; tens of rows a day; delivered rows kept 30 days |
| Allowance (a token bucket per class) | The level is computed, not stored: the share of the day accrued for the class, minus the requests counted from per-attempt usage rows (S-166), plus adjustments. `quota_days` (quota key, UTC day, limit, the two reserves, refill shape, the `blocked_until` of S-146, the provider's own remaining count when an error reports it) replaces the table of S-146; `allowance_adjustments` is append-only (release of an unused reserve, a grant, each with a reason); `model_usage.allowance_class`. "Left today" and "used by this cycle" (by `run_id`) are counts over at most about 2,000 rows a day | one nullable column on 184,953 rows, no rewrite [U4]; one row a day; a few adjustment rows |
| Deferred tool loading | The set an agent carries by default is derived from its own calls in `skill_invocations` over a window from the catalog, plus her pins, plus a small core. It is stored in `aria_engine.agent_tools` (`models.py:1193`, 0 rows [Q5]) with `source` (`usage`, `pinned`, `core`), `last_used_at`, `uses_30d`, and refreshed nightly, so the tool list in a prompt is stable within a day. A load on demand is recorded as a call and enters the set at the next refresh. Daily roll-ups per agent and tool are kept without limit, so "her usage shows she has moved on" can still be answered after raw rows expire. For documents, the path must be recorded on file-tool calls; no column holds it today | three columns on an existing table; one nullable column on `skill_invocations` |
| Lessons from events | reuse `aria_data.lessons_learned` (157 rows, unique pattern key, `occurrences`): a nightly SQL job upserts by a deterministic key, from structured event fields only. New columns: `origin` (`derived`, `reflection`, `operator`, `legacy`), `rule_id`, `derived_from`, `last_seen`, and the validity columns of S-155. The weekly reflection writes rows with `origin = 'reflection'` and its run | about seven nullable columns; tens of rows |
| Autonomy list | A file the operator edits (a December gate), projected read-only and served in her packet: capability, level (`free`, `inform`, `ask`), and the condition to widen as a named metric, a threshold and a window. The metrics are daily rows computed from the two marks (verified completions, contradictions). A change of level is a logged row and a notice to her | one file, one projection, about 10 metric rows a day |
| Questions, patches, notes | A question to the operator is a ticket of type `question`; the answer is an event with a reason and an expected time. A patch is a ticket whose criterion "tests pass" has a check of kind `sandbox_test`, with the snapshot commit and the hash of the result. Notes-to-self, if Najia grants them, are versioned rows per agent with their size in the limits group, not a file under `aria_mind/` | no new table for the first two; one small table |

**Verdicts re-read under D-0 and restated** (the ticket table carries the new wording).
- Removal became adapter, repair or deferred loading: S-225, S-229, S-250, S-238, S-169, S-170, S-236. Usage decides, and it can be measured today [Q45]: in 30 days the `goals` skill had 216 calls, `sprint_manager` 156, the task tools 23, the checkpoint tools 8, `delete_goal` 4, and the hourly-goal tools 0 (last call 2026-11-04). Only the last family meets "her usage shows she has moved on".
- Refusal became information: S-222 (two marks), S-155 (recall follows the correction, the old row stays readable, she can contest), S-153 (the old argument is accepted and answered; a repeat raises a counter on the kept row), S-156 (what is not injected stays reachable), S-257 and the caps of the ticket module (a long text is kept in full by reference).
- A capability that would have gone: S-167, because no registered tool reads a session's messages [Q46], and S-158, because the purge can shrink the newest checkpoint. Both now carry a condition. Checkpoints as real snapshots (a header row and item rows, the last 20 kept, about 60 KB each at 135 live rows, an estimate) would give her more than the stamp she has today.
- Deletion became "durable rows first": S-178 (runs, events and lessons exist before a transcript expires, and she can place a hold) and S-154 (the kept row carries the merged count and she gets a notice).
- Missing tickets: D-5 answers only an identical repeated call with the first result and says so; D-6 maps her `delete_goal` to "archived with a reason", which she can undo.

**Where I disagree, and what conflicts with D-0 for Najia to decide.**
1. "Additive" should not mean two stores of work state. Her goal and sprint tools stay; the `goals` table does not stay as a second place of truth. The tools write the one ticket store through adapters, and her ids stay valid in `legacy_ref`.
2. A stored token balance would be a second count of the same requests and could disagree with the usage rows. Compute the level; store only the adjustments.
3. Without the check mark, "earned widening" has nothing to measure. The two marks make point 6 of D-0 possible; neither is a veto.
4. For Najia: (a) the scope policy of S-175 withholds personal rows from her scheduled sessions; no incident was observed, review 4 records a risk. (b) S-152 is a hard stop on the publisher that D-0 does not name; observed harm: one post without a writer's draft on 2026-12-15 (S-152, Problem 5). (c) S-177 and the windows of S-178 delete what she can read today; they are the owner's privacy and disk decisions. (d) The first marking of 3,548 rows as superseded (M2) is made by the operator; with the restated S-155 she reads the reason and can contest each row.
