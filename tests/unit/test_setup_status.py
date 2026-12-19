"""U-6: a status route says what is off for want of a local model. No database, no model, no network."""
from __future__ import annotations

import asyncio
import sys
from unittest.mock import MagicMock

import httpx
import pytest

from aria_engine import embeddings


@pytest.fixture
def status(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.delitem(sys.modules, "routers.setup_status", raising=False)
    import routers.setup_status as module
    return module


def test_the_embedding_function_says_what_it_last_saw(monkeypatch):
    for name, value in {"_last_failure": "", "_last_vector_at": float("-inf"), "_breaker_until": 0.0,
                        "_cold_start_spent": False}.items():
        monkeypatch.setattr(embeddings, name, value)
    monkeypatch.setattr(embeddings, "_memory_cache", lambda: None)
    assert embeddings.state()["state"] == "unknown"

    async def refuse(text, timeout):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(embeddings, "_request", refuse)
    with pytest.raises(embeddings.EmbeddingError):
        asyncio.run(embeddings.embed_text("hello"))
    seen = embeddings.state()
    assert seen["state"] == "off" and "could not be reached" in seen["reason"] and seen["retry_in_seconds"] > 0
    with pytest.raises(embeddings.EmbeddingError):  # the breaker answers: still off
        asyncio.run(embeddings.embed_text("hello"))
    assert embeddings.state()["state"] == "off"

    async def answer(text, timeout):
        return [0.1] * embeddings.get_embedding_dimensions()

    monkeypatch.setattr(embeddings, "_request", answer)
    monkeypatch.setattr(embeddings, "_breaker_until", 0.0)
    asyncio.run(embeddings.embed_text("hello"))
    assert embeddings.state() == {"state": "on", "reason": ""}


def test_the_line_names_what_is_off_and_is_empty_when_the_model_answers(status):
    off = {"state": "off", "reason": "the gateway could not be reached (ConnectError)"}
    said = status.degraded_answer(off, "semantic")
    assert said["degraded"] is True
    assert said["banner"] == "embeddings off: no recall, no semantic writes; sentiment: lexicon"
    assert said["embeddings"]["reason"] == off["reason"]
    assert status.degraded_answer(off, "auto")["sentiment"] == {"configured": "auto", "in_effect": "model, then lexicon"}
    for state in ("on", "unknown"):
        fine = status.degraded_answer({"state": state, "reason": ""}, "auto")
        assert fine["degraded"] is False and fine["banner"] == "" and fine["embeddings"]["effects"] == []
        assert fine["sentiment"]["in_effect"] == "auto"


def test_before_the_first_embedding_a_silent_model_server_counts_as_off(status, monkeypatch):
    asked = []

    def server(answers):
        async def probe():
            asked.append(answers)
            return answers
        return probe

    monkeypatch.setattr(status.embeddings, "state", lambda: {"state": "unknown", "reason": "not asked yet"})
    monkeypatch.setattr(status, "_model_server_answers", server(False))
    assert asyncio.run(status.embeddings_state()) == {"state": "off", "reason": "the local model server does not answer"}
    monkeypatch.setattr(status, "_model_server_answers", server(True))
    assert asyncio.run(status.embeddings_state())["state"] == "unknown"
    # What the embedding function saw is the answer: the server is not asked.
    monkeypatch.setattr(status.embeddings, "state", lambda: {"state": "on", "reason": ""})
    monkeypatch.setattr(status, "_model_server_answers", server(False))
    assert asyncio.run(status.embeddings_state())["state"] == "on" and asked == [False, True]


def test_the_route_is_served_behind_the_api_key():
    from pathlib import Path
    main = (Path(__file__).resolve().parents[2] / "src" / "api" / "main.py").read_text(encoding="utf-8")
    assert "app.include_router(setup_status_router, dependencies=_api_deps)" in main
    assert main.count("routers.setup_status import router as setup_status_router") == 2
