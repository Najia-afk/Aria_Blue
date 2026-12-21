// S-190: the "Sources" drawer of a chat answer: what recall put into the turn of that answer, read
// from the recall log (GET /recall-log). The log holds ids and similarities, never text: an item
// links to the item panel of /memory-search. Elements are built here and filled as text; nothing
// the API answers is parsed as markup.
const RecallSources = (() => {
    const LOG_ROWS = 500;   // the most rows the route answers in one call
    const NOT_AVAILABLE = 'not available';
    // kind of a row of the log → type of an item of /memory-search/item
    const ITEM_TYPES = { semantic: 'semantic_memory', archive: 'archived_conversation' };
    const KIND_LABELS = { semantic: 'Semantic memories', archive: 'Archived conversations' };
    const OUTCOME_LABELS = {
        sent: 'sent', nothing_found: 'nothing found', off_by_policy: 'off by policy',
        isolated_agent: 'not run for an isolated agent',
    };
    // The session whose answers this page shows, and the time up to which its rows are given to an answer.
    const shown = { session: null, until: null };

    const time = iso => (iso ? Date.parse(iso) : NaN);

    // The rows of one turn, oldest first: written after `after` (from it on when `fromIncluded`) and
    // not after `until`. A bound that is missing does not narrow.
    function turnRows(entries, after, until, fromIncluded) {
        const from = time(after), to = time(until);
        return entries
            .filter(row => {
                const at = time(row.created_at);
                if (isNaN(at)) return false;
                if (!isNaN(from) && (fromIncluded ? at < from : at <= from)) return false;
                return isNaN(to) || at <= to;
            })
            .sort((a, b) => time(a.created_at) - time(b.created_at));
    }

    const itemsOf = row => (Array.isArray(row.items) ? row.items : []);

    function itemCount(rows) {
        return rows.reduce((n, row) => n + itemsOf(row).length, 0);
    }

    function itemHref(kind, id) {
        return ITEM_TYPES[kind] ? `/memory-search?type=${ITEM_TYPES[kind]}&id=${encodeURIComponent(id)}` : null;
    }

    function node(tag, className, text) {
        const el = document.createElement(tag);
        if (className) el.className = className;
        if (text != null) el.textContent = String(text);
        return el;
    }

    function itemLink(kind, id) {
        const href = itemHref(kind, id);
        if (!href) return node('span', '', id);
        const link = node('a', '', id);
        link.href = href;
        link.target = '_blank';
        link.rel = 'noopener';
        link.title = 'Open this item in Memory Search';
        return link;
    }

    function itemLine(kind, item) {
        const line = node('li');
        const similarity = typeof item.similarity === 'number' ? item.similarity.toFixed(3) : NOT_AVAILABLE;
        line.append(itemLink(kind, item.id), ` · similarity ${similarity}`);
        if (item.replaces) line.append(' · replaces ', itemLink(kind, item.replaces));
        return line;
    }

    function rowBlock(row) {
        const block = node('div', 'msg-sources-row');
        const asked = row.query_from ? `, asked with the ${row.query_from}` : '';
        block.append(node('div', 'msg-sources-kind',
            `${KIND_LABELS[row.kind] || row.kind}: ${OUTCOME_LABELS[row.outcome] || row.outcome}${asked}`));
        const items = itemsOf(row).filter(item => item && item.id);
        if (items.length) {
            const list = node('ul');
            list.append(...items.map(item => itemLine(row.kind, item)));
            block.append(list);
        }
        return block;
    }

    // `rows` is null when the log could not be read, and empty when it holds no row of the turn.
    function drawer(rows, keptDays) {
        const box = node('details', 'msg-sources');
        const kept = Number.isFinite(keptDays) ? ` A row is kept ${keptDays} days.` : '';
        if (!rows) {
            box.append(node('summary', '', `Sources: ${NOT_AVAILABLE}`),
                node('p', 'msg-sources-note', 'The recall log could not be read.'));
        } else if (!rows.length) {
            box.append(node('summary', '', 'Sources: not logged'),
                node('p', 'msg-sources-note', `The recall log holds no row for this turn.${kept}`));
        } else {
            box.append(node('summary', '', `Sources (${itemCount(rows)})`), ...rows.map(rowBlock),
                node('p', 'msg-sources-note', `From the recall log: ids and similarities, no text.${kept}`));
        }
        return box;
    }

    function show(messageEl, rows, keptDays) {
        const body = messageEl && messageEl.querySelector('.message-body');
        if (!body) return;
        const old = body.querySelector('.msg-sources');
        const next = drawer(rows, keptDays);
        next.open = old?.open || false;
        if (old) old.replaceWith(next); else body.append(next);
    }

    async function read(sessionId) {
        try {
            const res = await fetch(`/api/recall-log?session_id=${encodeURIComponent(sessionId)}&limit=${LOG_ROWS}`);
            const log = res.ok ? await res.json() : null;
            return log && Array.isArray(log.entries) ? log : null;
        } catch (error) {
            return null;
        }
    }

    // The stored answers of a session, oldest first: `answers` is [{ el, at }], `at` the time the row
    // of the answer was stored. An answer takes the rows written after the answer before it.
    // `firstRowAt` is the time of the first row shown when older rows of the session are not shown.
    async function ofHistory(sessionId, answers, firstRowAt) {
        shown.session = sessionId;
        shown.until = null;
        const log = await read(sessionId);
        if (shown.session !== sessionId) return;
        let after = firstRowAt || null;
        let fromIncluded = true;
        answers.forEach(answer => {
            show(answer.el, log && turnRows(log.entries, after, answer.at, fromIncluded), log && log.kept_days);
            after = answer.at;
            fromIncluded = false;
        });
        shown.until = answers.length ? after : null;
    }

    // An answer that was just streamed: it takes the rows written since the last answer shown.
    async function ofAnswer(sessionId, messageEl) {
        if (shown.session !== sessionId) {
            shown.session = sessionId;
            shown.until = null;
        }
        const log = await read(sessionId);
        if (shown.session !== sessionId) return;
        const rows = log && turnRows(log.entries, shown.until, null, false);
        show(messageEl, rows, log && log.kept_days);
        if (rows && rows.length) shown.until = rows[rows.length - 1].created_at;
    }

    return { turnRows, itemCount, itemHref, drawer, ofHistory, ofAnswer };
})();

if (typeof module !== 'undefined') module.exports = RecallSources;
