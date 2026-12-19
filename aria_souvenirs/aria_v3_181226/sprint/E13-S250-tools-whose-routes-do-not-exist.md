# S-250: No registered tool calls a route that does not exist
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 5 | **Phase:** 1 (deploy batch 1, no schema change)
**Status:** Implemented in clone `b1-k`, branch `s12/b1-k`, commit `57abeb8` (one commit on top of S-284, `fb331a0`; written and built 2026-12-18). Not deployed.

## What this changes for Aria
- **Five tools that could never store or read now work.** `performance__log_review` and `hourly_goals__set_goal` sent keys their routes do not read; `api_client__create_performance_log` and `api_client__create_hourly_goal` sent what their manifests declare (text, an integer hour) to routes that refused it; `performance__get_improvement_summary` read a key the route does not answer and was always empty. The answer of a stored hourly goal now carries its `id`, so `hourly_goals__complete_goal` can follow without a list call.
- **Four tools that cannot work without a new store answer before anything is sent**, with what they cannot do and the call that does the closest thing: `goals__add_subtask`, `goals__complete_subtask`, `sprint_manager__sprint_create`, `hourly_goals__clear_past_goals`. The first three made a request that could only fail (404, 404, 405); the fourth already refused and now names its two calls with their arguments.
- `hourly_goals__set_goal` keeps its three arguments. An hourly goal has a type and no priority field: her `priority` is stored as the goal's type, and the manifest says so. `performance__log_review` says that `period` holds at most 20 characters.
- Unchanged: every tool name and argument, and every answer of a call that worked before. No tool is withdrawn from a manifest, no rule and no gate is added. The six other tools of `sprint_manager` were checked: each calls a route that exists.
- Not visible to her: a test fails the build when a skill or the client names a path no router serves.
- Baseline for every line number and BEFORE text: branch `s12/b1-k` at `fb331a0` (tag `pre-s12-programme` plus the batch up to S-284), read on 2026-12-18.

## Problem
Counted in the code, not taken from the review: every path passed to the client's request verbs in `aria_skills/` (219 call sites in 21 files) against the 279 method-and-path pairs the application registers (`app.openapi()` of `src/api/main.py`, routers included at `:639-710`). **21 call sites name a pair no router serves.** The review counted 28; the same reading at the tag also gives 21, and its list was not available to compare. None of the 21 was ever served: `git log -S` finds no commit under `src/api` that holds `/subtasks`, `/goals/sprints`, `/skill-latency`, `"/agents"`, `/schedule/{job_id}`, a route `"/models"` or a `put("/social`.

| # | Call site (`aria_skills/`) | Calls | Reached by | Today | Outcome |
|---|---|---|---|---|---|
| 1 | `goals/__init__.py:392` `add_subtask` | `POST /goals/{id}/subtasks` | tool `goals__add_subtask` | 404, then the S-284 failure | answered, Fix 3 |
| 2 | `goals/__init__.py:403-406` `complete_subtask` | `PATCH /goals/{id}/subtasks/{sid}` | tool `goals__complete_subtask` | 404, same | answered, Fix 3 |
| 3 | `sprint_manager/__init__.py:148` `sprint_create` | `POST /goals/sprints` | tool `sprint_manager__sprint_create` | 405 (the path falls on `/goals/{goal_id}`, which has no POST): "Failed to create sprint", no next step | answered, Fix 3 |
| 4 | `latency.py:68` `log_latency` | `POST /skill-latency` | decorator on 8 methods of `health`, `agent_manager`, `api_client` | passes `json=`, which `AriaAPIClient.post` does not take: a `TypeError` on every decorated call, swallowed at `:82-83`; nothing sent, nothing logged | repaired, Fix 6 |
| 5 | `agent_manager/__init__.py:79` `_validate_model` | `GET /models` | `spawn_agent`, `spawn_focused_agent` with `model` | 404: every id is "Unknown or disabled model" | tolerated, S-236 |
| 6 | `social/__init__.py:322` `publish_post` | `PUT /social/{id}` | no manifest; `pipelines/social_engagement.yaml:36-37` | 405, then the process copy | tolerated, S-152 |
| 7 | `schedule/__init__.py:96` `create_job` | `POST /schedule` | no manifest since Sprint 11 (`505d9a7`), no caller | 405, "NOT created" | answered, Fix 6 |
| 8 | `schedule/__init__.py:114` `get_job` | `GET /schedule/{id}` | same | 404, "Job not found" | repaired: `GET /jobs/{id}` |
| 9-12 | `schedule/__init__.py:158`, `:174`, `:190`, `:240` `enable_job`, `disable_job`, `delete_job`, `mark_job_run` | `PUT`, `PUT`, `DELETE`, `PUT /schedule/{id}` | same | 404, then a store nothing fills | answered, Fix 6 |
| 13 | `api_client/__init__.py:2127` `list_agents` | `GET /agents` | no manifest, no caller | 404 | repaired: `GET /agents/db` |
| 14 | `api_client/__init__.py:2135` `get_agent` | `GET /agents/{id}` | same | 404 | repaired: `GET /agents/db/{id}` |
| 15-16 | `api_client/__init__.py:2155`, `:2163` `spawn_agent`, `terminate_agent` | `POST /agents`, `DELETE /agents/{id}` | same | 404 | answered, Fix 6 |
| 17 | `api_client/__init__.py:2240` `create_job` | `POST /schedule` | same | 405 | answered, Fix 6 |
| 18 | `api_client/__init__.py:2248` `get_job` | `GET /schedule/{id}` | same | 404 | repaired: `GET /jobs/{id}` |
| 19-20 | `api_client/__init__.py:2273`, `:2281` `update_job`, `delete_job` | `PUT`, `DELETE /schedule/{id}` | same | 404 | answered, Fix 6 |
| 21 | `api_client/__init__.py:2392` `update_social_post` | `PUT /social/{id}` | same | 405 | repaired: `PATCH` (`src/api/routers/social.py:392`) |

Outcomes: route exists 0, repaired 6, answered with a replacement 13, tolerated for a named ticket 2. Three registered tools can never work (rows 1 to 3), as the review said. Five more cannot store or read although their route exists (S-284, Follow-up 1 and 2; re-read here):

| Tool | Sends or reads | The route | Result |
|---|---|---|---|
| `performance__log_review` | key `period`, lists (`performance/__init__.py:75-81`) | `POST /performance` reads `review_period` (`src/api/schemas/requests.py:154`; NOT NULL, `src/api/db/models.py:361`) | 500 on every call |
| `api_client__create_performance_log` | text, as its manifest declares (`api_client/skill.json:563`) | the schema wants lists (`requests.py:155-157`); the columns are Text (`models.py:362-364`) | 422 as soon as a field holds text. The dashboard form posts text too (`src/web/templates/performance.html:314-326`) and fails without a message |
| `performance__get_improvement_summary` | key `reviews` (`performance/__init__.py:119`) | `GET /performance` answers `logs` (`src/api/routers/operations.py:402`) | always `total_reviews: 0` |
| `hourly_goals__set_goal` | keys `hour`, `goal`, `priority` (`hourly_goals/__init__.py:76-82`) | `POST /hourly-goals` reads `hour_slot`, `goal_type`, `description` (`requests.py:75-77`; NOT NULL, `models.py:220-222`) | 500 on every call |
| `api_client__create_hourly_goal` | `hour_slot` as an integer, as its manifest declares (`skill.json:349`) | the schema declares `str` (`requests.py:75`); the column is Integer (`models.py:220`) | 422 on every call; `tests/test_goals.py:138-140` skips on it as a "known mismatch" |

`hourly_goals__clear_past_goals` (`hourly_goals/__init__.py:188-193`): the table exists and no route deletes or clears a row. It is not a request shape: there is no request to repair (Fix 5). Each failed call costs her a model request and a turn, and tells her nothing she can act on (rows 3 and 5) or tells her to call again (the 500s).

## Root Cause
1. **The skills were written against routes nobody had written.** TICKET-12 put an API call in front of each in-process stub (`goals`, `schedule`, `hourly_goals`, `performance`: line 6 of each file) and S-112 added "convenience aliases" to the client (`api_client/__init__.py:2095-2403`). Paths and payloads came from the stub's own vocabulary (`hour`, `goal`, `period`, `/schedule/{id}`), not from `src/api/routers`. The fallback then answered "ok", so nothing showed (S-284 removed that for the writes).
2. **Every test of these skills replaces the client with a mock**, so a path or a payload is never compared with a route: `tests/skills/test_sprint_manager.py:273-282` made `post` answer `{"id": "s1"}` and asserted that `sprint_create` succeeds; `tests/skills/test_performance.py:151-155` feeds `get_improvement_summary` a list the route never answers.
3. **Nothing compares the two sides.** `tests/unit/test_tool_contracts.py:10-25` checks manifest against handler and `tests/check_architecture.py` checks imports. No check reads a path in a skill against the router table.
4. **Two request schemas do not describe their table.** `CreateHourlyGoal.hour_slot` is `str` for an Integer column and optional for a NOT NULL one; `CreatePerformanceReview` wants lists for Text columns and makes `review_period` optional for a NOT NULL one. So a request passes validation and the database refuses it (500), or validation refuses what the manifest tells her to send (422).

## Fix (as built)
One rule: a tool sends a request only to a route that exists and in the shape that route reads; a tool that has no route answers before anything is sent. No table, column, constraint, store or file is added.
### 1. The guard: `tests/unit/test_api_path_contract.py` (NEW, 20 cases)
- **Served**: the application as `src/api/main.py` builds it, imported in a child interpreter (`sys.executable -c`, `PYTHONPATH` = repository root and `src/api`, the suite's dummy `DATABASE_URL`, `PATH`, `HOME`, `TMPDIR`, `LANG` and nothing else), read from `app.openapi()["paths"]`. Not imported into the test process: the unit suite replaces `db` with a mock and importing the application reconfigures logging. The 279 pairs are the same under FastAPI 0.135 (host) and 0.146 (production), where `app.routes` no longer lists the routes flat.
- **Called**: an `ast` walk of `aria_skills/**/*.py`. A call is read when its receiver is the API client (`self._api`, `api`, `api_client`, any name the module binds to `get_api_client()`; in the client itself `self.<verb>` and `self._request_with_retry`). The path may be a literal, an f-string (each expression becomes `{}`), either branch of a conditional, a name assigned one of those in the same function, or the parameter of a local helper (`health/__init__.py:279-291`). The query string is cut.
- **Served means** a route with the same method and the same path, parameter for parameter: `POST /goals/sprints` is not served by `/goals/{goal_id}`.
- **Fails** on a call site that is neither served nor listed, and on a path it cannot read unless the function is in `PATH_IS_AN_ARGUMENT` (the five generic verbs and `batch_get`, `batch_post` of the client: their callers are read). **Prints** `S-250 path contract: 205 call sites read, 203 served by a route, 2 tolerated (S-152: 1, S-236: 1); 279 routes registered.` **Skips** with the reason where the API's libraries are not installed (the engine image has no `prometheus_fastapi_instrumentator`); an import failure of the repository's own code is a failure, not a skip.
- **The list**, each entry commented with its reason:
```python
TOLERATED = {
    ("aria_skills/agent_manager/__init__.py", "GET", "/models"): "S-236",
    ("aria_skills/social/__init__.py", "PUT", "/social/{}"): "S-152",
}
```
  An entry whose call is gone raises a warning that names it (not a failure, so the order in which the three tickets are integrated does not matter); the entry is then deleted.
- 17 cases test the reader on small sources: what it reads, that another service's client (`self._client`, a dictionary's `get`) is not read, and that a concatenated path, `.format`, a bare parameter, a path without a leading `/` and a non-literal method are reported, not skipped.
### 2. `aria_skills/api_client/__init__.py`: the sentence and the call, beside the helpers of S-144 and S-284
`import json` after line 10. **NEW** after line 347 (the end of `_not_stored`):
```python
    @staticmethod
    def _use_instead(tool: str, **arguments: Any) -> str:
        """S-250: a registered tool written as the call to make: name({"argument": value})."""
        return f"{tool}({json.dumps(arguments, ensure_ascii=False)})"

    @staticmethod
    def _not_run(name: str, why: str, instead: str) -> str:
        """S-250: what a tool answers when the API has no route or no store for it.

        Nothing is sent: the caller returns this before any request. ``why`` says what is missing;
        ``instead`` names the registered tool that does the closest thing, written with ``_use_instead``.
        """
        return f"{name} was not run and nothing was written: {why} What you can do: {instead}"

    @staticmethod
    def _schedule_not_changed(name: str) -> str:
        """S-250: what a method that would change the job schedule answers: the schedule is the operator's."""
        read = AriaAPIClient._use_instead("api_client__get_jobs")
        ask = AriaAPIClient._use_instead(
            "api_client__propose_improvement", title="<the job>", description="<what it runs, when, and why>",
        )
        return AriaAPIClient._not_run(
            name,
            "cron jobs are registered by the operator; no tool creates, changes, enables, disables or deletes a job.",
            f"read the jobs with {read} and ask for a new or changed job with {ask}.",
        )
```
Free text is shown as a `<placeholder>`; an id or a name she passed is echoed, cut at 80 characters.
### 3. Tools without a store: the request is removed
`aria_skills/goals/__init__.py:26-30` (the constant) becomes `_NO_SUBTASKS = "the API has no route and no table for subtasks of a goal."` under the comment `# S-250: why the two subtask tools answer before any request.` Lines 383-397 (`add_subtask`, docstring to the end of the `except`) and 401-412 (`complete_subtask`) become:
```python
        """Add a subtask to a goal. Not available: answers with the call that creates the step as its own goal."""
        step = AriaAPIClient._use_instead(
            "api_client__create_goal", title="<title of the step>",
            description=f"Step of goal {str(parent_id)[:80]}: <what to do>",
        )
        return SkillResult.fail(AriaAPIClient._not_run(
            "add_subtask", self._NO_SUBTASKS,
            f"create the step as its own goal and name its parent in the description: {step}.",
        ))
        # complete_subtask:
        """Mark a subtask as complete. Not available: answers with the call that closes a step kept as a goal."""
        close = AriaAPIClient._use_instead(
            "api_client__update_goal", goal_id="<id of the step's own goal>", status="completed", progress=100,
        )
        return SkillResult.fail(AriaAPIClient._not_run(
            "complete_subtask", self._NO_SUBTASKS, f"if the step is its own goal, close that goal: {close}.",
        ))
```
`aria_skills/sprint_manager/__init__.py:139-153` (`sprint_create`, docstring to the end of the `except`) becomes:
```python
        """Create a sprint. Not available: there is no sprint table; answers with the call that fills a sprint."""
        from aria_skills.api_client import AriaAPIClient
        plan = AriaAPIClient._use_instead(
            "sprint_manager__sprint_plan", sprint_name=str(sprint_name)[:80], goal_ids=["<goal id>"],
        )
        return SkillResult.fail(AriaAPIClient._not_run(
            "sprint_create",
            "there is no sprint table, so a sprint cannot be created by itself and start_date, end_date and "
            "capacity have no place. A sprint exists as the name its goals carry.",
            f"put goals into the sprint, which starts it: {plan}.",
        ))
```
`aria_skills/sprint_manager/skill.json:60`, BEFORE `"description": "Create a new sprint with optional start/end dates and capacity",` AFTER the same sentence followed by ` Not available at present: there is no sprint table, so the answer is a failure that says so and nothing is written. A sprint exists as the name its goals carry: put goals into it with sprint_manager__sprint_plan.` The two subtask descriptions of S-284 (`goals/skill.json:158`, `:183`) stay true and are not touched. What she reads, for example: `sprint_create was not run and nothing was written: there is no sprint table, so a sprint cannot be created by itself and start_date, end_date and capacity have no place. A sprint exists as the name its goals carry. What you can do: put goals into the sprint, which starts it: sprint_manager__sprint_plan({"sprint_name": "Sprint 9", "goal_ids": ["<goal id>"]}).`
### 4. Request shapes: the tool sends what the route reads, the route takes what the table holds
| File:line | BEFORE | AFTER |
|---|---|---|
| `aria_skills/performance/__init__.py:76` | `"period": period,` | `"review_period": period,` |
| `:80` | `"logged_at": datetime.now(timezone.utc).isoformat(),` | removed (the route has no such field); the import of line 8 goes with it |
| `:119` | `api_data.get("reviews", [])` | `api_data.get("logs", [])` |
| `:126` | `all_improvements.extend(log.get("improvements", []))` | `all_improvements.extend(self._items(log.get("improvements")))` |
| `aria_skills/hourly_goals/__init__.py:77-79` | `"hour": hour,` / `"goal": goal,` / `"priority": priority,` | `"hour_slot": hour,` / `"goal_type": priority or "normal",` / `"description": goal,` |
| `:81` | `"created_at": datetime.now(timezone.utc).isoformat(),` | removed (the database sets it) |
| `aria_skills/api_client/__init__.py:2308` (`log_review`, no manifest) | `"period": period,` | `"review_period": period,` |
| `:2366-2368` (`set_hourly_goal`, no manifest) | `"hour": hour,` / `"goal": goal,` / `"priority": priority,` | `"hour_slot": hour,` / `"goal_type": priority,` / `"description": goal,` |
| `src/api/routers/goals.py:574` | `return {"created": True}` | `return {"created": True, "id": goal.id}` |
| `aria_skills/hourly_goals/skill.json:17` | `...short-term work.",` | `...short-term work. The answer holds the id of the stored goal.",` |
| `:36` | `"Priority level (default: normal)"` | `"Priority level (default: normal). Stored as the goal's type: an hourly goal has no separate priority field."` |
| `aria_skills/performance/skill.json:23` | `"Review period (daily, weekly, monthly)"` | `"Review period (daily, weekly, monthly, or a date), at most 20 characters"` |
| `performance/__init__.py:26-27` (`_KEEP_AS_FILE`) and `hourly_goals/__init__.py:26-27` (`_KEEP_AS_GOAL`) | `"What you can do: call again later; if it fails the same way, keep the` review in a file / item as a goal `with ..."` | `"What you can do: if the reason names a field, correct it and call again; otherwise call again later, and if it fails the same way keep the` review in a file / item as a goal `with ..."` (a call can now succeed once it is corrected) |

**NEW** in `performance/__init__.py` before `get_metrics` (line 140): `_items(value)`, a static method: text becomes its non-empty lines, stripped; a list stays a list; `None` is `[]`. `src/api/schemas/requests.py:73-78` and `:152-157`. BEFORE: `hour_slot: str | None = None`, `goal_type: str | None = None`; `review_period: str | None = None`, and `successes`, `failures`, `improvements` each `list | None = None`. AFTER (the two docstrings also name the real routes):
```python
class CreateHourlyGoal(BaseModel):
    """Request body for POST /hourly-goals. hour_slot and goal_type are what the table requires (S-250)."""
    hour_slot: int
    goal_type: str = Field(min_length=1, max_length=50)
    description: str = ""
    status: str = "pending"

class CreatePerformanceReview(BaseModel):
    """Request body for POST /performance. The three texts may be sent as text or as a list of items (S-250)."""
    review_period: str = Field(min_length=1, max_length=20)
    successes: str | list | None = None
    failures: str | list | None = None
    improvements: str | list | None = None
```
`src/api/routers/operations.py:405-411`: **NEW** before the route, and the three arguments of `PerformanceLog(...)` go through it (BEFORE `successes=body.successes,` and the two like it):
```python
def _review_text(value: str | list | None) -> str | None:
    """A review field as its Text column holds it: a list becomes one item per line (S-250)."""
    if isinstance(value, list):
        return "\n".join(str(item) for item in value) or None
    return value
```
An integer hour and text that is a number are both stored as the integer; a missing or oversized field is a 422 that names it ("review_period: String should have at most 20 characters") where the database answered 500. The lengths 50 and 20 are the columns' (`models.py:221`, `:361`). **The priority**: the table requires `goal_type` and has no priority; the tool has a priority and no type. The value is stored as the type: nothing is dropped, nothing is refused and no argument is added.
### 5. `hourly_goals__clear_past_goals`: checked, stays a refusal
Clearing means deleting her rows. The first wave carries no purge (resolution section 7), and by B-38 the tables stay until an export and an operator step. `aria_skills/hourly_goals/__init__.py:190-193`: the sentence keeps its start ("No hourly goal was cleared: ... so the stored goals are unchanged.") and BEFORE `What you can do: mark a goal done with hourly_goals__complete_goal.` AFTER `What you can do: mark a goal done with hourly_goals__complete_goal({"goal_id": "<id>"}), or close it with another status with api_client__update_hourly_goal({"goal_id": "<id>", "status": "failed"}).` (both calls built with `_use_instead`).
### 6. Methods no manifest registers
| File:line | BEFORE | AFTER |
|---|---|---|
| `aria_skills/latency.py:67-81` | `if hasattr(self, "_api") and self._api:` the `POST /skill-latency`, `else:` the debug line | the debug line alone (`logger.debug("%s.%s: %.1fms%s", ...)`); the two docstrings (`:10-11`, `:40-41`) say so |
| `aria_skills/schedule/__init__.py:114` and `api_client/__init__.py:2248` | `f"/schedule/{job_id}"` | `f"/jobs/{job_id}"` (`src/api/routers/operations.py`, "Get a single cron job by ID") |
| `api_client/__init__.py:2125-2128` (`list_agents`: docstring, request, return) | `f"/agents?limit={limit}&page={page}"`, `return SkillResult.ok(resp.json())` | `"/agents/db"`; the route answers the whole list, so `limit` and `page` are applied to it: `first = (max(page, 1) - 1) * limit`, `agents[first:first + limit]` |
| `:2135` (`get_agent`) | `f"/agents/{agent_id}"` | `f"/agents/db/{agent_id}"` |
| `:2392` (`update_social_post`) | `"PUT"` | `"PATCH"` |
| `schedule/__init__.py:61-108`, `:156-168`, `:172-184`, `:188-199` (`create_job`, `enable_job`, `disable_job`, `delete_job`: docstring and body) | the request, then "NOT created" or the `self._jobs` fallback | a one-line docstring and `return SkillResult.fail(AriaAPIClient._schedule_not_changed("<name>"))` |
| `:234-253` (`mark_job_run`) | the request, then the fallback | `_not_run("mark_job_run", "the scheduler records each run itself; no route lets a skill mark a job as run.", "read a job's last run and its status with api_client__get_jobs({}).")` |
| `:255-277`, `:29`, `:10`, `:13`, `:28` | `_calculate_next_run`, `self._job_counter`, `timedelta`, the import, `# fallback cache` | removed (only the writers used them); the import adds `AriaAPIClient`; the comment says the store is read by the fallbacks and never written |
| `api_client/__init__.py:2238-2243`, `:2271-2276`, `:2279-2284` (`create_job`, `update_job`, `delete_job`) | the request | `return SkillResult.fail(self._schedule_not_changed("<name>"))` |
| `:2148-2158` (`spawn_agent`), `:2161-2166` (`terminate_agent`) | the request | `_not_run`: "the API has no route that spawns an agent for the client." with `agent_manager__spawn_agent({"agent_type": "<hers>"})`; "the API has no route that terminates an agent." with `agent_manager__terminate_agent({"session_id": "<session id>"})` |

Why the writers answer instead of being pointed at `/engine/cron`: the job schedule is the operator's (the December gate; `schedule/skill.json:4`, `:17`; S-285), and a pipeline step can name any method of a skill. Signatures are unchanged.
### 7. Tests
- **NEW** `tests/unit/test_api_path_contract.py` (20): Fix 1. On the baseline code it fails and lists the 19 sites that are not tolerated. Of the 58 new cases of the three files, 35 fail on the baseline code; the 23 others test the reader itself and that the four tools are still registered.
- **NEW** `tests/unit/test_tools_without_a_route.py` (25): the four tools and ten unregistered methods, each: failure, no data, **no use of the client at all**, the exact start of the sentence, and every call it names checked against the manifests as the engine registers them (the tool exists, the arguments shown are declared, every required argument is shown). The four tools are still registered with the arguments they had. The latency decorator sends nothing and logs the duration. The four repaired methods of the client send the method and path of Fix 6, and `list_agents` pages the whole list.
- **NEW** `tests/unit/test_request_shapes.py` (13): skill → the real client → the real route in-process over a database double. `log_review` stores `"Shipped the guard\nTwo repairs"`; text is taken; a period of 26 characters and an empty one are 422 with the field's name and nothing is added; the summary reads `logs`; `set_goal` stores `{hour_slot: 14, goal_type: "high", description, status}` and answers `{"created": True, "id": 41}`; an integer hour and `"14"` are stored as 14; four refused bodies name their field; the two unregistered shortcuts of the client send the same keys.
- `tests/skills/`: `test_goals.py` (3 subtask tests become 1 with 2 cases), `test_sprint_manager.py` (3 become 1 with 2), `test_schedule.py` (8 tests of the writers and their fallbacks become 1 with 6 cases; `get_job` asserts `/jobs/job_1`), `test_hourly_goals.py` (+3 cases, 3 assertions tightened), `test_performance.py` (+1, 1 tightened). `tests/unit/test_goal_write_truth.py:175` and `tests/test_workflows.py` (outside the host suite: `test_goal_subtask_lifecycle`, and `test_schedule_job_execution_flow`, which failed before) follow the new answers.
### 8. Lines for the deploy notice (S-277 owns the file and its wording)
> - `performance__log_review` stores your review now: `period` takes at most 20 characters, and each list is kept as text, one item per line. Until this deploy every call failed.
> - `api_client__create_performance_log` takes text (or a list) for `successes`, `failures` and `improvements`, as its description says.
> - `performance__get_improvement_summary` counts the improvements of your stored reviews; it used to answer zero reviews.
> - `hourly_goals__set_goal` stores the goal and answers its `id`, which `hourly_goals__complete_goal` takes. Your `priority` is stored as the goal's type.
> - `api_client__create_hourly_goal` takes `hour_slot` as an integer, as its description says, and answers the `id`.
> - `goals__add_subtask` and `goals__complete_subtask` cannot work, a goal has no subtasks: they answer at once, with the call to make instead (`api_client__create_goal` naming the parent in the description; `api_client__update_goal` to close that goal).
> - `sprint_manager__sprint_create` cannot work, there is no sprint table: it answers at once with `sprint_manager__sprint_plan({"sprint_name": ..., "goal_ids": [...]})`, which starts a sprint by putting goals into it.
> - `hourly_goals__clear_past_goals` still cannot clear anything; its answer now names the two calls that close a goal.
### 9. Not changed, and found
- **For S-221 (B-39)**: a nullable parent link on goals lets `add_subtask` and `complete_subtask` store; a sprint table (name, dates, capacity) lets `sprint_create` store. Until then the answers of Fix 3 stand. `GET /goals/sprint-summary` ignores its `sprint` argument (`src/api/routers/goals.py:265-297`): `sprint_manager__sprint_status` answers the counts of all goals under the name asked for.
- **Row 6** needs more than the verb: `PATCH /social/{id}` does not read `status` and `published_at`, the two fields `publish_post` sends, and the skill never publishes. S-152 as integrated (`72b5f75` on the integration branch) does not touch `publish_post`: the method should answer as the tools of Fix 3 do, in that ticket's file. **Row 5** disappears with S-236.
- **Reads that answer, but not what their name says** (not a path; a read changes what she sees, so each needs its own decision): `schedule__list_jobs` and `schedule__get_due_jobs` read `GET /schedule`, which has no `jobs` key: always empty (`aria_mind/SKILLS.md:97` already sends her to `api_client__get_jobs`); `hourly_goals__get_current_goals` sends `hour`, which `GET /hourly-goals` does not read, and `get_day_summary` counts every day (S-284, Follow-up 2); `api_client.get_agent_performance` reads `records` (no manifest).
- **Three calls reach the API without the client**, so the guard does not read them; their routes exist: `aria_skills/base.py:564`, `input_guard/__init__.py:137`, `sentiment_analysis/__init__.py:272`.
- `tests/test_goals.py:138-140` (an integration test, outside the host suite) still skips on a 422 as a "known mismatch"; the route no longer answers 422 to an integer hour, so the branch is dead. Not edited: it cannot be run here.
- **The same kind of gap, one layer up**: 16 of the 25 steps of the six pipelines in `aria_skills/pipelines/` name a skill or a method that does not exist (`moltbook.post_status` five times, `llm.generate`, `goals.list_active`, `social.get_feed`, ...). No ticket owns it. `aria_skills/hourly_goals/SKILL.md` and `performance/SKILL.md` describe tables that do not exist (for the documents track, B-115).

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Skills reach the API through `api_client` only; the two sentences live in `api_client`. No SQL or ORM in a skill; a skill names another skill's tool in a text and never calls it. The guard checks the skill-to-route seam. |
| 2 | .env for secrets | ✅ | None read or added. The guard's child interpreter gets the dummy database URL and no key. |
| 3 | models.yaml single source of truth | ❌ | No model involved. |
| 4 | Docker-first | ✅ | Tests in the host venv and under both container library sets; deploy is a named restart of `aria-api` and `aria-engine`. No compose change. |
| 5 | aria_memories only writable path | ❌ | Nothing is written there. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is touched. |

Decision 0: additive. No tool is withdrawn; five start to work; four say sooner and more usefully what they already could not do. No new gate: the schedule sentence restates the December gate for methods no tool reaches. No schema change. Two request schemas now require what their NOT NULL columns require: a request without it was a 500 and is a 422. Text that reaches a prompt (three manifest descriptions, the sentences) is written by the server; her own id or name is echoed inside a quoted call, cut at 80 characters.

## Dependencies
- **S-284** must be in the tree: this ticket builds on `_not_stored` and rewrites its tests of the two subtask tools. **S-144**: `_stored_or_fail`, used through it.
- **S-236** removes row 5: after it is integrated, delete its entry from `TOLERATED` (a warning names it). **S-152** owns the file of row 6 and does not remove the call yet (Fix 9); its entry stays until it does. Neither ticket's files are edited here. **S-236** also edits `api_client/skill.json` and the `list_goals` route (`src/api/routers/goals.py:86-112`): other lines.
- **S-221** (the ticket module) receives the two structures of Fix 9. **S-277** carries the lines of Fix 8.
- Either restart order is safe: a new skill on the old route fails as before (422 or 500); an old skill on the new route gets a 422 that names the field.

## Verification
```bash
# 1. From the root of the clone: the ticket's tests and the tests of every file edited.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest \
  tests/unit/test_api_path_contract.py tests/unit/test_tools_without_a_route.py tests/unit/test_request_shapes.py \
  tests/unit/test_goal_write_truth.py tests/unit/test_tool_contracts.py tests/unit/test_prompt_docs_registered_tools.py \
  tests/skills/test_api_client.py tests/skills/test_goals.py tests/skills/test_hourly_goals.py tests/skills/test_performance.py \
  tests/skills/test_schedule.py tests/skills/test_sprint_manager.py -o addopts="" -q -p no:cacheprovider
# EXPECTED: the line "S-250 path contract: 205 call sites read, 203 served by a route, 2 tolerated (S-152: 1, S-236: 1); 279 routes registered."
#           and a last line that contains: 267 passed
# 2. Whole host suite, architecture check, and the suite under production's library versions.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/unit tests/skills \
  tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py -o addopts="" -q -p no:cacheprovider
# EXPECTED last line contains: 1484 passed   (baseline fb331a0: 1427)
~/aria/.venv/bin/python tests/check_architecture.py | grep Summary     # EXPECTED: 0 errors, 206 warnings (as before)
~/.aria_clones/run_suite.sh engine "$PWD" s250; ~/.aria_clones/run_suite.sh api "$PWD" s250
# EXPECTED: 1455 passed, 4 skipped ... / failing ids: 0   (baseline 1400 passed, 2 skipped; the 2 new skips are the guard: no API libraries there)
#           1457 passed, 2 skipped ... / failing ids: 0   (baseline 1400 passed, 2 skipped; the guard runs and prints the same line)
# 3. AFTER THE OWNER'S RESTART (owner's step). No HTTP request and no database access.
docker exec aria-api python -c "
import asyncio
from schemas.requests import CreateHourlyGoal, CreatePerformanceReview
from aria_skills.base import SkillConfig
from aria_skills.sprint_manager import SprintManagerSkill
print(CreateHourlyGoal(hour_slot=14, goal_type='learn').hour_slot, CreatePerformanceReview(review_period='daily', successes='text').successes)
print(asyncio.run(SprintManagerSkill(SkillConfig(name='sprint_manager')).sprint_create('Sprint 9')).error[:92])" 2>/dev/null
# EXPECTED: 14 text
#           sprint_create was not run and nothing was written: there is no sprint table, so a sprint can
```
In her first cycles after the deploy, `performance__log_review` and `hourly_goals__set_goal` succeed where they failed. A row in `performance_log` or `hourly_goals` is then a real write of hers.

## Rollback
Revert the S-250 commit on the integration branch (`git revert <commit>`); do not restore whole files from the tag, other tickets of the batch edit them. Then `docker restart aria-api aria-engine` under the deploy rule. No schema change. Rows written while the fix was live are real reviews and hourly goals and stay; before the fix none could be written by these tools.

## Prompt for Agent
You implement S-250 in the clone you were given (a copy of `~/aria` without a remote), on top of S-284. Change code, three manifests and tests only. Restart nothing, make no HTTP request, run no model call, write nothing to the database.
- **Read first**: `src/api/main.py:596-710` (how the routers are included); `aria_skills/api_client/__init__.py:265-347` (the helpers of S-144 and S-284), `:1456-1506` (the generic verbs) and `:2095-2403` (the aliases); the functions named in the Problem table; `src/api/schemas/requests.py:73-84` and `:152-157`, `src/api/db/models.py:215-225` and `:356-365`; `src/api/routers/goals.py:549-575`, `src/api/routers/operations.py:396-415` and `:693-716`; `tests/unit/test_goal_write_truth.py:117-153` (skill → client → route in one process) and `tests/unit/conftest.py` (it replaces `db` with a mock).
- **Step 1**: write the guard of Fix 1 first and see it fail with the 19 sites that are not tolerated. Build the served pairs in a child interpreter from `app.openapi()`; do not import `main` into the test process.
- **Step 2**: Fix 2, the three helpers. `_not_run` returns a text; the caller wraps it in `SkillResult.fail`.
- **Step 3**: Fix 3 to 6. A tool without a route returns before it touches the client. A repaired call keeps its signature. Do not point a schedule writer at `/engine/cron`.
- **Step 4**: Fix 7; then Verification 1 and 2, compared with EXPECTED. Verification 3 is the owner's, after the restart.
- **Do not** edit `aria_skills/agent_manager/`, `aria_skills/{social,x,moltbook}/`, `src/api/routers/{social,engine_chat,engine_sessions,engine_agents,agents_crud,source}.py`, `aria_engine/prompts.py`, `aria_engine/operator_notice.py`, any file under `aria_mind/`, a `SKILL.md`, a model or a migration. Do not remove a tool from a manifest, add a table, column, constraint or route, or change a read tool other than `get_improvement_summary`. If a BEFORE text does not match, apply the same change at the new place and report it.
- **Constraints that apply**: 1 (skills → `api_client` → route; no SQL in a skill; no skill calls a skill), 2 (the child interpreter gets no key) and 4 (host venv with explicit paths, never `pytest tests/`, no docker or compose command).
- **Deploy rule (owner's action)**: with batch 1, outside 17:30 to 19:00 UTC and with no job running: `docker restart aria-api aria-engine`. Then Verification 3; the notice of the batch (S-277) carries the lines of Fix 8.
