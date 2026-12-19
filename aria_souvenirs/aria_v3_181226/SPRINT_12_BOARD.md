# Sprint 12 — Board (validated by the council on 2026-12-18; execution started)
**Sprint:** 12
**Created:** 2026-12-18
**Base commit:** `9674b01` (2026-12-14)
**Theme:** Make Aria's work traceable and affordable: stop silent losses and leaks, live inside the
1,000 requests a day, give her real tickets, tell the truth in memory, and bring the stack and its
licences up to date.

The five-seat council voted on this board and signed its resolution on 2026-12-18
([council/RESOLUTION.md](council/RESOLUTION.md)); where a row below and the resolution differ, the
resolution wins. Execution is recorded in [PROGRAMME_LOG.md](PROGRAMME_LOG.md). The section
"After the council" below lists the tickets the council added and the first wave as it is executed.
Evidence for every line is in [reviews/](reviews/); tickets with their own file are in [sprint/](sprint/).

**State column:** `Done` · `Ready` (AA+ ticket written, needs no decision) · `Decision` (Najia decides
first; see the decision list) · `Decided` (decided by Najia today, ticket to write) · `To write`
(no decision needed, ticket not yet written) · `Absorbed` (covered by another ticket).

**Source column:** R1 memory architecture, R2 memory data, R3 context/cache/quota, R4 privacy and
multi-user, R5 dashboard UX, R6 documentation, R7 stack currency and licences, R8 work tracking
(8a-8d and synthesis), R9 workspace and endpoints, R10 resources and observability, R11 single source
of truth, HC the lead's health check.

## Standing rules added by Najia on 2026-12-18

These join the six hard constraints of the sprint prompt and apply to every ticket below.

0. **Aria is autonomous and stays autonomous. This comes first; tools are built for her afterwards,
   in service of that.** New tools arrive beside what she has and nothing she uses is withdrawn until
   her own usage has moved on. The server informs her and does not overrule her judgment of her own
   work. She runs her loop; an executor runs only what she queues. The provider's limit is shared out as
   an allowance she sees and spends, not as caps on her. The gates decided in December stay as they
   are, and no new veto is added. Sprint 12 gives her more options and more capability.

7. **Open source and free, commercial use possible.** Aria's own licence reserves commercial use to
   Najia. Every dependency, image, model, front-end library and tool must be open source, free of
   charge and under a licence that allows commercial use, with no paid tier for a feature in use.
   Copyleft software may run as a separate unmodified service; its code is never copied into or linked
   with Aria's code.
8. **Modular, one source of truth, nothing hardcoded.** Models come from `aria_models/models.yaml`,
   tools from `skill.json`, agents from `AGENTS.md` and the agent table, jobs from `cron_jobs.yaml`,
   routes from the FastAPI app. Code, UI, skills, prompts and documents read those sources; no fact is
   typed twice; a feature is a module that can be added or removed.
9. **Every store states its clean-up.** A ticket that adds a table, graph entities, vectors or files
   says how long they are kept and what removes them.
10. **All model calls go through the LiteLLM proxy**, as `models.yaml` already declares (S-210).

Tickets written before rules 7 to 9 were stated (S-144 to S-167) are checked against them when
implemented; in particular tunable values move to the configuration modules.

## Track 0 — Done today

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-143 | Nightly tests ran zero tests since 2026-12-14 | P1 | 1 | Done | HC · [ticket](sprint/E13-S143-nightly-tests-collection-error.md) |

## Track 1 — Stop losing, leaking and starving

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-144 | Memory writes containing "test" are dropped with HTTP 200 | P0 | 2 | Ready | R1-F1, R2-F5 · [ticket](sprint/E13-S144-memory-writes-with-test-are-dropped.md) |
| S-145 | Filtered semantic search returns nothing | P0 | 2 | Ready | R1-F2 · [ticket](sprint/E13-S145-filtered-semantic-search-returns-nothing.md) |
| S-146 | Quota cooldown ends at the provider's reset and survives a restart (deploys with S-147) | P0 | 2 | Ready | R3-F2 · [ticket](sprint/E13-S146-quota-cooldown-until-provider-reset.md) |
| S-147 | Her daily allowance: refilled through the day, shown to her in every cycle, hers to spend; two protected reserves (Najia's chat, the jobs Najia asked for); no iteration cap added on her turns | P0 | 5 | Decided (D-0); numbers by vote | R3-F1, designs A and B |
| S-148 | Owner login on dashboard and ingress; API key out of the pages; ports bound | P0 | 5 | Decision X1 | R4 risk 1, R5-20 |
| S-149 | User data out of the public repository; untrack `aria_memories/` files | P1 | 3 | Decision X2 | R4 risk 2 |
| S-150 | Telegram webhook requires its secret; routes unmounted while unconfigured | P1 | 1 | Ready | R4 risk 5 · [ticket](sprint/E13-S150-telegram-webhook-requires-its-secret.md) |
| S-151 | Isolated agents receive no memory (working memory, recall, goal titles) | P1 | 2 | Ready | R4 risk 4, R1-F6 · [ticket](sprint/E13-S151-isolated-agents-receive-no-memory.md) |
| S-152 | Public posts require a writer's draft, enforced in code | P1 | 3 | Ready | HC · [ticket](sprint/E13-S152-public-posts-require-a-writers-draft.md) |
| S-216 | Goal list sorts priority the wrong way round (1 is highest) | P1 | 1 | To write | R8c-F3, verified by the lead |
| S-203 | Security patch refresh: certifi, aiohttp, remove GraphQL, Traefik 3.8.3 | P1 | 3 | To write | R7 S7-06, S7-07, S7-13 |
| S-243 | Bind host model servers and other host services to 127.0.0.1 | P1 | 1 | To write | R10-04 |
| S-181 | GET routes must not write (`/goals/board`, `/memories/search`, `/working-memory/context`, `/memory-cache/analytics`); schema and index clean-up; `updated_at` on key-value memory | P2 | 3 | To write | R1-F14, F16, R8a |

## Track 2 — Work tracking (Najia: "the most important")

Design and reasons: [REVIEW-8-work-tracking-synthesis.md](reviews/REVIEW-8-work-tracking-synthesis.md).

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-220 | Caller identity reaches the API (agent, session; operator from the key) | P0 | 3 | To write | R8a MUST 2 |
| S-221 | Ticket core beside her goals: catalog, five tables, routes, migration of 902 goals and 51 proposals; she owns board, criteria, order and close | P0 | 8 | To write | R8 synthesis |
| S-222 | Evidence and verification as a service: criteria rows with two marks (met according to Aria, verified by a check), checks that report to her before a close is final, similar-ticket hints, the informing register | P0 | 5 | To write | R8c, R8a MUST 6-9 |
| S-223 | Work area, phase 1: Inbox "Needs me", ticket detail, board, table, activity | P1 | 8 | Decision (S-148) | R8d |
| S-224 | Proposal loop closed: proposals are tickets; decisions carry a reason the agents read; triage of 26 waiting proposals and 73 parked goals | P1 | 3 | Decision W5 | R8a, HC, R9-8 |
| S-225 | Ticket skill beside her current tools; every goal and sprint capability mapped and tested; an old tool is retired only when she no longer uses it | P1 | 5 | To write | R8c, R8a MUST 12 |
| S-226 | Executor for the assignments she queues: claim and lease, packet in the specialist's prompt, one closing call, the result returned to her as an event; it never chooses work for her | P0 | 8 | To write | R8c, R9-1, R9-2 |
| S-227 | Cost per ticket: runs linked to sessions and usage rows | P2 | 3 | To write | R8a MUST 10 |
| S-228 | Workspace git: commits by the API with agent author and ticket trailer; bundle in the backup | P2 | 3 | To write | R8b |
| S-229 | Retire old paths only where her usage has stopped: hourly goals, task queue, cycle log files, per-cycle memory keys; heartbeat loop stops editing goals | P2 | 3 | Decision W6, W7 | R8a |
| S-230 | Work area, phases 2 and 3: register, bulk actions, saved views, timeline, reports | P3 | 8 | To write | R8d |
| S-231 | Optional: Gitea as pull-request review UI with a one-way mirror | P3 | 5 | Decision W10 | R8b |
| S-157 | One home for control keys | — | — | Absorbed by S-221, S-226 | R1-F3 |
| S-168 | Lean work cycle with pre-fetched inputs | — | — | Absorbed by S-226 | R3 design C |
| S-173 | A goal that promises a live change cannot close on documents | — | — | Absorbed by S-222 | HC |
| S-174 | Proposal triage and outcome feedback | — | — | Absorbed by S-224 | HC |

## Track 3 — Memory that tells the truth

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-153 | Seeding never stores a duplicate; the `skip_existing` flag stays accepted and the answer says what happened; write-time dedup; index (edits one job text) | P1 | 2 | Ready | R1-F4, R2-F8 · [ticket](sprint/E13-S153-seed-memories-dedup-cannot-be-switched-off.md) |
| S-158 | Working-memory hygiene: expired rows, checkpoint recency, scheduler write-back | P1 | 2 | Ready | R1-F9, R2-F6 · [ticket](sprint/E13-S158-working-memory-hygiene.md) |
| S-165 | Retrieval evaluation set (before any ranking change) | P1 | 2 | To write | R1-T16 |
| S-154 | Remove 26.7k duplicate and content-free semantic rows once, audited | P1 | 3 | Decision M1 | R1-T4, R2 clean-up |
| S-155 | Validity on memories: superseded flag; mark the rejected-initiative memories; store the correction | P1 | 5 | Decision M2 | R2-F2 |
| S-156 | Recall policy by session type and agent; recall log with ids | P1 | 5 | Decision M3 | R1-T5, R3-12 |
| S-159 | Souvenir ingest: scheduled, chunked, importance above the recall floor | P1 | 3 | To write | R1-F7, R2-F16 |
| S-160 | `unified_search` backends, knowledge-graph search by words, contract tests, result counts in telemetry | P2 | 5 | To write | R1-F10, R2-F7, F12 |
| S-161 | Tools to remember and retract on purpose, with provenance | P2 | 5 | Decision M4 | R1-T15, R2 code 7 |
| S-162 | Consolidation: real or stopped; importance recalibrated | P2 | 3 | Decision M5 | R1-F8, R2-F10 |
| S-163 | Seed outcomes, not 500-character headers | P2 | 3 | To write | R2-F3 |
| S-164 | One embedding function; no zero-vector fallback | P2 | 3 | To write | R1-F12 |

## Track 4 — Quota, context and the model path

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-166 | Record every provider request, its own duration and the model that answered | P1 | 2 | Ready | R3-F3, F7 · [ticket](sprint/E13-S166-record-every-provider-request.md) |
| S-167 | Delegation returns the answer and file paths, the full transcript stays readable on demand; tool results are capped only once range reads exist (S-281) | P1 | 2 | Ready | R3-F6 · [ticket](sprint/E13-S167-delegation-returns-answer-only-and-tool-results-are-capped.md) |
| S-210 | One model path: upgrade the LiteLLM proxy and route the gateway through it; retries in one layer; OpenRouter key leaves the API container | P1 | 8 | Decided (window) | Najia 2026-12-18, R7 S7-16 |
| S-169 | Tool profile per job | — | — | Absorbed by S-271 | R3-F4 |
| S-170 | Mind files per job type | — | — | Absorbed by S-271 | R3-T10 |
| S-171 | Reasoning setting and timeout from `models.yaml` | P2 | 3 | Decision Q4 | R3-F8, T8 |
| S-172 | Token guards count tool schemas | P2 | 2 | To write | R3-F10 |

## Track 5 — Stack currency and licences

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-202 | Hashed lock per image; host tests from the same lock; one scheduler code path | P1 | 5 | To write | R7 S7-01, S7-11 |
| S-212 | Open-source browser service in place of the SSPL browser image | P1 | 5 | To write | R7 S7-21 |
| S-213 | Component inventory with licences, allow-list check, generated third-party notices | P1 | 3 | To write | R7 S7-22 |
| S-214 | Advisory watch: host inventory, OSV lookups, tables, `/security` list, no model calls | P2 | 5 | To write | Najia 2026-12-18, R7 section H |
| S-204 | Base images by digest; remove unused profiles; small infrastructure items | P2 | 3 | To write | R7 S7-04, S7-17, S7-19 |
| S-205 | Remove unused dependencies, lift dead caps, show and fix deprecations | P2 | 3 | To write | R7 S7-02, S7-08, S7-09 |
| S-206 | FastAPI to the current release | P2 | 3 | To write | R7 S7-10 |
| S-207 | Versioned schema steps | P2 | 3 | To write | R7 S7-12 |
| S-208 | Python 3.14 in the images | P2 | 3 | To write (window) | R7 S7-14 |
| S-209 | PostgreSQL 17.12 and pgvector 0.8.7 | P1 | 5 | To write (window, rehearsal) | R7 S7-15 |
| S-211 | The brain container's duties: duplicate heartbeat, failing call, tier files | P2 | 3 | Decision K1 | R7 S7-18, R9-11 |
| S-215 | Host components; container runtime to Colima with the Docker Engine | P3 | 5 | Decision K2 (window) | R7 S7-20, R10-15 |
| S-217 | Platform terms for a commercial Aria: Moltbook, X, free OpenRouter models | P2 | 1 | Decision K3 | R7 section I |

## Track 6 — Host resources and observability

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-240 | Resource collector on launchd, samples table, ingest route, retention | P1 | 5 | To write | R10-01 |
| S-241 | Sentiment without the 4B model: authenticated lookup, calibrated threshold, quality check | P1 | 5 | To write | R10-02 |
| S-242 | Stop the permanently loaded MLX server (2.6 to 3.4 GiB) | P1 | 1 | Decision H1 | R10-03 |
| S-244 | Alert rules, "Needs me" entries, `/resources` page, digest tool | P1 | 5 | Decision H2 | R10-05, R5-2, R5-3 |
| S-245 | Memory guard for the API container; bounded caches | P2 | 3 | To write | R10-06, R3-F12, F13 |
| S-246 | Logging hygiene; Postgres settings that need no restart | P3 | 2 | To write | R10-08, R10-09 |
| S-247 | Docker VM to 3 GiB with 2 GiB swap; Postgres restart settings; limits and reservations | P2 | 3 | Decision H3 (window) | R10-10, R10-12, R10-13 |
| S-248 | The unused monitoring code and profiles | P3 | 1 | Decision H4 | R10-14 |

## Track 7 — Privacy and several users

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-175 | Provenance, sensitivity and owner on memories and sessions; one scope filter; scope in cache keys | P1 | 8 | Decision P1 | R4 T6, T7, R5-10 |
| S-176 | Private session | P2 | 5 | Decision P2 | R4 T8 |
| S-177 | Forget a session or its last messages, including archive and derived rows | P2 | 5 | Decision P3 | R4 T9 |
| S-178 | Retention windows for stores, files and NAS copies; system prompt stored once | P2 | 8 | Decision P3 | R1-F13, R2-F14, R4 T10, T11 |
| S-179 | Provider data policy on free models | P2 | 1 | Decision P4 | R4 T12 |
| S-180 | Guest agent with a small per-guest memory | P3 | 8 | Decision P5 | R4 T14 |

## Track 8 — Dashboard UX

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-182 | Chat on a phone: composer clipped, list does not scroll | P0 | 2 | To write | R5-1 |
| S-183 | Quota state and failed jobs visible, with the reason | P1 | 3 | To write | R5-2, R5-3 |
| S-184 | Home answers three questions: is she healthy, what did she do, what needs me | P1 | 3 | To write | R5-4 |
| S-185 | Correct wrong numbers (hard-coded status, session cost, totals, chat times) | P1 | 2 | To write | R5-16 |
| S-186 | Navigation rework (43 links; hidden at 1440 px) | P2 | 3 | To write | R5-5 |
| S-187 | Fix `/soul` and `/swarm-recap` | P1 | 1 | To write | R5-6 |
| S-188 | Memory area, step 1: search with an item panel | P2 | 5 | To write | R5-7 |
| S-189 | Memory area, step 2: browse, review queue, health | P2 | 8 | To write | R5-8, R5-11, R5-12 |
| S-190 | "Sources" drawer on chat answers | P2 | 5 | To write (needs S-156) | R5-9 |
| S-191 | Accessibility: light-theme contrast, phone overflow, keyboard and labels | P2 | 5 | To write | R5-13, R5-17, R5-18 |
| S-192 | Lighter pages: large responses and polling | P2 | 3 | To write | R5-14 |
| S-193 | Vendor, pin and sanitise front-end scripts; escape rendered content | P1 | 3 | To write | R5-15, R5-19, R7 S7-03 |

## Track 9 — Aria's workspace and purpose-built operations

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-232 | Workspace catalog: one source for categories, roots, limits and periods | P2 | 2 | To write | R9-12 |
| S-233 | Search over her own files and source; range reads | P2 | 5 | To write | R9-3 |
| S-234 | Write receipts (size, hash, first lines) so no read-back is needed | P2 | 2 | To write | R9-4 |
| S-235 | Digests for the review jobs and the social brief | P2 | 3 | To write | R9-5 |
| S-236 | The calls she gets wrong: repair the `model` argument (any catalog id), answer unknown status names with the valid ones | P1 | 2 | To write | R9-6 |
| S-237 | Artifact index, keep or scratch, archive with notice | P3 | 5 | Decision A1 | R9-7 |
| S-238 | Tool-list exchange: the 15 `api_client` tools she has not called or that always refuse are deferred (still reachable on demand), not dropped; her say on the list once a month | P2 | 2 | To write | R9-9, Aria's seat |
| S-239 | Read-only MCP server for external assistant sessions | P3 | 3 | Decision A2 | R9-10 |

## Track 10 — Documentation and single source of truth

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-194 | Souvenir index, so "latest souvenir" resolves without renaming | P1 | 1 | To write | R6 D-1 |
| S-195 | Facts corrected in place; changelog headings; the unsafe test command and dead Makefile targets | P1 | 2 | To write | R6 D-2, D-3, D-4 |
| S-196 | Sprint prompt as a short core plus process modules; constraints 7 to 10; working with Aria on a quota | P1 | 3 | To write | R6 D-5, D-6 |
| S-197 | Documentation map, link guard, retire dated documents | P2 | 2 | To write | R6 D-7, D-13 |
| S-198 | Reference pages generated from code, with a check mode | P2 | 5 | To write | R6 D-8 |
| S-199 | Operations and architecture split; decision records | P2 | 5 | To write | R6 D-9, D-10 |
| S-200 | One skill guide; lessons by theme | P3 | 2 | To write | R6 D-11, D-12 |
| S-201 | Mind files: which is loaded where; contradictions; generated tool sections | P2 | 5 | Decision D1 | R6 D-14, D-15, D-16 |

## Track 11 — Single source of truth (rule 8)

Ratings per area and the 20 live inconsistencies: [REVIEW-11](reviews/REVIEW-11-single-source-of-truth.md).

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-250 | Path contract guard; the three tools whose routes do not exist are made to work or answer with what to use instead (28 call sites without a route) | P1 | 2 | To write | R11-01 |
| S-251 | Proxy config generator: correct price units, one generator, check mode (before S-210) | P1 | 2 | To write | R11-02 |
| S-252 | Every catalog key has a reader: base URL, timeout, retries (with S-210 and S-171) | P1 | 2 | To write | R11-03 |
| S-253 | The `llm_models` table becomes a projection of `models.yaml` (the `trinity` row is stale since May) | P1 | 2 | To write | R11-04 |
| S-254 | One reader per environment variable (16 names have two defaults) | P2 | 3 | To write | R11-05 |
| S-255 | Agents: one definition, served by the API; rate limits and name maps read it | P2 | 3 | To write | R11-06 |
| S-256 | Job attributes in `cron_jobs.yaml`, not in code or prose | P2 | 3 | To write | R11-07 |
| S-257 | One limits group in the engine configuration (103 constants, 10 defined twice) | P2 | 5 | To write | R11-08 |
| S-258 | Router list written once | P3 | 1 | To write | R11-10 |
| S-259 | Skills: remove the parallel hand lists | P3 | 2 | To write | R11-11 |
| S-260 | Templates read registries: states, focus, jobs, API base, services | P2 | 5 | To write | R11-15 |

Folded into other tickets: embedding dimension from the catalog (R11-09) into S-164; one schema
description (R11-12) into S-207 and S-181; module seams and the work-state catalog (R11-13, R11-14) into
S-221; generated reference inputs (R11-16) into S-198.

## Track 12 — Tools for Aria (rule 0)

What she tried to do for months without a safe tool, and what she asked for today, as tools she may use.

| ID | Title | P | Pts | State | Source |
|----|-------|---|-----|-------|--------|
| S-270 | Autonomy check: every ticket states what it changes for her; no tool is withdrawn before a tested mapping exists and her usage has moved | P0 | 2 | Decided (D-0) | Najia 2026-12-18 |
| S-271 | Deferred loading of tools and documents: she carries what she uses and pulls anything else on demand; nothing is removed | P1 | 5 | To write | R3-F4, T10, rule 0 |
| S-272 | Her own schedule: recurring tickets and wake-ups she creates, honoured within her allowance, without touching `cron_jobs.yaml` | P1 | 5 | To write | Her cron initiative (397 cycles), rule 0 |
| S-273 | Patches she can test: a read-only source snapshot in the sandbox, `propose_patch` with the test result, merge by the operator | P1 | 8 | To write | Her patch initiatives, R9-8, R8b |
| S-274 | A channel to the operator: questions that are not proposals; answers with reasons and expected timing in her packet and in the Inbox | P1 | 3 | To write | Aria today, R8a |
| S-275 | Lessons that accumulate from ticket events without a model call; `tasks/lessons.md` searchable; one weekly reflection | P2 | 3 | To write | Aria today |
| S-276 | Her allowance is visible and adjustable by her (hold requests back for a larger task) | P2 | 2 | To write | Rule 0 |
| S-277 | A first-person change notice after every deploy, which she can answer | P1 | 1 | To write | Aria's seat |
| S-278 | She is asked before a tool is built for her, and her usage decides whether it stays | P1 | 1 | Decided (D-0) | Rule 0 |
| S-279 | A written list of what she may do without asking, with measured conditions for widening it | P2 | 2 | Decision T1 | Rule 0 |
| S-280 | Notes-to-self she writes, loaded into her own prompt, bounded, separate from the soul | P3 | 3 | Decision T2 | Her identity initiative (261 cycles) |
| S-281 | Range reads on files and source, and the full result on demand (before any cap applies) | P1 | 2 | To write | S-167 review, R9-3 |

Already on the board and part of the same intent: remember and retract (S-161), search over her own
files (S-233), digests (S-235), her quota and failed jobs visible (S-183), workspace under git (S-228),
the correction of her false memories (S-155).

## After the council (2026-12-18)

**Tickets added by the council** (full text in the seat reports; decided form in the resolution, sections 4 and 9).

| ID | Ticket | Batch or wave | State |
|---|---|---|---|
| S-281 | Reading the rest: range reads on her files, pages on her list tools | 1 | Ready |
| S-282 | Schema steps at API start have a time limit and fail visibly | 1 | Ready |
| S-284 | No write tool answers "ok" when nothing was stored (four skills, goal routes) | 1 | To write |
| S-285 | `HEARTBEAT.md` states the consent gate on scheduling as the code applies it; drift test | 1 | To write |
| S-277 | Operator notice in every scheduled prompt, which she can answer (with the correction of the autumn's beliefs) | 1 | To write |
| S-181a | Read routes do not write (the code part of S-181) | 2 | To write |
| S-283 | Proposal decisions carry a note and dates; a lean list for her | 2 | To write |
| S-286 | Cap on tool results as a per-tool list she fills, with the read of a cut result by id (was the second part of S-167) | After her answer, seven days after batch 1 | To write |
| U-13 | First-run scripts repaired (file-only part) | 4 | To write |
| C-1 | Refuse a sandbox request that carries the API's key | Waits for Najia (Z-40) | Decision |
| C-2 to C-15, SM-1 to SM-6 | Security and secrets tickets (login window, scanning, rotation, roles, backups) | With S-148 and after | To write |
| DA-1 to DA-10 | Data tickets (restore drill, one dump format, data dictionary, `runs`, idempotent repeats, roles, export, data health, constraints) | Before any purge or drop; with S-207, S-220 | To write |
| U-1 to U-18 | Adopter tickets (quick start, doctor, defaults, instance directory, CI, upgrade notes, uninstall) | After the first wave | To write |
| A-3, A-5, A-6, A-13 | Aria's seat: decision notes (S-283), a reader for the consent queue, the reason a job failed, a checkpoint that keeps its values (S-158) | 2 and after | To write |
| L-1 to L-8 | Lead: baseline, deploy calendar, quota from the provider, sentiment only for people, development sessions off the home folder, "what this changes for Aria", cycle packet, decided items written into tickets | Running | — |

**Changed by the council:** S-236 accepts only catalog ids that support tool calling and are not paid.
S-253 waits until Najia has seen the difference between the model table and the catalog. S-251 and
S-252 move to S-210. S-167 keeps its first part only (delegation returns the answer; a tool reads the
delegate's transcript).

**The first wave, four batches** (resolution, sections 7 and 9; state in the programme log).

| Batch | Tickets | Restart |
|---|---|---|
| 1, no schema change | S-282, S-144, S-145, S-150, S-151, S-152, S-167 (first part), S-281, S-216, S-236, S-250, S-284, S-277, S-285 | `aria-api`, `aria-engine`, `aria-brain` |
| 2, additive schema | S-166, S-153, S-158, S-181a, S-283 | `aria-api`, `aria-engine` |
| 3, the allowance | S-146, S-147 (with the `work_cycle` job text) | `aria-api`, `aria-engine` |
| 4, pages and documents | S-182, S-183, S-185, S-187, S-194, S-195, S-196, U-13 | `aria-web` |

## Proposed order

The list is long because the review was wide. It is not one sprint. Proposed cut:

**Rule 0 first.** Each ticket passes the autonomy check (S-270) before it is implemented; the tickets
written before the rule (S-147, S-153, S-167, S-236, S-250) were restated above.

**Sprint 12 (next sessions): stop losing, leaking and starving.**
Ready tickets first, in this order: S-144, S-145, S-166, S-167, S-158, S-151, S-150, S-152, S-153.
With them the small unwritten ones: S-216, S-236, S-243, S-187, S-182, S-203, S-194, S-195, and the
four that close live disagreements between the catalog and the code: S-250, S-251, S-252, S-253.
As soon as decided: S-147 with S-146, S-148, S-149.

**Sprint 13: tickets.** S-220, S-221, S-222, S-223, S-224, then S-225 and S-226 behind a measurement
(requests per cycle before and after). In parallel, data truth: S-165, then S-154, S-155, S-156.

**Sprint 14: the stack.** S-202 and S-213 first (everything else depends on reproducible locks and one
inventory), then S-212, S-210, S-209 and S-208 in rehearsed windows; S-240, S-241, S-242 for RAM.

**After that:** privacy features (S-175 to S-180), the remaining UX and documentation tracks,
workspace operations.

## Decisions needed from Najia

| # | Question | Proposed default |
|---|---|---|
| Q1 | Her allowance and the two reserves (S-147): how the 1,000 requests are shared | Najia's chat 100, the jobs Najia asked for 200, the rest hers, refilled through the day and shown to her; no cap added on her turns; shares of the limit the provider reports |
| Q2 | 200 tool schemas on every call (S-271) | Deferred loading: she carries what she uses and pulls any other on demand; nothing is removed |
| Q3 | Mind files on every call (S-271) | Rules always, reference parts on demand, identity files untouched |
| Q4 | Reasoning for scheduled work (S-171) | Measured on one job for a week before any change; her answer quality decides |
| X1 | How do you reach the dashboard and which login do you accept (S-148); what made you revert it in October | A short passphrase with a long-lived cookie, HTTPS only, port 5050 bound to localhost |
| X2 | What may be public in the repository (S-149); should today's reviews be committed while the dashboard is open | Code and curated souvenirs; untrack `aria_memories/`; hold today's folder until S-148 is done |
| W1-W11 | Work tracking | See the synthesis; defaults proposed there |
| M1 | Delete duplicate semantic rows with an audit file and a verified backup (S-154) | Yes |
| M2 | Rejected-initiative memories: mark as superseded or delete (S-155) | Mark, keep as history |
| M3 | Which agents receive recalled memory, and about what (S-156) | None for the publisher; goal or task as the query for scheduled work |
| M4 | May Aria store and retract memories herself (S-161) | Yes, with provenance, marking instead of deleting |
| M5 | Spend model quota on consolidation, or stop it (S-162) | Stop until designed |
| K1 | The brain container (S-211): remove its duplicate duties | Yes |
| K2 | Move from Docker Desktop to Colima with the Docker Engine (S-215) | Yes, at the first rehearsed rebuild |
| K3 | Moltbook, X and free-model terms if Aria becomes commercial (S-217) | Decide per platform when that day comes; record now |
| K4 | The LGPL Postgres driver `psycopg`: keep as an unmodified library or use `asyncpg` everywhere | Keep now; switch when a permissive-only tree is required |
| H1 | Stop the MLX 4B model once sentiment works without it (S-242) | Yes |
| H2 | Push channel when something needs you (S-244) | E-mail, plus the dashboard inbox |
| H3 | A maintenance window of about 10 minutes for the VM and Postgres settings (S-247) | Yes, with the Postgres upgrade |
| H4 | The unused Prometheus, Grafana, Jaeger code and profiles (S-248) | Remove |
| P1 | Sensitivity classes and what is "personal" (S-175) | Four classes; rows from your own chats start as personal |
| P2 | Private session: deleted at the end, or never in database and backups (S-176) | Deleted at the end first |
| P3 | Retention per store and for existing NAS copies (S-177, S-178) | Values in review 4; 30 daily and 12 monthly on the NAS |
| P4 | May personal memories go to free third-party models (S-179) | Only with a no-training filter |
| P5 | Who else may talk to Aria (S-180) | Guests with a small memory; one Aria |
| A1 | Archiving her stale workspace directories with notice (S-237) | Yes, nothing deleted |
| A2 | A read-only MCP server for your assistant sessions (S-239) | Yes, after the routes exist |
| D1 | Edits to mind files that contradict current decisions (S-201) | Yes, validated file by file with a reverse patch |
| T1 | What Aria may do without asking, and the conditions for widening it (S-279) | Najia writes the first list |
| T2 | Notes-to-self loaded into her own prompt (S-280) | For Najia |
