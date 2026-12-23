const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const common = fs.readFileSync(path.join(__dirname, '../../src/web/static/js/aria-common.js'), 'utf8');

function setup(answers) {
    const calls = [], shown = [];
    let note = null;
    const plain = async (url, options) => { calls.push(url); return {status: answers.length > 1 ? answers.shift() : answers[0]}; };
    const context = vm.createContext({
        URL, URLSearchParams, console, AbortController, Headers, clearTimeout,
        setTimeout: run => { shown.push(Boolean(note)); run(); },
        localStorage: {getItem: () => null},
        document: {
            body: {appendChild: node => { note = node; }}, addEventListener() {}, querySelector: () => null,
            getElementById: () => note, createElement: () => ({setAttribute() {}, remove() { note = null; }}),
        },
        window: {location: {search: '', href: 'https://aria.test/sources'}, fetch: plain, addEventListener() {}},
    });
    vm.runInContext(common, context);
    return {fetch: context.window.fetch, calls, shown, note: () => note};
}

test('a read waits for the API and says so', async () => {
    const page = setup([502, 502, 200]);
    assert.equal((await page.fetch('/api/sources')).status, 200);
    assert.equal(page.calls.length, 3);
    assert.deepEqual(page.shown, [true, true]);
    assert.equal(page.note(), null);
});

test('an API that stays away is an error in words', async () => {
    const page = setup([502]);
    await assert.rejects(page.fetch('/api/sources'), /Aria does not answer right now/);
    assert.equal(page.calls.length, 21);
    assert.equal(page.note(), null);
});

test('a write, a health check, a page and any other answer are asked once', async () => {
    for (const [url, options, status] of [
        ['/api/goals', {method: 'POST'}, 502], ['/api/health', {}, 502], ['/sources', {}, 502], ['/api/sources', {}, 503],
    ]) {
        const page = setup([status]);
        assert.equal((await page.fetch(url, options)).status, status);
        assert.equal(page.calls.length, 1, url);
    }
});
