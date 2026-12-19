# aria_skills/performance.py
"""
Performance logging skill.

Tracks and logs Aria's performance metrics.
Persists via REST API (TICKET-12: eliminate in-memory stubs).
"""
from typing import Any

from aria_skills.api_client import AriaAPIClient, get_api_client
from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus, logged_method
from aria_skills.registry import SkillRegistry


@SkillRegistry.register
class PerformanceSkill(BaseSkill):
    """
    Performance logging and tracking.
    
    Records successes, failures, and improvement areas.
    """

    # S-284: the next step when a review is not stored. S-250: a call can now succeed once it is corrected.
    _KEEP_AS_FILE = (
        "What you can do: if the reason names a field, correct it and call again; otherwise call again later, "
        "and if it fails the same way keep the review in a file with api_client__write_artifact."
    )
    
    def __init__(self, config: SkillConfig):
        super().__init__(config)
        # Read by the review fallbacks. Never written: a review the API did not confirm is not kept (S-284).
        self._logs: list[dict] = []
        self._api = None
    
    @property
    def name(self) -> str:
        return "performance"
    
    async def initialize(self) -> bool:
        """Initialize performance skill."""
        self._api = await get_api_client()
        self._status = SkillStatus.AVAILABLE
        self.logger.info("Performance skill initialized (API-backed)")
        return True
    
    async def close(self):
        """Cleanup (shared API client is managed by api_client module)."""
        self._api = None
    
    async def health_check(self) -> SkillStatus:
        """Check availability."""
        return self._status
    
    @logged_method()
    async def log_review(
        self,
        period: str,
        successes: list[str],
        failures: list[str],
        improvements: list[str],
    ) -> SkillResult:
        """
        Log a performance review.
        
        Args:
            period: Review period, at most 20 characters (e.g., "daily", "2026-12-18")
            successes: Things that went well
            failures: Things that didn't work
            improvements: Areas to improve
            
        Returns:
            SkillResult with log ID
        """
        # The keys POST /performance reads (S-250); it stores each list as text, one item per line.
        log = {
            "review_period": period,
            "successes": successes,
            "failures": failures,
            "improvements": improvements,
        }
        
        what = f"The performance review for {period}"
        try:
            result = await self._api.post("/performance", data=log)
            if refused := AriaAPIClient._not_stored(what, result, self._KEEP_AS_FILE):
                return SkillResult.fail(refused)
            api_data = result.data
            return SkillResult.ok(api_data if api_data else log)
        except Exception as e:
            return SkillResult.fail(AriaAPIClient._not_stored(what, e, self._KEEP_AS_FILE))
    
    @logged_method()
    async def get_reviews(self, limit: int = 10) -> SkillResult:
        """Get recent performance reviews."""
        try:
            result = await self._api.get("/performance", params={"limit": limit})
            if not result:
                raise Exception(result.error)
            api_data = result.data
            if isinstance(api_data, list):
                return SkillResult.ok({"reviews": api_data[-limit:], "total": len(api_data)})
            return SkillResult.ok(api_data)
        except Exception as e:
            self.logger.warning(f"API get_reviews failed, using fallback: {e}")
            return SkillResult.ok({
                "reviews": self._logs[-limit:],
                "total": len(self._logs),
            })
    
    @logged_method()
    async def get_improvement_summary(self) -> SkillResult:
        """Summarize improvement areas across reviews."""
        try:
            result = await self._api.get("/performance")
            if not result:
                raise Exception(result.error)
            api_data = result.data
            logs = api_data if isinstance(api_data, list) else api_data.get("logs", [])
        except Exception as e:
            self.logger.warning(f"API get_improvement_summary failed, using fallback: {e}")
            logs = self._logs
        
        all_improvements = []
        for log in logs:
            all_improvements.extend(self._items(log.get("improvements")))
        
        # Count frequency
        counts = {}
        for item in all_improvements:
            counts[item] = counts.get(item, 0) + 1
        
        sorted_improvements = sorted(counts.items(), key=lambda x: x[1], reverse=True)
        
        return SkillResult.ok({
            "top_improvements": sorted_improvements[:10],
            "total_reviews": len(logs),
        })
    
    @staticmethod
    def _items(value: Any) -> list[str]:
        """The items of a review field: the API answers it as text, one item per line."""
        if isinstance(value, str):
            return [line.strip() for line in value.splitlines() if line.strip()]
        return list(value or [])
    
    @logged_method()
    async def get_metrics(self, **kwargs) -> SkillResult:
        """Get skill usage metrics as a SkillResult (async-safe override)."""
        return SkillResult.ok(super().get_metrics(**kwargs))
