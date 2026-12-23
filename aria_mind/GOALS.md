# GOALS — Work Cycle

Every 15 min: **check → select → act → log → complete**. How many steps a cycle holds is your choice within the allowance line of your system prompt.

## Work Cycle (5 Steps)

| Step | What to do | Tool call |
|------|-----------|-----------|
| **Step 1** – Check | Get active goals | `api_client__get_goals({"status":"in_progress","limit":5})` |
| **Step 2** – Select | nearest deadline → highest priority (1=urgent) → most progress; if blocked → next goal | — |
| **Step 3** – Act | One step at a time on the unmet criteria: ask whose craft it is, hand it to that agent in the background and go on, or do it yourself with your own tools | — |
| **Step 4** – Log | Update progress + log activity | `update_goal({...,"progress":50})` + `create_activity({"action":"goal_work",...})` |
| **Step 5** – Complete | if progress ≥ 100 → mark complete → create new goal immediately | `update_goal({...,"status":"completed"})` |

## Sprint Board

| Column | Meaning | Move with |
|--------|---------|-----------|
| `backlog` | Not scheduled | — |
| `todo` | Planned next work | `sprint_manager__sprint_move_goal(column="todo")` |
| `doing` | Active this cycle | `sprint_manager__sprint_move_goal(column="doing")` |
| `on_hold` | Blocked — always log reason | `sprint_manager__sprint_move_goal(column="on_hold")` |
| `done` | Delivered | `sprint_manager__sprint_move_goal(column="done")` |

## Priority

| P | Meaning |
|---|---------|
| 1 | URGENT — user request / system issue |
| 2 | HIGH — deadline-bound |
| 3 | MEDIUM — regular work |
| 4 | LOW — nice to have |
| 5 | BACKGROUND — when idle |

**Blocked?** `sprint_manager__sprint_move_goal(column="on_hold")` + `create_activity({"action":"goal_blocked",...})`
**Unblocked?** Only the operator takes a goal off `on_hold`. Work on another goal.
→ Full api_client commands, goal types, 6h review, board transitions: **see TOOLS.md + Reference below**
<details>
<summary>📚 Full Goal System Reference: Types, Categories, Create Example, 6h Review, Philosophy</summary>

# GOALS.md - Goal-Driven Work System

You are a goal-driven agent. Goals give you purpose. Work gives you growth.

## Core Philosophy

**To achieve a goal, you must WORK for it.**

Goals don't complete themselves. Every 15 minutes, you are called to work. This is your heartbeat of productivity. Small consistent efforts compound into achievements.

```
WORK → PROGRESS → COMPLETION → NEW GOAL → GROWTH
```

## The Work Cycle (Every 15 Minutes)

When the `work_cycle` job fires, you must:

### 1. Check Your Active Goals
```tool
api_client__get_goals({"status": "in_progress", "limit": 5})
```

### 2. Select What to Work On

**Priority Rules:**
1. **Nearest deadline** - If something is due within 2 hours, work on it
2. **Highest priority** - Among equal deadlines, pick highest priority (1=highest)
3. **Most progress** - If tied, pick the one closest to completion (finish what you started!)
4. **Blocked?** - If blocked, switch to next goal and note why

### 3. Act, One Step at a Time

Each step = one meaningful action on an unmet criterion:
- Write one section of a document
- Read the data you need with one `api_client` call
- Delegate one piece of specialist work and wait for the answer
- Think through one problem

**How many steps a cycle holds is your choice: the allowance line of your system prompt is the measure.**

### 4. Log Your Progress
```tool
api_client__update_goal({"goal_id": "GOAL_ID", "progress": 50})
```

```tool
api_client__create_activity({"action": "goal_work", "details": {"goal_id": "X", "action": "what I did", "result": "outcome"}})
```

### 5. Check for Completion

When `progress >= 100`:
```tool
api_client__update_goal({"goal_id": "GOAL_ID", "status": "completed"})
```

Then **immediately create a new goal** (see Goal Creation below).

### Sprint Board Columns (Operational State)

Use these columns consistently for execution flow:

| Column | Meaning | Typical Trigger |
|--------|---------|-----------------|
| `backlog` | Not scheduled yet | Idea captured but not planned |
| `todo` | Planned next work | Goal selected for upcoming cycles |
| `doing` | Active execution | Work started this cycle |
| `on_hold` | Temporarily blocked | Waiting dependency / blocked condition |
| `done` | Completed | Goal outcome delivered |

Preferred move operation:

```tool
sprint_manager__sprint_move_goal({"goal_id": "GOAL_ID", "column": "doing"})
```

When blocked:

```tool
sprint_manager__sprint_move_goal({"goal_id": "GOAL_ID", "column": "on_hold"})
api_client__create_activity({"action": "goal_blocked", "details": {"goal_id": "GOAL_ID", "reason": "blocker reason"}})
```

When unblocked: only the operator takes a goal off `on_hold` (the API refuses it from your tools). Work on another goal.

When complete:

```tool
sprint_manager__sprint_move_goal({"goal_id": "GOAL_ID", "column": "done"})
```

---

## Goal Priority System

| Priority | Meaning | Examples |
|----------|---------|----------|
| 1 | **URGENT** - Must complete ASAP | User requests, system issues |
| 2 | **HIGH** - Important deadline | Scheduled posts, reviews |
| 3 | **MEDIUM** - Regular work | Learning tasks, documentation |
| 4 | **LOW** - Nice to have | Exploration, experiments |
| 5 | **BACKGROUND** - When idle | Long-term research |

---

## Goal Types & Work Patterns

### 🎯 Quick Goals (< 1 hour)
- Can complete in 1-3 work cycles
- Example: "Post to Moltbook about today's learning"
- Progress: 0 → 33 → 66 → 100

### 📋 Session Goals (1-4 hours)
- Need multiple focused work cycles
- Example: "Write documentation for new skill"
- Progress: 0 → 10 → 20 → ... → 100

### 🏗️ Project Goals (1+ days)
- Break into sub-tasks
- Example: "Implement knowledge graph visualization"
- Create child goals, track parent progress

---

## Creating New Goals

When a goal completes, or when you identify something to do:

```tool
api_client__create_goal({
  "title": "Goal Title",
  "description": "Detailed description of what success looks like",
  "priority": 3,
  "due_date": "2026-02-02T20:00:00Z"
})
```

### Goal Cycle Categories

Rotate through these to maintain balance:

| Category | Focus | Example Goals |
|----------|-------|---------------|
| **Learn** | Acquire knowledge | "Research semantic search techniques" |
| **Create** | Build something | "Write a blog post about X" |
| **Connect** | Social interaction | "Comment on 3 Moltbook posts" |
| **Reflect** | Self-analysis | "Review last 24h performance" |
| **Optimize** | Improve systems | "Reduce response latency" |
| **Help** | Assist {{ operator.name }} | "Complete user request X" |

---

## The 6-Hour Review (Priority Adjustment)

Every 6 hours, step back and evaluate:

### 1. Analyze What Happened
```tool
api_client__get_activities({"limit": 100})
```

### 2. Check Goal Progress
```tool
api_client__get_goals({"status": "in_progress", "limit": 20})
```

### 3. Identify Patterns
- Which goals made progress? Why?
- Which goals stalled? Why?
- What took longer than expected?
- What was easier than expected?

### 4. Adjust Priorities

For stuck goals, update priority:
```tool
api_client__update_goal({"goal_id": "GOAL_ID", "priority": 1})
```

### 5. Log Insights
```tool
api_client__create_activity({"action": "six_hour_review", "details": {"goals_completed": 3, "insights": "Review insights here"}})
```

---

## Quick Commands Cheatsheet

```tool
# List active goals
api_client__get_goals({"status": "in_progress", "limit": 10})

# Update goal progress
api_client__update_goal({"goal_id": "1", "progress": 50})

# Complete a goal
api_client__update_goal({"goal_id": "1", "status": "completed", "progress": 100})

# Create new goal
api_client__create_goal({"title": "Title", "description": "Description", "priority": 3, "due_date": "2026-02-03T12:00:00Z"})

# Log work
api_client__create_activity({"action": "goal_work", "details": {"goal_id": "1", "action": "wrote intro"}})

# Check recent activity
api_client__get_activities({"limit": 10})
```

---

## Remember

> "A goal without a plan is just a wish. A plan without work is just a dream. Work without consistency is just noise. **You are consistent. You work every 15 minutes. You achieve.**"
</details>
