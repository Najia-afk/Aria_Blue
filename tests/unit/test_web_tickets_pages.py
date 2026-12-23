"""PKG 15-G: the operator sees the tickets on the dashboard, and the pages only read.

No live service, no network: the pages are rendered by Flask's test client and opened in the
headless browser of tests/unit/test_dashboard_numbers.py; what they ask of the API is answered here.
The catalog of these tests names states and kinds the real one does not hold: a page that shows
them has read them from GET /tickets/metadata and typed none.
"""
import json
import re
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
requests = pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import ADMIN, STANDARD, STATIC, browser, dashboard  # noqa: E402, F401
from tests.unit.test_dashboard_numbers import (  # noqa: E402, F401
    CONTRAST, MARKUP, STUBS, TABLE_ROWS, open_page, settle, texts, viewer,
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
     "assigned_to": "aria", "rank": 1, "priority": 2, "created_at": "2026-06-14T00:00:00Z", "updated_at": "2026-06-15T00:00:00Z"},
    # A kind the catalog does not name, a title that is markup, fields the API holds empty.
    {"id": SECOND, "ticket_id": "goal-7", "state": "later", "block_kind": "rain", "kind": "unlisted", "title": MARKUP,
     "assigned_to": None, "rank": None, "priority": 3, "created_at": None, "updated_at": None}]}
NO_TICKETS = {"total": 0, "limit": 50, "offset": 0, "tickets": []}
LIST_LOADED = "document.getElementById('tickets-read-at').textContent !== '-'"
LIST_FIGURES = ("tickets-stored", "tickets-matching", "tickets-shown")
OPTIONS = "id => [...document.querySelectorAll('#' + id + ' option')].map(option => [option.value, option.textContent])"
TEXTS = "selector => [...document.querySelectorAll(selector)].map(element => element.textContent)"
READS_ONLY = (TEMPLATES / "_tickets.html", TEMPLATES / "tickets.html", TEMPLATES / "ticket_detail.html", STATIC / "js" / "tickets.js",
              STATIC / "js" / "operator-status.js", STATIC / "js" / "ticket-analysis.js", STATIC / "js" / "ticket-queue.js")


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
    # Neither the pages nor their scripts write markup, and none of them sends anything but a read. The one
    # exception is the owner's stop of an agent at work, which the shared cards script sends.
    cards = (READS_ONLY[0].parents[1] / "static/js/delegation-cards.js").read_text(encoding="utf-8")
    assert "innerHTML" not in cards and re.findall(r"method\s*:\s*'(\w+)'", cards) == ["POST"] and "/stop`" in cards
    for written in READS_ONLY:
        source = written.read_text(encoding="utf-8")
        assert "innerHTML" not in source and not re.search(r"\b(POST|PUT|PATCH|DELETE)\b|method\s*:", source), written.name


def test_tickets_list_keeps_short_columns_on_one_line_and_scrolls_sideways_on_a_phone(viewer, dashboard):
    html, page = _main(dashboard, "/tickets")
    assert '<table class="status-table tickets-table">' in page
    assert re.search(r"\.tickets-table th,\s*\.tickets-table td \{[^}]*white-space: nowrap;[^}]*overflow-wrap: normal;", html)

    long = [{**ticket, "title": "A title that goes on and on " * 12} for ticket in TICKETS["tickets"]]
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets": {**TICKETS, "tickets": long}})
    # The lines the text of a cell stands on (a cell is as high as its row, so its height says nothing).
    lines = """selector => [...document.querySelectorAll(selector)].map(cell => {
        const range = document.createRange();
        range.selectNodeContents(cell);
        return new Set([...range.getClientRects()].map(box => Math.round(box.top))).size;
    })"""
    for width, scrolls in ((1280, False), (390, True)):
        viewer.set_viewport_size({"width": width, "height": 900})
        open_page(viewer, dashboard, "/tickets")
        settle(viewer, LIST_LOADED)
        # Headers and the short cells stand on one line; only the title wraps.
        assert viewer.evaluate(lines, ".tickets-table th") == [1] * 7
        short = viewer.evaluate(lines, ".tickets-table td:not(:nth-child(3))")
        assert len(short) == 12 and max(short) == 1
        assert max(viewer.evaluate(lines, ".tickets-table td:nth-child(3)")) > 1
        wrap = "(() => { const wrap = document.querySelector('#tickets-list .status-table-wrap'); return wrap.scrollWidth > wrap.clientWidth; })()"
        assert viewer.evaluate(wrap) is scrolls
        assert viewer.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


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
    assert cards == ["Buy <b>bread</b>An errand · owner aria · rank 1 · priority 2 · created 14/06/2026, 12:00:00",
                     f"{MARKUP}unlisted · owner not set · rank not set · priority 3 · created not set"]
    assert viewer.evaluate("getComputedStyle(document.querySelector('.ticket-column .ticket-state'))"
                           ".getPropertyValue('--ticket-state-colour')") == "#d29922"
    assert viewer.evaluate("[document.getElementById('tickets-list').hidden, location.search, window.__xss]") == [
        True, "?view=board", None]

    _chosen(viewer, "#tickets-kind", "letter", "state=later&kind=letter")
    assert "/api/tickets?state=now&kind=letter" in seen.requests
    _only_reads_with_the_standard_key(dashboard)
    assert seen.errors == []


def test_newest_order_is_shareable_and_board_links_to_the_filtered_list(viewer, dashboard):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets": {**TICKETS, "total": 51}})
    seen = open_page(viewer, dashboard, "/tickets")
    settle(viewer, LIST_LOADED)
    _chosen(viewer, "#tickets-sort", "newest", "sort=newest")
    assert viewer.evaluate("location.search") == "?sort=newest"
    settle(viewer, "document.querySelector('#tickets-rows td:last-child').textContent.includes('14/06/2026')")
    assert viewer.locator("#tickets-date-heading").text_content() == "Created (your local time)"
    viewer.click("#tickets-view-board")
    settle(viewer, "document.querySelectorAll('#tickets-board .ticket-column').length === 2")
    assert "/api/tickets?state=now&sort=newest" in seen.requests
    note = viewer.locator(".ticket-column").first.locator(".ticket-note")
    assert "Showing 2 of 51." in note.text_content()
    assert note.locator("a").get_attribute("href") == "/tickets?state=now&sort=newest"
    assert viewer.locator(".ticket-column").first.locator(".ticket-card").count() == 2
    note.locator("a").click()
    viewer.wait_for_url("http://aria.test/tickets?state=now&sort=newest", wait_until="domcontentloaded")
    settle(viewer, LIST_LOADED)
    assert viewer.locator("#tickets-sort").input_value() == "newest"
    assert viewer.locator("#tickets-state").input_value() == "now"
    assert viewer.locator("#tickets-list").is_visible()
    assert viewer.locator("#tickets-date-heading").text_content() == "Created (your local time)"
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


# ── /tickets/<id> ────────────────────────────────────────────────────────────

TICKET = {
    "id": FIRST, "ticket_id": "T-1", "kind": "errand", "origin": "desk", "state": "later", "block_kind": "rain",
    "title": MARKUP, "description": "Line one\n<b>line two</b>", "status": "active", "priority": 2, "rank": None,
    "progress": 40.0, "due_date": None, "created_at": "2026-06-14T00:00:00Z", "updated_at": "2026-06-15T00:00:00Z",
    "completed_at": None, "sprint": "backlog", "assigned_to": "aria", "tags": ["home", "food"], "parent_id": SECOND,
    "met_by_agent": True, "met_by": "aria", "met_at": "2026-06-15T00:00:00Z", "verified": "passed", "verified_at": None,
    "private": False, "attention_after_runs": 2, "migrated_at": None, "transitions": [],
    "criteria": [
        {"criterion": "Bread is <i>home</i>", "met_by_agent": True, "met_by": "aria", "met_at": None,
         "verified": None, "verified_at": None, "evidence": None},
        # A mark the catalog does not name is shown as the API stored it.
        {"criterion": "Receipt kept", "met_by_agent": False, "met_by": None, "met_at": None,
         "verified": "odd", "verified_at": "2026-06-15T00:00:00Z", "evidence": "receipt.txt holds the line"}],
    "links": [{"ticket_id": FIRST, "kind": "blocks", "target_id": SECOND},
              {"ticket_id": SECOND, "kind": "unlisted", "target_id": FIRST}],
    "runs": {"open": None, "ended": 3, "unfinished": 2, "attention_after_runs": 2, "needs_attention": True},
}
EVENTS = {"ticket_id": "T-1", "limit": 200, "offset": 0, "events": [
    {"event": "created", "actor": "aria", "key_class": "standard", "from_state": None, "to_state": "now", "details": {},
     "created_at": "2026-06-14T00:00:00Z"},
    {"event": "run_closed", "actor": None, "key_class": "standard", "from_state": "now", "to_state": "later",
     "details": {"outcome": "failed", "block_kind": None}, "created_at": None}]}
TICKET_FIELDS = ("ticket-title", "ticket-id", "ticket-state", "ticket-kind", "ticket-origin", "ticket-status", "ticket-owner",
                 "ticket-rank", "ticket-priority", "ticket-progress", "ticket-sprint", "ticket-parent", "ticket-tags",
                 "ticket-private", "ticket-due", "ticket-created", "ticket-updated", "ticket-completed", "ticket-migrated",
                 "ticket-met", "ticket-verified", "ticket-description")
RUN_FIGURES = ("runs-open", "runs-ended", "runs-unfinished", "runs-threshold", "runs-attention")
MARK_LABELS = ("ticket-met-label", "ticket-verified-label", "criteria-met-label", "criteria-verified-label")
TICKET_TABLES = ("ticket-criteria", "ticket-links", "ticket-events")
TICKET_LOADED = "document.getElementById('ticket-read-at').textContent !== '-'"


# ── /tickets: the one work page (14-W) ───────────────────────────────────────

WORK_CATALOG = {**CATALOG, "origins": {"desk": {"label": "Written at the desk"},
                                       "board": {"label": "Copied from the board", "kind": "goal", "copied_from": "the goals"}}}
ACTIVITY = {"days": 2, "states": ["now", "later"], "total": 6, "note": "UTC days, as the API counts them.",
            "by_day": {"2026-06-14": {"later": 1}, "2026-06-15": {"now": 3, "later": 2}}}
ACTIVITY_DRAWN = {"labels": ["2026-06-14", "2026-06-15"], "datasets": [
    {"label": "Worked on now", "data": [0, 3], "backgroundColor": "#d29922", "borderWidth": 0, "borderRadius": 2},
    {"label": "Kept for later", "data": [1, 2], "backgroundColor": "#3fb950", "borderWidth": 0, "borderRadius": 2}]}
# The goal board and /tickets load the same vendored Chart.js.
CHART = {"chart.umd.min.js": STUBS["chart.umd.min.js"]}
WAITING = {"id": FIRST, "title": MARKUP, "description": "What and why.", "category": "cron", "risk_level": "low",
           "status": "proposed", "created_at": "2026-06-14T00:00:00Z"}
DECIDED = {"id": SECOND, "title": "Rename a job", "status": "rejected", "reviewed_by": "operator",
           "reviewed_at": "2026-06-15T00:00:00Z", "decision_note": "Not this week.", "created_at": "2026-06-13T00:00:00Z"}


def test_tickets_opens_with_the_chart_then_the_counts_then_list_and_board_and_decides_only_through_the_proposal_routes(dashboard):
    html, page = _main(dashboard, "/tickets")
    places = [page.index(words) for words in (
        'id="tickets-activity"', 'id="tickets-kind-views"', 'id="tickets-count-heading"', 'id="tickets-proposals"',
        'id="tickets-list"', 'id="tickets-board-view"')]
    assert places == sorted(places)
    # Only "All" is typed: the views by kind are filled by the script.
    assert re.findall(r'data-kind="([^"]*)"', page) == [""]
    chart = '<script src="/static/vendor/js/chart.umd.min.js"></script>'
    assert chart in html and chart in (TEMPLATES / "sprint_board.html").read_text(encoding="utf-8")

    # The one script that writes sends what the Proposals page sends, to its two paths, and names no key.
    decisions = (STATIC / "js" / "ticket-proposals.js").read_text(encoding="utf-8")
    assert "const PROPOSALS_PATH = '/api/proposals';" in decisions
    assert re.findall(r"fetch\(`([^`]*)`", decisions) == ["${PROPOSALS_PATH}?${params}", "${PROPOSALS_PATH}/${encodeURIComponent(id)}"]
    assert "new URLSearchParams({page: 1, per_page: 50})" in decisions and "{status: decision.status, note: note.value}" in decisions
    assert re.findall(r"method: '(\w+)'", decisions) == ["PATCH"]
    assert not re.search(r"https?://|operator-key|api-key|api_key|admin", decisions, re.IGNORECASE)
    for script in (decisions, (STATIC / "js" / "ticket-activity.js").read_text(encoding="utf-8")):
        assert not re.search(r"innerHTML|insertAdjacentHTML|outerHTML|document\.write", script)
    # The proxy adds the operator's key where it did, and nowhere else.
    proxy = (STATIC.parent / "app.py").read_text(encoding="utf-8")
    assert proxy.count("X-Operator-Key'] = _admin_key") == 1 and "first_segment in ('goals', 'proposals', 'directions')" in proxy


def test_tickets_draws_the_activity_of_the_api_and_a_copied_goal_links_to_its_card_on_the_goal_board(viewer, dashboard):
    copied = {**TICKETS["tickets"][1], "origin": "board"}
    dashboard.api.update({"/tickets/metadata": WORK_CATALOG, "/tickets/activity": ACTIVITY,
                          "/tickets": {**TICKETS, "tickets": [{**TICKETS["tickets"][0], "origin": "desk"}, copied]}})
    seen = open_page(viewer, dashboard, "/tickets", stubs=CHART)
    settle(viewer, LIST_LOADED + " && window.__charts && 'tickets-activity' in window.__charts")

    assert viewer.evaluate("window.__charts['tickets-activity']") == ACTIVITY_DRAWN
    assert viewer.locator("#tickets-activity-note").text_content() == ACTIVITY["note"]
    assert viewer.evaluate("[...document.querySelectorAll('#tickets-rows a')].map(a => [a.textContent, a.getAttribute('href')])") == [
        ["Buy <b>bread</b>", f"/tickets/{FIRST}"], [MARKUP, f"/tickets/{SECOND}"], ["from a goal", "/sprint-board#goal-goal-7"]]
    assert "/api/tickets/activity" in seen.requests
    _only_reads_with_the_standard_key(dashboard)
    assert seen.errors == []


def test_tickets_says_that_the_activity_is_not_available_when_the_api_does_not_answer_it(viewer, dashboard):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets": TICKETS})
    seen = open_page(viewer, dashboard, "/tickets", stubs=CHART)
    settle(viewer, LIST_LOADED + " && document.getElementById('tickets-activity-note').textContent !== '-'")

    assert viewer.locator("#tickets-activity-note").text_content() == "The activity of the tickets is not available."
    assert viewer.evaluate("[document.getElementById('tickets-activity').hidden, Object.keys(window.__charts)]") == [True, []]
    assert seen.errors == []


def test_the_proposals_view_shows_what_waits_first_and_a_decision_is_the_request_of_the_proposals_page(viewer, dashboard):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets": NO_TICKETS, "/proposals": {"items": [DECIDED, WAITING]}})
    seen = open_page(viewer, dashboard, "/tickets")
    settle(viewer, LIST_LOADED)
    assert viewer.evaluate(TEXTS, "#tickets-kind-views button") == ["All", "Goals", "Proposals"]
    assert not viewer.locator("#tickets-proposals").is_visible() and not [r for r in seen.requests if "proposals" in r]

    viewer.click("#tickets-kind-views button[data-kind='proposal']")
    settle(viewer, "document.querySelectorAll('#tickets-proposal-cards .ticket-proposal').length === 2")
    assert viewer.evaluate("location.search") == "?kind=proposal"
    assert viewer.evaluate(TEXTS, "#tickets-kind-views button[aria-pressed='true']") == ["Proposals"]
    # What waits comes first, with the two decisions; what was decided shows who, when and the note.
    assert viewer.evaluate(TEXTS, "#tickets-proposal-cards .ticket-proposal-title") == [MARKUP, "Rename a job"]
    assert viewer.evaluate(TEXTS, "#tickets-proposal-cards button") == ["✅ Approve", "❌ Reject"]
    decided = viewer.locator("#tickets-proposal-cards .ticket-proposal").nth(1).text_content()
    assert "Decision by operator · 15/06/2026" in decided and "Not this week." in decided and "Created: 13/06/2026" in decided
    assert viewer.evaluate("[window.__xss, document.querySelectorAll('#main-content img').length]") == [None, 0]
    # The reads are the two the Proposals page sends (its "Proposed" filter, and all of them).
    assert [r for r in seen.requests if r.startswith("/api/proposals")] == [
        "/api/proposals?page=1&per_page=50&status=proposed", "/api/proposals?page=1&per_page=50"]
    assert "/api/tickets?kind=proposal" in seen.requests

    viewer.fill("#tickets-proposal-cards textarea", "Too wide.")
    with viewer.expect_request(lambda request: request.method == "PATCH") as sent:
        viewer.click("#tickets-proposal-cards .ticket-reject")
    assert urlsplit(sent.value.url).path == f"/api/proposals/{FIRST}"
    assert sent.value.post_data_json == {"status": "rejected", "note": "Too wide."}
    settle(viewer, "!document.querySelector('#tickets-proposal-cards textarea').value")   # read again after the decision
    writes = [call for call in dashboard.sent if call["method"] != "GET"]
    assert [(call["method"], urlsplit(call["url"]).path) for call in writes] == [("PATCH", f"/proposals/{FIRST}")]
    headers = requests.structures.CaseInsensitiveDict(writes[0]["headers"])
    assert headers.get("X-Operator-Key") == ADMIN and headers.get("X-API-Key") == STANDARD
    assert seen.errors == []


def test_every_card_of_the_goal_board_opens_its_ticket_and_both_older_pages_name_the_main_view(viewer, dashboard):
    for path in ("/sprint-board", "/proposals"):
        _, page = _main(dashboard, path)
        assert "Tickets is the main view of the work" in page and '<a href="/tickets' in page, path

    dashboard.api["/goals/board"] = {"columns": {"todo": [{"goal_id": "goal-7", "title": MARKUP, "priority": 2, "progress": 40}]}}
    open_page(viewer, dashboard, "/sprint-board")
    settle(viewer, "document.querySelectorAll('#kanbanBoard .goal-ticket-link').length === 1")
    assert viewer.evaluate("""[...document.querySelectorAll('#kanbanBoard .goal-card')]
        .map(card => [card.id, card.querySelector('.goal-ticket-link').getAttribute('href')])""") == [["goal-goal-7", "/tickets/goal-7"]]
    # A ticket that came from this goal links here: its card is marked.
    viewer.evaluate("location.hash = '#goal-goal-7'; loadBoard()")
    settle(viewer, "document.querySelectorAll('.goal-card.goal-card-named').length === 1")
    assert viewer.evaluate("[window.__xss, document.querySelectorAll('#kanbanBoard img').length]") == [None, 0]


def test_ticket_page_labels_every_field_and_types_no_mark_no_number_and_no_markup(dashboard):
    html, page = _main(dashboard, "/tickets/T-1")

    assert "<title>Ticket</title>" in html and html.count("<h1>Ticket</h1>") == 1 and ADMIN not in html
    assert 'data-ticket="T-1"' in page and not re.search(r">\s*\d", page)
    for name in TICKET_FIELDS[1:-1] + RUN_FIGURES:
        assert re.search(rf'<dt[^>]*>[^<]+</dt>\s*<dd id="{name}">-</dd>', page), name
    # The names of the two marks are the catalog's: the page starts without them.
    for name in MARK_LABELS:
        assert f'id="{name}">-</' in page, name
    assert [f'<tbody id="{body}"></tbody>' in page for body in TICKET_TABLES] == [True, True, True]
    # The id of the address is written into the page as text.
    odd = dashboard.client.get("/tickets/%22%3E%3Cimg%20src=x%3E").get_data(as_text=True)
    assert "<img src=x>" not in odd and "&lt;img src=x&gt;" in odd


def test_ticket_page_shows_the_fields_both_marks_the_links_the_runs_and_the_events(viewer, dashboard):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets/T-1": TICKET, "/tickets/T-1/events": EVENTS})
    seen = open_page(viewer, dashboard, "/tickets/T-1")
    settle(viewer, TICKET_LOADED)
    viewer.wait_for_timeout(200)  # time for an injected image to fail and run its handler

    assert texts(viewer, *TICKET_FIELDS) == {
        "ticket-title": MARKUP, "ticket-id": "T-1", "ticket-state": "Kept for later: Waits for the rain",
        "ticket-kind": "An errand", "ticket-origin": "Written at the desk", "ticket-status": "active",
        "ticket-owner": "aria", "ticket-rank": "not set", "ticket-priority": "2", "ticket-progress": "40",
        "ticket-sprint": "backlog", "ticket-parent": SECOND, "ticket-tags": "home, food", "ticket-private": "no",
        "ticket-due": "not set", "ticket-created": "14/06/2026, 12:00:00", "ticket-updated": "15/06/2026, 12:00:00",
        "ticket-completed": "not set", "ticket-migrated": "not set", "ticket-met": "yes, by aria, 15/06/2026, 12:00:00",
        "ticket-verified": "The check passed", "ticket-description": "Line one\n<b>line two</b>"}
    assert texts(viewer, *MARK_LABELS) == {
        "ticket-met-label": "Met, says the agent", "ticket-verified-label": "Found by a check",
        "criteria-met-label": "Met, says the agent", "criteria-verified-label": "Found by a check"}
    assert viewer.evaluate(TABLE_ROWS, "ticket-criteria") == [
        ["Bread is <i>home</i>", "yes, by aria", "no check recorded", "not set"],
        ["Receipt kept", "no", "odd, 15/06/2026, 12:00:00", "receipt.txt holds the line"]]
    assert viewer.evaluate(TABLE_ROWS, "ticket-links") == [
        ["this ticket", "Stands in the way of", SECOND], [SECOND, "unlisted", "this ticket"]]
    assert texts(viewer, *RUN_FIGURES) == {"runs-open": "none", "runs-ended": "3", "runs-unfinished": "2",
                                           "runs-threshold": "2", "runs-attention": "yes"}
    assert viewer.evaluate(TABLE_ROWS, "ticket-events") == [
        ["14/06/2026, 12:00:00", "created", "aria", "standard", "not set", "Worked on now", "none"],
        ["not set", "run_closed", "not set", "standard", "Worked on now", "Kept for later", "outcome: failed"]]
    assert viewer.evaluate("document.querySelector('#ticket-parent a').getAttribute('href')") == f"/tickets/{SECOND}"
    assert viewer.evaluate("[window.__xss, document.querySelectorAll('#main-content img, #main-content b, #main-content i').length]") == [None, 0]
    assert viewer.evaluate("[document.getElementById('ticket-none').hidden, document.getElementById('events-full').hidden]") == [True, True]

    # The page of events is the largest the catalog allows.
    assert {"/api/tickets/T-1", "/api/tickets/T-1/events?limit=200"} <= set(seen.requests)
    _only_reads_with_the_standard_key(dashboard)
    assert seen.errors == []


def _stub_children(viewer, pages, delay_first=False):
    viewer.add_init_script("""
        (() => {
            const fetchOriginal = window.fetch;
            const pages = PAGES;
            window.childPages = pages;
            window.childCalls = [];
            window.failChildren = false;
            window.fetch = (input, options) => {
                const url = new URL(input, location.href);
                if (url.pathname !== '/api/tickets' || !url.searchParams.has('parent_id'))
                    return fetchOriginal(input, options);
                const offset = Number(url.searchParams.get('offset'));
                window.childCalls.push([url.searchParams.get('parent_id'), offset]);
                if (window.failChildren) return Promise.resolve(new Response('', {status: 503}));
                const response = page => new Response(JSON.stringify(page), {status: 200});
                if (DELAY && window.childCalls.length === 1)
                    return new Promise(resolve => { window.releaseChild = () => resolve(response(pages.stale)); });
                return Promise.resolve(response(pages[offset]));
            };
        })();
    """.replace("PAGES", json.dumps(pages)).replace("DELAY", json.dumps(delay_first)))


def test_subtickets_paginate_safely_with_keyboard_and_show_failures(viewer, dashboard):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets/T-1": TICKET, "/tickets/T-1/events": EVENTS})
    pages = {
        0: {"tickets": [TICKETS["tickets"][1]], "total": 2, "limit": 1, "offset": 0},
        1: {"tickets": [TICKETS["tickets"][0]], "total": 2, "limit": 1, "offset": 1},
    }
    _stub_children(viewer, pages)
    viewer.set_viewport_size({"width": 390, "height": 900})
    seen = open_page(viewer, dashboard, "/tickets/T-1")
    settle(viewer, "document.getElementById('children-status').textContent.startsWith('Showing 1')")
    assert viewer.evaluate(TABLE_ROWS, "ticket-children") == [
        ["goal-7", MARKUP, "Kept for later: Waits for the rain", "not set"]]
    assert viewer.locator("#ticket-children a").get_attribute("href") == f"/tickets/{SECOND}"
    assert viewer.evaluate("[window.__xss, document.documentElement.scrollWidth <= innerWidth]") == [None, True]
    viewer.focus("#children-next")
    viewer.keyboard.press("Enter")
    settle(viewer, "document.getElementById('children-status').textContent.startsWith('Showing 2')")
    assert viewer.locator("#children-next").get_attribute("aria-disabled") == "true"
    assert viewer.evaluate("document.activeElement.id") == "children-next"
    viewer.focus("#children-previous")
    viewer.keyboard.press("Enter")
    settle(viewer, "document.getElementById('children-status').textContent.startsWith('Showing 1')")
    assert viewer.evaluate("window.childCalls") == [[FIRST, 0], [FIRST, 1], [FIRST, 0]]
    viewer.evaluate("window.failChildren = true")
    viewer.click("#ticket-refresh")
    settle(viewer, "document.getElementById('children-status').textContent === 'Sub-tickets could not be read.'")
    assert viewer.locator("#ticket-title").text_content() == MARKUP
    assert viewer.evaluate(TABLE_ROWS, "ticket-children") == [["not available"]]
    assert seen.errors == []


def test_subtickets_report_an_empty_page_and_remain_navigable_after_a_shrink(viewer, dashboard):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets/T-1": TICKET, "/tickets/T-1/events": EVENTS})
    pages = {0: {"tickets": [TICKETS["tickets"][0]], "total": 2, "limit": 1, "offset": 0},
             1: {"tickets": [], "total": 1, "limit": 1, "offset": 1}}
    _stub_children(viewer, pages)
    seen = open_page(viewer, dashboard, "/tickets/T-1")
    settle(viewer, "document.getElementById('children-status').textContent.startsWith('Showing 1')")
    viewer.click("#children-next")
    settle(viewer, "document.getElementById('children-status').textContent.startsWith('No sub-tickets on this page')")
    assert viewer.locator("#children-previous").get_attribute("aria-disabled") == "false"
    viewer.click("#children-previous")
    settle(viewer, "document.getElementById('children-status').textContent.startsWith('Showing 1')")
    viewer.evaluate("""window.childPages[0] = {tickets: [], total: 0, limit: 1, offset: 0}""")
    viewer.click("#ticket-refresh")
    settle(viewer, "document.getElementById('children-status').textContent === 'No sub-tickets.'")
    assert viewer.evaluate(TABLE_ROWS, "ticket-children") == [["No sub-tickets."]]
    assert seen.errors == []


def test_subtickets_ignore_a_stale_response_after_refresh(viewer, dashboard):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets/T-1": TICKET, "/tickets/T-1/events": EVENTS})
    pages = {0: {"tickets": [TICKETS["tickets"][0]], "total": 1, "limit": 1, "offset": 0},
             "stale": {"tickets": [TICKETS["tickets"][1]], "total": 1, "limit": 1, "offset": 0}}
    _stub_children(viewer, pages, delay_first=True)
    seen = open_page(viewer, dashboard, "/tickets/T-1")
    settle(viewer, "typeof window.releaseChild === 'function'")
    viewer.click("#ticket-refresh")
    settle(viewer, "window.childCalls.length === 2 && document.getElementById('children-status').textContent.startsWith('Showing')")
    viewer.evaluate("window.releaseChild()")
    viewer.wait_for_timeout(100)
    assert viewer.evaluate(TABLE_ROWS, "ticket-children") == [["T-1", "Buy <b>bread</b>", "Worked on now", "aria"]]
    assert seen.errors == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_ticket_page_says_that_the_ticket_is_not_stored_and_that_the_goals_are_copied_at_the_switch(
        viewer, dashboard, monkeypatch, theme):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets": NO_TICKETS})
    answered = requests.request

    def upstream(method, url, headers, **more):
        if url.endswith("/tickets/gone"):
            return SimpleNamespace(content=b'{"detail": "Ticket not found"}', status_code=404,
                                   headers={"content-type": "application/json"})
        return answered(method, url, headers, **more)

    monkeypatch.setattr(requests, "request", upstream)
    seen = open_page(viewer, dashboard, "/tickets/gone", theme)
    settle(viewer, TICKET_LOADED)

    notice = " ".join(viewer.locator("#ticket-none").text_content().split())
    assert viewer.locator("#ticket-none").is_visible() and viewer.locator("#ticket-none-switch").is_visible()
    assert "No ticket is stored under this id." in notice and "copied into tickets at the switch" in notice
    assert set(texts(viewer, *TICKET_FIELDS, *RUN_FIGURES).values()) == {"not available"}
    for words in ("#ticket-none", "#ticket-id", ".status-figures dt", "#ticket-criteria td", ".tickets-tools a"):
        assert viewer.evaluate(CONTRAST, words) >= 4.5, words
    assert seen.errors == []


def test_ticket_page_says_not_available_and_not_that_it_is_not_stored_when_the_api_does_not_answer(viewer, dashboard):
    seen = open_page(viewer, dashboard, "/tickets/T-1")
    settle(viewer, TICKET_LOADED)

    assert set(texts(viewer, *TICKET_FIELDS, *RUN_FIGURES).values()) == {"not available"}
    assert [viewer.evaluate(TABLE_ROWS, body) for body in TICKET_TABLES] == [[["not available"]]] * 3
    # Without the catalog a mark keeps the name the API gives its field.
    assert texts(viewer, *MARK_LABELS[:2]) == {"ticket-met-label": "met_by_agent", "ticket-verified-label": "verified"}
    assert not viewer.locator("#ticket-none").is_visible()
    assert seen.errors == []


# ── The analysis of a ticket ─────────────────────────────────────────────────

ANALYSIS_CATALOG = {**CATALOG, "analysis": {
    "scope": {"should": {"label": "Better with"}, "could": {"label": "Nice with"}, "wont": {"label": "Left out"}},
    "rated": {"value": {"label": "Worth"}, "effort": {"label": "Cost"}},
    "swot": {"strengths": {"label": "Strong"}, "threats": {"label": "Danger"}},
    "levels": {"low": {"label": "Little", "colour": "#3fb950"}, "high": {"label": "Much", "colour": "#f85149"}}}}
ANALYSIS = {
    "should": ["A second opinion " + MARKUP], "wont": ["Shops abroad"],
    "risks": [{"risk": "The shop is <b>closed</b>", "likelihood": "low", "impact": "high", "response": "Go early"},
              {"risk": "Rain", "likelihood": "odd", "impact": "low"}],
    "opportunities": ["Meet the baker"], "value": "high", "effort": "low", "swot": {"strengths": ["Close by"], "threats": []},
    "references": [{"title": "Opening hours", "url": "https://bread.example/hours?x=1&y=2", "why": "It says when"},
                   {"title": "My list", "artifact": "notes/list.md"}, {"title": "The other one", "ticket": "goal-7"},
                   {"title": "Bad", "url": "javascript:window.__xss=1"}],
    "written_by": "analyst", "written_at": "2026-06-15T00:00:00Z"}
WITH_TEXT_CRITERIA = "Why bread.\n\nAcceptance criteria:\n- [x] bread is <i>HOME</i>\n- [ ] The bag is <b>shut</b>\n\nStalled cycles: 1"
PARTS = "[...document.querySelectorAll('#main-content section.status-card')].filter(e => !e.hidden).map(e => e.querySelector('h2').textContent)"


@pytest.mark.parametrize("theme, width", [("dark", 1280), ("light", 390)])
def test_an_analysed_ticket_shows_scope_criteria_risks_opportunities_and_references_in_that_order(viewer, dashboard, theme, width):
    ticket = {**TICKET, "title": "Buy bread", "description": WITH_TEXT_CRITERIA, "details": {"analysis": ANALYSIS}}
    dashboard.api.update({"/tickets/metadata": ANALYSIS_CATALOG, "/tickets/T-1": ticket, "/tickets/T-1/events": EVENTS})
    viewer.set_viewport_size({"width": width, "height": 900})
    seen = open_page(viewer, dashboard, "/tickets/T-1", theme)
    settle(viewer, TICKET_LOADED)

    assert viewer.evaluate(PARTS)[1:7] == ["Scope", "Criteria", "Risks", "Opportunities", "References", "SWOT"]
    scope = viewer.locator("#ticket-scope").text_content()
    assert "Worth: Much. Cost: Little. Written by analyst, 15/06/2026, 12:00:00." in scope and "The 3 criteria below." in scope
    assert viewer.evaluate(TEXTS, "#ticket-scope h3") == ["Must", "Better with", "Left out"]
    # A criterion that is a line of the text is shown with the rows, once, and no longer in the text.
    assert viewer.locator("#ticket-description").text_content() == "Why bread.\n\nStalled cycles: 1"
    assert viewer.evaluate(TABLE_ROWS, "ticket-criteria")[1:] == [
        ["Receipt kept", "no", "odd, 15/06/2026, 12:00:00", "receipt.txt holds the line"],
        ["The bag is <b>shut</b>", "no", "written in the description", "not set"]]
    assert viewer.evaluate(TABLE_ROWS, "ticket-risks") == [
        ["The shop is <b>closed</b>", "Little", "Much", "Go early"], ["Rain", "odd", "Little", "not set"]]
    assert viewer.evaluate("getComputedStyle(document.querySelector('#ticket-risks td:nth-child(3) .ticket-state'))"
                           ".getPropertyValue('--ticket-state-colour')") == "#f85149"
    assert viewer.evaluate("[...document.querySelectorAll('#ticket-references a')].map(a => [a.textContent, a.getAttribute('href'), a.target, a.rel])") == [
        ["Opening hours", "https://bread.example/hours?x=1&y=2", "_blank", "noopener"],
        ["My list", "/memory-library?open=notes%2Flist.md", "_blank", "noopener"], ["The other one", "/tickets/goal-7", "", ""]]
    assert "Bad no address" in viewer.locator("#ticket-references").text_content()
    assert viewer.evaluate(TEXTS, "#ticket-swot h3") == ["Strong"]
    assert viewer.evaluate("[window.__xss, document.querySelectorAll('#main-content img, #main-content b, #main-content i').length]") == [None, 0]
    assert viewer.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    for words in ("#ticket-scope .status-source", "#ticket-risks .ticket-state", "#ticket-references a", ".ticket-place", ".ticket-why"):
        assert viewer.evaluate(CONTRAST, words) >= 4.5, words
    assert seen.errors == []


@pytest.mark.parametrize("details, said", [
    ({}, "Not analysed yet."), ({"analysis": {"not_needed": "One errand."}}, "No analysis needed: One errand.")])
def test_a_ticket_without_an_analysis_says_so_once_and_shows_no_empty_part(viewer, dashboard, details, said):
    dashboard.api.update({"/tickets/metadata": ANALYSIS_CATALOG, "/tickets/T-1": {**TICKET, "criteria": [], "details": details},
                          "/tickets/T-1/events": EVENTS})
    seen = open_page(viewer, dashboard, "/tickets/T-1")
    settle(viewer, TICKET_LOADED)
    assert viewer.evaluate(PARTS)[1:4] == ["Analysis", "Criteria", "Sub-tickets"]
    assert viewer.locator("#analysis-none-text").text_content() == said
    assert viewer.locator("#main-content").inner_text().count("Not analysed yet") == (0 if details else 1)
    assert viewer.evaluate(TABLE_ROWS, "ticket-criteria") == [["This ticket has no criterion."]]
    assert seen.errors == []


def test_a_part_the_analysis_leaves_out_is_named_in_one_line(viewer, dashboard):
    analysis = {"risks": ANALYSIS["risks"], "written_by": "aria", "outdated": True}
    dashboard.api.update({"/tickets/metadata": ANALYSIS_CATALOG, "/tickets/T-1": {**TICKET, "details": {"analysis": analysis}}})
    open_page(viewer, dashboard, "/tickets/T-1")
    settle(viewer, TICKET_LOADED)
    assert viewer.evaluate(PARTS)[1:5] == ["Scope", "Criteria", "Risks", "Sub-tickets"]
    assert viewer.locator("#ticket-scope .status-source").text_content() == (
        "Written by aria. Not said: opportunities, references. The description changed since then.")


STEPS = {"summary": {"done": 1, "total": 3, "text": "1 of 3 steps done", "next": {"ticket_id": "T-b", "title": "Knead <b>it</b>", "state": "now"}}, "steps": [
    {"number": 1, "ticket_id": "T-a", "title": "Buy flour", "state": "later", "block_kind": None, "done": True, "waits_for": [], "criteria": 2,
     "criteria_met": 2, "worked_on_by": None, "queued_for": None, "assigned_to": None, "result": "Two <i>bags</i>", "artifacts": ["notes/flour.md"],
     "last_run": {"agent_id": "creator", "outcome": "failed", "ended_at": None, "note": None}},
    {"number": 2, "ticket_id": "T-b", "title": "Knead <b>it</b>", "state": "now", "block_kind": None, "done": False, "waits_for": [1], "criteria": 1,
     "criteria_met": 0, "worked_on_by": "devops", "queued_for": None, "assigned_to": "aria", "result": None, "artifacts": [], "last_run": None},
    {"number": 3, "ticket_id": "T-c", "title": MARKUP, "state": "later", "block_kind": "rain", "done": False, "waits_for": [1, 2], "criteria": 0,
     "criteria_met": 0, "worked_on_by": None, "queued_for": "memory", "assigned_to": None, "result": None, "artifacts": [], "last_run": None}]}


@pytest.mark.parametrize("theme, width", [("dark", 1280), ("light", 390)])
def test_a_split_ticket_shows_how_many_steps_are_done_who_works_on_each_and_the_next(viewer, dashboard, theme, width):
    learned = {**ANALYSIS, "learned": "Flour is <b>sold out</b> on Mondays.", "risks": [{**ANALYSIS["risks"][0], "came_true": True}]}
    dashboard.api.update({"/tickets/metadata": ANALYSIS_CATALOG, "/tickets/T-1": {**TICKET, "title": "Bake", "details": {"analysis": learned}},
                          "/tickets/T-1/events": EVENTS, "/tickets/T-1/steps": STEPS})
    viewer.set_viewport_size({"width": width, "height": 900})
    seen = open_page(viewer, dashboard, "/tickets/T-1", theme)
    settle(viewer, TICKET_LOADED)

    assert viewer.evaluate(PARTS)[6:10] == ["SWOT", "What was learned", "Steps", "Links"]  # in place of the plain list of sub-tickets
    assert viewer.locator("#ticket-steps-text").text_content() == "1 of 3 steps done. Next: Knead <b>it</b>."
    assert viewer.evaluate(TABLE_ROWS, "ticket-steps") == [
        ["1", "Buy flour", "Kept for later", "2 of 2", "creator", "Did not work: Two <i>bags</i> flour.md"],
        ["2", "Knead <b>it</b>after step 1", "Worked on now", "0 of 1", "devops, at work now", "not set"],
        ["3", MARKUP + "after step 1, 2", "Kept for later: Waits for the rain", "not set", "memory, waits in the queue", "not set"]]
    assert viewer.evaluate("[...document.querySelectorAll('#ticket-steps a')].map(a => a.getAttribute('href'))") == [
        "/tickets/T-a", "/memory-library?open=notes%2Fflour.md", "/tickets/T-b", "/tickets/T-c"]
    assert viewer.evaluate(TABLE_ROWS, "ticket-risks")[0][0] == "The shop is <b>closed</b> It came true."
    assert viewer.evaluate("[window.__xss, document.querySelectorAll('#main-content img, #main-content b, #main-content i').length]") == [None, 0]
    assert viewer.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert seen.errors == []


# ── What was handed on ───────────────────────────────────────────────────────

QUEUE = {"limit": 50, "states": {"wait": {"label": "In the line", "open": True}, "ended": {"label": "Result is there"}}, "entries": [
    {"state": "wait", "ticket_id": SECOND, "ticket": "goal-7", "title": "Later one", "agent_id": "creator", "created_at": "2026-06-15T00:00:00Z",
     "claimed_at": None, "lease_expires_at": None, "ended_at": None, "result": None},
    {"state": "wait", "ticket_id": FIRST, "ticket": "T-1", "title": MARKUP, "agent_id": "devops", "created_at": "2026-06-14T00:00:00Z",
     "claimed_at": "2026-06-15T00:00:00Z", "lease_expires_at": "2026-06-15T01:00:00Z", "ended_at": None, "result": None},
    *[{"state": "ended", "ticket_id": FIRST, "ticket": "T-1", "title": f"Done {at}", "agent_id": "analyst", "created_at": "2026-06-13T00:00:00Z",
       "claimed_at": "2026-06-13T00:00:00Z", "lease_expires_at": "2026-06-13T01:00:00Z", "ended_at": f"2026-06-1{at}T00:00:00Z",
       "result": {"details": {"outcome": "failed", "answer": "No <b>flour</b>"}}} for at in range(6)]]}
SCHEDULES = {"cadences": {"week": {"label": "Weekly, on `weekday` at `at` UTC"}}, "schedules": [
    {"every": "week", "weekday": "mon", "at": "06:00", "next_due_at": "2026-06-22T06:00:00Z", "ticket_id": FIRST, "title": "Look at the news",
     "agent_id": "aria", "fired": 3, "skipped": 1}]}


@pytest.mark.parametrize("theme, width", [("dark", 1280), ("light", 390)])
def test_the_tickets_page_shows_who_works_on_what_the_last_results_and_the_next_wake_ups(viewer, dashboard, theme, width):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets": TICKETS, "/tickets/queue": QUEUE, "/tickets/schedules": SCHEDULES})
    viewer.set_viewport_size({"width": width, "height": 900})
    seen = open_page(viewer, dashboard, "/tickets", theme)
    settle(viewer, "document.querySelectorAll('#tickets-schedules-rows td').length === 5")

    rows = viewer.evaluate(TABLE_ROWS, "tickets-queue-rows")
    assert rows[:3] == [["In the line", MARKUP, "devops", "15/06/2026, 12:00:00", "not set"],
                        ["In the line", "Later one", "creator", "15/06/2026, 12:00:00", "not set"],
                        ["Result is there", "Done 5", "analyst", "15/06/2026, 12:00:00", "Did not work: No <b>flour</b>"]]
    assert len(rows) == 7  # the five newest results and no more
    assert viewer.evaluate(TABLE_ROWS, "tickets-schedules-rows") == [
        ["22/06/2026, 18:00:00", "Look at the news", "Weekly, on mon at 06:00 UTC", "aria", "3 started, 1 skipped"]]
    assert viewer.evaluate("[window.__xss, document.querySelectorAll('#tickets-queue b, #tickets-queue img').length]") == [None, 0]
    assert viewer.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    _only_reads_with_the_standard_key(dashboard)
    assert seen.errors == []


def test_an_empty_queue_and_an_empty_schedule_are_one_plain_sentence_each(viewer, dashboard):
    dashboard.api.update({"/tickets/metadata": CATALOG, "/tickets": TICKETS, "/tickets/queue": {"entries": [], "states": {}},
                          "/tickets/schedules": {"schedules": []}})
    open_page(viewer, dashboard, "/tickets")
    settle(viewer, "document.getElementById('tickets-schedules-none').textContent !== '-'")
    assert texts(viewer, "tickets-queue-none", "tickets-schedules-none") == {
        "tickets-queue-none": "Nothing waits, and no result is recorded.", "tickets-schedules-none": "No ticket is scheduled."}
    assert not viewer.locator("#tickets-queue-table").is_visible() and not viewer.locator("#tickets-schedules-table").is_visible()
