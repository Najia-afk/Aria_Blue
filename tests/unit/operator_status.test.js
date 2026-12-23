const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const source = fs.readFileSync(path.join(__dirname, '../../src/web/static/js/operator-status.js'), 'utf8');

test('a job that is switched off is no failure to look at', () => {
    const context = vm.createContext({document: {addEventListener() {}}, window: {}, console});
    vm.runInContext(source, context);
    const jobs = [{id: 'old', enabled: false, last_status: 'failed'}, {id: 'new', enabled: true, last_status: 'failed'},
        {id: 'fine', enabled: true, last_status: 'success'}];
    assert.deepEqual([...context.jobsWithLastStatus({jobs}, 'failed')].map(job => job.id), ['new']);
    assert.equal(context.jobsWithLastStatus(null, 'failed'), null);
});
