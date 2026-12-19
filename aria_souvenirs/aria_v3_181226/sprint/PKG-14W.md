# PKG 14-W — Tickets is the one work page; home laid out like the reference
Points 7 · Budget 75 tool calls · Restart `aria-web` (and `aria-api` if a read route is added) · Review: none · Model: routine

The owner, on 2026-12-19, looking at the live pages: "no link between goal and ticket: do we still
need goal as is? I love the activity chart"; "proposal CRUD and UI are not a sub-UI of tickets?";
and the home page "like Aave": headline figures, the chart, the flow.

1. **Tickets is the work page (3).**
   - The activity chart of the goal board (`sprint_board.html`: "Goal Activity by Day", stacked by
     state, 14 days) is the first block of `/tickets`, fed by tickets (a grouped read by day and
     state; add one GET route if `/tickets` cannot answer it), then the counts, then list and board.
   - Views by kind: All, Goals, Proposals. The Proposals view shows what waits for the operator
     first, with the same controls as the Proposals page (Approve, Reject, the note that is required
     to reject), sending **the same requests to the same proposal routes** as that page does today:
     no new path for which the proxy sends a key. A decided proposal shows its note and dates.
   - Goal and ticket are one thing: a ticket that came from a goal says so and links to it on the
     goal board; every card of the goal board opens its ticket.
   - The goal board and the Proposals page stay reachable under Work, each with one line that says
     Tickets is the main view. Nothing is removed.
2. **Home like the reference (3).** First row: headline figures in a panel on the left (her health,
   requests that are hers now, tickets by state, what waits for the operator) and the activity chart
   on the right; below it the live architecture flow of package 14-V at full width; then the three
   blocks that are there. On a phone everything stacks.

3. **The Operations Hub is folded into Home (1).** The owner: "Operations hub is like a landing
   page; we are doing a dynamic architecture: merge with home to have fewer tabs."
   `operations.html` has a static "Architecture Overview", "Quick Stats" and link cards (System
   Health, Cron, Agents, Skills, Models, Chat). The live flow of 14-V replaces its static
   architecture block. Every figure of its Quick Stats that Home does not already show moves to
   Home's headline panel; a figure Home already shows is not repeated. Its link cards join Home's
   Quick Access. `/operations` and `/operations/` redirect to `/`; the menu entry "Operations Hub"
   is removed; the sub-pages (`/operations/cron/`, `/operations/health/`, `/operations/allowance/`)
   are untouched. `operations.html` stays in the tree, unrouted, until the owner has seen Home.
   Home's raw text under "Latest activity" (a Python dict today) is 14-V's to fix: check it is.

**Rules for pages.** No new `innerHTML` with server data. Every figure is the API's or "not available".
The content policy test must pass. Chart.js is already loaded by the goal board: reuse it as loaded there.
**Read first.** `src/web/templates/sprint_board.html` (the chart), `proposals.html` (the controls and
their requests), the ticket pages and `static/js/tickets.js`, the home template and the flow
component of 14-V, `src/web/app.py` (`NAVIGATION`, the proxy rules), `tests/unit/test_proposals_page.py`,
`tests/unit/test_web_tickets_pages.py`, `tests/unit/test_web_proxy_keys.py`.
**Lead checks after deploy.** `/tickets` shows the chart and the three views; approving a proposal
from the Proposals view writes the same row as from the old page.
