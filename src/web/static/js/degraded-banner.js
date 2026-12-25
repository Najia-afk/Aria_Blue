/**
 * The line at the top of every page that says what is off for want of a local model (U-6).
 * The API writes it (GET /health/degraded); it is put on the page as text. One request per page,
 * no timer; when the API does not answer nothing is claimed.
 * The same answer holds the notices of the home page: a refused key, a backup that did not run.
 */
function showHomeNotices(notices) {
    const box = document.getElementById('home-notices');
    if (!box || !Array.isArray(notices) || !notices.length) return;
    box.replaceChildren(...notices.map(notice => {
        const line = document.createElement('p');
        line.className = `home-notice ${notice.level === 'red' ? 'red' : 'amber'}`;
        line.textContent = notice.text;
        return line;
    }));
    box.hidden = false;
}

document.addEventListener('DOMContentLoaded', async () => {
    const banner = document.getElementById('degraded-banner');
    if (!banner || !window.ARIA_API_BASE_URL) return;
    try {
        const response = await fetch(`${window.ARIA_API_BASE_URL}/health/degraded`);
        const answer = response.ok ? await response.json() : null;
        if (answer) showHomeNotices(answer.notices);
        if (!answer || !answer.degraded || !answer.banner) return;
        banner.textContent = answer.banner;
        const link = document.createElement('a');
        link.href = '/services';
        link.textContent = 'Services';
        banner.appendChild(link);
        banner.hidden = false;
    } catch (_) {
        // no answer: nothing is claimed
    }
});
