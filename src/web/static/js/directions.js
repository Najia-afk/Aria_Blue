// The Directions page: his lines and hers in a list each, withdrawn or deleted with one click.
const DirectionsPage = (() => {
    const day = value => new Date(value).toLocaleDateString(undefined, { dateStyle: 'medium' });
    const lastDay = value => day(`${value}T12:00:00`);
    const STATES = { active: 'sent to her sessions', withdrawn: 'withdrawn, not sent', ended: 'over, not sent' };

    function meta(line) {
        const chatsOnly = line.state === 'active' && line.sensitivity === 'personal';
        const parts = [day(line.noted_at), chatsOnly ? 'read in your chats only' : STATES[line.state] || line.state];
        if (line.kind === 'direction') parts.push(line.written_by === 'operator' ? 'added on this page' : `noted by ${line.written_by}`);
        else parts.push(`written by ${line.written_by}`);
        if (line.ends_on) parts.push(`holds until ${lastDay(line.ends_on)}`);
        if (line.from_session) parts.push(`session ${line.from_session.slice(0, 8)}`);
        return parts.join(' · ');
    }

    function item(line) {
        const withdraw = line.state === 'active' ? '<button class="btn btn-secondary btn-sm" data-do="withdraw">Withdraw</button> ' : '';
        return `<li class="direction" data-id="${escapeHtml(line.id)}" data-state="${escapeHtml(line.state)}">
            <span class="direction-words"><span class="direction-text">${escapeHtml(line.text)}</span>
                <span class="direction-meta">${escapeHtml(meta(line))}</span></span>
            <span>${withdraw}<button class="btn btn-danger btn-sm" data-do="delete">Delete</button></span></li>`;
    }

    const list = (lines, none) => lines.length ? lines.map(item).join('') : `<li class="direction">${escapeHtml(none)}</li>`;

    function say(words, failed = false) {
        const place = document.getElementById('directions-message');
        place.textContent = words;
        place.classList.toggle('failed', failed);
    }

    async function ask(path, options) {
        const answer = await fetch(`${API_BASE_URL}/directions${path}`, options);
        const body = await answer.json().catch(() => ({}));
        if (answer.ok) return body;
        throw new Error(typeof body.detail === 'string' ? body.detail : `The API answered ${answer.status}.`);
    }

    async function load() {
        try {
            const all = await ask('?include_inactive=true');
            document.getElementById('directions-his').innerHTML = list(all.directions, 'No direction yet.');
            document.getElementById('directions-own').innerHTML = list(all.own, 'She carries no line of her own.');
            document.getElementById('directions-count').textContent =
                `${all.active} of ${all.limits.max_active} lines in use, at most ${all.limits.max_own} of them hers. ` +
                `A line that is no longer sent leaves the list after about ${all.limits.inactive_days} days.`;
        } catch (error) {
            document.getElementById('directions-count').textContent = 'The list could not be read.';
            say(error.message, true);
        }
    }

    async function change(path, options, done) {
        try {
            await ask(path, options);
            say(done);
            await load();
            return true;
        } catch (error) {
            say(error.message, true);
            return false;
        }
    }

    async function add(event) {
        event.preventDefault();
        const text = document.getElementById('direction-text');
        const ends = document.getElementById('direction-ends');
        const stored = await change('', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ kind: 'direction', text: text.value, ends_on: ends.value || null }),
        }, 'Added. Her sessions read it from their next turn.');
        if (stored) text.value = ends.value = '';
    }

    function clicked(event) {
        const button = event.target.closest('[data-do]');
        const id = button && button.closest('[data-id]').dataset.id;
        if (!id) return undefined;
        button.disabled = true;
        const done = button.dataset.do === 'delete'
            ? change(`/${encodeURIComponent(id)}`, { method: 'DELETE' }, 'Deleted for good.')
            : change(`/${encodeURIComponent(id)}/withdraw`, { method: 'POST' }, 'Withdrawn. No session reads it from its next turn.');
        return done.finally(() => { button.disabled = false; });
    }

    function start() {
        document.getElementById('direction-form').addEventListener('submit', add);
        for (const id of ['directions-his', 'directions-own']) document.getElementById(id).addEventListener('click', clicked);
        return load();
    }

    return { start, load, add, clicked };
})();

if (typeof module !== 'undefined') module.exports = DirectionsPage;
else DirectionsPage.start();
