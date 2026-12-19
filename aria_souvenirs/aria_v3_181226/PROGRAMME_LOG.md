# Programme log — Sprint 12 (started 2026-12-18)

The record of what was checked, built and deployed, in order. Written by the lead. Times are UTC.
No secret, address or key path is written here.

## Baseline before the programme (measured 2026-12-18, read-only)

| Measure | 12-15 | 12-16 | 12-17 |
|---|---|---|---|
| Provider requests answered | 1,135 | 918 | 927 |
| Hours of the day with no answered request | 6 | 10 | 10 |
| Work-cycle sessions | 75 | 53 | 58 |
| Delegated sessions | 57 | 41 | 38 |

Requests per work cycle (review 3, section 6, from the archive of 12-15 to 12-17): about 16.2, of which
9.9 by the orchestrator and 6.8 for each delegated session (0.74 delegations per cycle). The usage table
cannot give this figure per session today; S-166 and S-147 make it a query.

Tool calls 12-15 to 12-17: 3,757 calls on 104 tools, 152 failed (4.0 %). Failures by tool, the baseline
for "a new failure class" after a batch:

| Tool | Calls | Failed |
|---|---|---|
| `api_client__write_artifact` | 291 | 31 |
| `api_client__list_source` | 271 | 24 |
| `agent_manager__spawn_focused_agent` | 154 | 24 |
| `api_client__read_source` | 248 | 10 |
| `api_client__create_activity` | 117 | 9 |
| `agent_manager__send_to_agent` | 9 | 6 |
| `list_source` (bare name) | 5 | 5 |
| `agent_manager__get_agent_stats` | 5 | 5 |
| `api_client__read_artifact` | 487 | 5 |
| `api_client__delete_memory` | 4 | 4 |
| `api_client__set_memory` | 181 | 3 |
| `knowledge_graph__query` | 10 | 3 |
| `api_client__seed_memories` | 19 | 3 |
| `skill_guide__read` | 20 | 2 |
| `api_client__update_goal` | 198 | 2 |

Job counters at 17:50: Work Cycle 17,806 runs, 5,891 succeeded; Social Post 179 runs, 44 succeeded.

Proposals waiting: 26, none reviewed since 12-14. Host test suite: 1,130 tests at the tag
`pre-s12-programme` (commit `a5456c1`). Architecture check: 0 errors.

## Method (council resolution, section 7)

Separate clones without a remote, one ticket per agent, tickets of a package in sequence in one clone.
Integration, host suite with explicit paths, architecture check, a defect review and a security review
of the combined diff, the Python 3.13 run with dummy settings, a tag. The deployed commit is the tagged
one. `aria-api` restarts before `aria-engine`. Three of her cycles are read between batches.

## Pre-checks

| Time | Check | Result |
|---|---|---|
| 12-18 17:45 | `git worktree list` in the live repository | One entry (`main` at `a5456c1`) |
| 12-18 17:45 | Hash of the live `.git/hooks` (13 files, all samples, no `core.hooksPath`) | `9b7a3b32…e4de9889` |
| 12-18 17:45 | Hash of the live `.git/config` | `9d7e94c1…d30aee76` |
| 12-18 17:47 | Last night's backup run `20261218_031500`: six dumps pass `gzip -t`; each holds the dump-complete line; the backup job verified the NAS copies by SHA-256 at 12:02 | Passed |
| | Fresh local dump in custom format, readable by `pg_restore --list` | Before each deploy |
| 12-18 17:52 | Git bundle of the local commits (verified) and an archive of `aria_memories/` and today's folder, in the backup folder outside the working tree | Done; repeated before the first deploy |
| | Encrypted copy of the secret set, made by Najia | Asked; see the resolution, section 6 |

## Tickets

| Time | Event |
|---|---|
| 12-18 16:56 | The three ticket authors stopped on a platform quota error, mid-revision. On disk: S-146, S-150 and S-167 not revised; S-152 cut after its Fix section; S-147 and S-181a not written |
| 12-18 17:38 | Council resolution written (`council/RESOLUTION.md`) and sent to the four seats for round 2 |
| 12-18 17:43 | Eight ticket writers started: allowance (S-147, S-146); engine (S-167, S-281, S-282, S-166); isolation and publishing (S-152, S-150, S-151); memory (S-284, S-181a, checks of S-144, S-145, S-153, S-158); repairs (S-216, S-236, S-250); notice (S-277, S-285, S-283); dashboard (S-182, S-187, S-185, S-183); documents (S-194, U-13, S-195, S-196) |

| 12-18 17:49 | Aria's seat signed with reservations. Accepted by the lead and sent to the ticket writers: S-236 accepts only catalog ids that support tool calling and are not of the paid tier (a named paid model would spend money); the cap of S-167 is a per-tool list, empty at deploy, filled only with tools she names; S-147 defines "room", carry-over and the texts of a skip and a refusal, and carries the edit of the `work_cycle` job text |
| 12-18 17:58 | Adopter and data seats signed with reservations; changes accepted and sent to the ticket writers |
| 12-18 18:10 | Security seat signed with reservations. **The council's validation is complete: four signatures, no contested decision.** Round 2 is recorded in `council/RESOLUTION.md`, section 9. The fact about sandbox calls was corrected (70 runs, 4 to the API, none with a key, all answered 404) and the refusal narrowed to requests that carry a key |
| 12-18 17:55 | Clones without a remote created for batch 1 (`integration`, `b1-a`, `b1-b`, `b1-c`), each at `a5456c1` |
| 12-18 18:19 | All eight ticket writers stopped at the same minute on a platform usage limit. Saved before the stop: tickets S-182, S-187, S-194 and S-216, and the revision of S-282. Not saved: S-147, S-181a, S-183, S-185, S-195, S-196, S-236, S-250, S-277, S-283, S-284, S-285, U-13; S-146, S-152 and S-167 not revised. Their scratch trees hold prototypes (S-284, S-277, S-236, U-13, a first allowance module), kept for the next agents |
| 12-18 19:35 | Restart with a leaner method: one agent per ticket, which writes or finishes the ticket when needed and then implements it in a clone; work is committed as it goes. Six clones (`b1-a` to `b1-f`). First six agents: S-144, S-282, S-151, S-150, S-281, S-277 |
| 12-18 19:35 | Lead's scope decision: the cap on tool results leaves batch 1 entirely and becomes its own ticket (S-286, with the read of a cut result by id), written after she has named the tools to cap. Batch 1 carries S-281 (range reads, pages) and the first part of S-167 (delegation returns the answer; a tool reads the delegate's transcript) |
| 12-18 19:35 | Najia: restarts are fine whenever needed; not losing data comes first |
| 12-18 19:36 | A message from Najia arrived while the six agents ran, and the session cancelled them. Clones untouched. The same six were restarted at 19:52 |
| 12-18 19:40 | Dump method tested: custom-format dump of `aria_warehouse` in 49 s (659 MB), read back by `pg_restore --list` (96 tables in four schemas: 28, 16, 47, 5), globals saved, in the backup folder (mode 700). The only other database is the 7 MB system default |
| 12-18 19:48 | **The host test environment is not production's.** The two containers run Python 3.13 with newer libraries (SQLAlchemy 2.1, Starlette 1.x, FastAPI 0.14x, APScheduler 3.x, Pydantic 2.13+; 68 of 97 packages differ from the host's). Two host environments were built from the containers' own package lists. At the tag the suite gives 1,127 passed and 1 skipped in both (host: 1,130 passed). Every agent and the lead now run the suite under all three; no test runs inside a production container |
| 12-18 20:21 | S-150 implemented (`b1-c`). Its agent reported three things outside the ticket; all three were checked (see "Found during execution") |
| 12-18 20:25 | S-282 implemented (`b1-d`). Its three new statements were run by the lead against the real database in a read-only transaction that was rolled back: both limits set, the lock taken and released |
| 12-18 20:26 | S-144 implemented (`b1-a`). It also makes six write tools refuse an argument they do not take. Measured on four days of her calls: only `update_goal` is affected, 12 of 426 calls pass `notes` or `reason`, which are dropped silently today |
| 12-18 20:28 | S-281 implemented (`b1-b`): optional arguments only, no new tool; the isolated publisher's 45 tools are unchanged |
| 12-18 20:30 | Next four agents started: S-145, S-216, S-167 (ticket revised first), S-152 (ticket finished first). S-151 and S-277 still running |
| 12-18 20:40 | Integration branch: S-288, S-282, S-144, S-150, S-281 applied without conflict. Suite: 1,222 passed on the host, 1,219 passed and 1 skipped under each of the two production environments; architecture check without error; the suite leaves no file behind |
| 12-18 20:52 | S-151 implemented (`b1-e`) and integrated. The lead checked the two points its agent flagged: a session created without `agent_id` still gets `aria` (the request model's default; the dashboard sends the selected agent), and the ORM import used by the isolation check works in `aria-api` and `aria-engine`. A failed isolation lookup costs that turn its recall and goal titles, for any agent: accepted (fail closed, logged as a warning) |
| 12-18 20:55 | Integration branch with six tickets: 1,271 passed on the host, 1,268 passed and 1 skipped under each production environment; no file left behind. S-285 started in `b1-e` |
| 12-18 20:55 | Tickets S-287 (dashboard proxy) and S-288 (scoring tests) written by the lead |
| 12-18 21:00 | S-216 implemented and integrated. S-145 implemented: its exact statements were run by the lead read-only on the real database in a fresh session: 0 rows for `category = lesson` without the settings, 5 with them; after the rollback the settings are back to their defaults |
| 12-18 21:05 | Third stop by the platform's usage limit: the agents for S-152, S-167, S-284 and S-285 stopped (S-145 and S-277 had finished). Saved: a work-in-progress commit for S-285; uncommitted files for S-152 and S-167, copied by the lead as patches |
| 12-18 21:50 | **S-288 deployed alone to the live tree** (tag `s12-s288`, test file only, no restart), so that tonight's 03:00 UTC test run cannot overwrite her scores file whatever happens next. Checks: hooks and config hashes equal to the recorded ones; no ignored path added; fast-forward with `--ff-only --no-overwrite-ignore`; `.env` unchanged (size, mode, time). Proof inside `aria-engine`: the file's 24 tests pass and the real scores file keeps its hash |
| 12-18 21:55 | S-145 and S-277 integrated (two tests of S-145 adjusted for the argument S-151 made mandatory). The notice path was checked in both containers: it resolves to the read-only mount of `aria_mind/`, not writable by her |
| 12-18 22:00 | S-287 (dashboard proxy) and S-289 (test runs inherit no secret) written and implemented by the lead. A third environment was built from the web container's package list (Flask 3.1.3, Werkzeug 3.1.8, requests 2.34.2): the 25 proxy tests pass there, and 10 of them fail on the old proxy |
| 12-18 22:01 | **Release candidate `s12-b1a-rc1`**: S-288, S-282, S-144, S-150, S-281, S-151, S-216, S-145, S-277, S-287, S-289. Suite: 1,338 passed on the host, 1,311 passed and 2 skipped under each of the engine's and the API's package versions, 25 passed under the web container's; architecture check 0 errors; nothing left behind in the tree. A defect review and a security review of the combined diff were started; S-284 and S-285 were restarted |
| 12-18 22:16 | Najia: "Do all", "We have backup so go", "release when you can", then: stop Aria, put everything in production, test, continue, restart the engine afterwards. Ten agents running (the four of batch 1b, S-166, S-153, S-182 with S-187, S-194 with U-13, and the two reviews) |
| 12-18 22:26 | Fresh custom-format dump (51 s, 96 tables, read back) and a bundle of the integration branch; precheck passed |
| 12-18 22:27 | **Aria stopped on Najia's instruction**: `aria-engine` and `aria-brain` stopped, no job running. Reason it is safe for her day: she cannot work before the provider's reset at 00:00 UTC, and hours stopped after it only shift when she spends the day's requests |
| 12-18 22:28 | **Batch 1a deployed** (live tree at `s12-b1a-rc1`, `1c9e735`); notice file placed (not tracked, ignored, not writable from the containers); `aria-api` and `aria-web` restarted, healthy in 16 s and 9 s. Start-up log: "Schema bootstrap: 226 steps ran, 0 failed (44 tables ensured)", "Telegram webhook NOT mounted", no error line. The two reviews were still running: their findings are applied before the engine is started again |
| 12-18 22:33 | **Tested in production, Aria stopped.** Health and schema report clean (no missing table or column). S-287: four climbing paths answer 400, plain paths 200. S-150: Telegram routes 404. S-216: the first eight goals are priority 1. S-144: a marked write is refused (422); a real write containing the word "test" is stored, read back, deleted, gone. S-145: a search with `category=lesson` returns 5 rows of that category in order (0 before), unfiltered and another category work. S-281: a range read answers 200 characters of 12,996 with the next offset; the whole file reads as before; page 2 of the goals works. S-277: the notice loads inside `aria-api` (22 lines). Post-check: the nine running containers keep their ids, `.env` unchanged, 17 jobs enabled, one isolated agent, no idle transaction, no invalid index |
| 12-18 22:40 | **Security review of batch 1a: no blocker.** One high finding: the publisher's isolation can still be undone through other agent routes (not a regression: S-151 closed one of them). Two low findings on the operator notice (leak check holes, near-copies of the label). Three older weaknesses listed (mind-file paths unchecked, the delegation tool can open a publisher session, roundtable selection). Najia: fix all. Ticket S-290 started (isolation on every agent route, mind-file names, notice hardening); the delegation part goes to S-236 |
| 12-18 22:42 | **Defect review of batch 1a: one major, one minor**, both in S-145's chat recall: a database error in the recall query aborted the turn's transaction and lost the user's message; and recall imported the API's settings module. Fixed by the lead (`4a52b6b`): the query runs inside a savepoint that is undone on error, the two scan settings have one definition. The undo was proven on the real database with production's driver, in a read-only transaction: after the error the same session answers again and the setting is back to its default. Nine other tickets clean |
| 12-18 22:45 | S-285 and S-284 implemented and integrated (suite: 1,427 on the host, 1,400 under each production environment) |
| 12-18 22:50 | **Increment `s12-b1b-1` deployed** (`fb331a0`: S-220a, S-285, the recall fix, S-284). The two runtime copies of `HEARTBEAT.md` equalled the old source (she had not changed them), were backed up with a dated name and replaced: three files, one hash. `aria-api` restarted, healthy in 14 s, 226 schema steps, 0 failed, no error line. Tested: health clean; a goal update with nothing to store answers 422; the deployed recall helper returns nothing on a failing query and the session keeps working |
| 12-18 23:05 | **Increment `s12-b4-1` deployed** (`da8e25b`: S-182, S-187, S-194, U-13). `aria-web` restarted, healthy in 7 s. Tested: `/soul`, `/swarm-recap`, the chat page, the goals page and the home page answer 200; the file browser call behind `/soul` answers 200 (it was 401: the proxy sent it the admin key); a climbing path is still refused. The admin key now leaves the proxy only for service control. Suite: 1,452 on the host, 1,406 under each production environment (6 skips there: tests that need Flask, a browser or PowerShell), 38 under the web versions. Not checked: Safari itself (the layout test uses Chromium), and the PowerShell script, which was changed by reading only |
| 12-18 23:10 | **Increment `s12-b1b-2` deployed** (`9914278`: S-167). `aria-api` restarted, healthy in 14 s, 226 schema steps, 0 failed. Tested: the transcript route exists and refuses a read that names no calling session, also when a browser types the identity headers (the dashboard drops them). Suite: 1,504 on the host, 1,458 under each production environment. S-236 (with the refusal to open a publisher session from a turn) and S-292 started; S-185, S-195 and S-283 started |
| 12-18 23:13 | **Increment `s12-b2-1` deployed** (`ea8484f`: S-153), the first restart of the wave that carries a schema statement. Dump 45 minutes old, no dump running. `aria-api` healthy in 17 s; 227 schema steps, 0 failed. The new index is valid, not unique, 1 MB; the lookup plan uses it; no invalid index; 37,552 rows before and after. The `memory_bridge` job text no longer names `skip_existing`. Baseline for "no new duplicates": 26,685 rows beyond the first copy |
| 12-18 23:19 | **Increment `s12-b1b-3` deployed** (`72b5f75`: S-152). No dashboard page and no other code writes to the social route, so the new rule takes nothing from the operator. `aria-api` healthy in 16 s, 227 schema steps, 0 failed. Tested: saving a draft with no acting agent is refused (403) with the reason and the next step; the same with identity headers typed by a browser; reading posts works; the row count is unchanged (524); the two publishing jobs carry the new sentences and the fallback sentence is gone. Suite: 1,631 on the host, 1,585 under each production environment. Not yet exercised: a full social chain (it needs the engine and the model). Drafts saved before this restart carry no author and will be refused at the first chain |
| 12-18 23:25 | **Increment `s12-b2-2` deployed** (`91a7c6d`: S-166). Dump 58 minutes old, no dump running. `aria-api` and `aria-web` restarted; 229 schema steps, 0 failed; the two new columns of the usage table exist and are nullable; 185,277 rows before and after; the usage page and list answer; deleting a usage row without the admin key is refused (403). Suite: 1,665 on the host, 1,619 under each production environment. Known limits stated by the implementer: model calls that bypass the gateway (one route, three skills) still leave no row; streamed rows do not carry the answering model |
| 12-19 00:00 | Fresh dump (59 s, 96 tables, read back). **Increment `s12-b2-3` deployed** (`372d201`: S-283, S-195). `aria-api` and `aria-web` restarted; 233 schema steps, 0 failed; four nullable columns on the proposals table; 51 proposals before and after. Tested: the lean list returns the short rows; a proposal in full carries the decision and outcome fields; a rejection without a note is refused (422) and the proposal is unchanged; the proposals page loads. Documents: no bare test command in the Makefile, no private address in `DEPLOYMENT.md`; `make -n test` prints the explicit paths. Suite: 1,734 on the host, 1,681 under each production environment, 41 under the web versions. The provider's day has reset; Aria stays stopped until the security fixes and the review are in |
| 12-19 00:05 | **Increment `s12-b1b-4` deployed** (`957a27e`: S-250). `aria-api` healthy in 16 s, 233 schema steps, 0 failed. The two repaired writes (an hourly goal, a performance review) were run by the lead through the deployed routes on the real database inside a transaction that was rolled back: both stored a row, and the row counts were back to 34 and 11 afterwards. The path guard reads 205 call sites: 203 served by a route, 2 tolerated for named tickets. Suite: 1,791 on the host, 1,736 and 1,738 under the two production environments. A second review round (defects and security) was started on everything deployed since the first batch |

## Found during execution

**1. A test run overwrote Aria's agent-score file (the lead's own run, 12-18 13:39 UTC). Repaired.**
`aria_agents/scoring.py` saves the scores every tenth recorded invocation to
`aria_memories/knowledge/pheromone_scores.json`. Two tests in `tests/unit/test_agent_scoring.py` record
ten invocations without redirecting that path. The lead's host run of the suite in the live tree this
morning therefore replaced the file (70 invocations, her 50 records) by test data (10 invocations of a
test agent). The running engine still held the real state in memory; a restart would have loaded the
test data. Repair at 20:15: the file was restored from last night's backup (same hash as the backup;
read back from inside `aria-engine`); the overwritten copy is kept in the backup folder. What is lost:
at most the nine invocations recorded since the last save, which any restart loses by design.
The same tests run every night at 03:00 UTC inside `aria-engine`, where the path is her real workspace:
the nightly run has been overwriting the file since the tests exist, and the engine restart of 12-14
loaded such a file (the test agent is in her scores since then). Fix: S-288, on the integration branch
(every test of that file saves under a temporary folder; one test proves the real file is untouched).
It must be live before 03:00 UTC, because S-143 re-enabled the nightly run this morning.
Rule from now on: the suite is never run in the live tree; after a run, a clean clone must show no new
file, ignored files included.

**2. The dashboard proxy can be made to send the admin key to any route** (`src/web/app.py`, function
`api_proxy`). The key is chosen from the start of the path as typed, and the HTTP client then removes
`..` segments, so a path that starts with `admin/` and climbs out again reaches another route with the
admin key; the same holds for the operator key on paths that start with `goals` or `proposals`. Checked
by the lead: the client normalises such a path. Today it reaches `POST /maintenance` (it runs ANALYZE,
no data is changed) and `GET /table-stats`; after this wave it would reach the Telegram operator routes
and the delete of usage rows. Ticket S-287 (batch 1): the proxy refuses a path with empty, `.` or `..`
segments and chooses keys by the first segment of the clean path. It does not replace S-148.

**3. The brain container polls Telegram.** The bot token is set, the poller has run since 2026-10-18
(2,153 poll errors, no received message in the log), its sender filter fails open and it would log the
first 80 characters of a message. It sends no API key, so it cannot open a session. S-150 closes the
API's side (the routes will not be mounted: the webhook secret is not set). The poller is one of the
brain container's duplicate duties: S-211.

**4. The nightly test run starts with the engine's whole environment** (`aria_skills/pytest_runner`,
no `env=`): the production database URL, the API key and the provider and platform tokens. The suite's
conftest only set a default database URL, so inside the container the production URL stayed (the data
seat's remark in round 1.5). With the tests this wave adds, one test that expects "no database" could
have run statements on production. S-289 (in the release candidate): the test process inherits a short
list of names; the conftest sets an address nothing listens on. Her three calls of the tool in 30 days
all failed on the path check before any test ran, so nothing she uses changes.

**5. The first semantic search after an idle period fails.** The local embedding model is unloaded
after some minutes without a call. The next search waits 2.5 s for the embedding, answers 502, and a
120 s breaker then refuses further tries. Seen twice right after the restart (22:29 and 22:31); the
third try at 22:32 worked. Not caused by this wave. For S-164: warm the embedding model at API start
and after idle, or give the first call a longer limit.

**6. `DELETE /memories/{key}` answers 200 for a key that does not exist.** Same class as S-284 (an
acknowledgement for something that did not happen). Passed to that ticket's follow-ups.

**7. The orchestrator loses one skill at random at each start** (found by the implementer of S-167).
`build_agent_skill_map` cuts her 26 candidate skills to 25 by sorting a set on the layer only, so which
of several same-layer skills is dropped changes with each process start: a tool that exists one day is
an unknown tool the next. Ticket S-292, started.

**8. A delegate's transcript is readable only in the session that delegated it** (S-167 as built). Her
next work cycle is another session and is refused. It is the narrow, safe form while the identity
headers are unsigned; widening it to "sessions of the same agent's scheduled work" belongs to S-220.

**9. The dashboard's web server logs "Control server error: Permission denied: '/nonexistent'" at each
start.** Its control socket wants a home folder the container's user does not have. No effect seen;
for the stack track.

**10. Follow-ups from S-195** (outside its scope): private addresses, key paths and the unsafe test
command remain in `prompts/` (4, 2 and 5 files), in older `aria_souvenirs/` folders (14, 2 and 39 files),
in three launchd files and two scripts (the account in a home path), and the unsafe command at
`aria_skills/ci_cd/__init__.py:303`. For S-196 (the sprint prompt), S-149 (what is public) and U-7.

## Observed today (12-18)

- The provider's daily quota ended at 18:02 UTC, after 930 recorded answers. The social chain: the brief
  ran at 17:40, the post (18:02), the publication (18:20) and X (18:45) failed. It is the third day of
  five on which the chain did not complete. The allowance (batch 3) is what protects it.
- From 00:00 to 03:00 UTC nothing was answered: the block of the day before, re-armed at 21:00, ran
  three hours past the reset.
- **Deploy time.** The block is held in the memory of `aria-api` (`aria_engine/llm_gateway.py:295-313`,
  six hours from the last refusal). A restart clears it, and the next request before the reset would
  re-arm it for six hours from then. So `aria-api` is not restarted before 00:00 UTC. Restarted just
  after the reset, it gives her the hours back at once.

## Batches

(filled as each batch is integrated, reviewed and deployed)

## For Najia before S-253 (the model table becomes a projection of the catalog)

Read on 12-18 at 18:05, read-only. The council asked that the difference between the table
`aria_engine.llm_models` and `aria_models/models.yaml` be shown to you before the first overwrite.

| Alias | In the table | In the catalog | What an overwrite would change |
|---|---|---|---|
| `trinity` | Model id of May, context 131,072, **disabled**, marked app-managed, last updated 2026-05-13 | The free router, context 262,144 | The row would show the model that is really used, and be enabled |
| `kimi` (paid) | Disabled, marked app-managed, last updated 2026-05-13 | Present, tier paid | Whether it stays disabled must come from the catalog or from an override you set |
| `qwen3.5_mlx` | Tool calling yes, marked app-managed | No tool-calling attribute | The attribute would follow the catalog |
| `trinity_backup`, `embedding`, `sentiment_tiny` | Same as the catalog, updated 2026-12-14 | — | Nothing |

Three rows are marked app-managed, which is why the sync has skipped them since May. No key value was
read: the table holds a reference to an environment name for the provider keys, not a key.

## 2026-12-19 00:25 to 01:15 UTC — cost first; the next sprints prepared

- **Owner, on cost:** too much cross-testing on the top model. From now: one agent at a time, by package; an agent runs only the tests of the files it touched, once, under one production library set; the lead runs the whole once per package; reviews only where marked; no council; no 300-line ticket. No new agent or package without her "go".
- **Agents in flight were told so at 00:32 UTC** (finish the ticket in hand, touched tests only, report in 25 lines; the two reviewers: confirmed findings only): the allowance (S-147, S-146; clone `b3-a`), S-158 then S-181a (`b2-d`), S-196 (`b4-e`), the defect and the security review of `s12-b1a-rc1..s12-b1b-4`.
- **State:** `aria-engine` and `aria-brain` stopped since 12-18 22:27 UTC; live tree at `s12-b1b-4`; integration branch at `88402aa` (S-290, S-236, S-292, S-185 not deployed). Suite at `88402aa`: engine 1959 passed, api 1961 passed, web 59 passed, 0 failing, architecture check without errors.
- **For her restart:** the change lines promised to her by the tickets come to about 9,000 characters and the notice head holds 4,000. So: a short notice (3,767 characters, accepted by the loader of S-290) and the full list as a new tracked, read-only file `aria_mind/CHANGES.md`, which she reads with `api_client__read_source` (council item A-8). Both are drafted in the session folder (`files/notices/NOTICE_b2.md`, `CHANGES_draft.md`) and go in with the closing batch; every tool name in them was checked against the manifests.
- **Prepared:** [NEXT_SPRINTS.md](NEXT_SPRINTS.md) (sprints 13 to 16 as packages with step budgets, what each needs from Najia, an estimate, and the start prompt for a new lead session); [sprint/PACKAGE_BRIEF.md](sprint/PACKAGE_BRIEF.md); the nine cards of Sprint 13 (`sprint/PKG-13*.md`).
- **Lead scripts added** under `~/.aria_clones/`: `new_package.sh` (clone from the integration head, cards and evidence copied), `t.sh` (an agent's test call), `take_package.sh` (fast-forward into integration), `suite_all.sh` (engine, api, web, architecture in one call, 75 s), `deploy/epic.sh` (dump, precheck, fast-forward, restarts, postcheck in one call). Each was run once on a throwaway clone or on the integration branch.
- **Still to do for Sprint 12:** integrate what the three agents deliver, fix what the reviewers confirmed, add `aria_mind/CHANGES.md`, one suite run, one deploy, place the notice, restart Aria, read three completed cycles; then S-183.

## 2026-12-19 01:04 to 01:10 UTC — closing batch `s12-b3-1` deployed; Aria restarted

- **Integrated since `s12-b1b-4`** (12 commits, tag `s12-b3-1` = `84c31ff`): S-290, S-236, S-292, S-185, S-158, S-181a, S-196, S-147, S-146, the three defects confirmed by the review of the second round (`2cc175d`: S-153 treated a write with other metadata as a repeat; S-152 could link a redo to the wrong refused draft; S-166 counted rows that are not provider requests), `aria_mind/CHANGES.md`, and two test files of S-236 and S-147 that counted each other's database read. Conflicts: `src/api/deps.py` and `src/api/routers/engine_chat.py` (S-236 and S-147 added at the same place; both kept).
- **Suite at the tag:** engine 2146 passed, api 2148 passed, web 59 passed, 0 failing; architecture check 0 errors.
- **Deploy** (`deploy/epic.sh`): dump `aria_warehouse_20261219_0104.dump` (673M, 96 tables, read back); precheck OK; fast-forward; `aria-api` healthy after 14 s, `aria-web` after 9 s; container ids and `.env` unchanged; 17 enabled jobs before and after; isolated agents: publisher; 0 invalid indexes. Rollback: `git reset --keep 957a27e`.
- **Start of the API:** 236 schema steps ran, 0 failed, 46 tables; `/health/db` reports no missing column.
- **Checked in production before her restart:** the allowance route (enforcement on; limit 1000 read from the provider; 0 used; hers now 199; a cycle may start); a session of the publisher opened from a turn is refused (403); a change of the publisher's skills is refused (409) and its four skills are unchanged; `aria_mind/CHANGES.md` is readable through the source route and the notice file is not (403); 205 of 346 working-memory rows are past their TTL (the first clean-up runs one hour after the start and exports them first); 21 jobs carry a class (1 hers, 20 the operator's).
- **Notice:** the short notice (3,767 characters) placed at 01:07 UTC and accepted by the loader in `aria-api`; the previous one is kept under `aria_mind/operator/archive/`.
- **01:07:53 UTC: `aria-engine` and `aria-brain` started** (stopped since 12-18 22:27 UTC). Engine log without errors; scheduler loaded its jobs.
- **Still to read:** her first cycles (allowance line and notice in the stored prompt), the first working-memory clean-up (about 02:06 UTC), the nightly tests at 03:00 UTC (scores file hash before: `9c5d7d343b2c5ea3`), the security review of the second round.
- **Owner, about 01:10 UTC:** US$300 added; "do all" for the five epics that need nothing from her (tickets, memory truth, dashboard, single source with workspace and documents, tools for Aria). Three lanes started from `84c31ff`, one package agent each: `13a` (signed identity, runs, operator log), `13f` (retrieval measured, one embedding path), `14h` (dashboard, operations). Packages and their state are in the session's `packages` table; cards in `sprint/PKG-*.md`. Lines for her change list come in each agent's reply and are added by the lead.

## 2026-12-19, about 01:30 UTC — security review of the second deploy round (`s12-b1a-rc1..s12-b1b-4`)

Stopped early on the lead's instruction (cost): not a clean result for what it did not reach. Only finding 1 was executed by the reviewer; 2 to 6 come from reading. Najia chose to fix finding 1.

| # | Severity | Where | Finding | State |
|---|---|---|---|---|
| 1 | High, 9/10 | `src/api/routers/social.py`, PATCH `/social/{id}` | A caller with the API key alone could change what a writer's draft sends while the draft kept its author | **Fixed** on the integration branch (not yet deployed): any change to what a draft sends makes it a new draft, with the caller as author or none; 7 new test cases |
| 2 | High, 7/10 | `routers/social.py` (save of a draft), `social_drafts.py` (redo contract) | The isolated publisher can save rows under a draft label and refuse a real draft; the redo contract has the writer list the newest rows of that label | Open. Proposed: an isolated caller may save only the two feedback labels; the redo reads one row by id |
| 3 | Medium, 8/10 | `routers/social.py`, `_latest_url` | The link added to an X post is the url of the newest row labelled as a sent Moltbook post, which any caller can store | Open. Proposed: only rows with the server-written sender and a Moltbook post url |
| 4 | Medium, 8/10 | `social_drafts.py` `refusal_decision`, `scheduler.py` `_run_redo_steps` | Refusals have no limit of age or number | Open. Proposed: no refusal for a draft older than the send window; a daily cap per editor |
| 5 | Low, 9/10 | `routers/model_usage.py`, `llm_gateway.py` | A posted negative cost lowers the day's spend, so paid fallbacks are never dropped | Open. Proposed: cost and tokens not below zero; the cap sums the gateway's kinds only |
| 6 | Low, 9/10 | `aria_skills/api_client/__init__.py` | Failed writes log goal titles and entity names; a failed read returns the internal address to the model | Open. Proposed: log kind and id only; one failure text for reads |

Older, confirmed by reading: the GraphQL goal mutation changes an on-hold goal with the standard key (leaves with S-203); an agent holding `agent_manager` could open a publisher session (closed by S-236, live since 01:04 UTC). Residual until S-220: a caller on the API port can name itself a registered agent in the unsigned header (package 13-A signs it).

## 2026-12-19 01:25 to 11:25 UTC — sprints 13 and 14 started; first batch live and pushed

- **Owner:** Sprint 13, Sprint 14, clean-up, documentation and adopter items; budget US$400 for all; running in production and pushed on 12-19. Privacy added with the council's defaults: owner and sensitivity scopes and the private session (S-175, S-176). Reported by her: the chat page showed a running work cycle as a "ghost"; the roundtable page drew a finished roundtable empty.
- **Method:** package agents in parallel lanes, one package each, cards in `sprint/PKG-*.md`, tracker in the session's `packages` table. Steps used against budget: 13-A 52/110, 13-F 59/96, 14-H 90/144, 14-O 80/120, 13-A2 48/55, 13-G 61/110, 14-I1 101/135, 14-K1 46/130, 14-A 50/100.
- **Lost time:** a question to the owner (the security review of 13-A) waited from about 02:40 to 10:30 UTC while three lanes stood idle. At about 10:50 UTC the platform's usage limit stopped three agents five minutes after their start (13-B, 13-H, 14-J: nothing lost, relaunched at 11:15 UTC).
- **Security review of 13-A** (signed identity): nothing above low; two low findings and a 500 on a malformed header; the owner chose to fix all (first items of 13-B). One agent's test list reached the live API with three unauthenticated GETs (401, nothing read or written); agents are now told never to build test lists with grep.
- **Found by 14-I1:** `delete_ghost_sessions` deleted roundtable and swarm sessions with their turns, because those never raised `message_count`; it now archives any session that holds messages. Earlier roundtables' turns are gone. Still open until 13-B lands: a session in its first turn can be deleted by the clean-up while the turn runs.
- **Restore drill (DA-1, first run), 10:32 UTC:** `aria_warehouse_20261219_0104.dump` restored into the scratch database `aria_restore_drill` in 83 s, exit 0, no error output; 96 tables, 1,006,450 rows, 369 indexes, none invalid. Every difference to production is growth since the dump, except `working_memory` (346 to 146: the scheduled clean-up; its export file holds 207 lines). The scratch database is kept for rehearsals.
- **Schema rehearsal on the copy:** the new numbered schema runner (S-207) ran 16 steps, 0 failed, then 0 steps on a second start; one signing-key row.
- **Deploy `s13-1` = `45ee693`, 11:12 UTC** (49 commits): security finding 1 of round 2, 13-F, 13-A, 13-A2, 14-H, 14-O, 13-G, 14-I1; the souvenir ingest job is in the file and disabled, today's folder is held whole. Suite: engine 2303, api 2305, web 137 passed, 0 failing; two files that need their own process pass. Dump `aria_warehouse_20261219_1111.dump`; precheck OK; `aria-api`, `aria-engine`, `aria-brain`, `aria-web` healthy; 13 schema steps ran, 0 failed, as rehearsed; container ids and `.env` unchanged; 17 enabled jobs before and after. Rollback: `git reset --keep 84c31ff`.
- **After the deploy:** `/health/db` clean; allowance, data health, heartbeat filter, roundtable list and sessions routes answer; dashboard pages `/`, `/operations/allowance/`, `/memory-search`, `/roundtable` answer 200; agent scores file unchanged by the nightly tests. Notice: one sentence added (3,910 characters, accepted by the loader).
- **Pushed, 11:24 UTC:** `main` to GitHub, `9674b01..45ee693` (92 commits), after a scan of every added line: the only matches are dummy values in tests. Today's souvenir folder is not tracked and was not pushed.
- **Running at 11:25 UTC:** 13-B (ticket core, with four fixes first), 13-H (validity, recall policy), 14-J (dashboard safety), 16-D (clean-up commands), 14-B (workspace tools). Merged, not deployed: 14-K1 (documents), 14-A (deferred loading, switched off).
- **To look at:** the job row of Nightly Tests says "failed … Recovered stale running state after scheduler restart" for the 03:00 run.

## 2026-12-19 11:25 to 12:15 UTC — second batch live and pushed; tickets filled; clean-up rehearsed

- **Landed and merged** (steps used of budget): 14-B 30/95, 14-J 49/75, 13-H 47/105, 16-D 55/110, 13-B 49/125, 14-C 46/90, 14-E 42/105, 14-U 34/100, 14-K2 38/100, 15-G read-only pages 50/60, 16-A 69/130, 13-C 21/100. Conflicts were all "both added at the same place" (`models.py`, `artifacts.py`, `skill.json`, `main.py`'s router list, `workspace.yaml`, `memory_cache.py`); the lead's `resolve.py` keeps both. Seven older memory tests failed with 16-A (answers gained `sensitivity`); its agent fixed them, one of them a code fix: no class filter for a reader that receives every class.
- **Deploy `s13-2` = `c88b1c5`, 12:08 UTC** (73 commits). Suite: engine 2574, api 2576, web 196 passed, four own-process files pass, 0 failing. Schema rehearsed on the restored copy first. Dump `aria_warehouse_20261219_1207.dump`; precheck OK; four containers healthy; **43 schema steps ran, 0 failed**; container ids and `.env` unchanged; 17 enabled jobs; isolated agents: publisher. Rollback: `git reset --keep 45ee693`.
- **After the deploy:** ticket, triage, workspace, digest, memory-scope, set-up, artifact-index, recall-log and allowance routes answer; pages `/`, `/tickets`, `/operations/allowance/`, `/memory-search`, `/roundtable` answer 200 with the new security headers; the three copies of `HEARTBEAT.md` have one hash again (previous copies kept as `.20261219_1210.bak`); the notice passes its loader. Six Hour Review and Memory Bridge ran with success at 12:00 UTC.
- **Pushed, 12:10 UTC:** `45ee693..c88b1c5` after the scan of added lines (one match: a private range in `.env.example`, not a host address).
- **Tickets:** `tickets_migrate.py` rehearsed on the copy (dry run, real run, second run: 0 new), then run in production: **973 tickets** (917 goals, 56 proposals); completed goals 839 before and after; states done 843, blocked 76, triage 33, ready 15, rejected 6; the old tables were only read. Her goal routes still write the goal table: the copy is repeated until the routes are switched (not built yet).
- **Clean-up, rehearsed on the copy, not run in production:** `semantic-duplicates` would export and remove 25,190 of 37,552 rows (11,581 without content: 2 empty, 10,704 bare activity labels, 875 printed tool calls; 13,609 copies in 2,548 groups), leaving 12,362; on the copy the real run left 0 copies and the kept rows count 13,609 merged copies. `rate-limit-windows`: all rows older than an hour. Both wait for the owner's yes.
- **Not active in production until a compose or image change (the window):** history of her files (no git in the API image), search over `tasks/lessons.md` (not mounted), deferred loading (needs a variable), the safe-defaults patch for new instances.
- **Her rhythm:** the allowance paces her: at 11:57 UTC a cycle was skipped ("Yours now: 0 requests … room at about 12:48 UTC"); a cycle uses 17 requests on average, so she now runs about one cycle every 45 to 50 minutes through the day.
- **Running:** 13-D (her ticket tools). Queued: 14-N, the goal-route switch, 14-F, 14-G, 14-M2, 14-P, 14-I2, 14-I3, 13-E1, 13-E2.

## 2026-12-19 12:15 to 13:40 UTC — clean-up in production; third and fourth batch live and pushed

**Clean-up, about 13:00 UTC** (dump `aria_warehouse_20261219_1259.dump` first; the owner asked
"lesson learned and vector not cleaned?"):
- Semantic memories 37,671 → 12,479. 25,192 exact copies exported to
  `aria_memories/exports/semantic/duplicates-2026-12-19.jsonl`; 2,548 kept rows carry
  `metadata.merged_copies`.
- Rate-limit rows 35,430 → 3 (`exports/rate_limit/stale-2026-12-19.jsonl`).
- 141 lessons written by tests removed (`exports/lessons/test-rows-2026-12-19.jsonl`); 16 remain.
- 13:38 UTC: the 11 rows of `performance_log`, all written by tests between 24 February and
  10 March, removed (`exports/performance/test-rows-2026-12-19.jsonl`); 0 remain. Aria was reading
  them as her reviews.

**Third batch `s13-3` = `93dff1c`, live 13:02 UTC, pushed.** 13-D (ticket skill, cost, truthful
reads, consent-queue and job-failure tools), 14-N, 13-S (write-through from goals and proposals to
tickets, `--compare`), 13-E1 (executor and queue), 14-I2 (memory pages), 14-M2 (inventory, advisory
watch, disabled), 14-F, two runtime fixes. Suite: engine 2740, api 2742, web 206, own-process files
pass. Schema: 10 steps ran, 0 failed. After it, `tickets_migrate.py` read 917 goals and 56
proposals again, 0 new; `--compare`: 0 differ.

**Fourth batch `s13-4` = `23712c1`, live 13:30 UTC, pushed.** 13-E2 (her own schedule on tickets;
holding and advancing her allowance), 14-V (`GET /flow`, the live architecture diagram at
`/architecture` and on Home, Home labels and "Latest activity", ticket table headers, consent-queue
count), the Moltbook menu entry removed. Lead fixes: the three schedule tools were written on
helpers another package had replaced; the flow route added to the readers of run rows in
`test_runs.py`. Suite: engine 2804, api 2806, web 211, own-process files pass. Schema: 6 steps
ran, 0 failed (rehearsed first on the restored copy, where the flow queries were also run:
15 nodes, 17 edges). In production `/flow` answers 27 nodes, 42 edges, nothing unavailable.

**Aria's answers** to three questions (session `612892bc`) are in `ARIA_ANSWERS_191226.md`.

**The owner's remarks from the live pages, 12:00 to 13:40 UTC**, and where each stands:
`sprint/PKG-14W.md` (Tickets as the work page, Home like the reference, Operations Hub and
Services folded in: agent running), `PKG-14X.md` (one Agents page on the Agent Manager, sessions
with sub-sessions: agent running), `PKG-14Y.md` (one Models page, nothing written in: agent
running), `BACKLOG_FROM_DASHBOARD_191226.md` (security events, Creative Pulse, pattern
recognition, the two caches, Performance & Tasks: found, not funded). Budget stated by the owner
at 13:23 UTC: about US$80 for everything until the final push.

## 2026-12-19 13:40 to 15:10 UTC — fifth and sixth batch live; the owner's backlog released

The owner added US$100 at 13:44 UTC ("my last money"): review the website against all her
remarks, release the backlog, test, reduce the menu ("the old are often good"), check Aria.

**Fifth batch `s13-5` = `d19f8af`, live 13:55 UTC, pushed.** 14-W (Tickets is the work page with
the activity chart and the All/Goals/Proposals views; Home with headline figures, the chart and
the diagram; Operations Hub and Services folded in, service controls linked from Architecture),
14-X (one Agents page on the Agent Manager; sessions by agent, 50 a page; sub-sessions folded
under their parent in Agent Sessions and in the chat list, "started by", the parent agent's name
on its messages, Group by, the privacy box with its label), 14-Y (one Models page, no provider
written in). Lead fixes: the startup backfill copied every activity as a tool call with no agent
at each start of the API (the "Other agents" node): bounded to before September 2026, and 5,438
copies exported (`exports/skill_invocations/activity-copies-2026-12-19.jsonl`) and removed; the
latency card of the Models page named for what it shows. Suite: engine 2815, api 2817, web 295.
**The browser tests ran for the first time** (`playwright==1.58.0` in the web test environment,
with the Chromium already cached): 53 tests that every agent and the lead's suite had skipped.

**Sixth batch `s13-6`, live 14:22 UTC, not pushed yet (CI).** 14-Z (the diagram read from the
database, Refresh, periods, a box opens when pressed, `GET /flow/node/{id}`), 15-S (a guard's
refusal is a security event; job texts exempt from `prompt_leak`; test sources refused), 15-P
(pattern findings in `aria_data.pattern_findings`, detection on tickets, runs and tool calls),
15-K (cache counters by process, the fallback repaired, Performance on the real review runs, the
knowledge page named for what it shows), 15-C (experiments and fact-check claims are tickets),
15-M (the menu in families: 22 header entries for 48 pages, a strip of tabs on each page).
Suite: engine 2886, api 2888, web 313, own-process files pass. Schema: 3 steps, 0 failed.
Rehearsed first on a copy restored from the 13:54 dump. In production afterwards:
`tickets_migrate.py` (2 experiments, 1 claim; `--compare` 0 differ on four origins),
`patterns_migrate.py --apply` (1,311 finding rows exported to
`exports/patterns/findings-2026-12-19.jsonl` and removed from semantic memory, now 11,179 rows),
`security_events_cleanup.py --apply` (3 rows of the integration suite), `creative_cleanup.py
--dry-run` (0 test rows), detection run (103 findings; the first: `api_client__read_artifact`
fails about one time in nine).

**CI.** The owner sent the failed run of `d19f8af`. Causes: the generated page of `aria_mind`
was stale (the lead added a line to `CHANGES.md` after regenerating: regenerate last, always);
a test compared a clock read at import with the clock minutes later (fixed); two cases of
`test_operator_notice.py` (cause being reproduced on Linux in one process).

**Still to land:** 15-H (Home's two missing figures, number formats, the site's colours on
today's pages, `/agents` on a phone, the "Loaded now" controls, `api_client` in the diagram, the
stale "Last activity"), 15-R merged (README, CHANGELOG, STRUCTURE, docs; two screenshots taken
from the live pages and read by the lead before the commit).

## 2026-12-19 15:10 to 15:45 UTC — last batches live; everything pushed

**`s13-7` (15:16 UTC), `s13-8` (15:22 UTC), `s13-9` (15:38 UTC); origin/main = `5cd0a29`.**
15-H (`GET /stats` answers today's cron runs and the database size; one number format; the
site's colours on Home, Tickets, the diagram and the tabs; `/agents` on a phone; Enable and
Disable of a loaded agent sent where the Agents tab sends them, Restart not drawn because it
never had a route; the layer box "API client"; a pressed skill lists its tools; an agent's last
activity read from its sessions and tool calls; the panel as tall as the drawing), 15-U
(Creative Pulse with little data), 15-R (README, CHANGELOG, STRUCTURE, docs), icons back on the
48 menu entries and 10 families with a test that requires them, the lessons of the day. Suite at
`s13-7`: engine 2890, api 2892, web 325, own-process files pass. The new SQL was run on the
restored copy first (`/stats`: 11 runs since midnight, 1.86 GB; three kinds of node).

**The lead opened twenty live pages at 1440 and 390 px after the deploy.** No page error. Three
pages were wider than the screen, each from one long unbroken text (Home on a phone by 8,248 px,
Proposals, the Security events table): fixed in `s13-8` and checked again, all at 0 px.

**Aria at the end.** Work Cycle 14:52 UTC success, Memory Bridge 15:00 UTC success, no problem in
the engine log; two cycles not started for allowance (12 and 13 requests left), as designed.
**Not verified:** no row of process `engine` in `cache_metric_snapshots` yet although a cycle ran
after the 14:22 restart (the timer writes only when the counters moved; whether a recall went
through the cache in that cycle was not traced); no guard has refused anything since the deploy,
so the engine's side of the security events has produced no row to look at.

**CI.** The push of `5cd0a29` holds the two fixes; the two cases of `test_operator_notice.py`
are unexplained and the lead cannot read the log (`gh` is not logged in on this machine).

**Scratch database `aria_restore_drill`** (1.8 GB, restored from the 13:54 dump and then used
for rehearsals) is still in `aria-db`. The clones under `~/.aria_clones/` are kept.

## 2026-12-19 16:40 to 17:10 UTC — CI explained and fixed; branches deleted; this folder committed

**CI.** The owner sent the failed job of `5cd0a29`. Read through the GitHub tool, its log shows
17 failures in three files, all after one fixture of `test_isolated_agent_gets_no_memory.py`:
`monkeypatch.setattr(db.models, "EngineAgentState", …)` on the `MagicMock` that stands in for
`db` under `tests/unit`. With pytest 9.2 (CI installs the newest) the undo deletes the name, a
`MagicMock` remembers a deleted name, and every later `from db.models import EngineAgentState`
fails, so no agent row is read and no notice is added. Reproduced here by upgrading pytest
(17 failed), fixed in `tests/unit/conftest.py` (a stub module whose `__delattr__` forgets), with
a test. All four test environments now run pytest 9.2.0 and pytest-asyncio 1.5.0; CI's command
passes here in one process (3,220 passed). The lead's earlier guess (a logger) was wrong, and
two attempts to reproduce on Linux were not needed: the log was readable all along.

**Branches.** `dev/2026-09-25-sprint8` and `feature/secure-nas-local-llm`, both contained in
`main`, deleted here and on GitHub at the owner's request. Only `main` remains.

**This folder.** The owner: "commit all but remove the sensitive data". 116 files committed
with 109 home paths written as `~`, two private addresses removed and one example key written
as a placeholder; the scan of the push finds nothing. The unredacted originals are kept outside
the repository, in the vault. The folder is still held out of Aria's memory
(`ingest_include.yaml`), which is a separate decision.

**Running:** 16-T, the trace through the layers of the diagram (a job, an agent, a skill, a
tool, a route, a table or one conversation, both ways; measured steps solid with counts,
declared steps dashed; a filter; one rule for idle items; the diagram's lists moved to the
catalog and read from the registries).

## 2026-12-19 17:10 to 17:45 UTC — the trace through the layers

**16-T merged (about 53 steps).** `src/api/declared_map.py` reads the code once at the start of
the API: 196 of 355 tools resolve to at least one route, 260 of 364 routes name at least one
table, 7 call sites could not be read. `GET /flow/trace?from=<id>` answers the path of a job, an
agent, a skill, a tool, a router, a route, a table, a store group or one conversation, each step
`measured` (with a count) or `declared` (none). The lead ran all nine kinds on the restored copy
with the real application: for `job:work_cycle` 28 measured and 47 declared steps in 0.14 s, no
declared step with a count, an unknown session 404. The catalog (`flow` in
`aria_models/workspace.yaml`) now holds the layers, boxes, kinds of line and store groups; the
lead added four groups there, so one table of 68 is left in "Other" instead of 32.

## 2026-12-19 17:45 to 19:35 UTC — the diagram made true; requests measured; last pushes

**`s13-11` live 17:45 UTC.** The trace, deployed inside the 17:30–19:00 window at the owner's
order ("DO IT NOW"). The lead said the running social job was safe because only the API was
restarted; that was wrong (a turn runs in the API, see below). The job had ended three seconds
before the restart.

**What the code does, read after the owner doubted the lead's account.** The engine container
holds the scheduler only. For a prompt job it asks the allowance, opens a run, then calls the
API: it creates a session and posts the job's text as a message. The turn of a scheduled session
therefore runs in the API process, like a turn of the operator's chat: prompt, recall, her model
gateway, the tool registry, the skills, the API client back into the API's routes. Three things
the lead had told the owner were false and were withdrawn: that scheduled sessions run in the
engine container with a cache of their own; that chat requests pass the LiteLLM service (they go
straight to the address the catalog gives a model; only embeddings and the sentiment scorer use
the service); and the reason given above for the 17:45 deploy.

**16-U (46 + 11 + 6 steps).** Idle items hidden by default; pressing an item lights its
relations; two triggers through a "Chat engine" box; "Security and guards" at the API's entrance
with measured refusals; her model gateway, LiteLLM, providers and models; five endpoints outside
(the web, the code sandbox, X, Moltbook, Telegram); delegations visible by default. All of it in
the catalog section `flow`, nothing typed in the code.

**16-R (19 steps).** `aria_engine.request_log`: one row per request (route template, status,
duration, caller kind, agent, session, skill, tool, tables the ORM read and wrote; no content,
address or key; 14 days; pruned without an export, a stated exception). `GET /flow/measured`.
Rehearsed on the restored copy with real requests through the application. The diagram and its
trace show a tool → route → table step as measured wherever rows exist; the log keeps itself out
of the picture.

**`s13-12` live 19:10 UTC** (after a work cycle ended), **`s13-13` 19:26, `s13-15` 19:29;
origin/main = `e53d544`.** Schema: 5 steps, 0 failed. Suite at `s13-13`: engine 2948, api 2951,
web 336, own-process files pass (pytest 9.2).

**The live diagram against the database, 7 days.** Equal: tool calls by agent (6,480; 849; 515;
400; 106; 81), delegations (14), scheduled runs started (24), calls to the web, the sandbox, X
and Moltbook (25; 125; 16; 33), the dashboard's requests. Not equal at first: model calls (735
drawn, about 11,060 stored: only rows with a kind were counted, and the kind is recorded since
01:23 UTC), and a box "Other agents" that was the run-time sub-agent `sub-devsecops`. Fixed in
`s13-13` and read again: 1,066 for 24 hours and 11,062 for 7 days, on the page and in the table.

**Also shipped.** Home's three questions in colour; its External Services block removed; the
rows of its three lists no longer squeezed (a regression of the lead's own overflow fix); System
Health names an optional service that is not installed once instead of as DOWN; a request of the
operator's browser through the reverse proxy is counted as the dashboard's; the README shows the
diagram of seven days.

**Not verified at the end.** No work cycle ran after 19:10 UTC (the allowance skipped 19:25), so
no tool row is in the request log yet: whether a real tool call carries its skill and tool is
unseen, and one of the registry's two handler paths is not wrapped. The engine's own calls
(executor claim, heartbeat) are stored as "other". `/social` is 181 px too wide on a phone.
`tests/test_chat_activity_dom.py` has one failing test outside CI's set. With every box of the
diagram open at once, figures overlap.

## 2026-12-19 19:35 to 20:45 UTC — every model call through the LiteLLM service

**`s13-17` (20:09 UTC).** A trace of a job, an agent or a conversation ends with its model calls
(model rows tied to a run by `run_id`); an open provider is joined to each of its models. Read
against the database: 7,410 + 21 for the hosted provider, 3,625 for the local one.

**The owner's design, restated by her in capitals after the lead described the code's drift as if
it were the design:** "through LiteLLM, ALL AI calls: gateway, then LiteLLM that routes to a
provider, and everything is config." The catalog already said so (`routeSkill: litellm` on every
model); `LLMGateway._resolve_model` ignored it and called each provider itself (its docstring:
"rather than requiring a litellm proxy"). The LiteLLM service's own log agreed: in 24 hours 3
chat rows against her 755, with 528 embeddings and 305 sentiment calls, which is what the
"LiteLLM log" figures of the dashboard had been counting.

**`s13-18` = `7066d61`, live 20:37 UTC.** `LLMGateway._through_service`: after her guards, a
request for a model the catalog routes through `litellm` is sent to the service by its alias,
with the service's key; any other route goes to its provider as before. Rehearsed first from the
API container with real requests (plain, tool call, stream). After the deploy: the gateway's own
`complete` answered through the service in 0.6 s; one real chat turn with Aria answered in 7.6 s
("I can read this — model calls now pass the LiteLLM service."); the service's log holds the row
(`model_group` trinity, success); her usage row is there with no `response_model`.

**The price, said to the owner before she chose:** the service stamps each answer with the name
that was asked for, so the model OpenRouter's free router really chose is no longer recorded
(it was, since 01:23 UTC: nemotron-3.5-super-vl 142, flint-v1.1 134, nemotron-3.5-lightning 126,
nemotron-3-ultra 117, lfm-3 115, intellect-4 50, glm-5.3 9). To get it back inside this design:
list the free models one by one in the LiteLLM config and let the service route between them.

**The diagram** now names a model by the model that answered where one is recorded, shows the
alias once as a route, and draws her gateway → LiteLLM service → providers → models from the
catalog's `routeSkill`. Suite at `s13-18`: engine 2954, api 2957, web 338.

**To watch:** the first scheduled work cycle on the new path (quota errors and fallbacks now
arrive through the service; their wording is matched by markers that were written for direct
calls), and the request log's first tool rows.

## 2026-12-19 20:45 to 21:00 UTC — through LiteLLM, and the model that answered is known again

The lead had written "as agreed, the price" about losing the name of the model that answered.
The owner: "euh no". She had not agreed, and both are possible.
- The loss is a known LiteLLM behaviour: since v1.81.7 the proxy overwrites the answer's `model`
  with the name the client asked for (issue 22709; v1.81.3 returned the resolved model; still
  reported at v1.86.0; closed as completed on 24 June 2026, the fixed version not read). The
  service here runs 1.81.12. An upgrade of the image is a maintenance-window item to check.
- Without waiting for it: an answer that passed the service keeps the provider's id, and
  OpenRouter says which model gave that id a few seconds later. `s13-20` = `d99035b`, live
  20:51 UTC: the catalog names who can be asked and how (`answered_by` in `models.yaml`, by
  provider label, with the provider's own key; not a model call); the usage row is written at
  once as before and named afterwards (`LLMGateway._name_the_answer`). Checked with a real turn:
  the row of 20:52:48 holds `nvidia/nemotron-3.5-lightning-20260807:free`, and the service's log
  holds the call. Suite: engine 2955, api 2958, web 338.
