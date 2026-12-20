"""Provider balance endpoints — provider definitions and balances come from models.yaml."""

import asyncio
import logging
import os

import httpx
from fastapi import APIRouter
from aria_models.loader import load_catalog

router = APIRouter(tags=["Providers"])
logger = logging.getLogger("aria.api.providers")


async def _fetch_catalog_provider(provider_id: str, provider: dict) -> dict:
    """Fetch a balance for a named provider entry in models.yaml."""
    balance_url = str(provider.get("balance_url") or "")
    api_key_env = str(provider.get("balance_api_key_env") or "")
    display = str(provider.get("name") or provider_id)
    if provider.get("status"):
        return {"provider": display, "status": str(provider["status"])}
    if not balance_url:
        return {"provider": display, "status": "not_configured"}
    api_key = os.getenv(api_key_env) if api_key_env else ""
    if not api_key:
        return {"provider": display, "status": "not_configured"}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(balance_url, headers={"Authorization": f"Bearer {api_key}"})
            if resp.status_code != 200:
                return {"provider": display, "status": "error", "code": resp.status_code}
            data = resp.json()
            payload = data.get("data") if isinstance(data, dict) else None
            payload = payload if isinstance(payload, dict) else data if isinstance(data, dict) else {}
            result = {"provider": display, "status": "ok"}
            for name in ("available", "available_balance", "remaining", "voucher", "voucher_balance",
                         "cash", "cash_balance", "limit", "usage", "currency"):
                if name in payload:
                    result[name] = payload[name]
            if "available" not in result and "available_balance" in result:
                result["available"] = result["available_balance"]
            if "remaining" not in result and "available" in result:
                result["remaining"] = result["available"]
            result.setdefault("currency", "USD")
            return result
    except Exception as exc:
        logger.warning("Provider balance check failed for %s: %s", provider_id, exc)
        return {"provider": display, "status": "error", "error": str(exc)[:100]}


@router.get("/providers/balances")
async def api_provider_balances():
    catalog = load_catalog()
    provider_entries = (catalog.get("providers") or {}) if isinstance(catalog, dict) else {}
    configured = [
        (provider_id, provider)
        for provider_id, provider in provider_entries.items()
        if provider_id != "litellm" and isinstance(provider, dict)
    ]
    results = await asyncio.gather(
        *[_fetch_catalog_provider(provider_id, provider) for provider_id, provider in configured],
        return_exceptions=True,
    )
    balances = {}
    for (provider_id, provider), result in zip(configured, results):
        balances[provider_id] = result if isinstance(result, dict) else {
            "provider": str(provider.get("name") or provider_id),
            "status": "error",
            "error": str(result)[:100],
        }
    if "local" not in balances:
        balances["local"] = {"provider": "Local", "status": "free", "note": "No cost - runs on local hardware"}
    return balances
