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