"""
Daily allowance — read route (S-147), and the operator's way out of a quota block (S-146).

    GET    /api/engine/allowance                — the numbers of the allowance, as the line in a cycle prompt gives them
    GET    /api/engine/allowance/hours          — the requests of the last hours by model, and which were not answered
    DELETE /api/engine/quota-block/{quota_key}  — end the gateway's quota block now (admin key)

The numbers are computed for each request from today's usage rows and from the counter the provider
reports (aria_engine/allowance.py). The read route writes nothing. The scheduler asks it before it
starts a cycle of the agent's own class; the agent reads it with api_client__get_allowance.
"""
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from aria_engine.allowance import UNREAD

logger = logging.getLogger("aria.api.engine_allowance")

router = APIRouter(prefix="/engine", tags=["Allowance"])
# Ending a block lets requests reach the provider again: main.py mounts this router with the admin key.
admin_router = APIRouter(prefix="/engine", tags=["Allowance"])

_gateway: Any = None


def configure_allowance(gateway: Any) -> None:
    """Give the route the gateway whose allowance it reads. Called once at startup (src/api/main.py)."""
    global _gateway
    _gateway = gateway


def provider_keys() -> list[dict[str, Any]]:
    """Which provider refuses its key, as the gateway of this process knows it; [] before the gateway runs."""
    return _gateway.provider_keys() if _gateway is not None else []


def _readable(value: Any, key: str = "") -> Any:
    """The numbers as JSON: every instant (a key ending in ``_at`` or ``_until``) as an ISO time in UTC."""
    if isinstance(value, dict):
        return {name: _readable(item, str(name)) for name, item in value.items()}
    if key.endswith(("_at", "_until")) and isinstance(value, (int, float)):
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


@router.get("/allowance/hours")
async def get_allowance_hours(hours: int = Query(default=24, ge=1, le=168)) -> dict:
    """The requests of the last hours, hour by hour: which model was asked, for whom, and whether it answered."""
    from aria_models.loader import get_model_display_name

    if _gateway is None:
        raise HTTPException(status_code=503, detail="The gateway does not run yet")
    rows = await _gateway.allowance.hours(back=hours)
    return {"hours": hours, "rows": [_readable(row) for row in rows],
            "names": {name: get_model_display_name(name) for name in sorted({row["model"] for row in rows})}}


@admin_router.delete("/quota-block/{quota_key}")
async def clear_quota_block(quota_key: str) -> dict:
    """End the gateway's block on a quota key now: the operator's way out of a block that is wrong.

    A block also ends by itself, at the provider's reset or as soon as the provider's counter shows
    requests remaining. 404 for a key no catalog model draws on.
    """
    if _gateway is None or not _gateway._quota_policy(quota_key):
        raise HTTPException(status_code=404, detail=f"No catalog model draws on the quota {quota_key!r}")
    stood = await _gateway.clear_quota_block(quota_key, by="operator")
    return {"quota_key": quota_key, "cleared": stood}
