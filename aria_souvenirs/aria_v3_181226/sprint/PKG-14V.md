# PKG 14-V — A live architecture flow as the landing page
Points 8 · Budget 90 tool calls · Restart `aria-api`, `aria-web` · Review: none · Model: top

**Goal.** The owner asked for a dynamic architecture flow as the landing page, like the "Fee
Architecture" diagram of aave.tokenlogic.xyz/financials: boxes joined by curved dashed lines, with
coloured dots travelling along the lines, pan and zoom, a full-screen button. Here it shows Aria:
who talks to whom, and how data moves through the layers, with dots that follow what really happened.

1. **One read-only route, `GET /flow` (3).** It answers nodes and edges with figures of the last hour
   (a `minutes` parameter, bounded), computed with the ORM in a few grouped queries, no model call,
   nothing written:
   - nodes: the operator (dashboard, chat), each declared agent from the agent list (the isolated
     publisher marked as such), the engine with its scheduler, the skills layer, `api_client`, the
     API, the ORM, the database's stores grouped as the data model groups them (memory, tickets and
     goals, sessions, usage, social), the model gateway and the provider, the local embedding model;
   - edges with a count and a kind: scheduled runs started (table `runs`), delegations (sessions
     started by a session), tool calls by skill (`skill_invocations`), provider requests by request
     class (`model_usage`), embeddings and recalls (`recall_log`), writes per store group (rows
     created in the period), posts sent, tickets queued and executor results.
   The layer order is the five layers of the architecture (database, ORM, API, `api_client`, skills,
   agents); the agents come from the API's agent list and the store groups from one place in the
   code, never typed in the template. A source that cannot be read gives `null`, shown as "not available".
2. **The diagram (4).** One script under `src/web/static/js/` and one partial: SVG, no library, no
   request to another host (the content policy test must pass). Boxes with an icon, a name and a
   sub-line; curved dashed edges; dots that move along an edge, their number and speed following
   the edge's count and their colour its kind; an edge with no traffic is drawn faint and still.
   Hover or tap shows the figure and what it counts. Pan, zoom, full screen, a legend, and a
   "last hour / 6 h / 24 h" choice. It refreshes with the shared poller (`pollWhenVisible`), respects
   "reduce motion", and works on a phone (the layout stacks). No `innerHTML` with server data.
3. **Where (1).** A page `/architecture`, linked in `NAVIGATION`, and the same component as the first
   block of the home page, above the three blocks that are there, which stay.

**Rules.** GET only; no path for which the proxy sends the operator or the admin key; every figure is
the API's or "not available"; nothing is removed from the home page.
**Read first.** `src/web/app.py` (`NAVIGATION`), the home template and `_operator_status.html`,
`src/web/static/js/operator-status.js` (`pollWhenVisible`, `showRows`), `src/api/routers/digests.py`
(grouped reads without a model), `src/api/db/models.py` (the tables named above),
`docs/reference/data-model.md` (the groups), `tests/unit/test_web_security_headers.py`,
`tests/unit/test_dashboard_numbers.py`, `tests/unit/test_web_navigation.py`.
**Lead checks after deploy.** `/architecture` and `/` answer 200; the figures on three edges equal a
direct count in the database for the same period.
