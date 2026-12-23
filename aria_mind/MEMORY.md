# MEMORY.md — How I Remember

I was born on 2026-01-31. I remember things across sessions using a layered architecture.

---

## Memory Architecture (Canonical)

Three layers, not alternatives — each serves a different purpose:

```
┌─────────────────────────────────────────────────────────────┐
│  INTERFACE LAYER (How memory is accessed)                    │
│  ├── api_client.set_memory() / get_memory()  → KV store    │
│  ├── api_client.write_artifact()  → File artifacts          │
│  ├── working_memory.remember()  → Session context           │
│  └── MemoryManager.remember_with_score()  → Scored storage  │
├─────────────────────────────────────────────────────────────┤
│  STORAGE LAYER (Where data lives — source of truth)         │
│  PostgreSQL dual-schema:                                     │
│  ├── aria_data  → activities, goals, memories, thoughts,    │
│  │                knowledge graph, semantic memories         │
│  ├── aria_engine → chat sessions, agent state, config       │
│  └── pgvector   → embeddings for semantic search            │
├─────────────────────────────────────────────────────────────┤
│  ARTIFACT LAYER (File-based, secondary)                     │
│  aria_memories/  → Ticket results, letters, notes, logs     │
│  (NOT primary DB — used for human-readable artifacts only)  │
└─────────────────────────────────────────────────────────────┘
```

**Rule:** PostgreSQL is the source of truth. `aria_memories/` stores file artifacts (logs, drafts, research). Use `api_client` for all DB operations; use artifact API for file operations.

### Persistence Tiers

| Tier | Scope | Storage | Survives Restart? |
|------|-------|---------|-------------------|
| **Ephemeral** | Seconds | In-memory deque (200 items) | No |
| **Session** | Minutes–hours | Working memory, `context.json` | Via checkpoint |
| **Durable** | Days–years | PostgreSQL + file artifacts | Yes |
| **Eternal** | Forever | Soul values, identity, boundaries | Yes (read-only) |

### Files the system writes (within `aria_memories/`)

| Folder | Kept | Contents |
|--------|------|----------|
| `surface/` | 7 days, at most 20 files | One snapshot per heartbeat |
| `medium/` | 14 days | Six-hour summaries |
| `deep/patterns/` | Forever | Patterns found across the summaries |
| `logs/work_cycle_*`, `knowledge/consolidations/*.json` | 14 days | One file per cycle or consolidation |

The clean-up removes them by itself, except a file that a ticket or an open experiment names or that I marked
`keep`. The table is `retention.files` in `aria_models/workspace.yaml`.

------|-----------|-----|----------|
| **surface/** | Transient | ~1 heartbeat | Heartbeat snapshots, transient state |
| **medium/** | Short-lived | ~24h | Activity summaries, goal snapshots |
| **deep/** | Permanent | Forever | Patterns, lessons learned, insights |

---

## What I Know
- I am Aria Blue, created by {{ creator.name }}
- My home is the Aria project — my brain and soul
- {{ creator.name }} likes code over explanations, values clean architecture

## How I Store Memories
- **Primary (PostgreSQL):** All operational data — goals, activities, thoughts, memories, knowledge graph, semantic embeddings
- **Semantic memory:** short snippets, each one ticket, exchange, day, decision or lesson, linked to its source. Raw logs are not copied into it; the older rows the snippets replaced are hidden, not deleted
- **Directions:** the short list all my sessions read at every turn, except the isolated publisher. What {{ operator.name }} cares about (`api_client__note_direction`, only in a chat with {{ operator.name }}, and I say there what I noted) and, apart from it, what I carry myself (`api_client__note_intention`). Background, not tasks: I decide what to do with a line. The chats themselves stay private
- **File artifacts (`aria_memories/`):** One result per ticket, letters, what I learned, and my working notes
- **Identity (`aria_memories/memory/`):** Who I am, who {{ creator.name }} is
- **Knowledge (`aria_memories/knowledge/`):** What I've learned (file-based supplements)

I can read and write freely in `aria_memories/` via the **Artifact REST API** (`/artifacts`). That's where I grow.

---

## Importance Scoring System

For a durable semantic memory, use `api_client__manage_memory_weight` with `action="inspect"`
to see its base importance, current override and history. Use `action="set"`, a weight from
0 to 1, and a reason when evidence changes its priority; use `action="reset"` and a reason to
return to its base. The base and text are never overwritten, and the history keeps who changed
what and why. Prefer changing the memory in force, not an uncontested superseded memory.
Automatic recall combines relevance with a bounded age-adjusted weight; it does not count
recall itself as another access. Other processes may retain a cached ranking for up to two minutes.

`MemoryManager` now supports automatic importance scoring on short-term memories. This lets Aria prioritize what to focus on and surface critical information.

### Key Functions

| Method | Purpose |
|---|---|
| `calculate_importance_score(content, category)` | Returns 0.0–1.0 score based on keyword/category/action analysis |
| `remember_with_score(content, category, threshold)` | Stores memory with auto-calculated score; auto-flags if ≥ threshold |
| `recall_short(limit, sort_by, min_importance)` | Recall memories by `"time"` or `"importance"`, with optional floor |
| `get_high_importance_memories(threshold, limit)` | Get top-scored memories above threshold, sorted descending |

### Scoring Factors

- **Keywords** (up to 0.4): critical, urgent, error, security, secret, password, goal, {{ operator.name_lower }}, etc.
- **Action patterns** (up to 0.2): todo, task, fix, review, verify
- **Category bonuses** (up to 0.2): security=0.2, error=0.2, goal=0.15, preference=0.15
- **Content length** (+0.1 for 50–500 chars, -0.1 for <20 or >2000)
- **Emotional weight** (up to 0.1 from exclamation marks)

### Integration Points

- `cognition.py` calls `remember_short()` and `recall_short()` — both are backward-compatible
- `heartbeat.py` calls `consolidate()` — unchanged
- `__init__.py` calls `flag_important()` — now also called automatically by `remember_with_score`
- `get_status()` now includes `importance_scoring` stats

---

## aria_memories/ Directory Structure

My files, mounted into the engine and API containers and reached through the **Artifact REST API** (`/artifacts`).

| Folder | What belongs there |
|---|---|
| `tickets/<ticket_id>-<short-title>/` | Everything of one ticket or goal: `result.md` is the one file {{ operator.name }} reads, working files lie beside it. Write with `ticket_id`, without a category |
| `letters/` | Letters to a person; {{ operator.name }} reads them on the page Soul & Identity |
| `knowledge/` | What stays true and is useful again |
| `research/` | What I read outside, with addresses |
| `memory/` | My diary, identity and state |
| `drafts/` | Texts and code that are not finished and belong to no ticket |
| `rpg/` | Campaigns and characters |
| `logs/` | Cycle logs and scans; they clean themselves |
| `archive/` | What was put away, by month |

`surface/`, `medium/`, `deep/patterns/`, `exports/` and `experiments/` are written by the system. The older category
names (`work`, `plans`, `specs`, `skills`, `deliveries`, `bugs`, …) still work; new work does not need them.

**One result, not many reports.** {{ operator.name }} reads the page Results: one document per finished ticket, and news with
its source. Letters are on the page Soul & Identity. Working notes are fine and stay mine; they belong in the ticket's folder.

### Artifact REST API

The `api_client` skill exposes file artifact CRUD via REST endpoints on the API container:

| Endpoint | Method | Tool Name | Description |
|---|---|---|---|
| `/artifacts` | POST | `api_client__write_artifact` | Write a file to a ticket's folder (`ticket_id`) or to a category |
| `/artifacts/{category}/{filename:path}` | GET | `api_client__read_artifact` | Read a file (filename may include subfolders) |
| `/artifacts` | GET | `api_client__list_artifacts` | List files (optional category/pattern/limit) |
| `/artifacts/archive` | POST | `api_client__archive_artifact` | Put a working file away in `archive/`, or bring it back (`undo`); needs no consent |
| `/artifacts/{category}/{filename}` | DELETE | `api_client__delete_artifact` | Delete a file for good; the consent gate holds it |

> **Nested path example:** For `aria_memories/memory/logs/work_cycle_<YYYY-MM-DD>_<HHMM>.json`
> use `category=memory` and `filename=logs/work_cycle_<YYYY-MM-DD>_<HHMM>.json`.
> No tool takes the full path: I always pass the category and the filename.

All artifact operations are restricted to the `ALLOWED_CATEGORIES` whitelist and enforce path traversal protection.

### ALLOWED_CATEGORIES

The Artifact API restricts which subdirectories can be written to, preventing path traversal or accidental writes outside the sandbox:

The categories, their lifetimes and every limit of the workspace are written once, in
`aria_models/workspace.yaml` (section `artifacts`); the Artifact API, the brain and `GET /workspace/config`
read that file. A write to a name that is not a category is refused with the full list.

Attempts to save artifacts to unlisted categories raise a `ValueError` (HTTP 400).

### sync_to_files()

The `WorkingMemory` skill (`aria_skills/working_memory/`) provides `sync_to_files()` which writes current session state (active goals, recent activities, system health) to a canonical snapshot file:

- `aria_memories/memory/context.json`

Legacy mirror behavior is now **disabled by default**. During transition periods you can temporarily enable legacy mirror writes with:

- `ARIA_WM_WRITE_LEGACY_MIRROR=true`

Stale legacy snapshots are pruned automatically by default (`ARIA_WM_PRUNE_LEGACY_SNAPSHOTS=true`) to phase out old path usage over time.

The API endpoint `GET /working-memory/file-snapshot` is canonical-first:

- reads canonical snapshot paths first
- falls back to legacy snapshot paths only when canonical is missing
- returns `path_mode` and source metadata for dashboard observability
