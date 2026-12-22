"""S-189: the views of the Memory area (browse, review queue, health) read, and show the API's figures or say so.

No services, no browser: the pages are rendered by Flask's test client, and what a view shows is
worked out from an answer by the page's script, run by Node (skipped where there is no Node).
"""
import json
import subprocess

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import ADMIN, browser, dashboard, open_page  # noqa: E402, F401
from tests.unit.test_web_chat_sources import NODE, WEB  # noqa: E402
from tests.unit.test_web_navigation import _web_module  # noqa: E402

SCRIPT = WEB / "static" / "js" / "memory-area.js"
VIEWS = {"/memory-browse": "browse", "/memory-review": "review", "/memory-health": "health"}
HEALTH = {"kept_days": 730, "rows": [
    {"day": "2026-12-19", "written_at": "2026-12-19T01:00:00+00:00",
     "counts": {"aria_data.semantic_memories": 120, "aria_data.memories": None},
     "canary": {"measured": False, "reason": "no evaluation set at aria_memories/eval.json"}},
    {"day": "2026-12-18", "counts": {"aria_data.semantic_memories": 118},
     "canary": {"measured": True, "recall_at_k": 0.75, "k": 5, "queries": 4, "answered": 4, "not_run": 0, "missed": ["q3"]}},
]}


def _node(expression):
    if not NODE:
        pytest.skip("no Node on this machine")
    program = f"const A = require({json.dumps(str(SCRIPT))}); const H = {json.dumps(HEALTH)};\n" \
              f"console.log(JSON.stringify({expression}));"
    done = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.mark.parametrize("path, view", VIEWS.items())
def test_each_view_is_a_page_of_the_registry_and_marks_itself(dashboard, path, view):
    links = {link["href"]: group for group, link in _web_module().nav_links()}
    assert links[path] == "Memory"
    html = dashboard.client.get(path).get_data(as_text=True)
    assert f'<div id="memoryArea" data-view="{view}">' in html
    assert f'<a href="{path}" aria-current="page">' in html and html.count('aria-current="page">') >= 1
    assert ('id="browseFilters"' in html) == (view == "browse")
    assert '<script src="/static/js/memory-area.js?v=' in html


def test_the_script_only_reads_and_parses_no_markup():
    script = SCRIPT.read_text(encoding="utf-8")
    assert script.count("fetch(") == 1 and "fetch(`/api${path}`)" in script
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script
    assert {path for path in ("/memory-browse?", "/memory-review", "/data-health?days=") if path in script} == {
        "/memory-browse?", "/memory-review", "/data-health?days="}


def test_the_proxy_sends_the_operator_key_for_no_path_of_this_area(dashboard):
    for method, path in (("GET", "memory-review"), ("GET", "memory-browse"), ("PATCH", "memory-scope/semantic_memory/x")):
        dashboard.client.open(f"/api/{path}", method=method)
        sent = {name.lower(): value for name, value in dashboard.sent[-1]["headers"].items()}
        assert "x-operator-key" not in sent and sent.get("x-api-key") != ADMIN, path


def test_a_figure_is_the_apis_or_not_available():
    view, nothing = _node("[A.healthView(H), A.healthView({rows: []})]")
    assert nothing is None
    assert (view["day"], view["beforeDay"], view["measured"]) == ("2026-12-19", "2026-12-18", False)
    assert view["reason"] == "no evaluation set at aria_memories/eval.json" and view["missed"] == []
    assert view["days"] == [
        ["2026-12-19"] + ["not available"] * 5,
        ["2026-12-18", "0.75", "5", "4", "4", "0"]]
    assert view["stores"] == [["aria_data.memories", "not available", "not available"],
                              ["aria_data.semantic_memories", "120", "118"]]
    assert _node("[A.counted({personal: 3, internal: 1}), A.counted({}), A.counted(undefined)]") == [
        "3 personal, 1 internal", "none", "none"]


def test_the_charts_run_from_the_oldest_day_and_leave_a_gap_where_nothing_was_measured():
    charts = _node("A.healthCharts(H)")
    assert charts["days"] == ["2026-12-18", "2026-12-19"]
    assert charts["found"] == [75, None] and charts["memories"] == [118, 120]
    assert next(store["rows"] for store in charts["small"] if store["name"] == "Saved notes") == [None, None]
    assert charts["changes"] == [["semantic memories", 2]] and charts["largest"] == [["semantic memories", 120]]
    assert _node("A.healthCharts({rows: []}).days") == []


def test_the_health_page_draws_its_charts_and_keeps_its_tables(browser, dashboard):
    dashboard.api["/data-health"] = HEALTH
    page = browser.new_page(viewport={"width": 390, "height": 900})
    try:
        seen = open_page(page, dashboard, "/memory-health", "light")
        page.locator("#chartLargest").wait_for()
        assert page.evaluate("Object.values(Chart.instances).map(c => c.canvas.id).sort()") == [
            "chartChanges", "chartFound", "chartLargest", "chartMemories", "chartSmall"]
        page.wait_for_function("!Object.values(Chart.instances).some(c => c.animating)")
        drawn = page.evaluate("(() => { const c = Chart.getChart('chartFound');"
                              " return c.scales.y.getValueForPixel(c.getDatasetMeta(0).data[0].y); })()")
        assert drawn == pytest.approx(75, abs=1)
        assert page.locator(".area-table").count() == 2
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert seen.errors == []
    finally:
        page.close()


def test_a_browse_asks_only_for_what_was_chosen_and_the_change_of_a_class_is_shown_not_sent():
    query = _node("[A.browseQuery({page: 1}), A.browseQuery({kind: 'memory', sensitivity: 'personal', source: '', "
                  "since: '2026-12-01', until: 'never', page: 3})]")
    assert query[0] == "page=1&limit=25"
    assert query[1].startswith("kind=memory&sensitivity=personal&since=2026-") and query[1].endswith("&page=3&limit=25")
    assert "until" not in query[1] and "source" not in query[1]
    change = {"method": "PATCH", "path": "/memory-scope/{kind}/{id}", "body": {"sensitivity": "<class>"}}
    assert _node(f"[A.changeCommand({json.dumps(change)}, {{kind: 'memory', id: 'abc'}}), A.changeCommand(null, {{}})]") == [
        "PATCH /memory-scope/memory/abc", "not available"]
