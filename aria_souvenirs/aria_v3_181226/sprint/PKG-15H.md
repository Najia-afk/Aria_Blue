# PKG 15-H — Home's figures are all real, and the new pages have the site's colours
Points 4 · Budget 50 tool calls · Restart `aria-api`, `aria-web` · Review: none · Model: routine

The owner, 2026-12-19, of Home's panel "Now" (screenshot): "Cron runs today: not available" and
"Database size: not available" circled in red, "and missing colour in general".

1. **No figure of Home says "not available" for want of a route (1).** Cron runs today: the runs
   of scheduled jobs started since midnight UTC, by outcome (the runs module answers it; the route
   `GET /digests/job-failures` already counts by outcome for a period). Database size:
   `pg_database_size` of the current database, read once per request. Put both in a read route
   that exists if one fits, else one new GET; reads only. "not available" stays only for a
   source that failed.
2. **Figures read well (1).** Thousands separators (53,524,642), a compact form where the full
   number is in the title attribute (53.5 M), milliseconds over 1,000 as seconds (17.9 s), sizes
   in MB or GB. One helper in the page scripts, used by Home and by the other pages changed
   today that print raw numbers.
3. **Colour (1).** The pages built today are white text on dark: Home's "Now" panel, the panel
   and the table of the architecture diagram, the views of Tickets, the tabs of Agents and Models,
   the strip of tabs of the menu families. Use the colours the older pages already use (the stat
   cards of the old Models & Usage page, the state colours of the ticket board and the goal
   board, the green/amber/red of the health pages): health in its state colour; each ticket
   state with the colour it has on the board; a count that needs the operator (proposals
   waiting, consent, blocked, skill errors above zero) in the warning colour, zero in the muted
   colour; the current tab in the accent colour. Existing CSS variables and classes only: no
   new palette. Contrast at least 4.5 in both themes (the tests have a `CONTRAST` helper).
4. **Two faults seen today (1).** `/agents` at 390 px is 18 px wider than the screen and its tabs
   break mid-word: fix. On its tab "Loaded now", Restart, Enable and Disable post to
   `/engine/agents/{id}/…`, for which an agent found no API route: find out; if there is none,
   Enable and Disable send what the Agents tab sends (`/agents/db/{id}/enable|disable`) and a
   control with no route is not drawn. Say what you found.
**Rules.** No new `innerHTML` with server data. No new proxy path for which the web server sends
a key. Do not change `NAVIGATION`. **Read first:** the home template and its script, `tickets.js`,
`flow.js`, `_flow.html`, the agents and models templates, `base.html` (the strip), the site's
stylesheet variables, `tests/unit/test_dashboard_numbers.py`, `test_web_agents_page.py`,
`test_web_flow.py`, `test_web_navigation.py`, `test_accessibility_pass.py`.
