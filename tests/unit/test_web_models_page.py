"""PKG 14-Y: one Models page with three tabs, and nothing about a provider or a model written into it.

No live service, no network: the page is rendered by Flask's test client and its sources are read.
The names the page must not hold are read from aria_models/models.yaml, not typed here. What the
Pricing tab draws is opened in the headless browser of test_dashboard_numbers (skipped without one).
"""
import re

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import ROOT, browser, dashboard  # noqa: E402, F401
from tests.unit.test_dashboard_numbers import USAGE_API, open_page, settle, viewer  # noqa: E402, F401

TEMPLATES = ROOT / "src" / "web" / "templates"
PARTS = ["models.html", "model_usage.html", "models_manager.html"]
CATALOG = (ROOT / "aria_models" / "models.yaml").read_text(encoding="utf-8")


def _names_of_the_catalog():
    """The providers of the catalog's labels and the first word of each model's name, but a tier."""
    tiers = set(re.findall(r"^    tier:\s*(\S+)", CATALOG, re.M))
    labels = {part for label in re.findall(r"^    provider_label:\s*(\S+)", CATALOG, re.M) for part in label.split("/")}
    families = set(re.findall(r"^    name:\s*([^\s(]+)", CATALOG, re.M))
    return sorted({name.lower() for name in labels | families} - tiers)


@pytest.mark.parametrize("part", PARTS)
def test_no_provider_and_no_model_of_the_catalog_is_written_into_the_page(part):
    names = _names_of_the_catalog()
    assert names
    source = (TEMPLATES / part).read_text(encoding="utf-8").lower()
    assert [name for name in names if name in source] == []


def test_the_page_has_three_tabs_and_each_chart_once(dashboard):
    html = dashboard.client.get("/models").get_data(as_text=True)

    assert re.findall(r'data-models-tab="([a-z]+)"', html) == ["usage", "pricing", "manage"]
    assert [html.count(f'id="models-panel-{name}"') for name in ("usage", "pricing", "manage")] == [1, 1, 1]
    canvases = re.findall(r'<canvas id="([^"]+)"', html)
    assert len(canvases) == len(set(canvases)) == 7 and "chart-usage-timeline" in canvases
    # The parts are placed whole: the Model Manager's form and the usage tables are on the page.
    assert html.count('id="modelForm"') == 1 and html.count('id="llm-recent-body"') == 1
    assert "{%" not in html and "macro" not in html


def test_usage_labels_prefer_the_api_model_name_without_alias_maps():
    source = (TEMPLATES / "model_usage.html").read_text(encoding="utf-8")

    assert "m.display_model || m.response_model || m.model" in source
    assert "u.display_model || u.response_model || u.model" in source
    assert "function modelNameHtml(model)" in source
    assert "legacyNames" not in source


def test_the_pricing_tab_reads_the_api_and_writes_no_answer_as_markup():
    page = (TEMPLATES / "models.html").read_text(encoding="utf-8")

    assert "innerHTML" not in page
    assert "${API_BASE_URL}/providers/balances" in page and "${API_BASE_URL}/models/config" in page
    # A tab that is not shown asks nothing: each part hands its loader to the page.
    for part, tab in zip(PARTS, ("pricing", "usage", "manage")):
        assert f"ModelsPage.whenShown('{tab}'," in (TEMPLATES / part).read_text(encoding="utf-8")


BALANCES = {
    "first": {"provider": "Provider <b>One</b>", "status": "ok", "available": 12.5, "cash": 10, "limit": None,
              "currency": "USD"},
    "second": {"provider": "Provider Two", "status": "not_configured"},
    "third": {"provider": "Provider Three", "status": "error", "code": 401, "error": "refused"},
    "fourth": {"provider": "Provider Four", "status": "free", "note": "No cost"},
}
PRICES = {"models": {"a-model": {"id": "a-model", "name": "A <i>model</i>", "tier": "paid",
                                 "cost": {"input": 0.6, "output": 2.5}}}}


def test_the_pricing_tab_draws_a_card_for_each_provider_of_the_answer_and_the_prices_of_the_catalog(viewer, dashboard):
    dashboard.api.update({**USAGE_API, "/providers/balances": BALANCES, "/models/config": PRICES})
    seen = open_page(viewer, dashboard, "/models")
    assert not any("/providers/balances" in request for request in seen.requests)  # asked when the tab is shown
    viewer.locator('[data-models-tab="pricing"]').click()
    settle(viewer, "document.querySelectorAll('#balances-grid .balance-card').length > 0"
                   " && document.querySelectorAll('#pricing-body .model-name').length > 0")

    cards = viewer.locator("#balances-grid .balance-card")
    assert cards.locator(".balance-provider").all_text_contents() == ["Provider <b>One</b>", "Provider Three", "Provider Four"]
    assert cards.nth(0).locator(".balance-amount").text_content() == "12.50 USD"
    assert cards.nth(0).locator(".balance-detail-row").all_text_contents() == ["Cash10.00 USD", "Limitnot available"]
    # A provider that cannot be read says so once, and shows no figure.
    assert cards.nth(1).text_content() == "Provider ThreeThe balance could not be read"
    assert cards.nth(2).locator(".balance-note").text_content() == "No cost" and cards.nth(2).locator(".balance-amount").count() == 0
    assert [cell.strip() for cell in viewer.locator("#pricing-body td").all_text_contents()] == [
        "A <i>model</i>", "a-model", "paid", "$0.6", "$2.5", "not available"]
    assert seen.errors == []
