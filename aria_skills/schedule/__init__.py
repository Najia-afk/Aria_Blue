# aria_skills/schedule.py
"""
Job scheduling skill.

Manages scheduled jobs and recurring tasks.
Persists via REST API (TICKET-12: eliminate in-memory stubs).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from aria_skills.api_client import AriaAPIClient, get_api_client
from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus, logged_method
from aria_skills.registry import SkillRegistry


@SkillRegistry.register
class ScheduleSkill(BaseSkill):
    """
    Job scheduling and management.
    
    Handles scheduled tasks, recurring jobs, and time-based triggers.
    """
    
    def __init__(self, config: SkillConfig):
        super().__init__(config)
        # Read by the job fallbacks. Never written: no method of this skill changes the schedule (S-250).
        self._jobs: dict[str, dict] = {}
        self._api = None
    
    @property
    def name(self) -> str:
        return "schedule"
    
    async def initialize(self) -> bool:
        """Initialize scheduler."""
        self._api = await get_api_client()
        self._status = SkillStatus.AVAILABLE
        self.logger.info("Schedule skill initialized (API-backed)")
        return True
    
    async def close(self):
        """Cleanup (shared API client is managed by api_client module)."""
        self._api = None
    
    async def health_check(self) -> SkillStatus:
        """Check scheduler availability."""
        return self._status
    
    @logged_method()
    async def create_job(
        self,
        name: str,
        schedule: str,  # cron-like or "every X minutes/hours"
        action: str | None = None,
        params: dict | None = None,
        enabled: bool = True,
        **kwargs,
    ) -> SkillResult:
        """Create a scheduled job. Not available: cron jobs are registered by the operator."""
        return SkillResult.fail(AriaAPIClient._schedule_not_changed("create_job"))
    
    @logged_method()
    async def get_job(self, job_id: str) -> SkillResult:
        """Get a specific job."""
        try:
            result = await self._api.get(f"/jobs/{job_id}")
            if not result:
                raise Exception(result.error)
            return SkillResult.ok(result.data)
        except Exception as e:
            self.logger.warning(f"API get_job failed, using fallback: {e}")
            if job_id not in self._jobs:
                return SkillResult.fail(f"Job not found: {job_id}")
            return SkillResult.ok(self._jobs[job_id])
    
    @logged_method()
    async def list_jobs(self, enabled_only: bool = False) -> SkillResult:
        """List all scheduled jobs."""
        try:
            params: dict[str, Any] = {}
            if enabled_only:
                params["enabled"] = True
            resp = await self._api.get("/schedule", params=params)
            if not resp:
                raise Exception(resp.error)
            api_data = resp.data
            jobs = api_data if isinstance(api_data, list) else api_data.get("jobs", [])
            if enabled_only:
                jobs = [j for j in jobs if j.get("enabled")]
            return SkillResult.ok({
                "jobs": jobs,
                "total": len(jobs),
                "enabled": sum(1 for j in jobs if j.get("enabled")),
            })
        except Exception as e:
            self.logger.warning(f"API list_jobs failed, using fallback: {e}")
            jobs = list(self._jobs.values())
            if enabled_only:
                jobs = [j for j in jobs if j["enabled"]]
            return SkillResult.ok({
                "jobs": jobs,
                "total": len(jobs),
                "enabled": sum(1 for j in jobs if j["enabled"]),
            })
    
    @logged_method()
    async def enable_job(self, job_id: str) -> SkillResult:
        """Enable a job. Not available: cron jobs are registered by the operator."""
        return SkillResult.fail(AriaAPIClient._schedule_not_changed("enable_job"))
    
    @logged_method()
    async def disable_job(self, job_id: str) -> SkillResult:
        """Disable a job. Not available: cron jobs are registered by the operator."""
        return SkillResult.fail(AriaAPIClient._schedule_not_changed("disable_job"))
    
    @logged_method()
    async def delete_job(self, job_id: str) -> SkillResult:
        """Delete a job. Not available: cron jobs are registered by the operator."""
        return SkillResult.fail(AriaAPIClient._schedule_not_changed("delete_job"))
    
    @logged_method()
    async def get_due_jobs(self) -> SkillResult:
        """Get jobs that are due to run."""
        now = datetime.now(timezone.utc)
        try:
            result = await self._api.get("/schedule", params={"due": True})
            if not result:
                raise Exception(result.error)
            api_data = result.data
            jobs = api_data if isinstance(api_data, list) else api_data.get("jobs", [])
            return SkillResult.ok({
                "due_jobs": jobs,
                "count": len(jobs),
                "checked_at": now.isoformat(),
            })
        except Exception as e:
            self.logger.warning(f"API get_due_jobs failed, using fallback: {e}")
            due_jobs = []
            for job in self._jobs.values():
                if not job["enabled"]:
                    continue
                if job["next_run"]:
                    next_run = datetime.fromisoformat(job["next_run"])
                    if next_run <= now:
                        due_jobs.append(job)
            return SkillResult.ok({
                "due_jobs": due_jobs,
                "count": len(due_jobs),
                "checked_at": now.isoformat(),
            })
    
    @logged_method()
    async def mark_job_run(self, job_id: str, success: bool = True) -> SkillResult:
        """Mark a job as having run. Not available: the scheduler records each run itself."""
        return SkillResult.fail(AriaAPIClient._not_run(
            "mark_job_run", "the scheduler records each run itself; no route lets a skill mark a job as run.",
            f"read a job's last run and its status with {AriaAPIClient._use_instead('api_client__get_jobs')}.",
        ))
