"""E12-S107 — skill_guide__list output must be readable by skill_guide__read,
and the guide must name the tools exactly as the engine registers them."""
import json
import re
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


@pytest.mark.asyncio
async def test_goals_guide_and_list_describe_the_registered_contract(guide):
    listed = await guide.skill_guide__list()
    assert listed.success
    goals = next(item for item in listed.data["skills"] if item["skill_name"] == "goals")
    assert goals["description"] == "Manage goals and track progress."

    result = await guide.skill_guide__read("goals")
    assert result.success
    assert set(result.data["tools"]) == {
        "goals__list_goals", "goals__create_goal", "goals__update_goal",
        "goals__get_goal", "goals__get_summary", "goals__get_next_actions",
        "goals__add_subtask", "goals__complete_subtask",
    }
    content = result.data["content"]
    assert "their argument schemas are in the tool definitions" in content
    assert "registered `list_goals` tool defines the supported filters" in content
    assert "Subtask calls are not stored" in content
    assert "creating a separate goal instead" in content
    assert "skill reaches the goals API through `api_client`" in content
    assert "category`: filter by category name" not in content
    assert "DATABASE_URL" not in content
    assert "## Database Schema" not in content
    assert "Create goals with milestones" not in content
    assert "### complete_milestone" not in content
    assert "### get_reminders" not in content
    assert "```tool" not in content
    for heading in ("### list\n", "### create\n", "### update\n"):
        assert heading not in content


def test_goals_reference_and_subtask_descriptions():
    root = SKILLS_ROOT.parent
    manifest = json.loads((SKILLS_ROOT / "goals" / "skill.json").read_text(encoding="utf-8"))
    tools = {tool["name"]: tool for tool in manifest["tools"]}
    assert "Not stored" in tools["add_subtask"]["description"]
    assert "failure" in tools["add_subtask"]["description"]
    assert "api_client__create_goal" in tools["add_subtask"]["description"]
    assert "Not stored" in tools["complete_subtask"]["description"]
    assert "failure" in tools["complete_subtask"]["description"]
    reference = (root / "docs/reference/tools.md").read_text(encoding="utf-8")
    goals_section = reference.split("## goals\n", 1)[1].split("\n## ", 1)[0]
    assert "\nManage goals and track progress.\n" in goals_section
    assert "goals__add_subtask" in goals_section
    assert "goals__complete_subtask" in goals_section
    assert "Not stored at present" in goals_section


def test_goals_tool_descriptions_match_integrated_behavior():
    manifest = json.loads((SKILLS_ROOT / "goals" / "skill.json").read_text(encoding="utf-8"))
    tools = {tool["name"]: tool for tool in manifest["tools"]}
    listing = tools["list_goals"]["description"].lower()
    status = tools["list_goals"]["parameters"]["properties"]["status"]["description"].lower()
    assert "all active" not in listing
    assert "omitted" in status and "default" in status
    for description in (listing, status):
        assert not re.search(r"\bdefault\b[^.;]*\bactive\b|\bactive\b[^.;]*\bdefault\b", description)

    summary = tools["get_summary"]["description"].lower()
    assert all(term in summary for term in ("count", "status", "priority", "board"))
    assert "overall progress" not in summary

    actions = tools["get_next_actions"]["description"].lower()
    assert all(term in actions for term in ("first page", "prioritiz", "active", "total"))
