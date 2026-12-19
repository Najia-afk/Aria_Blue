/**
 * The line at the top of every page that says what is off for want of a local model (U-6).
 * The API writes it (GET /health/degraded); it is put on the page as text. One request per page,
 * no timer; when the API does not answer nothing is claimed.
 */
document.addEventListener('DOMContentLoaded', async () => {
    const banner = document.getElementById('degraded-banner');
    if (!banner || !window.ARIA_API_BASE_URL) return;
    try {
        const response = await fetch(`${window.ARIA_API_BASE_URL}/health/degraded`);
        const answer = response.ok ? await response.json() : null;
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
