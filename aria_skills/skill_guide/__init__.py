"""
Skill Guide — on-demand skill documentation reader.

Layer 2 (Core). Lets Aria read any skill's SKILL.md before using its tools,
enabling self-onboarding for new capabilities.
"""
import json
import re
from pathlib import Path

from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus
from aria_skills.registry import SkillRegistry

# Resolve the aria_skills root once.
_SKILLS_ROOT = Path(__file__).resolve().parent.parent

# The engine answers these tools itself: they have no folder, their guide is a section of this skill's own.
_ENGINE_SKILL = "deferred"

_LIST_HINT = "Call skill_guide__list and pass a `skill_name` value."
_TOOLS_NOTE = (
    "`tools` lists every callable tool of this skill, exactly as registered. "
    "Call only these names; a function named in the guide text but absent from `tools` does not exist."
)


def _registered_tool_names(skill_dir: Path) -> list[str]:
    """Tool names as the engine registers them from skill.json: <skill>__<function>."""
    try:
        manifest = json.loads((skill_dir / "skill.json").read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    prefix = f"{skill_dir.name}__"
    names = [tool.get("name", "") for tool in manifest.get("tools", []) if isinstance(tool, dict)]
    return [name if name.startswith(prefix) else prefix + name for name in names if name]


@SkillRegistry.register
class SkillGuideSkill(BaseSkill):
    """Read skill documentation (SKILL.md) so Aria can learn on demand."""

    def __init__(self, config: SkillConfig):
        super().__init__(config)

    @property
    def name(self) -> str:
        return "skill_guide"

    async def initialize(self) -> bool:
        self._status = SkillStatus.AVAILABLE
        return True

    async def health_check(self) -> SkillStatus:
        return SkillStatus.AVAILABLE

    # ── Tools ───────────────────────────────────────────────────────────

    async def skill_guide__read(self, skill_name: str) -> SkillResult:
        """Read a skill's SKILL.md documentation."""
        # Accept manifest-style names ("aria-api-client") as well as directory
        # names ("api_client"): skill_guide__list and the prompts use the former.
        normalized = skill_name.strip().lower().replace("-", "_")
        # Sanitise: only allow simple snake_case names (no path traversal)
        safe = "".join(c for c in normalized if c.isalnum() or c == "_")
        if safe == normalized and safe.startswith("aria_") and not (_SKILLS_ROOT / safe).is_dir():
            safe = normalized = safe[len("aria_"):]
        if safe != normalized or not safe:
            return SkillResult(
                success=False,
                data={"error": f"Invalid skill name: {skill_name!r}. {_LIST_HINT}"},
            )

        asked, safe = safe, "skill_guide" if safe == _ENGINE_SKILL else safe
        skill_dir = _SKILLS_ROOT / safe
        if not skill_dir.is_dir():
            return SkillResult(
                success=False,
                data={"error": f"Skill '{safe}' not found in aria_skills/. {_LIST_HINT}"},
            )

        md_path = skill_dir / "SKILL.md"
        if not md_path.is_file():
            # Fallback to README.md
            md_path = skill_dir / "README.md"
        if not md_path.is_file():
            return SkillResult(
                success=False,
                data={"error": f"No SKILL.md or README.md found for '{safe}'"},
            )

        content = md_path.read_text(encoding="utf-8")
        # Cap at 8000 chars to avoid token explosion
        if len(content) > 8000:
            content = content[:8000] + "\n\n…(truncated)"

        names = sorted(set(re.findall(rf"`({_ENGINE_SKILL}__\w+)`", content))) if asked == _ENGINE_SKILL else _registered_tool_names(skill_dir)
        return SkillResult(
            success=True,
            data={
                "skill": asked,
                "tools": names,
                "tools_note": _TOOLS_NOTE,
                "content": content,
            },
        )

    async def skill_guide__list(self) -> SkillResult:
        """List all available skills with metadata."""
        skills = []
        for skill_dir in sorted(_SKILLS_ROOT.iterdir()):
            if not skill_dir.is_dir() or skill_dir.name.startswith(("_", ".")):
                continue
            manifest_path = skill_dir / "skill.json"
            if not manifest_path.is_file():
                continue
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            skills.append({
                "skill_name": skill_dir.name,
                "name": manifest.get("name", skill_dir.name),
                "layer": manifest.get("layer", "?"),
                "status": manifest.get("status", "unknown"),
                "description": manifest.get("description", "")[:120],
                "has_docs": (skill_dir / "SKILL.md").is_file(),
            })

        return SkillResult(
            success=True,
            data={"count": len(skills), "skills": skills},
        )
