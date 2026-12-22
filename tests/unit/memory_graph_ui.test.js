const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const template = fs.readFileSync(path.join(__dirname, '../../src/web/templates/memory_graph.html'), 'utf8');
const script = template.match(/<script>\s*([\s\S]*?)<\/script>/)[1];

function page(responses) {
    const elements = new Map();
    const listeners = {};
    const network = { datasets: null, options: null };
    let theme = 'dark';
    const element = id => {
        if (!elements.has(id)) {
            const el = { id, value: id === 'limit-select' ? '300' : '', textContent: '', dataset: {}, children: [], style: {},
                classList: { add() {}, remove() {} },
                appendChild(child) { this.children.push(child); },
                setAttribute(name, value) { this[name] = value; },
                removeAttribute(name) { delete this[name]; } };
            Object.defineProperty(el, 'innerHTML', {
                get() { return this._html || ''; },
                set(value) { this._html = value; this.children = []; if (id === 'filter-link') this.value = ''; },
            });
            elements.set(id, el);
        }
        return elements.get(id);
    };
    const document = {
        documentElement: {},
        getElementById: element,
        createElement(tag) {
            if (tag === 'button') return { dataset: {}, setAttribute(name, value) { this[name] = value; } };
            return { textContent: '', get innerHTML() { return this.textContent.replace(/&/g, '&amp;').replace(/</g, '&lt;'); } };
        },
        querySelectorAll: () => element('type-filters').children,
        addEventListener() {},
    };
    const context = vm.createContext({
        document, window: { addEventListener: (name, callback) => { listeners[name] = callback; } },
        API_BASE_URL: '/api', fetch: async () => ({ ok: true, json: async () => responses.shift() }),
        getComputedStyle: () => ({ getPropertyValue: name => name === '--text-primary'
            ? (theme === 'dark' ? '#f8fafc' : '#0f172a') : (theme === 'dark' ? '#cbd5e1' : '#334155') }),
        vis: {
            DataSet: class { constructor(items) { this.items = items; } },
            Network: class {
                constructor(_container, datasets, options) { network.datasets = datasets; network.options = options; }
                setData(datasets) { network.datasets = datasets; }
                setOptions(options) { network.options = options; }
                on() {}
            },
        },
        pollWhenVisible() {}, console, Date, Set,
    });
    vm.runInContext(script, context);
    return { context, element, network, setTheme(value) { theme = value; listeners['aria-theme-changed'](); } };
}

const ID = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const NODES = [
    { id: ID, type: 'ticket', label: 'Fix search', title: 'Fix search and measure it' },
    { id: 'day', type: 'day', label: 'Day 2026-12-21' },
    { id: 'file:notes.md', type: 'file', label: 'notes.md' },
];
const EDGES = [{ id: 'e1', from: ID, to: 'day', type: 'on_day' }, { id: 'e2', from: ID, to: 'file:notes.md', type: 'similar', similarity: 0.91 }];

function response(nodes = NODES, edges = EDGES) {
    const by_link = {};
    edges.forEach(e => { by_link[e.type] = (by_link[e.type] || 0) + 1; });
    return { nodes, edges, stats: { total_nodes: nodes.length, total_edges: edges.length, by_link, memories: 900, selected: 300, without_link: 12 } };
}
const shown = p => Array.from(p.network.datasets.nodes.items, n => n.id);

test('filters by link and by kind survive a refresh and leave no unlinked memory', async () => {
    const p = page([response(), response(), response([], [])]);
    await p.context.loadGraph();
    assert.equal(shown(p).length, 3);
    p.element('filter-link').value = 'on_day';
    p.context.applyFilter();
    assert.deepEqual(shown(p), [ID, 'day']);
    await p.context.loadGraph();
    assert.equal(p.element('filter-link').value, 'on_day');
    assert.deepEqual(shown(p), [ID, 'day']);
    p.context.toggleTypeFilter('day');
    assert.equal(p.element('type-filters').children.find(c => c.dataset.type === 'day')['aria-pressed'], 'false');
    assert.deepEqual(shown(p), []);
    await p.context.loadGraph();
    assert.equal(p.element('filter-link').value, 'on_day');
});

test('says how many memories are drawn, why a line is there, and follows the theme', async () => {
    const p = page([response()]);
    await p.context.loadGraph();
    assert.match(p.element('graph-sampling').textContent, /300 newest of 900 memories.*12 of them have no link/);
    const [recorded, measured] = p.network.datasets.edges.items;
    assert.equal(recorded.title, 'same day');
    assert.equal(measured.title, 'close in meaning (91%)');
    assert.equal(recorded.dashes, false);
    assert.equal(p.network.datasets.nodes.items[0].font.color, '#f8fafc');
    p.setTheme('light');
    assert.equal(p.network.datasets.nodes.items[0].font.color, '#0f172a');
});

test('a late response does not replace newer results', async () => {
    let finish;
    const old = new Promise(resolve => { finish = resolve; });
    const p = page([old, response()]);
    const first = p.context.loadGraph();
    await p.context.loadGraph();
    finish(response([], []));
    await first;
    assert.equal(shown(p).length, 3);
});

test('the inspector names the linked memories and opens only a memory, not a file', async () => {
    const p = page([response(), response([], [])]);
    await p.context.loadGraph();
    const link = p.element('node-source-link');
    p.context.onNodeClick({ nodes: [ID] });
    assert.equal(link.href, `/memory-search?type=semantic_memory&id=${ID}`);
    assert.equal(p.element('detail-label').textContent, 'Fix search and measure it');
    assert.match(p.element('detail-extra').innerHTML, /same day.*Day 2026-12-21/);
    p.context.onNodeClick({ nodes: ['file:notes.md'] });
    assert.equal(link.hidden, true);
    assert.equal(link.href, undefined);
    p.context.onNodeClick({ nodes: [ID] });
    await p.context.loadGraph();
    assert.equal(link.hidden, true);
    for (const id of [null, `${ID}&type=thought`, ID.toUpperCase()]) assert.equal(p.context.sourceHref({ id }), null);
});
