"""S-185: the dashboard shows the numbers the API gives. No live service, no network.

Each page is rendered by Flask's test client and opened in a headless browser of this module's own.
What the page asks of the API goes through the dashboard's proxy and is answered by the test, so a
number on the page is compared with the answer it came from. The viewer's clock stands still and
is twelve hours ahead of UTC: 15 June 2026, 22:00 in Auckland.
"""
import re
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

# The dashboard's test client behind a recorded upstream, and a browser that this module opens
# and closes for itself (the fixture is module-scoped; it skips where Playwright is not installed).
from tests.unit.test_soul_and_swarm_pages import ADMIN, ORIGIN, STANDARD, STATIC, browser, dashboard  # noqa: E402, F401

NOW = "2026-06-15T10:00:00Z"
# Chart.js is not loaded (no network): the pages get a stand-in that keeps what they draw.
STUBS = {"chart.umd.min.js": """
    window.__charts = {};
    window.Chart = class {
        constructor(ctx, config) { this.options = config.options || {}; window.__charts[ctx.canvas.id] = config.data; }
        destroy() {}
        update() {}
    };
"""}
# Contrast of an element's text against the first background behind it that is not transparent.
CONTRAST = """selector => {
    const parts = colour => colour.match(/[\\d.]+/g).map(Number);
    const luminance = ([r, g, b]) => [r, g, b]
        .map(v => v / 255).map(v => v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
        .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
    const element = document.querySelector(selector);
    let box = element, background;
    for (; box; box = box.parentElement) {
        background = parts(getComputedStyle(box).backgroundColor);
        if (background.length < 4 || background[3] > 0) break;
    }
    const [light, dark] = [luminance(parts(getComputedStyle(element).color)), luminance(background)].sort((a, b) => b - a);
    return (light + 0.05) / (dark + 0.05);
}"""


@pytest.fixture
def viewer(browser):
    """A page for a viewer in Auckland whose clock stands still at NOW."""
    context = browser.new_context(timezone_id="Pacific/Auckland", locale="en-GB")
    try:
        page = context.new_page()
        if not hasattr(page, "clock"):
            pytest.skip("this Playwright cannot hold the page's clock still")
        page.set_default_timeout(5000)
        page.clock.set_fixed_time(NOW)
        yield page
    finally:
        context.close()


def open_page(page, dashboard, path, theme="dark", stubs=STUBS):
    """Open a rendered dashboard page, replacing scripts named in `stubs` with their stand-ins."""
    html = dashboard.client.get(path).get_data(as_text=True)
    seen = SimpleNamespace(errors=[], requests=[])
    page.on("pageerror", lambda error: seen.errors.append(str(error)))

    def serve(route):
        url = urlsplit(route.request.url)
        if f"{url.scheme}://{url.netloc}" != ORIGIN:
            route.fulfill(status=200, content_type="application/javascript", body=stubs.get(url.path.rsplit("/", 1)[-1], ""))
        elif url.path == path:
            route.fulfill(status=200, content_type="text/html", body=html)
        elif url.path.startswith("/static/") and url.path.rsplit("/", 1)[-1] in stubs:
            route.fulfill(status=200, content_type="application/javascript", body=stubs[url.path.rsplit("/", 1)[-1]])
        elif url.path.startswith("/static/") and (STATIC / url.path[len("/static/"):]).is_file():
            route.fulfill(path=str(STATIC / url.path[len("/static/"):]))
        else:
            seen.requests.append(url.path + (f"?{url.query}" if url.query else ""))
            answer = dashboard.client.open(
                seen.requests[-1], base_url=ORIGIN, method=route.request.method, headers=route.request.headers)
            route.fulfill(status=answer.status_code, content_type=answer.content_type, body=answer.get_data())

    page.route("**/*", serve)
    page.add_init_script(f"localStorage.setItem('aria-theme', '{theme}')")
    page.goto(f"{ORIGIN}{path}")
    return seen


def texts(page, *ids):
    return {name: page.locator(f"#{name}").text_content().strip() for name in ids}


def settle(page, expression):
    page.wait_for_function(expression)


def test_embedding_explorer_shows_unverified_space_warning(viewer, dashboard):
    warning = "Some embeddings have unverified model provenance."
    dashboard.api["/memories/embedding-projection"] = {"points": [], "embedding_warning": warning}
    seen = open_page(viewer, dashboard, "/embedding-explorer")
    settle(viewer, "() => !document.getElementById('projectionWarning').hidden")
    assert viewer.locator("#projectionWarning").inner_text() == warning
    assert not seen.errors


# ── What the Operations Hub read: the hub is folded into Home (14-W), its figures are tested there ──

HUB_API = {
    "/health": {"status": "healthy", "uptime_seconds": 277500, "database": "connected", "version": "test"},
    # The three counters the hub showed under six other names.
    "/stats": {"activities_count": 9001, "thoughts_count": 9002, "memories_count": 9003, "last_activity": None},
    "/engine/sessions/stats": {"total_sessions": 70, "total_messages": 3500, "active_agents": 4},
    "/schedule": {"jobs_total": 20, "jobs_successful": 15, "jobs_failed": 5},
    "/engine/agents": {"total_agents": 9, "max_concurrent": 5, "status_counts": {"idle": 9}, "agents": []},
    "/skills/health/dashboard": {"hours": 24, "overall": {"status": "healthy", "health_score": 90.0,
                                                           "skills_monitored": 30, "total_failures": 6}},
    "/model-usage/stats": {"period_hours": 24, "total_requests": 1000, "total_tokens": 2500000, "avg_latency_ms": 4200},
    "/models/available": {"models": [{"id": "a"}, {"id": "b"}, {"id": "c"}, {"id": "d"}], "source": "db"},
}


# ── /sessions ────────────────────────────────────────────────────────────────

# The sessions themselves cost nothing here: the whole of `total_cost` is the proxy's log.
SESSIONS_API = {
    "/sessions/stats": {
        "total_sessions": 70, "active_sessions": 3, "total_tokens": 9000000, "total_cost": 1234.5,
        "by_agent": [{"agent_id": "aria", "sessions": 40, "tokens": 3000000, "cost": 0.0}],
        "by_status": [{"status": "active", "count": 3}, {"status": "ended", "count": 67}],
        "by_type": [{"type": "cron", "count": 50}],
        "litellm": {"rows": 900, "tokens": 4000000, "cost": 1234.5},
        "sources": {"engine": {"tokens": 5000000, "cost": 0.0}, "litellm": {"tokens": 4000000, "cost": 1234.5}},
    },
    "/engine/sessions/stats": {"total_sessions": 70, "total_messages": 3500, "active_agents": 4, "ghost_sessions": 7},
    "/sessions": {"items": [], "total": 0, "page": 1, "limit": 50, "pages": 0},
    "/sessions/hourly": {"hours": 6, "timezone": "UTC", "items": [
        {"hour": "2026-06-15T09:00:00+00:00", "agent_id": "aria", "count": 4},
        {"hour": "2026-06-15T05:00:00+00:00", "agent_id": "devops", "count": 2}]},
}
SESSION_CARDS = ("stat-total", "stat-total-sub", "stat-tokens", "stat-tokens-sub", "stat-cost", "stat-cost-sub",
                 "stat-errors", "stat-errors-sub", "stat-ghosts")
SESSIONS_LOADED = "!['stat-cost', 'stat-ghosts'].some(id => document.getElementById(id).textContent === '-')"


@pytest.mark.parametrize("width", [390, 1280])
@pytest.mark.parametrize("surface", ["--bg-primary", "--bg-secondary", "--bg-tertiary"])
def test_sessions_light_table_headers_remain_readable_over_light_surfaces(viewer, dashboard, width, surface):  # noqa: F811
    viewer.context.set_offline(True)
    viewer.set_viewport_size({"width": width, "height": 900})
    dashboard.api.update(SESSIONS_API)
    seen = open_page(viewer, dashboard, "/sessions", "light")
    settle(viewer, SESSIONS_LOADED)

    ratios = viewer.evaluate("""surface => {
        const table = document.querySelector('#panel-overview .data-table');
        table.style.setProperty('--bg-secondary',
            getComputedStyle(document.documentElement).getPropertyValue(surface));
        const rgba = color => {
            const values = color.match(/[\\d.]+/g).map(Number);
            return [values[0], values[1], values[2], values.length > 3 ? values[3] : 1];
        };
        const over = (fg, bg) => fg.slice(0, 3).map((v, i) => v * fg[3] + bg[i] * (1 - fg[3]));
        const luminance = rgb => rgb.map(v => {
            v /= 255;
            return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
        }).reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
        const background = rgba(getComputedStyle(table).backgroundColor);
        return [...table.querySelectorAll('th')].map(header => {
            const style = getComputedStyle(header);
            const bg = over(rgba(style.backgroundColor), background);
            const fg = over(rgba(style.color), bg);
            const [hi, lo] = [luminance(fg), luminance(bg)].sort((a, b) => b - a);
            return (hi + 0.05) / (lo + 0.05);
        });
    }""", surface)
    assert len(ratios) == 4 and min(ratios) >= 4.5, (surface, ratios)
    assert seen.errors == []


@pytest.mark.parametrize("width", [390, 1280])
def test_sessions_light_figures_and_badge_worsened_by_surfaces_are_readable(viewer, dashboard, width):  # noqa: F811
    viewer.context.set_offline(True)
    viewer.set_viewport_size({"width": width, "height": 900})
    dashboard.api.update(SESSIONS_API)
    seen = open_page(viewer, dashboard, "/sessions", "light")
    settle(viewer, SESSIONS_LOADED)
    ratios = viewer.evaluate("""() => {
        const rgba = color => {
            const values = color.match(/[\\d.]+/g).map(Number);
            return [values[0], values[1], values[2], values.length > 3 ? values[3] : 1];
        };
        const over = (fg, bg) => [
            ...fg.slice(0, 3).map((v, i) => v * fg[3] + bg[i] * (1 - fg[3])), 1
        ];
        const luminance = rgb => rgb.slice(0, 3).map(v => {
            v /= 255;
            return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
        }).reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
        const selectors = ['#stat-cost', '#ghost-stat-card h4', '#stat-ghosts', '.data-table .agent-badge'];
        return Object.fromEntries(selectors.map(selector => {
            const el = document.querySelector(selector);
            const chain = [];
            for (let node = el; node; node = node.parentElement) {
                const background = rgba(getComputedStyle(node).backgroundColor);
                chain.push(background);
                if (background[3] === 1) break;
            }
            const bg = chain.reverse().reduce((result, color) => over(color, result), [255, 255, 255, 1]);
            const fg = over(rgba(getComputedStyle(el).color), bg);
            const [hi, lo] = [luminance(fg), luminance(bg)].sort((a, b) => b - a);
            return [selector, (hi + 0.05) / (lo + 0.05)];
        }));
    }""")
    for selector, minimum in {
        "#stat-cost": 3, "#ghost-stat-card h4": 4.5,
        "#stat-ghosts": 3, ".data-table .agent-badge": 4.5,
    }.items():
        assert ratios[selector] >= minimum, (selector, ratios[selector])
    assert seen.errors == []


def test_sessions_page_keeps_the_two_ledgers_apart_and_counts_what_the_api_counts(viewer, dashboard):
    dashboard.api.update(SESSIONS_API)
    seen = open_page(viewer, dashboard, "/sessions")
    settle(viewer, SESSIONS_LOADED)

    assert texts(viewer, *SESSION_CARDS) == {
        "stat-total": "70", "stat-total-sub": "not archived, any age",
        "stat-tokens": "5.0M", "stat-tokens-sub": "LiteLLM log, all time: 4.0M",
        "stat-cost": "$0.00", "stat-cost-sub": "LiteLLM log, all time: $1234.50",
        "stat-errors": "not available", "stat-errors-sub": 'no session has the status "error"',
        "stat-ghosts": "7"}
    assert "/api/engine/sessions/stats" in seen.requests and not [r for r in seen.requests if "limit=0" in r]

    # The chart covers the period the route answered for, here six hours up to 10:00 UTC.
    viewer.select_option("#hours-filter", "6")
    settle(viewer, "window.__charts['chart-status'] && window.__charts['chart-status'].labels.length === 6")
    assert [r for r in seen.requests if r.startswith("/api/sessions/hourly?hours=6&")]
    chart = viewer.evaluate("window.__charts['chart-status']")
    assert chart["labels"] == ["05:00", "06:00", "07:00", "08:00", "09:00", "10:00"]
    assert {series["label"]: series["data"] for series in chart["datasets"]} == {
        "aria": [0, 0, 0, 0, 4, 0], "devops": [2, 0, 0, 0, 0, 0]}
    assert viewer.locator("#hourly-chart-title").text_content() == \
        "📊 Activity by Agent — sessions started per hour, last 6 h (UTC)"
    assert seen.errors == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_sessions_page_counts_errors_the_api_reports_and_no_ghosts_it_does_not_count(viewer, dashboard, theme):
    stats = {**SESSIONS_API["/sessions/stats"], "by_status": [{"status": "ended", "count": 66}, {"status": "error", "count": 4}],
             "sources": {"engine": {"tokens": 5000000, "cost": 1.5}}}
    # An API that has not been restarted answers no ghost_sessions; a week of hours carries dates.
    dashboard.api.update({**SESSIONS_API, "/sessions/stats": stats, "/engine/sessions/stats": {"total_sessions": 70},
                          "/sessions/hourly": {"hours": 168, "timezone": "UTC", "items": []}})
    seen = open_page(viewer, dashboard, "/sessions", theme)
    settle(viewer, SESSIONS_LOADED)
    settle(viewer, "!!window.__charts['chart-status']")

    assert texts(viewer, "stat-errors", "stat-errors-sub", "stat-ghosts", "stat-cost", "stat-cost-sub") == {
        "stat-errors": "4", "stat-errors-sub": "5.7% of sessions", "stat-ghosts": "not available",
        "stat-cost": "$1.50", "stat-cost-sub": "LiteLLM log, all time: not available"}
    # The words are readable: not the inline red of the card, and the card is not dimmed as for 0.
    assert viewer.evaluate(CONTRAST, "#stat-ghosts") >= 4.5
    assert viewer.evaluate("getComputedStyle(document.getElementById('ghost-stat-card')).opacity") == "1"
    labels = viewer.evaluate("window.__charts['chart-status'].labels")
    assert len(labels) == 168 and labels[0] == "06-08 11:00" and labels[-1] == "06-15 10:00"
    assert viewer.evaluate("window.__charts['chart-status'].datasets") == []
    assert seen.errors == []


# ── /chat/ ───────────────────────────────────────────────────────────────────

CHAT_TIMES = "[...document.querySelectorAll('#chatMessages .message-header .message-time')].map(el => el.textContent)"


def _row(number, role, created_at, **fields):
    return {"id": f"row-{number}", "role": role, "content": f"message {number}", "created_at": created_at, **fields}


def test_chat_shows_each_message_at_its_own_time_in_the_viewers_zone(viewer, dashboard):
    harness = pytest.importorskip("tests.test_chat_activity_dom")  # the page's stand-ins: marked, hljs, WebSocket
    call = {"id": "call_x", "function": {"name": "x", "arguments": "{}"}}
    dashboard.api[f"/engine/sessions/{harness.SESSION}/messages"] = [
        # 14 June, 21:30 for the viewer: another day, so the date is shown.
        _row(1, "user", "2026-06-14T09:30:00+00:00"),
        _row(2, "assistant", "2026-06-14T09:31:10.250000+00:00"),
        # 15 June, 00:30 for the viewer: today, although it is the 14th in UTC.
        _row(3, "user", "2026-06-14T12:30:00+00:00"),
        # One answer stored in three rows: it carries the time of the row that closes the turn.
        _row(4, "assistant", "2026-06-14T12:30:05+00:00", content="", tool_calls=[call]),
        _row(5, "tool", "2026-06-14T12:30:06+00:00", tool_call_id="call_x", tool_results={"tool_call_id": "call_x", "name": "x"}),
        _row(6, "assistant", "2026-06-14T12:31:40+00:00", tool_calls=[call],
             tool_results=[{"tool_call_id": "call_x", "name": "x", "content": "{}", "success": True}]),
    ]
    stored = ["14/06/2026 21:30:00", "14/06/2026 21:31:10", "00:30:00", "00:31:40"]
    viewer.add_init_script(harness.FAKE_WEBSOCKET)
    seen = open_page(viewer, dashboard, f"/chat/{harness.SESSION}", stubs=harness.CDN_STUBS)
    settle(viewer, "document.querySelectorAll('#chatMessages .message').length === 4")
    assert viewer.evaluate(CHAT_TIMES) == stored

    # Five minutes later the same page shows the same times: they are not the time of loading.
    viewer.clock.set_fixed_time("2026-06-15T10:05:00Z")
    viewer.reload()
    settle(viewer, "document.querySelectorAll('#chatMessages .message').length === 4")
    assert viewer.evaluate(CHAT_TIMES) == stored

    # A message made in the page has no row yet: it shows the moment it is sent, and an answer
    # the moment it is complete, which is when its row is stored.
    settle(viewer, "window.__sockets.length > 0 && !!window.__sockets.at(-1).onmessage")
    viewer.fill("#chatInput", "a new question")
    viewer.click("#sendBtn")
    stream = "events => events.forEach(e => window.__sockets.at(-1).onmessage({ data: JSON.stringify(e) }))"
    viewer.evaluate(stream, [{"type": "stream_start"}, {"type": "content", "content": "an answer"}])
    assert viewer.evaluate(CHAT_TIMES) == stored + ["22:05:00", "22:05:00"]
    viewer.clock.set_fixed_time("2026-06-15T10:07:30Z")
    viewer.evaluate(stream, [{"type": "stream_end", "message_id": "m1", "model": "test/model"}])
    assert viewer.evaluate(CHAT_TIMES) == stored + ["22:05:00", "22:07:30"]
    assert seen.errors == []


# ── /knowledge-cache (S-15K) ─────────────────────────────────────────────────

def test_knowledge_page_is_named_for_the_queries_it_shows_and_holds_no_cache_figure(viewer, dashboard):
    dashboard.api.update({"/knowledge-graph/cache-analytics": {
        "period_hours": 24, "total_queries": 42, "entity_count": 7, "relation_count": 9, "query_timeline": [],
        "query_volume": [{"type": "search", "count": 42, "avg_results": 2.0}], "recent_queries": [],
        "query_sources": [{"source": "api", "count": 42}], "entity_types": [{"type": "skill", "count": 7}]}})
    seen = open_page(viewer, dashboard, "/knowledge-cache")
    settle(viewer, "document.getElementById('stat-total-queries').textContent === '42'")

    assert "Knowledge graph queries" in viewer.title()
    assert viewer.locator(".page-header h1").text_content() == "🕸️ Knowledge graph queries"
    assert [tab.get_attribute("data-tab") for tab in viewer.locator(".tab-btn").all()] == ["overview", "queries", "graph"]
    assert viewer.locator("#panel-cache, #stat-hit-rate, #stat-cached-items, #stat-evictions").count() == 0
    assert texts(viewer, "stat-entities", "stat-relations") == {"stat-entities": "7", "stat-relations": "9"}
    summary = viewer.locator("#graph-summary").text_content()
    assert "42 queries" in summary and "Cache" not in summary
    assert "/api/knowledge-graph/cache-analytics?hours=24" in seen.requests
    assert seen.errors == []


# ── /performance (S-15K) ─────────────────────────────────────────────────────

def test_performance_page_lists_the_runs_of_her_review_jobs_and_has_no_tasks_tab(viewer, dashboard):
    dashboard.api.update({
        "/performance/review-runs": {"jobs": ["six_hour_review"], "count": 1, "runs": [{
            "run_id": "r-1", "job_id": "six_hour_review", "state": "success", "error": None, "session_id": "s-1",
            "started_at": "2026-06-14T06:13:20+00:00", "ended_at": "2026-06-14T06:15:20+00:00",
            "closing_text": "<b>Review done</b>: one goal moved.",
            "period_start": "2026-06-14T00:13:20+00:00", "period_end": "2026-06-14T06:15:20+00:00",
            "tickets_closed": [{"ticket_id": "T-1", "title": "Ship it", "state": "done", "at": "2026-06-14T03:00:00+00:00"}],
            "tickets_blocked": []}]},
        "/performance": {"logs": [], "count": 0},
    })
    seen = open_page(viewer, dashboard, "/performance")
    settle(viewer, "document.getElementById('run-count').textContent === '1'")

    card = viewer.locator("#runs-list .performance-card")
    assert card.locator(".performance-period").text_content() == "six_hour_review — success"
    assert "<b>Review done</b>: one goal moved." in card.text_content() and card.locator("b").count() == 0
    assert "Tickets closed in its period (1)" in card.text_content() and "T-1 — Ship it (done, " in card.text_content()
    assert "Tickets blocked in its period (0)" in card.text_content()
    assert viewer.locator("#review-jobs").text_content().startswith("Review jobs stored: six_hour_review.")
    assert texts(viewer, "review-count", "tab-badge-reviews", "tab-badge-runs") == {
        "review-count": "0", "tab-badge-reviews": "0", "tab-badge-runs": "1"}
    assert viewer.locator(".tab-btn").count() == 2 and "Tasks" not in viewer.locator(".tabs").text_content()
    assert not [request for request in seen.requests if request.startswith("/api/tasks")]
    assert seen.errors == []


# ── /memory-cache ────────────────────────────────────────────────────────────

def _cache_answer(hours):
    tier = {"size": 1, "maxsize": 10, "hits": 1, "misses": 1, "evictions": 0, "hit_rate": 0.5, "ttl_seconds": 60}
    return {"/memory-cache/analytics": {
        "period_hours": hours,
        # The cache started 27 hours 46 minutes before NOW: 14 June, 18:13 for the viewer.
        "cache_stats": {"total_hits": 500, "total_misses": 1500, "total_items": 600, "overall_hit_rate": 0.25,
                        "uptime_seconds": 100000, "started_at": "2026-06-14T06:13:20+00:00",
                        "embedding_cache": tier, "semantic_cache": tier, "graph_cache": tier},
        "memory_totals": {"semantic": 100, "working": 3, "kv": 1, "thought": 46, "lesson": 0, "total": 150},
        "category_distribution": [{"category": name, "count": 1} for name in "abcdefgh"],
    }}


def test_memory_cache_page_shows_the_counters_of_each_process_and_since_when(viewer, dashboard):
    """S-15K: the API after a restart (its snapshot), the engine that wrote no row yet, and their sum."""
    answer = _cache_answer(24)
    counters = {"total_hits": 500, "total_misses": 1500, "total_items": 600, "hit_rate": 0.25}
    answer["/memory-cache/analytics"].update(cache_stats_source="snapshot", totals={**counters, "processes": ["api"]}, processes=[
        {"process": "api", "source": "snapshot", "started_at": "2026-06-14T06:13:20+00:00", "as_of": "2026-06-14T07:13:20+00:00", **counters},
        {"process": "engine", "source": "not_available", "started_at": None, "as_of": None,
         "total_hits": None, "total_misses": None, "total_items": None, "hit_rate": None}])
    dashboard.api.update(answer)
    seen = open_page(viewer, dashboard, "/memory-cache")
    settle(viewer, "document.querySelectorAll('#process-rows tr').length === 3")

    rows = [row.locator("td").all_text_contents() for row in viewer.locator("#process-rows tr").all()]
    assert rows[0] == ["API (dashboard chats)", "snapshot", "14/06/2026 18:13:20", "14/06/2026 19:13:20", "500", "1,500", "25.0%", "600"]
    assert rows[1] == ["Engine (scheduled sessions)"] + ["not available"] * 7
    assert rows[2] == ["Sum", "", "", "", "500", "1,500", "25.0%", "600"]
    assert viewer.locator("#uptime-badge").text_content() == (
        "Snapshot of the API process before its restart — counters since 14/06/2026 18:13:20")
    assert seen.errors == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_memory_cache_page_says_created_in_the_period_not_total(viewer, dashboard, theme):
    dashboard.api.update(_cache_answer(24))
    seen = open_page(viewer, dashboard, "/memory-cache", theme)
    settle(viewer, "document.getElementById('stat-total-memories').textContent === '150'")

    card = viewer.locator(".stat-card", has=viewer.locator("#stat-total-memories"))
    assert card.locator("h4").text_content() == "Memories Created"
    assert texts(viewer, "stat-total-memories-sub", "store-total", "store-period", "uptime-badge") == {
        "stat-total-memories-sub": "in the last 24 h", "store-total": "150",
        "store-period": "Rows created in the last 24 h, by store.",
        "uptime-badge": "Cache uptime: 27h 46m — since 14/06/2026 18:13:20"}
    summary = " ".join(viewer.locator("#summary-text").text_content().split())
    assert summary.startswith("150 memories were created in the last 24 h, all stores together; the semantic ones fall into 8 categories.")
    assert "store contains" not in summary and "Total Memories" not in viewer.content()

    # Another period: the labels follow the period the answer states.
    dashboard.api.update(_cache_answer(72))
    viewer.select_option("#hours-filter", "72")
    settle(viewer, "document.getElementById('stat-total-memories-sub').textContent === 'in the last 72 h'")
    assert "/api/memory-cache/analytics?hours=72" in seen.requests
    viewer.click(".tab-btn[data-tab='store']")
    assert viewer.locator("#store-period").text_content() == "Rows created in the last 72 h, by store."
    assert viewer.evaluate(CONTRAST, "#store-period") >= 4.5
    assert seen.errors == []


# ── /models, the Usage tab (it was /model-usage) ─────────────────────────────

USAGE_API = {
    "/model-usage/stats": {"period_hours": 24, "total_requests": 1000, "total_tokens": 2500000, "total_cost": 0.0,
                           "avg_latency_ms": 4200, "success_rate": 99.0, "by_model": [], "sources": {}},
    "/skills/insights": {"hours": 24, "summary": {"total_invocations": 900, "success_rate": 0.0, "avg_duration_ms": 45.6,
                                                    "total_tokens": 0, "unique_skills": 2},
                         "by_skill": [{"skill_name": "api_client", "invocations": 800, "avg_duration_ms": 16.2,
                                       "successes": 0, "failures": 800}], "recent_invocations": []},
    "/model-usage": {"items": [], "total": 0, "page": 1, "limit": 50, "pages": 0},
}


def test_model_usage_page_shows_the_skill_average_under_its_name_and_no_derived_figure(viewer, dashboard):
    dashboard.api.update(USAGE_API)
    seen = open_page(viewer, dashboard, "/models")
    settle(viewer, "document.getElementById('stat-latency').textContent !== '-'")

    assert viewer.locator(".stat-card", has=viewer.locator("#stat-latency")).locator("h4").text_content() == "Avg Skill Latency"
    # 46 ms is the skills' average; 4200 ms, shown under this title before, is the model calls'.
    assert texts(viewer, "stat-latency", "stat-latency-sub", "skill-stat-success") == {
        "stat-latency": "46ms", "stat-latency-sub": "LLM calls: 4200ms", "skill-stat-success": "0%"}
    # Skill, calls, average, minimum, maximum, success. 10 ms and 29 ms stood in the two columns:
    # half the average (at least 10) and 1.8 times the average.
    assert [cell.strip() for cell in viewer.locator("#skill-summary-body td").all_text_contents()] == [
        "⚡ api_client", "800", "16ms", "not available", "not available", "0%"]
    assert seen.errors == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_model_usage_page_gives_no_average_and_no_rate_for_a_period_without_calls(viewer, dashboard, theme):
    quiet = {"total_invocations": 0, "success_rate": 0.0, "avg_duration_ms": 0.0, "total_tokens": 0, "unique_skills": 0}
    dashboard.api.update({**USAGE_API, "/skills/insights": {"hours": 24, "summary": quiet, "by_skill": []},
                          "/model-usage/stats": {**USAGE_API["/model-usage/stats"], "total_requests": 0, "avg_latency_ms": 0}})
    seen = open_page(viewer, dashboard, "/models", theme)
    settle(viewer, "document.getElementById('stat-latency').textContent !== '-'")

    assert texts(viewer, "stat-latency", "stat-latency-sub", "skill-stat-success") == {
        "stat-latency": "not available", "stat-latency-sub": "LLM calls: not available", "skill-stat-success": "not available"}
    assert viewer.evaluate(CONTRAST, "#stat-latency") >= 4.5
    assert seen.errors == []


# ── /operations/allowance/ ───────────────────────────────────────────────────

ALLOWANCE_FIGURES = ("allowance-limit", "allowance-used", "allowance-basis", "allowance-hers-now", "allowance-hers-today",
                     "allowance-blocked-until", "allowance-reset-at", "allowance-enforce")
STATUS_TABLES = ("allowance-reserves", "jobs-not-run", "runs-not-done")


def test_allowance_page_labels_every_figure_and_types_no_number_and_no_markup(dashboard):
    html = dashboard.client.get("/operations/allowance/").get_data(as_text=True)
    page = html[html.index('<main id="main-content">'):html.index("</main>")]
    jobs = dashboard.client.get("/operations/failed-jobs/").get_data(as_text=True)

    # Each figure stands behind the label that says what it is, and starts empty: the page types no number.
    for name in ALLOWANCE_FIGURES:
        assert re.search(rf'<dt>[^<]+</dt>\s*<dd id="{name}">-</dd>', page), name
    assert not re.search(r">\s*\d", page)
    assert [f'<tbody id="{body}"></tbody>' in page for body in STATUS_TABLES] == [True, False, False]
    assert [f'<tbody id="{body}"></tbody>' in jobs for body in STATUS_TABLES] == [False, True, True]
    # What the API answers goes on the page as text: neither the page nor the shared script writes markup.
    assert "/static/js/operator-status.js?v=" in html
    for written in (STATIC / "js" / "operator-status.js", STATIC.parent / "templates" / "engine_allowance.html"):
        assert "innerHTML" not in written.read_text(encoding="utf-8")


ALLOWANCE_API = {
    "/engine/allowance": {
        "enforce": True, "limit": 1000, "basis": "provider", "used": 420, "remaining": 580, "blocked_until": None,
        "reset_at": "2026-06-16T00:00:00Z", "start": True, "text": "Yours now: 37 requests; 437 are still yours today.",
        "reserves": {"operator_chat": {"share": 0.1, "size": 100, "used": 7}, "operator_jobs": {"share": 0.05, "size": 50, "used": 0}},
        "agent": {"share": 850, "spent": 413, "left_now": 37, "left_today": 437}},
    "/engine/cron": {"total": 3, "scheduler_running": True, "jobs": [
        {"id": "j1", "name": "social_post", "last_status": "failed", "last_run_at": None, "run_count": 12, "fail_count": 5,
         "last_error": "All configured LLM candidates are in quota cooldown"},
        {"id": "j2", "name": "work_cycle", "last_status": "skipped", "last_error": "Allowance: cycle not started."},
        {"id": "j3", "name": "memory_sync", "last_status": "success", "last_error": None, "run_count": 40, "fail_count": 0}]},
    # An API that has not been restarted ignores the status filter and answers the healthy rows too.
    "/heartbeat": {"count": 3, "heartbeats": [
        {"job_name": "social_post", "status": "error", "details": {"raw": "Timeout after 300s"}, "executed_at": None},
        {"job_name": "work_cycle", "status": "skipped", "details": {"raw": "Allowance: cycle not started."}},
        {"job_name": "memory_sync", "status": "success", "details": {}}]},
}
ALLOWANCE_LOADED = "document.getElementById('status-read-at').textContent !== '-'"
TABLE_ROWS = "id => [...document.querySelectorAll('#' + id + ' tr')].map(row => [...row.children].map(cell => cell.textContent))"


def test_allowance_page_shows_the_figures_of_the_api_and_each_job_that_did_not_run_with_its_reason(viewer, dashboard):
    dashboard.api.update(ALLOWANCE_API)
    seen = open_page(viewer, dashboard, "/operations/allowance/")
    settle(viewer, ALLOWANCE_LOADED)

    assert texts(viewer, *ALLOWANCE_FIGURES, "allowance-text") == {
        "allowance-limit": "1000", "allowance-used": "420", "allowance-basis": "provider", "allowance-hers-now": "37",
        "allowance-hers-today": "437", "allowance-blocked-until": "not blocked",
        # Midnight UTC is noon for the viewer.
        "allowance-reset-at": "16/06/2026, 12:00:00", "allowance-enforce": "on",
        "allowance-text": "Yours now: 37 requests; 437 are still yours today."}
    assert viewer.evaluate(TABLE_ROWS, "allowance-reserves") == [["operator chat", "7", "100"], ["operator jobs", "0", "50"]]
    seen_jobs = open_page(viewer, dashboard, "/operations/failed-jobs/")
    settle(viewer, ALLOWANCE_LOADED)
    assert viewer.evaluate(TABLE_ROWS, "jobs-not-run") == [
        ["social_post", "failed", "All configured LLM candidates are in quota cooldown", "not available", "5 of 12"],
        ["work_cycle", "skipped", "Allowance: cycle not started.", "not available", "not available"]]
    assert viewer.evaluate(TABLE_ROWS, "runs-not-done") == [
        ["not available", "social_post", "error", "Timeout after 300s"],
        ["not available", "work_cycle", "skipped", "Allowance: cycle not started."]]

    assert "/api/heartbeat?status=error,skipped&limit=20" in seen_jobs.requests
    assert {call["method"] for call in dashboard.sent} == {"GET"}
    for call in dashboard.sent:
        assert call["headers"].get("X-API-Key") == STANDARD and ADMIN not in call["headers"].values()
    assert seen.errors == []


@pytest.mark.parametrize("width", [1440, 948, 375])
def test_allowance_job_columns_remain_readable_with_a_long_error(viewer, dashboard, width):
    viewer.set_viewport_size({"width": width, "height": 900})
    reason = "Timeout after 60s: " + "x" * 1000 + "<img src=x onerror=window.__xss=1>"
    cron = {"jobs": [{
        "name": "database_maintenance", "last_status": "failed",
        "last_error": reason,
        "last_run_at": "2026-06-15T10:00:00Z", "fail_count": 3, "run_count": 6,
    }]}
    dashboard.api.update({
        **ALLOWANCE_API, "/engine/cron": cron,
        "/heartbeat": {"heartbeats": [{"job_name": "database_maintenance", "status": "error",
                                       "details": {"raw": reason}}]},
    })
    seen = open_page(viewer, dashboard, "/operations/failed-jobs/")
    settle(viewer, ALLOWANCE_LOADED)

    table = viewer.locator("#jobs-not-run").locator("..")
    widths = table.locator("thead th").evaluate_all(
        "cells => cells.map(cell => cell.getBoundingClientRect().width)"
    )
    assert all(actual >= minimum for actual, minimum in zip(widths, [140, 95, 220, 140, 70]))
    assert table.locator("thead").evaluate("(el) => el.getBoundingClientRect().height") < 75
    for selector, column in [("#jobs-not-run", 2), ("#runs-not-done", 3)]:
        cell = viewer.locator(f"{selector} tr").first.locator("td").nth(column)
        assert cell.bounding_box()["height"] < 180
        details = cell.locator("details")
        assert details.count() == 1 and not details.locator("pre").is_visible()
        details.locator("summary").click()
        assert details.locator("pre").text_content() == reason
        assert details.locator("pre").evaluate("(el) => el.scrollHeight > el.clientHeight")
        assert cell.locator("img").count() == 0
    if width == 375:
        assert table.evaluate("(el) => el.parentElement.scrollWidth > el.parentElement.clientWidth")
    assert seen.errors == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_allowance_page_says_not_available_where_the_api_answers_no_figure(viewer, dashboard, theme):
    seen = open_page(viewer, dashboard, "/operations/allowance/", theme)
    settle(viewer, ALLOWANCE_LOADED)

    assert set(texts(viewer, *ALLOWANCE_FIGURES, "allowance-text").values()) == {"not available"}
    assert viewer.evaluate(TABLE_ROWS, "allowance-reserves") == [["not available"]]
    for words in ("#allowance-limit", ".status-table th", ".status-figures dt"):
        assert viewer.evaluate(CONTRAST, words) >= 4.5
    assert seen.errors == []

    seen = open_page(viewer, dashboard, "/operations/failed-jobs/", theme)
    settle(viewer, ALLOWANCE_LOADED)
    assert [viewer.evaluate(TABLE_ROWS, body) for body in STATUS_TABLES[1:]] == [[["not available"]]] * 2
    for words in ("#jobs-not-run td", ".status-table th"):
        assert viewer.evaluate(CONTRAST, words) >= 4.5
    assert seen.errors == []


# ── / (home) ─────────────────────────────────────────────────────────────────

HOME_API = {
    "/health": {"status": "healthy", "database": "connected"},
    "/status": {"postgres": {"status": "up"}, "litellm": {"status": "up"}, "ollama": {"status": "down"},
                "grafana": {"status": "down", "optional": True}},
    "/model-usage/stats": {"period_hours": 24, "total_requests": 1000},
    "/proposals": {"items": [], "total": 25, "page": 1, "limit": 1, "pages": 25},
    # Two entries still wait; the queue keeps what was decided as well.
    "/digests/consent-queue": {"total": 3, "waiting": [
        {"status": "pending_human_consent", "tool": "a"}, {"status": "pending_human_consent", "tool": "b"}, {"status": "done"}]},
    "/activities/timeline": [{"day": "2026-06-14", "count": 12}, {"day": "2026-06-15", "count": 34}],
    # The newest row is a heartbeat: the pulse of the scheduler is not what she did.
    "/activities": {"items": [{"id": "a0", "action": "heartbeat", "created_at": "2026-06-15T09:59:00+00:00",
                               "description": "{'timestamp': '2026-06-15T09:59:00', 'subsystems': {'soul': True}}"},
                              {"id": "a1", "action": "goal_work", "description": "worked on a goal",
                               "created_at": "2026-06-15T09:15:00+00:00"}]},
    "/thoughts": {"items": []}, "/memories": {"items": []},
}
HOME_FIGURES = ("home-api-status", "home-database", "home-services-up", "home-scheduler", "home-hers-now",
                "home-blocked-until", "home-activities-day", "home-model-requests", "home-latest-activity",
                "home-latest-activity-at", "home-proposals-waiting", "home-consent-queue", "home-jobs-failed",
                "home-jobs-skipped")


def test_home_asks_the_three_questions_first_and_types_no_answer(dashboard):
    html = dashboard.client.get("/").get_data(as_text=True)
    page = html[html.index('<main id="main-content">'):html.index("</main>")]

    # The three questions stand above everything else the page counts.
    places = [page.index(question) for question in ("Is she healthy?", "What did she do?", "What needs you?")]
    assert places == sorted(places) and places[-1] < page.index('class="stats-grid"')
    # Each answer stands behind its label and starts empty: none is typed in the template.
    for name in HOME_FIGURES:
        assert re.search(rf'</dt>\s*<dd id="{name}">-</dd>', page), name
    # The status card read ONLINE whatever the API said (Review 5, finding 8).
    assert "ONLINE</span>" not in page and '<span class="stat-value" id="stat-status">-</span>' in page
    # What needs the operator leads to the page where it is decided, or explained.
    assert page.count('<a href="/proposals">') == 1 and page.count('<a href="/operations/failed-jobs/">') == 2
    assert "/static/js/operator-status.js?v=" in html


def test_home_answers_the_three_questions_from_the_routes_that_hold_them(viewer, dashboard):
    dashboard.api.update({**ALLOWANCE_API, **HOME_API})
    seen = open_page(viewer, dashboard, "/")
    settle(viewer, "!['home-jobs-failed', 'home-latest-activity'].some(id => document.getElementById(id).textContent === '-')")

    assert texts(viewer, *HOME_FIGURES, "stat-status", "home-activity-day", "home-requests-period") == {
        # Is she healthy: ollama is required and down, grafana is optional.
        "home-api-status": "healthy", "home-database": "connected", "home-services-up": "2 of 3",
        "home-scheduler": "running", "home-hers-now": "37", "home-blocked-until": "not blocked", "stat-status": "HEALTHY",
        # What did she do: the latest day the timeline reports, the period the usage route states.
        "home-activity-day": "2026-06-15", "home-activities-day": "34", "home-requests-period": ", last 24 h",
        "home-model-requests": "1000", "home-latest-activity": "goal_work: worked on a goal",
        "home-latest-activity-at": "15/06/2026, 21:15:00",
        # What needs the operator.
        "home-proposals-waiting": "25", "home-consent-queue": "2", "home-jobs-failed": "1", "home-jobs-skipped": "1"}
    assert viewer.evaluate("[...document.querySelectorAll('dd.problem')].map(cell => cell.id)") == [
        "home-services-up", "home-jobs-failed"]
    # The three questions carry the colours of the panel "Now" (the owner, 19 December): what is well in
    # the good colour, what is wrong in the bad one, what waits for her in the warning one.
    tones = viewer.evaluate("""ids => Object.fromEntries(ids.map(id => [id,
        [...document.getElementById(id).classList].filter(name => name.startsWith('figure-')).join(' ')]))""",
        ["home-api-status", "home-database", "home-services-up", "home-proposals-waiting", "home-consent-queue",
         "home-jobs-failed", "home-jobs-skipped", "home-hers-now"])
    assert tones == {
        "home-api-status": "figure-good", "home-database": "figure-good", "home-services-up": "figure-bad",
        "home-proposals-waiting": "figure-warn", "home-consent-queue": "figure-warn", "home-jobs-failed": "figure-bad",
        "home-jobs-skipped": "figure-warn", "home-hers-now": "figure-live"}
    assert "/api/proposals?status=proposed&per_page=1&lean=true" in seen.requests
    assert len([request for request in seen.requests if request == "/api/status"]) == 2   # the header's and the page's
    assert {call["method"] for call in dashboard.sent} == {"GET"}
    assert seen.errors == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_home_says_not_available_for_every_answer_the_api_does_not_give(viewer, dashboard, theme):
    dashboard.api.update({"/thoughts": {"items": []}, "/memories": {"items": []}, "/activities": {"items": []}})
    seen = open_page(viewer, dashboard, "/", theme)
    settle(viewer, "!['home-jobs-failed', 'home-latest-activity'].some(id => document.getElementById(id).textContent === '-')")

    assert set(texts(viewer, *HOME_FIGURES, "stat-status").values()) == {"not available"}
    assert viewer.evaluate("document.querySelectorAll('dd.problem').length") == 0
    for words in ("#home-api-status", ".home-questions dt", ".home-questions dt a"):
        assert viewer.evaluate(CONTRAST, words) >= 4.5
    assert seen.errors == []


def test_home_reads_the_consent_queue_from_its_route_and_cuts_the_latest_work_to_one_line():
    script = (STATIC / "js" / "operator-status.js").read_text(encoding="utf-8")
    assert "'/digests/consent-queue'" in script and "/memories/" not in script
    home = (STATIC.parent / "templates" / "index.html").read_text(encoding="utf-8")
    assert "latestWork(rows)" in home and "ACTIVITY_LINE_CHARS = 90" in home and "rows[0]" not in home


@pytest.mark.parametrize("width", [1440, 390])
def test_home_labels_keep_their_width_beside_a_long_value_and_the_latest_work_is_one_short_line(viewer, dashboard, width):
    work = {"id": "a1", "action": "goal_work", "skill": "goals", "description": "closed a stale ticket\n" * 30,
            "created_at": "2026-06-15T09:15:00+00:00"}
    dashboard.api.update({**ALLOWANCE_API, **HOME_API, "/activities": {"items": [HOME_API["/activities"]["items"][0], work]},
                          "/engine/allowance": {"agent": {"left_now": 37}, "blocked_until": "2026-06-15T18:00:00+00:00"}})
    viewer.set_viewport_size({"width": width, "height": 900})
    seen = open_page(viewer, dashboard, "/")
    settle(viewer, "!['home-jobs-failed', 'home-latest-activity'].some(id => document.getElementById(id).textContent === '-')")

    line = texts(viewer, "home-latest-activity")["home-latest-activity"]
    assert line.startswith("goal_work (skill goals): closed a stale ticket closed") and line.endswith("…") and len(line) == 90
    # No label is squeezed to a word a line by the value beside it: each keeps half of its list.
    assert viewer.evaluate("""Math.min(...[...document.querySelectorAll('.home-questions dt')]
        .map(label => label.getBoundingClientRect().width / label.parentElement.clientWidth))""") >= 0.49
    assert viewer.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert seen.errors == []


def test_home_says_not_available_when_the_newest_rows_are_all_heartbeats(viewer, dashboard):
    dashboard.api.update({**HOME_API, "/activities": {"items": [HOME_API["/activities"]["items"][0]] * 3}})
    open_page(viewer, dashboard, "/")
    settle(viewer, "document.getElementById('home-latest-activity').textContent !== '-'")
    assert texts(viewer, "home-latest-activity", "home-latest-activity-at") == {
        "home-latest-activity": "not available", "home-latest-activity-at": "not available"}


# ── / (home): the first row and the figures of the Operations Hub (14-W) ─────

HEADLINE = ("home-head-health", "home-head-hers-now", "home-head-proposals", "home-head-consent", "home-head-messages",
            "home-head-cron-runs", "home-head-skill-errors", "home-head-tokens", "home-head-latency", "home-head-db-size")
HEADLINE_LOADED = """!['home-head-db-size', 'home-ticket-activity-note', 'home-latest-activity']
    .some(id => document.getElementById(id).textContent === '-') && document.getElementById('home-tickets-by-state').children.length > 0"""
ALL_TEXTS = "selector => [...document.querySelectorAll(selector)].map(element => element.textContent.trim())"
BOX = "selector => { const box = document.querySelector(selector).getBoundingClientRect(); return [box.left, box.top, box.right, box.bottom]; }"
TICKET_CATALOG = {"states": {"later": {"label": "Kept for later", "colour": "#3fb950", "order": 2},
                             "now": {"label": "Worked on now", "colour": "#d29922", "order": 1}}}
TICKET_ACTIVITY = {"days": 2, "states": ["now", "later"], "total": 6, "note": "UTC days, as the API counts them.",
                   "by_day": {"2026-06-14": {"later": 1}, "2026-06-15": {"now": 3, "later": 2}}}
ACTIVITY_DRAWN = {"labels": ["2026-06-14", "2026-06-15"], "datasets": [
    {"label": "Worked on now", "data": [0, 3], "backgroundColor": "#d29922", "borderWidth": 0, "borderRadius": 2},
    {"label": "Kept for later", "data": [1, 2], "backgroundColor": "#3fb950", "borderWidth": 0, "borderRadius": 2}]}
HEADLINE_API = {**HUB_API, "/tickets/metadata": TICKET_CATALOG, "/tickets/activity": TICKET_ACTIVITY,
                "/tickets/board": {"by_state": {"now": 3, "later": 4}, "total": 7}}


def test_home_opens_with_the_headline_figures_beside_the_ticket_activity_and_the_flow_under_them(viewer, dashboard):
    dashboard.api.update({**ALLOWANCE_API, **HOME_API, **HEADLINE_API})
    viewer.set_viewport_size({"width": 1440, "height": 900})
    seen = open_page(viewer, dashboard, "/")
    settle(viewer, HEADLINE_LOADED)

    # Her health, what is hers, what waits; then the Quick Stats of the hub, each from its route.
    assert texts(viewer, *HEADLINE) == {
        "home-head-health": "healthy", "home-head-hers-now": "37", "home-head-proposals": "25", "home-head-consent": "2",
        "home-head-messages": "3,500", "home-head-cron-runs": "not available", "home-head-skill-errors": "6",
        "home-head-tokens": "2.5 M", "home-head-latency": "4.2 s", "home-head-db-size": "not available"}
    assert viewer.evaluate(ALL_TEXTS, ".home-headline dt") == [
        "Her health (API status)", "Model requests that are hers now", "Proposals that wait for the operator",
        "Actions that wait for consent", "Worked on now", "Kept for later", "Messages (all sessions)", "Cron runs today",
        "Skill errors, last 24 h", "Tokens, last 24 h", "Average model latency, last 24 h", "Database size"]
    assert viewer.evaluate(ALL_TEXTS, "#home-tickets-by-state dd") == ["3", "4"]
    # The chart is the answer of GET /tickets/activity under the names and colours of the catalog.
    assert viewer.evaluate("window.__charts['home-ticket-activity']") == ACTIVITY_DRAWN
    assert texts(viewer, "home-ticket-activity-note") == {"home-ticket-activity-note": TICKET_ACTIVITY["note"]}
    # The panel on the left, the chart beside it, the flow at full width beneath, then the three blocks.
    panel, chart, flow, blocks = (viewer.evaluate(BOX, selector) for selector in (
        ".home-headline", ".home-activity", "#flow", ".home-questions"))
    assert panel[2] <= chart[0] and abs(panel[1] - chart[1]) < 1
    assert flow[1] >= max(panel[3], chart[3]) and blocks[1] >= flow[3]
    assert flow[0] <= panel[0] + 1 and flow[2] >= chart[2] - 1
    # The link cards of the hub joined Quick Access; Agents leads to the agent manager.
    assert viewer.evaluate("[...document.querySelectorAll('.quick-links a.link-card')].map(a => a.getAttribute('href'))") == [
        "/activities", "/creative-pulse", "/thoughts", "/search", "/chat/", "/operations/cron/", "/agent-manager",
        "/operations/health/", "/models", "/skills"]
    assert {call["method"] for call in dashboard.sent} == {"GET"}
    for call in dashboard.sent:
        assert call["headers"].get("X-API-Key") == STANDARD and "x-operator-key" not in {name.lower() for name in call["headers"]}
    assert seen.errors == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_home_stacks_on_a_phone_and_says_not_available_for_each_headline_figure_the_api_does_not_give(viewer, dashboard, theme):
    dashboard.api.update({"/thoughts": {"items": []}, "/memories": {"items": []}, "/activities": {"items": []}})
    viewer.set_viewport_size({"width": 390, "height": 900})
    seen = open_page(viewer, dashboard, "/", theme)
    settle(viewer, HEADLINE_LOADED)

    assert set(texts(viewer, *HEADLINE).values()) == {"not available"}
    assert viewer.evaluate(ALL_TEXTS, "#home-tickets-by-state > *") == ["not available"]
    assert texts(viewer, "home-ticket-activity-note") == {"home-ticket-activity-note": "The activity of the tickets is not available."}
    assert viewer.evaluate("[document.getElementById('home-ticket-activity').hidden, Object.keys(window.__charts)]") == [True, []]
    panel, chart, flow = (viewer.evaluate(BOX, selector) for selector in (".home-headline", ".home-activity", "#flow"))
    assert chart[1] >= panel[3] and flow[1] >= chart[3]
    assert viewer.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    for words in ("#home-head-health", ".home-headline dt", ".home-headline dt a"):
        assert viewer.evaluate(CONTRAST, words) >= 4.5, words
    assert seen.errors == []


# 15-H: the two figures GET /stats holds, figures that read well, and the colours of the panel.
STORED_API = {"/stats": {
    "activities_count": 9001, "thoughts_count": 9002, "memories_count": 9003, "last_activity": None,
    "cron_runs_today": {"since": "2026-06-15T00:00:00+00:00", "total": 46,
                        "by_outcome": {"success": 40, "failed": 2, "skipped": 3, "open": 1, "cut": 0}},
    "database_size_bytes": 1288490188}}
CLASSES = "selector => [...document.querySelectorAll(selector)].map(element => [element.textContent, element.className])"
COLOUR = "selector => getComputedStyle(document.querySelector(selector)).color"
ACCENT_SURFACE = "rgb(91, 94, 238)"  # --accent-solid


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_home_shows_the_runs_of_today_and_the_size_of_the_database_and_each_figure_in_the_colour_of_what_it_says(viewer, dashboard, theme):
    dashboard.api.update({**ALLOWANCE_API, **HOME_API, **HEADLINE_API, **STORED_API})
    viewer.set_viewport_size({"width": 1440, "height": 900})
    seen = open_page(viewer, dashboard, "/", theme)
    settle(viewer, HEADLINE_LOADED)
    settle(viewer, "document.getElementById('home-head-db-size').textContent !== '-'")

    assert texts(viewer, "home-head-db-size", "home-head-cron-runs", "home-head-tokens", "home-head-latency", "home-head-messages") == {
        "home-head-db-size": "1.2 GB", "home-head-cron-runs": "46 40 success · 2 failed · 3 skipped · 1 open",
        "home-head-tokens": "2.5 M", "home-head-latency": "4.2 s", "home-head-messages": "3,500"}
    # A shorter form keeps the whole number in its title.
    assert viewer.evaluate("['home-head-db-size', 'home-head-tokens', 'home-head-latency'].map(id => document.getElementById(id).title)") == [
        "1,288,490,188 bytes", "2,500,000", "4,200 ms"]
    assert viewer.evaluate("""[formatFigure(53524642), formatFigure(53524642, 'compact'), formatFigure(999999, 'compact'),
        formatFigure(17934, 'ms'), formatFigure(850, 'ms'), formatFigure(5 * 1024 * 1024, 'bytes'), formatFigure(null),
        waitingTone(0), waitingTone(3)]""") == [
        "53,524,642", "53.5 M", "999,999", "17.9 s", "850 ms", "5.0 MB", "not available", "zero", "warn"]
    # Health in its state colour, what waits for the operator in the warning colour, a failed run in the danger colour.
    assert viewer.evaluate(CLASSES, "#home-head-health, #home-head-proposals, #home-head-consent, #home-head-skill-errors, #home-head-hers-now") == [
        ["healthy", "figure-light figure-good"], ["37", "figure-live"], ["25", "figure-warn"], ["2", "figure-warn"], ["6", "figure-warn"]]
    assert viewer.evaluate(CLASSES, "#home-head-cron-runs span") == [
        ["46", "figure-live"], ["40 success", "figure-zero"], ["2 failed", "figure-bad"], ["3 skipped", "figure-warn"], ["1 open", "figure-zero"]]
    white = viewer.evaluate(COLOUR, ".home-headline h2")
    coloured = ["#home-head-health", "#home-head-proposals", "#home-head-hers-now", "#home-head-db-size",
                "#home-head-cron-runs .figure-bad", "#home-head-cron-runs .figure-warn", "#home-head-cron-runs .figure-zero"]
    assert len({viewer.evaluate(COLOUR, selector) for selector in coloured} - {white}) == 5
    for selector in (*coloured, "#home-tickets-by-state .ticket-state", "#home-tickets-by-state dd"):
        assert viewer.evaluate(CONTRAST, selector) >= 4.5, selector
    # Each state that holds a ticket has its part of the bar, in the colour the catalog gives it.
    bar = viewer.evaluate("[...document.querySelectorAll('#home-state-bar span')].map(part => [part.title, getComputedStyle(part).backgroundColor])")
    assert [title for title, _ in bar] == ["Worked on now: 3", "Kept for later: 4"] and bar[1][1] == "rgb(63, 185, 80)"
    # Beside its name each state has the dot and the ring of that colour, as on the ticket board.
    assert viewer.evaluate("""(chip => [getComputedStyle(chip, '::before').backgroundColor, getComputedStyle(chip).boxShadow.slice(0, 16)])(
        document.querySelectorAll('#home-tickets-by-state .ticket-state')[1])""") == ["rgb(63, 185, 80)", "rgb(63, 185, 80)"]
    assert viewer.evaluate("document.documentElement.scrollWidth <= window.innerWidth") and seen.errors == []


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("path, current", [
    ("/models", ".models-tab.active"), ("/tickets", ".tickets-views button[aria-pressed='true']")])
def test_the_tab_that_is_shown_is_white_on_the_accent_and_reads_in_both_themes(viewer, dashboard, path, current, theme):
    open_page(viewer, dashboard, path, theme)
    viewer.wait_for_selector(current)
    shown = [current, *([".family-tab[aria-current='page']"] if viewer.locator(".family-tab[aria-current='page']").count() else [])]
    for selector in shown:
        assert viewer.evaluate("selector => getComputedStyle(document.querySelector(selector)).backgroundColor", selector) == ACCENT_SURFACE
        assert viewer.evaluate(CONTRAST, selector) >= 4.5, selector


def test_home_never_shows_a_record_written_out_as_the_latest_activity(viewer, dashboard):
    work = {"id": "a2", "action": "cron_execution", "details": {"job_name": "six_hour_review"},
            "description": "{'job': 'six_hour_review', 'result': {'ok': True}}", "created_at": "2026-06-15T09:30:00+00:00"}
    dashboard.api.update({**HOME_API, "/activities": {"items": [HOME_API["/activities"]["items"][0], work]}})
    open_page(viewer, dashboard, "/")
    settle(viewer, "document.getElementById('home-latest-activity').textContent !== '-'")
    assert texts(viewer, "home-latest-activity") == {"home-latest-activity": "cron_execution (job six_hour_review)"}


def test_home_shows_the_time_of_each_row_and_the_date_of_the_last_activity(viewer, dashboard):
    dashboard.api.update({
        "/stats": {"activities_count": 9001, "thoughts_count": 9002, "memories_count": 9003,
                   "last_activity": "2026-06-13T20:05:11+00:00"},
        # The route names a thought's time `timestamp`; an activity row may have no time at all.
        "/thoughts": {"items": [{"id": "t1", "category": "reflection", "content": "a thought",
                                 "timestamp": "2026-06-15T09:15:00+00:00"}]},
        "/activities": {"items": [{"id": "a1", "action": "goal_work", "description": "worked", "created_at": None}]},
        "/memories": {"items": [{"key": "k1", "category": "general", "value": {}, "updated_at": "2026-06-14T09:30:00+00:00"}]},
    })
    seen = open_page(viewer, dashboard, "/")
    settle(viewer, "document.querySelectorAll('.home-list-item').length === 3 && document.getElementById('stat-last').textContent !== '-'")

    lists = {name: viewer.locator(f"#home-recent-{name} .meta").text_content() for name in ("thoughts", "activities", "memories")}
    assert lists == {"thoughts": "reflection • 15/06/2026, 21:15:00", "activities": "worked • -",
                     "memories": "general • 14/06/2026, 21:30:00"}
    # 14 June, 08:05 for the viewer: a time alone would read as today.
    assert viewer.locator("#stat-last").text_content() == "14/06/2026 08:05:11"

    dashboard.api["/stats"]["last_activity"] = "2026-06-15T09:59:30+00:00"
    viewer.reload()
    settle(viewer, "document.getElementById('stat-last').textContent !== '-'")
    assert viewer.locator("#stat-last").text_content() == "21:59:30"
    assert seen.errors == []


# ── What the API answers is text, never markup ───────────────────────────────

MARKUP = "<img src=x onerror=window.__xss=1>"
MARKED = {
    "/operations/allowance/": ({
        "/engine/allowance": {"limit": MARKUP, "used": MARKUP, "basis": MARKUP, "text": MARKUP, "agent": {"left_now": MARKUP},
                              "reserves": {"operator_chat": {"used": MARKUP, "size": MARKUP}}},
    }, ALLOWANCE_LOADED, ["#allowance-limit", "#allowance-text", "#allowance-reserves"]),
    "/operations/failed-jobs/": ({
        "/engine/cron": {"jobs": [{"name": MARKUP, "last_status": "failed", "last_error": MARKUP}]},
        "/heartbeat": {"heartbeats": [{"job_name": MARKUP, "status": "error", "details": {"raw": MARKUP}}]},
    }, ALLOWANCE_LOADED, ["#jobs-not-run", "#runs-not-done"]),
    "/sessions": ({**SESSIONS_API, "/engine/sessions/stats": {"ghost_sessions": MARKUP},
                   "/sessions/hourly": {"hours": MARKUP, "items": []}}, SESSIONS_LOADED, ["#stat-ghosts"]),
    "/memory-cache": ({"/memory-cache/analytics": {"period_hours": MARKUP, "memory_totals": {"total": 1}}},
                      "document.getElementById('stat-total-memories-sub').textContent !== ''",
                      ["#stat-total-memories-sub", "#summary-text", "#store-period"]),
    # A time is parsed before it is shown: whatever the answer holds, only a date can come out.
    "/": ({"/stats": {"last_activity": MARKUP}, "/thoughts": {"items": [{"content": "a thought", "timestamp": MARKUP}]}},
          "document.querySelectorAll('.home-list-item').length === 1", []),
    "/chat/": ([{"id": "row-1", "role": "user", "content": "message 1", "created_at": MARKUP}],
               "document.querySelectorAll('#chatMessages .message').length === 1", []),
}


@pytest.mark.parametrize("path", MARKED)
def test_markup_in_an_answer_is_shown_as_text_on_the_corrected_pages(viewer, dashboard, path):
    api, loaded, shown_as_text = MARKED[path]
    stubs = STUBS
    if path == "/chat/":
        harness = pytest.importorskip("tests.test_chat_activity_dom")
        path, stubs, api = f"/chat/{harness.SESSION}", harness.CDN_STUBS, {f"/engine/sessions/{harness.SESSION}/messages": api}
        viewer.add_init_script(harness.FAKE_WEBSOCKET)
    dashboard.api.update(api)
    open_page(viewer, dashboard, path, stubs=stubs)
    settle(viewer, loaded)
    viewer.wait_for_timeout(200)  # time for an injected image to fail and run its handler

    assert viewer.evaluate("[window.__xss, document.querySelectorAll('img[src=\"x\"]').length]") == [None, 0]
    for selector in shown_as_text:
        assert MARKUP in viewer.locator(selector).text_content()


# ── Every corrected page, without a browser ──────────────────────────────────

@pytest.mark.parametrize("path, title, heading", [
    ("/operations/allowance/", "Allowance", "<h1>Allowance</h1>"),
    ("/operations/failed-jobs/", "Failed Jobs", "<h1>Failed Jobs</h1>"),
    ("/sessions", "Agent Sessions", "<h1>💬 Agent Sessions</h1>"),
    ("/chat/", "Aria Chat", 'id="chatTitle"'),
    ("/memory-cache", "Memory Cache", "<h1>🧠 Memory Cache</h1>"),
    ("/models", "Models", "<h1>🤖 Models</h1>"),
    ("/", "Aria Blue - Home", "<h1>Aria Blue</h1>"),
    ("/memories", "Memories - Aria", "<h1>💾 Aria's Memories</h1>"),
])
def test_corrected_pages_keep_their_title_and_heading_and_hold_no_stronger_key(dashboard, path, title, heading):
    answer = dashboard.client.get(path)
    html = answer.get_data(as_text=True)

    assert answer.status_code == 200
    assert f"<title>{title}</title>" in html and html.count(heading) == 1
    assert ADMIN not in html


def test_memories_page_names_the_store_it_counts_and_the_page_its_categories_come_from(dashboard):
    html = dashboard.client.get("/memories").get_data(as_text=True)

    assert '<span class="stat-label">Key-Value Memories</span>' in html
    assert '<span class="stat-label">Categories on This Page</span>' in html
    assert "Total Memories" not in html


@pytest.mark.parametrize("path", ["engine/sessions/stats", "model-usage/stats", "models/available", "schedule",
                                  "engine/allowance", "engine/cron", "heartbeat", "health", "proposals",
                                  "memories/pending_consent_actions",
                                  "engine/agents", "skills/health/dashboard", "sessions/stats", "sessions/hourly",
                                  "memory-cache/analytics", "skills/insights", "thoughts",
                                  "memory-search", "memory-search/item"])
def test_routes_the_pages_read_get_the_standard_key_and_nothing_stronger(dashboard, path):
    assert dashboard.client.get(f"/api/{path}", headers={"X-API-Key": "sent-by-the-browser"}).status_code == 200
    [call] = dashboard.sent
    assert call["method"] == "GET" and call["url"].endswith(f"/{path}")
    assert call["headers"].get("X-API-Key") == STANDARD and ADMIN not in call["headers"].values()
    assert "x-operator-key" not in {name.lower() for name in call["headers"]}


# ── /memory-search: search, open an item, change nothing (S-188) ─────────────

MEMORY_HIT = {"type": "semantic_memory", "id": "11111111-1111-1111-1111-111111111111", "title": "NAS backup <b>plan</b>",
              "content": "The NAS backup runs on Sunday.", "category": "ops", "relevance": 0.82, "importance": 0.6,
              "source": "work_cycle", "created_at": "2026-06-01T10:00:00+00:00"}


def test_memory_search_page_only_reads_and_never_asks_for_an_access_to_be_counted(dashboard):
    html = dashboard.client.get("/memory-search").get_data(as_text=True)
    own = html[html.index("const STORE_SHARE"):]
    own = own[:own.index("</script>")]

    assert "Memory Search" in html and html.count("<h1>🔍 Unified Memory Search</h1>") == 1
    assert re.findall(r"fetch\(`\$\{API\}/([^?`]+)", own) == ["memory-search", "memory-search/item"]
    assert "touch_access" not in html and not re.search(r"method\s*:", own)  # two GETs, no parameter that writes
    assert "innerHTML" not in own  # what the API answers is set as text
    # Every control has a name and is reached by the keyboard: a labelled field and buttons.
    assert 'aria-label="Search memories"' in html and html.count('<button type="button" class="chip active"') == 6
    assert html.count('aria-pressed="true"') == 6 and "<span class=\"chip" not in html


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_memory_search_opens_an_item_whole_by_keyboard_and_asks_for_no_access_to_be_counted(viewer, dashboard, theme):
    dashboard.api["/memory-search"] = {"query": "nas", "total": 2, "by_type": {},
                                       "results": [MEMORY_HIT, {**MEMORY_HIT, "id": "22222222-2222-2222-2222-222222222222"}]}
    dashboard.api["/memory-search/item"] = {**MEMORY_HIT, "text": "The NAS backup runs on Sunday.\nThe part the search cut.",
                                            "updated_at": None, "accessed_at": None, "access_count": 4, "metadata": {"goal": "g-1"}}
    seen = open_page(viewer, dashboard, "/memory-search", theme)
    viewer.fill("#searchInput", "nas")
    viewer.press("#searchInput", "Enter")
    # Six stores answer the same two IDs: each distinct item remains openable.
    settle(viewer, "document.querySelectorAll('.result-card').length === 2")
    assert viewer.locator(".result-title").first.text_content() == "NAS backup <b>plan</b>"
    assert viewer.locator(".result-copies").all_text_contents() == ["×6 same item", "×6 same item"]

    viewer.locator(".result-title").nth(1).press("Enter")
    settle(viewer, "document.getElementById('itemNote').textContent.startsWith('Read-only')")
    assert viewer.locator("#itemText").text_content().endswith("The part the search cut.")
    fields = dict(zip(viewer.locator("#itemFields dt").all_text_contents(), viewer.locator("#itemFields dd").all_text_contents()))
    assert (fields["Source"], fields["Category"], fields["Importance"], fields["Accesses counted"]) == ("work_cycle", "ops", "60%", "4")
    assert '"goal": "g-1"' in viewer.locator("#itemMetadata").text_content()

    asked = [request for request in seen.requests if request.startswith("/api/memory-search")]
    assert len(asked) == 7 and sum("/item?" in request for request in asked) == 1
    assert "id=22222222-2222-2222-2222-222222222222" in asked[-1]
    assert not any("touch_access" in request for request in seen.requests)
    assert {call["method"] for call in dashboard.sent} == {"GET"}
    for selector in (".result-content", ".result-footer", ".item-fields dt", ".chip.active", ".type-badge", ".search-btn"):
        assert viewer.evaluate(CONTRAST, selector) >= 4.5, selector
    assert seen.errors == []


def test_memory_search_keeps_latest_results_and_selection_when_older_answers_arrive(viewer, dashboard):  # noqa: F811
    viewer.context.set_offline(True)
    viewer.add_init_script("""(() => {
        const nativeFetch = window.fetch.bind(window);
        window.__searchRequests = [];
        window.fetch = (input, options) => {
            const url = new URL(input instanceof Request ? input.url : input, location.href);
            if (url.pathname === '/api/memory-search') {
                return new Promise(resolve => window.__searchRequests.push({
                    query: url.searchParams.get('query'), store: url.searchParams.get('types'), resolve
                }));
            }
            if (url.pathname === '/api/memory-search/item') {
                return Promise.resolve(new Response(JSON.stringify({
                    type: 'kv_memory', id: 'new-id', title: 'Selected current item', text: 'Complete current item'
                }), {status: 200, headers: {'Content-Type': 'application/json'}}));
            }
            return nativeFetch(input, options);
        };
    })()""")
    seen = open_page(viewer, dashboard, "/memory-search")
    viewer.evaluate("""() => {
        window.__finishedSearches = [];
        const original = window.doSearch;
        window.doSearch = () => {
            const query = document.getElementById('searchInput').value;
            const done = original();
            done.then(() => window.__finishedSearches.push(query));
            return done;
        };
    }""")

    for store in ("kv", "working", "thought", "lesson", "archive"):
        viewer.locator(f'[data-type="{store}"]').click()
    for query in ("old-one", "old-two"):
        viewer.fill("#searchInput", query)
        viewer.press("#searchInput", "Enter")
    viewer.locator('[data-type="semantic"]').click()
    viewer.locator('[data-type="kv"]').click()
    viewer.locator('[data-type="working"]').click()
    viewer.fill("#searchInput", "new")
    viewer.press("#searchInput", "Enter")
    settle(viewer, "window.__searchRequests.length === 4")
    assert viewer.locator('[data-type="semantic"]').get_attribute("aria-pressed") == "false"
    assert viewer.locator('[data-type="kv"]').get_attribute("aria-pressed") == "true"
    assert viewer.locator('[data-type="working"]').get_attribute("aria-pressed") == "true"

    def answer(query, store, status, body):
        viewer.evaluate("""([query, store, status, body]) => {
            const request = window.__searchRequests.find(r => r.query === query && r.store === store);
            request.resolve(new Response(JSON.stringify(body), {
                status, headers: {'Content-Type': 'application/json'}
            }));
        }""", [query, store, status, body])

    answer("old-one", "semantic", 200, {"results": [
        {"type": "semantic_memory", "id": "old-id", "title": "Old result", "content": "old"},
    ]})
    settle(viewer, "window.__finishedSearches.includes('old-one')")
    assert viewer.locator(".results-loading").is_visible()
    assert viewer.locator("#searchMeta").is_hidden()

    answer("new", "kv", 200, {"results": [
        {"type": "kv_memory", "id": "new-id", "title": "New result", "content": "new snippet"},
    ]})
    answer("new", "working", 503, {})
    settle(viewer, "window.__finishedSearches.includes('new')")
    assert viewer.locator("#resultCount").text_content() == "1 result"
    assert viewer.locator("#notSearched").text_content() == "Not searched: working (503)"
    viewer.locator(".result-title").click()
    settle(viewer, "document.getElementById('itemNote').textContent.startsWith('Read-only')")

    answer("old-two", "semantic", 503, {})
    settle(viewer, "window.__finishedSearches.includes('old-two')")
    assert viewer.locator(".result-card.open .result-title").text_content() == "New result"
    assert viewer.locator("#resultCount").text_content() == "1 result"
    assert viewer.locator("#notSearched").text_content() == "Not searched: working (503)"
    assert viewer.locator("#itemTitle").text_content() == "Selected current item"
    assert viewer.locator("#itemText").text_content() == "Complete current item"
    assert not [request for request in seen.requests if request.startswith("/api/memory-search")]
    assert seen.errors == []
