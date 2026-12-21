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


# ── 15-U: the lower half of the page with the little that is stored ──
# What the owner had on 19 December 2026: three brainstorm rows in the period, two experiments, one fact-check claim.
IDEA = "The feed should read like the other lists of the site. " + "One badge for the skill and its action, and a description that takes the width. " * 6
LITTLE = {"creative": {
    "enabled": True, "total": 3, "success": 3, "fail": 0, "success_rate": 100.0, "insights": {},
    "skills": [{"skill": name, "count": 3 if name == "brainstorm" else 0}
               for name in ("brainstorm", "experiment", "community", "fact_check", "memeothy")],
    "hourly": [{"hour": "2026-06-15T09:00:00Z", "count": 3}],
    "actions": [{"action": "add_idea", "count": 2}, {"action": "start_session", "count": 1}],
    "recent": [
        _feed_row(1, created_at="2026-06-15T09:40:00Z", description=IDEA, ticket_id="experiment-1a2b3c4d",
                  details={"creative_context": {"topic": "the look of the pulse page"}}),
        _feed_row(2, created_at="2026-06-15T09:20:00Z"),
        _feed_row(3, created_at="2026-06-15T09:05:00Z", action="start_session", raw_actions=["brainstorm.start_session"],
                  description="brainstorm.start_session opened a session"),
    ],
}}
LITTLE_WORK = {
    "kinds": [{"kind": "experiment", "label": "Experiment", "total": 2, "open": 1, "by_state": {"ready": 1, "done": 1}},
              {"kind": "fact_check", "label": "Fact-check", "total": 1, "open": 1, "by_state": {"ready": 1}}],
    "items": [{"ticket_id": "experiment-1a2b3c4d", "kind": "experiment", "title": "Shorter prompts", "state": "ready", "updated_at": NOW},
              {"ticket_id": "experiment-5e6f7a8b", "kind": "experiment", "title": "Fewer tools", "state": "done", "updated_at": NOW},
              {"ticket_id": "fact-check-9c0d1e2f", "kind": "fact_check", "title": "A claim", "state": "ready", "updated_at": NOW}],
    "states": {"ready": {"label": "Ready", "colour": "#58a6ff"}, "done": {"label": "Done", "colour": "#3fb950"}},
}
# A stand-in for Chart.js that also keeps the count axis of what is drawn.
AXIS_STUBS = {"chart.umd.min.js": """
    window.__charts = {}; window.__axes = {};
    window.Chart = class {
        constructor(ctx, config) { window.__charts[ctx.canvas.id] = config.data; window.__axes[ctx.canvas.id] = config.options.scales.y; }
        destroy() {}
    };
"""}
CANVASES = "[...document.querySelectorAll('.chart-card canvas')].map(canvas => getComputedStyle(canvas).display)"
# A tile as [label, count, note, muted].
TILES = """selector => [...document.querySelectorAll(selector)]
    .map(tile => [...[...tile.children].map(part => part.textContent), tile.classList.contains('muted')])"""
# On how many lines the text of each element stands.
TEXT_LINES = """selector => [...document.querySelectorAll(selector)].map(element => {
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT), tops = new Set();
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const range = document.createRange();
        range.selectNodeContents(node);
        [...range.getClientRects()].filter(rect => rect.width > 0).forEach(rect => tops.add(Math.round(rect.top)));
    }
    return tops.size; })"""
FEED_ROWS = "document.querySelectorAll('#recent-body > tr:not(.detail-row)').length"


@pytest.mark.parametrize("width", [1440, 390])
def test_a_handful_of_values_is_shown_as_figures_and_the_feed_breaks_no_word(viewer, dashboard, width):
    dashboard.api.update({"/activities/visualization": LITTLE, "/creative/work": LITTLE_WORK})
    viewer.set_viewport_size({"width": width, "height": 900})
    seen = open_page(viewer, dashboard, "/creative-pulse")
    settle(viewer, LOADED)

    # One hour and two actions make no shape: no canvas is shown, nothing is drawn, each value is a figure with its last time.
    assert viewer.evaluate("Object.keys(window.__charts)") == [] and viewer.evaluate(CANVASES) == ["none", "none"]
    hourly, actions = (viewer.evaluate(TILES, f"#{name}-figures .figure-tile") for name in ("hourly", "actions"))
    assert [tile[1] for tile in hourly] == ["3"] and "21:00" in hourly[0][0] and "21:40" in hourly[0][2]
    assert [tile[:2] for tile in actions] == [["add_idea", "2"], ["start_session", "1"]]
    assert "21:40" in actions[0][2] and "21:05" in actions[1][2]
    # The breakdown is a tile for each skill, not a chart: a skill with nothing is muted and says so.
    skills = viewer.evaluate(TILES, "#skill-tiles a.figure-tile[href='#creative-feed']")
    assert [[tile[0], tile[1], tile[3]] for tile in skills] == [["brainstorm", "3", False], ["experiment", "0", True],
                                                               ["community", "0", True], ["fact_check", "0", True], ["memeothy", "0", True]]
    assert "21:40" in skills[0][2] and {tile[2] for tile in skills[1:]} == {"none yet"}
    assert viewer.evaluate("document.getElementById('skills-chart')") is None
    # The feed: every header, short cell and button on one line; skill and action are one badge.
    assert set(viewer.evaluate(TEXT_LINES, "#feed-table th, #recent-body .feed-short, #recent-body button")) == {1}
    assert viewer.evaluate("[...document.querySelectorAll('#recent-body .badge-secondary')].map(badge => badge.textContent)") == [
        "brainstorm · add_idea", "brainstorm · add_idea", "brainstorm · start_session"]
    assert viewer.evaluate("""(() => { const box = document.querySelector('#recent-body button').getBoundingClientRect();
        return box.width > box.height; })()""")
    # The description is cut to two lines; the whole text is its tooltip and the first block of the details.
    assert viewer.evaluate("""(() => { const text = document.querySelector('#recent-body .feed-description');
        return [text.scrollHeight > text.clientHeight, text.clientHeight < 4 * parseFloat(getComputedStyle(text).fontSize), text.title]; })()
        """) == [True, True, IDEA]
    viewer.click("#recent-body button")
    assert viewer.evaluate("""(() => { const row = document.getElementById('detail-row-0');
        return [row.classList.contains('open'), row.querySelector('.detail-pre').textContent,
                document.querySelector('#recent-body button').textContent]; })()""") == [True, IDEA, "Hide"]
    # A work item shows the state of its ticket as the Tickets page does, and opens it.
    assert viewer.evaluate("""[...document.querySelectorAll('#recent-body a.feed-ticket')]
        .map(link => [link.getAttribute('href'), link.querySelector('.ticket-state').textContent])""") == [
        ["/tickets/experiment-1a2b3c4d", "Ready"]]
    # Nothing is wider than the screen: on a phone the table scrolls inside its card.
    assert viewer.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert viewer.evaluate("""(() => { const card = document.getElementById('feed-card');
        return [card.scrollWidth > card.clientWidth, card.getBoundingClientRect().right <= window.innerWidth]; })()""") == [width == 390, True]
    # A tile opens the rows of its skill in the feed.
    viewer.click("#skill-tiles [data-skill='experiment']")
    assert texts(viewer, "recent-body", "feed-filter-text") == {"recent-body": "No experiment activity in the feed.",
                                                                "feed-filter-text": "Showing experiment only."}
    viewer.click("#feed-filter-clear")
    assert viewer.evaluate(FEED_ROWS) == 3
    assert {call["method"] for call in dashboard.sent} == {"GET"} and seen.errors == []


def test_a_chart_is_drawn_from_four_values_on_and_its_axis_counts_in_whole_numbers_from_zero(viewer, dashboard):
    hours = [{"hour": f"2026-06-15T0{hour}:00:00Z", "count": hour} for hour in range(1, 5)]
    actions = [{"action": f"action_{number}", "count": number} for number in range(5, 0, -1)]
    pulse = {"creative": {**LITTLE["creative"], "hourly": hours, "actions": actions}}
    dashboard.api.update({"/activities/visualization": pulse, "/creative/work": LITTLE_WORK})
    seen = open_page(viewer, dashboard, "/creative-pulse", stubs=AXIS_STUBS)
    settle(viewer, LOADED)

    drawn = viewer.evaluate("window.__charts")
    assert sorted(drawn) == ["actions-chart", "hourly-chart"] and viewer.evaluate(CANVASES) == ["block", "block"]
    assert drawn["hourly-chart"]["datasets"][0]["data"] == [1, 2, 3, 4]
    assert drawn["actions-chart"]["labels"] == [f"action_{number}" for number in range(5, 0, -1)]
    assert viewer.evaluate("window.__axes") == {name: {"beginAtZero": True, "ticks": {"precision": 0}} for name in drawn}
    assert viewer.evaluate("document.querySelectorAll('.chart-card .figure-tile:not([data-skill])').length") == 0
    # One value fewer and the card is figures again.
    dashboard.api["/activities/visualization"] = {"creative": {**pulse["creative"], "hourly": hours[:3]}}
    viewer.click(".page-controls .btn-primary")
    settle(viewer, "document.querySelectorAll('#hourly-figures .figure-tile').length === 3")
    assert viewer.evaluate(CANVASES) == ["none", "block"] and seen.errors == []
