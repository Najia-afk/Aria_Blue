"""
Tests for the hourly_goals skill (Layer 4 — orchestration).

Covers:
- Initialization and health check
- Set hourly goals (valid + invalid hour)
- Get current goals
- Complete a goal
- Day summary generation
- Clear past goals (answers that nothing can be cleared)
- Writes the API did not confirm, and read fallbacks
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from aria_skills.base import SkillConfig, SkillResult, SkillStatus
from aria_skills.hourly_goals import HourlyGoalsSkill


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_skill() -> HourlyGoalsSkill:
    return HourlyGoalsSkill(SkillConfig(name="hourly_goals"))


@pytest.fixture
def mock_api():
    api = AsyncMock()
    api.post = AsyncMock(return_value=SkillResult.ok({"id": "hg_10_0", "hour": 10, "goal": "test"}))
    api.get = AsyncMock(return_value=SkillResult.ok([]))
    api.patch = AsyncMock(return_value=SkillResult.ok({}))
    api.health_check = AsyncMock(return_value=SkillStatus.AVAILABLE)
    return api


# ---------------------------------------------------------------------------
# Initialization
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_initialize(mock_api):
    skill = _make_skill()
    with patch("aria_skills.hourly_goals.get_api_client", new_callable=AsyncMock, return_value=mock_api):
        ok = await skill.initialize()
    assert ok is True
    assert await skill.health_check() == SkillStatus.AVAILABLE


# ---------------------------------------------------------------------------
# Set Goal
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_set_goal_success(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE

    result = await skill.set_goal(hour=10, goal="Write tests", priority="high")
    assert result.success
    # S-250: the keys POST /hourly-goals reads; the priority is stored as the goal's type
    mock_api.post.assert_awaited_once_with("/hourly-goals", data={
        "hour_slot": 10, "goal_type": "high", "description": "Write tests", "status": "pending",
    })


@pytest.mark.asyncio
@pytest.mark.parametrize("priority", [{}, {"priority": None}, {"priority": ""}])
async def test_set_goal_without_a_priority_stores_the_default(mock_api, priority):
    skill = _make_skill()
    skill._api = mock_api

    assert (await skill.set_goal(hour=0, goal="Plan the day", **priority)).success
    assert mock_api.post.await_args.kwargs["data"]["goal_type"] == "normal"


@pytest.mark.asyncio
async def test_set_goal_invalid_hour_low():
    skill = _make_skill()
    skill._api = AsyncMock()
    skill._status = SkillStatus.AVAILABLE

    result = await skill.set_goal(hour=-1, goal="Bad hour")
    assert not result.success
    assert "Hour must be 0-23" in result.error


@pytest.mark.asyncio
async def test_set_goal_invalid_hour_high():
    skill = _make_skill()
    skill._api = AsyncMock()
    skill._status = SkillStatus.AVAILABLE

    result = await skill.set_goal(hour=24, goal="Bad hour")
    assert not result.success
    assert "Hour must be 0-23" in result.error


# S-284: an hourly goal the API did not confirm is a failure that names it; no copy stays in the process.
NOT_CONFIRMED = [
    AsyncMock(side_effect=Exception("API down")),
    AsyncMock(return_value=SkillResult.fail("POST /hourly-goals failed: the API failed (HTTP 500)")),
    AsyncMock(return_value=SkillResult.ok({"created": False, "skipped": True, "reason": "test_or_patch_noise"})),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("post", NOT_CONFIRMED)
async def test_set_goal_not_stored_is_a_failure(mock_api, post):
    skill = _make_skill()
    skill._api = mock_api
    mock_api.post = post

    result = await skill.set_goal(hour=14, goal="Fallback goal")

    assert result.success is False and result.data is None
    assert result.error.startswith("The hourly goal for hour 14 was NOT stored: ")
    assert "api_client__create_goal" in result.error and "/hourly-goals" not in result.error
    assert skill._hourly_goals == {}


@pytest.mark.asyncio
async def test_set_goal_success_answer_is_the_api_answer(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    mock_api.post = AsyncMock(return_value=SkillResult.ok({"created": True, "id": 41}))

    result = await skill.set_goal(hour=10, goal="Write tests", priority="high")

    assert result.success and result.data == {"created": True, "id": 41}  # the id complete_goal takes


# ---------------------------------------------------------------------------
# Get Current Goals
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_current_goals_success(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(return_value=SkillResult.ok([
        {"id": "hg_1", "status": "pending", "goal": "Do X"},
    ]))

    result = await skill.get_current_goals()
    assert result.success
    assert "hour" in result.data
    assert "goals" in result.data
    assert result.data["pending"] == 1


@pytest.mark.asyncio
async def test_get_current_goals_api_failure(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(side_effect=Exception("API down"))
    # A copy in the process is not an answer: nothing writes it, so it would always say "no goals".
    current_hour = datetime.now(timezone.utc).hour
    skill._hourly_goals[current_hour] = [
        {"id": "hg_0", "status": "pending", "goal": "Fallback"},
    ]

    result = await skill.get_current_goals()
    assert not result.success and result.data is None  # a read that failed says so
    assert f"The hourly goals of hour {current_hour} were not read: API down. What you can do: " in result.error


# ---------------------------------------------------------------------------
# Complete Goal
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_complete_goal_success(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.patch = AsyncMock(return_value=SkillResult.ok({"status": "completed"}))

    result = await skill.complete_goal(goal_id="hg_10_0")
    assert result.success and result.data == {"status": "completed"}
    mock_api.patch.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("patch_call", [
    AsyncMock(side_effect=Exception("API down")),
    AsyncMock(return_value=SkillResult.fail(
        "PATCH /hourly-goals/7 failed: the API answered HTTP 404: Hourly goal 7 not found; nothing was updated."
    )),
])
async def test_complete_goal_not_stored_is_a_failure(mock_api, patch_call):
    """S-284: the copy kept in the process is not completed and reported as the stored goal."""
    skill = _make_skill()
    skill._api = mock_api
    mock_api.patch = patch_call
    skill._hourly_goals[3] = [{"id": "7", "status": "pending", "goal": "Old"}]

    result = await skill.complete_goal(goal_id="7")

    assert result.success is False and result.data is None
    assert result.error.startswith("The completion of hourly goal 7 was NOT stored: ")
    assert skill._hourly_goals[3][0]["status"] == "pending"


# ---------------------------------------------------------------------------
# Day Summary
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_day_summary(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(return_value=SkillResult.ok([
        {"status": "completed", "goal": "A"},
        {"status": "pending", "goal": "B"},
    ]))

    result = await skill.get_day_summary()
    assert result.success
    assert result.data["total_goals"] == 2
    assert result.data["completed"] == 1
    assert result.data["completion_rate"] == 50.0


# ---------------------------------------------------------------------------
# Clear Past Goals
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_clear_past_goals_says_that_nothing_was_cleared():
    """S-284: no API route deletes hourly goals, so the tool does not answer "cleared"."""
    skill = _make_skill()
    skill._api = AsyncMock()

    result = await skill.clear_past_goals()

    assert result.success is False and result.error.startswith("No hourly goal was cleared: ")
    assert "hourly_goals__complete_goal" in result.error
    assert skill._api.mock_calls == []
    # S-250: the two calls that close a goal, with their arguments
    assert result.error.endswith(
        'What you can do: mark a goal done with hourly_goals__complete_goal({"goal_id": "<id>"}), or close it with '
        'another status with api_client__update_hourly_goal({"goal_id": "<id>", "status": "failed"}).'
    )
