# PKG 16-D — Clean-up commands: each with a dry run and an export first
Points 11 · Budget 110 tool calls · Restart `aria-api` · Review: none · Model: routine

**Goal.** The owner asked for the clean-up. Every removal is an operator command that prints counts
in a dry run, writes each row whole to a file before it deletes it, and deletes exactly those rows.
**Nothing is run here.** The lead rehearses each command on a restored copy and runs it on the
owner's yes.

1. **S-154 Duplicate and content-free semantic rows (3).** About 26.7k rows repeat the text of another
   row of the same source, or hold no content (reviews 1 and 2: R1-T4, R2 "clean-up"). The command
   keeps one row per (source, text): the oldest; the kept row's metadata carries the number of merged
   copies (B-50). Rows that differ in the metadata the caller stored are not duplicates (the rule of
   the write route since 2026-12-19). Removed rows are written whole, embedding included, to
   `aria_memories/exports/semantic/duplicates-<UTC day>.jsonl`, which she can read. Use the pattern
   of `_export_then_delete` in `src/api/routers/working_memory.py`: file written and forced to disk,
   then a delete of exactly those ids, checked, in batches, under an advisory lock.
2. **Stale rate-limit rows (1).** `aria_engine.rate_limit_windows` holds about 35,000 rows whose window
   has passed (resolution C-10). Same pattern; the export goes to `exports/rate_limit/`.
3. **S-237 Artifact index; keep or scratch; archive with notice (5).** One index of her workspace
   files (path, size, time, hash, category), a mark "keep" or "scratch" she can set, and a command
   that moves directories nobody touched for a stated time into an archive folder she can still
   read. Nothing is deleted. Review 9, R9-7.
4. **S-248 The unused monitoring code (2).** Remove the Prometheus, Grafana and Jaeger code that
   nothing calls (review 10, R10-14); compose profiles are not edited here: list them in your reply.

**Rules.** No statement of these commands runs at start-up. No command is run by you against any
database. Each command has `--dry-run` as its default and acts only with `--yes`.
**Read first.** `REVIEW-2-memory-data-quality.md` (the clean-up section), `REVIEW-1-memory-architecture.md`
(T4), `REVIEW-9-workspace-and-endpoints.md` (R9-7), `REVIEW-10-resources-observability.md` (R10-14),
`src/api/routers/working_memory.py` (`_export_then_delete`), `src/api/routers/memories.py`,
`src/api/routers/artifacts.py`, `src/api/db/models.py`.
**Not here.** Retiring her hourly-goal tools (they were repaired on 12-18 and stay). Session purges.
**Lead checks.** On the restored copy: dry-run counts, a real run, the file's lines equal the rows removed.
