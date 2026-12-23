const test = require('node:test');
const assert = require('node:assert/strict');
const cards = require('../../src/web/static/js/delegation-cards.js');

class Element {
    constructor(tag) {
        this.tag = tag;
        this.children = [];
        this.style = {};
        this.textContent = '';
    }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
}
global.document = { createElement: tag => new Element(tag) };

const parent = '11111111-1111-4111-8111-111111111111';
const entry = '22222222-2222-4222-8222-222222222222';
const identity = {
    parent_session_id: parent,
    entry_id: entry,
    claim_generation: '33333333-3333-4333-8333-333333333333',
    turn_id: '44444444-4444-4444-8444-444444444444',
    child_session_id: '55555555-5555-4555-8555-555555555555',
    answer_message_id: '66666666-6666-4666-8666-666666666666',
};
const text = el => [el.textContent, ...el.children.map(text)].join(' ');

test('completed card renders result as literal text with a matching identity shape', () => {
    const content = '<img src=x onerror=alert(1)> [link](javascript:alert(1))';
    const card = cards.render(parent, {entry_id: entry, agent_id: 'analyst', state: 'done', identity, content, content_truncated: true});
    assert.equal(card.tag, 'article');
    assert.equal(card.children[1].textContent, 'Completed');
    assert.equal(card.children[2].textContent, content);
    assert.equal(card.children[2].children.length, 0);
    assert.equal(card.children[3].textContent, 'Result truncated.');
});

test('uncertain or non-final states never display supplied result content', () => {
    for (const state of ['queued', 'claimed', 'withdrawn', 'unknown', 'abandoned']) {
        const card = cards.render(parent, {entry_id: entry, agent_id: 'analyst', state, identity, content: 'must not appear'});
        assert.ok(!text(card).includes('must not appear'));
        if (state === 'unknown' || state === 'abandoned') {
            assert.match(text(card), /work may still be running/);
        }
    }
});

test('final states without a matching complete identity never display a result', () => {
    for (const changed of [null, {...identity, parent_session_id: identity.child_session_id},
        {...identity, entry_id: identity.child_session_id}, {...identity, turn_id: 'bad'},
        {...identity, child_session_id: parent}]) {
        const card = cards.render(parent, {entry_id: entry, agent_id: 'analyst', state: 'done', identity: changed, content: 'must not appear'});
        assert.match(text(card), /Result unavailable/);
        assert.ok(!text(card).includes('must not appear'));
    }
    assert.equal(cards.render(parent, {entry_id: entry, agent_id: 'analyst', state: 'invented'}), null);
});

test('distinct final outcomes retain their labels', () => {
    for (const [state, label] of [['done', 'Completed'], ['cut', 'Cut short'],
        ['failed', 'Failed'], ['blocked', 'Blocked']]) {
        const card = cards.render(parent, {entry_id: entry, agent_id: 'analyst', state, identity, content: ''});
        assert.equal(card.children[1].textContent, label);
    }
});

test('new requests, session switches and invalidation fence late responses', () => {
    const guard = cards.requestGuard();
    const first = guard.begin(parent);
    const second = guard.begin(parent);
    assert.equal(guard.current(first), false);
    assert.equal(guard.current(second), true);
    const other = guard.begin(identity.child_session_id);
    assert.equal(guard.current(second), false);
    assert.equal(guard.current(other), true);
    assert.equal(guard.begin('not-a-session'), null);
    assert.equal(guard.current(other), false);
    const latest = guard.begin(parent);
    guard.invalidate();
    assert.equal(guard.current(latest), false);
});

function row(state = 'closed') {
    return {
        entry_id: entry, agent_id: 'analyst', state, claim_generation: identity.claim_generation,
        reserved_turn_id: identity.turn_id, child_session_id: identity.child_session_id, adopted: true,
        completion: {session_id: identity.child_session_id, turn_id: identity.turn_id,
            assistant_message_id: identity.answer_message_id, outcome: 'done',
            answer: {content: 'answer', content_truncated: false}},
    };
}

function snapshot(entries, complete = true, scope_available = true) {
    return {parent_session_id: parent, scope_available, complete, entries};
}

test('a partial snapshot replaces old results without treating unseen entries as deleted', () => {
    const host = new Element('section');
    const view = cards.snapshotView(host);
    let request = view.begin(parent);
    assert.ok(view.apply(request, snapshot([row()])));
    assert.match(text(host), /answer/);
    request = view.begin(parent);
    assert.ok(!host.hidden);
    assert.match(text(host), /answer/);
    assert.ok(view.apply(request, snapshot([], false)));
    assert.match(text(host), /Partial snapshot/);
    assert.ok(!text(host).includes('answer'));
});

test('a filtered snapshot is labeled partial and only displays freshly supplied entries', () => {
    const host = new Element('section');
    const view = cards.snapshotView(host);
    let request = view.begin(parent);
    assert.ok(view.apply(request, snapshot([row()])));
    request = view.begin(parent);
    assert.ok(view.apply(request, snapshot([row('claimed')], false)));
    assert.match(text(host), /Partial snapshot — more work may exist/);
    assert.match(text(host), /In progress/);
    assert.ok(!text(host).includes('answer'));
});

test('unknown, mismatched and unavailable snapshots do not show results', () => {
    const host = new Element('section');
    const view = cards.snapshotView(host);
    let request = view.begin(parent);
    assert.ok(view.apply(request, snapshot([row('unknown')])));
    assert.match(text(host), /Status unknown/);
    assert.ok(!text(host).includes('answer'));
    request = view.begin(parent);
    const bad = row();
    bad.completion.turn_id = '77777777-7777-4777-8777-777777777777';
    assert.ok(view.apply(request, snapshot([bad])));
    assert.match(text(host), /Result unavailable/);
    assert.ok(!text(host).includes('answer'));
    request = view.begin(parent);
    assert.ok(view.fail(request));
    assert.match(text(host), /Delegated work unavailable/);
    request = view.begin(parent);
    assert.ok(view.apply(request, snapshot([row('unavailable')])));
    assert.match(text(host), /work may still be running/);
    assert.ok(!text(host).includes('answer'));
    request = view.begin(parent);
    assert.ok(view.apply(request, snapshot([], true, false)));
    assert.ok(host.hidden);
    assert.equal(view.apply(request, snapshot([row()])), false);
});

test('late responses after a new generation or erasure cannot revive results', () => {
    const host = new Element('section');
    const view = cards.snapshotView(host);
    const old = view.begin(parent);
    const current = view.begin(parent);
    assert.equal(view.apply(old, snapshot([row()])), false);
    const changed = row();
    changed.claim_generation = '88888888-8888-4888-8888-888888888888';
    changed.completion.answer.content = 'new generation';
    assert.ok(view.apply(current, snapshot([changed])));
    assert.match(text(host), /new generation/);
    assert.equal(view.apply(old, snapshot([row()])), false);
    assert.ok(!text(host).includes('answer'));
    const pending = view.begin(parent);
    view.invalidate();
    assert.equal(view.apply(pending, snapshot([row()])), false);
    assert.ok(host.hidden);
    assert.ok(!text(host).includes('answer'));
});

test('more than 50 agents and simultaneous tasks remain visible while chat is untouched', () => {
    const host = new Element('section');
    const view = cards.snapshotView(host);
    const chat = {scrollTop: 123, stream: 'ongoing stream', draft: 'unfinished draft'};
    const makeEntry = i => {
        const item = row('claimed');
        item.entry_id = `aaaaaaaa-aaaa-4aaa-8aaa-${i.toString(16).padStart(12, '0')}`;
        item.agent_id = `agent-${i}`;
        return item;
    };
    const entries = Array.from({length: 60}, (_, i) => makeEntry(i));
    for (let i = 60; i < 120; i++) {
        const item = makeEntry(i);
        item.agent_id = 'agent-0';
        entries.push(item);
    }
    const request = view.begin(parent);
    assert.ok(view.apply(request, snapshot(entries)));
    assert.equal(host.children.length, 60);
    assert.equal(host.children[0].children.length, 62);
    assert.deepEqual(chat, {scrollTop: 123, stream: 'ongoing stream', draft: 'unfinished draft'});
});

test('one agent shows every uncertain task and a terminal result without markup', () => {
    const host = new Element('section');
    const view = cards.snapshotView(host);
    const agent = '<img src=x onerror=alert(1)>';
    const entries = [row('claimed'), row('unknown'), row('abandoned'), row('abandoned'), row()];
    entries.forEach((item, index) => {
        item.agent_id = agent;
        item.entry_id = `bbbbbbbb-bbbb-4bbb-8bbb-${index.toString(16).padStart(12, '0')}`;
    });
    const request = view.begin(parent);
    assert.ok(view.apply(request, snapshot(entries)));
    assert.equal(host.children.length, 1);
    const group = host.children[0];
    assert.equal(group.children[0].textContent, agent);
    assert.equal(group.children[0].children.length, 0);
    assert.equal(group.children.length, 6);
    assert.match(text(group), /In progress/);
    assert.match(text(group), /Status unknown/);
    assert.equal((text(group).match(/Abandoned — work may still be running\./g) || []).length, 2);
    assert.match(text(group), /Completed/);
});

test('terminal entries without known times are explicitly labeled, not ranked', () => {
    const host = new Element('section');
    const view = cards.snapshotView(host);
    const entries = [row(), row(), row('withdrawn'), row()];
    entries.forEach((item, index) => {
        item.entry_id = `cccccccc-cccc-4ccc-8ccc-${index.toString(16).padStart(12, '0')}`;
    });
    entries[0].terminal_time_known = true;
    entries[1].terminal_time_known = false;
    entries[2].terminal_time_known = false;
    // Missing time information must not be presented as known.
    const request = view.begin(parent);
    assert.ok(view.apply(request, snapshot(entries)));
    const renderedCards = host.children[0].children.slice(1);
    assert.ok(!text(renderedCards[0]).includes('Terminal time unknown.'));
    for (const card of renderedCards.slice(1)) assert.match(text(card), /Terminal time unknown\./);
});

test('a long task shows its round, note and question, and the owner can stop it', () => {
    const stopped = [];
    const row = cards.workOf({entry, agent: 'creator', state: 'asks', task: 'Map the lakes', round: 3, rounds: 40, last_note: 'Ten read',
        question: 'Which canton first?'}, {onStop: id => stopped.push(id)});
    assert.match(text(row), /Waits for an answer.*Map the lakes.*Round 3 of at most 40.*Asks: Which canton first\?/);
    row.children.at(-1).onclick();
    assert.deepEqual(stopped, [entry]);
});

test('work without an answer says so in plain words, offers the sub-session and a draft, and never shows a call', () => {
    const asked = [];
    const card = cards.render(parent, {entry_id: entry, agent_id: 'creator', state: 'cut', identity, no_answer: true,
        content: 'There is no answer to this: the model wrote a tool call as text instead of making it.',
        about: {state: 'failed', task: 'Find the next vote date'}, onAskAgain: (...words) => asked.push(words)});
    assert.match(text(card), /Stopped before it had an answer/);
    assert.match(text(card), /Find the next vote date/);
    const actions = card.children.find(child => child.className === 'delegation-card-actions');
    assert.equal(actions.children[0].href, `/chat/${identity.child_session_id}`);
    actions.children[1].onclick();
    assert.deepEqual(asked, [['creator', 'Find the next vote date']]);
    const done = cards.render(parent, {entry_id: entry, agent_id: 'creator', state: 'done', identity, content: 'x',
        about: {state: 'done', task: 't'}, onAskAgain() {}});
    assert.ok(!text(done).includes('Ask again'));
});
