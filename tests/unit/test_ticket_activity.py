"""PKG 14-W: GET /tickets/activity counts the tickets by UTC day and state, for the chart of the work page.

The real catalog, model and route module on no database: the statement is compiled, the answer is
built from the rows a grouped read would give.
"""
import sys
from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from tests.unit.test_tickets_core import ROOT, api  # noqa: F401


def _reads(monkeypatch):
    monkeypatch.delitem(sys.modules, "routers.ticket_reads", raising=False)
    import routers.ticket_reads as reads
    return reads


def test_every_day_of_the_period_is_answered_and_a_count_outside_it_is_left_out(api, monkeypatch):
    reads = _reads(monkeypatch)
    states = api.catalog.load_catalog()["states"]
    counted = [(date(2026, 12, 19), "ready", 2), (date(2026, 12, 19), "done", 1), (date(2026, 12, 17), "done", 4),
               (date(2026, 12, 1), "done", 9)]

    answer = reads.activity_answer(3, date(2026, 12, 19), states, counted)

    assert answer["by_day"] == {"2026-12-17": {"done": 4}, "2026-12-18": {}, "2026-12-19": {"ready": 2, "done": 1}}
    assert (answer["days"], answer["total"], answer["states"]) == (3, 7, list(states))
    assert "UTC days" in answer["note"] and "counted once" in answer["note"]


def test_the_days_asked_for_stay_within_the_limits_of_the_catalog(api, monkeypatch):
    reads = _reads(monkeypatch)
    limits = api.catalog.load_catalog()["limits"]

    assert [reads._activity_days(asked) for asked in (None, 0, 7, -3, 10 ** 6)] == [
        limits["activity_days"], limits["activity_days"], 7, 1, limits["activity_days_max"]]


def test_an_open_ticket_stands_on_the_day_it_was_made_and_a_closed_one_on_the_day_it_was_closed(api, monkeypatch):
    reads = _reads(monkeypatch)
    states = api.catalog.load_catalog()["states"]
    moment, day = reads._activity_day(states)
    sql = str(select(day).compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))

    assert sql.count("timezone('UTC'") == 1 and "coalesce(aria_data.tickets.completed_at, aria_data.tickets.updated_at)" in sql
    assert "ELSE aria_data.tickets.created_at" in sql
    for state, entry in states.items():
        assert (f"'{state}'" in sql) is (not entry.get("open")), state


def test_the_route_only_reads_and_is_no_ticket_id(api, monkeypatch):
    reads = _reads(monkeypatch)
    routes = {route.path: route.methods for route in reads.router.routes}
    assert routes["/tickets/activity"] == {"GET"}
    main = (ROOT / "src/api/main.py").read_text(encoding="utf-8")
    assert main.index("include_router(ticket_reads_router") < main.index("include_router(tickets_router")
