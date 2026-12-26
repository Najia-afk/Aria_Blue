"""
LLM Models CRUD Router — manage the model catalog stored in ``llm_models`` DB.

Endpoints:
  GET    /models/db                — list all models (with filtering)
  GET    /models/db/{model_id}     — get one model
  POST   /models/db                — create a new model
  PUT    /models/db/{model_id}     — update a model
  DELETE /models/db/{model_id}     — delete a model
  POST   /models/db/sync           — re-sync from models.yaml → DB; ?model_id= resets one row to the catalog
  GET    /models/choices           — which model does the general work, the sentiment, and the fallbacks
  PUT    /models/choices           — change them; {"reset": true} goes back to the catalog
  POST   /models/db/{model_id}/test — one short question through the LiteLLM service

A change is in force at once in this process and within half a minute in the engine
(aria_engine/catalog_overlay.py). A model added here gets its route at the LiteLLM service.
"""
import logging
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine.catalog_overlay import ADDED, KIND, is_added, kind_of

logger = logging.getLogger("aria.api.models_crud")

router = APIRouter(tags=["Models DB"])

NO_KEY = "none"  # what the owner types for a server that asks for no key


# ── Pydantic Schemas ─────────────────────────────────────────────────────────

class ModelCreate(BaseModel):
    # A slash would read as "provider/model" everywhere else, and the request would leave the LiteLLM service.
    id: str = Field(..., min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    name: str = Field(..., min_length=1, max_length=300)
    provider: str = Field(default="litellm", max_length=50)
    tier: str = Field(default="free", max_length=30)
    reasoning: bool = False
    vision: bool = False
    tool_calling: bool = False
    input_types: list[str] = Field(default=["text"])
    context_window: int = Field(default=8192, ge=1)
    max_tokens: int = Field(default=4096, ge=1)
    cost_input: float = 0.0
    cost_output: float = 0.0
    cost_cache_read: float = 0.0
    litellm_model: str | None = None
    litellm_api_key: str | None = None
    litellm_api_base: str | None = None
    route_skill: str | None = None
    aliases: list[str] = Field(default_factory=list)
    enabled: bool = True
    sort_order: int = 100
    extra: dict = Field(default_factory=dict)
    kind: Literal["chat", "image"] = "chat"  # image: it draws, through POST /v1/images/generations


class ModelUpdate(BaseModel):
    name: str | None = None
    provider: str | None = None
    tier: str | None = None
    reasoning: bool | None = None
    vision: bool | None = None
    tool_calling: bool | None = None
    input_types: list[str] | None = None
    context_window: int | None = None
    max_tokens: int | None = None
    cost_input: float | None = None
    cost_output: float | None = None
    cost_cache_read: float | None = None
    litellm_model: str | None = None
    litellm_api_key: str | None = None
    litellm_api_base: str | None = None
    route_skill: str | None = None
    aliases: list[str] | None = None
    enabled: bool | None = None
    sort_order: int | None = None
    extra: dict | None = None
    kind: Literal["chat", "image"] | None = None  # of a model that was added in the app


class ModelResponse(BaseModel):
    id: str
    name: str
    provider: str
    tier: str
    reasoning: bool
    vision: bool
    tool_calling: bool
    input_types: list[str]
    context_window: int
    max_tokens: int
    cost_input: float
    cost_output: float
    cost_cache_read: float
    litellm_model: str | None
    litellm_api_key_set: bool  # never expose raw key, just flag
    litellm_api_base: str | None
    route_skill: str | None
    aliases: list[str]
    enabled: bool
    sort_order: int
    app_managed: bool = False
    added: bool = False      # made in the app; the catalog knows nothing of it
    in_use_for: list[str] = []  # primary, sentiment, embedding, image, fallback
    kind: str = "chat"       # chat, image or embedding
    extra: dict
    created_at: str | None
    updated_at: str | None
    problem: str = ""        # saved, but the LiteLLM service has not got the route yet


# ── Helpers ──────────────────────────────────────────────────────────────────

async def _get_db():
    try:
        from db import AsyncSessionLocal
    except ImportError:
        from .db import AsyncSessionLocal
    async with AsyncSessionLocal() as db:
        yield db


def _dt_iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    dt = value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat()


def _used_for(model_id: str) -> list[str]:
    """What the catalog in force sends to this model."""
    from aria_models.loader import get_embedding_model, get_fallback_chain, get_image_model, get_primary_model, get_task_model

    return [use for use, there in (
        ("primary", model_id == get_primary_model()), ("sentiment", model_id == get_task_model("sentiment")),
        ("embedding", model_id == get_embedding_model()), ("image", model_id == get_image_model()),
        ("fallback", any(item["model"].split("/", 1)[-1] == model_id for item in get_fallback_chain())),
    ) if there]


async def _in_force(request: Request | None = None) -> str:
    """Bring a change to the gateway of this process and to the LiteLLM service; returns what went wrong, or ""."""
    from aria_engine import catalog_overlay
    from aria_models.modules import without_model
    from db import async_engine

    lacked = without_model()
    await catalog_overlay.refresh(async_engine)
    registry = getattr(request.app.state, "tool_registry", None) if request is not None else None
    if registry is not None and without_model() != lacked:  # a part has its model now, or lost it: its tools come or go
        import installed_modules
        from db import AsyncSessionLocal
        await installed_modules.wire_agent_skills(registry, AsyncSessionLocal)
    return (await catalog_overlay.register_routes(async_engine))["error"]


def _see_alike(values: dict[str, Any], held: list[str] | None = None) -> dict[str, Any]:
    """``vision`` and ``input_types`` say the same: the one that was given decides, ``vision`` when both were."""
    from aria_models.loader import with_images

    if values.get("vision") is not None:
        values["input_types"] = with_images(values.get("input_types") or held, values["vision"])
    elif values.get("input_types") is not None:
        values["vision"] = "image" in values["input_types"]
    return values


def _place(model: str | None, api_base: str | None) -> tuple[str, str]:
    """Who a request goes to: the server of the address, else the provider named before the slash."""
    from urllib.parse import urlsplit

    base = api_base or ""
    return (model or "").split("/", 1)[0], (urlsplit(base).netloc or base).lower()


def _key_to_keep(typed: str | None) -> str | None:
    """"none" as LiteLLM wants it: its OpenAI client refuses to start without any key."""
    return "not-needed" if (typed or "").strip().lower() == NO_KEY else typed


def _key_is_there(key: str | None) -> bool:
    """Whether there is a key; for a reference to a setting (os.environ/NAME), whether that setting has a value."""
    import os

    return bool(os.environ.get(key.split("/", 1)[1])) if (key or "").startswith("os.environ/") else bool(key)


def _not_in_use(model_id: str) -> None:
    used = [use for use in _used_for(model_id) if use not in ("fallback", "image")]
    if used:
        raise HTTPException(409, f"'{model_id}' does the {', '.join(used)} work now. Choose another model for it first. Nothing was changed.")



def _row_to_response(row, problem: str = "") -> ModelResponse:
    from aria_models.loader import load_catalog

    return ModelResponse(
        kind=kind_of(row, load_catalog().get("models")),
        id=row.id,
        name=row.name,
        provider=row.provider,
        tier=row.tier,
        reasoning=row.reasoning,
        vision=row.vision,
        tool_calling=row.tool_calling,
        input_types=row.input_types or ["text"],
        context_window=row.context_window,
        max_tokens=row.max_tokens,
        cost_input=float(row.cost_input or 0),
        cost_output=float(row.cost_output or 0),
        cost_cache_read=float(row.cost_cache_read or 0),
        litellm_model=row.litellm_model,
        litellm_api_key_set=_key_is_there(row.litellm_api_key),
        litellm_api_base=row.litellm_api_base,
        route_skill=row.route_skill,
        aliases=row.aliases or [],
        enabled=row.enabled,
        sort_order=row.sort_order,
        app_managed=getattr(row, "app_managed", False) or False,
        added=bool((row.extra or {}).get("added_in_app")),
        in_use_for=_used_for(row.id),
        extra=row.extra or {},
        created_at=_dt_iso_utc(row.created_at),
        updated_at=_dt_iso_utc(row.updated_at),
        problem=problem,
    )


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/models/db", response_model=list[ModelResponse])
async def list_models_db(
    provider: str | None = Query(default=None),
    tier: str | None = Query(default=None),
    enabled: bool | None = Query(default=None),
):
    """List all models from DB, with optional filtering."""
    from db.models import LlmModelEntry

    async for db in _get_db():
        q = select(LlmModelEntry).order_by(
            LlmModelEntry.sort_order.asc(),
            LlmModelEntry.name.asc(),
        )
        if provider is not None:
            q = q.where(LlmModelEntry.provider == provider)
        if tier is not None:
            q = q.where(LlmModelEntry.tier == tier)
        if enabled is not None:
            q = q.where(LlmModelEntry.enabled == enabled)

        result = await db.execute(q)
        rows = result.scalars().all()
        return [_row_to_response(r) for r in rows]


@router.get("/models/db/{model_id}", response_model=ModelResponse)
async def get_model_db(model_id: str):
    """Get a single model by ID."""
    from db.models import LlmModelEntry

    async for db in _get_db():
        result = await db.execute(
            select(LlmModelEntry).where(LlmModelEntry.id == model_id)
        )
        row = result.scalar_one_or_none()
        if not row:
            raise HTTPException(404, f"Model '{model_id}' not found")
        return _row_to_response(row)


@router.post("/models/db", response_model=ModelResponse, status_code=201)
async def create_model_db(body: ModelCreate, request: Request = None):
    """Create a new LLM model entry."""
    from db.models import LlmModelEntry

    async for db in _get_db():
        existing = await db.execute(
            select(LlmModelEntry).where(LlmModelEntry.id == body.id)
        )
        if existing.scalar_one_or_none():
            raise HTTPException(409, f"Model '{body.id}' already exists")

        values = body.model_dump()
        given = {name: values[name] for name in ("vision", "input_types") if name in body.model_fields_set}
        values |= _see_alike(given)
        if not values.get("litellm_model"):
            raise HTTPException(422, "litellm_model: say where the model is, as provider/name (openai/<name> with an API base for a server of your own).")
        values["extra"] = {**values["extra"], ADDED: True, KIND: values.pop("kind")}
        values["litellm_api_key"] = _key_to_keep(values.get("litellm_api_key"))
        row = LlmModelEntry(**{**values, "app_managed": True})
        db.add(row)
        await db.commit()
        if problem := await _in_force(request):
            logger.warning("Model %s saved without a route: %s", body.id, problem)
        await db.refresh(row)
        return _row_to_response(row, problem)


@router.put("/models/db/{model_id}", response_model=ModelResponse)
async def update_model_db(model_id: str, body: ModelUpdate, request: Request = None):
    """Update an existing model. Only provided fields are changed."""
    from db.models import LlmModelEntry

    async for db in _get_db():
        result = await db.execute(
            select(LlmModelEntry).where(LlmModelEntry.id == model_id)
        )
        row = result.scalar_one_or_none()
        if not row:
            raise HTTPException(404, f"Model '{model_id}' not found")

        updates = _see_alike(body.model_dump(exclude_unset=True), row.input_types)
        kind = updates.pop("kind", None)
        if updates.get("enabled") is False or (kind == "image" and is_added(row)):
            _not_in_use(model_id)
        moved = _place(updates.get("litellm_model", row.litellm_model), updates.get("litellm_api_base", row.litellm_api_base)) \
            != _place(row.litellm_model, row.litellm_api_base)
        if moved and row.litellm_api_key and not updates.get("litellm_api_key"):
            raise HTTPException(422, "The model moves to another server, and the stored key belongs to the old one. "
                                     f"Type the key of the new server, or \"{NO_KEY}\" when it asks for none. Nothing was changed.")
        if "litellm_api_key" in updates:
            updates["litellm_api_key"] = _key_to_keep(updates["litellm_api_key"])
        if "extra" in updates:
            updates["extra"] = {**(updates["extra"] or {}), **({ADDED: True, KIND: kind_of(row)} if is_added(row) else {})}
        if kind and is_added(row):  # what a catalog model is, the catalog says
            updates["extra"] = {**(updates.get("extra") or row.extra or {}), KIND: kind}
        for k, v in updates.items():
            setattr(row, k, v)
        row.app_managed = True
        row.updated_at = datetime.now(timezone.utc)
        await db.commit()
        problem = await _in_force(request)
        await db.refresh(row)
        return _row_to_response(row, problem)


@router.delete("/models/db/{model_id}")
async def delete_model_db(model_id: str, request: Request = None):
    """Delete a model entry."""
    from db.models import LlmModelEntry

    async for db in _get_db():
        result = await db.execute(
            select(LlmModelEntry).where(LlmModelEntry.id == model_id)
        )
        row = result.scalar_one_or_none()
        if not row:
            raise HTTPException(404, f"Model '{model_id}' not found")
        if not is_added(row):
            raise HTTPException(409, f"'{model_id}' comes from models.yaml and would be back at the next start. Disable it instead. Nothing was changed.")
        _not_in_use(model_id)
        await db.delete(row)
        await db.commit()
        await _in_force(request)
        return {"status": "deleted", "model_id": model_id}


@router.post("/models/db/sync")
async def sync_models_db(force: bool = False, model_id: str | None = Query(default=None, max_length=100), request: Request = None):
    """Re-sync models.yaml → DB (upsert).

    Pass ``?force=true`` to overwrite every edited row, ``?model_id=`` to overwrite that one. A model
    that was added in the app is never touched.
    """
    try:
        from models_sync import sync_models_from_yaml
    except ImportError:
        from .models_sync import sync_models_from_yaml
    try:
        from db import AsyncSessionLocal
    except ImportError:
        from .db import AsyncSessionLocal

    if model_id is not None:
        from db.models import LlmModelEntry
        async with AsyncSessionLocal() as db:
            row = await db.get(LlmModelEntry, model_id)
            if row is None or is_added(row):
                raise HTTPException(404, f"'{model_id}' is no model of models.yaml. Nothing was changed.")
            row.app_managed = False
            await db.commit()
    stats = await sync_models_from_yaml(AsyncSessionLocal, force=force)
    await _in_force(request)
    return {"status": "synced", **stats}


# ── Which model does what ────────────────────────────────────────────────────

class Choices(BaseModel):
    primary: str | None = Field(default=None, max_length=100)
    sentiment: str | None = Field(default=None, max_length=100)
    fallbacks: list[str] | None = Field(default=None, max_length=10)
    stand_in_when: list[str] | None = Field(default=None, description="When the fallbacks step in: quota, key, timeout, error")
    timeout: float | None = Field(default=None, ge=5, le=1800, description="Seconds for one answer of a cloud model")
    retries: int | None = Field(default=None, ge=0, le=5, description="How often a cloud model that was too slow is asked again")
    pause_after: int | None = Field(default=None, ge=1, le=50, description="Failures in a row after which a model is left alone")
    pause_minutes: float | None = Field(default=None, ge=0.5, le=1440, description="The first pause; twice as long each time it fails again")
    pause_max_minutes: float | None = Field(default=None, ge=0.5, le=1440, description="The longest pause")
    reset: bool = False


def _choices_in_force() -> dict[str, Any]:
    from aria_models.loader import ROUTING_CHOICES, active_setup, get_embedding_model, get_fallback_chain, get_primary_model, get_routing_config, get_task_model, list_setups

    setup = active_setup()
    return {
        "primary": get_primary_model(), "sentiment": get_task_model("sentiment"), "embedding": get_embedding_model(),
        "fallbacks": [item["model"].split("/", 1)[-1] for item in get_fallback_chain()],
        **{name: get_routing_config()[name] for name in ROUTING_CHOICES},
        "setup": setup, "setup_title": (list_setups().get(setup) or {}).get("title", setup),
    }


@router.get("/models/choices")
async def read_choices():
    """Which model does what now, and whether that differs from the catalog of this installation."""
    from aria_engine.catalog_overlay import CHOICES_KEY
    from db.models import EngineConfigEntry

    async for db in _get_db():
        row = await db.get(EngineConfigEntry, CHOICES_KEY)
        return {**_choices_in_force(), "changed_in_app": dict(row.value or {}) if row is not None else {}}


@router.put("/models/choices")
async def change_choices(body: Choices, request: Request = None):
    """Choose who does the general work, scores sentiment, or steps in, and when. The embedding model is chosen at
    install: another one lies in another vector space, and what is stored would have to be embedded again."""
    from aria_engine.catalog_overlay import CHOICES_KEY
    from aria_models.loader import STAND_IN_REASONS, get_primary_model, is_chat_model, load_base_catalog, load_catalog
    from db.models import EngineAgentState, EngineConfigEntry
    from routers.agents_crud import _reload_pool

    models, before = load_catalog().get("models", {}), get_primary_model()
    for name in (body.primary, body.sentiment, *(body.fallbacks or [])):
        entry = models.get(name) if name else None
        if name and (not is_chat_model(entry) or not entry.get("enabled", True)):
            raise HTTPException(422, f"'{name}' is no enabled chat model. Nothing was changed.")
    if unknown := set(body.stand_in_when or []) - set(STAND_IN_REASONS):
        raise HTTPException(422, f"No reason to step in: {', '.join(sorted(unknown))}. There are {', '.join(STAND_IN_REASONS)}. Nothing was changed.")
    if body.primary and models[body.primary].get("tool_calling") is not True:
        raise HTTPException(422, f"'{body.primary}' is not marked for tool calling, and Aria works with tools. Nothing was changed.")

    async for db in _get_db():
        row = await db.get(EngineConfigEntry, CHOICES_KEY)
        held = {} if body.reset or row is None else dict(row.value or {})
        held |= body.model_dump(exclude={"reset"}, exclude_none=True)
        if row is None:
            db.add(EngineConfigEntry(key=CHOICES_KEY, value=held, description="Models chosen in the app, over models.yaml", updated_by="owner"))
        else:
            row.value, row.updated_by, row.updated_at = held, "owner", datetime.now(timezone.utc)
        # The agents that ran on the primary go with it; one that was given another model keeps it. In the same
        # transaction: the engine reads its agents again as soon as it sees the choice.
        after = body.primary or (load_base_catalog()["routing"]["primary"].split("/", 1)[-1] if body.reset else before)
        moved = []
        if after != before:
            agents = (await db.execute(select(EngineAgentState))).scalars().all()
            for agent in agents:
                if (agent.model or "").split("/", 1)[-1] == before:
                    agent.model = f"litellm/{after}"
                    moved.append(agent.agent_id)
        await db.commit()
        problem = await _in_force()
        if moved:
            await _reload_pool(request)
        return {**_choices_in_force(), "changed_in_app": held, "agents_moved": moved, "problem": problem}


@router.post("/models/db/{model_id}/test")
async def test_model(model_id: str):
    """One short question to the model, through the LiteLLM service as every request goes. Says what came back."""
    import time

    import httpx
    from aria_engine.env import env
    from aria_models.loader import get_model_entry

    entry = get_model_entry(model_id)
    if entry is None:
        raise HTTPException(404, f"Model '{model_id}' not found, or disabled")
    service, name = (env("LITELLM_URL") or "").rstrip("/").removesuffix("/v1"), entry.get("serviceName") or model_id
    if entry.get("type") == "image":
        from pictures import try_out
        return await try_out(model_id)
    embedding, started = entry.get("type") == "embedding", time.monotonic()
    path, body = ("/v1/embeddings", {"model": name, "input": "hello"}) if embedding else (
        "/v1/chat/completions", {"model": name, "max_tokens": 400, "messages": [{"role": "user", "content": "Answer with the one word: ready"}]})
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            answer = await client.post(service + path, json=body, headers={"Authorization": f"Bearer {env('LITELLM_MASTER_KEY')}"})
        data = answer.json()
        took = round((time.monotonic() - started) * 1000)
        if answer.status_code != 200:
            return {"ok": False, "ms": took, "detail": str((data.get("error") or {}).get("message") or data)[:300]}
        said = f"a vector of {len(data['data'][0]['embedding'])} numbers" if embedding else (data["choices"][0]["message"].get("content") or "")[:200]
        return {"ok": True, "ms": took, "detail": said, "answered_by": data.get("model")}
    except Exception as exc:
        return {"ok": False, "ms": round((time.monotonic() - started) * 1000), "detail": f"no answer ({type(exc).__name__})"}
