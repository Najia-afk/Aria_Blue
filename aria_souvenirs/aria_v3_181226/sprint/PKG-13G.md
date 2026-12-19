# PKG 13-G — Search and ingest that do what they say
Points 11 · Budget 130 tool calls · Restart `aria-api`, `aria-engine` · Review: none · Model: routine

1. **S-160 (5).** `unified_search` backends, knowledge-graph search by words, contract tests, result
   counts in telemetry (R1-F10, R2-F7, R2-F12).
2. **S-159 Souvenir ingest (3).** Scheduled, chunked (it reads past 6,000 characters of a file),
   importance above the recall floor, and an include list so a folder can be held back (Z-07): from
   `aria_v3_181226` only `SOUVENIR_181226.md` and `INDEX.md` are eligible. This package does not call
   the ingest. A retired page never goes under `aria_souvenirs/` (B-112).
3. **S-163 (3).** Seeding stores outcomes, not 500-character headers (R2-F3).

**Clean-up rule.** State what replaces or removes the chunks of a file that changed.
**Read first.** `REVIEW-1-memory-architecture.md` (F7, F10), `REVIEW-2-memory-data-quality.md` (F3, F7,
F12, F16), `aria_skills/unified_search/`, `aria_skills/knowledge_graph/`, `src/api/routers/memories.py`,
the knowledge router, the ingest module (grep `memory_file_ingest`), the seed job text in
`aria_mind/cron_jobs.yaml`.
**Lead checks after deploy.** 13-F's runner: score not lower than the baseline. 0 semantic rows from
the held folders.
