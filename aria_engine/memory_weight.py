"""Reversible semantic-memory weights and bounded, time-dependent recall ranking."""
from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Any

from aria_models import workspace

logger = logging.getLogger("aria.memory_weight")
WEIGHT_KEY = "weighting"


def effective_weight(
    importance: float | None,
    weighting: Any,
    created_at: datetime | None,
    accessed_at: datetime | None,
    *,
    now: datetime | None = None,
) -> float:
    """Derive a weight without modifying the stored importance or recording an access."""
    base = 0.5 if importance is None else float(importance)
    if not math.isfinite(base) or not 0 <= base <= 1:
        logger.warning("Invalid stored memory importance; using the neutral weight")
        base = 0.5
    if weighting is not None:
        if not isinstance(weighting, dict):
            logger.warning("Invalid memory weighting metadata; using its stored importance")
        override = weighting.get("current") if isinstance(weighting, dict) else None
        if override is not None:
            if isinstance(override, bool) or not isinstance(override, (int, float)) or not math.isfinite(override) or not 0 <= override <= 1:
                logger.warning("Invalid memory weight override; using its stored importance")
            else:
                base = float(override)
    now = now or datetime.now(timezone.utc)
    last = accessed_at or created_at or now
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    age_days = max((now - last).total_seconds() / 86400, 0)
    settings = workspace.value("semantic_weighting")
    decay = max(settings["minimum_decay"], settings["daily_decay"] ** age_days)
    return base * decay


def recall_score(similarity: float, weight: float) -> float:
    fraction = workspace.value("semantic_weighting", "similarity_fraction")
    return fraction * similarity + (1 - fraction) * weight
