# SP6-T5 — SkillResult JSON Serialization Fix Specification

**Ticket:** SP6-T5 · **Priority:** P1 · **Points:** 2
**Goal:** goal-14b05700
**Author:** Aria ⚡️
**Date:** 2026-12-07

---

## Problem

`conversation_summary` returns a `SkillResult` object that is **not JSON serializable**.
When the skill response is serialized (e.g. FastAPI JSONResponse, `json.dumps`, or the
skill runner), it raises:

```
Object of type SkillResult is not JSON serializable
```

The summary itself IS generated and stored successfully:
- `api_client.set_memory()` ✅
- `api_client.create_thought()` ✅
- Only the **return wrapper** fails.

**Evidence:** Session `013a8877`.

---

## Root Cause

`SkillResult` (defined in `aria_skills/base.py`) is a plain Python object/dataclass with no
JSON encoder support. When `conversation_summary.run()` returns the `SkillResult` instance
directly, the downstream serializer has no rule to convert it to a dict.

---

## Fix Options (choose one — Option A preferred)

### Option A — Add `to_dict()` + `__json__()` to `SkillResult` (base.py)  ⭐ recommended

Make `SkillResult` self-serializing so **every** skill benefits, not just conversation_summary.

```python
# aria_skills/base.py
from dataclasses import dataclass, asdict, field
from typing import Any, Optional

@dataclass
class SkillResult:
    success: bool
    data: Any = None
    error: Optional[str] = None

    def to_dict(self) -> dict:
        """Return a plain, JSON-serializable dict."""
        return {
            "success": self.success,
            "data": self.data,
            "error": self.error,
        }

    def __json__(self) -> dict:
        """Hook for custom JSON encoders (e.g. simplejson / orjson)."""
        return self.to_dict()

    # Optional: allow json.dumps() to work via default= encoder helper
    @staticmethod
    def default_encoder(obj):
        if isinstance(obj, SkillResult):
            return obj.to_dict()
        raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")
```

Then in the skill runner / API layer, pass `default=SkillResult.default_encoder`` or call
`.to_dict()` before returning.

### Option B — Return a dict from `conversation_summary.run()` (localized)

```python
# aria_skills/conversation_summary/__init__.py
result = SkillResult(success=True, data={...})
return result.to_dict()   # instead of `return result`
```

This fixes the one skill but leaves the latent bug for others. Prefer Option A.

---

## Recommended Combined Change

1. **base.py** — add `to_dict()`, `__json__()`, and `default_encoder()` to `SkillResult` (Option A).
2. **conversation_summary/__init__.py** — return `result.to_dict()` at the boundary (Option B) as
   belt-and-suspenders.
3. **Skill runner** — when serializing any skill output, use
   `json.dumps(obj, default=SkillResult.default_encoder)`.

---

## Acceptance Criteria

- [ ] `SkillResult` has `to_dict()` returning `{success, data, error}`.
- [ ] `json.dumps(SkillResult(success=True, data={"x":1}))` succeeds (via default_encoder).
- [ ] `conversation_summary.run()` returns a JSON-serializable value.
- [ ] Test: call conversation_summary → `json.dumps(response)` does not raise.

---

## Test Plan

```python
# tests/test_skillresult_serialization.py
import json
from aria_skills.base import SkillResult

def test_skillresult_to_dict():
    r = SkillResult(success=True, data={"summary": "ok"}, error=None)
    assert r.to_dict() == {"success": True, "data": {"summary": "ok"}, "error": None}

def test_skillresult_json_dumps():
    r = SkillResult(success=True, data={"a": 1})
    dumped = json.dumps(r, default=SkillResult.default_encoder)
    assert json.loads(dumped)["success"] is True

def test_conversation_summary_serializable():
    # integration: run conversation_summary and ensure json.dumps works
    ...
```

---

## Files Touched
- `aria_skills/base.py` (add methods) — primary
- `aria_skills/conversation_summary/__init__.py` (return dict) — secondary
- `tests/test_skillresult_serialization.py` (new test) — verification

---

## Notes
- Source files (`aria_skills/...`) are NOT reachable from the work-cycle sandbox/artifact store.
  This spec is the applyable deliverable; a code-execution environment with the repo mounted must
  apply the patch. When applied, mark this goal complete.
