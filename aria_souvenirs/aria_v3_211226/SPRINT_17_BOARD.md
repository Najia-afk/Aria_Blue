# Proposed Sprint 17 — Aria's goal-to-ticket work

> Superseded on 22 December 2026: this work is in use, except archive search by meaning, which is still held (503).

**Date:** 2026-12-21 | **Status:** In progress in an isolated integration clone; not deployed.
**Sprint goal:** make work easier for Aria to discover, hand off and explain to
Najia, without withdrawing tools or overruling Aria's judgment.

This is a focused successor proposal, not a replacement for the previously
planned Sprint 15/16 access and privacy work in
[`NEXT_SPRINTS.md`](../aria_v3_181226/NEXT_SPRINTS.md). Numbers are local
planning identifiers: check the live backlog for collisions before execution.
No production ticket, job, schedule or sprint row was created.

## Evidence and limits

The 2026-12-21 review traced the goal and ticket ORM, API, skills, prompts,
queue and dashboard, with read-only live snapshots. Of 1,010 observed tickets,
most were mirrored legacy goals; no children, queue entries, ticket schedules
or stored sprints were present. In the previous 24 hours the 11 recorded
ticket-skill calls were reads. This is a snapshot, not proof no write has ever
worked. The latest observed work-cycle attempt failed after two model
timeouts. An offline test-double reproduction showed an explicit `done`
handoff can close with no artifact and an unmet criterion; it was not a live
run.

These tickets do not certify the complete project or the live deployment. The
existing [E13-S296 goals-guide follow-up](sprint/E13-S296-goals-guide-stale-contract.md)
already covers stale guide prose; its correction is integrated in isolation.

## Backlog and waves

| Wave | Ticket | Priority | Points | State | Dependency / outcome |
|---|---|---:|---:|---|---|
| 1 | [E13-S300 — notice `todo` goal statuses](sprint/E13-S300-find-legacy-todo-goals.md) | P1 | 2 | Integrated, not deployed | No API filter semantic change. |
| 1 | [E13-S301 — review-first handoff guidance](sprint/E13-S301-review-delegation-evidence.md) | P1 | 1 | Integrated, not deployed | Explicit `done` stays available. |
| 1 | [E13-S303 — optional work owner](sprint/E13-S303-optional-work-owner.md) | P1 | 2 | Integrated, not deployed | No forced or automatic owner. |
| 1 | [E13-S304 — choose the goal/ticket authority](sprint/E13-S304-goal-ticket-source-decision.md) | P1 | 3 | Direction chosen | Najia chose ticket authority; [mapping and rollout](sprint/E13-S304-source-comparison-draft.md) remain open. |
| 2 | [E13-S302 — discover sub-tickets](sprint/E13-S302-discover-subtickets.md) | P1 | 3 | Integrated, not deployed | Independently reviewed and browser-tested; release validation remains. |
| 2 | [E13-S305 — link follow-up findings](sprint/E13-S305-link-followup-findings.md) | P2 | 2 | Integrated, not deployed | The relation is optional. |

**Total:** 13 points (including 3-point discovery), not an hours or delivery
promise. E13-S296 is separate and not included in the total.
E13-S304 is discovery, not an implementation-ready bridge ticket.

An agent-catalog read during execution showed 12 enabled agents; only `aria`
had the `tickets` skill. Najia selected `analyst`, `aria-local`, `aria_talk`,
`creator`, `devops`, `memory` and `rpg_master` for direct access. This addition
is declared in the isolated branch, but existing database rows have not been
changed. The [propagation plan](../../docs/operations/ticket-agent-access.md)
requires a fresh preflight and coordinated update; the isolated publisher is
unchanged.

## Persona review — synthesized from bounded, read-only agents

- **PO / Aria's autonomy:** no mandatory owner, forced delegation, automatic
  follow-up, hard completion veto, or tool removal. The optional `done` handoff
  remains; a defensible no-findings result can satisfy a research criterion.
- **Cron / QA reviewer:** `todo` status is distinct from a board column. A
  missing first-page candidate or failed API call must not be represented as a
  fully empty backlog. Prompt tests cannot prove model compliance.
- **Orchestration reviewer:** recommend the existing review handoff and show
  evidence for findings, no findings, and blocked/failed results. A finished
  turn is not proof of a met criterion.
- **API / UX reviewer:** direct-child discovery needs both ID forms, pagination
  and clear empty/error states. A proposed unfiltered lookup was rejected:
  hidden parent existence and existing UUID behavior must be preserved.
- **Data architect / skeptical lead:** the one-way mirror and split criteria
  are bigger than a UI fix. An authority and rollback decision precede any
  migration or bidirectional writes; a queue specialist is not an assigned owner.

These are review perspectives, not statements made by Aria and not a production
sign-off. No question was sent to her and no model quota was spent.

## Definition of done and execution

Each implementation is one ticket in a remote-free clone, with current source
and before blocks rechecked. E13-S300/E13-S301 share the cron file; E13-S301/E13-S303/E13-S305
touch the ticket guide or manifest. Integrate deliberately and run combined
focused checks; don't edit the live bind-mounted code. Respect constraints
0–10 in every ticket, report skips and failures, and run the prescribed host
and locked-version suites before release. Docker-first validation happens in a
safe isolated environment, not a test container beside production.

No deploy, migration, feature-flag switch, data backfill, model call, restart,
or live test has been performed for this sprint. A production rollout needs a
reviewed tag, operator approval, deploy runbook, backup where applicable, and
the operator notice to Aria. Run no model calls merely to validate planning.
