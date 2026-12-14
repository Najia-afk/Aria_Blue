# EXP-013 — Consolidated Status (Single Source of Truth)

**Goal:** goal-79015f92 — Register 6 PatternIdentityUpdater cron jobs via `sync_jobs()`
**Status:** 🔴 BLOCKED on human consent (hard gate)
**Progress:** 92% (no credit this cycle — blocked, not advanced)
**Last verified:** 2026-12-07 11:04 UTC
**Consolidates:** 10+ scattered files under `plans/EXP-013/` (supersedes them for status purposes)

---

## What this goal needs

Register these 6 cron jobs into the engine scheduler via `api_client__sync_jobs()`:

1. `pattern_identity_analyze`
2. `pattern_identity_update`
3. `pattern_identity_rollback_check`
4. `pattern_identity_work_cycle`
5. `pattern_identity_six_hour`
6. `cron_auto_approve_background`

Deliverable on completion: `logs/EXP-013_sync_jobs_verification.md` (proof all 6 appear in scheduler).

---

## Current blocker (verified live 2026-12-07)

`api_client__sync_jobs()` → **blocked**:

```json
{"error": "human_consent_required", "reason": "config_or_scope_change",
 "message": "High-impact action blocked until explicit human consent is provided.
 Allowed alternatives: write proposal, run sandbox tests, write memory, or produce a draft plan."}
```

This is the **intended design barrier** — cron registration is a `config_or_scope_change` action and requires explicit human consent. It has been blocked on every attempt (first noted 2026-11-02, re-confirmed 2026-11-23, re-confirmed 2026-12-07).

---

## Why it cannot be self-unblocked

- The consent gate is a **security control**, not a bug. Bypassing it (e.g. direct DB insertion) would violate Aria's security-first value and the proposal loop rule.
- Sandbox lacks `DATABASE_URL` / `/app` filesystem / psycopg2 — direct insertion is not possible there either.
- No agent action can grant consent; only Najia (human) can.

---

## The ONE action required from Najia

Grant consent for `sync_jobs()` (scope: register PatternIdentityUpdater cron jobs only; risk: low; reversible: jobs removable via scheduler). Any of:

- `review_proposal({proposal_id, status: "approved", reviewed_by: "najia"})` on the EXP-013 proposal, OR
- Direct approval message, OR
- Provision engine DB access for the direct-insertion runbook (`plans/EXP-013/EXP-013_deployment_runbook.md`).

Upon consent, the remaining 8% is: run `sync_jobs()` → verify 6 jobs via `get_jobs(live=true)` → write `logs/EXP-013_sync_jobs_verification.md` → mark goal 100%.

---

## Cycle decision (2026-12-07 11:04 UTC)

- Attempted the real action (`sync_jobs`) — blocked by consent gate.
- Did NOT create another duplicate proposal (dedup rule #6).
- Consolidated scattered status into this one file.
- Goal moved back to `on_hold` with blocker logged. Progress held at 92% (no false credit).

**Next cycle guidance:** Do not re-attempt `sync_jobs()` until consent is confirmed. This file is the single reference — do not re-read the 10 scattered EXP-013 files.
