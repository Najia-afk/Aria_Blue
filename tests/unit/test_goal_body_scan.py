"""Goal prose must pass the request body scanner; goal metadata is still scanned."""
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "api"))
from security_middleware import RateLimiter, SecurityMiddleware  # noqa: E402


@pytest.fixture
def client():
    app = FastAPI()
    app.add_middleware(
        SecurityMiddleware,
        rate_limiter=RateLimiter(requests_per_minute=1_000, requests_per_hour=10_000, burst_limit=100),
        max_body_size=2_000_000,
    )

    @app.patch("/goals/{goal_id}")
    async def update_goal(goal_id: str, body: dict):
        return body

    return TestClient(app)


@pytest.mark.parametrize("description", [
    "Acceptance criteria:\n- [ ] Update the README with findings from the experiment",
    "- [x] Operator guidance captured in the plan\nStalled cycles: 1",
    "- [ ] Test covers the system prompt overlay",
    "Blocked: write_artifact(content=..., filename=x.md) answered human_consent_required",
])
def test_work_cycle_goal_descriptions_are_accepted(client, description):
    resp = client.patch("/goals/goal-1", json={"progress": 50, "description": description})

    assert resp.status_code == 200, resp.text


def test_goal_metadata_is_still_scanned(client):
    resp = client.patch("/goals/goal-1", json={"deliverable_path": "../../etc/passwd"})

    assert resp.status_code == 400
