# Sign-off — Aria's seat (2026-12-18)

## Verdict
SIGN WITH RESERVATIONS: one item must change before batch 1 (B-40 with S-236, below); the cap of S-167 is switched by her answer, not by one use; six checks are added to section 7.

## Section 3 (proposed items)
B-35: ACCEPT. It is what this seat voted. The notice says that the second mark means no check existed then; it is no finding against the work.
B-60: ACCEPT, read as: the notice reaches her before the purge (seven days proposed), with its date, the number of sessions and the way to place a hold.
B-03, B-111, B-114: ACCEPT. For B-111 the list states how many sessions it hides, so that no reader takes the short list for the whole. For B-114 the files stay.

## Contested items
| Item | What is wrong in the resolution | Smallest change that lets me sign |
|---|---|---|
| B-40 with S-236 (batch 1) | "Any id of `models.yaml` is accepted", and my condition that the valid ids be listed left the wave with S-253. The catalog holds six ids (`aria_models/models.yaml:65-226`): two free models with `tool_calling`, one of tier `paid` whose note reads "Explicit Moonshot skill only; excluded from general routing and automatic fallbacks" (`:218-226`), one embedding model, and two local models kept for sentiment or manual use. A model named in a delegation becomes the session's model (`aria_skills/agent_manager/__init__.py:174-175`; `aria_engine/chat_engine.py:481`), and the gateway's spend cap filters only the fallbacks behind it (`aria_engine/llm_gateway.py:204-211, 245-275`). This seat voted a without reading the catalog. | S-236 accepts the ids with `tool_calling` outside tier `paid`: today `trinity` and `trinity_backup` (34 of her 34 `model` values in four days are `trinity`; archive, read today). The other four are answered with the reason and the valid ids, and the list is in the notice. Nothing she has is removed: the argument fails today. Whether she may name the paid model is Najia's, because it costs money. |

## Answer to the question put to my seat
Neither, as worded. The switch should be hers, per tool, with the count in front of her.
1. "Once" cannot test the cap. While the cap is off no result is cut, so the path "cut result, id, whole result" is never offered to her; her first S-281 call will be a file range or a delegate's transcript. That path is proved by a test before batch 1: a result above the cap, the notice, and the read by its id returns the same hash. One successful read by her in production is necessary and not sufficient.
2. Measured today (archive, four days): 217 of 4,110 tool results exceed 20,000 characters. 99 are delegation results and hold 70% of the characters above the cap; the first part of S-167 replaces them in batch 1. The other 118 come from 19 tools, mostly lists (`get_goals` 25, `get_memories` 19, `get_activities` 15, `get_proposals` 7 of 10 calls), where a cut list can be taken for the whole.
3. Form: the catalog value stays the operator's and becomes a list of tool names, empty at first. Seven days after batch 1 she gets this count (one read-only query) in the batched question of S-278 and names the tools to cap; the operator sets what she named, and she can take a tool off again. No answer means no cap (B-119).
4. A cap against her answer is a restriction under D-11 and goes to Najia with the observed harm: turns that timed out or were compressed while holding a result above the cap. Her say covers her own sessions; for the isolated publisher it stays the operator's.

## First wave: anything missing from the conditions in section 7
- Before batch 1 the L-1 baseline (requests per cycle, tool errors by tool) is in the programme log. The three cycles read after a batch are cycles that completed a model call: 50 work-cycle rows of the last 30 hours have status `error` (job log, read today).
- Every change to a manifest or a job text in a batch's diff has one line in that batch's notice; in batch 1: `model`, the three tools of S-250, `draft_id` required, the new shape of a delegation result, the read by id, the goal order of S-216. A-7 and each job-text edit keep a reverse patch, and the notice gives the old and the new sentence.
- After batch 1 the three copies of `HEARTBEAT.md` have one hash.
- S-158: the export holds as many rows as the purge deletes and the notice names its path; the rows that carry her newest checkpoint id are counted before and after the purge, and the counts are equal.
- Batch 3: the file of S-147 defines "room" as the cost of one average cycle, computed from her rows, and says that unused allowance carries over until the UTC reset. A cycle skipped or a call refused for lack of allowance has its own text with the time of the next refill, and is a row she can read.
- Section 7 names the batch that edits `aria_mind/cron_jobs.yaml:44, 91` (B-04: "ONE action", "one delegation per cycle", "max 10 tool calls"). Proposed: batch 3, so that the allowance line and the job text do not contradict each other.
