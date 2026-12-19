"""PKG 14-V: the architecture flow is drawn from the answer of GET /flow and from nothing else.
PKG 14-Z: a box opens on the answer of GET /flow/node/{id}; agents are laid out by parent; the lines
do not loop; the figures of a box are in a panel, all figures in a table on the page of the architecture.

No live service, no network: the pages are rendered by Flask's test client and opened in a headless
browser of this module's own; what the block asks of the API goes through the dashboard's proxy and
is answered here, so every box, line and figure on the page is compared with the answer it came from.
"""
import json
import os
import re
import shutil
import subprocess
from urllib.parse import quote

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
    "kinds": [{"key": key, "label": label, "heading": heading, "what": f"What {heading.lower()} count."} for key, label, heading in (
        ("tool", "Tool call", "Tool calls"), ("model", "Provider request", "Provider requests"),
        ("recall", "Recall", "Recalls"), ("write", "Rows written", "Rows written"))],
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
    # The home page shows the drawing and one link to all figures; the table lives on the page of the architecture.
    assert page.count('<a href="/architecture">') == 1 and '<a href="/architecture">All figures →</a>' in page
    assert 'id="flow-table"' not in page and "flow-figures" not in page[page.index('<section class="status-card flow-card"'):]
    architecture = dashboard.client.get("/architecture").get_data(as_text=True)
    assert "All figures →" not in architecture and architecture.count('id="flow-table"') == 1
    assert "<details class=\"flow-figures\">" in architecture and "<details class=\"flow-figures\" open" not in architecture
    assert all(page_.count('id="flow-refresh"') == 1 and page_.count('id="flow-panel"') == 1 for page_ in (page, architecture))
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
    assert [button.inner_text() for button in page.locator("#flow-periods button").all()] == ["1 hour", "6 hours", "24 hours"]
    assert page.locator("#flow-legend li").count() == len(FLOW["kinds"]) + 1
    assert page.locator("#flow-unavailable").inner_text() == "Not available now: provider requests."
    assert page.locator("#flow-read").inner_text().startswith("read at ") and page.locator(".flow-count").nth(0).text_content() == "12"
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


# ── PKG 14-Z ─────────────────────────────────────────────────────────────────────────────────────

NODE = shutil.which("node") or next((path for path in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if os.path.exists(path)), None)
TREE = {
    "period": {"minutes": 60, "until": "2026-12-19T10:00:00+00:00"}, "periods": [60, 1440, 10080], "refresh_seconds": 30,
    "layers": [{"key": key, "label": key} for key in ("engine", "agents", "skills", "api", "database")]
              + [{"key": "models", "label": "Models", "outside": True}],
    "kinds": [{"key": key, "label": label, "heading": f"{label}s", "what": f"What a {label.lower()} counts."} for key, label in (
        ("schedule", "Scheduled run"), ("delegation", "Delegation"), ("tool", "Tool call"), ("recall", "Recall"),
        ("model", "Provider request"), ("ticket", "Ticket queued"), ("result", "Executor result"))],
    "nodes": [
        _node("engine", "engine", "Engine", opens=True),
        _node("agent:aria", "agents", "Aria", "agent", parent=None, opens=True),
        _node("agent:analyst", "agents", "analyst", "agent", parent="agent:aria", opens=False),
        _node("agent:rpg_master", "agents", "rpg_master", "agent", parent="agent:aria", opens=True),
        _node("agent:rpg_npc", "agents", "rpg_npc", "agent", parent="agent:rpg_master", opens=False),
        _node("skills", "skills", "Skills", opens=True), _node("api", "api", "API", opens=False),
        _node("store:memory", "database", "Memory", "store", opens=True),
        _node("gateway", "models", "Model gateway", opens=True),
    ],
    "edges": [
        _edge("engine", "agent:aria", "schedule", 4), _edge("engine", "agent:analyst", "schedule", 2),
        _edge("engine", "agent:rpg_npc", "schedule", None),
        _edge("agent:aria", "agent:analyst", "delegation", 3),
        _edge("agent:aria", "skills", "tool", 7, [("goals", 5), ("health", 2)]),
        _edge("agent:rpg_npc", "skills", "tool", 1, [("goals", 1)]),
        _edge("engine", "api", "recall", 1), _edge("engine", "store:memory", "recall", 3), _edge("engine", "gateway", "model", 9),
        _edge("agent:aria", "store:memory", "ticket", 2), _edge("agent:aria", "store:memory", "result", 1),
    ],
    "unavailable": [],
}
INSIDES = {
    "skills": {
        "id": "skills", "kind": "skills", "label": "Skills", "sub": "tools of the agents",
        "figures": [{"label": "Skills", "value": 3}, {"label": "Failed tool calls", "value": None}],
        "groups": [{"key": "skills", "label": "Skills", "what": "Each skill.", "more": 0, "rows": [
            {"label": "goals", "node": "skill:goals", "count": 6, "failures": 1, "sub": "L2 · 2 tools"},
            {"label": MARKUP, "count": None}]}],
        "children": [{"id": "skill:goals", "label": "goals", "sub": "6 calls", "count": 6, "role": "skill", "read": True}],
        "more_children": 1,
        "edges": [_edge("agent:aria", "skill:goals", "tool", 5), _edge("agent:rpg_npc", "skill:goals", "tool", 1)],
        "link": {"href": "/skill-health", "label": "Skill health"}, "unavailable": ["the skill registry"],
    },
    "agent:aria": {
        "id": "agent:aria", "kind": "agent", "label": "Aria", "sub": "",
        "figures": [{"label": "Model", "value": "m-1"}, {"label": "Sub-agents", "value": 2}],
        "groups": [{"key": "sub_agents", "label": "Sub-agents", "what": "Agents under it.", "more": 0, "rows": [
            {"label": "analyst", "node": "agent:analyst", "sub": "research"}, {"label": "rpg_master", "node": "agent:rpg_master"}]},
            {"key": "sessions", "label": "Sessions of the period", "what": "By kind.", "more": 0, "rows": None}],
        "children": [], "edges": [], "link": {"href": "/agent-manager", "label": "Agents"}, "unavailable": [],
    },
}


def _pure(expression, *values):
    """The functions of the script that need no page, run by node: `expression` over `flow` and `args`."""
    if NODE is None:
        pytest.skip("no node to run the script's pure functions")
    script = ("const held = { exports: {} };"
              "new Function('module', require('fs').readFileSync(process.argv[1], 'utf8'))(held);"
              "const flow = held.exports, args = JSON.parse(process.argv[2]);"
              "const drawing = open => flow.graph(args[0], new Map(Object.entries(args[1])), new Set(open));"
              "const plan = (open, stacked) => { const p = flow.layout(drawing(open), args[0].layers, stacked); return {"
              " low: p.low, high: p.high, places: Object.fromEntries([...p.places].map(([id, at]) => [id, at])),"
              " paths: Object.fromEntries(p.paths), data: flow.pathData(p, [['M', 1, 2]]) }; };"
              f"console.log(JSON.stringify({expression}));")
    done = subprocess.run([NODE, "-e", script, str(WEB / "static/js/flow.js"), json.dumps(values)],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _lines(drawing):
    return {edge["id"]: edge["count"] for edge in drawing["edges"]}


def test_a_closed_agent_stands_for_its_agents_and_an_open_one_shows_them_under_it():
    closed = _pure("drawing([])", TREE, INSIDES)
    assert [node["id"] for node in closed["nodes"]] == ["engine", "agent:aria", "skills", "api", "store:memory", "gateway"]
    # The lines of the hidden agents are one line of their parent with the sum; what stays inside it is not drawn.
    lines = _lines(closed)
    assert lines["schedule:engine>agent:aria"] == 6 and lines["tool:agent:aria>skills"] == 8
    assert not any(edge["kind"] == "delegation" for edge in closed["edges"])
    tool = next(edge for edge in closed["edges"] if edge["id"] == "tool:agent:aria>skills")
    assert tool["of"] == 2 and tool["parts"] == [{"label": "goals", "count": 6}, {"label": "health", "count": 2}]
    opened = _pure("drawing(['agent:aria'])", TREE, INSIDES)
    assert [(node["id"], node["depth"]) for node in opened["nodes"]][1:4] == [
        ("agent:aria", 0), ("agent:analyst", 1), ("agent:rpg_master", 1)]
    lines = _lines(opened)
    assert lines["schedule:engine>agent:aria"] == 4 and lines["schedule:engine>agent:analyst"] == 2
    # rpg_npc is under rpg_master, which is closed: its lines are rpg_master's; a count that is not known stays so.
    assert lines["schedule:engine>agent:rpg_master"] is None and lines["tool:agent:rpg_master>skills"] == 1
    assert lines["delegation:agent:aria>agent:analyst"] == 3
    deep = _pure("drawing(['agent:aria', 'agent:rpg_master'])", TREE, INSIDES)
    assert [(node["id"], node["depth"], node["under"]) for node in deep["nodes"]][4] == ("agent:rpg_npc", 2, "agent:rpg_master")
    # Opening an agent that is not drawn changes nothing.
    assert _pure("drawing(['agent:rpg_master'])", TREE, INSIDES) == closed


def test_an_open_node_draws_its_children_and_takes_their_lines_off_its_own():
    opened = _pure("drawing(['skills', 'gateway'])", TREE, INSIDES)
    children = [node for node in opened["nodes"] if node.get("child")]
    assert [(node["id"], node["layer"], node["depth"], node["under"]) for node in children] == [
        ("skill:goals", "skills", 1, "skills"), ("skills:more", "skills", 1, "skills")]
    lines = _lines(opened)
    # Aria stands for rpg_npc: 5 + 1 calls go to the skill, 2 stay on the line to Skills; a node that is
    # open without an answer (the gateway) is drawn as it was.
    assert lines["tool:agent:aria>skill:goals"] == 6 and lines["tool:agent:aria>skills"] == 2
    assert lines["model:engine>gateway"] == 9 and len(lines) == len(_lines(_pure("drawing([])", TREE, INSIDES))) + 1


def test_the_layout_puts_agents_under_their_parent_and_no_line_turns_back():
    plan = _pure("plan(['agent:aria', 'agent:rpg_master', 'skills'], false)", TREE, INSIDES)
    at = plan["places"]
    agents = [at[f"agent:{name}"] for name in ("aria", "analyst", "rpg_master", "rpg_npc")]
    # One column a layer; the agents top to bottom in the order of the tree, each level further in and smaller.
    assert [at[name]["slot"] for name in ("engine", "agent:aria", "skills", "skill:goals", "api", "store:memory")] == [0, 1, 2, 2, 3, 4]
    assert {agent["slot"] for agent in agents} == {1} and [agent["c"] for agent in agents] == sorted(agent["c"] for agent in agents)
    assert agents[0]["m"] < agents[1]["m"] == agents[2]["m"] < agents[3]["m"] and agents[1]["hc"] < agents[0]["hc"]
    assert all(a["c"] + a["hc"] < b["c"] - b["hc"] for a, b in zip(agents, agents[1:]))
    # The models stand beneath the layers, behind the layer that feeds them.
    assert at["gateway"]["outside"] and at["gateway"]["slot"] == 1 and at["gateway"]["c"] - at["gateway"]["hc"] > plan["high"]
    paths = plan["paths"]
    assert [step[0] for step in paths["schedule:engine>agent:aria"]] == ["M", "C"]
    assert [step[0] for step in paths["delegation:agent:aria>agent:analyst"]] == ["M", "C"]
    passing = [paths[name] for name in ("recall:engine>store:memory", "recall:engine>api", "model:engine>gateway",
                                        "ticket:agent:aria>store:memory", "result:agent:aria>store:memory")]
    for steps in passing:
        # Straight pieces and rounded corners only, and along the layers the line only goes forward: no loop.
        assert {step[0] for step in steps} == {"M", "L", "Q"}
        along = [number for step in steps for number in step[1::2][-1:]]
        assert along == sorted(along)
        across = [step[-1] for step in steps]
        assert min(across) < plan["low"] or max(across) > plan["high"]
    # Lines of one node and kind share their lane; lines of the same two nodes run side by side.
    lane = lambda steps: steps[4][-1]  # noqa: E731  (the end of the second corner: on the lane)
    assert lane(passing[0]) == lane(passing[1]) and lane(passing[3]) != lane(passing[4])
    assert abs(passing[3][0][2] - passing[4][0][2]) == 6
    assert plan["data"] == "M1.0 2.0"


def test_on_a_phone_the_layout_stacks_two_boxes_a_line():
    plan = _pure("plan(['agent:aria', 'agent:rpg_master'], true)", TREE, INSIDES)
    at = plan["places"]
    assert [at[name]["slot"] for name in ("engine", "agent:aria", "agent:analyst", "agent:rpg_master", "agent:rpg_npc", "skills", "gateway")] == [
        0, 1, 1, 2, 2, 3, 6]
    assert not at["gateway"]["outside"] and at["agent:aria"]["m"] == at["agent:analyst"]["m"] and plan["data"] == "M2.0 1.0"
    assert all(len(steps) >= 2 for steps in plan["paths"].values()) and len(plan["paths"]) == len(TREE["edges"])


def _serve(dashboard, **insides):
    for node_id, inside in insides.items():
        dashboard.api[f"/flow/node/{quote(node_id, safe='')}"] = inside


def _ids(page):
    return page.evaluate("[...document.querySelectorAll('.flow-node')].map(node => node.dataset.node)")


def test_a_press_opens_a_box_in_place_and_shows_its_figures_in_the_panel(page, dashboard):
    _serve(dashboard, **INSIDES)
    seen = _open(page, dashboard, answer=TREE)
    assert _ids(page) == ["engine", "agent:aria", "skills", "api", "store:memory", "gateway"]
    assert page.locator("#flow-panel").is_hidden() and page.locator('.flow-node[role="button"][tabindex="0"]').count() == 6
    aria = page.locator('[data-node="agent:aria"]')
    assert aria.get_attribute("aria-expanded") == "false"
    aria.click()
    page.wait_for_selector('[data-node="agent:analyst"]')
    assert _ids(page)[1:4] == ["agent:aria", "agent:analyst", "agent:rpg_master"]
    assert page.locator('[data-node="agent:aria"]').get_attribute("aria-expanded") == "true"
    assert page.locator('.flow-hit[aria-label="Aria to analyst, Delegation: 3"]').count() == 1
    # The panel: the figures of the answer in the figure style of the site, the lists, one link to its page.
    panel = page.locator("#flow-panel")
    assert panel.locator("h3").inner_text() == "Aria" and panel.locator("a").get_attribute("href") == "/agent-manager"
    figures = panel.locator("dl.status-figures").nth(0)
    assert figures.locator("dt").all_inner_texts() == ["Model", "Sub-agents"] and figures.locator("dd").all_inner_texts() == ["m-1", "2"]
    assert panel.locator("h4").all_inner_texts() == ["LINES", "SUB-AGENTS", "SESSIONS OF THE PERIOD"] or \
        [text.lower() for text in panel.locator("h4").all_inner_texts()] == ["lines", "sub-agents", "sessions of the period"]
    assert "not available" in panel.locator(".flow-panel-group").nth(2).inner_text()
    assert "/api/flow/node/agent%3Aaria" in seen.requests
    # A row that names an agent leads to it; a second press closes the box, the panel stays.
    panel.locator("button.flow-row-button", has_text="rpg_master").click()
    page.wait_for_function("document.querySelector('#flow-panel h3').textContent === 'rpg_master'")
    page.locator('[data-node="agent:aria"]').click()
    page.wait_for_function("document.querySelectorAll('.flow-node').length === 6")
    assert page.locator('[data-node="agent:aria"]').get_attribute("aria-expanded") == "false" and panel.is_visible()
    # Skills: its children under it, the lines to the children that carried the traffic, what an answer names as text.
    page.locator('[data-node="skills"]').click()
    page.wait_for_selector('[data-node="skill:goals"]')
    assert _ids(page)[2:5] == ["skills", "skill:goals", "skills:more"]
    assert page.locator('.flow-hit[aria-label="Aria to goals, Tool call: 6"]').count() == 1
    assert page.locator('.flow-hit[aria-label="Aria to Skills, Tool call: 2"]').count() == 1
    assert MARKUP in panel.inner_text() and page.locator("#flow img").count() == 0
    assert "1 failed" in panel.inner_text() and "Not available now: the skill registry." in panel.inner_text()
    # Several boxes may be open; the keyboard opens one as a press does.
    page.focus('[data-node="store:memory"]')
    page.keyboard.press("Enter")
    page.wait_for_function("document.querySelector('[data-node=\"store:memory\"]').getAttribute('aria-expanded') === 'true'")
    assert page.locator('[data-node="skill:goals"]').count() == 1 and "not available" in panel.inner_text()
    assert {call["method"] for call in dashboard.sent} == {"GET"} and seen.errors == []


def test_refresh_reads_again_pointing_dims_the_rest_and_the_table_is_short(page, dashboard):
    _serve(dashboard, **INSIDES)
    seen = _open(page, dashboard, answer=TREE)
    page.locator('[data-node="skills"]').click()
    page.wait_for_selector('[data-node="skill:goals"]')
    before = len(seen.requests)
    page.click("#flow-refresh")
    page.wait_for_function("!document.getElementById('flow-refresh').hasAttribute('aria-busy')")
    assert seen.requests[before:] == ["/api/flow", "/api/flow/node/skills"] and page.locator('[data-node="skill:goals"]').count() == 1
    assert page.locator("#flow-read").inner_text().startswith("read at ")
    assert page.locator("#flow-periods button").all_inner_texts() == ["1 hour", "24 hours", "7 days"]
    # Pointing at a box leaves it and its lines bright.
    page.hover('[data-node="store:memory"]')
    assert page.locator(".flow-svg.is-dimming").count() == 1
    assert page.locator('[data-node="store:memory"].is-lit').count() == 1 and page.locator('[data-node="api"].is-lit').count() == 0
    assert page.locator(".flow-edge.is-lit").count() == 3
    # The table: folded, one heading a kind with its explanation once, three columns, the idle lines behind one control.
    table = page.locator("#flow-table")
    assert not page.locator("details.flow-figures").evaluate("details => details.open")
    page.click(".flow-figures summary")
    assert table.locator("thead th").all_text_contents() == ["From", "To", "Count"]
    assert table.locator(".flow-group-name").all_inner_texts() == [kind["heading"] for kind in TREE["kinds"]]
    assert table.locator(".flow-group-what").nth(0).inner_text() == "What a scheduled run counts."
    schedule = table.locator("tbody").nth(0)
    assert [row.inner_text().split("\t") for row in schedule.locator("tr:not(.flow-group):not(.flow-still-row)").all()] == [
        ["Engine", "Aria", "4"], ["Engine", "analyst", "2"], ["Engine", "rpg_npc", "not available"]]
    assert schedule.locator(".flow-still").count() == 0
    assert table.locator("td.flow-figure").nth(0).evaluate("cell => [getComputedStyle(cell).textAlign, getComputedStyle(cell).whiteSpace]") == ["right", "nowrap"]
    assert seen.errors == []


def test_idle_lines_of_the_table_wait_behind_one_control_and_the_home_page_has_no_table(page, dashboard):
    _open(page, dashboard)
    page.click(".flow-figures summary")
    tools = page.locator("#flow-table tbody").nth(0)
    assert tools.locator("tr:visible").count() == 3 and tools.locator(".flow-still").inner_text() == "Show the 1 with no traffic"
    tools.locator(".flow-still").click()
    assert tools.locator("tr:visible").count() == 4 and tools.locator(".flow-still").inner_text() == "Hide the 1 with no traffic"
    assert page.locator("#flow-table tbody").nth(1).locator("td").all_inner_texts() == ["Engine", "Model gateway", "not available"]
    _open(page, dashboard, path="/")
    assert page.locator("#flow-table").count() == 0 and page.locator(".flow-node").count() == len(FLOW["nodes"])


# 15-H: a skill under the open Skills box opens in the panel; the skills that were not called are one line.
SKILL = {
    "id": "skill:goals", "kind": "skill", "label": "goals", "sub": "L2",
    "figures": [{"label": "Tools", "value": 5}, {"label": "Tool calls of the period", "value": 1234}],
    "groups": [{"key": "tools", "label": "Tools", "what": "The tools of its manifest.", "more": 0, "rows": [
        {"label": "list_goals", "count": 1200, "failures": 0}, {"label": "add_goal", "count": 34, "failures": 2}]}],
    "children": [
        {"id": "tool:goals:list_goals", "label": "list_goals", "sub": "1200 calls", "count": 1200, "role": "tool", "failures": 0},
        {"id": "tool:goals:add_goal", "label": "add_goal", "sub": "34 calls", "count": 34, "role": "tool", "failures": 2}],
    "more_children": 3, "edges": [], "link": None, "unavailable": [],
}
SIZES = """() => { const box = id => document.getElementById(id).getBoundingClientRect(), panel = document.getElementById('flow-panel');
    return [box('flow-stage').top, box('flow-stage').bottom, box('flow-panel').top, box('flow-panel').bottom, panel.scrollHeight, panel.clientHeight]; }"""


def test_a_pressed_skill_shows_its_called_tools_in_the_panel_and_skills_says_how_many_were_not_called(page, dashboard):
    _serve(dashboard, **{**INSIDES, "skills": {**INSIDES["skills"], "not_called": 27}, "skill:goals": SKILL})
    seen = _open(page, dashboard, answer=TREE)
    page.locator('[data-node="skills"]').click()
    page.wait_for_selector('[data-node="skill:goals"]')
    # Under the open box: the skills that were called, those not drawn, and last the count the read gives of those not called.
    assert _ids(page)[2:6] == ["skills", "skill:goals", "skills:more", "skills:idle"]
    idle = page.locator('[data-node="skills:idle"]')
    assert "27 not called" in idle.get_attribute("aria-label") and "is-more" in idle.get_attribute("class")
    # A press on the skill marks it, and the panel is the skill's: its name, then its tools that were called.
    page.locator('[data-node="skill:goals"]').click()
    page.wait_for_function("document.querySelector('#flow-panel h3').textContent === 'goals'")
    assert "is-selected" in page.locator('[data-node="skill:goals"]').get_attribute("class")
    panel = page.locator("#flow-panel")
    assert panel.locator("p.status-source").first.inner_text() == "Skill · L2"
    called = panel.locator(".flow-panel-called")
    assert called.locator("h4").inner_text().lower() == "tools called in the period"
    assert called.locator("dt").all_text_contents() == ["list_goals", "add_goal2 failed"]
    assert called.locator("dd").all_text_contents() == ["1,200", "34"] and "and 3 more" in called.inner_text()
    # Its failures are in the warning colour, and the line about boxes not drawn is not said of tools.
    assert page.evaluate("getComputedStyle(document.querySelector('.flow-panel-called .has-failures')).color") == "rgb(245, 158, 11)"
    assert "not drawn" not in panel.inner_text() and panel.locator(".flow-panel-group").first.get_attribute("class").endswith("flow-panel-called")
    assert "/api/flow/node/skill%3Agoals" in seen.requests and seen.errors == []


def test_beside_the_drawing_the_panel_is_as_high_as_the_drawing_and_on_a_phone_as_high_as_its_text(page, dashboard):
    lists = [{"key": f"list-{n}", "label": f"List {n}", "what": "Rows.", "more": 0,
              "rows": [{"label": f"row {m}", "count": m} for m in range(12)]} for n in range(8)]
    _serve(dashboard, **{**INSIDES, "agent:aria": {**INSIDES["agent:aria"], "groups": lists}})
    for width in (1440, 390):
        seen = _open(page, dashboard, answer=TREE, width=width)
        page.locator('[data-node="agent:aria"]').click()
        page.wait_for_selector("#flow-panel:not([hidden])")
        page.wait_for_selector('[data-node="agent:analyst"]')
        stage_top, stage_bottom, top, bottom, text, shown = page.evaluate(SIZES)
        if width == 1440:
            assert abs(top - stage_top) < 1 and abs(bottom - stage_bottom) < 1 and text > shown
        else:
            assert top >= stage_bottom and text <= shown + 1
        assert seen.errors == []


def test_on_a_phone_the_panel_is_beneath_the_drawing(page, dashboard):
    _serve(dashboard, **INSIDES)
    seen = _open(page, dashboard, answer=TREE, width=390)
    page.locator('[data-node="agent:aria"]').click()
    page.wait_for_selector("#flow-panel:not([hidden])")
    stage, panel = (page.evaluate("id => { const box = document.getElementById(id).getBoundingClientRect(); return [box.top, box.bottom]; }", name)
                    for name in ("flow-stage", "flow-panel"))
    assert panel[0] >= stage[1] and page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert seen.errors == []
