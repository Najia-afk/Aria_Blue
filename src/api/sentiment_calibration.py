"""S-241: the threshold of the reference vote, calibrated on messages the model already scored.

A share of those messages is held out. The threshold is chosen on the rest; the quality check
is the agreement with the model on the held-out share, against the pass marks of the catalog
(aria_models/models.yaml, ``sentiment.calibration``). Nothing here changes the threshold: the
operator writes it into the catalog once the owner approved the check.
"""

import asyncio
import hashlib
import statistics

from sqlalchemy import select

from aria_skills.sentiment_analysis import vote_on_references
from db.models import SentimentEvent, SessionMessage
from sentiment_autoscorer import _sentiment_label

LABELS = ("positive", "neutral", "negative")
SNIPPET_CHARS = 200


def is_held_out(key, share: float) -> bool:
    """Whether the row of ``key`` is in the held-out share: the same answer at every run."""
    return int(hashlib.sha1(str(key).encode("utf-8")).hexdigest()[:8], 16) / 0x100000000 < share


def thresholds(spec: dict) -> list[float]:
    count = int(round((spec["to"] - spec["from"]) / spec["step"]))
    return [round(spec["from"] + i * spec["step"], 4) for i in range(count + 1)]


def _correlation(xs: list[float], ys: list[float]) -> float | None:
    try:
        return round(statistics.correlation(xs, ys), 4)
    except statistics.StatisticsError:  # fewer than two rows, or one side is constant
        return None


def _decided(rows: list[dict], threshold: float) -> list[tuple[dict, object]]:
    votes = ((row, vote_on_references(row["refs"], threshold)) for row in rows)
    return [(row, vote) for row, vote in votes if vote is not None]


def figures(rows: list[dict], threshold: float) -> dict:
    """Agreement of the reference vote with the model's score of ``rows`` at ``threshold``."""
    decided = _decided(rows, threshold)
    agree = sum(1 for row, vote in decided if _sentiment_label(vote.valence) == row["label"])
    return {
        "rows": len(rows),
        "decided": len(decided),
        "undecided_share": round(1 - len(decided) / len(rows), 4) if rows else None,
        "label_agreement": round(agree / len(decided), 4) if decided else None,
        "valence_correlation": _correlation(
            [row["valence"] for row, _ in decided], [vote.valence for _, vote in decided],
        ),
    }


def passes(found: dict, marks: dict) -> bool:
    return (
        found["label_agreement"] is not None
        and found["valence_correlation"] is not None
        and found["label_agreement"] >= marks["label_agreement"]
        and found["valence_correlation"] >= marks["valence_correlation"]
        and found["undecided_share"] <= marks["undecided_share"]
    )


def choose_threshold(rows: list[dict], candidates: list[float], marks: dict) -> float | None:
    """The candidate that agrees best with the model while leaving few enough undecided.

    The lowest of equals. None when no candidate leaves few enough undecided.
    """
    best, best_agreement = None, -1.0
    for candidate in candidates:
        found = figures(rows, candidate)
        if found["label_agreement"] is None or found["undecided_share"] > marks["undecided_share"]:
            continue
        if found["label_agreement"] > best_agreement:
            best, best_agreement = candidate, found["label_agreement"]
    return best


def _disagreements(rows: list[dict], threshold: float, limit: int) -> list[dict]:
    listed = []
    for row, vote in _decided(rows, threshold):
        label = _sentiment_label(vote.valence)
        if label != row["label"]:
            listed.append({
                "message_id": row["id"],
                "text": row["text"][:SNIPPET_CHARS],
                "model": {"label": row["label"], "valence": row["valence"]},
                "references": {"label": label, "valence": vote.valence},
            })
    return listed[:limit]


def calibrate(rows: list[dict], spec: dict) -> dict:
    """Choose the threshold on the rows not held out and check it on those held out."""
    held = [row for row in rows if is_held_out(row["id"], spec["holdout_share"])]
    fit = [row for row in rows if not is_held_out(row["id"], spec["holdout_share"])]
    marks = spec["pass_marks"]
    threshold = choose_threshold(fit, thresholds(spec["thresholds"]), marks)
    chosen = threshold is not None
    held_out = figures(held, threshold) if chosen and held else None
    return {
        "threshold": threshold,
        "calibration": figures(fit, threshold) if chosen else {"rows": len(fit)},
        "held_out": held_out or {"rows": len(held)},
        "pass_marks": marks,
        "passed": bool(held_out) and passes(held_out, marks),
        "disagreements": _disagreements(held, threshold, spec["hand_check"]) if chosen else [],
    }


async def scored_by_model(db, sample: int) -> list[dict]:
    """Messages the model scored with its label and valence: newest first, the same number per label."""
    per_label = -(-sample // len(LABELS))
    rows: list[dict] = []
    for label in LABELS:
        stmt = (
            select(SentimentEvent.message_id, SentimentEvent.valence, SessionMessage.content)
            .join(SessionMessage, SessionMessage.id == SentimentEvent.message_id)
            .where(SentimentEvent.metadata_json["method"].astext == "llm")
            .where(SentimentEvent.sentiment_label == label)
            .order_by(SentimentEvent.created_at.desc())
            .limit(per_label)
        )
        rows += [
            {"id": str(message_id), "label": label, "valence": float(valence), "text": content or ""}
            for message_id, valence, content in (await db.execute(stmt)).all()
        ]
    return rows


async def run(db, classifier, settings: dict, sample: int | None = None) -> dict:
    """The calibration report of the stored scores; a message that gets no vector is counted, not used."""
    spec = settings["calibration"]
    rows = await scored_by_model(db, min(sample or spec["sample"], spec["sample"]))
    usable = []
    for row in rows:
        try:
            row["refs"] = await asyncio.wait_for(
                classifier.nearest(row["text"]), timeout=settings["scorer"]["semantic_timeout_seconds"],
            )
            usable.append(row)
        except Exception:
            continue
    report = calibrate(usable, spec)
    report.update(rows=len(rows), not_embedded=len(rows) - len(usable))
    return report
