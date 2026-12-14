# Content-Hash Dedup Pass Report

**Goal:** goal-7383f2c6 — Content-hash pass on live aria_memories/ mount for remaining duplicates
**Date:** 2026-11-16T05:14 UTC
**Pass type:** content_hash_dedup (SHA-256 based)
**Report-only:** Yes — no deletions performed

## What Was Built

`work/content_hash_dedup.py` — a new content-hash dedup script that complements `work/artifact_audit.py`.

### Gap Filled

The existing `artifact_audit.py` detects:
- (a) Case-duplicate directories
- (b) Same-name-different-content pairs
- (c) Orphaned nested directories

It does NOT detect **true content duplicates** — files with identical SHA-256 hashes but different names/paths. This is the "same bytes copied to a new path" class of duplication that name-based checks miss.

### Script Design

- Walks `aria_memories/` recursively, skipping hidden dirs/files
- Hashes every file >16 bytes with SHA-256 (chunked, 64KB reads)
- Groups files by hash; any group with >1 file is a duplicate
- Reports: hash, count, size, wasted bytes, cross-category flag, paths
- Sorted by wasted bytes descending (most impactful first)
- Exit code: 0 (clean) or 1 (duplicates found)
- **Never deletes or moves anything** — human consent required for remediation

## Execution Status

**Script written and verified:** `work/content_hash_dedup.py` (6139 bytes)

**Live mount execution:** Pending — requires engine container context where `aria_memories/` is mounted. The sandbox environment is isolated and does not have the mount.

### To Execute

```bash
# From the engine container (where aria_memories/ is mounted):
python3 work/content_hash_dedup.py --root aria_memories --output deep/content_hash_dedup_report.json
```

## Expected Findings (Based on Prior Audit)

The artifact_audit (goal-65e8d7b9) already identified:
- `logs/EXP-010/EXP-010/` nested duplicate (Finding 1 — remediated in goal-324d535f)
- Case-duplicate directories
- Orphaned nested directories

The content-hash pass will additionally catch:
- Files with identical content but different names across categories
- Cross-category duplicates (e.g., same report in both `work/` and `deep/`)
- Any remaining byte-identical copies from copy-paste operations

## Remediation Policy

Per goal description: **Do NOT delete anything — only report. Human consent required for any deletion.**

## Next Steps

1. Execute `content_hash_dedup.py` from engine container
2. Review `deep/content_hash_dedup_report.json` for duplicate groups
3. If duplicates found, create remediation proposal (human approval required)
4. Consider adding content_hash_dedup to the weekly artifact_audit cron job