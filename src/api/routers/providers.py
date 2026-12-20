"""Provider balance endpoints — provider URLs and catalog model/task definitions."""

import asyncio
import logging
import os

import httpx
from fastapi import APIRouter
from aria_models.loader import get_model_entry, get_provider_label, get_task_model, load_catalog

router = APIRouter(tags=["Providers"])
logger = logging.getLogger("aria.api.providers")


async def _fetch_paid_balance() -> dict:
    """Fetch the configured paid catalog provider balance with a 5s timeout."""
    catalog = load_catalog()
    paid_model = get_task_model("moonshot_default", catalog)
    entry = get_model_entry(paid_model, catalog) or {}
    provider = get_provider_label(paid_model, catalog)
    display = str(entry.get("name") or provider).split(" ", 1)[0] or provider
    balance_url = entry.get("balance_url")
    if not balance_url:
        return {"provider": display, "status": "not_configured"}
    api_key_ref = str((entry.get("litellm") or {}).get("api_key") or "")
    api_key_env = api_key_ref.split("/", 1)[1] if api_key_ref.startswith("os.environ/") else ""
    api_key = os.getenv(api_key_env) if api_key_env else ""
    if not api_key:
        return {"provider": display, "status": "not_configured"}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            headers = {"Authorization": f"Bearer {api_key}"}
            resp = await client.get(balance_url, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "provider": display,
                    "available": data.get("data", {}).get("available_balance", 0),
                    "voucher": data.get("data", {}).get("voucher_balance", 0),
                    "cash": data.get("data", {}).get("cash_balance", 0),
                    "currency": data.get("data", {}).get("currency", "USD"),
                    "status": "ok",
                }
            return {"provider": display, "status": "error", "code": resp.status_code}
    except Exception as e:
        logger.warning("Paid provider balance check failed: %s", e)
        return {"provider": display, "status": "error", "error": str(e)[:100]}


async def _fetch_openrouter_balance() -> dict:
    """Fetch the configured free/provider balance with a 5s timeout."""
    catalog = load_catalog()
    allowance = catalog.get("allowance") or {}
    balance_url = allowance.get("balance_url")
    api_key_env = allowance.get("balance_api_key_env")
    api_key = os.getenv(api_key_env) if api_key_env else ""
    provider_name = get_provider_label(get_task_model("primary", catalog), catalog).title()
    if not balance_url:
        return {"provider": provider_name, "status": "not_configured"}
    if not api_key:
        return {"provider": provider_name, "status": "free_tier", "note": "Using catalog free models"}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            headers = {"Authorization": f"Bearer {api_key}"}
            resp = await client.get(balance_url, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                limit_val = data.get("data", {}).get("limit")
                usage_val = data.get("data", {}).get("usage") or 0
                remaining = (limit_val - usage_val) if limit_val is not None else (-usage_val if usage_val > 0 else 0)
                return {
                    "provider": provider_name,
                    "limit": limit_val,
                    "usage": usage_val,
                    "remaining": remaining,
                    "is_free_tier": limit_val is None,
                    "currency": "USD",
                    "status": "ok",
                }
            return {"provider": provider_name, "status": "error", "code": resp.status_code}
    except Exception as e:
        logger.warning("Catalog free-provider health check failed: %s", e)
        return {"provider": provider_name, "status": "error", "error": str(e)[:100]}


@router.get("/providers/balances")
async def api_provider_balances():
    # Fetch all provider balances in parallel (5s timeout each)
    catalog = load_catalog()
    paid_result, openrouter_result = await asyncio.gather(
        _fetch_paid_balance(),
        _fetch_openrouter_balance(),
        return_exceptions=True,
    )

    balances = {}
    paid_model = get_task_model("moonshot_default", catalog)
    paid_provider = get_provider_label(paid_model, catalog)
    paid_entry = get_model_entry(paid_model, catalog) or {}
    paid_display = str(paid_entry.get("name") or paid_provider).split(" ", 1)[0] or paid_provider
    balances[paid_provider] = paid_result if isinstance(paid_result, dict) else {
        "provider": paid_display, "status": "error", "error": str(paid_result)[:100]
    }
    free_model = get_task_model("primary", catalog)
    free_provider = get_provider_label(free_model, catalog)
    balances[free_provider] = openrouter_result if isinstance(openrouter_result, dict) else {
        "provider": free_provider, "status": "error", "error": str(openrouter_result)[:100]
    }
    balances["local"] = {
        "provider": "Local (MLX/Ollama)",
        "status": "free",
        "note": "No cost - runs on local hardware",
    }
    return balances
