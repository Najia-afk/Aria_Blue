# S-106: Stop counting engine guardrail decisions as skill failures, and label them by cause
**Epic:** E12 - Recovery | **Priority:** P2 | **Points:** 3 | **Phase:** 1

Status: **APPLIED in the working tree on 2026-12-13 20:20 PST, with the required changes of both reviews. NOT COMMITTED, NOT RESTARTED.** `aria_engine/` and `src/api/` load at process start, so this goes live at the next restart of `aria-engine` / `aria-api` by anyone.

- **Applied:** Fix 1–10 plus Fix 11 (new, REVIEW-1 R1) in `aria_engine/chat_engine.py` (4 lines), `aria_engine/streaming.py` (4 lines) and `src/api/routers/skills.py` (15 lines); the test appended to `tests/unit/test_tool_contracts.py`; new `tests/unit/test_guardrail_telemetry.py` (3 tests).
- **REVIEW-1 R1 (incorporated):** the fallback label for a failure that reaches telemetry with no `error_type` is `"UnclassifiedToolError"` on both paths (Fix 7 and Fix 11). It is **not** in `GUARDRAIL_ERROR_TYPES`, so an unlabelled failure counts in `failures` and in `skill_error_rate`. `"ToolBlockedError"` is kept in the tuple for rows written before this ticket and is no longer written by the engine.
- **REVIEW-1 R2 (incorporated):** Fix 9 counts a row as a guardrail block only when `success == False` **and** the label is in the tuple.
- **REVIEW-1 X-3 (incorporated):** Rollback section added at the end.
- **REVIEW-2 change 1 (incorporated):** behavioural tests drive the real tool loop of `ChatEngine.send_message` and of `StreamManager._handle_message` and assert the label written for a capped call (`FailureCapExceeded`), a capability denial, a refused delegation, an unlabelled failure and a success; a third test runs the real `skill_stats` handler.
- **REVIEW-2 change 2 (owner):** land in the same restart as S-104. Both are in the working tree; the restart is the owner's.
- **REVIEW-2 change 3 (recommended, NOT applied):** rewording the cap and capability messages. Those lines are outside this workstream's ownership tonight; no message text was changed.
- **Not verified:** Verification 4 (needs a restart); `tests/test_engine_internals.py` was not run (top-level test files are off limits tonight); nothing was run inside a container (host venv is Python 3.14, containers run 3.13).

Baseline for the BEFORE blocks: HEAD `7267710` plus the working tree as read on 2026-12-13 19:30 PST. Line numbers were computed then. Other in-flight tickets were editing the same checkout during this review (`aria_engine/chat_engine.py`, `streaming.py`, `tool_registry.py`, `agent_pool.py`, `aria_skills/focus/`, `aria_skills/schedule/`, `aria_skills/unified_search/`, one line of `aria_skills/api_client/__init__.py`), so if a number has drifted, match the BEFORE block by its text (each block occurs exactly once in its file).

## Problem

**1,016 of the 4,441 recorded failures (23%) are not skill errors.** They are the engine deciding not to run a tool, written to `aria_data.skill_invocations` with `success=false`:

| error_type | rows | what actually happened |
|---|---:|---|
| `ConsentRequired` | 279 | consent gate at `aria_engine/tool_registry.py:806-827` refused a high-impact tool |
| `ToolBlockedError` | 737 | three different guards share this one label |

Evidence base: `aria_data.skill_invocations`, last 1,348 h (2026-10-18 → 2026-12-14 UTC), read-only SQL on 2026-12-13: 74,569 invocations, 4,441 failures, all but about 30 recorded with model `trinity`. The table stores only `error_type` (`src/api/db/models.py:840-853`); it has no message or argument column, so messages below come from the `aria-api` container log ("Tool execution failed" / "blocked" lines, which cover the whole window) and from Prometheus counters on `:8000/metrics` (which cover the 12 days since the API process started).

`ConsentRequired` by tool: `api_client__sync_jobs` 218 (219 calls, 0 ever succeeded), `api_client__create_task` 24, `api_client__delete_artifact` 19, `api_client__delete_memory` 8, `api_client__delete_goal` 7, `session_manager__cleanup_orphans` 2, `schedule__delete_job` 1. These are the gate working as configured (`ARIA_CONSENT_MODE` is unset in the container, so the default `enforced` applies, `aria_engine/tool_registry.py:75`), yet the stats API reports them as a 100% failure rate for those tools.

`ToolBlockedError` cannot be split from the table. The split below had to be recovered from container logs:

| guard | source | log lines |
|---|---|---:|
| per-tool failure cap | `aria_engine/chat_engine.py:627` | 688 (647 of them `api_client__read_artifact`) |
| capability denied (skill not in the agent's list) | `aria_engine/chat_engine.py:646` | 46 (`pytest_runner` 18, `database` 8, `sandbox` 9, …) |
| delegation disabled for the turn | `aria_engine/chat_engine.py:613` | remainder |

In addition, tool calls made through the streaming path lose their error type completely: the telemetry call at `aria_engine/streaming.py:1182` passes no `error_type`, so those failures are stored with `NULL`.

## Root Cause

- The three guard branches build a `ToolResult(success=False)` without an `error_type` (`aria_engine/chat_engine.py:620`, `:639`, `:656`), and the telemetry call substitutes one catch-all label: `error_type=(tool_result.error_type or "ToolBlockedError")` (`aria_engine/chat_engine.py:731`).
- `aria_engine/streaming.py` has the same three branches and its telemetry call omits `error_type`.
- `GET /skills/stats` counts every `success == False` row as a failure (`src/api/routers/skills.py:417`) and has no notion of a guardrail outcome.

This ticket only fixes labelling and reporting. It adds fields; it does not change `failures`, `error_rate`, any guard, or the consent policy.

Deliberately out of scope: the consent policy itself. In the deployed code a call that adds `consent: true` to its arguments passes the gate and then fails the signature check with `TypeError` (seen once, on `api_client__sync_jobs`). While this review ran, an uncommitted change by another ticket removed argument-supplied consent altogether (`aria_engine/tool_registry.py:808`). This ticket changes neither; in particular, do not make consent keys pass through to handlers.

## Fix

### 1. `aria_engine/chat_engine.py` — lines 620–624 — label the delegation guard

**BEFORE** — `aria_engine/chat_engine.py` lines 620–624
```python
                                    f"{delegation_blocked_reason}. Use direct tools and conclude."
                                )
                            }),
                            success=False,
                        )
```

**AFTER**
```python
                                    f"{delegation_blocked_reason}. Use direct tools and conclude."
                                )
                            }),
                            success=False,
                            error_type="DelegationBlocked",
                        )
```

### 2. `aria_engine/chat_engine.py` — lines 639–641 — label the per-tool failure cap

**BEFORE** — `aria_engine/chat_engine.py` lines 639–641
```python
                                "alternative approach or inform the user."
                            }),
                            success=False,
```

**AFTER**
```python
                                "alternative approach or inform the user."
                            }),
                            success=False,
                            error_type="FailureCapExceeded",
```

### 3. `aria_engine/chat_engine.py` — lines 656–658 — label the capability check

**BEFORE** — `aria_engine/chat_engine.py` lines 656–658
```python
                                    f"does not have access to skill '{skill_part}'"
                                }),
                                success=False,
```

**AFTER**
```python
                                    f"does not have access to skill '{skill_part}'"
                                }),
                                success=False,
                                error_type="CapabilityDenied",
```

### 4. `aria_engine/streaming.py` — lines 1076–1080 — same label on the streaming path

**BEFORE** — `aria_engine/streaming.py` lines 1076–1080
```python
                                        f"{delegation_blocked_reason}. Use direct tools and conclude."
                                    )
                                }),
                                success=False,
                            )
```

**AFTER**
```python
                                        f"{delegation_blocked_reason}. Use direct tools and conclude."
                                    )
                                }),
                                success=False,
                                error_type="DelegationBlocked",
                            )
```

### 5. `aria_engine/streaming.py` — lines 1093–1095 — same label on the streaming path

**BEFORE** — `aria_engine/streaming.py` lines 1093–1095
```python
                                    "use an alternative or inform the user."
                                }),
                                success=False,
```

**AFTER**
```python
                                    "use an alternative or inform the user."
                                }),
                                success=False,
                                error_type="FailureCapExceeded",
```

### 6. `aria_engine/streaming.py` — lines 1110–1112 — same label on the streaming path

**BEFORE** — `aria_engine/streaming.py` lines 1110–1112
```python
                                        f"does not have access to skill '{skill_part}'"
                                    }),
                                    success=False,
```

**AFTER**
```python
                                        f"does not have access to skill '{skill_part}'"
                                    }),
                                    success=False,
                                    error_type="CapabilityDenied",
```

### 7. `aria_engine/streaming.py` — line 1189 — streaming telemetry currently drops `error_type` entirely

**BEFORE** — `aria_engine/streaming.py` line 1189
```python
                            model_used=accumulator.model,
```

**AFTER** (REVIEW-1 R1: the fallback is `UnclassifiedToolError`, not the guardrail catch-all)
```python
                            error_type=(tool_result.error_type or "UnclassifiedToolError") if not tool_result.success else None,
                            model_used=accumulator.model,
```

### 8. `src/api/routers/skills.py` — line 33 — name the guardrail outcomes once

**BEFORE** — `src/api/routers/skills.py` line 33
```python
router = APIRouter(tags=["Skills"])
```

**AFTER**
```python
router = APIRouter(tags=["Skills"])

# Engine guardrail decisions (aria_engine/tool_registry.py, chat_engine.py,
# streaming.py). The tool was deliberately not run; this is not a skill error.
# "UnclassifiedToolError" (a failure that reached telemetry with no label) is
# deliberately absent: an unlabelled failure counts as a skill error.
GUARDRAIL_ERROR_TYPES = (
    "ConsentRequired",
    "CapabilityDenied",
    "FailureCapExceeded",
    "DelegationBlocked",
    "ToolBlockedError",  # legacy rows written before the three labels above existed
)
```

### 9. `src/api/routers/skills.py` — lines 417–418 — the `skill_stats` query (the only place these two lines are adjacent at this indentation)

**BEFORE** — `src/api/routers/skills.py` lines 417–418
```python
            func.sum(case((SkillInvocation.success == False, 1), else_=0)).label("failures"),
            func.sum(SkillInvocation.tokens_used).label("total_tokens"),
```

**AFTER**
```python
            func.sum(case((SkillInvocation.success == False, 1), else_=0)).label("failures"),
            func.sum(case(((SkillInvocation.success == False) & SkillInvocation.error_type.in_(GUARDRAIL_ERROR_TYPES), 1), else_=0)).label("guardrail_blocks"),
            func.sum(SkillInvocation.tokens_used).label("total_tokens"),
```

REVIEW-1 R2: the `success == False` term means a row is a guardrail block only if it is a recorded failure with a guardrail label; a label alone (for example one posted through `POST /skills/invocations`) is not enough. It compiles to `CASE WHEN (success = false AND error_type IN (...))`.

### 10. `src/api/routers/skills.py` — line 437 — additive fields; `failures` and `error_rate` keep their meaning

**BEFORE** — `src/api/routers/skills.py` line 437
```python
            "error_rate": round((row.failures or 0) / total, 3),
```

**AFTER**
```python
            "error_rate": round((row.failures or 0) / total, 3),
            "guardrail_blocks": row.guardrail_blocks or 0,
            "skill_error_rate": round(((row.failures or 0) - (row.guardrail_blocks or 0)) / total, 3),
```

### 11. `aria_engine/chat_engine.py` — line 731 — REVIEW-1 R1: an unlabelled failure is unclassified, not a guardrail block

**BEFORE** — `aria_engine/chat_engine.py` line 731 (line 734 once Fix 1–3 are in)
```python
                        error_type=(tool_result.error_type or "ToolBlockedError") if not tool_result.success else None,
```

**AFTER**
```python
                        error_type=(tool_result.error_type or "UnclassifiedToolError") if not tool_result.success else None,
```

### Labels after this ticket, and where each is counted

Every tool call writes one row to `aria_data.skill_invocations` through `log_skill_invocation` (`aria_engine/chat_engine.py:727-736`, `aria_engine/streaming.py:1185-1194`), blocked or not.

| `error_type` | Written by | `success` | Counted in |
|---|---|---|---|
| `ConsentRequired` | `aria_engine/tool_registry.py` consent gate | false | `failures`, `error_rate`, **`guardrail_blocks`**, dashboard `patterns[]` |
| `CapabilityDenied` | `chat_engine.py:661`, `streaming.py:1115` | false | same |
| `FailureCapExceeded` | `chat_engine.py:643`, `streaming.py:1097` | false | same |
| `DelegationBlocked` | `chat_engine.py:624`, `streaming.py:1080` | false | same |
| `ToolBlockedError` | nothing any more (rows before this ticket) | false | same (legacy) |
| `UnclassifiedToolError` | telemetry fallback, `chat_engine.py:734`, `streaming.py:1192` | false | `failures`, `error_rate`, **`skill_error_rate`**, dashboard `patterns[]`; never `guardrail_blocks` |
| `UnknownToolError`, `HandlerNotFoundError`, `SkillExecutionError`, `TimeoutError`, exception class names | `tool_registry.py` `execute()` | false | same as `UnclassifiedToolError` |
| `NULL` | any successful call | true | `successes` |

`failures = guardrail_blocks + skill errors` per skill in `GET /skills/stats` (`src/api/routers/skills.py:429-430, 449-452`), and `skill_error_rate = (failures - guardrail_blocks) / total`. The per-label counts are in `GET /skills/health/dashboard` → `patterns[]` (`skills.py:1534-1550`: failures with a non-null label, grouped by skill and label, two or more occurrences, top 20), which now also sees streaming failures because they are no longer stored with `NULL`.

### Test — append to `tests/unit/test_tool_contracts.py`

```python
def test_engine_guardrail_denials_carry_distinct_error_types():
    """E12-S106: guardrail denials must be distinguishable in skill telemetry."""
    root = Path(__file__).resolve().parents[2]
    stats = (root / "src" / "api" / "routers" / "skills.py").read_text(encoding="utf-8")
    for label in ("DelegationBlocked", "FailureCapExceeded", "CapabilityDenied"):
        assert f'"{label}"' in stats, label
        for engine_file in ("chat_engine.py", "streaming.py"):
            source = (root / "aria_engine" / engine_file).read_text(encoding="utf-8")
            assert source.count(f'error_type="{label}"') == 1, (engine_file, label)
    for engine_file in ("chat_engine.py", "streaming.py"):
        source = (root / "aria_engine" / engine_file).read_text(encoding="utf-8")
        # An unlabelled failure is unclassified, never a guardrail block.
        assert source.count('tool_result.error_type or "UnclassifiedToolError"') == 1, engine_file
        assert 'or "ToolBlockedError"' not in source, engine_file
    streaming = (root / "aria_engine" / "streaming.py").read_text(encoding="utf-8")
    call = streaming.split("safe_fire_and_forget(log_skill_invocation(", 1)[1].split("telemetry-stream-skill", 1)[0]
    assert "error_type=" in call
    assert '.label("guardrail_blocks")' in stats and '"skill_error_rate"' in stats
```

### Behavioural tests (REVIEW-2 change 1) — new file `tests/unit/test_guardrail_telemetry.py`

The test above only reads source text. The new file runs the real code with a scripted model, tool registry and database (no model, network or database; it sets a dummy `DATABASE_URL` before importing the ORM so that `src/api/config.py` does not copy `stacks/brain/.env` into the test process):

- `test_chat_engine_labels_each_guardrail_decision_in_telemetry` and `test_streaming_labels_each_guardrail_decision_in_telemetry`: one model turn makes eight tool calls. The telemetry written must be, in order, `CapabilityDenied` (skill outside the agent's list), `UnclassifiedToolError` ×3 (a tool that fails with no label), `FailureCapExceeded` (its fourth call), `SkillExecutionError` (a delegation that fails with "circuit open"), `DelegationBlocked` (the next delegation) and `None` with `success=True`. The three blocked calls must not reach `tools.execute`. Before this ticket the first row was `ToolBlockedError` on the chat path and `None` on the streaming path.
- `test_skill_stats_reports_guardrail_blocks_apart_from_skill_errors`: runs the real `skill_stats` handler on a scripted row (10 calls, 4 failures, 3 of them blocks) and expects `failures=4`, `error_rate=0.4`, `guardrail_blocks=3`, `skill_error_rate=0.1`; the compiled `guardrail_blocks` column must contain `success = false AND`, the four guardrail labels, and not `UnclassifiedToolError`.


## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Telemetry is still written by the engine through the ORM model `SkillInvocation`; the stats route stays in the API layer. No skill touched. |
| 2 | .env for secrets (zero in code) | ❌ | No secrets touched. |
| 3 | models.yaml single source of truth | ❌ | No model references. |
| 4 | Docker-first testing | ✅ | Tests are network-free and run on the host venv: one source check plus three behavioural tests that drive the real tool loops and the real stats handler with fakes. No container was started tonight (a test container caused a production out-of-memory kill). Confirmation on the live stack is a GET on `/api/skills/stats` after the next restart. |
| 5 | aria_memories only writable path | ❌ | No file writes. |
| 6 | No soul modification | ❌ | No soul files. |

## Dependencies

- **S-101** is editing `aria_engine/chat_engine.py` and `aria_engine/streaming.py` (system-prompt assembly, far from these blocks). Apply on top of whatever state those files are in; match by text.
- **S-108** changes one other line in each of the same two files (the `fn_name = …` assignment). Either order works.
- **S-105** and **S-108** also append tests to `tests/unit/test_tool_contracts.py`; append, do not overwrite.
- No migration: `error_type` is an existing `String(100)` column. Rows written before this ticket keep `ToolBlockedError`, which stays in `GUARDRAIL_ERROR_TYPES`.

## Verification

Do **not** run `tests/test_engine_chat.py`, `tests/test_skills.py` or any test that uses the `api`/`web` fixtures from `tests/conftest.py`: they send POST/DELETE requests to the live API on `localhost:8000`. Every command below is network-free.

```bash
# 1. Guard labels present exactly once per engine path, stats fields present
.venv/bin/python -m pytest tests/unit/test_tool_contracts.py -o addopts="" -q -p no:cacheprovider -k guardrail
# EXPECTED: 1 passed, 19 deselected   (run 2026-12-13 20:17 PST: as expected)

# 1b. Behaviour: both tool loops write the right label per call; stats arithmetic
.venv/bin/python -m pytest tests/unit/test_guardrail_telemetry.py -o addopts="" -q -p no:cacheprovider
# EXPECTED: 3 passed   (run: as expected; the two loop tests failed before the fix)

# 2. Files still parse (ast, so no .pyc is written into the bind-mounted tree)
.venv/bin/python -c "
import ast
for f in ('aria_engine/chat_engine.py', 'aria_engine/streaming.py', 'src/api/routers/skills.py'):
    ast.parse(open(f, encoding='utf-8').read(), f)
print('OK')"
# EXPECTED: OK   (run: as expected)
.venv/bin/python -m pytest tests/unit tests/skills tests/test_streaming_activity.py -o addopts="" -q -p no:cacheprovider
# EXPECTED: all pass   (run 2026-12-13 20:22 PST: 1004 passed. A run at 20:17 had 4 failures, all in
# tests/unit/test_prompt_docs_registered_tools.py, S-105's guard test, which was then still in flight.
# The total moves as other tickets add tests.)
.venv/bin/python -m pytest tests/test_engine_internals.py -o addopts="" -q -p no:cacheprovider
# EXPECTED: 33 passed   (NOT RUN tonight: top-level test files were off limits for this workstream)

# 3. REVIEW-1 R1: an unlabelled failure falls into UnclassifiedToolError on both paths,
#    and the engine no longer writes the legacy catch-all
grep -c 'tool_result.error_type or "UnclassifiedToolError"' aria_engine/chat_engine.py aria_engine/streaming.py
# EXPECTED: aria_engine/chat_engine.py:1 and aria_engine/streaming.py:1   (run: as expected)
grep -c 'or "ToolBlockedError"' aria_engine/chat_engine.py aria_engine/streaming.py
# EXPECTED: aria_engine/chat_engine.py:0 and aria_engine/streaming.py:0   (run: as expected)

# 4. After the owner restarts aria-api (read-only GET):
curl -s 'http://localhost:5050/api/skills/stats?hours=1348' \
  | python3 -c "import sys,json; s={r['skill_name']:r for r in json.load(sys.stdin)['stats']}; r=s['api_client']; print(r['guardrail_blocks'] > 0, r['skill_error_rate'] < r['error_rate'])"
# EXPECTED: True True
```

## Prompt for Agent

You are making engine guardrail denials distinguishable in skill telemetry, in the repo at `/Users/najia/aria`. Do not restart containers, do not write to the database, do not commit.

**Read first**
- `aria_engine/chat_engine.py` lines 610-734 (tool dispatch and telemetry)
- `aria_engine/streaming.py` lines 1057-1192 (same on the streaming path)
- `aria_engine/tool_registry.py` lines 44-52 (`ToolResult`) and 81-145 (consent classification; read only)
- `src/api/routers/skills.py` lines 30-36 and 388-440
- `tests/unit/test_tool_contracts.py`

**Steps**
1. Apply the eleven BEFORE → AFTER blocks in the Fix section exactly. Both engine files are being edited by another ticket: locate each block by its text, and stop and report if a block does not match byte for byte.
2. Append the test to `tests/unit/test_tool_contracts.py` (after the tests already there) and add `tests/unit/test_guardrail_telemetry.py` as described under "Behavioural tests".
3. Run Verification commands 1-3 and compare with EXPECTED.
4. Change nothing in `_is_high_impact`, the consent gate, the cap value or the capability check.

**Constraints that apply:** 1 (telemetry stays engine → ORM, reporting stays in the API), 4 (network-free tests only).

`aria_engine/`, `aria_skills/`, `aria_mind/` and `src/api/` are bind-mounted read-only from this checkout into the running `aria-api` container, so saving a file changes what production will load at its next restart (markdown prompt files may be picked up sooner). Restarting `aria-api` is the owner's decision and is not part of this ticket.

**Done when** commands 1-3 match EXPECTED. Command 4 is for the owner after a restart.

## Rollback

`chat_engine.py`, `streaming.py` and `tests/unit/test_tool_contracts.py` carry other tickets' uncommitted work. **Never use `git checkout`, `git restore` or `git stash` on them.** Rollback is reverse-applying this ticket's blocks:

1. `aria_engine/chat_engine.py`: delete the three added lines `error_type="DelegationBlocked",`, `error_type="FailureCapExceeded",`, `error_type="CapabilityDenied",` (Fix 1–3) and change `"UnclassifiedToolError"` back to `"ToolBlockedError"` in the telemetry line (Fix 11).
2. `aria_engine/streaming.py`: delete the same three label lines (Fix 4–6) and the whole `error_type=(tool_result.error_type or "UnclassifiedToolError") if not tool_result.success else None,` line (Fix 7).
3. `src/api/routers/skills.py`: delete the `GUARDRAIL_ERROR_TYPES` block with its comment (Fix 8), the `.label("guardrail_blocks")` line (Fix 9) and the `"guardrail_blocks"` / `"skill_error_rate"` lines (Fix 10). Remove Fix 9 and Fix 10 together: Fix 10 reads the column Fix 9 selects.
4. Delete `test_engine_guardrail_denials_carry_distinct_error_types` from `tests/unit/test_tool_contracts.py` and delete the file `tests/unit/test_guardrail_telemetry.py`.

Each step leaves its file importable. No data rollback is needed: rows written with the new labels stay valid strings in an existing column, and a rolled-back stats route simply stops reporting the two extra fields.
