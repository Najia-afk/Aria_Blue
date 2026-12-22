"""Security-page behavior with synthetic responses and no live service."""

import pytest

from tests.unit.test_soul_and_swarm_pages import browser, dashboard, open_page, page  # noqa: F401


@pytest.mark.parametrize(("width", "theme"), [(1440, "dark"), (390, "light")])
def test_guard_rows_preview_and_advisory_links_in_browser(page, dashboard, width, theme):
    preview = 'Synthetic "><img src=x onerror=alert(1)> preview'
    dashboard.api.update({
        "/security-events": {"items": [{
            "threat_type": "consent_gate", "threat_level": "LOW",
            "blocked": True, "source": "fixture", "input_preview": preview,
        }], "pages": 1},
        "/security-events/stats": {"by_level": {}},
        "/security-events/guards": {"guards": [{
            "guard": "consent_gate", "label": "Consent gate", "last_refusal": None,
            "last_24h": 2, "last_7d": 4,
        }]},
        "/security/advisories": {"state": "current", "last_run": None, "advisories": [{
            "advisory_id": "GHSA-22wc-j8c9-7gxg", "aliases": ["CVE-2026-1234"],
            "name": "<fixture>", "fixed_versions": [], "where": [],
        }]},
    })
    page.set_viewport_size({"width": width, "height": 900})
    seen = open_page(page, dashboard, "/security", theme)
    page.wait_for_selector("#guards-body .guard-action")
    page.wait_for_selector("#events-body .input-preview")
    assert page.locator("#events-body .input-preview").text_content() == preview
    assert page.locator("#events-body img").count() == 0
    page.locator("#search-input").fill("preview")
    assert page.locator("#events-body .input-preview").count() == 1
    page.locator("#search-input").fill("not present")
    assert "No matching" in page.locator("#events-body").inner_text()
    page.locator("#guards-body .guard-action").click()
    page.wait_for_function("document.getElementById('events-scope').textContent.includes('all time')")
    assert "not filtered to either" in page.locator("#events-scope").inner_text()
    assert any("guard=consent_gate" in request for request in seen.requests)
    page.wait_for_selector("#advisories-body a")
    assert page.locator("#advisories-body a").first.get_attribute("href") == "https://github.com/advisories/GHSA-22wc-j8c9-7gxg"
    assert page.locator("#advisories-body img").count() == 0
    assert seen.errors == []
