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
}
global.document = { createElement: tag => new Element(tag) };

const parent = '11111111-1111-4111-8111-111111111111';
const entry = '22222222-2222-4222-8222-222222222222';
const receipt = {
    parent_session_id: parent,
    entry_id: entry,
    claim_generation: '33333333-3333-4333-8333-333333333333',
    turn_id: '44444444-4444-4444-8444-444444444444',
    child_session_id: '55555555-5555-4555-8555-555555555555',
    answer_message_id: '66666666-6666-4666-8666-666666666666',
};
const text = el => [el.textContent, ...el.children.map(text)].join(' ');

test('completed card renders result as literal text with a matching receipt shape', () => {
    const content = '<img src=x onerror=alert(1)> [link](javascript:alert(1))';
    const card = cards.render(parent, {entry_id: entry, state: 'done', receipt, content, content_truncated: true});
    assert.equal(card.tag, 'article');
    assert.equal(card.children[1].textContent, 'Completed');
    assert.equal(card.children[2].textContent, content);
    assert.equal(card.children[2].children.length, 0);
    assert.equal(card.children[3].textContent, 'Result truncated.');
});

test('uncertain or non-final states never display supplied result content', () => {
    for (const state of ['queued', 'claimed', 'withdrawn', 'unknown', 'abandoned']) {
        const card = cards.render(parent, {entry_id: entry, state, receipt, content: 'must not appear'});
        assert.ok(!text(card).includes('must not appear'));
        if (state === 'unknown' || state === 'abandoned') {
            assert.match(text(card), /work may still be running/);
        }
    }
});

test('final states without a matching complete receipt never display a result', () => {
    for (const changed of [null, {...receipt, parent_session_id: receipt.child_session_id},
        {...receipt, entry_id: receipt.child_session_id}, {...receipt, turn_id: 'bad'},
        {...receipt, child_session_id: parent}]) {
        const card = cards.render(parent, {entry_id: entry, state: 'done', receipt: changed, content: 'must not appear'});
        assert.match(text(card), /Result unavailable/);
        assert.ok(!text(card).includes('must not appear'));
    }
    assert.equal(cards.render(parent, {entry_id: entry, state: 'invented'}), null);
});

test('distinct final outcomes retain their labels', () => {
    for (const [state, label] of [['done', 'Completed'], ['cut', 'Cut short'],
        ['failed', 'Failed'], ['blocked', 'Blocked']]) {
        const card = cards.render(parent, {entry_id: entry, state, receipt, content: ''});
        assert.equal(card.children[1].textContent, label);
    }
});

test('new requests, session switches and invalidation fence late responses', () => {
    const guard = cards.requestGuard();
    const first = guard.begin(parent);
    const second = guard.begin(parent);
    assert.equal(guard.current(first), false);
    assert.equal(guard.current(second), true);
    const other = guard.begin(receipt.child_session_id);
    assert.equal(guard.current(second), false);
    assert.equal(guard.current(other), true);
    assert.equal(guard.begin('not-a-session'), null);
    assert.equal(guard.current(other), false);
    const latest = guard.begin(parent);
    guard.invalidate();
    assert.equal(guard.current(latest), false);
});
