"""What is off for want of a local model (U-6), and what a new instance has left to set up (U-11).

GET /health/degraded answers the line the dashboard shows at the top of every page. It reads what
the one embedding function last saw; before that function's first request it asks the local model
server for its health path. No model is called.

GET /health/setup answers which page has nothing to show yet and the set-up checklist. Its first
step is the report `aria_doctor.py check --report` leaves in the instance directory: one file that
each run of the doctor replaces. The route writes nothing.
"""
import asyncio
import json
import logging
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy import literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine import embeddings
from config import ARIA_INSTANCE_PATH, SERVICE_URLS
from db.models import ActivityLog, EngineChatSession, Goal
from deps import get_db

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


# ── U-11: the first-run guide ────────────────────────────────────────────────

DOCTOR_REPORT_NAME = "doctor_report.json"
REPORT_MAX_BYTES = 65536
FAILED_NAMES_SHOWN = 5
# The stores a page shows; a page with none of their rows has an empty state.
LOOKED_AT = {"conversations": EngineChatSession, "activities": ActivityLog, "goals": Goal}


def read_doctor_report(instance_path: str) -> dict | None:
    """The doctor's last report, or None: no instance directory, no report, or one that cannot be read."""
    if not instance_path:
        return None
    path = Path(instance_path) / DOCTOR_REPORT_NAME
    try:
        if not path.is_file() or path.stat().st_size > REPORT_MAX_BYTES:
            return None
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    counts = report.get("counts") if isinstance(report, dict) else None
    if not isinstance(counts, dict) or not all(type(counts.get(verdict)) is int for verdict in ("FAIL", "WARN")):
        return None
    return report


def _step(step_id: str, label: str, done: bool | None, detail: str = "", href: str = "") -> dict:
    """One line of the checklist. ``done`` is None for a step the server cannot tick."""
    return {"id": step_id, "label": label, "done": done, "detail": detail, "href": href}


def _doctor_step(report: dict | None, instance_path: str) -> dict:
    label = "The settings file passes the doctor"
    if report is None:
        command = f"python3 scripts/aria_doctor.py check --report instance/{DOCTOR_REPORT_NAME}"
        return _step("doctor", label, None, f"no report yet: on the host, run {command}" if instance_path else
                     "the API has no instance directory (ARIA_INSTANCE_PATH): on the host, run make doctor")
    counts, findings = report["counts"], report.get("findings")
    failed = [str(row.get("name", ""))[:60] for row in findings if isinstance(row, dict) and row.get("verdict") == "FAIL"] \
        if isinstance(findings, list) else []
    names = f" ({', '.join(failed[:FAILED_NAMES_SHOWN])})" if failed else ""
    checked = str(report.get("checked_at") or "at an unknown time")[:20]
    return _step("doctor", label, counts["FAIL"] == 0, f"{counts['FAIL']} FAIL{names}, {counts['WARN']} WARN, checked {checked}")


def setup_steps(report: dict | None, state: dict, has_conversations: bool | None, instance_path: str) -> list[dict]:
    """The set-up checklist, in the order a new operator meets it. Every text is written here."""
    return [
        _doctor_step(report, instance_path),
        _step("local_models", "The local embedding model answers", {"on": True, "off": False}.get(state["state"]),
              state["reason"] or "it answered the last request", "/services"),
        _step("allowance", "You have seen what a day of work may spend", None,
              "the daily allowance and how it is shared, before the first job runs", "/operations/allowance/"),
        _step("jobs", "The jobs you want are switched on", None, "every scheduled job and its switch", "/operations/cron/"),
        _step("first_conversation", "You have said hello", has_conversations, "", "/chat/"),
    ]


def _none_of(*has: bool | None) -> bool | None:
    """True when every store is known to hold nothing; None when that cannot be said."""
    if any(has):
        return False
    return None if any(value is None for value in has) else True


def setup_answer(report: dict | None, state: dict, has: dict, instance_path: str) -> dict:
    """The answer of GET /health/setup. ``empty`` names the pages that have nothing to show yet."""
    return {
        "empty": {"home": _none_of(has["conversations"], has["activities"]), "work": _none_of(has["goals"])},
        "steps": setup_steps(report, state, has["conversations"], instance_path),
    }


async def _has_rows(db: AsyncSession, model) -> bool | None:
    """Whether the store holds a row; None when it cannot be looked at."""
    try:
        return (await db.execute(select(literal(1)).select_from(model).limit(1))).first() is not None
    except Exception as exc:
        logger.warning("Set-up status could not look at %s: %s", getattr(model, "__tablename__", model), exc)
        return None


@router.get("/health/setup")
async def setup(db: AsyncSession = Depends(get_db)):
    """Which page has nothing to show yet, and what is left to set up."""
    has = {name: await _has_rows(db, model) for name, model in LOOKED_AT.items()}
    return setup_answer(read_doctor_report(ARIA_INSTANCE_PATH), await embeddings_state(), has, ARIA_INSTANCE_PATH)
