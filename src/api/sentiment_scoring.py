"""S-241: what scores a message for sentiment, and whose messages are scored.

The numbers, the fallback and the scored origins are the catalog's (aria_models/models.yaml,
``sentiment``). The semantic step runs only once the catalog states a calibrated threshold; a
message it cannot decide goes to the fallback, and the lexicon always ends the steps.
"""

import math
import os

from sqlalchemy import select

from aria_models.loader import get_embedding_space, get_sentiment_settings, load_catalog
from db.models import SemanticMemory
from deps import SESSION_STARTER_KEY

# SENTIMENT_METHOD: "auto" (default) | "semantic" | "llm" | "lexicon"
# SENTIMENT_MODEL: override the LLM model (default: profiles.sentiment from models.yaml)
SENTIMENT_METHOD = os.environ.get("SENTIMENT_METHOD", "auto").lower().strip()
SENTIMENT_MODEL = os.environ.get("SENTIMENT_MODEL", "").strip() or None

STARTED_BY_A_TURN = "turn"


def session_origin(session_type, metadata) -> str | None:
    """Who writes the ``user`` messages of a session: its type, or a turn when a turn started it."""
    if isinstance(metadata, dict) and metadata.get(SESSION_STARTER_KEY):
        return STARTED_BY_A_TURN
    return session_type or None


def scoring_steps(method: str, settings: dict) -> list[str]:
    """The steps that score a message, in order."""
    semantic = ["semantic"] if settings["min_similarity"] is not None else []
    if method == "auto":
        return semantic + (["llm"] if settings["fallback"] == "llm" else []) + ["lexicon"]
    if method == "semantic":
        return semantic + ["lexicon"]
    return ["llm", "lexicon"] if method == "llm" else ["lexicon"]


def fallback_model() -> str | None:
    """The model of the llm step: SENTIMENT_MODEL, else the model that carries profiles.sentiment."""
    profiles = load_catalog().get("profiles") or {}
    return SENTIMENT_MODEL or (profiles.get("sentiment") or {}).get("model")


def status() -> dict:
    """What scores a message now, as the catalog and SENTIMENT_METHOD say."""
    settings = get_sentiment_settings()
    steps = scoring_steps(SENTIMENT_METHOD, settings)
    return {
        "method": SENTIMENT_METHOD,
        "steps": steps,
        "semantic": {
            "calibrated": settings["min_similarity"] is not None,
            "min_similarity": settings["min_similarity"],
            "top_k": settings["top_k"],
            "reference_category": settings["reference_category"],
        },
        "fallback": {"kind": settings["fallback"], "model": fallback_model() if "llm" in steps else None},
        "scored": {"role": "user", "session_origins": list(settings["people_origins"])},
    }


def _similarity(distance) -> float:
    return 0.0 if distance is None or math.isnan(distance) else round(1 - distance, 4)


def reference_lookup(db):
    """The classifier's lookup inside the API: the ORM, no HTTP and no key.

    Only the labels and the distance of a reference sentence are read, never its text: the
    answer is a score, so no reader's class filter applies.
    """
    async def lookup(embedding, top_k, category) -> list[dict]:
        distance = SemanticMemory.embedding.cosine_distance(embedding).label("distance")
        stmt = (
            select(SemanticMemory.metadata_json, distance)
            .where(SemanticMemory.category == category)
            .where(SemanticMemory.metadata_json["embedding_space"].astext == get_embedding_space())
            .order_by("distance")
            .limit(top_k)
        )
        return [
            {"metadata": metadata or {}, "similarity": _similarity(dist)}
            for metadata, dist in (await db.execute(stmt)).all()
        ]

    return lookup
