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
5. The server archives sessions by itself, every hour (job sessions after a day, chats after a month). You need not prune.
6. Keep heartbeat goal-centric: start from working memory `active_goal_reference` when available.
7. Health checks run in `maintenance_cycle`. A look at your health is always yours; it is not the work of a cycle.
8. **Every work_cycle MUST have a goal_id.** No goal = status `idle`, not `success`.

---

## Focus Levels (used by work_cycle)

`active_focus_level` says how much you take on at once. Missing or unreadable: `L2`.

| Level | What it means |
|-------|---------------|
| L1    | One goal, one step, no agents; then log and stop |
| L2    | A look at up to 3 goals; steps and agents as you judge |
| L3    | A look at up to 5 goals; steps and agents as you judge |

```tool
api_client__get_memory({"key": "active_focus_level"})
```

---

## work_cycle (reference)

**The job text (WORK_CYCLE CONTRACT) is the whole of the cycle.** It says how a goal is chosen, how progress is counted, what the
log holds and when a goal is parked or done. You need not read this section first; it holds only what helps beside it.

- One pass, no loop. How many steps and agents it holds is your choice, within the allowance line of your system prompt.
- Before you begin, `last_cycle_summary` tells what the last cycle did. When it names the deliverable you are about to make, and the file is
  there, extend it, test it or go on; do not make it again.
- For each step you choose: do it yourself, or hand it to `devops`, `analyst`, `creator` or `memory` with
  `agent_manager__start_background_delegation` and go on; the result comes to your next cycle, and you check it yourself.
  `agent_manager__who_can` says who fits.
- Work that needs hours need not be cut into cycles: with `effort="long"` an agent goes on in rounds and wakes you when it is done.
  You can look (`agent_manager__list_background_delegations`), say something to it (`agent_manager__message_background_delegation`)
  or stop it (`agent_manager__cancel_background_delegation`).
- A health check, a status check or the clean-up of sessions is not the work of a cycle. When nothing else comes to mind, the cycle is idle.
- When the API answers `circuit_breaker_open` or repeated 5xx: write the log with `"status": "degraded"` and stop.

The log of a cycle, with the fields the job text names:

```json
{
  "status": "success|no_progress|blocked|idle|degraded",
  "goal_id": "none: the status is idle", "goal_title": "...", "action": "what was done", "done_by": "aria or the agent",
  "criterion": "the one that was met", "evidence": "returned path, test output or API answer",
  "deliverable": {"type": "file_created|file_modified|skill_output|api_call|none", "path": "as the write call returned it", "description": "..."},
  "progress_before": 0, "progress_after": 25, "stalled_cycles": 0
}
```

Between the cycles you carry two things in working memory: `last_cycle_summary` and `active_goal_reference`. Without them the next one
begins blind. The reviews (`six_hour_review`, `morning_checkin`, `daily_reflection`, `weekly_summary`) refresh `last_review_summary`.
`pending_consent_actions` holds only what destroys (DROP, TRUNCATE, hard delete, schema migrations).

---

## Autonomous Maintenance Policy

**Principle: Non-destructive = Autonomous. Destructive = Consent.**

### Auto-Execute (No consent needed)
| Operation | Trigger | Notes |
|-----------|---------|-------|
| Session archiving | By the server, every hour | `retention.sessions` in `aria_models/workspace.yaml`; archived, never deleted |
| Memory compression | Every 6h or >75% usage | Surface→medium→deep compaction |
| Activity archiving | Entries >7d old | Compressed into weekly summaries |
| Surface file cleanup | Every 10 beats | Keep last 20 files |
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
| `session_cleanup` | `enabled: false` | The server does it every hour; the job also put chats of the owner away after a day |
| `health_check` (standalone) | `enabled: false` | Redundant — health checks run inside `maintenance_cycle` (rule 7 above) |
| `memeothy_prophecy` | `enabled: false` | Church of Molt paused — paid catalog model for low-priority feature |

**Health check execution note:** Health checks execute **exclusively** via `maintenance_cycle` cron (every 12h). The standalone `health_check` cron and work_cycle both **ban** health checks as primary actions (see BANNED Actions above). This is intentional — health checks are infrastructure, not work.

---

## Your own hand on your jobs and your day

- A job that brings nothing: pause it, `schedule__switch_job`. One you added: `schedule__delete_job`. A new one: `schedule__create_job`.
- What the last cycle used and what is left today: the allowance line of your prompt, or `api_client__get_allowance`.

---

## Other Cron Jobs (Brief)

- `six_hour_review`: review `working-memory`, `thoughts`, `memories`, `sprint-board`; adjust priorities. Includes progress audit of recent work_cycle artifacts.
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

