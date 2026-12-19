# PKG 14-Z — The architecture diagram is built from the database and opens when clicked
Points 8 · Budget 90 tool calls · Restart `aria-api`, `aria-web` · Review: none · Model: careful

The owner, on 2026-12-19, looking at the live diagram of 14-V: "Other agents? I think it should
be more dynamic, with a refresh button, then built from it, as all is in the database, same for
skills. When you click it, it deploys: agents, sub-agents, delegation. I really like it."

Found by the lead in production: the node "Other agents" is 53 tool calls of the last 24 hours
stored in `aria_data.skill_invocations` with no `agent_id`; every session agent is in the list.
`aria_engine.agent_state` holds 12 agents with `parent_agent_id` (aria; her eight; `rpg_master`
with three). `aria_engine.agent_tools` is empty: skills are read through `GET /skills`. The lines
between the agents and Skills cross and loop (the owner's screenshot).

1. **Every node comes from what is stored, at the moment of the read (3).**
   - `GET /flow` keeps its answer and gains what the page needs to open a node: agents with their
     parent, so the page draws aria, her agents under her, and the agents of `rpg_master` under it.
   - One new read, `GET /flow/node/{id}?minutes=`, answers the inside of a node from the database
     and the registries the API already reads, never from a list typed in the code:
     an agent (its sub-agents, the skills it holds, whom it delegated to and who delegated to it
     with counts, its sessions of the period by kind, its last activity, its model as stored);
     Skills (each skill: layer, number of tools, calls and failures of the period, agents that
     hold it); a skill (its tools with calls and failures); Engine (jobs: enabled, last run, last
     state; sessions running now); the gateway and provider (models with requests and tokens of
     the period, names as `models.yaml` and the usage rows give them); API (routers with their
     number of routes, read from the application); a store group (its tables with the row
     estimate of the database's own statistics, and the rows written in the period where a table
     has a creation time).
   - A source that fails gives `null` and is named in `unavailable`, as `/flow` does. Limits (how
     many children, the period) live in the catalog section `flow`. Reads only.
   - Tool calls with no agent: the lead found and fixed the cause (`startup_skill_backfill.py`
     copied every activity as a tool call at each start of the API; bounded now, the copies are
     removed from production with the deploy). The node "Other agents" is drawn only when such a
     row exists, and then says "No agent recorded" with its count. Do not touch the backfill.
2. **The page opens what is clicked (4).**
   - A Refresh button with the time of the answer, and the period (1 hour, 24 hours, 7 days). The
     slow poll that exists stays.
   - A click on a node opens it in place: its children are drawn inside or under it and the lines
     go to the children that carried the traffic; a second click closes it. Several nodes may be
     open. An open agent shows its sub-agents and its delegations as lines between agents.
   - A panel beside the diagram shows the figures of the node that was clicked and one link to its
     page (`/agent-manager`, `/skill-health`, `/tickets`, `/models`, `/operations/cron/`, the
     memory pages, the data-model page).
   - The lines are readable: no loops; lines that share a way run side by side or as one line
     with a count; pointing at a node or a line dims the others. Agents are laid out by parent.
   - Works on a phone (stacked, panel beneath) and with the keyboard (a node is a button).
3. **Tests (1).** The route with each kind of node, an unknown id (404), a failed source; the
   script's layout of parents and children as a pure function; the browser tests you can write
   even if they are skipped where there is no browser.

**Rules for pages.** No new `innerHTML` with server data. Every figure is the API's or "not
available". No library is downloaded: draw with the SVG code of `flow.js`. No new proxy path for
which the web server sends a key. The content policy test must pass.
**Read first.** `src/api/routers/flow.py` and `tests/unit/test_flow.py`, `src/web/static/js/flow.js`,
`templates/_flow.html`, the architecture and home templates, `tests/unit/test_web_flow.py`,
`tests/unit/test_runs.py` (the list of readers of run rows names `flow.py`), the routers the new
read borrows from (`engine_agents.py`, `agents_crud.py`, `skills.py`, the schedule and model-usage
routers) and `aria_engine/tickets/tickets.yaml` (how a catalog section is read).
**Lead checks after deploy.** On the live page: Refresh changes the time; a click on Aria shows her
eight agents; a click on Skills lists the skills with today's calls; no node "Other agents".
