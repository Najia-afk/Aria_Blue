"""Soul and identity: /identity-flow is the drawing of the architecture page on the answers of GET /identity-flow, and
the three diagrams follow one set of rules.

No live service, no network: the answers are those the routes give for the rows of test_identity_flow.py and
test_memory_flow.py, served through the dashboard's proxy to a headless browser of this module's own.
"""
from urllib.parse import quote

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_identity_flow import MAP, api  # noqa: E402, F401
from tests.unit.test_memory_flow import api as memory_api  # noqa: E402, F401
from tests.unit.test_soul_and_swarm_pages import browser, dashboard, open_page, page  # noqa: E402, F401
from tests.unit.test_web_flow import FLOW, _pure  # noqa: E402
from tests.unit.test_web_memory_flow import DRAWN, SHOW_IDLE  # noqa: E402

LIT = "[...document.querySelectorAll('.flow-node.is-traced')].map(node => node.dataset.node)"


def _serve(dashboard, client):  # noqa: F811
    dashboard.api["/identity-flow"] = answer = client.get("/identity-flow").json()
    for node in answer["nodes"]:
        dashboard.api[f"/identity-flow/node/{quote(node['id'], safe='')}"] = client.get(f"/identity-flow/node/{node['id']}").json()
    return answer


def _open(page, dashboard, client, theme="dark", width=1440, idle=False):  # noqa: F811
    answer = _serve(dashboard, client)
    page.set_viewport_size({"width": width, "height": 900})
    if idle:
        page.add_init_script(SHOW_IDLE)
    seen = open_page(page, dashboard, "/identity-flow", theme)
    page.wait_for_selector('[data-node="file:SOUL.md"]')
    return seen, answer


def test_the_three_pages_have_the_same_controls_and_stand_together_in_the_menu(dashboard):  # noqa: F811
    pages = [dashboard.client.get(path).get_data(as_text=True) for path in ("/architecture", "/memory-flow", "/identity-flow")]
    controls = ("refresh", "periods", "zoom-out", "zoom-in", "fit", "full", "filter", "trace-clear", "hide-idle", "legend", "table", "panel")
    assert all(html.count(f'id="flow-{name}"') == 1 for html in pages for name in controls)
    assert all(html.count(f'<a href="{path}" class="family-tab"') == 1 for html in pages for path in ("/architecture", "/memory-flow", "/identity-flow"))
    assert "<h1>Soul and identity</h1>" in pages[2] and pages[2].count('data-source="/identity-flow"') == 1
    # The page of the files is another one, and is where it was.
    assert dashboard.client.get("/soul").status_code == 200 and 'href="/soul"' in pages[2]


def test_the_three_answers_are_folded_and_muted_by_one_rule(api, memory_api):  # noqa: F811
    folded = """args[0].map(answer => { const d = flow.graph(answer, new Map(), new Set(), true), all = flow.graph(answer, new Map(), new Set(), false);
        return { drawn: d.nodes.map(node => node.id), quiet: all.nodes.filter(node => node.idle).map(node => [node.id, node.role]) }; })"""
    answers = [FLOW, memory_api[0].get("/memory-flow").json(), api[0].get("/identity-flow").json()]
    for answer, seen in zip(answers, _pure(folded, answers), strict=True):
        counted, unknown = {}, set()
        for edge in answer["edges"]:
            for end in (edge["source"], edge["target"]):
                if edge.get("basis") != "declared":
                    counted[end] = counted.get(end, 0) + (edge["count"] or 0)
                    unknown |= {end} if edge["count"] is None else set()
        assert seen["quiet"], "each answer holds something that did not move"
        for node_id, role in seen["quiet"]:
            # Idle: of a role the answer names, with a count that is 0 on every line and nothing that is not available.
            assert role in [*answer["idle"]["hidden"], *answer["idle"]["muted"]] and not counted.get(node_id) and node_id not in unknown
            assert (node_id in seen["drawn"]) == (role in answer["idle"]["muted"]), node_id
        assert unknown <= {*seen["drawn"]}


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_page_draws_the_answer_and_what_did_not_move_is_folded(page, dashboard, api, theme):  # noqa: F811
    seen, answer = _open(page, dashboard, api[0], theme)
    drawn = set(page.evaluate(DRAWN, "flow"))
    assert {node["id"] for node in answer["nodes"] if node["role"] in ("self", "guide", "guard", "turn")} <= drawn
    # The agent without a session is one line under hers; a rule that refused nothing is faint, never hidden.
    assert "agent:sleeper" not in drawn and {"agents:idle", "added:idle", "back:idle"} <= drawn and "notice" not in drawn
    assert "is-quiet" in page.locator('[data-node="rule:private"]').get_attribute("class") and "is-quiet" not in page.locator('[data-node="rule:consent"]').get_attribute("class")
    assert "is-isolated" in page.locator('[data-node="agent:publisher"]').get_attribute("class")
    assert page.locator('.flow-hit[aria-label="At the start to Aria, At the start: 53"]').count() == 1
    assert page.locator('.flow-hit[aria-label="Directions to With every turn, With a turn: declared, not counted"]').count() == 1
    assert page.locator("#flow-layers dd").all_inner_texts() == [layer["what"] for layer in MAP["layers"]]
    assert "hard rules: code that refuses" in page.locator("#flow-legend").inner_text()
    page.locator('[data-node="file:SOUL.md"]').click()
    panel = page.locator("#flow-panel")
    panel.locator("h3", has_text="Soul").wait_for()
    assert "read-only for her" in panel.inner_text() and "Characters" in panel.inner_text() and "The inside of this node is not available" not in panel.inner_text()
    assert seen.errors == [] and {call["method"] for call in dashboard.sent} == {"GET"}


def test_a_press_on_an_agent_lights_what_it_is_given_and_what_it_leaves(page, dashboard, api):  # noqa: F811
    seen, _ = _open(page, dashboard, api[0], idle=True)
    page.locator('[data-node="agent:publisher"]').click()
    page.wait_for_selector(".flow-svg.is-tracing")
    lit = set(page.evaluate(LIT))
    assert {"file:SOUL.md", "file:IDENTITY.md", "instructions", "skills", "contract", "start", "turn", "agent:publisher", "result:posts", "rule:isolated"} <= lit
    # What it published can be found again by others: recall is lit behind its posts, not before it.
    assert not {"goals", "directions", "briefing", "library", "file:TOOLS.md", "result:goals"} & lit
    # Of the open jobs only its own is on its way.
    page.click("#flow-trace-clear")
    page.locator('[data-node="contract"]').click()
    page.wait_for_selector('[data-node="job:social_publish"]')
    page.locator('[data-node="agent:publisher"]').click()
    page.wait_for_function("document.getElementById('flow-trace-state').textContent === 'Tracing Publisher'")
    lit = set(page.evaluate(LIT))
    assert "job:social_publish" in lit and not {"job:work_cycle", "job:morning_letter"} & lit
    # A job leads to the one who runs it, a file to everyone who gets it.
    page.locator('[data-node="job:social_publish"]').click()
    page.wait_for_function("document.getElementById('flow-trace-state').textContent === 'Tracing Social Publish'")
    lit = set(page.evaluate(LIT))
    assert "agent:publisher" in lit and "agent:aria" not in lit
    page.locator('[data-node="file:AGENTS.md"]').click()
    page.wait_for_function("document.getElementById('flow-trace-state').textContent === 'Tracing Agents'")
    lit = set(page.evaluate(LIT))
    assert {"start", "agent:aria"} <= lit and "agent:publisher" not in lit and seen.errors == []


def test_on_the_home_page_it_stands_after_memory_and_is_read_when_it_is_near_or_opened(page, dashboard, api):  # noqa: F811
    _serve(dashboard, api[0])
    dashboard.api["/flow"] = FLOW
    dashboard.api.update({"/activities/timeline": [], **{f"/{name}": {"items": []} for name in ("activities", "thoughts", "memories")}})
    html = dashboard.client.get("/").get_data(as_text=True)
    places = [html.index(f'id="{name}"') for name in ("flow", "stat-status", "flow-memory", "flow-identity", "host-stats-widget")]
    assert places == sorted(places) and '<a href="/identity-flow">All figures →</a>' in html
    page.set_viewport_size({"width": 390, "height": 900})
    seen = open_page(page, dashboard, "/", "dark")
    page.wait_for_selector("#flow .flow-node")
    asked = lambda: [request for request in seen.requests if request.startswith("/api/identity-flow")]  # noqa: E731
    page.locator("#flow-identity-fold").scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    assert asked() == [] and page.locator("#flow-identity-stage").is_hidden()
    page.click("#flow-identity-fold")
    page.wait_for_selector('#flow-identity [data-node="file:SOUL.md"]')
    assert asked() == ["/api/identity-flow"] and page.locator("#flow-memory-stage").is_hidden()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth") and seen.errors == []
