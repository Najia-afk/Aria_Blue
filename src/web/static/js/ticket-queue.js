/**
 * What runs by itself, on /tickets: the executor's queue and the agent's own schedule. Read-only.
 * Loaded after tickets.js. The words of the states and of the cadences come with the two answers
 * (GET /tickets/queue, GET /tickets/schedules). Nothing here writes markup.
 */

const TICKET_QUEUE_RESULTS = 5;
const TICKET_RESULT_CHARS = 200;

const cutText = (text, most) => text.length > most ? `${text.slice(0, most).trimEnd()}…` : text;

// The entries to show: at work, then waiting (the next one first), then the newest that ended.
function queueShown(entries, states) {
    const open = entries.filter(entry => (states[entry.state] || {}).open);
    const atWork = open.filter(entry => entry.lease_expires_at);
    const waiting = open.filter(entry => !entry.lease_expires_at).reverse();
    const ended = entries.filter(entry => !open.includes(entry))
        .sort((a, b) => String(b.ended_at || '').localeCompare(String(a.ended_at || '')));
    return [...atWork, ...waiting, ...ended.slice(0, TICKET_QUEUE_RESULTS)];
}

// What came of an entry: how the run ended and the answer, or why it did not start.
function queueResult(catalog, entry) {
    const told = (entry.result && entry.result.details) || {};
    const outcome = told.outcome ? catalogLabel(catalog, 'run_outcomes', told.outcome) : '';
    const said = told.answer || told.error || entry.reason || '';
    return cutText([outcome, said].filter(Boolean).join(': '), TICKET_RESULT_CHARS) || TICKET_NOT_SET;
}

function queueCells(catalog, states, entry) {
    return [(states[entry.state] || {}).label || ticketField(entry, 'state'),
            entry.title == null ? null : ticketLink(entry.ticket_id || entry.ticket, entry.title),
            ticketField(entry, 'agent_id'),
            formatDateTime(entry.ended_at || (entry.lease_expires_at && entry.claimed_at) || entry.created_at),
            queueResult(catalog, entry)];
}

// "Once a week, on `weekday` at `at` UTC" with the day and the time of this schedule.
function scheduleCadence(cadences, row) {
    if (!row.every) return 'once';
    const label = (cadences[row.every] || {}).label || row.every;
    return label.replace(/`(\w+)`/g, (_, name) => row[name] == null ? name : String(row[name]));
}

function scheduleCells(cadences, row) {
    return [ticketField(row, 'next_due_at', formatDateTime),
            row.title == null ? null : ticketLink(row.ticket_id || row.ticket, row.title),
            scheduleCadence(cadences, row), ticketField(row, 'agent_id'),
            `${formatFigure(row.fired || 0)} started, ${formatFigure(row.skipped || 0)} skipped`];
}

// A table when there are rows; one sentence when there are none or the answer did not come.
function showQueueTable(name, rows, cells, none) {
    document.getElementById(`${name}-table`).hidden = !(rows && rows.length);
    const note = document.getElementById(`${name}-none`);
    note.hidden = Boolean(rows && rows.length);
    note.textContent = rows ? none : 'Not available.';
    showRows(`${name}-rows`, rows, cells, none);
}

async function showTicketQueue(catalog) {
    const [queue, schedule] = await Promise.all([readApi('/tickets/queue'), readApi('/tickets/schedules')]);
    const states = (queue && queue.states) || {}, cadences = (schedule && schedule.cadences) || {};
    showQueueTable('tickets-queue', queue && Array.isArray(queue.entries) ? queueShown(queue.entries, states) : null,
        entry => queueCells(catalog, states, entry), 'Nothing waits, and no result is recorded.');
    showQueueTable('tickets-schedules', schedule && Array.isArray(schedule.schedules) ? schedule.schedules : null,
        row => scheduleCells(cadences, row), 'No ticket is scheduled.');
}
