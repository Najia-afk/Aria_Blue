"""What the owner changed on the Models page, brought to the code that runs the models.

``aria_models/models.yaml`` and the setup of the installation are the defaults. A row of
``aria_engine.llm_models`` that was edited or added in the app, and the choices in
``aria_engine.config`` (key ``model_choices``: primary, sentiment, fallbacks and when they step in) are laid over them.
Every process that sends model requests reads them here at its start and on a timer, so a change
takes effect without a restart. A database that cannot be read leaves what stands.

The LiteLLM service has its routes from a file made of the catalog. A model whose route was added
or changed in the app is registered there under a name of its own (``app-<id>``): the route of the
file stays as it is, and taking the change back needs nothing more than forgetting that name.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from aria_engine.env import env
from aria_models import loader

logger = logging.getLogger("aria.engine.catalog_overlay")

CHOICES_KEY = "model_choices"
SERVICE_PREFIX = "app-"
ADDED = "added_in_app"  # llm_models.extra: the row is no copy of a catalog entry
KIND = "kind"           # llm_models.extra of an added row: "image" for a model that draws
REFRESH_SECONDS = 30.0
_configs: list[Any] = []
_routes_lock = asyncio.Lock()
_unwanted_since: dict[str, float] = {}
_last_problem = ""


def follow(config: Any) -> None:
    """Keep ``default_model`` of an EngineConfig equal to the primary of the catalog in force."""
    if config not in _configs:
        _configs.append(config)


def row_fields(row: Any) -> dict[str, Any]:
    """A row of llm_models as the fields of a catalog entry."""
    params = {"model": row.litellm_model, "api_base": row.litellm_api_base, "api_key": row.litellm_api_key}
    return {
        "name": row.name, "provider": row.provider, "tier": row.tier,
        "reasoning": bool(row.reasoning), "vision": bool(row.vision), "tool_calling": bool(row.tool_calling),
        # The box "Vision" of the Models page decides: a row may still hold the kinds from before it was ticked.
        "input": loader.with_images(row.input_types, bool(row.vision)), "contextWindow": row.context_window, "maxTokens": row.max_tokens,
        "cost": {"input": float(row.cost_input or 0), "output": float(row.cost_output or 0),
                 "cacheRead": float(row.cost_cache_read or 0), "cacheWrite": 0},
        "enabled": bool(row.enabled), "routeSkill": row.route_skill or "litellm", "aliases": list(row.aliases or []),
        "litellm": {key: value for key, value in params.items() if value},
    }


def is_added(row: Any) -> bool:
    return bool((row.extra or {}).get(ADDED))


def kind_of(row: Any, base: dict[str, Any] | None = None) -> str:
    """What a row is: chat, image or embedding. An added row says it itself, the catalog says it of the others."""
    return str((row.extra or {}).get(KIND) or ((base or {}).get(row.id) or {}).get("type") or "chat")


def own_route(row: Any, base: dict[str, Any]) -> bool:
    """Whether the row needs a route of its own at the LiteLLM service: added, or another address or key."""
    if is_added(row):
        return bool(row.litellm_model)
    stated = (base.get(row.id) or {}).get("litellm") or {}
    return any((getattr(row, f"litellm_{key}") or "") != (stated.get(key) or "") for key in ("model", "api_base", "api_key"))


def _shared_account(row: Any, base: dict[str, Any]) -> dict[str, Any]:
    """What an added model shares with the catalog models of the same provider account: its label, and its free quota.

    Another free model of OpenRouter draws on the same requests of the day. One with an address or a key of
    its own, or one that costs money, does not.
    """
    provider = (row.litellm_model or "").split("/", 1)[0]
    paid = row.tier == "paid" or float(row.cost_input or 0) + float(row.cost_output or 0) > 0
    for entry in base.values():
        stated = entry.get("litellm") or {}
        if (provider and str(stated.get("model") or "").split("/", 1)[0] == provider
                and not row.litellm_api_base and not stated.get("api_base")
                and (row.litellm_api_key or stated.get("api_key")) == stated.get("api_key")):
            return {"provider_label": entry.get("provider_label") or row.provider,
                    **({"retry_policy": entry["retry_policy"]} if entry.get("retry_policy") and not paid else {})}
    return {"provider_label": row.provider}


def _another_provider(row: Any, base: dict[str, Any]) -> bool:
    """Whether an edited catalog model now lives somewhere else than the catalog says."""
    stated = (base.get(row.id) or {}).get("litellm") or {}
    return ((row.litellm_api_base or "") != (stated.get("api_base") or "")
            or (row.litellm_model or "").split("/", 1)[0] != str(stated.get("model") or "").split("/", 1)[0])


def build(rows: list[Any], choices: dict[str, Any] | None, base: dict[str, Any]) -> dict[str, Any]:
    """The overlay for aria_models.loader.set_overlay(). ``base``: the models of the catalog without the app."""
    models: dict[str, Any] = {}
    for row in rows:
        if not row.app_managed or (row.id not in base and not is_added(row)):
            continue
        fields = row_fields(row)
        if own_route(row, base):
            fields["serviceName"] = SERVICE_PREFIX + row.id
            # All three, empty or not: the key of the file must never go to the address of the row.
            fields["litellm"] = {"model": row.litellm_model, "api_base": row.litellm_api_base, "api_key": row.litellm_api_key}
        if is_added(row):
            fields |= _shared_account(row, base)
            if kind_of(row) == loader.IMAGE:
                fields["type"] = loader.IMAGE
        elif _another_provider(row, base):
            fields |= {"provider_label": row.provider, "retry_policy": {}}
        models[row.id] = fields
    overlay: dict[str, Any] = {"models": models} if models else {}
    for name in ("primary", "sentiment", "fallbacks", *loader.ROUTING_CHOICES):
        if (choices or {}).get(name) is not None:
            overlay[name] = choices[name]
    return overlay


async def _read(db_engine: Any) -> tuple[list[Any], dict[str, Any]]:
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession
    from db.models import EngineConfigEntry, LlmModelEntry

    async with AsyncSession(db_engine, expire_on_commit=False) as db:
        rows = (await db.execute(select(LlmModelEntry).where(LlmModelEntry.app_managed.is_(True)))).scalars().all()
        stored = await db.get(EngineConfigEntry, CHOICES_KEY)
        return list(rows), dict(stored.value or {}) if stored is not None else {}


async def refresh(db_engine: Any) -> bool:
    """Read the changes and give them to this process; True when something changed. Never raises."""
    try:
        rows, choices = await _read(db_engine)
        changed = loader.set_overlay(build(rows, choices, loader.load_base_catalog()["models"]))
        primary = loader.get_primary_model()
        for config in _configs:
            if primary and config.default_model != primary:
                config.default_model = primary
        if changed:
            logger.info("Model catalog changed in the app: primary %s", primary)
        return changed
    except Exception as exc:
        logger.warning("Model changes of the app not read, the catalog stands as it was: %s", exc)
        return False


async def keep_fresh(db_engine: Any, *, routes: bool = False, changed: Callable[[], Awaitable[Any]] | None = None) -> None:
    """Refresh on a timer until cancelled: another process may have made the change.

    ``routes``: this process also keeps the routes of the LiteLLM service equal to the rows, so a service
    that was away gets them when it is back. ``changed`` is awaited after a change (agents hold their model).
    """
    while True:
        if routes:
            await register_routes(db_engine)
        await asyncio.sleep(REFRESH_SECONDS)
        if await refresh(db_engine) and changed is not None:
            try:
                await changed()
            except Exception as exc:
                logger.warning("The model change did not reach everything: %s", exc)


# ── Routes at the LiteLLM service ────────────────────────────────────────────

def _route(row: Any, mode: str = "chat") -> dict[str, Any]:
    params = row_fields(row)["litellm"]
    if str(params.get("model") or "").startswith("os.environ/"):  # the service resolves addresses and keys, not this one
        params["model"] = env(params["model"].split("/", 1)[1]) or params["model"]
    prices = {f"{side}_cost_per_token": float(getattr(row, f"cost_{side}") or 0) / 1_000_000 for side in ("input", "output")}
    if row.tier != "paid" or any(prices.values()):  # without a price the service makes one up, and it counts as money spent
        params.update(prices)
    if mode == loader.IMAGE:  # the service gives up after ten minutes by itself, and a second try would draw twice
        mode = "image_generation"
        params.update(timeout=loader.get_picture_settings("make")["timeout_seconds"], max_retries=0)
    mark = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
    return {
        "model_name": SERVICE_PREFIX + row.id,
        "litellm_params": params,
        "model_info": {"id": f"{SERVICE_PREFIX}{row.id}-{mark}", "mode": mode},
    }


async def register_routes(db_engine: Any) -> dict[str, Any]:
    """Make the app's routes at the LiteLLM service equal to the rows. Returns {added, removed, error}.

    A name nobody wants any more stays for two refreshes: the engine may still use it that long.
    """
    async with _routes_lock:
        return await _register(db_engine)


async def _register(db_engine: Any) -> dict[str, Any]:
    global _last_problem
    import httpx

    done: dict[str, Any] = {"added": [], "removed": [], "error": ""}
    try:
        rows, _ = await _read(db_engine)
        base = loader.load_base_catalog()["models"]
        wanted = {route["model_info"]["id"]: route for route in
                  (_route(row, kind_of(row, base)) for row in rows if own_route(row, base) and (row.id in base or is_added(row)))}
        service = (env("LITELLM_URL") or "").rstrip("/").removesuffix("/v1")
        headers = {"Authorization": f"Bearer {env('LITELLM_MASTER_KEY')}"}
        async with httpx.AsyncClient(base_url=service, headers=headers, timeout=20.0) as client:
            answer = await client.get("/model/info")
            answer.raise_for_status()
            there = {str((m.get("model_info") or {}).get("id")): str(m["model_name"]) for m in answer.json().get("data") or []
                     if str(m.get("model_name", "")).startswith(SERVICE_PREFIX)}
            for route_id in sorted(set(wanted) - set(there)):
                (await client.post("/model/new", json=wanted[route_id])).raise_for_status()
                done["added"].append(wanted[route_id]["model_name"])
            unwanted, names, now = set(there) - set(wanted), {route["model_name"] for route in wanted.values()}, time.monotonic()
            for route_id in set(_unwanted_since) - unwanted:
                del _unwanted_since[route_id]
            for route_id in sorted(unwanted):
                # The old address of a name that is in use would get half of its requests: it goes at once.
                if there[route_id] not in names and now - _unwanted_since.setdefault(route_id, now) < 2 * REFRESH_SECONDS:
                    continue
                (await client.post("/model/delete", json={"id": route_id})).raise_for_status()
                done["removed"].append(route_id)
    except httpx.HTTPStatusError as exc:
        done["error"] = f"the LiteLLM service answered HTTP {exc.response.status_code}"
    except Exception as exc:
        done["error"] = f"the LiteLLM service could not be asked ({type(exc).__name__})"
    if done["error"] and done["error"] != _last_problem:
        logger.warning("Routes of the app's models not registered, asked again every %d s: %s", REFRESH_SECONDS, done["error"])
    _last_problem = done["error"]
    return done
