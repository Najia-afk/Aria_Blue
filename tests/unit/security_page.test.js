const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const page = fs.readFileSync(path.join(__dirname, '../../src/web/templates/security.html'), 'utf8');
const common = fs.readFileSync(path.join(__dirname, '../../src/web/static/js/aria-common.js'), 'utf8');
const escapeFunction = common.match(/function escapeHtml\(str\) \{[\s\S]*?\n\}/)[0];
const script = page.match(/<script data-page-script>([\s\S]*?)<\/script>/)[1]
    .replace(/    loadSecurityEvents\(\);\n    loadGuards\(\);\n    loadAdvisories\(\);/, '');

function setup(respond) {
    class Element {
        constructor() { this.children = []; this.options = []; this.value = ''; this.textContent = ''; this.innerHTML = ''; this.listeners = {}; }
        appendChild(child) {
            this.children.push(child);
            if ('textNode' in child) this.innerHTML += String(child.textNode).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
            return child;
        }
        get firstChild() { return this.children[0]; }
        replaceChildren() { this.children = []; }
        add(option) { this.options.push(option); }
        addEventListener(name, fn) { this.listeners[name] = fn; }
        setAttribute(name, value) { this[name] = value; }
        focus() { this.focused = true; }
    }
    const nodes = {};
    const document = {
        getElementById(id) { return nodes[id] ||= new Element(); },
        createElement() { return new Element(); },
        createTextNode(value) { return {textNode: value}; },
    };
    const calls = [];
    const context = vm.createContext({
        document, window: {ARIA_API_BASE_URL: '/api'}, console,
        Option: function(text, value) { this.text = text; this.value = value; },
        AriaPagination: class { update(data) { this.data = data; } },
        fetchAriaData: async url => { calls.push(url); return respond(url); },
    });
    vm.runInContext(escapeFunction, context);
    vm.runInContext(script, context);
    return {context, nodes, calls};
}

test('advisory IDs use only validated official URLs, never the source URL', async () => {
    const items = [
        {advisory_id: 'GHSA-22wc-j8c9-7gxg', aliases: ['CVE-2026-1234', 'CVE-2026-1234" onclick="x'], name: '<img>', version: '4.2.2', severity: 'moderate', fixed_versions: ['4.3.0'], where: ['api'], url: 'javascript:alert(1)'},
        {advisory_id: 'GHSA-xxxx-xxxx-xxxx/evil', severity: '<img>', fixed_versions: [], where: []},
        {advisory_id: null},
    ];
    const {context, nodes} = setup(() => ({state: 'current', last_run: null, advisories: items}));
    await context.loadAdvisories();
    const html = nodes['advisories-body'].innerHTML;
    assert.match(html, /href="https:\/\/github\.com\/advisories\/GHSA-22wc-j8c9-7gxg"/);
    assert.match(html, /href="https:\/\/nvd\.nist\.gov\/vuln\/detail\/CVE-2026-1234"/);
    assert.match(html, /rel="noopener noreferrer"/);
    assert.equal((html.match(/<a /g) || []).length, 2);
    assert.doesNotMatch(html, /javascript:|<img>|href="[^"]*onclick/);
    assert.match(html, /&lt;img&gt;/);
    assert.match(html, /Unknown advisory/);
    assert.match(html, /MODERATE/);
    assert.match(html, /4\.2\.2/);
    assert.match(html, /4\.3\.0/);
    assert.match(html, /Impact and affected ranges: unknown/);
    for (const id of ['', 'CVE-2026-1', 'CVE-2026-1234\n', 'ghsa-22wc-j8c9-7gxg', 'GHSA-0000-0000-0000', null])
        assert.equal(context.advisoryLink(id), '');
});

test('advisory empty, stale and failed states do not claim a clean bill of health', async () => {
    const data = {state: 'stale', last_run: null, advisories: []};
    const {context, nodes} = setup(() => data);
    await context.loadAdvisories();
    assert.match(nodes['advisories-body'].innerHTML, /no complete recent run/i);
    data.state = 'current';
    await context.loadAdvisories();
    assert.match(nodes['advisories-body'].innerHTML, /No open advisory/);
    const failed = setup(() => { throw Error('private upstream content'); });
    await failed.context.loadAdvisories();
    assert.match(failed.nodes['advisory-state'].textContent, /could not be read/);
    assert.match(failed.nodes['advisories-body'].innerHTML, /unavailable/);
    assert.doesNotMatch(failed.nodes['advisories-body'].innerHTML, /private upstream content/);
});

test('guard action fetches all-time rows, resets filters, and shows only the existing preview', async () => {
    const guard = {guard: 'consent_gate', label: 'Consent gate', last_refusal: null, last_24h: 2, last_7d: 4};
    const {context, nodes, calls} = setup(url => {
        if (url.endsWith('/guards')) return {guards: [guard]};
        if (url.endsWith('/stats')) return {total_events: 1, by_level: {}};
        return {items: [{created_at: null, threat_type: 'consent_gate', threat_level: 'LOW', blocked: true, source: 'api', details: {secret: 'secret-detail'}, input_preview: 'secret-preview'}], pages: 1};
    });
    await context.loadGuards();
    const row = nodes['guards-body'].children[0];
    assert.equal(row.children[2].textContent, '2');
    assert.equal(row.children[3].textContent, '4');
    assert.equal(row.children[2].children.length, 0);
    assert.equal(row.children[3].children.length, 0);
    const button = row.children[4].children[0];
    assert.equal(button.textContent, 'View all-time guard rows');
    assert.match(button['aria-label'], /Consent gate, all time/);
    assert.match(nodes['guards-state'].textContent, /Counts are not links/);
    assert.match(nodes['guards-state'].textContent, /not filtered to either count’s time window/);
    nodes['search-input'].value = 'old';
    nodes['level-filter'].value = 'HIGH';
    nodes['blocked-filter'].value = 'allowed';
    button.listeners.click();
    await new Promise(resolve => setImmediate(resolve));
    assert.ok(calls.some(url => url.includes('/security-events?limit=25&page=1&guard=consent_gate')));
    assert.equal(nodes['search-input'].value, '');
    assert.equal(nodes['level-filter'].value, '');
    assert.equal(nodes['blocked-filter'].value, '');
    assert.match(nodes['events-scope'].textContent, /all time—not filtered to either the 24-hour or 7-day count/);
    assert.match(nodes['events-scope'].textContent, /repeated refusals/i);
    assert.equal(nodes['events-scope'].focused, true);
    assert.match(nodes['events-body'].innerHTML, /consent_gate/);
    assert.match(nodes['events-body'].innerHTML, /secret-preview/);
    assert.doesNotMatch(nodes['events-body'].innerHTML, /secret-detail/);
    assert.match(nodes['events-scope'].textContent, /previews are shown and may be sensitive/i);
});

test('input previews are escaped in text and title and searchable on the current page', async () => {
    const preview = `Token "><img src=x onerror=alert(1)> & ' KEY`;
    const {context, nodes} = setup(url => url.endsWith('/stats') ? {by_level: {}} : {
        items: [{threat_type: 'guard', blocked: true, input_preview: preview}], pages: 1,
    });
    await context.loadSecurityEvents();
    const html = nodes['events-body'].innerHTML;
    const escaped = 'Token &quot;&gt;&lt;img src=x onerror=alert(1)&gt; &amp; &#039; KEY';
    assert.ok(html.includes(`title="${escaped}">${escaped}</div>`));
    assert.doesNotMatch(html, /<img|title="Token ">/);
    nodes['search-input'].value = 'key';
    context.filterEvents();
    assert.ok(nodes['events-body'].innerHTML.includes(escaped));
    nodes['search-input'].value = 'not present';
    context.filterEvents();
    assert.match(nodes['events-body'].innerHTML, /No matching event rows/);
});

test('empty all-time guard results stay scoped without implying a matching count', async () => {
    const {context, nodes, calls} = setup(url => {
        if (url.endsWith('/stats')) return {by_level: {}};
        return {items: [], pages: 0};
    });
    context.showGuardEvents('memory_scope', 'Memory scopes');
    await new Promise(resolve => setImmediate(resolve));
    assert.ok(calls.some(url => url.includes('&guard=memory_scope')));
    assert.match(nodes['events-scope'].textContent, /all time—not filtered to either the 24-hour or 7-day count/);
    assert.match(nodes['events-body'].innerHTML, /No matching event rows on this page/);
});

test('guard empty and unavailable states are distinct', async () => {
    const empty = setup(() => ({guards: []}));
    await empty.context.loadGuards();
    assert.match(empty.nodes['guards-state'].textContent, /No guards were returned/);
    const failed = setup(() => { throw Error('failed'); });
    await failed.context.loadGuards();
    assert.match(failed.nodes['guards-state'].textContent, /not available/);
});

test('an older response cannot overwrite the selected guard', async () => {
    let finishOld;
    const {context, nodes} = setup(url => {
        if (url.endsWith('/stats')) return {by_level: {}};
        if (!url.includes('&guard=')) return new Promise(resolve => { finishOld = resolve; });
        return {items: [{threat_type: 'new guard', blocked: true}], pages: 1};
    });
    const old = context.loadSecurityEvents();
    nodes['guard-filter'].value = 'consent_gate';
    await context.loadSecurityEvents();
    finishOld({items: [{threat_type: 'old guard', blocked: true}], pages: 1});
    await old;
    assert.match(nodes['events-body'].innerHTML, /new guard/);
    assert.doesNotMatch(nodes['events-body'].innerHTML, /old guard/);
});

test('event failures and empty filters are explicit and escape event fields', async () => {
    const empty = setup(() => ({items: [], pages: 0}));
    await empty.context.loadSecurityEvents();
    assert.match(empty.nodes['events-body'].innerHTML, /No matching event rows/);
    empty.context.renderEvents([{threat_level: '"><img>', threat_type: '<script>', blocked: false}]);
    assert.doesNotMatch(empty.nodes['events-body'].innerHTML, /<script>|<img>/);
    assert.match(empty.nodes['events-body'].innerHTML, /UNKNOWN/);
    const failed = setup(() => { throw Error('<img>'); });
    await failed.context.loadSecurityEvents();
    assert.match(failed.nodes['events-body'].innerHTML, /Could not load/);
    assert.doesNotMatch(failed.nodes['events-body'].innerHTML, /<img>/);
    failed.nodes['search-input'].value = 'query';
    failed.context.filterEvents();
    assert.match(failed.nodes['events-body'].innerHTML, /Could not load/);
});

test('filter changes cannot replace a pending request with an empty result', async () => {
    let finish;
    const {context, nodes} = setup(() => new Promise(resolve => { finish = resolve; }));
    const pending = context.loadSecurityEvents();
    nodes['search-input'].value = 'query';
    context.filterEvents();
    assert.match(nodes['events-body'].innerHTML, /Loading/);
    finish({items: [], pages: 0});
    await pending;
    assert.match(nodes['events-body'].innerHTML, /No matching event rows/);
});

test('page provides theme-specific labeled colors, keyboard focus and mobile table access', () => {
    assert.match(page, /\[data-theme="light"\] \.security-page/);
    assert.match(page, /:focus-visible/);
    assert.match(page, /@media \(max-width: 600px\)/);
    assert.match(page, /role="region" aria-label="Guards" tabindex="0"/);
    assert.match(page, /threat-badge MODERATE|threat-badge\.MODERATE/);
    assert.match(page, /blockedText.*Blocked.*Allowed.*Unknown/);
});

test('severity badge text has at least 4.5:1 contrast in both themes', () => {
    function rgb(hex) { return hex.match(/[0-9a-f]{2}/gi).map(s => parseInt(s, 16)); }
    function luminance(channels) {
        const c = channels.map(v => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
    }
    const dark = page.match(/\.security-page \{([\s\S]*?)\}/)[1];
    const light = page.match(/\[data-theme="light"\] \.security-page \{([\s\S]*?)\}/)[1];
    const get = (block, name) => rgb(block.match(new RegExp(`--security-${name}: (#[0-9a-f]{6})`))[1]);
    for (const [theme, background] of [[dark, '#14141c'], [light, '#f1f3f7']]) {
        for (const [name, tint] of [['red', [239, 68, 68]], ['orange', [249, 115, 22]], ['amber', [234, 179, 8]], ['green', [34, 197, 94]]]) {
            const bg = rgb(background).map((v, i) => v * 0.85 + tint[i] * 0.15);
            const [a, b] = [luminance(get(theme, name)), luminance(bg)].sort((x, y) => y - x);
            assert.ok((a + 0.05) / (b + 0.05) >= 4.5, `${name} contrast`);
        }
    }
});
