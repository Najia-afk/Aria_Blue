# Review 8 — Work tracking: synthesis and decision proposal (2026-12-18)

Written by the Sprint Agent from four studies made today:
[8a current state](REVIEW-8a-work-tracking-current-state.md),
[8b self-hosted trackers and git forges](REVIEW-8b-trackers-and-forges.md),
[8c agent-native task systems and practice](REVIEW-8c-agent-native-task-systems.md),
[8d operator UX](REVIEW-8d-work-tracking-ux.md).
Figures below are theirs; each is traceable in the named report. Nothing here is implemented.

## Verdict

1. Najia's complaint is exact. `assigned_to` is empty on all 902 goals, no history exists, the API never
   learns which agent or session changed a goal, no delegated session carries the goal id, and cost
   cannot be summed per goal (8a, sections 2 and 5).
2. Bookkeeping is where the quota goes: 6.9 of the 9.9 model requests of a work cycle only read or write
   state; "what should I do next" costs 3.5 requests and about 175k input tokens before any work starts
   (8a, section 4).
3. The three studies that looked outside reach the same answer independently: **do not adopt a tracker
   product; build a small ticket module inside Aria's own five layers**, copying published designs.
   Every external tool would have to sit behind Aria's API anyway to keep the operator gates, so the
   cost per cycle is decided by Aria's own endpoints (8b, recommendation; 8c, "Fit with Aria's method").
4. The largest saving is not a smaller prompt. It is a **dispatcher in code** that starts the assigned
   specialist directly from the ticket, with a short packet already in its prompt, and one closing call.
   Estimate: about 7 requests per work cycle instead of 16.2, and 0 when nothing is ready. This is
   arithmetic on today's measurements, not a test (8c, "The three decisions").
5. "A git in her Docker" is met without a new service: plain git over her workspace, commits made by the
   API in the agent's name with the ticket id. A forge (Gitea, MIT) is an optional later step, only if
   Najia wants pull-request style review in a web UI (8b, "Git without a forge").
6. Both rules Najia set today hold: no new product, service or model; every design source is MIT or
   Apache-2.0 and only ideas are copied; states, types, limits and retention live in one catalog file
   that the API publishes.

## Amendment — decision 0 (Najia, 2026-12-18, after reading Aria's own answer)

Asked about this plan, the live Aria objected to "losing sprint-board autonomy" and to "server-marked
criteria" that "bypass my progress judgment". Najia: "Aria is autonomous and should stay [so]: first, 0.
Then after, we do tools for her." The design below was written control-first in four places; they are
corrected as follows, and the corrected form is what the board (tracks 2 and 12) carries.

| As first written | Corrected |
|---|---|
| "Criteria are rows whose pass flag only the server sets"; an agent cannot reword criteria | Two marks: met according to Aria, verified by a check. A check reports to her before a close is final; it does not overrule her. As coordinator she defines and revises criteria (history kept); a specialist cannot lower the bar on a ticket assigned to it |
| "The dispatcher … claims the next ready ticket per agent"; "a coordinator session starts only when there is planning or review to do" | She runs her loop and decides in each cycle. The executor runs only the assignments she queues, so that delegating does not hold her turn; it never chooses work |
| "Goal, sprint, hourly-goal and task tools removed from agents in the same change" | The ticket skill arrives beside her tools. Every goal and sprint capability is mapped and tested; an old tool is retired only when she no longer uses it |
| A match in the rejected register "refuses the creation" | The register informs: an exact re-submission returns the earlier decision and reason; a similar idea is accepted and shown to the operator as similar; she may appeal once with new evidence |
| A fixed slower cadence with iteration caps | An allowance refilled through the day, visible to her and hers to spend; two protected reserves; no cap added on her turns |

What stays: the December gates (consent for high-impact actions, review of proposals, resuming on-hold
goals, operator-controlled files, no unverified "deployed" claim in public posts), and a claim that a
change is live in the running system needs the check or the operator, because that is a fact.

The estimate of requests per cycle changes with this: the saving now comes from the packet, the one-call
closing write and queued delegation that she chooses to use, not from removing her cycles. It has to be
measured on her real usage after the tools ship.

## What Najia asked for, and where it lands

| Her words | Design element | Source |
|---|---|---|
| "those are not tickets" | `tickets` with typed acceptance criteria as rows, states from one catalog | 8c reference design; 8a MUST 6, 8 |
| "I don't know who did what" | append-only `ticket_events` with actor on every change; one `ticket_runs` row per attempt (agent, session, model, requests, tokens, outcome) | 8c; 8a MUST 1, 2 |
| "attribute the next step in a ticket to a sub-agent" | `assignee` (agent id from the agent registry) + `next_step` (300 characters) written by the closing call; the dispatcher starts that agent | 8c dispatcher; 8a SHOULD 19 |
| "then the next run consumes less" | resume packet of about 1,200 characters in the prompt; one closing write of about 600; delegate result capped at 800 | 8c token economy; 8a MUST 4, 5 |
| "she is creating a lot in JSON" | the server writes events; `work_cycle_*.json` files, the goal pointer and the two memory keys per cycle are no longer written | 8a sections 4, 6 |
| "CRUD, UX, Kanban, maybe Gantt" | one "Work" area: Inbox "Needs me", Board, Table, Ticket detail, Activity; Timeline in a later phase | 8d |
| "a skill" | one skill, six tools, replacing 37 goal / sprint / task schemas | 8c; 8a MUST 12 |
| "maybe a git on her Docker" | workspace git with API-made commits (author = agent, trailer = ticket) | 8b |
| "keep my philosophy" | five layers, operator-only gates, acceptance criteria, one action per run, orchestrator plans and reviews, specialists execute | 8a "What works and must be kept" |

## Why not adopt a product

| Option | Licence | RAM (reported, not measured) | Verdict |
|---|---|---|---|
| Gitea 28.5 as tracker of record | MIT | 79–148 MiB | No. Operator gates would be advisory; an outage would stop every cycle. Acceptable later as a review UI with a one-way mirror |
| Forgejo 17 / 15 LTS | GPL-3.0-or-later | under about 150 MiB | No board API; same reasoning as Gitea |
| Redmine 7 | GPL-2.0 | 234–512 MiB | Only tool with a role-based workflow engine, but no Kanban without a paid plugin, and too heavy for a 2 GiB VM |
| Kanboard | MIT | under about 150 MiB | A board, not an agent work queue |
| Vikunja | AGPL-3.0, history and audit behind a paid key | — | Rejected under the licence rule |
| Planka, NocoDB, GitHub Issues/Projects | non-permissive or hosted | — | Rejected under the licence rule |
| Beads | MIT | own Dolt store | Copy the design (ready rule, discovered-from links, lease, compaction); do not adopt (second system of record, data-loss reports) |
| Hermes Kanban | MIT | part of another platform | Closest model; copy the schema and the dispatcher loop |
| OpenAI Symphony | Apache-2.0 | specification | Copy the dispatcher tick |
| Task Master (Commons Clause), Inngest (SSPL), Claude Code tasks (proprietary) | — | — | Rejected under the licence rule |
| Exposing a tracker's MCP server to the agents | — | — | No: 33 to 48 more tool schemas on an orchestrator that already carries 200, and a path around `api_client` |

What is expensive to build in-house and therefore deferred or bought as a small MIT library: a Gantt
with dependency arrows (frappe-gantt), touch drag-and-drop (SortableJS), sanitised Markdown
(marked + DOMPurify). A rich editor, notifications and inline diff review are not built; the last one is
what a forge would add if wanted.

## The module

One removable module: a catalog file, one group of ORM models, one router, one `api_client` section,
one skill directory, one dashboard area, one dispatcher job entry.

- **Catalog** (proposed `aria_tickets/tickets.yaml`, in the style of `models.yaml`): states with label,
  colour and board order; transitions and the role allowed to make each; ticket types with their
  evidence check; block kinds; relation kinds; every limit (packet and write caps, lease margin, maximum
  attempts, similarity threshold, retention). The API serves it at a metadata route; every ticket in a
  response lists the transitions the caller may make. Templates, prompts, the skill and the documents
  contain none of these lists. Agents come from the agent registry, tools from `skill.json`, schedules
  from `cron_jobs.yaml`, models and quota from `models.yaml`.
- **Tables**: `tickets`, `ticket_criteria`, `ticket_links`, `ticket_runs`, `ticket_events`.
  States: triage → ready → running → review → done; side states blocked (with a kind), rejected (kept
  as a register), archived. Relations: blocks, parent, discovered_from, duplicates, supersedes.
- **Agent side**: `ticket__next`, `ticket__report`, `ticket__plan`, `ticket__review`, `ticket__show`,
  `ticket__find`. Executing agents hold three, the coordinator four. Size caps are enforced by the API.
- **Server rules** (the answer to phantom completion and returning initiatives):
  - A worker's statement is not evidence. Criteria are rows whose pass flag only the server sets.
  - Completion is checked per type: a document ticket needs an artifact written in this run; an
    operations or code ticket needs a check the API runs itself; a ticket that promises a change to the
    running system and has no runnable check is a proposal for the operator.
  - Judgment work is reviewed by an agent that authored no run on the ticket.
  - Creation is compared with open, parked and rejected tickets; a match returns the earlier ticket and
    its reason instead of creating a new one.
  - Operator-only: leaving a needs-operator block, deciding a proposal, reopening a rejected ticket.
- **Dispatcher**: a job in the existing scheduler with no model call. Each tick it reclaims expired
  leases, promotes unblocked tickets, stops if the day's allowance for work is spent, claims the next
  ready ticket per agent, and starts that agent with the packet in its prompt. The closing call ends the
  session. A coordinator session starts only when there is planning or review to do.
- **Operator side** (8d): one "Work" entry. Inbox "Needs me" first (approvals, decisions, verification
  failures, stuck tickets, digest since last visit). Ticket detail shows criteria with evidence and who
  verified each, the next step, dependencies, and one history with actor, model and requests on every
  entry. Actions: approve, reject with a reason the agent reads, send back, reassign, split, merge
  duplicates, park with a "do not re-propose" rule.
- **Workspace git** (8b): one repository over her workspace; the API commits after writes with
  `--author` set to the agent and a `Ticket:` trailer. The git directory lives outside the tree she can
  write, hooks are disabled, no remote, and the nightly backup adds a verified bundle. git is GPL-2.0:
  run as a separate program, never linked as a library.
- **Clean-up from day one**: events are kept (they are the audit trail); closed tickets are summarised
  after the catalog's retention period; `hourly_goals`, the task queue, their tools and page are retired;
  cycle log files and the per-cycle memory keys stop being written.

## What a work cycle costs, before and after (estimate)

| | Today (measured) | With the module (estimated in 8c) |
|---|---|---|
| Who starts | an orchestrator session every 15 minutes, ready work or not | a code tick; a session only when a ticket is ready |
| Reading state | 3.5 requests, 14–28k characters | packet of about 1,200 characters in the prompt, 0 requests |
| The work | 0.74 delegations of 6.8 calls, returning 45.8k characters | the assignee's own 3 to 5 calls |
| Recording | 5.3 iterations across four stores | one closing call, events written by the server |
| Planning and review | every cycle | when the queue asks: about 0.75 and 0.5 requests per cycle |
| **Requests per cycle** | **16.2** | **about 7 (range 5.5 to 8.5)** |

Open risks behind the estimate: whether free models end a run with one well-formed closing call; whether
a specialist finishes a step in 3 to 5 calls once discovery is replaced by the packet; how many tickets
can carry a check the API can run. The measurement to repeat afterwards is the one in review 3, section 6c.

## Delivery in slices

Each slice is useful alone and leaves the system consistent.

| # | Ticket | What | Needs |
|---|---|---|---|
| S-220 | Caller identity reaches the API | Agent id and session id on every tool call; operator identity from the key, not from a body field | — |
| S-221 | Ticket core | Catalog, five tables, ORM, routes (CRUD, transitions, metadata, packet), migration of 902 goals and 51 proposals with their ids; existing goal routes kept as compatibility views | S-220 |
| S-222 | Completion rules in the API | Criteria rows, evidence per type, author is not reviewer, operator-only transitions, duplicate control and rejected register | S-221 |
| S-223 | Work area, phase 1 | Inbox, ticket detail, board, table, activity; vendored SortableJS, marked, DOMPurify | S-221; dashboard login decision |
| S-224 | Proposal loop closed | Proposals become tickets; a decision carries a reason the agents read; triage of the 26 waiting and the 73 parked | S-222, S-223 |
| S-225 | Ticket skill, six tools | `api_client` section and skill; goal, sprint, hourly-goal and task tools removed from agents in the same change | S-222 |
| S-226 | Dispatcher | Code tick, claim and lease, packet in the prompt, closing call ends the session, pace follows the allowance | S-225, S-147, S-166 |
| S-227 | Cost per ticket | Runs linked to sessions and to the usage table | S-166, S-221 |
| S-228 | Workspace git | API-made commits with agent author and ticket trailer; bundle in the backup | S-221 |
| S-229 | Retire the old paths | `hourly_goals`, task queue, cycle log files, per-cycle memory keys; the heartbeat loop stops editing goals | S-226 |
| S-230 | Work area, phases 2 and 3 | Register, bulk actions, saved views, cost on cards; timeline, reports | S-223, S-227 |
| S-231 | Optional: forge as review UI | Gitea with SQLite, one-way mirror, operator-only merge | Najia's decision; RAM |

Two defects found on the way do not wait for the module:
- `GET /goals` sorts priority descending while the documents and the skill manifest say 1 is highest
  (verified in `src/api/routers/goals.py:131` against `aria_mind/GOALS.md:10`, `:68` and
  `aria_skills/goals/skill.json:69`); the board and summary routes sort ascending.
- `GET /goals/board` rewrites the 818 archived goals twice per call and the board page polls it every
  30 seconds (8a, section 3).

Tickets drafted earlier today that this module absorbs: one home for control keys (S-157), the lean work
cycle with pre-fetched inputs (S-168), goal completion needs proof (S-173), proposal triage and outcome
feedback (S-174). The quota relief that cannot wait for it stays separate: cooldown until the provider
reset (S-146) and the daily request budget with a slower cadence and caps (S-147).

## Decisions for Najia

| # | Question | Options | Proposed default |
|---|---|---|---|
| W1 | Build in-house as described, no tracker product | yes / adopt Gitea or another as record | Yes |
| W2 | May a specialist close its own ticket when the server's check passes? | yes / the coordinator keeps the last tick | Yes for types with a runnable check; reviewer for judgment types |
| W3 | Your own sprint tickets (the AA+ files) | same board as a type with its own view / stay as files, linked | Linked first; same board later |
| W4 | The 828 completed goals have no evidence | relabel "closed, legacy" / leave as done | Relabel |
| W5 | The 73 parked goals and 26 waiting proposals | review once in the new Inbox / close everything older than a date | Review once, with bulk actions |
| W6 | The Python heartbeat loop also edits goals | stop it / share the claim | Stop it |
| W7 | Retire `hourly_goals`, the task queue, their tools and page | yes / keep | Yes |
| W8 | When something needs you | dashboard badge only / daily digest / immediate message for high-impact approvals, and through which channel | Badge now; channel decided with the observability review |
| W9 | "Do not re-propose" rule scope | this ticket / similar titles / a topic | Similar titles, matched by the server, confirmed by you |
| W10 | A forge for pull-request review | later, Gitea / never | Later, only if you want it |
| W11 | Personal tickets | a visibility flag set by you / default private for everything not technical | Flag, default private for tickets you create |
