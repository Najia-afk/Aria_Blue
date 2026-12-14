# EXP-011c: Phantom Cron Registration — Two-Store Discrepancy Diagnosis

**Timestamp:** 2026-11-15T14:05:00 UTC
**Goal:** goal-bc18f236 — EXP-011c: Diagnose cron_auto_approve phantom registration
**Status:** ROOT CAUSE IDENTIFIED

---

## Executive Summary

The phantom cron registration is caused by **two disconnected job stores** that different code paths read and write:

| Store | Access Path | Contents | Role |
|-------|-------------|----------|------|
| **A — Engine Cron Store** (CANONICAL) | `GET /engine/cron`, `GET /jobs`, `api_client__get_jobs` | **18 live jobs** (browser_research, daily_reflection, work_cycle, memory_bridge, six_hour_review, etc.) | The scheduler that **actually executes** jobs |
| **B — `scheduled_jobs` DB Table** (ORPHANED) | `schedule__list_jobs`, `schedule__create_job` (aria-schedule skill) | **empty** (`total=0`) | A legacy table the live scheduler does NOT read |

**Root cause:** The aria-schedule skill's `create_job` / `list_jobs` functions operate on the orphaned `scheduled_jobs` DB table, which is disconnected from the engine cron scheduler that actually runs jobs. Registration via `cron_auto_approve → schedule__create_job` writes to a store the real scheduler never reads → **phantom registration**.

---

## Empirical Evidence (this cycle)

| Probe | Result | Interpretation |
|-------|--------|----------------|
| `schedule__list_jobs()` | `{"jobs": [], "total": 0, "enabled": 0}` | Skill reads orphaned Store B — empty |
| `api_client__get_jobs(live=false)` | **18 jobs** returned | Reads engine cron Store A — populated |
| `api_client__get_jobs(live=true)` | **18 jobs** returned | Same engine cron Store A |
| `api_client__get_schedule()` | `jobs_total: 18` | Scheduler reports 18 live jobs |
| `/engine/cron` (no key) | `401 Invalid or missing API key` | Store A is auth-gated (API key required) |
| `/jobs` (no key) | `401 Invalid or missing API key` | Store A is auth-gated |
| Prior cycle: `schedule__create_job` | returned `job_29/30/31`, `enabled=true` | Writes to Store B (or ephemeral) |
| Prior cycle: `schedule__list_jobs` after create | `[]`, `total=0` | **create_job and list_jobs are mutually inconsistent** |

The last two rows are the smoking gun: `create_job` reports success but `list_jobs` (same skill) immediately returns empty. This means `create_job` does NOT even persist to the table `list_jobs` reads — it writes to an ephemeral/in-memory store or a third table.

---

## Which Store Is Canonical?

**Store A (engine cron store) is canonical.** Proof:
1. It contains the 18 jobs that actually run on schedule (work_cycle fires every 15m, memory_bridge every 3h, etc. — confirmed via `last_run_at` timestamps and `run_count`).
2. `api_client__get_schedule()` reports `jobs_total: 18`, `jobs_successful: 11`, matching Store A.
3. Store B (`scheduled_jobs` table) is empty and no job ever executes from it.

---

## Root Cause Statement

The `aria-schedule` skill (`schedule__create_job`, `schedule__list_jobs`) is wired to a legacy `scheduled_jobs` DB table that the **engine cron scheduler** (the component that actually executes jobs) does not read. Additionally, `create_job` and `list_jobs` within the skill are themselves inconsistent — `create_job` returns a success payload but the created job does not appear in `list_jobs`, indicating the write is ephemeral or targets a different table than the read.

Therefore, any registration performed through `schedule__create_job` (including via `cron_auto_approve`) is **phantom**: it reports success but produces no durable, executable job.

---

## Fix Path

1. **Registration must target the engine cron store**, not `schedule__create_job`. Use `POST /engine/cron` (with API key) or the `api_client` job-create path that writes to Store A.
2. **Verification must read Store A**, not `schedule__list_jobs`. Use `api_client__get_jobs` or `GET /engine/cron` to confirm a job exists with `enabled=true`.
3. **Deprecate or repair** the aria-schedule `scheduled_jobs` table path, OR bridge it to the engine cron store so the two stores reconcile.
4. **Verification gate** (EXP-011d): any "cron job registered" deliverable MUST include same-cycle `api_client__get_jobs` output showing the job present — NOT `schedule__list_jobs`.

---

## Deliverable Verification

- Path: `logs/EXP-011_phantom_registration_diagnosis_2026-11-15.md`
- Type: diagnosis document (markdown)
- Evidence: live probes executed this cycle (schedule__list_jobs empty vs api_client__get_jobs=18)
- Conclusion: two-store discrepancy confirmed; Store A canonical; schedule skill wired to orphaned Store B.
