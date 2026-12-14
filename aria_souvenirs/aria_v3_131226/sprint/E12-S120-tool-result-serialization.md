# S-120: `conversation_summary__summarize_session` must return a serializable result, and one unencodable value must not cost the whole tool result
**Epic:** E12 - Recovery | **Priority:** P1 | **Points:** 2 | **Phase:** 1

Status: **APPLIED in the working tree on 2026-12-13 20:20 PST. NOT COMMITTED, NOT RESTARTED.** `aria_engine/tool_registry.py` loads at process start, so Fix 2–3 go live at the next restart of `aria-engine` / `aria-api` by anyone. Skill modules are imported lazily (`aria_engine/tool_registry.py`, `_lazy_import_handler`), so Fix 1 is loaded by the next process start, or earlier if the running process has not imported `conversation_summary` yet. Whether the running containers already use it was not checked.

- **Applied:** Fix 1 in `aria_skills/conversation_summary/__init__.py` (6 lines), Fix 2–3 in `aria_engine/tool_registry.py` (18 lines added, 3 changed); two tests appended to `tests/skills/test_conversation_summary.py`, one parametrised test (3 cases) appended to `tests/unit/test_tool_contracts.py`.
- **Not verified:** the result on the live stack (no live API call, no restart); how many of the 4,441 recorded failures this defect accounts for (no database access tonight; before the fix these rows were stored with `error_type = 'TypeError'` under `conversation_summary`); nothing was run inside a container (host venv is Python 3.14, containers run 3.13); other skills were not audited for the same nesting.

Baseline for the BEFORE blocks: HEAD `7267710` plus the working tree as read on 2026-12-13 20:00 PST, before this ticket. `aria_engine/tool_registry.py` and `tests/unit/test_tool_contracts.py` carry other tickets' uncommitted work (the consent gate change, the consent and `api_client` path tests), so match each BEFORE block by its text; each occurs exactly once in its file.

## Problem

`conversation_summary__summarize_session` fails on every call that reaches the API, with

```
Object of type SkillResult is not JSON serializable
```

- Aria reported it on 2026-12-07 (`aria_souvenirs/aria_v3_131226/aria_files/bugs/SP6-T5_skillresult_serialization_fix.md:12-25`, session `013a8877`). She could not read the source, so her patch targets a `conversation_summary.run()` that does not exist and adds `to_dict()` to `SkillResult`; neither is used here (see Root Cause).
- The work review reproduced it and located it (`ARIA-WORK-REVIEW-2026-12-13.md:123-131`, defect 3; "What Aria needs from us" item 7). REVIEW-2 lists it as blocker G7, "not in any ticket or in the working tree".
- **The work is done before the call fails.** The skill calls `POST /memories/summarize-session`, which stores an episodic memory and one memory per decision and commits (`src/api/routers/memories.py:547-677`). Only the tool result is lost. The model is told the tool failed, so a retry stores the summary again.
- **The same method reports success when the API call failed.** `api_client.summarize_session` returns `SkillResult.fail(...)` on an HTTP error (`aria_skills/api_client/__init__.py:1628-1629`); the skill wrapped that in `SkillResult(success=True, ...)` (`aria_skills/conversation_summary/__init__.py:147-150` before this ticket).
- **The engine loses the whole result for one bad value.** `ToolRegistry.execute` encoded tool results with a bare `json.dumps` (`aria_engine/tool_registry.py:849, 859, 861` before this ticket). Any value JSON cannot represent anywhere in `data` (a nested `SkillResult`, a `datetime`, a tuple-keyed dict) raised inside the `try`, and the handler at the end of `execute` replaced the result with `{"error": "<the encoder's message>"}` and `error_type = "TypeError"` (now `aria_engine/tool_registry.py:914-924`). A skill that had returned `success=False` with its own error message was reported as a `TypeError` instead.

## Root Cause

Verified in the current code on 2026-12-13 20:00 PST; the line numbers the work review gave (`:146-149`, `:866-875`) had drifted by a few lines, the cause had not.

1. `AriaAPIClient.summarize_session` returns a `SkillResult`, not the response body: `return SkillResult.ok(resp.json())` (`aria_skills/api_client/__init__.py:1621-1629`).
2. `ConversationSummarySkill.summarize_session` put that object inside its own `data`: `result = await self._api.summarize_session(hours_back=hours_back)` followed by `data={"result": result, "info": ...}` and a hard-coded `success=True` (`aria_skills/conversation_summary/__init__.py:146-150` before this ticket).
3. `SkillResult` is a dataclass with a `timestamp: datetime` field and no `to_dict` (`aria_skills/base.py:96-113`), so `ToolRegistry.execute` takes the `elif hasattr(result, "data")` branch, builds `{"success": ..., "data": result.data}` and called `json.dumps(payload)` with no `default` (`aria_engine/tool_registry.py:859` before this ticket). `json.dumps` raises `TypeError: Object of type SkillResult is not JSON serializable`.
4. That `TypeError` is caught by the `except Exception as e:` at the end of `execute`, which returns `ToolResult(content=json.dumps({"error": str(e)}), success=False, error_type=type(e).__name__)`.
5. The unit tests did not catch it because their fake API returns a plain dict where the real client returns a `SkillResult` (`tests/skills/test_conversation_summary.py:29-35`).

Why Aria's Option A (`to_dict()` on `SkillResult`, `aria_skills/base.py`) is not the fix: the nested object would still be inside `data`, and adding `to_dict` to `SkillResult` would move **every** tool result onto the first branch of the encoder (`if hasattr(result, "to_dict")`, `aria_engine/tool_registry.py:866`), changing the shape of all tool results. `aria_skills/base.py` is not touched.

`summarize_topic` in the same file is not affected: it already unwraps the `SkillResult` it receives (`aria_skills/conversation_summary/__init__.py:185-188`).

## Fix

### 1. `aria_skills/conversation_summary/__init__.py` — lines 146–147 — fix at the cause: unwrap the `api_client` result and propagate its failure

**BEFORE** — `aria_skills/conversation_summary/__init__.py` lines 146–147
```python
            result = await self._api.summarize_session(hours_back=hours_back)
            return SkillResult(
```

**AFTER**
```python
            result = await self._api.summarize_session(hours_back=hours_back)
            # api_client returns a SkillResult. Nested in data it is not JSON
            # serializable, and its failure would be reported as a success.
            if isinstance(result, SkillResult):
                if not result.success:
                    raise RuntimeError(result.error or "summarize-session request failed")
                result = result.data
            return SkillResult(
```

The `raise` lands in the method's existing `except Exception as exc:` (four lines below), which already logs the error and returns `SkillResult(success=False, data={"error": str(exc)}, error=f"Summarization failed: {exc}")`. The `isinstance` check keeps a plain dict working, which is what the existing tests pass in.

### 2. `aria_engine/tool_registry.py` — lines 50–51 — one encoder for tool results that cannot raise on a value

**BEFORE** — `aria_engine/tool_registry.py` lines 50–51 (the end of `class ToolResult`)
```python
    duration_ms: int = 0
    error_type: str | None = None
```

**AFTER**
```python
    duration_ms: int = 0
    error_type: str | None = None


def _encode_tool_payload(payload: Any) -> str:
    """JSON-encode a tool result; a value JSON cannot represent becomes its string form."""
    try:
        return json.dumps(payload, default=str)
    except (TypeError, ValueError):
        # Unsupported dict keys or a circular reference: default= is not consulted.
        if not isinstance(payload, dict):
            return json.dumps(str(payload))
        safe: dict[str, Any] = {}
        for key, value in payload.items():
            try:
                json.dumps(value, default=str)
            except (TypeError, ValueError):
                value = str(value)
            safe[str(key)] = value
        return json.dumps(safe, default=str)
```

- For every payload that encoded before, the output is byte-identical: `default` is only called for a value `json.dumps` cannot encode.
- A value it cannot encode (nested `SkillResult`, `datetime`, `UUID`, `Decimal`, `set`, …) becomes `str(value)` in place; the rest of the result is untouched.
- `json.dumps` never calls `default` for dict **keys** or for circular references. In that case the top-level envelope is kept (`success`, `error`, …) and only the top-level value that cannot be encoded (normally `data`) is replaced by its string form.

### 3. `aria_engine/tool_registry.py` — lines 848–861 — use it at the three places a tool result is encoded

**BEFORE** — `aria_engine/tool_registry.py` lines 848–849
```python
            if hasattr(result, "to_dict"):
                content = json.dumps(result.to_dict())
```

**AFTER**
```python
            if hasattr(result, "to_dict"):
                content = _encode_tool_payload(result.to_dict())
```

**BEFORE** — `aria_engine/tool_registry.py` lines 858–861
```python
                    payload["error"] = str(error_msg)
                content = json.dumps(payload)
            elif isinstance(result, (dict, list)):
                content = json.dumps(result)
```

**AFTER**
```python
                    payload["error"] = str(error_msg)
                content = _encode_tool_payload(payload)
            elif isinstance(result, (dict, list)):
                content = _encode_tool_payload(result)
```

Nothing else in `execute` changes: success is still taken from the skill's own `success`, and `error_type` is still `None` or `SkillExecutionError`. The `json.dumps` calls that build the engine's own error objects (unknown tool, consent, timeout, exception) are left as they are; they only contain strings.

What the model receives for `conversation_summary__summarize_session` after the fix:

```
{"success": true, "data": {"result": {"summary": "...", "decisions": [...], "stored": true, "ids": [...]}, "info": "Session summarized (24h window)"}}
```

and when the API call fails:

```
{"success": false, "data": {"error": "Failed to summarize session: ..."}, "error": "Summarization failed: Failed to summarize session: ..."}
```

### Tests — append to `tests/skills/test_conversation_summary.py`

```python
# ---------------------------------------------------------------------------
# Tests — E12-S120: api_client returns a SkillResult, not a plain dict
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_summarize_session_result_survives_tool_encoding():
    """The production path: api_client SkillResult -> skill -> ToolRegistry JSON."""
    from aria_engine.tool_registry import ToolRegistry

    skill, mock_api, _ = await _make_skill()
    mock_api.summarize_session.return_value = SkillResult.ok({"summary": "Worked on CI tests"})
    registry = ToolRegistry()
    registry.register_tool(
        "conversation_summary__summarize_session", "summarize", {}, skill.summarize_session,
    )

    tool_result = await registry.execute(
        "call", "conversation_summary__summarize_session", {"hours_back": 12},
    )

    assert tool_result.success and tool_result.error_type is None
    assert json.loads(tool_result.content)["data"]["result"] == {"summary": "Worked on CI tests"}


@pytest.mark.asyncio
async def test_summarize_session_reports_failure_of_the_api_call():
    """A failed api_client result must not be reported as a successful summary."""
    skill, mock_api, _ = await _make_skill()
    mock_api.summarize_session.return_value = SkillResult.fail("Failed to summarize session: 500")

    result = await skill.summarize_session()

    assert result.success is False
    assert "Failed to summarize session: 500" in (result.error or "")
    json.dumps(result.data)
```

### Test — append to `tests/unit/test_tool_contracts.py` (after the tests already there)

```python
@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["nested_skill_result", "datetime_in_failed_result", "non_string_key"])
async def test_non_json_value_in_tool_result_is_rendered_readably_not_lost(case):
    """E12-S120: one unencodable value must not replace the whole tool result with a TypeError."""
    import json
    from datetime import datetime, timezone

    outcome, readable = {
        "nested_skill_result": (
            SkillResult.ok({"result": SkillResult.ok({"summary": "done"}), "info": "kept"}),
            "'summary': 'done'",
        ),
        "datetime_in_failed_result": (
            SkillResult(
                success=False,
                data={"at": datetime(2026, 12, 13, tzinfo=timezone.utc), "info": "kept"},
                error="upstream failed",
            ),
            "2026-12-13",
        ),
        # json.dumps never consults default= for dict keys.
        "non_string_key": (SkillResult.ok({("a", 1): "kept"}), "('a', 1)"),
    }[case]
    registry = ToolRegistry()

    async def handler():
        return outcome

    registry.register_tool("test__handler", "test", {}, handler)
    result = await registry.execute("call", "test__handler", {})

    assert result.success is outcome.success
    assert result.error_type == (None if outcome.success else "SkillExecutionError")
    payload = json.loads(result.content)
    assert payload["success"] is outcome.success
    assert payload.get("error") == outcome.error
    assert readable in str(payload["data"]) and "kept" in str(payload["data"])
```

Fail-before / pass-after, as observed on 2026-12-13:

| Test | Before | After |
|---|---|---|
| `test_non_json_value_…[nested_skill_result]`, `[datetime_in_failed_result]`, `[non_string_key]` | failed: `success=False`, `error_type='TypeError'` | pass with Fix 2–3 |
| `test_summarize_session_result_survives_tool_encoding` | failed (with Fix 2–3 only: `data.result` was the string form of the nested `SkillResult`) | pass with Fix 1 |
| `test_summarize_session_reports_failure_of_the_api_call` | failed: `success` was `True` | pass with Fix 1 |

## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | The skill still reaches the API only through `api_client` (`self._api.summarize_session`); no SQLAlchemy, no skill-to-skill call, no new HTTP client. The encoder is engine code that formats what a skill returned. |
| 2 | .env for secrets (zero in code) | ❌ | No secrets or environment variables touched. Note for reviewers: a value that used to raise is now rendered with `str()`, so a skill that put an object with a secret in its `repr` into `data` would now show it to the model; no such skill is known. |
| 3 | models.yaml single source of truth | ❌ | No model references. |
| 4 | Docker-first testing | ✅ | Tests are network-free and run on the host venv; fakes stand in for the API client. No container was started tonight (a test container caused a production out-of-memory kill). Confirmation on the live stack needs a restart, which is the owner's decision. |
| 5 | aria_memories only writable path | ❌ | No file writes. |
| 6 | No soul modification | ❌ | No soul files; `aria_skills/base.py` and `aria_mind/` are not touched. |

## Dependencies

- None blocking.
- **S-106** (same restart recommended): before this ticket the failure was recorded in `aria_data.skill_invocations` as `error_type = 'TypeError'` for `conversation_summary`; after it, the call is a success, or `SkillExecutionError` when the API call really fails. S-106 does not change either label.
- **Consent change in `aria_engine/tool_registry.py`** (uncommitted, another ticket): untouched; it is a different region of `execute`. Roll back by reverse-applying, never with git (below).
- **S-105 / S-108** also append to `tests/unit/test_tool_contracts.py`; append, do not overwrite.
- Follow-up, not in this ticket: audit the other skills for a `SkillResult` (or other non-JSON value) placed inside `data`. With Fix 2–3 such a result is now readable instead of lost, but it should be unwrapped at its cause the way Fix 1 does.

## Verification

Do **not** run `tests/test_engine_chat.py`, `tests/test_skills.py` or any test that uses the `api`/`web` fixtures from `tests/conftest.py`: they send requests to the live API. Every command below is network-free.

```bash
# 1. The new tests and the existing summarize_session tests
.venv/bin/python -m pytest tests/skills/test_conversation_summary.py tests/unit/test_tool_contracts.py \
  -o addopts="" -q -p no:cacheprovider -k "summarize_session or non_json"
# EXPECTED: 8 passed, 24 deselected   (run 2026-12-13 20:17 PST: as expected)

# 2. The production shape end to end: api_client SkillResult -> skill -> ToolRegistry
#    (ARIA_API_URL points the skill's fire-and-forget activity log at a closed local port)
ARIA_API_URL=http://127.0.0.1:9 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -c "
import asyncio, logging
logging.disable(logging.CRITICAL)
from aria_engine.tool_registry import ToolRegistry
from aria_skills.base import SkillConfig, SkillResult
from aria_skills.conversation_summary import ConversationSummarySkill
class Api:
    def __init__(self, result): self.result = result
    async def summarize_session(self, hours_back=24): return self.result
async def call(result):
    skill = ConversationSummarySkill(SkillConfig(name='conversation_summary'))
    skill._api = Api(result)
    registry = ToolRegistry()
    registry.register_tool('conversation_summary__summarize_session', 'summarize', {}, skill.summarize_session)
    out = await registry.execute('call', 'conversation_summary__summarize_session', {})
    print(out.success, out.error_type, out.content)
asyncio.run(call(SkillResult.ok({'summary': 'ok'})))
asyncio.run(call(SkillResult.fail('Failed to summarize session: 500')))"
# EXPECTED (two lines):
# True None {"success": true, "data": {"result": {"summary": "ok"}, "info": "Session summarized (24h window)"}}
# False SkillExecutionError {"success": false, "data": {"error": "Failed to summarize session: 500"}, "error": "Summarization failed: Failed to summarize session: 500"}

# 3. Every tool-result encode goes through the helper; the skill unwraps
grep -c '_encode_tool_payload(' aria_engine/tool_registry.py
# EXPECTED: 4   (the definition and three call sites)
grep -c 'content = json.dumps(' aria_engine/tool_registry.py
# EXPECTED: 0
grep -c 'isinstance(result, SkillResult)' aria_skills/conversation_summary/__init__.py
# EXPECTED: 1

# 4. Nothing else moved
.venv/bin/python -m pytest tests/unit tests/skills tests/test_streaming_activity.py -o addopts="" -q -p no:cacheprovider
# EXPECTED: all pass   (run 2026-12-13 20:22 PST: 1004 passed. A run at 20:17 had 4 failures, all in
# tests/unit/test_prompt_docs_registered_tools.py, S-105's guard test, which was then still in flight.
# The total moves as other tickets add tests.)

# 5. After the owner restarts aria-engine and aria-api: ask Aria to call
#    conversation_summary__summarize_session once and read the tool result in the chat UI.
# EXPECTED: a result with "success": true and a "result" object that has "summary"; no "not JSON serializable".
```

## Prompt for Agent

You are fixing a tool result that cannot be serialized, in the repo at `/Users/najia/aria`. This checkout is bind-mounted into the production containers. Do not restart, stop, start, build or run any container, do not touch the database, do not call the live API, do not commit.

**Read first**
- `aria_skills/conversation_summary/__init__.py` lines 131-160 (`summarize_session`) and 172-190 (how `summarize_topic` unwraps)
- `aria_skills/api_client/__init__.py` lines 1621-1629 (`summarize_session` returns a `SkillResult`; read only, another ticket owns this file)
- `aria_skills/base.py` lines 96-113 (`SkillResult`; read only)
- `aria_engine/tool_registry.py` lines 44-52 (`ToolResult`) and the `# Format result` block plus the two `except` blocks at the end of `execute`
- `tests/skills/test_conversation_summary.py` lines 29-78 and `tests/unit/test_tool_contracts.py`

**Steps**
1. Apply Fix 1, then Fix 2, then Fix 3, exactly as written. Fix 2 must be saved before Fix 3 so the file is importable after every save. `tool_registry.py` carries another ticket's uncommitted change: locate each block by its text and stop and report if a block does not match byte for byte.
2. Append the two tests to `tests/skills/test_conversation_summary.py` and the parametrised test to the end of `tests/unit/test_tool_contracts.py`.
3. Run Verification commands 1-4 and compare with EXPECTED.
4. Do not add `to_dict` to `SkillResult`, do not edit `aria_skills/base.py` or `aria_skills/api_client/`, and do not change the `except` blocks or the consent gate in `execute`.

**Constraints that apply:** 1 (the skill keeps going through `api_client`), 4 (network-free tests on the host only).

**Done when** commands 1-4 match EXPECTED. Command 5 is for the owner after a restart.

## Rollback

`aria_engine/tool_registry.py` and `tests/unit/test_tool_contracts.py` carry other tickets' uncommitted work. **Never use `git checkout`, `git restore` or `git stash` on them.** Rollback is reverse-applying this ticket's blocks, in this order so that every save leaves the file importable:

1. `aria_engine/tool_registry.py`, Fix 3: change the three `_encode_tool_payload(` call sites back to `json.dumps(`.
2. `aria_engine/tool_registry.py`, Fix 2: delete the `_encode_tool_payload` function (the 18 lines after `error_type: str | None = None` in `class ToolResult`).
3. `aria_skills/conversation_summary/__init__.py`, Fix 1: delete the six added lines (the two comment lines and the `if isinstance(result, SkillResult):` block). This brings the serialization failure back if step 1–2 were also done.
4. Delete `test_non_json_value_in_tool_result_is_rendered_readably_not_lost` from `tests/unit/test_tool_contracts.py`, and the section "Tests — E12-S120" with its two tests from `tests/skills/test_conversation_summary.py`.

Fix 1 and Fix 2–3 are independent: either can be rolled back alone. With only Fix 2–3 in place, `summarize_session` returns a readable string form of the nested result instead of an error; with only Fix 1, it returns the proper object and the engine keeps its old behaviour for other skills.
