# PKG 16-T — Trace a path through the layers, both ways, with a filter
Points 8 · Budget 90 tool calls · Restart `aria-api`, `aria-web` · Review: lead runs it on the restored copy · Model: careful

The owner, 2026-12-19, of the live diagram, which she likes: "if we review in detail there is no
mapping between an engine schedule, an agent, a skill or several, through the API and the
guardrail, then the API route and the ORM and the database; neither is there the opposite, when
we fetch; neither a filter." And: "skills, when 0, are shown, same for agents etc."

Today each box opens on its own list (jobs, agents, skills, routers, tables) and the lines join
layers, not items. What is stored to join items: a run has `job_id`, `agent_id`, `session_id`
(`aria_engine.runs`); a message has `session_id` and `tool_calls` (`aria_engine.chat_messages`,
live and archive); a session started by another carries `metadata.started_by_session`; a tool
call row has `agent_id` and no session (`aria_data.skill_invocations`). What is **not** stored:
which route a tool call reached, and which table a request touched. That part can only be read
from the code: `tests/unit/test_api_path_contract.py` already reads every call a skill makes to
the API (`call_sites`), and the routers name the ORM models they use.

1. **The declared map (2).** One module, built once when the API starts and kept in memory,
   reads the code and answers: tool → the routes its handler calls (method, path; the reading of
   `call_sites`, moved to where the API and the test both import it); route → its router, and
   the ORM models its handler names, each marked read or write (a model in a `select` is read;
   `add`, `insert`, `update`, `delete`, `merge` are writes; when it cannot tell, by the HTTP
   method, and it says so); the guards that stand on the way (a tool the consent gate holds; a
   route that depends on the signed caller; the allowance at the model gateway; the memory
   scopes; the write-path check). A test holds it to the path-contract test's reading and to the
   models that exist. Nothing here is a count.
2. **The trace (3).** `GET /flow/trace?from=<id>&minutes=`: `from` is a job, an agent, a skill,
   a tool, a router or route, a table or a store group. It answers the path through every layer
   in both directions, each step with its basis:
   - **measured** (from stored rows of the period, with counts): job → its runs → the agent →
     the session → the tools called in those sessions (from `tool_calls`), and the sessions those
     sessions started (delegations), followed the same way; for an agent, a skill or a tool, the
     jobs and agents that reached it.
   - **declared** (from the map, no count): tool → routes → tables, read or write; and backwards
     from a table to the routes, tools, agents and jobs that can reach it, the measured ones
     first.
   - Guards on each step, by name.
   Reads only; limits in the catalog section `flow`; a source that fails is named in
   `unavailable`. `tests/unit/test_runs.py` lists the readers of run rows.
3. **The page (3).**
   - A filter above the drawing: type to find a job, agent, skill, tool, route or table (names
     from the answer, not typed in the page); choosing one traces it. A child of an open box has
     a "Trace" action too. "Clear" ends it.
   - A trace lights the path across all layers and dims the rest: measured steps as solid lines
     with their count, declared steps dashed with no count, and the legend says which is which.
     Writes and reads are told apart (direction and colour: towards the database for a write,
     back from it for a read). A guard is a small mark on its step, named in the panel.
   - The panel lists the path as steps in order (job, agent, tools, routes, tables), each one
     pressable to trace from there; it says "measured in the period" or "declared in the code"
     once per group.
   - One rule for what had no traffic, in every box (jobs, agents, skills, routers, tables): it
     is shown, muted, after what moved; one switch "Hide idle" hides it everywhere and leaves a
     line "N idle". The "N not called" line of Skills goes; the length limit with "N more in
     the panel" stays.
   - Phone and keyboard as the diagram has them. No new `innerHTML` with server data, no
     library download, existing colours.
**Read first.** `src/api/routers/flow.py`, `static/js/flow.js`, `templates/_flow.html`,
`tests/unit/test_flow.py`, `test_web_flow.py`, `tests/unit/test_api_path_contract.py`,
`scripts/generate_reference_docs.py` (how it parses routers), `aria_engine/runs.py`,
`aria_engine/tool_registry.py` (the consent gate), `src/api/deps.py`, the catalog section `flow`.
