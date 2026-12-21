"""
Tests for the api_client skill (Layer 1).

Covers:
- Initialization with env vars and config
- Generic HTTP verb methods (get/post/patch/put/delete)
- Domain methods (goals, memories, activities, etc.)
- Error handling (connection errors, timeouts, HTTP 4xx/5xx)
- Auth header propagation
- Circuit breaker behaviour
"""
from __future__ import annotations

import os
import time
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from aria_skills.api_client import AriaAPIClient
from aria_skills.base import SkillConfig, SkillResult, SkillStatus


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_response(status_code: int = 200, json_data: dict | None = None):
    """Build a fake httpx.Response."""
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status_code
    resp.json.return_value = json_data or {}
    resp.raise_for_status = MagicMock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            message=f"{status_code}", request=MagicMock(), response=resp,
        )
    return resp


@pytest.fixture
def api_client():
    """Return an AriaAPIClient with a mocked httpx.AsyncClient."""
    cfg = SkillConfig(name="api_client", config={
        "api_url": "http://test-api:8000/api",
        "timeout": 5,
        "max_retries": 1,
        "base_backoff_seconds": 0.0,
        "circuit_failure_threshold": 3,
        "circuit_reset_seconds": 0.1,
    })
    client = AriaAPIClient(cfg)
    # Inject a mock httpx client directly
    mock_httpx = AsyncMock(spec=httpx.AsyncClient)
    client._client = mock_httpx
    client._api_url = "http://test-api:8000/api"
    client._status = SkillStatus.AVAILABLE
    return client


# ---------------------------------------------------------------------------
# Initialization
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_initialize_default_url():
    """Without env var, uses default api_url from config."""
    cfg = SkillConfig(name="api_client", config={"api_url": "http://my-api:9000/api"})
    client = AriaAPIClient(cfg)
    with patch("aria_skills.api_client.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value = AsyncMock()
        result = await client.initialize()
        assert result is True
        assert client._api_url == "http://my-api:9000/api"
        assert client._status == SkillStatus.AVAILABLE
        await client.close()


@pytest.mark.asyncio
async def test_initialize_from_env():
    """ARIA_API_URL env var overrides the default."""
    cfg = SkillConfig(name="api_client", config={})
    client = AriaAPIClient(cfg)
    with (
        patch.dict(os.environ, {"ARIA_API_URL": "http://env-api:8080/api"}),
        patch("aria_skills.api_client.httpx.AsyncClient") as mock_cls,
    ):
        mock_cls.return_value = AsyncMock()
        await client.initialize()
        assert client._api_url == "http://env-api:8080/api"
        await client.close()


@pytest.mark.asyncio
async def test_initialize_with_api_key():
    """ARIA_API_KEY should be propagated as X-API-Key header."""
    cfg = SkillConfig(name="api_client", config={})
    client = AriaAPIClient(cfg)
    with (
        patch.dict(os.environ, {"ARIA_API_KEY": "test-key-42"}),
        patch("aria_skills.api_client.httpx.AsyncClient") as mock_cls,
    ):
        mock_cls.return_value = AsyncMock()
        await client.initialize()
        # The AsyncClient constructor should have been called with headers including X-API-Key
        call_kwargs = mock_cls.call_args[1]
        assert call_kwargs["headers"]["X-API-Key"] == "test-key-42"
        await client.close()


# ---------------------------------------------------------------------------
# Generic HTTP verbs
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_success(api_client):
    """Generic GET returns SkillResult.ok on 200."""
    api_client._client.request = AsyncMock(
        return_value=_make_response(200, {"items": [1, 2, 3]})
    )
    result = await api_client.get("/some-path")
    assert result.success is True
    assert result.data == {"items": [1, 2, 3]}


@pytest.mark.asyncio
async def test_post_success(api_client):
    """Generic POST returns SkillResult.ok on 200."""
    api_client._client.request = AsyncMock(
        return_value=_make_response(200, {"id": 42})
    )
    result = await api_client.post("/some-path", data={"key": "val"})
    assert result.success is True
    assert result.data["id"] == 42


@pytest.mark.asyncio
@pytest.mark.parametrize("error_code", [None, "other_error"])
async def test_ordinary_429_post_still_retries(api_client, error_code):
    api_client._max_retries = 3
    throttled = _make_response(429, {"detail": "Allowance refused"})
    throttled.headers = {"X-Aria-Error-Code": error_code} if error_code else {}
    api_client._client.request.side_effect = [throttled, throttled, _make_response(200, {"ok": True})]
    with patch("aria_skills.api_client.asyncio.sleep", new_callable=AsyncMock) as sleep:
        result = await api_client.post("/engine/chat/sessions/id/messages")
    assert result.success and result.data == {"ok": True}
    assert api_client._client.request.await_count == 3
    assert sleep.await_count == 2
    assert not api_client._is_circuit_open()


@pytest.mark.asyncio
async def test_non_429_with_refusal_header_is_still_server_failure(api_client):
    api_client._max_retries = 2
    failed = _make_response(503, {"detail": "unavailable"})
    failed.headers = {"X-Aria-Error-Code": "allowance_refused"}
    api_client._client.request.return_value = failed
    result = await api_client.post("/engine/chat/sessions/id/messages")
    assert not result.success and "HTTP 503" in result.error
    assert api_client._client.request.await_count == 2
    assert api_client._consecutive_failures == 1


@pytest.mark.asyncio
async def test_exhausted_throttling_still_records_failure(api_client):
    api_client._max_retries = 3
    api_client._circuit_failure_threshold = 1
    throttled = _make_response(429, {"detail": "slow down"})
    throttled.headers = {}
    api_client._client.request.return_value = throttled
    result = await api_client.post("/engine/chat/sessions/id/messages")
    assert not result.success and "HTTP 429" in result.error
    assert api_client._client.request.await_count == 3
    assert api_client._is_circuit_open()


@pytest.mark.asyncio
async def test_patch_success(api_client):
    """Generic PATCH returns SkillResult.ok on 200."""
    api_client._client.request = AsyncMock(
        return_value=_make_response(200, {"updated": True})
    )
    result = await api_client.patch("/items/1", data={"name": "new"})
    assert result.success is True


@pytest.mark.asyncio
async def test_delete_success(api_client):
    """Generic DELETE returns SkillResult.ok on 200."""
    api_client._client.request = AsyncMock(
        return_value=_make_response(200, {"deleted": True})
    )
    result = await api_client.delete("/items/1")
    assert result.success is True


# ---------------------------------------------------------------------------
# Domain methods
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_activities(api_client):
    """get_activities delegates to GET /activities."""
    api_client._client.request = AsyncMock(
        return_value=_make_response(200, {"activities": []})
    )
    result = await api_client.get_activities(limit=10)
    assert result.success is True
    api_client._client.request.assert_called_once()
    method, path = api_client._client.request.call_args[0][:2]
    assert method == "GET"
    assert "/activities" in path


@pytest.mark.asyncio
async def test_create_goal(api_client):
    """create_goal delegates to POST /goals."""
    api_client._client.request = AsyncMock(
        return_value=_make_response(200, {"id": "goal-1"})
    )
    result = await api_client.create_goal(title="Ship v2")
    assert result.success is True
    api_client._client.request.assert_called_once()
    method, path = api_client._client.request.call_args[0][:2]
    assert method == "POST"
    assert "/goals" in path


@pytest.mark.asyncio
@pytest.mark.parametrize("method, arguments", [
    ("create_goal", {"title": "Ship v2"}),
    ("update_goal", {"goal_id": "goal-1", "title": "Ship v2"}),
])
@pytest.mark.parametrize("owner", [None, "analyst"])
async def test_goal_owner_is_optional_and_forwarded(api_client, method, arguments, owner):
    api_client._client.request = AsyncMock(return_value=_make_response(200, {"updated": True}))
    result = await getattr(api_client, method)(**arguments, **({"assigned_to": owner} if owner else {}))
    assert result.success
    body = api_client._client.request.call_args.kwargs["json"]
    assert body.get("assigned_to") == owner
    assert ("assigned_to" in body) == (owner is not None)


def test_goal_manifests_offer_optional_owner():
    import json
    from pathlib import Path

    manifest = json.loads((Path(__file__).resolve().parents[2] / "aria_skills/api_client/skill.json").read_text())
    tools = {tool["name"]: tool["parameters"] for tool in manifest["tools"]}
    for name, required in (("create_goal", ["title"]), ("update_goal", ["goal_id"])):
        assert tools[name]["properties"]["assigned_to"]["type"] == "string"
        assert tools[name]["required"] == required


@pytest.mark.asyncio
@pytest.mark.parametrize("method, arguments", [
    ("create_goal", {"title": "Ship v2", "assigned_to": "analyst"}),
    ("update_goal", {"goal_id": "goal-1", "assigned_to": "analyst"}),
])
async def test_goal_owner_write_refusal_remains_a_failure(api_client, method, arguments):
    request = httpx.Request("POST", "http://test-api:8000/api/goals")
    api_client._client.request = AsyncMock(return_value=httpx.Response(
        422, json={"detail": "owner refused"}, request=request
    ))
    result = await getattr(api_client, method)(**arguments)
    assert not result.success and "owner refused" in result.error
    assert api_client._client.request.call_args.kwargs["json"]["assigned_to"] == "analyst"


@pytest.mark.asyncio
async def test_set_memory(api_client):
    """set_memory delegates to POST /memories."""
    api_client._client.request = AsyncMock(
        return_value=_make_response(200, {"key": "foo"})
    )
    result = await api_client.set_memory("foo", "bar")
    assert result.success is True
    api_client._client.request.assert_called_once()
    method, path = api_client._client.request.call_args[0][:2]
    assert method == "POST"
    assert "/memories" in path


@pytest.mark.asyncio
async def test_delete_goal(api_client):
    """delete_goal delegates to DELETE /goals/{id}."""
    api_client._client.request = AsyncMock(
        return_value=_make_response(200, {})
    )
    result = await api_client.delete_goal("goal-99")
    assert result.success is True
    api_client._client.request.assert_called_once()
    method, path = api_client._client.request.call_args[0][:2]
    assert method == "DELETE"
    assert "/goals/goal-99" in path


@pytest.mark.asyncio
async def test_external_actor_client_methods_use_open_api_contract_and_uuid_paths(api_client):
    api_client._client.request = AsyncMock(return_value=_make_response(200, {"ok": True}))

    principal_id = "33333333-0000-4000-8000-00000000a306"
    task_id = "55555555-0000-4000-8000-00000000a306"
    event_id = "77777777-0000-4000-8000-00000000a306"

    listed = await api_client.list_external_actors()
    created = await api_client.create_external_actor_task(
        principal_id,
        "Review public release notes",
        context={"excerpt": "public"},
        allow_aria_request=True,
    )
    task = await api_client.get_external_actor_task(task_id)
    events = await api_client.get_external_actor_events(task_id, after_sequence=7, limit=25)
    cancelled = await api_client.cancel_external_actor_task(task_id, event_id)

    assert all(result.success for result in (listed, created, task, events, cancelled))
    calls = api_client._client.request.await_args_list
    assert [(call.args[0], call.args[1]) for call in calls] == [
        ("GET", "/engine/actors/principals"),
        ("POST", "/engine/actors/tasks"),
        ("GET", f"/engine/actors/tasks/{task_id}"),
        ("GET", f"/engine/actors/tasks/{task_id}/events"),
        ("POST", f"/engine/actors/tasks/{task_id}/cancel"),
    ]
    assert calls[1].kwargs["json"] == {
        "principal_id": principal_id,
        "request": "Review public release notes",
        "context": {"excerpt": "public"},
        "allow_aria_request": True,
    }
    assert calls[3].kwargs["params"] == {"after_sequence": 7, "limit": 25}
    assert calls[4].kwargs["json"] == {"event_id": event_id}

    rejected = await api_client.get_external_actor_task("../../principals")
    assert not rejected.success
    assert api_client._client.request.await_count == 5


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_connection_error(api_client):
    """Connection error returns SkillResult.fail."""
    api_client._client.request = AsyncMock(side_effect=httpx.ConnectError("refused"))
    result = await api_client.get("/health")
    assert result.success is False
    assert "failed" in result.error.lower()


@pytest.mark.asyncio
async def test_get_timeout_error(api_client):
    """Timeout returns SkillResult.fail."""
    api_client._client.request = AsyncMock(
        side_effect=httpx.ReadTimeout("read timed out")
    )
    result = await api_client.get("/slow-endpoint")
    assert result.success is False


@pytest.mark.asyncio
async def test_post_http_4xx(api_client):
    """4xx response is propagated as failure."""
    api_client._client.request = AsyncMock(
        return_value=_make_response(422, {"detail": "Validation error"})
    )
    result = await api_client.create_activity(action="test")
    assert result.success is False


@pytest.mark.asyncio
async def test_health_check_available(api_client):
    """health_check returns AVAILABLE on 200."""
    api_client._client.request = AsyncMock(
        return_value=_make_response(200, {"status": "ok"})
    )
    status = await api_client.health_check()
    assert status == SkillStatus.AVAILABLE


@pytest.mark.asyncio
async def test_health_check_error(api_client):
    """health_check returns ERROR on failure."""
    api_client._client.request = AsyncMock(side_effect=httpx.ConnectError("down"))
    status = await api_client.health_check()
    assert status == SkillStatus.ERROR


# ---------------------------------------------------------------------------
# Circuit breaker
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_circuit_breaker_opens_after_failures(api_client):
    """Circuit opens after consecutive failures exceed threshold."""
    api_client._client.request = AsyncMock(side_effect=httpx.ConnectError("down"))
    # Trigger failures to open the circuit (threshold=3)
    for _ in range(3):
        await api_client.get("/fail")
    assert api_client._is_circuit_open() is True


@pytest.mark.asyncio
async def test_close_releases_client(api_client):
    """close() sets status to UNAVAILABLE and clears client."""
    await api_client.close()
    assert api_client._status == SkillStatus.UNAVAILABLE
    assert api_client._client is None

# -- S-144: a write the API did not keep is a failure -------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize("call, flag", [
    (lambda c: c.set_memory("k", "v"), "stored"),
    (lambda c: c.store_memory_semantic("text"), "stored"),
    (lambda c: c.create_entity("n", "t"), "created"),
    (lambda c: c.create_relation("a", "b", "r"), "created"),
    (lambda c: c.create_goal(title="t"), "created"),
    (lambda c: c.update_goal("goal-1", status="active"), "updated"),
])
async def test_unstored_write_is_a_failure(api_client, call, flag):
    body = {flag: False, "skipped": True, "reason": "test_or_noise_payload"}
    api_client._client.request = AsyncMock(return_value=_make_response(200, body))
    result = await call(api_client)
    assert result.success is False and "test_or_noise_payload" in result.error

@pytest.mark.asyncio
async def test_refused_write_carries_the_api_reason(api_client):
    detail = "Write refused, nothing was stored: the request is marked as a test (header X-Aria-Test)."
    request = httpx.Request("POST", "http://test-api:8000/api/memories")
    api_client._client.request = AsyncMock(return_value=httpx.Response(422, json={"detail": detail}, request=request))
    result = await api_client.set_memory("k", "v")
    assert result.success is False and result.error == f"Failed to set memory (422): {detail}"

# -- S-152: a draft save the API refuses says why and what to do next ----------
@pytest.mark.asyncio
async def test_refused_draft_save_carries_the_api_reason(api_client):
    from social_drafts import DRAFT_SAVE_REFUSED
    request = httpx.Request("POST", "http://test-api:8000/api/social")
    api_client._client.request = AsyncMock(
        return_value=httpx.Response(403, json={"detail": DRAFT_SAVE_REFUSED}, request=request)
    )
    result = await api_client.create_social_post("A draft", platform="moltbook_draft")
    assert result.success is False and result.error == f"Failed to create social post (403): {DRAFT_SAVE_REFUSED}"

# -- S-144: a write refuses an argument it does not take, before any request ---
@pytest.mark.asyncio
@pytest.mark.parametrize("call, unknown, accepted", [
    (lambda c: c.set_memory("k", "v", ttl=60), "ttl", "key, value, category."),
    (lambda c: c.store_memory_semantic("text", tags=["a"]), "tags", "content, category, importance, source, summary, metadata."),
    (lambda c: c.create_entity("n", "t", confidence=0.9), "confidence", "name, entity_type, properties."),
    (lambda c: c.create_relation("a", "b", "r", weight=2), "weight", "from_entity, to_entity, relation_type, properties."),
    (lambda c: c.create_goal(title="t", target_date="2026-12-31"), "target_date", "due_date"),
    (lambda c: c.update_goal("goal-1", status="completed", notes="done"), "notes", "title, description, position, deliverable_path."),
])
async def test_unknown_argument_on_a_write_is_refused_before_any_request(api_client, call, unknown, accepted):
    api_client._client.request = AsyncMock()
    result = await call(api_client)
    assert result.success is False
    assert f"does not take '{unknown}'. It accepts: " in result.error and accepted in result.error
    api_client._client.request.assert_not_called()

@pytest.mark.asyncio
async def test_update_goal_still_sends_every_field_the_api_takes(api_client):
    """The fields that used to pass through **kwargs are named arguments; a null argument drops nothing."""
    api_client._client.request = AsyncMock(return_value=_make_response(200, {"updated": True}))
    fields = {"title": "T", "description": "D", "position": 2, "deliverable_path": "research/notes.md"}
    result = await api_client.update_goal("goal-1", **fields, notes=None)
    assert result.success is True
    assert api_client._client.request.call_args.kwargs["json"] == fields

@pytest.mark.asyncio
async def test_the_engine_passes_the_refusal_of_an_unknown_argument_to_the_model(api_client):
    from aria_engine.tool_registry import ToolRegistry
    api_client._client.request = AsyncMock()
    registry = ToolRegistry()
    registry.register_tool("api_client__create_goal", "create", {}, api_client.create_goal)
    result = await registry.execute("call-1", "api_client__create_goal", {"title": "t", "category": "Learn"})
    assert result.success is False and "does not take 'category'" in result.content and "due_date" in result.content
    api_client._client.request.assert_not_called()

def test_write_tools_take_every_argument_their_manifest_declares():
    """An argument offered to the model in skill.json must be one the handler takes, or the tool refuses it."""
    import inspect
    import json
    from pathlib import Path
    manifest = json.loads((Path(inspect.getfile(AriaAPIClient)).parent / "skill.json").read_text(encoding="utf-8"))
    declared = {tool["name"]: set(tool["parameters"]["properties"]) for tool in manifest["tools"]}
    for name in ("set_memory", "create_goal", "update_goal", "create_entity", "create_relation"):
        assert declared[name] <= set(inspect.signature(getattr(AriaAPIClient, name)).parameters), name

# -- S-284: a failed write says why in the API's words, never with its address --
def _refusal(status: int, body: dict) -> httpx.Response:
    return httpx.Response(status, json=body, request=httpx.Request("POST", "http://test-api:8000/api/goals"))

ON_HOLD = "This goal is on hold. Only the operator can resume it; work on another goal."

@pytest.mark.asyncio
@pytest.mark.parametrize("status, body, reason", [
    (403, {"detail": ON_HOLD}, f"the API answered HTTP 403: {ON_HOLD}"),
    (404, {"detail": "Not Found"}, "the API answered HTTP 404: Not Found"),
    (422, {"detail": [{"type": "missing", "loc": ["body", "title"], "msg": "Field required", "input": {}}]},
     "the API answered HTTP 422: title: Field required"),
    (409, {"detail": "Entity creation failed: duplicate key\n[SQL: INSERT INTO aria_data.knowledge_entities]"},
     "the API answered HTTP 409: Entity creation failed: duplicate key"),
    (500, {"error": "Internal server error", "detail": 'null value in column "hour_slot" of relation "hourly_goals"'},
     "the API failed (HTTP 500)"),
])
async def test_failed_write_gives_the_status_and_the_routes_reason(api_client, status, body, reason):
    api_client._client.request = AsyncMock(return_value=_refusal(status, body))
    result = await api_client.post("/goals", data={})
    assert result.success is False and result.error == f"POST /goals failed: {reason}"

@pytest.mark.asyncio
@pytest.mark.parametrize("call, verb", [
    (lambda c: c.post("/goals", data={}), "POST /goals"),
    (lambda c: c.patch("/goals/g1", data={}), "PATCH /goals/g1"),
    (lambda c: c.put("/social/p1", data={}), "PUT /social/p1"),
    (lambda c: c.delete("/goals/g1"), "DELETE /goals/g1"),
])
async def test_every_write_verb_names_the_reason_without_the_address(api_client, call, verb):
    api_client._client.request = AsyncMock(return_value=_refusal(403, {"detail": ON_HOLD}))
    result = await call(api_client)
    assert result.error == f"{verb} failed: the API answered HTTP 403: {ON_HOLD}"
    assert "test-api" not in result.error and "http" not in result.error.replace("HTTP", "")

@pytest.mark.asyncio
async def test_unreachable_api_and_open_circuit_are_named(api_client):
    api_client._client.request = AsyncMock(side_effect=httpx.ConnectError("All connection attempts failed"))
    unreachable = await api_client.post("/goals", data={})
    assert unreachable.error == "POST /goals failed: the API could not be reached (ConnectError)"
    api_client._circuit_open_until = time.monotonic() + 60
    blocked = await api_client.post("/goals", data={})
    assert blocked.error == "POST /goals failed: API circuit breaker is open"

_REQUEST = httpx.Request("POST", "http://test-api:8000/api/goals")

@pytest.mark.parametrize("exc, reason", [
    (httpx.HTTPStatusError("404", request=_REQUEST, response=httpx.Response(404, text="<html>no json</html>", request=_REQUEST)),
     "the API answered HTTP 404"),
    (httpx.HTTPStatusError("422", request=_REQUEST, response=httpx.Response(
        422, json={"detail": [{"loc": None, "msg": "bad body"}, "odd entry"]}, request=_REQUEST)),
     "the API answered HTTP 422: request: bad body"),
    (RuntimeError("API client is not initialized"), "API client is not initialized"),
    (ValueError(), "ValueError"),
])
def test_failure_reason_has_an_answer_for_every_failure(exc, reason):
    assert AriaAPIClient._failure_reason(exc) == reason

@pytest.mark.asyncio
async def test_hourly_goal_update_carries_the_routes_reason(api_client):
    detail = "Hourly goal 7 not found; nothing was updated."
    api_client._client.request = AsyncMock(return_value=_refusal(404, {"detail": detail}))
    result = await api_client.update_hourly_goal(7, "completed")
    assert result.success is False and result.error == f"Failed to update hourly goal (404): {detail}"

# -- S-284: the answer of a write tool when the API did not confirm the write ---
@pytest.mark.parametrize("outcome, why", [
    (SkillResult.fail("POST /goals failed: the API answered HTTP 404: Not Found"), "the API answered HTTP 404: Not Found"),
    (SkillResult.fail("PATCH /goals/g1 failed: the API failed (HTTP 500)"), "the API failed (HTTP 500)"),
    (SkillResult.ok({"created": False, "skipped": True, "reason": "test_or_noise_payload"}),
     "the API did not store it (test_or_noise_payload)"),
    (SkillResult.ok({"stored": False}), "the API did not store it (no reason given)"),
    (Exception("API down"), "API down"),
    (None, "the API gave no reason"),
])
def test_not_stored_names_what_why_and_the_next_step(outcome, why, caplog):
    with caplog.at_level("WARNING", logger="aria.skills.api_client"):
        text = AriaAPIClient._not_stored("Goal 'X'", outcome)
    assert text == (
        f"Goal 'X' was NOT stored: {why}. No copy of it was kept. What you can do: if the reason names "
        "a problem with the call, correct it and call again; otherwise call again later."
    )
    assert f"Write not stored: Goal 'X' ({why})" in caplog.text

@pytest.mark.parametrize("confirmed", [
    SkillResult.ok({"id": "1", "created": True}), SkillResult.ok({"updated": True}), SkillResult.ok({}),
])
def test_not_stored_is_none_when_the_api_confirmed_the_write(confirmed, caplog):
    with caplog.at_level("WARNING", logger="aria.skills.api_client"):
        assert AriaAPIClient._not_stored("Goal 'X'", confirmed) is None
    assert caplog.text == ""

def test_not_stored_takes_the_next_step_of_the_tool():
    text = AriaAPIClient._not_stored("The review", Exception("API down"), "What you can do: keep it in a file.")
    assert text == "The review was NOT stored: API down. No copy of it was kept. What you can do: keep it in a file."


# -- S-153: seed_memories keeps skip_existing; an argument it does not have is answered, not raised --
@pytest.mark.asyncio
@pytest.mark.parametrize("given, sent", [
    ({"skip_existing": False}, {"limit": 10, "skip_existing": False}),
    ({}, {"limit": 10, "skip_existing": True}),
    ({"skip_existing": None}, {"limit": 10}),
])
async def test_seed_memories_still_takes_skip_existing_and_passes_the_answer_on(api_client, given, sent):
    answer = {"seeded": 0, "skipped": 3, "errors": 0, "sources": {}, "note": "skip_existing=false was accepted and has no effect"}
    api_client._client.request = AsyncMock(return_value=_make_response(200, answer))
    result = await api_client.seed_memories(limit=10, **given)
    assert result.success is True and result.data == answer
    assert api_client._client.request.call_args.kwargs["params"] == sent

@pytest.mark.asyncio
async def test_the_engine_runs_seed_memories_with_skip_existing_and_answers_an_unknown_argument(api_client):
    from aria_engine.tool_registry import ToolRegistry
    api_client._client.request = AsyncMock(return_value=_make_response(200, {"seeded": 0}))
    registry = ToolRegistry()
    registry.register_tool("api_client__seed_memories", "seed", {}, api_client.seed_memories)
    kept = await registry.execute("call-1", "api_client__seed_memories", {"limit": 10, "skip_existing": False})
    assert kept.success is True and api_client._client.request.await_count == 1
    unknown = await registry.execute("call-2", "api_client__seed_memories", {"limit": 10, "force": True})
    assert unknown.success is False and unknown.error_type == "SkillExecutionError"
    assert "does not take 'force'. It accepts: limit, skip_existing." in unknown.content
    assert api_client._client.request.await_count == 1
