# S-216: Goal list sorts priority the wrong way round (1 is highest)
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 1 | **Phase:** 1 (deploy batch 1, no schema change)
**Status:** Ready, not implemented (written 2026-12-18)

## What this changes for Aria
- `api_client__get_goals` returns her most urgent goals first: priority 1, then 2 … 5, and inside one priority the newest first (as today). With `limit=5` she gets the five most urgent goals of that status; until now she got the five least urgent.
- "Take the first" in the work-cycle contract (`aria_mind/cron_jobs.yaml:30`) now takes the most urgent pending goal. The first goal she sees changes; that is the purpose.
- `goals__list_goals` reads the same route, so its page is now the right one too.
- The tool description of `get_goals` says the order in one sentence, and the deploy notice (S-277) carries one line.
- Unchanged: tool names, arguments, filters, and the answer (`items`, `total`, `page`, `limit`, `pages`, every field of a goal). No rule is added: which goal she works on stays her choice (`aria_mind/GOALS.md:10`). Nothing is withdrawn.

Baseline for every line number and BEFORE block: tag `pre-s12-programme` (commit `a5456c1`). Sources: `reviews/REVIEW-8c-agent-native-task-systems.md:388` (F3, "a reading of the code, not checked against data"), `reviews/REVIEW-8-work-tracking-synthesis.md:169-171`, call volumes in `reviews/REVIEW-8a-work-tracking-current-state.md:167, 185`. Every line below was re-read at the tag and the data was read on 2026-12-18.

## Problem
1. `GET /goals` sorts `Goal.priority.desc(), Goal.created_at.desc()` (`src/api/routers/goals.py:131`), so the largest number comes first.
2. Priority 1 is the most urgent, everywhere it is defined:
   - What she is told: `aria_mind/GOALS.md:10` ("highest priority (1=urgent)"), `:27-33` and `:138-144` (1 URGENT, 2 HIGH, 3 MEDIUM, 4 LOW, 5 BACKGROUND), `:68` ("1=highest"), `:219` (a stuck goal is raised with `"priority": 1`); `aria_skills/goals/skill.json:69` ("Priority 1-5 (1 is highest)").
   - The operator's form: `src/web/templates/sprint_board.html:195-199` (1 Urgent … 5 Background, 2 selected).
   - Model and write routes: the column is an integer with default 2 (`src/api/db/models.py:110`); `POST /goals` stores the number it receives, default 2 (`src/api/schemas/requests.py:42`, `goals.py:170`); `PATCH /goals/{id}` stores it as given (`goals.py:505-506`); the `goals` skill clamps to 1..5 (`aria_skills/goals/__init__.py:152`). No write inverts the number.
3. Every other reader of goals already sorts 1 first: the board (`goals.py:253`), the sprint summary (`goals.py:321`), the GraphQL list (`src/api/gql/resolvers.py:308, 341`: `priority.asc(), created_at.desc()`), the goal titles in her prompt (`aria_engine/prompts.py:302`).
4. Measured on 2026-12-18 (read-only): 904 goals, every priority between 1 and 5, none NULL. For `status=on_hold`, `limit=5` the route starts with priorities `{3,3,3,3,3}` while seven held goals have priority 1. `api_client__get_goals` was called 2,240 times in 30 days and `goals__list_goals` 120 times; 195 of the 263 calls that review 8a measured used `limit=5`.

### Who reads the list, and what each expected
| Reader | Where | Use of the order | Expected |
|---|---|---|---|
| `api_client__get_goals`, alias `list_goals` | `aria_skills/api_client/__init__.py:289-303, 1962-1966` | passes the page through unchanged | what her texts say: 1 first |
| Work-cycle contract | `aria_mind/cron_jobs.yaml:28-31` | `get_goals(status="pending", limit=5)`: "take the first" | 1 first. Today the first is the newest goal of the lowest priority |
| `HEARTBEAT.md` | `aria_mind/HEARTBEAT.md:98` | fetches 1, 3 or 5 in-progress goals by focus level "and pick top priority" | 1 first (at L1 the only row is the route's first) |
| Other mind files | `aria_mind/GOALS.md:9-10, 61-68`, `AWAKENING.md:33-35`, `TOOLS.md:17, 77, 108`, `SKILLS.md:70` | `limit` 3 or 5, then "highest priority" | 1 first |
| Browser research, weekly roundtable | `aria_mind/cron_jobs.yaml:395, 338` | pick one of five in-progress goals; list ten held goals | no order assumed; the page now holds the most urgent |
| Morning check-in | `aria_mind/cron_jobs.yaml:264` | "highest-priority actionable goal", from the board | 1 = highest; does not call the list |
| `goals__list_goals` | `aria_skills/goals/__init__.py:269, 319-320` | fetches one page of `limit` rows, sorts that page by priority ascending, cuts | 1 first. Today it sorts the wrong page |
| `goals__get_next_actions`, `goals__get_summary` | `aria_skills/goals/__init__.py:361-366, 441-445` | read the key `goals`; the route answers `items` (`src/api/pagination.py:20-26`), so both see an empty list | "highest priority" by docstring; the order cannot reach them |
| `working_memory.sync_to_files` | `aria_skills/working_memory/__init__.py:304-308` | same key: `active_goals` is always `[]` in the file that `working_memory.html:488` shows | the order cannot reach it |
| Telegram `/goals` | `aria_skills/social/telegram.py:107-114` | first five active goals; it iterates the result object and fails first | 1 first |
| Brain heartbeat loop | `aria_mind/heartbeat.py:569-586`, limits `:89-93` | fetches 1, 3 or 5 in-progress goals, sorts them by due date, priority ascending, progress; takes the first | 1 first. Today it sorts the least urgent page |
| Prompt assembler | `aria_engine/prompts.py:299-304` | reads the table itself, `priority.asc()`, 10 titles | already 1 first; not a caller |
| GraphQL `goals`, `goals_connection` | `src/api/gql/resolvers.py:308, 341` | `priority.asc(), created_at.desc()` | already 1 first: the order this ticket gives the REST list |
| `GET /goals/board`, `GET /goals/sprint-summary` | `goals.py:253, 321` | `position, priority` ascending; `priority` ascending, top 3 | already 1 first (`sprint_board.html:247`, `sprint_manager__sprint_status`, `sprint_report`, `sprint_review`) |
| Dashboard | `src/web/app.py:399-402`; `sprint_board.html:247, 326, 371, 439` | board, archive, history, and the Quick Add POST | no page calls `GET /goals`: not affected |
| Other lists | `goals.py:292, 586`; `src/api/routers/records.py:79`; `src/api/routers/operations.py:426` | archive by completion date, hourly goals by slot, records and tasks by creation date | no priority sort: not this defect |

No reader relies on today's order: none reverses the list or takes its last row, and no test asserts an order (`tests/test_goals.py`, `tests/test_validation.py`, `tests/skills/test_goals.py`). **One list route has the defect.**

## Root Cause
The route was aligned with another piece of code instead of with the meaning of the number, and no test states that meaning. History of the line (`git log -S"Goal.priority.desc()"`):
- `ae70277` (2026-02-07): REST and GraphQL lists both sort descending; the indexes are declared `priority DESC` in the same days (`src/api/db/models.py:125`, and `:127` on 2026-02-10).
- `9c579a6` (2026-02-11, "Sprint 2: Bug fixes"): both corrected to ascending.
- `bc208b5` (2026-02-27): ticket S-39 of that sprint (`aria_souvenirs/aria_v3_270226/sprint/S-39-work-cycle-log-integrity-guardrails.md`, Fix 4 "Align goal-priority ordering semantics") turns the REST list back to descending "to align with `aria_engine/prompts.py`", which sorted descending then. `CHANGELOG.md:92` records "goal ordering fixed to `priority DESC`".
- `ef2392b` (2026-10-18): the prompt assembler is corrected to ascending. The REST route is not touched and stays the only descending reader.

## Fix
### 1. `src/api/routers/goals.py`: one line
**BEFORE** (line 131)
```python
    base = select(Goal).order_by(Goal.priority.desc(), Goal.created_at.desc())
```
**AFTER**
```python
    base = select(Goal).order_by(Goal.priority.asc(), Goal.created_at.desc())  # 1 is the most urgent: first (S-216)
```
The second key is unchanged. The line stays one line, so no line number of this file moves for the other tickets that edit it. In PostgreSQL an ascending sort puts NULL last, the right place for a goal without a priority (there is none today). The count query, the status filter (`:132-141`), the pagination (`:146`) and the answer (`:150`) are not touched.

### 2. `aria_skills/api_client/skill.json`: the tool says its order
**BEFORE** (line 224)
```json
      "description": "Get goals, optionally filtered by status.",
```
**AFTER**
```json
      "description": "Get goals, optionally filtered by status. Sorted by priority, 1 (most urgent) first; newest first within a priority.",
```
One line by one line. This is the only place where she reads what the list is on every call; her contract says "take the first".

### 3. New test
**NEW FILE `tests/unit/test_goal_list_order.py`**
```python
"""S-216: GET /goals lists priority 1 first. 1 is the most urgent (aria_mind/GOALS.md). No database."""
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql


@pytest.fixture
def listing(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package; the order needs the real model.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models as models
    import routers.goals as goals_router
    from deps import get_db

    monkeypatch.setattr(goals_router, "Goal", models.Goal)
    counted, rows = MagicMock(), MagicMock()
    counted.scalar.return_value = 3
    rows.scalars.return_value.all.return_value = []
    db = MagicMock()
    db.execute = AsyncMock(side_effect=[counted, rows])

    async def _fake_db():
        yield db

    app = FastAPI()
    app.include_router(goals_router.router)
    app.dependency_overrides[get_db] = _fake_db
    return TestClient(app), db


def _sql(db, call):
    statement = db.execute.await_args_list[call].args[0]
    return " ".join(str(statement.compile(dialect=postgresql.dialect())).split())


@pytest.mark.parametrize("query", ["", "?status=pending&limit=5", "?status=in_progress&limit=5&page=2"])
def test_goal_list_puts_priority_one_first_then_newest(listing, query):
    http, db = listing

    resp = http.get(f"/goals{query}")

    assert resp.status_code == 200
    rows_sql = _sql(db, 1)
    assert "ORDER BY aria_data.goals.priority ASC, aria_data.goals.created_at DESC" in rows_sql
    assert "priority DESC" not in rows_sql


def test_goal_list_answer_keeps_its_shape(listing):
    http, _ = listing

    body = http.get("/goals?limit=5").json()

    assert body == {"items": [], "total": 3, "page": 1, "limit": 5, "pages": 1}
```
Checked in a scratch tree of the tag: at the tag the three order cases fail (`... ORDER BY aria_data.goals.priority DESC, ...`) and the shape case passes; with Fix 1 all four pass, before and after the other goal tests in the same run.

### 4. The line for the deploy notice (S-277 owns the file and its wording)
> The goal list (`api_client__get_goals`, `goals__list_goals`) now starts with priority 1, the most urgent, and the newest first inside a priority. Until this deploy it started with the largest number, so "take the first" took the least urgent goal. Same tools, same arguments, same fields.

### Not changed, on purpose
- **The two indexes with `priority DESC`** (`src/api/db/models.py:125, 127`; `stacks/brain/init-scripts/01-aria-data.sql:60, 64`): batch 1 carries no schema change, and with 904 rows the sort costs nothing. Whether they are re-declared belongs to S-181.
- **The three readers that read the key `goals`** (`get_next_actions`, `get_summary`, `sync_to_files`): repairing them changes what those tools answer, which is not a sort fix. Reported to S-225, whose mapping test covers every goal capability.
- **`CHANGELOG.md:92`**: a dated record of what S-39 did; it stays. This ticket edits no changelog: the change list of the batch is written once, by the lead, with the notice.
- `aria_mind/*.md` and `cron_jobs.yaml`: they already say 1 is first.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | One ORM `order_by` in the API layer and one manifest sentence. No skill code, no SQL in a skill. |
| 2 | .env for secrets | ❌ | No secret, no setting, no env file. |
| 3 | models.yaml single source of truth | ❌ | No model involved. |
| 4 | Docker-first | ✅ | Tests in the host venv with explicit paths. Deploy is a named restart of `aria-api` (the route) and, for the manifest, the restarts of batch 1. No compose change. |
| 5 | aria_memories only writable path | ❌ | Nothing is written there. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is touched. |

Decision 0: nothing is withdrawn and no gate is added; the server informs her (description, notice) and the choice of goal stays hers. No store, so no clean-up rule. No text enters a prompt except the manifest sentence, written by the server.

## Dependencies
- None blocks this ticket.
- **Same files, same batch.** S-284 edits the write routes of `src/api/routers/goals.py` and S-236 edits lines 132-141 and 150 of `list_goals` and line 234 of `aria_skills/api_client/skill.json`. This ticket replaces exactly line 131 of the router and line 224 of the manifest, one line by one line, so it applies before or after them.
- **S-277** carries the notice line of Fix 4.
- **S-221**: its migration of goals to tickets comes after this ticket (data seat: "it decides which goals are worked").
- **S-181** decides the two `priority DESC` indexes. **S-225** receives the three readers of the key `goals`.

## Verification
Run from the root of the clone you work in; the interpreter is the host venv of the live checkout.
```bash
# 1. The new test and the existing tests of the two edited files.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest \
  tests/unit/test_goal_list_order.py tests/unit/test_goal_hold_gate.py tests/unit/test_goal_body_scan.py \
  tests/unit/test_goal_deliverable_gate.py tests/unit/test_tool_contracts.py -o addopts=""
# EXPECTED last line contains: 51 passed

# 2. No descending priority sort is left in the router; the three sorts are ascending.
grep -c "priority.desc()" src/api/routers/goals.py; grep -c "priority.asc()" src/api/routers/goals.py
# EXPECTED: 0 then 3

# 3. The manifest is valid JSON and says the order.
~/aria/.venv/bin/python -c "
import json
tools = json.load(open('aria_skills/api_client/skill.json'))['tools']
print([t['description'] for t in tools if t['name'] == 'get_goals'][0])"
# EXPECTED: Get goals, optionally filtered by status. Sorted by priority, 1 (most urgent) first; newest first within a priority.

# 4. AFTER THE OWNER'S RESTART (owner's step). The deployed route on live data, without an HTTP request:
docker exec aria-api python -c "
import asyncio
from db.session import AsyncSessionLocal
from routers.goals import list_goals
async def main():
    async with AsyncSessionLocal() as db:
        page = await list_goals(page=1, limit=5, status='on_hold', db=db)
    print([g['priority'] for g in page['items']], sorted(page))
asyncio.run(main())"
# EXPECTED: [1, 1, 1, 1, 1] ['items', 'limit', 'page', 'pages', 'total']
# (two SELECTs. On 2026-12-18 seven held goals had priority 1; before the fix the same call printed [3, 3, 3, 3, 3].
#  If the data moved, the list is non-decreasing and starts with the smallest priority present.)
```
Step 4 is the only step that touches production and it only reads. The implementing agent runs steps 1 to 3.

## Rollback
In `src/api/routers/goals.py` put `Goal.priority.desc()` back in the line that carries the comment `(S-216)` and remove that comment; in `aria_skills/api_client/skill.json` remove the second and third sentence of the `get_goals` description; `git rm tests/unit/test_goal_list_order.py`. Then `docker restart aria-api` under the deploy rule. Do not restore the whole files from the tag: other tickets of the batch edit them. Nothing is stored and no data changes, so there is nothing to undo in the database.

## Prompt for Agent
You implement S-216 in the clone you were given (a copy of `~/aria` without a remote). Change code and tests only. Restart nothing, make no HTTP request, run no model call, write nothing to the database.

**Read first**
- `src/api/routers/goals.py` lines 124-150 (`list_goals`), 246-253 (board order) and 318-322 (summary order).
- `aria_skills/api_client/skill.json` lines 222-238 (`get_goals`).
- `aria_mind/GOALS.md` lines 7-10 and 25-33 (what priority means), `aria_mind/cron_jobs.yaml` lines 28-31 ("take the first").
- `tests/unit/test_goal_hold_gate.py` (how the router is tested) and `tests/unit/conftest.py` (it replaces `db` with a mock; the new test removes that mock for itself).

**Steps**
1. Apply Fix 1: replace line 131 of `src/api/routers/goals.py` by the AFTER line, exactly. One line stays one line. Touch nothing else in the file, whatever other tickets have already changed in it.
2. Apply Fix 2: replace the `description` line of `get_goals` in `aria_skills/api_client/skill.json` (line 224 at the tag) by the AFTER line. Keep the indentation and the trailing comma.
3. Create `tests/unit/test_goal_list_order.py` exactly as given.
4. Run Verification 1 to 3 and compare with the expected output. Report the diff and the outputs. Verification 4 is the owner's, after the restart.

**Do not** change the indexes in `src/api/db/models.py`, any file under `aria_mind/`, `CHANGELOG.md`, the `goals` skill, the board or summary routes, or the shape of the answer. If line 131 does not hold the BEFORE text, stop and report what it holds.

**Constraints that apply:** (1) API layer and one manifest line only. (4) Tests in the host venv with the explicit paths above; never `pytest tests/`; no test container; no `docker compose up -d`. (6) No file under `aria_mind/` is edited. Never read or print `.env`, `stacks/brain/.env` or `stacks/brain/secrets/`.

**Deploy rule (owner's action):** with batch 1, outside 17:30 to 19:00 UTC and with no job running: `docker restart aria-api`, then `aria-engine` with the batch. Then Verification 4. The notice of the batch (S-277) carries the line of Fix 4.
