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
