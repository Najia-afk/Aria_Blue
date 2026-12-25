# aria_skills/images/__init__.py
"""She makes a picture. The work is done by the API (routes /pictures): the image model, the day's number, the file."""
from aria_skills.api_client import get_api_client
from aria_skills.base import BaseSkill, SkillResult, SkillStatus, logged_method
from aria_skills.registry import SkillRegistry

WAIT_SECONDS = 280  # the API answers before this, and the engine ends a tool after 300


@SkillRegistry.register
class ImagesSkill(BaseSkill):
    """One picture from words, as a file of hers."""

    @property
    def name(self) -> str:
        return "images"

    async def initialize(self) -> bool:
        self._api = await get_api_client()
        self._status = SkillStatus.AVAILABLE
        return True

    async def health_check(self) -> SkillStatus:
        return self._status

    @logged_method()
    async def make(self, prompt: str, size: str = "", name: str = "") -> SkillResult:
        """Make one picture and keep it as a file."""
        return await self._api.post("/pictures/make", data={"prompt": prompt, "size": size or "", "name": name or ""}, timeout=WAIT_SECONDS)

    @logged_method()
    async def list(self) -> SkillResult:
        """The newest pictures, those being made, and what is left of today."""
        return await self._api.get("/pictures")