# E13-S300: Let the work cycle notice goals stored with `todo` status
**Epic:** E13 — work tracking | **Priority:** P1 | **Points:** 2 | **Phase:** 1
**Status:** Integrated in the isolated branch; not deployed.

## What this changes for Aria

When her active and pending lookups find no goal, the work cycle can also
consider a goal actually stored with status `todo` before creating another.
She retains the same tools and chooses her work. This is prompt guidance, not a
server veto or a guarantee of model behavior.

## Problem

The cycle selects an active reference, then `in_progress`, then `pending`
(`aria_mind/cron_jobs.yaml:42-47`). The goal filter expands active and paused
aliases but not `pending` into `todo` (`src/api/routers/goals.py:96-105`).
The historical private stored-state example is omitted. Actual `todo` status
can be considered through `/goals?status=todo` without changing
`status=pending`. The active-reference path can still select an eligible goal.
This distinction does not prove a duplicate goal was created.

## Root Cause

`CreateGoal.status` is an unrestricted string
(`src/api/schemas/requests.py:37-50`), whereas the work-cycle prompt assumes
its pending query finds all not-yet-active work. `todo` is also the name of a
board column, which is not the same field as status. Changing the meaning of
`GET /goals?status=pending` for every caller would be a wider compatibility
change; this ticket leaves the API filter and existing rows alone.

## Fix

Recheck the block in an isolated clone. In `aria_mind/cron_jobs.yaml:42-48`,
replace:

```yaml
      3. Resolve goal, stopping at the first hit: (a) active_goal_reference if that goal is neither
      completed nor on_hold; (b) api_client__get_goals(status="in_progress", limit=5); (c)
      api_client__get_goals(status="pending", limit=5): take the first and set it status="active" with
      api_client__update_goal; (d) only if (c) is empty, create one from sprint tickets or exploration.
      A new goal must not continue the experiment ID or subject of an on_hold goal. Never pick or resume
      an on_hold goal; only the operator does. If no goal: write {"status":"idle","reason":"no_goals"}
      artifact and STOP.
```

with:

```yaml
      3. Resolve goal, stopping at the first hit: (a) active_goal_reference if that goal is neither
      completed nor on_hold; (b) api_client__get_goals(status="in_progress", limit=5); (c)
      api_client__get_goals(status="pending", limit=5): take the first and set it status="active" with
      api_client__update_goal. If (c) succeeds and is empty, (d) consider api_client__get_goals(status="todo",
      limit=5) for rows whose actual status is todo, not the todo board column. If you choose a returned
      eligible goal that is not on_hold, set it status="active" with api_client__update_goal. A failed lookup
      or a first page without an eligible goal is not proof the backlog is empty. You can record what you
      found and choose whether to continue, defer, or create a goal from sprint tickets or exploration using
      the evidence available.
      A new goal must not continue the experiment ID or subject of an on_hold goal. Never pick or resume
      an on_hold goal; only the operator does. If no goal: write {"status":"idle","reason":"no_goals"}
      artifact and STOP.
```

Retain the existing board/hold protections. An incomplete or failed lookup
informs Aria rather than imposing a new stop or a condition for creating work.
The initial proposal required stopping on a failed lookup or an ineligible
first page; that mandatory-stop wording was superseded to preserve her
judgment. The proposal is historical, not an instruction to add a veto.
The focused job-text test and offline fixture cover pending-empty,
todo-returned, no eligible first page, and failed lookup. The fixture tests the
API contract; it cannot prove the model obeys natural-language instructions.
Regenerate the jobs reference and inspect the whole generated diff.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 0 | Autonomy | Yes | Uncertain discovery informs her choice; no new stop or veto. |
| 1 | Five layers | Yes | Existing goal API/client only. |
| 2 | Secrets | Yes | No `.env` access. |
| 3 | Model catalog | No | No model selection change. |
| 4 | Docker first | Yes | Release validation in isolated infrastructure. |
| 5 | Writable path | Yes | No new Aria file write. |
| 6 | Soul | Yes | Identity and soul unchanged. |
| 7 | Free/commercial dependencies | Yes | None added. |
| 8 | One source | Yes | Job text remains in the job catalog. |
| 9 | Retention | No | No store added or modified. |
| 10 | LiteLLM | No | No model call added by this change. |

## Dependencies

None. E13-S301 also edits the work-cycle text; integrate the two non-overlapping
blocks together and regenerate references once.

## Verification

In a remote-free isolated clone:

```bash
python -m pytest tests/unit/test_goal_status_filter.py tests/unit/test_cron_jobs_agents_hold_their_tools.py -q
# EXPECTED: exit 0; new contract cases and existing status/tool cases pass.
python scripts/generate_reference_docs.py
python scripts/generate_reference_docs.py --check
# EXPECTED: both exit 0; inspect the generated job reference changes.
git diff --check
# EXPECTED: exit 0, no whitespace errors.
```

Report test skips and any missing browser or container validation; model
adherence and deployment are separate, unverified gates.

## Prompt for Agent

Work only in a remote-free clone. Read
`prompts/sprint/execution-and-deploy.md`, `aria_mind/cron_jobs.yaml:32-115`,
`src/api/routers/goals.py:96-160`, `src/api/schemas/requests.py:37-50`,
`aria_skills/api_client/skill.json:273-295` and
`tests/unit/test_goal_status_filter.py`. Recheck the before block. Add focused
tests, apply the exact text replacement, regenerate references, and run the
commands above. Preserve constraints 0–10; no live API, `.env`, soul changes,
restart or deploy. Report what the tests prove and what they cannot prove.
