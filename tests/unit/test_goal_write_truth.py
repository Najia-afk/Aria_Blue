"""S-284: a goal route answers "updated" only when a row was written. No database."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import auth
import routers.goals as goals_router
from deps import get_db

STORED_FIELDS = "title, description, status, progress, priority, sprint, board_column, position, assigned_to, tags, due_date"


@pytest.fixture
def api(monkeypatch, tmp_path):
    """The goal routes over a database double; ``api(rowcount)`` sets how many rows a write matches."""
    (tmp_path / "research").mkdir()
    (tmp_path / "research" / "notes.md").write_text("# Findings\n", encoding="utf-8")
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(tmp_path))
    monkeypatch.setattr(goals_router, "update", MagicMock())
    monkeypatch.setattr(goals_router, "_goal_state", AsyncMock(return_value=("active", "doing")))
    db = MagicMock(commit=AsyncMock())

    async def _fake_db():
        yield db

    app = FastAPI()
    app.include_router(goals_router.router)
    app.dependency_overrides[get_db] = _fake_db

    def _with(rowcount: int = 1):
        db.execute = AsyncMock(return_value=MagicMock(rowcount=rowcount))
        return TestClient(app), db

    return _with


@pytest.mark.parametrize("body", [{}, {"notes": "half way"}, {"completed_at": "2026-12-18T10:00:00Z", "parent_id": "goal-1"}])
def test_goal_update_with_nothing_to_store_is_refused(api, body):
    http, db = api()

    resp = http.patch("/goals/goal-1234", json=body)

    assert resp.status_code == 422
    assert resp.json()["detail"] == f"Goal not updated: the request holds no field this route stores ({STORED_FIELDS})."
    db.execute.assert_not_awaited()
    db.commit.assert_not_awaited()


def test_goal_update_with_only_a_deliverable_is_refused_and_says_it_was_checked(api):
    http, db = api()

    resp = http.patch("/goals/goal-1234", json={"deliverable_path": "research/notes.md"})

    assert resp.status_code == 422
    assert resp.json()["detail"].endswith("deliverable_path was checked and is not stored by itself.")
    db.execute.assert_not_awaited()


@pytest.mark.parametrize("body", [{"progress": 40}, {"status": "completed", "progress": 100}, {"description": "new text"}])
def test_goal_update_that_stores_answers_as_before(api, body):
    http, db = api()

    resp = http.patch("/goals/goal-1234", json=body)

    assert resp.status_code == 200 and resp.json() == {"updated": True}
    db.execute.assert_awaited_once()
    db.commit.assert_awaited_once()


def test_goal_update_of_a_missing_goal_is_still_404(api):
    http, db = api(rowcount=0)

    resp = http.patch("/goals/goal-none", json={"progress": 40})

    assert resp.status_code == 404
    db.commit.assert_not_awaited()


def test_hourly_goal_update_answers_as_before_when_a_row_was_written(api):
    http, db = api()

    resp = http.patch("/hourly-goals/7", json={"status": "completed"})

    assert resp.status_code == 200 and resp.json() == {"updated": True}
    db.commit.assert_awaited_once()


def test_hourly_goal_update_of_a_missing_goal_is_404(api):
    http, db = api(rowcount=0)

    resp = http.patch("/hourly-goals/7", json={"status": "completed"})

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Hourly goal 7 not found; nothing was updated."
    db.commit.assert_not_awaited()


@pytest.mark.parametrize("body", [{}, {"completed_at": "2026-12-18T10:00:00Z"}])
def test_hourly_goal_update_without_a_status_is_refused(api, body):
    http, db = api()

    resp = http.patch("/hourly-goals/7", json=body)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "Hourly goal not updated: the request holds no status, the only field this route stores."
    db.execute.assert_not_awaited()
    db.commit.assert_not_awaited()


# ── Through the layers: skill → api_client → route (what a tool call answers) ────────────────

@pytest.fixture
def through_the_api(monkeypatch):
    """Skills wired to the real client, which talks to the goal routes in-process; ``db`` is the double."""
    import httpx
    from fastapi.responses import JSONResponse

    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", "admin-key")
    monkeypatch.setattr(goals_router, "update", MagicMock())
    monkeypatch.setattr(goals_router, "_goal_state", AsyncMock(return_value=("on_hold", "on_hold")))
    db = MagicMock(commit=AsyncMock(), execute=AsyncMock(return_value=MagicMock(rowcount=0)))

    async def _fake_db():
        yield db

    app = FastAPI()
    app.include_router(goals_router.router)
    app.dependency_overrides[get_db] = _fake_db

    @app.exception_handler(Exception)
    async def _as_the_api_does(request, exc):  # src/api/main.py: a database error becomes a 500 with its text
        return JSONResponse(status_code=500, content={"error": "Internal server error", "detail": str(exc)[:200]})

    client = AriaAPIClient(SkillConfig(name="api_client", config={"max_retries": 1, "base_backoff_seconds": 0.0}))
    client._client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://api.invalid",
    )

    def _skill(cls, name):
        skill = cls(SkillConfig(name=name))
        skill._api = client
        return skill

    yield _skill, db
    asyncio.run(client._client.aclose())


@pytest.mark.asyncio
async def test_a_tool_call_that_stored_nothing_answers_with_the_routes_reason(through_the_api):
    from aria_skills.goals import GoalSchedulerSkill
    from aria_skills.hourly_goals import HourlyGoalsSkill
    from aria_skills.sprint_manager import SprintManagerSkill

    skill, db = through_the_api
    goals, hourly, sprint = skill(GoalSchedulerSkill, "goals"), skill(HourlyGoalsSkill, "hourly_goals"), skill(SprintManagerSkill, "sprint_manager")

    nothing_to_store = await goals.update_goal("goal-1")
    no_such_route = await goals.add_subtask("goal-1", "Step")
    no_such_row = await hourly.complete_goal("7")
    on_hold = await sprint.sprint_move_goal("goal-1", "doing")
    batch = await sprint.sprint_plan("s12", ["goal-1", "goal-2"])

    assert nothing_to_store.error.startswith(
        "The update of goal goal-1 was NOT stored: the API answered HTTP 422: Goal not updated: "
        f"the request holds no field this route stores ({STORED_FIELDS}). No copy of it was kept."
    )
    # S-250: the subtask routes do not exist, so the tool answers before any request reaches the API
    assert no_such_route.error.startswith("add_subtask was not run and nothing was written: the API has no route")
    assert no_such_row.error.startswith(
        "The completion of hourly goal 7 was NOT stored: the API answered HTTP 404: Hourly goal 7 not found; nothing was updated."
    )
    assert on_hold.error == (
        "Failed to move goal: PATCH /goals/goal-1/move failed: the API answered HTTP 403: "
        "This goal is on hold. Only the operator can resume it; work on another goal."
    )
    assert batch.success is False and batch.error.startswith(
        "The assignment to sprint 's12' for 2 of 2 goals (goal-1, goal-2) was NOT stored: the API answered HTTP 403: "
        "This goal is on hold. Only the operator can resume it; work on another goal."
    )
    for answer in (nothing_to_store, no_such_route, no_such_row, on_hold, batch):
        assert answer.success is False and "api.invalid" not in answer.error
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_database_refusal_is_a_failure_without_the_database_message(through_the_api):
    """An insert the database refuses reaches the tool as HTTP 500: a failure that names the goal, not the column."""
    from aria_skills.hourly_goals import HourlyGoalsSkill

    skill, db = through_the_api
    db.commit = AsyncMock(side_effect=RuntimeError('null value in column "hour_slot" of relation "hourly_goals"'))

    result = await skill(HourlyGoalsSkill, "hourly_goals").set_goal(14, "Review the plan")

    assert result.success is False and result.data is None
    assert result.error.startswith("The hourly goal for hour 14 was NOT stored: the API failed (HTTP 500). No copy of it was kept.")
    assert "hour_slot" not in result.error and "api_client__create_goal" in result.error


@pytest.mark.asyncio
async def test_a_tool_call_that_stored_answers_as_before(through_the_api):
    from aria_skills.goals import GoalSchedulerSkill
    from aria_skills.hourly_goals import HourlyGoalsSkill

    skill, db = through_the_api
    db.execute = AsyncMock(return_value=MagicMock(rowcount=1))

    updated = await skill(GoalSchedulerSkill, "goals").update_goal("goal-1", progress=40)
    completed = await skill(HourlyGoalsSkill, "hourly_goals").complete_goal("7")

    assert updated.success and updated.data == {"updated": True}
    assert completed.success and completed.data == {"updated": True}
    assert db.commit.await_count == 2
