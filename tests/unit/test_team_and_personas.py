"""Handing work on: the persona goes with the task, the team is in view, and who_can finds who fits."""
import asyncio
import re
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from aria_engine import focus_overlay, team

ROOT = Path(__file__).resolve().parents[2]
PERSONAS = [
    ("creative", "Expand.", ["creat", "write", "story"]),
    ("data", "Numbers first.", ["analy", "metric"]),
    ("research", "Cite sources.", ["research", "paper"]),
    ("social", "Never exceed 280 characters.", ["social", "post"]),
]


class _Db:
    async def execute(self, _statement):
        return SimpleNamespace(all=lambda: PERSONAS)


@pytest.fixture(autouse=True)
def _real_models(monkeypatch):
    """The real ORM: other tests leave a stand-in for `db` behind."""
    for name in [name for name in sys.modules if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock)]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")


def _session(agent="creator", **metadata):
    return SimpleNamespace(agent_id=agent, metadata_json=metadata)


@pytest.mark.parametrize("focus, addon", [
    ("research", "Cite sources."), ("Creative", "Expand."), ("analysis", "Numbers first."),
    ("creator", None),  # its own name is no persona
    ("something", None),
])
def test_a_delegated_task_works_in_the_persona_it_names(focus, addon, monkeypatch):
    monkeypatch.setattr(focus_overlay, "resolve_focus_addon", lambda *_: pytest.fail("the standing persona was taken"))
    for held in ({"started_by_session": "s"}, {"parent_id": "agent_manager"}):
        assert asyncio.run(focus_overlay.session_addon(_Db(), _session(focus=focus, **held))) == addon


def test_any_other_session_keeps_the_persona_of_its_agent(monkeypatch):
    async def standing(_db, agent):
        return f"standing {agent}"

    monkeypatch.setattr(focus_overlay, "resolve_focus_addon", standing)
    for metadata in ({}, {"focus": "research"}, {"started_by_session": "s"}):
        assert asyncio.run(focus_overlay.session_addon(_Db(), _session("aria", **metadata))) == "standing aria"


def test_the_team_line_says_who_is_free_and_leaves_the_choice():
    from agents_sync import _parse_agents_md

    agents = {a["agent_id"]: a for a in _parse_agents_md((ROOT / "aria_mind/AGENTS.md").read_text(encoding="utf-8"))}
    told = team.text(agents, {"creative", "social", "journalist", "research", "data", "devsecops"}, {"creator": 2, "devops": 1})
    lines = {re.match(r"- (\S+) \((.*?)\)", line).group(1, 2) for line in told.splitlines() if line.startswith("- ")}
    assert lines == {("creator", "at work on 2 tasks"), ("analyst", "free"), ("devops", "at work on 1 task"), ("memory", "free")}
    assert "never a duty" in told and "focus: creative, social, journalist, research" in told and "publisher" not in told
    assert all(agents[name]["good_for"] for name, _ in lines) and len(told) < 1500
    assert team.text({"publisher": agents["publisher"]}, set(), {}) is None


def test_an_agent_that_hands_nothing_on_gets_no_team(monkeypatch):
    import agents_sync

    monkeypatch.setattr(agents_sync, "declared_agents", lambda: {"creator": {"skills": ["browser"]}})
    assert asyncio.run(team.context(None, _session("creator"))) == []
    assert asyncio.run(team.context(None, _session("aria"))) == []


@pytest.mark.parametrize("links, newest, reads", [
    ({1: 2, 2: 3, 3: None}, 3, 2),
    ({1: 2, 2: 1}, 2, 1),      # a circle
    ({1: 2}, 1, 1),            # the entry that follows is gone
])
def test_the_newest_round_is_found_and_a_broken_chain_ends(links, newest, reads):
    from aria_engine.orchestration import newest_round

    def key(number):
        return uuid.UUID(int=number)

    entries = {key(number): SimpleNamespace(id=key(number), work_state={"continued": str(key(after))} if after else {})
               for number, after in links.items()}
    read = []

    async def get(_model, wanted, **_):
        read.append(wanted)
        return entries.get(wanted)

    assert asyncio.run(newest_round(SimpleNamespace(get=get), entries[key(1)])).id == key(newest)
    assert len(read) == reads


def _who(monkeypatch, vectors):
    import who_can

    skills = [SimpleNamespace(name=f"aria-{name}", type="skill", properties={"directory": name, "description": name})
              for name in ("fact_check", "pytest_runner", "api_client")]
    answers = iter([
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [
            SimpleNamespace(focus_id=name, display_name=name, description="", expertise_keywords=words) for name, _, words in PERSONAS])),
        SimpleNamespace(all=lambda: [("aria", ["fact_check"]), ("creator", ["fact_check", "api_client"]), ("devops", ["pytest_runner", "api_client"])]),
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: skills)),
        SimpleNamespace(all=lambda: [("creator", "closed", "done", 3), ("creator", "closed", "cut", 1), ("devops", "claimed", None, 1)]),
        SimpleNamespace(all=lambda: [("fact_check", "Open  the page first.")]),
    ])

    async def execute(_statement):
        return next(answers)

    monkeypatch.setattr(who_can, "declared_agents", lambda: {
        "creator": {"display_name": "Creator", "delegate_focus": ["creative", "social", "research"], "good_for": "reading"},
        "devops": {"display_name": "DevOps", "delegate_focus": ["code"], "good_for": "running tests"},
        "publisher": {"display_name": "Publisher", "delegate_focus": ["social"], "isolated": True}})
    monkeypatch.setattr("aria_engine.embeddings.embed_text", vectors)
    who_can._vectors.clear()
    return asyncio.run(who_can.who_can(SimpleNamespace(execute=execute), "research a paper", 3))


def test_who_can_names_persona_agent_skills_record_and_lessons(monkeypatch):
    async def vectors(text, purpose="document"):
        near = purpose == "query" or text.startswith(("research", "fact_check"))
        return [1.0, 0.0] if near else [0.6, 0.8]

    found = _who(monkeypatch, vectors)
    first, second = found["agents"]
    assert (first["agent"], first["focus"], first["skills"]) == ("creator", "research", ["fact_check"])
    assert first["last_14_days"] == {"done": 3, "not_done": 1} and second["now"] == {"at_work": 1, "waiting": 0}
    assert found["matched_by"] == "meaning" and found["lessons"] == [{"skill": "fact_check", "lesson": "Open the page first."}]
    assert {row["skill"] for row in found["skills"]} == {"fact_check", "pytest_runner"}  # what all hold tells nothing
    assert found["skills"][0]["held_by"] == ["aria", "creator"]


def test_who_can_says_when_it_compared_words_only(monkeypatch):
    from aria_engine.embeddings import EmbeddingError

    async def down(*_args, **_kwargs):
        raise EmbeddingError("no model")

    found = _who(monkeypatch, down)
    assert found["matched_by"] == "words" and found["agents"][0]["focus"] == "research"
