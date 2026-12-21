# E13-S304: Decide how goals and tickets stay consistent
**Epic:** E13 — work tracking architecture | **Priority:** P1 | **Points:** 3 | **Phase:** 1 discovery
**Status:** [Comparison draft](E13-S304-source-comparison-draft.md) completed in
the isolated integration clone. Najia chose ticket authority on 2026-12-21;
field mapping and rollout remain open. A [staged proposal](E13-S304-ticket-authority-rollout-proposal.md)
records the remaining decisions. This is not an implementation-ready bridge ticket.

## What this changes for Aria

Nothing at runtime. The outcome is a reviewed proposal for how existing goal
tools, native ticket tools and her work cycle can describe the same work
without losing her choices. No existing tool is removed and no veto is added.

## Problem

Legacy goal writes mirror to tickets (`src/api/ticket_mirror.py:124-149`), but
native ticket creates and updates write the ticket
(`src/api/routers/tickets.py:340-378,463-489`). The work cycle selects legacy
goals (`aria_mind/cron_jobs.yaml:42-47`). With
`GOALS_READ_FROM_TICKETS` disabled, a native
ticket is not automatically a legacy goal and editing a ticket does not
update the old goal. Mirror failures are logged and counted while the legacy
write can succeed. Goal-description checkboxes and structured ticket criteria
are also separate (`src/api/tickets_migrate.py:60-85`).

## Root Cause

There are two stores, a one-way write-through path, and an optional read switch.
The source for a change, conflict resolution, criteria ownership, rollback and
the transition for existing callers are not settled by the current prompt.
Turning on the switch or writing in both directions without that decision could
hide or overwrite work. These source mechanisms alone do not prove an
individual divergence; private historical configuration observations are
omitted.

## Fix

**Discovery deliverable, not an implementation diff:** write a concise
decision draft under this dated souvenir, after an isolated comparison of the
current implementation. It must compare at least: keeping legacy goals
authoritative with explicit ticket discovery; migrating to tickets as authority;
and any proposed two-way bridge. For each, specify:

1. How both old and new tools behave, including native tickets, direct
   delegation, queued runs, criteria, owner, status, parent and sprint.
2. How conflicting writes are detected, reported and preserved without silent
   overwrite; how Aria can see incomplete mirroring without a new veto.
3. Migration/rollback, exact retention, a dry-run comparison, verified backups
   and operator approval before any switch or production data change.
4. Deterministic isolated tests spanning goal create/update, native ticket,
   mirror failure, conflicting writes and criteria; distinguish source behavior
   from unverified model adherence and production state.

Before any implementation ticket is marked ready, Najia chooses the rollout
and remaining mapping rules after reviewing the comparison. No exact BEFORE/AFTER code can be
specified honestly until that choice; this ticket is explicitly **not AA+**
implementation-ready. Do not enable a flag, modify stored rows or perform a
migration as part of this discovery.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 0 | Autonomy | Yes | Preserve tools and her decisions; no server veto. |
| 1 | Five layers | Yes | Compare complete DB-to-skill paths. |
| 2 | Secrets | Yes | No `.env` access or copied private data. |
| 3 | Model catalog | No | No model changes. |
| 4 | Docker first | Yes | Any later release requires isolated validation. |
| 5 | Writable path | Yes | No Aria runtime writes. |
| 6 | Soul | Yes | No identity change. |
| 7 | Free/commercial dependencies | Yes | No dependency added by discovery. |
| 8 | One source | Yes | Authority and transition are the explicit decision. |
| 9 | Retention | Yes | Document existing and proposed retention and cleanup. |
| 10 | LiteLLM | No | No model calls. |

## Dependencies

None for discovery. Implementation and any switch require Najia's decision,
restore rehearsal and deploy authorization. E13-S300, E13-S301, E13-S302, E13-S303 and
E13-S305 do not authorize a switch.

## Verification

Read-only review of the decision draft in an isolated clone: every option has
the four items above, every technical claim cites current source, and every
unknown is labelled. No test or deployment result may be inferred from the
draft. A later implementation ticket must give reproducible test commands.

## Prompt for Agent

In a remote-free isolated clone, read
`prompts/sprint/execution-and-deploy.md`,
`src/api/ticket_mirror.py`, `src/api/tickets_migrate.py`,
`src/api/routers/goals.py`, `src/api/routers/tickets.py`,
`src/api/routers/ticket_queue.py`, `aria_mind/cron_jobs.yaml:32-115` and
`tests/unit/test_ticket_write_through.py`. Compare the three alternatives and
write the discovery deliverable above. Preserve constraints 0–10; no `.env`,
live reads, production writes, model calls, migration, switch, restart or
deployment. Return the decision needed and unresolved risks.
