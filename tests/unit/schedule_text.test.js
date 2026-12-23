const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const context = vm.createContext({window: {}, document: {addEventListener() {}, createElement: () => ({}), head: {appendChild() {}}}});
vm.runInContext(fs.readFileSync(path.join(__dirname, '../../src/web/static/js/utils.js'), 'utf8'), context);
const text = context.scheduleText;

test('a schedule with a time zone names it, one without is UTC', () => {
    assert.equal(text('CRON_TZ=Europe/Zurich 0 30 7 * * *'), 'Daily at 07:30 (Europe/Zurich time)');
    assert.equal(text('0 30 7 * * *'), 'Daily at 07:30 (UTC)');
    assert.equal(text('CRON_TZ=Europe/Zurich 0 30 7 * * 1'), '0 30 7 * * 1 (Europe/Zurich time)');
    assert.equal(text('0 0 */3 * * *'), '0 0 */3 * * *');
    assert.equal(text('15m'), 'Every 15 min');
});

test('the words of a page are kept, also with a time zone', () => {
    const words = {'0 0 * * *': 'Daily at midnight'};
    assert.equal(text('0 0 * * *', words), 'Daily at midnight');
    assert.equal(text('CRON_TZ=Europe/Zurich 0 0 * * *', words), 'Daily at midnight (Europe/Zurich time)');
    assert.equal(text('', words), '');
});
