"""S-15C: Creative Pulse shows each work item with the state of its ticket and opens it, shows the
API's figures or "not available", says when a section is empty, and keeps long text and markup in its card."""
import pytest

from tests.unit.test_dashboard_numbers import NOW, browser, dashboard, open_page, settle, texts, viewer  # noqa: F401

FIGURES = ("stat-creative", "stat-creative-success", "stat-creative-fail", "stat-creative-rate")
LOADED = "document.getElementById('sync-meta').textContent !== 'Data sync: —'"
WORK_FIGURES = "[...document.querySelectorAll('[data-work-kind]')].map(el => el.textContent)"
CARDS = """[...document.querySelectorAll('#work-grid a.work-card')].map(card => [card.getAttribute('href'),
    card.querySelector('.state-pill').textContent, card.querySelector('.insight-main').textContent])"""
FEED_LINKS = "[...document.querySelectorAll('#recent-body a.context-chip')].map(a => [a.getAttribute('href'), a.textContent])"
# Every element of a card ends inside the card, and the card does not scroll sideways.
INSIDE = """selector => { const card = document.querySelector(selector), box = card.getBoundingClientRect();
    return card.scrollWidth <= card.clientWidth + 1 && [...card.querySelectorAll('*')].every(el => {
        const inner = el.getBoundingClientRect(); return inner.right <= box.right + 1 && inner.bottom <= box.bottom + 1; }); }"""
LONG = "A hypothesis without one space " + "x" * 600
MARKUP = "<img src=x onerror=window.__xss=1>"
WORK = {
    "kinds": [{"kind": "experiment", "label": "Experiment", "total": 5, "open": 2, "by_state": {"ready": 2, "done": 3}},
              {"kind": "fact_check", "label": "Fact-check", "total": 0, "open": 0, "by_state": {}}],
    "items": [{"ticket_id": "experiment-1a2b3c4d", "kind": "experiment", "title": MARKUP, "description": LONG,
               "state": "ready", "status": "running", "updated_at": NOW}],
    "states": {"ready": {"label": "Ready", "colour": "#58a6ff"}},
}


def _feed_row(number, **fields):
    return {"id": f"a{number}", "action": "add_idea", "skill": "brainstorm", "success": True, "created_at": NOW,
            "description": "An idea", "details": {}, "raw_actions": ["brainstorm_idea_added"], "duplicate_count": 1, **fields}


PULSE = {"creative": {
    "enabled": True, "total": 4, "success": 3, "fail": 1, "success_rate": 75.0, "skills": [], "hourly": [], "actions": [],
    "insights": {"latest_experiment": {"name": LONG, "hypothesis": LONG, "status": "running", "created_at": NOW}},
    "recent": [_feed_row(1, ticket_id="goal-7"), _feed_row(2, ticket_id=None)],
}}


def test_work_items_show_the_state_of_their_ticket_and_open_it(viewer, dashboard):
    dashboard.api.update({"/activities/visualization": PULSE, "/creative/work": WORK})
    seen = open_page(viewer, dashboard, "/creative-pulse")
    settle(viewer, LOADED)

    assert texts(viewer, *FIGURES) == {"stat-creative": "4", "stat-creative-success": "3", "stat-creative-fail": "1",
                                       "stat-creative-rate": "75%"}
    assert viewer.evaluate(WORK_FIGURES) == ["2 / 5", "0 / 0"]
    assert viewer.evaluate(CARDS) == [["/tickets/experiment-1a2b3c4d", "Ready", MARKUP]]  # markup is shown as text
    assert viewer.evaluate("window.__xss") is None
    assert viewer.evaluate("getComputedStyle(document.getElementById('work-empty')).display") == "none"
    # Long text stays in its card: a work item, and the experiment card of before.
    assert viewer.evaluate(INSIDE, "#work-grid a.work-card")
    assert viewer.evaluate(INSIDE, ".insight-grid .insight-card:nth-child(2)")
    assert viewer.evaluate("document.getElementById('insight-experiment-main').title") == LONG  # the whole text is one hover away
    # A feed row that names a ticket or a goal links to it; a row that names none has no link.
    assert viewer.evaluate(FEED_LINKS) == [["/tickets/goal-7", "ticket: goal-7"]]
    assert "/api/creative/work?limit=30" in seen.requests
    assert {call["method"] for call in dashboard.sent} == {"GET"} and seen.errors == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_page_says_not_available_for_a_figure_the_api_does_not_give_and_names_each_empty_section(viewer, dashboard, theme):
    seen = open_page(viewer, dashboard, "/creative-pulse", theme)
    settle(viewer, LOADED)

    assert set(texts(viewer, *FIGURES).values()) == {"not available"}
    assert viewer.evaluate(WORK_FIGURES) == ["not available", "not available"]
    shown = "id => getComputedStyle(document.getElementById(id)).display"
    assert [viewer.evaluate(shown, name) for name in ("work-empty", "hourly-empty", "actions-empty", "creative-empty")] == ["flex"] * 4
    assert texts(viewer, "work-empty", "recent-body", "insight-experiment-main") == {
        "work-empty": "No experiment and no fact-check claim is stored as a ticket yet.",
        "recent-body": "No activity in selected window.", "insight-experiment-main": "No experiment context yet."}
    assert viewer.evaluate(CARDS) == [] and seen.errors == []
