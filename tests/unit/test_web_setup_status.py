"""U-6: every page carries the line that says what is off, hidden until the API says something is.
Rendered by Flask's test client; no live service."""
import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import STATIC, dashboard  # noqa: E402, F401


@pytest.mark.parametrize("path", ["/", "/sprint-board", "/operations/cron/"])
def test_every_page_carries_the_hidden_line_and_its_script(dashboard, path):
    html = dashboard.client.get(path).get_data(as_text=True)
    assert html.count('<div id="degraded-banner" class="degraded-banner" role="status" hidden></div>') == 1
    assert "/static/js/degraded-banner.js" in html and "/static/css/setup-status.css" in html
    assert html.index('id="degraded-banner"') > html.index('<main id="main-content">')


def test_the_line_is_the_text_the_api_wrote_asked_once():
    script = (STATIC / "js" / "degraded-banner.js").read_text(encoding="utf-8")
    assert script.count("/health/degraded") == 2 and script.count("fetch(") == 1
    assert "banner.textContent = answer.banner" in script
    assert "innerHTML" not in script and "setInterval" not in script
    assert (STATIC / "css" / "setup-status.css").is_file()


# ── U-11: the first-run guide ────────────────────────────────────────────────

def _section(html, page):
    start = html.index(f'<section class="first-run" data-empty-state="{page}"')
    return html[start:html.index("</section>", start)]


def test_the_home_and_the_work_page_carry_their_empty_state_hidden(dashboard):
    home = dashboard.client.get("/").get_data(as_text=True)
    section = _section(home, "home")
    assert section.splitlines()[0].endswith(" hidden>") and home.count("data-empty-state=") == 1
    assert "data-setup-checklist" in section and section.count("<li>") == 3 and 'href="/chat/"' in section
    work = dashboard.client.get("/sprint-board").get_data(as_text=True)
    assert _section(work, "work").splitlines()[0].endswith(" hidden>") and "Quick Add" in _section(work, "work")
    for page in (home, work):
        assert page.count("/static/js/setup-guide.js") == 1
    other = dashboard.client.get("/operations").get_data(as_text=True)
    assert "data-empty-state" not in other and "setup-guide.js" not in other


def test_the_guide_is_shown_only_when_the_api_says_empty_and_is_built_from_text():
    script = (STATIC / "js" / "setup-guide.js").read_text(encoding="utf-8")
    assert script.count("/health/setup") == 2 and script.count("fetch(") == 1
    assert "answer.empty[section.dataset.emptyState] !== true" in script
    assert "label.textContent = step.label" in script and "detail.textContent = step.detail" in script
    assert "innerHTML" not in script and "setInterval" not in script
