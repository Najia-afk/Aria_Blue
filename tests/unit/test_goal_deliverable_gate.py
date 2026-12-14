"""S-122: PATCH /goals/{goal_id} must not accept a deliverable that is not on disk.

Runs without Docker or a database: tests/unit/conftest.py stubs ``db``, the
session dependency is overridden, and the SQL ``update`` builder is replaced
so the values that would be written can be inspected.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import routers.goals as goals_router
from deps import get_db


@pytest.fixture
def memories(tmp_path, monkeypatch):
    root = tmp_path / "aria_memories"
    (root / "research").mkdir(parents=True)
    (root / "research" / "notes.md").write_text("findings", encoding="utf-8")
    (root / "research" / "empty.md").write_text("", encoding="utf-8")
    (tmp_path / "outside.md").write_text("not an artifact", encoding="utf-8")
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(root))
    return root


@pytest.fixture
def api(monkeypatch):
    """TestClient plus the fake session and the captured UPDATE builder."""
    db = MagicMock()
    db.execute = AsyncMock(return_value=MagicMock(rowcount=1))
    db.commit = AsyncMock()
    update_stmt = MagicMock()
    monkeypatch.setattr(goals_router, "update", update_stmt)
    # The goal is not on hold in these tests (see test_goal_hold_gate.py).
    monkeypatch.setattr(goals_router, "_goal_state", AsyncMock(return_value=("active", "doing")))

    async def _fake_db():
        yield db

    app = FastAPI()
    app.include_router(goals_router.router)
    app.dependency_overrides[get_db] = _fake_db
    return TestClient(app), db, update_stmt


def _written_values(update_stmt) -> dict:
    return update_stmt.return_value.where.return_value.values.call_args.kwargs


def test_update_without_deliverable_is_unchanged(api, memories):
    client, db, update_stmt = api

    resp = client.patch("/goals/goal-1234", json={"progress": 40})

    assert resp.status_code == 200
    assert resp.json() == {"updated": True}
    assert _written_values(update_stmt) == {"progress": 40}
    db.commit.assert_awaited_once()


def test_existing_deliverable_is_verified_and_not_stored(api, memories):
    client, db, update_stmt = api

    resp = client.patch(
        "/goals/goal-1234",
        json={"status": "completed", "progress": 100, "deliverable_path": "research/notes.md"},
    )

    assert resp.status_code == 200
    assert resp.json() == {"updated": True, "deliverable": {"path": "research/notes.md", "size": 8}}
    values = _written_values(update_stmt)
    assert "deliverable_path" not in values
    assert values["progress"] == 100 and values["board_column"] == "done"


def test_aria_memories_prefix_resolves_to_canonical_path(api, memories):
    client, _, _ = api

    resp = client.patch(
        "/goals/goal-1234",
        json={"progress": 50, "deliverable_path": "aria_memories/research/notes.md"},
    )

    assert resp.status_code == 200
    assert resp.json()["deliverable"]["path"] == "research/notes.md"


@pytest.mark.parametrize(
    "claimed, reason",
    [
        ("research/never_written.md", "does not exist"),
        ("research", "is not a file"),
        ("research/empty.md", "is empty"),
        ("../outside.md", "is outside aria_memories"),
        ("research/../../outside.md", "is outside aria_memories"),
    ],
)
def test_unverifiable_deliverable_rejects_the_whole_update(api, memories, claimed, reason):
    client, db, _ = api

    resp = client.patch(
        "/goals/goal-1234",
        json={"status": "completed", "progress": 100, "deliverable_path": claimed},
    )

    assert resp.status_code == 422
    assert reason in resp.json()["detail"]
    db.execute.assert_not_awaited()
    db.commit.assert_not_awaited()


def test_absolute_path_outside_storage_is_rejected(api, memories, tmp_path):
    client, db, _ = api

    resp = client.patch(
        "/goals/goal-1234",
        json={"progress": 100, "deliverable_path": str(tmp_path / "outside.md")},
    )

    assert resp.status_code == 422
    db.execute.assert_not_awaited()


def test_blank_deliverable_counts_as_not_sent(api, memories):
    client, db, _ = api

    resp = client.patch("/goals/goal-1234", json={"progress": 10, "deliverable_path": "  "})

    assert resp.status_code == 200
    assert resp.json() == {"updated": True}
    db.execute.assert_awaited_once()
