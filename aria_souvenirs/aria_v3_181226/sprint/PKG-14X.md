# PKG 14-X — One Agents page; sessions paginated, with sub-sessions under their parent
Points 6 · Budget 70 tool calls · Restart `aria-web` (and `aria-api` if a read route is added) · Review: none · Model: routine

The owner, on 2026-12-19, looking at the live pages: "what is this tab? why not 50 and paginated
like the others? why not a sub-tab of Agent Sessions?"; "sub-sessions of cron should be visible as a
drill-down in the chat: it is hard to follow the sub-session scope, cron, archive"; "Agent Manager
and Agent Management, old vs new: those are duplicates now?".

Found by the lead: three pages show the same table `aria_engine.agent_state`.
`/agent-manager` (`agent_manager.html`, routes `/agents/db/*`: create, edit, enable, disable,
delete, sync), `/operations/agents/` (`engine_agents_mgmt.html`, titled "Agent Pool", routes
`/engine/agents`, `/engine/focus`, `/skills`, `/models/available`: actions on the loaded pool) and
`/agents` (`engine_agents.html`, also titled "Agent Pool": cards and the sessions of one agent).

1. **One Agents page (3).**
   - First list every control of the three pages and the request each sends. Nothing a page can do
     today is lost; a control that exists twice is kept once.
   - The owner prefers the Agent Manager page ("old but better"): **its layout and controls are the
     base and stay as they are**. `/agents` serves it as the first tab, Agents. What only the two
     other pages can do is added as tabs: Loaded now (what the pool holds, with its actions),
     Performance (the block of `engine_agent_dashboard.html`). Do not restyle the Agent Manager.
   - `/agent-manager`, `/agents/manager` and `/operations/agents/` redirect to the right tab. The
     menu has one entry "Agents". Same requests to the same routes: no new path for which the proxy
     sends a key.
   - "Last active: never" is shown only when no session of that agent exists; otherwise the time
     of its newest session.
2. **Sessions (3).**
   - Agent Sessions gets a tab "By agent": the sessions of each agent, 50 a page, as the other lists.
   - A session that another session started (`metadata.started_by_session`, also for archived
     sessions) is shown under its parent, folded, with a count, in Agent Sessions and in the chat's
     session list. A scheduled session shows the name of its job. A sub-session whose parent is not
     in the page shows a link to the parent.
   - If the list route cannot answer "children of", add one GET read; no change to what is stored.

**Rules for pages.** No new `innerHTML` with server data. Every figure is the API's or "not available".
The content policy test must pass.
**Read first.** The four agent templates, the sessions and chat templates and their scripts,
`src/web/app.py` (`NAVIGATION`, redirects, the proxy rules), `src/api/routers/agents_crud.py`,
`engine_agents.py`, the sessions router, `tests/unit/test_web_proxy_keys.py`, the web page tests of
the files you change.
**Lead checks after deploy.** Each old address lands on a tab; a work-cycle session shows its
sub-sessions folded under it in the chat list; page 2 of "By agent" loads.
