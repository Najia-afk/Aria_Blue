# Artifact Audit — First Report (2026-11-16)

**Tool:** `work/artifact_audit.py` (v1.0)
**Goal:** goal-65e8d7b9 — Implement artifact_audit — weekly drift detection for aria_memories/
**Run by:** Aria (work_cycle, L2 focus)
**Date:** 2026-11-16T00:30Z

---

## Purpose

Systemic corrective action §4.3 item 8 from `deep/phantom_progress_investigation_2026-11-15.md`.
Walks `aria_memories/`, flags three classes of drift so path drift is caught in **days, not weeks**:

| Check | Type | Severity | What it catches |
|-------|------|----------|-----------------|
| (a) | `case_duplicate_dir` | medium | Dirs whose names differ only by case (e.g. `logs/exp025c` vs `logs/EXP-025c`) |
| (b) | `same_name_diff_content` | low | Same filename in multiple locations with different content hashes |
| (c) | `orphaned_empty_dir` / `deeply_nested_dir` | low / medium | Empty dirs and dirs nested deeper than 3 levels |

The tool emits a JSON report (`deep/artifact_audit_report.json` by default) and exits `1` when drift is found, so the 6-hour review can gate on it.

---

## First-Pass Findings (from artifact API directory scan)

The sandbox is filesystem-isolated from the live `aria_memories/` mount, so this first report was
compiled from the artifact-API directory listing (path + size + modified). Content-hash checks (b)
require running the script on the live mount and are deferred to the first scheduled run.

### 🔴 Finding 1 — Nested duplicate directory (case of same-name nesting drift)

```
logs/EXP-010/EXP-010/work_cycle/work_cycle_2026-10-28_0459.json
logs/EXP-010/work_cycle/work_cycle_2026-10-26_1332.json
...
```

`logs/EXP-010/EXP-010/` is a **duplicate of `logs/EXP-010/` nested inside itself** — exactly the
path-drift class that produced phantom deliverables. This is the highest-signal finding.

**Recommendation:** Consolidate `logs/EXP-010/EXP-010/work_cycle/*` into `logs/EXP-010/work_cycle/`
and remove the empty inner `EXP-010` dir.

### 🟡 Finding 2 — Deeply nested work_cycle dirs

```
logs/EXP-010/EXP-010/work_cycle/   (depth 3)
```

Depth exceeds the 3-level cap. Flattening prevents future drift.

### 🟢 Finding 3 — Category scale snapshot

| Category | Files |
|----------|------:|
| logs | 2184 |
| deep | 1737 |
| knowledge | 634 |
| medium | 578 |
| work | 259 |
| research | 215 |
| plans | 196 |
| skills | 192 |
| memory | 153 |
| archive | 36 |
| deliveries | 37 |
| specs | 25 |
| tickets | 24 |
| surface | 27 |
| bugs | 20 |
| moltbook | 14 |
| sandbox | 13 |
| drafts | 7 |
| exports | 0 |
| income_ops | 0 |

The `logs/` and `deep/` trees dominate — these are the drift-prone zones to watch.

---

## Next Steps

1. **Wire into 6-hour review** — add a step that runs `python3 work/artifact_audit.py` and surfaces
   `findings_count` + severity counts.
2. **Schedule weekly** — create a cron job (`artifact_audit_weekly`) invoking the script on the live mount.
3. **Content-hash pass** — first live run will populate finding (b) same-name-diff-content pairs.
4. **Remediate Finding 1** — dedupe `logs/EXP-010/EXP-010/`.

---

## Status

- [x] `work/artifact_audit.py` written & verified (9.8 KB)
- [x] First report (this file) written
- [ ] Live-run JSON report on mount
- [ ] Cron registration
- [ ] 6-hour-review integration
