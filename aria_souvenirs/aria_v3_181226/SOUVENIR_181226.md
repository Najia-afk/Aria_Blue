# Aria v3 Souvenir — 2026-12-18

## Context

Four days after Sprint 11 (2026-12-13/14), with Aria running unattended. Najia asked for: a check that
everything from last time holds; a souvenir of the day; a review, by several personas, of the memory
stack, the caches and the UX; thought on separating several users and on not storing personal things;
a discussion afterwards; and a review of all project documents to make them more modular. During the
day she added: stack currency (libraries, runtime, components), an automated watch for vulnerabilities
in her stack, proper ticketing for Aria's work ("the most important"), Aria's use of her workspace and
where a purpose-built endpoint helps, host RAM and observability, and three standing rules (see below).

This was a review day. One test file and `tasks/lessons.md` were changed. No production code was
changed and nothing was restarted. The work was done by Claude as lead with seventeen sub-agents (ten reviewers, four work-tracking
researchers, three ticket writers); this file records the final state only.

**Not committed.** The repository is public and the dashboard is still open on the network (review 4,
risk 1). The reviews in this folder describe weaknesses that are not yet closed, and souvenirs are also
embedded into Aria's memory. Committing this folder waits for Najia's decision (board, X2).

## Health check: what held since 2026-12-14

- **Containers.** All eleven up, no restart, no OOM kill.
- **Backups.** Local snapshot at 03:15 and NAS delivery at 04:00 fired on the real schedule on five
  consecutive nights (12-14 to 12-18); each run was SHA-256 verified on the NAS and the rotation removed
  one local run per night.
- **Tests.** Host suite: 1,130 collected, all passed. Architecture check: 0 errors.
- **Tools.** 178 failures in 4,860 tool calls since the last restart (3.7%). Artifact reads went from
  88.3% to 98.4% success; calls blocked by guardrails from 216 to 0 (review 2).
- **Work-cycle contract.** 145 cycle logs from 12-15 to 12-18: 116 name an acceptance criterion, 106
  cite evidence, 94 delegate. Seeding has produced no duplicate memory since 12-14.
- **X budget.** $0.29 of $5 spent, three posts.

## Health check: what did not hold

1. **The nightly test job ran zero tests for four nights.** The proxy test added on 12-14 loads a file
   that is not mounted in `aria-engine`; collection stopped with exit code 2. Fixed today (S-143).
2. **The free model quota runs out in the afternoon.** OpenRouter allows 1,000 requests per UTC day
   (the provider's own error text). It was exhausted at 13:16 UTC on 12-16 and 14:55 UTC on 12-17; every
   later job failed with "All configured LLM candidates are in quota cooldown". The fixed 6-hour
   cooldown then outlasted the midnight reset: 3 h 10 of the new quota day were lost on 12-18.
   Successful calls were already 983 to 989 a day from 12-08 to 12-13, so the limit was binding before
   Sprint 11 as well.
3. **The social loop succeeded fully on one day of four.** On 12-15 the writer ended without saving a
   draft, so nothing went to Moltbook; the X job still posted, because its contract told the publisher
   to write a question when no draft exists. On 12-16 and 12-17 all four jobs failed on the quota.
4. **Goals that promise a change to the running system are still closed on documents.** A goal to
   create an API endpoint reached 100% on files under `aria_memories`; the next cycle found the route
   answers 404. A goal titled as a production deployment was completed while its enabling proposal is
   still waiting.
5. **Rejected initiatives return as proposals.** 26 proposals wait for the operator, several of them
   re-submissions (registering her own jobs, the identity updater), two of them duplicates 16 minutes
   apart.

## What changed today

| Change | File | Verified |
|---|---|---|
| The proxy test is skipped where its source is absent | `tests/unit/test_sandbox_egress_proxy.py` | Host: 24 proxy tests pass. `aria-engine`: the nightly command collects 516 tests and runs clean with two skips. The scheduled run of 2026-12-19 03:00 UTC is the remaining check |

Written, not applied: fourteen review reports, one synthesis, the Sprint 12 board and eleven tickets in
AA+ format, ten of them ready to execute.

## The reviews

Each is a file in [reviews/](reviews/). Row counts in the reviews come from `count(*)`; three figures
quoted early in the day came from planner estimates and were corrected (see "Corrections").

**1. Memory architecture.** Storage is healthy: 37,521 valid 768-dimension vectors, no invalid index.
Content and paths are not. Any write containing the word "test" is dropped while the API answers 200.
A filtered semantic search returns nothing (0 of 20 probes for a category with 627 rows). The pointer to
the current goal exists eleven times across two stores and six live copies name six different goals.
Recall mostly serves scheduled jobs and uses the job's own contract as the query. Souvenirs were last
ingested on 2026-09-26. "Consolidation" writes template rows at the highest importance. Nothing in any
store expires.

**2. Memory data quality.** 71% of semantic rows are exact copies (10,808 distinct contents). In eleven
neutral searches 24 of 55 top-five slots repeated an earlier result. The false beliefs of the autumn
(the index is broken; the pipeline is deployed) are still stored, unmarked, in 3,548 semantic rows, 680
thoughts and 110 completed goals, and are now served because search works. Aria has no tool to write,
correct or retract a semantic memory. Telemetry reported 100% success for searches while 94% of answers
were empty. The database grows by about 450 MB a month; each archived session stores its own copy of
the system prompt (323 MB).

**3. Context, caches and quota.** Demand is about 1,700 requests a day against 1,000. The work cycle
and its delegated sessions take 91% of logged calls. 8 to 9% of the quota goes to requests the usage
table never records. A first orchestrator call weighs about 45,000 tokens: 18,600 of mind files and
21,900 of schemas for 200 tools, of which 69 were used in three days. A delegation returns the
delegate's whole transcript (46 KB on average, 454 KB at most). Recorded latency is cumulative per turn;
a call really takes 17 s on average (median 6.8 s). Several caches are decorative.

**4. Privacy and several users.** There is no user concept and no privacy switch; one chat message is
copied into at least six stores. The dashboard on port 5050 needs no credential, adds the API and
operator keys for the caller and prints the API key in its pages (reading verified on localhost; write
actions follow from code and were not exercised). "Delete session" removes two tables only. The
repository is public and tracks 19 files from `aria_memories/`. The isolated publisher still receives
memory in its prompts. Proposed direction: close the dashboard, add provenance and sensitivity to
memories, then a private session and a forget action; for other people, a restricted guest agent
rather than a second Aria.

**5. Dashboard UX.** Broken: chat on a phone in long conversations (Chromium emulation), `/soul`,
`/swarm-recap`. Quota exhaustion is invisible and the "failed" badge on the cron page has no style.
Fifteen memory pages show three different totals and offer no edit and no provenance. The home status
is a hard-coded "ONLINE". Proposed: one Memory area with five views and a "Sources" drawer on each chat
answer.

**6. Documentation.** The documented full-suite command reaches the production API on this host.
`make up` and `make test` have had no compose file since March. The sprint prompt names eleven files
that no longer exist. Three mind files still teach "local, then free, then paid". Proposed: a
documentation map, reference pages generated from code with a check mode, a short core sprint prompt
with process modules, and a souvenir index.

**7. Stack currency and licences.** Three images hold three dependency resolutions and the host tests
a fourth. Reachable today: a high-severity advisory in `graphql-core`, behind a GraphQL route nothing
calls. Python 3.14 in the images is feasible. PostgreSQL 17.12 with pgvector 0.8.7 needs a rehearsed
window. Licence audit of all 111 locked packages, images, models and front-end libraries: the headless
browser image is SSPL or commercial; the LiteLLM proxy image contains a proprietary package Aria does
not use; Docker Desktop is closed source with paid business terms; the Postgres driver is LGPL. All
three local model weights are Apache-2.0. Section H designs the advisory watch Najia proposed.

**8. Work tracking** (four studies and a synthesis). `assigned_to` is empty on all 902 goals; there is
no history; cost cannot be summed per goal. 6.9 of the 9.9 requests of a work cycle only read or write
state. Recommendation: a ticket module inside the five layers, with one catalog file, an append-only
event log, criteria the server alone can pass, one skill with six tools, and a dispatcher in code that
starts the assigned agent with a short packet. Estimated cost: about 7 requests per cycle instead of
16.2. No tracker product is adopted; plain git over her workspace with commits made by the API.

**9. Aria's workspace.** File and source tools are 38% of her calls. One frozen instruction file was
read 275 times in four days. 46% of her writes are cycle logs. At most 2% of her 11,002 files were read
in the window. Eight purpose-built operations would save about 376 requests a day (estimate); the first
two are the ticket module's packet and closing call. Nothing uses MCP today; its real use here is a
small read-only server for external assistant sessions.

**10. Host resources and observability.** The Mac has 16 GiB. Permanent Aria-related demand is 7.5 to
8.3 GiB: the Docker VM 3.6 to 3.9, Docker Desktop helpers 0.9, the MLX 4B model 2.6 to 3.4, Ollama 0.4.
A development session adds about 4.7 GiB. The Docker VM is full, not oversized: 33 MiB free inside and
its swap 100% used. The MLX model stays loaded only for sentiment: the embedding classifier's reference lookup
is sent without the API key (confirmed in code; the refusal itself was not observed). Proposed: fix and calibrate that classifier, stop the MLX
server, give the VM 3 GiB; a one-minute launchd collector and one table instead of a monitoring stack.

**11. Modularity and single source of truth.** Twelve areas rated. The rule holds mostly for tools,
scheduled jobs and tests; it is split, with live disagreements, for models, agents, API paths, the data
model, configuration and documents. Twenty live inconsistencies, none P0. Three registered tools call
routes that do not exist; 28 call sites have no matching route; 43 of 281 routes declare a response
model and no contract test exists. The `trinity` row of the `llm_models` table has been disabled and
pointing at another model since May. 232 of 271 environment reads happen outside the configuration
modules and 16 names have two defaults; 103 limits are constants. The generated proxy configuration is
stale and writes a per-million price as per-token. No model id appears in Python logic.

## Najia's decisions and rules today

- **Open source and free, commercial use possible.** Applies to every dependency, image, model and tool.
- **Modular, one source of truth, nothing hardcoded**, for code, UI, documents and skills.
- **Every store states its clean-up** (database rows, graph entities, vectors, files).
- **All model calls go through the LiteLLM proxy.** `models.yaml` already declares it; the gateway has
  called OpenRouter directly since commit `f10d5ed` (2026-02-18). Neither path records which free
  model answered.
- **An automated advisory watch** for her stack, built in her layers, with no model calls.
- **Ticketing is the most important item.**

## What Aria said

Asked one bounded question about her memory (two tool calls), she answered that working memory and
key-value memories help her; that knowledge-graph queries often return nothing and memory categories
"flood with repetitive goal-progress entries that obscure signal"; that she wishes to know "which
proposal outcomes actually changed system behavior"; and that she is blocked by operator restrictions
and by on-hold goals she cannot resume, without knowing approval timelines. The reviews confirm each
point with data.

## Corrections made during the day

Stated to Najia first, corrected later by a reviewer:

- "Each model call takes 83 to 152 s." That figure is time since the turn began; a call averages 17 s.
- "The LiteLLM proxy is nearly unused." It served 4,020 local calls in three days (embeddings and
  sentiment); only OpenRouter traffic bypasses it.
- "The gateway runs in the engine container." It runs in `aria-api`.
- "The MLX model is needed because filtered search is broken." The filtered query returns its rows for
  that category; the cause is the unauthenticated lookup.
- "1,401 goals; 17 knowledge entities; 9 relations; 0 lessons." Planner estimates. Counted: 902 goals,
  184 entities, 118 relations, 157 lessons.
- "The Telegram channel has been failing since September." That sentence in the last souvenir is about
  the retired gateway; Aria's own Telegram router has never been used.

## Side effects of the review on production

- Three GET routes turned out to write. One search raised the access counter of one memory row; nine
  calls to a cache-analytics route inserted two to four metric rows; one status route made one outbound
  call to Telegram. No memory content was changed. A fourth writing GET was found by reading code
  (`/goals/board`).
- Loading about a hundred dashboard pages for screenshots raised `aria-api` from 362 MiB to 431 MiB of
  its 512 MiB limit; the page loads were stopped and it fell back to 357 MiB within an hour.
- One question to Aria cost two model requests of the day's allowance. A demo account of one external
  tool was used for one read-only look.

## What is still open

- Everything on the board except S-143. The first decisions needed are the request budget (Q1), the
  dashboard login (X1) and what may be public (X2).
- Today's quota was projected to end around 17:40 UTC, during the social chain. Nothing was changed to
  prevent it.
- The estimate of 7 requests per cycle for the ticket module is arithmetic, not a measurement.
- RAM figures for external tools are third-party reports; nothing was installed. The UX designs were
  not prototyped. Phone layouts were checked in Chromium emulation only.
- Not determined: the per-model terms of free OpenRouter models; whether the upgraded proxy starts
  without its enterprise package; memory use of a replacement browser service.

## Lessons

- **A unit test that passes on the host can break the nightly job.** The container sees part of the
  repository. Run the nightly command once in `aria-engine` after adding a test file.
- **Counts come from `count(*)`.** Planner estimates on small tables that were never analysed were wrong
  by a factor of ten.
- **A GET is not always a read.** Four routes write. Read the handler before calling a route during a
  review.
- **A recorded latency is not a call duration** until the code that records it has been read.
- **Loading pages is load.** A hundred page loads moved the API container from 70% to 84% of its limit.
- **Fixing one limit can worsen another.** Ending the cooldown at the reset would move quota exhaustion
  three hours earlier in the day; it has to ship with the budget.
- **Check the licence before the feature.** The browser image, in use since March, is not open source.
- **What the config declares and what the code does can differ for ten months.** `routing.bypass:
  false` next to a gateway that bypasses.

## Branch

- `main` at `9674b01`. Working tree: one test file and `tasks/lessons.md` changed, this folder untracked, and
  `aria_memories/memory/context.json` modified by Aria at runtime (it is tracked; see S-149).
