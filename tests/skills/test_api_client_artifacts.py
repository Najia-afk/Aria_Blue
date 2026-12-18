"""E12-S104 / E12-S119: the artifact tools of the api_client skill.

The httpx client is a mock that returns real httpx.Response objects, so the
error text is what the model would actually receive. No network.
"""
from __future__ import annotations

from unittest.mock import AsyncMock

import httpx
import pytest

from aria_skills.api_client import AriaAPIClient
from aria_skills.base import SkillConfig, SkillStatus

API = "http://test-api:8000/api"


@pytest.fixture
def api_client():
    client = AriaAPIClient(SkillConfig(name="api_client", config={
        "api_url": API, "max_retries": 1, "base_backoff_seconds": 0.0,
    }))
    client._client = AsyncMock(spec=httpx.AsyncClient)
    client._api_url = API
    client._status = SkillStatus.AVAILABLE
    return client


def _respond(api_client, status: int, body: dict, method: str = "GET"):
    request = httpx.Request(method, f"{API}/artifacts")
    api_client._client.request.return_value = httpx.Response(status, json=body, request=request)


@pytest.mark.asyncio
async def test_read_miss_tells_the_model_why_and_what_to_call_next(api_client):
    _respond(api_client, 404, {"detail": "Artifact not found: logs/work_cycle_2026-12-13_0915.json"})
    result = await api_client.read_artifact(category="logs", filename="work_cycle_2026-12-13_0915.json")
    assert not result.success
    assert "Artifact not found: logs/work_cycle_2026-12-13_0915.json" in result.error
    assert "api_client__list_artifacts(category='logs', pattern='*work_cycle*')" in result.error
    assert "returned `filename`" in result.error


@pytest.mark.asyncio
async def test_read_ambiguous_name_delivers_the_candidates(api_client):
    detail = "Artifact not found: logs/dup.json. Several files share that name; use one of: a/dup.json, b/dup.json"
    _respond(api_client, 404, {"detail": detail})
    result = await api_client.read_artifact(category="logs", filename="dup.json")
    assert result.error == f"Failed to read artifact (404): {detail}"


@pytest.mark.asyncio
async def test_read_accepts_subfolder_and_list_defaults_to_newest(api_client):
    _respond(api_client, 200, {"success": True})
    assert (await api_client.read_artifact(category="logs", filename="x.json", subfolder="EXP-038/")).success
    api_client._client.request.assert_called_with("GET", "/artifacts/logs/EXP-038/x.json")

    await api_client.list_artifacts(category="logs", pattern="work_cycle_*.json", limit=1)
    params = api_client._client.request.call_args.kwargs["params"]
    assert params == {"limit": 1, "sort": "newest", "category": "logs", "pattern": "work_cycle_*.json"}


@pytest.mark.asyncio
async def test_read_passes_a_range_only_when_asked(api_client):
    _respond(api_client, 200, {"success": True})
    assert (await api_client.read_artifact(category="logs", filename="x.json")).success
    api_client._client.request.assert_called_with("GET", "/artifacts/logs/x.json")
    await api_client.read_artifact(category="logs", filename="x.json", offset=10, limit=5)
    assert api_client._client.request.call_args.kwargs["params"] == {"offset": 10, "limit": 5}


@pytest.mark.asyncio
async def test_proposals_page_size_is_sent_as_per_page(api_client):
    _respond(api_client, 200, {"items": []})
    await api_client.get_proposals(page=2)
    assert api_client._client.request.call_args.kwargs["params"] == {"page": 2}
    await api_client.get_proposals(page=2, limit=5)
    assert api_client._client.request.call_args.kwargs["params"] == {"page": 2, "per_page": 5}


@pytest.mark.asyncio
async def test_proposals_lean_list_is_asked_for_only_when_wanted(api_client):
    """S-283: without `lean` the request is the one sent before; a model may send the word for the flag."""
    _respond(api_client, 200, {"items": []})
    for off in (False, None, "false", "no", 0):
        await api_client.get_proposals(lean=off)
        assert api_client._client.request.call_args.kwargs["params"] == {"page": 1}
    for on in (True, "true", " True ", 1):
        await api_client.get_proposals(status="rejected", lean=on)
        assert api_client._client.request.call_args.kwargs["params"] == {
            "page": 1, "status": "rejected", "lean": "true"}


@pytest.mark.asyncio
async def test_ignored_argument_is_reported_even_when_the_answer_is_a_bare_list(api_client):
    _respond(api_client, 200, {"thoughts": [{"id": "t-1"}]})
    assert (await api_client.get_thoughts(limit=5)).data == [{"id": "t-1"}]
    noted = await api_client.get_thoughts(limit=5, offset=5)
    assert noted.data == {
        "ignored_arguments": ["offset"], "accepted_arguments": ["limit", "page"], "items": [{"id": "t-1"}],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("call, method", [
    (lambda c: c.write_artifact(content="mine", filename="HEARTBEAT.md"), "POST"),
    (lambda c: c.delete_artifact(category="memory", filename="HEARTBEAT.md"), "DELETE"),
])
async def test_protected_file_refusal_reaches_the_model(api_client, call, method):
    detail = "'memory/HEARTBEAT.md' is operator-controlled: you can read it. Write a proposal instead."
    _respond(api_client, 403, {"detail": detail}, method)
    result = await call(api_client)
    assert not result.success
    assert "(403)" in result.error and detail in result.error
