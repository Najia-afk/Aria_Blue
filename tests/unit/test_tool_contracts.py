import inspect
from pathlib import Path

import pytest

from aria_engine.tool_registry import ToolRegistry
from aria_skills.base import SkillResult


def test_manifest_required_parameters_match_handlers():
    registry = ToolRegistry()
    registry.discover_from_manifests(Path(__file__).resolve().parents[2] / "aria_skills")
    for tool in registry._tools.values():
        assert callable(tool._handler), tool.name
        signature = inspect.signature(tool._handler)
        needed = {
            parameter.name for parameter in signature.parameters.values()
            if parameter.default is inspect.Parameter.empty
            and parameter.kind not in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD)
        }
        assert needed <= set(tool.parameters.get("required", [])), tool.name
        assert needed <= set(tool.parameters.get("properties", {})), tool.name
    assert "api_client__get_goal" in registry._tools
    assert "skill_guide__read" in registry._tools
    assert "skill_guide__skill_guide__read" not in registry._tools


@pytest.mark.asyncio
async def test_legacy_double_prefix_resolves_without_advertising_alias():
    registry = ToolRegistry()

    async def read(skill_name):
        return SkillResult.ok(skill_name)

    registry.register_tool("skill_guide__read", "read", {}, read)
    result = await registry.execute("call", "skill_guide__skill_guide__read", {"skill_name": "health"})
    assert result.success
    assert result.name == "skill_guide__read"


@pytest.mark.asyncio
async def test_unknown_tool_has_error_category_and_guidance():
    result = await ToolRegistry().execute("call", "invented_tool", {})
    assert not result.success
    assert result.error_type == "UnknownToolError"
    assert "exact tool names" in result.content


@pytest.mark.asyncio
async def test_argument_failure_has_type_and_does_not_call_handler():
    registry = ToolRegistry()

    async def handler(required_value):
        pytest.fail("handler must not run with invalid arguments")

    registry.register_tool("test__handler", "test", {}, handler)
    result = await registry.execute("call", "test__handler", {})
    assert not result.success
    assert result.error_type == "TypeError"


@pytest.mark.asyncio
async def test_skill_failure_is_categorized():
    registry = ToolRegistry()

    async def handler():
        return SkillResult.fail("missing artifact")

    registry.register_tool("test__handler", "test", {}, handler)
    result = await registry.execute("call", "test__handler", {})
    assert not result.success
    assert result.error_type == "SkillExecutionError"


def test_prompt_declares_current_tools_authoritative():
    from aria_engine.config import EngineConfig
    from aria_engine.prompts import PromptAssembler

    prompt = PromptAssembler(EngineConfig()).assemble(
        tools=[{"type": "function", "function": {"name": "test__read", "parameters": {}}}],
    )
    assert "definitions are authoritative" in prompt.prompt
    assert "do not guess dated filenames" in prompt.prompt

@pytest.mark.asyncio
@pytest.mark.parametrize("claim", [
    {"consent": True}, {"consent_granted": "yes"}, {"human_approved": True},
    {"approval_granted": "approved"}, {"approved_by_user": "true"},
])
async def test_model_supplied_consent_never_unlocks_a_high_impact_tool(claim, monkeypatch):
    monkeypatch.setenv("ARIA_CONSENT_MODE", "enforced")
    registry = ToolRegistry()
    calls = []

    async def sync_jobs(**kwargs):
        calls.append(kwargs)
        return SkillResult.ok("synced")

    registry.register_tool("api_client__sync_jobs", "sync", {}, sync_jobs)
    queued = []

    async def record(function_name, args, reason):
        queued.append((function_name, reason))

    monkeypatch.setattr(registry, "_queue_pending_consent_action", record)

    result = await registry.execute("call", "api_client__sync_jobs", claim)

    assert not result.success and result.error_type == "ConsentRequired"
    assert calls == []
    assert queued == [("api_client__sync_jobs", "config_or_scope_change")]


@pytest.mark.asyncio
@pytest.mark.parametrize("goal_id", ["../engine/agents/aria", "../proposals/42", "x/../../engine/cron/1", "%2e%2e/engine/agents/aria"])
async def test_api_client_refuses_ids_that_escape_to_another_route(goal_id):
    from unittest.mock import AsyncMock, MagicMock
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    client = AriaAPIClient(SkillConfig(name="api_client", config={}))
    client._client = MagicMock()
    client._client.request = AsyncMock()

    result = await client.patch(f"/goals/{goal_id}", data={"status": "approved"})

    assert not result.success and "Unsafe API path" in result.error
    client._client.request.assert_not_awaited()


@pytest.mark.asyncio
async def test_api_client_still_accepts_ordinary_paths_with_dots():
    from unittest.mock import AsyncMock, MagicMock
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    client = AriaAPIClient(SkillConfig(name="api_client", config={}))
    response = MagicMock(status_code=200)
    response.json.return_value = {"ok": True}
    client._client = MagicMock()
    client._client.request = AsyncMock(return_value=response)

    result = await client.get("/artifacts/logs/report..v2.json", params={"q": "a/../b"})

    assert result.success
    client._client.request.assert_awaited_once()


def test_engine_guardrail_denials_carry_distinct_error_types():
    """E12-S106: guardrail denials must be distinguishable in skill telemetry."""
    root = Path(__file__).resolve().parents[2]
    stats = (root / "src" / "api" / "routers" / "skills.py").read_text(encoding="utf-8")
    for label in ("DelegationBlocked", "FailureCapExceeded", "CapabilityDenied"):
        assert f'"{label}"' in stats, label
        for engine_file in ("chat_engine.py", "streaming.py"):
            source = (root / "aria_engine" / engine_file).read_text(encoding="utf-8")
            assert source.count(f'error_type="{label}"') == 1, (engine_file, label)
    for engine_file in ("chat_engine.py", "streaming.py"):
        source = (root / "aria_engine" / engine_file).read_text(encoding="utf-8")
        # An unlabelled failure is unclassified, never a guardrail block.
        assert source.count('tool_result.error_type or "UnclassifiedToolError"') == 1, engine_file
        assert 'or "ToolBlockedError"' not in source, engine_file
    streaming = (root / "aria_engine" / "streaming.py").read_text(encoding="utf-8")
    call = streaming.split("safe_fire_and_forget(log_skill_invocation(", 1)[1].split("telemetry-stream-skill", 1)[0]
    assert "error_type=" in call
    assert '.label("guardrail_blocks")' in stats and '"skill_error_rate"' in stats


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["nested_skill_result", "datetime_in_failed_result", "non_string_key"])
async def test_non_json_value_in_tool_result_is_rendered_readably_not_lost(case):
    """E12-S120: one unencodable value must not replace the whole tool result with a TypeError."""
    import json
    from datetime import datetime, timezone

    outcome, readable = {
        "nested_skill_result": (
            SkillResult.ok({"result": SkillResult.ok({"summary": "done"}), "info": "kept"}),
            "'summary': 'done'",
        ),
        "datetime_in_failed_result": (
            SkillResult(
                success=False,
                data={"at": datetime(2026, 12, 13, tzinfo=timezone.utc), "info": "kept"},
                error="upstream failed",
            ),
            "2026-12-13",
        ),
        # json.dumps never consults default= for dict keys.
        "non_string_key": (SkillResult.ok({("a", 1): "kept"}), "('a', 1)"),
    }[case]
    registry = ToolRegistry()

    async def handler():
        return outcome

    registry.register_tool("test__handler", "test", {}, handler)
    result = await registry.execute("call", "test__handler", {})

    assert result.success is outcome.success
    assert result.error_type == (None if outcome.success else "SkillExecutionError")
    payload = json.loads(result.content)
    assert payload["success"] is outcome.success
    assert payload.get("error") == outcome.error
    assert readable in str(payload["data"]) and "kept" in str(payload["data"])
