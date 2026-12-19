"""
Integration test conftest — requires a running Aria API stack.

Environment variables:
    ARIA_TEST_API_URL    Base URL of the API under test. No default (U-10): without it the
                         session is skipped before any request (ARIA_TEST_BASE_URL, the older
                         name, is read too).
    ARIA_TEST_TIMEOUT    Request timeout in seconds (default: 10)

Tests are also skipped with a descriptive message when the named server is unreachable.

Usage (with running stack):
    export ARIA_TEST_API_URL=http://<host>:<port>
    pytest tests/integration/ -v
"""
from __future__ import annotations

import os

import httpx
import pytest

BASE_URL = (os.getenv("ARIA_TEST_API_URL") or os.getenv("ARIA_TEST_BASE_URL") or "").rstrip("/")
TIMEOUT = float(os.getenv("ARIA_TEST_TIMEOUT", "10"))


def _is_server_up() -> bool:
    """Return True if the API is reachable."""
    try:
        resp = httpx.get(f"{BASE_URL}/health", timeout=3.0)
        return resp.status_code < 500
    except Exception:
        return False


@pytest.fixture(scope="session")
def base_url() -> str:
    """Base URL for the running API stack."""
    return BASE_URL


@pytest.fixture(scope="session", autouse=True)
def require_server():
    """Skip the entire integration session if no server is named or the named one is not reachable."""
    if not BASE_URL:
        pytest.skip("refused: ARIA_TEST_API_URL is not set. An integration test names the instance "
                    "it reaches; the host suite (tests/unit tests/skills) needs none.")
    if not _is_server_up():
        pytest.skip(f"Aria API not reachable at {BASE_URL} (ARIA_TEST_API_URL).")


@pytest.fixture(scope="session")
def client(base_url: str) -> httpx.Client:
    """Synchronous HTTPX client for integration tests."""
    with httpx.Client(base_url=base_url, timeout=TIMEOUT, headers={"X-Aria-Test": "1"}) as c:
        yield c
