# S-144: Memory writes that contain the word "test" are dropped and reported as stored
**Epic:** E13 — Sprint 12 | **Priority:** P0 | **Points:** 2 | **Phase:** 1
**Status:** Ready, not implemented (written 2026-12-18; revised the same day after the council review and rule 0)

## What this changes for Aria
- `api_client__set_memory`, the semantic write, `knowledge_graph__add_entity` / `add_relation` and the goal tools store a text that mentions tests ("test", "dry run", `abc123` ...). Today such a write is dropped and reported as stored; council seat 1 counted 15 of 194 `set_memory` results in four days, on `last_cycle_summary`, `active_goal_reference` and goal summaries.
- No call of hers starts failing: a refusal now needs an explicit marker that none of her tools can send. If a write is ever refused, the tool result says so and why.
- No tool, argument, job text or mind file changes. One-time fact for the wave's change notice (S-277): stale state pointers before this deploy had this cause.

Baseline: HEAD `a5456c1`, working tree of 2026-12-18; every line number was read from it. If a number has drifted, match the BEFORE text.

## Problem
A key-value, semantic or knowledge-graph write whose text matches a noise filter is not stored, the API answers HTTP 200, and the caller reports success.

- Routes and the lines that answer 200: `POST /memories` (`src/api/routers/memories.py:229-230`), `POST /memories/semantic` (`:409-410`), `POST /knowledge-graph/entities` (`src/api/routers/knowledge.py:361-362`), `POST /knowledge-graph/relations` (`:387-388`). Body: `{"stored": False, "skipped": True, "reason": "test_or_noise_payload"}` (`"created": False` for the graph). The filter reads key, value and category; or content, summary, source and metadata; or name, type and properties.
- What matches: `_contains_noise_name` (`src/api/routers/memories.py:78-85`) is true for any of 20 substrings (`:54-75`: `abc123`, `x: 1`, `pytest`, `post 42`, ...), for `test-` or `test_` anywhere (`:82`), and for the standalone word (`:85`, `\btest\b`). The knowledge graph has its own copy, `_is_test_kg_payload` (`src/api/routers/knowledge.py:24-58`): 23 substrings, the same `test-` / `test_` rule, and the word "test" between spaces.
- Who reports success: `set_memory`, `create_entity`, `create_relation`, `store_memory_semantic` return `SkillResult.ok(resp.json())` for any 2xx (`aria_skills/api_client/__init__.py:274`, `:538`, `:564`, `:1530`). The registered tool `knowledge_graph__add_entity` goes through the generic client and returns ok for the same body (`aria_skills/knowledge_graph/__init__.py:71-78`). Brain consolidation counts `result.success` as stored (`aria_mind/memory.py:356-370`, `:376-388`).
- Evidence (Review 1 finding 1, Review 2 finding 5; first two figures re-measured 2026-12-18 with the read-only wrapper): rows containing the standalone word "test": `aria_data.memories` (filtered) 0 of 241; `aria_data.working_memory` (no filter) 73 of 346. Review 1: 0 of 3,369 semantic rows written through the API since October, against 8.7% (`seed_thoughts`) and 32% (`seed_archived_sessions`) on paths that bypass the filter.
- The goal routes carry the same silent refusal on text: `_is_noisy_goal_payload` (`src/api/routers/goals.py:26-61`, 17 substrings such as `update test`, `dry run`, `patchable`, `abc123`) answers 200 `{"created": False, "skipped": True, "reason": "test_or_patch_noise"}` at `:160-161` (create), `:483-484` (update) and `:596-601` (hourly goal). Council seat 1 found 0 of 263 goal results refused in four days.
- The number of lost writes cannot be measured from the tables: a refused write leaves no row and no log line.

## Root Cause
1. **The filter exists to keep integration fixtures out of production, and it matches on content.** Commit `1a9402e` (2026-02-14, "Harden named noise filters for goals memories and knowledge"), one day after `ee7efb8` and `fbcd38b`. Its markers are literals of the suite that ran against the live API that week: at `1a9402e^`, `tests/test_live_endpoints.py:161` posts `{"key": "lookup-<id>", "value": {"x": 1}}` and `:347` posts `{"name": "pytest-entity", "type": "test"}`. The `\btest\b` fallback turned a list of fixture names into an English word. The goal markers have the same origin: at `ee7efb8^` the suite posts goals titled `Patchable`, `Live test goal`, `Fetch Test` and `Update Test`.
2. **The refusal is a 200 with a flag.** One caller reads it: `aria_skills/x/__init__.py:199`.
3. **The filter no longer does its job.** Today's suite sends text that does not match, and no marker: `tests/test_memories.py:14` (`user-preference-{uid}`), `:97` (`"source": "integration-suite"`), `tests/test_knowledge.py:14`, `tests/test_validation.py:104` (`invalid_fk`); its client sets no header (`tests/conftest.py:78-87`). Its rows are in production: 7 semantic rows with source `integration-suite` (2026-03-07 to 03-14), 10 relations typed `invalid_fk` (2026-02-24 to 03-10), all written after the filter existed. The only barrier left is the API key (`src/api/main.py:640-644`), which the fixture does not send; whether a key is set on the live container was not checked (that needs reading the environment).

## Fix
Design: refuse only on an explicit marker, never on text, with one helper for the memory, graph and goal routes (the goal routes are fixed here because it is the same helper). Markers: the header `X-Aria-Test` (the suite sends it on every request after this ticket) and the reserved `source` values already listed at `memories.py:130`. A refusal is HTTP 422 with a reason. `api_client` turns a 2xx body that says "not stored" into a failure.

### 1. `src/api/deps.py` — the marker check, shared by both routers
**BEFORE** — `src/api/deps.py` lines 7–8
```python
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
```
**AFTER**
```python
from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
```
**APPEND** — `src/api/deps.py`
```python


def refuse_test_write(request: Request, source: str | None = None) -> None:
    """S-144: answer 422 when a write is explicitly marked as a test. Text is never inspected.

    The marker can only cause a refusal, never a grant: no code may read X-Aria-Test to allow
    something, to skip a check or to pick another code path. This function returns None or raises.
    """
    if request.headers.get("X-Aria-Test", "").strip().lower() in {"1", "true", "yes"}:
        marker = "header X-Aria-Test"
    elif (source or "").strip().lower() in {"pytest", "test", "test_runner", "sandbox_test"}:
        marker = f"source '{source}'"
    else:
        return
    raise HTTPException(422, f"Write refused, nothing was stored: the request is marked as a test ({marker}).")
```

### 2. One-line edits (each row is the exact BEFORE and AFTER of one line; indentation unchanged)
| File:line | BEFORE | AFTER |
|---|---|---|
| `src/api/routers/memories.py`:17 | `from fastapi import APIRouter, Depends, HTTPException, Query` | `from fastapi import APIRouter, Depends, HTTPException, Query, Request` |
| `src/api/routers/memories.py`:22 | `from deps import get_db` | `from deps import get_db, refuse_test_write` |
| `src/api/routers/memories.py`:224 | `body: CreateMemory, db: AsyncSession = Depends(get_db)` | `body: CreateMemory, request: Request, db: AsyncSession = Depends(get_db)` |
| `src/api/routers/memories.py`:229 | `if _is_noise_memory_payload(key=key, value=str(value), metadata={"category": category}):` | `refuse_test_write(request)` |
| `src/api/routers/memories.py`:230 | `return {"stored": False, "skipped": True, "reason": "test_or_noise_payload"}` | *(line removed)* |
| `src/api/routers/memories.py`:398 | `body: CreateSemanticMemory,` | `body: CreateSemanticMemory, request: Request,` |
| `src/api/routers/memories.py`:409 | `if _is_noise_memory_payload(content=content, summary=summary, source=source, metadata=metadata):` | `refuse_test_write(request, source=source)` |
| `src/api/routers/memories.py`:410 | `return {"stored": False, "skipped": True, "reason": "test_or_noise_payload"}` | *(line removed)* |
| `src/api/routers/knowledge.py`:18 | `from deps import get_db` | `from deps import get_db, refuse_test_write` |
| `src/api/routers/knowledge.py`:360 | `async def create_knowledge_entity(body: EntityCreate, db: AsyncSession = Depends(get_db)):` | `async def create_knowledge_entity(body: EntityCreate, request: Request, db: AsyncSession = Depends(get_db)):` |
| `src/api/routers/knowledge.py`:361 | `if _is_test_kg_payload(body.name, body.type, json_lib.dumps(body.properties or {}, default=str)):` | `refuse_test_write(request)` |
| `src/api/routers/knowledge.py`:362 | `return {"created": False, "skipped": True, "reason": "test_or_noise_payload"}` | *(line removed)* |
| `src/api/routers/knowledge.py`:386 | `async def create_knowledge_relation(body: RelationCreate, db: AsyncSession = Depends(get_db)):` | `async def create_knowledge_relation(body: RelationCreate, request: Request, db: AsyncSession = Depends(get_db)):` |
| `src/api/routers/knowledge.py`:387 | `if _is_test_kg_payload(body.relation_type, json_lib.dumps(body.properties or {}, default=str)):` | `refuse_test_write(request)` |
| `src/api/routers/knowledge.py`:388 | `return {"created": False, "skipped": True, "reason": "test_or_noise_payload"}` | *(line removed)* |
| `src/api/routers/goals.py`:18 | `from deps import get_db` | `from deps import get_db, refuse_test_write` |
| `src/api/routers/goals.py`:154 | `async def create_goal(body: CreateGoal, db: AsyncSession = Depends(get_db)):` | `async def create_goal(body: CreateGoal, request: Request, db: AsyncSession = Depends(get_db)):` |
| `src/api/routers/goals.py`:160 | `if _is_noisy_goal_payload(goal_id, title, description):` | `refuse_test_write(request)` |
| `src/api/routers/goals.py`:161 | `return {"created": False, "skipped": True, "reason": "test_or_patch_noise"}` | *(line removed)* |
| `src/api/routers/goals.py`:483 | `if _is_noisy_goal_payload(goal_id, next_title, next_description):` | `refuse_test_write(request)` |
| `src/api/routers/goals.py`:484 | `return {"updated": False, "skipped": True, "reason": "test_or_patch_noise"}` | *(line removed)* |
| `src/api/routers/goals.py`:595 | `async def create_hourly_goal(body: CreateHourlyGoal, db: AsyncSession = Depends(get_db)):` | `async def create_hourly_goal(body: CreateHourlyGoal, request: Request, db: AsyncSession = Depends(get_db)):` |
| `src/api/routers/goals.py`:596 | `if _is_noisy_goal_payload(` | `refuse_test_write(request)` |
| `aria_skills/api_client/__init__.py`:274 | `return SkillResult.ok(resp.json())` | `return self._stored_or_fail("set memory", resp.json())` |
| `aria_skills/api_client/__init__.py`:276 | `return SkillResult.fail(f"Failed to set memory: {e}")` | `return SkillResult.fail(self._artifact_error("set memory", e))` |
| `aria_skills/api_client/__init__.py`:343 | `return SkillResult.ok(resp.json())` | `return self._stored_or_fail("create goal", resp.json())` |
| `aria_skills/api_client/__init__.py`:345 | `return SkillResult.fail(f"Failed to create goal: {e}")` | `return SkillResult.fail(self._artifact_error("create goal", e))` |
| `aria_skills/api_client/__init__.py`:385 | `return SkillResult.ok(resp.json())` | `return self._stored_or_fail("update goal", resp.json())` |
| `aria_skills/api_client/__init__.py`:538 | `return SkillResult.ok(resp.json())` | `return self._stored_or_fail("create entity", resp.json())` |
| `aria_skills/api_client/__init__.py`:540 | `return SkillResult.fail(f"Failed to create entity: {e}")` | `return SkillResult.fail(self._artifact_error("create entity", e))` |
| `aria_skills/api_client/__init__.py`:564 | `return SkillResult.ok(resp.json())` | `return self._stored_or_fail("create relation", resp.json())` |
| `aria_skills/api_client/__init__.py`:566 | `return SkillResult.fail(f"Failed to create relation: {e}")` | `return SkillResult.fail(self._artifact_error("create relation", e))` |
| `aria_skills/api_client/__init__.py`:1530 | `return SkillResult.ok(resp.json())` | `return self._stored_or_fail("store semantic memory", resp.json())` |
| `aria_skills/api_client/__init__.py`:1532 | `return SkillResult.fail(f"Failed to store semantic memory: {e}")` | `return SkillResult.fail(self._artifact_error("store semantic memory", e))` |
| `tests/conftest.py`:85 | `transport=_RetryTransport(),` | `transport=_RetryTransport(), headers={"X-Aria-Test": "1"}, event_hooks={"response": [_skip_when_refused_as_test]},` |
| `tests/integration/conftest.py`:55 | `with httpx.Client(base_url=base_url, timeout=TIMEOUT) as c:` | `with httpx.Client(base_url=base_url, timeout=TIMEOUT, headers={"X-Aria-Test": "1"}) as c:` |
| `tests/integration/audit_post_routes.py`:50 | `async with httpx.AsyncClient(base_url=BASE, timeout=60) as client:` | `async with httpx.AsyncClient(base_url=BASE, timeout=60, headers={"X-Aria-Test": "1"}) as client:` |

`_artifact_error` already exists (`aria_skills/api_client/__init__.py:1836`); it puts the API's `detail` into the error text, which `str(httpx.HTTPStatusError)` leaves out.

### 3. Deletions
- **DELETE** — `src/api/routers/memories.py` lines 103–135: the whole function, from `def _is_noise_memory_payload(` to its last `    return False` (line 133), and the two blank lines after it. No caller is left.
- **DELETE** — `src/api/routers/knowledge.py` lines 24–60: the whole function, from `def _is_test_kg_payload(*values: str) -> bool:` to `    return " test " in f" {text_blob} "` (line 58), and the two blank lines after it. No caller is left.
- **DELETE** — `src/api/routers/goals.py` lines 26–63: the whole function, from `def _is_noisy_goal_payload(` to its last `    return False` (line 61), and the two blank lines after it. No caller is left. `update_goal` already takes `request` (`goals.py:477`).
- **DELETE** — `src/api/routers/goals.py` lines 597–601: the three arguments, the closing `):` and the `return {...}` of the old check in `create_hourly_goal`. Line 596 now holds the whole check.
- **DELETE** — `tests/test_noise_filters.py` lines 9–38: `class TestGoalsNoiseFilter:` and `class TestMemoriesNoiseFilter:` with the blank lines after them. They assert the 200 `skipped` answer, which no longer exists.
- `_contains_noise_name` stays: `_is_noise_activity_for_summary` (`memories.py:88-100`) uses it to pick activities for a session summary. That is a read-side choice, not a dropped write.

### 4. `aria_skills/api_client/__init__.py` — helper used by the six client methods
**BEFORE** — `aria_skills/api_client/__init__.py` line 251
```python
    async def get_memory(self, key: str) -> SkillResult:
```
**AFTER**
```python
    @staticmethod
    def _stored_or_fail(action: str, data: Any) -> SkillResult:
        """S-144: a 2xx body that says the write was not kept is a failure."""
        if isinstance(data, dict) and (data.get("skipped") is True or data.get("stored") is False or data.get("created") is False):
            return SkillResult.fail(f"Failed to {action}: the API did not store it ({data.get('reason') or 'no reason given'})")
        return SkillResult.ok(data)

    async def get_memory(self, key: str) -> SkillResult:
```

### 5. `tests/conftest.py` — the integration suite skips a write the API refused
**APPEND** — `tests/conftest.py`
```python


def _skip_when_refused_as_test(response: httpx.Response) -> None:
    """S-144: the API stores nothing from a request marked X-Aria-Test; the test is skipped."""
    if response.status_code == 422:
        response.read()
        if "marked as a test" in response.text:
            pytest.skip("write refused: this suite marks its requests as tests (X-Aria-Test)")
```
The fixture `api` (`tests/conftest.py:78-87`) gets the header and the hook through the Fix 2 row for line 85.

### 6. Regression tests
**NEW FILE** — `tests/unit/test_memory_write_refusal.py`
```python
"""E13-S144: a memory write is refused only on an explicit test marker, with a reason."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import deps
from deps import get_db
from routers import goals, knowledge, memories

MARK = {"X-Aria-Test": "1"}
REAL = [
    ("/goals", {"title": "Update test coverage after the dry run", "description": "pin abc123"}),
    ("/memories", {"key": "test_results_2026-12-18", "value": "3 unit test failures in test_api.py"}),
    ("/memories/semantic", {"content": "The failing test passed after pinning abc123; x: 1 stays.", "source": "aria"}),
    ("/knowledge-graph/entities", {"name": "pytest", "type": "tool", "properties": {"runs": "the unit test suite"}}),
]
REFUSED = [(path, body, MARK, "header X-Aria-Test") for path, body in REAL] + [
    ("/knowledge-graph/relations", {"from_entity": "a", "to_entity": "b", "relation_type": "tested by"}, MARK, "header X-Aria-Test"),
    ("/memories/semantic", {"content": "fixture row for the suite", "source": "pytest"}, {}, "source 'pytest'"),
]

@pytest.fixture
def api(monkeypatch):
    found = MagicMock()
    found.scalar_one_or_none.return_value = None
    db = MagicMock(execute=AsyncMock(return_value=found), commit=AsyncMock(), refresh=AsyncMock())
    row = MagicMock(return_value=MagicMock(id="row-1", goal_id="goal-1"))
    for module, name in ((memories, "select"), (memories, "Memory"), (memories, "SemanticMemory"), (knowledge, "KnowledgeEntity"), (goals, "Goal")):
        monkeypatch.setattr(module, name, row)
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(return_value=[0.1] * 768))

    async def _fake_db():
        yield db

    app = FastAPI()
    for router in (memories.router, knowledge.router, goals.router):
        app.include_router(router)
    app.dependency_overrides[get_db] = _fake_db
    return TestClient(app), db

@pytest.mark.parametrize("path, body", REAL)
def test_text_about_tests_is_stored(api, path, body):
    http, db = api
    resp = http.post(path, json=body)
    assert resp.status_code == 200 and "skipped" not in resp.json()
    db.add.assert_called_once()

@pytest.mark.parametrize("path, body, headers, marker", REFUSED)
def test_marked_write_is_refused_with_a_reason(api, path, body, headers, marker):
    http, db = api
    resp = http.post(path, json=body, headers=headers)
    assert resp.status_code == 422 and marker in resp.json()["detail"]
    db.add.assert_not_called()

def test_marker_can_only_refuse_never_grant():
    """Guard: X-Aria-Test is read in one place, and that place returns nothing or raises 422."""
    from pathlib import Path
    from types import SimpleNamespace
    from fastapi import HTTPException
    readers = sorted(p.name for p in Path(deps.__file__).parent.rglob("*.py") if "X-Aria-Test" in p.read_text(encoding="utf-8"))
    assert readers == ["deps.py"]
    assert deps.refuse_test_write(SimpleNamespace(headers={})) is None
    with pytest.raises(HTTPException) as refused:
        deps.refuse_test_write(SimpleNamespace(headers=MARK))
    assert refused.value.status_code == 422
```
**APPEND** — `tests/skills/test_api_client.py`
```python

# -- S-144: a write the API did not keep is a failure -------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize("call, flag", [
    (lambda c: c.set_memory("k", "v"), "stored"),
    (lambda c: c.store_memory_semantic("text"), "stored"),
    (lambda c: c.create_entity("n", "t"), "created"),
    (lambda c: c.create_relation("a", "b", "r"), "created"),
    (lambda c: c.create_goal(title="t"), "created"),
    (lambda c: c.update_goal("goal-1", status="active"), "updated"),
])
async def test_unstored_write_is_a_failure(api_client, call, flag):
    body = {flag: False, "skipped": True, "reason": "test_or_noise_payload"}
    api_client._client.request = AsyncMock(return_value=_make_response(200, body))
    result = await call(api_client)
    assert result.success is False and "test_or_noise_payload" in result.error

@pytest.mark.asyncio
async def test_refused_write_carries_the_api_reason(api_client):
    detail = "Write refused, nothing was stored: the request is marked as a test (header X-Aria-Test)."
    request = httpx.Request("POST", "http://test-api:8000/api/memories")
    api_client._client.request = AsyncMock(return_value=httpx.Response(422, json={"detail": detail}, request=request))
    result = await api_client.set_memory("k", "v")
    assert result.success is False and result.error == f"Failed to set memory (422): {detail}"
```

## Constraints
| # | Constraint | Applies | How |
|---|---|---|---|
| 1 | 5-layer architecture | Yes | The check is in the API layer (`deps.py`, routers); the client change is in `api_client`. No skill gains SQL or calls another skill. |
| 2 | Secrets in `.env` | No | No setting is added; the marker is a header name, not a secret. `.env` and `.env.example` are untouched. |
| 3 | `models.yaml` single source | No | No model name involved. |
| 4 | Docker-first | Yes | Source is bind-mounted read-only, so the change is live at the next restart. Tests run in the host venv with explicit paths; no test container beside production. |
| 5 | Aria writes only under `aria_memories/` | No | No file write path changes. |
| 6 | Soul and prompt files | No | No file under `aria_mind/` is edited. |

## Dependencies
- None blocking; first ticket of Phase 1.
- **S-153** adds write-time de-duplication to `POST /memories/semantic`. Its answer for a duplicate keeps `"stored": True`, because `_stored_or_fail` reads `"stored": False` as a failure. The two tickets edit different lines.
- **S-148** (owner login, ingress): the web proxy forwards every client header to the API (`src/web/app.py:94-97`) and the ingress passes them. S-148 must make both drop client-supplied `X-Aria-*` headers. It is not implemented here; until then a client behind the proxy can make its own write be refused, nothing more, because the marker never grants.
- **S-154** (one-time clean-up, decision): the rows the old suite left in production (7 semantic rows with source `integration-suite`, 10 relations typed `invalid_fk`) are removed there, not here.
- **S-160** and council item A-11: `knowledge_graph__add_entity` / `add_relation` fall back to a process-local store and answer ok when the API refuses or fails (`aria_skills/knowledge_graph/__init__.py:79-82`, `:108-117`); the goal, social and performance skills do the same. After this ticket the API no longer refuses real text; the fallbacks themselves are not changed here.
- Not covered, same pattern: the social and activity routes keep their own text filters (commit `fbcd38b`); no ticket in this sprint.
- Expect more rows: writes about tests now land, including brain consolidation rows that used to vanish.

## Verification
```bash
# Run from ~/aria.  1. New tests plus the existing api_client tests (network-free)
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x .venv/bin/python -m pytest \
  tests/unit/test_memory_write_refusal.py tests/skills/test_api_client.py -q -o addopts="" -p no:cacheprovider
# EXPECTED: 31 passed   (before the fix, with only the new tests added: 13 failed, 18 passed)
# 2. The content filter is gone from the write path
grep -l "_is_noise_memory_payload\|_is_test_kg_payload\|_is_noisy_goal_payload\|test_or_noise_payload\|test_or_patch_noise" src/api/routers/memories.py src/api/routers/knowledge.py src/api/routers/goals.py | wc -l
# EXPECTED: 0
# 3. Every suite client carries the marker
grep -c '"X-Aria-Test": "1"' tests/conftest.py tests/integration/conftest.py tests/integration/audit_post_routes.py
# EXPECTED: 1 for each of the three files
# 4. Owner, after the restart (read-only): no new suite rows. Same figures today.
docker exec -e PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=20000" aria-db psql -U admin -d aria_warehouse -P pager=off -c \
  "SELECT (SELECT count(*) FROM aria_data.semantic_memories WHERE source = 'integration-suite') AS suite_rows, (SELECT count(*) FROM aria_data.knowledge_relations WHERE relation_type = 'invalid_fk') AS invalid_fk LIMIT 1"
# EXPECTED: suite_rows = 7, invalid_fk = 10
```
Do not run `tests/test_memories.py`, `tests/test_knowledge.py`, `tests/test_noise_filters.py` or anything under `tests/integration/`: they send requests to the live API.

## Rollback
No schema or data change. Restore the BEFORE text of every block and table row, put the three deleted functions and the deleted test classes back from `git show HEAD:<path>` (read-only), remove the appended function in `deps.py`, the appended block in `tests/skills/test_api_client.py` and `tests/unit/test_memory_write_refusal.py`, then `docker restart aria-api aria-engine aria-brain`. Do not use `git checkout` or `git stash` on shared files. Rows stored while the fix was live stay; they are real writes.

## Prompt for Agent
You are fixing silent memory, graph and goal write drops in `~/aria`. Do not restart containers, do not call the API, do not write to the database, do not commit.

**Read first:** `aria_souvenirs/aria_v3_181226/ARCHITECTURE_181226.md` (decision 0); `src/api/routers/memories.py` lines 17–23, 54–133, 222–250, 396–437; `src/api/routers/knowledge.py` lines 11–58, 359–412; `src/api/routers/goals.py` lines 12–63, 153–161, 475–484, 594–601; `src/api/deps.py` (whole file); `aria_skills/api_client/__init__.py` lines 251–276, 340–345, 384–387, 520–566, 1514–1532, 1836–1855; `tests/conftest.py` lines 76–88; `tests/skills/test_api_client.py` lines 29–59 (fixtures).

**Steps**
1. Apply the line-addressed edits first (Fix 2 rows and Fix 3 deletions), in each file from the bottom upwards so the numbers stay valid; then Fix 1 and 4, which are matched by text, and the Fix 5 append. If a BEFORE text does not match exactly, stop and report.
2. Create `tests/unit/test_memory_write_refusal.py` and append the block to `tests/skills/test_api_client.py` (Fix 6).
3. Run Verification 1–3 and compare with EXPECTED. Done when all three match; Verification 4 is the owner's check after the restart.

**Constraints that apply:** 1 (check in the API, client change in `api_client`) and 4 (host venv tests with explicit paths; never `pytest tests/`).

**Deploy (owner):** `docker restart aria-api aria-engine aria-brain`; never a bare `docker compose up -d`; never while a cron job shows as running. Either order is safe: an old client fails on the new 422, a new client fails on the old 200 `skipped`.
