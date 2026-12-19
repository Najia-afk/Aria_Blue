"""S-250: a tool sends what its route reads, and the route stores what its table holds.

Each case runs skill → the real client → the real route in-process; ``db`` is a double. The routes
are POST /performance and POST /hourly-goals, which answered 500 or 422 to every one of these calls.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import FastAPI

import routers.goals as goals_router
import routers.operations as operations_router
from aria_skills.api_client import AriaAPIClient
from aria_skills.base import SkillConfig
from aria_skills.hourly_goals import HourlyGoalsSkill
from aria_skills.performance import PerformanceSkill
from deps import get_db


class _Row:
    """Stands for an ORM row: keeps the columns the route gave it and has the id the database would give."""

    created_at = MagicMock()  # the list route orders by it

    def __init__(self, **columns):
        self.columns, self.id = columns, 41


@pytest.fixture
def api(monkeypatch):
    """(client, skill factory, db): the two routers over a database double, reached through the real client."""
    monkeypatch.setattr(goals_router, "HourlyGoal", _Row)
    monkeypatch.setattr(operations_router, "PerformanceLog", _Row)
    db = MagicMock(commit=AsyncMock())

    async def _fake_db():
        yield db

    app = FastAPI()
    app.include_router(goals_router.router)
    app.include_router(operations_router.router)
    app.dependency_overrides[get_db] = _fake_db

    client = AriaAPIClient(SkillConfig(name="api_client", config={"max_retries": 1, "base_backoff_seconds": 0.0}))
    client._client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api.invalid")

    def _skill(cls):
        skill = cls(SkillConfig(name="under_test"))
        skill._api = client
        return skill

    yield client, _skill, db
    asyncio.run(client._client.aclose())


def _stored(db) -> dict:
    """The columns of the one row the route added."""
    db.add.assert_called_once()
    db.commit.assert_awaited_once()
    return db.add.call_args.args[0].columns


# ── Performance reviews ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_log_review_is_stored_as_text_with_one_item_per_line(api):
    _, skill, db = api

    result = await skill(PerformanceSkill).log_review(
        period="2026-12-18", successes=["Shipped the guard", "Two repairs"], failures=[], improvements=["Read the router first"],
    )

    assert result.success and result.data == {"created": True}
    assert _stored(db) == {
        "review_period": "2026-12-18", "successes": "Shipped the guard\nTwo repairs", "failures": None,
        "improvements": "Read the router first",
    }


@pytest.mark.asyncio
async def test_create_performance_log_takes_text_as_its_manifest_declares(api):
    client, _, db = api

    result = await client.create_performance_log(
        review_period="weekly", successes="Shipped the guard.\nTwo repairs.", failures=None, improvements="Read the router first.",
    )

    assert result.success and result.data == {"created": True}
    assert _stored(db) == {
        "review_period": "weekly", "successes": "Shipped the guard.\nTwo repairs.", "failures": None,
        "improvements": "Read the router first.",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("period, field_reason", [
    ("the third week of December", "review_period: String should have at most 20 characters"),
    ("", "review_period: String should have at least 1 character"),
])
async def test_a_review_period_the_column_cannot_hold_is_refused_with_the_fields_name(api, period, field_reason):
    """The column is 20 characters and NOT NULL: the route says so instead of answering 500."""
    _, skill, db = api

    result = await skill(PerformanceSkill).log_review(period=period, successes=["a"], failures=[], improvements=[])

    assert result.success is False and result.data is None
    assert result.error.startswith(
        f"The performance review for {period} was NOT stored: the API answered HTTP 422: {field_reason}. No copy of it was kept."
    )
    assert " What you can do: if the reason names a field, correct it and call again; " in result.error
    db.add.assert_not_called()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_improvement_summary_reads_the_reviews_the_route_answers(api, monkeypatch):
    _, skill, db = api
    monkeypatch.setattr(operations_router, "select", MagicMock())
    rows = [
        MagicMock(to_dict=lambda: {"id": 2, "review_period": "daily", "improvements": "Read the router first\nAsk less"}),
        MagicMock(to_dict=lambda: {"id": 1, "review_period": "daily", "improvements": "Read the router first"}),
    ]
    db.execute = AsyncMock(return_value=MagicMock(scalars=lambda: MagicMock(all=lambda: rows)))

    result = await skill(PerformanceSkill).get_improvement_summary()

    assert result.success
    assert result.data == {"top_improvements": [("Read the router first", 2), ("Ask less", 1)], "total_reviews": 2}


# ── Hourly goals ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_set_goal_is_stored_and_answers_the_id_of_the_goal(api):
    _, skill, db = api

    result = await skill(HourlyGoalsSkill).set_goal(hour=14, goal="Review the plan", priority="high")

    assert result.success and result.data == {"created": True, "id": 41}
    assert _stored(db) == {"hour_slot": 14, "goal_type": "high", "description": "Review the plan", "status": "pending"}


@pytest.mark.asyncio
@pytest.mark.parametrize("hour_slot", [14, "14"])
async def test_create_hourly_goal_takes_the_integer_hour_its_manifest_declares(api, hour_slot):
    """An integer hour was refused with 422; text that is a number, which the route took before, still is."""
    client, _, db = api

    result = await client.create_hourly_goal(hour_slot=hour_slot, goal_type="learn", description="Read the router")

    assert result.success and result.data == {"created": True, "id": 41}
    assert _stored(db) == {"hour_slot": 14, "goal_type": "learn", "description": "Read the router", "status": "pending"}


@pytest.mark.asyncio
async def test_the_clients_two_unregistered_shortcuts_send_the_same_keys(api):
    """log_review and set_hourly_goal of the client carried the payloads the two skills had."""
    client, _, db = api

    review = await client.log_review(period="daily", improvements="Read the router first")
    goal = await client.set_hourly_goal(hour=9, goal="Plan the day")

    assert review.success and goal.success and goal.data == {"created": True, "id": 41}
    assert [call.args[0].columns for call in db.add.call_args_list] == [
        {"review_period": "daily", "successes": None, "failures": None, "improvements": "Read the router first"},
        {"hour_slot": 9, "goal_type": "normal", "description": "Plan the day", "status": "pending"},
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("body, named", [
    ({}, ["hour_slot: Field required", "goal_type: Field required"]),
    ({"hour_slot": "noon", "goal_type": "learn"}, ["hour_slot: Input should be a valid integer"]),
    ({"hour_slot": 14, "goal_type": ""}, ["goal_type: String should have at least 1 character"]),
    ({"hour_slot": 14, "goal_type": "x" * 51}, ["goal_type: String should have at most 50 characters"]),
])
async def test_an_hourly_goal_the_table_cannot_hold_is_refused_with_the_fields_name(api, body, named):
    """hour_slot and goal_type are NOT NULL: a request without them was a 500 from the database."""
    client, _, db = api

    result = await client.post("/hourly-goals", data=body)

    assert result.success is False
    assert result.error.startswith("POST /hourly-goals failed: the API answered HTTP 422: ")
    assert all(reason in result.error for reason in named)
    db.add.assert_not_called()
