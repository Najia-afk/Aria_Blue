# Review 8a — Work tracking: current state (2026-12-18)

**Verdict.** Work state is recorded in 14 places and no place records who changed it: `assigned_to` is empty on all 902 goals, `updated_at` is not maintained, there is no history table, and the API never learns which agent or session sent a goal update.
A goal's story can be rebuilt only by searching the text of archived chat messages for its id; that works for the three goals tried, costs a scan of an 830 MB table, and loses the delegated work whenever the delegation call timed out.
Bookkeeping is the main consumer of a work cycle: 6.9 of its 9.9 model requests (70%) and 10.1 of its 12.2 tool calls (83%) only read or write state; asking "what should I do next" costs 3.5 requests and 175k input tokens before any work starts.
The delegate receives about 1,300 characters of text, does not get the goal id in 54% of cases, returns 45,809 characters on average, and nothing ties its session to the goal.
Proposals are a one-way street: 15 approved proposals have no path to becoming work, 26 wait, and nothing links a proposal, a goal and a developer-session S-ticket.
The gates added on 12-13/12-14 (operator-only resume and review, acceptance criteria, deliverable check, stall cap) work and are the part to keep; the missing piece is one ticket row with events, an assignee and a compact resume packet.

**Scope and method.** Read-only. Code was read at the lines cited. Numbers come from `SELECT` through the mandated read-only wrapper (written `Q "..."`, short form), from file counts under `aria_memories/logs`, and from the image files named in section 8. No HTTP request to the API or the dashboard (the only network reads are the public licence pages listed in section 9), no LLM call, no write other than this file, no scratch file. Window **W** = 2026-12-15 00:00 to 2026-12-18 00:00 UTC; **WC** = archived sessions with `session_type='cron'` and `metadata->>'job_name'='Work Cycle'` in W (182 sessions). Counts of live tables were taken between 14:23 and 14:38 UTC and move while Aria runs. Najia's two standing rules of 14:41 UTC (open-source and commercially usable parts only; one source of truth, nothing hard-coded) are applied in section 9; licence texts were fetched today from the URLs given there.

**Differences from the brief.** (a) `count(*)` on `aria_data.goals` is **902**, not 1,401: 828 completed, 64 on_hold, 9 paused, 1 active (the four figures in the brief also add up to 901). (b) 26 proposals are in status `proposed` (19 created since 12-14 19:00 UTC), 51 in total. (c) 3,037 `work_cycle_*.json` files at the top level of `aria_memories/logs` (3,343 including subfolders); 147 dated 12-15..12-18. (d) 202 `spawn_focused_agent` calls since 12-14 19:00 UTC, 30 failed. (e) Since 12-14 19:00 UTC: 36 goals created, 44 completed. (f) REVIEW-3 counts iterations before and after the first delegation (4.6 / 5.3); section 4 classifies each iteration by what its tool calls do, which gives 3.93 read-only and 2.95 write-only.

---

## 1. The data model of work today

| # | Store | Fields that carry work state | Written by | Read by | Rows | What a ticket needs that is missing |
|---|---|---|---|---|---:|---|
| 1 | `aria_data.goals` (`models.py:101-121`) | goal_id, title, description (free text: criteria, stall counter, blocker note), status, priority, progress, due_date, sprint, board_column, position, assigned_to, tags, created/updated/completed_at | `POST/PATCH /goals`, `PATCH /goals/{id}/move` (`goals.py:153-180, 475-577`), `GET /goals/board` (reconcile, `:205-244`), GraphQL (`gql/resolvers.py:580-599`); tools `api_client__create_goal/update_goal`, `sprint_manager__*`, `goals__*`; the Python heartbeat loop (`aria_mind/heartbeat.py:599-601`); dashboard Quick Add and drag | every cron prompt, board page | 902 | actor, history, assignee in use, structured criteria, evidence, next action, blocker field, links, cost |
| 2 | Subtasks | title, description, status | `goals__add_subtask` / `complete_subtask` call `POST /goals/{id}/subtasks` and `PATCH .../subtasks/{sid}` (`aria_skills/goals/__init__.py:398, 415-416`); **no such route exists** (`grep subtasks src/api`: none), so the calls fall back to a dict in process memory (`:28, 404-409`) and fail with "Parent goal not found" unless the goal was created through the same skill instance | nobody | 0 persisted | a table |
| 3 | `aria_data.hourly_goals` (`models.py:215-225`) | hour_slot, goal_type, description, status | `/hourly-goals` (`goals.py:582-625`), skill `hourly_goals` (5 tools) | nobody | 34, last created 2026-02-25 | dead store |
| 4 | `aria_data.improvement_proposals` (`models.py:789-805`) | title, description, category, risk_level, file_path, current_code, proposed_code, rationale, status, reviewed_by, reviewed_at | `POST /proposals` by any caller (`proposals.py:38-58`); review and delete operator-only (`:93-131`) | Proposals page; `weekly_summary` | 51 | link to goal or S-ticket, decision note, proposer agent and session, "what happened after approval" |
| 5 | `aria_data.pending_complex_tasks` (`models.py:371-384`) | task_id, task_type, description, agent_type, priority, status, result | `/tasks` CRUD and purge (`operations.py:422-496`), `api_client__create_task/update_task` | Queue Manager page; 5 `get_tasks` calls in WC, each 29 characters | **0** | the only store with an agent field and a result field; unused |
| 6 | Work-cycle JSON files `aria_memories/logs/work_cycle_*.json` | status, goal_id, goal_title, action, deliverable, progress_before/after, evidence, criterion, done_by, stalled_cycles (section 6) | step 12 of the contract (`cron_jobs.yaml:80-85`) through `api_client__write_artifact` | `six_hour_review` reads the newest 6 (`cron_jobs.yaml:203-209`); no code parses them | 3,037 | rows, a key to the goal, a fixed schema |
| 7 | `aria_data.activity_log` (`models.py:133-143`) | action, skill, details JSONB, success | `api_client__create_activity`; `heartbeat.py:676-681`; engine | activities page, roundtable prompt | 18,228 (524 action names) | goal_id column, agent column, session column |
| 8 | `aria_data.thoughts` (`models.py:85-93`) | content, category | scheduler writes the first 500 characters of each productive job's answer (`scheduler.py:805-831`) | memory pipeline | 5,229 | not a record of state |
| 9 | `aria_data.memories` keys (`models.py:66-75`) | `active_goal_reference`, `last_cycle_summary`, `last_review_summary`, `active_focus_level`, `pending_consent_actions` | `api_client__set_memory` | steps 2 and 13 of the contract | 241 rows; 9 keys contain `active_goal_reference`, 44 contain `last_cycle_summary` | one pointer per agent, not many copies |
| 10 | `aria_data.working_memory` (`models.py:679-694`) | same keys again, plus `cron_output/last_<job>` written by the scheduler (`scheduler.py:833-857`) | `working_memory__remember`, scheduler | scheduler prepends 8 items to every cron prompt (`scheduler.py:703-738`) | 346 rows; 16 keys contain `active_goal_reference`, 291 contain `last_cycle_summary` | see REVIEW-1 finding 3, REVIEW-2 E and F |
| 11 | Scoped sessions `aria_engine.chat_sessions(_archive)` | metadata: task, focus, tools_allowed, parent_id, persistent, tool_budget (`agent_manager/__init__.py:459-474`) | `spawn_focused_agent` | nobody after the call returns | 134 in W | goal id, criterion, parent session id, result summary |
| 12 | Cron sessions | metadata: cron_job_id, job_name, origin (`scheduler.py:745-754`); messages hold every tool call with arguments | scheduler | chat page | 226 in W (182 work cycles) | goal id |
| 13 | `aria_engine.cron_jobs` (`models.py:1019-1044`) | agent_id, payload_type, payload, run/success/fail counts | `cron_jobs.yaml` sync | scheduler | 21 (10 as `aria`, 4 `devops`, 2 `creator`, 2 `memory`, 2 `publisher`, 1 disabled persona) | a job is a schedule, not a unit of work |
| 14 | Souvenir tickets (`aria_souvenirs/aria_v3_131226/SPRINT_11_BOARD.md`, `sprint/E12-S1xx-*.md`) and `aria_memories/tickets/` (Q1 sprint folders, 3 `operator_note_goal-*.md` files) | ID, title, priority, points, status, problem, root cause, fix, verification | developer session; operator | humans; Aria only by reading files | 43 S-tickets on the Sprint 11 board, 15 with a ticket file | any id shared with rows 1 and 4 |

Also carrying run state without a goal key: `aria_data.heartbeat_log` (25,521 rows; `details` holds one key, `raw`), `aria_data.skill_invocations` (192,982 rows; has `agent_id`, no session and no goal, `models.py:840-853`), `aria_data.model_usage` (184,857 rows; `session_id` is NULL in all of them).

Queries: `Q "SELECT status, board_column, count(*) FROM aria_data.goals GROUP BY 1,2"`; one `UNION ALL` of `count(*), min(created_at), max(created_at)` over the tables named; `Q "SELECT count(*), count(session_id) FROM aria_data.model_usage"`; `Q "SELECT agent_id, payload_type, count(*) FROM aria_engine.cron_jobs GROUP BY 1,2"`; key counts with `key ILIKE '%active_goal_reference%'` on both memory tables (substring match, so higher than the 11 exact keys of REVIEW-1).

Three facts about the write paths:

- **The `goals` skill loses data.** `create_goal` posts keys the API schema does not have (`id`, `parent_id`, `subtasks`, `notes`: `goals/__init__.py:86-99` against `schemas/requests.py:35-49`) and `update_goal` sends `notes` (`:153-154`), which `UpdateGoal` (`requests.py:52-64`) drops. `list_goals` makes three API calls per invocation: `/goals`, `/goals/board`, `/goals/archive?limit>=100` (`:269, 278, 285`); its two calls in WC returned 17,469 characters on average. Aria used this skill 6 times in W and `sprint_manager` 21 times; the work goes through `api_client`.
- **`sprint_manager__sprint_create` posts to `/goals/sprints`** (`sprint_manager/__init__.py:126`), which does not exist. A sprint is only a string on a goal: 901 goals have `sprint='backlog'`, one has `sprint-7`.
- **A second loop edits goals.** `aria_mind/heartbeat.py:568-681` picks an in-progress goal, moves it to `doing`, patches its progress and logs `goal_work` with `skill='heartbeat'`: 42 such rows in W, next to 35 `goal_work` rows from the cron sessions (`Q "SELECT action, skill, count(*) FROM aria_data.activity_log WHERE created_at in W GROUP BY 1,2"`).

## 2. Who did what

**What each store can answer**

| Question | Where the answer would be | Result |
|---|---|---|
| Which agent changed status or progress | `goals.assigned_to`; an `updated_by` column; a history table | `assigned_to` non-null on **0 of 902**; no such column; no history table (`information_schema.tables`: only goals, hourly_goals, improvement_proposals, pending_complex_tasks match goal/task/proposal/history/audit; no triggers in `pg_trigger`). 0 of 195 `update_goal` calls in W set an assignee |
| When | `goals.updated_at` | not maintained: equals `created_at` on 866 of 902 rows; `PATCH` does not set it (`goals.py:492-510`), the column has only a default (`models.py:121`). Only `completed_at` is a real timestamp; the time a goal went on hold is stored nowhere |
| Does `/goals/history` hold history | `goals.py:338-391` | derived: counts by `created_at` or `completed_at` per day; no stored transitions |
| Activity log | `details->>'goal_id'` | 100 of 241 rows in W have `goal_id` (5,465 of 18,228 overall); 10 have an agent (`done_by`, `agent`); 18 have a session id; `skill` holds `heartbeat`, `orchestrator`, `agent_manager`, `api_client`, `devsecops` or NULL for the same action name |
| In which session | text search for the goal id in `chat_messages_archive.tool_calls` | works; message rows have `agent_id` NULL, so the agent comes from the session row. Needs a date filter on an 830 MB table and depends on archive retention |
| On which evidence | `deliverable_path` argument; description checkboxes; JSON log | `deliverable_path` is checked and returned but **not stored** (`goals.py:488-490`); ticking a criterion resends the whole description (125 of 195 calls, 806 characters on average) and overwrites the previous text; the JSON log has `evidence` in 106 of 147 recent files |
| Requests and tokens | `model_usage.session_id` | NULL on 184,857 of 184,857 rows (FK points at `agent_sessions`, last row 2026-03-07; `models.py:608`). Usable instead: `chat_sessions_archive.total_tokens` and the count of assistant rows per session, with the unlogged calls of REVIEW-3 section 6b missing |
| What was delegated to whom | child session metadata | `parent_id` is the constant `"agent_manager"` on 134 of 134; `goal_id` key on 0 of 134. The only link is the child `session_id` inside the JSON text of the parent's tool result (regex). A timed-out call returns no id |

Why the API cannot know the caller: `ToolRegistry.execute(tool_call_id, function_name, arguments)` receives neither agent nor session (`aria_engine/tool_registry.py:743-748`), `api_client` sends no agent or session header (`grep -i "x-agent\|x-session"`: none), and all agents share one API key.

**Three goals completed this week, rebuilt from stored data**

| | `goal-b62f8414` "EXP-028 Sandbox migration investigation" | `goal-c3075fc2` "ARCH-004 Phase C: Verify patched heartbeat.py and write deployment plan" | `goal-8d8f2569` "SP4-T4: Deploy Token Router to Production" |
|---|---|---|---|
| Row | created 12-17 14:21:07, completed 14:48:18, `assigned_to` NULL, `updated_at` = created, 5 ticked criteria | created 12-17 06:01:05, completed 07:46:39, same, 4 ticked | created 03-16, completed 12-15 12:05:54, same, 5 ticked |
| `update_goal` calls found by text search | 4 in 2 Work Cycle sessions: active → 20 → 20 → completed/100 | 6 in 4 sessions (1 Morning Checkin, 3 Work Cycles): description → in_progress → 50 → 75 (rejected) → 75 → completed/100 | 6 in 5 Work Cycle sessions: in_progress → 20 → 40 → 40 → active/60 → completed/100 |
| Agent of those sessions | `aria` (session row) | `aria` | `aria` |
| Activity rows with this goal_id | 2 (`goal_work`, `work_cycle_complete`), no agent, no session | 2 (`goal_work`), none | 4: 2 `goal_work` from the Python heartbeat loop, 1 `goal_work` (skill `agent_manager`), 1 `goal_completed`; none |
| Sessions whose tool calls name the goal | 2 work cycles: 36 model calls, 41 tool calls, 2,264,797 tokens | 7 work cycles: 80 calls, 5,190,445 tokens; plus 3 review/check-in sessions (38 calls, 3,109,845 tokens) that also handle other goals | 7 work cycles: 61 calls, 4,223,174 tokens; plus 2 six-hour reviews |
| Delegations in those sessions | 2 calls: 1 returned (creator, 18 messages, 407,080 tokens); 1 failed, no child id | 4 calls: 1 failed; devops 223,037; creator 344,163; creator 218,553 tokens | 6 calls: 5 returned, all devops, 1,004,623 tokens together; 1 timed out |
| Delegate was told the goal id | no (task text does not contain it) | no, in all three | in 1 of 5 |
| What cannot be recovered | which criterion each call served; the failed delegation | three sessions between 10:44 and 11:41 still read this goal and one delegated again, three hours after completion; whether that work belonged to it is not decidable | the timed-out delegation ran on as an `analyst` session and wrote two artifacts at 12:00:46 and 12:01:56; it is found only because that delegate itself called `get_goal` with the id |

Queries: `Q "... CROSS JOIN LATERAL jsonb_array_elements(m.tool_calls) tc WHERE m.role='assistant' AND m.tool_results IS NULL AND tc->'function'->>'arguments' LIKE '%<id>%' ..."` (the final assistant row of a session repeats all tool calls and must be excluded, otherwise every count doubles); child sessions by `substring(content from '"session_id": *"([0-9a-f-]{36})"')` on the tool rows named `agent_manager__spawn_focused_agent`, joined to `chat_sessions_archive.id::text`.

**Attribution gaps, stated precisely**

1. No actor on any goal change (no column, no event row, no caller identity at the API).
2. No time of change except completion.
3. No stored link goal → session; only a text search, and a session that names two goals cannot be split between them.
4. No stored link parent session → delegated session → goal; a failed or timed-out delegation is invisible.
5. No stored evidence per criterion; the checklist is rewritten in place.
6. Cost exists per session only; `model_usage` and `skill_invocations` have no session or goal key.
7. Two writers (cron work cycle and Python heartbeat loop) are indistinguishable on the goal row.

## 3. State machine and integrity

**Values in use** (`Q "SELECT status, board_column, count(*) ..."`, 14:23 UTC)

| status | board_column | goals |
|---|---|---:|
| completed | archived | 818 |
| completed | done | 10 |
| on_hold | on_hold | 64 |
| paused | on_hold | 9 |
| active | doing | 1 |

No inconsistent pair exists at rest, because `GET /goals/board` rewrites the column from the status on every call (`goals.py:205-218`). `on_hold` and `paused` are two names for one state: the contract writes `status="on_hold"` (`cron_jobs.yaml:58`), the board move writes `paused` (`goals.py:542`), and `GOALS.md:101-131` still tells Aria to park goals with the board move.

**What the API allows and forbids** (`goals.py`)

| Rule | Lines | Effect |
|---|---|---|
| `status` is any string | `requests.py:40, 56` | `in_progress`, `active`, `pending`, anything is stored; only six values map to a column (`:500`) |
| Leaving hold needs the operator key | `:442-472`, called at `:513` and `:559` | 403 for Aria. A patch that changes only title, description or progress of an on-hold goal is allowed |
| Named deliverable must exist | `:66-119, 488-490` | 422, opt-in: 89 of 195 `update_goal` calls in W carried `deliverable_path`, 1 was rejected; 9 of 34 completions carried none |
| Board column must be one of five | `:546-551` | 400 |
| Test-like titles are skipped | `:26-61, 160, 483` | silent no-op |
| Completed → active, progress down, delete | `:429-439, 475-524` | allowed to any caller; `api_client__delete_goal` is an advertised tool |
| Completion without criteria or with unticked ones | — | allowed; nothing reads the checklist |
| GraphQL `updateGoal` | `gql/resolvers.py:580-599` | sets status with no operator check. HYPOTHESIS that no agent tool reaches `/graphql`; the code path has no gate |

**`GET /goals/board` is a write.** For every completed goal whose column is not `done` it sets `done`, then sets `archived` again for those older than 24 h (`goals.py:213-242`). With 818 archived goals that is about 1,636 row versions per call. The board page calls it every 30 s while open (`sprint_board.html:471-474`) and `goals__list_goals` calls it on every use. `pg_stat_user_tables` shows 242,139 updates against 219 inserts on `goals` (a statistics counter since the last reset, not a row count).

**Integrity counts**

| Check | Result | Query (short) |
|---|---|---|
| Acceptance criteria as a checklist in the description | 74 of 902; 36 of 36 created since 12-14 19:00 UTC; 29 of 775 created before December | `description ~ '- \[[ xX]\]'` |
| Completed with an unticked box left | 12 (9 of the 44 completed since 12-14 19:00) | `status='completed' AND description ~ '- \[ \]'` |
| Completed with progress < 100 | 47 (3 in December) | `status='completed' AND progress<100` |
| Completed since 12-14 19:00 with no file path in the description | 19 of 44 | regex for `dir/file.ext` |
| Empty titles | 2, both completed 12-16 | `btrim(title)=''` |
| Same normalised title | 66 groups, 217 rows, largest group 40 rows, 151 surplus rows; 7 groups / 19 rows among goals created in December | `lower(regexp_replace(title,'[^a-zA-Z0-9]+',' ','g'))` |
| Parked goals re-created | of 73 parked goals, 25 have a later goal with title similarity ≥ 0.6; of the 45 that carry an experiment or sprint id (`EXP-n`, `ARCH-n`, `SPn-Tn`), 40 have a later goal with the same id | `similarity()`, `LIKE '%'||tok||'%'` |
| Parked and old | 73 parked, 34 older than 30 days, oldest 2026-02-17, 8 created since 12-14 19:00 | |
| Goals with a due date / tags / position | 191 / 33 / 0 | |
| Dependency or parent/child relation | none: no column, no table; `parent_id` exists only in the skill's in-memory dict (`goals/__init__.py:95`) | |

The completed goals whose title promises a change to the running system (lead's health check) pass every rule above: the API checks that a file exists under `aria_memories`, not that an endpoint or deployment exists.

## 4. Cost of bookkeeping

All figures: WC, 182 work cycles, 1,803 model calls (9.91 per cycle), 2,223 tool calls (12.2 per cycle).

**Tool calls by purpose**

| Purpose | Calls | Per cycle | Share | Result characters per cycle |
|---|---:|---:|---:|---:|
| Read state (memory keys, goal lists, goal, HEARTBEAT.md, earlier cycle logs, proposals, activities) | 1,194 | 6.56 | 53.7% | 27,656 (13,683 of it is HEARTBEAT.md) |
| Closing writes (goal update, cycle log, memory keys, activity, new goal, proposal) | 642 | 3.53 | 28.9% | 414 (plus 2,086 characters of arguments the model has to generate) |
| Delegation (`spawn_focused_agent`, `send_to_agent`) | 161 | 0.88 | 7.2% | 38,424 |
| Checking a deliverable (read or list other artifacts) | 141 | 0.77 | 6.3% | 3,350 |
| Own action or other | 85 | 0.47 | 3.8% | 1,007 |

**Model requests by purpose** (each non-final assistant row classified by its tool calls)

| Iteration | Requests | Per cycle | Average input tokens | Sum of input tokens |
|---|---:|---:|---:|---:|
| Only state reads | 715 | 3.93 | 52,928 | 37.8 M |
| Only closing writes | 536 | 2.95 | 76,125 | 40.8 M |
| Reads and writes mixed | 3 | 0.02 | 80,221 | 0.2 M |
| Contains delegation, check or own action | 367 | 2.02 | 66,954 | 24.6 M |
| Final answer | 182 | 1.00 | — | — |

Bookkeeping is 6.90 of 9.91 requests per cycle (70%) and 78.9 M of 103.5 M input tokens of the tool loop (76%). At the 60.7 cycles per day that ran in W this is about 419 requests per day; at the scheduled 96 it would be 662 of the 1,000-request quota (REVIEW-3 section 6).

**"What should I do next"**: before the first call that is not a state read, a cycle spends on average 3.47 model requests, 5.97 tool calls and 175,338 input tokens (median 150,334; maximum 15 requests). 181 of 182 cycles start this way. The cron prompt itself is 6,521 characters (contract 4,889 plus the working-memory block).

**Top 15 tools in work cycles**

| Tool | Calls | Per cycle | Avg result chars | Max |
|---|---:|---:|---:|---:|
| `api_client__get_memory` | 429 | 2.36 | 736 | 3,372 |
| `api_client__read_artifact` (183 × HEARTBEAT.md, 21 × earlier cycle logs, 97 × other) | 301 | 1.65 | 10,079 | 17,221 |
| `api_client__get_goals` | 263 | 1.45 | 2,551 | 26,364 |
| `api_client__update_goal` | 192 | 1.05 | 82 | 250 |
| `api_client__get_goal` | 176 | 0.97 | 1,171 | 1,678 |
| `api_client__write_artifact` (133 cycle logs, 27 other, 3 HEARTBEAT.md) | 163 | 0.90 | 170 | 325 |
| `api_client__set_memory` | 155 | 0.85 | 119 | 134 |
| `agent_manager__spawn_focused_agent` | 152 | 0.84 | 45,809 | 453,616 |
| `working_memory__remember` | 72 | 0.40 | 120 | 134 |
| `working_memory__recall` | 59 | 0.32 | 7,627 | 42,078 |
| `api_client__create_activity` | 57 | 0.31 | 86 | 90 |
| `api_client__list_artifacts` | 51 | 0.28 | 2,368 | 10,821 |
| `api_client__get_memories` | 15 | 0.08 | 22,170 | 61,621 |
| `api_client__list_source` | 13 | 0.07 | 1,835 | 4,768 |
| `api_client__propose_improvement` | 12 | 0.07 | 90 | 90 |

Queries: `Q "SELECT m.tool_results->>'name', count(*), avg(length(m.content)), max(length(m.content)) FROM chat_messages_archive m JOIN chat_sessions_archive s ... WHERE WC AND m.role='tool' GROUP BY 1"`; purpose classes by a `CASE` on tool name and on `arguments ILIKE '%HEARTBEAT.md%' / '%work_cycle_%'`; iterations by `bool_and(class)` per assistant row.

**Details behind the reads**

- **Goal lists.** `get_goals(status="in_progress", limit=5)`: 113 calls, 666 characters on average, 52 returned nothing. `get_goals(status="pending", limit=5)`: 82 calls, 2,200 characters, 22 empty. Unfiltered with limit 20: 9 calls, 15,073 characters (about 750 per goal, because the full description comes back). 16 calls used `backlog`, `todo`, `doing` or `all` as a status, which are board columns or no status at all, and got an empty list (`goals.py:132-141` filters on the status column). 90 cycles called `get_goals` twice or more.
- **Memory keys.** `get_memory`: `active_goal_reference` 154, `last_cycle_summary` 92, `last_review_summary` 89, `active_focus_level` 85. The same two keys are written through two tools into two tables: `set_memory` (`active_goal_reference` 81, `last_cycle_summary` 68) and `working_memory__remember` (52 and 17). `HEARTBEAT.md:171-173` says "persist this to working memory (`set_memory(...)`)", which names one store and the tool of the other.
- **Closing.** 118 of 182 cycles wrote the cycle log, 129 updated a goal, 50 created an activity. The log arguments are 1,068 characters on average and repeat goal id, title, progress and action that the goal update, the two memory writes and the activity also carry.

**A resume packet that replaces the reads** (sizes from stored data: 74 goals with checklists, the cycle logs of 12-15..12-18)

| Part | Typical characters | Basis |
|---|---:|---|
| goal id, title, status, priority, assignee | 140 | id 13; title 59 on average (max 100) |
| criteria with state and evidence reference | 600 | 4.2 criteria on average (max 7) × (90 text + state + 40-character path) |
| last action, result, by whom, when | 390 | log `action` 162, `evidence` 188 on average |
| next action | 140 | HYPOTHESIS: same size as an action line; the field exists today only in 180 older logs under three names |
| blocking reason (when blocked) | 100 | |
| links to artifacts | 80 | 2 paths of 40 |
| keys and punctuation | 150 | |
| **Total** | **about 1,500 (1,600 when blocked)** | about 400 tokens at 4 characters per token |

Against today: 13,973 characters of state per cycle (27,656 with HEARTBEAT.md) over 6.56 calls and 3.47 requests. A matching single closing call (criteria met with evidence path, action summary, next action, assignee) is about 600 to 800 characters of arguments against 2,086 over 3.53 calls.

## 5. Delegation as it is

- **What the delegate receives.** A fixed rule block of 517 characters plus the task text (`agent_manager/__init__.py:376-384, 493-501`): user message 1,301 characters on average (max 2,526); task text 805 on average (140 to 2,009). The task also becomes session metadata with focus, tool hints and a budget of 10 iterations / 150 s (`:459-474, 375`), honoured by the engine for any session that carries `tool_budget` (`chat_engine.py:108-125`).
- **Does it know the goal and the criterion.** Only if the orchestrator typed it: 62 of 134 task texts contain a goal id (46%), 96 mention a criterion, 111 mention `write_artifact`. No field carries either. 29 delegates fetched goals themselves; when a delegate calls `get_goals` it gets 36,513 characters on average (max 84,207).
- **What comes back.** The delegate's answer plus all its tool calls and tool results (`:537-550`): 45,809 characters on average, 453,616 at most, 54% of all tool-result characters in work cycles (REVIEW-3). The delegate session is closed and archived (`:521-525`).
- **Is the work recorded on the goal.** No. The rules forbid the delegate to touch goals or proposals (`:376-382`; 3 of 134 did anyway). 84 of 134 delegates wrote an artifact; the orchestrator then credits it by patching the goal. 108 of the 123 cycles with a returned delegation updated a goal afterwards.
- **Failures.** 30 of 202 calls since 12-14 19:00 UTC: 22 "Unknown or disabled model" (the orchestrator passed a `model` argument that `_validate_model` refuses, `:430-433`; 21 × `trinity`, 1 × `trinity_backup`), 6 tool timeouts, 1 missing `task` argument, 1 HTTP error from the message call. An exception inside the call opens a 120 s circuit (`:38, 93-101, 551-553`); the model refusal returns before that point. 23 of 134 delegates hit `human_consent_required`; 4 answered `BLOCKED`.
- **Re-doing.** In 17 of the 123 cycles with a returned delegation (14%) the orchestrator afterwards wrote a deliverable itself; in 68 (55%) it read or listed artifacts to check; 21 cycles called `spawn_focused_agent` twice or more although the contract allows one delegation (`cron_jobs.yaml:91`). After the 6 cycles where every delegation failed, 4 wrote the deliverable themselves.

Queries: `Q "SELECT agent_id, avg(length(metadata->>'task')), count(*) FILTER (WHERE metadata->>'task' ~ 'goal-[0-9a-f]{8}'), count(*) FILTER (WHERE metadata ? 'goal_id') FROM chat_sessions_archive WHERE session_type='scoped' AND created_at in W GROUP BY 1"`; failures by `content NOT LIKE '{"success": true%'` on tool rows, archive from 12-14 19:00 plus the live `chat_messages`.

**Could the scheduler run a ticket assigned to `devops` directly as `devops`?**

| Exists | Where |
|---|---|
| Jobs run as their own agent: 11 of 21 jobs are not `aria` | `cron_jobs.agent_id`, `scheduler.py:745-747` |
| Three payload types: `prompt` (session + tool loop), `skill` (a skill function, no model call), `pipeline` | `scheduler.py:690-692, 880-922` |
| One session per run with metadata, a duration limit and one retry | `scheduler.py:745-754`; `work_cycle` 600 s |
| A budget bound that any session can carry | `chat_engine.py:108-125` |
| Answer written back as a thought and a working-memory item | `scheduler.py:805-857` |

| Missing | Consequence |
|---|---|
| A "next ready ticket for agent X" query with a claim (lease) | two runs could take the same ticket; today selection is done by the model in 3.5 requests |
| Ticket content in the prompt: the payload is the static text of the job row | the agent would have to look the ticket up itself |
| Ticket id in the session metadata; the scheduler sets three keys only | cost and transcript cannot be tied to the ticket |
| Result written to the ticket by code, not by the model | today the closing write is a model action and delegates are forbidden to do it |
| A check without a model call that skips the run when nothing is ready | a `prompt` job costs at least one request even when idle; a `skill` payload could do the check |
| `tool_budget` on scheduler sessions | cron sessions run with the 50-iteration bound (`chat_engine.py:106`) |
| A quota reserve per job | REVIEW-3 section 6d |

## 6. The JSON logs

- **Volume.** 3,037 files, 2.58 MB, 850 bytes on average (2 to 3,711); 435 from March, 61 September, 612 October, 1,210 November, 717 December. All parse as one JSON object. The whole `logs` folder holds 4,174 files and 17 MB.
- **Schema drift.** 608 distinct top-level keys. Present in most files: status 99.3%, action 95.5%, goal_id 95.1%, goal_title 94.8%, progress_after 94.4%, progress_before 94.4%, deliverable 94.0%. Then timestamp 65.2%, focus_level 22.3%, cycle 16.7%, tool_calls_used 10.0%, verification 8.5%. The fields the contract now requires appear late: `evidence` first on 11-15 (5.5% of all files), `criterion`, `stalled_cycles` and `done_by` first on 12-14 (5.3%, 5.4%, 4.4%). The next step is spelled `next_steps` (94), `next_action` (53) or `next_step` (33).
- **Value drift.** 41 distinct `status` values over the history (success 2,098, in_progress 431, completed 227, blocked 53, working 35, no_progress 26, degraded 23, complete 19, idle 14, ...). In the 147 files of 12-15..12-18: success 111, no_progress 17, blocked 11, idle 4, degraded 3, active 1. `done_by` has 16 spellings in 105 files (`devops`, `aria`, `orchestrator`, `aria (orchestrator)`, `creator (delegated)`, ...).
- **Key to the goal.** 2,828 files carry a `goal_id` that matches `goals.goal_id`, 52 carry the UUID, 1 a bare hex prefix, 3 match no row, 153 have none. 496 of the 902 goals appear in at least one file.
- **What is only here.** The per-cycle sequence for a goal: action, criterion served, evidence text, progress before and after, stall count, who did it. The database keeps only the latest progress and the latest description. Session messages hold the same facts as tool arguments, in the archive.
- **Who reads them.** Only the six-hour review, the newest six, by model (`cron_jobs.yaml:203-209`). `grep work_cycle_ src aria_engine aria_mind aria_skills scripts` finds a docstring and one February sanitising script; no route, page or job parses them. Work cycles read earlier cycle logs themselves 21 times in W.

They are the ticket history: one event per cycle per goal, written as files because no table takes them. 95% of the files would load as event rows keyed by goal.

## 7. The human sprint and Aria's board

| | Developer-session tickets | Aria's goals | Proposals |
|---|---|---|---|
| Where | `aria_souvenirs/aria_v3_<date>/SPRINT_<n>_BOARD.md` and `sprint/E<epic>-S<n>-*.md`; five sprint boards from Sprint 6 to Sprint 11 | `aria_data.goals` | `aria_data.improvement_proposals` |
| Author | operator with the developer session | Aria (reviews, check-ins, work cycle); operator through Quick Add | Aria; any API caller |
| Identifier | `S-121`, file `E12-S121-...` | `goal-xxxxxxxx` | UUID |
| Shape | board row (ID, title, priority, points, status, link); ticket file of 103 to 604 lines: problem, root cause, fix with before/after, constraints, dependencies, verification with expected output | title + free-text description with checklist | title, description, risk, optional code |
| Volume | Sprint 11: 43 tickets (27 "board only", 15 with a ticket file, 1 with a report); 4 E13 ticket files in today's folder | 902 | 51 |
| Who executes | developer session, on the code | Aria and her specialists, inside `aria_memories` and through tools | nobody (see below) |
| Closing evidence | commands and their output in the ticket | checklist ticks, artifact path | `status` |

**How they relate.** They do not share an id. Of the 26 markdown files in the two newest sprint folders and the Sprint 11 board, one mentions a goal id. S-128 ("19 obsolete goals parked, operator notice to Aria") is an operator action on goals that exists only as a board line; the notices themselves are three files `aria_memories/tickets/operator_note_goal-*.md`. A third set, `aria_memories/tickets/sprint_1..sprint_7` (the Q1 plan with `SPn-Tn` ids), is where goals titled `SP4-T4 ...` come from. The contract tells Aria to create goals "from sprint tickets (plans/sprint/)" (`cron_jobs.yaml:214, 249`); that folder exists neither in the repository nor under `aria_memories/plans`.

**Where an approved proposal becomes work.** Nowhere in code or contract. `proposals.py:93-117` sets status, reviewer and time and stops. The module docstring describes automatic implementation of low-risk proposals after 24 h (`proposals.py:4-8`); no code does it. The work-cycle contract writes proposals (step 7) and never reads decisions; only `weekly_summary` lists proposals as an input. `api_client.mark_proposal_implemented` calls the operator-only route (`api_client/__init__.py:1787-1794`), so Aria cannot close one. Data: 15 approved (11 by `najia`, 4 by `aria` in February before the gate), last review 2026-10-18, none moved to `implemented` since 2026-02-24; 6 rejected; 26 proposed, all created since 12-14; no proposal was created between 02-24 and 12-14. Review took 1,578 hours on average for approvals by the operator. Among the 26: one pair 16 minutes apart with title similarity 0.92 and two pairs across three days (0.89, 0.81). There is no reviewer note, so a rejection carries no reason Aria could read. This matches what Aria told the lead: she cannot see which outcomes changed behaviour, nor the review timeline.

Queries: `Q "SELECT status, reviewed_by, count(*), max(reviewed_at), avg(reviewed_at-created_at) FROM improvement_proposals GROUP BY 1,2"`; pairs by `similarity(a.title,b.title) >= 0.5`.

**What one shared model has to represent**

| Kind | Author | Executor | Gate |
|---|---|---|---|
| Human ticket (S-number, link to its souvenir file) | operator / developer session | developer session | none |
| Goal | Aria or operator | an agent (assignee) | completion needs criteria met |
| Proposal awaiting approval | an agent | — | operator-only decision with a note |
| Approved proposal | — | operator, developer session or an agent, set at approval | becomes a ticket for that executor |
| Operator decision (approve, reject, resume, park, consent) | operator | — | an event on the ticket, readable by Aria |

Gates to keep: operator-only resume of an on-hold ticket (`goals.py:456-472`), operator-only proposal review and delete (`proposals.py:30-35, 101, 122`), consent for high-impact tools (`tool_registry.py:836-850`), the server-side operator key that the dashboard proxy adds and strips from clients (`src/web/app.py:98-103`), the ban on proposals touching `soul/` (`proposals.py:26-27, 42-43`).

## 8. UI as built

`/goals` and `/sprint-board` are the same page (`src/web/app.py:399-402`); there is no separate goals page and no `goals_*` screenshot.

| Operation | Board (`sprint_board.html`) | Proposals (`proposals.html`) | Queue (`task_queue_manager.html`) |
|---|---|---|---|
| Create | Quick Add: title, description, priority, column, sprint (`:183-217, 425-453`) | no | Add Task (`:553-580`) |
| Read detail | no: a card shows priority, due badge, one-line title, progress, assignee, tags (`static/js/goals-common.js:9-29`); the description, where criteria and blocker live, is shown nowhere; cards have no click handler | whole text and code of every proposal on one page (`:78-108`) | row with result |
| Edit | no | no | status and result (`:582-603`) |
| Delete | no | no (the API route exists) | yes, plus purge terminal / all / selected / older than n days (`:605-709`) |
| Comment | no | no; approve and reject send only status and the fixed text `najia` (`:127-132`) | no |
| Assign | no | no | agent chosen at creation |
| Link | no | no | no |
| Filter and search | a two-option selector, "Backlog Only" / "Current Sprint" (`:91-94`) | by status (`:47-53`) | text search, status, agent, priority |
| Bulk | no | no | select visible, purge selected |
| History | 14-day chart from `/goals/history`; archive table, 4 columns, 15 per page (56 pages) | created time and reviewer | none |

- **Drag and drop.** HTML5 drag events on cards, drop on a lane (`sprint_board.html:125-153, 279-319`). The drop always sends `position: 0` (`:311`), so order inside a lane cannot be set. Dropping on Done completes the goal with no check of criteria (`goals.py:538-562`); dropping on On Hold stores `paused`. Operator moves out of On Hold work because the proxy adds the key. Errors show the HTTP status only. Aria's goals do not use the first two lanes: at 14:23 UTC nothing was in `backlog` or `todo`.
- **Lanes are horizontal rows of 250-pixel cards** (`:9-15, 25`). In `sprint-board_desktop_light.png` (1440 wide) the On Hold lane shows five of 72 cards; titles are cut at about 32 characters (`:29`), readable in full only as a hover tooltip.
- **Phone** (`sprint-board_phone_light.png`, 390 CSS pixels): each lane shows one card and a sliver of the next (1 of 73 on hold); the archive table loses its fourth column (completion date) off the right edge; titles wrap to as many as six lines. There are no touch or pointer handlers and no move button, so moving a card depends on the browser's support for HTML5 drag by long press (HYPOTHESIS, not tested). The chart area is empty in both board screenshots (REVIEW-5 F33: possibly only late).
- **Proposals page.** It requests `per_page: 50` once (`:64-70`) and has no pager; with 51 proposals the oldest is not listed and the counters at the top count 50 (`:111-117`). The desktop screenshot is 19,248 pixels tall; on the phone the page is 1,475 CSS pixels wide (REVIEW-5 line 53; `proposals_phone_light.png` is 2,950 pixels wide at scale 2). `reviewProposal` does not check the response (`:127-137`), so a refused review looks like a reload. No way to mark `implemented`, to turn a proposal into a goal, or to see duplicates together.
- **Queue Manager** (`task-queue_desktop_light.png`): the most complete CRUD of the three, on a table with 0 rows that no contract uses.

## 9. Requirements

Each line names its evidence (§ = section above).

### Licences and single source of truth

Aria's own licence is source-available with commercial use reserved (`LICENSE`, sections 1 and 2), so every part the requirements rely on must stay usable commercially (Rule A) and every list or limit must have one source (Rule B).

**Rule A.** This review recommends no new tool, library, service, runtime, hosted API or model: requirements 1 to 16 are met with parts already in the stack. No design or code is taken from another project; an event table, a claim with a lease and a resume packet are general patterns, and ideas are not code. Licences of the parts relied on, read today:

| Part (use here) | Licence | Class | Read at |
|---|---|---|---|
| PostgreSQL 17.9 with `pg_trgm` and `uuid-ossp` (tables, similarity for duplicate control) | PostgreSQL License | PERMISSIVE | https://www.postgresql.org/about/licence/ |
| pgvector 0.8.2 (in the image `pgvector/pgvector:0.8.2-pg17`; tickets do not need it) | PostgreSQL License | PERMISSIVE | https://raw.githubusercontent.com/pgvector/pgvector/master/LICENSE |
| FastAPI (routes) | MIT | PERMISSIVE | https://raw.githubusercontent.com/fastapi/fastapi/master/LICENSE |
| Pydantic (schemas) | MIT | PERMISSIVE | https://raw.githubusercontent.com/pydantic/pydantic/main/LICENSE |
| SQLAlchemy (ORM) | MIT | PERMISSIVE | https://raw.githubusercontent.com/sqlalchemy/sqlalchemy/main/LICENSE |
| APScheduler 3.x (scheduler) | MIT | PERMISSIVE | https://raw.githubusercontent.com/agronholm/apscheduler/3.x/LICENSE.txt |
| Strawberry (existing GraphQL path) | MIT | PERMISSIVE | https://raw.githubusercontent.com/strawberry-graphql/strawberry/main/LICENSE |
| Flask, Jinja (dashboard) | BSD 3-Clause | PERMISSIVE | https://raw.githubusercontent.com/pallets/flask/main/LICENSE.txt, https://raw.githubusercontent.com/pallets/jinja/main/LICENSE.txt |
| httpx (`api_client`) | BSD 3-Clause | PERMISSIVE | https://raw.githubusercontent.com/encode/httpx/master/LICENSE.md |
| aiohttp (scheduler calls), asyncpg (alternative driver) | Apache-2.0 | PERMISSIVE | https://raw.githubusercontent.com/aio-libs/aiohttp/master/LICENSE.txt, https://raw.githubusercontent.com/MagicStack/asyncpg/master/LICENSE |
| Chart.js 4 (board chart) | MIT | PERMISSIVE | https://raw.githubusercontent.com/chartjs/Chart.js/master/LICENSE.md |
| psycopg 3 (the API's database driver on this Mac) | LGPL-3.0 | COPYLEFT | https://raw.githubusercontent.com/psycopg/psycopg/master/LICENSE.txt |
| Docker Desktop 4.92.0 (the container runtime on this Mac) | Docker Subscription Service Agreement | FREE FOR PERSONAL AND SMALL-BUSINESS USE, paid otherwise: not a recommendation | https://docs.docker.com/subscription/desktop-license/ |

Three findings under Rule A, all in the existing stack:

- **A1. Runtime terms.** `docker info` reports Docker Desktop. Its agreement makes it free for personal use, education, non-commercial open-source projects and small businesses (fewer than 250 employees and less than 10 million USD annual revenue) and requires a paid subscription beyond that. Requirement 15 depends only on a Docker-compatible engine. Permissive engines exist: Docker Engine / Moby (Apache-2.0, https://raw.githubusercontent.com/moby/moby/master/LICENSE), Podman (Apache-2.0, https://raw.githubusercontent.com/containers/podman/main/LICENSE), Lima (Apache-2.0, https://raw.githubusercontent.com/lima-vm/lima/master/LICENSE), Colima (MIT, https://raw.githubusercontent.com/abiosoft/colima/main/LICENSE). HYPOTHESIS that the present stack runs unchanged on them; not tested, and a runtime change is outside this review.
- **A2. Copyleft driver.** The API selects `postgresql+psycopg` on every system except Windows (`src/api/db/session.py:33-37`). psycopg 3 is LGPL-3.0. Here that means: Aria imports it unmodified, which the LGPL allows, with notice duties and the user's right to replace the library when Aria is distributed; its code must not be copied into Aria, and under Rule A as written a copyleft library should not be linked with Aria's code at all. The permissive driver asyncpg is already declared (`pyproject.toml:24`) and already supported by the same function. The ticket module must contain no driver-specific code, so that the choice stays one line. `src/web/requirements.txt:5` also declares psycopg2-binary (LGPL-3.0 or later with exceptions, https://raw.githubusercontent.com/psycopg/psycopg2/master/LICENSE); no import of it was found under `src/web`.
- **A3. Hosted script on the board page.** Chart.js is loaded from jsDelivr at page load (`sprint_board.html:224`), unpinned (`chart.js@4`). The library is MIT, so it can be served from Aria's static folder with its notice kept; the page then depends on no hosted service. The fonts loaded from a hosted service in `base.html:28-29` are the same case and belong to the UX review.

No model is involved in any requirement, so no model-weight licence applies.

**Rule B, the current state in this area.** Each row is one fact typed in several places:

| Fact | Places |
|---|---|
| Board columns and the status ↔ column mapping (four maps in one router, then again in the page, the skill and a prompt file) | `goals.py:205-212, 257-263, 500, 538-544`; `sprint_board.html:18-22, 125-153, 205-207, 252`; `aria_skills/goals/__init__.py:239, 282`; `aria_mind/GOALS.md:101-131` |
| Status names and aliases | `goals.py:134-139, 361, 372, 375, 442`; `aria_skills/goals/__init__.py:132, 469-472`; `sprint_board.html:435` |
| Priorities and their labels | `sprint_board.html:195-199`; `static/js/goals-common.js:10` |
| Agents that can receive work | `agent_manager/__init__.py:372, 385-391`; typed into the prompt at `cron_jobs.yaml:46-48`; `aria_engine.agent_state` holds 12 agents and `aria_mind/AGENTS.md` describes them |
| Delegation limits | budget `agent_manager/__init__.py:375`, the same numbers as prose in `:377-378`, "max 10 tool calls" in `cron_jobs.yaml:91`, timeouts 240 s `:500` and 180 s `:649`, circuit 120 s `:38`, engine bound 50 in `chat_engine.py:106` |
| Scheduler constants | job names that count as productive `scheduler.py:809-811`; 8 items of 200 characters `:711, 719-727`; 500 `:818`; 400 `:842`; 48 h `:849` |
| Proposal statuses, reviewer name, page size | `proposals.py:103`; `proposals.html:48-52, 112`; `najia` in `schemas/requests.py:201` and `proposals.html:131`; 50 in `proposals.html:65` |
| Task statuses | `operations.py:46-47`; `task_queue_manager.html:342-343` |
| Which routes receive the operator key | a prefix list in `src/web/app.py:102` |
| Retention, page sizes, refresh, thresholds | archive after 24 h `goals.py:232`; 15 per page `sprint_board.html:326`; 14 days `:371`; 60 s and 30 s `:469-474`; test-noise markers `goals.py:28-46`; the stall cap of 3 exists only as prose in `cron_jobs.yaml:73-74` |
| The work-cycle procedure | four copies (REVIEW-3 section 2) |

**Rule B, how the requirements meet it.**

| Fact | Single source | How everything else gets it |
|---|---|---|
| Ticket kinds, states, transitions and who may make them, state → column, labels, colours, priorities | one catalog file in the style of `aria_models/models.yaml` (name to be chosen), loaded by the API | a metadata route; every ticket response lists its allowed transitions for the caller; the board builds lanes, filters and forms from the metadata; tables in documents are generated from the catalog |
| Agents that can be assigned | `aria_engine.agent_state` with `aria_mind/AGENTS.md`, carrying an "assignable" attribute | the metadata route; the skill validates against it; no agent tuple in a skill, no agent name in a template or a prompt |
| Tools | the ticket skill's `skill.json` | the tool registry; prompts name tools only through it |
| Jobs per agent | `aria_mind/cron_jobs.yaml` | the scheduler |
| Limits and thresholds (packet 1,500, closing call 800, reply 200, delegation result 2,000 characters; delegate budget; stall cap; duplicate similarity; page sizes; refresh) | the same catalog, or the existing configuration (`aria_engine/config.py`, `src/api/config.py`): one place | enforced by the API and returned in the metadata; prompts refer to "the limit the tool returns" |
| Retention period of every store in requirement 16 | the same catalog | one clean-up job |
| Routes and their gate | the FastAPI app (a marker on the route) | the dashboard proxy reads it instead of a prefix list |

Module shape: one router, one ORM model group, one `api_client` section, one skill with its manifest, one dashboard page that discovers its data. Removing them leaves the rest of Aria untouched; the present goal routes stay until the migration of requirement 13 is finished.

**MUST**

1. **Event trail.** Every create, status change, progress change, criterion change, assignment, park, resume and operator decision is a stored row: ticket id, actor (agent id or operator), session id, time, old and new value. (§2: `assigned_to` 0 of 902, `updated_at` unmaintained, no history table.)
2. **Caller identity reaches the API.** The engine passes agent and session with each tool call; operator identity comes from the key, not from a text field in the body. (§2: `tool_registry.py:743-748`; §7: `reviewed_by` is client text.)
3. **Assignment and hand-off.** A ticket has an assignee and a next action; a delegated or scheduled session stores the ticket id and its parent session id; a delegation that times out stays attached. (§5: goal id in 0 of 134 session metadata, in 46% of task texts; §2: third goal.)
4. **Resume packet.** One read returns id, title, status, assignee, criteria with state and evidence reference, last action and result, next action, blocker, artifact links in **at most 1,500 characters**; "my next tickets" returns at most 5 lines of about 120 characters. (§4: 13,973 to 27,656 characters, 3.47 requests today.)
5. **One closing write.** A single call of at most 800 characters records criteria met with evidence, the action summary and the next action; the server writes the events, the log entry and the pointer; the reply is at most 200 characters. (§4: 3.53 calls, 2.95 requests, 2,086 argument characters per cycle.)
6. **Structured criteria.** Criteria are items with id, text, state, evidence reference, met-by and met-at; an agent cannot reword or delete them; completion is refused while one is open unless the operator overrides. (§3: free text; 12 completed with an open box; description resent 125 times in three days.)
7. **Operator gates on every write path.** Resume from hold, proposal decision, consent, delete; the same check on REST, GraphQL and any new route. (§3 table; §7 gates.)
8. **One status vocabulary**, validated by the server, with one mapping to board columns. (§3: `on_hold` and `paused`; `in_progress` accepted; 16 list calls with column names as status.)
9. **Duplicate and rejected-initiative control at creation.** A new ticket or proposal is compared with open, parked and rejected ones (normalised title, experiment id); a match returns the existing ticket instead of creating one. (§3: 66 groups / 217 rows; 40 of 45 parked ids re-used; §7: three near-duplicate proposal pairs.)
10. **Cost per ticket.** Sessions carry the ticket id so that requests and tokens, including delegated sessions, sum per ticket and per agent. (§2: `model_usage.session_id` NULL on all rows; cost of the three goals only by text search.)
11. **Five layers, no shortcuts.** Tables in `aria_data`, ORM model, router, `api_client` method, skill, agents; no SQL in skills; no read route that writes. (§1; §3: `GET /goals/board`.)
12. **Few tools.** At most six for the orchestrator (next, get packet, create, close/update, assign, propose) and two for specialists (get packet, report result), replacing the 37 work-tracking schemas declared today (api_client 13, goals 8, sprint_manager 7, hourly_goals 5, agent_manager 4; 13,667 characters), three of which call routes that do not exist. (§1; lead: 200 schemas, 69 used.)
13. **Migration without loss.** 902 goals keep their `goal-` ids; the 74 checklists become criteria; 51 proposals become tickets of kind proposal with their decision; the 2,881 log files that resolve to a goal become events; the 156 that do not are kept as files. (§3, §6, §7.)
14. **Backups.** New tables live in `aria_data` or `aria_engine`, which `scripts/aria_backup.sh:74-165` already dumps together with `aria_memories`; a restore is tested once.
15. **No new always-on service.** Postgres, the existing API and the existing dashboard only: the Docker VM has about 2 GiB and the API container is at 82% of its limit (lead).
16. **Retention for every store**, decided and coded:

| Store | Today | Needed |
|---|---|---|
| goals | none; 818 archived rows are rewritten twice per board read | archive flag set once; no rewrite |
| events (new) | — | keep; they are the audit trail |
| cycle log files | none: 3,037 files | stop writing after migration; keep the archive |
| `last_cycle_summary` keys | 44 + 291 rows | replaced by the packet; delete after migration |
| `active_goal_reference` keys | 9 + 16 rows | one pointer per agent on the ticket side |
| proposals | none | closed ones stay as tickets |
| hourly_goals, pending_complex_tasks, their 8 tools and the Queue page | 34 dead rows, 0 rows | retire or fold into tickets |
| scoped and cron sessions | archived, pruned by age | unchanged, plus ticket id |

17. **Licences (Rule A).** Requirements 1 to 16 need no new dependency. Anything added later for work tracking is open source, free of charge and under a permissive licence that allows commercial use, with no paid tier for a feature in use; front-end files are served from Aria's own static folder, not from a hosted service. (Subsection above; `sprint_board.html:224`.)
18. **Single source of truth (Rule B).** Ticket kinds, states, transitions, columns, labels, priorities, assignable agents, limits, thresholds and retention periods each have one source; API responses carry that metadata; templates, skills, prompts and documents contain none of these lists; the feature is one removable module. The character targets in requirements 4, 5 and 20 are values in that source, not constants in code. (Subsection above, table of current violations.)

**SHOULD**

19. **Scheduler pulls work per agent.** A job for `devops`, `analyst`, `creator`, `memory` claims the next ready ticket assigned to it, with a model-free check that skips the run when nothing is ready, the ticket packet in the prompt, a tool budget, and the result written by code. (§5 tables.)
20. **Bounded delegation result.** At most 2,000 characters: summary, artifact paths, criteria claimed; the transcript by reference. (§5: 45,809 on average.)
21. **Proposal loop closed.** A decision carries a note and a time that Aria can read; approval names the executor and creates or links the ticket; "implemented" is set by the executor's closing event. (§7.)
22. **Human tickets in the same model**, with the S-number and a link to the souvenir file as external reference. (§7.)
23. **Operator views.** Board with a detail panel (description, criteria, events, cost), edit, comment, assign, link, filters by agent, status, tag and text, bulk park and close, a per-ticket history, a pager on every list; on a phone a vertical list with move buttons. (§8.)
24. **Dependencies.** `blocked_by` and parent/child between tickets. (§3: none.)
25. **Visibility flag** on tickets so that personal items never reach exported or published records. (Privacy rule of this review.)
26. **One writer per ticket at a time.** The Python heartbeat loop and the cron work cycle either share the claim or one of them stops editing goals. (§1.)

**NICE**

27. Timeline (Gantt) from event times and due dates (191 goals have a due date). No library is recommended here; one chosen later must pass requirement 17.
28. Cost and throughput views per agent and per ticket kind.
29. Import of existing S-ticket files as closed human tickets.
30. Weekly summary generated from events instead of from memory keys.

## What works and must be kept

- **The philosophy**: "To achieve a goal, you must WORK for it" — one concrete action per cycle, work → progress → completion → new goal (`aria_mind/GOALS.md:45-53`); the orchestrator chooses, checks and records, the specialist does the work (`cron_jobs.yaml:44-53`); the board stays lean and never empty (`:216-225`).
- **Progress by acceptance criteria** since 12-14: 36 of 36 new goals carry a checklist; progress = criteria met / total (`cron_jobs.yaml:40-42, 67-71`).
- **Operator gates**: resume from hold, proposal review, consent, and the server-side operator key. 0 of 195 goal updates in W were refused with 403: Aria did not try to resume a parked goal through this tool.
- **Deliverable check on the server** (`goals.py:81-119`): the path is checked against the disk.
- **Stall cap and parking** with one proposal for the operator (`cron_jobs.yaml:56-62, 73-74`).
- **Bounded delegation**: four named specialists, 10 iterations, 150 s, a circuit breaker, a rule block that keeps goal changes with the orchestrator.
- **Per-agent cron jobs with session metadata**, and the `skill` payload type that runs without a model call.
- **Short ids and tolerant lookup** (`goals.py:396-426`), the 193-character sprint summary (`:304-335`), the test-noise filter.
- **The five-layer path already holds for goals and proposals**; the skills contain no SQL.
- **Backup coverage** of both schemas and `aria_memories`.

## Open questions for Najia

1. The brief speaks of 1,401 goals; the table holds 902. Is another store meant, or was 1,401 an estimate?
2. Should the 73 parked goals (34 older than 30 days) be reviewed once and closed in bulk before a migration, or migrated as they are?
3. Who executes an approved proposal: always the developer session, or may some categories (config, cron) be assigned to an agent?
4. Do you want human S-tickets in the same table and board as Aria's tickets, or linked from it?
5. May specialists close their own ticket (the server checking criteria and evidence), or does the orchestrator keep the final tick as today?
6. Should the Python heartbeat loop keep editing goals next to the work cycle?
7. Retire `hourly_goals`, the task queue, their eight tools and the Queue page?
8. After migration, stop writing `work_cycle_*.json` files, and keep or prune the existing ones?
9. Which tickets are personal and must never appear in published souvenirs: a flag set by you, or a default for everything not technical?
10. Where is the consent queue supposed to live? The memory key `pending_consent_actions` was last updated 2026-03-16 while 23 delegated sessions met `human_consent_required` in three days (HYPOTHESIS: the queue write fails or goes elsewhere; not verified).
11. Rule A and the database driver: is importing the unmodified LGPL-3.0 psycopg acceptable, or should the API use asyncpg (Apache-2.0) everywhere?
12. Rule A and the runtime: Docker Desktop is free only for personal use and small businesses. Is a move to a permissively licensed engine wanted before Aria is offered commercially?
