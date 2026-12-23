"""What became of an idea: read from the rows that are there, said only of what exists. No database."""
import asyncio
import inspect
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
OLD_IDEA = {"session_id": "aaaaaaaa", "idea": {"id": 1, "text": "before ideas had an id"}}


def _run(coroutine):
    with ThreadPoolExecutor(1) as thread:
        return thread.submit(asyncio.run, coroutine).result()


@pytest.fixture
def router(monkeypatch, tmp_path):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    for name in ("routers.creative", "routers.activities", "routers.tickets", "routers.goals", "creative_ideas", "creative_tickets", "ticket_mirror", "tickets_migrate", "deps"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import routers.creative as module

    monkeypatch.setattr(module.artifacts, "_storage_root", lambda: tmp_path)
    monkeypatch.setattr(module, "verified_caller", AsyncMock(return_value=SimpleNamespace(agent="aria")))
    return module


class _Db:
    def __init__(self, rows=(), tickets=(), posts=()):
        self.rows, self.tickets, self.posts, self.added = list(rows), list(tickets), list(posts), []

    async def execute(self, statement):
        sql, answer = str(statement.compile(dialect=postgresql.dialect())), MagicMock()
        if "aria_data.tickets" in sql:
            answer.scalars.return_value.all.return_value = self.tickets
            answer.scalar_one_or_none.return_value = self.tickets[0] if self.tickets else None
        elif "social_posts" in sql:
            answer.scalars.return_value.first.return_value = self.posts[0] if self.posts else None
        elif "agent_state" in sql:
            answer.all.return_value = [("aria", ["brainstorm"])]
        elif "GROUP BY" in sql:
            answer.all.return_value = [("aria_brainstorm", NOW.date(), NOW), ("community", NOW.date(), NOW - timedelta(days=200))]
        elif "SELECT aria_data.activity_log.details" in sql:
            answer.scalars.return_value.all.return_value = [details for action, details, _ in self.rows if action == "brainstorm_idea_added"]
        else:
            answer.all.return_value = sorted(self.rows, key=lambda row: row[2], reverse=True)
        return answer

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        pass


def _ticket(state, private=False):
    return SimpleNamespace(ticket_id="goal-7", title="Do it", state=state, private=private)


def test_each_idea_is_counted_once_and_its_outcome_is_read_from_the_ticket(router):
    def said(number, became, hours, ref=None):
        return ("brainstorm_idea_followed", {"idea_id": f"aaaaaaaa-{number}", "became": became, "ref": ref}, NOW + timedelta(hours=hours))

    ideas = [("brainstorm_idea_added", {"session_id": "aaaaaaaa", "idea": {"id": number, "text": "t"}}, NOW) for number in (1, 2, 3, 4)]
    rows = [("brainstorm_session_started", {"session_id": "aaaaaaaa", "topic": "T"}, NOW), *ideas,
            said(1, "chosen", 1), said(1, "ticket", 2, "goal-7"), said(2, "chosen", 1), said(2, "dropped", 2), said(3, "chosen", 1)]
    for state, finished in (("running", 0), ("done", 1)):
        answer = _run(router.creative_ideas(SimpleNamespace(headers={}), days=0, db=_Db(rows, [_ticket(state)])))
        assert {name: answer[name] for name in ("brainstorms", "ideas", "chosen", "became", "finished", "dropped", "unsaid")} == {
            "brainstorms": 1, "ideas": 4, "chosen": 2, "became": 1, "finished": finished, "dropped": 1, "unsaid": 1}
    tools = {tool["skill"]: tool for tool in answer["tools"]}
    assert tools["brainstorm"]["agents"] == ["aria"] and tools["brainstorm"]["last_used"] == NOW.isoformat()
    assert tools["memeothy"] == {"skill": "memeothy", "days_used": 0, "last_used": None, "agents": []}


def test_a_private_ticket_is_not_named_to_a_reader_it_is_kept_from(router, monkeypatch):
    monkeypatch.setattr(router, "_private_kept_from", AsyncMock(return_value=True))
    rows = [("brainstorm_idea_added", OLD_IDEA, NOW), ("brainstorm_idea_followed", {"idea_id": "aaaaaaaa-1", "became": "ticket", "ref": "goal-7", "note": "n"}, NOW)]
    answer = _run(router.creative_ideas(SimpleNamespace(headers={}), days=0, db=_Db(rows, [_ticket("done", private=True)])))
    [outcome] = answer["items"][0]["ideas"][0]["outcomes"]
    assert (outcome["ref"], outcome["note"], outcome["href"], outcome["label"]) == (None, None, None, "private") and answer["finished"] == 0


def test_only_what_exists_can_be_said_of_an_idea_and_a_refusal_stores_nothing(router, tmp_path):
    (tmp_path / "research").mkdir()
    (tmp_path / "research/a.md").write_text("text")
    rows = [("brainstorm_idea_added", OLD_IDEA, NOW)]

    def say(became, ref="", idea="aaaaaaaa-1", **there):
        db = _Db(rows, **there)
        try:
            return _run(router.follow_idea(idea, router.IdeaOutcome(became=became, ref=ref), SimpleNamespace(headers={}), db)), db
        except HTTPException as refused:
            assert db.added == []
            return refused.status_code, db

    assert say("ticket", "goal-7", tickets=[_ticket("running")])[1].added[0].details == {
        "idea_id": "aaaaaaaa-1", "session_id": "aaaaaaaa", "became": "ticket", "ref": "goal-7", "note": None, "by": "aria", "ticket_id": "goal-7"}
    assert say("post", "p", posts=[SimpleNamespace(id="row-id")])[0]["ref"] == "row-id"
    assert say("file", "aria_memories/research/a.md")[0]["ref"] == "research/a.md"
    assert say("dropped", "ignored")[0]["ref"] is None
    assert [say("ticket", "goal-7")[0], say("ticket")[0], say("won")[0], say("chosen", idea="aaaaaaaa-9")[0], say("chosen", idea="x' or 1")[0],
            say("post", "p")[0], say("file", "../secret")[0], say("ticket", "goal-7", tickets=[_ticket("done", private=True)])[0]] == [
        404, 422, 422, 404, 404, 404, 404, 409]


@pytest.mark.parametrize("skill", ["brainstorm", "experiment", "fact_check", "community"])
def test_a_creative_tool_takes_every_argument_its_description_offers(skill):
    module = import_module(f"aria_skills.{skill}")
    [owner] = [value for value in vars(module).values() if inspect.isclass(value) and value.__module__ == module.__name__]
    for tool in json.loads((ROOT / f"aria_skills/{skill}/skill.json").read_text())["tools"]:
        assert set(tool["parameters"]["properties"]) <= set(inspect.signature(getattr(owner, tool["name"])).parameters), tool["name"]
        if tool["name"] == "apply_technique":
            assert set(tool["parameters"]["properties"]["technique"]["enum"]) == set(module.TECHNIQUES)


def test_the_tool_sends_what_became_of_an_idea_also_when_the_session_is_gone():
    from aria_skills.brainstorm import BrainstormSkill

    skill = BrainstormSkill()
    skill._api = SimpleNamespace(post=AsyncMock(return_value="stored"))
    assert _run(skill.follow_idea.__wrapped__(skill, idea_id="aaaaaaaa-1", became="ticket", ref="goal-7")) == "stored"
    skill._api.post.assert_awaited_once_with("/creative/ideas/aaaaaaaa-1/outcome", data={"became": "ticket", "ref": "goal-7", "note": ""})
