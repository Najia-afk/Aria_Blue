const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const template = fs.readFileSync(path.join(__dirname, '../../src/web/templates/memory_search.html'), 'utf8');
const script = template.match(/<script>\s*([\s\S]*?)<\/script>/)[1];

function page(types = []) {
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
        querySelectorAll: selector => selector === '#typeChips .chip'
            ? types.map(type => ({ dataset: { type } })) : [],
        addEventListener() {},
        createElement: element,
        createDocumentFragment: () => element('fragment'),
        contains: () => true,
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

function chip(type) {
    return { dataset: { type }, classList: { toggle() {} }, setAttribute() {} };
}

function answer(results, notSearched = {}) {
    return { ok: true, json: async () => ({ results, not_searched: notSearched }) };
}

test('an older response cannot replace the loading state of a newer store selection', async () => {
    const p = page(['semantic']);
    const requests = [];
    p.fetch = url => new Promise(resolve => requests.push({ url, resolve }));

    p.document.getElementById('searchInput').value = 'old';
    const old = p.doSearch();
    p.toggleChip(chip('semantic'));
    p.toggleChip(chip('kv'));
    p.document.getElementById('searchInput').value = 'new';
    const current = p.doSearch();
    assert.match(requests[0].url, /query=old.*types=semantic/);
    assert.match(requests[1].url, /query=new.*types=kv/);

    requests[0].resolve(answer([{ type: 'semantic_memory', id: 'old', title: 'old' }]));
    await old;
    assert.equal(p.document.getElementById('resultsContainer').children[0].className, 'results-loading');
    assert.equal(p.document.getElementById('searchMeta').style.display, 'none');

    requests[1].resolve(answer([{ type: 'kv_memory', id: 'new', title: 'new' }]));
    await current;
    assert.equal(p.document.getElementById('resultCount').textContent, '1 result');
    assert.equal(p.document.getElementById('searchMeta').style.display, 'flex');
    assert.deepEqual(Array.from(vm.runInContext('[...activeTypes]', p)), ['kv']);
});

test('an older failure cannot replace current results, status, or the selected item', async () => {
    const p = page(['semantic']);
    const requests = [];
    p.fetch = url => {
        if (url.includes('/item?')) {
            return Promise.resolve({
                ok: true, json: async () => ({ type: 'semantic_memory', id: 'new', title: 'selected', text: 'full' }),
            });
        }
        return new Promise(resolve => requests.push({ url, resolve }));
    };

    p.document.getElementById('searchInput').value = 'old';
    const old = p.doSearch();
    p.document.getElementById('searchInput').value = 'new';
    const current = p.doSearch();
    requests[1].resolve(answer(
        [{ type: 'semantic_memory', id: 'new', title: 'new', content: 'snippet' }],
        { working: 'unavailable' },
    ));
    await current;
    const container = p.document.getElementById('resultsContainer');
    const selected = container.children[0];
    await selected.children[0].children[1].listeners.click();

    requests[0].resolve({ ok: false, status: 503 });
    await old;
    assert.equal(container.children[0], selected);
    assert.equal(p.document.getElementById('resultCount').textContent, '1 result');
    assert.equal(p.document.getElementById('notSearched').textContent, 'Not searched: working (unavailable)');
    assert.equal(p.document.getElementById('itemPanel').hidden, false);
    assert.equal(p.document.getElementById('itemTitle').textContent, 'selected');
    assert.equal(p.document.getElementById('itemText').textContent, 'full');
});

test('resubmitting the same query with no selected stores supersedes the earlier search', async () => {
    const p = page(['semantic']);
    let resolveOld;
    p.fetch = () => new Promise(resolve => { resolveOld = resolve; });
    p.document.getElementById('searchInput').value = 'same';
    const old = p.doSearch();
    p.toggleChip(chip('semantic'));
    await p.doSearch();

    resolveOld(answer([{ type: 'semantic_memory', id: 'old', title: 'old' }]));
    await old;
    assert.equal(p.document.getElementById('resultCount').textContent, '0 results');
    assert.equal(p.document.getElementById('resultsContainer').children[0].className, 'no-results');
});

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
