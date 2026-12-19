# Review 2 — Memory data quality and usage (2026-12-18)

**Verdict**
1. `semantic_memories` holds 37,521 rows but only 10,808 distinct contents: 71% of the table is exact copies, and about 91% is copies, content-free labels or truncated report headers.
2. Search works since 2026-12-13, and what it returns is mostly noise: in 11 neutral test queries, 24 of 55 top-5 slots repeated an earlier result and 3 of 55 were useful.
3. The false beliefs of the autumn (broken index, EXP-027/029/055) are still stored unmarked in 3,548 semantic rows, 680 thoughts, 31 keys, 145 working-memory items and 110 "completed" goals. Nothing supersedes them, and the correction itself is not in searchable memory.
4. Aria has no tool to write, correct or retract a semantic memory; every row comes from a pipeline. Telemetry reported 100% success for semantic search while 94% of its answers were empty.
5. Storage is healthy (valid embeddings, working index, seeding without duplicates since 12-14). The problem is what is put in, not the engine.

**Method and limits.** Read-only SQL through the prescribed wrapper; file aggregates with `find`/`stat`/md5; 13 HTTP GET on `/api/memory-search?types=semantic` (2 were lost to a formatting error on my side, so 11 distinct queries). I did not call `GET /memories/search` or `GET /working-memory/context`: both update `access_count`/`accessed_at` on every call, which is a write on production rows. `/memory-search` ranks semantic hits with the same SQL and does not write; working-memory context was emulated in SQL. Relevance judgements in section C are mine. `skill_invocations` has no error-message or argument column, only `error_type`.

**Two figures in the briefing were wrong.** `knowledge_entities` 17 / `knowledge_relations` 9 and `lessons_learned` 0 are planner estimates (`n_live_tup`) of tables that were never analysed. `count(*)` gives 184 entities, 118 relations and 157 lessons.

## A. Composition of semantic_memories

Queries: `GROUP BY category | source | width_bucket(importance) | to_char(created_at,'YYYY-MM')`, `percentile_disc` on `length(content)`.

| Source | Rows | % | Median length | Avg importance | Rows ever returned by search |
|---|---:|---:|---:|---:|---:|
| `seed_thoughts` (copies of `thoughts`) | 14,844 | 39.6 | 513 | 0.60 | 1,389 |
| `seed_activities` (copies of `activity_log`) | 13,475 | 35.9 | 37 | 0.54 | 1,049 |
| `seed_archived_sessions` (session excerpts) | 3,927 | 10.5 | 942 | 0.64 | 119 |
| `memory_consolidation` | 2,032 | 5.4 | 135 | 0.63 | 55 |
| `pattern_recognition` | 1,871 | 5.0 | 76 | 1.00 | 166 |
| `aria_souvenirs_file` | 581 | 1.5 | 4,262 | 0.23 | 99 |
| 10 other sources | 791 | 2.1 | – | – | – |

By kind of content (same rows, regrouped):

| Kind | Rows | % |
|---|---:|---:|
| Tool and activity telemetry (activities, pattern detector) | 15,513 | 41.3 |
| Cron / work-cycle report text (thoughts) | 14,844 | 39.6 |
| Conversation excerpts and message samples | 4,428 | 11.8 |
| Summaries (consolidation, LLM session summaries) | 2,147 | 5.7 |
| File ingests (souvenirs) | 581 | 1.5 |
| Other | 8 | 0.0 |

Only 115 rows (0.3%) are session summaries or decisions written by the summary route.

| Importance | 0.2 | 0.3 | 0.33–0.4 | 0.43–0.6 | 0.62–0.7 | 0.73–0.8 | 0.8–0.9 | ≥0.999 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Rows | 526 | 2,129 | 5,470 | 17,371 | 7,470 | 1,778 | 838 | 1,939 |

| Month | Feb | Mar | Apr | May | Jun | Sep | Oct | Nov | Dec (to 18th) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Rows created | 3,555 | 2,763 | 120 | 124 | 22 | 708 | 2,197 | 16,334 | 11,698 |

75% of the table was written in November and December. 9,254 rows (25%) were written on 2026-12-02 between 09:00 and 11:00 UTC.

Content length: p10 36, p25 46, p50 270, p75 513, p90 698, p99 3,027, max 6,000 characters. All text together is 14.7 MB; the table is 246 MB, so 94% of its size is vectors and indexes.

Current intake (2026-12-14 to 12-17): 111, 169, 202, 163 rows a day, about 160. Per day: thoughts about 60, archived sessions about 33 (delegated `scoped` runs), consolidation about 25, pattern detector about 35 (in bursts of 20), activities about 6.

## B. Noise and duplication

Queries: `GROUP BY md5(content)`, `GROUP BY left(content,80)`, `vector_norm(embedding)` on `TABLESAMPLE SYSTEM (6)` and on the 800 oldest rows, classification of distinct contents with `CASE`.

| Measure | Value |
|---|---:|
| Distinct contents | 10,808 |
| Rows that are an exact copy of another row | 26,713 (71.2%) |
| Largest group of identical rows | 2,595 |
| Rows sharing their first 80 characters with another row | 28,959 (77.2%) |
| Rows under 30 characters | 2,354 (2,313 are activities) |
| Rows under 50 characters | 10,244 |
| Rows over 4,000 characters | 311 (308 souvenirs; 203 cut at exactly 6,000) |
| Zero-norm embeddings in 3,214 sampled rows | 0 |
| NULL embeddings | impossible (column is NOT NULL) |
| Rows never returned by a search (`access_count = 0`) | 34,314 (91.5%) |

Exact copies by source: activities 85.7%, archived sessions 89.6%, thoughts 66.1%, consolidation 44.8%, pattern detector 44.3%, souvenirs 2.1%.

Where the copies come from. The same source row was seeded several times: 14,844 thought rows come from 5,079 thoughts, 3,927 session rows from 338 sessions. On 2026-12-02, 09:00–11:00, 1,000 activity rows were written from 300 activities and 400 session rows from 100 sessions, in the same hour as 11 `api_client__seed_memories` calls by `aria`. The tool exposes `skip_existing` to the model. Since 2026-12-14: 478 seeded rows, 0 duplicates. The two generators still repeat themselves: of 140 pattern rows written since 12-14, 66 copy an earlier row; of 113 consolidation rows, 80.

Most repeated contents (technical fragments):

| Stored text | Copies |
|---|---:|
| "Action: goal_work \| Skill: heartbeat" | 2,595 |
| "Action: goal_work \| Skill: api_client" | 1,084 |
| "Action: goal_work" | 982 |
| "Action: cron_execution" | 570 |
| "Action: brainstorm_idea_added \| Skill: brainstorm" | 277 |
| "Significant focus on 'goal_work' (N events) — worth reviewing…" | 277 |
| "N events in 'heartbeat'. Key content: [heartbeat] Beat #N — healthy" | 583 |
| "Pattern detected: topic_recurrence — coding (confidence=1.00…" | 87 |

Thoughts are truncated before they are stored: the scheduler keeps the first 500 characters of the job's final answer (`aria_engine/scheduler.py`, `assistant_content[:500]`). 11,961 of 14,844 thought rows (81%) are 512–519 characters long, and they end in the middle of a status table. 8,449 open with a "Work Cycle Complete" header; 1,286 are a tool call printed as text (`<tool_call>` / `<function=`).

Classification of the 10,808 distinct contents:

| Class | Distinct rows | Judgement |
|---|---:|---|
| Activity label without payload | 792 | noise |
| Pattern-detector template | 1,010 | noise |
| Consolidation "lesson" template | 47 | noise |
| Thought that is a tool call printed as text | 484 | noise |
| Activity with a tool-result JSON preview | 1,132 | low value |
| Consolidation summary ("N events in …") | 1,074 | low value |
| Work-cycle report header cut at 500 characters | 2,953 | low value |
| Other thoughts | 1,599 | candidate to keep |
| Archived session excerpts | 409 | candidate to keep (privacy, see below) |
| Souvenir files | 569 | keep |
| Sentiment samples and references | 469 | candidate |
| LLM session summaries and decisions | 98 | keep |
| Other | 172 | candidate |

Estimate: 29,046 rows (77%) are provable noise (copies plus the four noise classes); 34,205 rows (91%) are noise or low value; about 3,316 rows (9%) are worth a decision.

Importance does not separate signal from noise: the 1,939 rows at importance ≥0.999 are pattern-detector templates, 627 "lesson" rows at 0.85 hold 47 distinct sentences, and the curated souvenir files sit at 0.2.

## C. Retrieval quality

How the route ranks (`src/api/routers/memories.py`, `search_memories`): cosine distance to the query embedding, `ORDER BY distance LIMIT n`, optional equality filters on category, source, origin and a floor on importance. There is no de-duplication, no recency, and importance is not part of the ranking. `effective_importance` (0.95^days since last access) is computed for display only. Every returned row gets `access_count + 1` and `accessed_at = now`, so being returned resets its decay. The unified route `/memory-search` gives non-semantic hits a fixed score (archive 0.65, key-value 0.5, working memory 0.45, thought 0.4, lesson 0.35), so any archive substring hit outranks a semantic hit below 0.65.

Test: `/memory-search?types=semantic&limit=10`, content compared on the 300 characters the route returns.

| Query | Similarity (top 10) | Top 5: on topic | useful | repeats | false-premise or rejected | Distinct in top 10 | Age of top 5 |
|---|---|---:|---:|---:|---:|---:|---|
| NAS backup | 0.81–0.63 | 5 | 0 | 2 | 0 | 7 | 284–301 d |
| pgvector index | 0.74–0.69 | 5 | 0 | 1 | 5 | 4 | 7–18 d |
| moltbook verification | 0.86–0.80 | 5 | 0 | 1 | 0 | 5 | 286–303 d |
| work cycle contract | 0.83–0.77 | 5 | 0 | 4 | 0 | 6 | 37–39 d |
| persona focus switching | 0.61–0.56 | 2 | 2 | 0 | 0 | 8 | 4–271 d |
| HNSW index rebuild status | 0.78–0.73 | 5 | 0 | 3 | 5 | 2 | 16–18 d |
| semantic search returns no results | 0.76–0.76 | 5 | 0 | 3 | 2 | 2 | 16–290 d |
| consent gate cron registration | 0.72–0.70 | 5 | 0 | 3 | 5 | 4 | 37–54 d |
| docker container out of memory | 0.58–0.58 | 0 | 0 | 2 | 0 | 5 | 16–304 d |
| lesson learned from tool call errors | 0.72–0.64 | 1 | 1 | 1 | 0 | 7 | 31–279 d |
| search response key mismatch fixed, index was healthy | 0.69–0.69 | 5 | 0 | 4 | 5 | 1 | 16–18 d |
| **Total (55 slots)** | | 43 | **3** | **24** | **22** | avg 4.6 | |

Observations:
- "HNSW index rebuild status": the ten results are one decision recommending an operator rebuild and nine copies of one thought containing "FAIL — index broken, operator action required". Both are false.
- "pgvector index": the first three results are decisions and a summary from the last 18 days that make a file index the primary backend "when pgvector returns zero". Seven of the ten are one thought.
- "search response key mismatch fixed, index was healthy": ten copies of one diagnostic thought. The correction does not exist in semantic memory.
- Operational subjects (NAS backup, Moltbook verification, work-cycle contract) return activity labels of 22 to 57 characters with similarity above 0.8. A short label matches a short query well and carries no information.
- Nothing about the December changes (backups, contract, publisher agent, OOM incident) was returned for any query, and none of the 627 "lesson" rows surfaced for the lessons query.

Read-only cross-check in SQL: for 60 randomly sampled rows, 187 of their 300 nearest neighbours (62%) were exact copies of the probe, and 45 of 60 probes had at least one copy in their top 5 (block sampling, so indicative).

## D. Stale and false memories

Queries: `content ILIKE ANY (ARRAY['%HNSW%','%pgvector%','%EXP-055%','%EXP-029%','%EXP-027%','%production_index.json%','%semantic_memory_kv%'])` with bounds at 2026-10-18 and 2026-12-13 20:00 UTC.

| Marker | Semantic rows | Distinct | Before 10-18 | 10-18 to fix | After fix | Thoughts | Keys | Working memory |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| pgvector | 1,687 | 331 | 63 | 1,609 | 15 | 216 | 10 | 67 |
| EXP-027 | 1,155 | 237 | 0 | 1,154 | 1 | 199 | 3 | 28 |
| EXP-029 | 1,003 | 161 | 0 | 993 | 10 | 133 | 4 | 24 |
| EXP-055 | 288 | 217 | 0 | 272 | 16 | 177 | 15 | 42 |
| HNSW | 125 | 97 | 4 | 121 | 0 | 72 | 7 | 27 |
| production_index.json | 22 | 21 | 0 | 22 | 0 | 9 | 1 | 3 |
| **Any marker** | **3,548** | **887** | | | 40 | **680** | **31** | **145** |

- 383 of the 3,548 semantic rows have been returned by a search at least once.
- By regular expression, 119 rows state "broken / returns zero / operator action required" and 48 state "deployed / live / validated". These are lower bounds: the 500-character cut removes most of each report.
- Goals whose title or description carries a marker: 110 `completed`, 20 `on_hold`, 4 `paused`.
- Working memory: 45 of the 135 live (unexpired) items carry a marker, and 10 of the 20 items the context route would return now (section E).
- Supersede, invalidate or confidence mechanism: none. No table has a column for it. One semantic row has a `verified` metadata key (source `operator_verified_release`, 2026-10-18, never returned by a search). Two keys were set to VOID on 2026-12-14. A key `operator_notice_2026-12-13` exists; no prompt file, job text or source file refers to it (grep over `aria_engine`, `aria_mind`, `aria_skills`, `src`, both HEARTBEAT copies).
- The December souvenir, which explains what was actually wrong, is not ingested: the last souvenir ingest ran on 2026-09-26 and no job calls it.

## E. Key-value memories and working memory

**Key-value (`aria_data.memories`, 241 rows, 70 KB of values, 56 categories).**

| Measure | Value |
|---|---:|
| Created Feb–Mar / Sep–Dec | 155 / 86 |
| Rows where `updated_at` differs from `created_at` | 1 |
| Keys of the form `[work_cycle/]last_cycle_summary_goal-<id>` | 35 |
| Other dated one-off keys (`work_cycle_<date>`, `daily_reflection_<date>` …) | 17 |
| Largest value | 2,915 characters |
| Value types | 193 strings, 42 objects, 5 nulls, 1 array |
| Secret-shaped values (regex) | 0 |

- `updated_at` is never changed on update: the model has no `onupdate` and the table has no trigger. `x_budget_2026-12` shows 2026-12-14 while its value contains dates of 15–18 December. "Oldest untouched" therefore cannot be measured, and the list ordered by `updated_at` is ordered by creation.
- `api_client__set_memory` was called 3,745 times in total and 1,025 times in 30 days; 241 keys exist. The table cannot show how many calls overwrote a key and how many were dropped (next point).
- Silent drop: the store routes refuse any payload containing the standalone word "test" (`_contains_noise_name`, regex `\btest\b`) and answer HTTP 200 with `stored: false`. 0 of 241 keys and 0 of 3,903 consolidation and pattern rows contain the word; 84 of 346 working-memory rows (24%), 652 of 5,228 thoughts (12%) and 1,503 seeded thought rows (10%), which do not pass that filter, contain it.
- State that is not memory: 8 keys about consent (categories `consent`, `governance`, `security`, `memory`). Two are VOID-marked. Three match a grant pattern and are not marked: `consent:sync_jobs`, `sync_jobs_consent_granted`, `pending_consent_actions` (regex on the value, not read by me). The X spending ledger lives here too (`x_budget_2026-12`), next to `api_budget_status`, `monthly_token_budget` and `litellm_budget_config` from February and March.

**Working memory (346 rows, 155 KB).**

| Measure | Value |
|---|---:|
| Rows past their TTL, still stored | 211 |
| Rows without TTL | 133 |
| Live rows | 135 |
| Keys of the form `last_cycle_summary_goal-<id>` (all category prefixes) | 272 |
| Rows created in the last 7 days | 34 |
| Rows in category `cron_output` | 0 |

- Expired rows are hidden on read and never deleted: no job or registered tool calls `/working-memory/cleanup`.
- Emulation of `/working-memory/context` (top 20 at 13:50 UTC): all 20 have no TTL, 18 were created more than 7 days ago, 7 more than 30 days ago, 10 carry a marker of the rejected initiatives, average `access_count` 282. Fifteen of the 20 are tied at the same score.
- Why it is frozen: `/working-memory/checkpoint` sets `updated_at = now` on every live row, so recency is equal for all; the access score saturates at 10 accesses (71 of 135 live rows); what is left is importance, which the writer chose (0.9 for most cycle summaries).
- The scheduler's write-back of each job's result (`last_<job>`, category `cron_output`, TTL 48 h) has never stored a row: it posts an object where the API requires a string and ignores the refusal.
- TTL is counted from `created_at`, so a key that is re-used with a TTL expires at once (5 rows today).

## F. Usage by Aria

Queries: `aria_data.skill_invocations`, tool or skill name matching `memor|search|recall|knowledge|thought|summar|compress|consolidat|artifact|graph|pattern|lesson|seed|sentiment`.

| Tool | Calls 30 d | OK % | Calls since 12-14 | OK % | Avg ms | Agents since 12-14 |
|---|---:|---:|---:|---:|---:|---|
| `api_client__read_artifact` | 8,099 | 88.3 | 796 | 98.4 | 11 | all five |
| `api_client__list_artifacts` | 3,890 | 99.9 | 246 | 100 | 42 | all five |
| `api_client__write_artifact` | 3,042 | 95.3 | 514 | 89.1 | 9 | all five |
| `working_memory__remember` | 1,868 | 99.8 | 177 | 99.4 | 10 | aria |
| `working_memory__recall` | 1,861 | 99.9 | 120 | 100 | 8 | aria |
| `api_client__get_memory` | 1,585 | 99.9 | 633 | 100 | 5 | all five |
| `api_client__set_memory` | 1,025 | 99.1 | 264 | 98.9 | 9 | aria, analyst, devops |
| `unified_search__semantic_search` | 391 | 100 | 9 | 100 | 116 | aria, analyst, creator |
| `api_client__get_memories` | 299 | 98.3 | 53 | 96.2 | 10 | all five |
| `unified_search__search` | 273 | 100 | 38 | 100 | 260 | aria, analyst, creator, memory |
| `working_memory__get_context` | 254 | 99.2 | 21 | 95.2 | 14 | aria |
| `api_client__seed_memories` | 240 | 97.1 | 30 | 90.0 | 3,146 | memory 24, aria 5, analyst 1 |
| `api_client__get_memory_stats` | 146 | 100 | 6 | 100 | 47 | analyst, memory |
| `knowledge_graph__query` | 118 | 96.6 | 18 | 77.8 | 21 | aria, analyst, creator |
| `pattern_recognition__detect_patterns` | 39 | 100 | 7 | 100 | 1,016 | aria, analyst |
| `knowledge_graph__add_entity` / `add_relation` | 15 / 8 | 100 | 8 / 4 | 100 | 9 | aria |
| `knowledge_graph__get_entity` | 7 | 42.9 | 3 | 0 | 16 | aria |
| `api_client__delete_memory` | 7 | 0 | 5 | 0 | 11 | aria |
| `api_client__delete_artifact` | 7 | 0 | 1 | 0 | 12 | memory |

Failures by type, memory-related tools:

| Error type | 30 d before 12-14 | Since 12-14 | Mostly |
|---|---:|---:|---|
| SkillExecutionError | 758 | 28 | `read_artifact` (727 in 30 d) |
| ToolBlockedError | 216 | 0 | `read_artifact` |
| UnknownToolError | 118 | 11 | 27 invented names, e.g. `api_client__graph_search` (22), `list_artifacts` (25), `api_client__search` (14) |
| TypeError | 75 | 51 | `write_artifact` (36 of the 51: devops 16, aria 11, memory 5, analyst 4) |
| ConsentRequired | 8 | 6 | `delete_memory`, `delete_artifact` |
| FailureCapExceeded | 0 | 7 | `write_artifact` |

Registered and never called: `conversation_summary__summarize_topic`, `sentiment_analysis__get_tone_recommendation`, `sentiment_analysis__get_sentiment_history`. Not called in 30 days: `working_memory__restore_checkpoint`, `memory_compression__compress_session`, `sentiment_analysis__analyze_message`, `sentiment_analysis__analyze_conversation`, `research__add_finding`, `research__synthesize`. One call or fewer: `conversation_summary__summarize_session` (1, failed), `working_memory__forget` (1), `memory_compression__get_context_budget` (1).

No registered tool stores a semantic memory, searches the conversation archive or marks a memory as wrong (`store_memory_semantic`, `search_archived_conversations` exist in the client and in no `skill.json`).

Did the fix change search? Telemetry cannot tell: success was 100% before and after. Tool results in the chat archive can (`role = 'tool'`, `total_results`, two windows of under five days):

| Window | Search results seen | Empty | Non-empty | Average results |
|---|---:|---:|---:|---:|
| 12-09 to 12-13 20:00 UTC | 72 | 68 (94%) | 3 | 0.2 |
| 12-13 20:00 to 12-18 | 73 | 15 (21%) | 50 | 7.1 |

Usage went down, not up: `semantic_search` 20 to 64 calls a day from 11-28 to 12-02 (the diagnosis loop), 0 to 3 a day since 12-14; `unified_search__search` 5 to 12 a day.

## G. Knowledge graph

Queries: `count(*)`, `GROUP BY type | relation_type | created_at::date`, `knowledge_query_log`, monthly calls in `skill_invocations`.

| Measure | Value |
|---|---:|
| Entities / relations (real count) | 184 / 118 |
| Entities created on three days (02-22, 02-24, 03-06) | 123 |
| Entities created since April | 27 |
| Entities with no relation | 80 |
| Duplicate names (case-insensitive) | 30 |
| Entity types | 44 (skill 47, concept 46, person 8, topic 8; about 27 role-play entities) |
| Relations typed `invalid_fk` | 10 |
| Entities ever updated | 0 |
| `skill_graph`: entities / relations | 361 / 376, all generated on 2026-12-14 |

Why it stayed small: it grows only when Aria calls `add_entity` (62 calls in February, 4 in March, 0 to 13 a month since). `skill_graph` is generated from the skill definitions, not written by her. Nothing puts the knowledge graph into a prompt (no reference in `aria_engine` or `cognition.py`); the only job that names it is the daily social brief, which has recorded readers and topics since 12-14.

Reading it mostly returns nothing (`knowledge_query_log`, 1,596 queries):

| Query type | Queries | Zero results |
|---|---:|---:|
| `search` (skill graph) | 731 | 665 (91%) |
| `skill_for_task` | 556 | 538 (97%) |
| `kg_search` | 238 | 150 (63%) |
| traversals | 71 | 0 |

The cause is in the SQL: name or description `ILIKE '%<whole query>%'`. One-word queries fail 69% of the time, two-word 86%, and all 414 queries of three words or more returned nothing. `used_result` is false on all 1,596 rows. `lessons_learned` has 157 rows, all written between 02-11 and 02-24.

## H. File memory (aria_memories/)

Commands: `find -type f -exec stat -f '%z %m %N'`, `du -sh`, md5 of every file, md5 after masking digits for files under 20 KB, JSON key shapes of three file families.

11,056 files, 17.2 MB of content, 49 MB on disk (most files are under one 4 KB block). 8,344 `.json`, 1,633 `.md`, 872 `.py` (5.9 MB).

| Directory | Files | MB content | Last 7 d | 8–30 d | 31–90 d | >90 d |
|---|---:|---:|---:|---:|---:|---:|
| logs | 4,173 | 5.00 | 348 | 1,509 | 1,781 | 535 |
| deep | 3,347 | 1.77 | 374 | 1,097 | 1,700 | 176 |
| knowledge | 797 | 1.27 | 46 | 106 | 267 | 378 |
| medium | 709 | 0.26 | 27 | 91 | 211 | 380 |
| work | 674 | 3.34 | 76 | 287 | 269 | 42 |
| research | 293 | 1.13 | 36 | 36 | 159 | 62 |
| plans | 287 | 1.00 | 26 | 63 | 159 | 39 |
| skills | 258 | 1.89 | 26 | 36 | 81 | 115 |
| memory | 185 | 0.64 | 15 | 15 | 81 | 74 |
| 17 others | 333 | 0.9 | 78 | – | – | – |

About 140 files a day (91 to 178 over the last 13 days), 0.2 to 0.4 MB of content a day. In the last 7 days: 1,052 files, of which `deep` 374 and `logs` 348.

| File family | Files | What it is | Duplication |
|---|---:|---|---|
| `deep/promoted/promoted_*.json` | 3,147 | one activity record cut at 300 characters, empty `timestamp` | 1,349 exact copies; 1,609 identical once digits are masked |
| `logs/**/work_cycle_*.json` | about 3,350 | one log per work cycle, in 12 directory variants (`logs/`, `logs/work_cycle/`, `logs/logs/`, `memory/logs/`, `logs/EXP-N/` …) | 18 exact copies |
| `medium/<date>/summary_*.json` | 705 | heartbeat counters and category counts | 669 identical once digits are masked |
| `knowledge/consolidations/*.json` | 699 | consolidation output | 393 contain one heartbeat summary and no lesson |

All files: 938 groups of identical files, 1,429 redundant. With digits masked: 2,883 redundant.

The tier documented as permanent ("patterns, lessons learned, insights", `aria_mind/MEMORY.md`) holds 3,147 truncated activity records. `surface/` and `medium/` are described with lifetimes of one heartbeat and 24 hours; `medium/` holds 380 files older than 90 days.

Files and database hold the same event several times. One work cycle produces a log file, a `deep/promoted` file, a row in `thoughts`, one or more rows in `semantic_memories`, a working-memory key and often a key-value key (`last_cycle_summary_goal-<id>`). Consolidation writes a file, a key and semantic rows. File contents were not read beyond JSON key names.

## I. Growth

Queries: `pg_total_relation_size`, counts over 7 and 30 days, chat archive over 2026-12-14 to 12-17 only.

Database size today: 2,022 MB.

| Table | Size | Rows/day now | KB/row | MB/month |
|---|---:|---:|---:|---:|
| `chat_messages_archive` | 830 MB (trigram index 208 MB) | 2,360 | 3.5 | 248 |
| `chat_sessions_archive` | 327 MB (323 MB out-of-line) | 100 | 36 | 108 |
| `semantic_memories` | 246 MB (HNSW 56 MB) | 160 | 6.6 | 31 |
| `session_messages` | 65 MB | 488 | 1.3 | 19 |
| `sentiment_events` | 62 MB | 488 | 1.2 | 18 |
| `model_usage` | 63 MB | 1,564 | 0.34 | 16 |
| `skill_invocations` | 43 MB | 1,295 | 0.22 | 9 |
| **Total** | | | | **about 450** |

- 57% of the database is the chat archive. Half of each day's archived messages are tool results (1,127 to 1,424 of 2,157 to 2,732 on 12-15 to 12-17).
- Each archived session stores its own copy of the system prompt: 32 KB per cron session, 14 KB per delegated session. That is the 323 MB.
- The archive has two HNSW indexes on `embedding`, both 16 kB and never scanned; no message of the last four days has an embedding. `idx_ecma_role` and `idx_ecma_archived` have 0 scans.
- Projection at the current rate, no retention: 4.7 GB in 6 months, 7.4 GB in 12 months. If a dump stays proportional to the database (about 2 GB now), seven retained local runs take about 33 GB in 6 months and 52 GB in 12, against 96 GB free today.
- Memory (HYPOTHESIS, not measured): the archive's trigram index would reach about 0.6 GB in 6 months and 0.95 GB in 12, above the database container's 512 MiB. Every unified search with `types=all` runs an unbounded `ILIKE` over that table. The vector index stays small (about 140 MB at 12 months).
- Files: about 51,000 more files a year at the current rate.
- The 30-day count for `semantic_memories` (20,836) is inflated by the 12-02 burst; 160 a day is the rate since 12-14.

## Findings

**P0**
1. **Search returns copies and false claims.** 71.2% exact copies; 24 of 55 top-5 slots repeated an earlier result; 3 of 55 were useful; two queries returned 9 and 10 copies of a single row. Sections B and C. VERIFIED.
2. **The false beliefs are still in memory, unmarked, and are served now that search works.** 3,548 semantic rows (887 distinct), 680 thoughts, 31 keys, 145 working-memory items, 110 completed goals. 22 of 55 top-5 slots came from the rejected initiatives. No supersede mechanism exists and the correction is not stored anywhere search can reach. Section D. VERIFIED.

**P1**
3. **The pipelines store material without content.** Thoughts are the first 500 characters of a report (81% of thought rows); 2,313 activity rows are under 30 characters; one 36-character label is stored 2,595 times. Section B. VERIFIED.
4. **Aria cannot write, correct or retract a semantic memory.** No such tool is registered; `delete_memory` fails every time on consent; `working_memory__forget` was called once in 30 days. Section F. VERIFIED.
5. **Writes containing the word "test" are dropped with HTTP 200.** Mechanism VERIFIED in code and consistent with the data (0 of 4,144 filtered rows contain the word, against 10–24% elsewhere). Number of lost writes: not measurable.
6. **Working-memory context is frozen on old items.** All 20 returned items have no TTL, 18 are older than 7 days, 10 carry rejected-initiative markers; 211 expired rows are never deleted; the scheduler's write-back has stored 0 rows. Section E. VERIFIED by SQL emulation and code.
7. **Telemetry cannot see an empty answer.** 100% success for semantic search while 94% of answers were empty. Section F. VERIFIED.
8. **`seed_memories` lets the model switch off de-duplication.** 9,254 rows in two hours on 12-02. Output VERIFIED; the arguments used are a HYPOTHESIS (not logged). `aria` still called the tool 5 times since 12-14.
9. **Automatic recall excludes the curated archive.** `cognition.py` asks for `min_importance=0.3`; 526 of 581 souvenir rows have importance 0.2. Arithmetic VERIFIED; whether that code path serves interactive chat today is for the architecture review.

**P2**
10. **Importance is inverted.** Pattern templates at 1.0, lesson templates at 0.85, souvenirs at 0.2. VERIFIED.
11. **`memories.updated_at` never changes.** 240 of 241 rows; the X ledger proves updates happen. VERIFIED.
12. **Graph search matches the whole phrase as a substring.** 85% of 1,596 queries returned nothing; 100% for three words or more. VERIFIED.
13. **Consent and budget state is kept in free-form keys.** Three consent keys are not VOID-marked. Presence VERIFIED; what they assert is a HYPOTHESIS (regex, values not read).
14. **The session archive stores the system prompt once per session** (323 MB). VERIFIED.
15. **File tiers do not hold what they are documented to hold**, and one event is stored in up to six places. Section H. VERIFIED.
16. **Souvenir ingest is stale and lossy.** Last run 09-26, 203 files cut at 6,000 characters, nothing from October or December, no schedule. VERIFIED.

**P3**
17. Planner statistics are stale on small tables, which produced two wrong figures in the briefing. VERIFIED.
18. `lessons_learned` has not been written since 2026-02-24. VERIFIED.
19. The `origin` label is unreliable: 10,266 rows say `user`; 1,488 come from interactive sessions (activities default to `user`). VERIFIED.
20. Embedding provenance: 30,404 rows record no model; 6,362 record the alias `embedding`, not the model name. Working-memory TTL is counted from creation, not from the last write. Both VERIFIED.
21. 872 `.py` files of unmerged patches sit in file memory. Count VERIFIED, content not read.

## What works

- Embeddings are valid: 0 zero-norm vectors in 3,214 sampled rows, including the 800 oldest. The HNSW index is used (4,875 scans).
- Search answers since the fix: 79% of observed results non-empty, 7.1 results on average, about 120 ms for a semantic search with a local embedding.
- Seeding has produced no duplicate since 2026-12-14 (478 rows, 478 distinct).
- The `memory` agent runs the bridge as intended: 24 of 30 seed calls since 12-14.
- Core tools are reliable: key-value and working-memory tools above 99%; `read_artifact` went from 88.3% to 98.4%; blocked calls went from 216 to 0.
- The two consent keys named in the December souvenir are VOID-marked, and no secret-shaped string was found in key-value or semantic memory (regex).
- The social loop writes people and topics to the knowledge graph since 12-14 (8 entities, 4 relations).
- Nightly backups include the database and `aria_memories`, which makes every clean-up below recoverable.

## Proposed tickets

**Data clean-up** (run after a verified nightly backup; none of these was done)

| Title | Problem | Proposed change | Reversible? Back up first | Risk | Size |
|---|---|---|---|---|---|
| Remove exact copies | 26,713 rows repeat another row | Keep one row per `md5(content)` (highest `access_count`, then oldest) | From dump only. Confirm last night's NAS dump restores `semantic_memories`; also export ids + content without vectors (re-embedding is local) | Low | S |
| Remove content-free rows | 2,333 distinct labels, templates, tool-call texts | Delete the four noise classes of section B | From dump or the same export | Low | S |
| Mark rejected-initiative memories | 3,548 + 680 + 31 + 145 rows assert false or rejected things | Set a `superseded` flag with a pointer to the correction (needs code ticket 1); do not delete | Yes, a metadata flag | Medium: over-marking true history | M |
| Clean working memory | 211 expired rows; 133 without TTL | Delete expired; give `last_cycle_summary_goal-*` a TTL | From dump | Low | S |
| Settle consent and ledger keys | 3 consent keys unmarked | Operator voids or deletes them | From dump; export the 8 keys first | Low | S |
| Store the correction | The account of 12-13 is not searchable | Ingest the December souvenir (or a short operator-written summary) at importance ≥0.3 | Yes, delete by source | Low; it contains the review of her work, operator decision | S |
| Archive templated files | 3,147 promoted, 705 medium, 393 heartbeat-only consolidation files | One tar in `aria_memories/archive/`, then remove | Yes, from the tar and from `aria_memories.tar.gz` on the NAS | Low | S |
| Tidy the knowledge graph | 30 duplicate names, 10 `invalid_fk`, 80 orphans | Merge, delete, decide on role-play entities | From dump | Low | S |
| ANALYZE | Estimates say 17, 9 and 0 | `ANALYZE` the `aria_data` tables | Nothing to reverse | None | S |

**Code**

| # | Title | Problem | Proposed change | Risk | Size |
|---|---|---|---|---|---|
| 1 | Validity on memories | Nothing can be marked wrong | `superseded_by` / `valid` field, excluded by default in search, plus a tool for the operator and a guarded one for Aria | Medium | M |
| 2 | Make copies impossible | De-duplication is optional | Unique index on (source, content hash); remove `skip_existing` from the tool schema; collapse identical content at query time | Migration fails until copies are removed | S |
| 3 | Store outcomes, not headers | 500-character cut, payload-less labels | Seed a structured record (goal, criterion, evidence, result); skip labels without payload and tool-call text | Medium: changes what she recalls | M |
| 4 | Remove the "test" word filter | Silent drops | Filter on an explicit flag or source; report a refused write as a failure | Test rows may reappear | S |
| 5 | Working-memory ranking | Frozen context | Checkpoint must not touch `updated_at`; decay access score; default TTL; scheduled cleanup; TTL from last write; fix the scheduler's value type | Low | M |
| 6 | Result counts in telemetry | Empty answers look successful | Record `result_count` for search and read tools | Low | S |
| 7 | Memory tools for Aria | No deliberate remember or retract | `remember_fact` with provenance, `retract_memory` (marks, never deletes) | Medium: new write path, needs limits | M |
| 8 | Recalibrate importance | Noise high, archive low | Cap generated rows; align the souvenir floor with the recall threshold | Low | S |
| 9 | `updated_at` on key-value memories | Never changes | `onupdate` or set it in the upsert | None | S |
| 10 | Graph search by words | Whole-phrase substring | Match on words or trigram similarity; set `used_result` | Low | S |
| 11 | Archive size | 450 MB a month | Store each system prompt once by hash; drop unused and duplicate indexes; retention for tool results | Medium: touches history | M |
| 12 | Souvenir ingest | Stale, cut at 6,000 | Chunk instead of cutting; run after each souvenir | Low | M |

## Privacy observations

Categories and counts only. No content was copied.

| Category | Where | Count |
|---|---|---:|
| Verbatim excerpts of the owner's conversations (up to five user messages of 300 characters each) | `semantic_memories`, source `seed_archived_sessions`, session type `interactive` | 1,488 rows, 68 distinct sessions, importance 0.75–0.8 |
| Excerpts of other sessions (`scoped`, `chat`) | same source | 2,439 rows, 270 sessions |
| Individual chat messages kept as sentiment samples | categories `sentiment` and `sentiment_reference` | 504 rows; 29 carry a `[message_id: …]` marker |
| Rows naming the owner | `semantic_memories` | 404 |
| Email-like strings | `semantic_memories` | 2 rows |
| Private network addresses | `semantic_memories` | 12 rows |
| Host file paths (`/Users/…`) | `semantic_memories` | 10 rows |
| Phone-like strings, secret-shaped strings | `semantic_memories` | 0 and 0 (regex) |
| Person entities, including third-party readers recorded since 12-14 | `knowledge_entities` | 8 persons, 1 organisation; 6 relations about what they asked or care about |
| Consent, governance, identity, external targets, bug bounty, budget | `memories` categories | 4, 3, 1, 1, 3, 2 keys |
| Owner context and identity, returned in every context | `working_memory` categories `user`, `identity` | 1 and 1 |
| Emotional scoring of every message | `sentiment_events` | 50k rows, one per session message (3,659 and 3,659 in 7 days) |
| Full conversation history with tool results and reasoning | `chat_messages_archive` | 237k rows, about 2,360 a day, no retention |
| Personal statement about the owner's relationship to Aria | seen once in a search result for a neutral query | at least 1 row, not quantified |

Not done: keyword scans for health, finance or relationship content, and any reading of file contents. All of the above is included in the nightly dumps sent to the NAS.

## Open questions for Najia

1. Rejected-initiative memories: mark as superseded and keep as history, or delete?
2. May the December souvenir, which includes the review of her work, enter Aria's own semantic memory, or should a shorter correction be written for her?
3. Should excerpts of your conversations be in semantic memory at all (1,488 rows)? If yes, with what retention?
4. Chat archive: is keeping every tool result forever intended? A retention period would decide two thirds of the growth.
5. The three unmarked consent keys: void them like the other two?
6. Should Aria be able to store and retract semantic memories herself, and with what limit?
7. Is `deep/` meant to hold activity records? May the templated files be archived, and what should happen to the 872 `.py` files in `aria_memories` (keep, archive, delete)?
8. Role-play entities in the knowledge graph (about 27): keep them with the rest or separate them?
9. For the architecture review: does `cognition.py` serve interactive chat today? Finding 9 depends on it.

**Could not be determined:** the arguments of the 12-02 seed calls; how many writes the "test" filter dropped; whether Aria acts on search results since the fix; error messages (only `error_type` is stored); the date of the oldest archived message (not scanned, by rule); search recall with a category or importance filter (the only route that takes filters writes access counters, so it was not called).
