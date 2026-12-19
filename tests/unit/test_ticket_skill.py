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
          "/tickets/goal-1/checks": "AskCheck", "/tickets/sprints": "CreateSprint",
          "/tickets/goal-1/queue": "QueueTicket",
          "/tickets/goal-1/schedule": "ScheduleTicket", "/tickets/schedules/s-1/end": "_TicketBody"}


@pytest.mark.asyncio
@pytest.mark.parametrize("method, arguments, sent", [
    ("list_tickets", {"status": "active", "limit": 5}, call.get("/tickets", params={"status": "active", "limit": 5})),
    ("list_tickets", {"state": "ready", "parent_id": "p-1"}, call.get("/tickets", params={"state": "ready", "parent_id": "p-1"})),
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
    # S-226: the executor's queue and the event log
    ("queue_ticket", {"ticket_id": "goal-1", "focus": "research", "move_to": "done", "paths": ["aria_memories/notes/n.md"]},
     call.post("/tickets/goal-1/queue", data={"focus": "research", "move_to": "done", "paths": ["aria_memories/notes/n.md"]})),
    ("queued_tickets", {"ticket_id": "goal-1"}, call.get("/tickets/queue", params={"ticket_id": "goal-1"})),
    ("ticket_events", {"ticket_id": "goal-1", "newest_first": True},
     call.get("/tickets/goal-1/events", params={"newest_first": True})),
    # S-272: her own schedule
    ("schedule_ticket", {"ticket_id": "goal-1", "every": "week", "weekday": "mon", "at": "06:00", "focus": "data"},
     call.post("/tickets/goal-1/schedule", data={"every": "week", "at": "06:00", "weekday": "mon", "focus": "data"})),
    ("scheduled_tickets", {"state": "ended"}, call.get("/tickets/schedules", params={"state": "ended"})),
    ("end_schedule", {"schedule_id": "s-1"}, call.post("/tickets/schedules/s-1/end", data={})),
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


# ── S-227: what a ticket cost ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_ticket_is_read_with_what_it_cost_and_is_still_read_when_the_cost_is_not():
    total = {"provider_requests": 7, "input_tokens": 1200, "output_tokens": 300, "runs": 2, "runs_linked": 2}
    skill, recorder = _skill()
    recorder.get.side_effect = [SkillResult.ok({"ticket_id": "goal-1"}), SkillResult.ok({"total": total, "runs": [{}, {}]})]

    read = await skill.get_ticket(ticket_id="goal-1")

    assert recorder.mock_calls == [call.get("/tickets/goal-1", params=None), call.get("/tickets/goal-1/cost", params=None)]
    assert read.success and read.data == {"ticket_id": "goal-1", "cost": total}

    skill, recorder = _skill()
    recorder.get.side_effect = [SkillResult.ok({"ticket_id": "goal-1"}), SkillResult.fail("GET /tickets/goal-1/cost failed: HTTP 500")]
    kept = await skill.get_ticket(ticket_id="goal-1")
    assert kept.success and kept.data["ticket_id"] == "goal-1" and "HTTP 500" in kept.data["cost"]["not_read"]

    skill, recorder = _skill(SkillResult.fail("GET /tickets/nope failed: HTTP 404"))
    assert not (await skill.get_ticket(ticket_id="nope")).success and len(recorder.mock_calls) == 1


def _reads_client(api, monkeypatch, db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    monkeypatch.delitem(sys.modules, "routers.ticket_reads", raising=False)
    import routers.ticket_reads as reads

    async def session():
        yield db

    app = FastAPI()
    app.include_router(reads.router)
    app.include_router(api.routes.router)
    app.dependency_overrides[api.routes.get_db] = session
    return TestClient(app)


def test_the_cost_of_a_ticket_is_counted_from_the_usage_rows_of_its_runs(api, monkeypatch):
    import uuid
    from datetime import datetime, timezone

    from aria_engine.telemetry import PROVIDER_REQUEST_KINDS

    ticket, at = _ticket(api), datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)
    session, engine_run = uuid.uuid4(), uuid.uuid4()
    linked = api.models.TicketRun(id=uuid.uuid4(), ticket_id=ticket.id, session_id=session, engine_run_id=engine_run,
                                  started_at=at, ended_at=at, outcome="finished")
    loose = api.models.TicketRun(id=uuid.uuid4(), ticket_id=ticket.id, started_at=at)

    def joined(sql):
        return [(linked.id, 7, 9, 1200, 300, 0.0125)] if "model_usage" in sql else [(linked.id, 1)]

    db = _Db(tickets=[ticket], ticket_runs=[linked, loose], ticket_runs_joined=joined)

    cost = _reads_client(api, monkeypatch, db).get("/tickets/goal-1/cost").json()

    assert cost["ticket_id"] == "goal-1" and cost["total"] == {
        "provider_requests": 7, "usage_rows": 9, "input_tokens": 1200, "output_tokens": 300, "cost_usd": 0.0125,
        "runs": 2, "runs_linked": 1, "runs_shared": 1}
    first, second = cost["runs"]
    assert (first["linked"], first["shared_with"], first["provider_requests"], first["engine_run_id"]) == (True, 1, 7, str(engine_run))
    assert (second["linked"], second["shared_with"], second["provider_requests"], second["input_tokens"]) == (False, 0, 0, 0)
    assert "not linked" in cost["note"] and db.commits == 0 and db.added == []
    # The link: a usage row inside the run's time, of its session, of its engine run or of a run that one started.
    usage = " ".join(next(sql for sql in db.sql if "JOIN aria_data.model_usage" in sql).split())
    assert "model_usage.created_at >= aria_data.ticket_runs.started_at" in usage
    assert "model_usage.created_at <= coalesce(aria_data.ticket_runs.ended_at, now())" in usage
    assert "model_usage.session_id = aria_data.ticket_runs.session_id OR aria_data.model_usage.run_id = aria_data.ticket_runs.engine_run_id" in usage
    assert "runs.parent_run_id = aria_data.ticket_runs.engine_run_id" in usage
    assert "FILTER (WHERE aria_data.model_usage.call_kind IN" in usage and PROVIDER_REQUEST_KINDS


def test_a_run_opened_on_a_ticket_names_the_open_engine_run_of_its_session(api):
    import uuid

    from tests.unit.test_tickets_core import _client

    engine_run = uuid.uuid4()
    db = _Db(tickets=[_ticket(api)], runs=[engine_run])

    answer = _client(api, db).post("/tickets/goal-1/runs", json={})

    assert answer.status_code == 200, answer.text
    opened = next(row for row in db.added if isinstance(row, api.models.TicketRun))
    assert opened.engine_run_id == engine_run and str(opened.session_id) == api.session
    assert "aria_engine.runs.ended_at IS NULL" in " ".join(sql for sql in db.sql if "FROM aria_engine.runs" in sql)
