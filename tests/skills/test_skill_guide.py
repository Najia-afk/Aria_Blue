"""E12-S107 — skill_guide__list output must be readable by skill_guide__read,
and the guide must name the tools exactly as the engine registers them."""
from pathlib import Path

import pytest

from aria_engine.tool_registry import ToolRegistry
from aria_skills.base import SkillConfig
from aria_skills.skill_guide import SkillGuideSkill

SKILLS_ROOT = Path(__file__).resolve().parents[2] / "aria_skills"


@pytest.fixture
def guide():
    return SkillGuideSkill(SkillConfig(name="skill_guide"))


@pytest.mark.asyncio
async def test_every_listed_skill_can_be_read_by_either_name(guide):
    listed = (await guide.skill_guide__list()).data["skills"]
    assert listed
    for entry in listed:
        for key in ("skill_name", "name"):
            result = await guide.skill_guide__read(entry[key])
            assert result.success, f"{key}={entry[key]!r}: {result.data}"
            assert result.data["skill"] == entry["skill_name"]


@pytest.mark.asyncio
async def test_read_returns_exactly_the_registered_tool_names(guide):
    registry = ToolRegistry()
    registry.discover_from_manifests(SKILLS_ROOT)
    registered: dict[str, set[str]] = {}
    for tool in registry._tools.values():
        registered.setdefault(tool.skill_name, set()).add(tool.name)

    for entry in (await guide.skill_guide__list()).data["skills"]:
        skill = entry["skill_name"]
        data = (await guide.skill_guide__read(skill)).data
        assert set(data["tools"]) == registered.get(skill, set()), skill
        assert list(data).index("tools") < list(data).index("content")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["../base", "api_client/../../etc", "./api_client", "", "aria-", "no_such_skill"])
async def test_invalid_or_unknown_names_are_rejected_with_a_next_step(guide, bad):
    result = await guide.skill_guide__read(bad)
    assert not result.success
    assert "skill_guide__list" in result.data["error"]
