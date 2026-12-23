const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../src/web/static/js/directions.js'), 'utf8');
const line = (id, kind, more = {}) => ({ id, kind, text: `<b>${id}</b>`, state: 'active', noted_at: '2026-12-22T12:00:00Z',
    ends_on: null, written_by: 'aria', sensitivity: 'internal', from_session: '11111111-aaaa', ...more });

function page(answer) {
    const elements = {}, calls = [];
    const element = () => ({ innerHTML: '', textContent: '', value: '', classList: { toggle(name, on) { this[name] = on; } }, addEventListener() {} });
    const context = {
        API_BASE_URL: '/api', module: {}, document: { getElementById: id => (elements[id] ||= element()) },
        escapeHtml: text => String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'),
        fetch: async (url, options = {}) => { calls.push([options.method || 'GET', url, options.body]); return answer(options.method || 'GET'); },
    };
    vm.runInNewContext(source, context);
    return { api: context.module.exports, elements, calls };
}
const ok = body => ({ ok: true, status: 200, json: async () => body });
const all = { directions: [line('his', 'direction'), line('old', 'direction', { state: 'withdrawn' })],
    own: [line('hers', 'own', { sensitivity: 'personal' })], active: 2, limits: { max_active: 20, max_own: 10, inactive_days: 30 } };

test('his lines and hers are in a list each, escaped, with their state', async () => {
    const { api, elements } = page(() => ok(all));
    await api.start();
    const [his, own] = [elements['directions-his'].innerHTML, elements['directions-own'].innerHTML];
    assert.match(his, /&lt;b&gt;his/);
    assert.doesNotMatch(his + own, /<b>/);
    assert.doesNotMatch(his, /hers/);
    assert.match(own, /read in your chats only · written by aria/);
    assert.equal(his.match(/data-do="withdraw"/g).length, 1); // a withdrawn line can only be deleted
    assert.equal(his.match(/data-do="delete"/g).length, 2);
    assert.match(elements['directions-count'].textContent, /^2 of 20 lines/);
});

test('one click withdraws or deletes, and a refusal keeps the words that were typed', async () => {
    const { api, elements, calls } = page(method => method === 'POST'
        ? { ok: false, status: 422, json: async () => ({ detail: 'Not noted: it seems to hold health.' }) } : ok(all));
    const click = what => ({ target: { closest: () => ({ dataset: { do: what }, closest: () => ({ dataset: { id: 'his' } }) }) } });
    await api.clicked(click('delete'));
    await api.clicked(click('withdraw'));
    assert.deepEqual(calls.filter(call => call[0] !== 'GET').map(call => call.slice(0, 2)),
        [['DELETE', '/api/directions/his'], ['POST', '/api/directions/his/withdraw']]);
    elements['direction-text'] = { value: 'my words' };
    elements['direction-ends'] = { value: '' };
    await api.add({ preventDefault() {} });
    assert.equal(elements['direction-text'].value, 'my words');
    assert.equal(elements['directions-message'].textContent, 'Not noted: it seems to hold health.');
    assert.equal(elements['directions-message'].classList.failed, true);
});
