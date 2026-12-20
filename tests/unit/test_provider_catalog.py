import asyncio

import pytest

from src.api.routers import providers


def test_catalog_local_provider_is_free_without_a_balance_url():
    result = asyncio.run(providers._fetch_catalog_provider(
        "local",
        {"name": "Local", "status": "free"},
    ))
    assert result == {"provider": "Local", "status": "free"}


@pytest.mark.parametrize(
    "payload,expected",
    [
        ({"data": {"available_balance": 12.5, "currency": "USD"}}, ("available", 12.5)),
        ({"data": {"limit": 1000, "usage": 120, "remaining": 880}}, ("remaining", 880)),
    ],
)
def test_catalog_provider_balance_payload_is_normalized(monkeypatch, payload, expected):
    provider = {
        "name": "Test Provider",
        "balance_url": "https://provider.example/balance",
        "balance_api_key_env": "TEST_PROVIDER_KEY",
    }
    monkeypatch.setenv("TEST_PROVIDER_KEY", "test-key")

    class _Response:
        status_code = 200

        def json(self):
            return payload

    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, *args, **kwargs):
            return _Response()

    monkeypatch.setattr(providers.httpx, "AsyncClient", _Client)
    result = asyncio.run(providers._fetch_catalog_provider("test", provider))
    assert result["status"] == "ok"
    assert result[expected[0]] == expected[1]
