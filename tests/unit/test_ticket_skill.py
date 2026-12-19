"""S-225: the ticket skill beside the goal, sprint and hourly tools, the board, and a retired name's answer."""
import json
import re
import sys
from pathlib import Path
from unittest.mock import AsyncMock, call

import pytest

ROOT = Path(__file__).resolve().parents[2]
for _p in (ROOT / "src" / "api", ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from aria_engine.tool_registry import ToolRegistry
from aria_skills.base import SkillConfig, SkillResult
from aria_skills.tickets import TicketsSkill
from tests.unit.test_tickets_core import _Db, _ticket, api  # noqa: F401  the stand-ins of the ticket routes

SKILL = ROOT / "aria_skills" / "tickets"
MANIFEST = json.loads((SKILL / "skill.json").read_text(encoding="utf-8"))
DECLARED = {tool["name"]: tool["parameters"] for tool in MANIFEST["tools"]}
CALL = re.compile(r"\btickets__([a-z_]+)\((\{.*?\})\)")


def _registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.discover_from_manifests(ROOT / "aria_skills")
    return registry


def _skill(answer=None):
    skill, recorder = TicketsSkill(SkillConfig(name="tickets")), AsyncMock()
    answer = SkillResult.ok({"ticket_id": "goal-1", "id": "x"}) if answer is None else answer  # a failure is falsy
    for verb in ("get", "post", "patch"):
        getattr(recorder, verb).return_value = answer
    skill._api = recorder
    return skill, recorder


# ── The mapping (B-38) ───────────────────────────────────────────────────────

def test_every_goal_and_sprint_tool_she_has_is_mapped_to_ticket_tools_and_none_is_retired():
    tools = _registry()._tools
    hers = {
        name for name, tool in tools.items()
        if tool.skill_name in ("goals", "sprint_manager")
        or (tool.skill_name == "api_client" and re.search(r"goal|sprint", tool.function_name)
            and "hourly" not in tool.function_name)
    }

    assert len(hers) == 20 and set(MANIFEST["replaces"]) == hers  # each is still registered: nothing is retired
    for old, named in MANIFEST["replaces"].items():
        assert named and set(named) <= set(DECLARED), old
        assert all(f"tickets__{tool}" in tools for tool in named), old


def test_the_table_of_the_skill_guide_is_the_table_of_the_manifest_and_its_calls_can_be_made():
    rows = re.findall(r"^\| `([a-z_]+__[a-z_]+)` \| (.+?) \| (.+) \|$", (SKILL / "SKILL.md").read_text(encoding="utf-8"), re.M)

    assert {old: re.findall(r"`tickets__([a-z_]+)`", named) for old, named, _ in rows} == MANIFEST["replaces"]
    for old, _, shown in rows:
        calls = CALL.findall(shown)
        assert [tool for tool, _ in calls] == MANIFEST["replaces"][old], old
        for tool, arguments in calls:
            assert set(DECLARED[tool].get("required", [])) <= set(json.loads(arguments)) <= set(DECLARED[tool]["properties"]), old


# ── Thin calls: one request, with the body the route takes ──────────────────

WRITES = {"/tickets": "CreateTicket", "/tickets/goal-1": "UpdateTicket", "/tickets/goal-1/transitions": "MoveTicket",
          "/tickets/goal-1/criteria": "CreateCriterion", "/tickets/goal-1/criteria/c-1": "UpdateCriterion",
          "/tickets/goal-1/checks": "AskCheck", "/tickets/sprints": "CreateSprint"}


@pytest.mark.asyncio
@pytest.mark.parametrize("method, arguments, sent", [
    ("list_tickets", {"status": "active", "limit": 5}, call.get("/tickets", params={"status": "active", "limit": 5})),
    ("list_tickets", {"state": "ready", "parent_id": "p-1"}, call.get("/tickets", params={"state": "ready", "parent_id": "p-1"})),
    ("get_ticket", {"ticket_id": "goal-1"}, call.get("/tickets/goal-1", params=None)),
    ("board", {"sprint": "sprint-9"}, call.get("/tickets/board", params={"sprint": "sprint-9"})),
    ("board", {}, call.get("/tickets/board", params=None)),
    ("waiting_for_operator", {}, call.get("/tickets/triage", params=None)),
    ("create_ticket", {"title": "Write the note", "parent_id": "p-1", "criteria": ["The note is there"], "priority": 1},
     call.post("/tickets", data={"title": "Write the note", "priority": 1, "parent_id": "p-1", "criteria": ["The note is there"]})),
    ("update_ticket", {"ticket_id": "goal-1", "progress": 60, "met_by_agent": False},
     call.patch("/tickets/goal-1", data={"progress": 60, "met_by_agent": False})),
    ("move_ticket", {"ticket_id": "goal-1", "to": "blocked", "block_kind": "depends_on", "reason": "waits"},
     call.post("/tickets/goal-1/transitions", data={"to": "blocked", "reason": "waits", "block_kind": "depends_on"})),
    ("set_criterion", {"ticket_id": "goal-1", "criterion": "The note is there"},
     call.post("/tickets/goal-1/criteria", data={"criterion": "The note is there"})),
    ("set_criterion", {"ticket_id": "goal-1", "criterion_id": "c-1", "met": True},
     call.patch("/tickets/goal-1/criteria/c-1", data={"met_by_agent": True})),
    ("ask_check", {"ticket_id": "goal-1", "check": "artifact_exists", "params": {"path": "aria_memories/notes/n.md"}},
     call.post("/tickets/goal-1/checks", data={"check": "artifact_exists", "params": {"path": "aria_memories/notes/n.md"}})),
    ("create_sprint", {"name": "sprint-9", "starts_on": "2026-12-21", "capacity": 8},
     call.post("/tickets/sprints", data={"name": "sprint-9", "starts_on": "2026-12-21", "capacity": 8})),
])
async def test_a_tool_is_one_request_with_the_fields_that_were_given(api, method, arguments, sent):
    import schemas.requests as requests

    skill, recorder = _skill()

    result = await getattr(skill, method)(**arguments)

    assert result.success and result.data == {"ticket_id": "goal-1", "id": "x"}
    assert recorder.mock_calls == [sent]
    assert set(arguments) <= set(DECLARED[method]["properties"])
    path, body = sent.args[0], sent.kwargs.get("data")
    if body is not None:  # the route's own request model takes the body as it is
        getattr(requests, WRITES[path])(**body)


@pytest.mark.asyncio
async def test_a_write_the_api_refused_is_a_failure_that_says_so_and_a_call_without_a_field_is_not_sent():
    skill, recorder = _skill(SkillResult.fail("POST /tickets/goal-1/transitions failed: the API answered HTTP 409: No move"))

    refused = await skill.move_ticket(ticket_id="goal-1", to="done")
    empty = await skill.update_ticket(ticket_id="goal-1")
    no_text = await skill.set_criterion(ticket_id="goal-1")

    assert not refused.success and refused.error.startswith("The move of ticket goal-1 to 'done' was NOT stored: ")
    assert "HTTP 409: No move" in refused.error
    assert len(recorder.mock_calls) == 1  # the two calls that name nothing reach no route
    assert not empty.success and 'tickets__move_ticket({"ticket_id": "goal-1", "to": "<state>"})' in empty.error
    assert not no_text.success and "was not run and nothing was written" in no_text.error


@pytest.mark.asyncio
async def test_a_batch_writes_every_ticket_and_fails_when_one_was_not_changed():
    skill, recorder = _skill()
    ordered = await skill.order_tickets(ticket_ids=["a", "b"])
    assert ordered.success and recorder.mock_calls == [
        call.patch("/tickets/a", data={"rank": 1}), call.patch("/tickets/b", data={"rank": 2})]

    skill, recorder = _skill()
    recorder.patch.side_effect = [SkillResult.ok({}), SkillResult.fail("PATCH /tickets/nope failed: HTTP 404: Ticket not found")]
    planned = await skill.plan_sprint(sprint="sprint-9", ticket_ids=["a", "nope"])

    assert recorder.mock_calls == [call.patch("/tickets/a", data={"sprint": "sprint-9"}),
                                   call.patch("/tickets/nope", data={"sprint": "sprint-9"})]
    assert not planned.success and "for 1 of 2 tickets (nope) was NOT stored" in planned.error
    assert planned.data["sprint"] == "sprint-9"
    assert [row["success"] for row in planned.data["changed"]] == [True, False]


# ── Who holds the skill ──────────────────────────────────────────────────────

def test_the_skill_joins_the_agents_that_hold_the_goal_tools_and_takes_no_skill_from_anyone():
    from agents_sync import _parse_agents_md

    agents = [
        {"agent_id": a["agent_id"], "focus_type": a["focus_type"], "skills": a["skills"], "isolated": a["isolated"]}
        for a in _parse_agents_md((ROOT / "aria_mind" / "AGENTS.md").read_text(encoding="utf-8"))
    ]
    now, before = _registry(), _registry()
    del before._manifests["tickets"]
    held, held_before = now.build_agent_skill_map(agents), before.build_agent_skill_map(agents)

    for agent in agents:
        name = agent["agent_id"]
        assert set(held[name]) - {"tickets"} == set(held_before[name]), name
        assert ("tickets" in held[name]) == ("goals" in held[name]), name
        if agent["isolated"]:
            assert "tickets" not in held[name]
    assert any("tickets" in skills for skills in held.values())
    assert not all("tickets" in skills for skills in held.values())  # in no set that every agent carries


# ── Z-39: a name retired later ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_name_that_is_retired_later_answers_with_its_replacement():
    registry = _registry()
    known = await registry.execute("c0", "invented_tool", {})
    del registry._tools["goals__update_goal"]  # what a later retirement does

    retired = await registry.execute("c1", "goals__update_goal", {"goal_id": "goal-1", "progress": 60})

    answer = json.loads(retired.content)
    assert not retired.success and retired.error_type == "UnknownToolError"
    assert answer["replaced_by"] == ["tickets__update_ticket", "tickets__move_ticket"]
    assert answer["instruction"].startswith("goals__update_goal was retired. Call tickets__update_ticket or ")
    assert "replaced_by" not in json.loads(known.content)


# ── The board ────────────────────────────────────────────────────────────────

def test_the_board_counts_every_state_and_shows_the_first_tickets_of_open_and_finished_ones(api, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    monkeypatch.delitem(sys.modules, "routers.ticket_reads", raising=False)
    import routers.ticket_reads as reads

    def tickets(sql):
        return [("ready", 2), ("done", 1), ("archived", 4)] if "GROUP BY" in sql else [_ticket(api, sprint="sprint-9")]

    db = _Db(tickets=tickets, sprints=[api.models.Sprint(name="sprint-8")])

    async def session():
        yield db

    app = FastAPI()
    app.include_router(reads.router)
    app.include_router(api.routes.router)  # after it, as in main.py: "board" is no ticket id
    app.dependency_overrides[api.routes.get_db] = session

    board = TestClient(app).get("/tickets/board", params={"sprint": "sprint-9"}).json()

    known = api.catalog.load_catalog()
    assert board["by_state"] == {**dict.fromkeys(known["states"], 0), "ready": 2, "done": 1, "archived": 4}
    assert (board["total"], board["open"], board["met"], board["met_pct"]) == (7, 2, 1, 33.3)
    assert list(board["tickets"]) == ["ready", "done"]  # a state without tickets, and one that is neither open nor finished, lists none
    assert list(board["tickets"]["ready"][0]) == known["board"]["fields"]
    assert board["rows_per_state"] == known["limits"]["board_rows"]
    assert board["sprint_stored"] is False and [row["name"] for row in board["sprints"]] == ["sprint-8"]
    assert all("tickets.sprint = " in sql for sql in db.sql if "FROM aria_data.tickets" in sql)
    assert db.commits == 0 and db.added == []
    main = (ROOT / "src" / "api" / "main.py").read_text(encoding="utf-8")
    assert main.index("app.include_router(ticket_reads_router") < main.index("app.include_router(tickets_router")
