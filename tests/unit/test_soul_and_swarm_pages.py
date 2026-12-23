"""S-187: /soul and /swarm-recap. No live service, no network.

The web proxy is called through Flask's test client with the upstream call recorded, so the tests see
which key would leave the proxy. The pages are rendered by the same client and opened in a headless
browser; what they ask of the API goes through that proxy and is answered by the test.
"""
import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
requests = pytest.importorskip("requests")

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "src" / "web" / "static"
ORIGIN = "http://aria.test"
STANDARD, ADMIN = "standard-key-of-the-test", "admin-key-of-the-test"
BROWSER = {"X-API-Key": "sent-by-the-browser", "X-Operator-Key": "sent-by-the-browser"}
JSON = {"content-type": "application/json"}
MARKED_STUB = "window.marked = { parse: text => '<p>' + String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;') + '</p>' };"
CHART_STUB = "window.Chart = class { constructor(canvas, config) { this.config = config; } destroy() {} update() {} };"
STUBS = {"marked.min.js": MARKED_STUB, "chart.js": CHART_STUB}


@pytest.fixture
def dashboard(monkeypatch):
    """The dashboard's test client, every call its proxy sends upstream, and the API's answers.

    `api` maps an API path to the JSON its route answers. The routes named in this file are mounted
    behind the standard key: sent any other, the answer is the 401 of require_api_key (src/api/auth.py).
    """
    for name, value in {"SECRET_KEY": "session-of-the-test", "SERVICE_HOST": "localhost", "API_BASE_URL": "/api",
                        "ARIA_API_KEY": STANDARD, "ARIA_ADMIN_KEY": ADMIN}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("API_INTERNAL_URL", raising=False)
    specification = importlib.util.spec_from_file_location("aria_web_s187", ROOT / "src/web/app.py")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    application = module.create_app()
    application.template_folder = str(ROOT / "src/web/templates")
    application.config.update(TESTING=True)
    sent, api = [], {}

    def upstream(method, url, headers, **_):
        sent.append({"method": method, "url": url, "headers": dict(headers)})
        answer = api.get(urlsplit(url).path)
        if answer is not None and requests.structures.CaseInsensitiveDict(headers).get("X-API-Key") != STANDARD:
            return SimpleNamespace(content=b'{"detail": "Invalid or missing API key"}', status_code=401, headers=JSON)
        return SimpleNamespace(content=json.dumps(answer or {}).encode(), status_code=200, headers=JSON)

    monkeypatch.setattr(module.http_requests, "request", upstream)
    client = application.test_client()
    client.environ_base["HTTP_ORIGIN"] = "http://localhost"   # Z-28: a write is sent by a page of the dashboard
    return SimpleNamespace(client=client, sent=sent, api=api)


@pytest.mark.parametrize("method, path", [
    # The file browser of /soul (its four roots) and the two calls of /swarm-recap.
    ("GET", "admin/files/mind"), ("GET", "admin/files/mind/SOUL.md"), ("GET", "admin/files/memories"),
    ("GET", "admin/files/souvenirs"), ("GET", "admin/files/agents/aria/notes.md"),
    ("GET", "engine/roundtable"), ("GET", "engine/roundtable/swarm/abc"),
    # A path that only looks like service control. Service control itself keeps the admin key:
    # tests/unit/test_web_proxy_keys.py.
    ("POST", "admin/other"), ("GET", "admin/services"), ("POST", "admin/servicesx/aria-web/restart"),
    ("POST", "admin/files/services/restart"),
])
def test_the_standard_key_and_no_other_leaves_the_proxy(dashboard, method, path):
    assert dashboard.client.open(f"/api/{path}", method=method, headers=BROWSER).status_code == 200
    [call] = dashboard.sent
    assert call["url"].endswith(f"/{path}")
    on_the_wire = requests.structures.CaseInsensitiveDict(call["headers"])  # one value per name, the last one
    assert on_the_wire.get("X-API-Key") == STANDARD
    assert "X-Operator-Key" not in on_the_wire and ADMIN not in on_the_wire.values()


def test_key_headers_sent_by_the_browser_are_dropped_not_forwarded(dashboard):
    dashboard.client.get("/api/admin/files/mind", headers=BROWSER)
    dashboard.client.post("/api/goals", headers=BROWSER)
    assert len(dashboard.sent) == 2 and all("sent-by-the-browser" not in call["headers"].values() for call in dashboard.sent)


def test_pages_hold_no_admin_key_and_the_swarm_script_runs_once_after_the_base_configuration(dashboard):
    soul, swarm = (dashboard.client.get(path).get_data(as_text=True) for path in ("/soul", "/swarm-recap/abc"))
    assert ADMIN not in soul and ADMIN not in swarm
    assert swarm.count("const API_BASE = API_BASE_URL;") == 1 and swarm.count("function loadSwarmList") == 1
    # S-260: the base is written once, in the head of base.html, before any script of a page.
    assert swarm.count("const API_BASE_URL = ") == 1
    assert swarm.index("const API_BASE_URL = ") < swarm.index("</head>") < swarm.index("</main>") < swarm.index("const API_BASE = ")
    assert 'const SESSION_ID = "abc";' in swarm
    # The title and the heading the agent's browser tool reads are where they were.
    assert "<title>Swarm Recap</title>" in swarm and swarm.count("<h1>🐝 Swarm Recap</h1>") == 1


def _event_loop_is_open():
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


@pytest.fixture(scope="module")
def browser(request):
    """A browser of this module's own, closed when the module is done.

    The `page` fixture of pytest-playwright keeps an event loop open until the end of the run, and
    asyncio refuses to start one in every test that follows. This file runs with tests/unit, in
    front of most of them. Only where an earlier test has left that loop open is its Playwright used.
    """
    sync_api = pytest.importorskip("playwright.sync_api")
    shared = request.getfixturevalue("playwright") if _event_loop_is_open() else None
    playwright = shared or sync_api.sync_playwright().start()
    try:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()
    finally:
        if not shared:
            playwright.stop()


@pytest.fixture
def page(browser):
    page = browser.new_page()
    yield page
    page.close()


def open_page(page, dashboard, path, theme):
    """Open a rendered dashboard page in the browser. Its /api calls go through the dashboard's proxy."""
    html = dashboard.client.get(path).get_data(as_text=True)
    seen = SimpleNamespace(errors=[], requests=[])
    page.on("pageerror", lambda error: seen.errors.append(str(error)))

    def serve(route):
        url = urlsplit(route.request.url)
        if f"{url.scheme}://{url.netloc}" != ORIGIN:
            route.fulfill(status=200, content_type="application/javascript", body=STUBS.get(url.path.rsplit("/", 1)[-1], ""))
        elif url.path == path:
            route.fulfill(status=200, content_type="text/html", body=html)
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


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_swarm_recap_lists_swarm_sessions_through_the_api_prefix(page, dashboard, theme):
    dashboard.api["/engine/roundtable"] = {"items": [
        {"session_id": "s-1", "session_type": "swarm", "title": "Swarm: first", "message_count": 7, "created_at": "2026-01-01T00:00:00+00:00"},
        {"session_id": "r-1", "session_type": "roundtable", "title": "Roundtable: other", "message_count": 3},
        {"session_id": "s-2", "session_type": "swarm", "title": "Swarm: second", "message_count": 2},
    ], "total": 3, "page": 1, "page_size": 100, "has_more": False}
    seen = open_page(page, dashboard, "/swarm-recap", theme)
    page.wait_for_selector(".swarm-row", timeout=5000)
    assert page.locator(".swarm-topic").all_text_contents() == ["Swarm: first", "Swarm: second"]
    assert page.locator("#list-sync").text_content() == "2 swarm sessions"
    assert "/api/engine/roundtable?page=1&page_size=100" in seen.requests
    assert not [r for r in seen.requests if not r.startswith("/api/")]
    assert page.evaluate("document.documentElement.getAttribute('data-theme')") == theme
    assert seen.errors == []


def test_swarm_recap_detail_renders_what_the_api_returns_as_text(page, dashboard):
    dashboard.api["/engine/roundtable/swarm/s-1"] = {
        "session_id": "s-1", "topic": "first", "participants": ["aria", "analyst"], "iterations": 1, "vote_count": 1,
        "consensus": "agreed text", "consensus_score": 0.8, "converged": True, "total_duration_ms": 1500,
        "votes": [{"agent_id": "analyst", "iteration": 0, "content": "<b>vote text</b>", "vote": "agree", "confidence": 0.9, "duration_ms": 12}]}
    seen = open_page(page, dashboard, "/swarm-recap/s-1", "dark")
    page.wait_for_selector(".vote-card", timeout=5000)
    assert page.locator("#recap-topic").text_content() == "first"
    assert page.locator(".vote-content").text_content() == "<b>vote text</b>"
    assert seen.errors == []


def test_swarm_recap_shows_unknown_for_unrecorded_outcomes(page, dashboard):
    dashboard.api["/engine/roundtable/swarm/s-1"] = {
        "session_id": "s-1", "topic": "old", "participants": ["aria"],
        "iterations": 0, "vote_count": 8, "consensus_score": 0.0, "converged": False,
        "total_duration_ms": 0, "outcome_available": False,
        "votes": [{"agent_id": "aria", "iteration": 1, "content": "vote",
                   "vote": "extend", "confidence": 0.5, "duration_ms": 0, "outcome_available": False}],
    }
    seen = open_page(page, dashboard, "/swarm-recap/s-1", "dark")
    page.wait_for_selector(".vote-card", timeout=5000)
    assert page.locator("#converged-badge").text_content() == "Outcome: Unknown"
    assert page.locator(".vote-badge").text_content() == "unknown"
    assert "Vote rows (8 recorded)" in page.locator("#recap-stats").text_content()
    assert "50%" not in page.locator(".vote-card").text_content()
    assert seen.errors == []


def test_soul_lists_the_files_of_a_root_and_shows_the_first_file(page, dashboard):
    dashboard.api.update({"/admin/files/mind": [{"path": "SOUL.md", "type": "file", "size": 2048, "mtime": 0}],
                          "/admin/files/mind/SOUL.md": {"path": "SOUL.md", "content": "# Soul\n\nfirst line of the file"}})
    seen = open_page(page, dashboard, "/soul", "light")
    page.wait_for_function("document.getElementById('soul-content').textContent.includes('first line of the file')", timeout=5000)
    assert page.locator("#tree-mind .file-tree-item").all_text_contents() == ["📄SOUL.md2.0k"]
    assert {"/api/admin/files/mind", "/api/admin/files/mind/SOUL.md"} <= set(seen.requests)
    assert seen.errors == []


# ── /roundtable: a finished roundtable is drawn from what the API stored ─────────────────────────

def open_roundtable(page, dashboard, detail, **listing):
    """Open the page on a list of 22 roundtables and view the first one, a scheduled job's."""
    dashboard.api["/engine/roundtable"] = {"items": [
        {"session_id": "c-1", "session_type": "cron", "source": "archive", "title": "Roundtable Architecture Review",
         "participants": [], "message_count": 14, "created_at": "2026-12-14T10:00:00+00:00"},
    ], "total": 22, "counts": {"roundtable": 4, "swarm": 1, "job": 17}, "page": 1, "page_size": 50, "has_more": False, **listing}
    dashboard.api["/engine/roundtable/c-1"] = {"session_id": "c-1", "topic": "Roundtable Architecture Review",
                                               "created_at": "2026-12-14T10:00:00+00:00", **detail}
    seen = open_page(page, dashboard, "/roundtable", "dark")
    page.wait_for_selector("#history-body tr.clickable", state="attached", timeout=5000)
    page.evaluate("viewRoundtable('c-1', 'cron')")
    page.wait_for_selector("#roundtable-detail", state="visible", timeout=5000)
    return seen


def test_a_roundtable_whose_turns_were_not_kept_says_so_in_place_of_an_empty_graph(page, dashboard):
    seen = open_roundtable(page, dashboard, {"participants": ["analyst", "devops", "memory"], "rounds": 2, "turn_count": 6,
                                             "synthesis": "Six turns, two rounds.", "turns": []}, total_turns=41)
    assert page.locator("#turns-notice").text_content() == (
        "The turns of this roundtable were not kept: it ran 6 turns in 2 rounds, and none of them is stored.")
    assert not page.locator("#rt-graph-box").is_visible() and not page.locator("#rt-charts-row").is_visible()
    assert page.locator("#rt-detail-title").text_content() == "Roundtable Architecture Review"
    assert page.locator("#synthesis-content").text_content().strip() == "Six turns, two rounds."
    # The header's total is the figure of the list route; the roundtable on view does not replace it.
    assert page.locator("#stat-total").text_content() == "4" and page.locator("#stat-turns").text_content() == "41"
    assert seen.errors == []


def test_a_job_that_got_no_roundtable_is_shown_as_that(page, dashboard):
    seen = open_roundtable(page, dashboard, {"kind": "job", "held": False, "failure": "Roundtable failed: no response",
                                             "participants": [], "rounds": 0, "turn_count": 0, "synthesis": "It failed.", "turns": []})
    assert page.locator("#turns-notice").text_content() == "No discussion took place. Roundtable failed: no response"
    assert page.locator("#synthesis-title").text_content() == "📋 What the job reported"
    assert not page.locator("#turn-timeline-title").is_visible()
    assert seen.errors == []


def test_roundtable_swarm_shows_unknown_instead_of_legacy_defaults(page, dashboard):
    seen = open_roundtable(page, dashboard, {"participants": ["aria"], "rounds": 0, "turn_count": 0, "turns": []})
    page.evaluate("""() => renderRoundtableDetail({
        _mode: 'swarm', topic: 'old', participants: ['aria'],
        votes: [{agent_id: 'aria', iteration: 1, content: 'vote', outcome_available: false}],
        iterations: 0, vote_count: 8, consensus_score: 0, converged: false,
        outcome_available: false
    })""")
    assert page.locator("#swarm-consensus-box").is_visible()
    assert page.locator("#consensus-score").text_content() == "Unknown"
    assert page.locator("#swarm-converged").text_content() == "Unknown"
    assert page.locator("#turns-notice").text_content() == "The summary recorded 8 votes; shown: 1 vote."
    assert seen.errors == []


def test_turns_without_a_round_number_are_drawn_and_a_total_the_api_does_not_give_is_not_invented(page, dashboard):
    seen = open_roundtable(page, dashboard, {"participants": ["devops"], "rounds": 1, "turn_count": 3, "synthesis": "", "turns": [
        {"agent_id": "devops", "round": 1, "content": "numbered", "duration_ms": 0},
        {"agent_id": "analyst", "round": None, "content": "<i>unnumbered</i>", "duration_ms": 0},
        {"agent_id": "analyst", "content": "no round key", "duration_ms": 0}]})
    assert page.locator("#turn-timeline .round-divider").all_text_contents() == ["No round recorded", "Round 1 — EXPLORE"]
    assert [text.strip() for text in page.locator("#turn-timeline .turn-content").all_text_contents()] == ["unnumbered", "no round key", "numbered"]
    assert page.locator("#agent-legend").text_content().split() == ["devops", "analyst"]
    assert page.locator("#rt-graph-box").is_visible() and not page.locator("#turns-notice").is_visible()
    # The graph holds the topic, the two agents and one node for each of the three stored turns.
    assert page.evaluate("rtNetwork.body.data.nodes.length") == 6
    assert page.locator("#stat-turns").text_content() == "not available"
    assert seen.errors == []
