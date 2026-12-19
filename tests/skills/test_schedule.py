"""
Tests for the schedule skill (Layer 4 — orchestration).

Covers:
- Initialization and health check
- Reading jobs (get, list, due) and the read fallbacks
- The methods that would change the schedule: they answer before any request (S-250)
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from aria_skills.base import SkillConfig, SkillResult, SkillStatus
from aria_skills.schedule import ScheduleSkill


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_skill() -> ScheduleSkill:
    return ScheduleSkill(SkillConfig(name="schedule"))


@pytest.fixture
def mock_api():
    api = AsyncMock()
    api.post = AsyncMock(return_value=SkillResult.ok({"id": "job_1", "name": "test_job"}))
    api.get = AsyncMock(return_value=SkillResult.ok([]))
    api.put = AsyncMock(return_value=SkillResult.ok({}))
    api.delete = AsyncMock(return_value=SkillResult.ok({}))
    api.health_check = AsyncMock(return_value=SkillStatus.AVAILABLE)
    return api


# ---------------------------------------------------------------------------
# Initialization
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_initialize(mock_api):
    skill = _make_skill()
    with patch("aria_skills.schedule.get_api_client", new_callable=AsyncMock, return_value=mock_api):
        ok = await skill.initialize()
    assert ok is True
    assert await skill.health_check() == SkillStatus.AVAILABLE


# ---------------------------------------------------------------------------
# The schedule is the operator's: no method of the skill changes it
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("method, arguments", [
    ("create_job", {"name": "hourly_check", "schedule": "every 1 hours", "action": "health_check"}),
    ("create_job", {"name": "demo", "schedule": "*/15 * * * *", "type": "heartbeat"}),
    ("enable_job", {"job_id": "job_1"}),
    ("disable_job", {"job_id": "job_1"}),
    ("delete_job", {"job_id": "job_1"}),
    ("mark_job_run", {"job_id": "job_1", "success": True}),
])
async def test_a_method_that_would_change_the_schedule_answers_before_any_request(mock_api, method, arguments):
    """S-250: these called /schedule routes that never existed, then answered from a store nothing fills."""
    skill = _make_skill()
    skill._api = mock_api
    job = {"id": "job_1", "name": "kept", "enabled": True, "schedule": "every 1 hours", "run_count": 0, "next_run": None}
    skill._jobs["job_1"] = dict(job)

    result = await getattr(skill, method)(**arguments)

    assert result.success is False and result.data is None
    assert result.error.startswith(f"{method} was not run and nothing was written: ")
    assert "api_client__get_jobs({})" in result.error
    assert mock_api.mock_calls == [] and skill._jobs == {"job_1": job}


@pytest.mark.asyncio
async def test_get_job_success(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(return_value=SkillResult.ok({"id": "job_1", "name": "my_job"}))

    result = await skill.get_job(job_id="job_1")
    assert result.success
    assert result.data["id"] == "job_1"
    mock_api.get.assert_awaited_once_with("/jobs/job_1")  # the route that serves one job (S-250)


@pytest.mark.asyncio
async def test_get_job_not_found_fallback(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(side_effect=Exception("API down"))

    result = await skill.get_job(job_id="nonexistent")
    assert not result.success
    assert "not found" in result.error.lower()


# ---------------------------------------------------------------------------
# List Jobs
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_jobs(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(return_value=SkillResult.ok([
        {"id": "j1", "enabled": True},
        {"id": "j2", "enabled": False},
    ]))

    result = await skill.list_jobs()
    assert result.success
    assert result.data["total"] == 2
    assert result.data["enabled"] == 1


@pytest.mark.asyncio
async def test_list_jobs_enabled_only(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(return_value=SkillResult.ok({"count": 2, "jobs": [
        {"id": "j1", "enabled": True, "name": "a"},
        {"id": "j2", "enabled": False, "name": "b"},
    ]}))

    result = await skill.list_jobs(enabled_only=True)
    assert result.success
    assert result.data["total"] == 1 and result.data["jobs"][0]["id"] == "j1"
    mock_api.get.assert_awaited_once_with("/jobs")  # the route that lists the jobs; GET /schedule holds none


@pytest.mark.asyncio
async def test_list_jobs_api_failure_is_a_failure_not_an_empty_list(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(side_effect=Exception("API down"))
    skill._jobs = {
        "j1": {"id": "j1", "enabled": True, "name": "a"},
        "j2": {"id": "j2", "enabled": False, "name": "b"},
    }

    result = await skill.list_jobs(enabled_only=True)
    assert not result.success and result.data is None  # the copy in the process is never written: it is no answer
    assert "The scheduled jobs were not read: API down. What you can do: " in result.error
    assert "api_client__get_jobs({})" in result.error


# ---------------------------------------------------------------------------
# Due Jobs
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_due_jobs_success(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(return_value=SkillResult.ok([
        {"id": "j2", "name": "later", "enabled": True, "next_run_at": "2026-12-19T18:00:00+00:00"},
        {"id": "j1", "name": "sooner", "enabled": True, "next_run_at": "2026-12-19T12:15:00+00:00"},
        {"id": "j3", "name": "off", "enabled": False, "next_run_at": None},
    ]))

    result = await skill.get_due_jobs()
    assert result.success
    # No stored field says a job is overdue and the scheduler starts each job itself: none waits for her.
    assert result.data["count"] == 0 and result.data["due_jobs"] == []
    assert [job["id"] for job in result.data["next_jobs"]] == ["j1", "j2"]  # the next starts, soonest first
    assert "the scheduler starts every enabled job at its time" in result.data["note"]


@pytest.mark.asyncio
async def test_get_due_jobs_api_failure_is_a_failure_not_an_empty_list(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(side_effect=Exception("API down"))
    # Create a job whose next_run is in the past
    skill._jobs["j1"] = {
        "id": "j1", "enabled": True,
        "next_run": "2020-01-01T00:00:00+00:00",
    }

    result = await skill.get_due_jobs()
    assert not result.success and result.data is None
    assert "The scheduled jobs were not read: API down. What you can do: " in result.error
