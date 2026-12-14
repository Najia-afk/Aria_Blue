# S-105: Register the api_client tools the prompts advertise and remove the ones that do not exist
**Epic:** E12 - Recovery | **Priority:** P1 | **Points:** 5 | **Phase:** 1

Status: **APPLIED IN PART, 2026-12-13 20:17 PST — safe direction only. Not restarted, not committed.** Prompt edits and the guard test are applied (with REVIEW-1 R2/R3 and REVIEW-2 changes 1-4); **Fix 1 (the ten `api_client` manifest entries) was NOT applied**, so the Fix blocks and Verification below describe the original proposal, not the files. What was done, what was not, and rollback: see "Implementation status" at the end of this file.

Original baseline: HEAD `7267710` plus the working tree as read on 2026-12-13 19:30 PST. Line numbers were computed then. Other in-flight tickets were editing the same checkout during this review (`aria_engine/chat_engine.py`, `streaming.py`, `tool_registry.py`, `agent_pool.py`, `aria_skills/focus/`, `aria_skills/schedule/`, `aria_skills/unified_search/`, one line of `aria_skills/api_client/__init__.py`), so if a number has drifted, match the BEFORE block by its text (each block occurs exactly once in its file).

## Problem

**618 tool calls failed with `UnknownToolError` across 99 distinct names** (449 of them under `api_client`), and a further 30-odd were refused by the capability check for skills the prompt advertises but that do not exist or are not granted. The model is calling names the system prompt taught it.

Evidence base: `aria_data.skill_invocations`, last 1,348 h (2026-10-18 → 2026-12-14 UTC), read-only SQL on 2026-12-13: 74,569 invocations, 4,441 failures, all but about 30 recorded with model `trinity`. The table stores only `error_type` (`src/api/db/models.py:840-853`); it has no message or argument column, so messages below come from the `aria-api` container log ("Tool execution failed" / "blocked" lines, which cover the whole window) and from Prometheus counters on `:8000/metrics` (which cover the 12 days since the API process started).

| called name | failed / total | registered? | where the prompt advertises it |
|---|---:|---|---|
| `api_client__move_goal` | 89 / 89 | method exists (`aria_skills/api_client/__init__.py:415`), not in manifest | `aria_mind/TOOLS.md:20`, `SKILLS.md:245`, `GOALS.md` |
| `api_client__graph_search` | 57 / 57 | method exists (`aria_skills/api_client/__init__.py:596`), not in manifest | `TOOLS.md:37`, `SKILLS.md:52` |
| `exec`, `api_client__exec` | 18, 2 (all) | no such tool anywhere | `TOOLS.md:82` and `:219`-`222`, `SKILLS.md:54` |
| `api_client__execute`, `shell` | 44, 14 (all) | no such tool anywhere | not named verbatim in any prompt file; the closest text is the `exec` runner above and `aria-database.execute` (`SKILLS.md:185`) |
| `api_client__find_skill_for_task` | 19 / 19 | method exists (`aria_skills/api_client/__init__.py:685`), not in manifest | `TOOLS.md:36`, `SKILLS.md:50` |
| `api_client__get_sprint_summary` | 13 / 13 | method exists (`aria_skills/api_client/__init__.py:426`), not in manifest | `TOOLS.md:24` |
| `api_client__propose_improvement`, `get_proposals`, `get_goal_board` | 7, 4, 2 (all) | methods exist, not in manifest | `TOOLS.md` |
| `database__fetch_all`, `aria-database__execute`, `aria-database.execute` | 8, 2, 2 (all) | **no `aria_skills/database/` directory** | `SKILLS.md:110`, `SKILLS.md:183`, `TOOLS.md:206` |
| `pytest_runner__run_pytest` | 16 / 16 | manifest has `run_tests`, `get_last_result` only | `SKILLS.md:109` |
| `sandbox__list_files`, `sandbox__list_dir`, `sandbox__execute_code` | 18, 16, 4 (all) | manifest has `run_code`, `write_file`, `read_file`, `run_tests` | `SKILLS.md:112` advertises `execute_code`, `run_script`, `get_result` |
| `schedule__sync_jobs` | 7 / 7 | not a `schedule` tool | `SKILLS.md:104` |

What the engine does with an unknown name: `aria_engine/tool_registry.py:737-757` returns `{"error": "Unknown tool: …", "available_matches": difflib close matches, "instruction": "Use only the exact tool names…"}` with `error_type="UnknownToolError"`. Nothing is executed.

## Root Cause

1. **Tools are registered only from `skill.json`.** `discover_from_manifests` (`aria_engine/tool_registry.py:293`) builds the tool table from `manifest["tools"]` and nothing else. `aria_skills/api_client/skill.json` lists 44 tools; `AriaAPIClient` has 137 public methods. A method without a manifest entry is uncallable.
2. **The system prompt documents a different, older surface.** `PromptAssembler` loads `SKILLS.md` and `TOOLS.md` into every agent's system prompt (`aria_engine/prompts.py:126-127`). Measured against the manifests: 16 of the 27 `api_client` functions named in `TOOLS.md` are not registered tools; in the `SKILLS.md` catalog tables 50 of 90 listed functions are not registered; `SKILLS.md:3` declares the call syntax to be `aria-<skill>.<function>(...)` although native tool names are `<skill>__<function>`; both files tell the agent to run `exec python3 skills/run_skill.py …`, a runner from the retired gateway for which no tool exists.
3. **The existing mitigation contradicts the files it sits next to.** The tools section already says "Use their exact names … not names inferred from older documentation" (`aria_engine/prompts.py:198-199`) while the older documentation is still injected above it at higher priority. That sentence is in the baseline commit (2026-10-18); all 618 failures happened with it in place.

Scope of this ticket: register the ten `api_client` methods that are advertised, exist, are safe (`_is_high_impact` at `aria_engine/tool_registry.py:81` classifies none of them as consent-gated), and whose API routes answered 200 to read-only probes; delete advertised names that do not exist; correct the rows behind observed failures; add a guard test. Replaying the 618 failed names against the patched manifest, **189 become registered tools**. Rewriting the remaining stale `SKILLS.md` catalog rows (about 40 names with no observed failures) is left for a follow-up.

## Fix

### 1. `aria_skills/api_client/skill.json` — lines 792–798 — register the ten existing methods the prompts already advertise

**BEFORE** — `aria_skills/api_client/skill.json` lines 792–798
```json
      "name": "get_memory_stats",
      "description": "Get statistics about semantic memories — total count, breakdown by category and source, average importance, recent activity.",
      "parameters": {
        "type": "object",
        "properties": {}
      }
    }
```

**AFTER**
```json
      "name": "get_memory_stats",
      "description": "Get statistics about semantic memories — total count, breakdown by category and source, average importance, recent activity.",
      "parameters": {
        "type": "object",
        "properties": {}
      }
    },
    {
      "name": "move_goal",
      "description": "Move an existing goal to another sprint-board column.",
      "parameters": {
        "type": "object",
        "properties": {
          "goal_id": {"type": "string", "description": "Existing goal ID returned by get_goals"},
          "board_column": {"type": "string", "enum": ["backlog", "todo", "doing", "on_hold", "done"], "description": "Target column"},
          "position": {"type": "integer", "description": "Position within the column (default: 0)"}
        },
        "required": ["goal_id", "board_column"]
      }
    },
    {
      "name": "get_goal_board",
      "description": "Get goals organised by board column for a sprint.",
      "parameters": {
        "type": "object",
        "properties": {
          "sprint": {"type": "string", "description": "Sprint name (default: 'current')"}
        }
      }
    },
    {
      "name": "get_sprint_summary",
      "description": "Get a compact sprint summary (counts per column). Much smaller than get_goal_board.",
      "parameters": {
        "type": "object",
        "properties": {
          "sprint": {"type": "string", "description": "Sprint name (default: 'current')"}
        }
      }
    },
    {
      "name": "graph_search",
      "description": "Text search for knowledge-graph entities matching a query string.",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {"type": "string", "description": "Search text"},
          "entity_type": {"type": "string", "description": "Optional entity type filter (e.g. 'skill')"},
          "limit": {"type": "integer", "description": "Maximum results (default: 25)"}
        },
        "required": ["query"]
      }
    },
    {
      "name": "graph_traverse",
      "description": "Breadth-first traversal of the knowledge graph from a starting entity.",
      "parameters": {
        "type": "object",
        "properties": {
          "start": {"type": "string", "description": "Starting entity name or ID"},
          "relation_type": {"type": "string", "description": "Optional relation type filter"},
          "max_depth": {"type": "integer", "description": "Traversal depth (default: 3)"},
          "direction": {"type": "string", "enum": ["outgoing", "incoming", "both"], "description": "Edge direction (default: 'outgoing')"}
        },
        "required": ["start"]
      }
    },
    {
      "name": "find_skill_for_task",
      "description": "Find the best-matching skills for a task description from the skill graph.",
      "parameters": {
        "type": "object",
        "properties": {
          "task": {"type": "string", "description": "Task description"},
          "limit": {"type": "integer", "description": "Maximum candidates (default: 5)"}
        },
        "required": ["task"]
      }
    },
    {
      "name": "propose_improvement",
      "description": "Submit a self-improvement proposal for human review. Does not change any code.",
      "parameters": {
        "type": "object",
        "properties": {
          "title": {"type": "string", "description": "Short proposal title"},
          "description": {"type": "string", "description": "What should change and why"},
          "category": {"type": "string", "description": "Proposal category (default: 'general')"},
          "risk_level": {"type": "string", "enum": ["low", "medium", "high"], "description": "Risk level (default: 'low')"},
          "file_path": {"type": "string", "description": "Affected file, if any"},
          "current_code": {"type": "string", "description": "Current code excerpt, if any"},
          "proposed_code": {"type": "string", "description": "Proposed code excerpt, if any"},
          "rationale": {"type": "string", "description": "Supporting rationale"}
        },
        "required": ["title", "description"]
      }
    },
    {
      "name": "get_proposals",
      "description": "List improvement proposals, optionally filtered by status.",
      "parameters": {
        "type": "object",
        "properties": {
          "status": {"type": "string", "description": "Optional status filter (e.g. 'proposed', 'approved')"},
          "page": {"type": "integer", "description": "Page number (default: 1)"}
        }
      }
    },
    {
      "name": "get_proposal",
      "description": "Get one improvement proposal by its existing ID.",
      "parameters": {
        "type": "object",
        "properties": {
          "proposal_id": {"type": "string", "description": "Existing proposal ID returned by get_proposals"}
        },
        "required": ["proposal_id"]
      }
    },
    {
      "name": "read_artifact_by_path",
      "description": "Read a file artifact using the full `path` returned by list_artifacts (category/…/file).",
      "parameters": {
        "type": "object",
        "properties": {
          "path": {"type": "string", "description": "Path relative to aria_memories/, e.g. 'logs/work_cycle_2026-02-27_0416.json'"}
        },
        "required": ["path"]
      }
    }
```

### 2. `aria_mind/TOOLS.md` — lines 80–83 — replace the legacy exec runner with the naming rule

**BEFORE** — `aria_mind/TOOLS.md` lines 80–83
````markdown
**Low-token runner:**
```bash
exec python3 skills/run_skill.py <skill> <function> '<json_args>'
```
````

**AFTER**
```markdown
**Tool names:** call only the function tools supplied with the request. Their names are
`<skill>__<function>` (for example `api_client__get_goals`). `aria-<skill>.<function>(...)` in this
file is documentation shorthand for the same tool. There is no `exec`, `shell` or `database` tool and
no script runner.
```

### 3. `aria_mind/TOOLS.md` — lines 104–105 — delete two unregistered examples (delete both lines)

**BEFORE** — `aria_mind/TOOLS.md` lines 104–105
```yaml
aria-api-client.get_goal_archive({"page": 1, "limit": 25})
aria-api-client.get_goal_history({"days": 14})
```

**AFTER** — delete these 2 lines; nothing replaces them.

### 4. `aria_mind/TOOLS.md` — lines 131–133 — delete three unregistered operator-only examples (delete all three lines)

**BEFORE** — `aria_mind/TOOLS.md` lines 131–133
```yaml
aria-api-client.sync_skill_graph({})
aria-api-client.delete_auto_generated_graph({})
aria-api-client.get_query_log({"limit": 20})
```

**AFTER** — delete these 3 lines; nothing replaces them.

### 5. `aria_mind/TOOLS.md` — lines 161–162 — delete: review/approval is a human action and neither method is a registered tool

**BEFORE** — `aria_mind/TOOLS.md` lines 161–162
```yaml
aria-api-client.review_proposal({"proposal_id": "UUID", "status": "approved", "reviewed_by": "najia"})
aria-api-client.mark_proposal_implemented({"proposal_id": "UUID", "reviewed_by": "aria"})
```

**AFTER** — delete these 2 lines; nothing replaces them.

### 6. `aria_mind/TOOLS.md` — line 206 — delete: there is no `database` skill

**BEFORE** — `aria_mind/TOOLS.md` line 206
```yaml
aria-database.fetch_all({"query": "SELECT * FROM goals LIMIT 5"})
```

**AFTER** — delete this line; nothing replaces it.

### 7. `aria_mind/TOOLS.md` — line 179 — drop the non-existent `aria-database` skill

**BEFORE** — `aria_mind/TOOLS.md` line 179
```markdown
> **Advanced compatibility skills (targeted use, not default routing):** `aria-database`, `aria-brainstorm`, `aria-community`, `aria-fact-check`, `aria-model-switcher`, `aria-experiment`
```

**AFTER**
```markdown
> **Advanced compatibility skills (targeted use, not default routing):** `aria-brainstorm`, `aria-community`, `aria-fact-check`, `aria-model-switcher`, `aria-experiment`
```

### 8. `aria_mind/TOOLS.md` — lines 216–224 — delete the whole section (heading, fenced block and the blank line after it)

**BEFORE** — `aria_mind/TOOLS.md` lines 216–224
````markdown
## Low-Token Runner Patterns

```bash
exec python3 skills/run_skill.py --auto-task "summarize goal progress" --route-limit 2 --route-no-info
exec python3 skills/run_skill.py --skill-info api_client
exec python3 skills/run_skill.py health health_check '{}'
exec python3 skills/run_skill.py api_client get_activities '{"limit": 5}'
```

````

**AFTER** — delete these 9 lines; nothing replaces them.

### 9. `aria_mind/SKILLS.md` — lines 3–4 — state the real tool-name syntax

**BEFORE** — `aria_mind/SKILLS.md` lines 3–4
```markdown
**Syntax:** `` `aria-<skill>.<function>({"param": "value"})` ``
**Escalation:** `api_client` first → `database` only for raw SQL emergencies (migrations, complex JOINs, admin).
```

**AFTER**
```markdown
**Syntax:** call the function tool named `<skill>__<function>` (for example `api_client__get_goals`). `aria-<skill>.<function>({...})` below is documentation shorthand only; never send it as a tool name.
**Escalation:** use `api_client` for all data access. There is no `database`, `exec` or `shell` tool.
```

### 10. `aria_mind/SKILLS.md` — lines 53–54 — delete the exec runner (delete both lines)

**BEFORE** — `aria_mind/SKILLS.md` lines 53–54
```bash
# Run skill from Python container
exec python3 skills/run_skill.py <skill> <function> '<json_args>'
```

**AFTER** — delete these 2 lines; nothing replaces them.

### 11. `aria_mind/SKILLS.md` — lines 94–95 — delete: `health_check` is not a registered api_client tool (delete both lines and keep the closing fence)

**BEFORE** — `aria_mind/SKILLS.md` lines 94–95
```yaml
# Health check
aria-api-client.health_check({})
```

**AFTER** — delete these 2 lines; nothing replaces them.

### 12. `aria_mind/SKILLS.md` — line 104 — list the registered schedule tools

**BEFORE** — `aria_mind/SKILLS.md` line 104
```markdown
| `schedule` | `list_jobs`, `create_task`, `trigger`, `sync_jobs` | Scheduled tasks, automation |
```

**AFTER**
```markdown
| `schedule` | `list_jobs`, `get_due_jobs`, `get_job`, `create_job`, `enable_job`, `disable_job`, `mark_job_run` | Scheduled tasks, automation |
```

### 13. `aria_mind/SKILLS.md` — lines 109–112 — correct three rows and drop the non-existent `database` row

**BEFORE** — `aria_mind/SKILLS.md` lines 109–112
```markdown
| `pytest_runner` | `run_pytest`, `collect_pytest` | Test execution |
| `database` | `fetch_all`, `fetch_one`, `execute`, `log_thought`, `store_memory` | PostgreSQL operations |
| `input_guard` | `check_input`, `scan_output`, `detect_injection` | Runtime security (v1.1) |
| `sandbox` | `execute_code`, `run_script`, `get_result` | Docker sandbox for safe code execution (v1.1) |
```

**AFTER**
```markdown
| `pytest_runner` | `run_tests`, `get_last_result` | Test execution (DevSecOps agents only) |
| `input_guard` | `analyze_input`, `check_sql_safety`, `check_path_safety`, `sanitize_for_html`, `filter_output`, `validate_api_params`, `build_safe_query`, `get_security_summary` | Runtime security (v1.1) |
| `sandbox` | `run_code`, `write_file`, `read_file`, `run_tests` | Docker sandbox for safe code execution (DevSecOps agents only) |
```

### 14. `aria_mind/SKILLS.md` — line 157 — delete: `scan_directory` is not a registered tool

**BEFORE** — `aria_mind/SKILLS.md` line 157
```yaml
aria-security-scan.scan_directory({"directory": "/workspace", "extensions": [".py"]})
```

**AFTER** — delete this line; nothing replaces it.

### 15. `aria_mind/SKILLS.md` — lines 181–190 — delete the whole section (heading through the blank line after the closing fence)

**BEFORE** — `aria_mind/SKILLS.md` lines 181–190
````markdown
### Direct Database (⚠️ LAST RESORT — prefer aria-api-client for ALL data ops)
```tool
aria-database.fetch_all({"query": "SELECT * FROM goals WHERE status = $1 LIMIT 5", "args": ["active"]})
aria-database.fetch_one({"query": "SELECT * FROM goals WHERE id = $1", "args": ["1"]})
aria-database.execute({"query": "UPDATE goals SET progress = $1 WHERE id = $2", "args": ["50", "1"]})
aria-database.log_thought({"content": "Completed scan", "category": "work"})
aria-database.store_memory({"key": "last_task", "value": "security scan"})
aria-database.recall_memory({"key": "last_task"})
```

````

**AFTER** — delete these 10 lines; nothing replaces them.

### 16. `aria_mind/SKILLS.md` — lines 285–289 — replace the run_skill.py runner examples

**BEFORE** — `aria_mind/SKILLS.md` lines 285–289
```bash
# Compact routing (no per-skill info payload)
python3 skills/run_skill.py --auto-task "summarize goal progress" --route-limit 2 --route-no-info

# Introspect one skill only when needed
python3 skills/run_skill.py --skill-info api_client
```

**AFTER**
```bash
# Find the right skill without reading the whole catalog
aria-api-client.find_skill_for_task({"task": "summarize goal progress"})
```

### Test — append to `tests/unit/test_tool_contracts.py`

```python
def test_prompt_docs_advertise_only_registered_api_client_tools():
    """E12-S105: names the system prompt documents must exist as tools."""
    import re

    root = Path(__file__).resolve().parents[2]
    registry = ToolRegistry()
    registry.discover_from_manifests(root / "aria_skills")
    for name in ("TOOLS.md", "SKILLS.md", "GOALS.md", "MEMORY.md"):
        text = (root / "aria_mind" / name).read_text(encoding="utf-8")
        advertised = set(re.findall(r"aria-api-client\.([a-z_]+)", text))
        advertised |= set(re.findall(r"api_client__([a-z_]+)", text))
        missing = sorted(fn for fn in advertised if f"api_client__{fn}" not in registry._tools)
        assert not missing, f"{name} advertises unregistered api_client tools: {missing}"
        assert "run_skill.py" not in text, f"{name} still documents the run_skill.py runner"
        assert "aria-database." not in text, f"{name} still documents the removed database skill"
```


## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Only exposes existing `api_client` methods, which already call the API over httpx. No skill-to-skill or DB access added. Removes prompt text that pointed the agent at a raw-SQL `database` skill. |
| 2 | .env for secrets (zero in code) | ❌ | No secrets touched. |
| 3 | models.yaml single source of truth | ❌ | No model references changed. |
| 4 | Docker-first testing | ✅ | Guard test is network-free. Manifest and prompt changes take effect in the container at the next `aria-api` restart. |
| 5 | aria_memories only writable path | ❌ | No write path added. `propose_improvement` creates a proposal row through the API, as today. |
| 6 | No soul modification | ❌ | `aria_mind/TOOLS.md` and `aria_mind/SKILLS.md` are not under `aria_mind/soul/`. |

## Dependencies

- None blocking.
- **S-104** edits other entries of `aria_skills/api_client/skill.json`; either order works.
- **S-106** and **S-108** also append one test each to `tests/unit/test_tool_contracts.py`; append, do not overwrite.
- **S-108** makes the remaining near-miss spellings (`list_artifacts`, `api_client::read_artifact`) resolve; it benefits from the names registered here but does not require them.

## Verification

Do **not** run `tests/test_engine_chat.py`, `tests/test_skills.py` or any test that uses the `api`/`web` fixtures from `tests/conftest.py`: they send POST/DELETE requests to the live API on `localhost:8000`. Every command below is network-free.

```bash
# 1. Manifest is valid and has the ten new tools
python3 -c "import json; t=[x['name'] for x in json.load(open('aria_skills/api_client/skill.json'))['tools']]; print(len(t), all(n in t for n in ['move_goal','get_goal_board','get_sprint_summary','graph_search','graph_traverse','find_skill_for_task','propose_improvement','get_proposals','get_proposal','read_artifact_by_path']))"
# EXPECTED: 54 True

# 2. Every new entry matches its handler signature, and the prompt guard passes
.venv/bin/python -m pytest tests/unit/test_tool_contracts.py -o addopts="" -q -p no:cacheprovider \
  -k "manifest_required or prompt_docs_advertise"
# EXPECTED: 2 passed (plus some deselected)

# 3. The legacy runner and the database skill are gone from the system-prompt files
grep -c "run_skill.py\|aria-database\." aria_mind/TOOLS.md aria_mind/SKILLS.md
# EXPECTED: aria_mind/TOOLS.md:0 and aria_mind/SKILLS.md:0

# 4. None of the new tools is consent-gated
.venv/bin/python -c "
from aria_engine.tool_registry import ToolRegistry as T
names=['move_goal','get_goal_board','get_sprint_summary','graph_search','graph_traverse','find_skill_for_task','propose_improvement','get_proposals','get_proposal','read_artifact_by_path']
print([n for n in names if T._is_high_impact('api_client__'+n)[0]])"
# EXPECTED: []
```

## Prompt for Agent

You are aligning what Aria's system prompt advertises with what the engine registers, in the repo at `/Users/najia/aria`. Do not restart containers, do not write to the database, do not commit.

**Read first**
- `aria_engine/tool_registry.py` lines 244-454 (how tools are registered) and 81-145 (`_is_high_impact`)
- `aria_skills/api_client/skill.json` lines 1-12 and 760-800
- `aria_skills/api_client/__init__.py` lines 396-440, 567-615, 685-705, 1666-1710, 1800-1816 (the ten handlers)
- `aria_mind/TOOLS.md` (whole file) and `aria_mind/SKILLS.md` lines 1-115, 146-190, 280-292
- `tests/unit/test_tool_contracts.py`

**Steps**
1. Apply the BEFORE → AFTER blocks in the Fix section exactly, in order. Blocks marked "delete" remove those lines entirely. If a BEFORE block does not match byte for byte, stop and report.
2. Append the test to `tests/unit/test_tool_contracts.py`.
3. Run Verification commands 1-4 and compare with EXPECTED.
4. Do not add further tools or rewrite other catalog rows; list anything else you notice in your report instead.

**Constraints that apply:** 1 (only existing `api_client` methods are exposed), 4 (network-free tests only), 6 (touch nothing under `aria_mind/soul/`).

`aria_engine/`, `aria_skills/`, `aria_mind/` and `src/api/` are bind-mounted read-only from this checkout into the running `aria-api` container, so saving a file changes what production will load at its next restart (markdown prompt files may be picked up sooner). Restarting `aria-api` is the owner's decision and is not part of this ticket.

**Done when** commands 1-4 match EXPECTED.

## Implementation status (2026-12-13 20:17 PST)

Owner policy applied: no new capability; nothing that runs shell, code outside the sandbox skill, or SQL is registered or advertised; cron jobs are operator-only; sandbox access unchanged.

### Applied

| File | Change |
|---|---|
| `aria_mind/TOOLS.md` | 16 exact blocks, −62 / +35 lines (233 → 206) |
| `aria_mind/SKILLS.md` | 29 exact blocks, −77 / +53 lines (305 → 281) |
| `aria_mind/AGENTS.md` | 5 blocks: `database` removed from the `skills:` lists of `aria`, `devops`, `analyst`, `memory`, `aria_talk`. Parsed with `agents_sync._parse_agents_md` logic before/after: no other field differs. |
| `aria_skills/schedule/skill.json` | **6 manifest entries removed, 0 added**: `create_job`, `delete_job`, `enable_job`, `disable_job`, `mark_job_run` (cron mutations, owner policy) and `get_job`. Checked against the handlers and routes first: the API has no `POST/PUT/DELETE /schedule…` and no `GET /schedule/{id}` (`src/api/routers/operations.py:586,611`), so all six could only fail; `get_job` answered "Job not found" for jobs that exist. Skill and `list_jobs` descriptions now say cron jobs are registered by the operator. Kept: `list_jobs`, `get_due_jobs`. |
| `aria_skills/schedule/SKILL.md` | One note: read-only, operator registers cron jobs, write a proposal. |
| `tests/unit/test_prompt_docs_registered_tools.py` | New (4 tests). Builds the registered set with `ToolRegistry().discover_from_manifests(aria_skills)` and fails if TOOLS.md, SKILLS.md or AGENTS.md advertise an unregistered tool (`aria-<skill>.<fn>` shorthand, `<skill>__<fn>`, catalog `Functions` cells) or a skill with no registered tool (skill columns, `skills: [...]` lists, `` `aria-<skill>` ``), or contain `run_skill.py` / `aria-database`. A fourth test feeds the parser a stale sample so the guard cannot pass vacuously. Kept in its own file because `test_tool_contracts.py` is being edited by S-106/S-108. |

Each prompt file was written with one atomic rename (X-2), all three in the same second, after the result had passed the guard in a scratch copy.

**Advertised-but-unregistered names in the three documents: 78 before (76 tools + skills `database`, `pytest`) → 0 after.** Argument check of the `aria-<skill>.<fn>({...})` examples against handler signatures: 5 guaranteed `TypeError` examples before, 0 of 88 after.

### How the ticket blocks were applied

- #2–#11, #13–#16: applied. #12: replaced per R2.
- Because Fix 1 is not applied, every AFTER line that named one of the ten unregistered `api_client` methods was changed to the registered tool that calls the same API route, or removed:
  - `move_goal` → `sprint_manager__sprint_move_goal` (`PATCH /goals/{id}/move`, argument `column`)
  - `get_sprint_summary` → `sprint_manager__sprint_status` (`GET /goals/sprint-summary`); `get_goal_board` → `sprint_manager__sprint_report`
  - `graph_search` → `unified_search__graph_search`; `graph_traverse` → `knowledge_graph__query` (same traverse route)
  - `find_skill_for_task` → `skill_guide__list` / `skill_guide__read`
  - `propose_improvement`, `get_proposals`, `get_proposal` → the Proposal Loop already in TOOLS.md Rule 3: `api_client__write_artifact` (category `plans`) + `api_client__create_activity`
- The remaining stale catalog rows and examples that the ticket left for a follow-up are fixed here (the guard requires it): `goals`, `health`, `ci_cd`, `performance`, `market_data`, `portfolio`, `llm`, `telegram`, `litellm`, `hourly_goals`, `working_memory`, `pipeline_skill`, and the `knowledge_graph`, `security_scan`, `llm`, `market_data`, `moltbook`, `health`, `pipeline_skill`, `working_memory` examples.
- SKILLS.md line 5 named a shell command (`python -m aria_mind --list-skills`); it now names `skill_guide__list` / `skill_guide__read`.

### Review changes incorporated

- REVIEW-1 R1: already in place (the API client refuses `..` segments); not part of this change.
- REVIEW-1 R2: schedule row lists only `list_jobs`, `get_due_jobs` and says cron jobs are registered by the operator. The row says "write a proposal (TOOLS.md Rule 3)" instead of naming `api_client__propose_improvement`, which is not registered.
- REVIEW-1 R3: SKILLS.md:65-66 deleted; SKILLS.md:258 and TOOLS.md:9 replaced with the review's text; guard covers AGENTS.md and asserts `aria-database` without the trailing dot. **SECURITY.md part not applied (protected file), see below.**
- REVIEW-2 change 1 (schedule row), 2 (AGENTS.md; SECURITY.md pending owner), 3 ("(DevSecOps agents only)" dropped: the `pytest_runner` and `sandbox` rows keep their original "Use For" text, so nothing is said about who may use the sandbox), 4 (next steps in the naming rule: data through `api_client`; code only through `sandbox` tools when they are in the supplied tool list, otherwise save the script and write a proposal), 5 (general guard test written; the list of 99 names is not attached).

### Deliberately not done

- **Fix 1** (register `move_goal`, `get_goal_board`, `get_sprint_summary`, `graph_search`, `graph_traverse`, `find_skill_for_task`, `propose_improvement`, `get_proposals`, `get_proposal`, `read_artifact_by_path`): `aria_skills/api_client/skill.json` belongs to another engineer tonight and the owner policy is no new capability. If it is applied later, the documents can name those tools again; the guard will accept them once registered.
- **`aria_mind/SECURITY.md` lines 319-330** (protected). Owner to replace the fenced `bash` block and the `run_skill.py` sentence below it with this one line:

  ```markdown
  Call `input_guard__analyze_input` (argument `text`); it returns `allowed` and `threat_level`.
  ```
- Other prompt sources outside this workstream still teach unregistered names: `GOALS.md:20-23,35-36,116-135` (`move_goal`, 10 times; it now contradicts TOOLS.md), `MEMORY.md:140` (`api_client__read_artifact_by_path`), `HEARTBEAT.md:9,19`, `ORCHESTRATION.md:176-182` and `cron_jobs.yaml:111,224,234` (`exec python3 skills/run_skill.py …`), `cron_jobs.yaml:17` (`api_client__post`).
- `aria_skills/api_client/skill.json` still registers `sync_jobs` (consent-gated), `create_task` and `trigger_schedule_tick`; not my file.
- The `"run": "python3 /app/skills/run_skill.py …"` key in 31 manifests is not read by any code and was left.
- No restart, no database access. `database` is probably still in `agent_state.skills` rows (auto-wire keeps existing entries); removing it needs the operator.

### Found, not fixed (other owners)

1. **`schedule__list_jobs` and `schedule__get_due_jobs` always report zero jobs.** `GET /schedule` returns statistics with no `jobs` key (`operations.py:586-608`), and the skill reads `api_data.get("jobs", [])` (`aria_skills/schedule/__init__.py:135,210`). Reproduced in-process with the route's response shape: `{'jobs': [], 'total': 0, 'enabled': 0}` for 21 jobs. "No jobs registered" is a plausible trigger for the cron-registration loop. The catalog row therefore names `api_client__get_jobs` (`GET /jobs`) as the authoritative list. Not verified against the live API (401 without a key; I did not read `.env`).
2. **The 25-skill cap drops different skills at each start.** `build_agent_skill_map` (`tool_registry.py`) trims a `set`, so for the AGENTS.md seed of `aria` two of the four layer-4 skills (`schedule`, `hourly_goals`, `performance`, `pipeline_skill`) are dropped depending on `PYTHONHASHSEED` (4 seeds, 4 different results), while the non-existent `database` kept a slot. Simulated from AGENTS.md, not from the database.

### Verification (host, network-free)

```bash
.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" tests/unit/test_prompt_docs_registered_tools.py tests/unit/test_tool_contracts.py
# 24 passed (4 new + 20 existing, including the manifest/handler contract)
.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" tests/unit tests/skills
# 998 passed
grep -c "run_skill.py\|aria-database" aria_mind/TOOLS.md aria_mind/SKILLS.md aria_mind/AGENTS.md
# 0 for each file
```

Not verified: anything inside a container (host Python is 3.14, containers 3.13); live tool calls; which skills each agent is granted in the database (for example whether `aria` has `sprint_manager` and `schedule`).

### Rollback

Reverse-apply the blocks; never `git checkout` / `restore` / `stash`. All blocks of S-105 and S-107 are recorded in `aria_souvenirs/aria_v3_131226/sprint/E12-S105-S107-applied.patch` (35 files; reverse application checked with `--dry-run`):

```bash
cd /Users/najia/aria
# S-105 only (prompt documents + schedule manifest)
git apply -R --include='aria_mind/*' --include='aria_skills/schedule/skill.json' aria_souvenirs/aria_v3_131226/sprint/E12-S105-S107-applied.patch
rm tests/unit/test_prompt_docs_registered_tools.py
# both tickets: patch -R -p1 < aria_souvenirs/aria_v3_131226/sprint/E12-S105-S107-applied.patch
```

`git apply -R` only edits the working files. Reversed prompt files are live again within 60 seconds; the manifest at the next container start.
