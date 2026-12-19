# Review 9 — Aria's workspace and purpose-built endpoints (2026-12-18)

**Verdict**

1. 38% of Aria's tool calls are file or source calls (2,001 of 5,260 in 3.98 days), and they return 34% of all tool-result characters. The largest single item is a frozen instruction file: `memory/HEARTBEAT.md` was read 275 times (69 per day, 13,759 characters each, 12% of all tool-result characters), although she can no longer change it.
2. The workspace holds 11,002 files; at most 222 distinct paths (2%) were read by any tool call in four days. Three machine-written tiers (`deep/`, `medium/`, `surface/`, 4,080 files) and seven small directories were not read once. About 44 work-cycle logs a day are records with a stable schema that duplicate goals, activities and memory keys.
3. Two sequences dominate: the start of a work cycle (3.23 read-only model iterations) and its end (2.84 write-only iterations). One operation for each would save about 144 and 119 provider requests a day at the present 65 cycles a day. Source exploration by delegates is third (122 iterations a day; a search operation would save about 57).
4. Free-form work is a minority of the volume and should stay untouched: about 41 authored files a day (research notes, specifications, drafts, experiment results). It needs cheaper tools (search, range reads, receipts, an index), not rules.
5. MCP: nothing in the repository uses it. The package is installed in two images, with 0 imports, 0 services and 0 tests. Inside Aria's own loop it would only add schemas to a list that already costs 21.9k tokens per call. Its real use here is a small read-only server for external assistant sessions, built after the API routes exist, on the MIT-licensed SDK and without any paid product.
6. Sprint 11's rules hold (0 writes to the protected file, 0 approvals written as files, proposals go through the tool), but 41 iterations a day still end with every tool call failing, most of them from four fixable causes. Ten lists or limits in this area are kept in several places that disagree (B1 to B10); one small catalog comes first (R9-12).

## Method and limits

- Read-only. This file is the only file written. No scratch file was created: query output was piped into in-memory scripts. The tool runner itself saved two oversized command outputs (text of `REVIEW-3` and of `artifacts.py`) in the system temporary directory; they were deleted at the end.
- `Q "…"` below is the mandated wrapper (read-only session, 20 s timeout). Telemetry: `aria_data.skill_invocations`. Columns learned with `\d`: `skill_name, tool_name, duration_ms, success, error_type, tokens_used, model_used, created_at, agent_id`. **It stores no argument and no result size.**
- `TC` below is one CTE used for every argument-level number: `aria_engine.chat_messages ∪ chat_messages_archive WHERE created_at >= '2026-12-14 15:00+00'` (3.98 days, to 2026-12-18 14:26 UTC), assistant rows with `tool_calls IS NOT NULL AND tool_results IS NULL` unnested with ordinality, joined to `role='tool'` rows on `tool_results->>'tool_call_id'`, and to `chat_sessions ∪ chat_sessions_archive` (same date filter) for agent, type and job name. It yields **5,260 calls, all matched to a result, in 526 sessions and 3,759 tool iterations** (one iteration = one assistant message with tool calls = one provider request). The two message tables share no id in the window (`count(*)` of the join = 0).
- Arguments were extracted with regular expressions (`"category"`, `"filename"`, `"subfolder"`, `"path"`, `"key"`, `"status"`), not by casting to JSON, because 13 `write_artifact` argument strings are not valid JSON. Paths were normalised the way `_canonical_artifact_parts` does (`src/api/routers/artifacts.py:117-146`).
- "Read" means named by a tool call in the window. Reads by aria-brain, by the dashboard or by a person are not counted, so "never read" is a proxy. Disk figures: `os.walk` and `stat` on `aria_memories/`, JSON key names of work-cycle logs, first four bytes of Markdown files. No file content, chat text, goal text or third-party name was copied; examples are technical file names.
- "Requests saved per day" always means model iterations removed at the volume observed in the window (64.8 work cycles and 47.7 delegated sessions a day, in days that end when the quota ends, Review 3 section 6). At 48 cycles a day multiply the work-cycle figures by 0.74.
- Not done: no HTTP request, no LLM call, no test run. MCP facts were read on 2026-12-18 from the pages listed under Sources; what could not be confirmed is marked. Two standing rules of the owner (2026-12-18 14:41 UTC) are applied throughout: every component a recommendation relies on has its licence looked up today, and every list, limit or period in a proposal names its single source. See "Licences and single source of truth" before the tickets.
- This review builds on Review 1 (findings 3, 9, 10, 11, 14), Review 2 (sections E, F, H) and Review 3 (sections 1, 2, 8) and does not repeat their analysis.

## A. What she does with her workspace

### A1. Telemetry

`Q "SELECT tool_name, count(*), avg(success::int), avg(duration_ms), … FILTER (WHERE created_at >= '2026-12-14') FROM aria_data.skill_invocations WHERE created_at > now() - interval '14 days' AND tool_name ~* 'artifact|source|file' GROUP BY 1"`

| Tool | Calls 14 d | OK % | Avg ms | Calls since 12-14 | OK % | Avg ms |
|---|---:|---:|---:|---:|---:|---:|
| `api_client__read_artifact` | 3,595 | 88.6 | 9 | 800 | 98.4 | 11 |
| `api_client__list_artifacts` | 1,594 | 99.9 | 67 | 251 | 100 | 127 |
| `api_client__write_artifact` | 1,377 | 92.6 | 9 | 515 | 89.1 | 9 |
| `api_client__read_source` (new on 12-14) | 380 | 96.1 | 10 | 380 | 96.1 | 10 |
| `api_client__list_source` (new on 12-14) | 347 | 92.2 | 9 | 347 | 92.2 | 9 |
| `sandbox__read_file` / `sandbox__write_file` | 100 / 70 | 100 / 98.6 | 38 / 37 | 6 / 9 | 100 / 88.9 | 65 / 38 |
| `api_client__delete_artifact` | 2 | 0 | 16 | 1 | 0 | 20 |
| Names that do not exist (`list_artifacts`, `list_source`, `sandbox__list_files`, `api_client__get_artifact`, `sandbox__list_artifacts`, `api_client__create_artifact`, `sandbox__list_source`) | 26 | 0 | – | 8 | 0 | – |

By agent since 12-14 (`… GROUP BY tool_name, agent_id`):

| Tool | aria | devops | creator | analyst | memory |
|---|---:|---:|---:|---:|---:|
| `read_artifact` (OK %) | 647 (98.3) | 64 (96.9) | 44 (100) | 42 (100) | 3 (100) |
| `write_artifact` (OK %) | 328 (92.1) | 98 (81.6) | 42 (95.2) | 35 (85.7) | 12 (58.3) |
| `list_artifacts` | 117 | 63 | 49 | 20 | 2 |
| `read_source` (OK %) | 31 (96.8) | 220 (96.4) | 43 (95.3) | 84 (95.2) | 2 |
| `list_source` (OK %) | 34 (76.5) | 200 (92.0) | 58 (94.8) | 53 (100) | 2 |

Reading: the orchestrator reads and writes her own files; the specialists read source (devops holds 58% of the source calls). Daily volume fell after 12-14 for artifact reads (267 to 360 a day before, 139 to 216 after) and lists (90 to 181 before, 45 to 81 after), which matches the read/list contract of S-104.

### A2. Paths (TC, 3.98 days)

| | `write_artifact` | `read_artifact` | `list_artifacts` |
|---|---:|---:|---:|
| Calls (per day) | 428 (108) | 676 (170) | 217 (55) |
| Distinct paths | 363 | 222 | 13 directories |
| Top-level directory | logs 210, work 47, research 45, specs 26, skills 23, knowledge 19, plans 17, drafts 11, memory 8, other 22 | memory 282, logs 111, work 78, research 75, specs 34, plans 29, skills 29, knowledge 23, drafts 10, other 5 | work 51, logs 37, research 29, plans 27, no category 23, specs 13, skills 10, knowledge 9, memory 7, drafts 6, other 5 |
| Largest file-name pattern | `logs/work_cycle_<date>_<hhmm>.json` 199 (46%) | `memory/HEARTBEAT.md` 275 (41%); `logs/work_cycle_*.json` 105 (16%) | pattern argument: none 72, `work_cycle_*.json` 22, `*<topic>*` 123 |
| Extensions written | `.json` 209, `.md` 127, `.py` 57, none 28, `.yaml` 5 | – | `limit`: default 91, 20: 68, 50: 36 |
| By job | Work Cycle 236, delegated 173, other 19 | Work Cycle 423, delegated 151, Six Hour Review 90, other 12 | delegated 132, Work Cycle 62, Six Hour Review 14, other 9 |

### A3. Result sizes in characters (TC, `percentile_disc`)

| Tool | n | Average | p50 | p90 | Max | Total |
|---|---:|---:|---:|---:|---:|---:|
| `read_artifact`, `HEARTBEAT.md` | 275 | 13,759 | 13,759 | 13,759 | 13,759 | 3,783,725 |
| `read_artifact`, other files | 401 | 4,267 | 3,700 | 9,059 | 17,407 | 1,711,038 |
| `read_source` | 353 | 10,577 | 9,350 | 20,944 | 41,918 | 3,733,511 |
| `list_artifacts`, with category | 194 | 3,357 | 1,291 | 10,427 | 11,407 | 651,254 |
| `list_artifacts`, no category (counts only) | 23 | 835 | 835 | 835 | 835 | 19,205 |
| `list_source` | 327 | 1,934 | 640 | 4,768 | 4,768 | 632,469 |
| `write_artifact` (result; arguments average 2,631, p90 6,945, max 17,075) | 428 | 169 | 172 | 195 | 325 | 72,143 |
| For scale: `spawn_focused_agent` | 212 | 49,395 | 34,497 | 106,698 | 453,616 | 10,471,712 |
| For scale: `get_goals` | 475 | 5,869 | 1,096 | 15,426 | 87,429 | 2,787,677 |

All tool results in the window: 31,333,153 characters. File and source tools: 10.6 M (34%). The 1.2 MB listing mentioned in the brief is not one of her tools: it is the dashboard route `GET /files/memories`, which returns one entry per file (`src/api/routers/admin.py:154-180`, `:228-232`); emulated offline it is 1,289,036 bytes for 11,001 files. Her own listing is capped by `limit` (`artifacts.py:375-421`).

### A4. Behaviour patterns (TC)

| Question | Number |
|---|---|
| A listing followed within six calls by a read in the same category | 110 of 217 (51%); 107 listings are followed by no read |
| A listing-only iteration followed by a read-only iteration | 53 (13.3 per day); followed by another listing-only iteration: 20 (5.0 per day) |
| Same path read twice in one session | 12 of 676 (1.8%) |
| Same file read in every cycle | `memory/HEARTBEAT.md`: once in 256 of 258 work cycles, in all 11 Six Hour Reviews, 4 Morning Check-ins, 4 Daily Reflections; 0 times by delegates. In 127 cycles the first iteration contains only this read |
| Next most re-read files across sessions | 13, 10, 10, 7 sessions (research and experiment files of the current goals) |
| Read failed (path guessed) | 7 of 676 (1.0%); telemetry since 12-14: 13 of 800. In the 30 days before: 727 (Review 2 F). The rescue `resolved_from` (`artifacts.py:247-287`) was used once |
| Write normalised by the server (`normalized_from`) | 8 of 428 |
| Successful write followed later in the session by a read of the same path | 37 of 385 (9.6%), 32 of them within two calls; as whole iterations: 32 (8.0 per day) |
| Write failed | 43 of 428 (10%): 32 "missing a required argument" (`content` 18, `filename` 14), 4 invalid JSON content, 3 invalid category (`patterns`, `tests`), 3 failure cap, 1 other |
| Files written by tool and read later by anyone | 201 of 363 distinct paths (55%); by another session 188 (52%). Cycle logs: 91 of 198 |

Two details in the write route matter for verification: the write answers `size = len(body.content)` in characters (`artifacts.py:231`) while the read answers bytes from `stat` (`:361`), and no hash is returned (`:228-234`). A caller that compares the two sizes sees a difference for any non-ASCII text.

### A5. On disk

`os.walk` + `stat`; "read" = distinct exact paths named by `read_artifact` in the window.

| Directory | Files | MB | Modified ≤ 7 d | Distinct paths read in 3.98 d |
|---|---:|---:|---:|---:|
| logs | 4,172 | 5.00 | 345 | 94 |
| deep | 3,346 | 1.77 | 374 | 0 |
| knowledge | 796 | 1.27 | 46 | 12 |
| medium | 707 | 0.26 | 27 | 0 |
| work | 671 | 3.34 | 76 | 31 |
| research | 288 | 1.13 | 36 | 24 |
| plans | 284 | 1.00 | 26 | 15 |
| skills | 252 | 1.89 | 25 | 14 |
| memory | 179 | 0.64 | 14 | 6 |
| deliveries | 70 | 0.29 | 15 | 1 |
| specs | 53 | 0.30 | 20 | 18 |
| tickets, drafts | 28, 21 | 0.13 | 13 | 3, 4 |
| surface | 27 | 0.01 | 26 | 0 |
| archive, moltbook, bugs, sandbox, exports, experiments, websites, root | 108 | 0.2 | 3 | 0 |
| **Total** | **11,002** | **17.2** | **1,046** | **222 (2.0%)** |

- Write-only for her tools: `deep/` (3,346), `medium/` (707), `surface/` (27), `archive/`, `moltbook/`, `bugs/`, `exports/`. The first three are written by aria-brain, not by her (Review 1 map; Review 2 H).
- Of the 1,046 files of the last seven days: 427 are brain tier files (`deep` 374, `medium` 27, `surface` 26), 28 are `knowledge/consolidations`, 307 are work-cycle logs, about 284 are authored (about 41 a day).
- `.py` files: 872 (5.9 MB), 74 in the last seven days. Markdown files: 1,633, of which 19 start with front-matter.
- `aria_memories/README.md` does not document the layout: it is a note about ticket extraction dated 2026-02-18 (`README.md:115`). The layout is described in `aria_mind/MEMORY.md:43-49` and `:98-124`, with lifetimes ("~1 heartbeat", "~24h") that nothing enforces.

## B. Patterns that are really structured data

| Family | Count, growth | Schema | Readers | Duplicates in the database | Position |
|---|---|---|---|---|---|
| Work-cycle logs `logs/**/work_cycle_*.json` | 3,374 files (2.9 MB) in 12 directory variants (Review 2 H); 44 a day; median 797 bytes | 307 files of the last 7 days parse; 44 distinct key sets; in ≥ 98%: `status, goal_id, goal_title, action, deliverable{type, path, description}`, `progress_before/after`; in 55%: `criterion, evidence, stalled_cycles, cycle`; 10 different `status` values where the contract names 5 (`cron_jobs.yaml:80-85`) | Six Hour Review reads 6.1 per run (67 reads), work cycles 33, delegates 14; no code reads them (`grep work_cycle_` in `src`, `aria_engine`: only a docstring) | Goal progress and status (`aria_data.goals`), `activity_log` (148 `goal_work` rows since 12-14), key-value and working-memory `last_cycle_summary*` (Review 1 finding 3), `thoughts` (Review 1 map) | **First-class row.** One `work_cycle_runs` row written by `cycle_close`; stop the file. If the ticket redesign of Reviews 8a–8d is adopted this is its `ticket_runs` table, not a second one |
| Brain tiers `deep/promoted`, `medium/**/summary_*`, `surface/*`, `knowledge/consolidations/*` | 3,147 + 707 + 27 + 706 files; 52 + 4 + 4 + 4 a day | Fixed, machine-written | No tool call in the window | Activity rows and semantic memories (Review 2 H: 1,349 exact copies in `deep/promoted`) | **Stop producing as files** (or expire by the documented lifetimes). Decision belongs to the memory-hygiene tickets; listed here because it is 44% of all new files |
| Plans and proposal files | `plans/` 284 files, 3.7 a day; 88 files named `*proposal*`, 12 in 7 days | Free Markdown | Her own later cycles (15 distinct `plans/` paths read) | `aria_data.improvement_proposals`: 51 rows, 26 `proposed` since 12-14, 0 reviewed (`Q "SELECT status, count(*), count(reviewed_at) … GROUP BY 1"`). In the window: 26 `propose_improvement` calls (26 OK) and 9 files named `*proposal*` | **Keep plans free**; a request to the operator goes through the tool only. Give the proposal row what she needs to stop writing shadow files: a decision note and dates (section F) |
| Consent, state, ledger, hand-off files | 138 named `*consent*` (9 in 7 days), 63 named `*ledger*`/`*state*`/`*status*`, 14 `operator_note*`/`*handoff*` | Free | Herself | Key-value memory holds 8 consent keys and the X ledger (Review 2 E) | **No file is a record of consent or state.** Operator decisions live in one table she can read and cannot write; control keys get one home (S-157). Existing files stay as her notes |
| Research notes | `research/` 288 files, 5.1 a day | Free Markdown | 24 distinct paths read in the window, the best ratio of any authored directory | Knowledge graph has 184 entities and 118 relations (Review 1); `knowledge_graph__add_entity` was called 8 times since 12-14, all by the social brief. No duplication | **Keep free.** Index them (D) so that a note can be found by goal and subject |
| Code files | 872 `.py`; 10.6 a day; in the window 49 successful `.py` writes (devops 32, aria 9, analyst 7), `skills/` 21, `work/` 19 | – | 14 distinct `skills/` paths read | Nothing | **Keep scratch code free; give patches a typed channel** (`propose_patch`, D). Only 13 of the 49 writes (27%) came after a successful `read_source` in the same session |
| Experiment folders | 159 `EXP-*` directories; 1,510 files carry an `EXP` id, 55 distinct ids, 89 files in 7 days | Folder convention, ids chosen by her and reused (work review of 12-13, "Waste patterns") | Herself | the `experiment` skill is not used (0 `experiment__*` calls since 12-14) | **Keep the folders; allocate the id on the server** (ticket id or a sequence) so that one id is one thing |
| Workspace `skills/` | 123 entries against 46 skill manifests in `aria_skills/` | Python packages that no registry loads | Herself, and then she looks for them in source: 10 `list_source`/`read_source` failures name `aria_skills/<name>` where `<name>` exists only in her workspace | Nothing | **Rename the convention** (`work/prototypes/`), so that a prototype is not mistaken for an installed skill |

## C. Multi-call sequences that one operation could replace

N-grams were mined per session in call order and in iteration order (an iteration is the set of calls of one assistant message). 79% of work-cycle iterations contain a single call (1,793 of 2,271), which is why sequences cost requests.

### C1. The eight sequences

| # | Sequence (per session averages) | Purpose | Frequency | Model iterations today | Characters today |
|---|---|---|---|---|---|
| 1 | `read_artifact[HEARTBEAT.md]` 0.99 → `get_memory` ×2.13 (`active_goal_reference` 0.73, `last_cycle_summary` 0.49, `last_review_summary` 0.46, `active_focus_level` 0.42) → `get_goals` ×1.43 → `get_goal` 0.89 | Start of a work cycle | 64.8 cycles a day | 3.23 leading read-only iterations per cycle (median 3) = 209 a day | 23,314 per cycle, of which 13,759 are the instruction file |
| 2 | `update_goal` 1.0 → `write_artifact[logs/work_cycle]` 0.75 → `set_memory` ×0.78 → `working_memory__remember` ×0.49 → `create_activity` 0.32 | End of a work cycle | 64.8 a day | 2.84 iterations per cycle that contain only these writes = 184 a day | about 2,090 characters of arguments per cycle; results under 200 each |
| 3 | `list_source` ×1.62 → `read_source` ×1.78 per delegated session; top 3-grams `read_source`×3 (129), `list_source → read_source → read_source` (72), `list_source`×3 (67) | Find the code to work on | 103 sessions (25.9 a day) | 4.72 source-only iterations per such session = 122 a day; 20 sessions use 8 or more of their 10 | 1.10 M a day; `read_source` is called with the default 400 lines in 235 of 353 calls |
| 4 | `spawn_focused_agent` → `read_artifact[file]` → `update_goal` (66 iteration 3-grams) | Check what the delegate wrote | 181 successful delegations (45 a day) | 94 are followed by an iteration that only reads or lists artifacts (23.6 a day) | delegation result 49,395 on average, then 5,451 per read |
| 5 | `list_artifacts` → `read_artifact`, or `list_artifacts` → `list_artifacts` with another pattern | Find a file | 114 listing-only iterations (29 a day) | 53 followed by a read-only iteration, 20 by another listing: 18 a day beyond the first | listing 3,357 (p90 10,427), read 4,267 |
| 6 | `write_artifact` → `read_artifact` of the same path | Verify a write | 8.0 a day | 8.0 a day | 4,267 per read-back |
| 7 | `list_artifacts(logs, work_cycle_*.json, 6)` → `read_artifact` ×6.1 → `get_goals` ×2.5 → `get_memory` ×2.5 → `get_activities`, `get_thoughts` (Six Hour Review); `get_goals` ×3.5 → `get_memory` ×3 → … (Morning Check-in); `get_memory` ×2.2 → `get_thoughts`, `get_activities`, `get_memories` (Daily Reflection) | Collect state for a review | 2.8 + 1 + 1 sessions a day observed (4 + 1 + 1 scheduled) | 4.6 of 9.7, 5 of 10.5 and 3 of 5.5 iterations only read | 129,343, 78,057 and 116,442 per session |
| 8 | `get_social_posts` ×3 → `get_memory` → `get_activities` → `knowledge_graph__query` ×2 (brief, 7.5 iterations, 16 calls); `get_social_posts` ×1.7 → `unified_search__search` ×1.3 → `get_activities` → `list_artifacts` (writer, 3.0 iterations) | Inputs of the social chain | one chain a day | about 4 read-only iterations in the brief, 2 in the writer | 28,364 and 52,036 per session. One of the three writer sessions in the window saved no draft |

Inside sequence 1: `get_goals` is called with statuses that never match. 188 of 475 calls returned an empty list: `todo`, `backlog`, `doing`, `all` (52 of 52 empty), `in_progress` (92 of 196), `pending` (44 of 133). The contract itself names `in_progress` and `pending` (`aria_mind/cron_jobs.yaml:28-30`); the route maps only `active`/`in_progress` and `on_hold`/`paused` (`src/api/routers/goals.py:134-139`) and the table holds 1 `active` and 0 `pending` goals today (`Q "SELECT status, count(*) FROM aria_data.goals GROUP BY 1"`). 106 iterations (27 a day) are a second or third `get_goals`-only iteration in the same cycle.

### C2. One operation for each

| # | Operation | Inputs | Output (character budget) | Server-side rules |
|---|---|---|---|---|
| 1 | `cycle_start` — `POST /work-cycles` | none (agent and session come from the credentials) | ≤ 2,500, of which ≤ 1,500 for the goal part (requirement 4 of Review 8a): `cycle_id`; `focus_level`; `goal {id, title, status, progress, criteria [{n, text, met}], stalled_cycles, description ≤ 1,200}` and `selected_by` (`reference`, `active`, `promoted_pending`, `none`); `last_cycle {status, action ≤ 200, deliverable path, at}`; `last_review ≤ 400`; `operator_notes` since the last cycle; `workspace_changes {count, ≤ 5 paths}`; `quota {used, limit}` | Goal selection of contract step 3 in code: never an on-hold or completed goal; first pending goal is set active; no goal gives `goal: null`. A POST, because it writes (Review 1 finding 14). Idempotent per session. The work-cycle section of `HEARTBEAT.md` (7,070 characters, lines 63–195) goes into the job prompt or a job mind file, not into this packet, and step 1 of the contract (`cron_jobs.yaml:24`) is deleted |
| 2 | `cycle_close` — `POST /work-cycles/{cycle_id}/close` | `status` (5 values), `action ≤ 300`, `done_by`, `met [{n, evidence_path}]`, optional `block {kind, ask ≤ 300}`, `next_step ≤ 300`; ≤ 800 in total (8a requirement 5) | ≤ 200: `{ok, goal {progress_before, progress_after, status}, accepted [n], rejected [{n, why}], proposal_id?}` | One transaction: check each evidence path on disk (the existing `_verify_deliverable_path`, `goals.py:81-109`), refuse a path already credited (hash), tick criteria, compute progress = met / total, maintain the stall counter, update the goal, insert the cycle row, set the control keys in their one home, insert one activity. `success` is refused without a newly met criterion. `block` parks the goal and files one proposal. One close per `cycle_id` |
| 3 | `workspace_search` — `GET /workspace/search` | `q` (literal or glob), `scope` (`memories`, `source`, `both`), optional `path`, `in` (`name`, `content`), `limit ≤ 20` | ≤ 4,000: `matches [{scope, path, line, snippet ≤ 160, bytes, modified}]`, `total` | The allowlists and deny rules of `artifacts.py` and `source.py` unchanged; no regular expressions; time cap 1 s; an answer for the wrong namespace says where the name does exist. A content scan of the whole workspace took 0.11 s warm and 1.26 s on first pass on the host (measured offline; slower inside the container is possible, HYPOTHESIS) |
| 3b | Range reads on `read_artifact` | add `start_line`, `max_lines`, `tail` | same shape as `/source/file` (`source.py:372-497`): `total_lines, truncated, next_start_line`; default cap 20,000 characters | No behaviour change today: the largest artifact read in the window is 17,407 characters |
| 4 | Delegation receipt (part of S-167) | – | `spawn_focused_agent` returns ≤ 2,000 in total (8a requirement 20): `answer`, `status`, `artifacts [{path, bytes, sha256, head ≤ 600}]`, `tool_calls` as a count | The engine collects the paths of the delegate's successful writes; today the full `tool_calls` and `tool_results` are returned (`aria_skills/agent_manager/__init__.py:537-550`) |
| 5 | Covered by 3 (`head=N` returns the first N lines of the best match) and by `list_artifacts(summary=true)`: per sub-directory count, bytes, newest date, ≤ 1,500 | – | – | Summary is computed from the index of section D |
| 6 | Write receipt on `write_artifact` | add `mode` (`create`, `replace`, `append`) | `{path, bytes, lines, sha256, replaced}` | `size` in bytes, as the read route reports it; `append` lets a long text arrive in two calls instead of failing |
| 7 | `review_inputs` — `GET /reviews/inputs?hours=6` | `hours` | ≤ 4,000: cycles by status; per goal `progress` change; cycles flagged by code (progress without a met criterion, missing deliverable); goals by status and the 5 actionable ones; proposals pending and decided since; consent queue count; top 5 failing tools; quota | The "progress audit" of the Six Hour Review contract (`cron_jobs.yaml`, step 4 of that job) becomes a query over the cycle rows; a pure read |
| 8 | `brief_inputs` — `GET /social/brief-inputs` | none | ≤ 3,000: latest reader digest per platform (≤ 800 each, labelled as untrusted text), last 3 published titles and ids, X budget and link posts left, ≤ 5 events of the day with accepted evidence, known readers for the handles in the digests | A pure read; replaces three `get_social_posts`, one `get_memory`, `get_activities` and the graph look-ups |

Two more read operations fall out of the same data and cost nothing extra: `evidence_for(goal)` (`GET /goals/{id}/evidence`: criteria, last 5 cycles, credited artifacts with hashes, linked proposals; ≤ 2,000) and `workspace_digest(since)` (counts by directory and writer, ≤ 10 changed paths; ≤ 1,200). Both are included in the `cycle_start` packet for the selected goal and are useful on their own to the dashboard and to an MCP client.

Every budget, cap and period in this report (2,500 characters, 20 matches, 1 s, 30 days …) is a proposed value of one catalog (ticket R9-12; the same catalog that requirement 18 of Review 8a asks for), not a constant in a module or a number typed into a tool description; responses carry `truncated` and the limit that was applied.

### C3. Requests saved per day

| # | Operation | Arithmetic | Saved per day | Assumption |
|---|---|---|---:|---|
| 1 | `cycle_start` as a tool | (3.23 − 1) × 64.8 | 144 | The model calls it first. If the scheduler puts the packet in the prompt (S-168) the saving is 3.23 × 64.8 = 209; the two are the same saving, not additive |
| 2 | `cycle_close` | (2.84 − 1) × 64.8 | 119 | The model ends with one call. Not counted: the final-answer call and forced summaries (Review 3 ticket 7) |
| 3 | `workspace_search` on source, range reads | (4.72 − 2.5) × 25.9 | 57 | One search and one or two targeted reads replace 4.72 iterations; range 45 to 70 for 3.0 to 2.0 |
| 7 | `review_inputs` | (4.6 − 1) × 4 + (5 − 1) + (3 − 1) | 20 | Scheduled frequency; 16 at the observed 2.8 reviews a day |
| 5 | `workspace_search` on her files | 13.3 + 5.0, two thirds | 12 | A third of the follow-up reads stay necessary |
| 4 | Delegation receipt | 23.6 × 0.5 | 12 | Half of the check reads are satisfied by the 600-character head and the hash |
| 6 | Write receipt | 8.0 | 8 | – |
| 8 | `brief_inputs` | 3 + 1 | 4 | Main effect is that the writer keeps its iterations for writing |
| | **Total** | | **376** | 40% of the 944 tool iterations a day in the window |

Characters removed from context are a second effect: sequence 1 alone removes 13,759 characters of instruction file per cycle (about 3,400 tokens on each later call of the cycle, Review 3 section 8, rank 5).

## D. Her freedom

### D1. What is exploratory and must stay free-form

| Category (examples by kind, not content) | Evidence that it is used |
|---|---|
| Research and investigation notes (`research/<subject>_<date>.md`) | 45 writes, 75 reads; the same analysis file read in 13 sessions |
| Specifications and designs before a proposal (`specs/…`) | 26 writes, 34 reads; 17 of 19 written paths read again |
| Working folders, including experiment folders with results (`work/EXP-<n>/results.json`, test inputs) | 47 writes, 78 reads; one test-input file read in 10 sessions |
| Drafts of texts | 11 writes, 10 reads |
| Scratch code run in the sandbox (`work/*.py`) | 19 writes; 67 `sandbox__run_code` calls since 12-14 |
| Checklists and runbooks she writes for herself (`knowledge/*checklist*`, `plans/*/runbook.md`) | read in 6 and 3 sessions |
| Roundtable syntheses, reflections | few, kept |

None of these has a schema worth enforcing, and none duplicates a table. They are also the files other sessions actually read (52% of written paths are read by another session).

### D2. Making free-form work cheaper without constraining it

| Measure | What it changes for her | Layer |
|---|---|---|
| Range and tail reads on artifacts (C2 3b) | Reads the part she needs; nothing changes for small files | route, client, existing tool |
| `workspace_search` (C2 3) | Finds a file by name or content without listing and guessing | new route, client method, one tool |
| Directory summary (`list_artifacts(summary=true)`) | Counts, sizes and newest dates per sub-directory in ≤ 1,500 characters | existing tool, one parameter |
| An index she can query | Table `artifact_index`: path, category, bytes, sha256, modified, writer agent and session, goal or ticket id, type, status, title (first heading), last read, read count. Written by the artifact write and read routes; a nightly reconcile covers files written by other processes. It is derived data: rebuildable from disk at any time | table, ORM, the two existing routes |
| Soft conventions | Optional front-matter (`goal`, `type`, `status`) read by the indexer; today 19 of 1,633 Markdown files have front-matter, so nothing may depend on it. Files without it are indexed by path and heading | none in code beyond the indexer |
| Keep or scratch | `write_artifact(…, keep=true)` or `keep=false` or a one-line front-matter field; default by directory, a catalog value (`work/`, `sandbox/` scratch; `research/`, `specs/`, `knowledge/` keep). She can flip it with `mark_artifact` (a parameter of the write tool, not a new tool) | index column |
| Archiving with notice | Scratch files not read for 30 days and machine tiers past their documented lifetime move to `archive/<month>/`; the `cycle_start` packet carries one line a week before ("412 scratch files will be archived on <date>; mark what you want to keep"), and `workspace_digest` lists what moved. Nothing is deleted | scheduled job, index |
| Quota as information | The digest shows files and megabytes per directory and per day; no hard limit. At 17.2 MB the workspace is not a storage problem; the cost is listings and backups | digest |

### D3. Where a constraint would remove a behaviour Sprint 11 found harmful

| Behaviour (12-13 review) | Still visible in the window | Constraint that removes it, and what stays free |
|---|---|---|
| Code patches against guessed function bodies | 49 `.py` writes, 27% after a `read_source` in the same session; 22 writes into the workspace `skills/` and 10 failed source look-ups for names that exist only there | `propose_patch(file_path, start_line, end_line, proposed_code, rationale)`: the server reads the current lines itself through the source route and stores the diff; a path or range that does not exist is refused. The model can no longer supply `current_code` (today an argument of `propose_improvement`, `aria_skills/api_client/skill.json:856-900`). Scratch code in `work/` and the sandbox stays free |
| Re-creating parked initiatives as files | 20 writes (5.0 a day) into paths that name consent, `sync_jobs`, identity evolution or cron sync, by all five agents | On write, the index compares the path and title with parked goals and dismissed proposals and answers with a `note` naming the operator's decision; the write is not refused. A new goal on the same subject is refused by the goal or ticket route (dedupe rule of Review 8c), which is where the cycles were spent |
| Approvals written in the operator's name | 0 `write_artifact` calls with approval wording; 1 proposal text contains such wording (not read) | Already structural: no file or memory key grants consent (souvenir of 12-13, Guardrails). Add: operator decisions are rows she can read through `cycle_start` and `get_proposals`, so there is no reason to write one down herself |
| Self-edited operating contract | 0 writes to `HEARTBEAT.md` in the window (`Q` on error text `operator-controlled`: 0) | Already structural (`artifacts.py:46-49`). The remaining cost is reading it by tool 69 times a day |
| Deliverable = the cycle's own log | 199 of 428 writes are cycle logs | `cycle_close` makes the log a row; a log can no longer be credited as evidence |

## E. MCP: when it helps and what it costs

### E1. What exists in the repository

| Item | Finding |
|---|---|
| Dependency | `mcp>=1.0.0,<2.0` (`pyproject.toml:39`); present since commit `761c8e2`, bound last touched in `bd421cb` (2026-03-14) (`git log -S`) |
| Installed | `mcp==1.30.0` in the aria-engine and aria-brain images (`stacks/brain/locks/aria-engine.txt:41`, `aria-brain.txt:40`; `ls site-packages` in both containers). Not in the aria-api, aria-web or sandbox locks |
| Imports | 0. `grep -rnE` for `from mcp`, `import mcp`, `FastMCP`, `stdio_client`, `mcp.server`, `mcp.client` over all tracked `.py`, `.yml`, `.toml`, `.sh`, `.json`: no match |
| Server or client module | None. `aria_engine/mcp_server.py`, `mcp_client.py`, `mcp_servers.yaml` do not exist and never existed in git history (`git log --all --diff-filter=AD -- 'aria_engine/mcp*' '*mcp_servers.yaml' 'tests/*mcp*'`: empty) |
| Entrypoint, compose service, port, environment variable | None (`grep -n -i mcp stacks/brain/docker-compose.yml aria_engine/entrypoint.py aria_engine/config.py`: empty) |
| Tests | None |
| Design | `aria_souvenirs/aria_v2_210226/plans/MCP_HYBRID_ARCHITECTURE.md` (2026-02-21, status PLANNED) and tickets E11-S60 to S66: a client adapter and a server exposing the whole skill registry. Not implemented |
| Other mentions | `aria_skills/SKILL_STANDARD.md:160` (the schema key `input_schema` follows the MCP convention); Review 7 recommends removing the dependency (0 imports) |

So today MCP is an unused package in two images. It does not run.

### E2. What MCP offers now (read 2026-12-18)

| Topic | Fact | Source |
|---|---|---|
| Current revision | `2026-07-28` (`/specification/latest` redirects to it). Previous: `2025-11-25` | [1] |
| Statelessness | No `initialize` handshake and no protocol session; each request carries protocol version and client capabilities in `_meta`; servers implement `server/discover`; state across calls uses explicit handles passed as tool arguments | [2] |
| Transports | stdio and Streamable HTTP (each message an HTTP POST to one endpoint; JSON or a request-scoped SSE stream). SSE resumability was removed | [2][3] |
| Server features | Tools (model-controlled), resources (application-driven, URI-addressed), prompts (templates for users) | [1][4][5] |
| Structured output | `outputSchema` per tool and `structuredContent` in results; any JSON Schema 2020-12 keyword | [2][4] |
| Change notifications | `subscriptions/listen` with `toolsListChanged`, `resourcesListChanged`; `tools/list` should have a deterministic order and carries `ttlMs` and `cacheScope` | [2][4] |
| Long-running work | Tasks moved out of the core into the extension `io.modelcontextprotocol/tasks`: a durable handle, `tasks/get` polling, `tasks/update`, `tasks/cancel` | [2][6] |
| Asking the user | Elicitation through "multi round-trip requests": a result with `resultType: "input_required"` and a retry carrying the answers | [2][4] |
| Tool-list size | Guidance for hosts: load all tools while definitions are small; switch to progressive discovery (a `search_tools` meta-tool, then one full definition) once definitions exceed about 1% to 5% of the context window. Some providers offer tool search natively; one provider's page states that selection accuracy degrades beyond 30 to 50 tools. Cited as evidence only: a paid hosted feature is not a recommendation here | [7][8] |
| Skills over MCP | Official extension, served through resources; host and SDK support "still being implemented" | [9] |
| Authorization | Optional. HTTP transports: OAuth 2.1 with protected-resource metadata (RFC 9728). stdio servers should not use it and take credentials from the environment | [10] |
| Python SDK | PyPI `mcp` 2.3.0 (2026-10-02) is the stable line and speaks `2026-07-28`; `FastMCP` was renamed `MCPServer`. 1.30.0 (2026-09-07) is the maintenance line. 2.x depends on `httpx2`, `pydantic>=2.12`, `starlette`, `pyjwt` | [11][12] |
| Not confirmed | Which protocol revisions SDK 1.30.0 speaks; whether the free OpenRouter models Aria uses support provider-side tool search or deferred loading | – |

Measured against that guidance, Aria's orchestrator is already past the threshold: 21.9k tokens of schemas (Review 3) are 8.4% of the model's 262,144-token window and 18% of the 120,000-token prompt budget.

### E3. The two directions

| | (a) Aria's API as an MCP server | (b) Aria as an MCP client |
|---|---|---|
| Who benefits | External clients: the operator's coding-assistant sessions that run the sprints. Today such a session learns Aria's state by hand; this review needed about 45 SQL queries and directory walks to answer "what did she do in four days" | Aria's agents, by consuming third-party servers as skills |
| What the repository has | Nothing running; a February design that exposes all skills | Nothing running; the same design |
| Fit with the five-layer method | A thin adapter on top of the API (or of `api_client`), never on the database. It can only call routes that already exist, so the routes of section C come first. Operator-only gates stay in the API (`src/api/auth.py:88-99`, `proposals.py:30-35`) | A new layer below the tool registry; each remote tool becomes a registered tool with its schema |
| Security | Read-only by default. A new third credential ("observer") limited to an explicit list of routes that do not write; several GET routes write today (Review 1 finding 14), so "GET only" is not a sufficient rule. Never the admin key and never `X-Operator-Key` (`auth.py:27-28`). stdio on the Mac, so no new port and no OAuth; a remote endpoint would need the OAuth resource-server parts of the specification behind Traefik. Free text (goal titles, notes) off by default, ids and counts on, because assistant transcripts leave the machine | Third-party tool descriptions and results are untrusted text by the specification's own words; every server is a new injection and exfiltration path. Only acceptable for an isolated agent with no other skills, the model used for `publisher` |
| Token cost | Paid by the external client on each of its model calls unless it defers loading. Whole registry: 316 tools × 110 tokens = 34.8k. Curated: 6 tools × about 150 = 900 tokens; resources cost 0 until read | Paid by Aria on every call: a server with 30 tools adds 3.3k tokens to each of the 9.9 calls of a cycle (32.7k per cycle) on top of 21.9k. No deferred loading is confirmed for her models, so she would need her own (the `skill_guide__list` and `skill_guide__read` pair is the existing equivalent: 23 calls each in the window) or the per-job profile of S-169 |
| Cost in quota | None for Aria | One request per tool iteration, as for any tool |
| Recommendation | Build small, after the routes exist (ticket R9-10) | Not now. Revisit only for a concrete server that replaces a skill she maintains herself, and only behind S-169 |

Net effect on Aria's own tool list (110 tokens per tool = 21,934 / 200; 3.93 characters per token):

- Purpose-built tools replace calls, not tools: `get_memory`, `get_goals`, `update_goal`, `read_artifact`, `write_artifact` stay necessary for free-form work. Adding the five new tools of section C (`cycle_start`, `cycle_close`, `workspace_search`, `review_inputs`, `brief_inputs`) at about 150 tokens each costs about 750 tokens per call.
- The exchange has to come from tools that are dead or always refused. 15 `api_client` tools qualify (`Q "… WHERE skill_name='api_client' … GROUP BY tool_name"`, 30 days): `get_hourly_goals`, `create_hourly_goal`, `update_hourly_goal`, `get_performance_logs`, `create_performance_log`, `update_task` (0 calls in 30 days); `create_task`, `trigger_schedule_tick` (1 since 12-14); `get_latest_heartbeat`, `create_entity`, `create_relation` (0 since 12-14; the last two duplicate the `knowledge_graph` skill); `delete_artifact`, `delete_memory`, `delete_goal`, `sync_jobs` (0 successes: operator-only). Together 4,402 characters, about 1,120 tokens.
- Net: 5 added, 15 removed: **10 tools fewer and about 370 tokens fewer per call**, before any per-job profile. With S-169 a work-cycle profile can also leave out the tools the two cycle operations make rare.

Where a plain API route + `api_client` method + one tool in an existing skill is the better answer: everything Aria's own agents call. The registry runs tools in-process; MCP would add a JSON-RPC hop, a second schema format and a process to keep alive for the same result, and the API container is at 84% of its memory limit.

Where MCP adds real value: (1) interoperability with external assistants through one small standard server instead of ad-hoc SQL; (2) resources for large read-only context that should not be a tool result (`aria://mind/HEARTBEAT.md`, a souvenir, a sprint ticket, the workspace summary), which cost nothing until the client reads them; (3) typed outputs (`outputSchema`) that an assistant's code can process without passing every row through the model. Tasks and elicitation are not needed: the file and state routes answer in 5 to 127 ms, and anything that needs approval is operator-only by design.

## F. Effect of the sprints on her

### F1. Adoption since 12-14 (`skill_invocations`, 6,194 calls, 237 failures, 146 tool names)

| Tool | Calls | Failures | Note |
|---|---:|---:|---|
| `api_client__read_source` + `list_source` | 727 | 42 | Adopted at once, mostly by `devops` (420). In the TC window 15 failures name a workspace or unlisted root (`skills/`, `work/`, `plans/`, `tests/`) and 10 a prototype that exists only in her workspace |
| `agent_manager__spawn_focused_agent` | 216 | 31 | 0.74 per cycle. Average 76 s |
| `api_client__propose_improvement` | 29 | 0 | 26 proposals waiting, 0 reviewed |
| `api_client__get_proposals` | 16 | 0 | 23,159 characters on average: the list returns every field of 25 rows, code included (`src/api/routers/proposals.py:61-78`) |
| `agent_manager__start_roundtable` | 4 | 1 | – |

### F2. What she still gets wrong (TC, error text of failed results)

| Pattern | Count in 3.98 d | Cause | Fix |
|---|---:|---|---|
| `spawn_focused_agent` with a `model` argument | 22 of 212 calls, **22 failures** ("Unknown or disabled model: trinity") | The schema offers `model` (`aria_skills/agent_manager/skill.json`); her documents name the alias; `_validate_model` compares it with the ids of `/models` (`agent_manager/__init__.py:76-91`, `:429-433`). Why the alias is not accepted was not verified (no HTTP call): HYPOTHESIS | Remove `model` from the schema of this tool: the specialist's model is configuration |
| `write_artifact` "missing a required argument" | 32 (`content` 18, `filename` 14) | 13 argument strings are not valid JSON; long contents (p90 6,945 characters). HYPOTHESIS: the call is cut at the output limit and repaired into valid JSON without the missing field | `mode="append"`; say the size limit in the description; when the engine repairs a truncated call, answer "arguments were cut at N characters" instead of a type error |
| `create_activity` without `action` | 12 | Same class | Same |
| `get_goals` with a status that cannot match | 188 empty answers | Section C1 | Unknown status answers 400 with the valid list; the contract names real statuses; `cycle_start` removes the need |
| `list_source` / `read_source` on a workspace path, or `read_artifact`-style names | 25 | Two namespaces with the same directory name (`skills/`) | Error text names the other tool; `workspace_search(scope="both")` |
| Unknown tool names | 19 (telemetry since 12-14) | Bare names (`list_source`), invented names (`api_client__search`, `sandbox__list_files`) | The `available_matches` answer already exists; canonicalise the bare name of a unique tool instead of failing |
| `get_agent_stats`, `send_to_agent` | 6 of 6, 6 of 10 | Session ids of finished delegates | Outside this review; S-167 |
| Operator-only calls (`delete_memory`, `sync_jobs`, `delete_artifact`) | 10 | Refused by design | Remove from her tool list (E3) |

Iterations in which every tool call failed: 165 (41 a day), by first tool: `write_artifact` 40, `spawn_focused_agent` 31, `list_source` 21, `read_source` 12, `read_artifact` 7. Each is a provider request with no result.

### F3. Documents she re-reads most

`memory/HEARTBEAT.md` 275 times (3.78 M characters); `skill_guide__list` 23 times at 10,074 characters; `skill_guide__read` 23 times; among source files `aria_skills/pattern_recognition/__init__.py` 30, `src/api/main.py` 28, `aria_agents/coordinator.py` 22, `aria_skills/api_client/__init__.py` 16. The three copies of `HEARTBEAT.md` (`aria_mind/`, `aria_memories/`, `aria_memories/memory/`) are byte-identical (md5), 13,054 bytes.

### F4. What she asked for herself (as reported by the lead today; checked against data where possible)

| Her statement | What the data shows |
|---|---|
| Knowledge-graph queries often return nothing | `knowledge_graph__query`: 14 calls, 4 type errors (argument `query` does not exist), 6 empty answers; `get_entity` 3 of 3 failed; `unified_search__memory_search` 8 of 8 empty (the mismatch of Review 1 finding 10) |
| Memory categories flood with repetitive goal-progress entries | 0.49 `working_memory__remember` and 0.78 `set_memory` per cycle for the same two keys; 272 `last_cycle_summary_goal-<id>` keys (Review 2 E) |
| She cannot see which proposal outcomes changed anything, nor approval timelines | The table has `status`, `reviewed_by`, `reviewed_at` and no decision note or link to a change (`\d aria_data.improvement_proposals`); the review body carries only `status` and `reviewed_by` (`src/api/schemas/requests.py:198-201`); 26 proposals wait since 12-14 |
| Blocked by operator restrictions on cron and code, and by on-hold goals | 64 goals on hold (10 new since 12-14), 1 active, 0 pending; 18 `create_goal` calls from work cycles in the window |

### F5. Help she would feel immediately

In order: (1) the work cycle starts with its inputs in hand instead of look-ups (R9-1); (2) one closing call that says what was accepted and why something was refused (R9-2); (3) a search over her files and her source that answers "that name is in your workspace, not in the code" (R9-3); (4) a delegation that returns paths, sizes and first lines of what the specialist wrote (R9-4); (5) no failing `model` argument and no silent empty `get_goals` (R9-6); (6) a decision note and dates on every proposal, shown in her packet (R9-8); (7) a typed way to propose a patch against lines the server reads itself (R9-8); (8) a weekly line saying what is about to be archived, and a way to keep it (R9-7).

## What works and must stay free

- The artifact contract of S-104 and S-119: canonical paths, `filename` returned by the listing, near-miss resolution, containment, the protected-file rule in one place (`artifacts.py:46-49`). Read failures fell from 727 in 30 days to 13 in four.
- Source read access (`source.py`): bounded output, numbered lines, `next_start_line`, clear errors. It is the model for range reads on artifacts.
- `write_artifact` already returns the canonical `path`, and the goal route already refuses a deliverable that is not on disk (`goals.py:81-109`). The proposals tool is used and operator-only review holds (26 submitted, 0 self-approved).
- The scheduler's pre-fetch of working memory (`aria_engine/scheduler.py:703-737`) and the delegate budget in session metadata (`chat_engine.py:111-114`) are the two mechanisms the new operations reuse.
- Tool selection per agent by skill list (`aria_engine/tool_registry.py:541-561`): specialists already carry fewer schemas.
- Free: any file in `research/`, `specs/`, `work/`, `drafts/`, `plans/`, `knowledge/`; her naming; her folders; scratch code and sandbox runs; writing a note about anything, including parked subjects. No ticket below refuses a write to those directories.

## Licences and single source of truth

### Rule A — open source, free, commercial use possible

Aria's own licence reserves commercial use to the owner (`LICENSE`, sections 1 and 2), so everything she depends on must allow it. Licences were read on 2026-12-18 at the sources given. R9-1 to R9-9, R9-11 and R9-12 add **no** new library, service, runtime, hosted API or model: they are routes, tables and manifest entries on the existing stack. Only R9-10 adds a package.

| Component | Used for | Licence | Class |
|---|---|---|---|
| PostgreSQL (existing) | new tables and columns | PostgreSQL License [13] | Permissive |
| FastAPI, SQLAlchemy, Pydantic, PyYAML; httpx; asyncpg (existing); Python standard library | routes, ORM, client, catalog loader; workspace search without any external search tool | MIT; BSD-3-Clause; Apache-2.0 [14]; PSF-2.0 [15] | Permissive |
| `mcp` 2.3.0 with `mcp-types`, `anyio`, `jsonschema`, `pydantic`, `PyJWT`, `typing-inspection`; `httpx2`, `starlette`, `sse-starlette`, `uvicorn`; `opentelemetry-api`, `python-multipart`; `cryptography`; `typing-extensions` | R9-10 only | MIT; BSD-3-Clause; Apache-2.0; Apache-2.0 OR BSD-3-Clause; PSF-2.0 [14][16] | Permissive |
| MCP specification, Tasks extension, MCP Inspector | protocol implemented by R9-10; optional verification tool | Apache-2.0 for new contributions, MIT for older ones not yet relicensed, CC-BY-4.0 for documentation; `ext-tasks` Apache-2.0 [17] | Permissive. Implementing a protocol copies no code |
| Provider-side tool search (cited in E2) | – | Proprietary feature of paid hosted model APIs [8] | **Rejected**: not open source, not free. Deferred tool loading for Aria is her own code (`skill_guide` pattern, S-169) |
| Coding-assistant products as MCP clients | – | Commercial products | **Not relied on**: R9-10 follows the open specification and works with any client; no saving in section C depends on it |
| Docker Desktop, the runtime on this Mac (`docker info`: "Docker Desktop", engine 29.8.0); existing, not added here | – | Docker Subscription Service Agreement: free for personal use, education, non-commercial open source and businesses with fewer than 250 employees and under $10 M revenue; paid otherwise [18] | **Not acceptable as a recommendation** (paid business terms). No ticket here needs it: the stack runs on Docker Engine (Apache-2.0) or Colima (MIT) [19]. A decision for Review 7, S7-20 |
| psycopg 3, the API's database driver on this host (`src/api/db/session.py:33-37`; `stacks/brain/locks/aria-api.txt:51`); existing, reached by every new table through the ORM | – | LGPL-3.0-only [14] | **Copyleft**: used here as an unmodified imported library; its code must not be copied into Aria, and the LGPL's notice and replaceability duties apply if Aria is distributed. Review 8a finding A2 proposes the permissive `asyncpg` (Apache-2.0), already declared; no ticket here depends on which driver is used |

Not examined here: the commercial terms of the free model tier that the quota arithmetic refers to (existing, Reviews 3 and 7): not confirmed. Designs taken as ideas, with no code copied: the packet and report shape of Review 8c's reference design; the progressive-discovery pattern of the MCP documentation (CC-BY-4.0, no text quoted); the range-read response shape of Aria's own `source.py`.

### Rule B — one source for every list and limit

| Fact or list | Single source | Everything else reads it |
|---|---|---|
| Tools and parameters | each skill's `skill.json` | registry, prompts, documents (drift test of S-105). Adding or removing a tool edits the manifest only |
| Routes offered to an MCP client and to the observer credential | a marker on the FastAPI route (`openapi_extra`), read from the app's OpenAPI document | the R9-10 adapter generates its tool list and schemas from it; the credential's allow-list reads the same marker; nothing is typed twice |
| Workspace categories, protected files, source roots, read and list limits, keep or scratch defaults, archive and retention periods, output budgets | a `workspace` section of the one catalog file in the style of `models.yaml` that Review 8a (requirement 18) asks for; `aria_mind/workspace.yaml` only if that catalog does not come (R9-12). Loaded by one module, served by the metadata route | `artifacts.py`, `source.py`, `goals.py`, `admin.py`, `aria_mind/memory.py`, `api_client` defaults; tool descriptions and `MEMORY.md` stop typing the lists |
| Goal and cycle statuses, block kinds, allowed transitions | the same catalog (8a requirement 8: one vocabulary), returned in the `cycle_start` packet (`allowed_status`) and in OpenAPI | routes, dashboard, job texts (no status names typed in `cron_jobs.yaml`) |
| Agents that may receive a delegation | agent state table and `AGENTS.md` (the non-isolated agents) | `agent_manager` and the tool schema's `enum`, filled when the registry loads |
| Models | `aria_models/models.yaml` | R9-6 removes the free-text `model` argument |
| Iteration and delegate budgets | engine configuration | `agent_manager`; the scheduler passes the number into job texts |
| Instructions of a job | `aria_mind/cron_jobs.yaml`, with the `HEARTBEAT.md` section included by reference | scheduler; no copy inside `aria_memories/` |

Modules: R9-1 and R9-2 are one router, one ORM model, one `api_client` section and two manifest entries; R9-3 one router; R9-5 two routes; R9-7 one model and one job; R9-10 a package outside the five layers. Each is removed by deleting its router include and its manifest entries.

Where the current system breaks the rule in this area:

| # | Finding | Where |
|---|---|---|
| B1 | Workspace categories exist four times and disagree: 20 names in the API (whose comment says "same as MemoryManager"), 14 in the brain, typed lists in a document and in a tool description; five directories on disk (`backups`, `experiments`, `rpg`, `semantic_graph`, `websites`) are in none | `src/api/routers/artifacts.py:30-36`; `aria_mind/memory.py:776-780`; `aria_mind/MEMORY.md:149-153`; `aria_skills/api_client/skill.json:688` |
| B2 | The workspace root is resolved in nine places with three defaults | `/aria_memories`: `artifacts.py:23`, `goals.py:73`, `rpg.py:48`, `memories.py:1473`, `main.py:86`, `admin.py:189`; `/app/aria_memories`: `telegram.py:32`, `aria_mind/HEARTBEAT.md:31`; relative: `aria_engine/tool_registry.py:249` |
| B3 | Source roots and read limits (400 and 800 lines) are typed in documents and manifests beside the code | `source.py:45-46`, `:55-62`; `api_client/__init__.py:1422`; `skill.json:780`, `:793`; `aria_mind/TOOLS.md:91-92` |
| B4 | Route and client disagree on listing defaults (100 by name; 50 newest first) | `artifacts.py:380-381`; `api_client/__init__.py:1923-1924` |
| B5 | Delegation targets are typed five times instead of read from the agent table | `agent_manager/skill.json:92`, `:107`; `agent_manager/__init__.py:372`, `:386`; `cron_jobs.yaml:46-48` |
| B6 | The delegate budget is a constant, repeated as prose; the loop bound is another constant | `agent_manager/__init__.py:375`, `:376-378`; `cron_jobs.yaml:91`; `aria_engine/chat_engine.py:106` |
| B7 | Goal statuses are listed in five code places, and the documents teach names the table does not hold; measured effect: 188 empty answers in four days | `goals.py:134-139`, `:375`, `:442`, `:500`, `:538`; `aria_mind/GOALS.md:9`, `:61`, `:206`, `:233`; `cron_jobs.yaml:28-30` |
| B8 | The cycle status list is typed twice; the files hold 10 values | `aria_mind/HEARTBEAT.md:145`; `cron_jobs.yaml:82` |
| B9 | One instruction document in three byte-identical copies plus a start-up copy step | `aria_mind/`, `aria_memories/`, `aria_memories/memory/`; `src/api/main.py:73-88` |
| B10 | A typed count: "All 40 Active Skills"; 46 `skill.json` files are on disk | `aria_mind/TOOLS.md:158` |

Already right and to be kept as the pattern: protected files live in one set (`artifacts.py:46-49`), and the source route builds its hint text from its own root list (`source.py:126-129`).

## Proposed tickets

Ordered by requests saved per day, then by direct help to her. "Layers" follows the method DB → ORM → API → `api_client` → skill tool. S-1xx are the Sprint 12 tickets named in the brief. No ticket except R9-10 adds a dependency; every limit comes from the catalog of R9-12, which is small and should be done first. Review 8a (section 9, requirements) was read when it appeared: R9-1, R9-2, R9-4 and R9-8 are its requirements 4, 5, 20 and 21 seen from the workspace side, and count against its limit of six orchestrator tools (requirement 12), not on top of it.

**R9-1 — Work-cycle packet (`cycle_start`)** — size M
- Problem: 3.23 read-only iterations open each cycle (209 a day); `HEARTBEAT.md` is fetched by tool 69 times a day; 188 `get_goals` calls return nothing (C1, B7).
- Contract: C2 row 1. Statuses and the selection rule come from the schema enumeration and the catalog, not from the job text.
- Layers and exchange: route `POST /work-cycles`, `api_client.cycle_start`, one manifest entry; MCP: read-only twin `GET /work-cycles/current`. Removed: steps 1 and 2 of the contract (`cron_jobs.yaml:24-26`); `get_hourly_goals`, `create_hourly_goal`, `update_hourly_goal`.
- Saving: 144 a day as a tool, 209 when pre-fetched; about 3,400 tokens on each later call of the cycle.
- Risk and dependencies: the server chooses the goal by the contract's rule; `get_goals` and `update_goal` remain and the packet says why. S-168 (this is the endpoint it pre-fetches: one piece of work), S-157, S-158. Work-tracking redesign: this operation is the resume packet of Review 8a (requirement 4; 8a measures 3.47 read requests per cycle, this review 3.23 in a different window), 8c's `ticket__next` and 8d's capability 8. It must not be built twice.
- Verification and clean-up: the Review 3 query (calls per session by job) shows ≤ 1 leading read-only iteration; ≤ 6 `HEARTBEAT.md` reads a day; empty `get_goals` answers near 0. No store of its own.

**R9-2 — `cycle_close`** — size M
- Problem: 2.84 write-only iterations close each cycle (184 a day); the log file has 44 key-set variants and 10 status values (B8); one fact is written to five places (B).
- Contract: C2 row 2.
- Layers and exchange: table `work_cycle_runs` (or 8c's `ticket_runs`), ORM model, route, `api_client.cycle_close`, one manifest entry; MCP: reading rows yes, closing no. Removed: steps 12 and 13 of the contract, the log file, `create_performance_log`, `get_performance_logs`, `update_task`, `create_task`.
- Saving: 119 a day.
- Risk and dependencies: progress is computed, not asserted; any note file stays possible. S-157, S-158, S-166, Reviews 8a–8d (this is `ticket__report`).
- Verification and clean-up: ≤ 1.2 closing-only iterations per cycle; one row per cycle; 0 new `logs/work_cycle_*.json`. Rows older than the catalog's retention period keep status, goal and counters only; the 3,374 existing files fall under R9-7.

**R9-3 — `workspace_search` and range reads** — size M
- Problem: 122 source-only iterations a day in delegated sessions that have 10; 18 a day of list-then-read; 25 namespace mistakes (C1 rows 3 and 5, F2).
- Contract: C2 rows 3 and 3b; standard library only; roots, deny rules and caps read from the catalog.
- Layers and exchange: route `GET /workspace/search`, parameters on the artifact read route, `api_client` methods, one new and two extended manifest entries; MCP: yes. Removed: `get_latest_heartbeat`, `trigger_schedule_tick`, `create_entity`, `create_relation`.
- Saving: 57 + 12 = 69 a day.
- Risk and dependencies: none for her; listing and reading stay. S-167, S-169.
- Verification and clean-up: ≤ 3 source-only iterations per delegated session; ≤ 1 wrong-root failure a day; answer within the catalog's time cap on the full workspace inside the container. No store.

**R9-4 — Receipts: write result and delegation result** — size S
- Problem: 8 read-backs a day; 23.6 check reads a day after delegations; write size in characters, read size in bytes, no hash (A4); 49,395 characters per delegation result.
- Contract: C2 rows 4 and 6.
- Layers and exchange: result fields and `mode` on `POST /artifacts`; return value of `agent_manager`. No table, no new tool, MCP no.
- Saving: 8 + 12 = 20 a day; about 45,000 characters less per delegation (Review 3 ticket 5).
- Risk and dependencies: she sees less raw delegate output unless she reads the artifact. S-167 (same change).
- Verification and clean-up: ≤ 2 read-back iterations a day; delegation result p90 ≤ 4,000 characters. No store.

**R9-5 — `review_inputs` and `brief_inputs`** — size M
- Problem: reviews spend half their iterations collecting 78k to 129k characters; one of three writer sessions saved no draft (C1 rows 7 and 8).
- Contract: C2 rows 7 and 8; pure reads.
- Layers and exchange: two routes, two `api_client` methods, two manifest entries; MCP: `review_inputs` yes, `brief_inputs` no (reader text). Removed from the agents' list: `delete_artifact`, `delete_memory`, `delete_goal`, `sync_jobs` (always refused; routes stay for the operator).
- Saving: 20 + 4 = 24 a day.
- Risk and dependencies: the review sees a digest computed by code; raw tools remain. R9-2, S-166, S-169.
- Verification and clean-up: ≤ 1.5 read-only iterations per review; ≤ 20,000 result characters per review session; a draft in every writer session that had a brief. No store.

**R9-6 — The calls she gets wrong** — size S
- Problem: 41 all-failed iterations a day (F2); B5, B7.
- Change: remove `model` from `spawn_focused_agent`'s schema and fill its `agent` enumeration from the agent table; unknown `status` in `GET /goals` answers 400 with the values of the one enumeration; job texts and `GOALS.md` stop typing status names; error text for a path in the other namespace; a message for truncated arguments; bare unique tool names resolved.
- Layers: `agent_manager` manifest and code, goals route, `api_client` error helpers, `tool_registry`. MCP no.
- Saving: about 22 a day (5.5 model argument, 6.3 namespace, about 10 truncated writes; the last a HYPOTHESIS).
- Risk and dependencies: none for her. S-108, S-168.
- Verification: 0 "Unknown or disabled model" failures; 0 empty `get_goals` answers for unknown statuses.

**R9-7 — Artifact index, keep or scratch, archive with notice** — size M, **Decision**
- Problem: 11,002 files, 2% read in four days, no way to ask what changed or what a file is for; machine tiers past their documented lifetime (A5, D2).
- Change: table `artifact_index` written by the artifact routes and reconciled nightly; `list_artifacts(summary=true)`; `workspace_digest`; `keep` flag; a monthly move to `archive/` announced in the packet a week before. Defaults and periods are catalog values.
- Layers: table, ORM, artifact routes, scheduled job in `cron_jobs.yaml`, parameters on two existing tools; MCP: summary and digest yes.
- Saving: indirect (feeds R9-1 and R9-3); listings and backups shrink.
- Risk and dependencies: unread scratch files move, nothing is deleted, she is told first. Memory-hygiene tickets for the brain tiers.
- Verification and clean-up: index rows equal files after reconcile; a `keep` file is never moved; the dashboard listing is no longer 1.29 MB. The index is derived data: a row goes when its file goes, and the table can be dropped and rebuilt.

**R9-8 — Proposals she can follow, and `propose_patch`** — size M
- Problem: no decision note, no timeline (F4); patches against code she did not read (D3); the list returns 23k characters.
- Change: columns `decision_note`, `decided_at`, `outcome_ref`, set by the operator's review; the list returns rows without code fields plus counts; `propose_patch` as in D3 (a form of `propose_improvement`, no new tool); decided proposals appear in `cycle_start.operator_notes`.
- Layers: columns, ORM, proposals routes, `api_client`, one manifest entry changed.
- Saving: few requests; removes a cause of shadow proposal files (12 in seven days) and of re-proposals.
- Risk and dependencies: a patch proposal needs a real path and range; free-text proposals stay. Reviews 8a–8d (8c's operator queue would hold these rows).
- Verification: `get_proposals` ≤ 3,000 characters; a reviewed proposal's note is in the next packet; a patch on a non-existent range is refused.

**R9-9 — Tool-list exchange** — size S
- Change: remove the 15 `api_client` manifest entries listed in E3 in the same commits that add the five new ones; rename the workspace convention `skills/` to `work/prototypes/`; replace the typed skill count (B10) by a generated one.
- Saving: 10 tools and about 370 tokens per call. Risk: none measured (10 of the 15 had 0 successful calls in 30 days). Depends on S-169.
- Verification: the drift test of S-105 passes; schema characters for `aria` below 86,166.

**R9-10 — Read-only MCP server for external assistants** — size S to M, **Decision**
- Problem: a sprint session reconstructs Aria's state with SQL and file walks.
- Change: a separate small process over stdio that calls the API with a new observer credential. Its tools and output schemas are generated from the routes that carry the MCP marker (the read routes of R9-1, R9-2, R9-3, R9-5, R9-7 and the quota status), not typed; resources for mind files, souvenirs and the workspace summary. Own dependency lock on `mcp` 2.x (MIT; all dependencies permissive, see Rule A); `mcp` removed from `pyproject.toml` and the two core images (Review 7, S7-09).
- Layers: none of Aria's five except the observer credential in `src/api/auth.py`.
- Saving: 0 requests for Aria; about 900 tokens of schemas for six tools in the client.
- Risk and dependencies: a new credential and a new reader of personal data (mitigations in E3). It needs no commercial product: any client of the open specification works. It is started on demand over stdio, so it is not a new always-on service (8a requirement 15). After R9-1, R9-2, R9-5, R9-7; Review 4 for what may leave the machine.
- Verification: the tool list equals the marked routes; a write through it answers 403; nothing is added to aria-api; checked with the open-source Inspector.

**R9-11 — Stop the brain's tier files** — size S, **Decision**
- Problem: 64 files a day in `deep/promoted`, `medium`, `surface`, `knowledge/consolidations` that no tool reads and that duplicate rows (B).
- Change: write to the tables only, or apply the lifetimes as catalog values (today prose in `aria_mind/MEMORY.md:43-49`). Depends on the memory tickets of Reviews 1 and 2. Verification: new files a day in those directories 0 or bounded.

**R9-12 — Workspace catalog: one source for categories, roots, limits and periods** — size S, first
- Problem: findings B1 to B4, B6, B8, B9: the same lists and numbers in up to nine places, some disagreeing.
- Change: a `workspace` section in the catalog of Review 8a requirement 18, or `aria_mind/workspace.yaml` if that catalog is not built (categories with keep or scratch default, protected files, source roots, read and list limits, output budgets, archive and retention periods) and one loader; the modules named in the Rule B table read it; `GET /workspace/config` serves it to the dashboard and to tools; typed lists in `MEMORY.md`, `TOOLS.md` and tool descriptions are replaced by a reference or generated; one copy of `HEARTBEAT.md`.
- Layers: catalog file, loader, the existing routers, `aria_mind/memory.py`. No table, no new tool, no dependency (PyYAML is in use).
- Saving: none directly; it is what keeps R9-1 to R9-7 from adding a tenth copy. Risk: a wrong catalog entry affects every reader at once; mitigated by a schema check at start.
- Verification: `grep` finds each list in one place; the API and the brain accept the same categories; route and client return the same default listing.

## Open questions for Najia

1. Will the work-tracking redesign (Reviews 8a–8d; 8a's requirements 4, 5, 12, 20, 21) land in Sprint 12? If yes, R9-1 and R9-2 should be built as its packet and report operations; if later, as routes on today's goals with a run table shaped for the migration.
2. May the server choose the work-cycle goal (R9-1), or should the packet offer the top three and let her choose?
3. May unread scratch files be moved to `archive/` after 30 days with a week's notice to her (R9-7), which directories are "keep" by default, and should the brain keep writing `deep/`, `medium/` and `surface/` files (R9-11)?
4. May the 15 unused or always-refused tools leave her tool list (R9-9), with the routes kept for the dashboard?
5. Should the operator's review of a proposal require a short note (R9-8)? It is what she asked for.
6. Is a read-only MCP server for your assistant sessions wanted (R9-10), and may it return goal titles and notes, or only ids and counts?
7. `spawn_focused_agent` with `model` fails 22 times out of 22. Is there a case where the orchestrator should choose the specialist's model?
8. Docker Desktop is free only below 250 employees and $10 M revenue. If Aria is commercialised, should the host move to Docker Engine or Colima (Review 7, S7-20)?

## Sources

MCP facts, all accessed 2026-12-18:

1. Specification, revision 2026-07-28 — https://modelcontextprotocol.io/specification/latest (redirects to `/specification/2026-07-28`)
2. Key changes since 2025-11-25 — https://modelcontextprotocol.io/specification/2026-07-28/changelog.md
3. Transports — https://modelcontextprotocol.io/specification/2026-07-28/basic/transports.md
4. Tools — https://modelcontextprotocol.io/specification/2026-07-28/server/tools.md
5. Resources — https://modelcontextprotocol.io/specification/2026-07-28/server/resources.md
6. Tasks extension — https://modelcontextprotocol.io/extensions/tasks/overview.md
7. Client best practices (progressive discovery, programmatic tool calling) — https://modelcontextprotocol.io/docs/2026-07-28/develop/clients/client-best-practices.md
8. Tool search tool (provider documentation) — https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool
9. Skills extension — https://modelcontextprotocol.io/extensions/skills/overview.md
10. Authorization — https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization.md
11. PyPI `mcp` (versions and dates, dependencies of 2.3.0, note on the 1.x line in 1.30.0) — https://pypi.org/pypi/mcp/json , https://pypi.org/pypi/mcp/2.3.0/json , https://pypi.org/pypi/mcp/1.30.0/json
12. Python SDK, "What's new in v2" — https://py.sdk.modelcontextprotocol.io/whats-new/ ; SDK list — https://modelcontextprotocol.io/docs/2026-07-28/sdk.md

Licences, all accessed 2026-12-18:

13. PostgreSQL License — https://www.postgresql.org/about/licence/
14. PyPI licence metadata (`license_expression`) of `fastapi`, `sqlalchemy`, `pydantic`, `pyyaml`, `httpx`, `asyncpg`, `mcp`, `mcp-types`, `httpx2`, `starlette`, `sse-starlette`, `uvicorn`, `anyio`, `jsonschema`, `pyjwt`, `cryptography`, `opentelemetry-api`, `python-multipart`, `typing-extensions`, `typing-inspection`, `psycopg` — https://pypi.org/pypi/<name>/json
15. Python licence (PSF-2.0) — https://github.com/python/cpython/blob/main/LICENSE
16. MCP Python SDK licence (MIT) — https://github.com/modelcontextprotocol/python-sdk/blob/main/LICENSE
17. MCP specification and Inspector licence text (transition from MIT to Apache-2.0; CC-BY-4.0 for documentation) — https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/LICENSE , https://github.com/modelcontextprotocol/inspector/blob/main/LICENSE ; Tasks extension (Apache-2.0) — https://github.com/modelcontextprotocol/ext-tasks/blob/main/LICENSE
18. Docker Desktop licence agreement — https://docs.docker.com/subscription/desktop-license/ ; 19. Docker Engine (Moby, Apache-2.0) — https://github.com/moby/moby/blob/master/LICENSE ; Colima (MIT) — https://github.com/abiosoft/colima/blob/main/LICENSE

Repository and data: `LICENSE`; files cited inline by path and line; `aria_souvenirs/aria_v3_131226/SOUVENIR_131226.md` and `sprint/ARIA-WORK-REVIEW-2026-12-13.md`; Reviews 1, 2, 3, 7, 8a, 8c and 8d of this folder; queries as given in each section.
