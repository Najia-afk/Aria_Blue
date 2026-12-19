"""S-250: a tool the API has no route or store for answers before anything is sent, and names what to use.

The call it names is checked against the manifests: the tool is registered, the arguments shown are
the ones it declares, and every argument it requires is shown. Last in the file: the methods that
named a path no router served and now ask for the route that exists.
"""
from __future__ import annotations

import inspect
import json
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from aria_engine.tool_registry import ToolRegistry
from aria_skills.api_client import AriaAPIClient
from aria_skills.base import SkillConfig
from aria_skills.goals import GoalSchedulerSkill
from aria_skills.hourly_goals import HourlyGoalsSkill
from aria_skills.schedule import ScheduleSkill
from aria_skills.sprint_manager import SprintManagerSkill

NOT_RUN = " was not run and nothing was written: "
THE_OPERATORS = "cron jobs are registered by the operator; no tool creates, changes, enables, disables or deletes a job."

# (skill, method, arguments, how the answer starts, the calls it names)
REGISTERED = [
    (GoalSchedulerSkill, "add_subtask", {"parent_id": "goal-1a2b", "title": "Write the tests", "description": "Unit"},
     "add_subtask" + NOT_RUN + "the API has no route and no table for subtasks of a goal. What you can do: ",
     ['api_client__create_goal({"title": "<title of the step>", "description": "Step of goal goal-1a2b: <what to do>"})']),
    (GoalSchedulerSkill, "complete_subtask", {"parent_id": "goal-1a2b", "subtask_id": "goal-1a2b_sub_1"},
     "complete_subtask" + NOT_RUN + "the API has no route and no table for subtasks of a goal. What you can do: ",
     ['api_client__update_goal({"goal_id": "<id of the step\'s own goal>", "status": "completed", "progress": 100})']),
    (SprintManagerSkill, "sprint_create",
     {"sprint_name": "Sprint 9", "start_date": "2026-12-21", "end_date": "2027-01-04", "capacity": 8},
     "sprint_create" + NOT_RUN + "there is no sprint table, so a sprint cannot be created by itself and start_date, "
     "end_date and capacity have no place. A sprint exists as the name its goals carry. What you can do: ",
     ['sprint_manager__sprint_plan({"sprint_name": "Sprint 9", "goal_ids": ["<goal id>"]})']),
    (HourlyGoalsSkill, "clear_past_goals", {},
     "No hourly goal was cleared: the API has no route that deletes hourly goals, so the stored goals are unchanged. "
     "What you can do: ",
     ['hourly_goals__complete_goal({"goal_id": "<id>"})',
      'api_client__update_hourly_goal({"goal_id": "<id>", "status": "failed"})']),
]
SCHEDULE = ['api_client__get_jobs({})',
            'api_client__propose_improvement({"title": "<the job>", "description": "<what it runs, when, and why>"})']
# No manifest registers these: a pipeline or code that calls one gets the same kind of answer.
NOT_REGISTERED = [
    (ScheduleSkill, "create_job", {"name": "nightly", "schedule": "every 1 hours", "action": "health_check"},
     "create_job" + NOT_RUN + THE_OPERATORS, SCHEDULE),
    (ScheduleSkill, "enable_job", {"job_id": "job_1"}, "enable_job" + NOT_RUN + THE_OPERATORS, SCHEDULE),
    (ScheduleSkill, "disable_job", {"job_id": "job_1"}, "disable_job" + NOT_RUN + THE_OPERATORS, SCHEDULE),
    (ScheduleSkill, "delete_job", {"job_id": "job_1"}, "delete_job" + NOT_RUN + THE_OPERATORS, SCHEDULE),
    (ScheduleSkill, "mark_job_run", {"job_id": "job_1", "success": True},
     "mark_job_run" + NOT_RUN + "the scheduler records each run itself; no route lets a skill mark a job as run.",
     ['api_client__get_jobs({})']),
    (AriaAPIClient, "create_job", {"job": {"name": "nightly"}}, "create_job" + NOT_RUN + THE_OPERATORS, SCHEDULE),
    (AriaAPIClient, "update_job", {"job_id": "job_1", "data": {"enabled": False}}, "update_job" + NOT_RUN + THE_OPERATORS, SCHEDULE),
    (AriaAPIClient, "delete_job", {"job_id": "job_1"}, "delete_job" + NOT_RUN + THE_OPERATORS, SCHEDULE),
    (AriaAPIClient, "spawn_agent", {"agent_type": "analyst", "name": "helper"},
     "spawn_agent" + NOT_RUN + "the API has no route that spawns an agent for the client.",
     ['agent_manager__spawn_agent({"agent_type": "analyst"})']),
    (AriaAPIClient, "terminate_agent", {"agent_id": "analyst"},
     "terminate_agent" + NOT_RUN + "the API has no route that terminates an agent.",
     ['agent_manager__terminate_agent({"session_id": "<session id>"})']),
]


@pytest.fixture(scope="module")
def registered() -> dict:
    """The tools she can call, as the engine registers them from the manifests."""
    registry = ToolRegistry()
    registry.discover_from_manifests(Path(__file__).resolve().parents[2] / "aria_skills")
    return registry._tools


def _skill(cls):
    """A skill whose API client records every use; for the client itself, its HTTP client does."""
    skill = cls(SkillConfig(name="under_test"))
    recorder = AsyncMock()
    setattr(skill, "_client" if cls is AriaAPIClient else "_api", recorder)
    return skill, recorder


@pytest.mark.asyncio
@pytest.mark.parametrize("cls, method, arguments, starts, calls", REGISTERED + NOT_REGISTERED)
async def test_it_answers_before_anything_is_sent_and_names_the_call_to_make(registered, cls, method, arguments, starts, calls):
    skill, recorder = _skill(cls)

    result = await getattr(skill, method)(**arguments)

    assert result.success is False and result.data is None
    assert recorder.mock_calls == []  # no request, to a route that exists or to one that does not
    assert result.error.startswith(starts) and " What you can do: " in result.error
    named = re.findall(r"\b([a-z_]+__[a-z_]+)\((\{.*?\})\)", result.error)
    assert [f"{tool}({shown})" for tool, shown in named] == calls
    for tool, shown in named:
        declared = registered[tool].parameters
        assert set(json.loads(shown)) <= set(declared.get("properties", {})), tool
        assert set(declared.get("required", [])) <= set(json.loads(shown)), tool
    assert set(re.findall(r"\b[a-z_]+__[a-z_]+\b", result.error)) <= set(registered)


@pytest.mark.parametrize("cls, method", [(cls, method) for cls, method, *_ in REGISTERED])
def test_the_tool_is_still_registered_with_the_arguments_it_had(registered, cls, method):
    """Nothing is withdrawn: the manifest still offers the tool, and its handler still takes its arguments."""
    name = {GoalSchedulerSkill: "goals", SprintManagerSkill: "sprint_manager", HourlyGoalsSkill: "hourly_goals"}[cls]
    tool = registered[f"{name}__{method}"]

    assert callable(tool._handler) and tool._handler.__name__ == method
    assert set(tool.parameters.get("properties", {})) <= set(inspect.signature(tool._handler).parameters)


def test_the_call_to_make_is_written_as_she_is_shown_calls():
    assert AriaAPIClient._use_instead("api_client__get_jobs") == "api_client__get_jobs({})"
    assert AriaAPIClient._use_instead("sprint_manager__sprint_plan", sprint_name="Été 1", goal_ids=["g-1"]) == (
        'sprint_manager__sprint_plan({"sprint_name": "Été 1", "goal_ids": ["g-1"]})'
    )


@pytest.mark.asyncio
async def test_the_latency_decorator_logs_the_duration_and_sends_nothing(caplog):
    """It posted to /skill-latency, a route that never existed, with an argument the client does not take."""
    from aria_skills.latency import log_latency

    class Demo:
        name = "demo"

        def __init__(self):
            self._api = AsyncMock()

        @log_latency
        async def work(self):
            return "done"

    skill = Demo()
    with caplog.at_level("DEBUG", logger="aria_skills.latency"):
        assert await skill.work() == "done"

    assert skill._api.mock_calls == []
    assert re.search(r"demo\.work: \d+\.\dms", caplog.text)


# ── Four methods no manifest registers named a path that was never served; they ask for the route that is ──

def _client_answering(payload):
    """The real client over an HTTP double that answers 200 with ``payload`` and records the request."""
    response = MagicMock(status_code=200)
    response.json.return_value = payload
    client = AriaAPIClient(SkillConfig(name="api_client", config={"max_retries": 1}))
    client._client = AsyncMock()
    client._client.request.return_value = response
    return client


@pytest.mark.asyncio
@pytest.mark.parametrize("call, method, path", [
    (lambda c: c.list_agents(), "GET", "/agents/db"),
    (lambda c: c.get_agent("analyst"), "GET", "/agents/db/analyst"),
    (lambda c: c.get_job("work_cycle"), "GET", "/jobs/work_cycle"),
    (lambda c: c.update_social_post("post-1", {"url": "https://example.org/p/1"}), "PATCH", "/social/post-1"),
])
async def test_an_unregistered_method_asks_for_the_route_that_serves_it(call, method, path):
    client = _client_answering({"id": "x"})

    result = await call(client)

    assert result.success
    assert client._client.request.await_args.args == (method, path)


@pytest.mark.asyncio
async def test_list_agents_pages_the_list_the_route_answers_whole():
    agents = [{"agent_id": name} for name in ("aria", "analyst", "creator", "devops", "memory")]
    client = _client_answering(agents)

    second_page = await client.list_agents(limit=2, page=2)

    assert second_page.success and second_page.data == agents[2:4]
    assert (await client.list_agents()).data == agents
