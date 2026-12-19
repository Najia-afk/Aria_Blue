"""16-R: a request to the API says which tool it is for, or which service calls. It proves nothing."""
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from aria_skills.request_origin import (
    CALLER_HEADER, DASHBOARD, SCHEDULER, SKILL_HEADER, TOOL_HEADER, running_tool, tool_headers,
)

ROOT = Path(__file__).resolve().parents[2]


def _client():
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    client = AriaAPIClient(SkillConfig(name="api_client"))
    client._client = SimpleNamespace(request=AsyncMock(return_value=MagicMock(status_code=200)))
    return client


def test_the_registry_names_the_skill_and_the_tool_around_its_handler_and_the_client_sends_them():
    from aria_engine.tool_registry import ToolDefinition, ToolRegistry

    sent = []

    async def handler():
        client = _client()
        await client._request_with_retry("GET", "/goals", headers={"X-Other": "kept", TOOL_HEADER: "forged"})
        sent.append(client._client.request.await_args.kwargs["headers"])
        return {"ok": True}

    registry = ToolRegistry()
    registry._tools["goals__list"] = ToolDefinition(
        name="goals__list", description="", parameters={}, skill_name="goals", function_name="list", _handler=handler)
    registry._initialized_skills.add("goals")
    result = asyncio.run(registry.execute("call-1", "goals__list", {}))

    assert result.success, result.content
    assert sent == [{"X-Other": "kept", SKILL_HEADER: "goals", TOOL_HEADER: "goals__list"}]
    assert tool_headers() == {}   # and nothing after the handler


def test_outside_a_tool_nothing_is_sent_and_a_name_that_is_not_plain_is_dropped():
    assert tool_headers() == {}
    with running_tool("goals", "goals__list\r\nX-Injected: 1"):
        assert tool_headers() == {SKILL_HEADER: "goals"}
        with running_tool("tickets", "tickets__read"):
            assert tool_headers() == {SKILL_HEADER: "tickets", TOOL_HEADER: "tickets__read"}
        assert tool_headers() == {SKILL_HEADER: "goals"}
    assert tool_headers() == {}


def test_the_scheduler_and_the_dashboard_proxy_each_say_which_service_they_are():
    from aria_engine.scheduler import _api_headers

    assert _api_headers("k") == {CALLER_HEADER: SCHEDULER, "X-API-Key": "k"} and _api_headers() == {CALLER_HEADER: SCHEDULER}
    scheduler = (ROOT / "aria_engine/scheduler.py").read_text()
    assert 'headers={"X-API-Key"' not in scheduler and "_headers = {}" not in scheduler
    # The web container holds no aria_skills: the proxy names the header itself, and this keeps the two equal.
    assert f"_caller_header = ('{CALLER_HEADER}', '{DASHBOARD}')" in (ROOT / "src/web/app.py").read_text()
