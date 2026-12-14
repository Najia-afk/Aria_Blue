# S-108: Resolve unambiguous near-miss tool names before the engine's checks
**Epic:** E12 - Recovery | **Priority:** P2 | **Points:** 3 | **Phase:** 1

Status: **DRAFT — nothing in this ticket has been applied.** Baseline: HEAD `7267710` plus the working tree as read on 2026-12-13 19:30 PST. Line numbers were computed then. Other in-flight tickets were editing the same checkout during this review (`aria_engine/chat_engine.py`, `streaming.py`, `tool_registry.py`, `agent_pool.py`, `aria_skills/focus/`, `aria_skills/schedule/`, `aria_skills/unified_search/`, one line of `aria_skills/api_client/__init__.py`), so if a number has drifted, match the BEFORE block by its text (each block occurs exactly once in its file).

## Problem

`list_artifacts` failed **66 of 66 calls**, every one with `UnknownToolError`. It is not a skill: the model (agent `aria`, model `trinity`) emitted the bare function name instead of `api_client__list_artifacts`, which itself succeeded 9,400 of 9,408 times in the same window. The same class includes `api_client::read_artifact` (1), and three hyphenated calls (`api-client__move_goal`, `api-client__database_fetch_all`, `api-client__unified_search`) that were refused by the capability check because `api-client` is not a skill name.

Evidence base: `aria_data.skill_invocations`, last 1,348 h (2026-10-18 → 2026-12-14 UTC), read-only SQL on 2026-12-13: 74,569 invocations, 4,441 failures, all but about 30 recorded with model `trinity`. The table stores only `error_type` (`src/api/db/models.py:840-853`); it has no message or argument column, so messages below come from the `aria-api` container log ("Tool execution failed" / "blocked" lines, which cover the whole window) and from Prometheus counters on `:8000/metrics` (which cover the 12 days since the API process started).

## Root Cause

- Lookup is exact: `tool = self._tools.get(function_name)` (`aria_engine/tool_registry.py:737`). The only normalisation is collapsing a doubled prefix (`skill__skill__fn`), and only for names that already contain `__` (`aria_engine/tool_registry.py:738-746`). A bare or differently separated name goes straight to `UnknownToolError` (`aria_engine/tool_registry.py:757`).
- The reply does include `difflib` suggestions, but each new session starts without that correction, so the miss recurs.
- The prompts invite these spellings: `aria_mind/SKILLS.md:3` gives the syntax as `aria-<skill>.<function>(...)`, and `aria_mind/HEARTBEAT.md:72` refers to bare `read_artifact` / `list_artifacts`.

Why the resolver must run in the callers and not inside `execute()`: the capability check derives the skill from the name (`skill_part = fn_name.split("__")[0] if "__" in fn_name else ""`, `aria_engine/chat_engine.py:645`) and skips enforcement when there is no skill part. Resolving a bare name later, inside `execute()`, would let an agent reach a tool outside its skill list. Resolving first means the failure cap, the capability check, the consent gate and telemetry all see the real name.

Replaying the 618 `UnknownToolError` names against the patched registry: **67 resolve** (`list_artifacts` 66, `api_client::read_artifact` 1). Ambiguous bare names (`create_goal` exists in two skills, `search` in two) and names with no registered target (`exec`, `shell`, `aria-database.execute`) are returned unchanged and still fail as today.

## Fix

### 1. `aria_engine/tool_registry.py` — line 713 — add the resolver directly above `execute`

**BEFORE** — `aria_engine/tool_registry.py` line 713
```python
    async def execute(
```

**AFTER**
```python
    def canonical_name(self, function_name: str) -> str:
        """Map a near-miss tool name from the LLM onto the one registered tool it means.

        Handles separator/prefix variants ("api_client::read_artifact",
        "aria-api-client.move_goal", "api-client__move_goal") and bare function
        names ("list_artifacts"). Returns the input unchanged unless exactly one
        registered tool matches, so callers can canonicalise before capability
        and consent checks without widening access.
        """
        if not isinstance(function_name, str) or function_name in self._tools:
            return function_name

        candidate = function_name.strip().replace("::", "__").replace(".", "__")
        if "__" in candidate:
            skill, remainder = candidate.split("__", 1)
            skill = skill.replace("-", "_")
            for prefix in (skill, skill.removeprefix("aria_")):
                if f"{prefix}__{remainder}" in self._tools:
                    return f"{prefix}__{remainder}"
            return function_name

        matches = [name for name in self._tools if name.split("__", 1)[-1] == candidate]
        return matches[0] if len(matches) == 1 else function_name

    async def execute(
```

### 2. `aria_engine/chat_engine.py` — line 611 — canonicalise before the failure-cap, capability and consent checks

**BEFORE** — `aria_engine/chat_engine.py` line 611
```python
                    fn_name = tc["function"]["name"]
```

**AFTER**
```python
                    fn_name = self.tools.canonical_name(tc["function"]["name"])
```

### 3. `aria_engine/streaming.py` — line 1058 — same change on the streaming path

**BEFORE** — `aria_engine/streaming.py` line 1058
```python
                        fn_name = tc["function"]["name"]
```

**AFTER**
```python
                        fn_name = self.tools.canonical_name(tc["function"]["name"])
```

### Test — append to `tests/unit/test_tool_contracts.py`

```python
def test_canonical_name_resolves_only_unambiguous_near_misses():
    """E12-S108: bare and separator-variant names map to one registered tool."""
    registry = ToolRegistry()
    registry.discover_from_manifests(Path(__file__).resolve().parents[2] / "aria_skills")

    assert registry.canonical_name("list_artifacts") == "api_client__list_artifacts"
    assert registry.canonical_name("api_client::read_artifact") == "api_client__read_artifact"
    assert registry.canonical_name("aria-api-client.get_goals") == "api_client__get_goals"
    assert registry.canonical_name("api-client__get_goals") == "api_client__get_goals"
    assert registry.canonical_name("api_client__get_goals") == "api_client__get_goals"
    # Ambiguous or unknown names are left alone and still fail as UnknownToolError.
    assert registry.canonical_name("create_goal") == "create_goal"
    assert registry.canonical_name("exec") == "exec"
    assert registry.canonical_name("aria-database.execute") == "aria-database.execute"
```


## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ❌ | Engine-only change; no skill, API or DB access added. |
| 2 | .env for secrets (zero in code) | ❌ | No secrets touched. |
| 3 | models.yaml single source of truth | ❌ | No model references. |
| 4 | Docker-first testing | ✅ | Test is network-free and uses the real manifests. |
| 5 | aria_memories only writable path | ❌ | No file writes. |
| 6 | No soul modification | ❌ | No soul files. |

## Dependencies

- **S-101** is editing `aria_engine/chat_engine.py` and `aria_engine/streaming.py`; **S-106** edits other lines of the same two files. Match by text; either order works.
- **S-105** and **S-106** also append tests to `tests/unit/test_tool_contracts.py`; append, do not overwrite.
- Works without **S-105**, but `api-client__move_goal` only resolves once S-105 registers `move_goal`.

## Verification

Do **not** run `tests/test_engine_chat.py`, `tests/test_skills.py` or any test that uses the `api`/`web` fixtures from `tests/conftest.py`: they send POST/DELETE requests to the live API on `localhost:8000`. Every command below is network-free.

```bash
# 1. Resolver behaviour against the real manifests
.venv/bin/python -m pytest tests/unit/test_tool_contracts.py -o addopts="" -q -p no:cacheprovider -k canonical_name
# EXPECTED: 1 passed (plus some deselected)

# 2. Existing unknown-tool and double-prefix behaviour is unchanged
.venv/bin/python -m pytest tests/unit/test_tool_contracts.py -o addopts="" -q -p no:cacheprovider -k "unknown_tool or double_prefix"
# EXPECTED: 2 passed (plus some deselected)

# 3. Both dispatch paths canonicalise before any check
grep -n 'fn_name = self.tools.canonical_name(tc\["function"\]\["name"\])' aria_engine/chat_engine.py aria_engine/streaming.py | wc -l
# EXPECTED: 2
.venv/bin/python -m py_compile aria_engine/tool_registry.py aria_engine/chat_engine.py aria_engine/streaming.py && echo OK
# EXPECTED: OK

# 4. Engine internals unaffected
.venv/bin/python -m pytest tests/test_engine_internals.py -o addopts="" -q -p no:cacheprovider
# EXPECTED: 33 passed
```

## Prompt for Agent

You are adding a safe tool-name resolver to the Aria engine in the repo at `/Users/najia/aria`. Do not restart containers, do not commit.

**Read first**
- `aria_engine/tool_registry.py` lines 239-292 (`_qualified_name`, registration) and 713-759 (`execute` up to the unknown-tool return)
- `aria_engine/chat_engine.py` lines 610-658 (dispatch, failure cap, capability check)
- `aria_engine/streaming.py` lines 1057-1118 (same on the streaming path)
- `tests/unit/test_tool_contracts.py`

**Steps**
1. Apply the three BEFORE → AFTER blocks in the Fix section exactly. Both engine files are being edited by other tickets: locate each block by its text, and stop and report if a block does not match byte for byte.
2. Append the test to `tests/unit/test_tool_contracts.py`.
3. Run Verification commands 1-4 and compare with EXPECTED.
4. Do not resolve names inside `execute()` and do not loosen the "exactly one match" rule: either would let a call bypass the per-agent capability check.

**Constraints that apply:** 4 (network-free tests only).

`aria_engine/`, `aria_skills/`, `aria_mind/` and `src/api/` are bind-mounted read-only from this checkout into the running `aria-api` container, so saving a file changes what production will load at its next restart (markdown prompt files may be picked up sooner). Restarting `aria-api` is the owner's decision and is not part of this ticket.

**Done when** commands 1-4 match EXPECTED.
