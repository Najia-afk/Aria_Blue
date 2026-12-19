# PKG 13-B — Ticket core beside her goals
Points 10 · Budget 120 tool calls · Restart `aria-api` · Review: defects · Model: top

**Goal.** The ticket module's catalog, tables and routes exist, and a rehearsed, repeatable command
fills them from her goals and proposals. Nothing she calls changes in this package.

1. **S-221 Ticket core (8).** Specification: `REVIEW-8-work-tracking-synthesis.md`, sections "The
   module" and "Delivery in slices" (read both whole), with the readings below, which win. Build the
   catalog (states, kinds, origins in one place), the five tables, the routes, and a migration command
   that copies the goals (902 on 12-18) and proposals (51) into ticket rows.
   - One store: after the switch her goal routes and tools read and write ticket rows under the same
     names and shapes. **The switch is not in this package.** Deliver the command with `--dry-run`,
     which prints goals by status and proposals by status before and after, and which is safe to run twice.
   - B-35: `status` is not rewritten; her filter `status=completed` returns the same rows; each migrated
     row keeps her mark and gains a second mark "check not run, before the module", origin `legacy_goal`;
     the count of completed goals is equal before and after.
   - B-31, B-41: two columns, "met according to Aria" and "verified by a check"; the second is written
     by the server only; neither overwrites the other.
   - B-32: her order is a rank column, separate from priority.
   - B-42: one open run per ticket and one per specialist session; she holds, edits, orders and parks
     any number; a refused second claim names the held ticket.
   - B-43: information and a threshold she sets; no automatic return to planning.
   - B-47: "private" means kept from the publisher, public posts, exports and the repository; a ticket
     assigned to her stays readable by her. B-40: models by catalog id only.
   - The old tables are not renamed, dropped or written by the migration.
2. **B-39 Additive structures (2).** A sprint table (name, dates, capacity) and a nullable parent link,
   so that what `goals__add_subtask`, `goals__complete_subtask` and `sprint_manager__sprint_create`
   promise can be stored. Their truthful answers of S-250 stay until 13-D maps them.

**Clean-up rule.** Tickets and their events are kept; say so in the catalog.
**Read first.** The synthesis; `REVIEW-8a-work-tracking-current-state.md` (the goal and proposal
tables); `src/api/db/models.py`, `src/api/db/session.py`, `src/api/routers/goals.py`,
`src/api/routers/proposals.py`, `src/api/schemas/requests.py`, `src/api/main.py`; 13-A's `runs` table.
**Not here.** Her tools (13-D), criteria checks and the register (13-C), the executor (13-E1), pages (15-G).
**Lead checks after deploy.** Tables exist; start log clean; the dry run in `aria-api` prints counts
equal to the live goals and proposals; no row written.
