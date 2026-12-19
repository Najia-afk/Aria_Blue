# Sign-off — Data architecture (2026-12-18)

## Verdict
SIGN WITH RESERVATIONS: my votes, my objection and every settlement that concerns my seat are stated correctly; the three changes below are wording or timing that the lead can apply, and none needs Najia.

## Section 3 (proposed items)
B-35: ACCEPT. The test is "the count of `status = 'completed'` is equal before and after the step", not a fixed 828: the count was 831 at about 17:50 UTC today, because she closes goals every day.
B-60: ACCEPT. My four conditions are in the text and the first purge is Najia's decision, so the objection is lifted. The only exception is the purge answered below.
B-03, B-111, B-114: ACCEPT, as my vote. None of them stores, moves or deletes a row (B-111 is a filter on a list), and each is undone by one line.

## Contested items
| Item | What is wrong in the resolution | Smallest change that lets me sign |
|---|---|---|
| Section 7, condition 1 | My condition said "within two hours before the fast-forward" and "encrypted if it leaves this disk". "Before any edit" gives one dump for four restarts, and batches 2 and 3 carry the schema changes and the purge. | The custom-format dump is taken again within two hours before the fast-forward of batch 2 and of batch 3. The archive of `aria_memories/` and of today's folder stays on this disk, or is encrypted before it leaves it. |
| DA-7 (section 4) | "Roles are created by the schema steps": at API start those steps run under the role the API connects with, which would then need the right to create roles. | Roles are created by the database bootstrap that runs as the cluster owner (the init script on an empty database, one operator step on this host). `ensure_schema()` never creates or alters a role. |
| DA-5 (section 4) | "which also closes C-13": DA-5 carries one of the four parts of C-13, the result cache. | "which carries the result-cache part of C-13". The other three parts stay open under C-13. |

## Answer to the question put to my seat
Yes. For this purge, and for this table only, the export is enough. I read the rewritten ticket and the live data at about 17:50 UTC:
- The export is a complete copy: each line is `Base.to_dict()` of the row, all 12 columns. The delete takes only the ids it has just written, and without a file nothing is deleted (a test covers it).
- 205 of 346 rows qualify now, and the values of the whole table are 146 kB. None of the 135 rows of her newest checkpoint is among them, and that checkpoint is copied to a snapshot row first.
- The way back is a re-insert of lines from a file in her workspace, which the nightly archive carries. It does not depend on a full restore, which is what DA-1 will prove. Every later hourly run exports in the same way.
- Checks after the first run, one hour after the API start: the number in the log line equals the lines of the file, every line parses with 13 keys, and `to_delete` is 0. No other purge borrows this exception; Z-10 stands for the rest.

## First wave: anything missing from the conditions in section 7
1. Deploy: no dump is running at a restart that carries schema statements, batch 3 included (a table for S-146, a column for S-147). A dump holds a lock on every table until it ends, and under the 5 s limit of S-282 the column steps then fail. Check: `SELECT count(*) FROM pg_stat_activity WHERE application_name LIKE 'pg_dump%'` returns 0.
2. Diff: no constraint (CHECK, UNIQUE, NOT NULL, foreign key) is added to an existing table; "required on reject" (A-3, B-48) is enforced in the route. Six rejected rows have no note, the code at the rollback tag rejects without one, and a failed unique index prints a key value in the error text that `/health/db` shows without a login. S-250 ships its answer form in batch 1, because a sprint table or a parent link is a schema change. No path under `aria_memories/` changes (19 are tracked).
3. Tickets: S-146's file is rewritten for Z-22 and uses the one quota table that S-147's storage section names (S-282 calls it `quota_state`, S-146's file `quota_cooldown_state`); the last limit the provider reported (Z-27) is stored there. S-167's file defines `agent_manager__read_delegate_transcript`, which S-281's file leaves to it, and the tool ships in batch 1. S-166's file drops "rows 90 days" (withdrawn; B-60).
4. One API process during the wave (1 today; the compose default is 1). S-158's file assumes two and says "the second finds nothing". Started together, both would write the same rows into one export file, and the second `ensure_schema()` can report the first one's new table as a failed step. Smallest change: `pg_try_advisory_xact_lock` at the top of the purge.
5. Allowance: each refusal for lack of allowance is a usage row (`not_sent`) whose text holds the provider's `used` and `limit` as read and the time of the read, so that condition 5 can be checked by a query.
6. The ten queries by batch: 3 and 8 after batch 1; 1, 2, 4, 5, 6, 9 and 10 after batch 2; 3 after batch 3. Query 7 now expects 3 and 2 unchanged (S-253 left). The baseline of query 5 is read at the restart (26,681 now). Query 9 is read in a window with no job running. Baselines at about 17:50 UTC: 0 failed schema steps at the last start (2026-12-14), 17 enabled jobs, 1 isolated agent, 0 invalid indexes, 0 semantic rows from today's folder.
