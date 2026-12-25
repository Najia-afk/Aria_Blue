"""The one embedding function (S-164).

Every caller that needs the vector of a text calls ``embed_text``: the API routes, the recall of a
chat turn, the bulk passes and the sentiment classifier. The model and the length of its vectors
come from the catalog (``aria_models/models.yaml``); the call goes through the LiteLLM gateway.
A failed embedding raises ``EmbeddingError`` with the reason: no vector is ever put in its place.

Two kinds of caller:

* interactive (no ``timeout``): a short timeout, and after a failure a breaker answers at once for
  ``EMBED_REMOTE_RETRY_AFTER_SECONDS``, so that a chat turn does not wait on a dead service. The
  local model is unloaded when it is idle and loading it takes longer than the short timeout: the
  first call after ``EMBED_IDLE_SECONDS`` without a vector waits ``EMBED_COLD_START_TIMEOUT_SECONDS``
  instead, and its timeout does not open the breaker. That wait is given once: the call after a
  cold-start timeout is a normal one, and the wait is given again when the breaker has closed.
* bulk (``timeout`` given, ``retries`` if wanted): waits and retries by itself; it neither obeys
  nor opens the breaker.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import time
from typing import Any

import httpx

from aria_models.loader import (
    get_embedding_context_window,
    get_embedding_dimensions,
    get_embedding_model,
    get_embedding_prompt,
    get_embedding_space,
    get_model_entry,
    service_name,
)
from aria_engine.env import env

logger = logging.getLogger("aria.embeddings")

LITELLM_URL = env("LITELLM_URL")
LITELLM_KEY = env("LITELLM_MASTER_KEY")
EMBED_REMOTE_TIMEOUT_SECONDS = float(os.environ.get("EMBED_REMOTE_TIMEOUT_SECONDS", "2.5"))
EMBED_REMOTE_RETRY_AFTER_SECONDS = int(os.environ.get("EMBED_REMOTE_RETRY_AFTER_SECONDS", "120"))
# Ollama unloads a model it has not used for five minutes (its default keep-alive).
EMBED_IDLE_SECONDS = float(os.environ.get("EMBED_IDLE_SECONDS", "240"))
EMBED_COLD_START_TIMEOUT_SECONDS = float(os.environ.get("EMBED_COLD_START_TIMEOUT_SECONDS", "20"))
EMBED_RETRY_BACKOFF_SECONDS = 1.5
# A text to store gets more time the longer it is: a processor without a card reads about twice this fast.
DOCUMENT_CHARACTERS_A_SECOND = 300

# All three are read on time.monotonic().
_breaker_until = 0.0  # interactive calls are answered without a request until then
_last_vector_at = float("-inf")  # when the service last returned a vector
_cold_start_spent = False  # the cold-start wait of this idle period timed out
_last_failure = ""  # why the last request failed; empty once a vector came back


class EmbeddingError(RuntimeError):
    """No vector was produced. The message says why; a caller stores nothing in its place."""


def vector_problem(vector: Any) -> str | None:
    """Why ``vector`` cannot be stored or searched with; None when it can."""
    dimensions = get_embedding_dimensions()
    if not isinstance(vector, list) or len(vector) != dimensions:
        got = len(vector) if isinstance(vector, list) else type(vector).__name__
        return f"expected {dimensions} numbers, got {got}"
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
               for value in vector):
        return "it holds a value that is not a finite number"
    if not any(vector):
        return "it is all zeros"
    return None


def embedding_metadata() -> dict[str, Any]:
    """Identify the catalog space used by newly stored vectors."""
    return {
        "embedding_model": get_embedding_model(),
        "embedding_space": get_embedding_space(),
        "embedding_dimensions": get_embedding_dimensions(),
        "is_fallback_embedding": False,
    }


def is_cold(now: float | None = None) -> bool:
    """True when no vector came back for EMBED_IDLE_SECONDS and the cold-start wait is still to give."""
    now = time.monotonic() if now is None else now
    return not _cold_start_spent and now - _last_vector_at > EMBED_IDLE_SECONDS


def state(now: float | None = None) -> dict[str, Any]:
    """What the last request to the embedding model said, without making one (U-6): "on" after a
    vector, "off" after a failure (with the reason), "unknown" before the first request of this process."""
    now = time.monotonic() if now is None else now
    if _last_failure:
        return {"state": "off", "reason": _last_failure,
                "retry_in_seconds": max(0, math.ceil(_breaker_until - now))}
    if _last_vector_at == float("-inf"):
        return {"state": "unknown", "reason": "no text was embedded since this process started"}
    return {"state": "on", "reason": ""}


def _memory_cache():
    try:
        from aria_engine.memory_cache import get_memory_cache
        return get_memory_cache()
    except Exception:
        return None


def _reason(exc: Exception, timeout: float) -> str:
    """Why a request failed, without the address of the gateway."""
    if isinstance(exc, httpx.TimeoutException):
        return f"the embedding model did not answer in time ({timeout:g} s)"
    if isinstance(exc, httpx.HTTPStatusError):
        return f"the gateway answered HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.HTTPError):
        return f"the gateway could not be reached ({type(exc).__name__})"
    return str(exc) if isinstance(exc, ValueError) else type(exc).__name__


def _cache_key(text: str, purpose: str) -> str:
    model = get_embedding_model()
    entry = get_model_entry(model) or {}
    model_ref = (entry.get("litellm") or {}).get("model", model)
    return "\0".join((get_embedding_space(), str(model_ref), purpose, get_embedding_prompt(purpose), text))


async def _request(
    text: str, timeout: float, purpose: str = "document",
    *, direct_endpoint: tuple[str, str] | None = None,
) -> list[float]:
    """One request through the gateway. Raises on a transport error and on a vector that cannot be used."""
    if direct_endpoint is not None:
        reason = "Provider-direct embeddings are disabled pending approved LiteLLM accounting and privacy."
        logger.warning(reason)
        raise ValueError(reason)
    context_window = get_embedding_context_window()
    prompt = get_embedding_prompt(purpose)
    # Character count is an approximation, not a tokenizer; one character per
    # worst-case token gives the smallest bounded input for future Unicode text.
    max_chars = max(1, context_window - len(prompt))
    bounded_text = text if len(text) <= max_chars else text[:max_chars]
    url = f"{LITELLM_URL}/v1/embeddings"
    model = get_embedding_model()
    headers = {"Authorization": f"Bearer {LITELLM_KEY}"}
    async with httpx.AsyncClient() as client:
        response = await client.post(
            url,
            json={"model": service_name(model), "input": prompt + bounded_text},
            headers=headers,
            timeout=httpx.Timeout(timeout),
        )
        response.raise_for_status()
        vector = (response.json().get("data") or [{}])[0].get("embedding")
    problem = vector_problem(vector)
    if problem:
        raise ValueError(f"the embedding model returned a vector that cannot be used: {problem}")
    return vector


async def _request_with_retries(text: str, timeout: float, retries: int, purpose: str) -> list[float]:
    for attempt in range(retries + 1):
        try:
            return await _request(text, timeout, purpose)
        except Exception:
            if attempt == retries:
                raise
            await asyncio.sleep(EMBED_RETRY_BACKOFF_SECONDS * (attempt + 1))


async def embed_text(
    text: str, *, purpose: str = "document", timeout: float | None = None, retries: int = 0
) -> list[float]:
    """Return the vector of ``text`` from the catalog's embedding model, or raise EmbeddingError."""
    global _breaker_until, _last_vector_at, _cold_start_spent, _last_failure

    cache = _memory_cache()
    cache_key = _cache_key(text, purpose)
    cached = cache.get_embedding(cache_key) if cache is not None else None
    if cached is not None:
        cache.record_embedding_latency(0.0, source="cached")
        return cached

    bulk = timeout is not None
    started = time.monotonic()
    if not bulk and started < _breaker_until:
        raise EmbeddingError(
            "embedding service is temporarily unavailable: it failed and is tried again in "
            f"{math.ceil(_breaker_until - started)} s"
        )
    cold = not bulk and is_cold(started)
    if not bulk:
        timeout = EMBED_COLD_START_TIMEOUT_SECONDS if cold else EMBED_REMOTE_TIMEOUT_SECONDS
        if purpose == "document":
            timeout += len(text) / DOCUMENT_CHARACTERS_A_SECOND
    try:
        vector = await _request_with_retries(text, timeout, retries, purpose)
    except Exception as exc:
        if cold and isinstance(exc, httpx.TimeoutException):
            _cold_start_spent = True
        elif not bulk:
            _breaker_until = time.monotonic() + EMBED_REMOTE_RETRY_AFTER_SECONDS
            _cold_start_spent = False
        reason = _last_failure = _reason(exc, timeout)
        logger.warning("Embedding failed, nothing is put in its place: %s", reason)
        raise EmbeddingError(f"embedding failed and nothing was put in its place: {reason}") from exc

    _last_vector_at = time.monotonic()
    _breaker_until, _cold_start_spent, _last_failure = 0.0, False, ""
    if cache is not None:
        cache.put_embedding(cache_key, vector)
        cache.record_embedding_latency((_last_vector_at - started) * 1000, source="remote")
        cache.record_embedding_dims(len(vector))
    return vector
