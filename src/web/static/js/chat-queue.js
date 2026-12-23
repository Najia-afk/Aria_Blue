// Messages written in the chat that the server has not taken yet (engine_chat.html). A message leaves
// this list only when the server has it or its writer removes it. Each carries an id the server
// stores with it, so a message whose fate is unknown is looked up before it is sent again, and one
// sent twice is still answered once.
const AriaChatQueue = (() => {
    const KEY = 'aria_chat_queue:';
    const BUSY_WAITS = [3000, 5000, 10000, 20000, 30000];
    const CHECK_WAIT = 5000;
    const STATES = new Set(['queued', 'sending', 'checking', 'failed']);

    function newId() {
        const bytes = crypto.getRandomValues(new Uint8Array(16));
        bytes[6] = (bytes[6] & 15) | 64;
        bytes[8] = (bytes[8] & 63) | 128;
        const hex = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
        return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
    }

    /**
     * The messages of each session, in the order they were written. `storage` (sessionStorage) keeps
     * those of the sessions named with keep(sid, true) over a reload; all others live in memory only.
     */
    function createStore({ storage, makeId = newId }) {
        const lists = new Map();
        const kept = new Set();
        const editing = new Set();
        let order = 0;

        function read(sid) {
            if (!sid) return [];
            try {
                const saved = JSON.parse(storage.getItem(KEY + sid) || 'null');
                if (!Array.isArray(saved)) return [];
                kept.add(sid);
                return saved.filter(m => m && typeof m.id === 'string' && typeof m.text === 'string' && STATES.has(m.state))
                    // It was on its way when the page went: the server may have it.
                    .map(m => ({ ...m, state: m.state === 'sending' ? 'checking' : m.state }));
            } catch (_) {
                return [];
            }
        }

        function list(sid) {
            if (!lists.has(sid)) {
                const messages = read(sid);
                messages.forEach(m => { order = Math.max(order, m.order || 0, m.failedAt || 0); });
                lists.set(sid, messages);
            }
            return lists.get(sid);
        }

        function save(sid) {
            if (!sid || !kept.has(sid)) return;
            try {
                const messages = list(sid);
                if (messages.length) storage.setItem(KEY + sid, JSON.stringify(messages));
                else storage.removeItem(KEY + sid);
            } catch (_) { /* storage unavailable or full: the messages stay in memory */ }
        }

        const find = (sid, id) => list(sid).find(m => m.id === id);

        function set(sid, id, changes) {
            const message = find(sid, id);
            if (!message) return undefined;
            Object.assign(message, changes);
            if (changes.state === 'failed') message.failedAt = ++order;
            if (changes.state && changes.state !== 'failed') message.reason = '';
            save(sid);
            return message;
        }

        return {
            list, find, set,
            add(sid, text, model) {
                const message = { id: makeId(), text, model: model || '', state: 'queued', reason: '', order: ++order };
                list(sid).push(message);
                save(sid);
                return message;
            },
            remove(sid, id) {
                lists.set(sid, list(sid).filter(m => m.id !== id));
                editing.delete(id);
                save(sid);
            },
            edit(sid, id, text) {
                editing.delete(id);
                const message = find(sid, id);
                // Another text is another message: it gets its own id.
                if (message && text !== message.text) set(sid, id, { id: makeId(), text });
                return message;
            },
            holdForEdit(id, on) { if (on) editing.add(id); else editing.delete(id); },
            /** The message to send next. One that failed holds back what was already waiting behind it, not what is written later. */
            next(sid) {
                const messages = list(sid);
                const message = messages.find(m => m.state === 'queued');
                if (!message || editing.has(message.id) || this.isBehindFailure(sid, message)) return null;
                return message;
            },
            isBehindFailure(sid, message) {
                const messages = list(sid);
                return messages.slice(0, messages.indexOf(message)).some(m => m.state === 'failed' && message.order < m.failedAt);
            },
            keep(sid, yes) {
                if (!sid) return;
                list(sid);
                if (yes) {
                    kept.add(sid);
                    save(sid);
                } else {
                    kept.delete(sid);
                    try { storage.removeItem(KEY + sid); } catch (_) { /* storage unavailable */ }
                }
            },
            /** The messages written before the session existed belong to the session made for them. */
            move(from, to) {
                lists.set(to, [...list(to), ...list(from)]);
                lists.set(from, []);
                save(to);
            },
            drop(sid) {
                lists.set(sid, []);
                kept.delete(sid);
                try { storage.removeItem(KEY + sid); } catch (_) { /* storage unavailable */ }
            },
        };
    }

    /**
     * Sends the messages of the open session, one at a time. `page` says what the chat page knows:
     * session(), free() (no turn runs, the chat can be written to), online() and connect() (the socket),
     * transmit(message), stored(sid, message) → whether the transcript holds it, and is told
     * sent(message), back(message), taken(message, found), busy() and changed().
     */
    function createSender({ store, page, setTimer, clearTimer }) {
        let flight = null;      // {sid, id}: handed to the socket, not yet acknowledged
        let checking = false;
        let timer = null;
        let refusals = 0;

        function wait(ms) {
            if (timer !== null) clearTimer(timer);
            timer = setTimer(() => { timer = null; pump(); }, ms);
        }

        function stopWaiting() {
            if (timer !== null) clearTimer(timer);
            timer = null;
        }

        async function check(sid, message) {
            checking = true;
            let found = null;
            try {
                found = await page.stored(sid, message);
            } catch (error) {
                if (error && error.gone) store.set(sid, message.id, { state: 'failed', reason: error.message });
            }
            checking = false;
            if (found === true) {
                store.remove(sid, message.id);
                if (sid === page.session()) page.taken(message, true);
            } else if (found === false) {
                store.set(sid, message.id, { state: 'queued' });
            }
            page.changed();
            if (found === null && sid === page.session()) wait(CHECK_WAIT);
            else pump();
        }

        function pump() {
            const sid = page.session();
            if (!sid || flight || checking || timer !== null) return;
            const unsure = store.list(sid).find(m => m.state === 'checking');
            if (unsure) {
                check(sid, unsure);
                return;
            }
            const message = store.next(sid);
            if (!message || !page.free()) return;
            if (!page.online()) {
                page.connect();
                return;
            }
            flight = { sid, id: message.id };
            store.set(sid, message.id, { state: 'sending' });
            page.sent(message);
            try {
                page.transmit(message);
            } catch (_) {   // the socket never took it
                flight = null;
                store.set(sid, message.id, { state: 'queued' });
                page.back(message);
                wait(BUSY_WAITS[0]);
            }
            page.changed();
        }

        return {
            pump,
            inFlight: () => flight !== null,
            /** Refused as busy: the next try comes by itself. */
            waiting: () => timer !== null,
            /** The server has the message that was on its way. */
            accepted(found = false) {
                if (!flight) return false;
                const { sid, id } = flight;
                const message = store.find(sid, id);
                flight = null;
                refusals = 0;
                store.remove(sid, id);
                if (message) page.taken(message, found);
                page.changed();
                return true;
            },
            /** The server said it did not take the message: busy, or another reason. */
            refused({ busy, reason }) {
                if (!flight) return false;
                const { sid, id } = flight;
                flight = null;
                const message = store.set(sid, id, busy ? { state: 'queued' } : { state: 'failed', reason });
                if (message) page.back(message);
                if (busy) {
                    wait(BUSY_WAITS[Math.min(refusals++, BUSY_WAITS.length - 1)]);
                    page.busy();
                }
                page.changed();
                return true;
            },
            /** The connection went while a message was on its way: nobody said whether it arrived. */
            interrupted() {
                if (!flight) return;
                const { sid, id } = flight;
                flight = null;
                const message = store.set(sid, id, { state: 'checking' });
                if (message && sid === page.session()) page.back(message);
                page.changed();
            },
            /** A turn ended, or the owner asked again: no more waiting. */
            release() {
                stopWaiting();
                refusals = 0;
                pump();
            },
            /** Another session is opened. */
            leave() {
                this.interrupted();
                stopWaiting();
                refusals = 0;
            },
        };
    }

    // An API older than the page names a busy session in words only.
    const isBusy = error => error.code === 'session_busy'
        || /already (active|running)|unfinished outcome|still processing/i.test(error.message || '');

    return { createStore, createSender, isBusy };
})();

if (typeof module !== 'undefined') module.exports = AriaChatQueue;
