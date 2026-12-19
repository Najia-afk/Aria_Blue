# PKG 14-K1 — Documents: one map, one quick start, decisions on record
Points 13 · Budget 156 tool calls · Restart: none · Review: none · Model: routine

**Goal.** A reader finds the one page that answers a question, every link resolves, and what the
owner decided is written down once.

1. **S-197 Map, link guard, dated documents (2).** One map page that lists every document with its
   purpose. A test that every relative link in tracked Markdown resolves (extend
   `tests/unit/test_document_guards.py`). Dated documents are retired to `docs/archive/` with a
   pointer, never under `aria_souvenirs/` (the ingest takes every Markdown file there). Review 6: D-7, D-13.
2. **S-199 Operations apart from architecture; decision records (5).** How to run, deploy, back up
   and restore is one place; how it is built is another. The owner's decisions and standing rules
   (decision 0 and rules 7 to 10, from `SPRINT_12_BOARD.md`, "Standing rules") become short dated
   records. Review 6: D-9, D-10.
3. **S-200 One skill guide; lessons by theme (2).** One guide for writing a skill. `tasks/lessons.md`
   grouped by theme: every existing lesson stays, under a heading. Review 6: D-11, D-12.
4. **The leftovers of S-195 (1).** The other prompt files still hold private addresses, a key name, a
   home path with the account, and the unsafe bare `pytest tests/` command: they are listed with
   line numbers under "Follow-ups" in `~/.aria_clones/_tickets/E13-S196-sprint-prompt-core-and-modules.md`.
   Replace them with `[address]`, `[account]`, `[key]` and the host suite command.
5. **U-1 One quick start that exists (2).** README, DEPLOYMENT, CONTRIBUTING and `deploy/README.md`
   give four procedures, and `make up` names no compose file. One page, one command path from the
   repository root to a running instance; the others point to it. A Makefile edit is checked with
   `make -n` only. Evidence: `COUNCIL-4-adopter.md`, "U-1".
6. **U-14 Resources, cost and data flow (1).** One README section: memory and disk needed, the daily
   free requests, what is sent to which third party. Evidence: `COUNCIL-4-adopter.md`, "U-14".

**Rules.** No host address, account name or key path in any document. No sentence that describes a
weakness still open on this host. Nothing under `aria_mind/` or `aria_souvenirs/` is touched. This
package owns `STRUCTURE.md` and `tasks/lessons.md` (the brief's rule about them does not apply here).
**Read first.** `REVIEW-6-docs-modularity.md` (whole: it is the specification), `README.md`,
`DEPLOYMENT.md`, `CONTRIBUTING.md`, `STRUCTURE.md`, `ARCHITECTURE.md`, `deploy/README.md`, `Makefile`,
`tests/unit/test_document_guards.py`.
**Not here.** Reference pages generated from code (14-K2). Mind files (14-L).
**Lead checks.** The document guard tests pass in the suite; no restart.
