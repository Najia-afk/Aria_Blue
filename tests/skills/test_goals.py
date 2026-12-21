"""
Tests for the goals skill (Layer 4 — orchestration).

Covers:
- Initialization and health check
- Goal CRUD (create, read, update)
- Subtask management (add, complete)
- Priority and status handling
- Goal listing with filters
- Summary statistics
- Error paths (max active, not found)
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from aria_skills.base import SkillConfig, SkillResult, SkillStatus
from aria_skills.goals import GoalSchedulerSkill


@pytest.fixture(autouse=True)
def no_activity_requests(monkeypatch):
    monkeypatch.setattr("aria_skills.base._post_activity", AsyncMock())
    def no_network(*args, **kwargs):
        raise AssertionError("network access is forbidden in goal skill tests")
    monkeypatch.setattr("socket.socket.connect", no_network)
    monkeypatch.setattr("socket.socket.connect_ex", no_network)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_skill(max_active: int = 10, default_priority: int = 3) -> GoalSchedulerSkill:
    return GoalSchedulerSkill(
        SkillConfig(name="goals", config={
            "max_active_goals": max_active,
            "default_priority": default_priority,
        })
    )


def _empty_board():
    return {"columns": {column: [] for column in ("backlog", "todo", "doing", "on_hold", "done")}}


@pytest.fixture
def mock_api():
    api = AsyncMock()
    api.post = AsyncMock(return_value=SkillResult.ok({}))
    api.get = AsyncMock(return_value=SkillResult.ok([]))
    api.patch = AsyncMock(return_value=SkillResult.ok({}))
    api.put = AsyncMock(return_value=SkillResult.ok({}))
    api.delete = AsyncMock(return_value=SkillResult.ok({}))
    api.health_check = AsyncMock(return_value=SkillStatus.AVAILABLE)
    return api


@pytest.fixture
def offline_goal_route(monkeypatch):
    import sys
    from importlib import import_module

    for name in list(sys.modules):
        if (name.split(".")[0] == "db" or name == "sqlalchemy.ext.asyncio") and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    sqlalchemy_asyncio = import_module("sqlalchemy.ext.asyncio")
    create_engine = sqlalchemy_asyncio.create_async_engine
    monkeypatch.setattr(
        sqlalchemy_asyncio, "create_async_engine",
        lambda url, **kwargs: create_engine(url.replace("+psycopg://", "+asyncpg://"), **kwargs),
    )
    import routers.goals as goal_routes
    return goal_routes


# ---------------------------------------------------------------------------
# Initialization
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_initialize(mock_api):
    skill = _make_skill()
    with patch("aria_skills.goals.get_api_client", new_callable=AsyncMock, return_value=mock_api):
        ok = await skill.initialize()
    assert ok is True
    assert await skill.health_check() == SkillStatus.AVAILABLE


# ---------------------------------------------------------------------------
# Create Goal
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_create_goal_success(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    skill._max_active = 10
    skill._default_priority = 3

    mock_api.post = AsyncMock(return_value=SkillResult.ok({"id": "goal_1", "title": "Test Goal"}))

    result = await skill.create_goal(title="Test Goal", description="A test", priority=2)
    assert result.success
    assert result.data["title"] == "Test Goal"
    mock_api.post.assert_called_once()


@pytest.mark.asyncio
async def test_create_goal_max_active_reached(mock_api):
    skill = _make_skill(max_active=1)
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    skill._max_active = 1
    skill._default_priority = 3
    # Pre-fill one active goal
    skill._goals["g1"] = {"status": "active"}

    result = await skill.create_goal(title="Overflow Goal")
    assert not result.success
    assert "Maximum active goals" in result.error


# S-284: a goal the API did not confirm is a failure that names it; no copy stays in the process.
NOT_CONFIRMED = [
    AsyncMock(side_effect=Exception("API down")),
    AsyncMock(return_value=SkillResult.fail("POST /goals failed: the API failed (HTTP 500)")),
    AsyncMock(return_value=SkillResult.ok({"created": False, "skipped": True, "reason": "test_or_patch_noise"})),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("post", NOT_CONFIRMED)
async def test_create_goal_not_stored_is_a_failure(mock_api, post):
    skill = _make_skill()
    skill._api = mock_api
    skill._max_active = 10
    skill._default_priority = 3
    mock_api.post = post

    result = await skill.create_goal(title="Fallback Goal")

    assert result.success is False and result.data is None
    assert result.error.startswith("Goal 'Fallback Goal' was NOT stored: ")
    assert "What you can do" in result.error and "/goals" not in result.error
    assert skill._goals == {}


@pytest.mark.asyncio
async def test_create_goal_success_answer_keeps_its_shape(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._max_active = 10
    skill._default_priority = 3
    mock_api.post = AsyncMock(return_value=SkillResult.ok({"id": "uuid-1", "goal_id": "goal-abc12345", "created": True}))

    result = await skill.create_goal(title="Stored Goal", description="d", tags=["s12"])

    assert result.success and result.error is None
    created_at = result.data.pop("created_at")
    assert created_at and result.data == {
        "id": "uuid-1", "title": "Stored Goal", "description": "d", "priority": 3, "status": "active",
        "progress": 0, "due_date": None, "parent_id": None, "tags": ["s12"], "subtasks": [], "notes": [],
        "goal_id": "goal-abc12345", "created": True,
    }
    assert list(skill._goals) == ["goal_1"]


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments, named", [
    ({"parent_id": "goal-parent"}, "parent_id"),
    ({"sprint": "s12"}, "'sprint'"),
])
async def test_create_goal_refuses_what_a_goal_cannot_store(mock_api, arguments, named):
    skill = _make_skill()
    skill._api = mock_api
    skill._max_active = 10
    skill._default_priority = 3

    result = await skill.create_goal(title="Child", **arguments)

    assert result.success is False and named in result.error
    assert "create_goal was not run and nothing was written" in result.error
    mock_api.post.assert_not_called()
    assert skill._goals == {}


@pytest.mark.asyncio
async def test_create_goal_with_tags_and_due_date(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    skill._max_active = 10
    skill._default_priority = 3
    mock_api.post = AsyncMock(return_value=SkillResult.ok({}))

    due = datetime(2026, 3, 1, tzinfo=timezone.utc)
    result = await skill.create_goal(title="Tagged Goal", tags=["sprint7"], due_date=due)
    assert result.success


# ---------------------------------------------------------------------------
# Update Goal
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_update_goal_status(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.patch = AsyncMock(return_value=SkillResult.ok({"status": "completed", "progress": 100}))

    result = await skill.update_goal(goal_id="goal_1", status="completed")
    assert result.success
    mock_api.patch.assert_called_once()


@pytest.mark.asyncio
async def test_update_goal_progress_100_sets_completed(mock_api):
    """Setting progress to 100 should also set status to completed."""
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.patch = AsyncMock(return_value=SkillResult.ok({"updated": True}))

    result = await skill.update_goal(goal_id="goal_1", progress=100)

    assert result.success and result.data == {"updated": True}
    sent = mock_api.patch.await_args.kwargs["data"]
    assert sent["status"] == "completed" and sent["progress"] == 100


@pytest.mark.asyncio
@pytest.mark.parametrize("patch_call", [
    AsyncMock(side_effect=Exception("API down")),
    AsyncMock(return_value=SkillResult.fail("PATCH /goals/goal_1 failed: the API answered HTTP 404: Goal goal_1 not found")),
    AsyncMock(return_value=SkillResult.ok({"updated": False, "skipped": True, "reason": "test_or_patch_noise"})),
])
async def test_update_goal_not_stored_is_a_failure(mock_api, patch_call):
    """S-284: the copy kept in the process is not edited and reported as the update."""
    skill = _make_skill()
    skill._api = mock_api
    mock_api.patch = patch_call
    skill._goals["goal_1"] = {"id": "goal_1", "title": "T", "status": "active", "progress": 50, "priority": 3}

    result = await skill.update_goal(goal_id="goal_1", progress=100)

    assert result.success is False and result.data is None
    assert result.error.startswith("The update of goal goal_1 was NOT stored: ")
    assert skill._goals["goal_1"]["progress"] == 50 and skill._goals["goal_1"]["status"] == "active"


@pytest.mark.asyncio
async def test_update_goal_refuses_notes_before_anything_is_sent(mock_api):
    skill = _make_skill()
    skill._api = mock_api

    result = await skill.update_goal(goal_id="goal_1", progress=40, notes="half way")

    assert result.success is False and "notes cannot be stored" in result.error
    assert "api_client__update_goal" in result.error
    mock_api.patch.assert_not_called()


# ---------------------------------------------------------------------------
# Get Goal
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_goal_success(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(return_value=SkillResult.ok({"id": "goal_1", "title": "My Goal"}))

    result = await skill.get_goal(goal_id="goal_1")
    assert result.success
    assert result.data["id"] == "goal_1"


# ---------------------------------------------------------------------------
# Subtask Management
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("call, tool, instead", [
    (lambda s: s.add_subtask(parent_id="goal_1", title="Do thing"), "add_subtask", "api_client__create_goal("),
    (lambda s: s.complete_subtask(parent_id="goal_1", subtask_id="goal_1_sub_1"), "complete_subtask", "api_client__update_goal("),
])
async def test_a_subtask_tool_answers_before_any_request_and_names_the_call_to_make(mock_api, call, tool, instead):
    """S-250: no goal route stores subtasks, so nothing is sent; the copy in the process is not edited either."""
    skill = _make_skill()
    skill._api = mock_api
    skill._goals["goal_1"] = {
        "id": "goal_1", "subtasks": [{"id": "goal_1_sub_1", "title": "Do thing", "status": "pending"}], "progress": 0,
    }

    result = await call(skill)

    assert result.success is False and result.data is None
    assert result.error.startswith(f"{tool} was not run and nothing was written: the API has no route and no table for subtasks")
    assert instead in result.error
    assert mock_api.mock_calls == []
    assert skill._goals["goal_1"]["subtasks"] == [{"id": "goal_1_sub_1", "title": "Do thing", "status": "pending"}]


# ---------------------------------------------------------------------------
# List Goals
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_goals_with_filters(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(return_value=SkillResult.ok([
        {"id": "g1", "status": "active", "priority": 1},
    ]))

    result = await skill.list_goals(status="active", priority=1, limit=5)
    assert result.success


@pytest.mark.asyncio
async def test_list_goals_board_column_status(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE

    mock_api.get = AsyncMock(return_value=SkillResult.ok({"items": []}))
    mock_api.get_goal_board = AsyncMock(return_value=SkillResult.ok({
        "columns": {
            "backlog": [{"id": "g1", "board_column": "backlog", "priority": 2}],
            "todo": [{"id": "g2", "board_column": "todo", "priority": 1}],
            "doing": [{"id": "g3", "board_column": "doing", "priority": 3}],
            "on_hold": [],
            "done": [{"id": "g4", "board_column": "done", "priority": 4}],
        }
    }))
    mock_api.get_goal_archive = AsyncMock(return_value=SkillResult.ok({"items": [], "total": 0}))

    result = await skill.list_goals(status="doing", limit=10)
    assert result.success
    assert result.data["total"] == 1
    assert result.data["goals"][0]["id"] == "g3"
    assert result.data["board_counts"]["backlog"] == 1


@pytest.mark.asyncio
async def test_get_summary_includes_board_column_counts(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE

    mock_api.get = AsyncMock(return_value=SkillResult.ok({
        "goals": [
            {"id": "g1", "status": "active", "priority": 1},
            {"id": "g2", "status": "completed", "priority": 2},
        ], "total": 2, "page": 1, "limit": 25, "pages": 1,
    }))
    mock_api.get_goal_board = AsyncMock(return_value=SkillResult.ok({
        "columns": {
            "backlog": [{"id": "g1"}],
            "todo": [{"id": "g2"}],
            "doing": [],
            "on_hold": [],
            "done": [{"id": "g3"}],
        }
    }))
    mock_api.get_goal_archive = AsyncMock(return_value=SkillResult.ok({"total": 7, "items": [{"id": "a1"}]}))

    result = await skill.get_summary()
    assert result.success
    assert result.data["by_board_column"]["backlog"] == 1
    assert result.data["by_board_column"]["todo"] == 1
    assert result.data["by_board_column"]["done"] == 1
    assert result.data["by_board_column"]["archived"] == 7


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_summary(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._status = SkillStatus.AVAILABLE
    mock_api.get = AsyncMock(return_value=SkillResult.ok({
        "items": [
            {"id": "g1", "status": "active", "priority": 1},
            {"id": "g2", "status": "completed", "priority": 2},
        ],
        "total": 2, "page": 1, "limit": 25, "pages": 1,
    }))
    mock_api.get_goal_board.return_value = SkillResult.ok(_empty_board())
    mock_api.get_goal_archive.return_value = SkillResult.ok({"total": 0, "items": []})

    result = await skill.get_summary()
    assert result.success
    assert result.data["total"] == 2
    assert result.data["by_status"]["active"] == 1
    assert result.data["by_status"]["completed"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("due, expected", [
    ("2026-03-01", "2026-03-01"),
    ("2026-03-01T10:30:00Z", "2026-03-01T10:30:00Z"),
    ("2026-03-01T10:30:00+05:30", "2026-03-01T10:30:00+05:30"),
    (date(2026, 3, 1), "2026-03-01"),
    (datetime(2026, 3, 1, 10, 30), "2026-03-01T10:30:00"),
    (datetime(2026, 3, 1, tzinfo=timezone.utc), "2026-03-01T00:00:00+00:00"),
])
async def test_create_date_through_registry(mock_api, due, expected):
    from aria_engine.tool_registry import ToolRegistry

    skill = _make_skill()
    skill._api, skill._max_active, skill._default_priority = mock_api, 10, 3
    registry = ToolRegistry()
    registry.register_tool("goals__create_goal", "create", {}, skill.create_goal)

    result = await registry.execute("call", "goals__create_goal", {"title": "Deadline", "due_date": due})

    assert result.success, result.content
    assert json.loads(result.content)["data"]["due_date"] == expected
    assert mock_api.post.await_args.kwargs["data"]["due_date"] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("due", ["not-a-date", "2026-02-30", 123, []])
async def test_invalid_date_is_refused_without_write(mock_api, due):
    skill = _make_skill()
    skill._api, skill._max_active, skill._default_priority = mock_api, 10, 3
    result = await skill.create_goal("Deadline", due_date=due)
    assert not result.success and "due_date" in result.error
    mock_api.post.assert_not_awaited()
    assert not skill._goals


@pytest.mark.asyncio
async def test_empty_date_remains_unspecified(mock_api):
    skill = _make_skill()
    skill._api, skill._max_active, skill._default_priority = mock_api, 10, 3
    result = await skill.create_goal("Deadline", due_date="")
    assert result.success and mock_api.post.await_args.kwargs["data"]["due_date"] is None


@pytest.mark.asyncio
async def test_actions_use_page_items_and_api_total_without_reordering(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    items = [{"id": "g1", "priority": 1}, {"id": "g2", "priority": 2}]
    mock_api.get.return_value = SkillResult.ok(
        {"items": items, "total": 9, "page": 1, "limit": 2, "pages": 5}
    )
    result = await skill.get_next_actions(limit=2)
    assert result.success
    assert result.data == {"next_actions": items, "total_active": 9}
    mock_api.get.assert_awaited_once_with("/goals", params={"status": "active", "limit": 2})


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [[{"id": "g1"}], {"goals": [{"id": "g1"}]}])
async def test_actions_legacy_results_do_not_invent_a_total(mock_api, payload):
    skill = _make_skill()
    skill._api = mock_api
    mock_api.get.return_value = SkillResult.ok(payload)
    result = await skill.get_next_actions()
    assert result.success and result.data == {"next_actions": [{"id": "g1"}], "total_active": None}


@pytest.mark.asyncio
async def test_summary_reads_all_pages_and_checks_total(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    first = [{"id": f"g{i}", "status": "active", "priority": 1} for i in range(25)]
    last = [{"id": "g25", "status": "completed", "priority": 2}]
    mock_api.get.side_effect = [
        SkillResult.ok({"items": first, "total": 26, "page": 1, "limit": 25, "pages": 2}),
        SkillResult.ok({"items": last, "total": 26, "page": 2, "limit": 25, "pages": 2}),
    ]
    mock_api.get_goal_board.return_value = SkillResult.ok(_empty_board())
    mock_api.get_goal_archive.return_value = SkillResult.ok({"total": 7, "items": [{"id": "a1"}]})
    result = await skill.get_summary()
    assert result.success, result.error
    assert result.data["total"] == 26
    assert result.data["by_status"]["active"] == 25
    assert result.data["by_status"]["completed"] == 1
    assert result.data["by_priority"][1] == 25 and result.data["by_priority"][2] == 1
    assert result.data["by_board_column"]["archived"] == 7
    assert "snapshot" in result.data["aggregation_note"]
    assert mock_api.get.await_args_list[1].kwargs["params"] == {"page": 2, "limit": 25}


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [
    {"items": [], "total": 0, "page": 1, "limit": 25, "pages": 0},
    {"goals": [], "total": 0},
])
async def test_empty_summary_with_known_total(mock_api, payload):
    skill = _make_skill()
    skill._api = mock_api
    mock_api.get.return_value = SkillResult.ok(payload)
    mock_api.get_goal_board.return_value = SkillResult.ok(_empty_board())
    mock_api.get_goal_archive.return_value = SkillResult.ok({"total": 0, "items": []})
    result = await skill.get_summary()
    assert result.success and result.data["total"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [
    [{"id": "g1"}],
    {"items": [{"id": "g1"}], "total": 1, "page": 2, "limit": 25, "pages": 1},
    {"items": [{"status": "active", "priority": 1}], "total": 1},
])
async def test_summary_rejects_unverifiable_page(mock_api, payload):
    skill = _make_skill()
    skill._api = mock_api
    mock_api.get.return_value = SkillResult.ok(payload)
    result = await skill.get_summary()
    assert not result.success and result.data is None


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["first", "second", "changed", "duplicate", "board", "archive", "unknown"])
async def test_summary_fails_rather_than_claim_incomplete_counts(mock_api, failure):
    skill = _make_skill()
    skill._api = mock_api
    first = [{"id": f"g{i}", "status": "active", "priority": 1} for i in range(25)]
    page1 = {"items": first, "total": 26, "page": 1, "limit": 25, "pages": 2}
    page2 = {"items": [{"id": "g25", "status": "completed", "priority": 2}],
             "total": 26, "page": 2, "limit": 25, "pages": 2}
    if failure == "changed":
        page2["total"] = 27
    if failure == "duplicate":
        page2["items"][0]["id"] = "g0"
    if failure == "unknown":
        page1 = {"items": first}
    mock_api.get.side_effect = [
        SkillResult.fail("first page unavailable") if failure == "first" else SkillResult.ok(page1),
        SkillResult.fail("second page unavailable") if failure == "second" else SkillResult.ok(page2),
    ]
    mock_api.get_goal_board.return_value = (
        SkillResult.fail("board unavailable") if failure == "board" else SkillResult.ok(_empty_board())
    )
    mock_api.get_goal_archive.return_value = (
        SkillResult.fail("archive unavailable") if failure == "archive" else SkillResult.ok({"total": 0, "items": []})
    )
    result = await skill.get_summary()
    assert not result.success and result.error and result.data is None


@pytest.mark.asyncio
async def test_actions_api_failure_is_not_reported_as_cached_total(mock_api):
    skill = _make_skill()
    skill._api = mock_api
    skill._goals["g1"] = {"status": "active", "priority": 1}
    mock_api.get.return_value = SkillResult.fail("unavailable")
    result = await skill.get_next_actions()
    assert not result.success and "unavailable" in result.error


@pytest.mark.asyncio
@pytest.mark.parametrize("due, expected", [
    ("2026-03-01", datetime(2026, 3, 1)),
    ("2026-03-01T10:30:00Z", datetime(2026, 3, 1, 10, 30, tzinfo=timezone.utc)),
    (datetime(2026, 3, 1, 10, 30), datetime(2026, 3, 1, 10, 30)),
])
async def test_date_reaches_route_as_datetime_without_network(monkeypatch, offline_goal_route, due, expected):
    import httpx
    from fastapi import FastAPI
    from aria_engine.tool_registry import ToolRegistry
    from aria_skills.api_client import AriaAPIClient
    from deps import get_db
    goal_routes = offline_goal_route

    db = MagicMock(commit=AsyncMock())
    monkeypatch.setattr(goal_routes.ticket_mirror, "follow", AsyncMock())

    async def fake_db():
        yield db

    app = FastAPI()
    app.include_router(goal_routes.router)
    app.dependency_overrides[get_db] = fake_db
    client = AriaAPIClient(SkillConfig(name="api_client"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api.invalid") as http:
        client._client = http
        skill = _make_skill()
        skill._api, skill._max_active, skill._default_priority = client, 10, 3
        registry = ToolRegistry()
        registry.register_tool("goals__create_goal", "create", {}, skill.create_goal)
        result = await registry.execute("call", "goals__create_goal", {"title": "Deadline", "due_date": due})

    assert result.success, result.content
    assert db.add.call_args.args[0].due_date == expected
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_route_target_date_and_refusals(monkeypatch, offline_goal_route):
    import httpx
    from fastapi import FastAPI
    from deps import get_db
    goal_routes = offline_goal_route

    db = MagicMock(commit=AsyncMock())
    monkeypatch.setattr(goal_routes.ticket_mirror, "follow", AsyncMock())

    async def fake_db():
        yield db

    app = FastAPI()
    app.include_router(goal_routes.router)
    app.dependency_overrides[get_db] = fake_db
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api.invalid") as http:
        response = await http.post("/goals", json={"title": "Bad", "target_date": "2026-02-30"})
        assert response.status_code == 422
        db.add.assert_not_called()
        db.commit.assert_not_awaited()
        refused = await http.post("/goals", headers={"X-Aria-Test": "1"}, json={"title": "Refused", "due_date": "2026-03-01"})
        assert refused.status_code == 422
        db.add.assert_not_called()
        response = await http.post("/goals", json={"title": "Fallback", "target_date": "2026-03-01T10:30:00+05:30"})
        assert response.status_code == 200
    assert db.add.call_args.args[0].due_date.isoformat() == "2026-03-01T10:30:00+05:30"
    db.commit.assert_awaited_once()
