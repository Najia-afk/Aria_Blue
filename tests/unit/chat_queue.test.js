const test = require('node:test');
const assert = require('node:assert/strict');
const queue = require('../../src/web/static/js/chat-queue.js');
const activity = require('../../src/web/static/js/turn-activity.js');
const watching = require('../../src/web/static/js/turn-watch.js');

const SID = '11111111-1111-4111-8111-111111111111';
const settle = () => new Promise(resolve => setImmediate(resolve));

function memory() {
    const data = new Map();
    return { data, getItem: key => data.get(key) ?? null, setItem: (key, value) => data.set(key, value), removeItem: key => data.delete(key) };
}

function chat({ storage = memory(), kept = true, free = true } = {}) {
    let made = 0;
    const store = queue.createStore({ storage, makeId: () => `m${++made}-${storage.data.size}` });
    if (kept) store.keep(SID, true);
    const state = { free, online: true, transcript: [], sent: [], timers: [], reads: 0, fails: false };
    const sender = queue.createSender({
        store,
        setTimer: fn => state.timers.push(fn), clearTimer: id => { state.timers[id - 1] = null; },
        page: {
            session: () => SID, free: () => state.free, online: () => state.online, connect() {},
            transmit: message => state.sent.push(message.text),
            async stored(sid, message) {
                state.reads++;
                if (state.fails) throw new Error('offline');
                return state.transcript.includes(message.id);
            },
            sent() {}, back() {}, taken() {}, busy() { state.free = false; }, changed() {},
        },
    });
    return { store, sender, state, storage, states: () => store.list(SID).map(m => `${m.text}:${m.state}`) };
}

test('a busy session keeps the messages in order; each is sent once when the turn is over', () => {
    const c = chat();
    c.store.add(SID, 'one');
    c.store.add(SID, 'two');
    c.sender.pump();
    c.sender.pump();
    assert.deepEqual(c.state.sent, ['one']);
    c.sender.refused({ busy: queue.isBusy({ code: 'session_busy' }) });
    assert.deepEqual(c.states(), ['one:queued', 'two:queued']);

    c.state.free = true;   // the turn ended
    c.sender.release();
    c.sender.accepted();
    c.state.free = false;  // its own turn runs now
    c.sender.pump();
    assert.deepEqual(c.state.sent, ['one', 'one']);   // refused, then taken
    c.state.free = true;
    c.sender.release();
    c.sender.accepted();
    c.sender.release();
    assert.deepEqual(c.state.sent, ['one', 'one', 'two']);
    assert.deepEqual(c.states(), []);
});

test('another refusal keeps the text with its reason until Retry', () => {
    const c = chat();
    const message = c.store.add(SID, 'hello');
    c.sender.pump();
    c.sender.refused({ busy: queue.isBusy({ message: 'Session not found' }), reason: 'Session not found' });
    c.sender.release();
    assert.deepEqual(c.states(), ['hello:failed']);
    assert.equal(message.reason, 'Session not found');
    c.store.set(SID, message.id, { state: 'queued' });
    c.sender.release();
    assert.deepEqual(c.state.sent, ['hello', 'hello']);
});

test('a message whose fate is unknown is looked up first: found, it is not sent again', async () => {
    for (const reached of [true, false]) {
        const c = chat();
        const message = c.store.add(SID, 'once');
        c.sender.pump();
        if (reached) c.state.transcript.push(message.id);
        c.state.fails = true;
        c.sender.interrupted();
        c.sender.pump();
        await settle();
        assert.deepEqual(c.states(), ['once:checking']);   // no answer: neither lost nor repeated
        c.state.fails = false;
        c.state.timers.at(-1)();
        await settle();
        assert.deepEqual(c.state.sent, reached ? ['once'] : ['once', 'once']);
        assert.deepEqual(c.states(), reached ? [] : ['once:sending']);
        assert.equal(message.id, 'm1-0');   // the same id: the server knows it again
    }
});

test('a reload keeps the queue; what was on its way is checked before it is sent', async () => {
    const before = chat();
    before.store.add(SID, 'on its way');
    before.store.add(SID, 'waiting');
    before.sender.pump();
    const after = chat({ storage: before.storage, kept: false });
    assert.deepEqual(after.states(), ['on its way:checking', 'waiting:queued']);
    after.state.transcript.push(after.store.list(SID)[0].id);
    after.sender.pump();
    await settle();
    assert.deepEqual(after.state.sent, ['waiting']);
});

test('the queue of a private or not yet known session is never written to storage', () => {
    const c = chat({ kept: false, free: false });
    c.store.add(SID, 'secret');
    assert.equal(c.storage.data.size, 0);
    c.store.keep(SID, true);
    assert.equal(c.storage.data.size, 1);
    c.store.keep(SID, false);
    c.store.add(SID, 'another secret');
    assert.equal(c.storage.data.size, 0);
    c.store.drop(SID);
    assert.deepEqual(c.states(), []);
});

test('an open edit is not sent; an edited text is another message', () => {
    const c = chat();
    const message = c.store.add(SID, 'draft');
    const id = message.id;
    c.store.holdForEdit(id, true);
    c.sender.pump();
    assert.deepEqual(c.state.sent, []);
    c.store.edit(SID, id, 'final');
    c.sender.pump();
    assert.deepEqual(c.state.sent, ['final']);
    assert.notEqual(message.id, id);
});

test('work handed over names its agent and sub-session, and says how it stands', () => {
    const child = (id, title, more) => ({ session_id: id, title, agent_id: 'analyst', turn_running: false, ...more });
    const spawn = (task, more) => ({ name: 'agent_manager__spawn_focused_agent', arguments: JSON.stringify({ focus: 'research', task }), result: null, ...more });
    const children = [
        child('c-old', 'Agent: research — read A'), child('c-new', 'Agent: research — read A', { turn_running: true, turn_seconds: 9 }),
        child('c-bg', 'Background', { agent_id: 'devops' }),
    ];
    const infos = activity.handOvers([
        { name: 'browser__snapshot', arguments: '{}', result: '{}' },
        spawn('read A', { result: JSON.stringify({ success: true, data: { session_id: 'c-old', status: 'done' } }), seconds: 4 }),
        spawn('read A', { running: true }),
        spawn('gone', { running: false }),
        spawn('broken', { result: JSON.stringify({ success: false, error: 'timeout', data: { status: 'failed' } }) }),
        { name: 'agent_manager__start_background_delegation', arguments: '{"task":"t","focus":"devsecops"}', result: '{"success":true,"data":{"entry":"e1","state":"queued"}}' },
    ], children, new Map([['e1', { entry_id: 'e1', state: 'closed', child_session_id: 'c-bg', completion: { outcome: 'cut' } }]]));
    assert.equal(infos[0], null);
    assert.deepEqual(infos.slice(1).map(i => [i.agent, i.sessionId, i.state]), [
        ['analyst', 'c-old', 'done'], ['analyst', 'c-new', 'running'], ['research', '', 'no result'],
        ['research', '', 'failed'], ['devops', 'c-bg', 'cut short'],
    ]);
    assert.equal(infos[2].seconds, 9);
    assert.deepEqual([42, 127, 3900].map(activity.elapsed), ['42s', '2m 07s', '1h 05m']);
});

test('the watch asks while a turn runs and the tab is visible, and stops when the turn is over', async () => {
    const timers = new Map();
    let asked = 0, running = true, hidden = false, id = 0;
    const watch = watching.create({
        ask: async () => { asked++; }, running: () => running, seconds: () => 0, hidden: () => hidden,
        setTimer: fn => { timers.set(++id, fn); return id; }, clearTimer: key => timers.delete(key),
    });
    const fire = async () => { const [key, fn] = [...timers][0]; timers.delete(key); fn(); await settle(); };
    watch.open(SID);
    await settle();
    await fire();
    assert.equal(asked, 2);
    hidden = true;
    await fire();
    assert.equal(timers.size, 0);
    hidden = false;
    watch.wake();
    await settle();
    assert.equal(timers.size, 1);
    running = false;
    await fire();
    assert.deepEqual([asked, timers.size], [5, 0]);
});
