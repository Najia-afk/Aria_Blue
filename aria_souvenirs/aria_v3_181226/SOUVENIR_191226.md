# Aria v3 Souvenir — 2026-12-19

The second day of the folder `aria_v3_181226`. The first day reviewed Aria with a council and
wrote Sprint 12; this day built and shipped sprints 13 and 14, then most of what Najia saw while
she read the live dashboard page by page. `PROGRAMME_LOG.md` is the record by the hour; this file
is the state at the end of the day.

## Context

- Najia set the terms during the night: the cost was too high, so the method changed to short
  "packages", each given to one agent in its own clone with a card and a limit of steps, merged
  by one lead, one full test run per deploy. She set a budget three times (US$400, then about
  US$80 left at 13:23 UTC, then US$100 more at 13:44 UTC, "my last money").
- Rules that held all day: Aria is autonomous first and is informed, never vetoed; no data is
  lost (every removed row is exported first); schema and data commands are rehearsed on a
  restored copy; nothing waits on a question to the owner while lanes run.
- Production: the Mac Mini, branch `main`, nine deploys from 01:04 to about 15:30 UTC. Aria ran
  all day from 01:07 UTC and her work cycles succeeded between the restarts.

## What shipped

**Tickets (sprint 13).** One catalog (`aria_engine/tickets/tickets.yaml`), tables, routes, a
`tickets` skill for Aria, goals and proposals written through to tickets (917 + 56, compared:
0 differ), an executor with a queue, her own schedule on a ticket (daily, weekly, once), holding
and advancing requests inside her allowance, experiments and fact-check claims as ticket kinds.

**Memory (sprint 14).** One embedder, validity, a recall policy with a log, scopes
(`owner_id`, `sensitivity`, `provenance`) and a private session, browse and review pages.

**Guards.** A signed identity for agents, the consent gate, numbered schema steps (316 in the
record, none failed today), and from this evening one security event for each refusal of a guard.

**The dashboard, from Najia's screenshots.** `/tickets` is the one work page (activity chart;
All, Goals, Proposals with Approve and Reject). Home opens with headline figures in colour, the
ticket chart and the live architecture diagram. The diagram (`GET /flow`, `GET /flow/node/{id}`)
is read from the database at each Refresh and opens a box when it is pressed: Aria shows her
eight agents, Skills its skills and their tools, Engine its jobs, a store its tables. One Agents
page built on the Agent Manager; one Models page with no provider written in; the chat list folds
a sub-session under the session that started it and says who started it; the menu went from 48
links to 22 entries in families, each page with a strip of tabs, icons kept; the Operations Hub,
Services and the Moltbook entry are gone; Performance lists the real review runs; the cache
pages count both processes; Pattern recognition reads tickets, runs and tool calls into its own
store; Creative Pulse shows figures where a chart would have one point.

**Docs.** A new `README.md` with two screenshots taken from the live pages, `CHANGELOG.md`,
`STRUCTURE.md`, three stale pages marked superseded, `tasks/lessons.md`.

## Data that was cleaned (each with an export under `aria_memories/exports/`)

| What | Before | After | Export |
|---|---|---|---|
| Semantic memories, exact copies | 37,671 | 12,479 | `semantic/duplicates-2026-12-19.jsonl` (25,192) |
| Semantic memories, pattern findings | 1,311 | 0 | `patterns/findings-2026-12-19.jsonl` |
| Rate-limit rows | 35,430 | 3 | `rate_limit/stale-2026-12-19.jsonl` |
| Lessons written by tests | 141 | 0 (16 real remain) | `lessons/test-rows-2026-12-19.jsonl` |
| Performance reviews written by tests | 11 | 0 | `performance/test-rows-2026-12-19.jsonl` |
| Activities copied as tool calls, since September | 5,438 | 0 | `skill_invocations/activity-copies-2026-12-19.jsonl` |
| Security events of the integration suite | 3 | 0 | `security_events/test_sources-2026-12-19.jsonl` |

## What was found on the way

- Every browser test of the dashboard had been skipped for want of a driver. With it, 325 web
  tests run; the first run found a wrong card title.
- The node "Other agents" was not an agent: a backfill copied each activity as a tool call, with
  no agent, at every start of the API.
- Nothing of Creative Pulse has a table of its own: the skills keep their items in memory, and
  only the activity log remembers them. Aria has made two experiments and assessed one claim.
- The first run of the new pattern detection: `api_client__read_artifact` fails about one time in
  nine (899 of 7,803 calls in 30 days). Not traced further.
- The memory cache hit rate is between 0 and 4 per cent when it is measured at all.
- A work cycle used 1.3 million tokens at 13:17 UTC, against 367,000 for the one before.

## What Aria was told

`aria_mind/CHANGES.md` holds, in her words, every change of the day that touches her: the ticket
tools, her schedule, moving her allowance, the memory clean-up, skill statistics that count tool
calls only, pattern recognition, security events, experiments and claims as tickets. Her answers
to three questions asked at midday are in `ARIA_ANSWERS_191226.md`.

## Not active, and why

Deferred tool loading (she agreed), reading goals from tickets, file history in the API image,
the `tasks/` mount, the six CDN libraries served locally, safe defaults in Compose: each needs a
change of Compose or of an image, so a maintenance window. The advisory watch job and
`souvenir_ingest` are shipped disabled. The executor is off in the catalog.

## Open, for Najia

- CI: two cases of `test_operator_notice.py` failed on GitHub and pass here; the lead cannot read
  the CI log from this machine (`gh` is not logged in).
- Security findings 2 to 6 of the second review round; the guards the security events do not
  cover yet (four routes that refuse on the agent's signature, three path checks, rate limit).
- The dashboard still has no login (Sprint 15), which is why this folder stays out of git and
  out of Aria's memory (`ingest_include.yaml` holds it whole).
- Licences: five exceptions and 41 dependencies "to confirm".
- Whether the old goal board and Proposals page should go; whether the menu's family entries
  should say that they hold several pages; the badges, slogan and contact link the new README
  dropped.
- `/providers/balances` names providers that `models.yaml` does not; the "Restart" control of a
  loaded agent never had a route and is no longer drawn.

## Numbers

Packages delivered by agents over the night and the day: 43 (29 before 13:00 UTC, 14 after). Deploys: 10. Tests at the last full run: engine
2,890, API 2,892, web 325, four own-process files. Schema steps run in production: about 75,
none failed. Rows removed with an export: about 67,500.

## The evening (added at 19:35 UTC)

The owner kept reading the architecture page and it became the day's last work. By the end it
is drawn from the catalog and the registries, hides what did not move, lights the path of
whatever is pressed, and shows both triggers, the guards at the API's entrance, the model path
and the endpoints outside. The API now records every request (`aria_engine.request_log`), so the
half of a path that was only readable from the code (tool → route → table) is measured from
19:10 UTC on. Read against the database over seven days, every figure of the diagram is equal
after one correction (model calls).

She corrected the lead twice on how Aria works, and the code agreed with her both times: a
scheduled job is an API call from the scheduler, and its turn runs in the API; chat requests do
not pass the LiteLLM service. The log has the detail.

First thing next session: look at the request log after a work cycle and confirm that tool rows
carry their skill and tool; then the items listed under "Open, for Najia" above.
