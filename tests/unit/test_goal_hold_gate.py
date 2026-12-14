"""A goal on hold waits for the operator: the agent's key cannot resume or complete it."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import auth
import routers.goals as goals_router
from deps import get_db

OPERATOR = {"X-Operator-Key": "admin-key"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", "admin-key")
    db = MagicMock()
    db.execute = AsyncMock(return_value=MagicMock(rowcount=1))
    db.commit = AsyncMock()
    monkeypatch.setattr(goals_router, "update", MagicMock())
    state = AsyncMock(return_value=("on_hold", "on_hold"))
    monkeypatch.setattr(goals_router, "_goal_state", state)

    async def _fake_db():
        yield db

    app = FastAPI()
    app.include_router(goals_router.router)
    app.dependency_overrides[get_db] = _fake_db
    return TestClient(app), db, state


@pytest.mark.parametrize("method, path, body", [
    ("patch", "/goals/goal-1", {"status": "in_progress"}),
    ("patch", "/goals/goal-1", {"status": "completed", "progress": 100}),
    ("patch", "/goals/goal-1", {"board_column": "doing"}),
    ("patch", "/goals/goal-1/move", {"board_column": "doing", "position": 0}),
    ("patch", "/goals/goal-1/move", {"board_column": "done", "position": 0}),
])
def test_agent_key_cannot_take_a_goal_off_hold(client, method, path, body):
    http, db, _ = client

    resp = getattr(http, method)(path, json=body)

    assert resp.status_code == 403 and "Only the operator" in resp.json()["detail"]
    db.commit.assert_not_awaited()


@pytest.mark.parametrize("path, body", [
    ("/goals/goal-1", {"status": "in_progress"}),
    ("/goals/goal-1/move", {"board_column": "doing", "position": 0}),
])
def test_operator_dashboard_can_resume(client, path, body):
    http, db, _ = client

    assert http.patch(path, json=body, headers=OPERATOR).status_code == 200
    db.commit.assert_awaited()


def test_wrong_operator_key_is_not_the_operator(client):
    http, _, _ = client

    assert http.patch("/goals/goal-1", json={"status": "active"}, headers={"X-Operator-Key": "guess"}).status_code == 403


@pytest.mark.parametrize("body", [
    {"description": "Blocked: needs operator"},   # annotating a parked goal
    {"status": "on_hold"},                        # parking again
    {"progress": 20},
])
def test_agent_may_still_edit_a_parked_goal_without_resuming_it(client, body):
    http, _, _ = client

    assert http.patch("/goals/goal-1", json=body).status_code == 200


def test_goals_that_are_not_on_hold_are_unaffected(client):
    http, _, state = client
    state.return_value = ("active", "doing")

    assert http.patch("/goals/goal-1", json={"status": "completed", "progress": 100}).status_code == 200
    assert http.patch("/goals/goal-1/move", json={"board_column": "on_hold", "position": 0}).status_code == 200
