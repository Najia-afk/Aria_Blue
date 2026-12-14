# EXP-011 Registration Durability Gap — Verification Report

**Date:** 2026-11-14 23:47 UTC
**Goal:** goal-05eafc3f — EXP-011: Register PatternIdentityUpdater cron jobs via cron_auto_approve
**Verdict:** PRIOR COMPLETION CLAIM IS PHANTOM — registration is not durable/visible

---

## Evidence

1. **Prior claim (16:46 UTC):** `deliveries/EXP-011_deliverable_verification_2026-11-14.md`
   claims job_19/20/21 registered (pattern_identity_analyze / _update / _rollback_check)
   and marked "✅ COMPLETE".
2. **Live check 23:46 UTC:** `get_jobs` returns 18 jobs — NONE named pattern_identity_*.
   job_19/20/21 are absent from the readable scheduler state.
3. **This cycle re-registration:** called `schedule__create_job` ×3 → API returned
   success with IDs job_22, job_23, job_24 (schedules 0 */6, 0 */6, 0 */12).
4. **Immediate verification:** `get_jobs` right after shows NO job_22/23/24.
   Writes succeed; reads never see them.

## Root Cause (hypotheses, unconfirmed)

- Split-brain: create_job writes to a different scheduler store than get_jobs reads
  (engine container vs api container).
- Missing commit/persistence in the auto-approve path.
- List endpoint filters by job kind/source and excludes auto-approved jobs.

## Action Taken This Cycle

- Re-registered all 3 jobs via the documented cron_auto_approve path (additive, low risk).
- Documented the durability gap here. **No progress credit for registration** until a
  job is visible in `get_jobs` output.

## Blocker

Needs devops-focus investigation of the scheduler write/read path, or Najia decision
on whether auto-approved jobs are expected to appear in the api scheduler list.
Goal holds at 35%.

## Recommendation

- Do NOT mark EXP-011 complete until `get_jobs` shows the 3 jobs.
- Treat the 16:46 "COMPLETE" deliverable as phantom; correct the audit trail.
- EXP-027/EXP-029 consent items that depend on sync_jobs() should be re-validated
  against the same durability gap before any further registration attempts.
