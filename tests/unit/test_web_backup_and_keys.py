"""The home page says a refused key and a missing backup at its top, and nothing when all is well; System health
shows both always. Rendered by Flask's test client and opened in a headless browser; no live service."""
import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_dashboard_numbers import CONTRAST, HOME_API, open_page, settle, viewer  # noqa: E402, F401
from tests.unit.test_soul_and_swarm_pages import browser, dashboard  # noqa: E402, F401

KEY = "The key for one is refused since 24 December 2026, 07:12 (Europe/Zurich). Put a new one into the settings file and restart."
NAS = "The last backup did not reach the NAS on 25 December 2026, 04:00 (Europe/Zurich): <b>the NAS could not be reached</b>."
PART = {"state": "ok", "level": "", "text": "The last backup is 8 hours old.", "age_hours": 8.0, "bytes": 5000000,
        "last_success_at": "2026-06-15T02:00:00+00:00", "last_failure_at": None, "run": "r"}
WELL = {"degraded": False, "banner": "", "notices": [], "provider_keys": [
            {"provider": "one", "state": "no_refusal", "refused_since": None, "text": "No refusal was seen."}],
        "backup": {"local": PART, "nas": {**PART, "text": "The newest copy on the NAS is 7 hours old."}, "set_up": "",
                   "settings_copy_encrypted": True, "text": ""}}
WRONG = {**WELL, "notices": [{"level": "red", "text": KEY}, {"level": "amber", "text": NAS}],
         "provider_keys": [{"provider": "one", "state": "refused", "refused_since": "2026-12-24T06:12:00+00:00", "text": KEY}],
         "backup": {**WELL["backup"], "nas": {**PART, "state": "failed", "level": "amber", "text": NAS}}}


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("width", [390, 1280])
def test_home_says_at_its_top_what_is_wrong_in_the_words_of_the_api(viewer, dashboard, theme, width):  # noqa: F811
    dashboard.api.update({**HOME_API, "/health/degraded": WRONG})
    viewer.set_viewport_size({"width": width, "height": 800})
    seen = open_page(viewer, dashboard, "/", theme)
    settle(viewer, "() => !document.getElementById('home-notices').hidden")
    assert viewer.locator(".home-notice").all_inner_texts() == [KEY, NAS]   # as text, no markup of the answer
    assert viewer.locator("#home-notices").bounding_box()["y"] < viewer.locator(".hero").bounding_box()["y"]
    for line in (".home-notice.red", ".home-notice.amber"):
        assert viewer.evaluate(CONTRAST, line) >= 4.5, line
        box = viewer.locator(line).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width
    assert viewer.locator("#degraded-banner").is_hidden()
    assert seen.requests.count("/api/health/degraded") == 1 and seen.errors == []


def test_home_says_nothing_when_all_is_well_and_no_other_page_carries_the_lines(viewer, dashboard):  # noqa: F811
    dashboard.api.update({**HOME_API, "/health/degraded": WELL})
    seen = open_page(viewer, dashboard, "/")
    settle(viewer, "() => document.getElementById('home-api-status').textContent !== '-'")
    viewer.wait_for_load_state("networkidle")
    assert "/api/health/degraded" in seen.requests and viewer.locator("#home-notices").is_hidden()
    assert 'id="home-notices"' not in dashboard.client.get("/activities").get_data(as_text=True)


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("answer, badges", [
    (WELL, ["ok", "ok", "no refusal seen"]), (WRONG, ["ok", "failed", "refused"]), ({}, ["unknown"] * 3)])
def test_system_health_shows_the_backup_and_the_keys_always(viewer, dashboard, theme, answer, badges):  # noqa: F811
    dashboard.api.update({"/health/degraded": answer})
    seen = open_page(viewer, dashboard, "/operations/health/", theme)
    settle(viewer, "() => document.querySelectorAll('#watchGrid .subsystem-card').length === 3")
    assert viewer.locator("#watchGrid .status-badge").all_text_contents() == badges
    said = viewer.locator("#watchGrid .watch-text").all_text_contents()
    assert said == ([answer["backup"][name]["text"] for name in ("local", "nas")] + [answer["provider_keys"][0]["text"]]
                    if answer else ["not available"] * 3)
    assert viewer.locator("#backupSetUp").is_hidden()
    assert viewer.evaluate(CONTRAST, "#watchGrid .watch-text") >= 4.5
    assert seen.errors == []


def test_system_health_says_once_how_to_begin_when_no_backup_is_recorded(viewer, dashboard):  # noqa: F811
    unknown = {"state": "unknown", "level": "", "text": "No backup is recorded."}
    dashboard.api.update({"/health/degraded": {"notices": [], "provider_keys": [], "backup": {
        "local": unknown, "nas": unknown, "set_up": "How to begin.", "settings_copy_encrypted": None}}})
    open_page(viewer, dashboard, "/operations/health/")
    settle(viewer, "() => !document.getElementById('backupSetUp').hidden")
    assert viewer.locator("main").inner_text().count("How to begin.") == 1
    assert "No provider key is watched here." in viewer.locator("#watchGrid").inner_text()
