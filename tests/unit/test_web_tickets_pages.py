"""PKG 15-G: the operator sees the tickets on the dashboard, and the pages only read.

No live service, no network: the pages are rendered by Flask's test client and opened in the
headless browser of tests/unit/test_dashboard_numbers.py; what they ask of the API is answered here.
The catalog of these tests names states and kinds the real one does not hold: a page that shows
them has read them from GET /tickets/metadata and typed none.
"""
import re

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
requests = pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import ADMIN, STANDARD, STATIC, browser, dashboard  # noqa: E402, F401
from tests.unit.test_dashboard_numbers import (  # noqa: E402, F401
    CONTRAST, MARKUP, TABLE_ROWS, open_page, settle, texts, viewer,
)

TEMPLATES = STATIC.parent / "templates"
FIRST, SECOND = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
CATALOG = {
    "states": {"later": {"label": "Kept for later", "colour": "#3fb950", "order": 2},
               "now": {"label": "Worked on now", "colour": "#d29922", "order": 1}},
    "kinds": {"errand": {"label": "An errand"}, "letter": {"label": "A letter"}},
    "block_kinds": {"rain": {"label": "Waits for the rain"}},
    "origins": {"desk": {"label": "Written at the desk"}},
    "marks": {"met_by_agent": {"label": "Met, says the agent"},
              "verified": {"label": "Found by a check", "values": {"passed": {"label": "The check passed"}}}},
    "relation_kinds": {"blocks": {"label": "Stands in the way of"}},
    "run_outcomes": {"failed": {"label": "Did not work"}},
    "limits": {"list_page": 50, "list_page_max": 200},
}
TICKETS = {"total": 2, "limit": 50, "offset": 0, "tickets": [
    {"id": FIRST, "ticket_id": "T-1", "state": "now", "block_kind": None, "kind": "errand", "title": "Buy <b>bread</b>",
     "assigned_to": "aria", "rank": 1, "priority": 2, "updated_at": "2026-06-15T00:00:00Z"},
    # A kind the catalog does not name, a title that is markup, fields the API holds empty.
    {"id": SECOND, "ticket_id": "goal-7", "state": "later", "block_kind": "rain", "kind": "unlisted", "title": MARKUP,
     "assigned_to": None, "rank": None, "priority": 3, "updated_at": None}]}
NO_TICKETS = {"total": 0, "limit": 50, "offset": 0, "tickets": []}
LIST_LOADED = "document.getElementById('tickets-read-at').textContent !== '-'"
LIST_FIGURES = ("tickets-stored", "tickets-matching", "tickets-shown")
OPTIONS = "id => [...document.querySelectorAll('#' + id + ' option')].map(option => [option.value, option.textContent])"
TEXTS = "selector => [...document.querySelectorAll(selector)].map(element => element.textContent)"
READS_ONLY = (TEMPLATES / "_tickets.html", TEMPLATES / "tickets.html", STATIC / "js" / "tickets.js",
              STATIC / "js" / "operator-status.js")


def _main(dashboard, path):
    html = dashboard.client.get(path).get_data(as_text=True)
    return html, html[html.index('<main id="main-content">'):html.index("</main>")]


def _only_reads_with_the_standard_key(dashboard):
    assert {call["method"] for call in dashboard.sent} == {"GET"}
    for call in dashboard.sent:
        sent = requests.structures.CaseInsensitiveDict(call["headers"])
        assert sent.get("X-API-Key") == STANDARD and "X-Operator-Key" not in sent and ADMIN not in sent.values()


def _chosen(page, selector, value, asked):
    """Choose a filter and wait for the call it makes."""
    with page.expect_response(lambda response: asked in response.url):
        page.select_option(selector, value)


# ── /tickets ─────────────────────────────────────────────────────────────────

def test_tickets_page_types_no_state_no_kind_no_number_and_writes_no_markup(dashboard):
    html, page = _main(dashboard, "/tickets")

    assert "<title>Tickets</title>" in html and html.count("<h1>Tickets</h1>") == 1 and ADMIN not in html
    # The choices of both filters and every row come from the API: the page starts with none.
    assert '<select id="tickets-state"><option value="">All states</option></select>' in page
    assert '<select id="tickets-kind"><option value="">All kinds</option></select>' in page
    assert '<tbody id="tickets-rows"></tbody>' in page and '<div class="ticket-board" id="tickets-board"></div>' in page
    assert not re.search(r">\s*\d", page)
    for name in LIST_FIGURES[:2]:
        assert re.search(rf'<dt>[^<]+</dt>\s*<dd id="{name}">-</dd>', page), name
    # Neither the pages nor their scripts write markup, and none of them sends anything but a read.
    for written in READS_ONLY:
        source = written.read_text(encoding="utf-8")
        assert "innerHTML" not in source and not re.search(r"\b(POST|PUT|PATCH|DELETE)\b|method\s*:", source), written.name


def test_tickets_list_shows_the_tickets_of_the_api_under_the_labels_of_the_catalog(viewer, dashboard):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets": TICKETS})
    seen = open_page(viewer, dashboard, "/tickets")
    settle(viewer, LIST_LOADED)

    assert viewer.evaluate(TABLE_ROWS, "tickets-rows") == [
        # Midnight UTC is noon for the viewer.
        ["Worked on now", "An errand", "Buy <b>bread</b>", "aria", "1", "2", "15/06/2026, 12:00:00"],
        ["Kept for later: Waits for the rain", "unlisted", MARKUP, "not set", "not set", "3", "not set"]]
    assert texts(viewer, *LIST_FIGURES) == {"tickets-stored": "2", "tickets-matching": "2", "tickets-shown": "1 to 2"}
    # The filters hold the states in the catalog's order, and its kinds.
    assert viewer.evaluate(OPTIONS, "tickets-state") == [["", "All states"], ["now", "Worked on now"], ["later", "Kept for later"]]
    assert viewer.evaluate(OPTIONS, "tickets-kind") == [["", "All kinds"], ["errand", "An errand"], ["letter", "A letter"]]
    assert viewer.evaluate("[...document.querySelectorAll('#tickets-rows a')].map(a => a.getAttribute('href'))") == [
        f"/tickets/{FIRST}", f"/tickets/{SECOND}"]
    assert viewer.evaluate("[window.__xss, document.querySelectorAll('#main-content img').length]") == [None, 0]
    assert viewer.evaluate("[document.getElementById('tickets-none').hidden, document.getElementById('tickets-next').disabled]") == [True, True]

    _chosen(viewer, "#tickets-state", "later", "state=later")
    assert "/api/tickets?state=later" in seen.requests and viewer.evaluate("location.search") == "?state=later"
    _chosen(viewer, "#tickets-kind", "letter", "kind=letter")
    assert "/api/tickets?state=later&kind=letter" in seen.requests
    _only_reads_with_the_standard_key(dashboard)
    assert seen.errors == []


def test_tickets_board_has_one_column_for_each_state_of_the_catalog_with_the_total_of_the_api(viewer, dashboard):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets": TICKETS})
    seen = open_page(viewer, dashboard, "/tickets")
    settle(viewer, LIST_LOADED)
    viewer.click("#tickets-view-board")
    settle(viewer, "document.querySelectorAll('#tickets-board .ticket-column').length === 2")

    assert viewer.evaluate(TEXTS, ".ticket-column .ticket-state") == ["Worked on now", "Kept for later"]
    assert viewer.evaluate(TEXTS, ".ticket-column .ticket-count") == ["2", "2"]
    assert {"/api/tickets?state=now", "/api/tickets?state=later"} <= set(seen.requests)
    cards = viewer.evaluate(TEXTS, ".ticket-column:first-of-type .ticket-card")
    assert cards == ["Buy <b>bread</b>An errand · owner aria · rank 1 · priority 2",
                     f"{MARKUP}unlisted · owner not set · rank not set · priority 3"]
    assert viewer.evaluate("getComputedStyle(document.querySelector('.ticket-column .ticket-state'))"
                           ".getPropertyValue('--ticket-state-colour')") == "#d29922"
    assert viewer.evaluate("[document.getElementById('tickets-list').hidden, location.search, window.__xss]") == [
        True, "?view=board", None]

    _chosen(viewer, "#tickets-kind", "letter", "state=later&kind=letter")
    assert "/api/tickets?state=now&kind=letter" in seen.requests
    _only_reads_with_the_standard_key(dashboard)
    assert seen.errors == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_tickets_page_says_that_no_ticket_is_stored_and_that_the_goals_are_copied_at_the_switch(viewer, dashboard, theme):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets": NO_TICKETS})
    seen = open_page(viewer, dashboard, "/tickets", theme)
    settle(viewer, LIST_LOADED)

    notice = viewer.locator("#tickets-none")
    assert notice.is_visible() and "No ticket is stored." in notice.text_content()
    assert "goals and proposals are copied into tickets at the switch" in " ".join(notice.text_content().split())
    assert viewer.evaluate(TABLE_ROWS, "tickets-rows") == [["No ticket is stored."]]
    assert texts(viewer, *LIST_FIGURES) == {"tickets-stored": "0", "tickets-matching": "0", "tickets-shown": "none"}
    for words in ("#tickets-none", "#tickets-none a", "#tickets-rows td", ".tickets-filter label", "#tickets-stored",
                  ".tickets-pager span"):
        assert viewer.evaluate(CONTRAST, words) >= 4.5, words

    viewer.click("#tickets-view-board")
    settle(viewer, "document.querySelectorAll('#tickets-board .ticket-column').length === 2")
    assert viewer.evaluate(TEXTS, ".ticket-column .ticket-note") == ["No ticket.", "No ticket."]
    for words in (".ticket-column .ticket-state", ".ticket-column .ticket-note"):
        assert viewer.evaluate(CONTRAST, words) >= 4.5, words
    assert seen.errors == []


def test_tickets_page_says_not_available_and_not_that_none_is_stored_when_the_api_does_not_answer(viewer, dashboard):
    seen = open_page(viewer, dashboard, "/tickets")
    settle(viewer, LIST_LOADED)

    assert set(texts(viewer, *LIST_FIGURES).values()) == {"not available"}
    assert viewer.evaluate(TABLE_ROWS, "tickets-rows") == [["not available"]]
    assert viewer.evaluate(OPTIONS, "tickets-state") == [["", "All states"]]
    assert not viewer.locator("#tickets-none").is_visible()
    viewer.click("#tickets-view-board")
    settle(viewer, "document.querySelectorAll('#tickets-board .ticket-note').length === 1")
    assert "not available" in viewer.locator("#tickets-board").text_content()
    assert seen.errors == []
