"""Creative Pulse shows what became of her ideas, says "not said" and "not available" where that is so, and never a zero for it."""
import pytest

from tests.unit.test_dashboard_numbers import browser, dashboard, open_page, settle, viewer  # noqa: F401

NOW = "2026-06-15T09:40:00+00:00"
MARKUP = "<img src=x onerror=window.__xss=1>"


def _idea(number, *outcomes, text="An idea"):
    return {"idea_id": f"aaaaaaaa-{number}", "session_id": "aaaaaaaa", "text": text, "category": "general", "at": NOW, "outcomes": list(outcomes)}


TICKET = {"became": "ticket", "ref": "goal-7", "title": "Do it", "label": "Done", "colour": "#3fb950", "href": "/tickets/goal-7",
          "at": NOW, "by": "aria", "note": "smallest step", "finished": True}
IDEAS = {
    "since": NOW, "brainstorms": 1, "ideas": 2, "chosen": 1, "became": 1, "finished": 1, "dropped": 0, "unsaid": 1, "said_since": NOW, "without_an_idea": 0,
    "items": [{"session_id": "aaaaaaaa", "topic": MARKUP, "goal": None, "at": NOW, "ideas": [_idea(1, TICKET), _idea(2, text="x" * 500)]}],
    "tools": [{"skill": "brainstorm", "days_used": 3, "last_used": NOW, "agents": ["aria"]}, {"skill": "community", "days_used": 0, "last_used": NOW, "agents": ["creator"]},
              {"skill": "memeothy", "days_used": 0, "last_used": None, "agents": []}],
}
WORK = {"kinds": [{"kind": "experiment", "label": "Experiment", "total": 1, "open": 1, "by_state": {"ready": 1}}],
        "items": [{"ticket_id": "experiment-1", "kind": "experiment", "title": MARKUP, "description": "", "state": "ready", "updated_at": NOW}],
        "states": {"ready": {"label": "Ready", "colour": "#58a6ff"}}}
LOADED = "document.querySelectorAll('.pulse-step').length === 4 && document.getElementById('work-empty').textContent !== 'Loading…'"
STEPS = "[...document.querySelectorAll('.pulse-step b')].map(step => step.textContent)"
NO_OVERFLOW = "document.documentElement.scrollWidth <= innerWidth"


@pytest.mark.parametrize("theme, width", [("dark", 1500), ("light", 390)])
def test_an_idea_is_followed_to_its_ticket_and_markup_stays_text(viewer, dashboard, theme, width):
    dashboard.api.update({"/creative/ideas": IDEAS, "/creative/work": WORK})
    viewer.set_viewport_size({"width": width, "height": 900})
    seen = open_page(viewer, dashboard, "/creative-pulse", theme)
    settle(viewer, LOADED)
    assert viewer.evaluate(STEPS) == ["2", "1", "1", "1"]
    assert viewer.locator(".pulse-card h3").text_content() == MARKUP and viewer.locator(".work-main").text_content() == MARKUP
    assert viewer.evaluate("window.__xss") is None and viewer.evaluate(NO_OVERFLOW)
    assert viewer.locator(".pulse-outcomes a").get_attribute("href") == "/tickets/goal-7"
    assert viewer.locator(".pulse-outcomes .pulse-state").text_content() == "Done"
    assert "nothing was said about 1" in viewer.locator("#pulse-status").text_content()
    tools = viewer.locator(".pulse-skill").all_text_contents()
    assert "Used on 3 days" in tools[0] and "Not used in the last 30 days. Last used on" in tools[1]
    assert "Never used." in tools[2] and "No active agent holds it now." in tools[2]
    viewer.select_option("#pulse-which", "unsaid")
    assert viewer.locator(".pulse-ideas li").count() == 1
    assert "/api/creative/ideas?days=30&limit=20" in seen.requests and {call["method"] for call in dashboard.sent} == {"GET"}
    assert seen.errors == []


def test_what_nobody_said_is_no_zero_and_what_the_api_does_not_give_is_not_available(viewer, dashboard):
    dashboard.api["/creative/ideas"] = {**IDEAS, "chosen": 0, "became": 0, "finished": 0, "unsaid": 2, "said_since": None}
    open_page(viewer, dashboard, "/creative-pulse")
    settle(viewer, LOADED)
    assert viewer.evaluate(STEPS) == ["2", "not said", "not said", "not said"]
    dashboard.api["/creative/ideas"] = {}
    viewer.select_option("#pulse-days", "7")
    settle(viewer, "document.getElementById('pulse-status').textContent.includes('not available')")
    assert viewer.evaluate(STEPS) == ["not available"] * 4
