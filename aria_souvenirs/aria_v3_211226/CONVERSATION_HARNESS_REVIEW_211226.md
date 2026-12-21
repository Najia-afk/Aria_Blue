# Conversation & Harness Architecture Review — 2026-12-21

**Lens:** LLM Harness / Orchestration Architect
**Scope:** Current swarm and roundtable endpoints; chat, session, actor and run lifecycle; subagent collaboration; trace/event projection into chat and activity views; future independent external actors.
**Evidence standard:** Current source and focused tests, not historical prompt claims or running-instance state.

## Executive assessment

Aria already has substantial, purposeful orchestration: roundtable and swarm are distinct collaboration patterns, a normal chat turn has a durable execution trace, delegated sessions preserve parentage, and caller provenance is increasingly server-derived rather than trusted from request text. These are strengths to preserve.

The strongest confirmed defect in this scope is narrower: the live swarm response has real vote and convergence data, but the persisted transcript does not. Once the in-memory result cache is unavailable, the database fallback fabricates neutral-looking vote fields and reports every swarm as unconverged. One implementation-ready ticket is included: [E16-S304](sprint/E16-S304-swarm-archive-fidelity.md).

The requested future addition of an independent actor such as VS Code Copilot is a **design gate**, not a current missing-feature bug. The reviewed contracts distinguish operator, registered agent, session owner, starter and executor in several places, but the swarm/roundtable session model still labels the aggregate as `"swarm"` or `"roundtable"` and stores no initiator lineage. Do not equate an external actor with the operator, Aria, or an `EngineAgentState` identity.

## Review boundaries and inputs

- Read in full: `prompts/ARIA_AAA_SYSTEM_REVIEW_SWARM.md` and `prompts/PO_DOC_IMPLEMENTATION_GAP_ANALYSIS.md`.
- Read in full: `prompts/sprint/ticket-format.md`, `prompts/sprint/execution-and-deploy.md`, and `prompts/sprint/working-with-aria.md`.
- Reviewed current engine/API/model/test/UI implementations and the focused results below. No production/API/model calls, Docker, deployment, runtime-memory content, soul files, or external/third-party source were used.
- This is a source review, not a penetration test. No feature or control absent from this limited trace is claimed to be absent repository-wide.
- No Aria responses were solicited or quoted; all findings are code/test evidence, not attributed to Aria.

## GOOD — working contracts worth keeping

### G1. Chat caller identity and session ownership are deliberately separate

`VerifiedCaller` distinguishes the operator from an agent and its signed session; an agent is proven only after the signed turn and stored session/registered agent are matched (`src/api/deps.py:104-176`). `caller_scope()` derives the read/write scope from that verified caller, treating a named but unproven turn as agent work rather than granting operator scope (`src/api/caller_scope.py:15-38`). Session creation removes request-body copies of server-owned starter/class fields, then derives class and scope from the request and its origin (`src/api/deps.py:180-200,314-352`; `src/api/routers/engine_chat.py:191-286`).

The session row separately stores `agent_id`, `owner_id`, `sensitivity`, `provenance`, and metadata (`src/api/db/models.py:1538-1599`). This separation is a good foundation: `agent_id` should not become an implicit trust grant or a substitute for caller identity.

### G2. Delegation has durable parent links and a first-class run record

A chat turn registers its agent/session identity and starts or joins a run before the tool loop (`aria_engine/chat_engine.py:333-388`). `started_by_session` is written server-side from the calling session and cannot be supplied by the request body (`src/api/deps.py:180-200`). When a delegated session begins, `runs.begin_turn()` opens a `delegation` run whose `parent_run_id` is the open run of the starter; run records are intentionally retained even if the session is later archived or purged (`aria_engine/runs.py:21-31,99-120,197-219`; `src/api/db/models.py:1739-1760`).

The relationship is also discoverable in the dashboard: the child-session endpoint reads working and archived sessions by `started_by_session` (`aria_engine/session_manager.py:1231-1255`), and `src/web/static/js/session-children.js:1-74` presents them folded under the parent. This adds visibility without replacing Aria's delegation flow.

### G3. Roundtable and swarm have intentionally different collaboration contracts

- **Roundtable:** participants receive the topic plus the prior discussion, answer in structured rounds, and a selected synthesizer produces the final answer (`aria_engine/roundtable.py:177-254,422-543`). Per-agent responses and synthesis are persisted to the roundtable chat session (`aria_engine/roundtable.py:769-808`).
- **Swarm:** agents vote in parallel; later iterations consume a pheromone-weighted contribution trail; convergence is computed from actual vote direction and confidence; the final consensus is persisted (`aria_engine/swarm.py:134-305,330-445`). These are not two names for the same orchestrator.

Both use bounded participants/timeouts and retain participant identity in persisted message metadata. Preserve these separate semantics when introducing any additional actor.

### G4. Chat execution tracing has a useful live-and-reload contract

The chat stream has a versioned event envelope and per-turn trace ID (`aria_engine/streaming.py:28-31,567-614,1986-1998`). The stream accumulates tool calls/results and LLM iterations into `exec_trace`, and records `activity_steps` only when their boundaries still describe the stored thinking (`aria_engine/streaming.py:753-756,1056-1072,1216-1230,1391-1424`). The chat template rebuilds the execution graph from saved `exec_trace`, and reconstructs the saved ordering of thinking and tools (`src/web/templates/engine_chat.html:3554-3569,3753-3846`). Focused tests cover live event order, stored boundaries, corrected answers and graph reconstruction (`tests/test_streaming_activity.py:140-228`; `tests/test_chat_activity_dom.py:260-330`).

The existing UI therefore offers useful design analogies—collapsible execution detail, participant labels, chronological events, and folded child sessions—without requiring a copied third-party implementation.

## BAD — source-proven defect

### B1. Swarm history degrades after cache loss (medium; high confidence)

`SwarmOrchestrator._get_agent_vote()` parses the actual `vote_type`, `confidence`, and `duration_ms`, but persists only the contribution, role (`swarm-N`) and `agent_id` (`aria_engine/swarm.py:427-445,840-862`). The final consensus message metadata contains `agent_id` and optional chunk metadata, not the result's `consensus_score`, `converged`, `iterations`, or `total_duration_ms` (`aria_engine/swarm.py:245-305`).

`GET /engine/roundtable/swarm/{session_id}` uses `_swarm_completed` while available, then falls back to the stored session/messages (`src/api/routers/engine_roundtable.py:1119-1194`). That fallback hardcodes each saved vote to `"extend"` / `0.5` / `0`, and the swarm summary to score `0.0`, `converged=False`, and duration `0` (`src/api/routers/engine_roundtable.py:1155-1193`). This is not a faithful reconstruction: the result returned by the live run carries the actual values.

The recap UI presents vote, confidence, convergence and duration as factual history (`src/web/templates/engine_swarm_recap.html:149-209`). Current swarm algorithm tests exercise parsing and consensus, while router tests primarily exercise cached results; neither currently asserts a database-fallback result preserves actual vote metadata (`tests/unit/test_swarm.py:1-20`; `tests/test_engine_roundtable_router.py:1-6,165-250`). This issue is addressed by E16-S304.

## RISKS — preserve distinctions; resolve before external actors

### R1. External actor identity must not be inferred from `agent_id` or session ownership

The operator/agent distinction in chat is server-verified. By contrast, the direct multi-agent session constructors set `agent_id="roundtable"` or `"swarm"` and metadata such as `origin` and `participants` (`aria_engine/roundtable.py:769-787`; `aria_engine/swarm.py:820-838`). The roundtable REST request schema accepts topic/participants and has no explicit actor/initiator field (`src/api/routers/engine_roundtable.py:33-47`); the swarm start handlers likewise pass the request to the orchestrator without an actor context (`src/api/routers/engine_roundtable.py:1040-1080`). The session model has owner/provenance fields, but these constructors do not name a distinct initiator (`src/api/db/models.py:1538-1599`).

This is sufficient evidence for a future design gate, not evidence that a current outside actor is impersonating anyone. Before adding an independent actor, define its authenticated identity and relation to a run separately from: (1) resource owner, (2) task starter, (3) executor/participant, and (4) Aria's registered agent identity. Do not let a body field, display name, shared operator key, or Aria turn signature confer identity or control.

### R2. Agent-level in-memory context is not keyed by session ID

`EngineAgent` keeps one `_context` list on the pooled agent instance, appends each processed message, and builds its next prompt from that list (`aria_engine/agent_pool.py:88-93,124-156,180-194`). `AgentPool.process_with_agent()` forwards extra keyword arguments (`:563-596`), and both roundtable and swarm pass `session_id` into it, but `EngineAgent.process()` does not use a session-keyed context map (`aria_engine/roundtable.py:504-543`; `aria_engine/swarm.py:388-445`). No reset or per-session partition is visible in those call paths.

Mechanism: prior prompts/contributions may remain in an agent's pooled in-memory context when it participates in a later, unrelated collaboration. Whether this is an intentional continuity feature or a cross-task boundary defect requires an explicit context-retention decision. Do not “fix” it by clearing Aria's context globally or discarding continuity without that design decision. Define context key, sharing scope, reset point and retention before an actor-isolation ticket is graded AA+.

### R3. Roundtable/swarm “streaming” is turn/iteration progress, not token-by-token agent output

Each round collects agent responses inside a `TaskGroup`, then invokes `on_turn` for the completed round (`aria_engine/roundtable.py:422-502,249-255`). Swarm similarly gathers the iteration votes before its callback sends them (`aria_engine/swarm.py:330-363`; `src/api/routers/engine_roundtable.py:1278-1387`). The WebSocket's contract is complete `turn` / `vote` events followed by synthesis/consensus and `done`, not agent token deltas (`src/api/routers/engine_roundtable.py:1206-1217`). This is a valid, existing progress model; an external-actor activity view must not imply finer-grained visibility or cancellation semantics than the harness actually offers.

### R4. Current activity surfaces are related, not a single unified actor graph

The chat execution graph represents one chat turn's LLM/tool-call nodes (`src/web/templates/engine_chat.html:1589-1595,3833-3846`). Swarm has a separate recap with participant chips and iteration/vote cards (`src/web/templates/engine_swarm_recap.html:68-81,149-209`), and child sessions are folded under their parent (`src/web/static/js/session-children.js:35-64`). These existing affordances are useful references for a future graph, but they currently describe different data contracts. A shared cross-actor graph needs a canonical event/edge model and retention rules; it is not proven to be a missing UI feature today.

## Current end-to-end contracts (as implemented)

### Chat turn

1. `POST /engine/chat/sessions` constructs a session, derives scope and request class from the verified caller/origin, and server-stamps starter metadata; the request body does not own those fields (`src/api/routers/engine_chat.py:191-286`; `src/api/deps.py:180-200,314-352`).
2. A message turn loads that session, begins turn identity/allowance/run tracking, persists the user message, builds context, calls the gateway, loops through tools, then persists the assistant/tool results (`aria_engine/chat_engine.py:333-430`; streaming counterpart `aria_engine/streaming.py:753-1424`).
3. Streamed chat events provide the UI live activity; the final persisted message carries the trace and step boundaries for reload (`aria_engine/streaming.py:567-614,1391-1424`; `src/web/templates/engine_chat.html:3753-3846`).

### Delegated subagent

1. Aria's agent-manager skill creates a managed session with task context via the API client (`aria_skills/agent_manager/__init__.py:172-234`).
2. The API stamps `started_by_session` and derives the child's request class from the starter; it refuses a turn that tries to open/drive an isolated or agentless session (`src/api/routers/engine_chat.py:191-286`; `src/api/deps.py:180-200,220-352`).
3. The delegated session's turn creates a `delegation` run with a parent run link; the run ID is used to associate provider-usage records, and the run outlives session pruning (`aria_engine/runs.py:21-31,99-120,197-219`).
4. Parent-child session discovery and transcript reads are separate from the chat tool graph; the UI presents the former as folded session children (`src/api/routers/engine_sessions.py:289-307`; `aria_engine/session_manager.py:1231-1255`; `src/web/static/js/session-children.js:1-74`).

### Roundtable and swarm

1. REST/WebSocket accepts the selected topic, participant IDs, and bounded run parameters; the engine coordinates the chosen participants (`src/api/routers/engine_roundtable.py:33-47,496-580,1206-1387`).
2. Roundtable stores per-agent round messages plus synthesis in a `roundtable` session; swarm stores per-agent iteration messages plus consensus in a `swarm` session (`aria_engine/roundtable.py:177-305,769-808`; `aria_engine/swarm.py:134-305,820-862`).
3. The direct endpoints expose synchronous results, background status, or turn/vote WebSocket progress. Cached results are richer than the persisted fallback for swarm, as detailed in B1.
4. The roundtable API loads either working or archived sessions/messages (`src/api/routers/engine_roundtable.py:111-151,753-840,1119-1194`). Archive operations copy message metadata into the archive tables (`aria_engine/session_manager.py:1114-1223`); existing models/data documentation state no independent cleanup for the chat and archive rows (`src/api/db/models.py:1584-1599,1662-1697`; `docs/reference/data-model.md:1-10`).

## Future actor model — design gate, not implementation

For an independent actor (for example, VS Code Copilot), the additive model should make these boundaries explicit before implementation:

1. **Identity:** define a separate actor namespace/type and authentication proof. Never identify an external actor by an `agent_id` string, an Aria-signed turn, or an operator credential.
2. **Ownership and lineage:** model resource owner, initiator, executor/participant, and parent run as distinct relations. Reuse run/task IDs for correlation only after their authority semantics are specified.
3. **Capabilities:** an actor receives only its explicit scope. Attribution or task participation alone does not grant reading/writing Aria's private chat, memories, soul, goals, agent registry, or stopping/steering her autonomous run.
4. **Autonomy:** Aria remains the autonomous orchestrator of her goals and subagents. A sibling external actor may contribute through a bounded, attributable task/result contract without becoming Aria, a supervisor, or a new veto.
5. **Trace:** define a canonical, append-only event stream with stable actor IDs, parent/run/session links, timestamps, outcomes, and explicit source. Project that into existing chat/recap/child-session surfaces rather than collapsing identities into a generic “assistant” bubble.
6. **Retention:** specify which principal owns each event, how working rows archive, when any data is deleted, and how traces behave after the source session is purged. Existing `EngineRun` retention and chat-session archive behavior are precedents, not a complete external-actor policy.
7. **Context:** decide whether agent working context is actor-, session-, task-, or intentionally agent-scoped; specify sharing/cleanup before adding actors that can place content into pooled agent context.

**Design-gated backlog (not AA+ tickets):** choose the actor identity/capability model; decide the context partition/retention semantics in R2; define whether a unified actor/task graph is desired. No “missing VS Code feature” or authorization exploit is asserted by this review.

## Validation and limitations

Focused, service-free tests only; no full suite or integration against a live database:

```text
env -i PATH="$PATH" PYTHONPATH="$PWD/src/api:$PWD" LITELLM_LOCAL_MODEL_COST_MAP=True ../chat-test-env/bin/python -m pytest tests/unit/test_swarm.py tests/unit/test_roundtable_archive.py tests/test_engine_roundtable_router.py -v --tb=short
58 passed in 1.57s
```

The existing router tests do not exercise swarm's database fallback, so B1 is verified from the current write/read code path and its mismatched defaults; E16-S304 calls for focused regression tests. No runtime source, board, index, changelog, or deployment file was changed.
