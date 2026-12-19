# aria_skills/hourly_goals.py
"""
Hourly micro-goal skill.

Manages small, time-boxed goals for Aria's hourly cycles.
Persists via REST API (TICKET-12: eliminate in-memory stubs).
"""
from datetime import datetime, timedelta, timezone
from typing import Any

from aria_skills.api_client import AriaAPIClient, get_api_client
from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus, logged_method
from aria_skills.registry import SkillRegistry


@SkillRegistry.register
class HourlyGoalsSkill(BaseSkill):
    """
    Hourly micro-goal management.
    
    Creates and tracks small goals for each hour slot.
    """

    # S-284: the next step when an hourly goal is not stored. S-250: a call can now succeed once it is corrected.
    _KEEP_AS_GOAL = (
        "What you can do: if the reason names a field, correct it and call again; otherwise call again later, "
        "and if it fails the same way keep the item as a goal with api_client__create_goal."
    )
    
    def __init__(self, config: SkillConfig):
        super().__init__(config)
        # Read by the fallback of get_day_summary. Never written: a goal the API did not confirm is not kept (S-284).
        self._hourly_goals: dict[int, list[dict]] = {}
        self._api = None
    
    @property
    def name(self) -> str:
        return "hourly_goals"
    
    async def initialize(self) -> bool:
        """Initialize hourly goals."""
        self._api = await get_api_client()
        self._status = SkillStatus.AVAILABLE
        self.logger.info("Hourly goals initialized (API-backed)")
        return True
    
    async def close(self):
        """Cleanup (shared API client is managed by api_client module)."""
        self._api = None
    
    async def health_check(self) -> SkillStatus:
        """Check availability."""
        return self._status
    
    @logged_method()
    async def set_goal(
        self,
        hour: int,
        goal: str,
        priority: str = "normal",
    ) -> SkillResult:
        """
        Set a goal for a specific hour.
        
        Args:
            hour: Hour slot (0-23)
            goal: Goal description
            priority: low, normal, high. Stored as the goal's type: an hourly goal has no priority field.
            
        Returns:
            SkillResult with the API's answer, which holds the id of the stored goal
        """
        if hour < 0 or hour > 23:
            return SkillResult.fail("Hour must be 0-23")
        
        # The keys POST /hourly-goals reads (S-250).
        goal_data = {
            "hour_slot": hour,
            "goal_type": priority or "normal",
            "description": goal,
            "status": "pending",
        }
        
        what = f"The hourly goal for hour {hour}"
        try:
            result = await self._api.post("/hourly-goals", data=goal_data)
            if refused := AriaAPIClient._not_stored(what, result, self._KEEP_AS_GOAL):
                return SkillResult.fail(refused)
            api_data = result.data
            return SkillResult.ok(api_data if api_data else goal_data)
        except Exception as e:
            return SkillResult.fail(AriaAPIClient._not_stored(what, e, self._KEEP_AS_GOAL))
    
    @logged_method()
    async def get_current_goals(
        self,
        status: str | None = None,
        date: str | None = None,
    ) -> SkillResult:
        """Get goals for the current hour with optional filters.

        Args:
            status: Filter by status (pending, in_progress, completed, failed, all).
                    If "all" or None, no status filter is applied.
            date: Only the goals created on this day (YYYY-MM-DD, UTC). Without it, the goals of
                  this hour slot of every day.
        """
        current_hour = datetime.now(timezone.utc).hour
        params: dict = {"hour": current_hour}
        if status and status != "all":
            params["status"] = status
        if date:
            params["date"] = date
        try:
            result = await self._api.get("/hourly-goals", params=params)
            if not result:
                raise Exception(result.error)
            api_data = result.data
            goals = api_data if isinstance(api_data, list) else api_data.get("goals", [])
            return SkillResult.ok({
                "hour": current_hour,
                "date": date or "every day",
                "goals": goals,
                "pending": sum(1 for g in goals if g.get("status") == "pending"),
                "completed": sum(1 for g in goals if g.get("status") == "completed"),
            })
        except Exception as e:
            # A read that failed says so: it is never answered as an hour without goals.
            other = AriaAPIClient._use_instead("api_client__get_hourly_goals", hour=current_hour)
            return SkillResult.fail(
                f"The hourly goals of hour {current_hour} were not read: {str(e).rstrip('. ')}. "
                f"What you can do: correct the call if the reason names an argument; otherwise call again later, or read them with {other}."
            )
    
    @logged_method()
    async def complete_goal(self, goal_id: str) -> SkillResult:
        """Mark an hourly goal as complete."""
        update_data = {
            "status": "completed",
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
        what = f"The completion of hourly goal {goal_id}"
        try:
            result = await self._api.patch(f"/hourly-goals/{goal_id}", data=update_data)
            if refused := AriaAPIClient._not_stored(what, result):
                return SkillResult.fail(refused)
            return SkillResult.ok(result.data)
        except Exception as e:
            return SkillResult.fail(AriaAPIClient._not_stored(what, e))
    
    @logged_method()
    async def get_day_summary(self) -> SkillResult:
        """Get summary of all hourly goals for today."""
        try:
            result = await self._api.get("/hourly-goals")
            if not result:
                raise Exception(result.error)
            api_data = result.data
            goals_list = api_data if isinstance(api_data, list) else api_data.get("goals", [])
            total = len(goals_list)
            completed = sum(1 for g in goals_list if g.get("status") == "completed")
            return SkillResult.ok({
                "total_goals": total,
                "completed": completed,
                "completion_rate": round(completed / total * 100, 1) if total > 0 else 0,
            })
        except Exception as e:
            self.logger.warning(f"API get_day_summary failed, using fallback: {e}")
            total = sum(len(goals) for goals in self._hourly_goals.values())
            completed = sum(
                sum(1 for g in goals if g["status"] == "completed")
                for goals in self._hourly_goals.values()
            )
            return SkillResult.ok({
                "total_goals": total,
                "completed": completed,
                "completion_rate": round(completed / total * 100, 1) if total > 0 else 0,
                "by_hour": {
                    hour: {
                        "total": len(goals),
                        "completed": sum(1 for g in goals if g["status"] == "completed"),
                    }
                    for hour, goals in self._hourly_goals.items()
                },
            })
    
    @logged_method()
    async def clear_past_goals(self) -> SkillResult:
        """Clear goals from past hours. No API route deletes hourly goals, so nothing can be cleared."""
        done = AriaAPIClient._use_instead("hourly_goals__complete_goal", goal_id="<id>")
        closed = AriaAPIClient._use_instead("api_client__update_hourly_goal", goal_id="<id>", status="failed")
        return SkillResult.fail(
            "No hourly goal was cleared: the API has no route that deletes hourly goals, so the stored "
            f"goals are unchanged. What you can do: mark a goal done with {done}, or close it with another "
            f"status with {closed}."
        )
