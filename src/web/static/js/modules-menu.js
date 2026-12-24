/**
 * Leaves the pages of a switched-off part out of the menus (GET /modules). The page itself still opens
 * by its address. The answer is kept for the tab, so a page change asks nothing; when it cannot be
 * read, every link stays.
 */
(function () {
    const KEEP = 'aria.pagesOff';

    function hide(paths) {
        document.querySelectorAll('nav a[href], .nav-links a[href], .family-tabs a[href]').forEach(link => {
            const path = link.getAttribute('href').replace(/\/$/, '');
            link.hidden = paths.includes(path);
            link.style.display = link.hidden ? 'none' : '';
        });
    }

    window.hidePagesOfModules = async function () {
        let paths = null;
        try { paths = JSON.parse(sessionStorage.getItem(KEEP)); } catch (e) { /* asked again */ }
        if (!Array.isArray(paths)) {
            try {
                const resp = await fetch(`${window.ARIA_API_BASE_URL}/modules`);
                if (!resp.ok) return;
                paths = (await resp.json()).modules.filter(m => !m.on).flatMap(m => m.pages);
                sessionStorage.setItem(KEEP, JSON.stringify(paths));
            } catch (e) { return; }
        }
        hide(paths);
    };
    document.addEventListener('DOMContentLoaded', window.hidePagesOfModules);
})();