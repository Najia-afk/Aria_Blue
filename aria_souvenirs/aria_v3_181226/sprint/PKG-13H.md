# PKG 13-H — Memories carry their validity; recall follows a policy
Points 10 · Budget 120 tool calls · Restart `aria-api`, `aria-engine` · Review: none · Model: top

1. **S-155 Validity (5).** A self-reference `superseded_by`; the old row stays readable and a search
   result shows the mark; she can contest a mark with evidence (B-51). Marking the memories of the
   rejected initiatives is instance data: an operator command with a dry run that prints the count,
   not a rule in the repository, and it is not run here. The correction itself is stored so that a
   search finds it. Nothing is deleted.
2. **S-156 Recall policy (5).** Recall by session type and agent (none for the publisher, as today;
   the goal or task as the query for scheduled work), and a recall log with ids and no text (B-53).
   What is no longer injected stays reachable by a tool that exists first, and she can read the log.

**Clean-up rule.** The recall log states how long its rows are kept.
**Measure.** 13-F's runner before and after; the lead reads three completed cycles.
**Read first.** `REVIEW-1-memory-architecture.md` (T5), `REVIEW-2-memory-data-quality.md` (F2),
`REVIEW-3-context-cache-quota.md` (item 12), `aria_engine/memory_cache.py`, `aria_engine/prompts.py`,
`aria_engine/chat_engine.py` (recall), `src/api/routers/memories.py`.
**Lead checks after deploy.** Score not lower than the baseline. The recall log has rows for her
first cycle. The publisher still receives no memory.
