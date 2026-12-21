"""The embedding request is bounded to the catalog context before it reaches LiteLLM."""
from __future__ import annotations

import asyncio

import httpx
import pytest

from aria_engine import embeddings


def test_embedding_request_bounds_input_by_catalog_context(monkeypatch):
    seen = {}

    class Response:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"data": [{"embedding": [1.0] * embeddings.get_embedding_dimensions()}]}

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, *, json, headers, timeout):
            seen["input"] = json["input"]
            return Response()

    monkeypatch.setattr(embeddings.httpx, "AsyncClient", lambda: Client())
    monkeypatch.setattr(embeddings, "get_embedding_context_window", lambda: 8)
    monkeypatch.setattr(embeddings, "get_embedding_dimensions", lambda: 1)
    monkeypatch.setattr(embeddings, "get_embedding_prompt", lambda purpose: "xx")

    vector = asyncio.run(embeddings._request("0123456789abcdef", timeout=2.5, purpose="query"))
    assert seen["input"] == "xx012345"
    assert vector == [1.0]


def test_embedding_cache_key_separates_model_space_and_purpose(monkeypatch):
    monkeypatch.setattr(embeddings, "get_embedding_model", lambda: "embedding")
    monkeypatch.setattr(embeddings, "get_embedding_space", lambda: "space-v1")
    monkeypatch.setattr(
        embeddings, "get_model_entry", lambda model: {"litellm": {"model": "openai/vendor/model"}}
    )
    monkeypatch.setattr(embeddings, "get_embedding_prompt", lambda purpose: f"{purpose}: ")

    query = embeddings._cache_key("same text", "query")
    document = embeddings._cache_key("same text", "document")

    assert query != document


def test_direct_embedding_disables_proxies_and_does_not_send_gateway_credentials(monkeypatch):
    seen = {}

    class Client:
        def __init__(self, **options):
            seen["options"] = options

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, *, json, headers, timeout):
            seen.update(url=url, request=json, headers=headers)
            return httpx.Response(200, json={"data": [{"embedding": [1.0]}]}, request=httpx.Request("POST", url))

    monkeypatch.setattr(embeddings.httpx, "AsyncClient", Client)
    monkeypatch.setattr(embeddings, "get_embedding_context_window", lambda: 100)
    monkeypatch.setattr(embeddings, "get_embedding_dimensions", lambda: 1)
    monkeypatch.setattr(embeddings, "get_embedding_prompt", lambda purpose: "document: ")

    result = asyncio.run(embeddings._request(
        "example", timeout=2, direct_endpoint=("http://localhost:8080/v1", "local-model"),
    ))

    assert result == [1.0]
    assert seen == {
        "options": {"trust_env": False},
        "url": "http://localhost:8080/v1/embeddings",
        "request": {"model": "local-model", "input": "document: example"},
        "headers": {},
    }
