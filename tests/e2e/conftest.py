"""
E2E test fixtures — ensure Docker services are up before testing (S-30).

Usage (U-10: the instance is named, there is no default address):
    ARIA_TEST_WEB_URL=http://<host>:<port> ARIA_TEST_API_URL=http://<host>:<port> pytest tests/e2e/ -v --timeout=120
"""
import os

import pytest
import requests


WEB_URL = os.environ.get("ARIA_TEST_WEB_URL") or os.environ.get("ARIA_WEB_URL")
API_URL = os.environ.get("ARIA_TEST_API_URL") or os.environ.get("ARIA_API_URL")


@pytest.fixture(scope="session", autouse=True)
def ensure_services_running():
    """Skip the entire E2E suite if no instance is named or its services are unreachable."""
    if not (WEB_URL and API_URL):
        pytest.skip("refused: ARIA_TEST_WEB_URL and ARIA_TEST_API_URL are not both set. "
                    "An end-to-end test names the instance it reaches.")
    max_retries = 15
    for i in range(max_retries):
        try:
            r = requests.get(f"{API_URL}/api/health", timeout=5)
            if r.status_code == 200:
                return
        except requests.ConnectionError:
            pass
        import time
        time.sleep(2)
    pytest.skip(
        "Aria services not running — start with: docker compose up -d\n"
        f"  API:  {API_URL}\n"
        f"  Web:  {WEB_URL}"
    )


@pytest.fixture(scope="session")
def base_url():
    return WEB_URL


@pytest.fixture(scope="session")
def api_url():
    return API_URL


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            yield browser.new_page()
        finally:
            browser.close()
