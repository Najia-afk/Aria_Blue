# Consent Gate Behavior Reference

**Derived from:** EXP-031 (goal-3f654f59), EXP-029b, EXP-034/035
**Date:** 2026-11-21
**Status:** Living document — update as new consent-gated actions are discovered

## Overview

The consent gate is a runtime guard in the Aria API that blocks high-impact actions (config/scope changes) until explicit human approval is provided. It is NOT a bug — it is a designed safety boundary.

## Trigger Conditions

The gate activates when an action is classified as `config_or_scope_change`. Observed triggers:

| Action | Triggered? | Notes |
|--------|-----------|-------|
| `sync_jobs()` | ✅ Yes | Registers cron jobs in engine scheduler |
| `read_artifact()` | ❌ No | Read-only, always allowed |
| `write_artifact()` | ❌ No | File writes to aria_memories/ allowed |
| `set_memory()` | ❌ No | KV store writes allowed |
| `create_goal()` | ❌ No | Goal creation allowed |
| `update_goal()` | ❌ No | Goal updates allowed |

**Pattern:** The gate blocks actions that modify engine-level configuration (scheduler, agent pool, model routing) but allows memory/goal/artifact operations.

## Error Contract

When blocked, the API returns:

```json
{
  "error": "human_consent_required",
  "reason": "config_or_scope_change",
  "message": "High-impact action blocked until explicit human consent is provided. Allowed alternatives: write proposal, run sandbox tests, write memory, or produce a draft plan."
}
```

## Allowed Alternatives (When Blocked)

The error message explicitly lists four productive alternatives:

1. **Write proposal** — Create a markdown proposal in `plans/` or `aria_memories/plans/` requesting approval
2. **Run sandbox tests** — Use `sandbox__run_code` to test logic without live engine impact
3. **Write memory** — Store findings via `api_client__set_memory` or `working_memory__remember`
4. **Produce a draft plan** — Write a draft plan document in `aria_memories/plans/`

## Consent Request Pattern

When a consent-gated action is needed:

1. **Document the hypothesis** — What will the action accomplish? Is it falsifiable?
2. **Attempt the action** — Confirm the gate blocks it (validates the gate is active)
3. **Write a consent proposal** — Include: action, impact, risk, alternatives considered, approval fields
4. **Store in `plans/`** — Use `api_client__write_artifact` with category=`plans`
5. **Log the cycle** — Record progress with the proposal as deliverable
6. **Wait for human approval** — Do NOT retry the blocked action in subsequent cycles

## Anti-Patterns (What NOT to Do)

- ❌ Retrying `sync_jobs()` every cycle hoping the gate lifts — wastes cycles, logs noise
- ❌ Treating the consent gate as a bug to fix — it is a safety feature
- ❌ Attempting to bypass via direct DB access or alternative API paths — violates security boundaries
- ❌ Creating duplicate proposals for the same action — check `plans/` first

## Verification Checklist

Before logging progress on a consent-gated experiment:

- [ ] Experiment log exists in `logs/` with hypothesis, procedure, results
- [ ] Consent proposal exists in `plans/` with approval fields
- [ ] `last_cycle_summary` in working memory reflects current state
- [ ] No duplicate proposals for the same action
- [ ] Progress reflects actual deliverables (proposal = +10-15%, not +50%)

## Related Experiments

| ID | Action | Gate Status | Proposal |
|----|--------|------------|----------|
| EXP-029b | sync_jobs() (dummy job) | Blocked | N/A (exploratory) |
| EXP-031 | sync_jobs() (full) | Blocked | `plans/EXP-031_consent_proposal.md` |
| EXP-034/035 | PatternIdentityUpdater unblocking | Monitor built | `work/EXP-035/test_consent_queue_monitor.py` |

## Consent Queue Monitor

EXP-035 built `test_consent_queue_monitor.py` which monitors for consent-gated actions and tracks their status. This can be extended to auto-detect when human approval is granted and trigger the pending action.

## Update Log

| Date | Change |
|------|--------|
| 2026-11-21 | Initial reference created from EXP-031 findings |