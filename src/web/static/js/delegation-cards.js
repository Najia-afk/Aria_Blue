// The cards of the work a chat handed to other agents (engine_chat.html); fed by delegation-poll.js.
const AriaDelegationCards = (() => {
    const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
    const LABELS = {
        queued: 'Queued',
        claimed: 'In progress',
        withdrawn: 'Withdrawn',
        abandoned: 'Abandoned — work may still be running.',
        unknown: 'Status unknown — work may still be running.',
        unavailable: 'Result unavailable — lineage not established; work may still be running.',
        done: 'Completed',
        cut: 'Cut short',
        failed: 'Failed',
        blocked: 'Blocked',
        no_answer: 'Stopped before it had an answer',
    };
    const FINAL = new Set(['done', 'cut', 'failed', 'blocked']);

    function hasIdentity(parent, card) {
        const identity = card.identity;
        if (!identity || typeof identity !== 'object') return false;
        const fields = ['parent_session_id', 'entry_id', 'claim_generation', 'turn_id',
            'child_session_id', 'answer_message_id'];
        return fields.every(key => typeof identity[key] === 'string' && UUID.test(identity[key]))
            && identity.parent_session_id === parent && identity.entry_id === card.entry_id
            && identity.child_session_id !== parent;
    }

    const line = (className, text) => {
        const node = document.createElement('p');
        node.className = className;
        node.textContent = text;
        return node;
    };

    /** The task, what was done so far, and what was handed on below it. */
    function aboutNodes(card, about) {
        const nodes = [];
        if (about.task) nodes.push(line('delegation-card-task', about.task));
        const running = about.state === 'running';
        if (Number.isInteger(about.round)) {
            nodes.push(line('delegation-card-round', `Round ${about.round}${about.rounds ? ` of at most ${about.rounds}` : ''}`));
        }
        if (about.question) nodes.push(line('delegation-card-question', `Asks: ${about.question}`));
        if (running && Number.isInteger(about.steps)) {
            const tools = Array.isArray(about.tools) && about.tools.length ? `, last ${about.tools[about.tools.length - 1]}` : '';
            nodes.push(line('delegation-card-steps', `${about.steps} ${about.steps === 1 ? 'step' : 'steps'} so far${tools}`));
        }
        if (about.last_note && (running || about.round) && !about.question) nodes.push(line('delegation-card-note', about.last_note));
        if (about.reason) nodes.push(line('delegation-card-reason', about.reason));
        for (const part of Array.isArray(about.below) ? about.below : []) {
            nodes.push(line('delegation-card-below', `↳ ${part.agent || 'agent'}: ${part.task || ''} — ${part.state}`));
        }
        if (about.stopping) {
            nodes.push(line('delegation-card-stopping', 'Stopping: it ends before its next step.'));
        } else if (card.onStop && ['queued', 'running', 'asks'].includes(about.state)) {
            const stop = document.createElement('button');
            stop.type = 'button';
            stop.className = 'page-btn delegation-card-stop';
            stop.textContent = 'Stop';
            stop.title = 'Stop this work and what was handed on below it';
            stop.onclick = () => {
                stop.disabled = true;
                card.onStop(card.entry_id);
            };
            nodes.push(stop);
        }
        return nodes;
    }

    function render(parent, card) {
        if (typeof parent !== 'string' || !UUID.test(parent) || !card
            || typeof card.entry_id !== 'string' || !UUID.test(card.entry_id)
            || typeof card.agent_id !== 'string' || !card.agent_id.trim() || card.agent_id.length > 100
            || !Object.hasOwn(LABELS, card.state)) return null;
        const article = document.createElement('article');
        article.className = 'delegation-card';
        const heading = document.createElement('h4');
        heading.textContent = 'Delegated work';
        const status = document.createElement('p');
        const final = FINAL.has(card.state);
        const showResult = final && hasIdentity(parent, card) && typeof card.content === 'string';
        status.className = 'delegation-card-state';
        status.textContent = final && !showResult ? 'Result unavailable — lineage not established.'
            : card.about?.state === 'asks' ? 'Waits for an answer to its question'
            : LABELS[card.no_answer === true ? 'no_answer' : card.state];
        article.append(heading, status);
        const about = card.about;
        if (about) article.append(...aboutNodes(card, about));
        if (card.terminal_time_known === false) {
            const note = document.createElement('p');
            note.textContent = 'Terminal time unknown.';
            article.append(note);
        }
        if (showResult && about?.state !== 'asks') {
            const content = document.createElement('p');
            content.className = 'delegation-card-content';
            content.style.whiteSpace = 'pre-wrap';
            content.textContent = card.content;
            article.append(content);
            if (card.content_truncated === true) {
                const note = document.createElement('p');
                note.textContent = 'Result truncated.';
                article.append(note);
            }
        }
        if (about && final) {
            const actions = document.createElement('p');
            actions.className = 'delegation-card-actions';
            const child = card.identity && card.identity.child_session_id;
            if (typeof child === 'string' && UUID.test(child)) {
                const link = document.createElement('a');
                link.href = `/chat/${encodeURIComponent(child)}`;
                link.textContent = 'Open the sub-session';
                actions.append(link);
            }
            if (card.onAskAgain && about.task && (card.no_answer === true || card.state !== 'done')) {
                const again = document.createElement('button');
                again.type = 'button';
                again.className = 'page-btn delegation-card-again';
                again.textContent = 'Ask again';
                again.title = 'Write the request into the message field; you send it';
                again.onclick = () => card.onAskAgain(card.agent_id, about.task);
                actions.append(again);
            }
            article.append(actions);
        }
        return article;
    }

    function requestGuard() {
        let sequence = 0;
        let session = '';
        return {
            begin(parent) {
                if (typeof parent !== 'string' || !UUID.test(parent)) {
                    session = '';
                    sequence++;
                    return null;
                }
                session = parent;
                return { session, sequence: ++sequence };
            },
            current(request) {
                return !!request && request.session === session && request.sequence === sequence;
            },
            invalidate() {
                session = '';
                sequence++;
            },
        };
    }

    function cardFromEntry(parent, entry) {
        if (!entry || typeof entry.entry_id !== 'string' || !UUID.test(entry.entry_id)
            || typeof entry.agent_id !== 'string' || !entry.agent_id.trim() || entry.agent_id.length > 100) return null;
        if (entry.state !== 'closed') {
            return Object.hasOwn(LABELS, entry.state) && !FINAL.has(entry.state)
                ? { entry_id: entry.entry_id, agent_id: entry.agent_id, state: entry.state,
                    ...(entry.state === 'withdrawn' ? {terminal_time_known: entry.terminal_time_known === true} : {}) }
                : null;
        }
        const terminal_time_known = entry.terminal_time_known === true;
        const unavailable = { entry_id: entry.entry_id, agent_id: entry.agent_id, state: 'unavailable', terminal_time_known };
        const completion = entry.completion;
        if (!completion || !FINAL.has(completion.outcome) || entry.adopted !== true
            || completion.session_id !== entry.child_session_id || completion.turn_id !== entry.reserved_turn_id
            || !completion.answer || typeof completion.answer.content !== 'string'
            || typeof completion.answer.content_truncated !== 'boolean') return unavailable;
        const card = {
            entry_id: entry.entry_id,
            agent_id: entry.agent_id,
            state: completion.outcome,
            terminal_time_known,
            no_answer: completion.no_answer === true,
            content: completion.answer.content,
            content_truncated: completion.answer.content_truncated,
            identity: {
                parent_session_id: parent, entry_id: entry.entry_id, claim_generation: entry.claim_generation,
                turn_id: entry.reserved_turn_id, child_session_id: entry.child_session_id,
                answer_message_id: completion.assistant_message_id,
            },
        };
        return hasIdentity(parent, card) ? card : unavailable;
    }

    function snapshotView(host, { onStop = null, onAskAgain = null, onDrawn = null } = {}) {
        const guard = requestGuard();
        let shown = '';
        function clear() {
            shown = '';
            host.replaceChildren();
            host.hidden = true;
            if (onDrawn) onDrawn([]);
        }
        function fail(request) {
            if (!guard.current(request)) return false;
            const notice = document.createElement('p');
            notice.textContent = 'Delegated work unavailable.';
            shown = '';
            host.replaceChildren(notice);
            host.hidden = false;
            return true;
        }
        return {
            begin(parent) {
                // The cards of the same chat stay until the answer is there: a poll does not move the page.
                if (parent !== shown) clear();
                return guard.begin(parent);
            },
            fail,
            apply(request, snapshot) {
                if (!guard.current(request)) return false;
                if (!snapshot || snapshot.parent_session_id !== request.session
                    || typeof snapshot.scope_available !== 'boolean' || typeof snapshot.complete !== 'boolean'
                    || !Array.isArray(snapshot.entries)
                    || (!snapshot.scope_available && snapshot.entries.length)) return fail(request);
                if (!snapshot.scope_available) {
                    guard.invalidate();
                    clear();
                    return true;
                }
                const seen = new Set();
                const groups = new Map();
                const nodes = [];
                if (!snapshot.complete) {
                    const notice = document.createElement('p');
                    notice.textContent = 'Partial snapshot — more work may exist.';
                    nodes.push(notice);
                }
                for (const entry of snapshot.entries) {
                    const card = cardFromEntry(request.session, entry);
                    if (!card || seen.has(card.entry_id)) return fail(request);
                    seen.add(card.entry_id);
                    if (!groups.has(card.agent_id)) {
                        const group = document.createElement('section');
                        group.className = 'delegation-agent';
                        const heading = document.createElement('h3');
                        heading.textContent = card.agent_id;
                        group.append(heading);
                        groups.set(card.agent_id, group);
                    }
                    const about = snapshot.details && snapshot.details[card.entry_id];
                    groups.get(card.agent_id).append(render(request.session, about ? { ...card, about, onStop, onAskAgain } : card));
                }
                nodes.push(...groups.values());
                const scrolled = host.scrollTop;
                host.replaceChildren(...nodes);
                host.scrollTop = scrolled;
                host.hidden = nodes.length === 0;
                shown = request.session;
                if (onDrawn) onDrawn(snapshot.entries);
                return true;
            },
            invalidate() {
                guard.invalidate();
                clear();
            },
        };
    }

    /** One line for the work that stands out of view: "2 at work, 1 done · creator, analyst". */
    function summary(entries) {
        const open = entries.filter(entry => ['queued', 'claimed'].includes(entry.state)).length;
        const over = entries.length - open;
        const agents = [...new Set(entries.map(entry => entry.agent_id))].join(', ');
        return `Delegated work: ${[open ? `${open} at work` : '', over ? `${over} ended` : ''].filter(Boolean).join(', ')} · ${agents}`;
    }

    const STATES = { running: 'In progress', queued: 'Queued', done: 'Completed', cut: 'Cut short', failed: 'Not done', blocked: 'Blocked',
        asks: 'Waits for an answer to its question', stopped: 'Stopped', not_started: 'Not started', unknown: 'Status unknown' };

    /** The same facts on the page of a ticket. */
    function workOf(about, { onStop = null } = {}) {
        const article = document.createElement('article');
        article.className = 'delegation-card';
        const heading = document.createElement('h3');
        heading.textContent = `${about.agent || 'agent'} — ${STATES[about.state] || about.state}`;
        article.append(heading, ...aboutNodes({ entry_id: about.entry, onStop }, about));
        return article;
    }

    /** The owner stops a piece of work: the one thing a card sends. Work that ended meanwhile is no error. */
    async function stop(entry) {
        const answer = await fetch(`/api/engine/chat/delegations/${encodeURIComponent(entry)}/stop`, { method: 'POST' }).catch(() => null);
        if (!answer?.ok && answer?.status !== 409) showToast('Not stopped. Try again.', 'error');
    }

    return { render, requestGuard, snapshotView, summary, workOf, stop };
})();

if (typeof module !== 'undefined') module.exports = AriaDelegationCards;
