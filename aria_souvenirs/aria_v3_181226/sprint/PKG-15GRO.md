# PKG 15-G (read-only part) — Tickets on the dashboard
Points 5 · Budget 60 tool calls · Restart `aria-web` · Review: none · Model: routine

**Goal.** The operator can see the ticket system: a list, a board by state, and the detail of one
ticket. Read-only: no button changes anything (the pages that decide wait for the login).

1. A page that lists tickets (state, kind, title, owner, rank, priority, updated), with a filter by
   state and kind, and a board view by state. It reads the `/tickets` routes of package 13-B
   (`src/api/routers/tickets.py`); the states and kinds come from the catalog the API serves, never
   typed in the template.
2. A ticket detail page: its fields, its criteria with both marks ("met according to Aria",
   "verified by a check"), its links, runs and events.
3. The pages are linked in the header registry (`NAVIGATION` in `src/web/app.py`, group Work).
   With no ticket stored, the pages say so and say that her goals are copied into tickets at the switch.

**Rules for pages.** GET only. No new `innerHTML` with server data. No path for which the proxy sends
the operator or the admin key. Every figure is the API's or "not available".
**Read first.** `src/api/routers/tickets.py`, `aria_engine/tickets/tickets.yaml`, `src/web/app.py`,
one existing list page and its test (`tests/unit/test_dashboard_numbers.py`), `tests/unit/test_web_navigation.py`.
**Lead checks after deploy.** Both pages answer 200 and show the migrated tickets after the switch.
