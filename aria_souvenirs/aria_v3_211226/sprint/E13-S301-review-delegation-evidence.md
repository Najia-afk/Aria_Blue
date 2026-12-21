# E13-S301: Make review-first delegation easy to discover
**Epic:** E13 — work tracking | **Priority:** P1 | **Points:** 1 | **Phase:** 1
**Status:** Integrated in the isolated review branch; not deployed. The original
proposal and its review requirements are retained below.

## What this changes for Aria

The work-cycle and ticket guide show how to leave a successful queued run in
`review` for her to inspect. She may still request `done` explicitly. Findings,
no findings and inconclusive results are distinguished in guidance; she decides
whether evidence satisfies her criteria and whether to create follow-up work.
No server veto, tool or argument is added or withdrawn.

## Problem

The example in `aria_mind/cron_jobs.yaml:67-69` requests `move_to: "done"` on
the initial queue call, although the same job asks Aria to inspect results
before crediting them. `src/api/routers/ticket_queue.py:554-595` applies the
requested move when a turn ends successfully; checks do not refuse closure
(`aria_engine/tickets/tickets.yaml:186-187`). An offline in-memory reproduction
during review moved a ticket to `done` despite an unmet criterion and no
artifacts. This is a risk, not an observed live queued completion.

## Root Cause

An example requests the strongest existing automatic handoff instead of
showing the existing default. `_asked_move()` in
`src/api/routers/ticket_queue.py:151-159` uses the catalog's handed-in state
when `move_to` is omitted. The guide repeats the `done` example
(`aria_skills/tickets/SKILL.md:85-89`). The specialist packet contains ticket
text and criteria, not the complete parent/child/sprint context
(`src/api/routers/ticket_queue.py:192-204`).

## Fix

In `aria_mind/cron_jobs.yaml:67-69`, replace:

```yaml
      You may instead queue the goal's ticket with tickets__queue_ticket({"ticket_id": "<goal_id>", "agent":
      "<agent>", "move_to": "done", "paths": ["<files>"]}): the agent gets the whole ticket, and the result
      returns as one executor_result event (tickets__ticket_events) with its session id and artifact paths.
```

with:

```yaml
      You may instead queue the goal's ticket with tickets__queue_ticket({"ticket_id": "<goal_id>", "agent":
      "<agent>", "paths": ["<files>"], "note": "<question and requested evidence>"}). The specialist gets
      the ticket text and criteria, and the result returns as one executor_result event
      (tickets__ticket_events) with its session id and artifact paths. Omitting move_to uses the existing
      review handoff for a successful turn. You may still choose move_to="done" when you judge it appropriate.
      Inspect the answer and its evidence. A supported finding and a well-supported finding of no issue are
      both possible outcomes; a missing answer or evidence is inconclusive, not proof of no issue. Record
      what was checked, the result and evidence. If further work is useful, you may create a sub-ticket or
      queue another entry with the context and specific question. For blocked or failed runs, report the
      returned state and reason rather than reporting success.
```

In `aria_skills/tickets/SKILL.md:85-87`, replace:

```markdown
- `tickets__queue_ticket({"ticket_id": "...", "agent": "devops", "move_to": "done", "paths": ["..."], "note": "..."})`:
  a specialist gets the whole ticket in its prompt; the answer shows the exact packet.
```

with:

```markdown
- `tickets__queue_ticket({"ticket_id": "...", "agent": "devops", "paths": ["..."], "note": "..."})`:
  a specialist gets the ticket text and criteria; the answer shows the exact packet. Omit `move_to` to
  use the existing review handoff on a successful turn, or choose `move_to: "done"` when appropriate.
```

Add focused tests for the catalog default, explicit `done` remaining available,
and the parsed job/guide guidance. Do not change queue execution, checks,
states, or the meaning of a finding. Regenerate the jobs reference.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 0 | Autonomy | Yes | Both existing handoff choices remain available. |
| 1 | Five layers | Yes | Existing client and queue path unchanged. |
| 2 | Secrets | Yes | No `.env` access. |
| 3 | Model catalog | No | No model changes. |
| 4 | Docker first | Yes | Validate release in isolated infrastructure. |
| 5 | Writable path | Yes | No new Aria file write. |
| 6 | Soul | Yes | No soul/identity edit. |
| 7 | Free/commercial dependencies | Yes | No dependency added. |
| 8 | One source | Yes | Catalog remains the state authority; job text owns its prompt. |
| 9 | Retention | No | No store added. |
| 10 | LiteLLM | No | No model calls added. |

## Dependencies

None. E13-S300 edits a different block of the same job; integrate together.
E13-S305 separately makes explicit cross-ticket links available.

## Verification

In a remote-free isolated clone:

```bash
python -m pytest tests/unit/test_ticket_queue.py tests/unit/test_cron_jobs_agents_hold_their_tools.py -q
# EXPECTED: exit 0; default-review and explicit-done cases pass, plus new guidance tests.
python scripts/generate_reference_docs.py
python scripts/generate_reference_docs.py --check
# EXPECTED: exit 0; inspect all generated diffs.
git diff --check
# EXPECTED: exit 0, no whitespace errors.
```

These are deterministic contract checks, not proof a model will follow a
prompt. Report skips; deployment and live delegation remain unverified.

## Prompt for Agent

Work only in a remote-free clone. Read `prompts/sprint/execution-and-deploy.md`,
`aria_mind/cron_jobs.yaml:55-80`, `aria_skills/tickets/SKILL.md:81-96`,
`src/api/routers/ticket_queue.py:151-204,554-595`,
`aria_engine/tickets/tickets.yaml` executor/run-outcomes sections, and
`tests/unit/test_ticket_queue.py`. Confirm each before block. Add the contract
tests, apply both exact text replacements, regenerate references, and run the
verification. Respect constraints 0–10 and preserve explicit `done`; do not
access `.env`, production, models, or restart/deploy.
