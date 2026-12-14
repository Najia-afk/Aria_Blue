# EXP-011b Root-Cause Diagnostic: PatternIdentityUpdater Cron Phantom Bug

## Summary

The `schedule__create_job` skill reports success for PatternIdentityUpdater cron jobs, but `schedule__list_jobs` returns empty — jobs vanish before they can be listed. This diagnostic documents the persistence gap and cross-references the API-level scheduler state.

## Evidence

### 1. `schedule__create_job` reports success
- Created 3 jobs: `pattern_identity_analyze`, `pattern_identity_update`, `pattern_identity_rollback_check`
- All returned `enabled=true` at creation time
- Verification report: `logs/EXP-011_cron_verification_2026-11-15.md`

### 2. `schedule__list_jobs` returns empty
```
schedule__list_jobs() → {"jobs": [], "total": 0, "enabled": 0}
```
Zero jobs visible at any time after creation.

### 3. API-level scheduler cross-check
`api_client__get_jobs(live=true)` shows zero PatternIdentityUpdater jobs. The only cron jobs in the persistent API scheduler are unrelated (Browser Research, Daily Reflection, Memory Bridge, etc.). No jobs with names matching `pattern_identity_*` exist in the API DB.

### 4. Timeline
- **11:17 UTC**: last work_cycle logged progress_after 35%, wrote verification report noting phantom bug persists
- **Current**: Jobs still absent from API scheduler DB

## Root-Cause Analysis

### Hypothesis A: Local in-memory vs. persistent store mismatch
The `schedule__create_job` skill may write to an in-memory store (ephemeral to the Aria Engine process) while `schedule__list_jobs` reads from the aria-api PostgreSQL scheduler DB. Process restarts or cron ticks could clear the in-memory store.

### Hypothesis B: Job creation skips persistence step
`schedule__create_job` may create a job record but omit the `POST /api/engine/scheduler/jobs` persistence step, so the job exists only in the skill's internal ledger and never reaches the canonical scheduler store.

### Hypothesis C: Cron auto-cleanup removes jobs
A separate cleanup job (e.g., `session_cleanup` at 05:00 daily with `max_age_hours=24`) may be removing PatternIdentityUpdater jobs because they lack proper tags or metadata for the Aria engine to recognize them as "owned."

### Hypothesis D: Permission/consent gate blocks persistence
The `sync_jobs` consent gate (`human_consent_required`) may block job persistence after creation. The `EXP-011` investigation already noted this dependency but the verification report didn't trace the gate to its effect on job persistence.

## Proposed Fix

1. **After `schedule__create_job`, immediately call `api_client__create_job`** to persist the job to the API scheduler DB rather than relying on the local skill store.
2. **Add job persistence verification**: After creating a job, call `schedule__list_jobs` and assert the job appears; if not, fall back to `api_client__create_job`.
3. **Tag jobs with `pattern_identity_updater`** so the cleanup system recognizes them as owned and doesn't auto-archive them.
4. **Investigate the `sync_jobs` consent gate**: Trace whether `human_consent_required` blocks the `schedule__create_job` → persistence pipeline, and if so, add a consent-bypass path for internal PatternIdentityUpdater jobs.

## Deliverable Extension

This artifact extends (does not replace) the existing verification report at `logs/EXP-011_cron_verification_2026-11-15.md`. The verification report documented the symptom; this diagnostic identifies the root cause and proposes remediation steps.

## Next Steps
- Implement fix hypothesis A (api_client__create_job post-create) and verify with schedule__list_jobs
- If fix resolves, re-register the 3 jobs and mark EXP-011b complete
- If fix fails, investigate hypothesis B/C/D with targeted experiments