# PKG 13-S — One store: a goal she writes is a ticket at once
Points 8 · Budget 100 tool calls · Restart `aria-api` · Review: none · Model: top

**Why.** The resolution settled "one store": her goal and proposal routes read and write ticket rows
under the same names and shapes, and nothing she calls is withdrawn. Today the tickets are a copy
made by `src/api/tickets_migrate.py` (973 rows on 2026-12-19), and her goal tools still write the goal
tables, so a new goal is no ticket until the copy runs again.

1. **Write-through, on at deploy (4).** Every route that creates, changes or deletes a goal or a
   proposal (`src/api/routers/goals.py`, `proposals.py`, and any other writer: grep the ORM classes)
   brings the ticket of that row up to date in the same transaction, with the mapping the migration
   uses (one function, not a second copy of the rules). A delete of a goal does not delete its
   ticket: it moves it to the state the catalog gives a withdrawn goal and records the event. If the
   ticket write fails, the goal write still succeeds and the failure is logged and counted (her work
   is never refused by the mirror); the comparison command below finds the row.
2. **A comparison command (1).** `python tickets_migrate.py --compare` prints, without writing, the
   goals and proposals whose ticket is missing or differs, by field; the lead runs it before step 3
   is switched on. It exits 0 when equal.
3. **Reads from tickets, behind a setting that is off (3).** With the setting on, the goal list,
   board, summary and single-goal routes and the proposal reads answer from ticket rows, with the
   same keys and values: a contract test feeds both paths the same rows and compares the answers.
   With it off, every answer is byte for byte what it is today.

**Rules.** No table is renamed, dropped or rewritten. `status` values of goals are not changed. The
count of completed goals is equal before and after.
**Read first.** `src/api/tickets_migrate.py`, `aria_engine/tickets/` (catalog and mapping),
`src/api/routers/tickets.py`, `src/api/routers/goals.py`, `src/api/routers/proposals.py`,
`tests/unit/test_tickets_core.py`, `tests/unit/test_ticket_skill.py`.
**Lead checks after deploy.** A goal created through the API has its ticket in the same second;
`--compare` exits 0 on production.
