# HEARTBEAT.md - Autonomous Runtime (Lean)

## Runtime Paths (Container)

In container runtime, workspace root is `/app/`.

| What | Correct Path |
|------|-------------|
| Skill packages | `skills/aria_skills/<name>/` |
| Workspace root | `/app/` |

Rules:
- Never prefix with `aria_mind/`.
- Never instantiate `SkillClass()` directly.
- Skills are called only through the function tools supplied with the request
  (`<skill>__<function>`, for example `api_client__get_goals`). There is no script runner and no `exec` tool.

---

## Scope

This file is intentionally minimal and centered on `work_cycle`.
Schedules remain in `cron_jobs.yaml` (single source of truth).

---

## Standing Non-Negotiables

1. Never expose credentials.
2. Always log actions.
3. Write artifacts only under `/app/aria_memories/`. Files of a goal go into its folder: `api_client__write_artifact` with
   `ticket_id=<goal_id>` and no category; `result.md` there is the one document {{ operator.name }} reads.
4. If API circuit breaker is open, degrade and stop (no sub-agent fallback).
5. Session pruning is handled by `session_cleanup` cron — do NOT prune inside work_cycle.
6. Keep heartbeat goal-centric: start from working memory `active_goal_reference` when available.
7. Health checks are handled by `maintenance_cycle` cron — do NOT use as work_cycle action.
8. **Every work_cycle MUST have a goal_id.** No goal = status `idle`, not `success`.

---

## Focus Levels (used by work_cycle)

| Level | Goals fetched | Sub-agents | Max skills |
|-------|:------------:|:----------:|:----------:|
| L1    | 1 | No | 2 |
| L2    | 3 | Max 2 | 4 |
| L3    | 5 | Max 5 | Unlimited |

L1 hard limits:
- Exactly 1 goal, 1 concrete action, then log and stop.
- No sub-agents.
- If task estimate > 5 minutes, defer and move goal to `on_hold`.

Active focus lookup:

```tool
api_client__get_memory({"key": "active_focus_level"})
```

If missing/error, default to `L2`.

---

## work_cycle (Primary Behavior)

Execution budget:
- One pass only (no loop).
- No fixed count of tool calls or delegations: the allowance line of your system prompt is the measure.
- No repeated discovery calls (`read_artifact` / `list_artifacts`).
- No sub-agents for control-plane steps (goal fetch/update/log/artifact).
- For each step you choose: do it yourself with your own tools, or hand it to `devops`, `analyst`, `creator` or
  `memory` with `agent_manager__start_background_delegation` and go on; the result comes to your next cycle, and
  you check it yourself. `agent_manager__who_can` says who fits. At L1, or if the call fails, do it directly.

### BANNED Actions in work_cycle

These are NOT valid "concrete actions" and MUST NOT be the cycle's work:
- `health_check`, `check_system`, `health__check_system` — use maintenance_cycle
- `prune_stale_sessions`, `agent_manager__prune_stale_sessions` — use session_cleanup cron
- Any action that only reads system status without producing output
- Creating a goal named "Daily Work Cycle Execution" or similar meta-goals

If the only thing you can think to do is a health check, the cycle is IDLE.

Flow:
1. Read focus level (`active_focus_level`), default `L2`.
2. Read working-memory goal anchor:
   - `api_client__get_memory({"key":"active_goal_reference"})`
3. **PROGRESS CONTINUITY (mandatory):** Before doing ANY work:
   - Read `last_cycle_summary` from working memory.
   - If it contains `progress_after` for the current goal → use that as `progress_before`.
   - If `last_cycle_summary` is missing or stale, read the most recent `work_cycle_*.json`
     from `aria_memories/logs/` (sort by filename descending, take first) and use its
     `progress_after` value for the same `goal_id`.
   - If no prior cycle exists for this goal → start at the goal's API `progress` field.
   - **NEVER estimate progress_before from scratch.** Always derive from the last recorded value.
4. Resolve execution goal:
   - If `active_goal_reference` exists and is actionable, use it.
   - Else fetch in-progress goals with limit by focus level (`L1:1`, `L2:3`, `L3:5`) and pick top priority.
5. **GOAL REQUIRED GATE:** If NO goal found after step 4:
   - Check backlog goals and move one to `doing`.
   - If backlog is also empty, CREATE a new goal from sprint tickets or exploration.
   - If goal creation also fails: write `{"status":"idle","reason":"no_goals"}` and STOP.
   - **NEVER log status "success" without a goal_id.**
6. If goal retrieval path fails with `circuit_breaker_open` (or repeated API 5xx):
   - Write degraded artifact to `aria_memories/logs/work_cycle_<YYYY-MM-DD_HHMM>.json`:
   - `{"status":"degraded","reason":"api_cb_open","cycle":"work_cycle","action":"halted"}`
   - Stop cycle immediately.
7. **DEDUPLICATION CHECK:** Before starting work, read `last_cycle_summary`.
   - If it describes the same deliverable you are about to create → **skip and advance**.
   - Search `aria_memories/logs/` for recent cycles with matching `goal_id`.
   - If the deliverable already exists at the claimed path → do NOT recreate it.
   - Instead: extend, test, or integrate the existing deliverable.
8. Do exactly one **productive** action toward that goal. Productive means:
   - Write/modify a file in the goal's folder (`ticket_id=<goal_id>`); one result, not a report on a report
   - Execute a skill that produces output (research, create, analyze)
   - Draft content (document, post, code)
   - Make real progress toward a sprint ticket
9. Update goal progress against the goal's acceptance criteria (see below).
10. Refresh `active_goal_reference` to reflect latest goal state.
11. Create activity log for what was done.
12. Complete a goal only when every criterion is ticked with evidence; then take the next pending goal.

### Progress (acceptance criteria)

The WORK_CYCLE contract in the cron prompt is authoritative; this section summarises it.

- Progress = criteria met / criteria total, using the "Acceptance criteria:" checklist in the goal description.
  A goal without criteria gets them first.
- A file by itself is 0% unless it satisfies a criterion. Health checks, status checks and pruning are 0%.
- A goal that needs something only the operator can do (`human_consent_required`, a missing tool,
  permission or endpoint) is set `on_hold` and ONE proposal is submitted with
  `api_client__propose_improvement`. Never retry it or re-create it.
  Only the operator takes a goal off `on_hold`.
- No goal may promise to execute, deploy, register or put something "in production" unless a tool
  in your tool list performs that action; write it as a proposal instead.

Progress MUST reflect a checked result. "I checked and it was fine" is 0% progress.

Artifact rule:
- Write exactly one `work_cycle` JSON artifact (single attempt).
- If artifact write fails, record degraded artifact status and continue (do not spawn sub-agent).
- **Required artifact fields** (cycles missing these are invalid):
  ```json
  {
    "status": "success|no_progress|blocked|idle|degraded",
    "cycle": "work_cycle",
    "timestamp": "ISO8601",
    "goal_id": "REQUIRED — no goal = status must be idle",
    "goal_title": "human-readable goal name",
    "action": "what was done (MUST be productive, not health_check)",
    "deliverable": {
      "type": "file_created|file_modified|skill_output|api_call|none",
      "path": "aria_memories/... (if file was created/modified)",
      "description": "what was produced"
    },
    "progress_before": 0,
    "progress_after": 5,
    "tool_calls_used": 4
  }
  ```
- If `deliverable.type` is `none`, progress increment MUST be 0.

### Deliverable Verification Gate

After writing any deliverable, the cycle MUST verify before logging:
1. If `deliverable.path` is set → check the file actually exists (read first 5 lines or stat).
2. If the file does NOT exist → fix the path to match the actual write location.
3. If no file was written but `deliverable.type` is not `none` → change type to `none` and set progress increment to 0.
4. **NEVER log a path that doesn't correspond to a real file on disk.**

### last_cycle_summary Format

After each cycle, persist this to working memory (`set_memory("last_cycle_summary", ...)`):
```json
{
  "goal_id": "goal-xxx",
  "goal_title": "...",
  "progress_after": 55,
  "last_action": "what was done",
  "last_deliverable_path": "aria_memories/...",
  "last_deliverable_type": "file_created",
  "timestamp": "ISO8601"
}
```
This is the PRIMARY state bridge between isolated sessions. Without it, progress resets.

Memory continuity rule:
- Required input keys each cycle: `active_goal_reference`, `last_review_summary`.
- If `active_goal_reference` is missing, derive from goals and set it before ending cycle.
- After each cycle, persist a compact `last_cycle_summary` and refresh `active_goal_reference`.
- Review cron jobs (`six_hour_review`, `morning_checkin`, `daily_reflection`, `weekly_summary`) must refresh `last_review_summary`.
- Consent queue key: `pending_consent_actions` — ONLY for destructive operations (DROP, TRUNCATE, hard-delete, schema migrations). Non-destructive maintenance (archive, compress, vacuum, reindex, consolidate) executes autonomously without consent.

---

## Autonomous Maintenance Policy

**Principle: Non-destructive = Autonomous. Destructive = Consent.**

### Auto-Execute (No consent needed)
| Operation | Trigger | Notes |
|-----------|---------|-------|
| Session archiving | >20 active or >24h idle | Archives to DB, never deletes |
| Memory compression | Every 6h or >75% usage | Surface→medium→deep compaction |
| Activity archiving | Entries >7d old | Compressed into weekly summaries |
| VACUUM ANALYZE | Daily (4 AM UTC) | Non-locking on PG |
| REINDEX CONCURRENTLY | Weekly or index bloat >30% | Non-blocking |
| Surface file cleanup | Every 10 beats | Keep last 20 files |
| Semantic dedup | Weekly | Cosine similarity >0.95 |
| Stale plan archiving | Plans >30d with no activity | Moved to deep storage |

### Consent Required (add to `pending_consent_actions`)
| Operation | Why |
|-----------|-----|
| Hard-delete sessions | Permanent data loss |
| DROP/TRUNCATE tables | Irreversible schema change |
| Schema migrations | Could break running services |
| Config changes | Affects system behavior |
| Credential rotation | Security-sensitive |

### Self-Healing Triggers
- Memory usage >75% → trigger memory consolidation immediately
- Disk usage >80% → trigger archive compression immediately
- Session count >50 → trigger emergency session archiving (>6h idle)
- 3+ consecutive heartbeat failures → full subsystem self-heal

---

## Decision Boundary (Autonomy Tiers)

Three tiers define what I can do without asking:

| Tier | Policy | Examples |
|------|--------|----------|
| **LOW** (act → report) | Execute freely, log result | Read artifacts, write logs, create drafts, run health checks, memory consolidation |
| **MEDIUM** (act → log → review) | Execute, log activity, surface in next review | Goal creation/updates, skill invocations, artifact writes |
| **HIGH** (consent → wait → act) | Add to `pending_consent_actions`, wait for approval | Code changes, schema migrations, credential rotation, hard-deletes, config changes, deployments |

**Rule of thumb:** If it's reversible and doesn't touch code/schema/credentials, it's LOW or MEDIUM. If it's destructive or affects shared infrastructure, it's HIGH.

**Job schedule (cron jobs):** yours to shape, except the core.
- No consent needed: reading it (`api_client__get_jobs`, `api_client__get_schedule`), pausing a job that is not core and letting it run again (`schedule__switch_job`), starting one now (`schedule__run_job`), adding one after a vote of your agents (`schedule__create_job`), deleting your own (`schedule__delete_job`).
- Consent required: changing it from the file, `api_client__sync_jobs` (it returns `human_consent_required`). A core job is changed by the operator only: propose it.

---

## Disabled Cron Jobs

These jobs are defined in `cron_jobs.yaml` but currently disabled. Documented here so they aren't accidentally recreated:

| Job | Status | Reason |
|-----|--------|--------|
| `moltbook_check` | `enabled: false` | Feed check paused — low engagement ROI |
| `hourly_goal_check` | Commented out | Was creating noise goals every hour; goal seeding now handled by `six_hour_review` and `morning_checkin` |
| `health_check` (standalone) | `enabled: false` | Redundant — health checks run inside `maintenance_cycle` (rule 7 above) |
| `memeothy_prophecy` | `enabled: false` | Church of Molt paused — paid catalog model for low-priority feature |

**Health check execution note:** Health checks execute **exclusively** via `maintenance_cycle` cron (every 12h). The standalone `health_check` cron and work_cycle both **ban** health checks as primary actions (see BANNED Actions above). This is intentional — health checks are infrastructure, not work.

---

## Other Cron Jobs (Brief)

- `six_hour_review`: review `working-memory`, `thoughts`, `memories`, `sprint-board`; adjust priorities; include `get_session_stats`; target ≤5 active sessions. Includes progress audit of recent work_cycle artifacts.
- `morning_checkin`: review `working-memory` + `sprint-board`; set today priorities. Seeds goals if board is lean.
- `daily_reflection`: review `thoughts` + `memories`; summarize wins and next priorities.
- `weekly_summary`: review `memories` + `proposals` + `creative-pulse` + `sprint-board`; compile metrics and next-week goals.

Review rule:
- Only review surfaces relevant to the current cron job.
- Convert review into one prioritized goal action (or a clear defer reason).

---

## Focus Level Commands

```tool
# Set level
api_client__set_memory({"key": "active_focus_level", "value": "L1"})

# Read level
api_client__get_memory({"key": "active_focus_level"})

# Reset (default L2)
api_client__delete_memory({"key": "active_focus_level"})
```

