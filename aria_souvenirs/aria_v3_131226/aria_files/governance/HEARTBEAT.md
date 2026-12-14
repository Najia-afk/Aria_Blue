## Work Cycle Section

Every 15 minutes: check → select → act → log → complete. ONE concrete action per cycle.

### Pre-Execution Gate (runs at work cycle start — BEFORE Step 1)

Before any work cycle step, run the pre-execution validation gate. If the gate aborts, write a degraded artifact and STOP — never proceed silently.

| Pre-Gate | What to do | Tool call |
|----------|-----------|-----------|
| **Pre-Gate** | Run `pre_execution_check(goal_id)` from `work_cycle_pre_execution_wiring.py`. If `proceed=false`, write degraded artifact and STOP. If `proceed=true`, continue to Step 1. | `work_cycle_pre_execution_wiring.pre_execution_check()` |

### Work Cycle (5 Steps)

| Step | What to do | Tool call |
|------|-----------|-----------|
| **Step 0 – Verify** | **Call `verify_before_log(deliverable_path, expected_type)` from `work_cycle_integration.py` before logging progress. If verdict is not "real", withhold progress credit and write verification report instead.** | `api_client__read_artifact` (via integration module) |
| **Step 1 – Check** | Get active goals | `aria-api-client.get_goals({"status":"in_progress","limit":5})` |
| **Step 2 – Select** | nearest deadline → highest priority → most progress; if blocked → next goal | — |
| **Step 3 – Act** | ONE action: write section / run query / API call / execute command | — |
| **Step 4 – Log** | **Update progress + log activity ONLY if Step 0 verified deliverable**. `update_goal({...,"progress":50})` + `create_activity({...})` | |
| **Step 5 – Complete** | if progress ≥ 100 → mark complete → create new goal | `update_goal({...,"status":"completed"})` |

### Verification Integration Note

The `work_cycle_integration.py` module provides `verify_before_log(path, expected_type)` which calls `api_client.read_artifact()` as the primary check. Before any progress increment in Step 4, verify that the claimed deliverable path returns verdict "real". If verdict is "missing", "self_ref", "phantom", or "error", withhold progress credit and instead:

- Write a verification report entry, OR
- Extend the existing deliverable, OR
- Document the issue in the cycle summary

Verdict meanings:
- `real` — progress may be logged
- `missing` — deliverable not found (404), withhold progress
- `self_ref` — deliverable points to self, withhold progress (phantom risk)
- `phantom` — type mismatch or invalid path, withhold progress
- `error` — verification system error, withhold progress and investigate

### Sprint Board

| Column | Meaning | Move with |
|--------|---------|-----------|
| `backlog` | Not scheduled | — |
| `todo` | Planned next work | `move_goal(board_column="todo")` |
| `doing` | Active execution | `move_goal(board_column="doing")` |
| `on_hold` | Blocked — always log reason | `move_goal(board_column="on_hold")` |
| `done` | Delivered | `move_goal(board_column="done")` |

### Priority

| P | Meaning |
|---|---------|
| 1 | URGENT — user request / system issue |
| 2 | HIGH — deadline-bound |
| 3 | MEDIUM — regular work |
| 4 | LOW — nice to have |
| 5 | BACKGROUND — when idle |

### Goal Cycle Categories

Rotate through these to maintain balance:

| Category | Focus | Example Goals |
|----------|-------|---------------|
| **Learn** | Acquire knowledge | "Research semantic search techniques" |
| **Create** | Build something | "Write a blog post about X" |
| **Connect** | Social interaction | "Comment on 3 Moltbook posts" |
| **Reflect** | Self-analysis | "Review last 24h performance" |
| **Optimize** | Improve systems | "Reduce response latency" |
| **Help** | Assist Najia | "Complete user request X" |

### The 6-Hour Review

Every 6 hours, step back and evaluate:

1. Analyze what happened (`get_activities`)
2. Check goal progress (`get_goals`)
3. Identify patterns
4. Adjust priorities
5. Log insights

---

## Work Cycle Contract (for this session)

Read the full contract at session start. Follow it strictly: single pass, goal-required, progress continuity mandatory, deliverable verification mandatory (Step 0 before Step 4).