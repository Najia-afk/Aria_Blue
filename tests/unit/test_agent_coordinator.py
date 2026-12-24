"""The in-process coordinator: what counts as an answer, when a roundtable starts, who gets the credit."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from aria_agents import coordinator as coordinator_module
from aria_agents.base import AgentConfig, AgentMessage, AgentRole
from aria_agents.context import AgentContext
from aria_agents.coordinator import AgentCoordinator, LLMAgent
from aria_agents.loader import AgentLoader
from aria_agents.scoring import PerformanceTracker


class _Skill:
    """The one LLM skill of the registry; answers with ``reply`` and keeps what it was asked."""

    def __init__(self, reply):
        self.reply, self.asked = reply, []

    def get(self, _name):
        return self

    async def chat(self, messages, **_):
        self.asked.append(messages[-1]["content"])
        reply = self.reply(messages[-1]["content"]) if callable(self.reply) else self.reply
        if isinstance(reply, Exception):
            raise reply
        return reply


def _said(text, **data):
    return SimpleNamespace(success=True, data={"text": text, **data}, error=None)


DEAD = {
    "exception": _Skill(RuntimeError("no route")),
    "refused": _Skill(SimpleNamespace(success=False, data=None, error="429")),
    "empty": _Skill(_said("")),
    "no skill": None,
}


@pytest.fixture
def team(monkeypatch):
    def make(registry, *names):
        tracker = PerformanceTracker()
        monkeypatch.setattr(tracker, "save", lambda: True)
        monkeypatch.setattr(coordinator_module, "get_performance_tracker", lambda: tracker)
        made = AgentCoordinator(registry)
        made._enable_skill_routing_hints = False
        for name in names or ("aria",):
            config = AgentConfig(id=name, name=name, role=AgentRole.COORDINATOR, model="m")
            made._agents[name] = LLMAgent(config, registry, coordinator=made)
        made._main_agent_id = "aria"
        return made
    return make


def _outcomes(made, name="aria"):
    return [record["success"] for record in made._tracker._records.get(name, [])]


@pytest.mark.asyncio
@pytest.mark.parametrize("registry", DEAD.values(), ids=DEAD.keys())
async def test_a_dead_call_is_a_failure_on_every_path(team, registry):
    made = team(registry)
    task = AgentContext(task="t", agent_id="aria")

    assert not (await made.process("hello", agent_id="aria")).succeeded
    assert not (await made.spawn_parallel([task]))[0].success
    assert not (await made.work(task, "a way")).success
    assert not (await made.roundtable("q", ["aria"]))["aria"].succeeded
    assert not (await made.broadcast("q"))["aria"].succeeded
    assert await made.explore(task) == ["t"]
    assert _outcomes(made) == [False, False, False]  # process, the parallel task, the roundtable


@pytest.mark.asyncio
async def test_an_answer_that_speaks_of_errors_is_an_answer(team):
    text = "[Error handling] Failed: 0, passed: 12. The log said [LLM Error: x]."
    made = team(_Skill(_said(text)))
    task = AgentContext(task="t", agent_id="aria")

    assert (await made.process("hello", agent_id="aria")).content == text
    assert (await made.spawn_parallel([task]))[0].success and (await made.work(task, "a way")).success
    assert _outcomes(made) == [True, True]


@pytest.mark.asyncio
async def test_an_error_text_never_passes_the_validation(team):
    made = team(_Skill(RuntimeError("password refused")))
    result = await made.validate(AgentContext(task="t", agent_id="aria"), SimpleNamespace(output="x"))
    assert not result.success


@pytest.mark.asyncio
async def test_the_tokens_of_an_answer_are_its_cost(team):
    made = team(_Skill(_said("ok", usage={"total_tokens": 5000})))
    await made.process("hello", agent_id="aria")
    made._agents["aria"]._skill_registry = _Skill(_said("ok"))
    await made.process("hello", agent_id="aria")
    assert [record["cost_score"] for record in made._tracker._records["aria"]] == [0.75, 0.5]


@pytest.mark.parametrize("message, starts", [
    ("Thanks for the collaboration on the report.", False),
    ("Check the security of the data export.", False),
    ("Write a launch post about our strategy.", False),
    ("Give me a comprehensive code review.", False),
    ("Summarize the roundtable of yesterday.", False),
    ("Do not start a roundtable for this.", False),
    ("Please start a roundtable about the cache.", True),
    ("Gather all perspectives on the release.", True),
    ("I need a joint analysis of the outage.", True),
    ("Ask all agents what they think.", True),
])
def test_only_a_request_for_several_views_starts_a_roundtable(team, message, starts):
    assert team(None).detect_roundtable_need(message) is starts


@pytest.mark.asyncio
async def test_the_synthesis_gets_the_perspectives_that_exist_and_each_is_recorded(team):
    made = team(None, "aria", "good", "dead")
    skill = _Skill(_said("a real view"))
    made._agents["aria"]._skill_registry = made._agents["good"]._skill_registry = skill
    made._agents["dead"]._skill_registry = _Skill(RuntimeError("no route"))

    await made.process("Start a roundtable about the cache.")

    assert "**good**: a real view" in skill.asked[-1] and "dead" not in skill.asked[-1]
    assert (_outcomes(made, "good"), _outcomes(made, "dead"), _outcomes(made)) == ([True], [False], [True])


@pytest.mark.asyncio
async def test_without_any_perspective_the_message_goes_on_as_it_was(team):
    made = team(None, "aria", "dead")
    skill = made._agents["aria"]._skill_registry = _Skill(_said("done"))
    made._agents["dead"]._skill_registry = _Skill(RuntimeError("no route"))

    await made.process("Start a roundtable about the cache.")

    assert skill.asked == ["Start a roundtable about the cache."]


def test_a_failure_is_told_by_its_mark():
    assert AgentMessage.failure("x", ValueError("why")).metadata == {"error": "why"}
    assert AgentMessage(role="assistant", content="[Error: quoted]").succeeded


@pytest.mark.parametrize("line", ["role: rpg_npc", "role: rpg_boss", "role: rpg_paladin", "focus: rpg_boss", "focus: rpg_master"])
def test_the_players_of_the_rpg_have_its_role_and_mind_files(line):
    agent = AgentLoader.parse_agents_md(f"## player\n\n```yaml\nid: player\n{line}\n```\n")["player"]
    assert agent.role is AgentRole.RPG_MASTER
    assert agent.get_mind_files() == ["IDENTITY.md", "SOUL.md", "RPG.md"]
