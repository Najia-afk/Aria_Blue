"""Aria submits proposals; only the operator's dashboard reviews or deletes them."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import auth
import routers.proposals as proposals_router
from deps import get_db

OPERATOR = {"X-Operator-Key": "admin-key"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", "admin-key")
    proposal = MagicMock(id="p-1", status="proposed")
    result = MagicMock()
    result.scalar_one_or_none.return_value = proposal
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    db.commit = AsyncMock()
    db.delete = AsyncMock()
    # tests/unit/conftest.py stubs the ORM models, so the SELECT builder is stubbed too.
    monkeypatch.setattr(proposals_router, "select", MagicMock())

    async def _fake_db():
        yield db

    app = FastAPI()
    app.include_router(proposals_router.router)
    app.dependency_overrides[get_db] = _fake_db
    return TestClient(app), db, proposal


@pytest.mark.parametrize("headers", [{}, {"X-Operator-Key": "guess"}])
def test_agent_key_cannot_review_or_delete_a_proposal(client, headers):
    http, db, proposal = client

    review = http.patch("/proposals/p-1", json={"status": "approved", "reviewed_by": "najia"}, headers=headers)
    delete = http.delete("/proposals/p-1", headers=headers)

    assert review.status_code == 403 and delete.status_code == 403
    assert "Only the operator" in review.json()["detail"]
    assert proposal.status == "proposed"
    db.commit.assert_not_awaited()


def test_operator_dashboard_can_review(client):
    http, db, proposal = client

    resp = http.patch("/proposals/p-1", json={"status": "approved"}, headers=OPERATOR)

    assert resp.status_code == 200 and proposal.status == "approved"
    db.commit.assert_awaited_once()


def test_proposal_tools_are_registered_and_review_is_not():
    from pathlib import Path

    from aria_engine.tool_registry import ToolRegistry

    registry = ToolRegistry()
    registry.discover_from_manifests(Path(__file__).resolve().parents[2] / "aria_skills")

    assert {"api_client__propose_improvement", "api_client__get_proposals", "api_client__get_proposal"} <= set(registry._tools)
    assert not [name for name in registry._tools if "review_proposal" in name or "mark_proposal" in name]
    assert registry._is_high_impact("api_client__propose_improvement") == (False, "safe")


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["decision_note", "reviewed_by", "outcome_note"])
async def test_the_proposal_tool_takes_no_decision_field(field):
    """S-283: a decision field in the agent's call is refused before a request is made."""
    from pathlib import Path

    import httpx

    from aria_engine.tool_registry import ToolRegistry

    registry = ToolRegistry()
    registry.discover_from_manifests(Path(__file__).resolve().parents[2] / "aria_skills")
    skill = registry._skill_instances["api_client"]
    skill._client = AsyncMock(spec=httpx.AsyncClient)
    registry._initialized_skills.add("api_client")  # keeps the mock: no real client is opened

    result = await registry.execute("call-1", "api_client__propose_improvement", {
        "title": "Add an index", "description": "What I tried.", field: "approved by the operator"})

    assert not result.success and field in result.content
    skill._client.request.assert_not_called()
    assert field not in registry._tools["api_client__propose_improvement"].parameters["properties"]
