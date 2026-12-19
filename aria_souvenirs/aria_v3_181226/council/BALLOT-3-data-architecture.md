# Ballot — Data architecture (2026-12-18)

## Votes A to I
| # | Vote | Reason (one line, optional) |
|---|---|---|
| B-01 | a | The balance is computed from rows and from the provider's own counter; no stored number that can drift. |
| B-02 | a | As shares of the limit the provider reports; each job's class is one attribute in `cron_jobs.yaml`; set the numbers again after 7 days of per-class rows. I have no measurement that separates 150 from 200. |
| B-03 | ABSTAIN | |
| B-04 | a | Each of the three ways writes one row in `runs` (Z-14), so cost and outcome can be compared. |
| B-05 | a | The carried set is a projection in `aria_engine.agent_tools` (empty today), recomputed from her calls in `skill_invocations`. |
| B-06 | ABSTAIN | |
| B-07 | b | Only once the usage row records the setting that was used (S-166); otherwise the week cannot be split. |
| B-08 | a | The catalog says 300 s and the code uses 120 s: make the file true first. |
| B-10 | a | The login must give an operator id that the API stores as the actor of decisions; today `reviewed_by` is text sent by the client. |
| B-11 | default | Port 5432 is not published and stays unpublished. |
| B-12 | b | "Curated" is one include list in a file. What is neither public nor tracked must be in the nightly set: `aria_souvenirs` is not in the archive today. |
| B-13 | a | Only by `git rm --cached` in the live tree. A fast-forward to an untracking commit removes the tracked files from her workspace, or stops because one of them is modified at runtime. |
| B-14 | ABSTAIN | |
| B-15 | ABSTAIN | |
| B-16 | b | The first step is the encrypted dump and one restore (C-11, D-1), before the accessor. |
| B-17 | a | The database volume and about 2 GB of unencrypted dumps a night are on that disk. Cost: no unattended start after a power cut. |
| B-18 | a | The database password changes by `ALTER ROLE` before the file changes: the image applies its variable only to an empty data directory. |
| B-19 | a | Add a third check: with the variable set, a database URL that still holds the default credentials stops the engine at start (`aria_engine/config.py:89`). Z-42 answers it. |
| B-20 | b | Option c needs the class column of S-175. |
| B-21 | ABSTAIN | |
| B-30 | a | A product is a second store of work state, with its own database on a full VM. |
| B-31 | a | Two columns, neither overwrites the other; each check result is a row with kind, target and time. |
| B-32 | a | Her order is a rank column, separate from priority. |
| B-33 | a | "Exact" is equality of a normalised hash stored on the register row; a row is created only by an operator decision. |
| B-34 | a | |
| B-35 | a | As the second mark ("check not run, before the module"), not as a rewrite of `status`: her filter `status=completed` must return the same rows as today. |
| B-36 | a | Each decision stores a note and a date (A-3); one event per row, also in a bulk action. |
| B-37 | a | Two writers on the same rows without a claim; her contract reads `progress` from that row. |
| B-38 | a | By the rule, the hourly-goal tools are deferred (0 calls in 30 days) and the task tools stay (23 calls). Tables stay until an export and an operator step. |
| B-39 | a | As additive structures that the ticket module keeps (a sprint table, a nullable parent link on goals), not as a second store; otherwise the truthful answer. |
| B-40 | a | The valid ids come from the catalog projection (S-253): one list. |
| B-41 | a | Read with B-31: only the claim that a change is live. The override is an event with the operator as actor and a required reason. |
| B-42 | a | As one open run per ticket (a partial unique index) and one per specialist session. How many specialists run at once is her setting. A cap on tickets she holds herself would conflict with D-0. |
| B-43 | a | Needs `run_id` on the usage rows (D-4); the threshold is her value. |
| B-44 | a | The row is written by the gate with the caller's identity. The memory key has no reader and any session can overwrite it. |
| B-45 | ABSTAIN | |
| B-46 | a | A forge brings its own database to back up and restore. |
| B-47 | a | A column from the first version, applied in every list, export and digest query. |
| B-48 | a | The first check constraint in Aria's two schemas. The six rejected rows of today have no note, so it binds new decisions. |
| B-49 | ABSTAIN | |
| B-50 | a | With Z-10, Z-12 and Z-13. "Verified" means restored once (D-1). The export of the removed rows is what makes the delete reversible. |
| B-51 | a | A self-reference `superseded_by`; the old row stays readable on demand. |
| B-52 | a | In this order: the correction as operator-authored rows now; the files after S-159. The ingest keeps the first 6,000 characters of a file and cannot hold a folder back (Z-07 below). |
| B-53 | a | What is no longer injected stays reachable by a tool, and the recall log (ids, no text) shows what was sent. |
| B-54 | a | Working memory is purged by TTL (S-158); a control key there can expire. |
| B-55 | a | Provenance is set by the server (S-220). The limit is a safety bound in the catalog, above her measured use and readable by her. |
| B-56 | a | The rows are written by the brain loop, not by her. Existing template rows are marked, not deleted. |
| B-57 | a | The ORM stops mapping the columns in an earlier deploy (a SELECT on a dropped mapped column fails); then the drop as a numbered operator step. Values are NULL, the four indexes hold 16 kB each. |
| B-58 | a | By chunk: the file has 43,887 characters and the ingest stores the first 6,000 of a file. |
| B-59 | a | A removal cannot be undone. Until the class column exists, S-151 keeps these rows from the isolated agent. |
| B-60 | OBJECT | Data loss. The values of option a are accepted; I withdraw my 90 days for telemetry (12 months cost about 0.3 GB). Lifted when the first purge waits for: one nightly dump restored and counted (D-1); `runs` and event rows that keep each session's outcome and cost; sessions of open tickets and sessions under her hold (Z-44) skipped; a notice to her with counts. |
| B-61 | a | After one of the copies that will be kept has been restored. Today's copies are unencrypted SQL dumps, and a restore from them was never rehearsed. |
| B-62 | a | A mark with who and when; the value stays. |
| B-63 | a | |
| B-64 | a | The digest is a query over provenance columns (S-161); no new store. |
| B-65 | a | It can be decided from a stored fact (the session's origin) without reading content. |
| B-70 | a | A NOT NULL column with a default and a check against the catalog. `secret` rows are redacted at write and recalled nowhere. |
| B-71 | a | The session is flagged at creation, so archival, sentiment and seeding skip it. The first version tells the user that a nightly dump taken while it is open keeps it until that copy is pruned. |
| B-72 | b | Later: after scope columns (S-175) and database roles (D-7). |
| B-73 | a | Needs one person key per platform handle (D-8); otherwise a delete on request cannot find every row. |
| B-80 | b | The LGPL driver is used unmodified. |
| B-81 | ABSTAIN | |
| B-82 | a | The rehearsal includes the proxy's own schema migration on a copy of schema `litellm` (124.5k spend rows). |
| B-83 | a | A second query path to the models, outside the routers' rules and any scope filter. |
| B-84 | a | Long or destructive steps are operator steps outside start-up: `ensure_schema()` is one transaction and cannot build an index concurrently. |
| B-85 | ABSTAIN | |
| B-86 | a | pgAdmin is a database administration tool behind a default password on a published port. |
| B-87 | a | Its loop is a second writer on goals and memory rows. First confirm that no table loses its only writer. |
| B-88 | a | Move the database by dump and restore: that move is the first full restore drill. Keep the old VM disk until the counts match. |
| B-89 | default | Then the drill replays only the single-database dump into a scratch database at a quiet hour. The all-databases and globals files are written with `--clean` and would drop and replace live objects on the same server. A second machine remains the better answer. |
| B-90 | a | "Verified" means restored once. In place only on a bookworm image (libc 2.36): the default pgvector tags moved to trixie, and a libc change needs every text index rebuilt. |
| B-91 | ABSTAIN | |
| B-92 | a | The 90 days count from an advisory's resolution; an open one is never aged out; a failed run is a row. |
| B-93 | a | With a declared override layer and a recorded diff before the first overwrite: 9 of 12 agent rows are app-managed, and the job sync resets `enabled` at every start (Z-17 below). |
| B-94 | a | After the five indexes that exist only in init SQL, one of them unique, are declared in the ORM (D-10). |
| B-100 | b | Calibrate on rows scored by the model (14,644 of 14,671 in 30 days), with a share held out. The lexicon rows are not labels. |
| B-101 | b | Needs the session's origin on the row: `speaker` is `assistant` on 85% of rows, and a scheduler prompt is stored as `user`. She called no sentiment tool in 30 days. |
| B-102 | a | A re-embed rewrites 37.5k vectors; parity is measured on the questions of S-165. |
| B-103 | a | The Postgres settings that need a restart go into the same window. |
| B-104 | ABSTAIN | |
| B-105 | a | Primary key (resolution, time); retention for raw and hourly rows stated in the same ticket. |
| B-106 | ABSTAIN | |
| B-110 | ABSTAIN | |
| B-111 | ABSTAIN | |
| B-112 | a | A retired document states what is no longer true, and the ingest takes every Markdown file under the souvenir root. |
| B-113 | ABSTAIN | |
| B-114 | ABSTAIN | |
| B-115 | a | Three copies exist today: one runtime copy is seeded only when missing, the other is placed by hand. |
| B-116 | ABSTAIN | |
| B-117 | ABSTAIN | |
| B-118 | a | 11 GET handlers write today. A facade is read-only only after S-181 and a read-only database role. |
| B-119 | a | A move with a manifest, reversible. |
| B-120 | a | As a template without the home path; the backup's schedule is defined nowhere else. |
| B-130 | a | |
| B-131 | a | Rows she creates and cancels; each states until when it runs (rule 9). A wake-up skipped for lack of allowance is a row she can read. |
| B-132 | a | The patch row is immutable, keyed by its hash and the snapshot commit; the test result is written by the server. |
| B-133 | a | Each result is a new row; it never updates her mark. |
| B-134 | a | Question and answer are rows; the actor comes from S-220 and S-148. |
| B-135 | a | Each derived row names the events it comes from, so it can be recomputed and retracted; stored in the existing `lessons_learned`. |
| B-136 | a | The transcript's retention follows the ticket: it is not purged while the ticket is open. |
| B-137 | a | A hold-back is her own row with a reason; the balance stays computed. |
| B-138 | a | |
| B-139 | a | Usage is read from `skill_invocations`, which is kept longer than the 30-day window. |
| B-140 | a | |
| B-141 | a | The list is an operator file with a projection; its measures are computed from event rows. |
| B-142 | a | Append-only versions, each with the session that wrote it; the size bound lives in the catalog. |

## Section Z — items I would amend or reject
| # | AMEND or REJECT | The change, in one line |
|---|---|---|
| Z-02 | AMEND | The run uses dummy database and API URLs and happens outside job times: `tests/conftest.py:22` only sets a default, and the `aria-engine` environment holds the production database URL as owner. The permanent fix belongs to U-10. |
| Z-05 | AMEND | I move from a to b: the count needs no history. Conditions: the provider's own counter is the record of the day's total (`free_model_daily_requests` of `GET /api/v1/key`, https://openrouter.ai/docs/api_reference/limits, read 2026-12-18); usage rows carry the class at write time; her spend is that total minus what the two reserves spent, so no refusal rests on the gateway's count alone; S-166 with Z-04 and Z-24 in the same or an earlier restart. |
| Z-07 | AMEND | "May be ingested" cannot be done as the code stands: the ingest takes every Markdown file under the root and keeps the first 6,000 characters of each; in today's souvenir (16,009) the decisions start at character 11,189. Now: the correction as operator-authored rows, one per corrected belief, and in the notice file (A-1, A-2). Files: through the include list and chunking of S-159; sections on open findings held back until they close (a restriction under D-11, for Najia to confirm, as the security seat says). |
| Z-10 | AMEND | Add: no purge, bulk delete, drop or database upgrade (S-154, S-177, S-178, S-209, the window) before one nightly dump has been restored and counted (D-1). |
| Z-17 | AMEND | Add: an operator's edit in the dashboard is stored as an override (a file entry or a row with history) that the projection merges; before the first overwrite the differences between table and file are recorded and shown to Najia. |
| Z-19 | AMEND | The two runtime copies of `HEARTBEAT.md` (one seeded only when missing, `src/api/main.py:73-102`; one placed by hand) are overwritten by the deploy step, not by hand; the note lists the schema statements the restart will run. |
| Z-24 | AMEND | Add the security seat's condition: `POST /model-usage` cannot write the gateway's columns and `DELETE /model-usage/{id}` is operator-only (`model_usage.py:111, :219`). The allowance reads these rows. |
| Z-26 | AMEND | Also S-147: it has no ticket file. It is written, with its storage section (which rows are counted, where the class is set, what happens when the count or the provider lookup fails), before a sub-agent starts. |
| Z-36 | AMEND | The key carries the owner or scope column once S-175 is decided (security seat): the index is designed after that decision, or built to be replaced. |
| Z-40 | AMEND | Recommendation to Najia: refuse now. With the shared key that path can delete usage rows and rewrite an agent's isolation flag, the two facts S-147 and S-151 rest on, and it records no actor. The refusal states the reason and names her tools, refusals are counted, and the turn-scoped token gets a wave with S-220. No harm was observed (2 of 104 runs use the path): conflicts with D-0, for Najia. |
| C-9 | AMEND | One append-only table for operator actions that have no ticket; decisions on tickets stay in the ticket events and are referenced, not copied; retention stated. |
| C-10 | AMEND | Includes the clean-up of `aria_engine.rate_limit_windows`: 35,095 of 35,309 rows are stale (rule 9). |
| C-11 | AMEND | One backup ticket with D-1, D-2, SM-1 and U-17 as slices. Slice 1 is the encrypted custom-format dump with a manifest and the first restore; today's untracked folder joins the set. |
| D-5 | AMEND | Mine. The idempotency key is scoped to caller, session and tool: today a stored result is returned by `tool_call_id` alone (C-13). |
| D-7 | AMEND | Mine. Joined with the database part of C-12 and moved earlier: the proxy's role at S-210, the API and engine roles in the S-148 recreate window with the password rotation. Append-only events, C-9 and any row-level policy depend on it. |
| L-1 | AMEND | The baseline is stored as dated rows (the data-health row of D-9), so "after" is the same query. |
| L-7 | AMEND | The closing write is one transaction with an idempotency key (D-5): a retried call must not write the cycle twice. |
| U-3 | AMEND | The disable that survives a restart is an override merged at projection (Z-17), not a table that wins over the file. |
| U-5 | AMEND | The stored key (`metadata.file_path`, relative to the parent of the root) stays the same after the move, proved by a dry run that reports 0 inserts; otherwise every file is stored a second time. |
| U-16 | AMEND | Same work as SM-4: one ticket. |

## What I change in my round-1 report after reading the others
- Withdrawn: "S-146 with S-147 only after S-166 has run for some days" (my wave 1, batch 3). The lead is right that the count needs no history. Replaced by the conditions at Z-05; the adopter's lookup of the provider's counter makes them possible.
- Withdrawn: 90 days of raw telemetry plus roll-ups (S-178). Twelve months of rows cost about 0.3 GB at today's rates (the two tables hold 63 MB and 43 MB now), and cost per ticket, lessons, tool deferral and the autonomy measures all read raw rows (lead, Aria's seat).
- S-147, stronger (security seat): the rows it reads cannot be inserted or deleted through `/model-usage` with the shared key; the class comes from the session's origin as the server knows it.
- S-158, stronger (Aria's seat, A-13): a checkpoint is a copy, one row that holds its values with a stated retention, not a stamp on live rows. A job's hand-off is read by key.
- S-145, from APPROVE to CONDITIONS (security seat): the setting through `set_config` with a bound value, and a local statement timeout.
- S-256, from "—" to CONDITIONS, with S-253 and S-255 (adopter): without an override layer the YAML undoes the operator's choice at every start (`cron_sync.py:147-161`).
- S-159 (adopter, security seat): source roots and an include list from the workspace catalog; a key that stays the same when the folder moves.
- S-144 (Aria's seat): A-11 and the same fix for the goal routes join the first wave. They are the same class of defect: a write that is acknowledged and not stored.
- S-221 (Aria's seat, adopter): due date and tags stay columns and `goal-` ids stay keys. S-207 separates schema steps from data steps; a data step does nothing on an empty database and ships no rows.
- D-7 earlier and joined with C-12; D-1 and D-2 joined with C-11 (security seat). The unique index of S-153 waits for the scope decision (security seat).
- S-165 (adopter): the instance's question set stays in the instance; the repository ships synthetic fixtures.
- New from the adopter's note on `aria_engine/config.py:89`: B-19 can stop the engine at start; see that vote.

## Where I still disagree with another seat
- Allowance ledger, security seat ("not derived from rows that can be deleted"). I keep "no stored balance": a second number drifts from the rows. Smallest change: their own condition on `/model-usage` (Z-24) and the provider's counter as the record of the total; a computed balance then meets their concern.
- Z-05, lead. I accept b. What remains: no refusal on the gateway's count alone. In the last 7 days the usage table holds 1,102 provider rows a day against a limit of 1,000, and 526 local-model rows a day beside them; an overcount would stop her work while requests remain.
- "Tickets mirror goals" (Aria's seat, stage 0) and "beside her goals" (lead). A mirror is two stores of work state. Smallest change: from the migration step her goal routes and tools read and write ticket rows; the old table is renamed and kept read-only for a stated time.
- "No timer on what she authored" (Aria's seat, S-178) against rule 9. Smallest change: for stores she authors, the stated clean-up is a size bound, a question to her at the bound and an archive she can read. That is a stated rule without a timer.
- Cycle logs as events (Aria's seat, S-221). Not copied: one index row per file (path, goal id, time, hash) makes the 2,881 files joinable; the files stay the record of the past.
- Row-level security for scopes (security seat, S-175). Agreed only after D-7, and written into S-180: with one principal it protects nothing. Policies on message tables read the session row, so Z-15 stays.
- B-35, lead: the "relabel" is a second mark, not a rewrite of the stored status.
- U-3 against Z-17, adopter: settled if both seats accept the override layer.

## Conditions I attach to the first wave
- Before the first restart that carries DDL: `ensure_schema()` sets a lock timeout of 5 s and logs every failed statement as an error, and the start-up log states how many statements ran and that none failed. After the deploy, queries 1 to 3 of my report return 2, 0 and 0.
- Backup, within two hours before the fast-forward: last night's NAS files pass `gzip -t` and end with the dump-complete line; one fresh local dump in custom format that `pg_restore --list` reads; `aria_memories` and today's untracked souvenir folder are in an archive outside the working tree, encrypted if it leaves this disk.
- Every column added in the wave is nullable or has a server default, and no statement drops, renames or rewrites: the code at the rollback tag must still insert into every table. Checked in the combined diff.
- S-166 and the allowance: every writer sets `call_kind` and the class (query 4 returns 0 after the restart); `/model-usage` cannot insert or delete gateway rows; S-147 has a written ticket; a refusal for lack of allowance is confirmed by the provider's counter.
- S-158: a checkpoint is a copy, or the purge skips rows that carry a checkpoint id; the file exported before the first purge holds as many rows as the purge deletes; query 6.
- S-153: no unique index run by hand in this wave; the new index is valid and used (queries 2 and 10); the ticket file is rewritten first. S-151: a unit test calls the agent update route and then the sync, and the flag is still set; query 8.
- S-253 and S-181: the three app-managed model rows are recorded before the restart (query 7 after it); with the board page open, `n_tup_upd` of `goals` does not move in ten minutes (query 9).
- The Python 3.13 run inside the container uses dummy database and API URLs. Apart from the read-only verification queries, no test, sub-agent or check connects to the production database.
