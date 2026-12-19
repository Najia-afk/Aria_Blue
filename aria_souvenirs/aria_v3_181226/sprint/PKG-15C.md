# PKG 15-C — Creative Pulse is tied to tickets
Points 7 · Budget 75 tool calls · Restart `aria-api`, `aria-web` (`aria-engine` if a skill changes) · Review: none · Model: careful

The owner, 2026-12-19, of Creative Pulse: "I hope all the CRUD under it are ticket-like? I like the
UX; some improvement may be done; review and merge properly all the data and give a good vision."

1. **Inventory first (1), in the report.** Where brainstorms, experiments, community items,
   fact-checks and the other items of the page are stored (tables or files, the routes, the skills
   that write them), how many rows, which were written by tests and how they are recognised.
2. **Work items are tickets (3).** Experiments and fact-checks are work with a state: they become
   ticket kinds in the catalog (`aria_engine/tickets/tickets.yaml`), written through as goals and
   proposals are (`src/api/ticket_mirror.py`; `tickets_migrate.py` with `--dry-run` and
   `--compare` covers them). Their own tables stay and stay the source for now; nothing is
   deleted. The other items (ideas, community items) are not work: they get a link to the ticket
   or goal they speak of where the row names one.
3. **Test rows (1).** `creative_cleanup.py --dry-run|--apply` exports the rows of tests to
   `aria_memories/exports/creative/` and removes them: the lead rehearses and runs it.
4. **The page (2).** The look stays. Each work item shows the state of its ticket and opens it;
   the figures at the top are counted from what is stored; long text no longer leaves its card;
   an empty section says so. Her tools keep their names and arguments.
**Do not** touch `NAVIGATION`, the ticket pages or the home page. **Read first:** the Creative
Pulse template and its routes, the skills behind each kind (`brainstorm`, `experiment`,
`community`, `fact_check` and what the page names), `ticket_mirror.py`, `tickets_migrate.py`,
`tickets.yaml`, their tests.
