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

    vector = asyncio.run(embeddings._request("0123456789abcdef", timeout=2.5))
    assert seen["input"] == "01234567"
    assert vector == [1.0]
