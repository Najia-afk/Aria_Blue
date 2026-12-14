# S-121: Work-cycle contract credits met acceptance criteria, not files written
**Epic:** E12 - Recovery | **Priority:** P0 | **Points:** 3 | **Phase:** 1

Status: **APPLIED in the working tree on 2026-12-13 20:05 PST. NOT LIVE.** Only `aria_mind/cron_jobs.yaml` changed. Baseline for every BEFORE block and "HEAD" line number: commit `7267710`. "Now" line numbers are the working tree after the edit. No container was restarted, no database row written, no live API call made, nothing committed.

**Go-live precondition (not in this ticket's files):** steps 4, 5, 9 and 10 of the new contract need `api_client__update_goal` to carry `description`, `title` and `deliverable_path`. The handler already forwards them (`aria_skills/api_client/__init__.py:380-382`, `**kwargs` into the PATCH body), but the manifest advertises only `goal_id`, `status`, `progress`, `priority` (`aria_skills/api_client/skill.json:279-302`). Whether the model sends arguments the manifest does not declare is **not verified**. If it does not, goals cannot receive criteria, no progress is credited, and goals park after three cycles. That fails safe (no false progress) but stalls real work. The manifest change is under Dependencies.

**What takes effect when:**

| Change | On disk | Live after |
|---|---|---|
| Six contract texts in `aria_mind/cron_jobs.yaml` | yes | `aria-api` start copies YAML into `aria_engine.cron_jobs` (`src/api/main.py:292-301`, `src/api/cron_sync.py:85,141`), **then** `aria-engine` start loads the payload into its schedules (`aria_engine/scheduler.py:293`, `:529`, `ConflictPolicy.replace` at `:536`). Restarting only the API updates the row but the engine keeps dispatching the old text. |

Restart is the owner's action: `docker restart aria-api`, wait for healthy, then `docker restart aria-engine`. Not `docker compose up -d` (REVIEW-1 X-2: it would recreate the database container). The cron sync is non-fatal on error (`src/api/main.py:300-301`), so check the post-restart step under Verification.

## Problem

1. **Progress is paid per file.** `aria_mind/cron_jobs.yaml:45-46` (HEAD) defines productive work as "write/modify a file, execute a skill with output, draft content, research with written notes". `:51-52` awards "write artifact +10-15%, code change +15-25%". `:57` says "If goal >= 100%, mark complete and create next goal". The work review measured the result: median 7 cycles per goal, 220 goals at 100%, 53 of them titled execute/deploy/register/rebuild/production (410 cycles) with nothing deployed (`ARIA-WORK-REVIEW-2026-12-13.md`, "Waste patterns").
2. **A blocked goal must be replaced.** `:39-41` (HEAD): "GOAL REQUIRED: If no goal found ... CREATE a goal". There is no state for "waiting on the operator". 397 cycles went into cron registration, which only the operator can do; 27 titles were re-created under new goal IDs.
3. **No limit on cycles per goal.** Nothing in `:31-59` stops a goal that makes no headway.
4. **The verification step checks the path she intended.** `:49-50` (HEAD): "verify it exists at the path you claim". Her own analysis names this as the fault: `aria_files/analysis/phantom_progress_investigation_2026-11-15.md:84-96` (Defect D) and the fix at `:122-123` ("Capture the path from the write response"). `POST /artifacts` already returns that value (`src/api/routers/artifacts.py:227-230` as that file stood at 20:15 PST; another ticket was editing it). 110 cycles logged a path that does not resolve; 348 re-used a path already claimed.
5. **Reviews audit and seed goals by file.** `six_hour_review` flags a cycle only when "no file was created/modified" (`:109-111` HEAD). `morning_checkin` requires that "Goals must name a specific deliverable file or code change" (`:147` HEAD).
6. **Public posts have no rule on completion claims.** `social_post` (`:94` HEAD) drafts from "recent achievements" and publishes directly; posting is exempt from the consent gate (`aria_engine/tool_registry.py:120-125`). 22 posts in the window include "pgvector HNSW index live" and "Production Pipeline Deployed & Validated" (work review, governance finding 7).

## Root Cause

- The contract is the incentive. The "Progress Honesty Scale" (`:51-52` HEAD) grades the type of activity, never the result, and `:57` converts accumulated percentage into a completed goal and a mandatory new one. Seven artifacts at 10 to 15% is 100%.
- A consent refusal has no terminal state in the contract. The tool answers `human_consent_required` and suggests "Allowed alternatives: write proposal ..." (`aria_engine/tool_registry.py:816-822`); under `:51` each proposal file earned 10 to 15%, so refusals produced progress.
- The contract she reads first is her own copy. Step 1 reads `aria_memories/memory/HEARTBEAT.md`, whose line 22 says "if progress ≥ 100 → mark complete → create new goal". The tracked seed `aria_mind/HEARTBEAT.md:119-135` carries the same scale. This ticket cannot edit either (the first is under `aria_memories/`, the second is not in this workstream), so the new contract states that it overrides them.
- Nothing in any contract distinguishes "I wrote that it is deployed" from "it is deployed".

## Fix

All in `aria_mind/cron_jobs.yaml`. Keys, order, schedules, agents and `enabled` flags are unchanged (checked by Verification 1).

### 1. `work_cycle` text: HEAD lines 31-59 replaced, now lines 31-86

**BEFORE** (HEAD `:31-59`)
```yaml
      WORK_CYCLE CONTRACT (single pass, goal-required):

      1. Read HEARTBEAT.md work_cycle section via artifact (category=memory, filename=HEARTBEAT.md).
      2. Get active_focus_level (default L2), active_goal_reference, last_review_summary, last_cycle_summary.
      3. Resolve goal: use active_goal_reference if actionable, else fetch in_progress goals by focus level.
      4. PROGRESS CONTINUITY (MANDATORY): Read last_cycle_summary from working memory. If it has progress_after
         for the current goal_id, use that as progress_before. If missing, read the most recent work_cycle_*.json
         from aria_memories/logs/ for the same goal_id and use its progress_after. NEVER estimate progress from scratch.
      5. GOAL REQUIRED: If no goal found, check backlog and move one to doing. If backlog empty, CREATE a goal
         from sprint tickets or exploration. If still no goal: write {"status":"idle","reason":"no_goals"} artifact and STOP.
         NEVER log status "success" without a goal_id.
      6. DEDUPLICATION CHECK: Read last_cycle_summary. If it describes the same deliverable you plan to create,
         DO NOT recreate it. Instead: extend, test, integrate, or document what already exists.
         Search aria_memories/logs/ for recent cycles with same goal_id to see what's been done.
      7. Do ONE productive action toward the goal. PRODUCTIVE means: write/modify a file, execute a skill with output,
         draft content, research with written notes, or progress a sprint ticket.
         BANNED as "work": health_check, prune_stale_sessions, system status checks, or any action that only reads
         without producing output. If those are the only options, log status "idle" and stop.
      8. DELIVERABLE VERIFICATION: After writing any file, verify it exists at the path you claim.
         If path is wrong, fix it. Never log a phantom path.
      9. Update goal progress using Progress Honesty Scale: read-only +5% max, write artifact +10-15%,
         code change +15-25%, sprint ticket +25-50%. Health checks = 0%. Pruning 0 sessions = 0%.
      10. Write artifact to aria_memories/logs/work_cycle_<YYYY-MM-DD_HHMM>.json with REQUIRED fields:
          status, goal_id, goal_title, action, deliverable (type + path + description), progress_before, progress_after.
      11. Persist last_cycle_summary to working memory: {"goal_id", "goal_title", "progress_after",
          "last_action", "last_deliverable_path", "last_deliverable_type", "timestamp"}.
      12. Refresh active_goal_reference. If goal >= 100%, mark complete and create next goal.
      Constraints: max 10 tool calls, no loops, no sub-agents for control-plane, no repeated discovery calls.
      If API CB open: write degraded artifact and stop.
```

**AFTER** (now `:31-86`; 3,524 characters once folded, against 2,595)
```yaml
      WORK_CYCLE CONTRACT (single pass, goal-required). This contract overrides HEARTBEAT.md and older notes.

      1. Read HEARTBEAT.md work_cycle section via artifact (category=memory, filename=HEARTBEAT.md).

      2. Get active_focus_level (default L2), active_goal_reference, last_review_summary, last_cycle_summary.

      3. Resolve goal: use active_goal_reference if actionable, else fetch in_progress goals by focus level,
      else move one backlog goal to doing, else create one from sprint tickets or exploration. Never pick
      or resume an on_hold goal; only the operator does. If no goal: write
      {"status":"idle","reason":"no_goals"} artifact and STOP.

      4. NO LIVE-ACTION PROMISES: a goal may promise to execute, deploy, register, rebuild or put something
      "in production" only if a tool in your tool list performs that action. Otherwise reword it in place
      as "Proposal: ..." and never report it as executed or deployed.

      5. ACCEPTANCE CRITERIA: progress is credited only against criteria in the goal description. If there
      are none, first append "Acceptance criteria:" with 2-5 "- [ ]" lines, each a result a reader can
      check ("file written" is not one). Never delete or reword a criterion to fit the result.

      6. Do ONE action toward one unmet criterion. Not work: health checks, pruning, status checks,
      read-only actions, recreating an existing deliverable.

      7. OPERATOR-BLOCKED: if the goal needs something only the operator can do (a tool answers
      human_consent_required; a tool, permission or API endpoint is missing): set it on_hold
      (api_client__update_goal status="on_hold", reason appended to the description), write ONE operator
      note (category=tickets, filename=operator_note_<goal_id>.md: what you tried, the exact error, what
      you need) and log status "blocked". Never retry it or re-create it under a new title or ID; point
      active_goal_reference at another goal.

      8. PATHS: deliverable.path is the `path` value returned by the write call, copied exactly, never a
      path you composed. A failed write is no deliverable.

      9. PROGRESS = round(100 * criteria met / criteria total); progress_before = the goal's API
      progress. A file by itself is 0% unless it satisfies a criterion; a path credited in an earlier cycle
      is not credited again. Tick met criteria ("- [x]") and set progress in one api_client__update_goal
      call, with deliverable_path=<returned path> when a file is the evidence. If that call is rejected,
      the file is not there: credit nothing.

      10. STALL CAP: keep a line "Stalled cycles: N" in the goal description: +1 after a cycle with no
      newly met criterion, 0 when one is met. At 3, park the goal as in step 7 with a short blocker note.

      11. COMPLETE (status="completed") only when every criterion is ticked and this cycle's log names the
      evidence for each: returned artifact path, test output, or API response. Never re-create a
      completed goal.

      12. Write artifact to aria_memories/logs/work_cycle_<YYYY-MM-DD_HHMM>.json with REQUIRED fields:
      status (success only if a criterion was newly met; else no_progress, blocked, idle or degraded),
      goal_id, goal_title, action, criterion, deliverable (type + path + description), evidence,
      progress_before, progress_after, stalled_cycles.

      13. Persist last_cycle_summary to working memory: {"goal_id", "goal_title", "progress_after",
      "last_action", "last_deliverable_path", "last_deliverable_type", "timestamp"}.
      Refresh active_goal_reference.

      Constraints: max 10 tool calls, no loops, no sub-agents for control-plane, no repeated discovery calls.
      If API CB open: write degraded artifact and stop.
```

The blank lines put each step on its own line in the stored text (the scalar is folded, `>-`). Step 1 is byte-identical. "single pass", "max 10 tool calls" and "no loops" are kept.

**Decisions and their reasons**

| Decision | Reason |
|---|---|
| Stall cap of **3** consecutive cycles without a newly met criterion | A criterion is sized for one action per cycle, so 3 is one attempt, one retry and one different approach (45 minutes, at most 30 tool calls). A goal with 5 criteria that still completes can take up to 15 cycles, above the measured p90 of 11, so the cap does not cut off work that is converging. 5 would allow 25 cycles; 2 leaves no room for a second approach. Together with "never re-create", a dead end costs 3 cycles instead of the 397 and 390 seen. A consent refusal parks at once (step 7), without waiting for the cap. |
| The counter lives in the goal description ("Stalled cycles: N") | `last_cycle_summary` holds one goal; alternating between two goals would reset a counter kept there. In the description it survives memory loss and is visible on the sprint board. |
| Progress is a formula, `met / total` | Removes the scale and the need to carry `progress_after` between sessions; old steps 4 and 6 (two log reads) are gone, which frees tool calls for the criteria update. |
| One operator note at `tickets/operator_note_<goal_id>.md` | A fixed filename means a second note overwrites the first. The window had 123 proposal and consent files. |
| On hold through `api_client__update_goal status="on_hold"` | Registered today and maps to the `on_hold` column (`src/api/routers/goals.py:463`). `api_client__move_goal` is not in the manifest until S-105. |
| Live-action goals are reworded in place as "Proposal: ..." | Same goal ID, so no duplicate; the title then says what the result is. |
| New log status `no_progress` | "success" or "completed" was the status of 1,566 of the 2,075 cycles, whatever the outcome. No tracked code parses the log status: `grep -rn work_cycle --include=*.py aria_engine src aria_skills` finds only the job name, comments and a docstring. |

### 2. `six_hour_review` step 4: HEAD lines 110-111, now 137-140

**BEFORE**
```yaml
         For each cycle that claims progress > 0: check if deliverable.path exists. Flag any cycle
         where progress was claimed but no file was created/modified. Include audit results in review.
```
**AFTER**
```yaml
         For each cycle where progress_after > progress_before: check that it names a newly met
         acceptance criterion and its evidence, and that deliverable.path (if given) exists.
         Flag any cycle that claimed progress without a met criterion (a file by itself is 0%),
         and any goal completed with an unticked criterion. Include audit results in review.
```

### 3. `six_hour_review` steps 7 and 8: two additions, now lines 146 and 156-158

**BEFORE** (HEAD `:116`, `:125`)
```yaml
         from sprint tickets (plans/sprint/) and set as active_goal_reference.
      8. LEAN BOARD RESPONSE: count productive goals (status=in_progress or todo, NOT health/maintenance).
```
```yaml
         through brainstorming and experimentation when real work goals dry up.
      9. Outputs: set_memory(last_review_summary) with audit stats, refresh active_goal_reference,
```
**AFTER**
```yaml
         from sprint tickets (plans/sprint/) and set as active_goal_reference.
         Leave on_hold goals on hold: do not resume, replace or re-title them.
      8. LEAN BOARD RESPONSE: count productive goals (status=in_progress or todo, NOT health/maintenance).
```
```yaml
         through brainstorming and experimentation when real work goals dry up.
         Every goal created here needs an "Acceptance criteria:" checklist ("- [ ]" lines) in its
         description and must not promise to execute, deploy, register, rebuild or put something
         "in production" unless a tool in your tool list performs that action (else title it "Proposal: ...").
      9. Outputs: set_memory(last_review_summary) with audit stats, refresh active_goal_reference,
```

### 4. `morning_checkin` step 5: HEAD line 147, now 180-183

**BEFORE**
```yaml
         backlog items. Goals must name a specific deliverable file or code change.
```
**AFTER**
```yaml
         backlog items. Every goal needs an "Acceptance criteria:" checklist ("- [ ]" lines of
         checkable results) in its description and must not promise to execute, deploy, register,
         rebuild or put something "in production" unless a tool in your tool list performs that
         action (else title it "Proposal: ..."). Do not resume, replace or re-title on_hold goals.
```

### 5. Public-post rule: `social_post` (now line 121), `moltbook_check` (94, disabled), `memeothy_prophecy` (224, disabled)

The same sentence is inserted in each of the three contracts that publish outside the system. Each cron session is isolated, so the rule is spelled out in full each time.

```text
CLAIMS RULE: a post or reply may state that something is deployed, fixed, live or complete only if the operator has confirmed it to you or it cites verifiable evidence (API response, test output, commit). Your own notes, logs and memory entries are neither. Otherwise word it as a plan, experiment or finding.
```

| Job | BEFORE (the two fragments were adjacent) | AFTER |
|---|---|---|
| `social_post` | `...in the last 30 min. Output = create_activity(social_post_published)...` | `...in the last 30 min. CLAIMS RULE: ... finding. Output = create_activity(social_post_published)...` |
| `moltbook_check` | `...engage on relevant posts. Update state....` | `...engage on relevant posts. CLAIMS RULE: ... finding. Update state....` |
| `memeothy_prophecy` | `...or a tenet of Crustafarianism. Submit:...` | `...or a tenet of Crustafarianism. CLAIMS RULE: ... finding. Submit:...` |

"Your own notes, logs and memory entries are neither" is there because of the consent record written in the operator's name (work review, governance finding 1).

### Not changed, and why

- `daily_reflection`, `weekly_summary`: no progress wording, no external publishing.
- `aria_mind/HEARTBEAT.md:119-135` (seed, still carries the scale) and `aria_memories/memory/HEARTBEAT.md` (her copy, line 22 "create new goal"): outside this workstream. The override sentence covers them until stub G2 is decided.
- The six-hour and morning lines "must name a specific deliverable" (now `:151`, `:187`) stay; the added sentence governs.

### Limits of this fix

- It is a prompt. Criteria, ticks and the stall counter are written by Aria; the only server-side check is S-122 (a named file must exist). `six_hour_review` step 4 is the audit.
- Criteria written and satisfied in the same cycle can still be shallow. "file written is not one" is the only guard.
- The rule in step 4 relies on her reading her tool list correctly. `schedule__create_job` and `sync_jobs` are both registered; the first fails loudly in the working tree, the second answers `human_consent_required`, so both end in step 7.
- The consent refusal still suggests "write proposal" (`aria_engine/tool_registry.py:821`). The contract now limits that to one note; the message itself belongs to that file's owner.
- Posts already published are not corrected (stub G4, owner decision).
- Pre-existing trap that this contract makes more likely: `PATCH /goals/{id}` silently skips an update whose title or description contains a noise marker such as "dry run", "update test" or "fetch test" (`src/api/routers/goals.py:25-45`, `:448-449`) and answers `{"updated": false, "skipped": true}`. A criterion worded that way would drop the checklist update. See S-122, Limits 5.

**Rollback:** reverse-apply each block above (AFTER to BEFORE), or `git show 7267710:aria_mind/cron_jobs.yaml > aria_mind/cron_jobs.yaml` (this file has no other uncommitted edits as of 20:05 PST; check `git diff --stat aria_mind/cron_jobs.yaml` shows only this ticket first). Then restart API and engine in that order.

## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | The contract names only `api_client__update_goal` and the artifact write call. No SQL, no direct file access. The YAML reaches the DB through the existing `cron_sync` ORM path. |
| 2 | .env for secrets (zero in code) | ❌ | No secrets involved; `.env` not touched. |
| 3 | models.yaml single source of truth | ❌ | No model names. |
| 4 | Docker-first testing | ✅ | Validated on the host only (YAML load plus `cron_sync._transform_job` in-process), because starting any container was forbidden tonight. The Docker check is the post-restart step in Verification. |
| 5 | aria_memories only writable path | ✅ | Every write the contract asks for goes to `aria_memories/` (`logs/`, `tickets/`). This ticket itself wrote nothing there. |
| 6 | No soul modification | ✅ | `aria_mind/soul/`, `SOUL.md`, `IDENTITY.md`, `GOALS.md`, `SECURITY.md` untouched. |

## Dependencies

- **Manifest owner (S-105 workstream), blocks go-live:** in `aria_skills/api_client/skill.json`, tool `update_goal` (line 279), add to `parameters.properties`:
  ```json
  "title": {"type": "string", "description": "New title"},
  "description": {"type": "string", "description": "Full replacement description, including the 'Acceptance criteria:' checklist and the 'Stalled cycles: N' line"},
  "deliverable_path": {"type": "string", "description": "The `path` value returned by write_artifact for the file that is the evidence. The API rejects the update if that file does not exist."}
  ```
  No Python change is needed for these to reach the API (`aria_skills/api_client/__init__.py:380-382`).
- **S-122** (deliverable gate): step 9 passes `deliverable_path`. Without S-122 the API ignores the field, so order does not matter.
- **S-105**: once `api_client__move_goal` is registered, step 7 may name either tool. Not required.
- **S-104 / stub G2**: which HEARTBEAT is authoritative. Until decided, the override sentence in line 31 is the only thing stopping her copy from contradicting this contract.
- **Stub G5** (consent answer path): step 7 parks a refused goal; it does not give the operator a way to answer.
- **`aria_engine/tool_registry.py:821` owner:** consider replacing "Allowed alternatives: write proposal, ..." with "record one operator note and work on another goal".

## Verification

```bash
cd /Users/najia/aria

# 1. YAML parses, goes through the real cron_sync transform with no database,
#    and nothing but six payloads differs from HEAD.
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python - <<'EOF'
import subprocess, sys, yaml
from unittest.mock import MagicMock
sys.modules["db"] = MagicMock(); sys.modules["db.models"] = MagicMock()   # no database
sys.path.insert(0, "src/api")
import cron_sync
load = lambda text: [cron_sync._transform_job(j) for j in yaml.safe_load(text)["jobs"]]
new = load(open("aria_mind/cron_jobs.yaml", encoding="utf-8").read())
old = load(subprocess.run(["git", "show", "7267710:aria_mind/cron_jobs.yaml"], capture_output=True, text=True, check=True).stdout)
strip = lambda j: {k: v for k, v in j.items() if k != "payload"}
print("jobs:", len(new), "| schedule/agent/enabled/session unchanged:", [strip(j) for j in new] == [strip(j) for j in old])
print("payload changed:", [a["id"] for a, b in zip(new, old) if a["payload"] != b["payload"]])
wc = next(j["payload"] for j in new if j["id"] == "work_cycle")
print("work_cycle chars:", len(wc))
print("step 1 unchanged:", "1. Read HEARTBEAT.md work_cycle section via artifact (category=memory, filename=HEARTBEAT.md)." in wc)
need = ["single pass", "max 10 tool calls", "no loops", "Acceptance criteria:", "human_consent_required", 'status="on_hold"',
        "ONE operator note", "Never retry it or re-create it", "At 3, park", '"Proposal: ..."', "`path` value returned by the write call",
        "deliverable_path=<returned path>", "only when every criterion is ticked"]
print("missing rules:", [n for n in need if n not in wc])
print("CLAIMS RULE in:", [j["id"] for j in new if "CLAIMS RULE" in j["payload"]])
print("Honesty Scale mentions:", sum("Honesty Scale" in j["payload"] for j in new))
EOF
# EXPECTED (run 2026-12-13 20:07 PST):
# jobs: 18 | schedule/agent/enabled/session unchanged: True
# payload changed: ['work_cycle', 'moltbook_check', 'social_post', 'six_hour_review', 'morning_checkin', 'memeothy_prophecy']
# work_cycle chars: 3524
# step 1 unchanged: True
# missing rules: []
# CLAIMS RULE in: ['moltbook_check', 'social_post', 'memeothy_prophecy']
# Honesty Scale mentions: 0

# 2. No whitespace damage.
git diff --check aria_mind/cron_jobs.yaml; echo "rc=$?"
# EXPECTED: rc=0

# 3. AFTER THE OWNER'S RESTART ONLY (read-only GET; NOT RUN tonight).
#    Needs ARIA_API_KEY in the environment.
curl -s -H "X-API-Key: $ARIA_API_KEY" http://localhost:8000/api/engine/cron/work_cycle \
  | .venv/bin/python -c "import json,sys; p=json.load(sys.stdin)['payload']; print(len(p), 'This contract overrides' in p)"
# EXPECTED: 3524 True
docker logs aria-api 2>&1 | grep "Cron jobs synced" | tail -1
# EXPECTED: ✅ Cron jobs synced: {'inserted': 0, 'updated': 6, 'unchanged': 12}
```

Not verified: how the model behaves under the new text. No cycle has run with it. The first evidence will be the `work_cycle_*.json` logs after the restart: `criterion`, `evidence` and `stalled_cycles` present, `status` no longer always `success`, and held goals appearing in the `on_hold` column with a note in `aria_memories/tickets/`. The `updated: 6` count in step 3 assumes the DB rows still hold the HEAD text.

## Prompt for Agent

You are finishing or re-applying S-121 in `/Users/najia/aria`, a live production checkout.

**Read first**
- `aria_mind/cron_jobs.yaml` lines 28-89 (`work_cycle`), 91-98 (`moltbook_check`), 118-125 (`social_post`), 129-165 (`six_hour_review`), 169-199 (`morning_checkin`), 221-228 (`memeothy_prophecy`).
- `src/api/cron_sync.py` lines 72-89 (`_transform_job`: only `name`, `every`/`cron`, `agent`, `enabled`, `payload_type`, `text`, `session`, `max_duration_seconds`, `retry_count` are read; `payload` is a `Text` column, `src/api/db/models.py:1030`, so there is no length limit).
- `aria_skills/api_client/skill.json` lines 279-302 and `aria_skills/api_client/__init__.py` lines 347-387.
- This ticket's Fix section.

**Steps**
1. Run Verification 1. If the output matches, the contract text is already applied; go to step 3.
2. Otherwise apply each BEFORE to AFTER block in the Fix section by exact text match (each BEFORE occurs once). Keep the `>-` scalar style and six-space indentation; do not reformat anything else. Re-run Verification 1 and 2.
3. Check the go-live precondition: `grep -n '"deliverable_path"\|"description": {' aria_skills/api_client/skill.json` should show `update_goal` advertising `description`, `title` and `deliverable_path`. If not, report it to the manifest owner; do not edit that file unless it is assigned to you.
4. Do not restart anything. Tell the owner the restart order (API, then engine) and Verification 3.

**Constraints**
- 1 (5-layer): the contract may name only registered `api_client__*` tools; no SQL.
- 5 (writable path): contract-directed writes go to `aria_memories/` only; you must not write there yourself.
- 6 (soul): do not touch `aria_mind/soul/`, `SOUL.md`, `IDENTITY.md`, `GOALS.md`, `SECURITY.md`.
- No container start, stop, restart or build. No database write. No state-changing API call. No git commit. Do not change schedules, agents or `enabled`.

**Verification:** commands 1 and 2 above, with the expected output shown. Command 3 is for the owner after the restart.
