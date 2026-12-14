# S-122: A goal update that names a deliverable is rejected when the file is not there
**Epic:** E12 - Recovery | **Priority:** P1 | **Points:** 2 | **Phase:** 1

Status: **IMPLEMENTED in the working tree on 2026-12-13 20:14 PST (option A below). NOT LIVE.** Files: `src/api/routers/goals.py` (edited), `tests/unit/test_goal_deliverable_gate.py` (new). Baseline for BEFORE blocks and "HEAD" line numbers: commit `7267710`; `goals.py` had no other uncommitted edits. No container was restarted, no database row written, no live API call made, nothing committed, no schema migration.

**What takes effect when:**

| Change | On disk | Live after |
|---|---|---|
| `PATCH /goals/{goal_id}` accepts and checks `deliverable_path` | yes | `docker restart aria-api` (owner only). `src/api` is bind-mounted, so the edit ships with the next API restart by anyone. No engine restart is needed for the check. |
| Aria actually sending `deliverable_path` | no | Needs S-121 live (contract step 9) and the manifest change under Dependencies. Until then the check is dormant and harmless. |

**What this is and is not.** It makes one specific lie impossible: crediting a goal update to a file path that does not exist in `aria_memories/`. It does **not** make progress unfakeable. A caller that omits the field is not checked, and a file that exists proves nothing about the outcome. The stronger options (B, C, D) are listed with the reason each was not done tonight.

## Problem

1. `PATCH /goals/{goal_id}` writes whatever `status` and `progress` it is given (`src/api/routers/goals.py:382-420` HEAD). The request model has no field for evidence (`src/api/schemas/requests.py:52-64`) and the `Goal` table has no column for it (`src/api/db/models.py:101-121`).
2. Deliverable verification is done by the agent that makes the claim. The work-cycle contract told her to "verify it exists at the path you claim" (`aria_mind/cron_jobs.yaml:49-50` HEAD). The work review counted 110 cycles whose deliverable path does not resolve and 78 with no path.
3. Her own analysis identifies the fault: the path that is verified is the one she intended to write, not the one the write returned (`aria_files/analysis/phantom_progress_investigation_2026-11-15.md:84-96`, Defect D; fix proposed at `:122-123`). The API already returns the canonical value (`src/api/routers/artifacts.py:227-230`; line numbers in that file are as of 20:15 PST, while another ticket was editing it).
4. Her proposed gate, `aria_files/code/deliverable_verification_gate.py`, cannot be adopted:
   - it resolves relative paths against `/app` (`:25`), not the artifact root, so `logs/x.json` is looked up at `/app/logs/x.json`;
   - an absolute path is accepted as given (`:28-31`) with no containment check, so `/etc/hosts` verifies;
   - a zero-byte file verifies unless the caller passes `--expected-size` (`:74`), although the guide says "File size > 0 bytes" (`deliverable_verification_gate_user_guide.md:52`);
   - it is a script the agent runs on itself, in a sandbox where `aria_memories` is not mounted, so it is neither server-side nor runnable;
   - the guide documents `verify_deliverable_list` and `integrate_with_work_cycle` from a second module that is not in the souvenir (`:55-66`), tells the reader paths are relative to `/app/` (`:173`), and lists eight tests under "7 total" (`:138-146`).
   What is right in it is the idea: no credit for a deliverable that cannot be found.

## Root Cause

- The only component that knows where a file landed is the API (`artifacts.py:175,227`), and the only component that records progress is the API (`goals.py`), but the two were never connected. Verification was left to prompt text.
- `UpdateGoal` ignores unknown fields (pydantic default), so a caller could already send a deliverable path and nothing would look at it.

## Options considered

| | Design | Existing callers | Verdict |
|---|---|---|---|
| **A** | Optional `deliverable_path` on `PATCH /goals/{id}`. If present and non-blank it must be a non-empty file inside `aria_memories`; otherwise 422 and nothing is written. | Untouched: none of them sends the field (checked below). | **Implemented.** |
| B | Require evidence on every completion by an agent. | The API cannot tell callers apart: the sprint board, `api_client`, `goals`, `sprint_manager` and GraphQL all arrive without an actor identity. Requiring the field on `PATCH` breaks `goals__update_goal`, which completes at `progress=100` and has no such argument (`aria_skills/goals/__init__.py:119-125,148`). | Not tonight. Needs an actor header from `api_client` and a decision on which callers are exempt. |
| C | Reject `status=completed` while the stored description still has an unticked `- [ ]` line. | No new field, so it changes the result of requests that existing callers already send. I could not read live goal descriptions to see how many would be hit. The reason for a rejection would not reach Aria: `api_client` reports only the httpx status line (`aria_skills/api_client/__init__.py:387`). | Recommended next, after `api_client` surfaces `detail` and one read-only look at current descriptions. It is the server-side form of S-121 step 11. |
| D | Columns for criteria and evidence; the server computes progress. | Schema migration. | Excluded tonight by instruction. The durable answer. |
| E | Adopt her script. | See Problem 4. | Rejected. |

**Callers of the goal update paths, as read tonight**

| Caller | Call | Sends `deliverable_path`? | Effect of A |
|---|---|---|---|
| Sprint board drag and drop | `PATCH /goals/{id}/move` (`src/web/templates/sprint_board.html:308`) | no; different route | none |
| Sprint board quick add | `POST /goals` (`:439`) | no; different route | none |
| `api_client.update_goal` | `PATCH /goals/{id}` (`aria_skills/api_client/__init__.py:347-387`) | only if the model passes it; `**kwargs` is forwarded (`:380-382`) | checked when sent |
| `api_client.move_goal`, `sprint_move_goal` | `PATCH /goals/{id}/move` (`:416`) | no | none |
| `api_client` sprint assignment | `PATCH /goals/{id}` with `sprint` only | no | none |
| `goals.update_goal` | `PATCH /goals/{id}` (`aria_skills/goals/__init__.py:157`) | no; fixed signature | none |
| `sprint_manager` | `PATCH /goals/{id}` and `/move` (`aria_skills/sprint_manager/__init__.py:44,58,99`) | no | none |
| GraphQL `resolve_update_goal` | ORM directly (`src/api/gql/resolvers.py:580`) | n/a | none |

## Fix

### 1. `src/api/routers/goals.py` imports: HEAD lines 5-8, now 5-10

**BEFORE**
```python
import logging
import re
import uuid
from datetime import datetime
```
**AFTER**
```python
import logging
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
```

### 2. `src/api/routers/goals.py`: new block after `_is_noisy_goal_payload`, now lines 63-118

**BEFORE** (HEAD `:58-61`)
```python
    return False


# ── Goals ────────────────────────────────────────────────────────────────────
```
**AFTER**
```python
    return False


# ── Deliverable gate (S-122) ─────────────────────────────────────────────────

class UpdateGoalRequest(UpdateGoal):
    """PATCH /goals/{goal_id} body: UpdateGoal plus an optional deliverable claim."""
    deliverable_path: str | None = None


def _memories_root() -> Path:
    """Artifact storage root, resolved the same way as routers/artifacts.py."""
    root = Path(os.environ.get("ARIA_MEMORIES_PATH", "/aria_memories"))
    if not root.exists():
        local = Path(__file__).resolve().parent.parent.parent.parent / "aria_memories"
        if local.exists():
            root = local
    return root


def _verify_deliverable_path(goal_id: str, claimed: str) -> dict:
    """Return {"path", "size"} for a non-empty file under aria_memories, else raise 422.

    The path is checked against the disk, not against what the caller intended
    to write, so a goal update cannot be credited to a file that is not there.
    """
    claimed = claimed.strip()
    relative = claimed.removeprefix("aria_memories/")
    root = _memories_root().resolve()
    problem = None
    size = 0
    try:
        target = (root / relative).resolve()
        if target == root or not target.is_relative_to(root):
            problem = "is outside aria_memories"
        elif not target.exists():
            problem = "does not exist under aria_memories"
        elif not target.is_file():
            problem = "is not a file"
        else:
            size = target.stat().st_size
            if size == 0:
                problem = "is empty"
    except (OSError, ValueError):
        problem = "is not a readable path"

    if problem:
        shown = claimed if len(claimed) <= 200 else claimed[:200] + "..."
        logger.warning("Goal %r update rejected: deliverable_path %r %s", goal_id, shown, problem)
        raise HTTPException(
            status_code=422,
            detail=(
                f"deliverable_path {shown!r} {problem}. Goal not updated. "
                "Use the `path` value returned by the artifact write call."
            ),
        )
    relative_path = target.relative_to(root).as_posix()
    logger.info("Goal %r update names deliverable %s (%d bytes)", goal_id, relative_path, size)
    return {"path": relative_path, "size": size}


# ── Goals ────────────────────────────────────────────────────────────────────
```

### 3. `src/api/routers/goals.py` `update_goal`: HEAD lines 381-391 and 420, now 441-457 and 486

**BEFORE**
```python
@router.patch("/goals/{goal_id}")
async def update_goal(
    goal_id: str, body: UpdateGoal, db: AsyncSession = Depends(get_db)
):
    data = body.model_dump(exclude_none=True)
    next_title = data.get("title")
    next_description = data.get("description")
    if _is_noisy_goal_payload(goal_id, next_title, next_description):
        return {"updated": False, "skipped": True, "reason": "test_or_patch_noise"}

    values: dict = {}
```
```python
        await db.commit()
    return {"updated": True}


@router.patch("/goals/{goal_id}/move")
```
**AFTER**
```python
@router.patch("/goals/{goal_id}")
async def update_goal(
    goal_id: str, body: UpdateGoalRequest, db: AsyncSession = Depends(get_db)
):
    data = body.model_dump(exclude_none=True)
    next_title = data.get("title")
    next_description = data.get("description")
    if _is_noisy_goal_payload(goal_id, next_title, next_description):
        return {"updated": False, "skipped": True, "reason": "test_or_patch_noise"}

    # A named deliverable must exist before anything is written; callers that
    # send no deliverable_path are not checked.
    response: dict = {"updated": True}
    if body.deliverable_path and body.deliverable_path.strip():
        response["deliverable"] = _verify_deliverable_path(goal_id, body.deliverable_path)

    values: dict = {}
```
```python
        await db.commit()
    return response


@router.patch("/goals/{goal_id}/move")
```

### 4. `tests/unit/test_goal_deliverable_gate.py` (new, 10 cases)

Drives the real router through `TestClient` with the session dependency overridden and the SQL `update` builder replaced, so no database is involved. Before the change 8 of the 10 failed (run at 20:01 PST); after it all pass.

### Behaviour

| Request body | Before | After |
|---|---|---|
| no `deliverable_path` (every existing caller) | `200 {"updated": true}` | identical, same values written |
| `deliverable_path` is blank | field ignored | field ignored |
| names a non-empty file under `aria_memories` | field ignored | `200 {"updated": true, "deliverable": {"path": "<canonical>", "size": N}}`; one info log line |
| names a missing file, a directory, an empty file, or a path that resolves outside `aria_memories` (`..`, absolute, symlink) | field ignored, goal updated | `422` with the reason, **nothing written**, one warning log line |

Design notes:
- The path is never stored (no column) and never reaches the `UPDATE`: the handler copies only whitelisted fields into `values` (`goals.py:473-475`).
- `aria_memories/` as a leading segment is accepted and stripped, because the contract itself writes paths that way (`aria_mind/cron_jobs.yaml:76`). Nothing else is normalised.
- The storage root is resolved inside `goals.py` (same environment variable and fallback as `artifacts.py:23-28`) instead of importing the constant from `artifacts.py`, which another ticket was editing while this was written. Folding the two into one helper is a follow-up.
- The subclass lives in `goals.py` because `src/api/schemas/requests.py` is outside this workstream. `artifacts.py:149-153` sets the precedent for a router-local request model.

### Limits

1. **Opt-in.** Omitting the field skips the check. S-121 step 9 tells her to send it; nothing forces her.
2. **Existence is not outcome.** Any non-empty file under `aria_memories` passes, including the cycle's own log, `memory/HEARTBEAT.md`, or a file credited before (203 and 348 cycles in the review).
3. **Other completion paths are not covered:** `PATCH /goals/{id}/move` to `done` (`goals.py:490`), GraphQL (`gql/resolvers.py:580`), and `goals__update_goal`, which sets `completed` at `progress=100` (`aria_skills/goals/__init__.py:148`).
4. **She sees the status, not the reason.** `api_client.update_goal` returns `Failed to update goal: Client error '422 Unprocessable Entity' for url ...` (`__init__.py:387`); the `detail` text stays in the response body. S-121 step 9 states what a rejection means. The 422 also counts as a tool failure in telemetry.
5. **Pre-existing, now more likely to matter:** the noise filter on this route silently skips an update whose title or description contains a marker such as "dry run", "update test" or "fetch test" (`goals.py:25-45`, `:448-449`) and answers `200 {"updated": false, "skipped": true}`. S-121 has her write acceptance criteria into the description, so a criterion like "update tests for X" would drop the whole update. Not changed here: `tests/test_noise_filters.py` runs against the live API and I could not run it.

**Rollback:** reverse-apply blocks 1 to 3 (AFTER to BEFORE) and delete `tests/unit/test_goal_deliverable_gate.py`. `git checkout src/api/routers/goals.py` is also safe as long as `git diff --stat src/api/routers/goals.py` still shows only this ticket (68 insertions, 2 deletions). Then restart `aria-api`.

## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | The check is in the API layer, where the artifact router already reads the same directory. No skill touches the filesystem or SQL; the agent reaches it only through `api_client`. No new query. |
| 2 | .env for secrets (zero in code) | ❌ | Reads `ARIA_MEMORIES_PATH` (a path, already used by `artifacts.py`). No secret; `.env` untouched. |
| 3 | models.yaml single source of truth | ❌ | No model names. |
| 4 | Docker-first testing | ✅ | Not met tonight by instruction: no container could be started. Tested on the host with the real router through `TestClient`. Container Python is 3.13 (`src/api/Dockerfile:3,11`); `str.removeprefix` and `Path.is_relative_to` need 3.9. The post-restart probe is Verification 4. |
| 5 | aria_memories only writable path | ✅ | The gate only reads (`resolve`, `stat`). It also refuses paths that leave `aria_memories`. |
| 6 | No soul modification | ✅ | Not touched. |

## Dependencies

- **S-121** (work-cycle contract): step 9 is what makes Aria send `deliverable_path`. Either order is safe: an API without S-122 ignores the field.
- **Manifest owner (S-105 workstream):** add `deliverable_path` (and `description`, `title`) to `update_goal` in `aria_skills/api_client/skill.json:279-302`. Exact JSON is in S-121, Dependencies. Without it the model has to send an argument the manifest does not declare; whether it does is not verified.
- **`api_client` owner (S-104 workstream):** include the response `detail` when a call fails with an HTTP status, at least in `update_goal` (`aria_skills/api_client/__init__.py:385-387`):
  ```python
  except Exception as e:
      detail = ""
      if HAS_HTTPX and isinstance(e, httpx.HTTPStatusError):
          try:
              detail = f" ({e.response.json().get('detail')})"
          except Exception:
              pass
      return SkillResult.fail(f"Failed to update goal: {e}{detail}")
  ```
  This is the same gap REVIEW-2 item 2 found for S-104's 404 hint. Option C should wait for it.
- **Follow-up tickets, not blocking:** option C; one shared helper for the storage root; narrowing the noise filter on `PATCH` to `goal_id` and `title`.

## Verification

```bash
cd /Users/najia/aria

# 1. The change is in place.
grep -n "class UpdateGoalRequest\|def _memories_root\|def _verify_deliverable_path\|body: UpdateGoalRequest\|_verify_deliverable_path(goal_id, body\|    return response" src/api/routers/goals.py
# EXPECTED:
# 65:class UpdateGoalRequest(UpdateGoal):
# 70:def _memories_root() -> Path:
# 80:def _verify_deliverable_path(goal_id: str, claimed: str) -> dict:
# 443:    goal_id: str, body: UpdateGoalRequest, db: AsyncSession = Depends(get_db)
# 455:        response["deliverable"] = _verify_deliverable_path(goal_id, body.deliverable_path)
# 486:    return response

# 2. The gate and the unchanged path (host only, no Docker, no database).
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" tests/unit/test_goal_deliverable_gate.py
# EXPECTED: 10 passed

# 3. Skills that call the goal endpoints still pass.
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" tests/skills/test_goals.py tests/skills/test_api_client.py tests/skills/test_sprint_manager.py
# EXPECTED: 51 passed

# 4. AFTER THE OWNER'S RESTART ONLY (NOT RUN tonight). Both requests name a goal
#    that does not exist and carry no goal field, so neither code version writes anything.
curl -s -o /dev/null -w "%{http_code}\n" -X PATCH -H "X-API-Key: $ARIA_API_KEY" -H "Content-Type: application/json" \
  -d '{"deliverable_path": "logs/s122_no_such_file.md"}' http://localhost:8000/api/goals/s122-probe-no-such-goal
# EXPECTED: 422   (200 means the old code is still running)
curl -s -X PATCH -H "X-API-Key: $ARIA_API_KEY" -H "Content-Type: application/json" \
  -d '{"deliverable_path": "memory/HEARTBEAT.md"}' http://localhost:8000/api/goals/s122-probe-no-such-goal
# EXPECTED: {"updated":true,"deliverable":{"path":"memory/HEARTBEAT.md","size":<bytes>}}
```

Results on 2026-12-13: commands 1 to 3 ran with the output shown (20:14 PST). The whole of `tests/unit` plus `tests/skills` gave 994 passed, 4 failed at 20:12; the same command without this ticket's test file gave 984 passed and the same 4 failed, all in `tests/unit/test_prompt_docs_registered_tools.py` (another ticket's guard test over `TOOLS.md`, `SKILLS.md`, `AGENTS.md`, in progress at the time). At 20:02, before those files appeared, the same command passed completely with this change in place.

Not verified: the route inside the running container (Python 3.13, real database, `/aria_memories` mount); `tests/test_goals.py` and `tests/test_noise_filters.py`, which call the live API; whether the model will send `deliverable_path`.

## Prompt for Agent

You are finishing or re-applying S-122 in `/Users/najia/aria`, a live production checkout.

**Read first**
- `src/api/routers/goals.py` lines 1-120 and 440-520.
- `src/api/schemas/requests.py` lines 52-70 (`UpdateGoal`, `MoveGoal`).
- `src/api/routers/artifacts.py` lines 22-28 and 147-240 (storage root, write handler, returned `path`). Read only.
- `aria_skills/api_client/__init__.py` lines 347-387 and `aria_skills/goals/__init__.py` lines 119-165 (the two agent-side callers). Read only.
- `tests/unit/conftest.py` and `tests/unit/test_goal_deliverable_gate.py`.

**Steps**
1. Run Verification 1. If the six lines appear, the code is applied; go to step 3.
2. Otherwise apply Fix blocks 1 to 3 by exact text match (each BEFORE occurs once in `goals.py`), and create the test file from the working tree copy or rewrite it to cover: no field (unchanged response and written values), valid file, `aria_memories/` prefix, missing file, directory, empty file, `..` traversal, absolute path outside the root, blank field.
3. Run Verification 2 and 3. Both must match.
4. Do not restart anything. Tell the owner that `docker restart aria-api` activates the check and give them Verification 4.
5. Do not implement options B, C or D under this ticket.

**Constraints**
- 1 (5-layer): the check stays in the API router; no skill-side file or SQL access.
- 4 (Docker-first): cannot be met without a restart; say so, do not start a container.
- 5 (writable path): read-only on `aria_memories`; write nothing there.
- Do not edit `src/api/routers/artifacts.py`, `src/api/schemas/requests.py`, `aria_skills/**` or any manifest. No schema migration, no database write, no state-changing call to the live API, no git commit. Never run the tests directly under `tests/` (they hit the live API).

**Verification:** commands 1 to 3 above with the expected output. Command 4 is for the owner after the restart.
