"""
Daily allowance — read route (S-147).

    GET /api/engine/allowance — the numbers of the allowance, as the line in a cycle prompt gives them

The numbers are computed for each request from today's usage rows and from the counter the provider
reports (aria_engine/allowance.py). Nothing is written. The scheduler asks this route before it
starts a cycle of the agent's own class; the agent reads it with api_client__get_allowance.
"""
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter

from aria_engine.allowance import UNREAD

logger = logging.getLogger("aria.api.engine_allowance")

router = APIRouter(prefix="/engine", tags=["Allowance"])

_gateway: Any = None


def configure_allowance(gateway: Any) -> None:
    """Give the route the gateway whose allowance it reads. Called once at startup (src/api/main.py)."""
    global _gateway
    _gateway = gateway


def _readable(value: Any, key: str = "") -> Any:
    """The numbers as JSON: every instant (a key ending in ``_at``) as an ISO time in UTC."""
    if isinstance(value, dict):
        return {name: _readable(item, str(name)) for name, item in value.items()}
    if key.endswith("_at") and isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return value


@router.get("/allowance")
async def get_allowance() -> dict:
    """What is the agent's now and today, the two reserves, and whether a cycle of its class would start.

    An allowance that cannot be read is answered as such, with ``start: true``: nothing is skipped
    or refused because of it.
    """
    try:
        numbers = await _gateway.allowance.snapshot(refresh=True)
        numbers.pop("refusal", None)  # the text of a request that is not sent belongs to that request
        return _readable(numbers)
    except Exception as exc:
        logger.warning("Allowance not read: %s", exc)
        return {"enforce": False, "basis": "unread", "start": True, "skip_text": "", "text": UNREAD}
