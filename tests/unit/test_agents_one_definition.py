"""S-255: an agent is defined once, in aria_mind/AGENTS.md, and the API serves the definition.

Who is a delegate, which focus goes to which agent and how an agent is called were typed in the
skill, in the sync and in the rate limiter. They are keys of the file now. The values this
ticket found in the code are written below once more, as the record that it moved them and
changed none. The real file, the real parser, the real route helper and the real skill; a
stand-in for the API client. No database.
"""
from __future__ import annotations

import ast
from datetime import timedelta
from pathlib import Path

import pytest

import agents_sync
from aria_skills.agent_manager import AgentManagerSkill
from aria_skills.base import SkillConfig, SkillResult
from routers import engine_agents

ROOT = Path(__file__).resolve().parents[2]
DECLARED = agents_sync._parse_agents_md((ROOT / "aria_mind" / "AGENTS.md").read_text(encoding="utf-8"))

DELEGATES_BEFORE = ("devops", "analyst", "creator", "memory")
FOCUS_TO_AGENT_BEFORE = {
    "devsecops": "devops", "devops": "devops", "security": "devops", "code": "devops", "testing": "devops",
    "data": "analyst", "trader": "analyst", "analysis": "analyst", "analyst": "analyst",
    "creative": "creator", "social": "creator", "journalist": "creator", "research": "creator",
    "writing": "creator", "creator": "creator",
    "memory": "memory",
}
DISPLAY_NAMES_BEFORE = {
    "aria": "Aria (Orchestrator)",
    "devops": "DevOps (DevSecOps)",
    "analyst": "Analyst (Data + Trader)",
    "creator": "Creator (Creative + Social)",
    "memory": "Memory (Knowledge Manager)",
    "aria_talk": "Aria Talk (Conversational)",
}


class _Api:
    """GET /engine/agents as the route answers it for the declared agents, or a failure."""

    def __init__(self):
        self.down = False
        self.calls = 0

    async def get(self, path, **_):
        self.calls += 1
        if self.down or path != "/engine/agents":
            return SkillResult.fail("HTTP 503")
        return SkillResult.ok({"agents": [
            engine_agents._served({"agent_id": a["agent_id"]}).model_dump() for a in DECLARED
        ]})


@pytest.fixture
def skill(monkeypatch):
    monkeypatch.setattr(agents_sync, "_find_agents_md", lambda: ROOT / "aria_mind" / "AGENTS.md")
    skill = AgentManagerSkill(SkillConfig(name="agent_manager"))
    skill._api = _Api()
    return skill


def test_the_file_declares_what_the_code_typed():
    by_focus = {f: a["agent_id"] for a in DECLARED for f in a["delegate_focus"]}
    assert by_focus == FOCUS_TO_AGENT_BEFORE
    assert tuple(a["agent_id"] for a in DECLARED if a["delegate_focus"]) == DELEGATES_BEFORE
    names = {a["agent_id"]: a["display_name"] for a in DECLARED}
    assert {k: names[k] for k in DISPLAY_NAMES_BEFORE} == DISPLAY_NAMES_BEFORE
    assert all(names[k] == k.title() for k in names if k not in DISPLAY_NAMES_BEFORE)


def test_the_route_serves_the_file_and_no_row_can_say_otherwise(skill):
    isolated = [a["agent_id"] for a in DECLARED if a["isolated"]]
    assert isolated
    for agent_id in isolated:  # an edited row that claims to be a delegate is not one
        served = engine_agents._served({"agent_id": agent_id, "delegable": True, "delegate_focus": ["social"]})
        assert (served.isolated, served.delegable, served.delegate_focus) == (True, False, [])
    served = engine_agents._served({"agent_id": "devops", "isolated": True, "rate_limit": {"per_minute": 3}})
    assert (served.isolated, served.delegable, served.rate_limit) == (False, True, {"per_minute": 3})
    assert served.delegate_focus == [f for f, a in FOCUS_TO_AGENT_BEFORE.items() if a == "devops"]
    unknown = engine_agents._served({"agent_id": "made_in_the_app"})
    assert (unknown.isolated, unknown.delegable, unknown.delegate_focus) == (False, False, [])


@pytest.mark.asyncio
async def test_the_skill_reads_its_delegates_from_the_api_and_keeps_the_last_answer(skill):
    assert await skill._delegation() == (DELEGATES_BEFORE, FOCUS_TO_AGENT_BEFORE)
    assert await skill._delegation() == (DELEGATES_BEFORE, FOCUS_TO_AGENT_BEFORE)
    assert skill._api.calls == 1  # kept a few minutes

    skill._api.down = True
    read, ids, by_focus = skill._delegation_read
    skill._delegation_read = (read - skill.DELEGATION_KEPT - timedelta(seconds=1), ids, by_focus)
    assert await skill._delegation() == (DELEGATES_BEFORE, FOCUS_TO_AGENT_BEFORE)
    assert skill._api.calls == 2


@pytest.mark.asyncio
async def test_without_an_answer_nothing_is_started_and_she_is_told_why(skill):
    skill._api.down = True
    spawned = await skill.spawn_focused_agent(task="Run the tests.", focus="devsecops")
    table = await skill.start_roundtable(topic="x", agent_ids=["devops", "analyst"])
    assert (spawned.success, spawned.error) == (False, skill.DELEGATION_UNREAD)
    assert (table.success, table.error) == (False, skill.DELEGATION_UNREAD)


@pytest.mark.asyncio
async def test_a_roundtable_is_not_started_on_a_topic_whose_facts_were_never_filled_in(skill):
    table = await skill.start_roundtable(topic="FACTS observed this week: <facts block>. QUESTION: what first?", agent_ids=["devops", "analyst"])
    assert not table.success and "<facts block>" in table.error


@pytest.mark.asyncio
async def test_an_agent_that_is_no_delegate_is_refused_with_the_served_list(skill):
    refused = await skill.spawn_focused_agent(task="Post it.", focus="social", agent="publisher")
    assert refused.error == f"Cannot delegate to 'publisher'. Choose one of: {', '.join(DELEGATES_BEFORE)}."


def test_no_agent_id_is_typed_where_the_definition_is_read():
    """G6 for the modules of this ticket: no string of their code is the id of a declared sub-agent."""
    ids = {a["agent_id"] for a in DECLARED if a["parent_agent_id"]} - {"memory"}  # also a focus and a category
    for path in ("aria_engine/session_protection.py", "aria_skills/agent_manager/__init__.py", "src/api/agents_sync.py"):
        tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
        typed = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and n.value in ids}
        assert typed == set(), f"{path} types {sorted(typed)}"
