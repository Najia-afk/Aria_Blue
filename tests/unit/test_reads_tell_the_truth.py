"""Reads that tell the truth (found by S-250): the schedule skill's two reads, the hourly goals of the
current hour, and the sprint summary. Each returns what its name says, or says what to call instead."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call

import pytest
from sqlalchemy.dialects import postgresql

from aria_engine.tool_registry import ToolRegistry
from aria_skills.base import SkillConfig, SkillResult
from aria_skills.hourly_goals import HourlyGoalsSkill
from aria_skills.schedule import ScheduleSkill
from tests.unit.test_goal_status_filter import goals  # noqa: F401  the goal routes on a stand-in session

ROOT = Path(__file__).resolve().parents[2]
JOBS = {"count": 3, "jobs": [
    {"id": "review", "name": "Review", "enabled": True, "next_run_at": "2026-12-19T18:00:00+00:00", "last_status": "failed"},
    {"id": "work", "name": "Work cycle", "enabled": True, "next_run_at": "2026-12-19T12:15:00+00:00", "last_status": "success"},
    {"id": "old", "name": "Old", "enabled": False, "next_run_at": None, "last_status": None},
]}


def _skill(cls, answer):
    skill = cls(SkillConfig(name="under_test"))
    skill._api = AsyncMock()
    skill._api.get.return_value = answer
    return skill


def _registered() -> dict:
    registry = ToolRegistry()
    registry.discover_from_manifests(ROOT / "aria_skills")
    return registry._tools


# ── schedule__list_jobs, schedule__get_due_jobs ──────────────────────────────

@pytest.mark.asyncio
async def test_the_jobs_are_read_from_the_route_that_lists_them():
    skill = _skill(ScheduleSkill, SkillResult.ok(JOBS))

    listed = await skill.list_jobs()
    enabled = await skill.list_jobs(enabled_only=True)

    assert skill._api.mock_calls == [call.get("/jobs"), call.get("/jobs")]  # GET /schedule holds counts and no job
    assert (listed.data["total"], listed.data["enabled"], listed.data["jobs"]) == (3, 2, JOBS["jobs"])
    assert [job["id"] for job in enabled.data["jobs"]] == ["review", "work"] and enabled.data["total"] == 2


@pytest.mark.asyncio
async def test_due_jobs_says_that_no_job_waits_for_her_and_answers_the_next_starts():
    skill = _skill(ScheduleSkill, SkillResult.ok(JOBS))

    due = await skill.get_due_jobs()

    assert due.success and (due.data["due_jobs"], due.data["count"]) == ([], 0)
    assert due.data["next_jobs"] == [
        {"id": "work", "name": "Work cycle", "next_run_at": "2026-12-19T12:15:00+00:00"},
        {"id": "review", "name": "Review", "next_run_at": "2026-12-19T18:00:00+00:00"},
    ]
    assert "the scheduler starts every enabled job at its time" in due.data["note"]
    tools = _registered()
    for tool, shown in re.findall(r"\b([a-z_]+__[a-z_]+)\((\{.*?\})\)", due.data["note"]):
        assert set(json.loads(shown)) <= set(tools[tool].parameters["properties"])
    assert "due_jobs is always empty" in tools["schedule__get_due_jobs"].description


@pytest.mark.asyncio
@pytest.mark.parametrize("cls, method", [(ScheduleSkill, "list_jobs"), (ScheduleSkill, "get_due_jobs"),
                                         (HourlyGoalsSkill, "get_current_goals")])
async def test_a_read_that_failed_is_a_failure_and_not_an_empty_answer(cls, method):
    skill = _skill(cls, SkillResult.fail("GET failed: the API answered HTTP 503"))

    result = await getattr(skill, method)()

    assert not result.success and result.data is None
    assert "were not read: GET failed: the API answered HTTP 503. What you can do: " in result.error
    tools = _registered()
    named = re.findall(r"\b([a-z_]+__[a-z_]+)\((\{.*?\})\)", result.error)
    assert named and all(set(json.loads(shown)) <= set(tools[tool].parameters["properties"]) for tool, shown in named)


# ── hourly_goals__get_current_goals ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_the_current_hour_and_the_date_reach_the_route():
    rows = [{"id": 1, "hour_slot": 9, "status": "pending"}, {"id": 2, "hour_slot": 9, "status": "completed"}]
    skill = _skill(HourlyGoalsSkill, SkillResult.ok({"goals": rows, "count": 2}))

    current = await skill.get_current_goals(status="all", date="2026-12-18")
    any_day = await skill.get_current_goals(status="pending")

    hour = current.data["hour"]
    assert abs(hour - datetime.now(timezone.utc).hour) in (0, 1, 23)
    assert skill._api.mock_calls[0] == call.get("/hourly-goals", params={"hour": hour, "date": "2026-12-18"})
    assert skill._api.mock_calls[1].kwargs["params"] == {"hour": any_day.data["hour"], "status": "pending"}
    assert (current.data["date"], current.data["pending"], current.data["completed"]) == ("2026-12-18", 1, 1)
    assert any_day.data["date"] == "every day"


def _statement(goals, position=0):
    compiled = goals.db.execute.await_args_list[position].args[0].compile(dialect=postgresql.dialect())
    return " ".join(str(compiled).split()), compiled.params


def test_the_hourly_goal_route_filters_by_the_hour_and_the_day_it_is_asked_for(goals, monkeypatch):
    import db.models as models

    monkeypatch.setattr(goals.router, "HourlyGoal", models.HourlyGoal)
    rows = MagicMock()
    rows.scalars.return_value.all.return_value = []
    goals.db.execute = AsyncMock(return_value=rows)

    assert goals.http.get("/hourly-goals").json() == {"goals": [], "count": 0}
    assert goals.http.get("/hourly-goals", params={"hour": 9, "date": "2026-12-18", "status": "pending"}).status_code == 200
    assert goals.http.get("/hourly-goals", params={"date": "yesterday"}).status_code == 422

    assert "WHERE" not in _statement(goals, 0)[0]
    sql, params = _statement(goals, 1)
    assert "hourly_goals.hour_slot = " in sql and "hourly_goals.created_at >= " in sql and "hourly_goals.created_at < " in sql
    assert 9 in params.values() and "pending" in params.values()
    assert datetime(2026, 12, 18, tzinfo=timezone.utc) in params.values()
    assert datetime(2026, 12, 19, tzinfo=timezone.utc) in params.values()
    assert goals.db.execute.await_count == 2  # the refused date reached no query


# ── GET /goals/sprint-summary ────────────────────────────────────────────────

def _summary(goals, query, latest=None):
    counted, active, newest = MagicMock(), MagicMock(), MagicMock()
    counted.all.return_value = [SimpleNamespace(status="active", count=3, named=2),
                                SimpleNamespace(status="pending", count=4, named=1)]
    active.all.return_value = []
    newest.scalar.return_value = latest
    goals.db.execute = AsyncMock(side_effect=[newest, counted, active] if latest else [counted, active])
    response = goals.http.get(f"/goals/sprint-summary{query}")
    assert response.status_code == 200
    return response.json()


def test_the_sprint_summary_counts_the_sprint_it_is_asked_for(goals):
    named = _summary(goals, "?sprint=sprint-9")

    assert (named["sprint"], named["sprint_goals"], named["total"]) == ("sprint-9", 3, 7)
    assert named["status_counts"] == {"active": 3, "pending": 4} and named["summary"] == "3 active, 4 pending, 0 done"
    assert named["scope"] == "goals of sprint 'sprint-9', of the backlog and without a sprint"
    for position in (0, 1):  # the counts and the top goals read the same goals
        sql, params = _statement(goals, position)
        assert "goals.sprint IN " in sql and "goals.sprint IS NULL" in sql
        assert ["sprint-9", "backlog"] in [list(v) for v in params.values() if isinstance(v, (list, tuple))]

    current = _summary(goals, "", latest="sprint-7")  # "current" is the sprint of the newest goal that has one
    assert (current["sprint"], current["sprint_goals"]) == ("sprint-7", 3)
    assert ["sprint-7", "backlog"] in [list(v) for v in _statement(goals, 1)[1].values() if isinstance(v, (list, tuple))]
