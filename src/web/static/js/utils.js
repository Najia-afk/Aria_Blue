/**
 * Shared utility helpers for Aria web UI.
 * Included globally via base.html — no need to redefine in individual templates.
 */

// ── HTML Escaping ───────────────────────────────────────────────────────────

function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = String(text);
    return div.innerHTML.replace(/"/g, '&quot;').replace(/'/g, '&#039;');
}

// ── Select fields ───────────────────────────────────────────────────────────

/**
 * Show `value` in a select. A name with a route before it ("litellm/x") is the option "x", and the other
 * way round. A value the list does not hold is added and named as such: a field is never silently blank,
 * and saving the form never replaces what is stored.
 */
function setSelectValue(select, value, note = 'not in the list') {
    const wanted = String(value ?? '');
    const bare = text => text.split('/').slice(-1)[0];
    const options = [...select.options];
    const found = options.find(o => o.value === wanted) || (wanted && options.find(o => o.value && bare(o.value) === bare(wanted)));
    if (!found && wanted) select.add(new Option(`${wanted} (${note})`, wanted));
    select.value = found ? found.value : wanted;
}

/** A number from an input; `fallback` only when nothing usable was typed: 0 is a number. */
function numberOr(text, fallback) {
    const value = parseFloat(text);
    return Number.isFinite(value) ? value : fallback;
}

// ── Schedules of jobs ────────────────────────────────────────────────────────

/**
 * A job's schedule in words. Its fields are UTC unless it begins with "CRON_TZ=<zone> ", which is then named.
 * `words` holds what a page calls the schedules it knows.
 */
function scheduleText(schedule, words = {}) {
    const text = String(schedule || '').trim();
    const zoned = /^CRON_TZ=(\S+)\s+(.+)$/.exec(text);
    const fields = zoned ? zoned[2] : text;
    const zone = zoned ? `${zoned[1].replace(/_/g, ' ')} time` : 'UTC';
    if (words[fields]) return zoned ? `${words[fields]} (${zone})` : words[fields];
    const interval = /^(\d+)([smh])$/.exec(fields);
    if (interval) return `Every ${interval[1]} ${{s: 'sec', m: 'min', h: 'hr'}[interval[2]]}`;
    const daily = /^(?:0 )?(\d{1,2}) (\d{1,2}) \* \* \*$/.exec(fields);
    if (daily) return `Daily at ${daily[2].padStart(2, '0')}:${daily[1].padStart(2, '0')} (${zone})`;
    return zoned ? `${fields} (${zone})` : fields;
}

// ── Date / Time Formatting ──────────────────────────────────────────────────

function parseAriaDate(value) {
    if (!value) return null;
    if (value instanceof Date) return value;
    let raw = String(value).trim();
    if (!raw) return null;

    if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(raw)) {
        raw += 'Z';
    }

    const date = new Date(raw);
    if (Number.isNaN(date.getTime())) return null;
    return date;
}

function formatRelativeTime(date) {
    if (!(date instanceof Date)) date = parseAriaDate(date);
    if (!date) return '-';
    const now = new Date();
    const diff = now - date;

    if (diff < 0) {
        const absDiff = Math.abs(diff);
        const seconds = Math.floor(absDiff / 1000);
        const minutes = Math.floor(seconds / 60);
        const hours   = Math.floor(minutes / 60);
        const days    = Math.floor(hours / 24);

        if (seconds < 60) return 'in <1m';
        if (minutes < 60) return `in ${minutes}m`;
        if (hours < 24)   return `in ${hours}h ${minutes % 60}m`;
        if (days < 7)     return `in ${days}d ${hours % 24}h`;
        return date.toLocaleDateString();
    }

    const seconds = Math.floor(diff / 1000);
    const minutes = Math.floor(seconds / 60);
    const hours   = Math.floor(minutes / 60);
    const days    = Math.floor(hours / 24);

    if (seconds < 60) return 'Just now';
    if (minutes < 60) return `${minutes}m ago`;
    if (hours < 24)   return `${hours}h ago`;
    if (days < 7)     return `${days}d ago`;
    return date.toLocaleDateString();
}

function formatDate(isoString) {
    if (!isoString) return '-';
    const date = parseAriaDate(isoString);
    return date ? date.toLocaleString() : String(isoString);
}

function formatDateTime(isoString) {
    if (!isoString) return '-';
    const date = parseAriaDate(isoString);
    return date ? date.toLocaleString() : String(isoString);
}

function formatTime(ts) {
    if (!ts) return '';
    const date = parseAriaDate(ts);
    return date ? date.toLocaleString() : String(ts);
}

// A moment in the viewer's local time: the time alone when it is today, the date with it
// otherwise. '' when the value is no date; the raw value is never returned.
function formatTimeOfDay(value) {
    const date = parseAriaDate(value);
    if (!date || Number.isNaN(date.getTime())) return '';
    const time = date.toLocaleTimeString();
    return date.toDateString() === new Date().toDateString() ? time : `${date.toLocaleDateString()} ${time}`;
}

// ── Values of an API answer ─────────────────────────────────────────────────

// The text for a value of an API answer: formatted, or the words "not available" when the
// answer does not hold it. Never a stand-in figure.
function apiValueText(value, format = String) {
    return value == null || Number.isNaN(value) ? 'not available' : format(value);
}

// The same, put into the element `id`. The class lets a page set the words smaller than a figure.
function showApiValue(id, value, format) {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = apiValueText(value, format);
    el.classList.toggle('unavailable', value == null || Number.isNaN(value));
}

// ── 15-H: figures that read well, in the colour of what they say ─────────────
// One helper for every page. `kind`: 'count' (thousands separators), 'compact' (from a million on,
// the full number is the title), 'ms' (seconds from 1,000 ms on) or 'bytes' (MB, or GB from one on).
const FIGURE_LOCALE = 'en-US';
const FIGURE_UNITS = [[1e12, 'T'], [1e9, 'B'], [1e6, 'M']];
const BYTES_MB = 1024 * 1024;
const BYTES_GB = 1024 * BYTES_MB;

// { text, full, missing }: `full` is the whole number where `text` is a shorter form of it.
function figureParts(value, kind = 'count') {
    const number = typeof value === 'number' ? value : Number(value);
    if (value == null || value === '' || !Number.isFinite(number)) return { text: 'not available', full: '', missing: true };
    const whole = number.toLocaleString(FIGURE_LOCALE, { maximumFractionDigits: 1 });
    const short = (amount, unit) =>
        `${amount.toLocaleString(FIGURE_LOCALE, { minimumFractionDigits: 1, maximumFractionDigits: 1 })} ${unit}`;
    if (kind === 'compact') {
        const unit = FIGURE_UNITS.find(([size]) => Math.abs(number) >= size);
        return unit ? { text: short(number / unit[0], unit[1]), full: whole } : { text: whole, full: '' };
    }
    if (kind === 'ms') {
        return Math.abs(number) >= 1000 ? { text: short(number / 1000, 's'), full: `${whole} ms` } : { text: `${whole} ms`, full: '' };
    }
    if (kind === 'bytes') {
        const [size, unit] = number >= BYTES_GB ? [BYTES_GB, 'GB'] : [BYTES_MB, 'MB'];
        return { text: short(number / size, unit), full: `${whole} bytes` };
    }
    return { text: whole, full: '' };
}

function formatFigure(value, kind) {
    return figureParts(value, kind).text;
}

// The colour of a figure, by the classes of components.css: good, warn, bad, live, zero, or none.
const FIGURE_TONES = ['good', 'warn', 'bad', 'live', 'zero'];
function toneFigure(element, tone) {
    FIGURE_TONES.forEach(name => element.classList.toggle(`figure-${name}`, name === tone));
}

// A count that waits for the operator: the warning colour above zero, the muted one at zero.
function waitingTone(count) {
    return count > 0 ? 'warn' : 'zero';
}

// A figure of an API answer in the element `id`; `tone` is a name, or a function of the number.
function showFigure(id, value, kind, tone) {
    const el = document.getElementById(id);
    if (!el) return;
    const shown = figureParts(value, kind);
    el.textContent = shown.text;
    if (shown.full) el.title = shown.full;
    else el.removeAttribute('title');
    el.classList.toggle('unavailable', Boolean(shown.missing));
    toneFigure(el, shown.missing ? null : typeof tone === 'function' ? tone(Number(value)) : tone);
}

// ── Polling ─────────────────────────────────────────────────────────────────

// The one poller of the pages (S-192). `task` runs every `intervalMs` while the tab is shown.
// In a hidden tab it runs on every HIDDEN_POLL_EVERY-th turn only; when the tab is shown again,
// a task that missed a turn runs at once. Returns the handle stopPolling takes.
const HIDDEN_POLL_EVERY = 10;
const _polls = new Map();

function pollWhenVisible(task, intervalMs) {
    const poll = { task, missed: 0 };
    const handle = setInterval(() => {
        if (document.hidden && ++poll.missed < HIDDEN_POLL_EVERY) return;
        poll.missed = 0;
        task();
    }, intervalMs);
    _polls.set(handle, poll);
    return handle;
}

function stopPolling(handle) {
    clearInterval(handle);
    _polls.delete(handle);
}

document.addEventListener('visibilitychange', () => {
    if (document.hidden) return;
    _polls.forEach(poll => {
        if (!poll.missed) return;
        poll.missed = 0;
        setTimeout(poll.task, 0);
    });
});

window.escapeHtml = window.escapeHtml || escapeHtml;
window.showApiValue = window.showApiValue || showApiValue;
window.formatFigure = window.formatFigure || formatFigure;
window.pollWhenVisible = window.pollWhenVisible || pollWhenVisible;

function showToast(message, type = 'info') {
    const existingToast = document.getElementById('toast');
    if (existingToast) {
        existingToast.textContent = message;
        existingToast.className = `toast ${type} show`;
        setTimeout(() => {
            existingToast.classList.remove('show');
        }, 3000);
        return;
    }

    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.textContent = message;
    toast.style.cssText = `
        position: fixed;
        bottom: 20px;
        right: 20px;
        padding: 12px 24px;
        background: ${type === 'error' ? 'var(--danger)' : 'var(--success)'};
        color: white;
        border-radius: var(--radius-md);
        z-index: 1000;
        animation: slideIn 0.3s ease;
    `;
    document.body.appendChild(toast);
    setTimeout(() => toast.remove(), 3000);
}

function closeModal(id) {
    if (!id) return;
    const modal = document.getElementById(id);
    if (modal) {
        modal.classList.remove('active');
    }
}

// S-191: an element that acts as a button (role="button" with a tabindex) answers Enter and Space like one.
document.addEventListener('keydown', event => {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    const target = event.target;
    if (!(target instanceof HTMLElement) || !target.matches('[role="button"][tabindex]:not(button)')) return;
    event.preventDefault();
    target.click();
});
