// What a running turn shows (engine_chat.html): how long it has been working, which agent holds a
// piece of its work and in which sub-session. Built from nodes: no answer of the API becomes markup.
const AriaTurnActivity = (() => {
    const HAND_OVER = /(?:^|__|\.)(spawn_focused_agent|send_to_agent|start_background_delegation)$/;
    const TITLE_CHARS = 80;   // of the task, as agent_manager titles the sub-session
    const clean = text => String(text == null ? '' : text).replace(/\s+/g, ' ').trim();

    /** 42s, 2m 07s, 1h 05m */
    function elapsed(seconds) {
        const whole = Math.max(0, Math.floor(Number(seconds) || 0));
        const two = n => String(n).padStart(2, '0');
        if (whole < 60) return `${whole}s`;
        if (whole < 3600) return `${Math.floor(whole / 60)}m ${two(whole % 60)}s`;
        return `${Math.floor(whole / 3600)}h ${two(Math.floor(whole / 60) % 60)}m`;
    }

    function parsed(value) {
        if (value && typeof value === 'object') return value;
        try {
            const read = JSON.parse(value);
            return read && typeof read === 'object' ? read : {};
        } catch (_) {
            return {};
        }
    }

    /** Whether the stored answer of a call says that it failed. */
    function saysFailed(result) {
        const answer = parsed(result);
        return answer.success === false || (typeof answer.error === 'string' && answer.error !== '');
    }

    const isHandOver = name => HAND_OVER.test(name || '');

    function titleOf(kind, args) {
        if (kind === 'send_to_agent') return clean(args.message).slice(0, TITLE_CHARS);
        const focus = clean(args.focus);
        const task = clean(Array.from(String(args.task || '')).slice(0, TITLE_CHARS).join(''));
        return kind === 'spawn_focused_agent' ? clean(`Agent: ${focus} — ${task}`) : task;
    }

    /**
     * The calls that hand work to another agent, each with its sub-session. `calls`: {name, arguments,
     * result, failed, running, seconds} in the order they were made. `children`: the sub-sessions as
     * GET /engine/sessions/children answers. `entries`: the background work by its id.
     */
    function handOvers(calls, children = [], entries = new Map()) {
        const byId = new Map(children.map(child => [child.session_id, child]));
        const claimed = new Set();
        const found = calls.map(call => {
            if (!isHandOver(call.name)) return null;
            const kind = HAND_OVER.exec(call.name)[1];
            const args = parsed(call.arguments);
            const answer = parsed(call.result);
            const data = answer.data && typeof answer.data === 'object' ? answer.data : answer;
            const entry = kind === 'start_background_delegation' ? entries.get(data.entry) : undefined;
            const id = data.session_id || entry?.child_session_id || args.session_id || '';
            if (id && kind !== 'send_to_agent') claimed.add(id);
            return { call, kind, args, data, entry, id, title: titleOf(kind, args) };
        });
        // A call that still runs names no session yet: its sub-session carries the title of the task.
        for (const item of [...found].reverse()) {
            if (!item || item.id || item.kind !== 'spawn_focused_agent') continue;
            const child = [...children].reverse().find(c => !claimed.has(c.session_id) && clean(c.title) === item.title);
            if (child) {
                item.id = child.session_id;
                claimed.add(item.id);
            }
        }
        const last = new Map(found.filter(Boolean).map(item => [item.id, item]));
        return found.map(item => {
            if (!item) return null;
            const child = byId.get(item.id);
            // Of two calls to one sub-session the later one is at work.
            const working = child?.turn_running === true && last.get(item.id) === item;
            return {
                agent: child?.agent_id || item.data.agent_id || item.entry?.agent_id || clean(item.args.agent)
                    || clean(item.args.focus) || 'agent',
                title: child?.title || item.title || 'Sub-session',
                sessionId: item.id,
                state: stateOf(item, working),
                seconds: working && Number.isFinite(child.turn_seconds) ? child.turn_seconds : item.call.seconds,
            };
        });
    }

    function stateOf({ call, kind, data, entry }, working) {
        if (working) return 'running';
        if (call.result == null) return call.running ? 'running' : 'no result';
        if (call.failed || saysFailed(call.result) || ['failed', 'blocked'].includes(data.status)) return 'failed';
        if (kind !== 'start_background_delegation') return data.status === 'cut' ? 'cut short' : 'done';
        if (!entry) return 'handed over';
        if (entry.state === 'closed') {
            if (entry.completion?.no_answer === true) return 'no answer';
            return { done: 'done', cut: 'cut short', failed: 'failed', blocked: 'failed' }[entry.completion?.outcome] || 'result unavailable';
        }
        return entry.state === 'claimed' ? 'running' : entry.state;
    }

    const now = () => Date.now();

    /** A time that counts up by itself while something runs (see tick); not read out every second. */
    function clock(node, seconds, running) {
        if (running && Number.isFinite(seconds)) {
            const since = now() - seconds * 1000;
            // Two answers a moment apart differ by a rounding: the clock does not jump back for it.
            if (!node.dataset.since || Math.abs(Number(node.dataset.since) - since) > 2000) node.dataset.since = String(since);
            node.textContent = elapsed((now() - Number(node.dataset.since)) / 1000);
        } else {
            delete node.dataset.since;
            node.textContent = Number.isFinite(seconds) ? elapsed(seconds) : '';
        }
    }

    function tick(root) {
        root.querySelectorAll('[data-since]').forEach(node => {
            const text = elapsed((now() - Number(node.dataset.since)) / 1000);
            if (node.textContent !== text) node.textContent = text;
        });
    }

    // One clock for the page, and only while something on it runs.
    let ticking = null;

    function keepTime(root) {
        const needed = !!root.querySelector('[data-since]');
        if (needed && ticking === null) {
            ticking = setInterval(() => { if (!document.hidden) tick(root); }, 1000);
        } else if (!needed && ticking !== null) {
            clearInterval(ticking);
            ticking = null;
        }
    }

    function part(row, className, tag = 'span') {
        let node = row.querySelector(`.${className}`);
        if (!node) {
            node = document.createElement(tag);
            node.className = className;
            row.append(node);
        }
        return node;
    }

    function write(node, text) {
        if (node.textContent !== text) node.textContent = text;
    }

    /** The line of a tool card that says who works on it. Updated in place: a focused link stays focused. */
    function drawHandOver(card, info, open) {
        let row = card.querySelector(':scope > .handed-over');
        if (!row) {
            row = document.createElement('div');
            row.className = 'handed-over';
            card.querySelector('.tool-call-header').after(row);
        }
        row.dataset.state = info.state;
        write(part(row, 'agent-badge'), info.agent);
        const link = part(row, 'handed-over-title', 'a');
        write(link, info.title);
        if (info.sessionId) {
            link.href = `/chat/${encodeURIComponent(info.sessionId)}`;
            link.title = 'Open the sub-session';
            link.onclick = event => {
                event.stopPropagation();
                if (event.ctrlKey || event.metaKey || event.shiftKey) return;
                event.preventDefault();
                open(info.sessionId);
            };
        } else {
            link.removeAttribute('href');
            link.onclick = null;
        }
        write(part(row, 'handed-over-state'), info.state);
        const time = part(row, 'handed-over-time');
        time.setAttribute('aria-hidden', 'true');
        clock(time, info.seconds, info.state === 'running');
    }

    /** Every card under `root` that holds a call which handed work over. The calls are on the cards (card._call). */
    function drawHandOvers(root, children, entries, open) {
        const cards = Array.from(root.querySelectorAll('.tool-call-card')).filter(card => card._call);
        if (!cards.some(card => isHandOver(card._call.name))) return;
        const calls = cards.map(({ _call: call }) => ({
            ...call,
            seconds: call.startedAt && call.result == null ? (now() - call.startedAt) / 1000 : call.seconds,
        }));
        handOvers(calls, children, entries).forEach((info, i) => { if (info) drawHandOver(cards[i], info, open); });
    }

    // What a reader opened or scrolled in a message, for the message drawn in its place.
    const OPENED = '.tool-call-card, .thinking-toggle';
    const SCROLLED = '.tool-call-params, .tool-call-result, .thinking-content';

    function carryView(from, to) {
        const pairs = selector => {
            const next = to.querySelectorAll(selector);
            return Array.from(from.querySelectorAll(selector)).map((node, i) => [node, next[i]]).filter(pair => pair[1]);
        };
        pairs(OPENED).forEach(([a, b]) => {
            const open = a.classList.contains('expanded');
            b.classList.toggle('expanded', open);
        });
        pairs('details').forEach(([a, b]) => { b.open = a.open; });
        const scrolls = pairs(SCROLLED).map(([a, b]) => [b, a.scrollTop]).filter(pair => pair[1]);
        const focusable = 'a[href], button, [tabindex]';
        const focus = Array.from(from.querySelectorAll(focusable)).indexOf(document.activeElement);
        return () => {   // once `to` is in the page
            scrolls.forEach(([node, top]) => { node.scrollTop = top; });
            if (focus >= 0) to.querySelectorAll(focusable)[focus]?.focus({ preventScroll: true });
        };
    }

    /** "Aria is working · 2m 07s". Only the words are announced, the seconds are not. */
    function drawLine(node, { running, seconds, text = 'Aria is working' }) {
        const words = part(node, 'turn-line-text');
        const time = part(node, 'turn-line-time');
        time.setAttribute('aria-hidden', 'true');
        write(words, running ? text : '');
        clock(time, running ? seconds : NaN, running);
        node.classList.toggle('running', running);
    }

    return { elapsed, saysFailed, isHandOver, handOvers, drawHandOvers, carryView, drawLine, keepTime };
})();

if (typeof module !== 'undefined') module.exports = AriaTurnActivity;
