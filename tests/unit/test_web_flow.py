"""PKG 14-V: the architecture flow is drawn from the answer of GET /flow and from nothing else.

No live service, no network: the pages are rendered by Flask's test client and opened in a headless
browser of this module's own; what the block asks of the API goes through the dashboard's proxy and
is answered here, so every box, line and figure on the page is compared with the answer it came from.
"""
import re

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import ROOT, STANDARD, browser, dashboard, open_page, page  # noqa: E402, F401

WEB = ROOT / "src" / "web"
MARKUP = "<img src=x onerror=alert(1)>"


def _node(node_id, layer, label, role=None, **more):
    return {"id": node_id, "layer": layer, "role": role or node_id, "label": label, "sub": "", **more}


def _edge(source, target, kind, count, parts=()):
    return {"id": f"{kind}:{source}>{target}", "source": source, "target": target, "kind": kind, "count": count,
            "what": f"What {kind} counts.", "parts": [{"label": label, "count": n} for label, n in parts]}


FLOW = {
    "period": {"minutes": 60}, "periods": [60, 360, 1440], "refresh_seconds": 30,
    "layers": [{"key": key, "label": key} for key in ("operator", "engine", "agents", "skills", "api", "database")]
              + [{"key": "models", "label": "Models", "outside": True}],
    "kinds": [{"key": key, "label": label} for key, label in (
        ("tool", "Tool call"), ("model", "Provider request"), ("recall", "Recall"), ("write", "Rows written"))],
    "nodes": [
        _node("operator", "operator", "Operator"), _node("engine", "engine", "Engine"),
        _node("agent:aria", "agents", "Aria", "agent"),
        _node("agent:publisher", "agents", MARKUP, "agent", isolated=True),
        _node("skills", "skills", "Skills"), _node("api", "api", "API"),
        _node("store:memory", "database", "Memory", "store", tables=["aria_data.memories"]),
        _node("store:social", "database", "Social", "store"),
        _node("gateway", "models", "Model gateway"),
    ],
    "edges": [
        _edge("agent:aria", "skills", "tool", 12, [("goals", 9), ("tickets", 3)]),
        _edge("agent:publisher", "skills", "tool", 0),
        _edge("engine", "gateway", "model", None),
        _edge("engine", "store:memory", "recall", 3),
        _edge("api", "store:social", "write", 1),
    ],
    "unavailable": ["provider requests"],
}
COUNTS = """() => Object.fromEntries([...document.querySelectorAll('.flow-edge')].map(edge => [
    edge.querySelector('.flow-hit').getAttribute('aria-label'),
    [edge.classList.contains('is-active') ? 'active' : edge.classList.contains('is-idle') ? 'idle' : 'unknown',
     edge.querySelectorAll('circle').length, edge.querySelectorAll('animateMotion').length]]))"""
PLACE = "id => { const box = document.querySelector(`.flow-node[aria-label^=\"${id}\"] rect`).getBoundingClientRect(); return [box.x, box.y]; }"


def _open(page, dashboard, path="/architecture", answer=FLOW, width=1440):
    page.set_viewport_size({"width": width, "height": 900})
    dashboard.api["/flow"] = answer
    seen = open_page(page, dashboard, path, "dark")
    page.wait_for_function("document.getElementById('flow-state').textContent !== 'Reading the flow…'")
    return seen


def test_the_block_is_one_script_and_one_partial_that_write_no_markup_and_name_no_other_host():
    script = (WEB / "static/js/flow.js").read_text(encoding="utf-8")
    partial = (WEB / "templates/_flow.html").read_text(encoding="utf-8")
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script and "document.write" not in script
    assert re.findall(r"https?://[^'\"\s]+", script + partial) == ["http://www.w3.org/2000/svg"]
    assert "pollWhenVisible(load" in script and "prefers-reduced-motion" in script
    # No agent, store, kind or figure is typed in the partial: it holds headings and empty holders.
    assert not re.search(r"Aria\b|Memory|Tickets|Tool call|\d+ h\b", partial)


def test_the_page_is_linked_in_the_header_and_reads_with_the_standard_key_only(dashboard):
    html = dashboard.client.get("/architecture").get_data(as_text=True)
    assert '<a href="/architecture"' in html[html.index("<header>"):html.index("</header>")]
    assert 'id="flow-svg"' in html and "/static/js/flow.js?v=" in html and html.count('id="flow"') == 1
    dashboard.api["/flow"] = FLOW
    assert dashboard.client.get("/api/flow?minutes=60").status_code == 200
    headers = {name.lower(): value for name, value in dashboard.sent[-1]["headers"].items()}
    assert headers["x-api-key"] == STANDARD and "x-operator-key" not in headers


def test_the_home_page_opens_with_the_same_block_and_keeps_its_three_blocks(dashboard):
    html = dashboard.client.get("/").get_data(as_text=True)
    page = html[html.index('<main id="main-content">'):html.index("</main>")]
    places = [page.index(words) for words in ('id="flow"', "Is she healthy?", "What did she do?", "What needs you?", 'class="stats-grid"')]
    assert places == sorted(places) and page.count('id="flow"') == 1 and page.count("/static/js/flow.js?v=") == 1
    # The home page leads to the page of its own; that page does not link to itself.
    assert '<a href="/architecture">Architecture →</a>' in page
    assert "Architecture →" not in dashboard.client.get("/architecture").get_data(as_text=True)
    assert html.count("/static/js/operator-status.js?v=") == 1


def test_boxes_lines_dots_and_figures_are_those_of_the_answer(page, dashboard):
    seen = _open(page, dashboard)
    assert page.locator(".flow-node").count() == len(FLOW["nodes"])
    # More dots the higher the count; none on an edge without traffic or without a figure.
    assert page.evaluate(COUNTS) == {
        "Aria to Skills, Tool call: 12": ["active", 4, 4],
        f"{MARKUP} to Skills, Tool call: 0": ["idle", 0, 0],
        "Engine to Model gateway, Provider request: not available": ["unknown", 0, 0],
        "Engine to Memory, Recall: 3": ["active", 2, 2],
        "API to Social, Rows written: 1": ["active", 1, 1],
    }
    # What an answer names is text: the isolated agent's name is drawn, not run.
    assert page.locator("#flow img").count() == 0 and page.locator(".flow-node.is-isolated").count() == 1
    assert "isolated" in page.locator(".flow-node.is-isolated .flow-node-sub").text_content()
    # The layers stand in columns, the models beside them.
    places = {name: page.evaluate(PLACE, name) for name in ("Operator", "Engine", "Skills", "Model gateway")}
    assert places["Operator"][0] < places["Engine"][0] < places["Skills"][0]
    assert places["Model gateway"][1] > places["Engine"][1] and abs(places["Operator"][1] - places["Skills"][1]) < 2
    # Keyboard, hover and tap show the figure and what it counts.
    page.focus('.flow-hit[aria-label^="Aria to Skills"]')
    assert page.locator("#flow-tip").inner_text().split("\n") == [
        "Aria → Skills", "Tool call: 12", "What tool counts.", "goals: 9", "tickets: 3"]
    assert [button.inner_text() for button in page.locator("#flow-periods button").all()] == ["last hour", "6 h", "24 h"]
    assert page.locator("#flow-legend li").count() == len(FLOW["kinds"]) + 1
    assert page.locator("#flow-unavailable").inner_text() == "Not available now: provider requests."
    page.click(".flow-figures summary")
    assert page.locator("#flow-rows tr").nth(2).inner_text().split("\t")[:4] == ["Engine", "Model gateway", "Provider request", "not available"]
    page.click("#flow-periods button:nth-child(2)")
    page.wait_for_timeout(300)
    assert [request for request in seen.requests if "/flow" in request] == ["/api/flow", "/api/flow?minutes=360"]
    page.click("#flow-zoom-in")
    assert "scale(1.300)" in page.locator(".flow-view").get_attribute("transform")
    page.click("#flow-fit")
    assert "scale(1.000)" in page.locator(".flow-view").get_attribute("transform")
    assert {call["method"] for call in dashboard.sent} == {"GET"} and seen.errors == []


def test_on_a_phone_the_layers_stack_and_with_reduced_motion_the_dots_stand_still(page, dashboard):
    page.emulate_media(reduced_motion="reduce")
    seen = _open(page, dashboard, width=390)
    places = {name: page.evaluate(PLACE, name) for name in ("Operator", "Engine", "Skills", "Model gateway")}
    assert places["Operator"][1] < places["Engine"][1] < places["Skills"][1] < places["Model gateway"][1]
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    counts = page.evaluate(COUNTS)
    assert counts["Aria to Skills, Tool call: 12"] == ["active", 4, 0] and counts["Engine to Memory, Recall: 3"] == ["active", 2, 0]
    assert seen.errors == []


def test_an_api_that_does_not_answer_the_flow_reads_not_available_and_draws_nothing(page, dashboard):
    seen = _open(page, dashboard, answer={})
    assert "not available" in page.locator("#flow-state").inner_text()
    assert page.locator(".flow-node").count() == 0 and page.locator(".flow-edge").count() == 0
    assert seen.errors == []
