const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const template = fs.readFileSync(path.join(__dirname, '../../src/web/templates/engine_chat.html'), 'utf8');
const extract = (start, end) => {
    const from = template.indexOf(start);
    const to = template.indexOf(end, from);
    assert.ok(from >= 0 && to > from);
    return template.slice(from, to);
};
const endSource = extract('    function hidePrivateSession(sid)', '    async function deleteSession(');
const switchSource = extract('    async function switchSession(sid)', '    async function createNewSession()');
const graphSource = extract('    const graphPath = {', '    // Global toggle for the graph path bar');
const graphSaveSource = extract('        _saveSnapshot(nodes, edges, iterations, tools, latencyMs)', '        static restoreGraphsForSession');
const bannerSource = extract('    async function showPrivateBanner(state)', '    function hidePrivateSession(sid)');
const loadSource = extract('    async function loadSession(sid, { refresh = false } = {})', '    // ── Input handling');
const first = '11111111-1111-4111-8111-111111111111';
const second = '22222222-2222-4222-8222-222222222222';

test('private end button resolves its handler from the page', () => {
    assert.match(template, /onclick="endPrivateSession\(\)"/);
    assert.match(template, /window\.endPrivateSession = endPrivateSession;/);
});

function harness() {
    const input = {value: 'private draft', disabled: false, placeholder: ''};
    const message = {removed: false, remove() { this.removed = true; }};
    const events = [];
    let resolve;
    const request = new Promise(done => { resolve = done; });
    const context = {
        sessionId: first, sessionPrivate: true, sessionEpoch: 5, chatRevision: 7,
        historyRequest: 8, initialHistoryRequest: 8, historySnapshot: 'private history',
        pendingTranscriptRefresh: first, pendingMessage: 'private message', attachmentSend: {},
        isStreaming: true, streamingMessageEl: {}, streamingMessageId: 'message',
        streamContent: 'private content', streamThinking: 'private reasoning',
        graphPersistAllowed: true, privateEndBlocked: new Set(),
        window: {
            _execGraph: {reset: () => events.push(['graph reset'])},
            _toolVisualizer: {activeTools: new Map([['private', {}]])},
            _thinkingDisplay: {toggleStates: new Map([['private', true]]), tokenCounts: new Map([['private', 1]])},
        },
        delegationPoll: {erase: sid => events.push(['erase', sid])},
        closeWsIntentional: () => events.push(['closed']),
        graphPath: {forget: () => events.push(['forget'])},
        confirm: () => true,
        document: {getElementById: id => id === 'chatInput' ? input : {querySelectorAll: () => [message]}},
        updateComposerControls: () => events.push(['controls']),
        signalComposerChange: reason => events.push(['composer', reason]),
        fetch: (...args) => { events.push(['fetch', ...args]); return request; },
        showPrivateBanner: state => events.push(['banner', state]),
        loadSessions: () => events.push(['sessions']),
        showError: error => events.push(['error', error]),
        sender: {leave: () => events.push(['left'])}, messageQueue: {drop: sid => events.push(['dropped', sid])},
        turnWatch: {open() {}}, closeTurn() {}, showRunningNotice() {}, drawQueue() {},
    };
    vm.createContext(context);
    vm.runInContext(endSource + '\nglobalThis.endPrivateSession = endPrivateSession; globalThis.markEndedPrivateSession = markEndedPrivateSession;', context);
    return {context, input, message, events, resolve};
}

test('private erase immediately fences and clears display; failure does not claim deletion', async () => {
    const h = harness();
    const pending = h.context.endPrivateSession();
    assert.equal(h.context.privateEndBlocked.has(first), true);
    assert.deepEqual(h.events.slice(0, 3), [['erase', first], ['left'], ['dropped', first]]);
    assert.deepEqual(h.events.slice(3, 5), [['closed'], ['forget']]);
    assert.equal(h.message.removed, true);
    assert.equal(h.input.value, '');
    assert.equal(h.input.disabled, true);
    assert.equal(h.input.placeholder, 'Deletion not yet confirmed.');
    assert.equal(h.context.historySnapshot, null);
    assert.equal(h.context.streamContent, '');
    assert.equal(h.context.window._toolVisualizer.activeTools.size, 0);
    assert.equal(h.context.window._thinkingDisplay.tokenCounts.size, 0);
    assert.ok(h.events.some(event => event[0] === 'graph reset'));
    assert.equal(h.context.sessionEpoch, 6);
    assert.equal(h.context.chatRevision, 8);
    h.resolve({ok: false, status: 503});
    await pending;
    assert.match(h.events.find(event => event[0] === 'error')[1], /deletion was not confirmed/i);
    assert.ok(!h.events.some(event => event[0] === 'banner'));
    assert.equal(h.input.disabled, true);
});

test('late successful erase does not alter a newer visit, even after returning to the same id', async () => {
    const h = harness();
    const pending = h.context.endPrivateSession();
    h.context.sessionId = second;
    h.context.sessionEpoch++;
    h.context.chatRevision++;
    h.context.sessionId = first;
    h.context.sessionEpoch++;
    h.context.chatRevision++;
    h.input.value = 'new draft';
    h.input.disabled = false;
    h.input.placeholder = 'new context';
    h.resolve({ok: true});
    await pending;
    assert.equal(h.input.value, 'new draft');
    assert.equal(h.input.disabled, false);
    assert.equal(h.input.placeholder, 'new context');
    assert.ok(!h.events.some(event => event[0] === 'banner'));
    assert.ok(h.events.some(event => event[0] === 'sessions'));
});

test('a known-ended private session clears visible data and blocks future reopening', () => {
    const h = harness();
    h.context.markEndedPrivateSession(first);
    assert.equal(h.context.privateEndBlocked.has(first), true);
    assert.equal(h.message.removed, true);
    assert.equal(h.input.disabled, true);
    assert.equal(h.input.placeholder, 'This private session has ended.');
    assert.ok(h.events.some(event => event[0] === 'banner' && event[1] === 'ended'));
    assert.ok(!h.events.some(event => event[0] === 'fetch'));
});

test('opening a known-ended private session clears it without requesting message history', async () => {
    const marked = [];
    const context = {
        privateEndBlocked: new Set(), historyRequest: 0, chatRevision: 0, runRevision: 0,
        sessionId: first, initialHistoryRequest: 0, showRunningNotice() {},
        allSessions: [{id: first, privacy_mode: 'private', status: 'ended'}],
        markEndedPrivateSession: sid => marked.push(sid),
    };
    vm.createContext(context);
    vm.runInContext(loadSource + '\nglobalThis.loadSession = loadSession;', context);
    assert.equal(await context.loadSession(first), false);
    assert.deepEqual(marked, [first]);
});

test('a session with uncertain private deletion cannot be reopened in this page', async () => {
    const errors = [];
    const context = {sessionId: second, privateEndBlocked: new Set([first]), showError: text => errors.push(text)};
    vm.createContext(context);
    vm.runInContext(switchSource + '\nglobalThis.switchSession = switchSession;', context);
    await context.switchSession(first);
    assert.match(errors[0], /deletion is unconfirmed/);
    assert.equal(context.sessionId, second);
});

test('graph path uses storage only for known normal sessions and forget removes private graph keys', () => {
    const storage = new Map([[`graphPath_${first}`, '{"topics":["old private detail"]}'],
        [`execGraphs_${first}`, 'private graph'], ['other', 'keep']]);
    const elements = {
        graphPathBar: {classList: {remove() {}, add() {}}},
        graphPathSummary: {textContent: ''},
        graphPathDetail: {innerHTML: ''},
    };
    const context = {
        sessionId: first, graphPersistAllowed: false,
        localStorage: {
            getItem: key => storage.get(key) || null,
            setItem: (key, value) => storage.set(key, value),
            removeItem: key => storage.delete(key),
        },
        document: {getElementById: id => elements[id]},
    };
    vm.createContext(context);
    vm.runInContext(graphSource + '\nglobalThis.graphPath = graphPath;', context);
    context.graphPath._load();
    assert.equal(context.graphPath.topics.length, 0);
    context.graphPath.topics.push('new private detail');
    context.graphPath._save();
    assert.match(storage.get(`graphPath_${first}`), /old private detail/);
    context.graphPath.forget();
    assert.equal(storage.has(`graphPath_${first}`), false);
    assert.equal(storage.has(`execGraphs_${first}`), false);
    assert.equal(storage.get('other'), 'keep');
    context.graphPersistAllowed = true;
    context.graphPath.topics.push('normal topic');
    context.graphPath._save();
    assert.match(storage.get(`graphPath_${first}`), /normal topic/);
});

test('execution graph snapshots are saved only for the current known normal session', () => {
    const storage = new Map();
    const composer = {sessionId: first, persistentGraphAllowed: false};
    const context = {
        window: {location: {pathname: `/chat/${first}`}, AriaChatComposer: {snapshot: () => composer}},
        localStorage: {getItem: key => storage.get(key) || null, setItem: (key, value) => storage.set(key, value)},
        console: {debug() {}, warn() {}},
    };
    vm.createContext(context);
    vm.runInContext(`class Graph {${graphSaveSource}}; globalThis.graph = new Graph();`, context);
    context.graph._saveSnapshot([{id: 1, label: 'private'}], [], 1, 0, 0);
    assert.equal(storage.size, 0);
    composer.persistentGraphAllowed = true;
    composer.sessionId = second;
    context.graph._saveSnapshot([{id: 1, label: 'wrong session'}], [], 1, 0, 0);
    assert.equal(storage.size, 0);
    composer.sessionId = first;
    context.graph._saveSnapshot([{id: 1, label: 'normal'}], [], 1, 0, 0);
    assert.match(storage.get(`execGraphs_${first}`), /normal/);
});

test('late private banner details do not overwrite a newer session', async () => {
    const elements = {
        privateBanner: {style: {}}, privateEndBtn: {style: {}},
        privateBannerTitle: {textContent: 'new title'}, privateBannerText: {textContent: 'new text'},
        privateBannerRemains: {innerHTML: ''},
    };
    let resolve;
    const context = {
        privateBannerRevision: 0, sessionId: first, sessionEpoch: 0, sessionPrivate: false,
        document: {getElementById: id => elements[id]},
        loadPrivateTerms: () => new Promise(done => {resolve = done;}),
        escapeHtml: value => value,
    };
    vm.createContext(context);
    vm.runInContext(bannerSource + '\nglobalThis.showPrivateBanner = showPrivateBanner;', context);
    const pending = context.showPrivateBanner('live');
    context.sessionId = second;
    context.sessionEpoch++;
    resolve({remains: ['old detail']});
    await pending;
    assert.equal(elements.privateBannerTitle.textContent, 'new title');
    assert.equal(elements.privateBannerText.textContent, 'new text');
    assert.equal(elements.privateBannerRemains.innerHTML, '');
});
