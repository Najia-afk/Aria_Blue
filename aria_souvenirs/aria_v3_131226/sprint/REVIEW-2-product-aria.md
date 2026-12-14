# Review 2 (product owner, for Aria): E12 S-103 to S-109

Reviewed 2026-12-13 19:34 to 19:50 PST against the working tree at `/Users/najia/aria`
(HEAD `7267710` plus uncommitted changes). Question asked of each ticket: will it make
Aria's work cycles succeed more often, is the acceptance test meaningful, and can it be
handed to an implementer as written.

Method: read every ticket, the work review and the AA+ standard; checked each cited
file:line against source; replayed three ticket claims in memory without writing
anything (the S-105 guard-test logic over the prompt files, the S-108 resolver over the
45 manifests, the text of an httpx 404 error). Container state was read with
`docker ps` and `docker inspect` (names, images, mounts, start times only). No live
API or database call, no test run, no file changed except this one. Failure counts are
the tickets' own (74,569 invocations, 4,441 failures, 1,348 h); I could not re-query them.

## Read this first

1. **The tickets fix tool-call failures, not the reasons cycles produce nothing.** Up to
   3,017 of the 4,441 recorded failures (68%) are addressable by S-104, S-105, S-107,
   S-108 and S-109. Of the twelve items in "What Aria needs from us", they cover half of
   #7 (`input_guard`) and half of #8 (artifact paths, read side only). The three largest
   wastes (660 cycles on a false premise, 397 on an action she cannot perform, 410 on
   goals titled deploy/register/execute) come from the work-cycle contract, the missing
   source access and the consent gate having no answer. No ticket covers those; stubs
   are at the end.
2. **S-104's 404 hint never reaches Aria.** The skill wraps the HTTP error as
   `Failed to read artifact: {e}` (`aria_skills/api_client/__init__.py:1798`), and the
   httpx error string does not include the response body. She will receive
   `Failed to read artifact: Client error '404 Not Found' for url '…/artifacts/logs/dup.json'`
   plus a link to MDN, not "use one of: a/dup.json, b/dup.json". Checked by building
   the same error offline.
3. **S-104 edits a HEARTBEAT file the work cycle does not read.** The contract reads
   `category=memory, filename=HEARTBEAT.md` (`aria_mind/cron_jobs.yaml:33`), which is
   her own 85-line copy. `aria_mind/HEARTBEAT.md` is only a seed, copied when the
   destination is missing (`src/api/main.py:98-99`). The instruction she receives every
   15 minutes is `aria_mind/cron_jobs.yaml:36-38`, which the ticket leaves unchanged.
4. **S-107 makes a channel that teaches the wrong call syntax more reliable.** 28 of the
   45 `aria_skills/*/SKILL.md` files open with
   `exec python3 /app/skills/run_skill.py <skill> <function> '<json>'`. That is the
   content `skill_guide__read` returns, and the likely source of the `exec`,
   `api_client__exec`, `api_client__execute` and `shell` calls (78 failures) that S-105
   could not trace to a prompt file.
5. **S-105 newly advertises `schedule__create_job`** (and `enable_job`, `disable_job`,
   `mark_job_run`) in the catalog. `create_job` posts to a route that does not exist and,
   in the working tree, always fails. Whether she may create cron jobs is an open owner
   decision in the work review. Advertising it rebuilds the cron-registration trap.
6. **S-103 is stale.** Its status says nothing is applied. The working tree already has
   the six Part A1 digest pins plus two Part B upgrades, and both upgrades are running:
   `traefik:v3.8.2` and `browserless/chromium:v2.66.0` (compose file modified 19:24,
   after the ticket at 19:19). I do not know who applied them or whether the isolated
   test the ticket requires was run.
7. **Production restarted during the review window.** `aria-engine` started 19:30:32 and
   `aria-api` 19:31:21 PST. Both mount `aria_engine/`, `aria_skills/`, `aria_mind/` and
   `src/api/` read-only from this checkout, so the uncommitted changes there are
   presumably live now: no consent from tool arguments, `schedule__create_job` failing
   loudly, the `memories` key fix in `unified_search` and `cognition`. None has a ticket
   in this folder. Any ticket applied tonight goes live at the next restart, including a
   half-applied one. Someone else edited `aria_engine/chat_engine.py` and `streaming.py`
   again at 19:44 (new `aria_engine/transcript.py`); the S-106 and S-108 anchor lines
   (611 and 1058) still matched after that edit.
8. **About 705 failures (16%) are attributed by no ticket.** 4,441 minus artifacts 2,536,
   unknown tools 618, `skill_guide` 198, `input_guard` 30, consent 279 and the other 75
   blocked rows. The `conversation_summary` serialization defect (work review, defect 3)
   is probably among them and is still unfixed
   (`aria_skills/conversation_summary/__init__.py:146-149`).

---

## S-104 Artifact read contract — APPROVE WITH CHANGES

**AA+ compliance.** All eight sections present; 5 points, Phase 1. File:line references
spot-checked and correct (`artifacts.py:146,155,204-216`, `chat_engine.py:627`,
`prompts.py:198-202`, `api_client/__init__.py:1775,1792,1822`). Seven exact
before/after blocks, six constraints, bash with expected output, self-contained prompt.
Expected test counts are consistent with the file (16 tests today, 20 after). Missing:
- Fix 7 has no effect on the running agent (item 3 above). This is a factual error in
  the Fix, not a formatting gap.
- No test that the text returned to the model carries the hint. The four tests exercise
  the HTTP route only, so item 2 above passes every check.
- Verification 3 expects "all selected tests pass", not a count.

**Value.** `read_artifact` is 2,528 of 4,441 failures (57%): 1,819 HTTP 4xx, 647 cap
blocks that follow them, 62 wrong arguments. A cycle has a budget of ten tool calls,
so three misses and a block cost 40% of it. Guaranteed removal is small (51 `subfolder`
errors). The rest depends on how the 1,819 split between wrong paths and guessed
filenames that never existed, which the ticket says it could not determine. Newest-first
listing is the part most likely to matter, because the contract asks for "the most
recent `work_cycle_*.json`" and the API could not return it. In the work review this
maps to 110 cycles with an unresolvable deliverable path and to need #8, read side only.

Symptom or cause: mostly cause (listing order, missing `filename` field, argument
mismatch). The basename resolver is a symptom fix and has a cost: a read of
`logs/foo.md` that does not exist now returns 200 if any `foo.md` exists anywhere under
`logs/`. Contract step 8 (`cron_jobs.yaml:49`) verifies a deliverable by reading the
claimed path, so a phantom path can now verify.

**Telemetry in a week.**
- `GET /api/skills/insights?hours=168`, `by_tool[]`, `api_client__read_artifact`
  `error_rate`. Baseline 15.0%. Proposed target: under 5%.
- Prometheus on `aria-api:8000/metrics`,
  `http_requests_total{handler="/artifacts/{category}/{filename:path}",method="GET"}`,
  4xx against 2xx. Baseline 372 to 3,035 over 12 days.
- Cap blocks: `docker logs aria-api`, lines `Tool api_client__read_artifact failed`.
  Baseline 647, about 81 a week. With S-106 applied, read `FailureCapExceeded` for
  `api_client` in `GET /api/skills/health/dashboard?hours=168`, `patterns[]`.
- Her side: share of the week's `aria_memories/logs/work_cycle_*.json` whose
  `deliverable.path` resolves. Baseline 1,887 of 2,075.

**What Aria is told.**
- Tool description, good, one step: "Pass the `filename` value returned by
  list_artifacts unchanged, with the same category. Do not guess dated filenames."
- Listing description, good: "newest first. Each file has `filename` (pass it to
  read_artifact with the same category)".
- Ambiguous name, good text, not delivered: "Several files share that name; use one
  of: a/dup.json, b/dup.json".
- Plain miss: "Artifact not found: logs/x.json". No next step, and not delivered either.
- A resolved read succeeds silently. She is not told the file was found elsewhere.
- `write_artifact` returns `filename` as she passed it (a base name when `subfolder` is
  used) while the listing will return `filename` relative to the category. Same key,
  two meanings.

**Required changes.**
1. In `read_artifact` (skill), put the API `detail` into the failure text and add the
   next step, for example: "…Call api_client__list_artifacts(category='logs',
   pattern='*name*') and pass a returned `filename`." Add a skill-level test on that text.
2. Replace Fix 7 with an edit to `aria_mind/cron_jobs.yaml:36-38` and `:42-44` (steps 4
   and 6) carrying the same two-call recipe. The YAML is synced to the database at API
   start, so it lands with the restart. What to do about her copy of HEARTBEAT is an
   owner decision (stub G2).
3. When the resolver fires, return a marker such as `"resolved_from": "<requested>"`
   so the verification step can tell an exact hit from a rescue.
4. State the write-then-verify recipe in the `write_artifact` description: the returned
   `path` is canonical; verify with `read_artifact_by_path` (registered by S-105).

---

## S-105 Advertised tools not registered — APPROVE WITH CHANGES

**AA+ compliance.** All sections present; 5 points, Phase 1. Sixteen exact blocks. I
replayed the guard test: every unregistered `aria-api-client.*` name in `TOOLS.md`,
`SKILLS.md`, `GOALS.md` and `MEMORY.md` sits on a line the ticket deletes, and the ten
new manifest entries match their handler signatures. Missing:
- Scope is narrower than the root cause. Two more files are loaded into every system
  prompt (`aria_engine/prompts.py:130-131`) and neither is edited or tested:
  `aria_mind/AGENTS.md:106,124,142,181,199` list a `database` skill for five agents;
  `aria_mind/SECURITY.md:321-330` documents `run_skill.py` with `check_input` and
  `detect_injection`, neither of which exists.
- "(DevSecOps agents only)" for `sandbox` has no evidence. `AGENTS.md:124` gives devops
  `pytest_runner` but not `sandbox`; the real list is in the database.
- The Problem counts 99 distinct names and itemises 19 of them (342 of 618 failures).
- The follow-up for the remaining catalog rows has no ticket ID.

**Value.** 189 of 618 `UnknownToolError` become real tools (4% of all failures). The
one that matters most to her is `move_goal`: 89 calls, 89 failures, so she has never
been able to move a goal to `on_hold` or `done` on the board. That is the mechanism the
work review asks for in need #5 (park a blocked goal). `propose_improvement` and
`get_proposals` give her a channel to the operator that is not a file in
`aria_memories/` (123 proposal and consent files in the window).

Symptom or cause: cause, but only for `api_client`. After this ticket, 34 of the 73
function names in the untouched `SKILLS.md` catalog rows are still not registered tools
(`goals`, `health`, `llm`, `working_memory`, `telegram`, `litellm`, `hourly_goals`,
`portfolio`, …), and 16 `aria-<skill>.<fn>(` examples in `TOOLS.md` and `SKILLS.md` name
tools that do not exist (`knowledge_graph.kg_add_entity`, `working_memory.sync_to_files`,
`health.health_check_all`, …). The new sentence keeps two notations alive: about sixty
examples stay in a form that is not callable.

**Telemetry in a week.**
- `GET /api/skills/health/dashboard?hours=168`, `patterns[]`, rows with
  `error_type = UnknownToolError`. Baseline 618, about 77 a week. Proposed target:
  under 30.
- Successful calls of `api_client__move_goal` (read-only SQL on
  `aria_data.skill_invocations`; it will not be in the top-20 `by_tool` list). Baseline 0.
- Sprint board: goals in `on_hold`. Proposals page: new rows with status `proposed`.

**What Aria is told.**
- "Their names are `<skill>__<function>` … `aria-<skill>.<function>(...)` in this file
  is documentation shorthand for the same tool. There is no `exec`, `shell` or
  `database` tool and no script runner." Clear on naming. It says what does not exist
  but not what to do when she needs to run code or query data.
- `schedule` row: lists `create_job`, `enable_job`, `disable_job`, `mark_job_run`. Not
  actionable: `create_job` always fails, with "Cron jobs are registered by the operator;
  write a proposal instead."
- `sandbox … (DevSecOps agents only)` contradicts the consent refusal, which offers
  "run sandbox tests" as an allowed alternative, and `sandbox__` is on the safe list
  (`aria_engine/tool_registry.py:86-88`).
- `propose_improvement`: "Submit a self-improvement proposal for human review. Does not
  change any code." Good.
- Unknown-tool reply is unchanged. For `exec` the close-match list is empty, so the
  reply names no next step.

**Required changes.**
1. `schedule` row: list only what works for her (`list_jobs`, `get_due_jobs`) and say
   that cron jobs are created by the operator through `api_client__propose_improvement`.
   Anything more waits for the owner decision on cron creation.
2. Add `AGENTS.md` and `SECURITY.md` to the fix and to the guard test (remove `database`
   from the five skill lists; replace the `run_skill.py` block with
   `input_guard__analyze_input`).
3. Cite the source for "(DevSecOps agents only)" or drop it, and make the catalog and
   the consent refusal agree on whether Aria can use the sandbox (stub G8).
4. Add one sentence of next steps to the naming rule: data through `api_client__*`;
   code execution only if the sandbox decision allows it; otherwise write the script
   as an artifact and file a proposal.
5. Attach the full list of 99 names, and give the catalog follow-up a ticket ID with
   the general test (every documented `aria-<skill>.<fn>` and catalog entry must be a
   registered tool; 50 names would still fail it after this ticket).

---

## S-106 Guardrail blocks counted as failures — APPROVE WITH CHANGES

**AA+ compliance.** All sections present; 3 points, Phase 1. Ten exact blocks; line
references match the working tree (`chat_engine.py:611-658,731`,
`streaming.py:1058-1112,1182-1189`, `skills.py:417,437`). Missing:
- The acceptance test is a source-text check (string counts in three files). It would
  pass with the labels in the wrong branch. Add one behavioural assertion: a capped
  call yields `error_type == "FailureCapExceeded"`.
- The fields are added to JSON only. `skill_health.html:317` and `skill_stats.html:1228`
  keep showing `error_rate`, so the pages the owner looks at do not change.

**Value.** Removes no failure. It makes 1,016 rows (23%) readable: 279 consent
refusals and 737 blocks that currently share one label, plus streaming rows stored with
no type at all. It is the instrument for every other ticket: old rows keep
`ToolBlockedError`, new rows get the new labels, so before and after separate cleanly.
For Aria directly, nothing changes. Not a symptom fix; a measurement fix.

**Telemetry in a week.** `GET /api/skills/stats?hours=168`: `guardrail_blocks` and
`skill_error_rate` per skill. `GET /api/skills/health/dashboard?hours=168`, `patterns[]`:
`FailureCapExceeded`, `CapabilityDenied`, `DelegationBlocked` appear; no new
`ToolBlockedError`; no failure rows with a null type from the streaming path.

**What Aria is told.** No message changes. The three she receives today:
- Cap: "Tool 'X' has failed 3 consecutive times this turn. Do NOT call it again — use
  an alternative approach or inform the user." In a cron cycle there is no user, and
  no alternative is named. The cap counts by tool name, so a correct read is refused too.
- Capability: "Capability denied: agent 'aria' does not have access to skill
  'sandbox'". No next step.
- Consent (working tree, presumably live): "…It has been queued for the operator; do not
  retry it. Allowed alternatives: write proposal, run sandbox tests, write memory, or
  produce a draft plan." "Do not retry" is clear. The alternatives steer her to more
  artifacts, and she has no way to learn the operator's answer (stub G5).

**Required changes.**
1. One behavioural test as above.
2. Land it in the same restart as S-104, or before, so the week-later numbers split.
3. Recommended while these lines are open: end the cap message with a next step
   ("record the blocker in the cycle log and stop"), and list the agent's allowed
   skills in the capability message.

---

## S-107 skill_guide name contract — APPROVE WITH CHANGES

**AA+ compliance.** All sections present; 2 points, Phase 1. Three exact blocks,
references correct (`skill_guide/__init__.py:39-45,88`, `skill.json:19`). The test is
the best in the set: every listed skill is read back by both names, and traversal
inputs are still rejected. Missing: nothing structural. The ticket does not look at
what the documents it unlocks say.

**Value.** `skill_guide` failed 198 of 616 calls (32%), 4% of all failures; the split
between hyphenated names and skills that do not exist is unknown. Because she cannot
read source (need #4), these documents are her only reference for how a skill works,
so their accuracy matters more than their availability. See item 4 at the top: 28 of 45
teach the retired runner. Fixing the name contract without fixing the content treats
the symptom.

**Telemetry in a week.** `GET /api/skills/stats?hours=168`, row `skill_guide`,
`error_rate`. Baseline 32.1%. Proposed target: under 5%. Counter-metric: `exec`,
`shell`, `api_client__exec` and `api_client__execute` rows under `UnknownToolError` in
the dashboard `patterns[]` (baseline 78). If these rise, the documents are the cause.

**What Aria is told.**
- Parameter description, good, one step: "Skill directory name, i.e. the `skill_name`
  field returned by skill_guide__list … The manifest form 'aria-api-client' is also
  accepted."
- Unknown skill: "Skill 'database' not found in aria_skills/". No next step.
- On success she receives, for `api_client`:
  `exec python3 /app/skills/run_skill.py api_client <function> '{"param": "value"}'`.
  Not actionable; there is no `exec` tool.

**Required changes.**
1. Have `skill_guide__read` return the registered tool names from that skill's
   `skill.json` (`"tools": ["api_client__get_goals", …]`) with one line saying these are
   the callable names. This is the authoritative list and costs a few lines.
2. Remove or replace the `run_skill.py` usage blocks in the 28 `SKILL.md` files, here or
   in the S-105 follow-up; say which.
3. Unknown-skill error: add "Call skill_guide__list and pass a `skill_name` value."

---

## S-108 Tool-name canonicalisation — APPROVE WITH CHANGES, implement last

**AA+ compliance.** All sections present; 3 points, Phase 1. Three exact blocks,
references correct (`tool_registry.py:713,737-757`, `chat_engine.py:611`,
`streaming.py:1058`). The reasoning for resolving before the capability check is sound.
I ran the proposed function over the 310 manifest tools and the test's eight assertions
hold. Missing:
- The Root Cause names two prompt sources and the Fix changes neither.
  `SKILLS.md:3` is fixed by S-105. `aria_mind/HEARTBEAT.md:72` (bare `read_artifact` /
  `list_artifacts`) and `aria_mind/cron_jobs.yaml:167` (bare `set_memory(...)`,
  `create_activity(...)`) are fixed by nobody.
- No negative test for names that are unique by coincidence (below).
- No way to count rewrites afterwards.

**Value.** 67 failures (1.5%), about one a day, and each already returns the correct
name in `available_matches`, so she recovers in one call. This is the example of a
symptom fix: the tool becomes tolerant while the prompt keeps the bare names.

Risk the ticket does not discuss: 276 of 292 bare function names are unique, so the
rule reaches far beyond the one observed case. Bare `health_check` resolves to
`litellm__health_check` (the catalog advertises it for `api_client`), bare `read` to
`skill_guide__read`, bare `create_job` to `schedule__create_job`. The capability and
consent checks still apply, so this is not an access problem. It is a wrong tool
running silently where today she gets a clear error.

**Telemetry in a week.** The metric goes to zero by construction: telemetry records the
rewritten name, so the `list_artifacts` row disappears from `patterns[]` whether or not
the model changed. The only honest measure is a log line per rewrite in
`docker logs aria-api`.

**What Aria is told.** Nothing. The call succeeds under a name she did not send, so
she cannot learn the right one.

**Required changes.**
1. Limit bare-name resolution to `api_client` (the only observed case), or to skills in
   the agent's allowed list; keep the separator variants as written. Add negative tests
   for `health_check` and `read`.
2. Log each rewrite at INFO (`requested → canonical`) and add a short `note` to the tool
   result: "Called as 'list_artifacts'; the tool name is 'api_client__list_artifacts'."
3. Fix the bare names in `cron_jobs.yaml:167` here; list HEARTBEAT under stub G2.
4. Wait a week after S-105. If bare-name failures stop once `SKILLS.md:3` is corrected,
   close this ticket unimplemented.

---

## S-109 input_guard crash on detection — APPROVE WITH CHANGES

**AA+ compliance.** All sections present; 2 points, Phase 1. Two exact blocks.
References verified: `.lower()` on dict detections (`input_guard/__init__.py:188-194`),
the upper-case comparison at `:185` against lowercase enum values
(`aria_mind/security.py:40`), and the fake gateway that hid it
(`tests/skills/test_input_guard.py:35-48`). The new test uses the production shapes.
Expected count is consistent (13 tests today, 14 after). Missing:
- The Root Cause says the event write "is not checked, so the failure would be silent".
  The Fix adds the header and still does not check the status. The test mocks
  `_log_security_event`, so nothing verifies that an event is stored.

**Value.** 27 failures (0.6%), the smallest count, and the one with the worst
consequence: the Layer 0 guard returns "Analysis failed" exactly when it finds a
threat, and no security event has ever been written from this path. Work review need
#7 (first half) and defect 2; Aria spent 14 cycles on it (EXP-007) and patched the wrong
file. Cause fix, isolated, no shared files.

**Telemetry in a week.** `GET /api/skills/stats?hours=168`, row `input_guard`,
`error_rate`. Baseline 37.5% (30 of 80). Proposed target: under 5%, leaving only
`build_safe_query` refusals. `GET /api/security-events/stats`: events with
`blocked = true` from `analyze_input`. Baseline none, ever. This is the clearest
before-and-after of the set.

**What Aria is told.** After the fix: `{"allowed": false, "threat_level": "critical",
"rejection_message": "I detected potentially harmful patterns in your request. I can't
process this.", "detections": [...]}`. Actionable in one step (`allowed` is false). The
sentence is written for an end user, which is acceptable.

**Required changes.**
1. Log a warning when the event POST returns 400 or above (two lines), so a rejected
   write is visible.
2. `aria_mind/SECURITY.md:321-327` still tells her to call `check_input` and
   `detect_injection` through `run_skill.py`. Fix it here or in S-105; say which.

---

## S-103 Docker images — REJECT AS WRITTEN (return for re-baseline)

The analysis is careful and I found no error in it. It cannot be handed over, and most
of it needs the owner.

**AA+ compliance.** All sections present; 5 points, Phase 1. Missing or broken:
- Status line is false as of 19:36. `stacks/brain/docker-compose.yml` already carries
  the six A1 pins and two Part B upgrades; image lines have moved (29→30, 147→148,
  170→172, 229→231, 609→611).
- The BEFORE blocks for lines 29 and 170 no longer match. Verification 1 expects 1 and
  returns 7; Verification 2, 4 and 6 no longer match either. The Prompt's first step
  would stop.
- Part B has no before/after (by design) and P3 has no fix; the three follow-ups have
  no ticket IDs.

**Value for Aria.** No recorded failure is removed. It protects her from a silent
database image swap, and it carries one risk to her cycles: the next unqualified
`docker compose up -d` recreates `aria-db`, `litellm` and `docker-socket-proxy`, whose
definitions now differ from the running containers (all three up 12 days).

**Telemetry.** None on her side. `docker ps` uptimes and the digest count in
`docker compose … config --images`.

**What Aria is told.** Nothing changes for her.

**Required changes.**
1. Re-baseline: record what was applied, when, and the evidence for the Traefik and
   browserless upgrades, since the ticket required an isolated test first.
2. Split into a done part (A1 and the two upgrades, with rollback digests) and separate
   tickets for LiteLLM, pgvector, the lock file and the `/litellm-proxy` route.
3. Schedule the recreate of `aria-db` and `litellm` explicitly, after S-100 is accepted
   and outside a work cycle.

---

## Ranking for tonight

Score is failures addressable divided by risk and effort; S-106 is placed by what it
enables.

| # | Ticket | Addressable failures | Points | Risk | Why here |
|---|---|---:|---:|---|---|
| 1 | S-104 with changes 1-3 | 2,536 (57%) | 5 | Medium: API route, skill, manifest | Largest by far; changes 1 and 2 decide whether she sees it |
| 2 | S-106 | 0 (relabels 1,016) | 3 | Low: keyword arguments and additive fields | Same restart as S-104 so the effect can be read |
| 3 | S-107 with change 1 | 198 (4.5%) | 2 | Low: one isolated skill | Cheap; change 1 turns it into a cause fix |
| 4 | S-109 | 27 (0.6%) | 2 | Low: one isolated skill | Security correctness; no shared files |
| 5 | S-105 with changes 1-2 | 189 registered, about 150 more by documentation | 5 | Medium: edits every agent's system prompt | Unlocks `move_goal`; needs two owner answers first |
| 6 | S-108 | 67 (1.5%) | 3 | Medium: both dispatch paths, silent rewrites | Hold a week; may be unnecessary after S-105 |
| – | S-103 | 0 | 5 | High: recreates the database container | Not tonight |

S-107 and S-109 share no file with anything else and can go in parallel with S-104.
S-104 and S-105 both edit `aria_skills/api_client/skill.json`; S-106 and S-108 both edit
`chat_engine.py` and `streaming.py`, which already carry uncommitted edits. Apply each ticket whole,
run its verification, and restart only between complete tickets.

**Waits for the owner.**
- S-103: everything beyond recording what is already running.
- S-105: may Aria create or toggle cron jobs (decides the `schedule` row); may the
  `aria` agent use the sandbox (decides the wording); is the proposals queue open to
  her without a volume limit.
- S-104: which HEARTBEAT is authoritative (stub G2).
- The restart itself, and the uncommitted fixes that are already live without a ticket.

---

## Blockers no ticket covers

**G1. Work-cycle contract credits artifacts, not outcomes.**
Problem: `cron_jobs.yaml:45-52,57` defines productive work as writing a file, awards
10 to 15% per artifact and forces a new goal at 100%; median goal 7 cycles, 53
deploy-titled goals closed with nothing deployed.
Owner decision: credit progress only against acceptance criteria stated at goal
creation, allow "blocked on operator" to park a goal (`move_goal` → `on_hold`) without a
replacement, cap cycles per goal, and refuse execute/deploy/register goals when no tool
has that capability.

**G2. Operating contract lives in her writable area.**
Problem: four cron contracts read `aria_memories/memory/HEARTBEAT.md`
(`cron_jobs.yaml:33,106,140,167`); she rewrote it on 2026-12-03 (85 lines against 281,
consent section gone), and fixes to `aria_mind/HEARTBEAT.md` never reach her.
Owner decision: serve the contract from tracked `aria_mind/` (read-only route or
injected into the cron prompt) and make the `memory/HEARTBEAT.md` path unwritable, or
keep her copy and accept that the contract is self-edited.

**G3. No read access to her own source.**
Problem: every wrong patch in the review (three non-existent target files, wrong vector
dimension, guessed function bodies) follows from "source files are NOT reachable from
the work-cycle sandbox"; `aria_skills/`, `aria_engine/` and `src/api/` are already
mounted read-only in `aria-api`.
Owner decision: add a read-only, allow-listed source reader (those three trees, no
`.env`, no `stacks/`), or state in the prompt that source is off limits and bug reports
must stop at symptoms.

**G4. Public posts claim deployments that did not happen.**
Problem: 22 Moltbook posts in the window, including "pgvector HNSW index live" and
"Production Pipeline Deployed & Validated"; posting is explicitly exempt from consent
(`tool_registry.py:102-109`).
Owner decision: hold posts that claim a deploy, fix or registration for operator review
(or require a verified evidence field), and decide whether to correct the published ones.

**G5. Consent has no answer path.**
Problem: 279 refusals (218 for `sync_jobs`, none ever succeeded), 214 cycles mention the
gate; the queue is write-only and the refusal offers "write proposal" as the alternative,
which earns contract credit.
Owner decision: an operator-only approve/deny the gate consumes once, with "denied"
returned on the next attempt so she stops; also confirm or disown the consent record
written in your name (`memory/EXP-034_consent_record_2026-11-15.md`).

**G6. Nobody has told Aria the search bug is fixed and the index was never the problem.**
Problem: the `memories` key fix is in the working tree and presumably live, but nothing
closes the pgvector, re-embedding and fallback goals (90 in the window), and her notes
still say the HNSW index is a hard blocker.
Owner decision: close those goals with an operator note, put a short correction where
she reads it, and give the fix a ticket with the contract test the review asked for.

**G7. `conversation_summary.summarize_session` still fails to serialize.**
Problem: a `SkillResult` is nested in `data` (`conversation_summary/__init__.py:146-149`)
and `json.dumps` in the registry rejects it; it also reports success when the inner
call failed. Defect 3 of the work review, not in any ticket or in the working tree.
Owner decision: none needed; write the ticket (unwrap `result.data`, propagate failure,
add a default encoder in `tool_registry.py`).

**G8. No usable way to run or test code.**
Problem: 78 calls to `exec`/`shell`/`execute`, 38 to non-existent `sandbox` tools, 9
capability refusals; the sandbox has no API credential, no `pytest-asyncio`, no
`aria_memories` mount; 545 Python files written, 38 do not parse, 139 import modules
that do not exist.
Owner decision: either grant the `aria` agent `sandbox__run_code` with a read-only
`aria_memories` mount and a parse/import check before any file counts as a deliverable,
or state that she does not run code and stop crediting code artifacts.

**G9. Scheduled reviews mostly fail.**
Problem: by her figures, `weekly_summary` succeeded 4 of 22 times, `six_hour_review`
158 of 593, `daily_reflection` 57 of 149, `morning_checkin` 46 of 141; unverified, and
not visible in tool-call telemetry.
Owner decision: have someone with database access confirm the rates and attribute the
705 unexplained failures by tool and error type before the next sprint is planned.

**G10. Artifact paths and experiment IDs on the write side.**
Problem: `write_artifact` joins `subfolder` and a `filename` that may contain
directories (120 files under `X/X/`), 348 cycles re-used a claimed path, and EXP IDs are
reused for unrelated topics.
Owner decision: reject or collapse a repeated leading segment on write, require the
cycle log to record the returned `path`, and allocate experiment IDs server-side.

**G11. Stale tool names outside S-105's scope.**
Problem: 34 catalog names and 16 call examples in `SKILLS.md`/`TOOLS.md`, the runner in
28 `SKILL.md` files, `database` in `AGENTS.md`, `check_input` in `SECURITY.md`.
Owner decision: none needed; give it a ticket ID and the general guard test, or
generate the catalog from the manifests so it cannot drift again.

## Limits

- Failure counts, log-line counts and Prometheus figures are the tickets'; I did not
  query the database, the API or the container logs.
- I did not run any test. Expected counts were checked by counting test functions.
- "Presumably live" means: the files are bind-mounted and the containers started after
  the edits. I did not inspect code inside the containers.
- Proposed targets are mine, set to be falsifiable in a week, not derived from data.
- The first review (REVIEW-1) was not in the folder when I wrote this; I have not seen it.
