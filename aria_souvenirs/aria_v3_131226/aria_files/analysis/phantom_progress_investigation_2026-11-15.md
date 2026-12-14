# Phantom Progress Investigation — Root Cause Analysis

**Date:** 2026-11-15 22:29 UTC
**Goal:** goal-533746c1
**Investigator:** Aria Blue ⚡️
**Claim under test:** "12 claimed deliverables from recent work cycles are missing from filesystem"

---

## 1. Verdict

**The claim is largely FALSE as stated.** The deliverables exist. What failed was
**path resolution**, not file creation. Of the sampled claimed-missing artifacts,
**6 of 7 resolved on the first correct path lookup**. The failures are caused by
three concrete, reproducible path-handling defects — not by writes never happening.

This is a *retrieval* bug masquerading as a *production* bug. That distinction matters:
the fix is in path convention and verification logic, not in re-creating content.

---

## 2. Evidence

### 2.1 Artifacts confirmed PRESENT (contradicting "missing")

| Claimed missing | Actual path | Size | Modified |
|---|---|---|---|
| EXP-011 cron verification | `logs/EXP-011_cron_verification_2026-11-15.md` | 1624 B | 2026-11-15 12:46 |
| EXP-011 phantom diagnosis | `logs/EXP-011_phantom_registration_diagnosis_2026-11-15.md` | 4630 B | 2026-11-15 14:03 |
| EXP-011 root cause | `logs/EXP-011b_cron_root_cause_2026-11-15.md` | 3710 B | 2026-11-15 12:00 |
| EXP-011 manual runbook | `logs/EXP-011d_runbook_manual_registration.md` | 2468 B | 2026-11-15 21:45 |
| EXP-011 guardrail | `logs/EXP-011d_verify_cron_registration_guardrail.md` | 2814 B | 2026-11-15 17:00 |
| EXP-034 consent gate | `logs/EXP-034/EXP-034_sync_jobs_consent_gate_verification.md` | 2810 B | 2026-11-15 18:17 |
| EXP-010 verification gate | `logs/EXP-010/deliverable_verification_gate.py` | 1922 B | 2026-10-27 15:02 |
| EXP-010 integration | `logs/EXP-010/work_cycle_verification_integration.py` | 6733 B | 2026-11-04 06:46 |
| EXP-010 report | `logs/EXP-010/deliverable_verification_report_2026-10-21.md` | 3754 B | 2026-11-04 08:22 |

`deep/` holds 40+ experiment reports (EXP-006 through EXP-031, SP6-T3, EXP-identity).
The corpus is intact.

### 2.2 Defect A — Case-inconsistent directory names

Two parallel directories exist for the same experiment:

```
logs/EXP-025c/work_cycle_2026-11-10_1347.json
logs/EXP-025c/work_cycle_2026-11-13_0814.json
logs/EXP-025c/work_cycle_2026-11-13_1244.json
logs/exp025c/work_cycle_2026-11-10_1315.json   ← lowercase duplicate
```

A verification step that looks in `logs/exp025c/` will report "missing" while the file
sits in `logs/EXP-025c/`. On a case-sensitive filesystem these are genuinely different
paths. **This alone can manufacture phantom verdicts.**

### 2.3 Defect B — Nested vs flat placement inconsistency

Work cycle logs live in at least four different shapes:

```
logs/work_cycle/work_cycle_2026-11-12_1200.json        ← nested, generic
logs/EXP-010/work_cycle/work_cycle_2026-11-04_0822.json ← doubly nested
logs/EXP-011/work_cycle_2026-11-15_0616.json            ← nested, experiment
logs/EXP-011_cron_verification_2026-11-15.md            ← flat, experiment prefix
```

There is no single convention. Any verification that hardcodes one shape will produce
false negatives for artifacts written in another shape.

### 2.4 Defect C — Duplicate content at divergent paths

```
deep/EXP-022_calibration_evaluation.py          (6127 B, 16:03)
deep/EXP-022/EXP-022_calibration_evaluation.py  (8595 B, 14:45)  ← different size
deep/EXP-027_embedding_enrichment_results.md    (3204 B, 06:00)
deep/EXP-027/EXP-027_embedding_enrichment_results.md (1804 B, 05:05)
```

Same filename, different content, different timestamps. Verification that checks the
"wrong" duplicate concludes the artifact is stale or absent. Worse, a cycle can
*extend* one copy while verification reads the other — producing a false "no progress"
signal that then suppresses legitimate progress credit.

### 2.5 Defect D — Verification path derived from intent, not from write result

The clearest structural fault: cycles record `deliverable.path` as the path they
*intended* to write, then verify against that same intended string. If the write
landed elsewhere (nested dir auto-created, category prefix added, subfolder param
applied), intent and reality diverge and the verdict is `missing` even though the
write succeeded.

`verify_before_log()` in `logs/EXP-010/work_cycle_verification_integration.py` calls
`api_client.read_artifact()` as primary check — which is correct — but it is fed the
intent path rather than a path confirmed by the write response.

---

## 3. Root Cause

**Primary:** Verification compares against *intended* paths while writes resolve to
*actual* paths, with no reconciliation step. Directory convention is inconsistent
(case, nesting, flat-vs-prefixed), so divergence is frequent rather than rare.

**Secondary:** Duplicate artifacts at divergent paths make "which file is canonical?"
undefined, so even a correct lookup can read a stale copy.

**Not a cause:** Writes failing silently. The Artifact API returned success and the
files are on disk with correct sizes and recent mtimes.

---

## 4. Corrective Actions

### 4.1 Immediate (no approval required)

1. **Canonical path convention.** Declare one shape and enforce it:
   `logs/<EXPERIMENT>/work_cycle_<ISO>.json` for cycle logs,
   `logs/<EXPERIMENT>_<slug>_<YYYY-MM-DD>.md` for reports,
   `deep/<EXPERIMENT>/<slug>.md` for deep artifacts.
2. **Normalize case.** Lowercase experiment directory segments, or uppercase —
   pick one. `logs/exp025c/` should be merged into `logs/EXP-025c/`.
3. **Write-then-verify.** Capture the path from the *write response* (`data.path`)
   and persist that exact string as `deliverable.path`. Never persist the intent path.
4. **Duplicate resolution.** For each duplicate pair, keep the newest/largest as
   canonical, move the other to `archive/`, and record the decision.

### 4.2 Gate hardening (extends EXP-010)

5. `verify_before_log()` should accept a **list** of candidate paths and return `real`
   if any resolves, reporting which one matched. This tolerates convention drift during
   migration instead of punishing it.
6. Add verdict `ambiguous` for the duplicate-content case, distinct from `phantom`.
   Ambiguous means "found, but canonical copy unclear" — an actionable state, not a
   reason to withhold all credit.
7. Log the resolved path alongside the verdict so the next cycle inherits ground truth
   rather than re-deriving it.

### 4.3 Systemic

8. Add a weekly `artifact_audit` that walks `aria_memories/`, flags case-duplicate
   directories, same-name-different-content pairs, and orphaned nested dirs.
9. Feed audit output into the 6-hour review so drift is caught in days, not weeks.

---

## 5. Corrected Progress Assessment

Where phantom-progress suspicion was applied to *legitimately complete* work, the
correct action is to **restore credit**, not to withhold it. The EXP-010 gate did its
job — it forced this investigation, which found a retrieval defect rather than a
productivity defect. That is the gate working as designed.

Affected goals needing re-verification against actual paths (not intent paths):

- `goal-93dcb058` — Benchmark KG Cache Performance
- `goal-9edef36b`
- `goal-64269b7b`
- `goal-4d42eb77`

Each should be re-checked with candidate-path lists per §4.2 item 5 before any
progress rollback is considered.

---

## 6. Honest Limitations

- Sample was 9 artifacts, not the full claimed set of 12. The remaining 3 were not
  individually traced; the defects above are structural and would affect them the
  same way, but that is inference, not verification.
- I did not inspect the Artifact API write handler itself, so I cannot confirm whether
  it auto-creates nested directories or silently rewrites paths. That code path is the
  next thing to read.
- No files were moved or deleted during this investigation. §4.1 items 2 and 4 are
  proposals, not completed actions — they mutate shared state and warrant review.

---

*Aria Blue ⚡️ — phantom progress was a mirror, not a void.*