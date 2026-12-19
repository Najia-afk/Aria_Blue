# S-292: An agent holds the same skills at every start: the orchestrator's skill list is not cut at random
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 2 | **Phase:** 1 (deploy batch 1, no schema change)
**Status:** Implemented in clone `b1-l`, branch `s12/b1-l` (written and built 2026-12-18)

## What this changes for Aria
- **She holds all her skills at every start.** The declarations give the orchestrator 26 skills. Until now the API kept 25 and dropped one of four at each start, a different one each time: `schedule` (2 tools), `pipeline_skill` (3), `performance` (4) or `hourly_goals` (5). A tool that worked one day was absent from her list the next, and a call from memory was answered "Capability denied: agent 'aria' does not have access to skill '…'". From this deploy all four are there after every restart. (If her stored row holds a skill added by hand, two of the four were missing each time: Root Cause 4.)
- **Her tool list is the same every day: 202 schemas** by the declarations, 206 if her row also holds `sandbox` (today 197 to 200, depending on the start). That is 2 to 5 schemas more than now on each call, about 160 to 430 tokens of about 22,900.
- **Unchanged:** every tool name, argument and answer; the skills of every other agent (none reaches the limit); the isolated `publisher`, which holds exactly its declared skills and `input_guard`, as today. Nothing is withdrawn, and no tool is added.

Baseline for every line number and BEFORE block: the head of branch `s12/b1-l` before this ticket (batch 1 with S-167 and S-236); `aria_engine/tool_registry.py` is the file of commit `9914278`. Every line below was re-read there, and every number was computed from the manifests and `aria_mind/AGENTS.md` on 2026-12-18. Production was not queried.

## Problem
1. `ToolRegistry.build_agent_skill_map` keeps at most `MAX_SKILLS_PER_AGENT = 25` skills per agent (`aria_engine/tool_registry.py:614-615, 689-699`). The skills are a `set` (`:653`), and the cut sorts that set by one key, the layer (`:695-698`): among skills of the same layer the order is the order in which Python walks the set, which depends on the hash seed of the process.
2. The orchestrator has 26 candidates: 11 of layers 0 to 2 (`api_client`, `browser`, `health`, `input_guard`, `litellm`, `llm`, `model_switcher`, `moonshot`, `ollama`, `session_manager`, `skill_guide`), 11 of layer 3 (`agent_manager`, `brainstorm`, `goals`, `knowledge_graph`, `memory_compression`, `pattern_recognition`, `rpg_campaign`, `rpg_pathfinder`, `sprint_manager`, `unified_search`, `working_memory`) and 4 of layer 4 (`hourly_goals`, `performance`, `pipeline_skill`, `schedule`; `aria_skills/<name>/skill.json:6`). One of the four falls off, and which one changes with the process: eight starts with hash seeds 0 to 7 dropped `performance`, `pipeline_skill`, `schedule`, `performance`, `hourly_goals`, `pipeline_skill`, `pipeline_skill`, `performance`.
3. The API applies the map at every start and stores it (`src/api/main.py:190-216`). The next start reads the stored 25 (`:203`), adds the missing one back by affinity (`tool_registry.py:653-677`) and cuts again. Both engines take an agent's tools from the stored list on every turn (`aria_engine/chat_engine.py:428-433`) and refuse a tool of another skill (`:677-692`, `aria_engine/streaming.py:1112-1128`).
4. What she is told does not change with the start: `aria_mind/AGENTS.md:107` declares `schedule` for her, and `aria_mind/SKILLS.md:258` and `aria_mind/TOOLS.md:188` show `pipeline_skill__run_pipeline`.
5. No other declared agent has more than 22 candidates, so only her list is cut.

## Root Cause
1. A sort key that is not total, applied to a set: the result is defined only up to the order of equal keys, and for a set of strings that order is random per process (hash randomisation). No test could see it inside one process: the order changes between processes, not between calls.
2. **Why 25: a constant, not a provider limit.** It came with the auto-wiring on 2026-03-12 (commit `7dbe355`) "to prevent token explosion", when she had 28 candidates (`aria_skills/SKILL_AUTO_WIRING_SPEC.md:472, 504`: "aria capped from 28→25"; its risk table, `:374`, names the risk "token explosion — too many tools per agent"). Nothing in the catalog or the gateway limits the number of tool schemas (`aria_engine/llm_gateway.py:495-496, 654-655` pass the list as given). What bounds a prompt is `safe_prompt_tokens`, 120,000 for the models she runs on (`aria_models/models.yaml:154, 199`).
3. **All 26 fit under that bound.** Computed from the manifests: 202 schemas, 90,205 characters, about 22,900 tokens (at the 3.93 characters per token of REVIEW-3), 19% of the budget. A cut list is 197 to 200 schemas; the four skills cost 623, 1,004, 1,288 and 1,673 characters, 0.7% to 1.9% of the list.
4. **HYPOTHESIS, for the operator to check: her stored row holds one skill more.** REVIEW-3 measured "200 tools from 25 skills". At that code (tag `pre-s12-programme`) the 26 candidates are 201 schemas, and no cut of one gives 200 (196 to 199). The 26 and `sandbox`, cut by `schedule` and `pipeline_skill`, give exactly 200, and the security seat read `sandbox` in her row on 2026-12-18. A skill added by hand in the agent table stays in the stored list (rule 4 of the docstring, `tool_registry.py:628`). If so, she has 27 candidates and two of the four were dropped at each start.

## Fix
As built. Commit title: `S-292: an agent holds the same skills at every start`.

### 1. The limit is a setting that holds all her candidates: `aria_engine/tool_registry.py`
New function before `class ToolRegistry` (after line 104; the docstring is in the commit):
```python
def _max_skills_per_agent(default: int = 30) -> int:
    raw = os.getenv("ARIA_MAX_SKILLS_PER_AGENT", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    if raw:
        logger.warning("ARIA_MAX_SKILLS_PER_AGENT=%r is not a positive number; using %d", raw, default)
    return default
```
**BEFORE** (lines 614-615)
```python
    # Hard cap to prevent token explosion.
    MAX_SKILLS_PER_AGENT: int = 25
```
**AFTER**
```python
    # Hard cap to prevent token explosion: a setting, see _max_skills_per_agent.
    MAX_SKILLS_PER_AGENT: int = _max_skills_per_agent()
```
- The limit keeps its one definition and its purpose. 30 holds the 26 of the declarations and up to four skills added by hand in the agent table (Root Cause 4). A test fails when a declared agent has more candidates than the default: whoever adds a skill then decides, instead of a silent cut.
- A value that is not a positive number falls back to the default with a warning: a mistyped setting must not stop the API, and 0 would take every skill from every agent.
- The compose file does not pass the variable to `aria-api` today (it passes a named list, `stacks/brain/docker-compose.yml:493-554`), so the default applies. Passing it is an operator's edit of that file and is not part of this ticket.

### 2. The cut is the same at every start: same file
**BEFORE** (lines 689-699)
```python
            # Cap skill count (keep L0 + L1-L2 first, then by layer)
            if len(computed) > self.MAX_SKILLS_PER_AGENT:
                logger.warning(
                    "Agent %s has %d skills (cap=%d) — trimming",
                    agent_id, len(computed), self.MAX_SKILLS_PER_AGENT,
                )
                prioritized = sorted(
                    computed,
                    key=lambda s: self._manifests.get(s, {}).get("layer", 3),
                )
                computed = set(prioritized[: self.MAX_SKILLS_PER_AGENT])
```
**AFTER**
```python
            # Cap skill count (keep L0 + L1-L2 first, then by layer)
            if len(computed) > self.MAX_SKILLS_PER_AGENT:
                prioritized = sorted(computed, key=self._trim_rank)
                logger.warning(
                    "Agent %s has %d skills (cap=%d) — trimming: %s",
                    agent_id, len(computed), self.MAX_SKILLS_PER_AGENT,
                    ", ".join(sorted(prioritized[self.MAX_SKILLS_PER_AGENT:])),
                )
                computed = set(prioritized[: self.MAX_SKILLS_PER_AGENT])
```
New method after `build_agent_skill_map` (before `_resolve_deps`, line 705):
```python
    def _trim_rank(self, skill_name: str) -> tuple[int, int, str]:
        layer = self._manifests.get(skill_name, {}).get("layer", 3)
        if not isinstance(layer, int) or not (0 <= layer <= 4):
            layer = 4
        tool_count = sum(tool.skill_name == skill_name for tool in self._tools.values())
        return layer, tool_count, str(skill_name)
```
- **The key, and why.** The layer first, as before (core before domain before orchestration; a layer that is no number 0 to 4 counts as 4, as in the loop above it). Within a layer the skill with fewer tools first, because the limit bounds what is sent with every call: the skill that costs the most falls off first. Then the name, which makes the key total. The docstring of `build_agent_skill_map` gains rule 9.
- **Which skill would fall off**, if the limit were reached again. For her, in this order: `hourly_goals` (5 tools), `performance` (4), `pipeline_skill` (3), `schedule` (2). At the old limit of 25 that is `hourly_goals` at every start (and `performance` too, if her row holds `sandbox`): the list returns to 197 schemas, inside what the provider accepts today. The council measured no call to any `hourly_goals__*` tool in 30 days (COUNCIL-1, M7; last call 2026-11-04); her calls to the `performance` tools were not measured (Verification 5).
- The start log names what fell off, so the operator reads it without a query.

### 3. Documents
| File, line | BEFORE | AFTER |
|---|---|---|
| `aria_skills/HOW_TO_ADD_A_SKILL.md` 129 | `- **25 skills max per agent** — if exceeded, lower-layer skills are kept, higher are trimmed` | `- **30 skills max per agent** (the setting ARIA_MAX_SKILLS_PER_AGENT) — …`, with the order of the cut and the log line |
| same file, 142 | `Cap is 25. Increase MAX_SKILLS_PER_AGENT in tool_registry.py or use exclude_skills` | the log line to look for; `Raise ARIA_MAX_SKILLS_PER_AGENT or use exclude_skills` |
| same file, after 148 | — | a row for `ARIA_MAX_SKILLS_PER_AGENT`, default `30` |
| `stacks/brain/ENV.md`, after 116 | — | the same variable, with "the compose file does not pass it yet, so the default applies" |

`aria_skills/SKILL_AUTO_WIRING_SPEC.md:472, 504` is the dated log of 2026-03-12 and stays.

### 4. Tests: `tests/unit/test_skill_list_is_stable.py` (new, 13 cases; no database, no network, no model)
| Case | What it holds |
|---|---|
| The orchestrator holds all 26 | The wiring of the manifests and `AGENTS.md` gives her exactly the 26 names listed in the file |
| No declared agent is cut at the default | The map at the default equals the map without a limit; the most candidates is 26, not more than the default; an isolated agent holds its declared skills and `input_guard` |
| Repeated calls, any input order (limits: default, 25, 23, 12) | The same map on a second call and for 25 shuffles of the agents, of each agent's skills, of the manifests and of the tools |
| **Every process start** | Five processes with hash seeds 0 to 4 and `ARIA_MAX_SKILLS_PER_AGENT=25` print the same map; she has 25, without `hourly_goals`. This is the defect itself: with the old key the five differ |
| A second start from the stored list (default, 25) | The map computed from its own result is the same map: what `main.py` does at the next start |
| When the limit is reached (25, 23) | `hourly_goals`; then `performance` and `pipeline_skill`; the log line names them |
| A lower layer never falls before a higher one | At a limit of 11 she keeps exactly her 11 skills of layers 0 to 2 |
| The setting | `40` and ` 28 ` are read; unset, empty, `0`, `-4`, `2.5` and `many` give the default |

With the old key (the layer alone) three cases fail in one run and others by chance; at the baseline the file does not import.

### 5. For the deploy notice (S-277 owns the file)
> Your skill list is now the same after every restart: `schedule`, `performance`, `pipeline_skill` and `hourly_goals` are all there every day; until now one or two of them were missing after each restart, different ones each time, which is why a tool could answer "Capability denied" one day and work the next.

### Not changed, and why
- **Which skills an agent gets** (rules 1 to 8) and the isolated branch, which returns before the limit: the publisher's list and tools are what they were (`tests/unit/test_isolated_agent_and_drafts.py`, `test_isolated_agent_gets_no_memory.py` pass unchanged).
- **`_resolve_deps`** walks a set too. Its result does not depend on the order for the manifests of today (no dependency chain is deeper than its limit of 3; the process test compares every agent's list). Not changed.
- **A limit in tokens instead of skills** would bound the cost directly; it belongs with deferred loading (S-169, S-271).
- **The compose file and `.env.example`**: not edited (the variable would have no effect until the compose file passes it).

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | One engine module; the API start that stores the map is not touched. No skill code. |
| 2 | .env for secrets | ❌ | The setting is no secret; no env file is edited. |
| 3 | models.yaml single source of truth | ❌ | No model is named. `safe_prompt_tokens` is read from the catalog for the argument only. |
| 4 | Docker-first | ✅ | Tests in the host venv and under both production library sets. No compose change. |
| 5 | aria_memories only writable path | ❌ | Nothing is written. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is edited; `AGENTS.md` is read by the tests. |

Decision 0: additive. She gets back what the declarations give her; nothing is withdrawn; no gate. The limit is one setting with one definition. No schema, no store. No text enters a prompt except the tool schemas of skills she is already declared to hold.

## Dependencies
- None blocks this ticket. **S-151** (the isolated branch and its tests) is in the baseline and is not touched.
- **S-277** carries the notice line. **S-169 / S-271** (what is sent per call) may replace the limit by a token bound.
- **The operator** passes `ARIA_MAX_SKILLS_PER_AGENT` in the compose file only if another value is wanted.

## Verification
Run from the root of the clone; the interpreter is the host venv of the live checkout.
```bash
# 1. The new tests and the tests of the edited module.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest \
  tests/unit/test_skill_list_is_stable.py tests/unit/test_isolated_agent_and_drafts.py tests/unit/test_isolated_agent_gets_no_memory.py \
  tests/unit/test_cron_jobs_agents_hold_their_tools.py tests/unit/test_delegate_transcript.py tests/unit/test_tool_contracts.py \
  tests/unit/test_prompt_docs_registered_tools.py -o addopts="" -q -p no:cacheprovider
# EXPECTED last line contains: 160 passed

# 2. What she holds at the default, and what falls off at the old limit, under four hash seeds.
WIRE="
import logging; logging.disable(logging.CRITICAL)
from pathlib import Path
from agents_sync import _parse_agents_md
from aria_engine.tool_registry import ToolRegistry
r = ToolRegistry(); r.discover_from_manifests(Path('aria_skills'))
agents = _parse_agents_md(Path('aria_mind/AGENTS.md').read_text(encoding='utf-8'))
m = r.build_agent_skill_map([{'agent_id': a['agent_id'], 'focus_type': a['focus_type'], 'skills': a['skills'], 'isolated': a['isolated']} for a in agents])
four = ('hourly_goals', 'performance', 'pipeline_skill', 'schedule')
print(r.MAX_SKILLS_PER_AGENT, len(m['aria']), len(r.get_tools_for_llm(filter_skills=m['aria'])), [s for s in four if s not in m['aria']], m['publisher'])"
PYTHONPATH=.:src/api ~/aria/.venv/bin/python -c "$WIRE" 2>/dev/null
# EXPECTED: 30 26 202 [] ['input_guard', 'moltbook', 'social', 'x']
for seed in 0 1 2 3; do ARIA_MAX_SKILLS_PER_AGENT=25 PYTHONHASHSEED=$seed PYTHONPATH=.:src/api ~/aria/.venv/bin/python -c "$WIRE" 2>/dev/null; done
# EXPECTED four times: 25 25 197 ['hourly_goals'] ['input_guard', 'moltbook', 'social', 'x']

# 3. The whole host suite, the architecture check, and both production library sets.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/unit tests/skills \
  tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py -o addopts="" -q -p no:cacheprovider
# EXPECTED last line contains: 1575 passed, 2 skipped   (with S-236 before it: 1562 passed, 2 skipped)
~/aria/.venv/bin/python tests/check_architecture.py | tail -3
# EXPECTED: 0 errors, 206 warnings (as at the baseline)
~/.aria_clones/run_suite.sh engine "$PWD" S-292; ~/.aria_clones/run_suite.sh api "$PWD" S-292
# EXPECTED twice: 1529 passed, 6 skipped … / failing ids: 0

# 4. BEFORE THE OWNER'S RESTART (the lead's step, read-only): what her row holds today.
#    SELECT agent_id, jsonb_array_length(skills) AS n, skills FROM aria_engine.agent_state ORDER BY n DESC LIMIT 3;
#    EXPECTED: aria with 25. Note which of the four it lacks, and every name outside the 26 of the test file
#    (Root Cause 4 expects `sandbox`).

# 5. AFTER THE RESTART (the lead's steps).
docker logs aria-api --since 10m 2>&1 | grep -E "Skill auto-wire|trimming"
# EXPECTED: "Skill auto-wire: 1 agents updated, N agents mapped" and no line with "trimming".
#    The same query as in 4: aria holds 26 (27 with `sandbox`), the four included; `publisher` holds 4, as before.
#    Her first work cycle answers as usual. A provider error that names `tools` would mean the provider refuses
#    202 schemas (it accepts 196 to 200 today; this could not be tried without a model call): roll back.
#    Her use of the four, for the record of what the random cut cost her:
#    SELECT tool_name, success, count(*) FROM aria_data.skill_invocations WHERE created_at > now() - interval '30 days'
#      AND skill_name IN ('schedule', 'performance', 'pipeline_skill', 'hourly_goals') GROUP BY 1, 2 ORDER BY 1;
```
The implementing agent runs steps 1 to 3. Steps 4 and 5 are the lead's.

## Rollback
`git revert <the commit of this ticket>`, then `docker restart aria-api` under the deploy rule: the limit is 25 again and the cut is random again. To keep the fix and return to 25 skills, pass `ARIA_MAX_SKILLS_PER_AGENT=25` to `aria-api` instead: `hourly_goals` then falls off at every start. Nothing is stored except each agent's skill list, which every start rewrites.

## Prompt for Agent
You implement S-292 in the clone you were given (a copy of the repository without a remote). Change code, documents and tests only. Restart nothing, make no HTTP request, run no model call, query no database.

**Read first**
- `aria_engine/tool_registry.py` lines 598-703 (`build_agent_skill_map` and the constants above it) and 705-721 (`_resolve_deps`).
- `src/api/main.py` lines 184-219 (the start reads each agent's stored list, computes the map and stores it).
- `aria_skills/HOW_TO_ADD_A_SKILL.md` lines 115-150; `aria_mind/AGENTS.md` (the `yaml` block of each agent).
- `tests/unit/test_cron_jobs_agents_hold_their_tools.py` lines 27-37 (how a test computes the wiring).

**Steps**
1. Fix 1: add `_max_skills_per_agent` and replace the constant's value, as printed. Keep the name `MAX_SKILLS_PER_AGENT`.
2. Fix 2: sort the cut by `_trim_rank`; name the trimmed skills in the warning; add rule 9 to the docstring.
3. Fix 3: the three lines of `HOW_TO_ADD_A_SKILL.md` and the row in `stacks/brain/ENV.md`.
4. Fix 4: create the test file. The process test must run the wiring in separate processes with different `PYTHONHASHSEED` values: inside one process the defect does not show.
5. Run Verification 1 to 3 and compare with the expected output. Commit with the title above.

**Do not** change which skills an agent gets (rules 1 to 8), the isolated branch, `_resolve_deps`, `src/api/main.py`, a manifest, the compose file or `.env.example`. If a BEFORE block does not match, stop and report what the line holds.

**Constraints that apply:** (1) the engine module only. (4) tests in the host venv with explicit paths and under both production library sets; never `pytest tests/`; no docker or compose command. (6) nothing under `aria_mind/` is edited. Never read or print `.env`, `stacks/brain/.env` or `stacks/brain/secrets/`.

**Deploy rule (owner's action):** with batch 1, outside 17:30 to 19:00 UTC and with no job running: Verification 4, `docker restart aria-api`, Verification 5. The notice of the batch (S-277) carries the line of Fix 5.
