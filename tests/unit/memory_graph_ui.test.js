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
            const el = { id, value: id === 'limit-select' ? '200' : '', textContent: '', dataset: {}, children: [], style: {},
                classList: { add() {}, remove() {} },
                appendChild(child) { this.children.push(child); },
                setAttribute(name, value) { this[name] = value; },
                removeAttribute(name) { delete this[name]; } };
            Object.defineProperty(el, 'innerHTML', {
                get() { return this._html || ''; },
                set(value) { this._html = value; this.children = []; if (id === 'filter-category') this.value = ''; },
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

function response(nodes, categories, samples = {}) {
    return { nodes, edges: [{ id: 'e1', from: 'user', to: 'rpg', type: 'same_category', label: 'story' }],
        stats: { total_nodes: nodes.length, total_edges: 1, by_type: {}, categories, store_samples: samples } };
}

test('refresh preserves type and category filters, including a temporarily absent category', async () => {
    const nodes = [
        { id: 'user', type: 'semantic_memory', label: 'User preference', category: 'story' },
        { id: 'rpg', type: 'working_memory', label: 'RPG campaign', category: 'story' },
        { id: 'empty', type: 'thought', label: '', category: 'other' },
    ];
    const p = page([response(nodes, ['story', 'other'], {
        semantic: { shown: 1, limit: 200, truncated: true },
    }), response(nodes, ['story', 'other']), response([], [])]);
    await p.context.loadGraph();
    p.element('filter-category').value = 'story';
    p.context.toggleTypeFilter('working_memory');
    assert.deepEqual(Array.from(p.network.datasets.nodes.items, n => n.id), ['user']);
    await p.context.loadGraph();
    assert.equal(p.element('filter-category').value, 'story');
    assert.deepEqual(Array.from(p.network.datasets.nodes.items, n => n.id), ['user']);
    assert.equal(p.element('type-filters').children.find(c => c.dataset.type === 'working_memory')['aria-pressed'], 'false');
    await p.context.loadGraph();
    assert.equal(p.element('filter-category').value, 'story');
    assert.equal(p.network.datasets.nodes.items.length, 0);
});

test('shows sampling and uses theme colors for populated and empty labels', async () => {
    const p = page([response([
        { id: 'user', type: 'semantic_memory', label: 'User preference', category: 'story' },
        { id: 'empty', type: 'thought', label: '', category: 'other' },
        { id: 'rpg', type: 'working_memory', label: 'RPG campaign', category: 'story' },
    ], ['story', 'other'], {
        semantic: { shown: 1, limit: 200, truncated: true },
        thought: { shown: 1, limit: 100, truncated: false },
    })]);
    await p.context.loadGraph();
    assert.match(p.element('graph-sampling').textContent, /semantic: 1 selected of up to 200 \(more available\)/);
    assert.match(p.element('graph-sampling').textContent, /thought: 1 selected of up to 100/);
    assert.equal(p.network.datasets.nodes.items[1].label, 'empty');
    assert.equal(p.network.datasets.nodes.items[0].font.color, '#f8fafc');
    p.setTheme('light');
    assert.equal(p.network.datasets.nodes.items[0].font.color, '#0f172a');
    assert.equal(p.network.datasets.edges.items[0].font.color, '#334155');
});

test('a late response does not replace newer results and general includes missing categories', async () => {
    let finish;
    const old = new Promise(resolve => { finish = resolve; });
    const p = page([old, response([
        { id: 'user', type: 'semantic_memory', label: 'User preference', category: null },
    ], ['general'])]);
    const first = p.context.loadGraph();
    await p.context.loadGraph();
    p.element('filter-category').value = 'general';
    p.context.applyFilter();
    assert.deepEqual(Array.from(p.network.datasets.nodes.items, n => n.id), ['user']);
    finish(response([], []));
    await first;
    assert.deepEqual(Array.from(p.network.datasets.nodes.items, n => n.id), ['user']);
});

test('selected semantic and KV nodes open only their own canonical returned source IDs', async () => {
    const uuid1 = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
    const uuid2 = '22222222-2222-4222-8222-222222222222';
    const nodes = [
        { id: `sem_${uuid1}`, type: 'semantic_memory', label: 'Relationship', category: 'story' },
        { id: `kv_${uuid2}`, type: 'kv_memory', label: 'Campaign', category: 'story' },
        { id: `sem_${uuid2}`, type: 'kv_memory', label: 'wrong prefix' },
        { id: `sem_${uuid1}&type=thought`, type: 'semantic_memory', label: 'invalid id' },
        { id: `sem_${uuid1.toUpperCase()}`, type: 'semantic_memory', label: 'noncanonical' },
        { id: `wm_${uuid1}`, type: 'working_memory', label: 'working' },
        { id: 'sem_', type: 'semantic_memory', label: 'missing id' },
    ];
    const p = page([response(nodes, ['story'])]);
    await p.context.loadGraph();
    const link = p.element('node-source-link');
    p.context.onNodeClick({ nodes: [nodes[0].id] });
    assert.equal(link.hidden, false);
    assert.equal(link.href, `/memory-search?type=semantic_memory&id=${uuid1}`);
    p.context.onNodeClick({ nodes: [nodes[1].id] });
    assert.equal(link.hidden, false);
    assert.equal(link.href, `/memory-search?type=kv_memory&id=${uuid2}`);
    for (const n of nodes.slice(2)) {
        p.context.onNodeClick({ nodes: [n.id] });
        assert.equal(link.hidden, true, n.label);
        assert.equal(link.href, undefined, n.label);
    }
    assert.equal(p.context.sourceHref({ type: 'semantic_memory', id: null }), null);
    assert.equal(p.context.sourceHref({ type: 'thought', id: `sem_${uuid1}` }), null);
});

test('source link follows refresh, filters, invalid selection and deselection', async () => {
    const id = '11111111-1111-4111-8111-111111111111';
    const node = { id: `sem_${id}`, type: 'semantic_memory', label: 'Relationship', category: 'story' };
    const p = page([response([node], ['story']), response([{ ...node, label: 'Updated' }], ['story']), response([], [])]);
    const link = p.element('node-source-link');
    await p.context.loadGraph();
    p.context.onNodeClick({ nodes: [node.id] });
    await p.context.loadGraph();
    assert.equal(link.href, `/memory-search?type=semantic_memory&id=${id}`);
    assert.equal(p.element('detail-label').textContent, 'Updated');
    p.element('filter-category').value = 'other';
    p.context.applyFilter();
    assert.equal(link.hidden, true);
    assert.equal(link.href, undefined);
    p.element('filter-category').value = '';
    p.context.applyFilter();
    assert.equal(link.hidden, true);
    p.context.onNodeClick({ nodes: [node.id] });
    p.context.onNodeClick({ nodes: ['unknown'] });
    assert.equal(link.hidden, true);
    assert.equal(link.href, undefined);
    p.context.onNodeClick({ nodes: [node.id] });
    p.context.onNodeClick({ nodes: [] });
    assert.equal(link.hidden, true);
    assert.equal(link.href, undefined);
    p.context.onNodeClick({ nodes: [node.id] });
    await p.context.loadGraph();
    assert.equal(link.hidden, true);
    assert.equal(link.href, undefined);
});
