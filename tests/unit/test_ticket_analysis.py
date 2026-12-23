"""The analysis of a ticket: what is stored, what is refused and in which words, who is offered one, and lists that stay short."""
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aria_engine.tickets import analysis
from tests.unit.test_ticket_skill import DECLARED
from tests.unit.test_tickets_core import _client, _Db, _ticket, api  # noqa: F401  the stand-ins of the ticket routes

RISK = {"risk": "The source is one-sided", "likelihood": "medium", "impact": "low", "response": "Read a second one"}
SMALL = {"must": ["Three sources are named", "Each has one sentence"], "risks": [RISK], "opportunities": ["A list to start from next time"],
         "references": [{"title": "Tides", "url": "https://example.org/tides?a=1", "why": "The basics"}], "value": "medium", "effort": "low"}


@pytest.fixture
def http(api, monkeypatch):  # noqa: F811
    import sys
    monkeypatch.delitem(sys.modules, "routers.ticket_analysis", raising=False)
    import routers.ticket_analysis as routes

    def client(db):
        async def session():
            yield db
        app = FastAPI()
        app.include_router(api.routes.router)
        app.include_router(routes.router)
        app.dependency_overrides[routes.get_db] = session
        return TestClient(app)
    return client


# ── What is stored ───────────────────────────────────────────────────────────

def test_a_small_analysis_is_stored_once_with_who_and_when_and_its_must_items_are_criteria(api, http):  # noqa: F811
    ticket = _ticket(api, description="Look at the tides.", priority=2)
    there = api.models.TicketCriterion(id=uuid.uuid4(), ticket_id=ticket.id, position=0, criterion="three sources  are named", met_by_agent=True)
    db = _Db(tickets=[ticket], ticket_criteria=[there])

    answer = http(db).post("/tickets/goal-1/analysis", json=SMALL)

    assert answer.status_code == 200, answer.text
    held = ticket.details["analysis"]
    assert held == {**{name: SMALL[name] for name in SMALL if name != "must"}, "written_by": "aria", "written_at": held["written_at"]}
    added = [row for row in db.added if isinstance(row, api.models.TicketCriterion)]
    assert [(row.criterion, row.position, row.met_by_agent) for row in added] == [("Each has one sentence", 1, False)]
    assert (ticket.state, ticket.priority, ticket.title, there.criterion) == ("ready", 2, "Write the note", "three sources  are named")
    event = next(row for row in db.added if isinstance(row, api.models.TicketEvent))
    assert (event.event, event.details) == ("analysed", {"sections": sorted(SMALL), "criteria_added": 1})


def test_a_section_that_is_sent_replaces_the_one_held_and_the_whole_can_be_taken_away_or_called_not_needed(api, http):  # noqa: F811
    ticket = _ticket(api, details={"register": {"match": "exact"}, "analysis": {**SMALL, "outdated": True}})
    client = http(_Db(tickets=[ticket]))
    post = lambda **body: client.post("/tickets/goal-1/analysis", json=body)

    held = post(opportunities=[], effort="unknown").json()["analysis"]
    assert "opportunities" not in held and held["effort"] == "unknown" and held["risks"] == [RISK] and "outdated" not in held
    assert post(not_needed="One line of work.").json()["analysis"]["not_needed"] == "One line of work."
    assert set(ticket.details["analysis"]) == {"not_needed", "written_by", "written_at"}
    assert post(value="high").json()["analysis"].keys() == {"value", "written_by", "written_at"}
    assert post(remove=True).json()["analysis"] is None and ticket.details == {"register": {"match": "exact"}}
    assert post(remove=True).status_code == 404


@pytest.mark.parametrize("body, said", [
    ({}, "names no section"),
    ({"risks": [{"risk": "x", "likelihood": "often", "impact": "low"}]}, "risks[1].likelihood is one of: low, medium, high, unknown."),
    ({"risks": [{"risk": "x", "likelihood": "low"}]}, "risks[1] lacks impact."),
    ({"risks": ["it rains"]}, "risks[1] has the fields: impact, likelihood, response, risk."),
    ({"risks": [RISK] * 9}, "risks holds 9 entries; the most is 8."),
    ({"should": "a text"}, "should is a list."),
    ({"could": ["x" * 401]}, "could[1] holds 401 characters; the most is 400."),
    ({"must": [""]}, "must[1] is a short text."),
    ({"must": ["c %d" % n for n in range(31)]}, "must holds 31 entries; the most is 30."),
    ({"swot": {"luck": ["x"]}}, "swot has no field luck."),
    ({"value": 3}, "value is one of"),
    ({"references": [{"title": "x"}]}, "references[1] names one place"),
    ({"references": [{"title": "x", "url": "https://a.example", "ticket": "goal-1"}]}, "references[1] names one place"),
    ({"references": [{"title": "x", "url": "javascript:alert(1)"}]}, "references[1].url is a full http or https address"),
    ({"references": [{"title": "x", "url": " JaVaScRiPt:alert(1)//http://a"}]}, "full http or https address"),
    ({"references": [{"title": "x", "url": "https://user:pw@a.example/"}]}, "full http or https address"),
    ({"references": [{"title": "x", "url": "https://a.example/\"onclick="}]}, "full http or https address"),
    ({"references": [{"title": "x", "url": "example.org"}]}, "full http or https address"),
    ({"references": [{"title": "x", "artifact": "../secret.md"}]}, "is outside aria_memories"),
    ({"references": [{"title": "x", "artifact": "research/none.md"}]}, "does not exist under aria_memories"),
    ({"not_needed": "small", "value": "low"}, "goes with no other section"),
])
def test_a_wrong_entry_is_refused_in_plain_words_and_nothing_is_stored(api, http, monkeypatch, tmp_path, body, said):  # noqa: F811
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(tmp_path))
    ticket = _ticket(api, details={})
    db = _Db(tickets=[ticket])
    answer = http(db).post("/tickets/goal-1/analysis", json=body)
    assert answer.status_code == 422 and said in answer.json()["detail"] and answer.json()["detail"].endswith("Nothing was stored."), answer.text
    assert (ticket.details, db.added, db.commits) == ({}, [], 0)


def test_the_tool_offers_every_section_of_the_catalog_and_asks_for_real_addresses():
    from tests.unit.test_ticket_skill import MANIFEST

    tool = next(tool for tool in MANIFEST["tools"] if tool["name"] == "analyse_ticket")
    assert set(DECLARED["analyse_ticket"]["properties"]) >= {"must", *analysis.sections(), "not_needed", "remove"}
    assert set(tool["parameters"]["properties"]["swot"]["properties"]) == set(analysis.known()["swot"])
    assert "only addresses you opened or got from a source" in tool["description"] and "unknown" in tool["description"]


# ── Who is offered one ───────────────────────────────────────────────────────

def test_a_creation_without_a_criterion_is_offered_the_analysis_and_one_with_criteria_is_not(api):  # noqa: F811
    client = _client(api, _Db())
    hint = client.post("/tickets", json={"title": "Review new sources"}).json()["analysis_hint"]
    assert "tickets__analyse_ticket" in hint and len(hint) < 260
    for body in ({"criteria": ["Two are named"]}, {"description": "Why.\n- [ ] Two are named"}, {"kind": "proposal"}):
        assert "analysis_hint" not in client.post("/tickets", json={"title": "Review new sources", **body}).json(), body


def test_a_goal_made_with_the_goal_tools_is_offered_it_too(api, monkeypatch):  # noqa: F811
    from unittest.mock import AsyncMock
    import deps
    from routers import goals

    monkeypatch.setattr(goals.ticket_mirror, "follow", AsyncMock())
    app = FastAPI()
    app.include_router(goals.router)
    app.dependency_overrides[deps.get_db] = lambda: _Db()
    client = TestClient(app)
    assert "analysis_hint" in client.post("/goals", json={"title": "Review new sources"}).json()
    assert "analysis_hint" not in client.post("/goals", json={"title": "t", "description": "- [ ] One"}).json()


@pytest.mark.parametrize("before, after, outdated", [
    ("Read three papers about tides.", "Read three papers about tides.\nStalled cycles: 2\n\nAcceptance criteria:\n- [x] Done", False),
    ("Read three papers about tides.", "Read three good papers about the tides.", False),
    ("Read three papers about tides.", "Build a small page that draws the moon for a given day.", True),
])
def test_an_analysis_is_outdated_only_when_the_text_says_something_else(before, after, outdated):
    ticket = SimpleNamespace(description=after, details={"analysis": {"value": "low"}})
    analysis.note_new_text(ticket, before)
    assert ticket.details["analysis"].get("outdated", False) is outdated


# ── Lists stay short ─────────────────────────────────────────────────────────

def test_a_short_list_of_a_hundred_tickets_is_small_and_counts_the_states(api):  # noqa: F811
    now = datetime(2026, 12, 22, tzinfo=timezone.utc)
    rows = [_ticket(api, ticket_id=f"goal-{at:08x}", title=f"Review new sources & current news, part {at}", priority=2, sprint="sprint-7",
                    description="\n\n" + "A long first line about the work and why it is done. " * 40 + "\nMore.", assigned_to="aria",
                    parent_id=uuid.uuid4(), updated_at=now + timedelta(minutes=at), details={"analysis": SMALL}) for at in range(100)]
    db = _Db(tickets=lambda sql: [("ready", 90), ("done", 10)] if "GROUP BY" in sql else rows)
    client = _client(api, db)

    answer = client.get("/tickets?short=true&limit=100")

    body = answer.json()
    assert (len(body["tickets"]), body["by_state"]) == (100, {"ready": 90, "done": 10})
    assert set(body["tickets"][0]) == {"ticket_id", "kind", "title", "state", "priority", "sprint", "assigned_to", "updated_at",
                                       "parent", "about", "analysed"}
    assert body["tickets"][0]["about"].startswith("A long first line") and len(body["tickets"][0]["about"]) <= 121
    assert len(answer.content) < 50_000  # about 12,000 tokens; the full list of these rows is five times that
    assert "sources" not in json.dumps(body["tickets"][0].get("risks", ""))

    full = client.get("/tickets?limit=100")
    assert "by_state" not in full.json() and len(full.content) > 200_000
    shown = full.json()["tickets"][0]
    assert shown["analysed"] is True and shown["details"] == {} and "one-sided" not in full.text  # a flag, not the analysis


def test_the_daily_job_is_given_work_nobody_has_begun_the_most_urgent_and_oldest_first(api):  # noqa: F811
    db = _Db()
    _client(api, db).get("/tickets?short=true&analysis_missing=true&sort=oldest&limit=3")
    asked = db.sql[-1]
    assert "ORDER BY aria_data.tickets.priority ASC, aria_data.tickets.created_at ASC" in asked
    assert "NOT (EXISTS (SELECT aria_data.ticket_runs.id" in " ".join(asked.split())  # the rows themselves: test_one_list_postgres

    from tests.unit.test_job_attributes import JOBS
    job = next(job for job in JOBS if job["name"] == "ticket_analysis")
    text = " ".join(job["text"].split())
    assert (job["agent"], job["request_class"], job["max_duration_seconds"]) == ("analyst", "operator_jobs", 600)
    assert '{"to_analyse": true, "limit": 3}' in text and "Do not move a ticket" in text
    for tool, arguments in re.findall(r"tickets__([a-z_]+)\((\{.*?\})\)", text):
        assert set(json.loads(arguments)) <= set(DECLARED[tool]["properties"]), tool
