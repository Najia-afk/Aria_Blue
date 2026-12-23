"""One list: a ticket and its goal or proposal row change together, on the disposable PostgreSQL (scripts/test_real_postgres.sh)."""
import asyncio
import uuid
from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from tests.unit.test_chat_delegation_real_postgres import real_database  # noqa: F401
from tests.unit.test_memory_refresh_postgres import factory  # noqa: F401

ADMIN_KEY = "admin-key-of-the-test"
OPERATOR = {"X-Operator-Key": ADMIN_KEY}


@pytest.fixture
def lists(factory, monkeypatch):  # noqa: F811
    """The routes on the real tables. ``run`` gives a scenario the calls and the two rows of one piece of work."""
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    import auth
    import deps
    import tickets_migrate
    from db.models import Goal, ImprovementProposal, Ticket
    from routers import goals, proposals, ticket_analysis, ticket_queue, tickets

    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", ADMIN_KEY)

    async def caller(request):
        return deps.VerifiedCaller(operator=auth.is_operator_request(request), agent="aria", session=str(uuid.uuid4()))

    async def session():
        async with factory() as db:
            yield db

    monkeypatch.setattr(tickets, "verified_caller", caller)
    app = FastAPI()
    for module in (goals, proposals, ticket_queue, tickets, ticket_analysis):
        app.include_router(module.router)
    app.dependency_overrides[deps.get_db] = session

    class Lists:
        def __init__(self, http):
            self.http = http

        async def call(self, method, path, body=None, status=200, **headers):
            answer = await self.http.request(method, path, json=body, headers=headers.get("headers"))
            assert answer.status_code == status, answer.text
            return answer.json()

        async def both(self, key, old=Goal):
            async with factory() as db:
                named = Ticket.id == uuid.UUID(key) if len(key) == 36 else Ticket.ticket_id == key
                ticket = (await db.execute(select(Ticket).where(named))).scalar_one()
                return ticket, (await db.execute(select(old).where(old.id == ticket.id))).scalar_one_or_none()

        async def equal(self):
            same, lines = await tickets_migrate.compare(factory)
            assert same, "\n".join(lines)

        async def sql(self, statement):
            async with factory() as db:
                await db.execute(text(statement))
                await db.commit()

    def run(scenario):
        async def main():
            async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as http:
                await scenario(Lists(http))
        asyncio.run(main())

    return SimpleNamespace(run=run, proposal=ImprovementProposal, migrate=lambda: tickets_migrate.migrate(False, factory))


def test_a_change_on_either_side_is_the_same_change_on_the_other(lists):
    async def scenario(one):
        made = await one.call("POST", "/goals", {"title": "Read about tides", "description": "Why two a day?", "goal_id": "goal-tides"})
        moves = "/tickets/goal-tides/transitions"
        await one.call("POST", moves, {"to": "ready"})
        ticket, goal = await one.both(made["id"])
        assert (ticket.state, goal.status, goal.board_column) == ("ready", "active", "doing")

        # A run: running, then review. Both are the word the goal has, so the goal's own column stays.
        await one.call("PATCH", "/goals/goal-tides", {"board_column": "todo"})
        run = await one.call("POST", "/tickets/goal-tides/runs", {})
        await one.call("PATCH", f"/tickets/goal-tides/runs/{run['run']['id']}", {"outcome": "finished"})
        await one.call("PATCH", "/goals/goal-tides", {"status": "active", "board_column": "todo", "progress": 40})
        ticket, goal = await one.both("goal-tides")
        assert (ticket.state, goal.status, goal.board_column, int(ticket.progress)) == ("review", "active", "todo", 40)

        await one.call("POST", moves, {"to": "done"})
        ticket, goal = await one.both("goal-tides")
        assert (goal.status, goal.board_column, goal.completed_at) == ("completed", "done", ticket.completed_at)
        await one.equal()

        # The goal is opened again and paused; a change of the ticket leaves the word "paused" as it is.
        await one.call("PATCH", "/goals/goal-tides", {"status": "paused"})
        await one.call("PATCH", "/tickets/goal-tides", {"priority": 1, "title": "Read about the tides"})
        ticket, goal = await one.both("goal-tides")
        assert (ticket.state, ticket.block_kind, goal.status, goal.priority, goal.title) == (
            "blocked", "needs_operator", "paused", 1, "Read about the tides")
        await one.call("POST", moves, {"to": "triage"}, status=403)  # still the operator's to resume
        await one.call("POST", moves, {"to": "triage"}, headers=OPERATOR)
        _, goal = await one.both("goal-tides")
        assert (goal.status, goal.board_column) == ("pending", "todo")
        await one.equal()

    lists.run(scenario)


def test_a_new_ticket_is_a_goal_with_the_same_id_and_a_deleted_goal_keeps_its_ticket(lists):
    async def scenario(one):
        made = await one.call("POST", "/tickets", {"title": "Draw a moon", "kind": "document", "sprint": "4.1", "criteria": ["A picture is there"]})
        ticket, goal = await one.both(made["ticket_id"])
        assert (goal.id, goal.goal_id, goal.status, goal.board_column, goal.sprint) == (ticket.id, made["ticket_id"], "pending", "backlog", "4.1")
        assert goal.description == ticket.description == "Acceptance criteria:\n- [ ] A picture is there"
        assert (await one.call("GET", "/goals?status=pending"))["items"][0]["goal_id"] == made["ticket_id"]
        await one.equal()

        assert (await lists.migrate())[0]  # the copy command counts it once and leaves the ticket as it is
        assert (await one.both(made["ticket_id"]))[0].kind == "document"

        await one.call("DELETE", f"/goals/{made['ticket_id']}")
        ticket, goal = await one.both(made["ticket_id"])
        assert goal is None and ticket.state == "archived" and ticket.details["withdrawn"]["state"] == "triage"
        await one.equal()
        await one.call("PATCH", f"/tickets/{made['ticket_id']}", {"priority": 3})
        assert (await one.both(made["ticket_id"]))[1] is None  # a change of a withdrawn ticket brings no goal back
        await one.call("POST", f"/tickets/{made['ticket_id']}/transitions", {"to": "triage"})  # taking it up again does
        ticket, goal = await one.both(made["ticket_id"])
        assert goal.status == "pending" and "withdrawn" not in ticket.details
        await one.equal()

    lists.run(scenario)


def test_a_private_ticket_has_no_goal(lists):
    async def scenario(one):
        made = await one.call("POST", "/tickets", {"title": "A gift", "private": True, "criteria": ["It fits"]})
        path = f"/tickets/{made['ticket_id']}"
        await one.call("POST", f"{path}/transitions", {"to": "ready"})
        ticket, goal = await one.both(made["ticket_id"])
        assert goal is None and ticket.state == "ready" and ticket.description is None
        await one.call("PATCH", path, {"private": False})
        assert (await one.both(made["ticket_id"]))[1].status == "active"
        await one.call("PATCH", path, {"private": True})
        assert (await one.both(made["ticket_id"]))[1] is None
        await one.equal()

    lists.run(scenario)


def test_criteria_are_the_checklist_of_the_goal_and_a_tick_counts_on_both_sides(lists):
    async def scenario(one):
        await one.call("POST", "/goals", {"goal_id": "goal-poem", "title": "Write a poem", "description": (
            "Her words.\n\nAcceptance criteria:\n- [x] It has four lines\n\nStalled cycles: 1")})
        first = await one.call("POST", "/tickets/goal-poem/criteria", {"criterion": "It has  four lines"})
        second = await one.call("POST", "/tickets/goal-poem/criteria", {"criterion": "It rhymes"})
        ticket, goal = await one.both("goal-poem")
        expected = "Her words.\n\nAcceptance criteria:\n- [x] It has four lines\n- [ ] It rhymes\n\nStalled cycles: 1"
        assert goal.description == ticket.description == expected and (first["met_by_agent"], second["met_by_agent"]) == (True, False)

        await one.call("PATCH", "/goals/goal-poem", {"description": expected.replace("- [ ] It rhymes", "- [x] It rhymes")})
        held = (await one.call("GET", "/tickets/goal-poem"))["criteria"]
        assert [row["met_by_agent"] for row in held] == [True, True]

        for box in ("- [ ]", "- [x]"):  # the same through the ticket's own text
            await one.call("PATCH", "/tickets/goal-poem", {"description": expected.replace("- [ ] It rhymes", f"{box} It rhymes")})
            held = (await one.call("GET", "/tickets/goal-poem"))["criteria"]
            assert (held[1]["met_by_agent"], held[1]["met_by"]) == ((True, "aria") if box == "- [x]" else (False, None))

        await one.call("PATCH", f"/tickets/goal-poem/criteria/{second['id']}", {"criterion": "Lines 2 and 4 rhyme", "met_by_agent": False})
        _, goal = await one.both("goal-poem")
        assert goal.description == expected.replace("It rhymes", "Lines 2 and 4 rhyme")
        await one.equal()

    lists.run(scenario)


def test_a_proposal_is_decided_by_the_operator_and_carried_out_only_when_approved(lists):
    async def scenario(one):
        made = await one.call("POST", "/proposals", {"title": "Rename a job", "description": "It says more.", "risk_level": "low"})
        path = f"/tickets/{made['id']}"
        moves = f"{path}/transitions"
        await one.call("POST", moves, {"to": "ready"}, status=403)
        refused = await one.call("POST", moves, {"to": "done"}, status=409, headers=OPERATOR)
        assert "Only an approved proposal" in refused["detail"]
        await one.call("PATCH", path, {"title": "x" * 201}, status=422)
        ticket, proposal = await one.both(made["id"], lists.proposal)
        assert (ticket.state, ticket.title, proposal.status) == ("triage", "Rename a job", "proposed")

        await one.call("POST", moves, {"to": "ready", "reason": "yes"}, headers=OPERATOR)
        _, proposal = await one.both(made["id"], lists.proposal)
        assert (proposal.status, proposal.reviewed_by, proposal.decision_note, proposal.risk_level) == ("approved", "operator", "yes", "low")
        await one.call("POST", moves, {"to": "done", "reason": "renamed"})
        ticket, proposal = await one.both(made["id"], lists.proposal)
        assert (proposal.status, proposal.outcome_by, proposal.outcome_note, proposal.decision_note) == ("implemented", "aria", "renamed", "yes")
        assert proposal.outcome_at == datetime.fromisoformat(ticket.details["outcome_at"])
        await one.equal()

    lists.run(scenario)


def test_a_goal_row_that_cannot_be_written_undoes_the_change_of_the_ticket(lists):
    async def scenario(one):
        await one.call("POST", "/goals", {"goal_id": "goal-x", "title": "Count birds"})
        await one.sql("ALTER TABLE aria_data.goals ADD CONSTRAINT no_done CHECK (status <> 'completed')")
        answer = await one.http.post("/tickets/goal-x/transitions", json={"to": "done"})
        assert answer.status_code == 500
        ticket, goal = await one.both("goal-x")
        assert (ticket.state, ticket.status, ticket.met_by_agent, goal.status) == ("triage", "pending", False, "pending")
        assert [event["event"] for event in (await one.call("GET", "/tickets/goal-x/events"))["events"]] == ["created"]

    lists.run(scenario)


def test_two_writers_of_one_piece_of_work_wait_for_each_other(lists):
    async def scenario(one):
        await one.call("POST", "/goals", {"goal_id": "goal-y", "title": "Listen to rain"})
        for turn in range(1, 6):
            await asyncio.gather(
                one.call("PATCH", "/goals/goal-y", {"progress": turn}),
                one.call("PATCH", "/tickets/goal-y", {"rank": turn}),
                one.call("PATCH", "/goals/goal-y", {"position": turn}))
            ticket, goal = await one.both("goal-y")
            assert (int(goal.progress), goal.position, ticket.rank) == (turn, turn, turn)
        await one.equal()

    lists.run(scenario)


def test_the_analysis_reaches_a_goal_and_the_daily_list_holds_only_work_nobody_has_begun(lists):
    async def scenario(one):
        body = {"must": ["Three are named"], "risks": [{"risk": "One view only", "likelihood": "medium", "impact": "low"}], "value": "low"}
        for goal_id, priority in (("goal-old", 2), ("goal-new", 2), ("goal-urgent", 1), ("goal-begun", 1), ("goal-half", 1), ("goal-shut", 1)):
            await one.call("POST", "/goals", {"goal_id": goal_id, "title": f"Read {goal_id}", "description": "Read about tides.", "priority": priority})
        await one.call("PATCH", "/goals/goal-begun", {"status": "active"})
        await one.call("PATCH", "/goals/goal-half", {"progress": 20})
        await one.call("PATCH", "/goals/goal-shut", {"status": "completed"})
        parent = (await one.both("goal-begun"))[0]
        await one.call("POST", "/tickets", {"title": "A part that says when it is done", "parent_id": str(parent.id), "criteria": ["x"]})
        await one.call("POST", "/tickets", {"title": "A proposal", "kind": "proposal"})

        async def to_analyse():
            answer = await one.call("GET", "/tickets?short=true&analysis_missing=true&sort=oldest&limit=3")
            assert answer["by_state"] == ({"triage": answer["total"]} if answer["total"] else {})
            return [row["ticket_id"] for row in answer["tickets"]]

        assert await to_analyse() == ["goal-urgent", "goal-old", "goal-new"]
        await one.call("POST", "/tickets/goal-urgent/analysis", body)
        ticket, goal = await one.both("goal-urgent")
        assert goal.description == "Read about tides.\n\nAcceptance criteria:\n- [ ] Three are named" and goal.status == "pending"
        assert (ticket.details["analysis"]["risks"][0]["risk"], ticket.priority, ticket.state) == ("One view only", 1, "triage")
        await one.call("POST", "/tickets/goal-old/analysis", {"not_needed": "One page to read."})
        assert await to_analyse() == ["goal-new"]
        # New words for the same work, then other work under the same id.
        await one.call("PATCH", "/goals/goal-urgent", {"description": goal.description.replace("[ ]", "[x]") + "\nStalled cycles: 1"})
        assert await to_analyse() == ["goal-new"]
        await one.call("PATCH", "/goals/goal-urgent", {"description": "Build a page that draws the moon for any date."})
        assert await to_analyse() == ["goal-urgent", "goal-new"]
        await one.equal()

    lists.run(scenario)


LARGE = {"must": ["The list is used for a week"], "risks": [{"risk": "Sites refuse", "likelihood": "high", "impact": "low"},
                                                             {"risk": "It bores", "likelihood": "low", "impact": "low"}],
         "steps": [{"title": "List the sources", "criteria": ["Ten are named"]},
                   {"title": "Read one page of each", "criteria": ["Each has a sentence"], "waits_for": [1]},
                   {"title": "Write the short list", "criteria": ["It has five"], "waits_for": [2]}]}


def test_a_large_goal_is_split_once_and_followed_from_its_steps_and_she_decides_at_the_end(lists):
    async def scenario(one):
        await one.call("POST", "/goals", {"goal_id": "goal-big", "title": "Better sources", "priority": 1, "sprint": "4.1"})
        await one.call("POST", "/goals", {"goal_id": "goal-small", "title": "Answer a letter", "priority": 2})

        async def to_do():
            return [row["title"] for row in (await one.call("GET", "/tickets?short=true&to_do=true"))["tickets"]]

        assert await to_do() == ["Better sources", "Answer a letter"]
        made = await one.call("POST", "/tickets/goal-big/analysis", LARGE)
        assert made["steps"]["text"] == "0 of 3 steps done" and made["steps"]["next"]["title"] == "List the sources"
        again = await one.call("POST", "/tickets/goal-big/analysis", {**LARGE, "steps": [{**LARGE["steps"][0], "title": "list the  SOURCES"}]})
        assert again["steps"]["total"] == 3  # the same step in other letters is no second one
        whole, _ = await one.both("goal-big")
        rows = (await one.call("GET", "/tickets?parent_id=goal-big"))["tickets"]
        assert [(row["title"], row["rank"], row["priority"], row["sprint"], row["parent_id"]) for row in rows] == [
            (step["title"], at, 1, "4.1", str(whole.id)) for at, step in enumerate(LARGE["steps"], 1)]
        first, second, third = (row["ticket_id"] for row in rows)
        assert (await one.both(first))[1].description == "Acceptance criteria:\n- [ ] Ten are named"  # a goal of its own
        assert await to_do() == ["List the sources", "Answer a letter"]  # the next step stands for the whole; the others wait
        await one.equal()

        # It is a suggestion: the whole itself can be worked on, and the answer names its next step.
        run = await one.call("POST", "/tickets/goal-big/runs", {})
        await one.call("PATCH", f"/tickets/goal-big/runs/{run['run']['id']}", {"outcome": "released"})

        # A step closed through the goal routes, as the work cycle does; a typed progress of the whole does not count.
        await one.call("PATCH", f"/goals/{first}", {"status": "completed"})
        whole, goal = await one.both("goal-big")
        assert (float(whole.progress), float(goal.progress), whole.state) == (33.33, 33.33, "ready")
        await one.call("PATCH", "/goals/goal-big", {"progress": 90})
        assert float((await one.both("goal-big"))[1].progress) == 33.33
        told = await one.call("PATCH", "/tickets/goal-big", {"progress": 90})
        assert "counted from them" in told["note"] and float(told["progress"]) == 33.33
        assert await to_do() == ["Read one page of each", "Answer a letter"]

        # Dropping a step is hers: without a reason it is stored all the same, and the answer asks for one.
        dropped = await one.call("POST", f"/tickets/{third}/transitions", {"to": "rejected"})
        assert dropped["state"] == "rejected" and "say why in `reason`" in dropped["note"]
        assert dropped["step_of"]["steps"]["text"] == "1 of 2 steps done"
        last = await one.call("POST", f"/tickets/{second}/transitions", {"to": "done"})
        assert "note" not in last and last["step_of"]["state"] == "review" and "Check the criteria" in last["step_of"]["steps"]["hint"]
        whole, goal = await one.both("goal-big")
        assert (whole.state, goal.status, float(goal.progress), whole.met_by_agent) == ("review", "active", 100.0, False)
        assert "goal-big" not in [row["ticket_id"] for row in (await one.call("GET", "/tickets?short=true&analysis_missing=true"))["tickets"]]

        # What was learned, then her close. A step added later goes on from there.
        held = await one.call("POST", "/tickets/goal-big/analysis", {"learned": "Most sites refuse robots.", "risks_came_true": [1]})
        assert [risk["came_true"] for risk in held["analysis"]["risks"]] == [True, False] and "hint" not in held["steps"]
        await one.call("POST", "/tickets/goal-big/analysis", {"risks_came_true": [3]}, status=422)
        more = await one.call("POST", "/tickets/goal-big/analysis", {"steps": [{"title": "Tell the owner", "criteria": ["It is sent"]}], "reason": "He asked."})
        assert more["steps"]["text"] == "2 of 3 steps done" and (await one.both("goal-big"))[0].state == "review"
        shut = await one.call("POST", "/tickets/goal-big/transitions", {"to": "done", "reason": "Sent by word of mouth."})
        assert shut["state"] == "done" and "note" not in shut
        await one.equal()

    lists.run(scenario)


def test_a_step_has_no_steps_a_call_makes_five_at_most_and_the_page_reads_who_did_what(lists):
    async def scenario(one):
        await one.call("POST", "/goals", {"goal_id": "goal-big", "title": "Better sources"})
        step = lambda at: {"title": f"Step {at}", "criteria": ["Done"]}
        refused = await one.call("POST", "/tickets/goal-big/analysis", {"steps": [step(at) for at in range(6)]}, status=422)
        assert "steps holds 6 entries; the most is 5" in refused["detail"]
        await one.call("POST", "/tickets/goal-big/analysis", {"steps": [{**step(1), "waits_for": [1]}]}, status=422)
        await one.call("POST", "/tickets/goal-big/analysis", {"steps": [{"title": "No criteria", "criteria": []}]}, status=422)
        await one.call("POST", "/tickets/goal-big/analysis", {"steps": [step(at) for at in range(1, 6)]})
        refused = await one.call("POST", "/tickets/goal-big/analysis", {"steps": [step(6)]}, status=422)
        assert "tickets__create_ticket" in refused["detail"]
        answer = await one.call("GET", "/tickets/goal-big/steps")
        first = answer["steps"][0]
        deeper = await one.call("POST", f"/tickets/{first['ticket_id']}/analysis", {"steps": [step(1)]}, status=422)
        assert "one level deep" in deeper["detail"]

        run = await one.call("POST", f"/tickets/{first['ticket_id']}/runs", {})
        shown = (await one.call("GET", "/tickets/goal-big/steps"))["steps"][0]
        assert (shown["state"], shown["worked_on_by"], shown["criteria"], shown["criteria_met"]) == ("running", "aria", 1, 0)
        criterion = (await one.call("GET", f"/tickets/{first['ticket_id']}"))["criteria"][0]
        await one.call("PATCH", f"/tickets/{first['ticket_id']}/criteria/{criterion['id']}", {"met_by_agent": True})
        await one.call("PATCH", f"/tickets/{first['ticket_id']}/runs/{run['run']['id']}", {"outcome": "finished", "note": "All read."})
        shown = (await one.call("GET", "/tickets/goal-big/steps"))["steps"][0]
        assert (shown["worked_on_by"], shown["criteria_met"], shown["last_run"]["outcome"], shown["last_run"]["note"]) == (None, 1, "finished", "All read.")
        assert float((await one.both(first["ticket_id"]))[1].progress) == 100.0  # a small one: counted from its criteria
        await one.equal()

    lists.run(scenario)
