"""What is off for want of a local model (U-6).

GET /health/degraded answers the line the dashboard shows at the top of every page. It reads what
the one embedding function last saw; before that function's first request it asks the local model
server for its health path. No model is called.
"""
import asyncio
import logging

import httpx
from fastapi import APIRouter

from aria_engine import embeddings
from config import SERVICE_URLS

logger = logging.getLogger("aria.setup_status")

router = APIRouter(tags=["Health"])

# What stops while the embedding model does not answer: no vector is ever put in its place.
WITHOUT_EMBEDDINGS = ("no recall", "no semantic writes")
# What scores sentiment then, per SENTIMENT_METHOD (sentiment_autoscorer.py).
SENTIMENT_WITHOUT_EMBEDDINGS = {"semantic": "lexicon", "lexicon": "lexicon",
                                "auto": "model, then lexicon", "llm": "model, then lexicon"}
# The service of config.SERVICE_URLS that serves the catalog's embedding model.
MODEL_SERVER = "ollama"
PROBE_SECONDS = 1.0


async def _model_server_answers() -> bool:
    """Whether the local model server answers its health path."""
    base_url, health_path = SERVICE_URLS[MODEL_SERVER]

    async def ask() -> None:
        async with httpx.AsyncClient(timeout=httpx.Timeout(PROBE_SECONDS)) as client:
            await client.get(base_url.rstrip("/") + health_path)

    try:
        await asyncio.wait_for(ask(), PROBE_SECONDS)
        return True
    except Exception:
        return False


async def embeddings_state() -> dict:
    """What the embedding function last saw; before its first request, whether the model server answers."""
    state = embeddings.state()
    if state["state"] == "unknown" and MODEL_SERVER in SERVICE_URLS and not await _model_server_answers():
        return {"state": "off", "reason": "the local model server does not answer"}
    return state


def degraded_answer(state: dict, sentiment_method: str) -> dict:
    """The answer of GET /health/degraded. ``banner`` is empty when nothing is off."""
    off = state["state"] == "off"
    sentiment = SENTIMENT_WITHOUT_EMBEDDINGS.get(sentiment_method, sentiment_method) if off else sentiment_method
    return {
        "degraded": off,
        "banner": f"embeddings off: {', '.join(WITHOUT_EMBEDDINGS)}; sentiment: {sentiment}" if off else "",
        "embeddings": {**state, "effects": list(WITHOUT_EMBEDDINGS) if off else []},
        "sentiment": {"configured": sentiment_method, "in_effect": sentiment},
    }


@router.get("/health/degraded")
async def degraded():
    """What is off for want of a local model, and the line that says so."""
    from sentiment_autoscorer import SENTIMENT_METHOD
    return degraded_answer(await embeddings_state(), SENTIMENT_METHOD)
