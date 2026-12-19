# S-285: `HEARTBEAT.md` states the consent gate on scheduling as the code applies it
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 1 | **Phase:** 1 (deploy batch 1, no schema change, no restart of its own)
**Status:** Implemented in clone `b1-e`, branch `s12/b1-e`, commits `21d92dc`, `c13896f` and `5575f14` on top of S-151 (`1a981cd`), 2026-12-18. Not deployed: she reads the page from her workspace, so the change reaches her only through the deploy step (Fix 4).

## What this changes for Aria
- The page she reads at the start of every work cycle and review (`HEARTBEAT.md`, through `api_client__read_artifact`) stops listing "scheduling changes" among what she does and then logs. Under the tier table, three lines say what the code does with the job schedule (cron jobs). No consent needed: reading it (`api_client__get_jobs`, `api_client__get_schedule`) and requesting a new or changed job with a proposal (`api_client__propose_improvement`). Consent required: changing it; the consent gate holds `api_client__sync_jobs`, the call returns `human_consent_required`, is queued for the operator in `pending_consent_actions`, and only the operator can perform it; no tool creates, updates, enables, disables or deletes a job.
- Nothing she can do changes. The same calls succeed and the same call is held as since 2026-12-13: no tool, argument, answer, gate or job text is touched. The page now agrees with what the gate answers her, with the `schedule` manifest, `SKILLS.md:97` and `TOOLS.md` Rule 3. It is 534 characters longer (12,996 to 13,530) and she receives it whole.
- She sees the new text only after the lead's deploy step (Fix 4): the copy she reads lies in her workspace and no restart refreshes it.
- The notice of the batch (S-277) carries the old and the new sentences and one line on what she can do when a scheduling change is held (Fix 5).
- No restriction is added and none is removed (Decision 0). The December gates stay as they are; the wording adds none.

Baseline: branch `s12/b1-e` at `1a981cd` = tag `pre-s12-programme` (`a5456c1`) plus S-151. The two files this ticket edits are identical to the tag. `aria_engine/tool_registry.py` is 35 lines longer on the branch (S-151): the numbers below are the tag's; add 35 on the branch. Decided by the council: `RESOLUTION.md` section 5 (A-7), section 4 (Z-19), section 9 condition 7; B-44 for the queue.

## Problem
1. **The page calls a consent-gated action "act, then log".** `aria_mind/HEARTBEAT.md:229-239`, "Decision Boundary (Autonomy Tiers)", opens with "Three tiers define what I can do without asking". Row `:236`: MEDIUM (act → log → review), "Execute, log activity, surface in next review", examples "Goal creation/updates, skill invocations, artifact writes, scheduling changes".
2. **The code holds a schedule change behind the operator's consent.**
   - The gate is in `ToolRegistry.execute` (`aria_engine/tool_registry.py:835-858`). In mode `enforced` (the default, `:93`; no compose `environment:` block passes `ARIA_CONSENT_MODE` and the compose file has no `env_file`) a call that `_is_high_impact` (`:99-162`) classifies as high-impact is not executed.
   - The exact list, matched on the lower-cased tool name. Never held: the prefixes `working_memory__`, `sandbox__`, `pytest_runner__` and the names `api_client__set_memory`, `api_client__get_memory`, `api_client__create_thought`, `api_client__create_activity`, `api_client__propose_improvement` (`:104-117`); `social__`, `moltbook__`, `telegram__`, `x__` unless the name holds a destructive token (`:124-127`). Held: `database__execute` (`:131`); a name containing `delete`, `remove`, `drop`, `truncate`, `wipe`, `purge`, `destroy`, `reset` or `cleanup` (`:135-147`, reason `destructive_operation`); a name containing `set_config`, `update_config`, `apply_config`, `sync_jobs`, `create_task`, `update_job` or `remove_job` (`:150-160`, reason `config_or_scope_change`).
   - What it answers (`:845-853`, `error_type="ConsentRequired"`): `{"error": "human_consent_required", "reason": "config_or_scope_change", "message": "High-impact action blocked: only the human operator can perform it, and no argument or memory entry grants consent. It has been queued for the operator; do not retry it. Allowed alternatives: write proposal, run sandbox tests, write memory, or produce a draft plan."}`. Before answering it appends `{timestamp, tool, reason, arguments, status: "pending_human_consent"}` to the memory key `pending_consent_actions`, keeping the last 50 (`:174-243`; file fallback `:247-255`). Consent cannot come from an argument (`:838`).
   - Of the 315 registered tools the gate holds 13 today (registry built from the manifests, as the drift test builds it). The tools of the job schedule:

   | Tool, as registered | What it does | Gate |
   |---|---|---|
   | `api_client__get_jobs` | `GET /jobs` (`/jobs/live` with `live`): the job list (`aria_skills/api_client/__init__.py:1014-1022`, `src/api/routers/operations.py:693-706`) | not held |
   | `api_client__get_schedule` | `GET /schedule`: scheduler status (`__init__.py:998-1004`, `operations.py:586-608`) | not held |
   | `schedule__list_jobs`, `schedule__get_due_jobs` | read `GET /schedule` (`aria_skills/schedule/__init__.py:125-152`, `:202-230`); `aria_mind/SKILLS.md:97` names `api_client__get_jobs` as the authoritative list | not held |
   | `api_client__trigger_schedule_tick` | `POST /schedule/tick`: refreshes one status row, changes no job (`operations.py:611-656`) | not held |
   | `api_client__sync_jobs` | `POST /jobs/sync`: re-reads `aria_mind/cron_jobs.yaml` into the job table (`operations.py:719-726`, `src/api/cron_sync.py:94`) | **held**, `config_or_scope_change` |
   | a name containing `update_job` or `remove_job` | none is registered | would be held |

   - No tool creates, updates, enables, disables or deletes a job. The `schedule` manifest registers two read tools and says so: "Cron jobs are registered by the operator: there is no tool to create, update, enable, disable or delete a job. To request a new or changed job, write a proposal." (`aria_skills/schedule/skill.json:4`, `:17`). Her agent holds both skills (`aria_mind/AGENTS.md:107`), so a call reaches the gate (`aria_engine/chat_engine.py:670-699`).
3. **Her other texts already say what the code does.** `aria_mind/SKILLS.md:97` and `:231`, `aria_mind/TOOLS.md:61-68` (Rule 3: cron jobs go through `api_client__propose_improvement`), the work-cycle contract (`aria_mind/cron_jobs.yaml:56-62`: a tool that answers `human_consent_required` makes the goal operator-blocked: `on_hold`, ONE proposal, never retried) and the page itself (`HEARTBEAT.md:130-133`). Row `:236` contradicts all of them.
4. **The cost.** 397 work cycles, 60 goals, 39 of them closed at 100%, went from 10-19 to 12-08 into registering cron jobs through `sync_jobs`, a self-approval script and a patch of the gate (`aria_souvenirs/aria_v3_131226/sprint/ARIA-WORK-REVIEW-2026-12-13.md:76`, `:205`). "The gate held" throughout (`aria_souvenirs/aria_v3_131226/SOUVENIR_131226.md:56`).
5. **She reads the page from her workspace, not from the tracked file.** Four job contracts read it with `category=memory, filename=HEARTBEAT.md` (`aria_mind/cron_jobs.yaml:24`, `:200`, `:243`, `:274`; the work cycle every 15 minutes, `:19`). The route serves `aria_memories/memory/HEARTBEAT.md` and falls back to `aria_memories/HEARTBEAT.md` (`src/api/routers/artifacts.py:323-345`); both are read-only for her (`:46-49`). The page is not among the files of her system prompt (`aria_mind/AGENTS.md:109`).

## Root Cause
1. **The passage was written from the tool list of its day, not from the gate.** Commit `6ee9d0f` (2026-03-08, "docs: systemic documentation review") added the whole section. The gate had held `sync_jobs`, `update_job` and `remove_job` since `2943bf6` (2026-02-28). The `schedule` manifest of that day still advertised `create_job`, `enable_job`, `disable_job` and `mark_job_run`, names the gate does not hold.
2. **Sprint 11 corrected the code and the other pages, not this one.** `505d9a7` (2026-12-13) made the `schedule` skill read-only, removed consent by argument, added "It has been queued for the operator" and rewrote `SKILLS.md:97`. `HEARTBEAT.md` was treated as a seed (`aria_souvenirs/aria_v3_131226/sprint/E12-S104-artifact-read-contract.md:537`) and copied to her workspace on 12-14 with row `:236` unchanged (`SOUVENIR_131226.md:114`).
3. **No check reads the page against the code.** The drift test covers `TOOLS.md`, `SKILLS.md`, `AGENTS.md` and `GOALS.md` (`tests/unit/test_prompt_docs_registered_tools.py:20`) and compares names only. Nothing compares what a page says about consent with `_is_high_impact`.
4. **A corrected source does not reach her by itself.** `_ensure_runtime_heartbeat_artifact` (`src/api/main.py:73-102`, called at `:286-291`) copies the source to `aria_memories/HEARTBEAT.md` only when that file is missing (`:98-99`). No code writes `aria_memories/memory/HEARTBEAT.md`, the copy her contracts read first.

## Fix (as built)
Two tracked files change: one page and one test file. No code, manifest, job text or setting.

### 1. `aria_mind/HEARTBEAT.md:236`: the MEDIUM row loses two words
**BEFORE**
```
| **MEDIUM** (act → log → review) | Execute, log activity, surface in next review | Goal creation/updates, skill invocations, artifact writes, scheduling changes |
```
**AFTER**
```
| **MEDIUM** (act → log → review) | Execute, log activity, surface in next review | Goal creation/updates, skill invocations, artifact writes |
```
Nothing else in the table changes. "Skill invocations" stays, so what else she schedules herself is as before (for example `social__social_schedule`, a dated draft record the gate does not hold).

### 2. `aria_mind/HEARTBEAT.md`: three lines added under the rule of thumb
The rule of thumb (line 239) and the empty line 240 stay. **ADDED** as lines 241-243, followed by one empty line; the `---` of line 241 becomes line 245:
```
**Job schedule (cron jobs):** the consent gate decides what needs consent, not the rule of thumb.
- No consent needed: reading it (`api_client__get_jobs`, `api_client__get_schedule`) and requesting a new or changed job with a proposal (`api_client__propose_improvement`).
- Consent required: changing it. The consent gate holds `api_client__sync_jobs`: the call returns `human_consent_required`, is queued for the operator in `pending_consent_actions`, and only the operator can perform it. No tool creates, updates, enables, disables or deletes a job.
```
| Sentence of the page | What the code does (tag line numbers) |
|---|---|
| the consent gate decides what needs consent, not the rule of thumb | `execute` asks `_is_high_impact(function_name)` and nothing else (`aria_engine/tool_registry.py:836-839`). The rule of thumb would class a reversible change that touches no code, schema or credential as LOW or MEDIUM |
| No consent needed: reading it (`api_client__get_jobs`, `api_client__get_schedule`) | both fall through to `return False, "safe"` (`:162`); both routes are `GET` |
| and requesting a new or changed job with a proposal (`api_client__propose_improvement`) | named in `safe_exact` (`:114`); its description: "Use it for anything you cannot or may not do yourself: … cron jobs …" (`aria_skills/api_client/skill.json:857`); the `schedule` manifest: "To request a new or changed job, write a proposal." (`aria_skills/schedule/skill.json:17`) |
| Consent required: changing it. The consent gate holds `api_client__sync_jobs` | `sync_jobs` is a `config_tokens` entry (`:150-160`) |
| the call returns `human_consent_required` | `:846` |
| is queued for the operator in `pending_consent_actions` | appended to that memory key before the answer (`:840`, `:174-243`); the answer says "It has been queued for the operator" (`:850`) |
| and only the operator can perform it | "only the human operator can perform it, and no argument or memory entry grants consent" (`:849-850`) |
| No tool creates, updates, enables, disables or deletes a job | of 315 registered tools four have `job` in the function name: three reads and `api_client__sync_jobs` |

Why three lines and not two words moved into the HIGH row: that row says "Add to `pending_consent_actions`, wait for approval" under "consent → wait → act". For a schedule change the gate adds the entry itself, and no approval lets her perform the call. The lines say that; the HIGH row is not rewritten (Fix 6).

### 3. `tests/unit/test_prompt_docs_registered_tools.py`
Line 20 (`-` is the exact BEFORE line, `+` are the AFTER lines):
```diff
-DOCS = ("TOOLS.md", "SKILLS.md", "AGENTS.md", "GOALS.md")
+# HEARTBEAT.md is not a system-prompt file: the job contracts read it as an artifact every cycle.
+DOCS = ("TOOLS.md", "SKILLS.md", "AGENTS.md", "GOALS.md", "HEARTBEAT.md")
```
**The drift test on the page: nothing to correct.** The parametrized test reads names written as `skill__function` (and the `aria-skill.function` shorthand, which the page no longer uses). The page had 8 such names, all registered; it has 11 now. The bare function names the parser does not read (`read_artifact`, `list_artifacts`, `set_memory`, `get_session_stats`, and the three in the banned list) were checked by hand against the registry: each exists. No line of the page was changed for this.

**New test**, after `test_guard_detects_each_way_a_stale_name_can_be_advertised` (lines 150-187 as built):
```python
def test_heartbeat_states_the_consent_gate_on_the_job_schedule_as_the_registry_applies_it():
    """S-285: what HEARTBEAT.md says about the job schedule is what the consent gate does.

    The page listed "scheduling changes" as act-then-log while the gate held the call, so
    its lines are read against the registry: when page and gate stop agreeing, this fails.
    """
    registered, _ = _registered()
    lines = (ROOT / "aria_mind" / "HEARTBEAT.md").read_text(encoding="utf-8").splitlines()

    def named(lead: str) -> set[str]:
        found = [line for line in lines if line.startswith(lead)]
        assert len(found) == 1, f"HEARTBEAT.md must have one line starting {lead!r}"
        return set(_NATIVE.findall(found[0]))

    def held(names) -> list[str]:
        return sorted(name for name in names if ToolRegistry._is_high_impact(name)[0])

    free = named("- No consent needed: reading it")
    assert free, "HEARTBEAT.md names no tool that needs no consent"
    assert not held(free), f"HEARTBEAT.md calls free what the consent gate holds: {held(free)}"

    functions = {name: name.split("__", 1)[1] for name in registered}
    job_tools = {name for name, function in functions.items() if "job" in function}
    said_held = sorted(named("- Consent required: changing it"))
    assert said_held == held(job_tools), (
        f"HEARTBEAT.md says the consent gate holds {said_held}; it holds {held(job_tools)}"
    )
    reads = ("get_", "list_")
    writers = sorted(name for name in job_tools if not functions[name].startswith(reads))
    assert writers == said_held, (
        f"HEARTBEAT.md says no other tool changes a job; job tools that are not reads: {writers}"
    )

    acting = [line for line in lines if line.startswith(("| **LOW**", "| **MEDIUM**"))]
    assert len(acting) == 2, "HEARTBEAT.md no longer has the LOW and MEDIUM tier rows"
    assert not any("schedul" in line.lower() for line in acting), (
        "HEARTBEAT.md lists a schedule change in a tier that acts without consent"
    )
```
It fails on the page of the tag. Eleven further changes, made in memory to the page text, the registry or the gate, were each caught: "scheduling" back in the LOW or the MEDIUM row; the gate no longer holding `sync_jobs`; the gate holding `get_jobs` or `propose_improvement`; `sync_jobs` named as free; `get_jobs` named as held; the consent line removed; a registered `schedule__create_job` or `schedule__enable_job` (not held) or `schedule__update_job` (held). A new read (`api_client__get_job`) passes.

### 4. Deploy step for the lead
The two runtime copies are in her workspace, which no clone holds; the implementing agent runs nothing of this. From the repository root of the live tree, after the fast-forward to the tagged commit, with no job running. Every path is relative to the repository root. The old source is the page at the rollback tag `pre-s12-programme` (sha256 `b4fae4a8bf6e60a6f8bfe9337debd130c22daac51c1afc956e2a50dadd9145e6`).
```bash
# 4.0 The old and the new source are the expected ones.
git rev-parse pre-s12-programme:aria_mind/HEARTBEAT.md; grep -c '^\*\*Job schedule (cron jobs):\*\*' aria_mind/HEARTBEAT.md
# EXPECTED: b89885979457d1968bfd6b5455feff1a30d0b6ed   then   1

# 4.1 Back up both copies beside themselves, with the date in the name.
STAMP=$(date -u +%Y-%m-%d_%H%M)
for f in aria_memories/memory/HEARTBEAT.md aria_memories/HEARTBEAT.md; do
  if [ -f "$f" ]; then cp -p "$f" "$f.$STAMP.bak" && echo "backup: $f.$STAMP.bak"; else echo "MISSING, nothing to back up: $f"; fi
done
# EXPECTED: two lines "backup: …"

# 4.2 Does a copy differ from the OLD source? This block overwrites nothing.
for f in aria_memories/memory/HEARTBEAT.md aria_memories/HEARTBEAT.md; do
  if [ ! -f "$f" ]; then echo "MISSING: $f"
  elif git show pre-s12-programme:aria_mind/HEARTBEAT.md | cmp -s - "$f"; then echo "SAME as the old source: $f"
  else echo "DIFFERS from the old source: $f"; git show pre-s12-programme:aria_mind/HEARTBEAT.md | diff - "$f"; fi
done
# EXPECTED: two lines "SAME as the old source: …"
```
A `DIFFERS` line is followed by the difference (`<` the old source, `>` the copy). **Stop there and show it to the operator; 4.3 runs only on her word.** To tell an old seed from a text written in the workspace:
```bash
git log --format='%h %ad %s' --date=short --find-object="$(git hash-object --no-filters aria_memories/memory/HEARTBEAT.md)" -- aria_mind/HEARTBEAT.md
# Prints the commits that brought in and replaced exactly this text. No output: it never was the tracked page.
```
```bash
# 4.3 Copy the new source over both.
for f in aria_memories/memory/HEARTBEAT.md aria_memories/HEARTBEAT.md; do cp aria_mind/HEARTBEAT.md "$f"; done

# 4.4 One hash for three files.
shasum -a 256 aria_mind/HEARTBEAT.md aria_memories/memory/HEARTBEAT.md aria_memories/HEARTBEAT.md | awk '{print $1}' | sort | uniq -c
# EXPECTED: one line:   3 b4a793007cacfbee256e7d2e2372a7f14c69acdf7b22eb35369326e31c3cea73
# (the page of this ticket's commit; if another ticket of the batch edits the page, another value, still one line with 3)

# 4.5 The API container reads the same three files (read-only check).
docker exec aria-api sha256sum /aria_mind/HEARTBEAT.md /aria_memories/memory/HEARTBEAT.md /aria_memories/HEARTBEAT.md | awk '{print $1}' | sort | uniq -c
# EXPECTED: the line of 4.4
```
- Steps 4.0 to 4.4 were rehearsed in the clone on scratch copies, removed afterwards: both copies equal to the old source; one edited by hand and one equal to the page of `0b5f516`; one missing. The output was as stated each time. 4.5 was not run.
- No restart is needed for the copies: the read route opens the file at each call (`src/api/routers/artifacts.py:337-353`). She reads the new text at the first step of her next work cycle.
- Which copy the code seeds: the root one, `aria_memories/HEARTBEAT.md`, and only when it is missing (`src/api/main.py:85-88`, `:98-101`). No code writes `aria_memories/memory/HEARTBEAT.md`; it was placed by hand on 12-14. A `MISSING` copy is created by 4.3. A new instance needs no step: the API seeds the root copy from the new source and the read route falls back to it (`artifacts.py:338-343`). The seeding code is not changed.
- The backups are ordinary files of her workspace: the read route never resolves their name to `HEARTBEAT.md` (it matches whole file names, `artifacts.py:266-278`), and only the two names in `PROTECTED_ARTIFACTS` are read-only for her. The reference for a rollback is therefore the tag. The operator removes the backups when the next batch is deployed.

### 5. Lines for the deploy notice (S-277 owns the file and its wording)
Plain tool names, no path, no hash. Both lines were given to the loader's check of S-277 (`_leak`, read from clone `b1-f`) and are accepted. They are 856 and 475 characters long; the notice head holds 4,000.
> - HEARTBEAT.md, Decision Boundary. Old: "MEDIUM (act → log → review) … Goal creation/updates, skill invocations, artifact writes, scheduling changes". New: the same row without "scheduling changes", and under the rule of thumb: "Job schedule (cron jobs): the consent gate decides what needs consent, not the rule of thumb. No consent needed: reading it (api_client__get_jobs, api_client__get_schedule) and requesting a new or changed job with a proposal (api_client__propose_improvement). Consent required: changing it. The consent gate holds api_client__sync_jobs: the call returns human_consent_required, is queued for the operator in pending_consent_actions, and only the operator can perform it. No tool creates, updates, enables, disables or deletes a job." Nothing you can call has changed: the page now says what the gate has done since 13 December.
> - When a change to the job schedule is held: the call answers human_consent_required and is not run. It waits in pending_consent_actions, which api_client__get_memory shows you (key pending_consent_actions; your call is listed with status pending_human_consent). Do not call it again. Ask once with api_client__propose_improvement: the operator's answer is the status of that proposal (proposed, then approved, rejected or implemented), which api_client__get_proposals shows.

The second line rests on: the queue entry (`tool_registry.py:174-243`), her review jobs that read the queue (`aria_mind/cron_jobs.yaml:202`, `:212`, `:244`, `:247`, `:274`), the proposal routes (`src/api/routers/proposals.py:61-117`) and the work-cycle contract (`cron_jobs.yaml:56-62`). No code changes an entry of the queue: the operator's answer reaches her as the status of a proposal, or in the notice. That is why the line pairs the held call with a proposal.

### 6. The same statement elsewhere
Searched: every tracked file under `aria_mind/`, every job text of `aria_mind/cron_jobs.yaml`, and the manifests and `SKILL.md` files under `aria_skills/` (for `schedul`, `cron`, the job verbs, `consent`, `approval`, `permission`, `tier`, `autonom`).
- **The same wrong sentence: no other occurrence.** `aria_mind/HEARTBEAT.md:236` was the only place that called a schedule change something she does without consent. No other page and no job text is changed.
- **Right about the schedule, unchanged:** `HEARTBEAT.md:23`, `:130-133`; `SKILLS.md:97`, `:231`; `TOOLS.md:61-68`; `cron_jobs.yaml:56-62`; `aria_skills/schedule/skill.json:4`, `:17`.
- **Statements about consent that differ from the gate and are not about the schedule** (not changed; they belong to the list of B-141):

| Where | What it says | What the gate does |
|---|---|---|
| `HEARTBEAT.md:192` | the consent queue is "ONLY for destructive operations" | it also queues config and scope calls: `api_client__sync_jobs`, `api_client__create_task` |
| `HEARTBEAT.md:198` | "Non-destructive = Autonomous. Destructive = Consent." | a schedule change is not destructive and is held |
| `HEARTBEAT.md:237` | HIGH: she adds to `pending_consent_actions`, waits for approval, acts | the gate adds the entry; only the operator performs the call |
| `HEARTBEAT.md:281` | reset of the focus level with `api_client__delete_memory` | holds that call (`destructive_operation`) |
| `cron_jobs.yaml:375` (`db_maintenance`, disabled) | "Only destructive admin operations … require human consent" | as `HEARTBEAT.md:198` |
| `AWAKENING.md:26` | no publishing "without explicit human consent" | holds no posting call |
| `ORCHESTRATION.md:112-128`, `:302-319` | a list of permissions and a table of jobs, both older than the gate | no agent's prompt loads this page |

### Not changed, on purpose
- **The HIGH row, `HEARTBEAT.md:192`, `:198` and `:281`:** the table above. They are general statements; the decided scope is the scheduling passage, and the full list of what she may do without asking is B-141, after S-148.
- **`src/api/main.py:73-102`** (the seeding) and **`DEPLOYMENT.md:476-481`**, which describes it and stays true.
- **`aria_mind/SOUL.md`, `aria_mind/IDENTITY.md`, `aria_mind/soul/`**, every other page, every job text, every manifest, `aria_engine/tool_registry.py`.
- **No changelog:** the change list of the batch is written once, by the lead, with the notice.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ❌ | No code in any layer: one page and one test file. |
| 2 | .env for secrets | ❌ | No secret, setting or environment name. |
| 3 | models.yaml single source of truth | ❌ | No model involved. |
| 4 | Docker-first | ✅ | No compose change and no restart of its own. Tests in the host venv and in both container-version environments. The deploy is a file copy on the host under the deploy rule. |
| 5 | aria_memories only writable path | ✅ | She writes nothing new. The operator replaces two operator-controlled files there, read-only for her (`artifacts.py:46-49`), and leaves two dated backups beside them. |
| 6 | No soul modification | ✅ | `SOUL.md`, `IDENTITY.md` and `aria_mind/soul/` are untouched (Verification 4). `HEARTBEAT.md` is not one of them. |

Decision 0: the page describes; no gate, restriction or veto is added and none is removed. Text for a prompt: the tracked page is the operator's and reaches her from a file she cannot write. No person's name. The only new files are the two backups; their clean-up is stated in Fix 4.

## Dependencies
- None blocks this ticket. **S-151** lies below it on the branch and shares no file with it.
- **S-277** carries the two lines of Fix 5. Section 9, condition 7 of the resolution ("the three copies of `HEARTBEAT.md` have one hash") and Z-19 are Fix 4.
- **Other tickets of the batch:** at 22:35 UTC on 12-18 the working copy of `aria_mind/HEARTBEAT.md` and of the drift test in every other clone was the tag's. A ticket that registers a tool with `job` in its name makes the new test fail until line 243 of the page says what the gate does with it: that is its purpose (B-131, her own schedule, is the expected case).
- **B-141** (after S-148) receives the table of Fix 6.

## Verification
Run from the root of the clone; the interpreter is the host venv of the live checkout.
```bash
# 1. The drift tests: the page names only registered tools, and its job-schedule lines match the gate.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest \
  tests/unit/test_prompt_docs_registered_tools.py -o addopts="" -p no:cacheprovider
# EXPECTED last line contains: 9 passed   (7 before this ticket)
# 2. The whole host suite, the architecture check, and the suite under the containers' library versions.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/unit tests/skills \
  tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py -o addopts="" -q -p no:cacheprovider
# EXPECTED: 1181 passed, 6 subtests passed
~/aria/.venv/bin/python tests/check_architecture.py | grep Summary
# EXPECTED: 0 errors
~/.aria_clones/run_suite.sh engine "$PWD" S-285; ~/.aria_clones/run_suite.sh api "$PWD" S-285
# EXPECTED twice: 1178 passed, 1 skipped, 6 subtests passed   and   failing ids: 0   (1176 passed with S-151 alone)
# 3. The page.
grep -c "scheduling changes" aria_mind/HEARTBEAT.md
# EXPECTED: 0
grep -n '^\*\*Job schedule\|^- No consent needed: reading it\|^- Consent required: changing it' aria_mind/HEARTBEAT.md | cut -c1-34
# EXPECTED: three lines, numbered 241, 242 and 243
shasum -a 256 aria_mind/HEARTBEAT.md
# EXPECTED: b4a793007cacfbee256e7d2e2372a7f14c69acdf7b22eb35369326e31c3cea73  aria_mind/HEARTBEAT.md
# 4. Scope: two files; no soul file, job text, manifest, gate or seeding code; no copy of the page left in the clone.
git diff --numstat 1a981cd HEAD
# EXPECTED: 5 1 aria_mind/HEARTBEAT.md   and   42 1 tests/unit/test_prompt_docs_registered_tools.py
git status --short; find aria_memories -name 'HEARTBEAT.md*'
# EXPECTED: nothing   (until S-288 is integrated the suite of step 2 leaves an ignored aria_memories/knowledge/pheromone_scores.json: not this ticket's)
```
All four were run on `5575f14` with the expected output. Fix 4 is the lead's and touches production files; the implementing agent does not run it.

## Rollback
`git revert` the integrated commit, or by hand: apply the reverse patch below to the page (`git apply`), and in `tests/unit/test_prompt_docs_registered_tools.py` remove `, "HEARTBEAT.md"` from `DOCS`, the comment line above it and the function `test_heartbeat_states_the_consent_gate_on_the_job_schedule_as_the_registry_applies_it`. The runtime copies, by the lead: copy each `.bak` of Fix 4.1 back over its file, or `git show pre-s12-programme:aria_mind/HEARTBEAT.md > <copy>` for both; `shasum -a 256` of the two copies then prints the sha256 of the old source (Fix 4). No restart; nothing is stored in the database.
```diff
diff --git a/aria_mind/HEARTBEAT.md b/aria_mind/HEARTBEAT.md
index 6a7c1f3..b898859 100644
--- a/aria_mind/HEARTBEAT.md
+++ b/aria_mind/HEARTBEAT.md
@@ -233,15 +233,11 @@ Three tiers define what I can do without asking:
 | Tier | Policy | Examples |
 |------|--------|----------|
 | **LOW** (act → report) | Execute freely, log result | Read artifacts, write logs, create drafts, run health checks, memory consolidation |
-| **MEDIUM** (act → log → review) | Execute, log activity, surface in next review | Goal creation/updates, skill invocations, artifact writes |
+| **MEDIUM** (act → log → review) | Execute, log activity, surface in next review | Goal creation/updates, skill invocations, artifact writes, scheduling changes |
 | **HIGH** (consent → wait → act) | Add to `pending_consent_actions`, wait for approval | Code changes, schema migrations, credential rotation, hard-deletes, config changes, deployments |
 
 **Rule of thumb:** If it's reversible and doesn't touch code/schema/credentials, it's LOW or MEDIUM. If it's destructive or affects shared infrastructure, it's HIGH.
 
-**Job schedule (cron jobs):** the consent gate decides what needs consent, not the rule of thumb.
-- No consent needed: reading it (`api_client__get_jobs`, `api_client__get_schedule`) and requesting a new or changed job with a proposal (`api_client__propose_improvement`).
-- Consent required: changing it. The consent gate holds `api_client__sync_jobs`: the call returns `human_consent_required`, is queued for the operator in `pending_consent_actions`, and only the operator can perform it. No tool creates, updates, enables, disables or deletes a job.
-
 ---
 
 ## Disabled Cron Jobs
```
The same patch from git: `git diff 5575f14 1a981cd -- aria_mind/HEARTBEAT.md` in the clone.

## Prompt for Agent
You implement S-285 in the clone you were given (a copy of the repository without a remote). You change one page and one test file. Restart nothing, make no HTTP request, run no model call, and create or change nothing under `aria_memories/`: the two runtime copies of the page are the lead's (Fix 4).

**Read first**
- `aria_mind/HEARTBEAT.md` lines 123-133 and 187-241 (the voice of the page, and the passage).
- `aria_engine/tool_registry.py`: `_is_high_impact` and the consent checkpoint in `execute` (lines 99-162 and 835-858 at the tag; search by name on the branch).
- `aria_skills/schedule/skill.json`; `aria_skills/api_client/skill.json` lines 648-690 and 856-920.
- `aria_mind/cron_jobs.yaml` lines 56-62; `tests/unit/test_prompt_docs_registered_tools.py`, whole.

**Steps**
1. Apply Fix 1 and Fix 2 to `aria_mind/HEARTBEAT.md` exactly as written: one row, then three lines and one empty line. If line 236 does not hold the BEFORE row, stop and report what it holds.
2. Apply Fix 3: the `DOCS` line with its comment, and the new test after `test_guard_detects_each_way_a_stale_name_can_be_advertised`.
3. If the parametrized drift test names an unregistered tool in `HEARTBEAT.md`: correct up to a handful of lines and report each with before and after; if there are more, report them and take the page out of `DOCS`.
4. Run Verification 1 to 4 and compare with the expected output. Commit with the title of this ticket.

**Do not** edit `aria_mind/SOUL.md`, `aria_mind/IDENTITY.md`, anything under `aria_mind/soul/`, another page, a job text, a manifest, `aria_engine/tool_registry.py` or `src/api/main.py`. Do not reword the HIGH row or lines 192, 198 and 281 of the page. Never read or print `stacks/brain/.env` or `stacks/brain/secrets/`.

**Constraints that apply:** (4) tests in the host venv with the explicit paths above, never `pytest tests/`, no docker or compose command. (5) nothing is written under `aria_memories/`. (6) no soul or identity file is touched. Decision 0: the page describes what the code does; it adds no restriction and removes none.

**Deploy rule (the lead's action):** with batch 1, after the fast-forward, outside 17:30 to 19:00 UTC and with no job running: Fix 4, steps 4.0 to 4.5, stopping at 4.2 if a copy differs. The notice of the batch (S-277) carries the two lines of Fix 5.
