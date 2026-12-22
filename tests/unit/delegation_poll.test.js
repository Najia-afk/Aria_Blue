const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const cards = require('../../src/web/static/js/delegation-cards.js');
const polling = require('../../src/web/static/js/delegation-poll.js');

class Element {
    constructor(tag) { this.tag = tag; this.children = []; this.style = {}; this.textContent = ''; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
}
global.document = { createElement: tag => new Element(tag) };
const text = el => [el.textContent, ...el.children.map(text)].join(' ');
const first = '11111111-1111-4111-8111-111111111111';
const second = '22222222-2222-4222-8222-222222222222';
const entry = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const snapshot = (parent, entries = [], complete = true, scope_available = true) =>
    ({ parent_session_id: parent, scope_available, complete, entries });
const row = state => ({ entry_id: entry, agent_id: 'analyst', state });
const ok = value => ({ ok: true, json: async () => value });
const flush = () => new Promise(resolve => setImmediate(resolve));

function harness(enabled, honorAbort = false) {
    const host = new Element('section');
    const calls = [];
    const timers = new Map();
    let id = 0;
    const controller = polling.create({
        enabled, host, cards,
        fetchSnapshot(parent, signal) {
            return new Promise((resolve, reject) => {
                calls.push({ parent, resolve, reject, signal });
                if (honorAbort) signal.addEventListener('abort', () => reject(new Error('aborted')), {once: true});
            });
        },
        setTimer(fn, delay) { timers.set(++id, {fn, delay}); return id; },
        clearTimer(key) { timers.delete(key); },
    });
    const fire = (delay = 5000) => {
        const matches = [...timers.entries()].filter(([, timer]) => timer.delay === delay);
        assert.equal(matches.length, 1);
        const [key, {fn}] = matches[0];
        timers.delete(key);
        fn();
    };
    return { host, calls, timers, controller, fire };
}

test('default-off UI never fetches, schedules or displays a snapshot', async () => {
    for (const enabled of [false, undefined, 'true']) {
        const h = harness(enabled);
        h.controller.setSession(first);
        await flush();
        assert.equal(h.calls.length, 0);
        assert.equal(h.timers.size, 0);
        assert.equal(h.host.hidden, true);
    }
});

test('switches serialize polls and discard delayed responses', async () => {
    const h = harness(true);
    h.controller.setSession(first);
    assert.equal(h.calls.length, 1);
    h.controller.setSession(second);
    assert.equal(h.calls.length, 1);
    assert.match(text(h.host), /Delegated work unavailable/);
    h.calls[0].resolve(ok(snapshot(first, [row('unknown')])));
    await flush();
    assert.equal(h.calls.length, 2);
    assert.equal(h.calls[1].parent, second);
    assert.ok(!text(h.host).includes('Status unknown'));
    h.calls[1].resolve(ok(snapshot(second, [row('abandoned')])));
    await flush();
    assert.match(text(h.host), /Abandoned — work may still be running/);
    assert.equal(h.timers.size, 1);
});

test('switch aborts the old fetch before polling the new session', async () => {
    const h = harness(true, true);
    h.controller.setSession(first);
    h.controller.setSession(second);
    assert.equal(h.calls[0].signal.aborted, true);
    assert.equal(h.calls.length, 1);
    await flush();
    assert.equal(h.calls.length, 2);
    assert.equal(h.calls[1].parent, second);
    h.calls[1].resolve(ok(snapshot(second, [row('claimed')])));
    await flush();
    assert.match(text(h.host), /In progress/);
});

test('erase fences pending replies and prevents refetch on a return to the session', async () => {
    const h = harness(true);
    h.controller.setSession(first);
    h.controller.erase(first);
    h.controller.setSession(second);
    h.calls[0].resolve(ok(snapshot(first, [row('unknown')])));
    await flush();
    assert.ok(!text(h.host).includes('Status unknown'));
    assert.equal(h.calls[1].parent, second);
    h.controller.setSession(first);
    h.calls[1].resolve(ok(snapshot(second, [row('claimed')])));
    await flush();
    assert.equal(h.calls.length, 2);
    assert.equal(h.timers.size, 0);
    assert.equal(h.host.hidden, true);
});

test('erase while a response body is pending cannot restore its contents', async () => {
    const h = harness(true);
    let finishBody;
    h.controller.setSession(first);
    h.calls[0].resolve({ok: true, json: () => new Promise(resolve => { finishBody = resolve; })});
    await flush();
    h.controller.erase(first);
    finishBody(snapshot(first, [row('unknown')]));
    await flush();
    assert.equal(h.host.hidden, true);
    assert.equal(h.timers.size, 0);
    assert.ok(!text(h.host).includes('Status unknown'));
});

test('a timed-out fetch aborts and retries without overlapping requests', async () => {
    const h = harness(true, true);
    h.controller.setSession(first);
    h.fire(15000);
    assert.equal(h.calls[0].signal.aborted, true);
    assert.match(text(h.host), /Delegated work unavailable/);
    await flush();
    assert.equal(h.calls.length, 1);
    h.fire();
    assert.equal(h.calls.length, 2);
    h.calls[1].resolve(ok(snapshot(first, [row('claimed')])));
    await flush();
    assert.match(text(h.host), /In progress/);
});

test('an uncooperative timed-out body stays unavailable without overlapping and cannot revive old data', async () => {
    const h = harness(true);
    let finishBody;
    h.controller.setSession(first);
    h.calls[0].resolve({ok: true, json: () => new Promise(resolve => { finishBody = resolve; })});
    await flush();
    h.fire(15000);
    assert.match(text(h.host), /Delegated work unavailable/);
    assert.equal(h.timers.size, 0);
    assert.equal(h.calls.length, 1);
    finishBody(snapshot(first, [row('unknown')]));
    await flush();
    assert.ok(!text(h.host).includes('Status unknown'));
    assert.equal(h.timers.size, 1);
});

test('503 and network errors clear old results, show unavailable, and retry serially', async () => {
    const h = harness(true);
    h.controller.setSession(first);
    h.calls[0].resolve(ok(snapshot(first, [row('claimed')])));
    await flush();
    assert.match(text(h.host), /In progress/);
    h.fire();
    assert.equal(h.host.hidden, true);
    h.calls[1].resolve({ ok: false, status: 503 });
    await flush();
    assert.match(text(h.host), /Delegated work unavailable/);
    assert.ok(!text(h.host).includes('In progress'));
    h.fire();
    h.calls[2].reject(new Error('offline'));
    await flush();
    assert.match(text(h.host), /Delegated work unavailable/);
    assert.equal(h.timers.size, 1);
});

test('partial and missing scopes do not revive stale content or disturb chat state', async () => {
    const h = harness(true);
    const chat = { draft: 'in progress', stream: 'streaming', scrollTop: 321 };
    h.controller.setSession(first);
    h.calls[0].resolve(ok(snapshot(first, [row('unknown')], false)));
    await flush();
    assert.match(text(h.host), /Partial snapshot/);
    assert.match(text(h.host), /Status unknown/);
    h.fire();
    h.calls[1].resolve(ok(snapshot(first, [], true, false)));
    await flush();
    assert.equal(h.host.hidden, true);
    assert.equal(h.timers.size, 0);
    assert.deepEqual(chat, { draft: 'in progress', stream: 'streaming', scrollTop: 321 });
});

test('template wires the default-off gate, session changes and erase before network deletion', () => {
    const template = fs.readFileSync(path.join(__dirname, '../../src/web/templates/engine_chat.html'), 'utf8');
    assert.match(template, /localStorage\.getItem\('aria_delegation_cards_enabled'\) === 'true'/);
    assert.match(template, /\/api\/engine\/chat\/delegation-snapshot\/\$\{encodeURIComponent\(sid\)\}/);
    assert.match(template, /async function switchSession\(sid\)[\s\S]*?delegationPoll\.setSession\(sid\)/);
    assert.match(template, /async function createNewSession\(\)[\s\S]*?delegationPoll\.stop\(\)/);
    assert.match(template, /function hidePrivateSession\(sid\)[\s\S]*?delegationPoll\.erase\(sid\)/);
    assert.match(template, /hidePrivateSession\(erasingSession\);[\s\S]*?fetch\(`\/api\/engine\/chat\/sessions\/\$\{erasingSession\}`/);
    assert.match(template, /delegationPoll\.erase\(sid\);[\s\S]*?fetch\(`\/api\/engine\/sessions\/\$\{sid\}`/);
    const main = template.match(/<!-- Main Chat Engine Script[^]*?<script>([^]*?)<\/script>/);
    assert.ok(main);
    assert.doesNotThrow(() => new vm.Script(main[1].replace(/\{\{[^]*?\}\}/g, '')));
});

test('hard-off UI ignores browser opt-in; missing scripts do not break chat', () => {
    const template = fs.readFileSync(path.join(__dirname, '../../src/web/templates/engine_chat.html'), 'utf8');
    const setup = template.match(/    const delegationVerified = false;[^]*?(?=    function composerSnapshot)/);
    assert.ok(setup);
    for (const verified of [false, true]) {
        const host = new Element('section');
        host.hidden = true;
        const context = {
            localStorage: {getItem: () => 'true'},
            document: {getElementById: () => host},
        };
        const source = setup[0].replace('const delegationVerified = false;', `const delegationVerified = ${verified};`);
        assert.doesNotThrow(() => vm.runInNewContext(source + '\ndelegationPoll.setSession("x");', context));
        assert.equal(host.hidden, !verified);
        assert.equal(host.textContent, verified ? 'Delegated work unavailable.' : '');
    }
});
