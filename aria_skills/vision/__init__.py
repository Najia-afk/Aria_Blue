# aria_skills/vision/__init__.py
"""She looks at a picture. The work is done by the API (POST /pictures/look): the file rules, the model, the limits."""
from aria_skills.api_client import get_api_client
from aria_skills.base import BaseSkill, SkillResult, SkillStatus, logged_method
from aria_skills.registry import SkillRegistry

WAIT_SECONDS = 280  # the API answers before this, and the engine ends a tool after 300


@SkillRegistry.register
class VisionSkill(BaseSkill):
    """Words about one picture of hers."""

    @property
    def name(self) -> str:
        return "vision"

    async def initialize(self) -> bool:
        self._api = await get_api_client()
        self._status = SkillStatus.AVAILABLE
        return True

    async def health_check(self) -> SkillStatus:
        return self._status

    @logged_method()
    async def look_at(self, path: str, question: str = "") -> SkillResult:
        """Look at one picture and answer a question about it."""
        return await self._api.post("/pictures/look", data={"path": path, "question": question or ""}, timeout=WAIT_SECONDS)