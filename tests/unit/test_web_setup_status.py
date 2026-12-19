"""U-6: every page carries the line that says what is off, hidden until the API says something is.
Rendered by Flask's test client; no live service."""
import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import STATIC, dashboard  # noqa: E402, F401


@pytest.mark.parametrize("path", ["/", "/sprint-board", "/operations"])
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
