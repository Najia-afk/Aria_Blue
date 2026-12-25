"""The embedding request is bounded to the catalog context before it reaches LiteLLM."""
from __future__ import annotations

import asyncio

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
            seen["url"] = url
            seen["headers"] = headers
            return Response()

    monkeypatch.setattr(embeddings.httpx, "AsyncClient", lambda: Client())
    monkeypatch.setattr(embeddings, "get_embedding_context_window", lambda: 8)
    monkeypatch.setattr(embeddings, "get_embedding_dimensions", lambda: 1)
    monkeypatch.setattr(embeddings, "get_embedding_prompt", lambda purpose: "xx")
    monkeypatch.setattr(embeddings, "LITELLM_KEY", "synthetic")

    vector = asyncio.run(embeddings._request("0123456789abcdef", timeout=2.5, purpose="query"))
    assert seen["input"] == "xx012345"
    assert vector == [1.0]
    assert seen["url"] == f"{embeddings.LITELLM_URL}/v1/embeddings"
    assert seen["headers"] == {"Authorization": "Bearer synthetic"}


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


@pytest.mark.parametrize("purpose", ["query", "document"])
def test_direct_embedding_is_refused_before_any_transport(monkeypatch, purpose):
    def unexpected_client(*args, **kwargs):
        raise AssertionError("provider-direct embedding must not create a transport")

    monkeypatch.setattr(embeddings.httpx, "AsyncClient", unexpected_client)
    with pytest.raises(ValueError, match="approved LiteLLM accounting"):
        asyncio.run(embeddings._request(
            "synthetic input", timeout=2, purpose=purpose,
            direct_endpoint=("http://localhost:8080/v1", "local-model"),
        ))


def test_a_long_text_to_store_gets_more_time_than_a_question(monkeypatch):
    given = []

    async def request(text, timeout, retries, purpose):
        given.append(timeout)
        return [1.0]

    monkeypatch.setattr(embeddings, "_request_with_retries", request)
    monkeypatch.setattr(embeddings, "_memory_cache", lambda: None)
    monkeypatch.setattr(embeddings, "is_cold", lambda *_: False)
    monkeypatch.setattr(embeddings, "_breaker_until", 0.0)
    for purpose in ("query", "document"):
        asyncio.run(embeddings.embed_text("x" * 6000, purpose=purpose))

    assert given == [embeddings.EMBED_REMOTE_TIMEOUT_SECONDS, embeddings.EMBED_REMOTE_TIMEOUT_SECONDS + 20]
