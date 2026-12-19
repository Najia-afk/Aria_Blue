# S-284: No write tool answers "ok" when nothing was stored
**Epic:** E13 — Sprint 12 | **Priority:** P0 | **Points:** 3 | **Phase:** 1 (deploy batch 1, no schema change)
**Status:** Implemented in clone `b1-g`, branch `s12/b1-g`, commit `ac95bfd` (written and built 2026-12-18; council item A-11; first rule of the programme: no data is lost). Not deployed.

## What this changes for Aria
- When a write could not be stored, the tool says so: a failure that names what was NOT stored, why (the API's status and its own sentence) and what she can do next. Until now twelve tools answered "ok" although nothing was stored (ten of them from a copy kept in the process), and the goal, sprint item, review or entity was gone at the next restart.
- Answers that can now be a failure where they were "ok": `goals__create_goal`, `goals__update_goal`, `goals__add_subtask`, `goals__complete_subtask`, `knowledge_graph__add_entity`, `knowledge_graph__add_relation`, `performance__log_review`, `hourly_goals__set_goal`, `hourly_goals__complete_goal`, `hourly_goals__clear_past_goals`, `sprint_manager__sprint_plan`, `sprint_manager__sprint_prioritize`; and, through two goal routes, `api_client__update_goal` (a call that holds nothing to store) and `api_client__update_hourly_goal` (an id that does not exist).
- Unchanged: every tool name, every argument, and the answer of a write the API confirmed (same keys, same values). Read tools are not touched. Nothing is withdrawn; no rule and no gate is added.
- Two arguments were never stored and now refuse the call before anything is sent, with the next step: `parent_id` of `goals__create_goal` and `notes` of `goals__update_goal`. The tool list says so in their descriptions.
- The failure of any generic `api_client` write now carries the route's own sentence (for example "This goal is on hold. Only the operator can resume it; work on another goal.") instead of an internal address.
- Baseline for every line number and BEFORE text below: branch `s12/b1-g` at `77151a2` (tag `pre-s12-programme` plus S-288, S-282, S-144, S-150, S-281, S-151, S-216), read on 2026-12-18.

## Problem
A write tool answers `success: true` although the API stored nothing. Found by reading every `SkillResult.ok` inside an `except` handler, every awaited API write whose result is discarded, the write tools of the 45 manifests and every write route of `src/api/routers/goals.py`.
### A. Skills that keep the write in the process and answer "ok" (fixed here)
| # | Tool | Where | What happens |
|---|---|---|---|
| 1 | `goals__create_goal` | `aria_skills/goals/__init__.py:101-102`, `:113-116` | The goal is put in `self._goals` before the call; when `POST /goals` fails the handler answers `SkillResult.ok(goal)` with an id (`goal_<n>`, `:83-84`) that exists nowhere |
| 2 | same, `parent_id` and extra arguments | `:95`, `:112`; `:62` | `parent_id` is sent and echoed in the answer, but `POST /goals` has no such field (`src/api/schemas/requests.py:35-49`); `**kwargs` are dropped unseen |
| 3 | `goals__update_goal` | `:163-193`; `notes` at `:153-154` | On failure the process copy is edited and returned as ok; without a copy the answer is "Goal not found", which is false. `notes` goes to a route that has no such field (`requests.py:52-64`) |
| 4 | `goals__add_subtask` | `:398`, `:402-409` | `POST /goals/{id}/subtasks` does not exist in `src/api/routers/goals.py`: the call always fails; "ok" for a goal created in this process, else "Parent goal not found" |
| 5 | `goals__complete_subtask` | `:415-418`, `:422-435` | Same: no such route |
| 6 | `knowledge_graph__add_entity` | `aria_skills/knowledge_graph/__init__.py:79-82` | `self._entities[...] = entity`, then ok. Called every day by `social_brief` (`aria_mind/cron_jobs.yaml:131`) |
| 7 | `knowledge_graph__add_relation` | `:108-117` | `self._relations.append(rel)`, then ok |
| 8 | `performance__log_review` | `aria_skills/performance/__init__.py:82-86` | `self._logs.append(log)`, then ok. The call cannot succeed today: the skill sends `period` (`:69`), the route reads `review_period` (`requests.py:154`; NOT NULL at `src/api/db/models.py:361`) |
| 9 | `hourly_goals__set_goal` | `aria_skills/hourly_goals/__init__.py:83-89` | Kept in `self._hourly_goals`, then ok. The call cannot succeed today: the skill sends `hour`, `goal`, `priority` (`:70-72`), the route reads `hour_slot`, `goal_type`, `description` (`requests.py:75-77`; NOT NULL at `models.py:220-222`) |
| 10 | `hourly_goals__complete_goal` | `:144-152` | Completes the process copy, then ok |
| 11 | `hourly_goals__clear_past_goals` | `:191-204` | Never calls the API: it empties the process copy and answers `cleared: n` |
| 12 | `sprint_manager__sprint_plan`, `sprint_prioritize` | `aria_skills/sprint_manager/__init__.py:51-53`, `:106-108` | A failed goal is recorded as `success: false`, and the answer is `SkillResult.ok` even when no goal was changed |
### B. Goal routes that answer 200 with nothing stored (fixed here)
| # | Route | Where | What happens |
|---|---|---|---|
| 13 | `PATCH /goals/{goal_id}` | `src/api/routers/goals.py:446`, `:470`, `:482` | `response = {"updated": True}` is built first; when the body holds no field the route stores (`{}`, only `notes`, only `deliverable_path`) `if values:` is skipped and `updated: true` is returned, also for a goal that does not exist |
| 14 | `PATCH /hourly-goals/{goal_id}` | `:571-572`, `:576-578` | No `rowcount` check: `updated: true` for an id that does not exist. A body without `status` writes NULL into `status` |
### C. Why the reason never reached her
The generic write verbs of the client put `str(exception)` into the failure (`aria_skills/api_client/__init__.py:1418`, `:1426`, `:1434`, `:1442`): the status phrase, the internal address of the API and a link to a web page, never the `detail` the route wrote. The fallbacks hid even that.

## Root Cause
1. **The fallback was written as a feature.** TICKET-12 ("eliminate in-memory stubs", line 6 of each of the four skill files) put an API call in front of each stub and kept the stub as `# fallback cache` (`goals/__init__.py:28`). Each handler logs "using fallback" and answers `SkillResult.ok`, so a lost write and a stored one look the same to her.
2. **The fallback hid payloads the routes never accepted** (rows 4, 5, 8, 9 fail on every call). `aria_skills/schedule/__init__.py:101-108` already holds the right pattern for one tool ("No in-memory fallback: a job the scheduler API did not store never runs"); it was not applied to the others.
3. **A batch reports its bookkeeping, not its result** (row 12). **Two routes build the answer before the write** (rows 13, 14).
4. S-144 gave the client `_stored_or_fail` and `_unknown_arguments`; these skills call the generic verbs and never pass through them.

## Fix (as built)
One rule, one place for the wording: a write tool answers success only when the API confirmed the write. No store, queue or file is added; `goals` keeps its copy for reads, filled only after the confirmation.
### 1. `aria_skills/api_client/__init__.py` — the reason and the sentence, beside the S-144 helpers
Lines 10-11: `import logging` is added after `import asyncio`, `import re` after `import os`. **NEW**, after line 287 (the end of `_unknown_arguments`):
```python
    @staticmethod
    def _failure_reason(exc: Exception) -> str:
        """S-284: why an API call failed, in words for a tool answer.

        The status and the first line of the reason the route wrote. Never the URL or a host name,
        and nothing from a 5xx body, which can hold a database message.
        """
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
        if not isinstance(status, int):
            if HAS_HTTPX and isinstance(exc, httpx.HTTPError):
                return f"the API could not be reached ({type(exc).__name__})"
            return str(exc) or type(exc).__name__
        if status >= 500:
            return f"the API failed (HTTP {status})"
        try:
            detail = response.json().get("detail")
        except Exception:
            detail = None
        if isinstance(detail, list):  # request validation: one entry per field
            detail = "; ".join(
                f"{'.'.join(str(part) for part in (item.get('loc') or ())[1:]) or 'request'}: {item.get('msg')}"
                for item in detail if isinstance(item, dict)
            )
        if not (isinstance(detail, str) and detail.strip()):
            return f"the API answered HTTP {status}"
        return f"the API answered HTTP {status}: {detail.strip().splitlines()[0][:300]}"

    _RETRY_OR_CORRECT = (
        "What you can do: if the reason names a problem with the call, correct it and call again; "
        "otherwise call again later."
    )

    @staticmethod
    def _not_stored(what: str, outcome: Any, next_step: str = "") -> str | None:
        """S-284: the failure a write tool answers when the API did not confirm the write; None when it did.

        ``outcome`` is the result of the API call, or the exception it raised. The text names what
        was not stored, why (the API's status and own reason) and what to do next. The caller keeps
        no copy in the process: a write that is not confirmed is never reported as saved.
        """
        if isinstance(outcome, Exception):
            why = AriaAPIClient._failure_reason(outcome)
        elif outcome:
            checked = AriaAPIClient._stored_or_fail("store it", getattr(outcome, "data", outcome))
            if checked.success:
                return None
            why = checked.error.removeprefix("Failed to store it: ")
        else:
            why = getattr(outcome, "error", None) or "the API gave no reason"
        why = re.sub(r"^(POST|PATCH|PUT|DELETE) \S+ failed: ", "", str(why)).rstrip(". ")
        logging.getLogger("aria.skills.api_client").warning("Write not stored: %s (%s)", what, why)
        return (
            f"{what} was NOT stored: {why}. No copy of it was kept. "
            f"{next_step or AriaAPIClient._RETRY_OR_CORRECT}"
        )
```
| Line | BEFORE | AFTER |
|---|---|---|
| 546 | `return SkillResult.fail(f"Failed to update hourly goal: {e}")` | `return SkillResult.fail(self._artifact_error("update hourly goal", e))` |
| 1418 | `return SkillResult.fail(f"POST {path} failed: {e}")` | `return SkillResult.fail(f"POST {path} failed: {self._failure_reason(e)}")` |
| 1426, 1434, 1442 | the same line for `PATCH`, `PUT`, `DELETE` | the same change |

`get` (line 1398) is not changed: reads are not in scope. `_not_stored` returns a text, like `_unknown_arguments`: a failed `SkillResult` is falsy, so `if refused := ...` on a result would never fire. It is private so that no catalog lists it as a function of the skill.
### 2. Four skills — the same change at nine places (shown once, for `add_entity`, `knowledge_graph/__init__.py:70-82`)
```python
        what = f"Entity '{name}' ({entity_type})"
        try:
            result = await self._api.post("/knowledge-graph/entities", data=entity)
            if refused := AriaAPIClient._not_stored(what, result):
                return SkillResult.fail(refused)
            # ... the success lines are unchanged ...
        except Exception as e:
            return SkillResult.fail(AriaAPIClient._not_stored(what, e))
```
BEFORE, the check was `if not result: raise Exception(result.error)`, and the handler logged "using fallback", wrote the process store and returned `SkillResult.ok(...)`.
| Tool | Lines replaced | `what` | Next step |
|---|---|---|---|
| `goals` `create_goal` | `goals/__init__.py:101-116` | `Goal '{title}'` | default. `self._goals[goal_id] = goal` moves from before the call to after the confirmation; `_log_usage(..., False)` on failure |
| `update_goal` | `:153-193` | `The update of goal {goal_id}` | default. Lines 153-154 (`notes` into the body) are removed |
| `add_subtask` / `complete_subtask` | `:397-409` / `:414-435` | `Subtask '{title}' of goal {parent_id}` / `The completion of subtask {subtask_id} of goal {parent_id}` | `_NO_SUBTASKS` |
| `knowledge_graph` `add_entity` / `add_relation` | `:70-82` / `:100-117` | above / `Relation {from_entity} -[{relation}]-> {to_entity}` | default |
| `performance` `log_review` | `performance/__init__.py:76-86` | `The performance review for {period}` | `_KEEP_AS_FILE` |
| `hourly_goals` `set_goal` / `complete_goal` | `hourly_goals/__init__.py:77-89` / `:139-152` | `The hourly goal for hour {hour}` / `The completion of hourly goal {goal_id}` | `_KEEP_AS_GOAL` / default |

In each file the import becomes `from aria_skills.api_client import AriaAPIClient, get_api_client` (`goals:11`, `knowledge_graph:13`, `performance:11`, `hourly_goals:11`), and the comment `# fallback cache` (`goals:28`, `knowledge_graph:29-30`, `performance:26`, `hourly_goals:26`) now says what the store is: confirmed goals in `goals`, a read fallback that is never written in the three others. Three class constants, placed after the class docstring:
- `goals` `_NO_SUBTASKS = "What you can do: the API has no place for subtasks of a goal. Create the step as its own goal with api_client__create_goal and name the parent goal in its description."`
- `performance` `_KEEP_AS_FILE = "What you can do: call again later; if it fails the same way, keep the review in a file with api_client__write_artifact."`
- `hourly_goals` `_KEEP_AS_GOAL = "What you can do: call again later; if it fails the same way, keep the item as a goal with api_client__create_goal."`
### 3. `aria_skills/goals/__init__.py` — two arguments that cannot be stored, and `hourly_goals__clear_past_goals`
Inserted before line 78 (`# Check active goal limit`) and before line 140 (`update_data: dict[str, Any] = {}`); the two docstring lines (`:72`, `:135`) say "Not stored (...); a call that passes it is refused":
```python
        # S-284: a goal has no parent link and no field for an unknown argument; neither is dropped unseen.
        if parent_id:
            return SkillResult.fail(
                "create_goal was not run and nothing was written: a goal has no parent link, so parent_id "
                "cannot be stored. Call again without parent_id and name the parent goal in the description or in tags."
            )
        if refused := AriaAPIClient._unknown_arguments(self.create_goal, kwargs):
            return SkillResult.fail(refused)
        # update_goal, before line 140:
        if notes:
            return SkillResult.fail(
                "update_goal was not run and nothing was written: a goal has no notes field, so notes cannot "
                "be stored. Call again without notes; to keep the text, put it in the goal's description "
                "with api_client__update_goal."
            )
```
`aria_skills/hourly_goals/__init__.py:192-204` (from the docstring to the closing `})`) becomes the docstring `"""Clear goals from past hours. No API route deletes hourly goals, so nothing can be cleared."""` and `return SkillResult.fail("No hourly goal was cleared: the API has no route that deletes hourly goals, so the stored goals are unchanged. What you can do: mark a goal done with hourly_goals__complete_goal.")` (two source lines).
### 4. `aria_skills/sprint_manager/__init__.py` — a batch is a success only when every write was confirmed
Line 53 `return SkillResult.ok({"sprint": sprint_name, "assigned": results})` becomes `return self._batch_answer(f"The assignment to sprint '{sprint_name}'", {"sprint": sprint_name, "assigned": results}, results)`; line 108 the same with `f"The new order of column '{column}'"` and `{"column": column, "reordered": results}` (each wrapped over three lines). **NEW** before line 29 (`sprint_status`):
```python
    @staticmethod
    def _batch_answer(what: str, data: dict, results: list[dict]) -> SkillResult:
        """S-284: success only when the API confirmed every write of the batch.

        Otherwise a failure that names the goals not changed; ``data`` keeps the result of each goal.
        """
        from aria_skills.api_client import AriaAPIClient
        failed = [r for r in results if not r["success"]]
        if not failed:
            return SkillResult.ok(data)
        refused = AriaAPIClient._not_stored(
            f"{what} for {len(failed)} of {len(results)} goals ({', '.join(str(r['goal_id']) for r in failed)})",
            Exception(failed[0]["error"]),
            "What you can do: the goals with success false in the answer were not changed; "
            "correct their ids or call again for those goals only.",
        )
        return SkillResult(success=False, data=data, error=refused)
```
### 5. `src/api/routers/goals.py` — the answer depends on the write
In `update_goal`, after line 481 (`await db.commit()`, the last line of `if values:`) and before `return response`; then in `update_hourly_goal`:
```python
    else:
        # S-284: a request with nothing to store is not "updated", whether or not the goal exists.
        raise HTTPException(
            status_code=422,
            detail=(
                "Goal not updated: the request holds no field this route stores "
                f"({', '.join(UpdateGoal.model_fields)})."
                + (" deliverable_path was checked and is not stored by itself." if "deliverable" in response else "")
            ),
        )
    # update_hourly_goal, after line 571 (status = body.status):
    if status is None:
        # S-284: without a status there is nothing to store; writing NULL is not an update.
        raise HTTPException(
            status_code=422,
            detail="Hourly goal not updated: the request holds no status, the only field this route stores.",
        )
    # in place of line 576 (the same statement without "result = "):
    result = await db.execute(update(HourlyGoal).where(HourlyGoal.id == goal_id).values(**values))
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail=f"Hourly goal {goal_id} not found; nothing was updated.")
```
### 6. Manifests — what the tool list tells her (the `description` value only; no tool or argument removed)
| File:line | BEFORE | AFTER |
|---|---|---|
| `aria_skills/goals/skill.json`:77 | `Optional parent goal ID for subtasks` | `Not stored: a goal has no parent link. A call that passes it is refused and nothing is written; name the parent goal in the description or in tags.` |
| :116 | `Progress notes` | `Not stored: a goal has no notes field. A call that passes it is refused and nothing is written; put the text in the description with api_client__update_goal.` |
| :158 | `Add a subtask to an existing goal.` | `Add a subtask to an existing goal. Not stored at present: the API has no place for subtasks, so the answer is a failure that says so. Create the step as its own goal with api_client__create_goal.` |
| :183 | `Mark a subtask as completed.` | `Mark a subtask as completed. Not stored at present: the API has no place for subtasks, so the answer is a failure that says so.` |
| `aria_skills/hourly_goals/skill.json`:95 | `Clear completed or expired hourly goals from past periods.` | `Clear completed or expired hourly goals from past periods. Not available at present: the API has no route that deletes hourly goals, so the answer is a failure and nothing changes.` |
### 7. Tests (every row: one case where the API fails or answers "not stored", one where it stores and the answer is what it was)
- **NEW** `tests/unit/test_goal_write_truth.py` (15): the two routes (422, 404, and 200 `{"updated": True}` when a row was written); and three cases through the layers, skill → real client → route in-process: the route's reason reaches the tool answer, a database refusal (HTTP 500) is a failure without the database message, a stored write answers as before.
- `tests/skills/test_api_client.py` (+25 cases): `_failure_reason` through the four verbs (403, 404, 422 list, 409 with SQL on a second line, 500, unreachable, open circuit; never the address) and on odd failures (a body that is not JSON, an exception without text), `_not_stored` (failed result, 2xx "not stored" body, exception, `None`; `None` when confirmed; one log line), `update_hourly_goal`.
- `tests/skills/test_goals.py`, `test_knowledge_graph.py`, `test_performance.py`, `test_hourly_goals.py`, `test_sprint_manager.py`: the eleven tests that asserted the fallback are replaced by cases with three kinds of unconfirmed write (an exception, a failed result, a 2xx body that says `skipped`), each asserting the name of what was not stored and that the process copy is untouched; success cases assert the exact answer. `tests/test_workflows.py::test_goal_subtask_lifecycle` (outside the host suite) asserted the fallback and is rewritten the same way. `hourly_goals__clear_past_goals` has no success case: nothing can be cleared. On the baseline code 63 of the 164 cases of these seven files fail and every success case of a tool or route passes; with the fix all pass.
### Not changed, on purpose
- Read tools, including the fallbacks that read the process stores (`goals/__init__.py:203-216`, `:337-351`, `:367-381`, `:479-499` and the like): out of scope. After this ticket those stores hold only confirmed goals (`goals`) or nothing.
- The payloads of rows 8 and 9 and the missing routes of rows 4 and 5: each needs a decision on what is stored (Follow-up 1 to 3). The truthful answer comes first, and its next step names a tool that works.
- `aria_skills/schedule/__init__.py:155-253`: `enable_job`, `disable_job`, `delete_job`, `mark_job_run` are not in the manifest and their fallback store is never filled since `create_job` stopped writing it, so they cannot answer ok. `aria_skills/pipelines/health_and_report.yaml:24-29` passes `details` to `goals.create_goal`, which is now refused; the step cannot be reached (`health.analyze_report` does not exist).

## Follow-up (found, not fixed here)
1. **`performance__log_review` cannot store** (`performance/__init__.py:68-74` against `requests.py:152-157`, `operations.py:405-415`, `models.py:361-364`: key `period`, and lists sent to Text columns). `api_client__create_performance_log` fails as well when it carries text (the schema wants lists).
2. **Hourly goals cannot be created by any tool**: `CreateHourlyGoal.hour_slot` is `str` (`requests.py:75`) and the column is Integer (`models.py:220`); `api_client__create_hourly_goal` sends an int (422), `hourly_goals__set_goal` sends other keys (500). `get_current_goals` sends `hour`, which `GET /hourly-goals` ignores (`goals.py:540-549`). B-38 lists these tools for retirement.
3. **Subtasks and sprints have no route**: `goals__add_subtask`, `goals__complete_subtask`; `sprint_manager__sprint_create` posts to `/goals/sprints` (`sprint_manager/__init__.py:126`) and always fails, truthfully (B-39).
4. **Skills whose only store is the process**, answering ok for work that ends at the restart: `research` (`research/__init__.py:74`; `_save_project_to_api` at `:473-483` posts `type` and `data` to `POST /memories`, which stores the key with an empty value, and discards the result), `brainstorm` (`:101`), `community` (`:31-33`), `portfolio` (`:25-26`), `data_pipeline` (`:59`), `fact_check` (`:23-24`), the model registry of `experiment` (`:29`, `:206-252`). They need a store, which this ticket may not add.
5. **Other routes, same class**: `POST /activities` answers 200 `created: false` in the `six_hour_review` cooldown (`activities.py:887-893`) and `api_client__create_activity` answers ok (`api_client/__init__.py:137-156`); `DELETE /memories/{key}` answers `deleted: true` for a key that does not exist (`memories.py:834-838`); `PATCH /sessions/{id}` answers `updated: true` with nothing to write or no such session (`sessions.py:207-227`). The 409 of the two graph routes puts the database message into `detail` (`knowledge.py:335-338`, `:364-367`).
6. **Unchecked side writes**: `conversation_summary` (`:251-256`) and `sentiment_analysis` (`:816-818`, `:852-854`) discard the result of `store_memory_semantic`. `aria_skills/api_client/__init__.py:2266-2280` (`sprint_plan`, an alias no manifest names) has the batch pattern of row 12. `logged_method` records `success=True` in the activity log for a tool that answered a failure (`aria_skills/base.py:525-537`).
7. **Out of scope by decision (S-152, S-167, GraphQL)**: `aria_skills/social/__init__.py:208-211` (`create_post`), `:326-333` (`publish_post`), `:371-377` (`delete_post`) fall back to `self._posts` and answer ok; `src/api/routers/social.py:163` answers 200 `{"created": False, "skipped": True}`; `aria_skills/x/__init__.py:416-425` and `aria_skills/moltbook/__init__.py:177-182` do not check the write of the published record; `aria_skills/agent_manager/__init__.py:523`, `:557` discard a session delete; `src/api/gql/resolvers.py:580-599` (`resolve_update_goal`) writes nothing for an input without status, progress or priority and answers with the goal.
8. **Read, reported as asked**: `goals__list_goals(priority=N)` sends `priority` to `GET /goals`, which has no such parameter (`goals/__init__.py:264-265`, `:269`; `goals.py:87-92`), then filters the page of `limit` rows (`:313-314`, cut at `:320`; `tag` the same at `:316-317`): it can return nothing for a priority that has goals. Also `goals__create_goal` counts the goals this process created, not the active goals in the store (`:79-81`), and raises on a `due_date` given as text, as its manifest asks (`:94`).

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Skills call `api_client` only; the wording lives in `api_client`. No SQL or ORM in a skill, no skill calls a skill. The route answers an error status when nothing was stored. |
| 2 | .env for secrets | ❌ | No secret, no setting. |
| 3 | models.yaml single source of truth | ❌ | No model involved. |
| 4 | Docker-first | ✅ | Tests in the host venv and under the container library versions; deploy is a named restart of `aria-api` and `aria-engine`. No compose change. |
| 5 | aria_memories only writable path | ❌ | Nothing is written there. No store, queue or file is added. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is touched. |

Decision 0: additive. Nothing is withdrawn and no gate is added; only answers that were false become failures, and each says what she can do. No schema change: no table, column or constraint. Text that reaches a prompt (five manifest descriptions, the failure sentences) is written by the server; the route's `detail` is passed as one line of at most 300 characters.

## Dependencies
- **S-144** must be in the tree first: this ticket uses its `_stored_or_fail` and `_unknown_arguments`.
- **Same files, same batch**: S-216 (`goals.py:93`) and S-236 (`list_goals` and `api_client/skill.json`) edit other lines. S-152 and S-167 own `aria_skills/social/`, `x/`, `moltbook/`, `src/api/routers/social.py` and `aria_skills/agent_manager/`: not touched. Their skills receive the cleaner failure text of the generic verbs; none parses it.
- **S-277** carries the notice lines (one per tool, in the reply of the implementing agent). **S-225** receives Follow-up 8; the ticket module (B-38, B-39) Follow-up 1 to 3. Either restart order is safe: an old skill on the new route falls back as before; a new skill on the old route gets today's `updated: true`.

## Verification
```bash
# 1. From the root of the clone, with the host venv of the live checkout: the ticket's tests and the tests of every file edited.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest \
  tests/unit/test_goal_write_truth.py tests/skills/test_goals.py tests/skills/test_knowledge_graph.py \
  tests/skills/test_performance.py tests/skills/test_hourly_goals.py tests/skills/test_sprint_manager.py \
  tests/skills/test_api_client.py tests/skills/test_api_client_artifacts.py tests/unit/test_memory_write_refusal.py \
  tests/unit/test_goal_hold_gate.py tests/unit/test_goal_deliverable_gate.py tests/unit/test_goal_body_scan.py \
  tests/unit/test_goal_list_order.py tests/unit/test_tool_contracts.py -o addopts="" -q -p no:cacheprovider
# EXPECTED last line contains: 257 passed
# 2. No write tool of the five skills answers ok from an except handler (only read tools are left).
~/aria/.venv/bin/python -B -c "
import ast
for skill in ('goals', 'hourly_goals', 'knowledge_graph', 'performance', 'sprint_manager'):
    tree = ast.parse(open(f'aria_skills/{skill}/__init__.py').read())
    print(skill, sorted({fn.name for fn in ast.walk(tree) if isinstance(fn, ast.AsyncFunctionDef)
          for t in ast.walk(fn) if isinstance(t, ast.Try) for h in t.handlers for r in ast.walk(h)
          if isinstance(r, ast.Return) and isinstance(r.value, ast.Call) and getattr(r.value.func, 'attr', '') == 'ok'}))"
# EXPECTED: goals ['get_goal', 'get_next_actions', 'get_summary', 'list_goals'] / hourly_goals ['get_current_goals', 'get_day_summary']
#           knowledge_graph ['get_entity', 'query'] / performance ['get_reviews'] / sprint_manager []
# 3. Whole host suite, architecture check, and the suite under production's library versions.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/unit tests/skills \
  tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py -o addopts="" -q -p no:cacheprovider
# EXPECTED last line contains: 1340 passed
~/aria/.venv/bin/python tests/check_architecture.py | grep Summary     # EXPECTED: 0 errors
~/.aria_clones/run_suite.sh engine "$PWD" s284; ~/.aria_clones/run_suite.sh api "$PWD" s284
# EXPECTED, twice: 1337 passed, 1 skipped ... / failing ids: 0
# 4. AFTER THE OWNER'S RESTART (owner's step). No HTTP request and no database access: the route raises before any query.
docker exec aria-api python -c "
import asyncio, fastapi
from routers.goals import update_hourly_goal
from schemas.requests import UpdateHourlyGoal
from aria_skills.api_client import AriaAPIClient
try: asyncio.run(update_hourly_goal(goal_id=1, body=UpdateHourlyGoal(), db=None))
except fastapi.HTTPException as e: print(e.status_code, e.detail)
print(AriaAPIClient._not_stored('Goal X', Exception('probe')))" 2>/dev/null
# EXPECTED: 422 Hourly goal not updated: the request holds no status, the only field this route stores.
#           Goal X was NOT stored: probe. No copy of it was kept. What you can do: if the reason names a problem with the call, correct it and call again; otherwise call again later.
```
In her first cycles after the deploy, failures of `performance__log_review` and `hourly_goals__set_goal` are expected where there were none: those writes were never stored (Follow-up 1, 2). `tests/test_workflows.py::test_schedule_job_execution_flow` fails before and after this ticket (it expects the removed schedule fallback); it is outside the host suite.

## Rollback
Revert the S-284 commit on the integration branch (`git revert <commit>`); do not restore whole files from the tag, other tickets of the batch edit them. Then `docker restart aria-api aria-engine` under the deploy rule. No schema and no data change: rows written while the fix was live are real writes, and a write it refused was never stored before either.

## Prompt for Agent
You implement S-284 in the clone you were given (a copy of `~/aria` without a remote), on top of S-144. Change code, manifests and tests only. Restart nothing, make no HTTP request, run no model call, write nothing to the database.
- **Read first**: `aria_skills/api_client/__init__.py` lines 265-287 (`_stored_or_fail`, `_unknown_arguments`), 1391-1442 (generic verbs) and 1903-1923 (`_artifact_error`); the write tools named in Problem A in `aria_skills/goals/`, `knowledge_graph/`, `performance/`, `hourly_goals/`, `sprint_manager/`; `aria_skills/schedule/__init__.py` lines 95-108 (the pattern to follow); `src/api/routers/goals.py` lines 436-482 and 567-578; `tests/unit/test_memory_write_refusal.py` and `tests/unit/test_goal_hold_gate.py` (how the routes are tested).
- **Step 1**: Fix 1, the two helpers and the one-line edits in `api_client`. `_not_stored` returns a text or `None`; never return a failed `SkillResult` from it (it is falsy).
- **Step 2**: Fix 2 to 4. In each write tool of Problem A call `_not_stored` on the result and in the `except` handler; delete every line that writes a process store on failure; keep the success lines as they are.
- **Step 3**: Fix 5 and 6, the two routes and the five manifest descriptions. **Step 4**: Fix 7, the tests; run Verification 1 to 3 and compare with EXPECTED. Verification 4 is the owner's, after the restart.
- **Do not** edit `aria_skills/social/`, `aria_skills/x/`, `aria_skills/moltbook/`, `aria_skills/agent_manager/`, `src/api/routers/social.py`, any read tool, any file under `aria_mind/`, a schema or a model. Do not add a store, a queue or a file, and do not repair the payloads of Follow-up 1 to 3. If a BEFORE text does not match, apply the same change at the new place and report it.
- **Constraints that apply**: 1 (skills → `api_client` → route; no SQL in a skill) and 4 (host venv with explicit paths, never `pytest tests/`, no docker or compose command).
- **Deploy rule (owner's action)**: with batch 1, outside 17:30 to 19:00 UTC and with no job running: `docker restart aria-api aria-engine`. Then Verification 4; the notice of the batch (S-277) carries one line per tool named in "What this changes for Aria".
