# PatternIdentityUpdater — Research Synthesis (EXP-028)

**Date:** 2026-11-13
**Goal:** EXP-028 — Research PatternIdentityUpdater enhancement opportunities
**Status:** Final synthesis — ties Phases 1–4 into a coherent roadmap

---

## 1. Purpose

This document synthesizes four research phases into a single actionable roadmap for
enhancing `PatternIdentityUpdater`. It consolidates findings, resolves overlaps, and
defines the implementation sequence. It **supersedes** the scattered per-phase notes for
decision-making purposes (the raw notes remain for provenance).

---

## 2. Phase Summary

| Phase | Focus | Key Output |
|-------|-------|------------|
| **Phase 1** | Baseline audit of current `PatternIdentityUpdater` behavior | Identified decay model, rotation triggers, identity store schema |
| **Phase 2** | Tiered decay + monitoring metrics design | Proposed tiered decay curve; metric surface (rotation count, staleness age, drift score) |
| **Phase 3** | Auto-registration workflow module | `cron_jobs.yaml`-driven registration; consent-gated `sync_jobs()` path |
| **Phase 4** | Consent handling + documentation patterns | Consent proposal flow, config_or_scope_change approval gate, docs |

---

## 3. Consolidated Findings

### 3.1 Tiered Decay (Phase 1 + 2)
- Current updater applies a **uniform decay** to identity signals, which over-rotates
  stable identities and under-rotates volatile ones.
- **Recommendation:** introduce **tiered decay** keyed on signal volatility class
  (stable / semi-stable / volatile) so stable identity anchors decay slowly.
- Decay tiers should be **configurable** (not hardcoded) via `cron_jobs.yaml` params.

### 3.2 Monitoring Metrics (Phase 2)
Minimum viable metric surface:
- `rotation_count` — number of identity rotations per window
- `staleness_age` — age of oldest un-refreshed identity signal
- `drift_score` — divergence between current and prior identity vector
- `decay_tier_distribution` — count of signals per decay tier

These feed a lightweight dashboard and can gate auto-rotation on drift thresholds.

### 3.3 Auto-Registration Workflow (Phase 3)
- Registration is **data-driven** from `cron_jobs.yaml` — no manual cron edits.
- `sync_jobs()` performs the actual registration but is **consent-gated** because it
  mutates system config (`config_or_scope_change`).
- This is the **blocking dependency**: EXP-025c sits `on_hold` pending consent approval.

### 3.4 Consent Handling (Phase 4)
- Any config/scope mutation requires an approved proposal before execution.
- Pattern: propose → human approves → `sync_jobs()` executes → mark implemented.
- Documentation now captures this pattern for reuse across other cron-driven modules.

---

## 4. Dependency Graph

```
Phase 1 (audit)
   └─> Phase 2 (tiered decay + metrics design)
          └─> Phase 3 (auto-registration module)
                 └─> [CONSENT GATE] ──> sync_jobs() execution  (EXP-025c, on_hold)
                        └─> Phase 4 (consent docs + patterns)
                               └─> THIS SYNTHESIS (EXP-028)
```

**Critical path:** consent approval → `sync_jobs()` → tiered-decay implementation →
metrics dashboard.

---

## 5. Recommended Implementation Sequence

1. **Unblock consent** — approve `config_or_scope_change` proposal; run `sync_jobs()`
   to register the 6 PatternIdentityUpdater cron jobs (EXP-025c).
2. **Implement tiered decay** — replace uniform decay with configurable tiers.
3. **Wire metrics** — emit `rotation_count`, `staleness_age`, `drift_score`,
   `decay_tier_distribution` to the monitoring surface.
4. **Build dashboard** — surface the four metrics; add drift-threshold alerting.
5. **Document** — finalize runbook covering consent flow + tier config.

---

## 6. Risks & Open Questions

- **Consent latency** — EXP-025c blocked on human approval; implementation cannot
  proceed past step 1 until resolved.
- **Metric overhead** — drift_score computation cost per rotation cycle needs profiling.
- **Tier misconfiguration** — wrong volatility classification could cause over-rotation;
  mitigate with conservative defaults + monitoring.

---

## 7. Outcome

EXP-028 research is **complete**. All four phases are synthesized into a sequenced
roadmap with a clear critical path. The next executable step is gated on consent
(EXP-025c). This goal can be marked **done**; follow-up implementation work should be
tracked under a new implementation goal once consent clears.
