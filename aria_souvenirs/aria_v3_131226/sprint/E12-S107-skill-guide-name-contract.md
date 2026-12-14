# S-107: Let skill_guide read the names that skill_guide lists
**Epic:** E12 - Recovery | **Priority:** P2 | **Points:** 2 | **Phase:** 1

Status: **APPLIED 2026-12-13 20:09–20:17 PST, with the three REVIEW-2 changes and the REVIEW-1 note. Not restarted, not committed.** Details and rollback: see "Implementation status" at the end of this file.

Original baseline: HEAD `7267710` plus the working tree as read on 2026-12-13 19:30 PST. Line numbers were computed then. Other in-flight tickets were editing the same checkout during this review (`aria_engine/chat_engine.py`, `streaming.py`, `tool_registry.py`, `agent_pool.py`, `aria_skills/focus/`, `aria_skills/schedule/`, `aria_skills/unified_search/`, one line of `aria_skills/api_client/__init__.py`), so if a number has drifted, match the BEFORE block by its text (each block occurs exactly once in its file).

## Problem

`skill_guide` failed **198 of 616 calls (32%)**: `skill_guide__read` 175 × `SkillExecutionError`, 14 × `ToolBlockedError` (the per-tool failure cap after three misses), 1 × `TypeError`; `skill_guide__list` 8 × `TypeError` (`limit`, `query`, `skill_name` arguments it does not take).

Evidence base: `aria_data.skill_invocations`, last 1,348 h (2026-10-18 → 2026-12-14 UTC), read-only SQL on 2026-12-13: 74,569 invocations, 4,441 failures, all but about 30 recorded with model `trinity`. The table stores only `error_type` (`src/api/db/models.py:840-853`); it has no message or argument column, so messages below come from the `aria-api` container log ("Tool execution failed" / "blocked" lines, which cover the whole window) and from Prometheus counters on `:8000/metrics` (which cover the 12 days since the API process started).

Reproduced locally against the unmodified source (pure filesystem, no network): `skill_guide__list` returns 44 skills; passing each returned `name` to `skill_guide__read` succeeds for **0 of 44**. `skill_guide__read("api_client")` succeeds; `skill_guide__read("aria-api-client")` returns `Invalid skill name: 'aria-api-client'`.

## Root Cause

- `skill_guide__list` reports `"name": manifest.get("name", skill_dir.name)` (`aria_skills/skill_guide/__init__.py:88`). Every manifest name has the form `aria-<skill-with-hyphens>` (for example `aria-api-client`); none equals its directory name.
- `skill_guide__read` keeps only alphanumerics and `_`, and rejects the input if that changed it (`aria_skills/skill_guide/__init__.py:39-44`). A hyphen therefore always fails.
- The prompts use the hyphenated form throughout (`aria_mind/SKILLS.md`, `aria_mind/TOOLS.md`: `aria-api-client`, `aria-working-memory`, …), and the tool description asks for a "Snake_case skill directory name" that `skill_guide__list` never returns (`aria_skills/skill_guide/skill.json:19`).

All 44 skill directories contain a `SKILL.md`, so "no documentation" is not a cause.

Not determined: how many of the 175 were hyphenated names versus names of skills that do not exist (`database`, `exec`, …). Telemetry keeps no arguments. The second group will still fail after this ticket, correctly.

## Fix

### 1. `aria_skills/skill_guide/__init__.py` — lines 39–45 — normalise before sanitising; path-traversal protection is unchanged

**BEFORE** — `aria_skills/skill_guide/__init__.py` lines 39–45
```python
        # Sanitise: only allow simple snake_case names (no path traversal)
        safe = "".join(c for c in skill_name if c.isalnum() or c == "_")
        if safe != skill_name or not safe:
            return SkillResult(
                success=False,
                data={"error": f"Invalid skill name: {skill_name!r}"},
            )
```

**AFTER**
```python
        # Accept manifest-style names ("aria-api-client") as well as directory
        # names ("api_client"): skill_guide__list and the prompts use the former.
        normalized = skill_name.strip().lower().replace("-", "_")
        # Sanitise: only allow simple snake_case names (no path traversal)
        safe = "".join(c for c in normalized if c.isalnum() or c == "_")
        if safe != normalized or not safe:
            return SkillResult(
                success=False,
                data={"error": f"Invalid skill name: {skill_name!r}"},
            )
        if safe.startswith("aria_") and not (_SKILLS_ROOT / safe).is_dir():
            safe = safe[len("aria_"):]
```

### 2. `aria_skills/skill_guide/__init__.py` — line 88 — return the directory name that skill_guide__read expects

**BEFORE** — `aria_skills/skill_guide/__init__.py` line 88
```python
                "name": manifest.get("name", skill_dir.name),
```

**AFTER**
```python
                "skill_name": skill_dir.name,
                "name": manifest.get("name", skill_dir.name),
```

### 3. `aria_skills/skill_guide/skill.json` — line 19 — tell the model which field to pass

**BEFORE** — `aria_skills/skill_guide/skill.json` line 19
```json
            "description": "Snake_case skill directory name (e.g. 'sandbox', 'research', 'market_data')"
```

**AFTER**
```json
            "description": "Skill directory name, i.e. the `skill_name` field returned by skill_guide__list (e.g. 'sandbox', 'api_client'). The manifest form 'aria-api-client' is also accepted."
```

### Tests — create `tests/skills/test_skill_guide.py`

```python
"""E12-S107 — skill_guide__list output must be readable by skill_guide__read."""
import pytest

from aria_skills.base import SkillConfig
from aria_skills.skill_guide import SkillGuideSkill


@pytest.fixture
def guide():
    return SkillGuideSkill(SkillConfig(name="skill_guide"))


@pytest.mark.asyncio
async def test_every_listed_skill_can_be_read_by_either_name(guide):
    listed = (await guide.skill_guide__list()).data["skills"]
    assert listed
    for entry in listed:
        for key in ("skill_name", "name"):
            result = await guide.skill_guide__read(entry[key])
            assert result.success, f"{key}={entry[key]!r}: {result.data}"
            assert result.data["skill"] == entry["skill_name"]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["../base", "api_client/../../etc", "", "no_such_skill"])
async def test_invalid_or_unknown_names_are_still_rejected(guide, bad):
    result = await guide.skill_guide__read(bad)
    assert not result.success
```


## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ❌ | The skill reads `SKILL.md` files from its own package directory; no DB or API involved, unchanged. |
| 2 | .env for secrets (zero in code) | ❌ | No secrets touched. |
| 3 | models.yaml single source of truth | ❌ | No model references. |
| 4 | Docker-first testing | ✅ | Tests are filesystem-only. |
| 5 | aria_memories only writable path | ❌ | Read-only skill. |
| 6 | No soul modification | ❌ | No soul files. |

## Dependencies

None. Independent of every other E12 ticket.

## Verification

```bash
# 1. Every listed skill is readable by either name; traversal and unknown names still rejected
.venv/bin/python -m pytest tests/skills/test_skill_guide.py -o addopts="" -q -p no:cacheprovider
# EXPECTED: 5 passed

# 2. Manifest still valid and still matches the handlers
.venv/bin/python -m pytest tests/unit/test_tool_contracts.py -o addopts="" -q -p no:cacheprovider -k manifest_required
# EXPECTED: 1 passed (plus some deselected)

# 3. Direct check
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -c "
import asyncio
from aria_skills.base import SkillConfig
from aria_skills.skill_guide import SkillGuideSkill
s=SkillGuideSkill(SkillConfig(name='skill_guide'))
print(asyncio.run(s.skill_guide__read('aria-api-client')).success, asyncio.run(s.skill_guide__read('../base')).success)"
# EXPECTED: True False
```

## Prompt for Agent

You are fixing the name contract of the `skill_guide` skill in the repo at `/Users/najia/aria`. Do not restart containers, do not commit.

**Read first**
- `aria_skills/skill_guide/__init__.py` (whole file, 98 lines)
- `aria_skills/skill_guide/skill.json` (whole file)

**Steps**
1. Apply the three BEFORE → AFTER blocks in the Fix section exactly. Stop and report if a block does not match byte for byte.
2. Create `tests/skills/test_skill_guide.py` with the content given.
3. Run Verification commands 1-3 and compare with EXPECTED.

**Constraints that apply:** 4 (filesystem-only tests). Keep the sanitiser: names containing `/`, `.` or anything other than letters, digits, `_` and `-` must still be rejected.

`aria_engine/`, `aria_skills/`, `aria_mind/` and `src/api/` are bind-mounted read-only from this checkout into the running `aria-api` container, so saving a file changes what production will load at its next restart (markdown prompt files may be picked up sooner). Restarting `aria-api` is the owner's decision and is not part of this ticket.

**Done when** commands 1-3 match EXPECTED.

## Implementation status (2026-12-13 20:17 PST)

### Applied

| File | Change |
|---|---|
| `aria_skills/skill_guide/__init__.py` | Fix 1 and Fix 2 as written, plus: REVIEW-1 note (`"aria-"` is rejected: the prefix strip happens before the empty-name check); REVIEW-2 change 1 (`skill_guide__read` returns `tools`, the names the engine registers from that skill's `skill.json`, and `tools_note`, both before `content`); REVIEW-2 change 3 (both error messages end with "Call skill_guide__list and pass a `skill_name` value."). −5 / +33 lines. |
| `aria_skills/skill_guide/skill.json` | Fix 3, and the two tool descriptions mention `skill_name` and `tools`. 3 lines. |
| `aria_skills/skill_guide/SKILL.md` | Parameter row and return value updated. |
| 28 × `aria_skills/*/SKILL.md` | REVIEW-2 change 2, done here: every `run_skill.py` invocation example rewritten by a script, line for line (183 example lines + 2 comment labels; 147 fence tags `bash` → `tool`). No prose changed. `run_skill` no longer occurs in any SKILL.md. |
| `tests/skills/test_skill_guide.py` | New (8 tests): every listed skill reads back by `skill_name` and by `name`; `tools` equals the `ToolRegistry` names for every skill; `../base`, `api_client/../../etc`, `./api_client`, `""`, `aria-`, `no_such_skill` are rejected with the next step. All 8 fail on the old code. |

How the 183 example lines were rewritten (`exec python3 /app/skills/run_skill.py <skill> <fn> '<args>'`):

| Case | Lines | Result |
|---|---:|---|
| Function is registered | 114 | `<skill>__<fn>(<args>)`. Every emitted call is validated against the manifest schema; 16 examples had argument names the handler rejects and were corrected from the schema (for example `type` → `entity_type`, `symbol` → `coin_id`, `molty_name` → `agent_name`). |
| Placeholder (`<function>`, `<tool>`) | 19 | `<skill>__<function>(<json_args>)` |
| Function is not registered | 50 | a comment line: `# (no registered tool "<skill>__<fn>" - callable names are in` `tools` `returned by skill_guide__read)` |

The 50 unregistered examples are in `goals` (5), `health` (1), `hourly_goals` (3), `knowledge_graph` (3), `litellm` (5), `market_data` (4), `moltbook` (3), `performance` (3), `portfolio` (6), `pytest_runner` (3), `research` (5), `schedule` (7), `security_scan` (2). Their section headings and descriptions still describe functions that do not exist; rewriting that prose was out of scope. The `tools` list returned with every guide is the authoritative answer.

### Deliberately not done

- `aria_skills/focus/` (fixed earlier tonight) and `aria_skills/api_client/skill.json` were not touched.
- No prose rewrite of the SKILL.md files; the stale sections listed above need a follow-up ticket or deletion.
- `aria_mind/SECURITY.md:319-330` teaches the same runner; protected, replacement text is in the S-105 ticket.

### Verification (host, network-free)

```bash
.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" tests/skills/test_skill_guide.py
# 8 passed
.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" tests/unit tests/skills
# 998 passed
grep -l "run_skill" aria_skills/*/SKILL.md | wc -l
# 0
```

Not verified: behaviour inside the container. The running process keeps the old `skill_guide` module if it has already imported it; SKILL.md files are read at call time, so the rewritten guides are live now. The manifest description loads at the next container start.

### Rollback

Reverse-apply the blocks; never `git checkout` / `restore` / `stash`:

```bash
cd /Users/najia/aria
git apply -R --include='aria_skills/skill_guide/*' --include='aria_skills/*/SKILL.md' aria_souvenirs/aria_v3_131226/sprint/E12-S105-S107-applied.patch
rm tests/skills/test_skill_guide.py
```

(`aria_skills/schedule/SKILL.md` is in this set; it also carries the S-105 operator note.)
