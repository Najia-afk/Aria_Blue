# S-153: Seeding never stores a duplicate, and says what happened
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 2 | **Phase:** 2 (deploy batch 2, additive schema)
**Status:** Implemented in clone `b2-b`, branch `s12/b2-b`, commit `e4c18b7` (2026-12-18), on the council's nine decisions. Not deployed.

## What this changes for Aria
- `api_client__seed_memories` keeps its name and both arguments. From this deploy an item (a thought, an activity, an archived session) whose text is already stored for its source is never stored again, whatever `skip_existing` says.
- `skip_existing` stays accepted with `true`, `false` or null, so a call that passes it keeps working; it no longer switches anything. When she passes `skip_existing=false` the answer carries one more field, `note`: "skip_existing=false was accepted and has no effect: de-duplication is always on. Items already stored and not stored again: N." The description of the argument in her tool list says the same.
- The answer keeps its four keys and their meaning (`seeded`, `skipped`, `errors`, `sources`). `skipped` counts what it counts today with `skip_existing=true`: items too short to store and items already stored. A first, successful seed answers exactly as today.
- An argument the tool does not have is answered with a sentence that names the two it takes, before anything is sent. Until now such a call ended in the engine's argument-binding error.
- A semantic write of a text already stored for the same source (every caller of `store_memory_semantic`: pattern detection, consolidation, compression, topic synthesis, the sentiment skill, the research pipeline) succeeds and returns the id of the row that holds it, with `stored: true, duplicate: true`. Nothing is inserted, nothing is embedded again, the existing row is not changed. A first store answers `{"id", "stored": true}` as today.
- To know before the deploy: the key is source and text, nothing else. A caller that writes one short text with different metadata gets one row. The sentiment skill writes `Sentiment: <emotion> (v, a, d)` and puts the message excerpt in the metadata (`aria_skills/sentiment_analysis/__init__.py:818-833`): the excerpt of a repeated reading is no longer kept in semantic memory. The structured history in `sentiment_events` is not touched.
- One sentence of the `memory_bridge` job text changes: it no longer passes the switch (Fix 5). The brain heartbeat stops passing it too. Both work before and after any restart, because the argument stays accepted.
- Nothing is withdrawn. No existing memory row is deleted, changed or re-embedded.

Baseline for every line number and BEFORE block: branch `s12/b2-b` at `fbb2185` (tag `pre-s12-programme` plus S-288, S-282, S-144, S-150, S-281, S-151, S-216, S-145, S-277, S-287, S-289, S-220a). Database figures are read-only readings of 2026-12-18 by the first author of this ticket and by the reviews; the implementing agent connects to no database and has not re-read them.

## Problem
- `POST /analysis/seed-memories` takes `skip_existing: bool = True` (`src/api/routers/analysis.py:436`). Its three de-duplication checks run only under `if skip_existing:` (`:469-482` thoughts, `:543-556` activities, `:635-646` archived sessions). With `false` every candidate is embedded and inserted again (`:495`, `:583`, `:686`).
- The switch is offered to the model in the tool schema (`aria_skills/api_client/skill.json:823-826`) and passed through by the client (`aria_skills/api_client/__init__.py:1705`, `:1716`).
- No caller in the repository passes `false`: the `memory_bridge` job text (`aria_mind/cron_jobs.yaml:385`), the brain heartbeat (`aria_mind/heartbeat.py:691`) and the dashboard button (`src/web/templates/memory_explorer.html:561`) pass `true`, and the job text always did (`git log -G"skip_existing" -- aria_mind/cron_jobs.yaml`: `ef6cc84`, `8447883`, `be45633`, each with `true`). The `false` comes from tool calls: Review 1 found 23 archived assistant messages that call the tool with `skip_existing` false; the arguments of the calls are not logged (Review 2: hypothesis).
- `POST /memories/semantic` has no de-duplication: it embeds (`src/api/routers/memories.py:377-380`) and inserts (`:382-395`). The pattern skill calls it for up to 20 patterns on every run (`aria_skills/pattern_recognition/__init__.py:574-591`); brain consolidation calls it too (`aria_mind/memory.py:356`, `:376`).
- The existing check has no index of its own: `source = ... AND metadata->>'content_hash' = ...` (`analysis.py:476-477`, `:550-551`) is answered by `idx_semantic_source` (`src/api/db/models.py:751`), which returns every row of that source (165,827 scans; Review 1 finding 13: 165,796).
- An argument the tool does not have ends in the registry's binding error (`aria_engine/tool_registry.py:896`), which names no accepted argument.

Evidence:
- Two readings on 2026-12-18: 37,521 rows, of which 26,678 repeat an earlier row of the same source and text (71 %); later 37,533 rows holding 10,852 distinct `(source, md5(content))` pairs (26,681 repeats). Review 1 finding 4, rows against distinct texts per source: `seed_thoughts` 14,844 / 5,036, `seed_activities` 13,475 / 1,924, `seed_archived_sessions` 3,927 / 409, `memory_consolidation` 2,032 / 1,121, `pattern_recognition` 1,871 / 1,043.
- 9,254 rows were written on 2026-12-02 between 09:00 and 11:00 UTC, the hours of 11 `api_client__seed_memories` calls (Review 2 sections A, B and finding 8). With the switch on, seeding is clean (478 seeded rows since 2026-12-14, 0 duplicates); the write route still repeats: 66 of 140 pattern rows and 80 of 113 consolidation rows since then copy an earlier row (Review 2 section B).

## Root Cause
1. De-duplication is a parameter in the model's tool schema, and when it is false the route inserts every candidate again (`analysis.py:469`, `:543`, `:635`).
2. The write route never looks for an existing row (`memories.py:362-402`).
3. The lookup key lives in JSON metadata that only seeded rows carry: 11,963 of 37,521 rows have no `content_hash`. The ORM also sends the JSON key as a bind parameter (`metadata ->> $n`), so an expression index on `metadata->>'content_hash'` would match only while PostgreSQL plans with the parameter values.
4. The archived-session check asks for the session id only (`analysis.py:641`), so two sessions that produce the same text are both stored.

## Fix
Design: the council's decisions, numbered as the lead gave them.
1. **One key at write time: `(source, md5(content))`,** computed by PostgreSQL from the stored text. It needs no metadata, covers the rows that exist today and matches an expression index in every plan type. The write route answers a repeat as a success, `{"id": <the row that holds it>, "stored": true, "duplicate": true}`, and inserts nothing. The seed route asks the same question for thoughts, activities and, after the session-id check it already has, archived sessions. The key holds no category, importance or metadata. While rows from before this ticket repeat a text, the id returned is the one PostgreSQL finds first.
2. **Additive (decision 0).** `skip_existing` stays in the manifest, in the client signature and on the route. The server no longer reads it for the decision; it reads it for one thing, the `note` of the answer. Removing it would make every call that still passes it fail at the registry's argument binding, so it is kept, and the client drops a null instead of sending it. An argument the tool does not have is answered by S-144's `_unknown_arguments`. Nothing in this ticket expects an error or a refusal for `skip_existing`.
3. **The index is not unique** and is created by the existing mechanism: one ORM `Index`, which `ensure_schema()` sends as `CREATE INDEX IF NOT EXISTS` at the API start. No statement is run by hand, no unique index, no constraint: a unique index would fail on the 26,678 existing repeats. Duration, limits and what happens on a failure: Fix 1.
4. **The two other callers are edited here:** the `memory_bridge` job text (prompt input: one sentence, with a reverse patch in Rollback) and `aria_mind/heartbeat.py:691`. The dashboard button keeps its URL: `aria-web` is not restarted in this batch and the parameter stays accepted.
5. **No existing row is deleted, updated or re-embedded.** A repeat costs one SELECT and no embedding request.
6. to 9. Tests: Fix 6. Checks after the restart and the `pg_dump` rule: Verification and Prompt. The sentence for the notice: Fix 7.

Limits that remain, on purpose. The index is not unique, so two identical writes that overlap in time (two seed runs at once, two identical tool writes in the same moment) can both be stored; the unique key is a follow-up (Dependencies). Thirteen other insert sites write semantic rows without this check (Dependencies); they are not touched.

### 1. The index: `src/api/db/models.py` and the init script
**INSERT** in `src/api/db/models.py` after line 751 (`Index("idx_semantic_source", SemanticMemory.source)`)
```python
# S-153: serves the write-time lookup "this source already holds this text". Deliberately not unique.
Index("idx_semantic_source_content_md5", SemanticMemory.source, text("md5(content)"))
```
**INSERT** in `stacks/brain/init-scripts/01-aria-data.sql` after line 441 (`CREATE INDEX IF NOT EXISTS idx_semantic_source     ON aria_data.semantic_memories(source);`); the script runs only on an empty data volume
```sql
CREATE INDEX IF NOT EXISTS idx_semantic_source_content_md5 ON aria_data.semantic_memories(source, md5(content));
```
- **How it is applied.** `ensure_schema()` runs at every `aria-api` start (`src/api/main.py:111`) and sends `CREATE INDEX IF NOT EXISTS` for every ORM index, each in its own savepoint (`src/api/db/session.py:227-233`), inside the one start-up transaction (`:172`). The statement: `CREATE INDEX IF NOT EXISTS idx_semantic_source_content_md5 ON aria_data.semantic_memories (source, md5(content))`. On an empty database the same loop creates it after the table. On later starts it is a no-op, like the other 160.
- **How long, on 37,521 rows.** The build reads every row once, computes `md5` of its text and sorts 37,521 short keys. A read-only query that does exactly this work (`EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF) SELECT source, md5(content) FROM aria_data.semantic_memories ORDER BY 1, 2`) took 129 ms on 2026-12-18 (first author's reading; the lead repeats it before the restart, Verification 6). The build adds the writing of about 1 MB (10,852 distinct keys of about 48 characters, each stored once; the index on `source` alone is 496 kB). Expected: about 0.2 s, well under one second.
- **Limits.** The statement runs under S-282's two limits: at most 5 s waiting for its lock (`SCHEMA_LOCK_TIMEOUT_MS`) and at most 60 s running (`SCHEMA_STATEMENT_TIMEOUT_MS`, `src/api/config.py:110-111`). The expected time is a three-hundredth of the second limit. The lock is SHARE on `semantic_memories`, held until the start-up transaction commits: writes to that table wait, reads do not. Only the API writes this table, and the API is the process that is starting. The statement itself waits for a transaction that is still writing to the table or for a manual `VACUUM` or `ANALYZE` of it; an ordinary autovacuum gives way after `deadlock_timeout` (one second by default).
- **If a limit is exceeded all the same,** the step is rolled back to its savepoint and reported as failed: the log line `Schema step failed [idx_idx_semantic_source_content_md5]` with `LockNotAvailable 55P03` or `QueryCanceled 57014` and the statement, the summary `Schema bootstrap: N steps ran, 1 failed`, and `schema_bootstrap.failed` in `GET /health/db` (status `degraded`). The API starts and the next start tries again. **The code works without the index**: the lookup is a plain predicate and names no index. Without it PostgreSQL uses `idx_semantic_source` and reads every row of that source, as the present check does: de-duplication stays exact, only slower. A `CREATE INDEX` inside a transaction is complete or absent: it cannot leave an invalid index. No `ANALYZE` is run: with default estimates the match on both columns is expected to be the cheapest path already, and Verification 7 checks it.

### 2. `src/api/routers/memories.py`: the write route answers a repeat with the row that holds it
**INSERT** after line 376 (the empty line that follows `    refuse_test_write(request, source=source)`), followed by an empty line
```python
    # S-153: one row per (source, text). A repeat is answered with the row that holds it and is not embedded again.
    duplicate = (await db.execute(
        select(SemanticMemory.id)
        .where(SemanticMemory.source == source, func.md5(SemanticMemory.content) == func.md5(content))
        .limit(1)
    )).scalar_one_or_none()
    if duplicate is not None:
        return {"id": str(duplicate), "stored": True, "duplicate": True}
```
`"stored": True` is deliberate: the text is in the store, and the client's `_stored_or_fail` (S-144) reads `"stored": False` as a failure. A write marked as a test is still refused first. A write repeated because its answer was lost (the client retries after a timeout or a 5xx) now returns the first row instead of a second one.

### 3. `src/api/routers/analysis.py`: the seed route always checks, and says what happened
**INSERT** before line 433 (`@router.post("/seed-memories")`), followed by two empty lines
```python
async def _already_stored(db: AsyncSession, source: str, content: str) -> bool:
    """S-153: whether this source already holds a row with exactly this text."""
    found = await db.execute(
        select(SemanticMemory.id)
        .where(SemanticMemory.source == source, func.md5(SemanticMemory.content) == func.md5(content))
        .limit(1)
    )
    return found.scalar_one_or_none() is not None
```
**BEFORE** — lines 469-482 (thoughts; lines 543-556 are the same block with `"seed_activities"`)
```python
            if skip_existing:
                # ARIA-REV-116: Use content hash instead of fragile summary truncation
                content_hash = hashlib.sha256(content.encode()).hexdigest()
                exists = await db.execute(
                    select(func.count())
                    .select_from(SemanticMemory)
                    .where(
                        SemanticMemory.source == "seed_thoughts",
                        SemanticMemory.metadata_json["content_hash"].astext == content_hash,
                    )
                )
                if (exists.scalar() or 0) > 0:
                    skipped += 1
                    continue
```
**AFTER** (and the same with `"seed_activities"`)
```python
            if await _already_stored(db, "seed_thoughts", content[:5000]):
                already_stored += 1
                continue
```
**INSERT**, three places: before line 444 (the `"""` that ends the docstring); after line 654 (the `continue` of `if not content:`), preceded by an empty line; after line 719 (the `}` that closes the answer)
```python

    An item whose text is already stored for its source is never stored again (S-153).
    ``skip_existing`` is still accepted and no longer switches that off; with ``false``
    the answer says so in ``note``.
```
```python
            # Two sessions can produce the same text: one row per (source, text) here too.
            if await _already_stored(db, "seed_archived_sessions", content[:5000]):
                already_stored += 1
                continue
```
```python
    if not skip_existing:
        # The switch is still accepted and no longer switches anything: the answer says so.
        answer["note"] = (
            "skip_existing=false was accepted and has no effect: de-duplication is always on. "
            f"Items already stored and not stored again: {already_stored}."
        )
    return answer
```
| `analysis.py` line | BEFORE | AFTER |
|---|---|---|
| 449 | `skipped = 0` | `skipped = already_stored = 0` |
| 506 and 596 | `"content_hash": content_hash if skip_existing else hashlib.sha256(content.encode()).hexdigest(),` | `"content_hash": hashlib.sha256(content.encode()).hexdigest(),` (the value it has today) |
| 635 | `if skip_existing:` | line removed; lines 636-646 lose four leading spaces: the session-id check always runs |
| 645 | `skipped += 1` | `already_stored += 1` |
| 710 | `return {` | `answer = {` |
| 712 | `"skipped": skipped,` | `"skipped": skipped + already_stored,` |

`content[:5000]` is the text the row stores (`:496`, `:584`, `:687`), so the comparison is made on the stored text. Rows added earlier in the same run are seen, because the session flushes them before the lookup. `skipped` keeps its meaning, so the dashboard toast (`memory_explorer.html:563`) shows the numbers it shows today with `skip_existing=true`. The parameter stays on the route (`:436`).

### 4. `aria_skills/api_client`: the tool keeps the argument and answers one it does not have
| File:line | BEFORE | AFTER |
|---|---|---|
| `skill.json`:825 | `"description": "Skip records already seeded (default: true)"` | `"description": "Still accepted, no effect: de-duplication is always on and an item already stored is never stored again. With false, the answer's note says so and counts the items already stored."` |
| `__init__.py`:1705 | `self, limit: int = 100, skip_existing: bool = True,` | `self, limit: int = 100, skip_existing: bool \| None = True, **kwargs,` |
| `__init__.py`:1716 | `params={"limit": limit, "skip_existing": skip_existing},` | `params=params,` |

**INSERT** in `seed_memories`, three places: after line 1711 (the last line of the docstring text), after line 1712 (`"""`), after line 1713 (`try:`)
```python

        S-153: an item already stored is never stored again. ``skip_existing`` is still
        accepted and no longer switches that off; with false the answer says so in ``note``.
```
```python
        if refused := self._unknown_arguments(self.seed_memories, kwargs):
            return SkillResult.fail(refused)
```
```python
            params: dict[str, Any] = {"limit": limit}
            if skip_existing is not None:
                params["skip_existing"] = skip_existing
```
A call without the argument sends `skip_existing=true` as today; `false` is sent, so the route can say so; a null is not sent (it used to be sent empty, which the route answers with 422). An unknown argument answers `seed_memories was not run and nothing was written: it does not take 'force'. It accepts: limit, skip_existing.` `store_memory_semantic` is not edited: it already passes the route's answer through `_stored_or_fail`, for which a repeat (`stored: true`) is a success.

### 5. The two other callers
`aria_mind/cron_jobs.yaml` line 385, the `text` of `memory_bridge`. One sentence changes; in the file each `"` of it is written `\"`. Nothing else in the line, the job or the file changes.
- **BEFORE:** `1. api_client__seed_memories({"limit": 100, "skip_existing": true}).`
- **AFTER:** `1. api_client__seed_memories({"limit": 100}).`

`aria_mind/heartbeat.py` line 691
- **BEFORE:** `            seed_result = await api.seed_memories(limit=memory_seed_limit, skip_existing=True)`
- **AFTER:** `            seed_result = await api.seed_memories(limit=memory_seed_limit)`

Both callers get the same behaviour from the API before and after this ticket: without the argument the client sends `true`. The job text reaches the scheduler at the `aria-api` start, which copies a changed text into the job row (`src/api/cron_sync.py:137-169`).

### 6. Tests (as built; the code is in the commit)
**NEW FILE** `tests/unit/test_semantic_write_dedup.py` (139 lines). Both tests run the real routes with the real ORM models (patched in as `tests/unit/test_goal_list_order.py` does) on a session that keeps the rows the routes add and answers the statements they send; the lookup is answered from its bound source and text. Both end with `_asked_as_the_index_is_built(store)`: every lookup sent reads `… WHERE aria_data.semantic_memories.source = … AND md5(aria_data.semantic_memories.content) = md5(…) LIMIT …`.
- `test_a_repeated_write_returns_the_existing_row_and_another_text_or_source_is_stored`, through `POST /memories/semantic`:
```python
    first = write("Pattern detected: topic_recurrence")
    assert first == {"id": str(store.rows[0].id), "stored": True}   # a first store answers as before S-153
    assert write("Pattern detected: topic_recurrence") == {**first, "duplicate": True}
    assert len(store.rows) == 1 and routes.embed.await_count == 1   # nothing inserted, nothing embedded again
    other_text = write("Pattern detected: sentiment_drift")
    other_source = write("Pattern detected: topic_recurrence", source="memory_consolidation")
    assert len({first["id"], other_text["id"], other_source["id"]}) == 3 and len(store.rows) == 3
```
- `test_seeding_stores_each_text_once_whatever_skip_existing_says`: three thoughts (two share a text), one activity, two archived sessions that produce one text under two ids; `read` is `{"errors": 0, "sources": {"thoughts": 3, "activities": 1, "archived_sessions": 2}}`:
```python
    assert await seed() == {"seeded": 4, "skipped": 2, **read}   # a first seed: the four keys it has always had
    assert sorted(row.source for row in store.rows) == ["seed_activities", "seed_archived_sessions", "seed_thoughts", "seed_thoughts"]
    assert await seed(skip_existing=False) == {"seeded": 0, "skipped": 6, **read, "note": NOTE.format(6)}
    assert await seed(skip_existing=True) == {"seeded": 0, "skipped": 6, **read}
    assert len(store.rows) == 4 and routes.embed.await_count == 4   # nothing inserted, nothing embedded again
```
**APPEND** `tests/skills/test_api_client.py` (27 lines): `test_seed_memories_still_takes_skip_existing_and_passes_the_answer_on` (`false` is sent and the answer with its `note` is passed on as a success; no argument sends `true`; null sends nothing) and `test_the_engine_runs_seed_memories_with_skip_existing_and_answers_an_unknown_argument` (through `ToolRegistry.execute`: `skip_existing=false` succeeds; `force=true` answers `does not take 'force'. It accepts: limit, skip_existing.` and no request is sent).
**APPEND** `tests/unit/test_schema_bootstrap.py` (10 lines): `test_duplicate_lookup_index_is_one_plain_step_and_its_failure_is_reported_while_the_start_goes_on`: `ensure_schema()` sends the statement of Fix 1 exactly once; when it fails on the lock limit the report holds `{"step": "idx_idx_semantic_source_content_md5", "error": "LockNotAvailable 55P03"}` and the bootstrap still completes.

### 7. The lines for the deploy notice (the lead owns the file and its wording)
One sentence in her tool vocabulary. The old and new sentence of the manifest are the first row of Fix 4; those of the job text are in Fix 5.
> `api_client__seed_memories` used to store every item again when called with `skip_existing=false`; it now never stores a text that its source already holds, whatever `skip_existing` says (the argument is still accepted), and when you pass `false` the answer's `note` tells you that it had no effect and how many items were already stored.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | The index is an ORM `Index`; the two lookups are ORM statements in the API routes; the client change is in `api_client`. No SQL in a skill; no skill is edited. |
| 2 | .env for secrets | ❌ | No secret and no setting. |
| 3 | models.yaml single source of truth | ❌ | No model name. A repeat sends no embedding request. |
| 4 | Docker-first | ✅ | The index is created by `ensure_schema()` at the `aria-api` start, and by the init script on an empty volume. No compose file, Dockerfile or lock file is touched. Tests run in the host venv with explicit paths. |
| 5 | aria_memories only writable path | ❌ | No file is written. |
| 6 | No soul modification | ✅ | `aria_mind/cron_jobs.yaml` (one sentence) and `aria_mind/heartbeat.py` (one call) are edited. `SOUL.md`, `IDENTITY.md` and `aria_mind/soul/` are not. |

Decision 0: nothing is withdrawn, no gate is added, and the server tells her what happened (`note`, `duplicate`). Schema: one non-unique index, no column, no constraint, nothing dropped or rewritten; the code at the rollback tag still inserts into the table. Text that enters a prompt: the manifest sentence, the job sentence and the `note`, all written by the server; the `note` carries one number. No store is added, so no clean-up rule.

## Dependencies
- **S-282** (limits and visible failure in `ensure_schema()`) is in the baseline; Fix 1 relies on it. **S-144** is in the baseline: this ticket reuses its `_unknown_arguments`, and its `_stored_or_fail` reads the repeat answer as a success.
- **S-154** (one-time removal of the existing repeats, after a restore drill) can use the index to find its groups. Nothing here deletes a row.
- **Follow-up, to be written and numbered (after S-207 and S-154): the unique key.** Not run by hand; as schema steps: (1) a query proves zero repeated `(source, md5(content))` pairs; (2) `source` becomes NOT NULL (nullable at `src/api/db/models.py:742`; 0 NULL rows today); (3) `CREATE UNIQUE INDEX CONCURRENTLY` as a step outside the start-up transaction, checked through `pg_index.indisvalid`; (4) the index of this ticket is dropped. It turns the remaining race into a conflict that the four checked paths answer as a repeat (`memories.py:391`, `analysis.py:498`, `:575`, `:682` as built).
- **The thirteen insert sites without this check** (as built: `analysis.py:219`, `:289`, `:403`; `memories.py:646`, `:665`; `src/api/routers/sentiment.py:438`, `:634`, `:834`, `:982`, `:1318`, `:1411`, `:1492`; `aria_engine/memory_file_ingest.py:316`) belong to the same follow-up: one insert function for all seventeen. Their sources: `analysis_api`, `compression_api`, `compression_auto`, `conversation_summary`, `session_backfill`, `realtime_reply`, `backfill_session_messages`, `seed_sentiment_references`, `feedback_loop`, `auto_promote` and `aria_souvenirs_file`. By the figures above, all sources outside the five largest together hold about 65 repeats (1,384 rows, 1,319 distinct), so the figure of Verification 7 can still rise slowly through them. The sentiment routes store a label as the text (`Sentiment: <emotion> (v, a, d)`, `sentiment.py:825-828`) with the embedding of the message: before a unique key they need another text or another key.
- **S-155** must say what a write equal to a superseded row returns, because this check answers `stored: true` for it. **S-159**: souvenir chunks must carry their file and heading in the text, or identical sections of two files become one row once the ingest uses this key.
- Not done here: council seat 3 suggests a counter on the kept row at each repeat. That is an UPDATE per repeat, which decision 5 excludes; it belongs with the provenance model of S-155.
- Shared files: `memories.py` (S-144, S-145 and S-181a edit other lines); `tests/skills/test_api_client.py` and `tests/unit/test_schema_bootstrap.py` are appended at the end.

## Verification
```bash
# From the root of the clone. 1 to 5 are the implementing agent's; they were run on the commit with the output shown.
# 1. The tests of the ticket and of every edited file
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest -o addopts="" -q -p no:cacheprovider \
  tests/unit/test_semantic_write_dedup.py tests/skills/test_api_client.py tests/unit/test_schema_bootstrap.py tests/unit/test_memory_write_refusal.py tests/unit/test_tool_contracts.py \
  tests/unit/test_cron_jobs_agents_hold_their_tools.py tests/unit/test_memory_pipeline_runtime.py tests/unit/test_filtered_vector_search.py
# EXPECTED: 145 passed   (with the four edited source files at fbb2185 and the tests added: 5 failed, 140 passed)
# 2. The whole host suite, the architecture check, the suite under production's library versions
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/unit tests/skills tests/test_streaming_activity.py \
  tests/test_chat_activity_dom.py tests/test_backup_delivery.py -o addopts="" -q -p no:cacheprovider     # EXPECTED: 1365 passed
~/aria/.venv/bin/python tests/check_architecture.py | grep Summary                             # EXPECTED: 0 errors, 206 warnings (206 before)
~/.aria_clones/run_suite.sh engine "$PWD" S-153; ~/.aria_clones/run_suite.sh api "$PWD" S-153
# EXPECTED, for each: 1338 passed, 2 skipped   and   failing ids: 0
# 3. Decision 0: the argument is still where she uses it; the two callers no longer pass it
grep -c "skip_existing" aria_skills/api_client/skill.json aria_skills/api_client/__init__.py aria_mind/cron_jobs.yaml aria_mind/heartbeat.py
# EXPECTED: skill.json:1  __init__.py:4  cron_jobs.yaml:0  heartbeat.py:0
# 4. The job text: one line changed, and it holds the new sentence between its two unchanged neighbours
git diff --numstat fbb2185 HEAD -- aria_mind/cron_jobs.yaml; grep -c 'fresh data. 1. api_client__seed_memories({\\"limit\\": 100}). 2. api_client__create_activity' aria_mind/cron_jobs.yaml
# EXPECTED: 1 1 aria_mind/cron_jobs.yaml   then   1
# 5. The statement ensure_schema() will send (no database connection is made)
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x PYTHONPATH=src/api ~/aria/.venv/bin/python -c "
from sqlalchemy.schema import CreateIndex; from sqlalchemy.dialects import postgresql; from db.models import SemanticMemory
print([str(CreateIndex(i, if_not_exists=True).compile(dialect=postgresql.dialect())) for i in SemanticMemory.__table__.indexes if i.name == 'idx_semantic_source_content_md5'])" 2>/dev/null
# EXPECTED: ['CREATE INDEX IF NOT EXISTS idx_semantic_source_content_md5 ON aria_data.semantic_memories (source, md5(content))']
# 6. LEAD, before the restart (read-only; the implementing agent runs neither 6 nor 7)
Q() { docker exec -e PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=20000" aria-db psql -U admin -d aria_warehouse -P pager=off -c "$1"; }
Q "SELECT count(*) FROM pg_stat_activity WHERE application_name LIKE 'pg_dump%'"                  # EXPECTED: 0, otherwise the restart waits
Q "SELECT count(*) - count(DISTINCT (source, md5(content))) FROM aria_data.semantic_memories"     # note it: about 26,680 on 2026-12-18
Q "EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF) SELECT source, md5(content) FROM aria_data.semantic_memories ORDER BY 1, 2"   # the work of the index build. EXPECTED: "Execution Time" well under 1000 ms (129 ms on 2026-12-18)
# 7. LEAD, after the restart of aria-api
docker logs --since 10m aria-api 2>&1 | grep -E "Schema bootstrap|Schema step failed"            # EXPECTED: "Schema bootstrap: <n> steps ran, 0 failed" and no "Schema step failed"
Q "SELECT count(*) FROM pg_index WHERE NOT indisvalid"                                            # EXPECTED: 0
Q "SELECT indisvalid, indisunique, pg_get_indexdef(indexrelid) FROM pg_index WHERE indexrelid = 'aria_data.idx_semantic_source_content_md5'::regclass"
# EXPECTED: t | f | CREATE INDEX idx_semantic_source_content_md5 ON aria_data.semantic_memories USING btree (source, md5(content))
Q "EXPLAIN SELECT id FROM aria_data.semantic_memories WHERE source = 'seed_activities' AND md5(content) = md5('x') LIMIT 1"   # EXPECTED: names idx_semantic_source_content_md5 (before the restart: idx_semantic_source with a filter, or a Seq Scan)
Q "SELECT position('skip_existing' in payload) FROM aria_engine.cron_jobs WHERE id = 'memory_bridge'"   # EXPECTED: 0, the job row holds the new sentence (before the restart: 201)
Q "SELECT count(*) - count(DISTINCT (source, md5(content))) FROM aria_data.semantic_memories"
# EXPECTED: the figure noted in 6. Read again after the next memory_bridge run (every three hours) and the next day: seeding and the write route no longer raise it. A rise can only come from the thirteen other insert sites (Dependencies) or from two writes at the same moment; the next query attributes it, by source, among the rows written since the restart:
Q "SELECT n.source, count(*) FROM aria_data.semantic_memories n WHERE n.created_at > '<restart time, UTC>' AND EXISTS (SELECT 1 FROM aria_data.semantic_memories o WHERE o.source = n.source AND md5(o.content) = md5(n.content) AND o.id <> n.id AND o.created_at <= n.created_at) GROUP BY 1 ORDER BY 2 DESC"
# EXPECTED: no row for a seed_* source or a source written through store_memory_semantic (pattern_recognition, memory_consolidation, memory_compression, sentiment_analysis).
```

## Rollback
1. Code: `git revert` the integrated commit, or by hand restore every BEFORE text of Fix 1 to 5 and remove `tests/unit/test_semantic_write_dedup.py` and the two appended test blocks; then `docker restart aria-api` under the deploy rule. Do not restore whole files from the tag: other tickets of the batch edit them.
2. The job text alone: apply this reverse patch with `git apply` (checked: it applies to the new text and gives back the file of `fbb2185`; the same patch from git: `git diff -U1 e4c18b7 fbb2185 -- aria_mind/cron_jobs.yaml`), then restart `aria-api`, which copies the text into the job row. The old sentence keeps working with the new code.
```diff
diff --git a/aria_mind/cron_jobs.yaml b/aria_mind/cron_jobs.yaml
index acdafba..23b4ed8 100644
--- a/aria_mind/cron_jobs.yaml
+++ b/aria_mind/cron_jobs.yaml
@@ -384,3 +384,3 @@
     max_duration_seconds: 180
-    text: "MEMORY_BRIDGE: backfill recent activities and thoughts into semantic memory so pattern recognition, sentiment analysis and unified search have fresh data. 1. api_client__seed_memories({\"limit\": 100}). 2. api_client__create_activity({\"action\": \"cron_execution\", \"details\": {\"job\": \"memory_bridge\", \"estimated_tokens\": 50}}). Two tool calls, nothing else."
+    text: "MEMORY_BRIDGE: backfill recent activities and thoughts into semantic memory so pattern recognition, sentiment analysis and unified search have fresh data. 1. api_client__seed_memories({\"limit\": 100, \"skip_existing\": true}). 2. api_client__create_activity({\"action\": \"cron_execution\", \"details\": {\"job\": \"memory_bridge\", \"estimated_tokens\": 50}}). Two tool calls, nothing else."
     agent: memory
```
3. The index stays: `ensure_schema()` never drops one, the old code does not use it, and leaving it is harmless. To remove it the owner runs one write, outside the read-only wrapper: `docker exec aria-db psql -U admin -d aria_warehouse -c "DROP INDEX IF EXISTS aria_data.idx_semantic_source_content_md5"`. Data: nothing to undo. No row was deleted or changed. A repeat answered while the fix was live was never written; after a rollback the caller's next write stores it.

## Prompt for Agent
You implement S-153 in the clone you were given (a copy of the repository without a remote). Change code and tests only. Restart nothing, make no HTTP request, run no model call, connect to no database.

**Read first:** `src/api/routers/analysis.py` lines 430-719; `src/api/routers/memories.py` lines 362-402; `src/api/db/models.py` lines 731-755; `src/api/db/session.py` lines 126-159 and 162-281 (how a schema step runs and fails); `aria_skills/api_client/__init__.py` lines 266-288 (`_stored_or_fail`, `_unknown_arguments`) and 1704-1720; `aria_skills/api_client/skill.json` lines 813-829; `aria_mind/cron_jobs.yaml` line 385; `aria_mind/heartbeat.py` line 691; `tests/unit/test_goal_list_order.py` and `tests/unit/test_schema_bootstrap.py` (how a route and the bootstrap are tested without a database).

**Steps**
1. Apply Fix 1 to 5, each file from the bottom upwards. Find a BEFORE text or an anchor line by its text; if it does not match exactly, stop and report what the file holds.
2. Write the tests of Fix 6: the new file, and the two blocks appended at the end of the two existing files.
3. Run Verification 1 to 5 and compare with EXPECTED; the ticket is done when they match. Commit once: `S-153: seeding never stores a duplicate, and says what happened`. Verification 6 and 7 are the lead's, around the restart.

**Do not** remove `skip_existing` anywhere or make any call fail because of it; create the index by hand, make it unique or add a constraint; delete, update or re-embed a row; touch the thirteen other insert sites, the dashboard template or any other sentence of the job text.

**Constraints that apply:** (1) the lookup and the index stay in the API and ORM layers; (4) the index goes through `ensure_schema()`; no compose command, never `pytest tests/`; (6) under `aria_mind/` only the one sentence and the one call.

**Deploy (lead):** with batch 2, after S-282 is live, outside 17:30 to 19:00 UTC and with no job running. First Verification 6: **no `pg_dump` may be running at the restart** (`SELECT count(*) FROM pg_stat_activity WHERE application_name LIKE 'pg_dump%'` returns 0). It is the rule of the wave for every restart that carries schema statements: a dump holds a lock on every table until it ends, and the column steps of the same start-up transaction would each wait their 5 s for it and be reported as failed. Then `docker restart aria-api` (the start builds the index, loads the manifest and copies the job text), then `aria-engine` with the batch, then Verification 7. `aria-brain` needs no restart: until its next one the heartbeat passes `skip_existing=True`, which is accepted. The notice of the batch carries the sentence of Fix 7 and the two old and new sentences. Never a bare `docker compose up -d`.
