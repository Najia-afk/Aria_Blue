"""How memory works: /memory-flow is the drawing of the architecture page on the answers of GET /memory-flow.

No live service, no network: the answers are those the routes give for the rows of test_memory_flow.py,
served through the dashboard's proxy to a headless browser of this module's own.
"""
from urllib.parse import quote

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_memory_flow import BOXES, MAP, api  # noqa: E402, F401
from tests.unit.test_soul_and_swarm_pages import browser, dashboard, open_page, page  # noqa: E402, F401
from tests.unit.test_web_flow import TREE, _pure  # noqa: E402

JOBS = [f"job:{job['name']}" for job in MAP["jobs"]]


def _open(page, dashboard, client, theme="dark", width=1440):  # noqa: F811
    dashboard.api["/memory-flow"] = answer = client.get("/memory-flow").json()
    for node_id in [*BOXES, *JOBS]:
        dashboard.api[f"/memory-flow/node/{quote(node_id, safe='')}"] = client.get(f"/memory-flow/node/{node_id}").json()
    page.set_viewport_size({"width": width, "height": 900})
    seen = open_page(page, dashboard, "/memory-flow", theme)
    page.wait_for_selector('[data-node="kind:ticket"]')
    return seen, answer


def test_the_page_draws_with_the_block_of_the_architecture_and_that_page_keeps_its_own(dashboard):  # noqa: F811
    memory, architecture = (dashboard.client.get(path).get_data(as_text=True) for path in ("/memory-flow", "/architecture"))
    assert memory.count('data-source="/memory-flow"') == 1 and memory.count("/static/js/flow.js?v=") == 1
    assert '<a href="/memory-flow" class="family-tab" aria-current="page">' in memory and "<h1>How memory works</h1>" in memory
    # Only the architecture can be traced; only this page says each layer in a sentence.
    assert 'id="flow-filter"' not in memory and 'id="flow-layers"' in memory
    assert "data-source" not in architecture and 'id="flow-filter"' in architecture and 'id="flow-layers"' not in architecture
    assert "How she works, live" in architecture and "How she works, live" not in memory


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_boxes_lines_and_panels_are_those_of_the_answer_and_nothing_else_is_asked(page, dashboard, api, theme):  # noqa: F811
    seen, answer = _open(page, dashboard, api[0], theme)
    drawn = page.evaluate("[...document.querySelectorAll('.flow-node')].map(node => node.dataset.node)")
    assert {node["id"] for node in answer["nodes"]} <= set(drawn)
    # Semantic memory opens by itself: its kinds stand under it, and the lines end on them.
    assert {f"kind:{key}" for key in ("ticket", "conversation", "souvenir", "other")} <= set(drawn)
    assert page.locator('.flow-hit[aria-label="Snippet refresh to Tickets, Stored: 13"]').count() == 1
    declared = page.locator(".flow-edge.is-declared")
    assert declared.count() == len([line for line in MAP["lines"] if "count" not in line])
    assert "declared, not counted" in declared.locator(".flow-hit").nth(0).get_attribute("aria-label")
    assert declared.locator(".flow-count", has_text="0").count() == 0
    assert page.locator("#flow-layers dt").all_inner_texts() == [layer["label"] for layer in MAP["layers"]]
    assert page.locator("#flow-layers dd").all_inner_texts() == [layer["what"] for layer in MAP["layers"]]
    assert "trace" not in page.locator("#flow-legend").inner_text() and "Reads are measured from" in page.locator("#flow-legend").inner_text()
    # The keyboard opens a box as a press does: its rows, how long they are kept, a link to its page.
    page.focus('[data-node="store:archive"]')
    page.keyboard.press("Enter")
    panel = page.locator("#flow-panel")
    panel.locator("h3", has_text="Message archive").wait_for()
    assert "245,000" in panel.inner_text() and "How long it is kept: No job deletes it." in panel.inner_text()
    assert panel.locator("a").get_attribute("href") == "/chat/"
    # A job is a box like the others here: no trace is asked for it.
    page.locator('[data-node="job:memory_bridge"]').click()
    panel.locator("h3", has_text="Memory bridge").wait_for()
    assert "every 3 h" in panel.inner_text() and "success" in panel.inner_text()
    asked = [request for request in seen.requests if "flow" in request]
    assert asked and all(request.startswith("/api/memory-flow") for request in asked)
    assert {call["method"] for call in dashboard.sent} == {"GET"} and seen.errors == []


def test_on_a_phone_the_boxes_are_readable_and_a_press_leads_to_the_panel_and_back(page, dashboard, api):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")
    seen, _ = _open(page, dashboard, api[0], width=390)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    top = "id => document.querySelector(`[data-node=\"${id}\"] rect`).getBoundingClientRect().top"
    places = [page.evaluate(top, node_id) for node_id in ("chats", "refresh", "store:kv", "recall", "herself", "job:memory_bridge")]
    assert places == sorted(places)
    assert page.evaluate("document.querySelector('[data-node=\"chats\"] rect').getBoundingClientRect().width") >= 95
    page.locator('[data-node="store:kv"]').click()
    page.wait_for_selector("#flow-panel h3")
    in_sight = "selector => { const at = document.querySelector(selector).getBoundingClientRect(); return at.top >= 0 && at.top < innerHeight; }"
    page.wait_for_function(in_sight, arg="#flow-panel h3")
    page.click('#flow-panel button[aria-label="Close the panel"]')
    page.wait_for_function(in_sight, arg='[data-node="store:kv"]')
    assert seen.errors == []


def test_a_figure_that_was_not_read_says_so_on_the_page(page, dashboard, api):  # noqa: F811
    client, session, _ = api
    session.broken = {"kv", "reads"}
    _open(page, dashboard, client)
    assert page.locator('.flow-hit[aria-label="Privacy and classes to Key-value, Stored: not available"]').count() == 1
    assert page.locator("#flow-unavailable").inner_text() == "Not available now: key-value memory, the request log."
    page.locator('[data-node="store:kv"]').click()
    page.wait_for_selector("#flow-panel h3")
    assert page.locator("#flow-panel dd.unavailable").first.inner_text() == "not available"


def test_an_answer_states_its_spacing_and_without_one_the_layout_is_as_it_was():
    stated = "(() => { const at = (spacing, columns) => { const layers = args[0].layers.map(l => (l.outside ? { ...l, columns } : l)); "\
             "const p = flow.layout(drawing([]), layers, false, spacing); return Object.fromEntries([...p.places].map(([id, place]) => [id, [place.m, place.c]])); }; "\
             "return [at(), at({}), at({ gap: 130 })]; })()"
    plain, empty, wide = _pure(stated, TREE, {})
    assert plain == empty
    assert wide["skills"][0] - wide["agent:aria"][0] == 128 + 130 and plain["skills"][0] - plain["agent:aria"][0] == 128 + 42
