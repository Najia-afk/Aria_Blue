const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const template = fs.readFileSync(path.join(__dirname, '../../src/web/templates/memory_search.html'), 'utf8');
const script = template.match(/<script>\s*([\s\S]*?)<\/script>/)[1];

function page() {
    const elements = new Map();
    function element(tag) {
        return {
            tag, children: [], style: {}, dataset: {}, listeners: {},
            classList: { add() {}, remove() {} },
            append(...items) { this.children.push(...items); },
            replaceChildren(...items) { this.children = items; },
            addEventListener(name, callback) { this.listeners[name] = callback; },
            closest() { return this; },
            focus() {},
        };
    }
    const document = {
        querySelectorAll: () => [],
        addEventListener() {},
        createElement: element,
        createDocumentFragment: () => element('fragment'),
        getElementById(id) {
            if (!elements.has(id)) elements.set(id, element(id));
            return elements.get(id);
        },
    };
    const context = vm.createContext({
        document, window: { location: { search: '' } }, URLSearchParams, API_BASE_URL: '/api',
        fetch: () => { throw new Error('unexpected network request'); },
    });
    vm.runInContext(script, context);
    return context;
}

test('same-text sources remain individually openable; only the same item collapses', () => {
    const p = page();
    const hit = { type: 'semantic_memory', title: 'RPG', content: 'A shared memory', relevance: 0.8 };
    const results = p.mergeResults([{ results: [
        { ...hit, id: 'a' }, { ...hit, id: 'b' }, { ...hit, id: 'a' },
        { ...hit, type: 'thought', id: 'a' },
        { ...hit }, { ...hit },
    ] }]);

    assert.deepEqual(Array.from(results, r => [r.type, r.id || null, r.copies]), [
        ['semantic_memory', 'a', 2], ['semantic_memory', 'b', 1], ['thought', 'a', 1],
        ['semantic_memory', null, 1], ['semantic_memory', null, 1],
    ]);

    const opened = [];
    p.openItem = result => opened.push(result.id);
    for (const result of results.slice(0, 2)) {
        const card = p.resultCard(result, 'memory');
        card.children[0].children[1].listeners.click();
    }
    assert.deepEqual(opened, ['a', 'b']);
    const unidentified = p.resultCard(results[3], 'memory').children[0].children[1];
    assert.equal(unidentified.disabled, true);
});

test('different returned representations of one ID are not collapsed', () => {
    const p = page();
    const results = p.mergeResults([{ results: [
        { type: 'semantic_memory', id: 'a', title: 'one', content: 'old' },
        { type: 'semantic_memory', id: 'a', title: 'one', content: 'new' },
        { type: 'semantic_memory', id: 'a', title: 'one', content: 'new', created_at: '2026-01-01' },
    ] }]);
    assert.deepEqual(Array.from(results, r => r.content), ['old', 'new', 'new']);
});

test('opening a returned result requests that source identity', async () => {
    const p = page();
    const requests = [];
    p.fetch = async url => {
        requests.push(url);
        return { ok: true, json: async () => ({ type: 'semantic_memory', id: 'b', text: 'memory' }) };
    };
    const card = p.resultCard({ type: 'semantic_memory', id: 'b', title: 'RPG', content: 'memory' }, 'memory');
    await card.children[0].children[1].listeners.click();
    assert.deepEqual(requests, ['/api/memory-search/item?type=semantic_memory&id=b']);
    assert.equal(p.document.getElementById('itemNote').textContent,
        'Read-only. Opening an item here is not counted as an access.');
});
