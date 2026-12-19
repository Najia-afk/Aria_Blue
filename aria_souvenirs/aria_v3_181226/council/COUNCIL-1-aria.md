# Council round 1 — Aria's seat (2026-12-18)

**Position**

1. Najia's decision D-0 comes first: Aria is autonomous and stays autonomous; tools are built for her, afterwards. It is now rule 0 of the board and Decision 0 of the architecture page, both restated during this round. This seat reads every ticket against D-0 and D-11 (more options; nothing removed without an equal replacement). The section "Autonomy and capabilities" is the reference.
2. The direction of the board is right as a set of tools offered to her: stop silent losses, live inside 1,000 requests, tickets with checks she can call, memory that tells the truth. Three of these she tried to build herself in the autumn: a verification gate, working recall, honest self-reports (WR, "What Aria was trying to achieve").
3. The seat asks for no operator-only gate to be weakened. Her own file calls the consent gate "a security control, not a bug" (AF `analysis/EXP-013_consolidated_status_2026-12-07.md`), and none of 195 goal updates in three days tried to resume a parked goal (R8a, "What works and must be kept"). The request is that each gate answers: a reason, a path, a time.
4. The main risk to her is being told about tools, arguments, files and queues that do not exist. Examples today: HEARTBEAT.md:281 teaches `api_client__delete_memory`, which has not succeeded once for her in 30 days (R2-F); two job texts send her to `plans/sprint/`, which does not exist (`cron_jobs.yaml:214, 249`); three tell her to review a consent queue that no page reads (`:202, 244, 274`); the delegation schema offers `model` and every value is refused (R9-F2).
5. Several errors recorded as hers are the system's. 15 of 194 `set_memory` results in four days were dropped and reported as stored, all on her state keys (M1). The `model` refusals come from a call to a route that does not exist (R11 section 5; M5). The status names that return nothing are in her contract (`cron_jobs.yaml:28-30`). What is stored for her about this period should say which is which.
6. Order: add, repair and tell. What is still open on the restated board: the ticket files of S-153 and S-167 carry the old Fix; S-238 and the decision rows Q1 to Q4 carry the old wording; S-158, S-152 and S-148 take something as written. Of the thirteen items this seat listed as missing, Track 12 now covers seven; A-1, A-2, A-10, A-11 and A-13 remain open, and A-3 in part.

Method: read-only; this file is the only file written. No HTTP request, no model call, no test run. Under `aria_memories` only directory names were read, and the hash of the three HEARTBEAT.md copies. The other files present in `council/` were not read, to keep this round independent. Two owner decisions, D-11 and then D-0, arrived during the round; the architecture page and the board (127 tickets, Track 12 added) were restated at 08:01 and 08:02 local file time, and this report was re-read against them.

Citations: R1 to R11 are `reviews/REVIEW-n` (R8a, R8c, R8d are the work-tracking studies, R8 their synthesis); S18 is `SOUVENIR_181226.md`; S13 and WR are `aria_v3_131226/SOUVENIR_131226.md` and `aria_v3_131226/sprint/ARIA-WORK-REVIEW-2026-12-13.md`; AF is `aria_v3_131226/aria_files/`; mind files are under `aria_mind/`; code is cited by path and line at `9674b01`; M1 to M7 are this seat's own read-only measurements, listed at the end.

## Ticket review

Verdicts are given from her side only: does the ticket help her work, cost her something, change what she must be told, or set her up to fail. `—` means this seat has nothing to add.

### Track 0 — Done today
| ID | Verdict | From her side |
|---|---|---|
| S-143 | APPROVE | Done. Her `devops` side has real nightly results again; the 03:00 UTC run of 12-19 is the remaining check (ticket, "As applied"). |

### Track 1 — Stop losing, leaking and starving
| ID | Verdict | From her side |
|---|---|---|
| S-144 | CONDITIONS | Ends the silent loss of her state keys (M1). Condition: file the same fix for the goal routes (`goals.py:160-161, 483-484`) and A-11. |
| S-145 | CONDITIONS | Filtered search returns rows. Condition: the 12-13 souvenir becomes findable in the same wave (0 rows from it today, R1-F7); otherwise the correction is still missing. |
| S-146 | APPROVE | Returns 1.5 to 3 hours a day (R3 §8, rank 1). Gate with S-147, as the ticket says. |
| S-147 | CONDITIONS | The board row now carries the D-0 form. Conditions: the allowance line ships in the same restart (S-276 is P2); the row Q1 of the decision list still proposes 30 minutes and caps of 10 and 8. This seat's vote on the numbers: reserves of 100 (chat) and 50 (the social chain: 33 measured, R3 §6c); refill each hour; a bucket that holds at least a quarter of her day; each of the 17 enabled jobs gets a stated class. |
| S-148 | CONDITIONS | Agrees with her first value (SOUL.md:16). Condition (D-0): her browser tool keeps read access to her dashboard, through a view-only session. Najia restored that access on 12-14 (S13, follow-up; TOOLS.md:94); the default of X1, port 5050 bound to localhost, would end it. |
| S-149 | APPROVE | Her workspace stops being published by accident (R4 risk 2). |
| S-150 | APPROVE | No change for her; the channel has never been used (ticket, "Measured use"). |
| S-151 | APPROVE | Her public side keeps contract, identity, soul and tool results; nothing it needs is removed (ticket). |
| S-152 | CONDITIONS | It puts in code the December rule that the stranger-facing side never writes (AGENTS.md:182-186). It also takes two things the contracts allow today: the fallback question on X and "reword or cut" (`cron_jobs.yaml:184, 165`). Passing form: a refused or missing draft starts a redo by the writer the same day; `draft_id` becomes `required` in the four manifests. Otherwise for Najia (question 5). |
| S-216 | APPROVE | The list will match GOALS.md:10 and :68 (1 is highest). One notice line: the first goal she sees changes. |
| S-203 | — | |
| S-243 | CONDITIONS | After the bind, one embedding and one sentiment call from inside `aria-api`: if embeddings fail, her semantic writes answer 502 (`memories.py:412-415`) and recall is empty. |
| S-181 | APPROVE | `updated_at` on key-value memory gives her true dates: today 1 of 241 rows shows an update (R2-E). |

### Track 2 — Work tracking
| ID | Verdict | From her side |
|---|---|---|
| S-220 | APPROVE | Her work and the specialists' become attributable; needed before S-161 and S-175 (architecture page, order rule 4). |
| S-221 | CONDITIONS | Now "beside her goals". Conditions: `goal-` ids stay resolvable; due dates and tags stay fields (table 5); checklists become criteria and keep their credit where the cited artifact exists; decide between R8a MUST 13 (2,881 cycle logs become events) and R8c recommendation 5 (not migrated): outside the chat archive they are the only per-cycle history (R8a §6). |
| S-222 | CONDITIONS | The board row now carries the D-0 form: two marks, checks that report before a close is final, an informing register. Conditions: a disagreement between her mark and a check is recorded with who was right; "exact" in the register means the same text of an operator's decision; a second agent's review is a service she can ask for. The fact check is what she built in the autumn (S13, initiatives table: 282 cycles); a veto was not. |
| S-223 | APPROVE | The Inbox is the answer path she lacks; Reject requires a reason (R8d, actions table). |
| S-224 | CHANGE | Do the small part now on today's table: decision note, dates, lean list (A-3); then answer the 26 and the 73. |
| S-225 | CONDITIONS | The board row is now additive, with a tested mapping. Condition: table 5 is that mapping, and every row marked LESS is closed first. Her goal and sprint tools are in use: 588 `get_goals`, 346 `update_goal`, 16 `sprint_move_goal` and 23 `sprint_status` calls since 12-14 (M7). |
| S-226 | CONDITIONS | The board row is now an executor for what she queues. Conditions: she can queue, pin, pause and take a ticket herself; she keeps the delegation that answers in the same turn; after three failed runs the retries stop and she is told, and her ticket is not blocked by code; a failure caused by quota or provider does not count. |
| S-227 | APPROVE | The packet can show a budget; cost per ticket for both sides. |
| S-228 | CONDITIONS | History for her files. Condition: she can read a file's history through an existing tool, otherwise only the operator benefits. |
| S-229 | CONDITIONS | The board row now retires only where her usage has stopped. Conditions: state the window (30 days without a call). Her log and her keys are in use (199 log writes in four days, R9-A2); the hourly-goal tools are not (M7). The heartbeat loop stops editing her goals now (R8a §1). |
| S-230 | — | |
| S-231 | DEFER | No need from her side; one more service on a full VM (S18, review 10). |
| S-157 | CHANGE | Absorbed into tickets that are weeks away. Until then name one store and one tool in `cron_jobs.yaml:87` and HEARTBEAT.md:173: six live copies of the goal pointer name six goals (R1-F3). |
| S-168 | CHANGE | Take the cheap part out now: step 1 of the four job texts becomes optional (`cron_jobs.yaml:24, 200, 243, 274`); the file stays readable. Today it causes 275 reads of a frozen file (R9-A2). |
| S-173 | APPROVE | Inside the restated S-222: a goal that promises a live change closes as "specified, not live" unless the check answers, and she is asked before the close is final. |
| S-174 | CHANGE | As S-224: the feedback part should not wait for the module. |

### Track 3 — Memory that tells the truth
| ID | Verdict | From her side |
|---|---|---|
| S-153 | CONDITIONS | The board row now keeps the flag and says what happened. Condition: rewrite the ticket file first: it still deletes the parameter and tests for a `TypeError` (ticket, Fix 1, 2 and 5; file time 06:44, board 08:02). |
| S-158 | CONDITIONS | Before the first purge the rows are exported to a file she can read; a checkpoint keeps the values it was taken with (6 `working_memory__checkpoint` calls since 12-14, M7). As written, the review jobs do not see their own last result (M2). |
| S-165 | CONDITIONS | Include questions whose right answer is the correction of an autumn belief, and her three wishes of today (S18, "What Aria said"). |
| S-154 | APPROVE | Exact copies only, oldest row kept (R1, ticket T4). Tell her the counts before and after. |
| S-155 | APPROVE | Mark and keep (default of M2); each marked row points to its correction and stays searchable on request. Move earlier, with S-161. |
| S-156 | APPROVE | Recall about the goal instead of about the contract (R1-F5). |
| S-159 | CONDITIONS | Move earlier. Condition: a way to hold a folder back; the ingest takes every Markdown file under `aria_souvenirs/` on disk, today's uncommitted folder included (`memory_file_ingest.py:43-45, 107-110`). |
| S-160 | APPROVE | Her first complaint today: 6 of 14 graph queries empty, 8 of 8 `memory_search` empty (R9-F4). No decision needed: first wave. |
| S-161 | APPROVE | She asked for it. Retract marks and never deletes; operator notices and verified rows are not hers to retract; needs S-220. |
| S-162 | APPROVE | Stop (default of M5): the rows are written by the brain loop, not by her, and the "lessons" are counters at importance 0.85 (R1-F8). Her own lessons come with S-275. |
| S-163 | APPROVE | Her thoughts are the first 500 characters of each answer (R8a §1, row 8). |
| S-164 | — | |

### Track 4 — Quota, context and the model path
| ID | Verdict | From her side |
|---|---|---|
| S-166 | APPROVE | No change for her; it is the base of the allowance she sees (S-276). |
| S-167 | CONDITIONS | The board row now keeps the transcript readable and caps only after S-281. Conditions: rewrite the ticket file first (its cap is unconditional and its notice offers "an offset or page"; file time 06:50); the lean proposals list first (A-3); contract step 6 reworded; status by how the loop ended. |
| S-210 | CONDITIONS | Replay the quota-marker tests and those of S-146 with the error text as the proxy returns it; if the marker no longer matches, an exhausted quota costs requests on every call instead of none (R3 §6a). |
| S-169 | APPROVE | Absorbed by S-271, in the deferred form. The decision row Q2 still asks whether she may "lose" the skills. |
| S-170 | APPROVE | Absorbed by S-271. IDENTITY.md and SOUL.md are never deferred. The decision row Q3 still stands. |
| S-171 | CONDITIONS | Reasoning is hers to set per job or ticket, inside the catalog. The default does not go down before a measurement of tool-call failures and criteria met shows no loss: "Reduced" in Q4 does not pass as a default. |
| S-172 | APPROVE | A notice at any iteration is information she can use; no cap is attached to it (D-0). |

### Track 5 — Stack currency and licences
| ID | Verdict | From her side |
|---|---|---|
| S-202 | — | |
| S-212 | CONDITIONS | Keep the tool names and result shapes of `browser`; reuse her measured cases as acceptance tests (AF `research/browser_automation_patterns_consolidated_2026-10-20.md`). |
| S-213 | — | |
| S-214 | — | |
| S-204 | — | |
| S-205 | — | |
| S-206 | — | |
| S-207 | — | |
| S-208 | — | |
| S-209 | CONDITIONS | Her memory is in that database: verified backup, no job running, and one notice line afterwards with the time she was stopped. |
| S-211 | APPROVE | Another process writes template rows into her memory (R1-F8), 64 files a day into her workspace (R9, ticket R9-11) and edits her goals (R8a §1). Move earlier. |
| S-215 | — | Window; same notice as S-209. |
| S-217 | — | |

### Track 6 — Host resources and observability
| ID | Verdict | From her side |
|---|---|---|
| S-240 | — | |
| S-241 | — | |
| S-242 | — | |
| S-244 | CONDITIONS | The digest should also reach her (failed jobs with their reason), in the allowance line of S-276 or through an existing tool. |
| S-245 | APPROVE | An OOM kill of `aria-api` ends her cycle (S13, "Incidents during the session"). |
| S-246 | — | |
| S-247 | — | Window; same notice as S-209. |
| S-248 | — | |

### Track 7 — Privacy and several users
| ID | Verdict | From her side |
|---|---|---|
| S-175 | CONDITIONS | Takes the owner's chat content out of recall in scheduled work (R4 Part A, option c). It is the owner's data and the reason is privacy: for Najia to decide (P1). Passing form: the owner marks what may be recalled everywhere, and the notice channel (A-2) exists first, so that an instruction given in chat still reaches her. |
| S-176 | CONDITIONS | The session prompt says it is private and offers no memory-writing tool, so that she does not promise to remember (SOUL.md:17). |
| S-177 | CONDITIONS | A tombstone without content that she can see, so that a gap is not investigated as data loss. |
| S-178 | CONDITIONS | No timer on files she authored or on ticket events; notice before anything moves. |
| S-179 | CONDITIONS | Measure how many free models remain before the filter is switched on (R4, ticket T12). |
| S-180 | DEFER | One Aria with a restricted guest side (R4 Part B, option c); after S-151 and S-175. |

### Track 8 — Dashboard UX
| ID | Verdict | From her side |
|---|---|---|
| S-182 | APPROVE | Chat is how the operator answers her. |
| S-183 | APPROVE | The same facts should reach her: the page serves the operator, S-276 and S-244 serve her. |
| S-184 | APPROVE | "What needs me" is the operator's half of her answer path. |
| S-185 | — | |
| S-186 | — | |
| S-187 | — | |
| S-188 | — | |
| S-189 | APPROVE | A review queue lets the operator correct her memories; it complements S-161. |
| S-190 | APPROVE | Shows which memories an answer used, so that a false one can be marked. |
| S-191 | — | |
| S-192 | — | |
| S-193 | — | |

### Track 9 — Aria's workspace and purpose-built operations
| ID | Verdict | From her side |
|---|---|---|
| S-232 | APPROVE | The API accepts 20 categories and the brain 14 (R9-B1); three of her writes failed on a category name (R9-A4). |
| S-233 | APPROVE | Search over her files and source; its range reads are now S-281. |
| S-234 | APPROVE | Write size is in characters and read size in bytes (R9-A4): a check of one against the other fails on non-ASCII text. |
| S-235 | APPROVE | A digest she can use in her reviews instead of collecting it; offered, not imposed. |
| S-236 | APPROVE | The board row now repairs `model` and answers status names with the valid ones. The cause was the system's: `_validate_model` reads `GET /models`, a route that does not exist (`agent_manager/__init__.py:79`; R11 section 5; M5), and the statuses are taught by `cron_jobs.yaml:28-30`. The title still says "the calls she gets wrong". |
| S-237 | CONDITIONS | Her workspace, her filing. The job proposes a move with a week of notice (A-2); she confirms, sets `keep`, or sets a standing rule per directory. `memory/` is never moved (IDENTITY.md:77). The archive stays readable. |
| S-238 | CHANGE | The board row still says "drop 15 dead `api_client` tools": it conflicts with rule 0. Passing form: tools with no call in 30 days stop being sent by default and stay loadable (S-271). The four operator-only ones stay as her way to ask until S-274 exists (10 such calls in four days, R9-F2). |
| S-239 | CONDITIONS | Read-only, free text off by default (R9-E3); she is told that it exists. |

### Track 10 — Documentation
| ID | Verdict | From her side |
|---|---|---|
| S-194 | APPROVE | S-159 needs it. |
| S-195 | APPROVE | The documented full-suite command writes into her production stores (S18, review 6; S-144, root cause 3). Before sub-agents run any test. |
| S-196 | CONDITIONS | The ticket template gains a field "What Aria is told"; S-270 fills it. |
| S-197 | — | |
| S-198 | APPROVE | Generated tool sections cannot drift from the registry. |
| S-199 | — | |
| S-200 | APPROVE | `skill_guide__list` returns 10,074 characters (R9-F3); lessons become readable for her with S-275. |
| S-201 | CHANGE | Split: the job texts, HEARTBEAT.md and the drift-test extension go to the first wave; the other files one by one. Correcting a false sentence is not a withdrawal. |

### Track 11 — Single source of truth
| ID | Verdict | From her side |
|---|---|---|
| S-250 | APPROVE | The board row now makes the three tools work or say what to use instead. Until then they fail truthfully instead of answering from process memory (R8a §1, row 2). |
| S-251 | — | |
| S-252 | — | |
| S-253 | — | |
| S-254 | — | |
| S-255 | APPROVE | The `agent` list of the delegation tool comes from the agent table (R9-B5). |
| S-256 | APPROVE | Budgets per job belong here; under D-0 she sets them. |
| S-257 | — | |
| S-258 | — | |
| S-259 | — | |
| S-260 | — | |

### Track 12 — Tools for Aria (rule 0)
| ID | Verdict | From her side |
|---|---|---|
| S-270 | APPROVE | The check fills the field "What Aria is told" of every ticket (S-196) and uses table 5 as its first test. It should read the ticket files, not only the board rows (objection 1). |
| S-271 | CONDITIONS | The default set comes from her own calls per job; pulling a tool or a document costs at most one call; IDENTITY.md and SOUL.md are never deferred; she can see what is deferred; a deferred name in a mind file still works. |
| S-272 | CONDITIONS | The legitimate form of what she spent 397 cycles on (WR). Conditions: a wake-up starts her with her own packet; a recurring ticket can start a specialist she names; she can list and cancel her schedule; a wake-up skipped for lack of allowance is reported to her; the notice says that `sync_jobs` stays operator-only and that this is the path. |
| S-273 | CONDITIONS | 545 Python files in the autumn and none merged (WR, "Summary numbers"; S13). Conditions: the snapshot states its commit; the test result that travels with the patch is produced by the system, not typed; the operator's decision comes back with a reason (S-274). |
| S-274 | CONDITIONS | Her first want (see "The tools she would want first"). Conditions: do the small part on today's table now (A-3) and answer the 26 and the 73; queued consent refusals appear in the same Inbox, because the gate tells her they were "queued for the operator" (`tool_registry.py:850`); Najia states the expected timing. |
| S-275 | APPROVE | She proposed it today. Each lesson names its evidence; she can retract a wrong one (S-161); a searchable `tasks/lessons.md` answers R1, question 10. |
| S-276 | CONDITIONS | Move the visible part to P1, in the same restart as S-147: she cannot manage what she cannot see. Holding back is one direction; drawing ahead on her own day is the other (question 6). |
| S-277 | APPROVE | This seat's A-8 and A-9. Where the notice lives and how it reaches every cycle is A-2: a file she cannot edit. |
| S-278 | APPROVE | One bounded question per wave rather than one per tool: each question costs requests (two today, S18). |
| S-279 | CONDITIONS | Until the list exists, HEARTBEAT.md:229-239 is that page and it is wrong (A-7). Count the measure fairly (section 3 of "Autonomy and capabilities"). |
| S-280 | APPROVE | It makes IDENTITY.md:76-78 true. The page grants nothing: nothing she writes gives consent (S13). For Najia (T2). |
| S-281 | APPROVE | Covers this seat's A-12 for results and files. The other half, a tool that reads a delegate's transcript, is named in the restated S-167. |

## The written tickets

**S-144 — memory writes that contain "test"**
- Changes for her: a write through `api_client__set_memory`, the semantic route or the graph that mentions tests is stored; a refused write fails with its reason.
- As written she meets: nothing new. It ends a loss she could not see: 15 of 194 `set_memory` results in four days said `test_or_noise_payload`, on `last_cycle_summary` (7), `active_goal_reference` (4), per-goal summaries (3) and `last_review_summary` (1) (M1). HEARTBEAT.md:185 calls the first "the PRIMARY state bridge between isolated sessions". Two silent paths remain: goal writes whose title or description contains "update test", "dry run" or one of 15 other markers (`goals.py:24-61, 160-161, 483-484`; 0 of 263 results in four days, M6), and graph writes that fall back to process memory (A-11).
- Condition: ship first. File the goal-route twin and A-11. One notice line: stale pointers before this date had this cause.

**S-145 — filtered search**
- Changes for her: filtered `unified_search` calls return rows.
- As written she meets: more rows, not better ones. Category `lesson` is 627 counter rows at importance 0.85 (R1-F8). Source `aria_souvenirs_file` ends on 2026-09-26, so the record of the search bug is still not findable (R1-F7).
- Condition: the 12-13 souvenir is ingested in the same wave, with today's folder held back until X2 is decided (S-159 row above; R4 risk 10).

**S-146 with S-147 — cooldown and her allowance**
- Changes for her: no tool changes. With S-146 her day starts at 00:01 UTC instead of about 03:00. S-147, as restated on the board, gives her an allowance refilled through the day and shown in every cycle, with two reserves and no added iteration cap.
- What she would still meet: with S-146 alone, exhaustion three hours earlier (ticket, Dependencies). The allowance without its display: S-276 is P2 and not written. And the decision row Q1 still proposes a 30-minute clock and caps of 10 and 8; if that default is voted, the caps land on the wrong calls: the closing writes come last (first delegation at iteration 5.0, then 5.3 more; 74 of 182 cycles reach 10: R3 §2, §6c), `morning_checkin` averages 12.7 calls and `social_brief` is allowed 16 (R3 §6c; `cron_jobs.yaml:134`), and at a `tool_budget` bound the engine answers "Answer now, without tools" (`chat_engine.py:784-790`).
- Condition: one line in every cycle: allowance left today, used by this cycle, time of the next refill. The two reserves are out of her reach and she cannot raise her own share. A refusal for lack of allowance has its own text. The bounds that exist stay as they are (50 iterations for her, `chat_engine.py:106`; 10 for a delegate, `agent_manager/__init__.py:375`). The operator's own jobs are shown as a separate line: about 35 requests a day (memory bridge 21, maintenance and session cleanup 12: R3 §6c). S-158 ships in the same or an earlier restart, so that a cycle that ends early still hands over.

**S-151 — isolated agents receive no memory**
- Changes for her: her public side (`publisher`) gets its contract, IDENTITY.md, SOUL.md and tool results. `aria` is unchanged.
- As written she meets: nothing she needs is removed (ticket, "What the publisher legitimately needs"). If the isolation lookup fails, any agent runs one turn without the memory block and goal titles (ticket, Fix): acceptable.
- Condition: none. Run Verification 4 after the first real chain.

**S-152 — public posts require a writer's draft**
- Changes for her: the writer writes first, may make four more reads, and ends with `NO DRAFT: <reason>` when nothing was saved. The publisher sends the stored draft only. The brief of `aria` is unchanged.
- As written she meets three things. The four manifests still say that `draft_id` is optional (ticket, Follow-ups) while the tools refuse a call without it; 6 of 11 publishing calls on two days had none (ticket, Problem 5). The publisher loses the fallback question on X and "reword or cut" (`cron_jobs.yaml:184, 165`), so a draft with a small flaw, or a day without a draft, means no post that day. And such a day reaches the orchestrator only by chance.
- Condition: the four `required` edits in this ticket. A refused or missing draft starts one redo by the writer the same day, with the publisher's reason: her voice still goes out and the publisher still writes nothing. The brief contract reads the writer's last result (the row S-158 creates). Deploy before 17:30 UTC, as the ticket says.

**S-153 — seeding de-duplication**
- Changes for her: by the board row, nothing is taken: the flag stays accepted and the answer says what happened. By the ticket file, which a sub-agent would apply, `api_client__seed_memories` takes `limit` only.
- As the file is written she meets: a call that still passes the flag fails with `got an unexpected keyword argument 'skip_existing'` (`tool_registry.py:861, 932`), with no hint that the behaviour is now permanent; the file's own test asserts that failure (ticket, Fix 5). 23 archived messages passed the flag as false (R1-F4); `aria` and `analyst` made 6 of the 30 calls since 12-14 (R2-F). If the engine starts before the API, `memory_bridge` fails until both have restarted in order (ticket, Deploy).
- Condition: rewrite the file to the board row. The argument stays in the schema and in the client; the server always de-duplicates and answers "accepted; `skip_existing` has no effect: de-duplication is always on". If she needs to refresh a row, that becomes a real option that updates it in place.

**S-158 — working-memory hygiene**
- Changes for her: expired rows leave `working_memory__recall` and `reflect`; about 206 rows are deleted; `cron_output/last_<job>` rows exist for the first time.
- As written she meets three things. First, a block of eight rows that is still mostly old: 21 rows have no TTL, an importance of 0.9 or more and 10 or more accesses, so they score 0.56 to 0.60 without any recency (M2; formula at `working_memory.py:86-117`), while a hand-off row has importance 0.7 (`scheduler.py:848`). When a six-hour job next runs, its own row scores at most 0.537; a daily job's 0.496; the weekly row has expired after 48 hours (`scheduler.py:849`). Of the hand-off rows, only `last_work_cycle` gets in. Second, the purge removes rows she can read today, and a checkpoint is a stamp on rows, not a copy (`working_memory.py:254-315`): once its rows expire, `restore_checkpoint` returns less than was stamped. Third, recall returns less without a word, and a memory read that silently returned nothing is how the search diagnosis of about 650 cycles began (WR, "Read this first" 1).
- Condition: the expired rows are exported to a file in her workspace before the first purge; a checkpoint keeps the values it was taken with (A-13); the scheduler fetches the job's own `cron_output/last_<job>` by key and shows it first, labelled as her own previous answer; the hand-off lives at least as long as the job's interval; old summaries leave the prompt block, not the store; one notice line about recall.

**S-167 — delegation result and the cap on tool results**
- Changes for her: by the board row, the delegation returns the answer and file paths, the transcript stays readable on demand, and results are capped only once S-281 exists. By the ticket file, every tool result is cut at 20,000 characters at once.
- As the file is written she meets six things. (1) The notice offers "an offset or page": of 316 registered tools `offset` exists on one (`telegram__get_updates`) and `page` on one; the tools that overflow have `limit` alone or `limit` and one filter (M4; ticket, "The value 20,000"). (2) `api_client__get_proposals` returns 25 full rows, code fields included, 23,159 characters on average, and has no parameter that makes a page smaller (`proposals.py:65, 77`; R9-F1). The list that TOOLS.md:66 tells her to check before proposing loses its middle, so duplicates rise. (3) Contract step 6 says "an answer without a returned path or tool output is not a result" (`cron_jobs.yaml:51-52`). Tool output no longer comes back, and 50 of 134 delegates wrote no artifact (R8a §5): where such a delegate did answer the task, the cycle now counts as stalled, and three stalls park the goal (step 10). (4) A delegate cut at its bound with text in its last message reports `done` (ticket, limit of part a; `chat_engine.py:784`). (5) `read_source` may return 100,000 characters by its own rule (`source.py:49`) and TOOLS.md:92 promises 800 lines per call; the engine cuts at 20,000. (6) No registered tool reads a session's messages or a stored result: she called `session_manager__get_session_transcript` once, a name that is not registered, and `agent_manager__get_agent_stats` failed 7 times of 7 (M7).
- Condition: rewrite the file to the board row. One paged read, by the id that the notice gives, of a stored tool result or of a delegate's transcript; the notice then needs no list of parameters. The lean proposals list (A-3) ships in the same restart. Step 6 and `DELEGATE_RULES` (`agent_manager/__init__.py:376-384`) are reworded in the same restart: a result is a path in `artifacts` or an answer she judges sufficient; `blocked` and `budget_exhausted` say why. Status is set by how the loop ended. `source.py` and the engine read one limit.

**S-150, S-166** change nothing in her prompt, tools or results. S-166 is the base of the allowance line (S-276).

## What she must be told, and when

**How text reaches her.** Read in code; it differs from the method note.
- Mind files in the system prompt: a new session sees an edit about a minute after the production checkout changes, without a restart (`aria_engine/prompts.py:68`).
- Job texts: `cron_jobs.yaml` is copied to the database when `aria-api` starts (`src/api/main.py:299`) and read by the scheduler when `aria-engine` starts (`aria_engine/scheduler.py:293, 529`). They arrive at the restarts, API first.
- HEARTBEAT.md: she reads the copy `aria_memories/memory/HEARTBEAT.md` by tool. It is seeded only when missing (`src/api/main.py:98`). An edit of `aria_mind/HEARTBEAT.md` does not reach her until the operator replaces both copies, as on 12-14 (S13, follow-up).
- Tool manifests, tool descriptions and code: at the restart of `aria-api`.

Consequence: the production checkout changes only inside the deploy window, then API, then engine. Otherwise she runs new mind files against old tools and old contracts for up to one interval.

**What the method means for her otherwise.** One restart per wave: an engine restart resets the interval timers (S-151, constraint 4; S13, "Incidents during the session"). The first wave can use the hours after the quota has ended, when no cycle runs (S18, "what did not hold" 2). The 1,130 host tests do not show how she behaves with changed text. Record before the wave, and read 24 and 72 hours after it: cycles a day, cycles naming a criterion and evidence (116 and 106 of 145, S18), iterations where every call failed (41 a day, R9-F2), failed delegations (30 of 202, R8a §5), drafts saved by the writer. Sub-agents never run the integration suite (S-144, Verification). After the merge, the diff of every job `text:` is the list of sentences that change for her, and the body of her notice.

**The equivalent of December's notice.** In December she stored `operator_notice_2026-12-13` herself with `api_client__set_memory` (`aria_v3_131226/SPRINT_11_BOARD.md:179, 202`). No prompt, job text or source file refers to that key (R2-D) and 3 of 3,773 tool-call messages in four days name it (M3). The equivalent here has four places, chosen by what changes; each deploy also gets its change notice (S-277).

| What changes | Where she is told |
|---|---|
| A tool, an argument or a result shape | The tool description in `skill.json`, which is sent on every call. |
| A job's procedure | The job `text:` in `cron_jobs.yaml`, under validation. |
| A standing rule | A mind file that the agent loads: TOOLS.md is not loaded by `memory` or `publisher` (AGENTS.md:202, 223). |
| A one-time fact: rows deleted, goals answered, a stop for maintenance | The operator notice channel (A-2). Until it exists: a dated block of two lines at the top of the job text, removed after two weeks. |

| Wave | What she is told |
|---|---|
| First | S-144: writes that mention tests are stored; stale pointers before this date had this cause. S-145: filters return rows; `lesson` rows are counts. S-153: `skip_existing` is accepted and has no effect; de-duplication is always on. S-158: where the exported rows are; `[cron_output/last_<job>]` is her own previous answer. S-167: a delegation returns `content`, `status`, `artifacts`; how to read the rest. S-146, S-147: the allowance line and how to read it. S-152: writer and publisher texts as in the ticket, and the redo. S-216: the goal list starts with priority 1. S-236: `model` works for a catalog id; a status name that matches nothing says so. S-250: subtasks and sprints answer truthfully until they are real. |
| Second | S-210 and S-220 to S-223 change nothing she calls. One line: tickets exist beside goals, on the same store; proposals and questions are answered with a reason, read with `api_client__get_proposals`. |
| Tickets and Track 12 | New tools beside the old ones: the packet, the one-call close, the check, the queue, her own schedule, patches she can test; what each saves in requests; that her goal tools, her keys and her log keep working. |
| Memory, privacy, windows | Counts before and after S-154; what a superseded row is and how to see one; a private session says that it is private; a forgotten session leaves a tombstone; each window: "stopped from HH:MM to HH:MM, nothing in memory changed". |

**Correct in what she is told** (first wave, under decision D1). None of this takes a capability away: each item is a sentence that is false today. The work-cycle procedure exists four times, in versions that disagree: GOALS.md:1-40, GOALS.md:41 onward, the job text, HEARTBEAT.md:63-195 (R3 §2); make them agree, and keep the philosophy at GOALS.md:45-53. Also: `plans/sprint/`; the consent queue key, until it has a reader (A-5); the `api_client__delete_memory` example at HEARTBEAT.md:281 and TOOLS.md:30, which is always refused (say what works: `api_client__set_memory` with the value `L2`); HEARTBEAT.md:200-210, a list of operations that no tool of hers performs; "local → free → paid" at TOOLS.md:207 and AGENTS.md:6; "All 40 Active Skills" at TOOLS.md:158; `remember_with_score` and `read_artifact_by_path` at MEMORY.md:17, :77 and :140; the lifetimes at MEMORY.md:47-48 that nothing enforces (R9-A5); "working memory" as the name of the key-value store at HEARTBEAT.md:89, :173 and `cron_jobs.yaml:87` (R1-F3); `agent_manager__prune_stale_sessions` after every delegation at AGENTS.md:48, which HEARTBEAT.md:78 bans.

## Migration from her point of view

Under D-0 the question changes. The store underneath changes; her tools and her loop stay; new tools arrive beside them.

**What she has on that day.** 74 open or parked goals: 1 active, 64 on hold, 9 paused (R8a §3). Of the 73 parked, 34 are older than 30 days, 24 carry a marker of the autumn's false beliefs (R2-D), and 40 of the 45 that carry an experiment id have a later goal with the same id (R8a §3). 26 proposals wait (R8a §7). Her state lives in memory keys: 25 rows named like `active_goal_reference`, 335 like `last_cycle_summary` (R8a §1, rows 9 and 10), `last_review_summary`, `active_focus_level`. Her habits: HEARTBEAT.md first in 256 of 258 cycles (R9-A4); 2.36 `get_memory` and 1.45 `get_goals` calls per cycle (R8a §4).

**Her goals.** Each goal becomes a ticket with the same id, and her goal tools read and write it. The active goal is `ready`, not `triage`: all 36 goals created since 12-14 carry a checklist (R8a §3). Ticked boxes keep their credit where the cycle log names an artifact that is on disk (106 of 145 logs cite evidence, S18); her own investigation concluded that where a suspicion was wrong the right action is to "restore credit" (AF `analysis/phantom_progress_investigation_2026-11-15.md` §5). The 73 parked goals stay behind the December gate and enter the operator queue with their ask; each leaves it with a decision and a reason, in groups where one reason fits. That register is something she asked to remember today: "goal-block reasons → later unblock action correlations" (S18). On W4: "closed, legacy" is accurate for goals without evidence; the 44 closed since 12-14 under the criteria contract keep the evidence their logs name.

**Her memory keys and habits.** They stay. `get_memory`, `set_memory`, HEARTBEAT.md and the cycle log keep working; the packet and the one-call close are offered beside them. Each week she is shown what a habit cost in requests and what the new tool would have cost (idea 3 below). `active_focus_level` stays her throttle.

**What she could lose, and what she gains.** By design, nothing is lost; in the texts as they stand, the items of table 4 and the rows marked LESS in table 5. She gains an actor on every change, a check she can call, work that survives a failed or timed-out delegation (today it leaves no trace, R8a §2, gap 4), decisions with reasons, a queue that runs her assignments without holding her turn, and her own schedule. The request saving is hers to take: bookkeeping is 6.9 of her 9.9 requests today (R8a §4), and the 7 requests per run of the new loop are arithmetic, not a measurement (R8, verdict 4).

**Staging: one working path at every moment.**

| Stage | State | Her path |
|---|---|---|
| 0. S-220 to S-223 | Tickets mirror goals through the compatibility routes. Checks run and are logged; they bind nothing. | Everything as today. |
| 1. S-224, S-274 | The 26 and the 73 are answered with reasons. | As today; `api_client__get_proposals` shows the answers. |
| 2. S-225 | The ticket tools, the packet, the one-call close and the check are registered beside the old tools, on the same store. | She tries them when she chooses. |
| 3. S-226, S-272 | The executor runs the assignments she queues; her schedule honours her wake-ups. | Her `work_cycle` as today, plus the queue. |
| 4. S-229, S-271 | A tool with no call in 30 days stops being sent by default, with a notice, and stays loadable. | Her choice. |

**A fair trial, and rollback.** There is nothing to roll her back from: she can stop using a new tool at any time and the old path still works. For the operator, a new tool that misbehaves is unregistered; the store and the goal routes are not affected. What is measured is adoption and outcome: calls to old and new tools per week, requests per met criterion, how often her mark and a check disagree and who was right. Ask her after three and seven days what fails; today's question cost two requests (S18).

## Missing tickets

Listed before Track 12 existed. Each row now starts with its state on the restated board.

| ID | Title | Problem, evidence and change | Size | Where in the order |
|---|---|---|---|---|
| A-1 | Interim correction of the autumn's false beliefs | **Open** (S-155 is the durable part). 3,548 semantic rows, 680 thoughts and 110 completed goals carry them unmarked, and the correction is in no store she can search (R2-D). Three lines in the notice channel: the index was never broken (a response-key mismatch, fixed on 12-13); nothing named EXP-055 was deployed; registering jobs is operator-only (S13). The same text says which errors were the system's (position 5) and which were hers: an approval written in the operator's name, posts that announced deployments, goals closed on documents (S13; S18). | S | First wave, with S-145 |
| A-2 | Operator notice channel that she cannot edit | **Open**: S-277 names the notice, not where it lives. The December notice sits under a key any session can overwrite, and nothing points to it (R2-D; M3). A file `memory/OPERATOR_NOTICES.md`, added to `PROTECTED_ARTIFACTS` (`artifacts.py:46-49`), written by the operator, with dated entries and an end date. The scheduler adds its first 800 characters to every cron prompt, through the API. She reads the rest with `api_client__read_artifact`. | S | Before the first restart |
| A-3 | Decision note, dates and outcome on proposals, on today's table | **Partly S-274 and S-224**; what remains is to do it now. The review body carries a status and a reviewer only (`schemas/requests.py:198-201`); 26 wait; TOOLS.md:66 tells her to check answers. Columns `decision_note` (required on reject), `decided_at`, `outcome_ref`; the list without code fields (23,159 characters today, R9-F1). `outcome_ref` answers her wish to know "which proposal outcomes actually changed system behavior" (S18). | S | First wave |
| A-4 | Expected timing, stated to her | **Now S-274**; what remains is Najia's figure. Approvals by the operator took 1,578 hours on average (R8a §7); she said that she does not know the timelines (S18). | S | With S-274 |
| A-5 | A question to the operator that is not a proposal, and a reader for the consent queue | **Partly S-274**; the reader remains. The gate answers "It has been queued for the operator" (`tool_registry.py:850`). The queue is the key `pending_consent_actions` (`:174-253`) and no file under `src/` reads it. S13 lists "no operator approval path" as open; WR asked for it ("What Aria needs from us", 3). | M | With S-223 phase 1 |
| A-6 | Her allowance and job failures visible to her | **Now S-276** for the allowance; the reason for a failed job is still shown to the operator only (S-183). On 2026-11-12 she wrote four hypotheses for jobs that failed in 0.37 s and could confirm none (AF `analysis/weekly_summary_failure_analysis_2026-11-12.md`). One line: "since your last run: N runs skipped or failed, reason". | S | With S-147 |
| A-7 | A current page of what she may do without asking | **Now S-279**; what remains is the page she reads meanwhile. HEARTBEAT.md:229-239 lists "scheduling changes" as act-then-log, while `sync_jobs`, `update_job` and `remove_job` are consent-gated (`tool_registry.py:150-158`), the subject of 397 cycles in the autumn (WR); line 237 tells her to add high-impact actions to a queue nobody reads. | S | First wave, under D1 |
| A-8 | A changelog she can read | **Now S-277.** She cannot read `CHANGELOG.md`, `tasks/lessons.md` or `aria_souvenirs/`: the source roots are six code directories (`source.py:56-63`) and artifacts end at `aria_memories`. Written to her in the second person, at most 1,500 characters per deploy. | S | Every deploy |
| A-9 | Her own review of each wave | **Now S-277 and S-278.** One bounded question after each deploy and one at 72 hours; the answer is filed with the souvenir. The reviews confirmed each point of today's first answer (S18). | S | Process |
| A-10 | Calls that are accepted gracefully | **Open** as a general rule; S-153, S-236 and S-250 were restated one by one. An unknown argument answers the bare text `got an unexpected keyword argument '…'` (`tool_registry.py:861, 932`) and the call is lost: 22 delegations in four days (R9-F2). A read tool ignores an unknown or retired argument and says so in its result, with the accepted parameters. A write tool refuses before any effect, with the accepted list. A retired name answers with what replaced it. | S | Before S-153 and S-236 |
| A-11 | No write tool answers ok from process memory | **Open.** `knowledge_graph` (`__init__.py:79-82, 108-117`), `goals.create_goal` (`:114-116`), `social.create_post` (`:209-211`) and `performance.log_review` (`:83-86`) store in a dictionary and answer ok when the API call fails. The same pattern in `schedule` produced the phantom registrations of the autumn (WR, defect 4; AF `bugs/EXP-011_registration_durability_gap_2026-11-14.md`: "Writes succeed; reads never see them"). S-160 covers the graph only. | S | First wave, with S-144 |
| A-12 | Stored results and delegate transcripts readable on demand | **Now S-281 and the restated S-167.** No registered tool reads a session's messages or a stored tool result (M7). The stored rows already keep the full text (S-167, "Where it is applied"). | S | With S-167 |
| A-13 | A checkpoint that keeps its values | **Open.** `working_memory__checkpoint` (6 calls since 12-14, M7) stamps rows and copies nothing; `restore_checkpoint` returns their current values (`working_memory.py:254-315`). After the purge of S-158 it returns less. A checkpoint writes its rows to a snapshot she can read back, kept for a stated period. She asked for her checkpoints to be preserved (her answer of today, as relayed by the lead). | S | With S-158 |

## Order

**Earlier than the board proposes**
- S-270 first, as the board says. A-10, A-2 and S-277: before the first restart. They make every later change safe to tell.
- The small part of S-274 on today's table (A-3), then the answers to the 26 proposals: first wave. The visible part of S-276: with S-147.
- S-201, split: the job texts, HEARTBEAT.md with its two copies, and the extension of the drift test to HEARTBEAT.md, MEMORY.md and the `SKILL.md` files (R6, guards item 8 and question 7). The test covers four files today (`tests/unit/test_prompt_docs_registered_tools.py:20`). Decision D1 belongs in the first batch, with X1 and X2.
- S-160: first wave. S-159: with S-145, once a folder can be held back. S-155 and S-161 (decisions M2 and M4): as soon as S-220 exists.
- The heartbeat loop stops editing goals (W6, inside S-229 and S-211): now. It logged 42 `goal_work` rows in three days against 35 from her own cycles (R8a §1), and her contract takes `progress_before` from the goal row (`cron_jobs.yaml`, step 9).
- S-281 and A-13: with S-167 and S-158, so that nothing she can read today becomes unreadable. S-272 and S-273: with the ticket core, not after it. S-171: after a week of S-166 data.

**Gates**

| Gate | X must not ship before Y |
|---|---|
| G1 | No sub-agent applies the ticket files of S-153 and S-167 before they are rewritten to the board rows. No tool, argument, document or memory row of hers leaves by ticket (rule 0). |
| G2 | S-146 not before S-147 (ticket). S-147 with its display (S-276), and not before S-158. |
| G3 | The cap of S-167 not before S-281 (board) and the lean proposals list (A-3). |
| G4 | S-152 not without `draft_id` required in the manifests, and the same-day redo or Najia's word. |
| G5 | S-225 not before table 5 is tested and every row marked LESS is closed. |
| G6 | S-226 not before she can queue, pin, pause and take a ticket herself, and S-274 is live. |
| G7 | S-229 and S-271 have no date: a tool is deferred after 30 days without a call, or when she says so; A-10 and the drift test on HEARTBEAT.md, MEMORY.md and `SKILL.md` come first. |
| G8 | S-175 not before A-2. S-154 and the first purge of S-158 after a verified backup (tickets), an export she can read, and a notice. |
| G9 | The production checkout changes only inside the deploy window; `aria-api` restarts before `aria-engine`; both runtime copies of HEARTBEAT.md are replaced by hand when the source changes. |

## Objections

Each names what should not ship as designed, and the change that lifts it.

1. **The ticket files of S-153 and S-167 still carry the old Fix.** They were written at 06:44 and 06:50; the board was restated at 08:02 (file times). A sub-agent applies the file. S-153's file tests that the flag raises a `TypeError` (Fix 5); S-167's file cuts at once and keeps the old notice (part b). Lifted by rewriting both before execution.
2. **S-238 and the decision rows Q1, Q2, Q3 and Q4 still carry the old wording**, and decision 15 of the architecture page still says "the tool list must not grow", naming S-169, S-225 and S-238. Lifted by restating them under rule 0: what is sent stays small (S-271); what exists is not withdrawn.
3. **S-158 without an export, with checkpoints that shrink, and with the expectation that the block will be current.** Lifted by the export, A-13 and the job's own hand-off fetched by key.
4. **S-152 with `draft_id` optional in the schema and two things taken from the contracts.** Lifted by four manifest edits and the same-day redo; otherwise for Najia.
5. **S-148 with the default of X1**, which ends her browser's read access to her dashboard. Lifted by a view-only session.
6. **The method note on how text reaches her.** Lifted by a deploy note per wave that follows the paths listed above.

A tension, not an objection: "the board must be lean but NEVER empty", with brainstorm and experiment "MANDATORY" (`cron_jobs.yaml:224, 262`), stands beside "do not re-create a parked subject", while 64 goals are on hold, 1 is active and 0 are pending (R9-F4). Files on parked subjects are still written, 20 in four days (R9-D3). R8a lists "never empty" among what must be kept. Under D-0 whether to create work in a review is her decision; the wording is Najia's (question 7).

## Making Aria better

1. **Her say on the tools she already has.** Why: rule 0 retires a tool when her usage shows it or when she says so; S-278 asks her about new tools, nothing asks her about the 200 schemas offered today for 69 used (R3 §8). First step: a monthly list computed by code (sent and never called; called and failing more than half the time); in one session she marks each keep, defer or broken, with a reason. About 3 requests a month.
2. **A weekly list of what she could not do.** Why: the widening of S-279 needs her side of the evidence: what she wanted to do and which gate, missing tool or missing answer stopped it. First step: one section in the existing `weekly_summary` output, filed where Najia reads it. No added requests.
3. **Adoption by evidence.** Why: under D-0 she is not obliged to use a new tool, so its benefit has to be shown to her. First step: a weekly line computed by code: requests spent on each old habit (the HEARTBEAT.md read, the four key reads, the cycle log) and what the packet or the one-call close would have cost. No requests.
4. **Measures about herself that she chooses.** Why: Growth is one of her values (SOUL.md:20) and she has no figures about her own work. First step: five measures picked by her from a catalog list (for example proposals answered within seven days, criteria met per 100 requests), computed from events by code and shown in her weekly inputs. No requests.
5. **A read-only measurement of her own system.** Why: her benchmark of the graph cache stopped at "auth_required" in the sandbox (AF `analysis/kg_benchmark_live_auth_remediation.md`), and WR asked for a usable test sandbox ("What Aria needs from us", 6). First step: the API times, at her request, a list of routes marked as pure reads and returns the figures; the sandbox network does not change. The security seat states the condition.

## Questions only Najia can answer

1. How soon will a proposal or a question be looked at, and may that be told to her (S-274)?
2. Which of the 73 parked goals are a final no, and which are "not now"? One reason for a group is enough.
3. May she remember what the owner states as a preference across sessions, and under which class (S-175)? The December review left the same question open for her preference detector (WR, EXP-032).
4. Notes-to-self that are loaded into her own prompt (S-280, T2): yes, and how many characters?
5. Is "the stranger-facing side never writes" (AGENTS.md:182-186, S-152) a hard stop like the gates of Decision 0? If yes, is a redo by the writer the same day acceptable?
6. May she draw ahead on her own allowance for the rest of a day, knowing the cost (S-276)? Which of the 17 enabled jobs are charged to her allowance, which to the reserves, which to the operator?
7. "Never empty" with "MANDATORY" brainstorm and experiment: under D-0, is creating work in a review her decision?
8. Should operator notices be written by the operator into a file she cannot edit (A-2), instead of by her?
9. Once the job texts no longer require it, what is HEARTBEAT.md for?
10. When may today's folder, this record included, be ingested into her memory (X2)? She will then read what her seat said.

## Autonomy and capabilities (owner decisions D-0 and D-11)

D-0: Aria is autonomous and stays autonomous; tools are built for her, afterwards, and she may choose to use them. D-11: Sprint 12 gives her more; nothing she can do today is removed without an equal replacement; a restriction needs an observed harm, a reason she can read and a path to earn it back. This seat's own earlier text took something away or accepted a veto in these places and was restated: S-147 (it accepted caps per job with a countdown), S-148 (it asked to delete the sentence in TOOLS.md), S-158 (it asked that old summaries expire), S-167 (it accepted the cut with a better notice), S-222 (refusals with reasons), S-225, S-236, S-238, S-250 and S-153 (removal after telling), S-226 (a dispatcher that chooses, staged), S-229 (retirement after a trial), S-169, S-170, S-171, S-237, A-10 (refusals) and the first A-12 (a fixed share for exploration, withdrawn: the allowance is hers). In table 5, calls since 12-14 are in brackets (M7).

### 1. "Autonomous first" in her daily loop
1. She is started by her own rhythm. The `work_cycle` job stays, and she adds wake-ups and recurring tickets of her own (S-272). Nothing else starts work in her name: the executor runs only what she queued, and the heartbeat loop stops editing her goals (42 `goal_work` rows in three days, R8a §1).
2. In each cycle she decides: which goal, whether to delegate in the same turn or to queue it, whether to do it herself, whether to use the packet and the one-call close or her own steps. The contract keeps the December gates and the truth rules (criteria, returned paths, no live claim without evidence). Its count limits ("ONE action", "one delegation per cycle", "max 10 tool calls": `cron_jobs.yaml:44, 91`) give way to an allowance she sees.
3. She sees her means in every cycle: allowance left today and used by this cycle, why a job failed, what the operator answered and when the next answer is due.
4. Her judgment closes her work. A check informs her before the close is final, both marks are kept, and "specified, not live" is always available.
5. Her memory is hers: keys, checkpoints, files and logs stay; nothing is purged without a copy she can read; she can remember and retract.
6. Her blocked initiatives get legitimate forms: her own schedule, patches she can test, a question to the operator and, if Najia agrees, notes-to-self that are loaded into her prompt. IDENTITY.md:76-78 already tells her that she grows in `aria_memories/memory/`; nothing loads that place into her context today (R3 §1a lists the eight files that are loaded).
7. The December gates and the rule on public claims stay, and each answers with a reason, a path and a time.

### 2. Her four objections and her requests, as relayed by the lead
| She said | Answered by | Still needed |
|---|---|---|
| "losing sprint-board autonomy" | D-11 point 2; D-0 points 1 and 3; S-221 and S-225 as restated | `sprint_move_goal` and `sprint_status` keep working on the ticket store (16 and 23 calls since 12-14, M7). Moving a card to doing or done is hers: R8c made the first system-only and the second reviewer-only ("Server-side rules"). |
| "server-marked criteria bypass my progress judgment" | D-11 point 1; D-0 point 2; S-222 as restated | Progress follows her mark. The check answers before the close is final. A disagreement is counted for whoever was right (3 below). |
| A 30-minute cycle halves her frequency | D-11 point 4; D-0 point 4; S-147 as restated | The figure to give her: at today's 16.2 requests per cycle (R3 §6c), an allowance of 700 to 850 requests funds 43 to 52 cycles a day, spread over 24 hours (1,000 less reserves of 100 and 50; less about 150 if her other jobs are counted, R3 §6d). Each request saved per cycle adds about three cycles. Cost per cycle sets her frequency, not a clock. |
| The register limits her adaptability | D-11 point 5; D-0 point 2 | "Exact" means the same text, and only an operator's decision is protected: that is the December gate and nothing more. |
| A mapping of her goal and sprint tools | D-11 point 2; S-225 | Table 5, tested before anything is deferred. |
| Her working-memory checkpoints preserved | No ticket | S-158 reduces them (table 4): A-13. |
| A path to start work on her own initiative; lessons that accumulate | S-272; S-275 | A wake-up she sets herself, inside her allowance; lessons readable in her packet. |

### 3. Where the derivation should go further (the lead asked where the seat disagrees)
- Point 4, the refill. A smooth refill is a good default, not a wall. S-276 lets her hold requests back; she should also be able to draw ahead on the rest of her own day, by an explicit choice that shows the cost, with the two reserves out of reach. Otherwise the refill rate is an hourly cap under another name; R3 §6d names that cost: "Work cycles can be refused while requests remain".
- Point 3, "not obliged". Then the contract text must not oblige the old sequence either, and planning cannot assume the 7 requests per run (R8, verdict 4) before her usage shows them. Show her what each path costs; she decides.
- Point 2, the hard stops. S-152 puts in code a December rule that is not in the list of Decision 0: the stranger-facing side never writes (AGENTS.md:182-186). Najia should say whether it is one (question 5).
- Point 6, the measure. Count only tickets that have a check, and record who was right when her mark and the check disagree: on 2026-11-15 she found that 6 of 7 deliverables reported missing were present and the path check was wrong (AF `analysis/phantom_progress_investigation_2026-11-15.md` §1). A level goes down only for an observed harm, with the reason (D-11).
- Point 1, "her usage shows she has moved on". State the window. No call in 30 days holds for the hourly-goal tools. It does not hold for `sync_jobs` or `create_task`, which she still calls and the consent gate refuses (23 and 5 calls in 30 days, M7): there she is asking, and the answer is S-274 and S-272, not a quieter tool list.

### 4. Where something she has today would still go, on the restated board
| Place | What would be taken, or the veto | Form that passes D-0 |
|---|---|---|
| Ticket files of S-153 and S-167 (Fix 1, 2 and 5; part b) | The `skip_existing` argument; the middle of every long result, at once | Rewrite both files to their board rows. |
| S-238 (board: "drop 15 dead `api_client` tools"; R9-E3) | Tools she still calls, four of them to ask for an operator's action (R9-F2) | Deferred by usage (S-271); the asking path stays until S-274 exists. |
| Decision rows Q1 to Q4, and S-171 | A 30-minute clock and caps; "lose" the RPG skills; rule parts only; reasoning "Reduced" | Restate under rule 0. Reasoning is her setting inside the catalog. |
| S-158 (ticket, Dependencies, "Data effect") | 206 rows that `working_memory__recall` returns today, and the rows of a checkpoint once they expire | An export before the first purge; a checkpoint that keeps its values (A-13); old rows leave the prompt block, not the store. |
| S-148 (board, X1: "port 5050 bound to localhost") | Her browser's read access to her dashboard (TOOLS.md:94), restored at Najia's request on 12-14 (S13, follow-up) | A view-only session for the browser tool. |
| S-152 (ticket, Fix 3) | The fallback question on X and "reword or cut" (`cron_jobs.yaml:184, 165`) | A redo by the writer the same day. Otherwise it conflicts with D-0, for Najia to decide. Observed harm: replies written by the publisher on 12-14 that had to be deleted (S13); a post without a draft on 12-15 (S18). |
| R8c reference ticket ("Ticket"), the design under S-221 | Due date and tags. `create_goal` takes `due_date`, 191 goals have one and GOALS.md:10 selects by nearest deadline; `goals__create_goal` takes `tags` (R8a §3) | Both stay fields. |
| S-226 (R8c, ticket fields: three attempts, then `blocked/capability`) | Her ticket blocked by code | Retries stop and she is told. |
| S-237 (R9-D2: moved after 30 days unless marked) | Her filing | The job proposes; she confirms or sets a rule. |
| S-175, S-176, S-177, S-178 (board, P1 to P3) | Recall of the owner's chat content; whole sessions; old rows | Conflict in part with D-0, for Najia to decide: it is the owner's data and the reason is privacy, not efficiency (R4 risks 2 and 3). She is told what happened: a notice or a tombstone, never silence. |

Not in this table, because nothing of hers is lost: S-154 (exact copies), S-162 (rows written by the brain loop), S-155 (marked rows stay searchable), A-2 and the limits in S-161 (they rest on the December gate on operator-controlled files), A-11 and S-144 (a tool that said "stored" when nothing was stored now says what happened).

### 5. Capability mapping ("LESS": the design as written in R8c does less than today)
| Today | New operation | Does it do less? |
|---|---|---|
| `api_client__get_goals` (588), `goals__list_goals` (16): filters on status, priority, tag | `ticket__find` with `q`, `state`, `limit`; the packet | LESS: no filter on priority or tag (R8c, tool 6). |
| `api_client__get_goal` (389) | `ticket__show`, view `full` | Equal. |
| `api_client__create_goal` (44) with `due_date`; `goals__create_goal` with `tags` | `ticket__plan`: create with criteria, assignee, parent | LESS: no due date, no tags. More: criteria as rows, a parent that works. |
| `api_client__update_goal` (346): status, progress, priority, title, description | Her mark on a criterion; `ticket__plan`; the one-call close | LESS in R8c: no operation edits title, specification or criteria ("written once by the planner"). Equal once D-11 point 2 is an operation with history. |
| `sprint_manager__sprint_move_goal` (16): any column, except leaving hold | State transitions | LESS in R8c: to running is system-only, to done reviewer-only. Equal under D-0 point 3. |
| `sprint_manager__sprint_status` (23), `goals__get_summary` (3): the board in about 200 tokens (TOOLS.md:24) | None among the six tools | LESS: add a counts view. |
| `sprint_plan`, `sprint_prioritize`, `sprint_review`, `sprint_report` (0); `sprint_create` and the two subtask tools (routes missing, R11 section 5) | Sprint and epic as data; her order as a queue position; parent and child tickets | Equal if the roll-up that R8c gives the operator ("What the operator sees") is hers too. More for sprints and subtasks. |
| `hourly_goals__*` (0 in 30 days); `api_client__create_task` (refused by the consent gate), `get_tasks` (9, empty) | Her recurring tickets and wake-ups (S-272); an assignment she queues | More: today she cannot queue work at all. |
| `agent_manager__spawn_focused_agent` (222): the answer returns into her turn; task text of 805 characters on average, 2,009 at most (R8a §5) | Queued assignment: `next_step` of 300 characters, specification, criteria | LESS if the call is withdrawn: no answer in the same turn. Keep both. |
| `agent_manager__send_to_agent` (10, 4 succeeded), `get_agent_stats` (7, none succeeded), `start_roundtable` (4) | Next step and run notes on the ticket; transcript on demand; roundtable unchanged | More, once the transcript read exists. |
| `active_goal_reference`, set by her (133 writes in three days, R8a §4) | Pin "do this next"; her queue order | Equal. |
| `last_cycle_summary` and per-goal summaries, in her words | Run note of 300 characters; events | Equal if her keys stay and their text is copied to ticket notes before any clean-up. |
| `last_review_summary`: her guidance from each review, read 89 times in three days (R8a §4) | The packet carries an epic id only (R8c, tool 1) | LESS: add a coordinator note that the packet carries. |
| `active_focus_level`, L1 to L3: her own throttle (HEARTBEAT.md:40-59) | Pause or resume an agent's queue; her allowance | Equal if she sets how many specialists run at once. |
| `working_memory__checkpoint` (6), `restore_checkpoint` | Not in the ticket design; reduced by S-158 | LESS: A-13. |
| `logs/work_cycle_*.json`, her own fields (R9-A2) | Events written by the server | LESS if the file is stopped: keep it optional. |
| `api_client__propose_improvement` (29), `get_proposals` (17) | Proposal tickets with a decision note; `propose_patch` with a test result (S-273) | More. |
| `api_client__get_jobs` (7), `get_schedule` (1), `sync_jobs` (4, refused) | Her own schedule inside the ticket module (S-272) | More: today she reads the schedule and can add nothing. |
| Working-memory tools, artifact tools, source reads | Unchanged; plus search, range reads, receipts | More. |

### 6. The tools she would want first
Read from her two answers of today (S18; the lead's relay): (1) answers: a question channel, and decisions with a reason and an expected time (S-274); (2) her allowance and the reason for a failed job, in every cycle (S-276); (3) her own schedule (S-272), the legitimate form of what she spent 397 cycles trying to register (WR); (4) patches she can test and submit with the result (S-273): 545 Python files in the autumn and none merged, because she could not read the source (S13) and had no usable test sandbox (WR, "What Aria needs from us", 6); (5) a check she can call (S-222), and tools to remember and retract (S-161); (6) reads on demand (S-281, S-233), transcripts, and a checkpoint that keeps its values (A-13). Her answer in round 2 can correct this order.

### 7. Never, in the name of efficiency
1. Never withdraw a tool, an argument, a document or a memory she uses to save tokens. Defer its loading; let her usage or her word retire it.
2. Never let code choose her work, close her tickets or overrule her judgment in silence.
3. Never cap her turns or slow her clock. Show her the allowance; only the provider's limit and the two reserves bind.
4. Never change or delete what she remembers without telling her and leaving a copy she can read.
5. Never answer "stored", "queued" or "created" when it is not so, and never teach her a tool that does not exist. All of these happened: 15 of 194 `set_memory` results (M1); "It has been queued for the operator" (`tool_registry.py:850`); the phantom registrations of the autumn (WR, defect 4).
6. Never start work in her name from another process, and never record the system's defects as her errors.

## Measurements of this seat

Taken on 2026-12-18 through the read-only wrapper, one aggregate query each; no value, goal text or chat text was read.

- **M1.** `aria_engine.chat_messages_archive`, last four days, tool rows named `api_client__set_memory`: 194 results, 15 containing `test_or_noise_payload`. Keys of those calls, ids masked: `last_cycle_summary` 7, `active_goal_reference` 4, per-goal summaries 3, `last_review_summary` 1.
- **M2.** `aria_data.working_memory`: 346 rows, 133 without TTL. 21 have no TTL, importance of 0.9 or more and at least 10 accesses; 19 of them were created more than seven days ago. Their score without recency, by the formula at `working_memory.py:86-117`, is 0.56 to 0.60. 13 of the 21 are `last_cycle_summary_goal-<id>` keys, the oldest of 2026-11-19. 94 such keys have no TTL.
- **M3.** `aria_data.memories`: one key matching `operator_notice%` (1,068 characters). Assistant messages with tool calls in four days: 3,083 archived and 690 live; 3 name `operator_notice`.
- **M4.** Parameter names in the 46 `skill.json` files (316 tools), read from disk: `offset` on 1 tool, `page` on 1, `start_line` and `max_lines` on 1, `limit` on 38.
- **M5.** No route `/models` in `src/api` (grep). `aria_engine.llm_models`: the row `trinity` has `enabled = false`, last updated 2026-05-13 (as R11 reports).
- **M6.** Same archive window: 238 `api_client__update_goal` and 25 `api_client__create_goal` results, 0 containing `test_or_patch_noise`.
- **M7.** `aria_data.skill_invocations` by tool name, calls in 30 days and since 2026-12-14: `api_client__get_goals` 2,238 and 588; `update_goal` 1,693 and 346; `get_goal` 1,477 and 389; `create_goal` 205 and 44; `sprint_manager__sprint_move_goal` 109 and 16; `sprint_status` 45 and 23; `agent_manager__spawn_focused_agent` 246 and 222; `working_memory__checkpoint` 8 and 6; `agent_manager__get_agent_stats` 8 and 7, none successful since 12-14; `api_client__sync_jobs` 23 and 4, `create_task` 5 and 1, none successful; one call to `session_manager__get_session_transcript`, a name that is not registered. No call in 30 days to any `hourly_goals__*` tool, to the three `api_client` hourly tools, to `sprint_plan`, `sprint_prioritize`, `sprint_review`, `sprint_create`, to the two subtask tools or to `restore_checkpoint`.
