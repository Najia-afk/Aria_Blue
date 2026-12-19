# PKG 13-D — Ticket skill beside her tools; cost per ticket; reads that tell the truth
Points 10 · Budget 120 tool calls · Restart `aria-api`, `aria-engine` · Review: none · Model: routine

**Goal.** She can use tickets with tools of her own, beside everything she has today.

1. **S-225 Ticket skill (5).** A `tickets` skill (manifest and thin calls through `api_client`) beside
   her goal, sprint and hourly tools. Every goal and sprint capability she has today is mapped to a
   ticket call and tested; the mapping table is in the skill's `SKILL.md`. Nothing is retired (B-38);
   a name retired later answers with its replacement (Z-39). The new skill goes into no skill set
   that every agent carries: the publisher's tool names are equal before and after. Z-18: her own
   trial on her current goals is part of the mapping: write the one batched question for the lead to
   send; do not send it.
2. **S-227 Cost per ticket (3).** Runs (13-A) linked to tickets, sessions and usage rows; one route and
   one tool field return provider requests and tokens per ticket.
3. **Reads that tell the truth (2)**, found by S-250. `schedule__list_jobs` and
   `schedule__get_due_jobs` read a key that `GET /schedule` does not return (always empty);
   `hourly_goals__get_current_goals` sends `hour`, which the route ignores;
   `GET /goals/sprint-summary` ignores `sprint`. Each returns what its name says, or says what to call
   instead. No tool is removed.
4. **A-5, A-6 (2).** A read tool for the consent queue (what waits for the operator, with its status)
   and the reason a job of hers failed, readable by her. Evidence: `COUNCIL-1-aria.md`, rows A-5, A-6.

**Read first.** `aria_skills/{goals,sprint_manager,hourly_goals,schedule}/` (manifest and code),
`aria_skills/api_client/` (code and `skill.json`), the routes of 13-B and 13-C,
`aria_engine/tool_registry.py` (the consent queue entry), `tests/unit/test_tool_contracts.py`,
`tests/unit/test_isolated_agent_and_drafts.py`.
**Not here.** The executor (13-E1). Loading fewer tool schemas (14-A).
**Lead checks after deploy.** Publisher's tool names equal. Tool schemas sent to her: count before
and after. One ticket created and read through the routes, no model call.
