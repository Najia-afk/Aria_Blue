# Review 1 — Memory architecture (2026-12-18)

**Verdict**

1. Storage is healthy: 37,521 semantic vectors, all 768-d and unit-norm, zero zero-vectors, one valid HNSW index, 0 invalid indexes; the main embedding path refuses to store a fake vector.
2. Content is mostly noise: at least 26.7k rows (71%) are exact duplicates, 86% are machine traces or templates; the curated souvenirs are 1.5% of rows, not ingested since 2026-09-26, and almost never retrieved.
3. Retrieval serves cron traffic: 380 of 381 sessions in the last 3 days were cron or delegated. Recall uses the job contract as the query, and the archive recall injects copies of that same contract.
4. Several paths still fail silently, the same class as the 2026-12-13 bug: writes containing the word "test" are dropped with HTTP 200, filtered vector searches return nothing, one search backend reads a key that does not exist.
5. The current-goal pointer exists as 6 live conflicting copies across two stores. Nothing is ever expired or forgotten. Most fixes are small; no new storage system is needed.

**Method.** Code read at the cited lines; DB through the read-only wrapper; `docker logs` for aria-api (72 h) and aria-brain (96 h). No LLM call, no POST.

**Corrections to the brief.** Three "known" row counts came from `pg_stat_user_tables.n_live_tup`, which is not a row count for tables that were never analysed. `count(*)` gives: `knowledge_entities` 184 (not 17), `knowledge_relations` 118 (not 9), `lessons_learned` 157 (not 0; all created 2026-02-11 to 02-24).

**Side effect of this review (disclosure).** `GET /api/memory-cache/analytics` is not a pure read: it inserts a metrics row (`src/api/routers/memories.py:1606-1633`). I called it 9 times before reading the handler. Four rows appeared in `aria_data.cache_metric_snapshots` between 13:41 and 13:50 UTC; at least 2 and at most 4 are mine. Same effect as opening the Memory Cache dashboard page. No memory content was touched. I did not call it again and did not try to remove the rows.

## Map

| Store | Purpose as built | Writers | Readers | Rows / size | Lifecycle | Embedded |
|---|---|---|---|---|---|---|
| `aria_data.memories` (key-value) | Named durable values, control keys | `api_client__set_memory` (552 calls / 14 d), brain `MemoryManager.remember` | `get_memory` (882 / 14 d), `get_memories`, `/memory-search` ILIKE | 241 | Delete needs operator consent; no expiry; `updated_at` not maintained | no |
| `working_memory` | Short-term context with importance and TTL | `working_memory__remember` (695 / 14 d); scheduler write-back (never succeeds) | Scheduler injects top 8 into cron prompts; `recall`, `get_context`; brain cognition | 346, of which 211 expired | TTL only hides rows in `/context`; delete only by a dashboard button | no |
| `semantic_memories` | Long-term vector store | `seed-memories` (thoughts, activities, archived sessions) every 3 h, and from the brain heartbeat (frequency not determined); brain consolidation 4/day; pattern skill; `summarize-session`; souvenir ingest (manual); sentiment | Chat recall (top 5); `/memories/search`; `unified_search`; brain cognition; pattern detection (latest 200) | 37,521 / 246 MB | Never deleted; no dedup on the API write path; no decay in recall | yes, 768 |
| `thoughts` | Log of assistant output | Scheduler after "productive" cron jobs (392 of 438 in 7 d); `create_thought` (4 / 14 d); brain | `seed-memories`; reviews; `/memory-search` ILIKE | 5,228 | None | copied into semantic |
| `activity_log` | Action log (524 distinct action names) | `create_activity`, skills | `seed-memories`, `summarize-session`, brain consolidation | 18,226 | None | copied into semantic |
| `aria_engine.chat_messages` / `chat_sessions` | Live transcript | Chat engine | Context window | 1.6k / 14 MB | Moved to archive (cron > 1 d, others > 30 d) | column exists, never written |
| `chat_messages_archive` / `chat_sessions_archive` | Cold transcript | Prune jobs | Archive recall (ILIKE), `/archive-search`, archived-session seeding | 237k / 830 MB; 9.5k / 327 MB | Never deleted | column `vector(1536)`, never written |
| `session_messages` | Third copy of user/assistant text, for sentiment | Autoscorer every 60 s | Sentiment only | 50,223 / 65 MB | None | no |
| `sentiment_events` | Per-message sentiment | Autoscorer | Sentiment tools and dashboard | 50,223 / 62 MB | None | no |
| `knowledge_entities` / `_relations` | Organic knowledge graph (44 entity types) | `knowledge_graph__add_entity` (8 / 14 d) | `knowledge_graph__query` (62 / 14 d), `kg-search` | 184 / 118 | None | no |
| `skill_graph_*` | Generated skill and tool graph | `sync-skills` (regenerated 2026-12-14) | `graph_search`, skill-for-task, the "graph" backend of `unified_search` | 361 / 376 | Regenerated | no |
| `lessons_learned` | Error pattern to resolution | Nobody since 2026-02-24 | `/memory-search` ILIKE, dashboard | 157 | None | no |
| Files `surface/`, `medium/`, `deep/` | Heartbeat snapshots, 6 h health roll-ups, "promoted" entries | aria-brain heartbeat | No code reader (dashboard counts files) | 27 / 709 / 3,347 files | surface trimmed to 20; medium and deep never | no |
| Files `knowledge/consolidations/` | Brain consolidation JSON | aria-brain, 4/day | Weekly consolidation job lists 3 | 706 files | None | no |
| Files `logs/` | Work-cycle logs | `write_artifact` | Six-hour review reads the last 6 | 4,173 files / 17 MB | None | no |
| Other files (`memory/`, `work/`, `plans/`, `research/` ...) | Aria's working files | `write_artifact` (1,383 / 14 d) | `read_artifact` (3,604 / 14 d) | about 3,000 files | None | no |
| `aria_souvenirs/` | Curated archive | Sprints | Ingest into semantic | 627 eligible files, 581 rows | Manual ingest, last 2026-09-26 | first 6,000 chars per file |
| `tasks/lessons.md` | Real lessons store | Developers | Developers; whether Aria's `read_source` roots include it was not determined | 523 lines | Manual | no |
| `model_usage`, `skill_invocations`, `heartbeat_log` | Telemetry | Runtime | Dashboards | 185k / 193k / 25.5k | None | no |

```
WRITE PATH
 cron turn (aria-engine scheduler) --HTTP--> aria-api ChatEngine
   |- assistant answer[:500] -> POST /thoughts ("[job] ...")                 scheduler.py:809-833
   |- answer[:400] as dict   -> POST /working-memory -> 422, dropped         scheduler.py:836-854
   '- tools: set_memory (KV) | working_memory__remember | write_artifact | create_activity
 every 3 h  Memory Bridge job -> api_client__seed_memories -> POST /analysis/seed-memories
 also       aria-brain heartbeat -> seed_memories (frequency not determined) heartbeat.py:691
      latest N thoughts / activities / archived non-cron sessions
      -> dedup by metadata content_hash (only if skip_existing=true)
      -> embed content[:2000] (5 s, unvalidated) -> semantic_memories, importance by rule
 every 6 h  aria-brain consolidate() -> template text -> POST /memories/semantic
            (category consolidation / lesson) + files deep/promoted, knowledge/consolidations
 manual     POST /memories/ingest-souvenirs -> 1 row per file, first 6,000 chars
 every 60 s autoscorer: chat_messages -> session_messages -> sentiment_events
 prune      chat_sessions/messages -> *_archive (kept for ever)

READ PATH (one call per turn, both REST/cron and WebSocket)
 user or cron message --> _build_context                  chat_engine.py:956, streaming.py:1633
   1 stored system prompt + focus overlay
   2 retrieve_semantic_memories(message)                  memory_cache.py:396
        embed whole message (cache 30 min) -> 20 nearest by cosine,
        minus sentiment_reference / flagged rows -> exact-content dedup
        -> similarity >= 0.3 -> first 5 -> 500 chars each     (about 2.7k chars)
        no recency, no importance, no agent or session filter
   3 retrieve_archived_conversations(message)             memory_cache.py:502
        archive.content ILIKE '%<first 80 chars>%' -> newest 5 -> 400 chars each (about 2.3k chars)
   4 last messages of the session (window 50)
 cron only: scheduler prepends top 8 working-memory rows, 200 chars each     scheduler.py:705-737
 on demand: unified_search__search / semantic_search, get_memory, working_memory__recall
```

### What becomes a semantic memory

| Source tag | Trigger | Category | Importance (who decides) | Dedup | Text embedded | Rows |
|---|---|---|---|---|---|---|
| `seed_thoughts` | Memory Bridge every 3 h; brain heartbeat (`analysis.py:434-719`, line 485) | `thought_<category>` (80 categories) | Constant 0.6; 0.7 for two categories | Content hash, only if `skip_existing` | First 2,000 chars; 5,000 stored | 14,844 |
| `seed_activities` | Same call (line 559) | `activity` | 0.3 to 0.7 from the action name | Same | "Action: ... \| Skill: ... \| result preview" | 13,475 |
| `seed_archived_sessions` | Same call; latest 100 sessions that are not cron, swarm or subagent (line 610) | `archived_session` | 0.55 to 0.85 from session type and length | Original session id, only if `skip_existing` | Title, first 5 user messages and 3 answers, 300 chars each | 3,927 |
| `memory_consolidation` | aria-brain every 6 beats (`aria_mind/memory.py:341-388`) | `consolidation`, `lesson` | 0.7, 0.3 for telemetry, 0.85 for lessons | None | Template text | 2,032 |
| `pattern_recognition`, `analysis_api` | Pattern skill; `/analysis/patterns/detect` (`analysis.py:152-236`) | `pattern_detection` | Equal to detector confidence | Route updates by type and subject; skill inserts | "Pattern detected: ..." | 2,035 |
| `conversation_summary` | `summarize-session` (`memories.py:548-677`) | `episodic`, `decision` | 0.7 and 0.8 | None | Model summary of the activity log | 115 |
| `aria_souvenirs_file` | Manual endpoint | Folder name or `standalone` | 0.2 to 0.65 from folder date | Path and content hash | First 6,000 chars | 581 |
| Sentiment sources (6 tags) | Sentiment routes | `sentiment_reference`, `sentiment` | 0.3 to 0.9 | Varies | Message text | 501 |
| `compression_*` | Compression routes and skill | `compressed_<tier>` | 0.5 or 0.7 | None | Summary | 0 |

No row is written by a deliberate decision of the agent (finding 11). When embedding fails: the API route answers 502 (`memories.py:412-415`); seeding skips the row and retries only while it is still among the latest N (`analysis.py:486-490`); the sentiment routes store a zero vector (finding 12). There is no retry queue.

### Recall parameters

| Parameter | Value | Where |
|---|---|---|
| Query | The whole incoming message; for cron, contract plus working-memory block | `chat_engine.py:988`, `streaming.py:1658` |
| Minimum length | 10 characters | `memory_cache.py:403` |
| Candidates | 20 nearest by cosine distance (limit 5 x 4) | `memory_cache.py:440` |
| Filters | Not `sentiment_reference`, not `is_reference`, not `is_fallback_embedding` | `memory_cache.py:436-438` |
| Threshold | Similarity at least 0.3; never binding in practice | `memory_cache.py:393`, `452-455` |
| Ranking | Distance only; importance is selected but unused; no recency, no decay, no diversity | `memory_cache.py:432-441` |
| Budget | 5 memories x 500 chars, plus 5 archive excerpts x 400 chars | `memory_cache.py:493-499`, `535-549` |
| Session types | All: interactive, cron, delegated | `chat_engine.py:985-1003` |
| Working memory | Cron prompts only: top 8 rows, 200 chars each. Not injected into interactive chat | `scheduler.py:705-737` |
| On failure | Returns nothing; logged at debug level, so invisible in production logs | `memory_cache.py:488-490` |
| Recall log | Count and top similarity only; no ids | `memory_cache.py:482-485` |

### Lifecycle: what runs and what only exists as code

| Mechanism | Defined in | Runs? | Evidence |
|---|---|---|---|
| Memory Bridge (seeding) | `cron_jobs.yaml:382-386` | Yes, every 3 h | 1,444 runs; 88 tool calls in 14 d |
| Brain seeding | `aria_mind/heartbeat.py:691` | Not determined | No log line; calls are not attributed |
| Brain consolidation | `heartbeat.py:299-304`, `memory.py:210` | Yes, 4 per day | 32 log lines in 96 h, each "N entries, 4-5 summaries, 2-3 lessons, 14-17 promoted" |
| Weekly Memory Consolidation job | `cron_jobs.yaml:344-369` | Yes; last 2026-12-14, 119 s | Writes a summary file; its contract states that deduplication is unsupported |
| Memory compression | Skill; `analysis.py:269-430` | Barely | 2 skill calls in 14 d; `auto-run` has no caller; 0 `compressed_*` rows |
| Session archival | `src/api/main.py:328-394`; two cron jobs | Yes | 27 prune calls in 14 d |
| Surface trim to 20 files | `heartbeat.py:307-309` | Yes | 25 beat files present |
| Working-memory expiry delete | `working_memory.py:458-490` | Dashboard button only | 211 expired rows |
| Importance decay | `effective_importance` in the search response (`memories.py:499-504`) | Display only | Not used for ordering |
| DB maintenance job | `cron_jobs.yaml:371-373` | Disabled | Last run 2026-03-02 |
| Retention for archives, telemetry, sentiment, files | — | Does not exist | Finding 13 |

## Findings

**1. P0 — Writes that contain the word "test" are discarded and reported as success.** VERIFIED.
- What: `_contains_noise_name` returns true for any text matching `\btest\b`, `test-`, `test_`, `abc123`, `x: 1` and others (`src/api/routers/memories.py:54-85`). `POST /memories` and `POST /memories/semantic` then answer HTTP 200 with `{"stored": false, "skipped": true}` (`memories.py:229-230`, `409-410`); the knowledge graph does the same (`knowledge.py:361-362`, `387-388`). `api_client.set_memory` and `store_memory_semantic` wrap any 200 in `SkillResult.ok`, and `aria_mind/memory.py:356-388` counts the call as stored.
- Evidence: key-value store, 0 of 241 rows contain the word; working memory (no filter), 73 of 346; thoughts, 549 of 5,228. Semantic rows written through the API since October (3,369 from `pattern_recognition` and `memory_consolidation`): 0 contain it; rows written by paths that bypass the filter: 8.7% (`seed_thoughts`) and 32% (`seed_archived_sessions`).
- Why it matters: Aria works on code. Roughly one in ten things she tries to keep about testing, test results or a failing test is lost, and she is told it was saved.

**2. P0 — A filtered semantic search returns nothing or too little.** VERIFIED at SQL level with the live settings.
- What: `/memories/search` adds `category`, `source`, `min_importance` as SQL filters on top of an HNSW-ordered query with `LIMIT` (`memories.py:472-486`); `search-by-vector` does the same (`memories.py:528-536`). pgvector 0.8.2 runs with `hnsw.ef_search = 40` and `hnsw.iterative_scan = off`, so the index yields 40 candidates and the filter is applied afterwards.
- Evidence: plan is `Index Scan using idx_semantic_embedding_hnsw ... Filter: (source = ...)`. With 20 probe vectors and `LIMIT 5`: `source = aria_souvenirs_file` returned 0 rows for 18 probes (581 rows exist); `category = 'lesson'` returned 0 rows for all 20 (627 exist); `importance >= 0.7` came back short for 4.
- Why it matters: "search my souvenirs for X" answers "no results" while the rows are there. It also explains why the embedding-based sentiment classifier never decides: it searches `category = sentiment_reference` (`aria_skills/sentiment_analysis/__init__.py:257-281`), and 3,649 of 3,654 sentiment events in 7 days used the `llm` method.

**3. P1 — The current-goal pointer is stored 11 times and the copies disagree.** VERIFIED.
- What: the documents call the key-value tool "working memory": `aria_mind/HEARTBEAT.md:86-87` and `:173`, `TOOLS.md:49`, `SKILLS.md:219-221`. The work-cycle contract (`cron_jobs.yaml`, steps 2 and 13) names the keys but not the store. Working memory is unique on (category, key) only (`src/api/db/models.py:702`), and `GET /working-memory` does not filter expired rows (`working_memory.py:48-71`).
- Evidence: `active_goal_reference` has 10 rows in working memory (10 categories) and 1 in key-value. Six working-memory copies are not expired and point at six different goal ids. 75 working-memory keys exist under more than one category; 41 keys exist in both stores, including `active_focus_level`, `last_cycle_summary`, `last_review_summary`.
- Why it matters: which goal a work cycle picks depends on which tool and category the model happens to use. This is a direct cause of goal drift between cycles.

**4. P1 — The semantic store is 71% exact duplicates, created by a tool flag.** VERIFIED.
- What: `seed-memories` deduplicates by content hash only when `skip_existing` is true (`analysis.py:469-482`), and the flag is exposed to the model (`aria_skills/api_client/skill.json:814-829`). `POST /memories/semantic` has no dedup at all (`memories.py:396-437`); the pattern skill inserts a new row on every run (`aria_skills/pattern_recognition/__init__.py:576-590`).
- Evidence: per source, rows vs distinct contents: `seed_thoughts` 14,844 / 5,036; `seed_activities` 13,475 / 1,924; `seed_archived_sessions` 3,927 / 409; `memory_consolidation` 2,032 / 1,121; `pattern_recognition` 1,871 / 1,043. Duplication is concentrated in the weeks of 2026-11-09 to 12-07; the week of 12-14 is clean (478 rows, 478 distinct). In the archive for 11-30 to 12-02, 23 assistant messages called `seed_memories` with `skip_existing` false.
- Why it matters: recall takes the 20 nearest rows and removes exact duplicates (`memory_cache.py:440`, `449-460`). On 20 probes the 20 candidates held 9 distinct texts on average (minimum 1). In the API log, 319 of 513 recalls (62%) returned fewer than 5 memories. The operator's own interactive sessions are 1,485 rows for 93 distinct texts.

**5. P1 — On cron turns recall retrieves the contract, and archive recall injects the contract again.** VERIFIED for the archive part; the semantic part is VERIFIED as mechanism, content not observable.
- What: `_build_context` passes the whole message to both recall functions with no check on session type (`chat_engine.py:985-1003`, `streaming.py:1655-1670`). For a cron job the message is the contract (work cycle: 4,889 chars) plus the working-memory block. The archive search matches the first 80 characters literally (`memory_cache.py:531`), newest first, limit 5.
- Evidence: sessions in 3 days: 381, of which 1 interactive. Archive injections in 72 h: 628, of which 589 returned the maximum 5. Archived user messages in 3 days: 307 with only 16 distinct 80-char prefixes. 1,026 `seed_thoughts` rows quote a contract, so they are natural nearest neighbours of the contract; top similarity in the log averages 0.85.
- Why it matters: about 2.3k characters per cron turn repeat the prompt and up to 2.7k more are memories about the contract, not about the goal. The 208 MB trigram index on the archive (5,506 scans) exists mainly for this. For an interactive message longer than 80 characters the archive recall can only match a verbatim repeat.
- To confirm the semantic part: log the ids of recalled rows for one day (ticket T5).

**6. P1 — Recall has no agent scope: the isolated publisher receives recalled memories.** Mechanism VERIFIED; a leak into a public post is a HYPOTHESIS.
- What: the recall query has no agent, session or origin condition (`memory_cache.py:432-441`) and its callers do not look at `session.agent_id`. The publisher agent runs `social_publish` and `social_x` (`cron_jobs.yaml:159-189`) and was designed to hold nothing but public-channel tools (`tasks/lessons.md`, 2026-12-13).
- Evidence: 2 publisher cron sessions (36 messages) in the last 3 days went through the same `_build_context`.
- Why it matters: text from private sessions can enter the context of the agent that writes to the internet. To confirm: dump the system messages of one publisher session.

**7. P1 — Souvenirs are stale, truncated and practically unreachable.** VERIFIED.
- What: ingestion is a manual endpoint with no caller in cron, skills or UI (`memories.py:440-457`). Each file becomes one vector of its first 6,000 characters (`aria_engine/memory_file_ingest.py:57`, `:276`). Dated folders decay to importance 0.2 (`memory_file_ingest.py:61-67`), below the 0.3 floor the brain uses (`aria_mind/cognition.py:266-270`).
- Evidence: 627 eligible files, 581 rows, last insert 2026-09-26, 0 rows for `aria_v3_131226` (22 files, including the record of the search bug). 249 files exceed 6,000 characters; 42% of all souvenir text is outside the indexed window. In the neighbour test (20 probes, top 20 each) souvenirs were 1 of 407 hits; `seed_activities` 198 and `seed_thoughts` 171.
- Why it matters: the only curated, human-verified knowledge is outnumbered about 65 to 1 by raw traces, and the most recent lessons are not in the index at all.

**8. P1 — "Consolidation", "lessons" and "patterns" are templates, and they hold the highest importance.** VERIFIED.
- What: `consolidate()` uses an LLM only if the skill has `generate` (`aria_mind/memory.py:259`); `LiteLLMSkill` exposes `chat_completion` only (`aria_skills/litellm/__init__.py:94`), so the fallback always runs (`memory.py:282-297`). Lessons are one format string (`memory.py:306-310`).
- Evidence: all 1,405 `consolidation` rows start with "N events in '<category>'"; all 627 `lesson` rows are "Significant focus on '<category>' (N events)" in 4 distinct shapes, importance 0.85. `pattern_recognition`: 1,871 rows for 67 subjects, 1,840 at importance 1.0. `lessons_learned` has had no writer since February: `execute_with_retry` (`aria_skills/base.py:233`) has no caller.
- Why it matters: no step turns experience into knowledge. Any future ranking that trusts `importance` would promote templates first.

**9. P1 — Working memory never forgets and its recency signal is reset by checkpoints.** VERIFIED.
- What: `create_checkpoint` sets `updated_at = now` on every live row (`working_memory.py:255-286`, line 278); ranking is 0.4 recency + 0.4 importance + 0.2 access, with access saturating at 10 reads (`working_memory.py:74-142`). Expired rows are deleted only by a dashboard button (`working_memory.py:458-490`). The scheduler's write-back sends `value` as an object (`scheduler.py:836-854`) while the schema requires a string (`src/api/schemas/requests.py:306-309`); the 422 is not logged.
- Evidence: 135 live rows, all with `updated_at` in the last 24 h, 2 created in that period, 7 distinct timestamps. 211 of 346 rows are expired. Of the 8 rows injected into cron prompts today, 2 are different copies of `active_goal_reference` and 3 are per-goal summaries with no TTL (five such rows, written 2026-11-19 to 12-05, tie for those three places). Rows with category `cron_output`: 0, ever.
- Why it matters: every cron prompt carries November goal summaries, and the "last result of this job" hand-off that the scheduler was built to provide has never worked.

**10. P2 — Response-shape and routing mismatches remain in the search skill.** VERIFIED.

| Caller | Reads | API answers | Effect |
|---|---|---|---|
| `unified_search` MemoryBackend (`__init__.py:213-250`, line 236) | `item["content"]` | key-value items have `key`, `value` (`models.py:66-75`) | Always 0 results; 20 `memory_search` calls in 14 d reported success |
| `unified_search` GraphBackend (`:177-209`) via `api_client.graph_search` (`:597-626`) | `/knowledge-graph/search` | Searches `SkillGraphEntity` (`knowledge.py:515-553`) | Returns tool names, never the 184 knowledge entities (`kg-search`, `knowledge.py:810-849`, is not used) |
| `working_memory.sync_to_files` (`:287-316`) | `goals`, `activities` | paginated `items` (`pagination.py`) | Snapshot lists always empty (method is not a registered tool) |
| `api_client.detect_patterns` (`:1652-1665`) | sends `category`, `limit` | schema has `memories`, `min_confidence`, `store` (`analysis.py:134-137`) | Advertised parameters do nothing |
| `sentiment_analysis._find_nearest_references` (`:257-281`) | raw httpx, no API key, non-200 gives `[]` | see finding 2 | Classifier path never decides |

Every backend ends in `except Exception: return []` (`unified_search/__init__.py:173`, `209`, `250`, `291`) and `/memory-search` swallows an embedding failure with `pass` (`memories.py:1136-1137`). Readers that are correct today: SemanticBackend, `cognition.py:271-280`, `conversation_summary`, ArchiveBackend.

**11. P2 — Aria cannot decide to remember something.** VERIFIED.
- What: `store_memory_semantic`, `record_lesson`, `search_archived_conversations` exist in `api_client` (`__init__.py:1514`, `1678`, `1580`) but are not in `skill.json` (49 tools). `summarize-session` summarises the activity log, not a conversation (`memories.py:548-565`).
- Why it matters: long-term memory is whatever bulk seeding copies: the first 500 characters of each cron answer, activity lines averaging 76 characters, and session excerpts. A fact stated by the operator becomes a memory only as part of a 300-character excerpt.

**12. P2 — Five embedding implementations with different guarantees; zero-vector fallback is still present.** VERIFIED.
- What: validated and cached with a 2.5 s timeout and a 120 s breaker (`memories.py:254-300`); unvalidated, 5 s, no model tag (`analysis.py:47-59`); zero vector on failure at four sites (`sentiment.py:437`, `632`, `833`, `980`); batch with retries (`memory_file_ingest.py:114`); a skill calling LiteLLM directly (`sentiment_analysis/__init__.py:244-254`). Dimension 768 is hard-coded in at least six code locations besides `aria_models/models.yaml:122`.
- Evidence: 0 zero vectors today; only 6,362 of 37,521 rows carry `embedding_model`. Embedding latency p50 139 ms, p95 767 ms, 0 failures logged in 72 h.
- Also: text is sent without the task prefixes the nomic model documents (`memories.py:279`). HYPOTHESIS that prefixes would improve ranking; confirm with the evaluation set (T16) before re-embedding anything.

**13. P2 — No retention anywhere.** VERIFIED.
- Evidence: archive grew by 5,908 messages and about 47 MB of raw text and tool JSON in 3 days (about 15 MB/day), almost all cron. Archived sessions average 34 KB each because the full system prompt is copied per session (`models.py:933-950`); about 127 sessions/day. `session_messages` and `sentiment_events` grow 3,659 rows/week and 99.7% have no `session_id`. Files: `logs/` 4,173, `deep/promoted` 3,147 (374 in the last 7 days, no reader), `medium/` 709 although `MEMORY.md:48` states a 24 h TTL. The only delete paths are per-row endpoints and working-memory cleanup; `db_maintenance` is disabled (`cron_jobs.yaml:371-373`).
- Why it matters: the DB container has 512 MiB. The autoscorer loads every `content_hash` of `session_messages` twice a minute (`src/api/sentiment_autoscorer.py:268-292`). Seeding checks `metadata->>'content_hash'` without an index (165,796 scans of `idx_semantic_source`).

**14. P2 — Timestamps and GET endpoints cannot be trusted.** VERIFIED.
- Key-value upsert does not touch `updated_at` (`memories.py:236-240`; no `onupdate` at `models.py:74-75`; no triggers): 852 updates since the stats began, 1 of 241 rows has `updated_at` later than `created_at`. Lists ordered by `updated_at` (`memories.py:209`) are in creation order.
- `GET /memories/search` writes `accessed_at` and `access_count` (`memories.py:490-506`); `GET /working-memory/context` does so by default (`working_memory.py:128-133`); `GET /memory-cache/analytics` inserts a row. Chat recall, the main reader, updates nothing, so `access_count` measures tool searches only.
- The 0.3 similarity floor never filters: the lowest of 407 neighbour similarities was 0.643 and the lowest top hit in the log 0.682. Every message of 10 characters or more gets memories injected, relevant or not.

**15. P2 — Cache correctness (`memory_cache.py`, `api_client/cache.py`).**
- Cached: embeddings by sha256 of the full text, 30 min (`memory_cache.py:127`, `151`); recall results by full query vector + limit + threshold, 120 s (`:128`, `:195`); graph payload, 60 s. The October finding about truncated keys is fixed. VERIFIED.
- Keys vs parameters: the recall key has no filter, agent or session component. Correct today because the only caller uses constant filters and memory is global. It becomes wrong the day recall is scoped per agent (finding 6): the key must then include the scope. VERIFIED.
- Invalidation: done after `POST /memories/semantic` and souvenir ingest (`memories.py:431-435`, `452-456`); not done after `seed-memories`, `summarize-session`, pattern or sentiment inserts. Worst case 120 s stale. VERIFIED.
- Process scope: singletons are per process. `src/api/entrypoint.sh:24` defaults to 2 workers; a write then clears one worker only. Eight consecutive GETs returned identical counters, so the live container appears to run one worker. HYPOTHESIS; confirm with `docker top aria-api`. aria-brain holds its own KG cache copy (600 s).
- KG cache: traversal keys are hashed (`cache.py:159-166`) while invalidation deletes by substring of the entity name (`cache.py:191-197`), so traversals are never invalidated (300 s). Search results including "not found" are cached 600 s under the query text (`knowledge.py:526-553`, `821-849`), so "search, create, search again" can return the old empty answer. VERIFIED by code.
- Value: recall query p50 9.5 ms uncached; result-cache hit rate 18.7%. It saves about 10 ms on one call in five.
- Bug: `dimension_consistent` is `A and B or C` (`memory_cache.py:333-334`). VERIFIED.

**16. P3 — Schema and index debris.** VERIFIED.
- `chat_messages.embedding` and its archive twin are `vector(1536)` in the database, `Vector(768)` in the ORM (`models.py:918`, `995`) and init SQL (`stacks/brain/init-scripts/02-aria-engine.sql:53`, `334`). No code writes them. Each table has two HNSW indexes on that column, all 16 kB with 0 scans; `idx_session_messages_embedding_hnsw` and `idx_archive_messages_embedding_hnsw` are defined nowhere in the repository.
- Redundant btree pairs: `idx_memories_key`/`memories_key_key`, `idx_sentiment_events_message`/`uq_sentiment_event_message`, `idx_lesson_pattern`/`uq_lesson_pattern`, `idx_ecm_session`/`idx_ecm_session_created`, `idx_ecma_session`/`idx_ecma_session_created`. Never scanned: `idx_thoughts_content_trgm` (5.9 MB), `idx_session_messages_ext_created` (4.4 MB), seven `sentiment_events` indexes, `idx_memories_value_gin`.
- Dead code: a second, unfiltered `_retrieve_semantic_memories` (`streaming.py:1786-1900`); `/analysis/compression/auto-run` (`analysis.py:352-430`) has no caller; `get_surface_state` and `get_medium_summaries` (`aria_mind/memory.py:703-721`) have none.
- `MEMORY.md` documents `MemoryManager.remember_with_score` (lines 17, 77) and `api_client__read_artifact_by_path` (line 140), neither a registered tool, and says nothing about semantic recall or which store holds what.
- Outside this scope, seen in passing: `'LiteLLMSkill' object has no attribute 'chat'`, 64 times in 96 h in aria-brain (`aria_agents/coordinator.py:146`).

### Comparison with sound practice

| Practice | Aria today | Matters at this scale? |
|---|---|---|
| Working memory: small, scoped to a task, expiring | 346 rows, 61% expired, duplicated in the KV store, recency reset | Yes: it steers every work cycle |
| Episodic: one record per event with time, actor, source | Three copies of chat text, activities and thoughts re-copied into vectors; `created_at` is ingestion time | Yes for cost and noise |
| Semantic: distilled facts, deduplicated, revisable | No distillation; templates; no update path; souvenirs are the only curated source | Yes: it decides answer quality |
| Procedural: lessons and how-to | `lessons_learned` dead; real lessons in `tasks/lessons.md`, not indexed | Yes: lessons do not reach the agent |
| Write-time salience and dedup | Importance is a constant per source (0.6, 0.4, 0.2, 1.0); dedup optional | Yes |
| Retrieval budget and ranking | Fixed 5 x 500 + 5 x 400 chars; cosine only; floor never binds; no diversity | Yes |
| Provenance on every memory | Source and origin tags on seeded rows; 83% without embedding model; recalled ids not logged | Moderate: blocks evaluation |
| Forgetting | None, in any store | Moderate today (2 GB), serious within a year on a 512 MiB database |
| Scoping per agent | None | Yes, because of the publisher |
| Separate vector database | Not needed: 37k rows, 10 ms queries in pgvector | No |

## What is good and should be kept

- One shared recall helper for REST, cron and WebSocket (`memory_cache.py:396`): a ranking change lands in one place.
- The main embedding path validates length, finiteness and non-zero and fails loudly (`memories.py:285-300`); the October zero-vector repair is audited and bounded (`memory_file_ingest.py:150-232`). Result: 37,521 valid unit vectors.
- Souvenir ingestion is idempotent by path and content hash, with a pre-flight check and incremental commits (`memory_file_ingest.py:234-343`).
- Content-hash dedup in seeding works whenever it is on (week of 2026-12-14: no duplicates).
- Sessions are archived before deletion; the archive saved the 12-13 investigation.
- Working memory has the right shape (importance, TTL, upsert, checkpoint id); it lacks enforcement, not design.
- Deleting a key-value memory requires operator consent (7 attempts blocked in 30 days).
- Skill graph and organic knowledge graph are separate tables.
- PostgreSQL with pgvector is adequate; nothing here calls for another datastore.
- `tasks/lessons.md` and the souvenir folders are accurate and specific; they are the best memory in the project.

## Proposed tickets

In scheduling order. "Decision" marks tickets that need Najia before work starts. All changes stay inside the five layers: router and ORM changes in `src/api`, client changes in `aria_skills/api_client`, no SQL in skills.

| # | Title | Problem | Proposed change | Files | Risk | Size | Depends on | Decision |
|---|---|---|---|---|---|---|---|---|
| T1 | Stop silent write drops | Finding 1 | Limit the noise filter to explicit test sources and keys; answer 422 with a reason; `api_client` turns `skipped` into a failure | `src/api/routers/memories.py`, `knowledge.py`, `aria_skills/api_client/__init__.py`, tests | Low | S | — | no |
| T2 | Make filtered vector search complete | Finding 2 | For filtered queries set `hnsw.iterative_scan = relaxed_order` for the transaction, or run an exact scan when the filtered subset is small; test with a rare category | `src/api/routers/memories.py`, tests | Low | S | — | no |
| T3 | Remove `skip_existing` from the tool | Finding 4 | Drop the parameter from `skill.json` and the client; keep the server default; expression index on `(source, metadata->>'content_hash')` | `aria_skills/api_client/skill.json`, `__init__.py`, `src/api/db/models.py`, migration | Low | S | — | no |
| T4 | Remove existing duplicates once | 26.7k duplicate rows | Operator-run, audited, bounded script in the style of the zero-vector repair: keep the oldest row per source and content hash; verify backup first | `aria_engine/memory_file_ingest.py` or new module, `scripts/` | Medium (deletes rows) | M | T3 | **yes** |
| T5 | Recall policy and recall log | Findings 5, 6, 14 | No archive recall for cron sessions; no recall for agents without a memory flag (publisher); for cron and delegated turns build the query from the goal or task, not the contract; record recalled ids, similarity, session, agent | `aria_engine/memory_cache.py`, `chat_engine.py`, `streaming.py`, agent config in `models.py` | Medium (prompt change) | M | — | **yes** (which agents) |
| T6 | One home for control keys | Finding 3 | Pick one store for `active_goal_reference`, `active_focus_level`, `last_cycle_summary`, `last_review_summary`; migrate; fixed category; name tool and store in the contract and documents | `aria_mind/cron_jobs.yaml`, `HEARTBEAT.md`, `TOOLS.md`, `SKILLS.md`, `working_memory.py` | Medium (behaviour of every cycle) | M | — | **yes** (store; mind documents) |
| T7 | Working-memory hygiene | Finding 9 | Checkpoint leaves `updated_at` alone; list and recall exclude expired rows by default; background delete of expired rows; fix or remove the scheduler write-back and log non-2xx | `src/api/routers/working_memory.py`, `src/api/main.py`, `aria_engine/scheduler.py` | Low | S | T6 | no |
| T8 | Souvenirs: scheduled, chunked, complete | Finding 7 | Run ingestion as a non-prompt cron payload through a new `api_client` method; chunk by heading with file and section anchors; hash the whole file; stop decaying below the recall floors | `aria_engine/memory_file_ingest.py`, `api_client`, `cron_jobs.yaml` | Low | M | T3 | no |
| T9 | Repair `unified_search` and add contract tests | Finding 10 | MemoryBackend through `/memory-search?types=kv`; add a knowledge-graph backend on `kg-search`; register `archive_search`; return per-backend errors instead of `[]`; one test per memory-related client method against the router's response keys | `aria_skills/unified_search`, `api_client`, `tests/` | Low | M | — | no |
| T10 | Decide what consolidation is | Finding 8 | Either call the model correctly with a fixed budget and store only the result, or stop writing template rows and `deep/promoted` files; retire or wire `lessons_learned` | `aria_mind/memory.py`, `heartbeat.py`, `base.py` | Medium | M | T3 | **yes** (model quota; with the quota reviewer) |
| T11 | One embedding function | Finding 12 | Shared module with a timeout argument and validation; remove zero fallbacks; tag model and input hash on every row; sentiment skill through `api_client` | `src/api/routers/memories.py`, `analysis.py`, `sentiment.py`, `aria_skills/sentiment_analysis` | Low | M | — | no |
| T12 | Retention policy | Finding 13 | Periods per store; cron archives after N days; store the system prompt once by hash; rotate `logs/`, `medium/`, `deep/promoted`, `knowledge/consolidations` into monthly archives after backup; prune telemetry | `aria_engine/session_manager.py`, `src/api/main.py`, `scripts/` | Medium (deletes data) | L | T4 | **yes** (periods) |
| T13 | Simplify caches | Finding 15 | Drop the recall-result cache or invalidate on every write path; KG cache: clear on write, never cache empty results; fix the boolean; analytics GET stops writing; set the worker count explicitly | `aria_engine/memory_cache.py`, `aria_skills/api_client/cache.py`, `knowledge.py`, `memories.py`, compose | Low | S | — | no |
| T14 | Schema clean-up | Findings 14, 16 | Drop or align the 1536-d chat embedding columns and four empty HNSW indexes; drop redundant and unused indexes; `updated_at` on key-value upsert | `src/api/db/models.py`, init SQL, migration | Low to medium | S | — | **yes** (drop vs align) |
| T15 | A tool to remember on purpose | Finding 11 | Register a fact-store tool and a lesson tool with required provenance (session, agent, evidence), write-time near-duplicate check, a closed category list | `aria_skills/api_client/skill.json`, `memories.py`, `TOOLS.md` | Medium | M | T1, T3 | **yes** (documents) |
| T16 | Retrieval evaluation set | No way to measure a ranking change | 30 questions with expected souvenir or session ids, run offline with the local embedding model; run before T5, T8 and any re-embedding | `tests/`, `scripts/` | Low | S | — | no |
| T17 | Rewrite `MEMORY.md` to callable tools | Finding 16 | Name each store, its tool, when to use it; remove non-callable methods and the false TTL; extend the drift test | `aria_mind/MEMORY.md`, tests | Low | S | T6, T15 | **yes** |
| T18 | Remove dead code | Finding 16 | Delete the duplicate recall in `streaming.py`, the unused compression route, unused tier readers, `sync_to_files` or fix its keys | listed files | Low | S | — | no |

## Open questions for Najia

1. Deleting about 26.7k duplicate semantic rows (T4): acceptable with an audit file and a verified backup, or keep everything and hide duplicates at read time?
2. Should cron and delegated turns receive recalled memories at all? If yes, about what: the goal, the job, the last result? Today they receive the contract's neighbours.
3. Which agents may see memory? In particular, should the publisher receive none (T5)?
4. Which store is authoritative for the goal pointer and focus level: key-value or working memory (T6)? The documents currently say both.
5. `HEARTBEAT.md`, `TOOLS.md`, `SKILLS.md` and `MEMORY.md` teach the store confusion. May they be edited under the same validation used on 2026-12-14?
6. Retention: how long to keep cron transcripts, delegated-agent transcripts, interactive transcripts, telemetry, work-cycle log files (T12)?
7. Is model quota to be spent on consolidation, or should consolidation stop until there is a design for it (T10)?
8. Chat-message embeddings: drop the unused 1536-d columns, or keep them for a later plan to embed transcripts (T14)?
9. Should Aria be able to store a fact or a lesson herself, with provenance, or should long-term memory stay operator-curated through souvenirs only (T15)?
10. Should `tasks/lessons.md` become readable and searchable by Aria (indexed like a souvenir), given that it is the real lessons store?
