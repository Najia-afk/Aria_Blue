# Review 8c — Agent-native task systems and practice (2026-12-18)

**Verdict.**
1. No product fits behind Aria's API as a component. The agent-native trackers are command-line tools with their own store (Beads: Go and Dolt; Backlog.md and `tk`: Markdown files in git); the two closest designs (Hermes Kanban, OpenAI Symphony) are parts of other harnesses. The designs are worth copying into an ORM model; the code is not worth adopting. The four design sources are MIT or Apache-2.0; Task Master, beads_rust and Inngest are rejected on licence.
2. The systems converge on one small model: a ticket row, dependency edges, a "ready" query, an atomic claim with a lease, one row per attempt, and an append-only history. Aria's goals have the row and none of the other five.
3. Published practice in 2025-2026 agrees on false completion: the worker's statement is not evidence (measured in September 2026: misleading in 80.4% of incomplete runs [45]). Completion is decided by something the worker does not control: a check run by the harness, or a reviewer that starts with a clean context.
4. Reads stay small through the shape of the calls, not through the text format: one read that returns the next unblocked ticket for this agent without bodies, one batch write, references instead of content. Proposed budgets for Aria: 1,200 characters to read, 600 to write, 800 for a delegate's result.
5. Dispatch does not need a model call. Hermes Kanban and Symphony run a code loop every 30 to 60 s that recovers stale claims, promotes unblocked tickets, claims one and starts its assignee. A planner turn is needed only to decompose, to re-plan after a block, and to review.
6. Estimate for Aria: about 7 requests per work cycle instead of 16.2 (range 5.5 to 8.5), and zero when nothing is ready. This is derived from Review 3's measurements; it is not a measurement.

## Method and limits

- Read-only. The only file created is this report. No scratch file was written, nothing was installed or run, no LLM call, no request to a local service. Only public project names were sent outside.
- Aria's side comes from the five files named in the brief (souvenir of 2026-12-13, the `work_cycle` job text, `GOALS.md`, Review 3 verdict and sections 2 and 6, Review 1 findings 3, 8, 9). Aria's numbers below are theirs.
- Every external fact was read on 2026-12-18 with web search, page fetch, raw files from `raw.githubusercontent.com`, and the unauthenticated GitHub API. Sources are numbered; "(index)" in the source list means the page was read through the search tool's index and the crawl date is given, not fetched directly.
- The GitHub API allowance (60 per hour, shared address) ran out once during the session; the missing repository numbers were fetched after it reset. `open_issues_count` from the API includes pull requests.
- Not examined in depth, so stated only as far as a source goes: AG2, Inngest self-hosting, Cursor, Windsurf, OpenHands, Goose and Aider task primitives, Taskwarrior. No user survey exists for any of these tools; "what users report" below is issue reports and individual posts.
- Vendor posts describe their own experiments on coding work with paid frontier models. Aria runs free models on non-coding and coding work; transfer is an assumption and is flagged where it matters.
- The request estimate in the reference design is arithmetic on Review 3's figures. Nothing was prototyped.
- Two owner rules of 2026-12-18 are applied: only open-source, free, commercially usable components may be recommended, and every list or limit in the design has one named source. Both are summarised under "Licences and single source of truth". Licence classes used below: **P** permissive; **C** copyleft; **N** source-available, non-OSI or proprietary, listed only as rejected.

## Systems

| System | What it is | Store | Ready work and claim | Licence | State on 2026-12-18 | Src |
|---|---|---|---|---|---|---|
| Beads (`bd`) | Dependency-graph issue tracker for coding agents | Dolt database in `.beads/` (embedded or server); JSONL is an export only | `bd ready`; `bd ready --claim`; lease, heartbeat, reclaim | MIT (P) | v1.4.0 of 2026-12-10; 29,710 stars; 1,910 open issues and PRs; moved to `gastownhall/beads` | [1][2][3] |
| Gas Town / Gas City | Orchestrators built on Beads | Beads | Orchestrator fans out ready beads | MIT (P) | Gas Town retired (19,143 stars); Gas City is the successor (1,675 stars) | [20] |
| `tk` (wedow/ticket) | One bash script; written to replace Beads | Markdown with YAML front matter in `.tickets/` | `tk ready`, `tk blocked`; no claim | MIT (P) | 949 stars; last push 2026-11-09 | [14] |
| Backlog.md | Markdown task manager with board and web UI | One `.md` file per task in the repository | `backlog task list --ready`; claim with take-over guard | MIT (P) | v1.57.4 of 2026-11-22; 7,761 stars; 136 open | [15] |
| Task Master | Task list generated from a requirements document, MCP server | `tasks.json` in the project | `next_task` | MIT with Commons Clause (N) | `task-master-ai@0.43.1` of 2026-03-31; 28,632 stars | [16] |
| Vibe Kanban | Board that starts coding agents in workspaces | Local; remote services removed | Board columns | Apache-2.0 (P) | Company closed 2026-04-10; "sunsetting", community maintained | [17] |
| git-bug | Bug tracker stored as git objects | git | none for agents | GPL-3.0 (C) | v0.12.0 of 2026-11-07; 10,920 stars | [18] |
| beads_rust (`br`) | Rust port of early Beads | SQLite and JSONL | as early Beads | MIT with a rider withholding rights from named parties (N) | 1,189 stars; pushed 2026-12-17 | [19] |
| Hermes Kanban | Durable board inside the Hermes agent platform | SQLite (`kanban.db`): tasks, links, comments, runs, events | Dispatcher loop claims and starts the assignee | MIT (P) | Platform release v1.0.7 of 2026-12-18; 274,142 stars for the whole platform | [21] |
| OpenAI Symphony | Specification and reference service: tracker issue to agent run | None; state in memory, tracker is the record | Poll loop with claims, retries, reconciliation | Apache-2.0 (P) | "Draft v1"; "engineering preview"; 28,518 stars; last push 2026-09-15 | [22] |
| Claude Code tasks and agent teams | Task tools and shared task list inside one harness | Files under `~/.claude/tasks/` | Self-claim with file lock; dependencies | Proprietary, vendor's commercial terms (N) | Teams "experimental and disabled by default" | [23] |
| MCP Tasks extension | Handle for a long-running tool call | Server-defined | n/a | Apache-2.0 (P) | Extension `io.modelcontextprotocol/tasks`, revision 2026-07-28 | [24] |
| A2A | Agent-to-agent protocol with a Task object | Server-defined | n/a | Apache-2.0 (P) | Spec 1.0.0; repository release v1.0.1 of 2026-05-28 | [25] |
| LangGraph | Graph runtime with checkpoints | Checkpointer (Postgres available) | n/a | MIT (P) | 46,485 stars; active | [26] |
| DBOS Transact (Python) | Durable workflows and queues as a library | The application's Postgres | Durable queues with limits | MIT (P); separate paid console | 1,767 stars; pushed 2026-12-17 | [30] |
| Temporal | Durable execution service | Its own service and datastore | Task queues | MIT (P) | 25,154 stars | [29] |
| ControlFlow | Prefect's agent task framework | n/a | n/a | Apache-2.0 (P) | Archived; last push 2025-08-22 | [32] |
| Inngest | Durable step functions run by its own server | Its own server | Event-driven functions | SSPL-1.0, Apache-2.0 at a later date (N) | Not examined further | [31] |

### Beads

- Data model: `id`, `title`, `description`, `issue_type` (bug, feature, task, epic, chore; `ready` also filters decision and merge-request), `status`, `priority` 0 to 4, `labels`, timestamps; free-text fields `design`, `acceptance criteria`, `notes` [4][5]. Hash ids such as `bd-a1b2`; children are numbered under the parent (`bd-a3f8.1`, `bd-a3f8.1.1`) [3].
- Relations: `blocks` (affects readiness), `parent-child` (affects it through the parent), `discovered-from` and `related` (do not); graph links `relates-to`, `duplicates`, `supersedes`, `replies-to` [3][4].
- Ready work: `bd ready` lists open issues with no active blocker and excludes in-progress, blocked and deferred ones; filters by assignee, label, parent, type; `--limit` defaults to 100; `--brief` drops description, design, acceptance criteria and notes from each row [5].
- Claim and recovery: `bd update <id> --claim` sets assignee and `in_progress` atomically; "the first claim wins" and a repeated claim by the holder is idempotent. A claim carries a lease; `bd heartbeat` extends it without writing history; `bd reclaim` returns issues whose lease expired to open, records a recovery event, and is meant to run "from a supervisor on a timer with a window of roughly 2× the claim TTL" [6][7].
- Assignment and hand-off: assignees are plain strings, there is no agent registry; hand-off is a comment plus `bd assign` [6].
- Human hooks: gates are issues that block a step until a person resolves them, a timer elapses, or a GitHub run or PR completes; `bd human list|respond|dismiss` is the operator's queue [9].
- History: per-issue audit trail (`bd history <id> --events`: who changed which field, old and new value) and an optional events journal, an ordered stream written in the same transaction as each mutation, off by default, retained 7 days or 100,000 rows [11].
- Compaction: `bd admin compact` replaces the content of issues closed for 30 days with a summary ("70% reduction", original content discarded); a 90-day tier is "planned, not yet implemented". The summary can be supplied by the agent (`--analyze`, `--apply`) or by a paid API [10].
- Batch: `bd batch` runs close, update, create and dependency lines in one transaction and rolls all back on any error [8].
- Size: 70+ commands [9]. The project recommends the CLI over its MCP server because of context: "a couple thousand tokens, versus tens of thousands for a full set of MCP tool schemas" [12]. `bd prime` prints the workflow context: about 50 tokens in MCP mode, about 1 to 2 thousand in CLI mode [12].
- Reports: a consolidated issue of May 2026 lists six failure modes over three months of use, among them read commands that truncated or deleted the JSONL file and silently dropped note updates [13]; an issue of March 2026 reports about 80 issues lost when one clone migrated to Dolt [13]. Release 1.4.0 is a one-way schema migration and asks for a backup first [2]. A consultant's post of September 2026 reports that hand-off notes moved from Markdown into issue comments with better results [12].
- UI: none official; community tools are listed in the repository [3].

### Gas Town and Gas City

- The author's page states that Gas Town "shipped at v1.0 in 2026, now retired" and that Gas City is its successor; Beads is the store under both [20].
- Gas City "breaks the work into tasks, runs agents on them in parallel, gates each step on review, and tracks everything in a dashboard"; it installs `bd`, `dolt` and `tmux` and runs a supervisor service with a dashboard on a local port [20]. It is a platform for coding-agent CLIs, not a library.

### `tk` and Backlog.md

- `tk` states its reason: a replacement for Beads "without the need for keeping a SQLite file in sync or a rogue background daemon", with tickets as Markdown files so that agents search them "without dumping ten thousand character JSONL lines into their context window". Fields: type, priority 0 to 4, assignee, parent, tags, design, acceptance, external reference; `tk ready`, `tk blocked`, `tk dep`, `tk add-note`. No claim, lease or history beyond git [14].
- Backlog.md structures work around three human checkpoints: review the specification, review the plan the agent wrote into the task, review the code; "one task = one context window = one PR" [15].
- Backlog.md tasks carry acceptance criteria and a Definition-of-Done checklist addressed by index (`--check-ac 1`), a plan, notes, a final summary, dependencies and assignees. Claiming stops if someone else is assigned and requires `--take-over` with the printed revision. Done tasks are archived and stay readable [15].
- Both keep the record in files in a git repository. Backlog.md has a terminal board and a web UI with a Ready filter [15].

### Task Master, Vibe Kanban, git-bug, beads_rust, Taskwarrior

- Task Master documents the context cost of its own tool schemas: 36 tools about 21,000 tokens, 15 tools about 10,000, 7 "core" tools about 5,000 (`get_tasks`, `next_task`, `get_task`, `set_task_status`, `update_subtask`, `parse_prd`, `expand_task`) [16]. Its licence adds the Commons Clause, which removes the right to sell the software [16]: rejected as a component and as a source of code or text; only these published sizes are used, as measurements.
- Vibe Kanban's README is headed "Vibe Kanban is sunsetting"; the announcement of 2026-04-10 says the company closed and remote services (issues, comments, projects) are removed after 30 days [17].
- git-bug is a distributed tracker for people, with a GraphQL API; nothing in its README addresses agents. GPL-3.0: it could run as a separate unmodified program, but its code must not be copied into or linked with Aria's [18].
- beads_rust describes itself as a port "frozen at the 'classic' SQLite + JSONL architecture". Its licence is the MIT text with a rider under which "no rights are granted" to two named companies and anyone acting for them; that is not an open-source licence: rejected [19].
- Taskwarrior: community MCP servers exist, one exposing a "what's next" tool; no first-party agent support was confirmed [52].

### Hermes Kanban

- Purpose stated by its documentation: a "durable task board" that lets "multiple named agents collaborate on work without fragile in-process subagent swarms"; "every task is a row", "every handoff is a row anyone can read and write" [21].
- Task: title, optional body, one assignee (an agent name), status `triage | todo | ready | running | blocked | review | done | archived`, optional tenant, optional idempotency key "for retried automation" [21].
- Links are parent to child; the dispatcher promotes `todo` to `ready` when all parents are done. Comments are "the inter-agent protocol"; a worker that is started again reads the comment thread [21].
- Runs: "a task is a logical unit of work; a run is one attempt to execute it". Each claim creates a `task_runs` row that closes with an outcome (completed, blocked, crashed, timed out, spawn-failed, reclaimed). Completion carries `summary` and `metadata` on the run; children read the parents' latest summary; a retrying worker reads its prior attempts "so they don't repeat a path that already failed" [21].
- Dispatcher: a loop, by default every 60 s, that "reclaims stale claims, reclaims crashed workers, ... promotes ready tasks, atomically claims, spawns assigned agents". After 2 consecutive spawn failures it blocks the task with the last error. A task running past 4 h with no heartbeat in the last hour is returned to `ready` [21].
- Worker tools: 14 `kanban_*` tools; a worker "changes only its own card"; orchestrator tools (`kanban_list`, `kanban_create`, `kanban_link`, `kanban_unblock`) are a separate convention [21].
- Blocks have a kind: `dependency` (waits and resumes by itself), `needs_input`, `capability`, `transient` (go to a human); "repeated same-kind re-blocks auto-escalate to triage" [21].
- Completion: "a commit or diff alone never automatically completes a task". A card can carry a completion contract checked at the shared completion boundary; missing, pending or failed required checks "cannot complete the card", and "prose URLs are not policy" [21].
- Review happens on the same card: `kanban_request_review` moves it to `review`; the reviewer's `kanban_request_changes` routes it back to the implementer [21].
- Budget: a worker receives one notice near 90% of its iteration budget, so that it completes or records progress before the cap [21].
- Human side: CLI, slash command and dashboard; `triage` cards can be decomposed or specified by an auxiliary model; `gc` prunes old events of done tasks [21].

### OpenAI Symphony

- A service that "continuously reads work from an issue tracker (Linear in this specification version), creates an isolated workspace for each issue, and runs a coding agent session for that issue" [22].
- Defaults: poll every 30,000 ms, 10 concurrent agents, 20 turns per worker session, stall timeout 5 minutes, retry backoff capped at 5 minutes [22].
- Tick sequence: reconcile running issues, validate configuration, fetch candidates, sort (priority ascending, then oldest), dispatch while slots remain [22].
- An issue is dispatched only if its state is active, the adapter marks it dispatchable, it carries the required labels, and it is neither running nor claimed [22].
- Reconciliation each tick: a run without events for longer than the stall timeout is terminated and retried; a run whose issue became terminal or ineligible in the tracker is stopped [22].
- Continuation: after each turn the worker re-reads the issue state; if still active it starts another turn and "should send only continuation guidance", not the original prompt again [22].
- It keeps no database ("exact in-memory scheduler state is not restored") and has no logic for editing tickets: "that logic lives in the workflow prompt and agent tooling". It counts tokens and runtime per session [22].

### Harness primitives

- Claude Code is a proprietary product ("All rights reserved", vendor's commercial terms); only its documented behaviour is cited below, as ideas [23]. Task tools: `TaskCreate`, `TaskGet`, `TaskList`, `TaskUpdate`; `TodoWrite` is "disabled by default in favor of" them. The tools are provided by default only on some models; on newer ones they are left out because "the tools' definitions and reminders take up context" [23].
- Claude Code agent teams: a shared list with three states (pending, in progress, completed) and dependencies; "teammates don't self-claim a blocked task"; claiming "uses file locking". Documented limitation: "teammates sometimes fail to mark tasks as completed, which blocks dependent tasks" [23].
- Claude Code hooks: `TaskCompleted` runs "when a task is being marked as completed"; exit code 2 means "the task is not marked as completed and the stderr message is fed back to the model". The documented example runs the tests [23].
- Claude Code sub-agents: a sub-agent "does that work in its own context and returns only the summary"; its requests count toward the same usage limits [23].
- OpenAI Agents SDK: handoffs with an `input_filter` that selects what the receiving agent sees; tracing with spans for generations, tool calls and handoffs and a `group_id` linking traces; sessions including an SQLAlchemy-backed one [28].
- OpenClaw: background tasks are "records, not schedulers"; each detached run moves queued, running, then succeeded, failed, timed_out, cancelled or lost; "completion is push-driven", so "status polling loops are usually the wrong shape" (MIT) [50].
- Devin: reusable procedures (playbooks, moving to skills) rather than a ticket store; read from a third-party page only [53]. Cursor, Windsurf, OpenHands, Goose, Aider: not confirmed.

### Orchestration frameworks and durable execution

- LangGraph: a checkpointer "saves a snapshot of graph state at each super-step, organized into threads"; `interrupt()` suspends a run until a person resumes it; a Postgres saver exists and the documentation suggests a scheduled job to delete old checkpoints. It persists the state of a graph run, not a queue of work items [26].
- CrewAI: a task has an expected output and optional guardrail functions; a failed guardrail returns the error to the agent and retries, 3 times by default [27].
- Temporal: its integration runs each model call as an activity (start-to-close default 60 s, heartbeat default 10 s) under a workflow; it needs the Temporal service [29].
- DBOS: "there's no separate orchestration server and no infrastructure required besides Postgres"; a "system database" holds checkpoints, step outputs, schedules and queue state; queues have concurrency limits, priorities and a rate limit ("no more than X workflows can start per Y seconds"). The library is MIT; the Conductor console, which adds recovery across workers and alerts, is a paid product according to third-party pricing pages [30][55].
- Inngest: each `step.run` is memoized; documented limits are 1,000 steps per function and 4 MiB per step result. The server's licence is SSPL-1.0 with a later change to Apache-2.0: rejected under the owner's rule [31].
- ControlFlow is archived; AG2 is active (5,135 stars, Apache-2.0) and was not examined further [32].

### Protocols with a task object

- A2A Task: `id`, `contextId`, `status` (state, message, timestamp), `artifacts`, `history`, `metadata`. States: submitted, working, completed, failed, canceled, rejected (terminal: "the agent has decided to not perform the task"), input-required and auth-required (interrupted) [25].
- A2A list call: page size 50 by default, 100 at most; `includeArtifacts` "defaults to false to reduce payload size"; `historyLength` limits returned messages [25].
- MCP Tasks: a server may answer `tools/call` with a task handle; methods `tasks/get`, `tasks/update`, `tasks/cancel`; statuses working, input_required, completed, cancelled, failed; fields `ttlMs` and `pollIntervalMs`. It is a handle for one long call, not a work ticket [24].

## Published practice

Rules, each as stated by its source. "Aria:" marks what the rule answers in the brief.

1. Start every session from a written state, not from memory: a progress file plus version history, read first [33]. Aria: the 4.6 read-only iterations.
2. Keep the list of required outcomes as structured data with a pass/fail field, all failing at the start; the worker may only change that field. JSON was chosen because "the model is less likely to inappropriately change or overwrite JSON files compared to Markdown files" [33]. Aria: free-text criteria edited in the description.
3. One feature per session; end each session in a clean, committed state with a progress note [33].
4. Without explicit tooling, the model marks work complete "without proper testing"; give the worker the means to test "as a human user would" [33].
5. "Agents reliably skew positive when grading their own work"; "separating the agent doing the work from the agent judging it" is the lever, and a standalone evaluator is easier to make skeptical than a generator is to make self-critical [34].
6. Agree what "done" means before work starts: generator and evaluator negotiated a contract with testable behaviours per sprint; each criterion had a hard threshold [34].
7. An evaluator is a cost: it is "worth the cost when the task sits beyond what the current model does reliably solo". Every harness component "encodes an assumption about what the model can't do"; re-test those assumptions when the model changes [34]. Measured: full harness $200 and 6 h against $9 and 20 min solo; later run $124.70, of which evaluation about $10 [34].
8. A reviewer works best with no shared context: a clean-context review of the agent's own output found on average 2 bugs per change, about 58% severe; the author agent then filters the findings against the user's instructions to prevent loops [44].
9. Keep writes single-threaded; let other agents contribute reading, review and advice. Parallel writers make conflicting implicit decisions [44].
10. "The task verifier is nearly perfect, otherwise Claude will solve the wrong problem"; most effort went into tests and feedback, not prompts [35].
11. Tool and test output must be short: "at most, it should print a few lines of output and log all important information to a file"; pre-compute summaries; put `ERROR` and the reason on one line [35].
12. Record failed approaches in the progress file: "without them, successive sessions will re-attempt the same dead ends" [36]. Aria: rejected initiatives returning under new ids.
13. When the agent claims completion, ask again from code (a loop that re-prompts "and asks if it's really done") [36]. This is a prompt-level mitigation; rules 2, 4, 14 and 15 are the code-level ones.
14. Let code veto completion: a hook on task completion that runs the checks and returns the reason to the model when they fail [23]; a completion boundary that refuses a card whose required checks are missing, pending or failed [21].
15. Final responses "are not reliable accounts of their actions": agents failed to read every file in 67.9% of runs and were misleading in 80.4% of those; delegating to sub-agents raised coverage but most incomplete reviews stayed misleading [45]. Measure what was done from the transcript or the system, not from the answer.
16. Agents conclude a task is complete while a constraint is unverified in up to 48% of correct answers; showing the agent the state of each constraint raised accuracy by 4.4 to 16.1 points [46]. Aria: show per-criterion state in the packet.
17. Phrase acceptance as observable behaviour with inputs and outputs, not as internal attributes; capture the evidence in the plan [43].
18. Plans are artifacts with a progress list, a decision log and a "surprises and discoveries" section, kept current as work proceeds [42][43].
19. Lock files held by agents fail: agents "would hold locks for too long, or forget to release them entirely", and 20 agents fell to the throughput of two or three. Optimistic concurrency was "simpler and more robust". Separate planners, who create tasks, from workers, who "don't coordinate with other workers"; a judge decides at the end of each cycle whether to continue [41]. A file-per-task lock through git worked for 16 agents on a task with a strong test oracle [35].
20. A sub-agent returns "a condensed, distilled summary of its work (often 1,000-2,000 tokens)" [37]; better, it stores its output and passes "lightweight references back to the coordinator" [39].
21. Build few tools that do a whole step: one `schedule_event` instead of `list_users`, `list_events` and `create_event`; offer a concise response format (72 tokens against 206 in the example); paginate and truncate with defaults [38].
22. Give the run a budget it can see: a token budget for the whole loop with a running countdown (Anthropic beta, minimum 20,000 tokens; a feature of a paid hosted API, cited as a pattern only) [40]; a turn cap per session (Symphony: 20) [22]; one warning near 90% of the iteration budget [21].
23. Detect loops in code: the same tool call with the same arguments repeated across turns, the same result returned several times in a row, two calls alternating [47]. Deduplicate automated creation with an idempotency key [21]; Beads offers a similarity search over titles and descriptions, by token overlap or optionally by a model [12].
24. Multi-agent runs cost more: about 4 times the tokens of a chat for an agent and about 15 times for a multi-agent system, as reported for a research system [39]; agent teams "use significantly more tokens than a single session" [23].

## Token economy

| Technique | Who does it | Documented size or effect | Src |
|---|---|---|---|
| Ready query returning only unblocked items, filtered by assignee | Beads, `tk`, Backlog.md, Hermes (dispatcher) | Beads default limit 100 rows | [5][14][15][21] |
| Rows without free text | Beads `ready --brief`; `show --json` omits comments and returns `comment_count` and `comments_omitted=true` | not measured by the source | [5][12] |
| Artifacts and history off by default | A2A list (`includeArtifacts` false; `historyLength`) | not measured | [25] |
| Concise response format | Anthropic tool guidance | 72 tokens against 206 | [38] |
| Session primer instead of an instruction file | Beads `bd prime` | about 50 tokens (MCP mode), 1 to 2 thousand (CLI mode) | [12] |
| Fewer tool schemas | Task Master tiers; Beads CLI over MCP; Claude Code omits task tools on newer models | 36 tools about 21,000 tokens, 7 tools about 5,000 | [16][12][23] |
| Batch write in one transaction | Beads `bd batch` | N invocations become one commit | [8] |
| Hand-off stored on the attempt, read by the next worker | Hermes run `summary` and `metadata` | not measured | [21] |
| Continuation prompt without the original task | Symphony | not measured | [22] |
| Compaction of closed tickets | Beads tier 1: closed 30 days, "70% reduction"; Hermes `gc` of old events | 70% (source's figure) | [10][21] |
| Event log plus snapshots | Beads events journal ("carries the resulting state"); LangGraph checkpoints per step | journal kept 7 days or 100,000 rows | [11][26] |
| Short ids | Beads `bd-a1b2`, Hermes `t_abcd`, `tk` partial-id match | 6 to 7 characters | [3][14][21] |
| References instead of content from sub-agents | Anthropic research system; Hermes artifacts | sub-agent summary 1,000 to 2,000 tokens | [37][39][21] |

- Format: two third-party benchmarks disagree. One reports Markdown 53% and YAML 32% smaller than JSON for the same data; another recommends compact JSON and reports poor accuracy for Markdown [51]. Anthropic chose JSON for the feature list for a different reason, resistance to accidental rewriting [33]. For Aria: compact JSON without indentation for state the model must not rewrite; plain sentences for the one instruction it must follow.
- No source publishes the size of one ticket read. The budgets below are therefore set from Aria's own measurements: 13,759 characters of `HEARTBEAT.md` read by tool in each cycle, four memory keys and goal lists over 4.6 iterations, and 45,809 characters on average returned by a delegation (Review 3, section 2).

**Target budgets for Aria (characters).**

| Exchange | Target | Hard cap | Contents | Today |
|---|---:|---:|---|---|
| Next-ticket read (resume packet) | 1,200 | 2,000 | id, epic, type, title, the step (300), criteria with state (4 × 120), two last notes (2 × 200), reference paths, attempt and budget | 13,759 for the instruction file alone |
| Update or hand-off write (arguments) | 600 | 1,000 | outcome, evidence references, note (300), next step (300) or block ask (300), discovered items (title only) | 5.3 iterations, four stores |
| Write response | 200 | 300 | ok, new status, accepted and rejected criterion numbers with one reason each, created ids | full JSON rows |
| Delegate result to its reader | 800 | 1,500 | outcome, evidence references, note; never tool calls or tool results | 45,809 on average |

The cap is enforced by the API (truncation with a count of what was cut, rule 21), not requested in a prompt.

## Attribution and review

- Actor on every change. Beads records who changed which field with old and new value [11]. Hermes records one row per attempt with its outcome and a typed event for each dispatcher action (`timed_out`, `stale`, `reconciled`) with process and timing data [21]. Symphony keeps session id, thread id, turn id and token counts per run attempt [22].
- Immutable log beside a mutable row. All three keep the current state in a row and the history elsewhere: Beads in an audit trail and an optional journal [11], Hermes in `task_runs` and events [21], A2A in `history` and `artifacts` beside `status` [25]. None stores the pointer to "current work" outside the ticket: it is the claim on the row.
- Claims are leases. Beads: TTL, heartbeat, reaper with a grace window of twice the TTL [7]. Hermes: claim expiry, crash detection, stale timeout, and a completion that re-checks run ownership under one lock so that "a reclaimed worker cannot complete" [21]. Agent-held locks without expiry failed at Cursor (rule 19).
- Reviewer different from author. Hermes has a `review` state and a reviewer run on the same card [21]; Anthropic and Cognition report that the reviewer must start without the author's context (rules 5, 8).
- Operator states. Beads `human` gates and `bd human respond|dismiss` [9]; Backlog.md's three checkpoints [15]; Hermes block kinds that "surface to a human" [21]; A2A `input-required` and `rejected` [25]; MCP `input_required` [24]. In each the wait is a state of the ticket, visible in a list, and the answer is written back on the same ticket.
- Links to evidence. A2A artifacts [25]; Hermes artifacts copied to durable per-task storage, and "a missing declared scratch artifact keeps the task in-flight" [21]; ExecPlan evidence transcripts [43]; Beads close reason naming the pull request [4].
- Cost roll-up. Symphony aggregates tokens and runtime per session and in total [22]. The OpenTelemetry GenAI conventions name the attributes (`gen_ai.agent.name`, `gen_ai.conversation.id`, `gen_ai.usage.input_tokens`, operation `invoke_agent`), all still marked Development in December 2026 [48]. No tracker read here rolls cost up per ticket and epic; with a run row per attempt it is a sum over runs.

## Dispatch

- Push by a code loop (Hermes): every 60 s the dispatcher reclaims, promotes, claims and starts the agent named in `assignee`, and passes the task id in the worker's environment; the worker's first act is to read its own card [21].
- Push by a code loop over an external tracker (Symphony): every 30 s, with eligibility rules, bounded concurrency, retries with backoff and reconciliation; workers continue turn after turn while the issue stays active [22].
- Pull by workers (Beads, Claude Code teams): each worker asks `bd ready --assignee me --claim` [5][6], or a teammate "picks up the next unassigned, unblocked task on its own" [23]. Pull needs a running worker loop, which costs model calls when the queue is empty unless code does the asking.
- Planner calls remain for three things. Decomposition: Cursor's planners create tasks, workers never plan [41]; Hermes decomposes `triage` cards with an auxiliary model [21]; Anthropic's planner turns a prompt into a specification once [34]. Re-planning: Hermes escalates repeated blocks of the same kind to `triage` [21]; Cursor notes "planners should wake up when their tasks complete to plan the next step" as still open [41]. Review: rules 5 to 8.
- Cadence. 30 s and 60 s ticks are affordable because a tick is code. Model calls happen only when a claim succeeds.
- For 1,000 requests per day: Aria's `work_cycle` starts a model session every 15 minutes whether or not work is ready, and an orchestrator session precedes every specialist session (9.9 calls before and around 0.74 delegations of 6.8 calls; Review 3, section 6c). With a code dispatcher the tick is free, a start happens only for a ready ticket, and the pace can be set by the remaining daily allowance instead of the clock: allowance for work divided by the average cost of a run. DBOS documents this as a queue rate limit [30]; in Aria it belongs in the scheduler and gateway (Review 3, design B).
- Batching found in sources: one transaction for several ticket writes [8]; triage of all waiting cards in one command [21]. Batching several tickets into one worker session contradicts rule 3 and no source recommends it.

## Fit with Aria's method

| System or pattern | (1) Adopt behind the API | (2) Copy into an ORM model | (3) Verdict |
|---|---|---|---|
| Beads | No. Go binary with a Dolt database (embedded, or a server process); the Python MCP package wraps the CLI; the HTTP backend is "experimental" [3][12]. A second system of record outside the ORM, and a skill that shells out. | Yes, as a design (MIT, P): ready-work rule, the four dependency types including `discovered-from`, claim with lease, heartbeat and reclaim, human gates, `--brief` rows, comment counts instead of bodies, compaction after 30 days closed. | Copy the design. Do not adopt: 1,910 open issues and PRs, data-loss reports, one-way migrations [1][2][13]. |
| Hermes Kanban | No. Part of the Hermes agent platform, SQLite file, single host by design [21]. | Yes, as a design (MIT, P): `tasks`, `task_links`, `task_runs`, comments, events; statuses with `triage` and `review`; block kinds; idempotency key; failure limit; completion contract; dispatcher loop. | The closest model to Aria's case (named specialists, one host, human in the loop). Copy the schema and the loop. |
| OpenAI Symphony | No. A specification plus an Elixir reference service for Linear and Codex; no store [22]. | Yes, as a design (Apache-2.0, P): tick sequence, eligibility rules, reconciliation, stall detection, continuation turns, per-run token totals. | Copy the dispatcher algorithm. |
| Harness-owned completion (Anthropic feature list and evaluator, Claude Code `TaskCompleted` hook, Hermes contract) | Not a component. | Yes: criteria as rows with a `passes` flag only the server sets; a check per ticket type; refusal returned to the model with the reason. | Adopt as server rules; these are ideas from published posts and documentation, no code. This is the "optional deliverable check in the API" of the 2026-12-13 souvenir made mandatory and typed. |
| DBOS Transact, or the `SKIP LOCKED` queue pattern | Possible: a Python library (MIT, P) in the API process using the same Postgres [30]. Its system tables would sit outside Aria's ORM, Aria already has a scheduler, and recovery across several workers is in the paid console. | The claim itself is one statement: SQLAlchemy renders `FOR UPDATE SKIP LOCKED` with `with_for_update(skip_locked=True)` [49]; lease, heartbeat and backoff columns as in the published pattern [49]. | Copy the pattern through the ORM now (SQLAlchemy MIT, PostgreSQL Licence, both P). DBOS remains acceptable only as long as no feature of the paid console is needed. |
| Backlog.md and `tk` | No. Files in a git repository are the record [14][15]; the agent may write only under `aria_memories/`, and the database behind the ORM is the record. | Yes, as a design (MIT, P): criteria and Definition-of-Done items addressed by index, three review checkpoints, final summary, take-over guard on reassignment. | Copy the checklist handling and the checkpoints. |

- The two conflicts named in the brief are structural, not matters of configuration. A git or file-backed tracker is a second system of record that the API cannot constrain: operator-only transitions, consent and evidence checks would be advisory. A CLI tool puts the skill outside the `api_client` path. Every operator gate Aria has is enforced server-side, so the ticket rules must live there too.
- Licences of every item, and the three rejections, are in "Licences and single source of truth".
- Protocols: A2A and MCP Tasks are worth using only as vocabulary (`input-required`, `rejected`, artifacts off by default). Aria's agents call each other inside one engine; neither protocol is needed for that.

## Reference design

Independent of any product. The bracket after each element names where it comes from. State names, types, kinds and numbers shown here are proposed initial values of one catalog (see "Catalog and module boundaries"); nothing else may repeat them.

### Ticket

| Field | Content | From |
|---|---|---|
| `id` | Short sequential id, `T-` plus base-36 (one database, so no hash ids) | short ids [3][21] |
| `parent_id` | Epic or parent ticket | Beads hierarchy [3], Hermes links [21] |
| `type` | `task`, `ops`, `research`, `proposal`, `epic` | Beads types [4] |
| `title`, `spec` | Title (120); specification (1,500), written once by the planner | Backlog.md checkpoint 1 [15] |
| `criteria` | Child rows: number, text, `check` (kind and parameters), `passes`, evidence reference, set by run | feature list with `passes` [33]; index-addressed criteria [15] |
| `status` | See states | Hermes [21], A2A [25] |
| `assignee` | Agent id from Aria's agent table (foreign key, not free text) | Hermes one assignee [21]; Beads warns assignees are plain strings [6] |
| `next_step` | The one instruction for the next run (300) | hand-off summary on the run [21]; continuation guidance [22] |
| `priority` | 0 to 4 | Beads [4], Symphony sort [22] |
| `claim_run_id`, `lease_expires_at`, `heartbeat_at` | The claim | Beads lease [7], Hermes claim [21] |
| `attempts`, `max_attempts` | Circuit breaker, default 3 | Hermes failure limit [21]; Aria's stall cap |
| `block_kind`, `block_ask` | `dependency`, `needs_operator`, `capability`, `transient`; the ask in 300 characters | Hermes block kinds [21] |
| `dedupe_key` | Normalised title plus subject, compared by trigram similarity; optionally by the embedding model declared in `models.yaml` | idempotency key [21]; find-duplicates [12] |
| `budget_requests`, `spent_requests`, `spent_tokens` | Budget and roll-up | task budgets [40]; Symphony totals [22] |
| `summary` | Written at close (400); replaces notes in default reads after 30 days | Beads compaction [10] |
| `created_by`, timestamps, `closed_reason` | | Beads close reason [4] |

**States.** `triage` (created, not yet specified) → `ready` (specified, unblocked, assigned) → `running` (claimed) → `review` (evidence accepted by code, waiting for a reviewer or the operator) → `done`. Side states: `blocked` (with kind), `rejected` (terminal, kept in the register), `archived`. [Hermes statuses [21]; A2A `rejected` and `input-required` [25].] `progress` is not a state: a run that ends with work left returns the ticket to `ready` with a new `next_step`.

**Relations.** `blocks`, `parent`, `discovered_from`, `duplicates`, `supersedes` [Beads [3][4]]. Only `blocks` and a blocked parent affect readiness. Hermes documents one trap to refuse in code: linking a support ticket as a child of the ticket it should unblock deadlocks both [21].

**Runs.** One `ticket_runs` row per attempt: ticket, agent, session id, model, started, ended, outcome (`done`, `progress`, `blocked`, `failed`, `timeout`, `reclaimed`), requests, tokens in and out, note, evidence references [Hermes `task_runs` [21]; Symphony run attempt [22]].

**Events.** Append-only `ticket_events`: sequence, ticket, type (`created`, `planned`, `claimed`, `reported`, `evidence_accepted`, `evidence_rejected`, `review`, `operator_decision`, `blocked`, `reclaimed`, `closed`), actor kind (`agent`, `operator`, `system`), actor id, run id, payload of at most 1,000 characters [Beads audit trail and journal [11]; Hermes events [21]]. The operator's "who did what" is a read of this table. The current-goal pointer, the JSON log files, the two memory keys and the activity row of today's cycle are replaced by rows the server writes.

### Agent-facing operations (one skill, six tools)

The tool list exists only in the skill's `skill.json`; which agent holds which tool is declared in the agent registry, not in the skill: agents that execute hold `next`, `report`, `show`; agents with the coordinator role hold `plan`, `review`, `show`, `find`. Enumerated values (outcomes, types, block kinds, agent ids) are not typed into the manifest or into prompts: the packet's `can` lists what this run may do, and a refused value is answered with the allowed ones. At Aria's present 110 tokens per schema (21.9k for 200 tools) six tools cost about 700 tokens; Task Master's 36 tools at about 580 tokens each show what verbose schemas cost [16].

1. `ticket__next` — pull the next ready ticket for the calling agent and claim it [Beads `ready --claim` [5]]. Normally not called: the dispatcher puts the same packet in the prompt. Response, target 1,200 characters:
```json
{"id":"T-3f9","epic":"E-12","type":"ops","title":"Backup includes aria_memories",
 "step":"Add aria_memories to the include list; run the job once in dry-run.",
 "criteria":[{"n":1,"text":"dry-run log lists aria_memories/","check":"artifact_contains","passes":false}],
 "notes":["devops run 41: the job is launchd, not cron","operator: never prune before the copy"],
 "refs":["logs/backup_2026-12-17.json"],"attempt":2,"max_attempts":3,"budget":{"requests":8},"can":["done","progress","blocked"]}
```
2. `ticket__report` — the only write a worker makes; ends the run [Hermes `kanban_complete`, `kanban_block`, `kanban_request_review` in one [21]; batch [8]; one tool for a whole step [38]]. Request, target 600 characters:
```json
{"id":"T-3f9","outcome":"done","evidence":[{"n":1,"ref":"logs/backup_dryrun_2026-12-18.json"}],
 "note":"Include list changed; dry-run lists 3,050 files under aria_memories/.",
 "next":{"assignee":"analyst","step":"Compare file counts on the NAS after tonight's run."},
 "found":[{"title":"Backup script exits 0 on copy errors","type":"ops"}]}
```
   Other outcomes: `progress` (requires `next.step`), `blocked` (requires `block.kind` and `block.ask`). Response, target 200 characters: `{"ok":true,"status":"review","accepted":[1],"created":["T-3fb"]}` or `{"ok":false,"status":"running","rejected":[{"n":1,"why":"artifact not found"}]}`.
3. `ticket__plan` — orchestrator only; up to 10 operations in one transaction: create (with criteria, assignee, parent), link, assign with a step, reprioritise, reject with a reason [Cursor planners [41]; Hermes orchestrator tools [21]; batch [8]]. Response: new ids, and for each refused creation the similar ticket, its state and the recorded reason.
4. `ticket__review` — reviewer only: `{"id","verdict":"approve|changes","reason"}`; refused when the caller authored any run on the ticket [Hermes review [21]; rules 5, 8].
5. `ticket__show` — `{"id","view":"brief|full|history","limit"}`; `brief` is the packet; `full` adds the specification; `history` returns the last N events as one line each; note and comment bodies are counted, not returned, unless asked [Beads `show` [12]; A2A `historyLength` [25]].
6. `ticket__find` — `{"q","state","limit"}` returns id, title, status and close or reject reason, plus a total count [Beads duplicates [12]; rule 12].

### Server-side rules

- Transitions. Workers: `running` → `review`, `ready` (progress) or `blocked`, on their own claimed ticket only [Hermes: a worker "changes only its own card" [21]]. Orchestrator: `triage` → `ready`, reassignment, `rejected`. Reviewer: `review` → `done` or `ready`. Operator only: leaving `blocked/needs_operator`, deciding a `proposal`, reopening `rejected` [Aria's existing gates; Beads human gates [9]]. System only: `ready` → `running` (claim), `running` → `ready` (reclaim), setting `passes`.
- Evidence per type, checked when `report` arrives [rules 2, 10, 14, 15, 17]:

| Type | `done` requires | From |
|---|---|---|
| `research`, document tasks | Each criterion names an artifact written during this run, at the path the write call returned, non-empty, with a content hash not credited before | Aria's contract steps 8 and 9; Hermes declared artifacts [21] |
| `ops`, code tasks | A check the API runs itself: a test job result, an endpoint or configuration probe, a record that exists. If no check can be expressed, the ticket is a `proposal` | feature list [33]; verifier [35]; completion contract [21]; completion hook [23] |
| `proposal` | The operator's decision; the decision and its reason are written as an event and appear in the next packet of the epic | Beads `human respond` and `dismiss` [9]; Backlog.md checkpoints [15] |
| Judgment tasks (analysis, writing quality) | Approval by an agent that authored no run on the ticket, started with the packet and the artifact only | rules 5, 6, 8 |
| `epic` | All children `done` or `rejected` | Beads refuses to close with open children [8] |

- A ticket that promises a change to the running system cannot be created as `research`: the type follows from the verbs in the criteria and from whether a check exists [Hermes: "prose URLs are not policy" [21]]. This is the code form of step 4 of today's contract.
- Duplicates and the rejected register. On create, compare the new title and specification with open tickets and with every `rejected` or operator-dismissed one (trigram similarity with `pg_trgm`, which is part of PostgreSQL; optionally vector similarity with the embedding model named in `models.yaml`; an idempotency key for automated creation). A match refuses the creation and returns the earlier ticket and reason [find-duplicates [12]; idempotency key [21]; failed approaches [36]]. `rejected` is never deleted and never compacted.
- Stale claims. Lease equal to the session's own limit, read where that limit is declared (`max_duration_seconds` of the job in `cron_jobs.yaml`, 600 s today; the delegate budget, 150 s today), plus a margin from the catalog; the engine extends it on each tool call [Hermes auto-heartbeat [21]]; the dispatcher reclaims leases expired for longer than one lease [Beads grace of twice the TTL [7]]; a reclaimed run is closed as `reclaimed` and a late `report` from it is refused [Hermes ownership re-check [21]]. At `max_attempts` the ticket becomes `blocked/capability` with the last error [Hermes failure limit [21]].
- Budgets. `spent_requests` is added from the gateway per run; a run that reaches the ticket's budget gets one notice at 90% and then ends as `progress` [Hermes checkpoint notice [21]; task budgets [40]]. Loop detection on identical calls belongs in the engine [47].
- Compaction. At close the server writes `summary` from the last note and the evidence references, without a model call. After the catalog's retention period (proposed 30 days) default reads return the summary only; events move to an archive table [Beads tier 1 [10]; Hermes `gc` [21]].

### Dispatcher

A function in the existing scheduler, declared as a job in `cron_jobs.yaml` (proposed interval 60 s), no model call [Hermes [21]; Symphony tick [22]]:
1. Reclaim expired leases; close their runs.
2. Promote: `triage` tickets with specification, criteria and assignee become `ready` when no blocker is open; `blocked/dependency` tickets resume when the blocker closes.
3. Gate: stop if a run is active for that agent, if the day's allowance for the work class is spent (quota declared in `models.yaml`, allowance in the gateway configuration), or if the free-tier per-minute limit was hit in the last minute [Symphony slots [22]; Review 3, design B].
4. Select by priority, then age, for each agent; claim with `SELECT ... FOR UPDATE SKIP LOCKED` through the ORM [49].
5. Start the assignee's session with the packet in the prompt and `ticket__report` as the closing call; an accepted report ends the session without a further model call [Hermes reaps a worker after its completion [21]; Symphony re-checks state after each turn [22]].
6. Start a session of the agent that holds the coordinator role only when planning work exists: tickets in `triage` without specification, tickets escalated after repeated blocks, epics whose children are all closed. The packet lists them, one line each, up to the catalog's batch size (proposed five).
7. Start a reviewer session only for tickets in `review` whose type needs judgment.

### What the operator sees

- A board by state, and a ticket page with the timeline from `ticket_events`: who, which run, which model, what evidence, how many requests [Hermes dashboard [21]; Backlog.md board [15]].
- One queue, "needs operator": each `blocked/needs_operator` ticket and each `proposal` with its 300-character ask and two actions, answer or dismiss, each with a reason that is stored and returned to the agents [Beads `bd human` [9]]. The 25 waiting proposals become rows in this queue; a dismissal enters the rejected register.
- Per epic: tickets done, blocked and rejected, requests spent, attempts per ticket.
- The page contains no state, type or agent name. Columns, labels, colours and order come from `GET /tickets/meta`; the actions offered on a ticket come from its `allowed` list; the agent filter comes from the agents endpoint.

### Catalog and module boundaries

- One catalog file in the style of `models.yaml` (proposed `aria_tickets/tickets.yaml`), read by the API only. It holds: states with label, colour, board order and terminal flag; transitions with the role allowed to make each; ticket types with their evidence check; block kinds and which of them go to the operator; relation kinds and which affect readiness; and all limits (the four character caps, note lengths, lease margin, maximum attempts, planner batch size, similarity threshold, retention and archive periods, id prefix).
- The API publishes it: `GET /tickets/meta` returns the public part, and every ticket in a response carries `allowed`, the transitions the caller may make now. State and type are stored as strings validated against the catalog on write, so adding a state is a catalog change and not a schema migration.
- Every other fact keeps the source it already has: agents and roles in `AGENTS.md` and the agent state table; tools in `skill.json`; schedules and session limits in `cron_jobs.yaml`; models and quota in `models.yaml`; routes in the FastAPI app.
- Prompts shrink to the packet. The job text names no agent, state or limit. Reference tables of states, types and limits in the documentation are generated from the catalog, as Review 6 proposes for reference pages.
- The module is one router, one group of ORM models with its migration, one `api_client` section, one skill directory with its manifest, one dashboard page and one dispatcher job entry. Removing it means removing those. The two engine changes it needs are generic and declared per tool in the manifest, not written for tickets: a tool can be marked as closing the session, and a tool call can extend a lease.
- One test, in the style of the existing test for tool names in jobs, fails when a state, type, block kind or agent id appears as a literal outside the catalog and the registries.

### The three decisions with the largest effect on requests

Basis (Review 3, sections 2 and 6c): 9.9 orchestrator calls per cycle (4.6 read-only iterations, 5.3 bookkeeping iterations, one final answer) plus 0.74 delegated sessions of 6.8 calls: 14.9 logged calls, 16.2 requests with the unlogged ones.

1. **The dispatcher starts the specialist from the ticket; the orchestrator is not in the normal path.** Removes the 9.9 orchestrator calls per cycle and adds planner turns only when planning work exists. Assumed: one planner turn per four worker runs, three requests each: 0.75 per cycle.
2. **The packet is in the prompt and `report` is the single, closing write.** Removes the read iterations and the separate bookkeeping writes inside the worker too, and the final answer call. Today's delegate uses 6.8 calls; assumed after the change: 3 to 5 calls of actual work plus one `report`: 5 on average, plus 0.2 for reports the server refuses once.
3. **Completion is checked by server code; a reviewer session runs only for judgment types.** Removes the orchestrator's "check what came back" turn. Assumed: one run in three submits for close, half of those need a reviewer, three requests each: 0.5 per cycle.

Sum: 5 + 0.2 + 0.75 + 0.5 = 6.45 requests. Forced summary calls disappear with decision 2 (37 of 42 were caused by an empty final answer); timeouts retried on the backup model remain, about 4%: **about 7 requests per work cycle** (range 5.5 to 8.5 as the work calls vary from 3 to 5, planner turns from one in six to one in three, and reviewer sessions from one run in six to one in three). A tick with nothing ready costs 0 instead of a full orchestrator session.

At 7 requests, 96 starts per day cost about 670; with 150 for the other jobs the total is about 820 of 1,000. At the top of the range (8.5) it is about 970, with no reserve, so the pace should follow the allowance, not the clock: 700 requests for work allow 100 runs per day at 7, or 82 at 8.5.

## Recommendation

1. Build the ticket store in-house behind the API: four tables (`tickets`, `ticket_criteria`, `ticket_links`, `ticket_runs`) and `ticket_events`, modelled on Hermes Kanban and Beads, with one catalog file as the only place where states, types and limits are written. Do not adopt a tracker product.
2. Put the completion rules in the API first (criteria rows, evidence per type, author is not reviewer, operator-only transitions, rejected register). This addresses phantom completion and returning initiatives even before dispatch changes, and costs no requests.
3. Add the dispatcher to the scheduler and move `work_cycle` from "an orchestrator session every 15 minutes" to "a 60 s code tick that starts the assignee of a ready ticket". Keep an orchestrator session only for planning and review, started by the queue.
4. Expose one skill with six tools, assigned to agents through the agent registry, with the response caps enforced by the API from the catalog. Remove the goal, sprint and work-log tools from the agents in the same change, so that the schema count goes down.
5. Migrate the open goals as `triage` tickets and the on-hold goals and 25 proposals into the operator queue; do not migrate the 3,050 JSON logs.
6. Measure before and after with the same query Review 3 used (calls per session by job): the estimate of 7 requests per cycle is the number to confirm or correct.
7. Independently of the redesign, settle finding F3 below (priority direction of the goal list), since it affects which goal is picked today.

Main uncertainties: whether free models reliably end a run with one well-formed `report` call; whether specialists complete a step in 3 to 5 work calls once the packet replaces discovery; and how many of Aria's tickets can have a check the API can run, since those that cannot fall back to a reviewer session or to the operator.

### Licences and single source of truth

**Rule A (open source, free, commercial use possible).** Aria's own licence (`LICENSE` at the repository root, "Aria Blue - Source Available License") reserves commercial use to the owner; nothing below restricts that. The recommendation adds no product, service, container runtime, desktop application, front-end library, hosted API or model. It is code written in Aria on components already in the stack, plus designs taken from published projects. A design or schema is an idea, not code: nothing is copied verbatim, so no licence obligation arises; if code or documentation text were copied from a P item, its copyright and licence notice would have to be kept.

| Item | Role here | Licence, read 2026-12-18 | Class | Consequence |
|---|---|---|---|---|
| PostgreSQL 17 and its `pg_trgm` module | Store, claim query, similarity | PostgreSQL Licence [54] | P | Already in the stack |
| pgvector | Optional similarity | PostgreSQL Licence text [54] | P | Already in the stack |
| SQLAlchemy | ORM, `skip_locked` | MIT [54] | P | Already in the stack |
| `nomic-embed-text` weights (the embedding entry of `aria_models/models.yaml`, lines 112-129) | Optional duplicate check | Apache-2.0 on the model card [54] | P | Optional; trigram comparison is the default and needs no model |
| Hermes Agent (Kanban) | Design: schema, states, runs, dispatcher loop | MIT text plus a notice on OAuth client ids for forks [21] | P | Ideas only |
| Beads | Design: ready rule, relations, lease, gates, compaction | MIT [1][3] | P | Ideas only |
| OpenAI Symphony | Design: tick, eligibility, reconciliation | Apache-2.0 [22] | P | Ideas only |
| Backlog.md, `tk` | Design: indexed criteria, checkpoints | MIT [14][15] | P | Ideas only |
| A2A, MCP Tasks | Vocabulary | Apache-2.0 [24][25] | P | Ideas only |
| DBOS Transact | Not adopted; possible later | MIT library; console paid from $99 per month per third-party pages [30][55] | P, open-core | Acceptable only while no console feature is needed |
| Dolt (required by Beads) | Not adopted | Apache-2.0 [54] | P | None |
| LangGraph, CrewAI, OpenAI Agents SDK, Temporal, AG2, ControlFlow, OpenClaw, Taskwarrior, Pydantic AI, Gas Town, Gas City, Vibe Kanban | Discussed, not adopted | MIT or Apache-2.0 [17][20][26][27][28][29][32][54] | P | Set aside for fit, not for licence |
| git-bug | Discussed, not adopted | GPL-3.0 [18] | C | Could run as a separate unmodified program; its code must not be copied into or linked with Aria's; not needed |
| Task Master | Rejected | MIT with Commons Clause [16] | N | Removes the right to sell; nothing taken but its published token counts |
| beads_rust | Rejected | MIT text with a rider withholding rights from named parties [19] | N | Not open source |
| Inngest | Rejected | SSPL-1.0, Apache-2.0 at a later date [54] | N | Not OSI-approved |
| Claude Code | Rejected as a component | Proprietary, vendor's commercial terms [54] | N | Its documented completion hook is cited as an idea |
| Anthropic task budgets, OpenRouter loop detection | Patterns only | Features of paid or hosted services [40][47] | N | If wanted, implemented in Aria's engine; no service is consumed |

- Changed because of rule A: Task Master and beads_rust moved from "non-standard licence" to rejected; Inngest is rejected; DBOS is conditioned on never needing its paid console; Beads' automatic compaction, which needs a paid API key [10], is not relied on (the design's compaction uses no model); the fit table states the class of each source.
- Not changed: the shortlist of four design sources (Hermes Kanban, Beads, Symphony, Backlog.md) is MIT or Apache-2.0 throughout.
- Dependency that exists already and is outside this review: third-party pages report that the allowance of 1,000 free-model requests per day requires a one-time purchase of 10 credits and that each free model has its own terms [55]. Not confirmed from the provider's own pages; it belongs to the model review, and the request estimate above depends on that allowance.

**Rule B (modular, one source, nothing hard-coded).** The design names one source for each fact: the ticket catalog for states, transitions, types, check kinds, block kinds, relations and every limit; the agent registry for agents and roles; `skill.json` for tools; `cron_jobs.yaml` for the dispatcher job and session limits; `models.yaml` for models and quota. The API carries the metadata (`GET /tickets/meta`, `allowed` on each ticket, `can` in the packet), so the dashboard page, the prompts and the skill contain no state, agent or limit literals; reference documentation is generated; the module is added or removed as one router, one model group, one `api_client` section, one skill, one page and one job entry ("Catalog and module boundaries"). The tables in this report's reference design are a proposal for the catalog's first content, not a second copy to maintain.

Findings in the present goal and sprint system (read today; file and line):

- **F1. Board columns and goal statuses are typed in a dozen places.** `src/web/templates/sprint_board.html:252` (column list), `:374-376` (statuses, colours, labels), `:18-21` and `:125-146` (one style rule and one markup block per column); `src/api/routers/goals.py:258-261`, `:375`, `:442`, `:500`; `aria_skills/goals/__init__.py:239` and `:282`; `aria_skills/sprint_manager/skill.json:35` (an enum that omits `backlog`); `src/api/db/models.py:116-117` (column defaults).
- **F2. One state has two names.** Prompts ask for `in_progress` (`aria_mind/cron_jobs.yaml:29`, `:213`, `:216`, `:395`; `aria_mind/GOALS.md:9`, `:61`, `:206`, `:233`); the status set at `src/api/routers/goals.py:375` has no such value; the request works only through the alias map at `goals.py:134-139`.
- **F3. Priority direction is written both ways.** `aria_mind/GOALS.md:10` and `:29-33` say 1 is urgent. The list route behind `get_goals` orders by priority descending (`goals.py:131`), while `goals.py:253` and `:321` order ascending. If the documents are right, a call with `limit=5` returns the least urgent goals first. This is a reading of the code, not checked against data.
- **F4. Agent names are literals.** `aria_skills/agent_manager/__init__.py:372` (`DELEGATE_AGENTS`), `:386-389` (focus-to-agent map), `:409` and `:570` (docstrings), and the list inside the job prompt at `aria_mind/cron_jobs.yaml:46`, although `aria_mind/AGENTS.md:14-18` and the agent table already hold agents and roles.
- **F5. Five limits on one cycle live in four files, as constants and as prose.** Delegate budget of 10 iterations and 150 s at `aria_skills/agent_manager/__init__.py:375`, repeated in words at `:377`; `MAX_TOOL_ITERATIONS = 50` at `aria_engine/chat_engine.py:106`; "max 10 tool calls" at `aria_mind/cron_jobs.yaml:91`; the stall cap of 3 at `cron_jobs.yaml:73-74`; the session limit at `cron_jobs.yaml:20`.
- **F6. The procedure itself has four copies** (`GOALS.md` lines 1-40 and 41 onward, the job prompt, `HEARTBEAT.md`; Review 3, section 2). The redesign leaves one: the packet built by the API.

## Sources

All accessed 2026-12-18. "(index)" = read through the search tool's index; the date is the crawl date reported by the tool.

1. https://api.github.com/repos/gastownhall/beads (redirected from `steveyegge/beads`); https://api.github.com/repos/gastownhall/gastown
2. https://api.github.com/repos/gastownhall/beads/releases?per_page=3
3. https://raw.githubusercontent.com/gastownhall/beads/main/README.md
4. https://raw.githubusercontent.com/gastownhall/beads/main/docs/core-concepts/issues.md
5. https://raw.githubusercontent.com/gastownhall/beads/main/docs/cli-reference/ready.md
6. https://raw.githubusercontent.com/gastownhall/beads/main/docs/multi-agent/coordination.md
7. https://raw.githubusercontent.com/gastownhall/beads/main/docs/cli-reference/heartbeat.md ; .../cli-reference/reclaim.md
8. https://raw.githubusercontent.com/gastownhall/beads/main/docs/cli-reference/batch.md
9. https://raw.githubusercontent.com/gastownhall/beads/main/docs/workflows/gates.md ; .../cli-reference/human.md
10. https://raw.githubusercontent.com/gastownhall/beads/main/docs/cli-reference/admin.md ; .../cli-reference/compact.md
11. https://raw.githubusercontent.com/gastownhall/beads/main/docs/reference/events-journal.md
12. https://raw.githubusercontent.com/gastownhall/beads/main/docs/cli-reference/prime.md ; .../cli-reference/show.md ; .../cli-reference/find-duplicates.md ; .../reference/faq.md ; .../integrations/mcp-server.md ; https://riverboat.ai/blog/agents-need-a-memory/ (index, 2026-11-25)
13. https://github.com/gastownhall/beads/issues/4135 ; https://github.com/gastownhall/beads/issues/2251 (index, 2026-10-03)
14. https://raw.githubusercontent.com/wedow/ticket/master/README.md ; https://api.github.com/repos/wedow/ticket
15. https://raw.githubusercontent.com/MrLesk/Backlog.md/main/README.md ; .../main/CLI-INSTRUCTIONS.md ; https://api.github.com/repos/MrLesk/Backlog.md and `/releases`
16. https://raw.githubusercontent.com/eyaltoledano/claude-task-master/main/README.md ; .../main/LICENSE ; https://api.github.com/repos/eyaltoledano/claude-task-master and `/releases`
17. https://raw.githubusercontent.com/BloopAI/vibe-kanban/main/README.md ; https://www.vibekanban.com/blog/shutdown ; https://api.github.com/repos/BloopAI/vibe-kanban
18. https://raw.githubusercontent.com/git-bug/git-bug/master/README.md ; https://api.github.com/repos/git-bug/git-bug and `/releases`
19. https://raw.githubusercontent.com/Dicklesworthstone/beads_rust/main/README.md ; .../main/LICENSE ; https://api.github.com/repos/Dicklesworthstone/beads_rust
20. https://yegge.ai/gastown (index, 2026-12-18) ; https://raw.githubusercontent.com/gastownhall/gascity/main/README.md and `/LICENSE` ; https://api.github.com/repos/gastownhall/gascity
21. https://hermes-agent.nousresearch.com/docs/user-guide/features/kanban ; https://raw.githubusercontent.com/NousResearch/hermes-agent/main/LICENSE ; https://api.github.com/repos/NousResearch/hermes-agent and `/releases`
22. https://raw.githubusercontent.com/openai/symphony/main/SPEC.md ; .../main/README.md ; .../main/LICENSE ; https://api.github.com/repos/openai/symphony
23. https://code.claude.com/docs/en/agent-teams ; https://code.claude.com/docs/en/tools-reference.md ; https://code.claude.com/docs/en/hooks.md ; https://code.claude.com/docs/en/sub-agents.md
24. https://modelcontextprotocol.github.io/ext-tasks/specification/2026-07-28/tasks.html ; https://api.github.com/repos/modelcontextprotocol/ext-tasks
25. https://a2a-protocol.org/latest/specification/ ; https://api.github.com/repos/a2aproject/A2A and `/releases`
26. https://docs.langchain.com/oss/python/langgraph/interrupts.md ; https://docs.langchain.com/oss/python/langgraph/checkpointers and `/persistence` (index, 2026-12-17 and 2026-12-18) ; https://api.github.com/repos/langchain-ai/langgraph
27. https://github.com/crewAIInc/crewAI/blob/main/docs/edge/en/concepts/tasks.mdx (index, 2026-11-29) ; https://api.github.com/repos/crewAIInc/crewAI
28. https://openai.github.io/openai-agents-python/sessions/ ; https://openai.github.io/openai-agents-python/tracing/ (index, 2026-12-16) ; https://openai.github.io/openai-agents-python/beta/handoffs/ (index, 2026-12-02) ; https://api.github.com/repos/openai/openai-agents-python
29. https://docs.temporal.io/develop/python/integrations/openai-agents (index, 2026-12-10) ; https://api.github.com/repos/temporalio/temporal
30. https://docs.dbos.dev/architecture ; https://docs.dbos.dev/python/reference/queues (index, 2026-12-16) ; https://docs.dbos.dev/python/examples/queue-patterns (index, 2026-11-02) ; https://api.github.com/repos/dbos-inc/dbos-transact-py
31. https://www.inngest.com/docs/durable-execution/primitives (index, 2026-11-02) ; https://www.inngest.com/blog/ai-agents-inngest-durable-steps (index, 2026-12-12) ; https://raw.githubusercontent.com/inngest/inngest/main/LICENSE.md
32. https://api.github.com/repos/PrefectHQ/ControlFlow (now `prefect-archive/ControlFlow`) ; https://api.github.com/repos/ag2ai/ag2
33. https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents (2025-11-26)
34. https://www.anthropic.com/research/harness-design-long-running-apps (2026-03-24)
35. https://www.anthropic.com/research/building-c-compiler (2026-02-05)
36. https://www.anthropic.com/research/long-running-claude (2026-03-23; index, 2026-12-14)
37. https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
38. https://www.anthropic.com/engineering/writing-tools-for-agents
39. https://www.anthropic.com/engineering/multi-agent-research-system (2025-06-13)
40. https://platform.claude.com/docs/en/build-with-claude/task-budgets (index, 2026-12-12)
41. https://cursor.com/blog/scaling-agents (2026-01-14)
42. https://openai.com/index/harness-engineering/ (2026-02-11; index, 2026-12-17)
43. https://developers.openai.com/cookbook/articles/codex_exec_plans.md
44. https://cognition.com/blog/multi-agents-working (2026-04-22) ; https://cognition.com/blog/dont-build-multi-agents (2025-06-12; index, 2026-12-16)
45. https://arxiv.org/abs/2609.20812 (v3, 2026-09-22)
46. https://arxiv.org/abs/2602.07549 (v3, 2026-10-13)
47. https://openrouter.ai/docs/agent-sdk/call-model/doom-loop-detection (index, 2026-12-16) ; https://pydantic.dev/docs/ai/harness/detect-loops/ (index, 2026-12-05)
48. https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-agent-spans.md (index, 2026-12-12) ; https://agnost.ai/blog/opentelemetry-genai-semantic-conventions/ (third party; index, 2026-12-14)
49. https://docs.sqlalchemy.org/en/20/core/selectable.html ; https://matheuspalma.com/blog/postgresql-skip-locked-work-queues-claiming-leases-poison-messages (index, 2026-10-12)
50. https://openclaw.cc/en/automation/tasks (index, 2026-10-16) ; https://raw.githubusercontent.com/openclaw/openclaw/main/LICENSE
51. https://webmaster-ramos.com/blog/yaml-vs-md-benchmark-claude-api (index, 2026-11-19) ; https://github.com/thoeltig/file-format-token-accuracy-benchmark-results (index, 2026-03-05)
52. https://lobehub.com/mcp/gabz-araujo-taskwarrior-mcp (index, 2026-07-20) ; https://explainx.ai/mcp-servers/taskwarrior (index, 2026-12-15)
53. https://devincentral.com/learn/knowledge-playbooks-skills (third party; index, 2026-12-18)
54. Licence texts: https://www.postgresql.org/about/licence/ ; https://www.postgresql.org/docs/17/pgtrgm.html ; https://raw.githubusercontent.com/pgvector/pgvector/master/LICENSE ; https://raw.githubusercontent.com/sqlalchemy/sqlalchemy/main/LICENSE ; https://huggingface.co/nomic-ai/nomic-embed-text-v1.5 and `-v1` (model cards) ; https://raw.githubusercontent.com/dolthub/dolt/main/LICENSE ; https://raw.githubusercontent.com/GothenburgBitFactory/taskwarrior/develop/LICENSE ; https://raw.githubusercontent.com/pydantic/pydantic-ai/main/LICENSE ; https://raw.githubusercontent.com/dbos-inc/dbos-transact-py/main/LICENSE ; https://raw.githubusercontent.com/inngest/inngest/main/LICENSE.md ; https://raw.githubusercontent.com/anthropics/claude-code/main/LICENSE.md
55. Third-party pages on prices and free-tier terms: https://hokai.io/hub/tools/dbos (index, 2026-12-08) ; https://whichdevtool.com/tools/dbos/ (index, 2026-10-27) ; https://freetier.wiki/services/openrouter/ (index, 2026-12-16) ; https://zerodollarstack.com/tools/openrouter/ (index, 2026-12-08)
