"""How memory works: /memory-flow is the drawing of the architecture page on the answers of GET /memory-flow.

No live service, no network: the answers are those the routes give for the rows of test_memory_flow.py,
served through the dashboard's proxy to a headless browser of this module's own.
"""
import re
from urllib.parse import quote

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_memory_flow import MAP, api  # noqa: E402, F401
from tests.unit.test_soul_and_swarm_pages import browser, dashboard, open_page, page  # noqa: E402, F401
from tests.unit.test_web_flow import FLOW, TREE, _pure  # noqa: E402

SHOW_IDLE = "try { localStorage.setItem('aria.flow.idle', 'shown'); } catch (_) {}"
DRAWN = "card => [...document.querySelectorAll(`#${card} .flow-node`)].map(node => node.dataset.node)"


def _serve(dashboard, client):  # noqa: F811
    dashboard.api["/memory-flow"] = answer = client.get("/memory-flow").json()
    for node_id in [node["id"] for node in answer["nodes"]]:
        dashboard.api[f"/memory-flow/node/{quote(node_id, safe='')}"] = client.get(f"/memory-flow/node/{node_id}").json()
    return answer


def _open(page, dashboard, client, theme="dark", width=1440, idle=True):  # noqa: F811
    """idle: her choice "Hide idle" is off, so every box is drawn; False: the page as it opens for the first time."""
    answer = _serve(dashboard, client)
    page.set_viewport_size({"width": width, "height": 900})
    if idle:
        page.add_init_script(SHOW_IDLE)
    seen = open_page(page, dashboard, "/memory-flow", theme)
    page.wait_for_selector('[data-node="kind:ticket"]')
    return seen, answer


def test_the_page_draws_with_the_block_of_the_architecture_and_that_page_keeps_its_own(dashboard):  # noqa: F811
    memory, architecture = (dashboard.client.get(path).get_data(as_text=True) for path in ("/memory-flow", "/architecture"))
    assert memory.count('data-source="/memory-flow"') == 1 and memory.count("/static/js/flow.js?v=") == 1
    assert '<a href="/memory-flow" class="family-tab" aria-current="page">' in memory and "<h1>How memory works</h1>" in memory
    # The same controls stand on both; only this page says each layer in a sentence.
    controls = [f'id="flow-{name}"' for name in ("refresh", "periods", "zoom-in", "fit", "full", "filter", "trace-clear", "hide-idle", "legend", "table")]
    assert all(html.count(control) == 1 for html in (memory, architecture) for control in controls)
    assert "data-source=" not in architecture and 'id="flow-layers"' in memory and 'id="flow-layers"' not in architecture
    assert "How she works, live" in architecture and "How she works, live" not in memory


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_boxes_lines_and_panels_are_those_of_the_answer_and_nothing_else_is_asked(page, dashboard, api, theme):  # noqa: F811
    seen, answer = _open(page, dashboard, api[0], theme)
    drawn = page.evaluate(DRAWN, "flow")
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
    legend = page.locator("#flow-legend").inner_text()
    assert "In a trace, a solid line" in legend and "a guard stands on the step" not in legend and "Reads are measured from" in legend
    # The keyboard opens a box as a press does: its rows, how long they are kept, a link to its page.
    page.focus('[data-node="store:archive"]')
    page.keyboard.press("Enter")
    panel = page.locator("#flow-panel")
    panel.locator("h3", has_text="Message archive").wait_for()
    assert "245,000" in panel.inner_text() and "How long it is kept: No job deletes it." in panel.inner_text()
    assert panel.locator("a").get_attribute("href") == "/chat/"
    # A trace is followed along the lines at hand: nothing is asked for it.
    page.locator('[data-node="job:memory_bridge"]').click()
    panel.locator("h3", has_text="Memory bridge").wait_for()
    assert "every 3 h" in panel.inner_text() and "success" in panel.inner_text()
    asked = [request for request in seen.requests if "flow" in request]
    assert asked and all(request.startswith("/api/memory-flow") and "/trace" not in request for request in asked)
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


def test_what_did_not_move_is_folded_until_the_switch_and_a_store_is_muted_never_hidden(page, dashboard, api):  # noqa: F811
    client, session, _ = api
    session.rows.update(kv=[("internal", 180, 0, None)], reads=[row for row in session.rows["reads"] if "aria_data.memories" not in row[3]],
                        jobs=[row for row in session.rows["jobs"] if row[0] != "tea_time"])
    seen, answer = _open(page, dashboard, client, idle=False)
    drawn = page.evaluate(DRAWN, "flow")
    # The jobs without a run and the readers nobody asked are one line of their layer; the store that did not move is faint.
    assert {"jobs:idle", "reading:idle"} <= set(drawn) and not {"job:notes_tidy", "known_error"} & set(drawn)
    assert "is-quiet" in page.locator('[data-node="store:kv"]').get_attribute("class")
    assert {node["id"] for node in answer["nodes"] if node["layer"] in ("stores", "users")} <= set(drawn)
    # Nothing counts these: they are not idle. A kind without a row of the period is folded under its store.
    assert {"files", "chat_summary", "embedding", "cache"} <= set(drawn)
    assert "store:semantic:idle" in drawn and "kind:souvenir" not in drawn
    page.uncheck("#flow-hide-idle")
    page.wait_for_selector('[data-node="job:notes_tidy"].is-quiet')
    assert "kind:souvenir" in page.evaluate(DRAWN, "flow") and page.evaluate("localStorage.getItem('aria.flow.idle')") == "shown"
    assert seen.errors == []


def test_a_press_lights_the_way_of_a_memory_and_clear_puts_the_layers_back(page, dashboard, api):  # noqa: F811
    seen, _ = _open(page, dashboard, api[0])
    lit = "[...document.querySelectorAll('.flow-node.is-traced')].map(node => node.dataset.node)"
    page.locator('[data-node="tickets"]').click()
    page.wait_for_selector(".flow-svg.is-tracing")
    path = set(page.evaluate(lit))
    # A ticket becomes a snippet and is found again; what a chat, a file or a job brings is not on its way.
    assert {"tickets", "refresh", "store:semantic", "kind:ticket", "recall", "chat"} <= path
    assert not {"chats", "files", "kind:conversation", "kind:souvenir", "store:kv"} & path
    assert "Trace: Tickets" in page.locator("#flow-panel").text_content() and page.locator("#flow-trace-state").inner_text() == "Tracing Tickets"
    page.click("#flow-trace-clear")
    assert page.locator(".flow-svg.is-tracing").count() == 0 and page.evaluate(lit) == []
    # The filter finds a box by its name or by the name of its layer.
    page.fill("#flow-filter", "message arch")
    page.wait_for_selector("#flow-filter-list [role=option]")
    page.keyboard.press("Enter")
    page.wait_for_function("document.getElementById('flow-trace-state').textContent === 'Tracing Message archive'")
    assert {"archiving", "store:archive", "recall"} <= set(page.evaluate(lit)) and seen.errors == []


def test_an_answer_states_its_spacing_and_without_one_the_layout_is_as_it_was():
    stated = "(() => { const at = (spacing, columns) => { const layers = args[0].layers.map(l => (l.outside ? { ...l, columns } : l)); "\
             "const p = flow.layout(drawing([]), layers, false, spacing); return Object.fromEntries([...p.places].map(([id, place]) => [id, [place.m, place.c]])); }; "\
             "return [at(), at({}), at({ gap: 130 })]; })()"
    plain, empty, wide = _pure(stated, TREE, {})
    assert plain == empty
    assert wide["skills"][0] - wide["agent:aria"][0] == 128 + 130 and plain["skills"][0] - plain["agent:aria"][0] == 128 + 42


# ── The home page ────────────────────────────────────────────────────────────────────────────────


def _home(page, dashboard, client, width, theme="dark"):  # noqa: F811
    _serve(dashboard, client)
    dashboard.api["/flow"] = FLOW
    dashboard.api.update({"/activities/timeline": [], **{f"/{name}": {"items": []} for name in ("activities", "thoughts", "memories")}})
    page.set_viewport_size({"width": width, "height": 900})
    seen = open_page(page, dashboard, "/", theme)
    page.wait_for_selector("#flow .flow-node")
    return seen, lambda: [request for request in seen.requests if request.startswith("/api/memory-flow")]


def test_the_home_page_holds_the_diagram_between_the_figures_and_the_host_with_ids_of_its_own(dashboard):  # noqa: F811
    html = dashboard.client.get("/").get_data(as_text=True)
    main = html[html.index('<main id="main-content">'):html.index("</main>")]
    places = [main.index(words) for words in ('id="flow"', 'class="stats-grid"', 'id="flow-memory"', 'id="host-stats-widget"')]
    assert places == sorted(places)
    ids = re.findall(r'\sid="([^"]+)"', html)
    assert [name for name in set(ids) if ids.count(name) > 1] == []
    # Every part a label, a control or a heading points at is a part of the page.
    named = [name for names in re.findall(r'(?:for|aria-controls|aria-labelledby)="([^"]+)"', main) for name in names.split()]
    assert {name for name in named if name.startswith("flow")} <= {*ids, "flow-panel-title", "flow-memory-panel-title", "flow-identity-panel-title"}
    assert main.count('<a href="/memory-flow">All figures →</a>') == 1 and main.count("/static/js/flow.js?v=") == 1
    assert 'id="flow-memory-table"' not in main and 'id="flow-memory-layers"' not in main


def test_on_the_home_page_the_diagram_is_read_when_it_comes_near_and_keeps_its_own_state(page, dashboard, api):  # noqa: F811
    seen, asked = _home(page, dashboard, api[0], 1440)
    page.wait_for_timeout(300)
    assert asked() == [] and page.locator("#flow-memory .flow-node").count() == 0
    page.locator("#flow-memory").scroll_into_view_if_needed()
    page.wait_for_selector('#flow-memory [data-node="store:semantic"]')
    # Compact: one request, no box open by itself, the legend without the sentences of the first block.
    assert len(asked()) == 1 and page.locator("#flow-memory .is-child:not(.is-more)").count() == 0
    assert page.locator("#flow-legend .flow-legend-note").is_visible() and page.locator("#flow-memory-legend .flow-legend-note").is_hidden()
    # A press in one block opens its own panel and lights its own way.
    page.locator('#flow-memory [data-node="tickets"]').click()
    page.wait_for_selector("#flow-memory .flow-svg.is-tracing")
    assert page.locator("#flow-panel").is_hidden() and page.locator("#flow .is-tracing").count() == 0
    # The idle switch is one choice for both.
    page.uncheck("#flow-memory-hide-idle")
    assert not page.is_checked("#flow-hide-idle") and seen.errors == []


def test_on_a_phone_the_home_page_starts_with_the_diagram_folded_and_reads_it_when_it_is_opened(page, dashboard, api):  # noqa: F811
    seen, asked = _home(page, dashboard, api[0], 390)
    page.locator("#flow-memory").scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    button = page.locator("#flow-memory-fold")
    assert button.is_visible() and button.inner_text() == "Show the diagram" and button.get_attribute("aria-expanded") == "false"
    assert page.locator("#flow-memory-stage").is_hidden() and asked() == [] and page.locator("#flow-fold").count() == 0
    button.click()
    page.wait_for_selector('#flow-memory [data-node="store:semantic"]')
    assert button.inner_text() == "Hide the diagram" and page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    # Folded again it asks nothing more; her choice is kept.
    button.click()
    assert page.locator("#flow-memory-stage").is_hidden() and page.evaluate("localStorage.getItem('aria.flow.unfolded:/memory-flow')") == "folded"
    assert seen.errors == []
