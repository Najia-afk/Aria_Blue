from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from aria_engine.exceptions import SchedulerError
from aria_engine.scheduler import EngineScheduler
from aria_engine.tool_registry import ToolResult
from aria_skills.base import SkillResult


def _response(code, data):
    response = MagicMock(status=code)
    response.json = AsyncMock(return_value=data)
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=response)
    context.__aexit__ = AsyncMock(return_value=False)
    return context


@pytest.mark.asyncio
async def test_prompt_http_timeout_defers_to_job_deadline():
    scheduler = EngineScheduler.__new__(EngineScheduler)
    http = MagicMock()
    http.get.return_value = _response(200, {"context": []})
    http.post.side_effect = [_response(201, {"id": "session"}), _response(200, {"content": "ok"})]
    http.delete.return_value = _response(204, {})
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=http)
    context.__aexit__ = AsyncMock(return_value=False)
    with patch("aiohttp.ClientSession", return_value=context) as create:
        result = await scheduler._dispatch_to_agent("test_job", "aria", "prompt", "test", "isolated")
    timeout = create.call_args.kwargs["timeout"]
    assert timeout.total is None
    assert timeout.connect == 30
    assert result == {"content": "ok"}


@pytest.mark.asyncio
async def test_non_prompt_skill_failure_is_not_success():
    scheduler = EngineScheduler.__new__(EngineScheduler)
    skill = MagicMock()
    skill.run_tests = AsyncMock(return_value=SkillResult.fail("tests unavailable"))
    scheduler._agent_pool = MagicMock()
    scheduler._agent_pool.get_skill.return_value = skill
    with pytest.raises(SchedulerError, match="tests unavailable"):
        await scheduler._dispatch_non_prompt("nightly_tests", "skill", 'pytest_runner.run_tests {"path":"tests/unit"}')


@pytest.mark.asyncio
async def test_non_prompt_uses_tool_registry_when_pool_has_no_skill():
    scheduler = EngineScheduler.__new__(EngineScheduler)
    scheduler._agent_pool = None
    scheduler._tool_registry = MagicMock()
    scheduler._tool_registry.execute = AsyncMock(return_value=ToolResult(
        "call", "pytest_runner__run_tests", '{"success":true,"data":{"passed":3}}', True
    ))
    result = await scheduler._dispatch_non_prompt("nightly_tests", "skill", "pytest_runner.run_tests {}")
    assert result["data"]["passed"] == 3
    assert scheduler._tool_registry.execute.call_args.args[1] == "pytest_runner__run_tests"


@pytest.mark.asyncio
async def test_registry_failure_propagates():
    scheduler = EngineScheduler.__new__(EngineScheduler)
    scheduler._agent_pool = None
    scheduler._tool_registry = MagicMock()
    scheduler._tool_registry.execute = AsyncMock(return_value=ToolResult(
        "call", "pytest_runner__run_tests", '{"error":"exit code 4"}', False
    ))
    with pytest.raises(SchedulerError, match="exit code 4"):
        await scheduler._dispatch_non_prompt("nightly_tests", "skill", "pytest_runner.run_tests {}")


def test_yaml_preserves_non_prompt_payload_and_retry_policy():
    from src.api.cron_sync import _transform_job

    job = _transform_job({
        "name": "unit_checks", "every": "1h", "payload_type": "skill",
        "text": "pytest_runner.run_tests {}", "retry_count": 0,
    })
    assert job["payload_type"] == "skill"
    assert job["payload"] == "pytest_runner.run_tests {}"
    assert job["retry_count"] == 0


def test_yaml_rejects_unknown_payload_type():
    from src.api.cron_sync import _transform_job

    with pytest.raises(ValueError, match="Unsupported payload_type"):
        _transform_job({"name": "checks", "every": "1h", "payload_type": "shell"})


@pytest.mark.asyncio
async def test_failed_prompt_session_is_retained():
    scheduler = EngineScheduler.__new__(EngineScheduler)
    http = MagicMock()
    http.get.return_value = _response(200, {"context": []})
    failed = _response(500, {})
    failed.__aenter__.return_value.text = AsyncMock(return_value="failed tool")
    http.post.side_effect = [_response(201, {"id": "session"}), failed]
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=http)
    context.__aexit__ = AsyncMock(return_value=False)
    with patch("aiohttp.ClientSession", return_value=context):
        with pytest.raises(SchedulerError, match="failed tool"):
            await scheduler._dispatch_to_agent("test_job", "aria", "prompt", "test", "isolated")
    http.delete.assert_not_called()


@pytest.mark.asyncio
async def test_success_clears_previous_job_error():
    scheduler = EngineScheduler.__new__(EngineScheduler)
    scheduler._db_engine = MagicMock()
    connection = MagicMock()
    connection.execute = AsyncMock()
    scheduler._db_engine.begin.return_value.__aenter__ = AsyncMock(return_value=connection)
    scheduler._db_engine.begin.return_value.__aexit__ = AsyncMock(return_value=False)
    with patch("aria_engine.scheduler.update") as update:
        await scheduler._update_job_state("test_job", status="success")
    assert update.return_value.where.return_value.values.call_args.kwargs["last_error"] is None