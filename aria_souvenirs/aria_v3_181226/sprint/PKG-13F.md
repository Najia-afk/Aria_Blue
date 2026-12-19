# PKG 13-F — Retrieval can be measured; one embedding path
Points 8 · Budget 96 tool calls · Restart `aria-api`, `aria-engine` · Review: none · Model: routine

1. **S-165 Retrieval evaluation set (2).** Queries with the rows they should return, and a runner that
   prints recall at k without a model call. The set is instance data: it lives outside the repository
   (a file under `aria_memories/` that the runner reads, or a table), never under `tests/`. The
   repository holds the runner and a small synthetic set for its own test.
2. **S-164 One embedding function (3).** One function, the dimension from the catalog (R11-09), no
   zero-vector fallback: a failed embedding is a failure that says so. And the cold start found on
   12-18: the first semantic search after an idle period fails for about two minutes (the local
   embedding model is cold, the call times out at 2.5 s, then a breaker stays open 120 s). The first
   call after idle waits or retries once, and a cold-start timeout does not open the breaker.
3. **DA-9 Data-health row and retrieval canary (2).** One dated row a day with counts per store and the
   canary's result. Evidence: `COUNCIL-3-data-architecture.md`, "D-9" and "Making Aria better", item 1.
   State its clean-up rule.
4. **`DELETE /memories/{key}` for a missing key (1)** answers 200 today: answer 404 with the reason,
   and the tool says that nothing was deleted.

**Read first.** `REVIEW-1-memory-architecture.md` (grep F12, T16), `src/api/routers/memories.py`,
`aria_engine/memory_cache.py`, the embedding helper (grep `embed`), `aria_models/models.yaml` (the
embedding entry), `aria_skills/unified_search/`.
**Lead checks after deploy.** The runner's score on her set, recorded as the baseline. A semantic
search after 30 idle minutes answers.
