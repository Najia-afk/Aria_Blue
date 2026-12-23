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


# What GET /flow states the page can do with its answer (section `flow` of the catalog).
ABILITIES = {"idle": {"hidden": ["agent", "endpoint"], "muted": ["store"]}, "trace": {"by": "route"}}
FLOW = {
    "period": {"minutes": 60}, "periods": [60, 360, 1440], "refresh_seconds": 30, **ABILITIES,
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


def _open(page, dashboard, path="/architecture", answer=FLOW, width=1440, idle=True):
    """idle: the page as the tests before 16-U read it: the browser holds her choices "Hide idle" off and no box open,
    so that what had no traffic is drawn and every agent is closed; False: the page as it opens for the first time."""
    page.set_viewport_size({"width": width, "height": 900})
    dashboard.api["/flow"] = answer
    if idle:
        page.add_init_script("try { localStorage.setItem('aria.flow.idle', 'shown'); localStorage.setItem('aria.flow.open', '[]'); } catch (_) {}")
    seen = open_page(page, dashboard, path, "dark")
    page.wait_for_function("document.getElementById('flow-state').textContent !== 'Reading the flow…'")
    return seen


def test_the_block_is_one_script_and_one_partial_that_write_no_markup_and_name_no_other_host():
    script = (WEB / "static/js/flow.js").read_text(encoding="utf-8")
    partial = (WEB / "templates/_flow.html").read_text(encoding="utf-8")
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script and "document.write" not in script
    assert re.findall(r"https?://[^'\"\s]+", script + partial) == ["http://www.w3.org/2000/svg"]
    assert "pollWhenVisible(again" in script and "prefers-reduced-motion" in script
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
    "period": {"minutes": 60, "until": "2026-12-19T10:00:00+00:00"}, "periods": [60, 1440, 10080], "refresh_seconds": 30, **ABILITIES,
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
    assert [text.lower() for text in panel.locator("h4").all_inner_texts()][:3] == ["lines", "sub-agents", "sessions of the period"]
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


# 15-H: a skill under the open Skills box opens in the panel. 16-T: the skills that were not called are drawn, muted.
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


def test_a_pressed_skill_shows_its_called_tools_in_the_panel_and_idle_skills_are_muted_or_hidden_by_one_switch(page, dashboard):
    quiet = {"id": "skill:quiet", "label": "quiet", "sub": "0 calls", "count": 0, "role": "skill", "read": True}
    skills = {**INSIDES["skills"], "children": [*INSIDES["skills"]["children"], quiet], "more_children": 3, "idle": 3}
    _serve(dashboard, **{**INSIDES, "skills": skills, "skill:goals": SKILL})
    seen = _open(page, dashboard, answer=TREE)
    page.locator('[data-node="skills"]').click()
    page.wait_for_selector('[data-node="skill:goals"]')
    # One rule (16-T): what had no traffic is drawn, muted, after what moved; no "not called" line.
    assert _ids(page)[2:6] == ["skills", "skill:goals", "skill:quiet", "skills:more"]
    assert "is-quiet" in page.locator('[data-node="skill:quiet"]').get_attribute("class")
    assert "is-quiet" not in page.locator('[data-node="skill:goals"]').get_attribute("class")
    assert "not called" not in page.locator("#flow-svg").text_content()
    # "Hide idle" hides it and leaves one line with the number the read gives; what is beyond is what is not idle.
    page.check("#flow-hide-idle")
    assert _ids(page)[2:6] == ["skills", "skill:goals", "skills:more", "skills:idle"]
    idle = page.locator('[data-node="skills:idle"]')
    assert "3 idle" in idle.get_attribute("aria-label") and "is-more" in idle.get_attribute("class")
    assert "1 more" in page.locator('[data-node="skills:more"]').get_attribute("aria-label")
    page.uncheck("#flow-hide-idle")
    page.wait_for_selector('[data-node="skill:quiet"]')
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


# ── PKG 16-T: a trace is drawn over the boxes and listed in the panel; idle is one rule ──────────

def _trace_node(node_id, kind, label, at, basis, count=None, guards=(), sub=""):
    return {"id": node_id, "kind": kind, "label": label, "sub": sub, "at": at, "basis": basis, "guards": list(guards),
            **({"count": count} if basis == "measured" else {})}


def _step(kind, source, target, basis, count=None, guards=(), **more):
    return {"id": f"{kind}:{source}>{target}", "source": source, "target": target, "kind": kind, "basis": basis,
            "what": f"What a {kind} step says.", "guards": list(guards), **({"count": count} if basis == "measured" else {}), **more}


_TRACED = [
    _trace_node("job:j1", "job", "Morning", ["job:j1", "engine"], "measured", 3),
    _trace_node("agent:aria", "agent", "Aria", ["agent:aria"], "measured", 3, ["allowance"]),
    _trace_node("agent:analyst", "agent", "analyst", ["agent:analyst"], "measured", 1),
    _trace_node("tool:goals:add_goal", "tool", "add_goal", ["skill:goals", "skills"], "measured", 5, ["consent_gate"], sub="goals"),
    _trace_node("route:POST /goals", "route", "POST /goals", ["router:goals", "api"], "declared", guards=["signed_identity"], sub="goals"),
    _trace_node("route:GET /goals", "route", MARKUP, ["router:goals", "api"], "declared"),
    _trace_node("table:aria_data.goals", "table", "aria_data.goals", ["table:aria_data.goals", "store:memory"], "declared"),
]
TRACE = {
    "from": {"id": "job:j1", "kind": "job", "label": "Morning"}, "period": {"minutes": 60},
    "bases": [{"key": "measured", "label": "measured in the period", "what": ""}, {"key": "declared", "label": "declared in the code", "what": ""}],
    "kinds": [{"key": key, "label": label, "colour": colour, "through": through, "back": back} for key, label, colour, through, back in (
        ("schedule", "Scheduled run", "amber", None, False), ("delegation", "Delegation", "pink", None, False),
        ("tool", "Tool call", "cyan", None, False), ("request", "Request to the API", "cyan", "api_client", False),
        ("write", "Write", "blue", "orm", False), ("read", "Read", "green", "orm", True))],
    "steps": [
        _step("schedule", "job:j1", "agent:aria", "measured", 3, ["allowance"]),
        _step("tool", "agent:aria", "tool:goals:add_goal", "measured", 5, ["consent_gate"]),
        _step("delegation", "agent:aria", "agent:analyst", "measured", 1),
        _step("request", "tool:goals:add_goal", "route:POST /goals", "declared", guards=["signed_identity"], via="direct"),
        _step("request", "tool:goals:add_goal", "route:GET /goals", "declared", via="direct"),
        _step("write", "route:POST /goals", "table:aria_data.goals", "declared", how="add"),
        _step("read", "route:GET /goals", "table:aria_data.goals", "declared", how="select"),
    ],
    "nodes": _TRACED,
    "groups": [{"key": kind, "label": label, "bases": bases, "more": 0, "rows": [node for node in _TRACED if node["kind"] == kind]}
               for kind, label, bases in (("job", "Jobs", ["measured"]), ("agent", "Agents", ["measured"]), ("tool", "Tools", ["measured"]),
                                          ("route", "Routes", ["declared"]), ("table", "Tables", ["declared"]))],
    "guards": {"allowance": "the allowance at the model gateway", "consent_gate": "the consent gate", "signed_identity": "the signed caller"},
    "cut": [], "unavailable": [], "note": "A declared step is read from the code and carries no count.",
    # The same path answers the list of what can be traced.
    "items": [{"id": "job:j1", "kind": "job", "label": "Morning", "sub": "Aria"},
              {"id": "table:aria_data.goals", "kind": "table", "label": "aria_data.goals", "sub": ""},
              {"id": "tool:goals:add_goal", "kind": "tool", "label": MARKUP, "sub": "goals"},
              {"id": "skill:goals", "kind": "skill", "label": "goals", "sub": "2 tools"}],
    "matches": 2,
}
TRACE_LINES = """() => [...document.querySelectorAll('.flow-trace-step')].map(step => [step.getAttribute('aria-label'),
    step.classList.contains('is-declared'), step.querySelectorAll('.flow-trace-count').length,
    getComputedStyle(step.querySelector('.flow-trace-line')).strokeDasharray !== 'none', step.querySelectorAll('.flow-trace-guard').length,
    [...step.classList].find(name => name.startsWith('flow-colour-'))])"""
TRACED = "() => [...document.querySelectorAll('.flow-node.is-traced')].map(node => node.dataset.node)"


def _traces(seen):
    return [request for request in seen.requests if "/flow/trace" in request]


def test_the_filter_traces_what_is_chosen_measured_lines_are_solid_with_a_count_declared_ones_dashed_without(page, dashboard):
    dashboard.api["/flow/trace"] = TRACE
    seen = _open(page, dashboard, answer=TREE)
    # Nothing is asked of the trace until the filter is used; no trace, no line, no Clear.
    assert _traces(seen) == [] and page.locator(".flow-trace-step").count() == 0 and page.locator("#flow-trace-clear").is_hidden()
    page.fill("#flow-filter", "morn")
    page.wait_for_selector("#flow-filter-list [role=option]")
    assert [option.inner_text().split("\n")[:2] for option in page.locator("#flow-filter-list [role=option]").all()] == [["JOB", "Morning"]]
    # A name of the answer is text in the list too, and the list keeps the number of lines the answer gives.
    page.fill("#flow-filter", "goals")
    assert page.locator("#flow-filter-list [role=option]").count() == 2 and page.locator("#flow-filter-list img").count() == 0
    assert "1 more" in page.locator(".flow-filter-note").inner_text()
    page.fill("#flow-filter", "morn")
    page.press("#flow-filter", "ArrowDown")
    assert page.get_attribute("#flow-filter", "aria-activedescendant") == "flow-filter-option-0"
    page.press("#flow-filter", "Enter")
    page.wait_for_selector(".flow-trace-step")
    assert _traces(seen) == ["/api/flow/trace", "/api/flow/trace?from=job%3Aj1"]
    # Each line of the trace: [words, declared, figures on it, dashed, guard marks, the colour it takes].
    assert page.evaluate(TRACE_LINES) == [
        ["Engine to Aria, Scheduled run, measured: 3", False, 1, False, 1, "flow-colour-amber"],
        ["Aria to Skills, Tool call, measured: 5", False, 1, False, 1, "flow-colour-cyan"],
        ["Skills to API, Request to the API, declared, not counted", True, 0, True, 1, "flow-colour-cyan"],
        ["API to Memory, Write, declared, not counted", True, 0, True, 0, "flow-colour-blue"],
        ["Memory to API, Read, declared, not counted", True, 0, True, 0, "flow-colour-green"],
    ]
    assert page.locator(".flow-trace-step.is-measured .flow-trace-count").all_text_contents() == ["3", "5"]
    # The path is lit across the layers and the rest is dimmed; a hidden agent stands in its parent.
    assert sorted(page.evaluate(TRACED)) == ["agent:aria", "api", "engine", "skills", "store:memory"]
    assert "is-tracing" in page.get_attribute("#flow-svg", "class") and page.locator("#flow-trace-state").inner_text() == "Tracing Morning"
    dimmed = "node => Number(getComputedStyle(document.querySelector(`[data-node='${node}']`)).opacity)"
    page.wait_for_function(f"({dimmed})('gateway') < 0.5", timeout=3000)
    assert page.evaluate(dimmed, "engine") == 1
    # The panel lists the path in the order of the layers and says once per group how it is known.
    assert page.locator("#flow-panel-title").inner_text() == "Trace: Morning"
    assert page.evaluate("[...document.querySelectorAll('.flow-panel-trace [data-group]')].map(group => "
                         "[group.dataset.group, group.querySelector('.flow-trace-basis').textContent, group.querySelectorAll('dt').length])") == [
        ["job", "measured in the period", 1], ["agent", "measured in the period", 2], ["tool", "measured in the period", 1],
        ["route", "declared in the code", 2], ["table", "declared in the code", 1]]
    figures = page.evaluate("[...document.querySelectorAll('.flow-panel-trace dd')].map(cell => cell.textContent)")
    assert figures == ["3", "3", "1", "5", "", "", ""]
    assert page.locator(".flow-panel-trace img").count() == 0 and "◆ consent_gate: the consent gate" in page.locator("#flow-panel").inner_text()
    assert "measured in the period" in page.locator("#flow-legend").inner_text() and "declared in the code" in page.locator("#flow-legend").inner_text()
    # A step is pressed to trace from there; a press on an item of the drawing lights it without a second button (16-U); Clear ends it.
    page.click('.flow-panel-trace [data-trace="table:aria_data.goals"]')
    page.wait_for_function("document.querySelectorAll('.flow-trace-step').length > 0")
    assert _traces(seen)[-1] == "/api/flow/trace?from=table%3Aaria_data.goals"
    page.locator('[data-node="agent:aria"]').click()
    page.wait_for_timeout(300)
    assert _traces(seen)[-1] == "/api/flow/trace?from=agent%3Aaria" and page.locator(".flow-trace-go").count() == 0
    page.click("#flow-trace-clear")
    assert page.locator(".flow-trace-step").count() == 0 and "is-tracing" not in (page.get_attribute("#flow-svg", "class") or "")
    assert page.locator("#flow-trace-clear").is_hidden() and page.locator(".flow-panel-trace").count() == 0
    assert {call["method"] for call in dashboard.sent} == {"GET"} and seen.errors == []


def test_a_link_opens_the_page_on_a_trace_also_of_one_conversation_and_on_a_phone_nothing_is_wider_than_the_screen(page, dashboard):
    dashboard.api["/flow/trace"] = {**TRACE, "from": {"id": "session:s", "kind": "session", "label": "Conversation of Aria"}, "period": None}
    session = "0f8fad5b-d9cb-469f-a165-70867728950e"
    seen = _open(page, dashboard, path=f"/architecture?trace=session:{session}", width=390)
    page.wait_for_selector(".flow-trace-step")
    assert _traces(seen) == [f"/api/flow/trace?from=session%3A{session}"]
    assert page.locator("#flow-panel-title").inner_text() == "Trace: Conversation of Aria" and not page.locator("#flow-trace-clear").is_hidden()
    assert page.locator(".flow-trace-step.is-declared .flow-trace-count").count() == 0
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    # The panel is beneath the drawing, and the filter is reached and used with the keyboard alone.
    stage, panel = page.locator("#flow-stage").bounding_box(), page.locator("#flow-panel").bounding_box()
    assert panel["y"] >= stage["y"] + stage["height"] - 1
    page.click("#flow-trace-clear")
    page.focus("#flow-filter")
    page.keyboard.type(session.upper())
    page.keyboard.press("Enter")
    page.wait_for_selector(".flow-trace-step")
    # A conversation is not in the list: its id is pasted whole.
    assert _traces(seen)[-1] == f"/api/flow/trace?from=session%3A{session.upper()}" and seen.errors == []


def test_hide_idle_hides_the_agents_without_traffic_behind_one_line():
    answer = {**TREE, "nodes": [*TREE["nodes"], _node("agent:sleeper", "agents", "sleeper", "agent", parent=None, opens=False),
                                _node("agent:unknown", "agents", "unknown", "agent", parent=None, opens=False)],
              "edges": [*TREE["edges"], _edge("engine", "agent:sleeper", "schedule", 0), _edge("engine", "agent:unknown", "schedule", None)]}
    shown = _pure("flow.graph(args[0], new Map(), new Set(), false)", answer)
    agents = [(node["id"], node.get("idle", False)) for node in shown["nodes"] if node["id"].startswith("agent")]
    # A count that is not available makes nobody idle; the idle agent is drawn after those that moved.
    assert agents == [("agent:aria", False), ("agent:unknown", False), ("agent:sleeper", True)]
    hidden = _pure("flow.graph(args[0], new Map(), new Set(), true)", answer)
    assert [node["id"] for node in hidden["nodes"] if node["layer"] == "agents"] == ["agent:aria", "agent:unknown", "agents:idle"]
    assert next(node["label"] for node in hidden["nodes"] if node["id"] == "agents:idle") == "1 idle"
    assert not any("sleeper" in edge["id"] for edge in hidden["edges"])


def test_declared_embedding_route_remains_visible_with_idle_hidden():
    answer = {
        "nodes": [_node("chat_engine", "turn", "Chat engine"), _node("model_service", "models", "Model service")],
        "edges": [{**_edge("chat_engine", "model_service", "embedding", None), "basis": "declared"}],
    }
    drawing = _pure("flow.graph(args[0], new Map(), new Set(), true)", answer)
    assert len(drawing["edges"]) == 1
    assert drawing["edges"][0]["basis"] == "declared" and drawing["edges"][0]["count"] is None


def test_the_chat_header_has_one_link_to_the_open_conversation_on_the_diagram():
    chat = (WEB / "templates/engine_chat.html").read_text(encoding="utf-8")
    assert chat.count('id="chatOnDiagram"') == 1 and chat.count("On the architecture diagram") == 1
    header = chat[chat.index('<div class="chat-header">'):chat.index('<div class="chat-status">')]
    assert '<a id="chatOnDiagram" href="/architecture" hidden' in header
    assert "`/architecture?trace=session:${encodeURIComponent(sessionId)}`" in chat and "link.hidden = !sessionId" in chat
    # The diagram is not embedded in the chat page.
    assert "_flow.html" not in chat and "flow.js" not in chat


def test_the_label_the_icon_and_the_colour_of_a_box_or_a_line_are_the_answers_not_the_scripts(page, dashboard):
    script = (WEB / "static/js/flow.js").read_text(encoding="utf-8")
    partial = (WEB / "templates/_flow.html").read_text(encoding="utf-8")
    # No icon and no kind of line is typed in the script; the partial holds colours by token, not by kind.
    assert not re.search(r"[\U0001F300-\U0001FAFF\u2600-\u26FF]", script) and "flow-kind-" not in partial
    answer = {**FLOW, "nodes": [{**node, "icon": "#"} if node["id"] == "engine" else node for node in FLOW["nodes"]],
              "kinds": [{**kind, "colour": "cyan" if kind["key"] == "tool" else "nothing"} for kind in FLOW["kinds"]]}
    seen = _open(page, dashboard, answer=answer)
    assert page.locator('[data-node="engine"] .flow-node-icon').text_content() == "#"
    line = page.locator(".flow-edge.flow-kind-tool").first
    assert "flow-colour-cyan" in line.get_attribute("class")
    colour = "element => getComputedStyle(element).getPropertyValue('--flow-colour').trim()"
    assert line.evaluate(colour) == "#22d3ee" and page.locator("#flow-legend li.flow-colour-cyan").count() == 1
    # A token the page does not hold falls back to the colour of the text.
    assert page.locator(".flow-edge.flow-kind-recall").first.evaluate(colour) != "#22d3ee" and seen.errors == []


# ── PKG 16-U: what did not move is out of sight until she asks for it ────────────────────────────

NOT_COUNTED = "not counted: a count would read the whole table"


def _table(name, count):
    dash = {} if count is not None else {"sub": "—", "counted": False, "title": NOT_COUNTED}
    return {"id": f"table:aria_data.{name}", "label": name, "sub": f"{count} written", "count": count, "role": "table", **dash}


def _store_inside(node_id, label, children, rows=()):
    return {"id": node_id, "kind": "store", "label": label, "sub": "", "figures": [], "more_children": 0, "limit": 12, "edges": [],
            "groups": [{"key": "tables", "label": "Tables", "what": "", "more": 0, "rows": list(rows)}], "children": children,
            "idle": sum(1 for child in children if not child["count"])}


ROUTERS = {"id": "api", "kind": "api", "label": "API", "sub": "", "figures": [], "groups": [], "more_children": 5, "limit": 3, "idle": 0,
           "edges": [], "children": [{"id": f"router:r{at}", "label": f"r{at}", "sub": "3 routes", "count": None, "role": "router",
                                      "no_count": True} for at in range(3)]}
# A store group in which nothing was written stands before the one that moved; an agent without a run; an API that opens.
QUIET = {**TREE, "nodes": [*[{**node, "opens": True} if node["id"] == "api" else node for node in TREE["nodes"][:7]],
                           _node("store:still", "database", "Still", "store", opens=True), *TREE["nodes"][7:],
                           _node("agent:sleeper", "agents", "sleeper", "agent", parent=None, opens=False)],
         "edges": [*TREE["edges"], _edge("engine", "agent:sleeper", "schedule", 0)]}


def test_what_did_not_move_is_out_of_sight_as_the_page_opens_and_her_choice_is_kept(page, dashboard):
    memory = _store_inside("store:memory", "Memory", [_table("memories", 2), _table("thoughts", 0), _table("aside", None)], rows=[
        {"label": "aria_data.memories", "count": 2, "sub": "about 9 rows"},
        {"label": "aria_data.aside", "count": None, "sub": "about 1 rows", "uncounted": NOT_COUNTED}])
    _serve(dashboard, **{"store:memory": memory, "api": ROUTERS,
                         "store:still": _store_inside("store:still", "Still", [_table("calm", None), _table("slow", 0)])})
    _open(page, dashboard, answer=QUIET, idle=False)
    under = lambda box: [node for node in _ids(page) if node.startswith(("table:", "router:", f"{box}:"))]  # noqa: E731
    words = lambda node: page.locator(f'[data-node="{node}"]').get_attribute("aria-label")  # noqa: E731
    # The switch is on as the page opens: the agent without a run is behind one line.
    assert page.is_checked("#flow-hide-idle") and "agent:sleeper" not in _ids(page) and "1 idle" in words("agents:idle")
    # An agent that has agents under it is open: who delegated to whom, and how often, is in sight without a press.
    assert page.locator('[data-node="agent:aria"]').get_attribute("aria-expanded") == "true"
    assert page.locator('.flow-hit[aria-label="Aria to analyst, Delegation: 3"]').count() == 1
    # No figure of a line covers another figure or a box.
    assert page.evaluate("""() => { const boxes = [...document.querySelectorAll('.flow-count')].filter(text => text.textContent).map(text => text.getBoundingClientRect());
        const nodes = [...document.querySelectorAll('.flow-node rect')].map(rect => rect.getBoundingClientRect());
        const covers = (a, b) => a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5;
        return boxes.filter((box, at) => boxes.slice(at + 1).some(other => covers(box, other)) || nodes.some(node => covers(box, node))).length; }""") == 0
    # A store group without a write: closed, muted, after the group that moved.
    still = page.locator('[data-node="store:still"]')
    assert _ids(page).index("store:memory") < _ids(page).index("store:still")
    assert "is-quiet" in still.get_attribute("class") and still.get_attribute("aria-expanded") == "false"
    assert "is-quiet" not in page.locator('[data-node="store:memory"]').get_attribute("class")
    # Open, a box draws what moved and one line for the rest; the panel holds a dash with its reason, once.
    page.locator('[data-node="store:memory"]').click()
    page.wait_for_selector('[data-node="store:memory:idle"]')
    assert under("store:memory") == ["table:aria_data.memories", "store:memory:idle"] and "2 idle" in words("store:memory:idle")
    dashes = page.locator("#flow-panel dd[title]")
    assert dashes.all_text_contents() == ["—"] and dashes.first.get_attribute("title") == NOT_COUNTED
    assert "not available" not in page.locator("#flow-panel").inner_text() and "not counted" not in page.locator("#flow-panel").inner_text()
    # Opening an idle group by hand still works: one muted line in place of its tables.
    still.click()
    page.wait_for_selector('[data-node="store:still:idle"]')
    assert under("store:still") == ["table:aria_data.memories", "store:still:idle"] and "2 idle" in words("store:still:idle")
    assert "is-quiet" in page.locator('[data-node="store:still:idle"]').get_attribute("class")
    # The routers have no count: the first of them, and how many more are in the panel.
    page.locator('[data-node="api"]').click()
    page.wait_for_selector('[data-node="router:r0"]')
    assert under("api")[:4] == ["router:r0", "router:r1", "router:r2", "api:more"] and "5 more" in words("api:more")
    drawn = page.locator("#flow-svg").text_content()
    assert "not counted" not in drawn.replace(NOT_COUNTED, "") and "0 written" not in drawn and NOT_COUNTED not in drawn
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    # The switch off: everything is drawn, what is not counted as a dash with its reason as the title.
    page.uncheck("#flow-hide-idle")
    page.wait_for_selector('[data-node="table:aria_data.aside"]')
    aside = page.locator('[data-node="table:aria_data.aside"]')
    assert aside.locator(".flow-node-sub").text_content() == "—" and aside.locator("title").text_content() == NOT_COUNTED
    assert "is-quiet" in aside.get_attribute("class") and "agent:sleeper" in _ids(page)
    assert not [text for text in page.locator(".flow-node-sub").all_text_contents() if "not counted" in text]
    # Her choice is kept in the browser: the page opens again as she left it.
    seen = _open(page, dashboard, answer=QUIET, idle=False)
    assert not page.is_checked("#flow-hide-idle") and "agent:sleeper" in _ids(page) and seen.errors == []
    page.wait_for_selector('[data-node="store:memory"][aria-expanded="true"]')
    assert page.locator('[data-node="api"]').get_attribute("aria-expanded") == "true"


def test_with_the_idle_hidden_an_open_api_draws_the_routers_of_the_lit_trace_and_a_box_the_children_on_its_path():
    trace = {"nodes": [_trace_node("route:GET /x", "route", "GET /x", ["router:r7", "api"], "declared", sub="r7"),
                       _trace_node("route:GET /y", "route", "GET /y", ["router:r1", "api"], "declared", sub="r1"),
                       {**_trace_node("table:aria_data.slow", "table", "aria_data.slow", ["table:aria_data.slow", "store:still"], "declared"),
                        "short": "slow"},
                       _trace_node("agent:aria", "agent", "Aria", ["agent:aria"], "measured", 3)]}
    insides = {"api": ROUTERS, "store:still": _store_inside("store:still", "Still", [_table("calm", None), _table("slow", 0)])}
    expression = "flow.graph(args[0], new Map(Object.entries(args[1])), new Set(['api', 'store:still']), true, flow.pathChildren(args[2]))"
    nodes = _pure(expression, QUIET, insides, trace)["nodes"]
    under = lambda box: [(node["id"], node["label"]) for node in nodes if node.get("under") == box]  # noqa: E731
    # A router the read does not hold among its children is drawn when the trace passes through it.
    assert under("api") == [("router:r1", "r1"), ("router:r7", "r7"), ("api:more", "6 more")]
    # A table on the path is drawn though nothing was written to it, without a 0 beside it; the other stays behind the line.
    assert under("store:still") == [("table:aria_data.slow", "slow"), ("store:still:idle", "1 idle")]
    assert next(node for node in nodes if node["id"] == "table:aria_data.slow")["sub"] == ""
    # Without a trace: the first routers by their number of routes, and no table at all.
    nodes = _pure(expression, QUIET, insides, None)["nodes"]
    assert under("api") == [("router:r0", "r0"), ("router:r1", "r1"), ("router:r2", "r2"), ("api:more", "5 more")]
    assert under("store:still") == [("store:still:idle", "2 idle")]


def test_a_press_lights_the_relations_of_an_item_and_the_lines_end_on_the_children_on_its_path(page, dashboard):
    dashboard.api["/flow/trace"] = {**TRACE, "from": {"id": "agent:aria", "kind": "agent", "label": "Aria"}}
    _serve(dashboard, **{**INSIDES, "store:memory": _store_inside("store:memory", "Memory", [_table("memories", 2)])})
    seen = _open(page, dashboard, answer=TREE, idle=False)
    lines = lambda: [line[0] for line in page.evaluate(TRACE_LINES)]  # noqa: E731
    # One press: the item opens, its panel shows it, and its relations are lit: the answer of the trace from it.
    page.locator('[data-node="agent:aria"]').click()
    page.wait_for_selector(".flow-trace-step")
    asked = ["/api/flow/trace?from=agent%3Aaria"]
    assert _traces(seen) == asked and page.locator(".flow-trace-go").count() == 0
    assert page.locator('[data-node="agent:aria"]').get_attribute("aria-expanded") == "true"
    assert page.locator("#flow-panel h3").inner_text() == "Aria" and page.locator("#flow-trace-state").inner_text() == "Tracing Aria"
    assert page.locator(".flow-panel-trace h4").first.inner_text().lower() == "trace: aria"
    assert "Aria to Skills, Tool call, measured: 5" in lines()
    # A box of a layer is no item: it opens, the relation stays lit, and its line now ends on the child on the path.
    page.locator('[data-node="skills"]').click()
    page.wait_for_selector('[data-node="skill:goals"]')
    assert _traces(seen) == asked
    assert "Aria to goals, Tool call, measured: 5" in lines() and "goals to API, Request to the API, declared, not counted" in lines()
    assert not [line for line in lines() if "to Skills" in line or line.startswith("Skills to")]
    assert {"skills", "skill:goals"} <= set(page.evaluate(TRACED))
    # A table on the path is drawn under its open group though nothing was written to it, and the lines end on it.
    page.locator('[data-node="store:memory"]').click()
    page.wait_for_selector('[data-node="table:aria_data.goals"]')
    assert "API to aria_data.goals, Write, declared, not counted" in lines() and "aria_data.goals to API, Read, declared, not counted" in lines()
    # The rule of a trace stands: measured is solid with its count, declared is dashed with none.
    assert all(dashed == declared and counts == (0 if declared else 1) for _, declared, counts, dashed, _, _ in page.evaluate(TRACE_LINES))
    # A table is an item too; a press on empty space puts the layer view back.
    page.locator('[data-node="table:aria_data.goals"]').click()
    page.wait_for_timeout(300)
    assert _traces(seen)[-1] == "/api/flow/trace?from=table%3Aaria_data.goals" and "/api/flow/node/table%3Aaria_data.goals" not in seen.requests
    page.click("#flow-stage", position={"x": 4, "y": 4})
    assert page.locator(".flow-trace-step").count() == 0 and "is-tracing" not in (page.get_attribute("#flow-svg", "class") or "")
    assert page.locator("#flow-trace-clear").is_hidden() and page.locator('[data-node="table:aria_data.goals"]').count() == 0
    assert page.locator('[data-node="table:aria_data.memories"]').count() == 1 and seen.errors == []


def test_a_declared_line_is_dashed_without_a_figure_and_a_tool_call_has_a_head_at_each_end_through_the_guards(page, dashboard):
    sentence = "A line with a head at each end is a request and its answer."
    answer = {**TREE, "legend": [sentence],
              "kinds": [*[{**kind, "both": kind["key"] == "tool"} for kind in TREE["kinds"]],
                        {"key": "dashboard", "label": "Dashboard read", "heading": "Dashboard reads", "what": "Declared."}],
              "nodes": [*TREE["nodes"][:6], _node("guards", "api", "Security and guards", opens=True), *TREE["nodes"][6:]],
              "edges": [*TREE["edges"], {**_edge("engine", "api", "dashboard", None), "basis": "declared"},
                        _edge("skills", "guards", "tool", 8), _edge("guards", "api", "tool", 8)]}
    dashboard.api["/flow/trace"] = {**TRACE, "kinds": [
        {**kind, "both": kind["key"] in ("tool", "request"), "through": ["api_client", "guards"] if kind["key"] == "request" else kind["through"]}
        for kind in TRACE["kinds"]]}
    seen = _open(page, dashboard, answer=answer)
    dash = "element => getComputedStyle(element).strokeDasharray"
    # Declared: dashed, no figure, no dot, and its words say so; it is not a count that is missing.
    stated = page.locator(".flow-edge.is-declared")
    assert stated.count() == 1 and stated.locator(".flow-line").evaluate(dash) != "none"
    assert stated.locator(".flow-hit").get_attribute("aria-label") == "Engine to API, Dashboard read: declared, not counted"
    assert stated.locator(".flow-count").text_content() == "" and stated.locator("circle").count() == 0
    # Measured: solid, with its figure.
    measured = page.locator('.flow-edge:has(.flow-hit[aria-label="Skills to Security and guards, Tool call: 8"])')
    assert measured.locator(".flow-line").evaluate(dash) == "none" and measured.locator(".flow-count").text_content() == "8"
    # A tool call is a request and its answer: a head at each end, and the legend says so in one sentence.
    heads = page.evaluate("Object.fromEntries([...document.querySelectorAll('.flow-edge')].map(edge => "
                          "[edge.querySelector('.flow-hit').getAttribute('aria-label'), edge.querySelectorAll('.flow-head').length]))")
    assert heads["Skills to Security and guards, Tool call: 8"] == heads["Security and guards to API, Tool call: 8"] == 2
    assert heads["Engine to Model gateway, Provider request: 9"] == heads["Engine to API, Dashboard read: declared, not counted"] == 0
    assert page.locator("#flow-legend").inner_text().count(sentence) == 1
    # The legend names the kinds of the lines that are drawn and no other: the delegation is under a closed agent.
    entries = page.locator("#flow-legend li:not(.flow-legend-note)").all_inner_texts()
    assert "Dashboard read" in entries and "Tool call" in entries and "Delegation" not in entries
    cell = page.locator("#flow-table td.flow-figure[title]")
    assert cell.count() == 1 and cell.text_content() == "—" and "unavailable" not in cell.get_attribute("class")
    # A lit relation enters the API through the guards; a request has two heads, a read keeps its one, back.
    page.locator('[data-node="agent:aria"]').click()
    page.wait_for_selector(".flow-trace-step")
    heads = page.evaluate("Object.fromEntries([...document.querySelectorAll('.flow-trace-step')].map(step => "
                          "[step.getAttribute('aria-label'), step.querySelectorAll('.flow-trace-head').length]))")
    assert heads["Skills to Security and guards, Request to the API, declared, not counted"] == 2
    assert heads["Security and guards to API, Request to the API, declared, not counted"] == 2
    assert heads["Aria to Skills, Tool call, measured: 5"] == 2 and heads["Engine to Aria, Scheduled run, measured: 3"] == 1
    assert heads["Memory to API, Read, declared, not counted"] == 1 and "guards" in page.evaluate(TRACED) and seen.errors == []


def test_an_idle_endpoint_is_behind_one_line_of_its_layer_until_a_lit_trace_passes_through_it():
    answer = {**TREE, "layers": [*TREE["layers"], {"key": "out", "label": "Endpoints", "outside": True}],
              "nodes": [*TREE["nodes"], _node("endpoint:a", "out", "A", "endpoint"), _node("endpoint:b", "out", "B", "endpoint")],
              "edges": [*TREE["edges"], _edge("skills", "endpoint:a", "tool", 3), _edge("skills", "endpoint:b", "tool", 0)]}
    there = lambda drawing: [node["id"] for node in drawing["nodes"] if node["layer"] == "out"]  # noqa: E731
    hidden = _pure("flow.graph(args[0], new Map(), new Set(), true)", answer)
    assert there(hidden) == ["endpoint:a", "out:idle"] and not [edge for edge in hidden["edges"] if "endpoint:b" in edge["id"]]
    shown = _pure("flow.graph(args[0], new Map(), new Set(), false)", answer)
    assert [(node["id"], node.get("idle", False)) for node in shown["nodes"] if node["layer"] == "out"] == [("endpoint:a", False), ("endpoint:b", True)]
    trace = {"nodes": [_trace_node("endpoint:b", "endpoint", "B", ["endpoint:b"], "declared")]}
    assert there(_pure("flow.graph(args[0], new Map(), new Set(), true, flow.pathChildren(args[1]))", answer, trace)) == ["endpoint:a", "endpoint:b"]
    # The endpoints stand beside the layers, after the models, under their own caption.
    places = _pure("plan([], false)", answer, {})["places"]
    assert places["endpoint:a"]["outside"] and places["endpoint:a"]["caption"] == "Endpoints" and places["gateway"]["caption"] == "Models"
    assert places["endpoint:a"]["slot"] > places["gateway"]["slot"]


def test_a_router_says_its_requests_and_failures_and_the_page_says_once_from_when_requests_are_measured(page, dashboard):
    routers = {**ROUTERS, "idle": 1, "more_children": 0, "children": [
        {"id": "router:r0", "label": "r0", "sub": "40 · 2 failed", "count": 40, "failures": 2, "role": "router"},
        {"id": "router:r1", "label": "r1", "sub": "0 requests", "count": 0, "failures": 0, "role": "router"}]}
    answer = {**QUIET, "recording": {"since": "2026-12-19T08:00:00+00:00", "words": "Requests are measured from {since}."},
              "edges": [*QUIET["edges"], {**_edge("engine", "agent:aria", "tool", 5), "measured": {"label": "Requests of the scheduler", "count": 4}}]}
    _serve(dashboard, api=routers)
    seen = _open(page, dashboard, answer=answer, idle=False)
    # Once, near the legend, with the time as the browser writes it.
    said = page.locator("#flow-legend .flow-legend-recording")
    assert said.count() == 1 and said.inner_text().startswith("Requests are measured from ") and "{since}" not in said.inner_text()
    assert "2026" in said.inner_text()
    # A router is busy or idle now: the idle one is behind the line, the failures are in the warning colour.
    page.locator('[data-node="api"]').click()
    page.wait_for_selector('[data-node="router:r0"]')
    assert [node for node in _ids(page) if node.startswith(("router:", "api:"))] == ["router:r0", "api:idle"]
    busy = page.locator('[data-node="router:r0"]')
    assert busy.locator(".flow-node-sub").text_content() == "40 · 2 failed"
    assert busy.locator(".flow-node-sub").evaluate("element => getComputedStyle(element).fill") == "rgb(245, 158, 11)"
    # A line that holds a second figure names it in its hover text.
    page.focus('.flow-hit[aria-label="Engine to Aria, Tool call: 5"]')
    assert "Requests of the scheduler: 4" in page.locator("#flow-tip").inner_text().split("\n") and seen.errors == []


def test_a_lit_trace_ends_with_its_model_calls_and_the_panel_lists_the_models_and_says_what_has_no_run(page, dashboard):
    model = {**_trace_node("model:m-1", "model", "Model One", ["model:m-1", "gateway"], "measured", 6, sub="runtime-a"), "tokens_in": 600, "tokens_out": 60}
    said = "5 model rows of the period have no run and cannot be tied to an item."
    dashboard.api["/flow/trace"] = {
        **TRACE, "model_rows": {"count": 5, "words": said},
        "kinds": [*TRACE["kinds"], {"key": "model", "label": "Model call", "colour": "violet", "through": None, "back": False}],
        "steps": [*TRACE["steps"], _step("model", "chat_engine", "gateway", "measured", 9, failures=1, failures_by="of the model rows"),
                  _step("model", "gateway", "model:m-1", "measured", 6)],
        "nodes": [*_TRACED, _trace_node("chat_engine", "turn", "Chat engine", ["engine"], "measured", 9),
                  _trace_node("gateway", "gateway", "Model gateway", ["gateway"], "measured", 9), model],
        "groups": [*TRACE["groups"], {"key": "model", "label": "Model calls", "bases": ["measured"], "more": 0, "rows": [model]}]}
    seen = _open(page, dashboard, path="/architecture?trace=job:j1", answer=TREE)
    page.wait_for_selector(".flow-trace-step")
    # The models row is part of the lit relation: a solid line with its count to the gateway, which is not dimmed.
    line = next(line for line in page.evaluate(TRACE_LINES) if line[0] == "Engine to Model gateway, Model call, measured: 9")
    assert line[1:4] == [False, 1, False] and line[5] == "flow-colour-violet" and "gateway" in page.evaluate(TRACED)
    page.wait_for_function("Number(getComputedStyle(document.querySelector(\"[data-node='gateway']\")).opacity) === 1", timeout=3000)
    # The panel: the models with their provider and tokens, measured; a model is the end of a path, not a button.
    group = page.locator('.flow-panel-trace [data-group="model"]')
    assert group.locator("h4").inner_text().lower() == "model calls" and group.locator(".flow-trace-basis").inner_text() == "measured in the period"
    assert group.locator("dt").all_text_contents() == ["Model Oneruntime-a · 600 tokens in · 60 out"] and group.locator("dd").all_text_contents() == ["6"]
    assert group.locator("button").count() == 0 and page.locator('.flow-panel-trace [data-group="job"] button').count() == 1
    words = page.locator("#flow-panel").inner_text()
    assert words.count(said) == 1 and "Failed calls, of the model rows: Model gateway 1." in words and seen.errors == []


def test_an_open_provider_is_joined_to_each_of_its_models_and_to_no_model_of_another_provider(page, dashboard):
    line = lambda source, target, count, **more: {**_edge(source, target, "model", count), **more}  # noqa: E731
    child = lambda node_id, label, count, **more: {"id": node_id, "label": label, "sub": f"{count} requests", "count": count, **more}  # noqa: E731
    inside = lambda node_id, children, edges: {"id": node_id, "kind": "models", "label": node_id, "sub": "", "figures": [], "groups": [],  # noqa: E731
                                               "children": children, "more_children": 0, "idle": 0, "limit": 12, "edges": edges}
    its_models = {"key": "models", "label": "Its models", "what": "", "more": 0, "rows": [{"label": "a", "count": 20}, {"label": "b", "count": 5}]}
    answer = {**TREE, "nodes": [*TREE["nodes"], _node("provider", "models", "Providers", opens=True), _node("models", "models", "Models", opens=True)],
              "edges": [*TREE["edges"], line("gateway", "provider", 30), line("provider", "models", 30)]}
    _serve(dashboard, provider=inside("provider", [child("provider:hosted", "hosted", 25, groups=[its_models]), child("provider:local", "local", 5)], [
        line("gateway", "provider:hosted", 25), line("gateway", "provider:local", 5),
        line("provider:hosted", "models", 25, source_box="provider"), line("provider:local", "models", 5, source_box="provider")]),
           models=inside("models", [child("model:a", "a", 20), child("model:b", "b", 5), child("model:c", "c", 5)], [
               line("provider:hosted", "model:a", 20, source_box="provider"), line("provider:hosted", "model:b", 5, source_box="provider"),
               line("provider:local", "model:c", 5, source_box="provider")]))
    seen = _open(page, dashboard, answer=answer)
    lines = lambda: {label.split(", ")[0]: int(label.rsplit(": ", 1)[1]) for label in page.evaluate(  # noqa: E731
        "[...document.querySelectorAll('.flow-edge .flow-hit')].map(hit => hit.getAttribute('aria-label'))") if "Provider request" in label
        and ("hosted" in label or "local" in label or "Providers" in label or "Models" in label)}
    assert lines() == {"Model gateway to Providers": 30, "Providers to Models": 30}
    # Providers open: what enters ends on each provider, and each provider goes on to the border of the closed box of the models.
    page.locator('[data-node="provider"]').click()
    page.wait_for_selector('[data-node="provider:hosted"]')
    assert lines() == {"Model gateway to hosted": 25, "Model gateway to local": 5, "hosted to Models": 25, "local to Models": 5}
    # Both open: a line from a provider to each of its models and to no model of another provider; the figures add up.
    page.locator('[data-node="models"]').click()
    page.wait_for_selector('[data-node="model:c"]')
    assert lines() == {"Model gateway to hosted": 25, "Model gateway to local": 5, "hosted to a": 20, "hosted to b": 5, "local to c": 5}
    # A provider's panel lists its models with their counts.
    page.locator('[data-node="provider:hosted"]').click()
    page.wait_for_function("document.querySelector('#flow-panel h3').textContent === 'hosted'")
    group = page.locator("#flow-panel .flow-panel-group", has_text="Its models")
    assert group.locator("dt").all_text_contents() == ["a", "b"] and group.locator("dd").all_text_contents() == ["20", "5"]
    # Only the models open: the box of the providers stands for each provider.
    page.locator('[data-node="provider"]').click()
    page.wait_for_function("!document.querySelector('[data-node=\"provider:hosted\"]')")
    assert lines() == {"Model gateway to Providers": 30, "Providers to a": 20, "Providers to b": 5, "Providers to c": 5} and seen.errors == []
