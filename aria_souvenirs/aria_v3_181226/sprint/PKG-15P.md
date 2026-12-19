# PKG 15-P — Pattern recognition finds outcomes, in its own store
Points 7 · Budget 75 tool calls · Restart `aria-api`, `aria-engine`, `aria-web` · Review: none · Model: careful

The owner, 2026-12-19: "pattern recognition may need some improvement at UX level; and for Aria,
how is it working?" Found by the lead: one of four detectors fires; its subjects are the words of
her job texts (goals 72, memory_system 69, coding, progress, step, read_heartbeat), all at
confidence 1.00; each finding is stored as a semantic memory (source `pattern_recognition`, also
`analysis_api`), so it can be recalled into her prompt. She ran detection 56 times in 30 days.

1. **Findings have their own store (2).** Table `aria_data.pattern_findings` (ORM model, numbered
   schema step): kind, subject, support (how many, over what period), trend, evidence (ids of
   tickets, runs, calls), first and last seen. Detection writes there and no longer to semantic
   memory; one finding per kind and subject, updated, not repeated. `patterns_migrate.py
   --dry-run|--apply` exports the existing finding rows of semantic memory to
   `aria_memories/exports/patterns/` and removes them there (the lead rehearses and runs it).
2. **Detection reads what happened (3).** Sources: tickets and their events (kinds that get
   blocked, titles made again, work reopened), runs of jobs (the same failure again), tool calls
   (a tool that fails repeatedly, by agent), and recurring subjects of her memories with the words
   of her own job names and activity actions left out (derived from the stored jobs and actions,
   not typed). Confidence comes from the support, never a constant. The three detectors that
   return nothing: repair each, or remove it and say why.
3. **Her tools (1).** `pattern_recognition__detect_patterns`, `get_recurring`, `get_emerging`,
   `get_pattern_stats` and `api_client__detect_patterns` keep their names and arguments and read
   the new store; say in "For Aria" what the answers now hold.
4. **The page (1).** A ranked list: what recurs, how often, its trend, and links to the tickets or
   events behind it; a chart only where more than one kind has data.
**Do not** touch `NAVIGATION`. **Read first:** `aria_skills/pattern_recognition/`,
`src/api/routers/analysis.py`, the patterns page, `aria_engine/recall_policy.py` (nothing of the
new store is recalled), the ticket and runs models, their tests.
