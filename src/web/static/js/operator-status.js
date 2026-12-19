/**
 * What the operator's status views read, and how an answer is reduced (S-183, S-184):
 * the home page and /operations/allowance/. Included by templates/_operator_status.html.
 *
 * Every figure these views show is a value of an API answer, put on the page with showApiValue
 * (utils.js): the words "not available" stand where an answer does not hold it. Nothing here
 * writes markup: rows are built from text nodes.
 */

// The statuses the scheduler gives a job whose last run failed or was not started
// (aria_engine/scheduler.py), and the ones it writes on the heartbeat rows of such a run.
const JOB_FAILED = 'failed';
const JOB_SKIPPED = 'skipped';
const RUN_STATUSES = ['error', 'skipped'];
// How many heartbeat rows a view asks for.
const RUN_ROWS = 20;
// The memory key under which the engine queues an action it holds for consent, and the status of
// an entry that still waits (aria_engine/tool_registry.py).
const CONSENT_QUEUE_KEY = 'pending_consent_actions';
const CONSENT_WAITING = 'pending_human_consent';

// The JSON a read route answers, or null when it does not answer (no connection, or not 2xx).
async function readApi(path) {
    try {
        const response = await fetch(`${window.ARIA_API_BASE_URL}${path}`);
        return response.ok ? await response.json() : null;
    } catch (_) {
        return null;
    }
}

// The jobs whose last run has one of `statuses`, from the answer of GET /engine/cron;
// null when the answer holds no list of jobs.
function jobsWithLastStatus(cron, ...statuses) {
    if (!cron || !Array.isArray(cron.jobs)) return null;
    return cron.jobs.filter(job => statuses.includes(job.last_status));
}

// The newest heartbeat rows of runs that failed or were not started.
function failedRunsPath() {
    return `/heartbeat?status=${RUN_STATUSES.join(',')}&limit=${RUN_ROWS}`;
}

// The rows of that answer, or null when it holds none. An API that does not know the filter yet
// answers rows of every status: only the ones asked for are kept.
function failedRuns(answer) {
    if (!answer || !Array.isArray(answer.heartbeats)) return null;
    return answer.heartbeats.filter(row => RUN_STATUSES.includes(row.status));
}

// The reason a heartbeat row carries: the scheduler's sentence (the API stores a text as
// {raw: text}), or the details as they are. null when the row has none.
function runReason(row) {
    const details = row.details;
    if (details == null || details === '') return null;
    if (typeof details !== 'object') return String(details);
    if (typeof details.raw === 'string') return details.raw;
    return Object.keys(details).length ? JSON.stringify(details) : null;
}

// When a block of the provider's quota ends, in the viewer's time. The words "not blocked" when
// the answer holds the key without a time; null when the answer does not hold the key.
function blockedUntilText(allowance) {
    if (!allowance || !('blocked_until' in allowance)) return null;
    return allowance.blocked_until ? formatDateTime(allowance.blocked_until) : 'not blocked';
}

// The entries that wait in the consent queue. None when the engine has never queued one (the
// key does not exist: 404); null when the queue could not be read.
async function readConsentQueue() {
    try {
        const response = await fetch(`${window.ARIA_API_BASE_URL}/memories/${CONSENT_QUEUE_KEY}`);
        if (response.status === 404) return [];
        if (!response.ok) return null;
        const value = (await response.json()).value;
        return Array.isArray(value) ? value.filter(entry => entry && entry.status === CONSENT_WAITING) : null;
    } catch (_) {
        return null;
    }
}

// Fill a table body with rows of text cells. `cells` gives the texts of one row; a text that is
// missing reads "not available". No row: the sentence `none`. Rows not known (null): "not available".
// A cell may be an element the page built from text nodes (a link, a labelled state) in place of a text.
function showRows(bodyId, rows, cells, none) {
    const body = document.getElementById(bodyId);
    if (!body) return;
    const columns = body.closest('table').querySelectorAll('thead th').length;
    const lines = rows == null ? [[null]] : rows.length ? rows.map(cells) : [[none]];
    body.replaceChildren(...lines.map(texts => {
        const row = document.createElement('tr');
        texts.forEach(text => {
            const cell = document.createElement('td');
            cell.append(text instanceof Node ? text : apiValueText(text));
            cell.classList.toggle('unavailable', text == null);
            if (texts.length === 1) cell.colSpan = columns;
            row.appendChild(cell);
        });
        return row;
    }));
}
