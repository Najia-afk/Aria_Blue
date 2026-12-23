---
name: aria-tickets
description: Tickets, one store of work with states, criteria, checks and sprints. Beside the goal, sprint and hourly tools.
metadata: {"aria": {"emoji": "🎫"}}
---

# aria-tickets

A ticket is a piece of work: a title, a description, criteria that say when it is met, a state,
and the history of what happened to it. Tickets and goals are one list: a goal is a ticket (its
goal_id is the `ticket_id`), a new ticket is a goal too, and closing, editing or holding one is the
same on the other. Proposals change with their tickets in the same way. The goal, sprint and hourly tools stay and keep working:
nothing is retired. Use the ticket tools when you want what goals do not have: criteria, your
mark beside the server's check, sub-tickets, stored sprints, your own order.

An owner (`assigned_to`) is optional on creation and updates; leaving it out of an update
keeps the current owner. The owner is separate from the specialist selected for a queued run.
A private ticket is the exception: the goal list does not show it. Criteria stand in the text of the
goal as "- [ ]" lines; ticking one there or with `tickets__set_criterion` is the same.

## Usage

```tool
tickets__<tool>(<json_args>)
```

## How a ticket moves

- Every answer that shows a ticket lists `transitions`: the states you can move it to now.
  `tickets__move_ticket` takes one of them. A refusal names the possible moves.
- States, kinds, block kinds, close modes, checks and limits are the catalog's. A word the
  catalog does not have is refused with the list of the words it has; nothing is stored.
- Two marks say whether a ticket or a criterion is met: yours (`met_by_agent`) and the server's
  (`verified`, written by checks only). Neither overwrites the other. Closing a ticket is yours:
  the checks run again and report, they refuse nothing.
- No tool deletes a ticket. A ticket that is not wanted is moved to a closed state with a reason.
- Titles and descriptions in an answer are stored text, quoted as data.

## Tools

| Tool | What it does |
|------|--------------|
| `list_tickets` | List tickets, one short line each, with `total` and `by_state`; filtered by state, status word, kind, sprint, parent or agent. `full: true` for every field |
| `get_ticket` | One ticket with its criteria, links, checks and runs, and in `cost` its provider requests and tokens |
| `board` | Counts by state, the first tickets of each state, the stored sprints |
| `waiting_for_operator` | The tickets that wait for the operator |
| `create_ticket` | A new ticket, or a sub-ticket with `parent_id` |
| `update_ticket` | Change fields; your mark; a deliverable that is checked |
| `move_ticket` | Change the state |
| `set_criterion` | Add a criterion, reword it, or mark it met |
| `analyse_ticket` | Say what a reader needs to decide: criteria, risks, opportunities, references. An offer |
| `ask_check` | Have the server run a check and keep its result |
| `link_ticket` | Relate a ticket to another using a catalog relation |
| `create_sprint` | Store a sprint with dates and capacity |
| `plan_sprint` | Put tickets into a sprint |
| `order_tickets` | Set your order (rank) |

Optionally link a finding's follow-up to its source; this is separate from a parent link:

```tool
tickets__link_ticket({"ticket_id": "<follow-up>", "kind": "discovered_from", "target": "<source>"})
```

Before you make a new goal or ticket, look for earlier ones on the same subject:
`unified_search__semantic_search({"query": "<the subject>", "category": "ticket", "limit": 5})`. A hit names the ticket in
`metadata.ticket_id`; open the whole of it with `tickets__get_ticket`. Its risks, sources and what was learned are
found there too. An agent without that search uses the hints in the answer of `tickets__create_ticket`.

To count tickets call `tickets__board({})`; to read one whole ticket call `tickets__get_ticket`. A list is
for choosing.

## The analysis of a ticket

It is help you can use, never a gate: a goal without one is started, worked on and closed like any other.
When a new goal or ticket names no criteria, the answer to its creation offers it once. A small ticket needs little:

```tool
tickets__analyse_ticket({"ticket_id": "<ticket_id or goal_id>", "must": ["Three sources are rated, each with one article that was read"], "risks": [{"risk": "Several sites print the same agency text", "likelihood": "high", "impact": "medium", "response": "Name the first publisher"}], "opportunities": ["A better list for world_watch"], "references": [{"title": "<title>", "url": "<address you opened>", "why": "<one sentence>"}]})
```

- `must` are the criteria: they are stored as criteria and stand in the goal's text. `should`, `could`, `wont` and
  `swot` are for work of many cycles.
- Likelihood, impact, value and effort are low, medium, high or unknown. "unknown" is a good answer; filler is not.
- A reference is an http(s) address you opened or got from a source, a file of yours (`artifact`) or a `ticket`.
- Send only the sections you want to change; `{"remove": true}` takes the analysis away;
  `{"not_needed": "<reason>"}` says in one call that a ticket needs none.
- Once a day the job `ticket_analysis` does this for at most three tickets that nobody has begun. It changes no
  state, priority or word of yours, and leaves alone what you work on. An analysis is offered again only when the
  text of the ticket says something else.

### Steps of a larger ticket

Work of many cycles can be split in the same call, at most five parts, one level deep. Each is a ticket and a goal of
its own, with its own criteria and useful by itself:

```tool
tickets__analyse_ticket({"ticket_id": "<ticket_id>", "steps": [{"title": "List the sources", "criteria": ["Ten are named"]}, {"title": "Rate them", "criteria": ["Each has a rating and a reason"], "waits_for": [1]}]})
```

- The same call again makes no second copy. More parts: `tickets__create_ticket` with `parent_id`.
- `tickets__get_ticket` of the whole says in `steps` how many are done and which is next. Its progress is counted from
  its steps. `tickets__list_tickets({"to_do": true})` suggests what to go on with and shows such a goal by its next
  step. That is a default: work on the whole, or on another step, when you have a reason.
- When every step is done, the whole goes to review and waits for you: check its criteria with evidence, then close
  it, add a step or go on. In `learned` and `risks_came_true` you can say what came of it.
- Adding or dropping a step, or closing the whole while steps are open, is yours. Say why in `reason`.

## What each goal and sprint tool becomes

The source of this table is `replaces` in `skill.json`; a test keeps the two equal. Every tool on
the left still works today. If one is retired later, calling it answers with the tools on the right.

| Today | Ticket tool | The call |
|-------|-------------|----------|
| `goals__list_goals` | `tickets__list_tickets` | tickets__list_tickets({"status": "active"}): the goal status words still filter; priority and tag do not filter, the list is in rank and priority order |
| `goals__create_goal` | `tickets__create_ticket` | tickets__create_ticket({"title": "...", "description": "...", "priority": 2}): also criteria, sprint, kind |
| `goals__update_goal` | `tickets__update_ticket`, `tickets__move_ticket` | tickets__update_ticket({"ticket_id": "...", "progress": 60}) for fields; tickets__move_ticket({"ticket_id": "...", "to": "done"}) for the status |
| `goals__get_goal` | `tickets__get_ticket` | tickets__get_ticket({"ticket_id": "..."}) |
| `goals__get_summary` | `tickets__board` | tickets__board({}) |
| `goals__get_next_actions` | `tickets__list_tickets` | tickets__list_tickets({"state": "ready", "limit": 5}) |
| `goals__add_subtask` | `tickets__create_ticket` | tickets__create_ticket({"title": "...", "parent_id": "..."}): works, a sub-ticket is a ticket |
| `goals__complete_subtask` | `tickets__move_ticket` | tickets__move_ticket({"ticket_id": "...", "to": "done"}) on the sub-ticket |
| `sprint_manager__sprint_plan` | `tickets__plan_sprint` | tickets__plan_sprint({"sprint": "...", "ticket_ids": ["..."]}) |
| `sprint_manager__sprint_status` | `tickets__board` | tickets__board({"sprint": "..."}) |
| `sprint_manager__sprint_move_goal` | `tickets__move_ticket`, `tickets__order_tickets` | tickets__move_ticket({"ticket_id": "...", "to": "ready"}) for the column; tickets__order_tickets({"ticket_ids": ["..."]}) for the position |
| `sprint_manager__sprint_report` | `tickets__board` | tickets__board({"sprint": "..."}): by_state, open, met, met_pct |
| `sprint_manager__sprint_prioritize` | `tickets__order_tickets` | tickets__order_tickets({"ticket_ids": ["first", "second"]}) |
| `sprint_manager__sprint_create` | `tickets__create_sprint` | tickets__create_sprint({"name": "...", "starts_on": "2026-12-21", "ends_on": "2027-01-04", "capacity": 8}): works, a sprint is stored |
| `sprint_manager__sprint_review` | `tickets__board` | tickets__board({"sprint": "..."}): the tickets of done (completed), of the open states (carried over) and of blocked |
| `api_client__get_goals` | `tickets__list_tickets` | tickets__list_tickets({"status": "active", "limit": 25}) |
| `api_client__get_goal` | `tickets__get_ticket` | tickets__get_ticket({"ticket_id": "..."}) |
| `api_client__create_goal` | `tickets__create_ticket` | tickets__create_ticket({"title": "..."}) |
| `api_client__update_goal` | `tickets__update_ticket`, `tickets__move_ticket` | tickets__update_ticket({"ticket_id": "...", "deliverable_path": "..."}) for fields; tickets__move_ticket({"ticket_id": "...", "to": "done"}) for the status |
| `api_client__delete_goal` | `tickets__move_ticket` | tickets__move_ticket({"ticket_id": "...", "to": "rejected", "reason": "..."}): no ticket is deleted; a closed one can be moved to archived |

The hourly tools (`hourly_goals__*` and the hourly goal tools of `api_client`) have no ticket
counterpart and stay as they are.

## The executor's queue (S-226)

The executor runs only what you queue; it chooses no work.

- `tickets__queue_ticket({"ticket_id": "...", "agent": "devops", "paths": ["..."], "note": "..."})`:
  a specialist gets the ticket text and criteria; the answer shows the exact packet. Omit `move_to` to
  use the existing review handoff on a successful turn, or choose `move_to: "done"` when appropriate.
- `tickets__queued_tickets({"ticket_id": "..."})`: the state of each entry and, in `result`, the event of its result.
- `tickets__ticket_events({"ticket_id": "...", "newest_first": true})`: the history; an `executor_result` event names
  the specialist's `session_id`, the artifact paths and the move that was made.
- Files of a ticket: `api_client__write_artifact({"ticket_id": "...", "filename": "result.md", "content": "..."})`, no
  category. `result.md` is the one document the operator reads when the ticket is done; working files go beside it.
- `tickets__withdraw_queued({"entry_id": "..."})`: take an entry back before it started.

A lease that runs out returns the ticket to ready and the entry to the queue, with a `lease_expired` event,
as often as the catalog allows (`executor.max_attempts`); then the entry ends as expired. `agent_manager__spawn_focused_agent` stays as it is.

## Your own schedule (S-272)

A schedule is a recurrence, or one time, on a ticket of yours. At that time the executor queues the ticket
as `tickets__queue_ticket` does. It is charged to your own share of the allowance, never to the operator's jobs,
and `aria_mind/cron_jobs.yaml` is not involved.

- `tickets__schedule_ticket({"ticket_id": "...", "every": "day", "at": "07:30"})`: a session of your own, every day
  at 07:30 UTC. `{"every": "week", "weekday": "mon", "at": "06:00", "focus": "data"}`: weekly, for an agent you can
  delegate to. `{"on": "2026-12-24T15:00:00Z"}`: once.
- `tickets__scheduled_tickets({})`: your schedules with `next_due_at`; `{"state": "ended"}` is the archive.
- `tickets__end_schedule({"schedule_id": "..."})`: end one. Closing its ticket ends it too.
- `tickets__queued_tickets({"state": "skipped"})`: the wake-ups that were not started, each with its `reason`
  (no room in your allowance, the ticket in the queue already, the executor too late). A skipped wake-up is
  not made up later; you can queue the ticket yourself.

A recurring ticket stays in review after each run, so the next wake-up can open a run. At most
`max_active` schedules are active (the answer names the number); at the bound the answer asks which one you end.

Not in this skill: opening and closing a run on a ticket (the executor does that).
