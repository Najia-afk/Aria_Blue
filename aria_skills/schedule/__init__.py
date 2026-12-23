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
        # Read by the fallback of get_job. Never written: no method of this skill changes the schedule (S-250).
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
    async def create_job(self, name: str, schedule: str, text: str, agent: str = "aria", max_minutes: int = 5,
                         roundtable_id: str | None = None, emoji: str = "🗓️") -> SkillResult:
        """Add a job of your own, after a roundtable voted for it."""
        return await self._api.post("/engine/team/jobs", data={
            "name": name, "schedule": schedule, "text": text, "agent": agent, "max_minutes": max_minutes,
            "roundtable_id": roundtable_id, "emoji": emoji})

    @logged_method()
    async def switch_job(self, job_id: str, on: bool, reason: str) -> SkillResult:
        """Pause a job that is not core, or let it run again."""
        return await self._api.patch(f"/engine/team/jobs/{job_id}", data={"on": on, "reason": reason})

    @logged_method()
    async def run_job(self, job_id: str) -> SkillResult:
        """Start a job that is not core now, beside its schedule."""
        return await self._api.post(f"/engine/team/jobs/{job_id}/run", data={})

    @logged_method()
    async def delete_job(self, job_id: str) -> SkillResult:
        """Delete a job you added yourself."""
        return await self._api.delete(f"/engine/team/jobs/{job_id}")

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
    
    async def _stored_jobs(self) -> list[dict]:
        """The jobs as GET /jobs lists them. GET /schedule answers counts and no job (S-250)."""
        result = await self._api.get("/jobs")
        if not result:
            raise Exception(result.error)
        data = result.data
        return data if isinstance(data, list) else data.get("jobs", [])

    @staticmethod
    def _not_read(what: str, reason: Exception) -> SkillResult:
        """A read that failed says so: it is never answered as an empty list."""
        other = AriaAPIClient._use_instead("api_client__get_jobs")
        return SkillResult.fail(
            f"{what} were not read: {str(reason).rstrip('. ')}. What you can do: call again later, or read them with {other}."
        )

    @logged_method()
    async def list_jobs(self, enabled_only: bool = False) -> SkillResult:
        """List all scheduled jobs."""
        try:
            jobs = await self._stored_jobs()
        except Exception as e:
            return self._not_read("The scheduled jobs", e)
        if enabled_only:
            jobs = [j for j in jobs if j.get("enabled")]
        return SkillResult.ok({
            "jobs": jobs,
            "total": len(jobs),
            "enabled": sum(1 for j in jobs if j.get("enabled")),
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
    async def get_due_jobs(self) -> SkillResult:
        """Jobs that wait to be started: none, the scheduler starts each job itself. Answers with the next starts."""
        now = datetime.now(timezone.utc)
        try:
            jobs = await self._stored_jobs()
        except Exception as e:
            return self._not_read("The scheduled jobs", e)
        coming = sorted(
            ({"id": j.get("id"), "name": j.get("name"), "next_run_at": j["next_run_at"]}
             for j in jobs if j.get("enabled") and j.get("next_run_at")),
            key=lambda j: j["next_run_at"],
        )
        return SkillResult.ok({
            "due_jobs": [],
            "count": 0,
            "checked_at": now.isoformat(),
            "next_jobs": coming,
            "note": (
                "No job waits for you to start it: the scheduler starts every enabled job at its time, and no "
                "stored field says that a job is overdue. next_jobs holds the next start of each enabled job, "
                "soonest first. The last run of a job and its status: "
                f"{AriaAPIClient._use_instead('schedule__list_jobs', enabled_only=True)}."
            ),
        })

    @logged_method()
    async def mark_job_run(self, job_id: str, success: bool = True) -> SkillResult:
        """Mark a job as having run. Not available: the scheduler records each run itself."""
        return SkillResult.fail(AriaAPIClient._not_run(
            "mark_job_run", "the scheduler records each run itself; no route lets a skill mark a job as run.",
            f"read a job's last run and its status with {AriaAPIClient._use_instead('api_client__get_jobs')}.",
        ))
