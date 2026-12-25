# aria_skills/health/__init__.py
"""
System health monitoring skill.

Checks Aria's internal systems and reports health status.
Includes self-diagnostic & auto-recovery (TICKET-36).
"""
import asyncio
import os
import re
import sys
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus, logged_method
from aria_skills.latency import log_latency
from aria_skills.registry import SkillRegistry


# ─────────────────────────────────────────────────────────────────────────────
# S-45 Phase 4 — Health Degradation Levels
# ─────────────────────────────────────────────────────────────────────────────

class HealthDegradationLevel(str, Enum):
    """System-wide health degradation tiers used to suspend non-critical crons."""
    HEALTHY  = "healthy"   # All subsystems nominal
    DEGRADED = "degraded"  # 1–2 subsystems failing — core ops continue
    CRITICAL = "critical"  # 3+ subsystems failing — emergency mode
    RECOVERY = "recovery"  # Active recovery cycle running

# Cron jobs suspended at each degradation level (higher levels inherit lower)
_SUSPENDED_JOBS_BY_LEVEL: dict[str, list[str]] = {
    HealthDegradationLevel.DEGRADED: ["moltbook_check", "social_post"],
    HealthDegradationLevel.CRITICAL: [
        "moltbook_check", "social_post",
        "research_cycle", "brainstorm",
        "goal_check",     "agent_audit",
    ],
    # RECOVERY: only health_check and heartbeat continue
}

# TICKET-36: Self-diagnostic & auto-recovery exports
from aria_skills.health.diagnostics import HealthSignal, HealthLedger, Severity
from aria_skills.health.playbooks import (
    Playbook,
    RESTART_SERVICE,
    CLEAR_CACHE,
    REDUCE_LOAD,
    MODEL_FALLBACK,
    DATABASE_RECOVERY,
    ALL_PLAYBOOKS,
)
from aria_skills.health.recovery import RecoveryExecutor, RecoveryAction
from aria_skills.health.patterns import FailurePatternStore, FailureRecord

__all__ = [
    # Existing
    "HealthMonitorSkill",
    # S-45: Degradation levels
    "HealthDegradationLevel",
    # TICKET-36: Diagnostics
    "HealthSignal",
    "HealthLedger",
    "Severity",
    # TICKET-36: Playbooks
    "Playbook",
    "RESTART_SERVICE",
    "CLEAR_CACHE",
    "REDUCE_LOAD",
    "MODEL_FALLBACK",
    "DATABASE_RECOVERY",
    "ALL_PLAYBOOKS",
    # TICKET-36: Recovery
    "RecoveryExecutor",
    "RecoveryAction",
    # TICKET-36: Patterns
    "FailurePatternStore",
    "FailureRecord",
]


@SkillRegistry.register
class HealthMonitorSkill(BaseSkill):
    """
    System health monitoring.
    
    Provides comprehensive health checks for Aria's subsystems.
    """
    
    def __init__(self, config: SkillConfig):
        super().__init__(config)
        self._last_check: datetime | None = None
        self._check_results: dict[str, Any] = {}
        self._api = None
    
    @property
    def name(self) -> str:
        return "health"
    
    async def initialize(self) -> bool:
        """Initialize health monitor."""
        from aria_skills.api_client import get_api_client
        self._api = await get_api_client()
        self._status = SkillStatus.AVAILABLE
        self.logger.info("Health monitor initialized")
        return True
    
    async def health_check(self, **kwargs) -> SkillStatus:
        """Check own health (meta!)."""
        return self._status
    
    @log_latency
    @logged_method()
    async def check_system(self, **kwargs) -> SkillResult:
        """
        Run comprehensive system health check.
        
        Returns:
            SkillResult with health status for all subsystems
        """
        checks = {
            "python": await self._check_python(),
            "memory": await self._check_memory(),
            "disk": await self._check_disk(),
            "network": await self._check_network(),
            "environment": await self._check_environment(),
        }
        
        self._last_check = datetime.now(timezone.utc)
        self._check_results = checks
        
        # Determine overall health
        statuses = [c.get("status", "unknown") for c in checks.values()]
        if all(s == "healthy" for s in statuses):
            overall = "healthy"
        elif any(s == "critical" for s in statuses):
            overall = "critical"
        elif any(s == "warning" for s in statuses):
            overall = "warning"
        else:
            overall = "unknown"
        
        return SkillResult.ok({
            "overall_status": overall,
            "timestamp": self._last_check.isoformat(),
            "checks": checks,
            **await self._backup_and_keys(),
        })

    async def _backup_and_keys(self) -> dict[str, str]:
        """How old the last backup is and whether a provider refuses its key, in the sentences of the API."""
        try:
            result = await self._api.get("/health/degraded")
            answer = result.data if result and isinstance(result.data, dict) else {}
        except Exception as exc:
            self.logger.warning("Backup and provider keys were not read: %s", type(exc).__name__)
            answer = {}
        backup, keys = answer.get("backup"), answer.get("provider_keys")
        return {
            "backup": backup["text"] if isinstance(backup, dict) and backup.get("text") else "not known: the API gave no answer",
            "provider_keys": "not known: the API gave no answer" if not isinstance(keys, list)
                             else " ".join(str(key.get("text")) for key in keys) or "No provider key is watched here.",
        }

    async def _check_python(self) -> dict[str, Any]:
        """Check Python runtime."""
        return {
            "status": "healthy",
            "version": sys.version,
            "executable": sys.executable,
            "platform": sys.platform,
        }
    
    async def _check_memory(self) -> dict[str, Any]:
        """Check memory usage."""
        try:
            import psutil
            mem = psutil.virtual_memory()
            
            status = "healthy"
            if mem.percent > 90:
                status = "critical"
            elif mem.percent > 75:
                status = "warning"
            
            return {
                "status": status,
                "total_gb": round(mem.total / (1024**3), 2),
                "available_gb": round(mem.available / (1024**3), 2),
                "percent_used": mem.percent,
            }
        except ImportError:
            return {"status": "unknown", "message": "psutil not installed"}
    
    async def _check_disk(self) -> dict[str, Any]:
        """Check disk space."""
        try:
            import psutil
            disk = psutil.disk_usage("/")
            
            status = "healthy"
            if disk.percent > 95:
                status = "critical"
            elif disk.percent > 80:
                status = "warning"
            
            return {
                "status": status,
                "total_gb": round(disk.total / (1024**3), 2),
                "free_gb": round(disk.free / (1024**3), 2),
                "percent_used": disk.percent,
            }
        except ImportError:
            return {"status": "unknown", "message": "psutil not installed"}
    
    async def _check_network(self) -> dict[str, Any]:
        """Check network connectivity."""
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.get("https://httpbin.org/ip", timeout=5) as resp:
                    if resp.status == 200:
                        return {"status": "healthy", "external_ip": (await resp.json()).get("origin")}
            return {"status": "warning", "message": "Network check failed"}
        except ImportError:
            return {"status": "unknown", "message": "aiohttp not installed"}
        except Exception as e:
            return {"status": "warning", "message": str(e)}
    
    async def _check_environment(self) -> dict[str, Any]:
        """Check environment variables."""
        required_vars = ["HOME", "PATH"]
        missing = [v for v in required_vars if not os.environ.get(v)]
        
        return {
            "status": "healthy" if not missing else "warning",
            "missing_vars": missing,
            "aria_vars": {
                k: "set" for k, v in os.environ.items() 
                if k.startswith("ARIA_")
            },
        }
    
    async def get_last_check(self) -> SkillResult:
        """Get results of last health check."""
        if not self._last_check:
            return SkillResult.fail("No health check has been run yet")
        
        return SkillResult.ok({
            "timestamp": self._last_check.isoformat(),
            "checks": self._check_results,
        })

    @log_latency
    @logged_method()
    async def check_service(self, service: str = "", **kwargs) -> SkillResult:
        """Check health of one specific external service via /api/status.

        Note: this is intentionally a different method name than the
        BaseSkill.health_check() abstract override (which reports this
        skill's OWN status, not an arbitrary service) — the manifest tool
        used to be misnamed the same as that override, so calling it with
        service="litellm" silently ignored the argument and always
        returned this skill's own status instead of actually checking
        litellm.
        """
        if not service:
            return SkillResult.fail("Missing 'service' parameter")
        if not self._api:
            return SkillResult.fail("api_client not initialized")

        service_map = {"database": "postgres", "ollama": "ollama", "litellm": "litellm", "moltbook": "aria-web"}
        probe_name = service_map.get(service, service)
        result = await self._api.get("/status")
        if not result:
            return SkillResult.fail(f"Status probe failed: {getattr(result, 'error', 'unknown error')}")
        info = (result.data or {}).get(probe_name, {})
        is_up = info.get("status") == "up"
        return SkillResult.ok({"service": service, "status": "healthy" if is_up else "unhealthy", "detail": info})

    @log_latency
    @logged_method()
    async def get_full_status(self, **kwargs) -> SkillResult:
        """Return available status data and historical heartbeat signals."""
        if not self._api:
            return SkillResult.fail("api_client not initialized")

        def failure_reason(error: Any) -> str:
            if not isinstance(error, str):
                return "request failed"
            lower = error.lower()
            if "timeout" in lower or "timed out" in lower:
                return "request timeout"
            match = re.search(
                r"\bhttp(?:/\d(?:\.\d)?)?\s+([1-5]\d{2})\b"
                r"|\b(?:client|server) error ['\"]([1-5]\d{2})\b",
                lower,
            )
            if match:
                return f"HTTP {match.group(1) or match.group(2)}"
            if "connect" in lower:
                return "connection failure"
            return "request failed (details withheld)"

        async def _safe_get(name: str, path: str) -> tuple[dict[str, Any], str, str | None]:
            try:
                r = await self._api.get(path)
                if not r:
                    return {}, "error", failure_reason(getattr(r, "error", None))
                if not isinstance(r.data, dict):
                    return {}, "error", "invalid response format"
                if "error" in r.data:
                    return {}, "error", "API returned an error"
                return r.data, "ok", None
            except Exception as exc:
                exception_type = next(
                    (kind.__name__ for kind in (TimeoutError, ConnectionError, RuntimeError, TypeError, ValueError)
                     if type(exc) is kind),
                    "other",
                )
                self.logger.warning("Health source %s raised an unexpected exception (%s)", name, exception_type)
                return {}, "error", f"unexpected exception ({exception_type})"

        results = await asyncio.gather(
            _safe_get("status", "/status"),
            _safe_get("schedule", "/schedule"),
            _safe_get("agents", "/engine/agents"),
            _safe_get("skills", "/skills/health/dashboard?hours=24"),
            _safe_get("heartbeat", "/heartbeat?limit=20"),
        )
        backup_and_keys = await self._backup_and_keys()
        names = ("status", "schedule", "agents", "skills", "heartbeat")
        sources = {name: result[1] for name, result in zip(names, results)}
        source_errors = {name: result[2] for name, result in zip(names, results) if result[2]}
        status, schedule, agents, skills, heartbeats = (result[0] for result in results)

        def partial(name: str) -> None:
            if sources[name] == "ok":
                sources[name] = "partial"
                source_errors[name] = "partial: missing, invalid, or unknown data"

        if not status or any(
            not isinstance(info, dict) or info.get("status") not in ("up", "down")
            for info in status.values()
        ):
            partial("status")

        def count(key: str) -> int | None:
            value = schedule.get(key)
            if type(value) is not int or value < 0:
                partial("schedule")
                return None
            return value

        jobs_total = count("jobs_total")
        jobs_failed = count("jobs_failed")
        jobs_healthy = count("jobs_successful")
        if jobs_total is not None:
            if jobs_failed is not None and jobs_failed > jobs_total:
                jobs_failed = None
                partial("schedule")
            if jobs_healthy is not None and (
                jobs_healthy > jobs_total
                or (jobs_failed is not None and jobs_healthy + jobs_failed > jobs_total)
            ):
                jobs_healthy = None
                partial("schedule")

        agent_counts = agents.get("status_counts")
        if not isinstance(agent_counts, dict) or any(
            type(value) is not int or value < 0 for value in agent_counts.values()
        ):
            agent_counts = None
            partial("agents")

        overall = skills.get("overall")
        if not isinstance(overall, dict):
            overall = {}
        score = overall.get("health_score")
        skill_status = overall.get("status")
        if not isinstance(score, (int, float)) or isinstance(score, bool):
            score = None
            partial("skills")
        if not isinstance(skill_status, str) or not skill_status:
            skill_status = None
            partial("skills")
        elif skill_status.lower() == "unknown":
            partial("skills")

        entries = heartbeats.get("heartbeats")
        valid_entries = isinstance(entries, list)
        if not valid_entries:
            entries = []
        texts = []
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("details"), (str, dict, list)):
                valid_entries = False
                continue
            texts.append(str(entry["details"]))
        if not valid_entries:
            partial("heartbeat")
        raw_text = " ".join(texts)
        quota_seen = "daily limit" in raw_text or "RateLimitError" in raw_text
        breaker_seen = "Circuit breaker open" in raw_text
        quota_signal = quota_seen if valid_entries or quota_seen else None
        breaker_signal = breaker_seen if valid_entries or breaker_seen else None

        data = {
            "services": status,
            **backup_and_keys,
            "cron": {
                "jobs_total": jobs_total,
                "jobs_failed": jobs_failed,
                "jobs_healthy": jobs_healthy,
            },
            "agents": agent_counts,
            "skill_health_score": score,
            "skill_health_status": skill_status,
            "llm_quota_exhausted": None,
            "llm_circuit_breaker_open": None,
            "heartbeat_signals": {
                "quota_exhausted": quota_signal,
                "circuit_breaker_open": breaker_signal,
                "scope": "text in the latest 20 heartbeat records; not current state",
            },
            "sources": sources,
            "source_errors": source_errors,
            "completeness": "sources_incomplete" if source_errors else "sources_complete",
            "llm_current_status": "unknown",
            "advice": (
                "Historical heartbeat text contains a quota or circuit-breaker signal; "
                "current LLM quota and circuit-breaker state are unknown."
                if quota_seen or breaker_seen else
                "Current LLM quota and circuit-breaker state are unknown; heartbeat text is historical."
            ),
        }
        if source_errors:
            error = "; ".join(f"{name}: {source_errors[name]}" for name in names if name in source_errors)
            return SkillResult(success=False, data=data, error=f"Health sources incomplete: {error}")
        return SkillResult.ok(data)

    # ─────────────────────────────────────────────────────────────────────────
    # S-45 Phase 4 — Degradation level detection & enforcement
    # ─────────────────────────────────────────────────────────────────────────

    async def check_degradation_level(self) -> SkillResult:
        """
        Evaluate current degradation level based on last health check results.

        Returns SkillResult.ok({"level": ..., "failing_subsystems": [...], ...}).
        Triggers check_system() if no prior check has run.
        """
        if not self._check_results:
            await self.check_system()

        failing = [
            name for name, info in self._check_results.items()
            if info.get("status") not in ("healthy", "unknown")
        ]
        n = len(failing)

        if n == 0:
            level = HealthDegradationLevel.HEALTHY
        elif n <= 2:
            level = HealthDegradationLevel.DEGRADED
        else:
            level = HealthDegradationLevel.CRITICAL

        return SkillResult.ok({
            "level": level.value,
            "failing_count": n,
            "failing_subsystems": failing,
            "suspended_jobs": _SUSPENDED_JOBS_BY_LEVEL.get(level, []),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    async def apply_degradation_mode(
        self, level: HealthDegradationLevel | str
    ) -> SkillResult:
        """
        Report which cron jobs should be suspended at the given degradation level.

        Does NOT directly modify the scheduler — returns a structured plan that
        the cron orchestrator or work_cycle can act on.

        Args:
            level: HealthDegradationLevel enum value or its string representation.

        Returns:
            SkillResult.ok({
                "level": ...,
                "suspend": [...],   # job names to pause
                "continue": [...],  # job names that must keep running
                "action": "..."     # human-readable summary
            })
        """
        if isinstance(level, str):
            try:
                level = HealthDegradationLevel(level)
            except ValueError:
                return SkillResult.fail(f"Unknown degradation level: '{level}'")

        suspend = _SUSPENDED_JOBS_BY_LEVEL.get(level, [])
        always_running = ["health_check", "heartbeat", "work_cycle"]
        cont = [j for j in always_running if j not in suspend]

        action_map = {
            HealthDegradationLevel.HEALTHY:  "All systems nominal — no suspensions.",
            HealthDegradationLevel.DEGRADED: (
                "Non-critical crons suspended. Core ops (work_cycle, heartbeat) continue."
            ),
            HealthDegradationLevel.CRITICAL: (
                "Emergency mode. Most crons suspended. Only health_check and heartbeat running. "
                "Alert the configured operator via fallback channel."
            ),
            HealthDegradationLevel.RECOVERY: (
                "Recovery cycle active. All crons paused except health_check."
            ),
        }

        self.logger.warning(
            "Degradation mode applied: level=%s, suspended=%s", level.value, suspend
        )

        return SkillResult.ok({
            "level": level.value,
            "suspend": suspend,
            "continue": cont,
            "action": action_map.get(level, "Unknown degradation level"),
        })

    async def check_all_subsystems(self) -> list[dict[str, Any]]:
        """Return a flat list of subsystem health dicts (for degradation counting)."""
        await self.check_system()
        return [
            {"name": k, **v}
            for k, v in self._check_results.items()
        ]
