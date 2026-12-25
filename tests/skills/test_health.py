"""
Tests for the health monitoring skill (Layer 1/L2).

Covers:
- Initialization and health_check
- System health check execution (check_system)
- Individual sub-checks (python, memory, disk, environment)
- Response parsing and overall status logic
- get_last_check before/after running a check
"""
from __future__ import annotations

import json
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from aria_skills.health import HealthMonitorSkill
from aria_skills.base import SkillConfig, SkillResult, SkillStatus


@pytest.fixture
def health_skill():
    """Return an initialized HealthMonitorSkill."""
    cfg = SkillConfig(name="health", config={})
    skill = HealthMonitorSkill(cfg)
    return skill


@pytest.fixture(autouse=True)
def mock_activity_logging():
    with patch("aria_skills.base._post_activity", new_callable=AsyncMock):
        yield


# ---------------------------------------------------------------------------
# Initialization
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_initialize(health_skill):
    """Skill initializes and reports AVAILABLE."""
    ok = await health_skill.initialize()
    assert ok is True
    assert await health_skill.health_check() == SkillStatus.AVAILABLE


# ---------------------------------------------------------------------------
# check_system
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_check_system_returns_overall_status(health_skill):
    """check_system reports overall status and a timestamp."""
    await health_skill.initialize()
    result = await health_skill.check_system()
    assert result.success is True
    assert "overall_status" in result.data
    assert "timestamp" in result.data
    assert "checks" in result.data


@pytest.mark.asyncio
async def test_check_system_includes_python_check(health_skill):
    """Python sub-check is always healthy and contains version info."""
    await health_skill.initialize()
    result = await health_skill.check_system()
    python_check = result.data["checks"]["python"]
    assert python_check["status"] == "healthy"
    assert sys.version in python_check["version"]


@pytest.mark.asyncio
async def test_check_system_includes_environment(health_skill):
    """Environment sub-check reports ARIA_* env vars."""
    await health_skill.initialize()
    result = await health_skill.check_system()
    env_check = result.data["checks"]["environment"]
    assert "status" in env_check
    assert "aria_vars" in env_check


@pytest.mark.asyncio
async def test_check_system_memory_with_psutil(health_skill):
    """If psutil is available, memory check returns numeric fields."""
    await health_skill.initialize()
    result = await health_skill.check_system()
    mem = result.data["checks"]["memory"]
    # psutil may not be installed — either way the check must not crash
    assert "status" in mem
    if mem["status"] != "unknown":
        assert "percent_used" in mem
        assert isinstance(mem["percent_used"], (int, float))


@pytest.mark.asyncio
async def test_check_system_memory_without_psutil(health_skill):
    """Memory check degrades gracefully when psutil is missing."""
    await health_skill.initialize()
    with patch.dict("sys.modules", {"psutil": None}):
        # Force ImportError inside _check_memory
        mem = await health_skill._check_memory()
    assert mem["status"] == "unknown"
    assert "psutil" in mem.get("message", "").lower()


@pytest.mark.asyncio
async def test_check_system_disk_without_psutil(health_skill):
    """Disk check degrades gracefully when psutil is missing."""
    await health_skill.initialize()
    with patch.dict("sys.modules", {"psutil": None}):
        disk = await health_skill._check_disk()
    assert disk["status"] == "unknown"


# ---------------------------------------------------------------------------
# Overall status logic
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_overall_status_critical(health_skill):
    """Overall status is 'critical' if any sub-check is critical."""
    await health_skill.initialize()

    async def _critical_memory():
        return {"status": "critical", "percent_used": 99}

    with patch.object(health_skill, "_check_memory", _critical_memory):
        result = await health_skill.check_system()
    assert result.data["overall_status"] == "critical"


@pytest.mark.asyncio
async def test_overall_status_warning(health_skill):
    """Overall status is 'warning' if any sub-check is warning (but none critical)."""
    await health_skill.initialize()

    async def _warning_disk():
        return {"status": "warning", "percent_used": 85}

    with (
        patch.object(health_skill, "_check_disk", _warning_disk),
        patch.object(health_skill, "_check_memory", AsyncMock(return_value={"status": "healthy"})),
        patch.object(health_skill, "_check_network", AsyncMock(return_value={"status": "healthy"})),
    ):
        result = await health_skill.check_system()
    assert result.data["overall_status"] == "warning"


# ---------------------------------------------------------------------------
# get_last_check
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_last_check_before_first_run(health_skill):
    """get_last_check fails before any check has been run."""
    await health_skill.initialize()
    result = await health_skill.get_last_check()
    assert result.success is False
    assert "no health check" in result.error.lower()


@pytest.mark.asyncio
async def test_get_last_check_after_run(health_skill):
    """get_last_check returns cached results after a check."""
    await health_skill.initialize()
    await health_skill.check_system()
    result = await health_skill.get_last_check()
    assert result.success is True
    assert "timestamp" in result.data
    assert "checks" in result.data


# ---------------------------------------------------------------------------
# check_service / get_full_status (real per-service check + self-introspection)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_check_service_missing_param():
    cfg = SkillConfig(name="health", config={})
    skill = HealthMonitorSkill(cfg)
    skill._api = AsyncMock()
    result = await skill.check_service()
    assert not result.success


@pytest.mark.asyncio
async def test_check_service_maps_service_name_and_reports_up():
    cfg = SkillConfig(name="health", config={})
    skill = HealthMonitorSkill(cfg)
    api = AsyncMock()
    api.get = AsyncMock(return_value=MagicMock(
        data={"litellm": {"status": "up", "code": 200}}, error=None,
        __bool__=lambda self: True,
    ))
    skill._api = api
    result = await skill.check_service(service="litellm")
    assert result.success
    assert result.data["status"] == "healthy"
    api.get.assert_awaited_once_with("/status")


@pytest.mark.asyncio
async def test_check_service_reports_down():
    cfg = SkillConfig(name="health", config={})
    skill = HealthMonitorSkill(cfg)
    api = AsyncMock()
    api.get = AsyncMock(return_value=MagicMock(
        data={"litellm": {"status": "down"}}, error=None,
        __bool__=lambda self: True,
    ))
    skill._api = api
    result = await skill.check_service(service="litellm")
    assert result.success
    assert result.data["status"] == "unhealthy"


@pytest.mark.asyncio
async def test_get_full_status_detects_quota_exhaustion():
    cfg = SkillConfig(name="health", config={})
    skill = HealthMonitorSkill(cfg)
    api = AsyncMock()

    async def _get(path):
        if path == "/status":
            return MagicMock(data={"litellm": {"status": "up"}}, __bool__=lambda self: True)
        if path == "/schedule":
            return MagicMock(data={"jobs_total": 18, "jobs_successful": 6, "jobs_failed": 12}, __bool__=lambda self: True)
        if path == "/engine/agents":
            return MagicMock(data={"status_counts": {"idle": 11}}, __bool__=lambda self: True)
        if path.startswith("/skills/health/dashboard"):
            return MagicMock(data={"overall": {"health_score": 85.4, "status": "healthy"}}, __bool__=lambda self: True)
        if path.startswith("/heartbeat"):
            return MagicMock(
                data={"heartbeats": [{"created_at": "2020-01-01T00:00:00Z", "details": {"raw": "RateLimitError: daily limit exceeded"}}]},
                __bool__=lambda self: True,
            )
        return MagicMock(data={}, __bool__=lambda self: True)

    api.get = AsyncMock(side_effect=_get)
    skill._api = api

    result = await skill.get_full_status()
    assert result.success
    assert result.data["llm_quota_exhausted"] is None
    assert result.data["llm_circuit_breaker_open"] is None
    assert result.data["heartbeat_signals"]["quota_exhausted"] is True
    assert "historical" in result.data["advice"].lower()
    assert result.data["cron"]["jobs_total"] == 18
    assert result.data["cron"]["jobs_healthy"] == 6
    assert result.data["skill_health_score"] == 85.4
    assert result.data["completeness"] == "sources_complete"
    assert result.data["llm_current_status"] == "unknown"


@pytest.fixture
def status_responses():
    return {
        "/status": SkillResult.ok({"litellm": {"status": "up", "code": 200}}),
        "/schedule": SkillResult.ok({"jobs_total": 5, "jobs_successful": 2, "jobs_failed": 1}),
        "/engine/agents": SkillResult.ok({"status_counts": {"idle": 3}}),
        "/skills/health/dashboard?hours=24": SkillResult.ok(
            {"overall": {"health_score": 90, "status": "healthy"}}
        ),
        "/heartbeat?limit=20": SkillResult.ok({"heartbeats": []}),
    }


@pytest.mark.asyncio
async def test_full_status_uses_successful_jobs_and_does_not_claim_current_llm_health(health_skill, status_responses):
    health_skill._api = AsyncMock()
    health_skill._api.get.side_effect = lambda path: status_responses[path]
    result = await health_skill.get_full_status()
    assert result.success
    assert result.data["cron"] == {"jobs_total": 5, "jobs_failed": 1, "jobs_healthy": 2}
    assert result.data["completeness"] == "sources_complete"
    assert result.data["llm_current_status"] == "unknown"
    assert result.data["heartbeat_signals"]["quota_exhausted"] is False
    assert result.data["llm_quota_exhausted"] is None
    assert result.data["llm_circuit_breaker_open"] is None
    assert "unknown" in result.data["advice"].lower()


@pytest.mark.asyncio
async def test_full_status_keeps_partial_data_when_dependencies_fail(health_skill, status_responses):
    status_responses["/schedule"] = SkillResult.fail("request timed out; token=secret-value")
    status_responses["/heartbeat?limit=20"] = SkillResult.fail("HTTP 503; token=secret-value")
    health_skill._api = AsyncMock()
    health_skill._api.get.side_effect = lambda path: status_responses[path]
    result = await health_skill.get_full_status()
    assert not result.success
    assert result.data["completeness"] == "sources_incomplete"
    assert "schedule" in result.error and "heartbeat" in result.error
    assert "timeout" in result.error and "503" in result.error
    assert "secret-value" not in result.error
    assert result.data["sources"]["schedule"] == "error"
    assert result.data["sources"]["heartbeat"] == "error"
    assert result.data["cron"] == {"jobs_total": None, "jobs_failed": None, "jobs_healthy": None}
    assert result.data["services"]["litellm"]["status"] == "up"
    assert result.data["agents"] == {"idle": 3}
    assert result.data["heartbeat_signals"]["quota_exhausted"] is None
    assert result.data["llm_quota_exhausted"] is None
    assert "no llm" not in result.data["advice"].lower()


@pytest.mark.asyncio
async def test_full_status_handles_partial_and_malformed_payloads(health_skill, status_responses):
    status_responses["/schedule"] = SkillResult.ok({"jobs_total": 5, "jobs_failed": 1})
    status_responses["/engine/agents"] = SkillResult.ok({"status_counts": None})
    status_responses["/skills/health/dashboard?hours=24"] = SkillResult.ok({"overall": None})
    status_responses["/heartbeat?limit=20"] = SkillResult.ok({"heartbeats": [None]})
    health_skill._api = AsyncMock()
    health_skill._api.get.side_effect = lambda path: status_responses[path]
    result = await health_skill.get_full_status()
    assert not result.success
    assert result.data["completeness"] == "sources_incomplete"
    assert all(name in result.error for name in ("schedule", "agents", "skills", "heartbeat"))
    assert result.data["cron"] == {"jobs_total": 5, "jobs_failed": 1, "jobs_healthy": None}
    assert all(result.data["sources"][name] == "partial" for name in ("schedule", "agents", "skills", "heartbeat"))
    assert result.data["heartbeat_signals"]["circuit_breaker_open"] is None


@pytest.mark.asyncio
async def test_full_status_handles_exception_and_inconsistent_counts(health_skill, status_responses, caplog):
    status_responses["/schedule"] = SkillResult.ok({"jobs_total": 2, "jobs_successful": 3, "jobs_failed": 1})
    async def get(path):
        if path == "/status":
            raise RuntimeError("response data secret-value")
        return status_responses[path]
    health_skill._api = AsyncMock()
    health_skill._api.get.side_effect = get
    result = await health_skill.get_full_status()
    assert not result.success
    assert "status" in result.error and "exception" in result.error
    assert "schedule" in result.error and "partial" in result.error
    assert "status" in caplog.text and "exception" in caplog.text
    assert "secret-value" not in result.error
    assert "secret-value" not in caplog.text
    assert result.data["sources"]["status"] == "error"
    assert result.data["sources"]["schedule"] == "partial"
    assert result.data["cron"]["jobs_healthy"] is None


@pytest.mark.asyncio
async def test_full_status_preserves_observed_signals_in_partial_heartbeat_data(health_skill, status_responses):
    status_responses["/status"] = SkillResult.ok({"litellm": {"status": "unknown"}})
    status_responses["/skills/health/dashboard?hours=24"] = SkillResult.ok(
        {"overall": {"health_score": 90, "status": "unknown"}}
    )
    status_responses["/heartbeat?limit=20"] = SkillResult.ok(
        {"heartbeats": [{"details": "Circuit breaker open"}, {"details": None}]}
    )
    health_skill._api = AsyncMock()
    health_skill._api.get.side_effect = lambda path: status_responses[path]
    result = await health_skill.get_full_status()
    assert not result.success
    assert result.data["sources"]["status"] == "partial"
    assert result.data["sources"]["heartbeat"] == "partial"
    assert result.data["sources"]["skills"] == "partial"
    assert result.data["heartbeat_signals"]["circuit_breaker_open"] is True
    assert result.data["heartbeat_signals"]["quota_exhausted"] is None
    assert result.data["llm_circuit_breaker_open"] is None


@pytest.mark.asyncio
async def test_full_status_all_sources_fail_without_fabricating_data(health_skill):
    health_skill._api = AsyncMock()
    health_skill._api.get.return_value = SkillResult.fail("unavailable")
    result = await health_skill.get_full_status()
    assert not result.success
    assert result.data["completeness"] == "sources_incomplete"
    assert all(name in result.error for name in ("status", "schedule", "agents", "skills", "heartbeat"))
    assert set(result.data["sources"].values()) == {"error"}
    assert result.data["cron"] == {"jobs_total": None, "jobs_failed": None, "jobs_healthy": None}
    assert result.data["agents"] is None
    assert result.data["skill_health_score"] is None
    assert result.data["heartbeat_signals"]["quota_exhausted"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payload", "reason"),
    [(["secret-value"], "invalid response format"),
     ({"error": "secret-value"}, "API returned an error")],
)
async def test_full_status_sanitizes_invalid_responses(health_skill, status_responses, payload, reason):
    status_responses["/status"] = SkillResult.ok(payload)
    health_skill._api = AsyncMock()
    health_skill._api.get.side_effect = lambda path: status_responses[path]
    result = await health_skill.get_full_status()
    assert not result.success
    assert result.data["source_errors"]["status"] == reason
    assert reason in result.error
    assert "secret-value" not in result.error
    assert "secret-value" not in json.dumps(result.data)


@pytest.mark.asyncio
async def test_full_status_failure_retains_data_through_tool_registry(health_skill, status_responses):
    from aria_engine.tool_registry import ToolRegistry

    status_responses["/schedule"] = SkillResult.fail("request timed out")
    health_skill._api = AsyncMock()
    health_skill._api.get.side_effect = lambda path: status_responses[path]
    registry = ToolRegistry()
    registry.register_tool("health__get_full_status", "status", {}, health_skill.get_full_status)
    result = await registry.execute("health-call", "health__get_full_status", {})
    payload = json.loads(result.content)
    assert not result.success
    assert result.error_type == "SkillExecutionError"
    assert payload["success"] is False
    assert "schedule" in payload["error"]
    assert payload["data"]["agents"] == {"idle": 3}
    assert payload["data"]["llm_current_status"] == "unknown"


@pytest.mark.asyncio
async def test_full_status_requires_api_client(health_skill):
    result = await health_skill.get_full_status()
    assert not result.success
    assert "not initialized" in result.error


def test_health_metrics_are_inherited_usage_metrics(health_skill):
    from aria_skills.base import BaseSkill
    from aria_skills.registry import SkillRegistry

    assert SkillRegistry._skill_classes["health"].get_metrics is BaseSkill.get_metrics
    metrics = health_skill.get_metrics()
    assert metrics["name"] == "health"
    assert metrics["use_count"] == 0
    assert "error_count" in metrics



# ---------------------------------------------------------------------------
# How old the last backup is, and whether a provider refuses its key
# ---------------------------------------------------------------------------

NOT_KNOWN = "not known: the API gave no answer"


@pytest.mark.asyncio
async def test_both_health_tools_repeat_what_the_api_says_of_the_backup_and_the_keys(health_skill, status_responses):
    status_responses["/health/degraded"] = SkillResult.ok({
        "degraded": False, "backup": {"text": "No backup for 3 days."},
        "provider_keys": [{"text": "The key for one is refused."}, {"text": "No refusal of the key for two."}]})
    health_skill._api = AsyncMock()
    health_skill._api.get.side_effect = lambda path: status_responses[path]
    for result in (await health_skill.check_system(), await health_skill.get_full_status()):
        assert result.success
        assert result.data["backup"] == "No backup for 3 days."
        assert result.data["provider_keys"] == "The key for one is refused. No refusal of the key for two."


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [SkillResult.fail("HTTP 503"), SkillResult.ok({"degraded": False}), RuntimeError("no way")])
async def test_an_api_that_does_not_say_makes_neither_tool_fail_and_nothing_is_claimed(health_skill, status_responses, answer):
    def get(path):
        if path != "/health/degraded":
            return status_responses[path]
        if isinstance(answer, Exception):
            raise answer
        return answer

    health_skill._api = AsyncMock()
    health_skill._api.get.side_effect = get
    for result in (await health_skill.check_system(), await health_skill.get_full_status()):
        assert result.success and result.data["backup"] == result.data["provider_keys"] == NOT_KNOWN
