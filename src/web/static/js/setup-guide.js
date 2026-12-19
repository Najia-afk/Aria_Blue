/**
 * The first-run guide (U-11): the empty state of the home and the work page, and the set-up checklist.
 * GET /health/setup says which page has nothing to show yet and what is left to set up. Every text
 * of the checklist is written by the API and put on the page as text. One request per page, no
 * timer; when the API does not answer, or cannot say, the page stays as it is.
 */
const SETUP_MARKS = { true: 'done', false: 'to do' };

function setupStepItem(step) {
    const item = document.createElement('li');
    const mark = document.createElement('span');
    mark.className = 'setup-mark';
    mark.textContent = SETUP_MARKS[step.done] || 'to look at';
    const link = typeof step.href === 'string' && step.href.startsWith('/');
    const label = document.createElement(link ? 'a' : 'span');
    if (link) label.href = step.href;
    label.textContent = step.label;
    item.append(mark, label);
    if (step.detail) {
        const detail = document.createElement('small');
        detail.textContent = step.detail;
        item.append(detail);
    }
    return item;
}

document.addEventListener('DOMContentLoaded', async () => {
    const sections = document.querySelectorAll('[data-empty-state]');
    if (!sections.length || !window.ARIA_API_BASE_URL) return;
    let answer = null;
    try {
        const response = await fetch(`${window.ARIA_API_BASE_URL}/health/setup`);
        answer = response.ok ? await response.json() : null;
    } catch (_) {
        return;
    }
    if (!answer || !answer.empty) return;
    sections.forEach(section => {
        if (answer.empty[section.dataset.emptyState] !== true) return;
        section.querySelectorAll('[data-setup-checklist]').forEach(list => {
            list.replaceChildren(...(Array.isArray(answer.steps) ? answer.steps : []).map(setupStepItem));
        });
        section.hidden = false;
    });
});
