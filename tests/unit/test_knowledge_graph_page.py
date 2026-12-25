"""Offline behavioral checks for the knowledge graph page."""

import shutil
import subprocess
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.unit.test_soul_and_swarm_pages import browser, dashboard, open_page  # noqa: F401


ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "src/web/templates/knowledge.html"


class KnowledgeGraphPageTests(unittest.TestCase):
    def test_sample_counts_and_uuid_navigation(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node is required for the frontend check")
        script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const page = fs.readFileSync(process.argv[2], 'utf8');
const source = page.match(/<script>\s*(const API_BASE = API_BASE_URL;[\s\S]*?)<\/script>/)[1];

function harness(counts, graph, neighborhood) {
    const els = new Map();
    const element = id => {
        if (!els.has(id)) els.set(id, {textContent: '', innerHTML: '', classList: {add() {}, remove() {}}, style: {}});
        return els.get(id);
    };
    const requests = [];
    let focused = null;
    class DataSet {
        constructor(items) { this.items = items; }
        get(id) { return this.items.find(item => item.id === id); }
    }
    class Network {
        on() {}
        setData() {}
        setOptions() {}
        focus(id) { focused = id; }
        selectNodes() {}
        destroy() {}
    }
    const context = vm.createContext({
        API_BASE_URL: '/api', console, setTimeout: fn => fn(),
        pollWhenVisible() {}, alert() {},
        document: {getElementById: element, addEventListener() {}, createElement: () => ({textContent: '', innerHTML: ''})},
        vis: {DataSet, Network},
        window: {cytoscape: () => ({on() {}, destroy() {}})},
        AriaColours: {readable: colour => colour},
        fetch: async url => {
            requests.push(url);
            if (url.includes('/count')) return counts === null
                ? {ok: false, status: 503}
                : {ok: true, json: async () => counts};
            if (url.includes('/kg-search')) return {ok: true, json: async () => ({results: [neighborhood.nodes[1]]})};
            if (url.includes('/kg-traverse')) return {ok: true, json: async () => neighborhood};
            return {ok: true, json: async () => graph};
        },
    });
    vm.runInContext(source, context);
    return {context, element, requests, focused: () => focused};
}

(async () => {
    const graph = {
        entities: [{id: 'first', name: 'Same'}],
        relations: [{id: 'r', from_entity: 'first', to_entity: 'missing'}],
        stats: {entity_count: 1, relation_count: 1},
    };
    const target = '11111111-1111-4111-8111-111111111111';
    const neighborhood = {nodes: [{id: '22222222-2222-4222-8222-222222222222', name: 'Same'},
                                 {id: target, name: 'Same', type: 'person'}], edges: []};
    for (const counts of [{entity_count: 40, relation_count: 75},
                          {entity_count: 2500, relation_count: 3000}]) {
        const h = harness(counts, graph, neighborhood);
        await h.context.loadFullOverview();
        assert.equal(h.element('entity-count').textContent, counts.entity_count);
        assert.equal(h.element('relation-count').textContent, counts.relation_count);
        assert.match(h.element('graph-sample-status').textContent, /Loaded 1 entities and 1 relation records/);
        assert.match(h.element('graph-sample-status').textContent, /This is the whole graph/);
        assert.equal(h.element('overview-btn').textContent, '🗺️ Show the whole graph');
    }

    const large = harness({entity_count: 2500, relation_count: 3000}, graph, neighborhood);
    await large.context.openPage();
    assert.ok(!large.requests.some(url => url.includes('limit=2000')));
    const small = harness({entity_count: 40, relation_count: 75}, graph, neighborhood);
    await small.context.openPage();
    assert.ok(small.requests.some(url => url.includes('limit=2000')));

    const h = harness({entity_count: 40, relation_count: 75}, graph, neighborhood);
    await h.context.initEmptyState();
    h.context.esc = value => String(value || '');
    await h.context.doSearch('Same');
    assert.ok(h.element('search-results').innerHTML.includes(`focusOrTraverse('${target}')`));
    h.context.focusOrTraverse(target);
    await new Promise(resolve => setImmediate(resolve));
    assert.ok(h.requests.some(url => url.includes(`kg-traverse?start=${target}&`)));
    assert.equal(h.focused(), target);
    assert.equal(h.element('entity-count').textContent, 40);
    assert.equal(h.element('relation-count').textContent, 75);
    assert.match(h.element('graph-sample-status').textContent, /do not represent the whole graph/);

    const failed = harness(null, graph, neighborhood);
    await failed.context.initEmptyState();
    assert.equal(failed.element('entity-count').textContent, '—');
    assert.equal(failed.element('relation-count').textContent, '—');
})().catch(err => { console.error(err); process.exitCode = 1; });
"""
        result = subprocess.run(
            [node, "-", str(PAGE)], input=script, text=True, capture_output=True, check=False
        )
        self.assertEqual(result.returncode, 0, result.stderr)


@pytest.mark.parametrize("width,theme", [(1440, "dark"), (390, "light")])
def test_knowledge_search_opens_the_selected_uuid_in_a_browser(browser, dashboard, width, theme):
    target = "11111111-1111-4111-8111-111111111111"
    entity = {"id": target, "name": "Same name", "type": "person", "properties": {}}
    dashboard.api.update({
        "/knowledge-graph/count": {"entity_count": 4000, "relation_count": 75},
        "/knowledge-graph/kg-search": {"results": [entity]},
        "/knowledge-graph/kg-traverse": {"nodes": [entity], "edges": []},
    })
    page = browser.new_page(viewport={"width": width, "height": 900})
    try:
        seen = open_page(page, dashboard, "/knowledge", theme)
        page.locator("#entity-count").get_by_text("4000").wait_for()
        page.locator("#search-input").fill("Same")
        page.locator(".search-result-item").click()
        page.locator("#knowledge-network canvas").wait_for()
        page.locator("#detail-name").get_by_text("Same name").wait_for()
        assert page.locator("#graph-sample-status").inner_text().startswith("Loaded 1 entities")
        assert any(f"start={target}" in request for request in seen.requests)
        assert seen.errors == []
    finally:
        page.close()


@pytest.mark.parametrize("width,theme", [(1440, "dark"), (390, "light")])
def test_memory_graph_filters_survive_refresh_in_a_browser(browser, dashboard, width, theme):
    dashboard.api["/memory-graph"] = {
        "nodes": [{"id": name, "type": kind, "label": name} for name, kind in
                  (("Fix search", "ticket"), ("Monday", "day"), ("notes.md", "file"))],
        "edges": [{"id": "a", "from": "Fix search", "to": "Monday", "type": "on_day"},
                  {"id": "b", "from": "Fix search", "to": "notes.md", "type": "in_file"}],
        "stats": {"total_nodes": 3, "total_edges": 2, "by_link": {"on_day": 1, "in_file": 1},
                  "memories": 900, "selected": 300, "without_link": 2},
    }
    page = browser.new_page(viewport={"width": width, "height": 900})
    try:
        seen = open_page(page, dashboard, "/memory-graph", theme)
        page.locator("#memory-network canvas").wait_for()
        assert "300 newest of 900 memories" in page.locator("#graph-sampling").inner_text()
        page.locator('[data-type="file"]').click()
        assert page.evaluate("nodesDS.getIds()") == ["Fix search", "Monday"]
        page.evaluate("window.previousNodesDS = nodesDS")
        page.get_by_role("button", name="Refresh", exact=False).last.click()
        page.wait_for_function("graphRequest >= 2 && nodesDS !== window.previousNodesDS")
        assert page.locator('[data-type="file"]').get_attribute("aria-pressed") == "false"
        assert page.evaluate("nodesDS.getIds()") == ["Fix search", "Monday"]
        assert seen.errors == []
    finally:
        page.close()


@pytest.mark.parametrize(("withheld", "width"), [(False, 1440), (True, 390)])
def test_memory_graph_opens_selected_source_in_an_offline_browser(browser, withheld, width):
    item_type = "semantic_memory"
    from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

    source_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    templates = ROOT / "src/web/templates"
    base = """<!doctype html><html><head>{% block extra_css %}{% endblock %}
    <script>const API_BASE_URL = '/api'; function pollWhenVisible() {}</script></head>
    <body>{% block content %}{% endblock %}{% block extra_js %}{% endblock %}</body></html>"""
    env = Environment(loader=ChoiceLoader([DictLoader({"base.html": base}), FileSystemLoader(templates)]))
    graph_html = env.get_template("memory_graph.html").render()
    search_html = env.get_template("memory_search.html").render()
    graph = {
        "nodes": [{"id": source_id, "type": "conversation", "label": "Relationship"}, {"id": "day", "type": "day", "label": "Monday"}],
        "edges": [{"id": "e", "from": source_id, "to": "day", "type": "on_day"}], "stats": {"total_nodes": 2, "by_link": {"on_day": 1}},
    }
    item_requests = []
    unexpected = []
    def answer(route):
        url = urlsplit(route.request.url)
        if url.hostname != "aria.invalid":
            unexpected.append(route.request.url)
            return route.abort()
        if url.path == "/memory-graph":
            return route.fulfill(content_type="text/html", body=graph_html)
        if url.path == "/memory-search":
            return route.fulfill(content_type="text/html", body=search_html)
        if url.path == "/static/js/vis-network.min.js":
            return route.fulfill(
                content_type="application/javascript",
                body=(ROOT / "src/web/static/js/vis-network.min.js").read_text(),
            )
        if url.path == "/api/memory-graph":
            return route.fulfill(json=graph)
        if url.path == "/api/memory-search/item":
            item_requests.append(parse_qs(url.query))
            if withheld:
                return route.fulfill(status=404, json={"detail": "withheld"})
            return route.fulfill(json={
                "type": item_type, "id": source_id, "title": "Relationship",
                "text": "Full source text", "metadata": {},
            })
        unexpected.append(route.request.url)
        return route.abort()

    with browser.new_context(viewport={"width": width, "height": 900}) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", answer)
        page.goto("https://aria.invalid/memory-graph")
        page.locator("#search-input").fill("Relationship")
        page.locator(".search-result-item").click()
        link = page.get_by_role("link", name="Open source in Memory Search")
        assert link.get_attribute("href") == f"/memory-search?type={item_type}&id={source_id}"
        assert item_requests == []
        link.click()
        if withheld:
            assert "removed, or withheld" in page.locator("#itemNote").inner_text()
        else:
            assert page.locator("#itemText").inner_text() == "Full source text"
        assert item_requests == [{"type": [item_type], "id": [source_id]}]
        assert unexpected == []
        assert errors == []


if __name__ == "__main__":
    unittest.main()
