"""The model catalog: ``models.yaml``, the setup of this installation, and what the app changed.

Three layers, the later one wins: the file as it is written, the setup that ``ARIA_MODEL_SETUP``
names (``setups`` in the file), and the overlay the running process was given with
``set_overlay()`` (rows of the database, aria_engine/catalog_overlay.py).
"""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger("aria.models")


CATALOG_PATH = Path(__file__).resolve().parent / "models.yaml"

# TTL-based cache (replaces @lru_cache to avoid staleness)
_CACHE_TTL_SECONDS = 300  # 5 minutes
_cache: dict[str, Any] = {}
_cache_timestamp: float = 0.0
_overlay: dict[str, Any] = {}

# What makes a model the one for general work; it moves as a whole when another becomes primary.
_GENERAL_FIELDS = ("tasks", "tags", "focus_for", "priority")

IMAGE = "image"  # ``type`` of a model that draws. A model that only sees pictures is a chat model with "image" in ``input``.
_NOT_CHAT = ("embedding", IMAGE)


def _entry_id(name: Any) -> str:
    """The catalog id of a route such as ``litellm/<id>``."""
    return str(name or "").split("/", 1)[-1]


def _key_is_set(entry: dict[str, Any]) -> bool:
    """False when the entry names an environment variable for its key and that variable is empty."""
    key = str((entry.get("litellm") or {}).get("api_key") or "")
    return not key.startswith("os.environ/") or bool(os.environ.get(key.split("/", 1)[1]))


def _set_primary(catalog: dict[str, Any], model_id: str) -> None:
    """Give ``model_id`` the general work: the tasks, tags, focuses and profiles of the primary before it."""
    models, routing = catalog["models"], catalog.setdefault("routing", {})
    before = models.get(_entry_id(routing.get("primary")))
    entry = models[model_id]
    if isinstance(before, dict) and before is not entry:
        own_tasks = list(entry.get("tasks") or [])
        for field in _GENERAL_FIELDS:
            if field in before:
                entry[field] = before.pop(field)
        entry["tasks"] = list(dict.fromkeys([*own_tasks, *(entry.get("tasks") or [])]))
        entry["profiles"] = {**(before.get("profiles") or {}), **(entry.get("profiles") or {})}
    routing["primary"] = f"litellm/{model_id}"


def _set_task(catalog: dict[str, Any], task: str, model_id: str) -> None:
    """Select ``model_id`` for one task; it takes the task's profile over when it has none of its own."""
    models, chosen = catalog["models"], catalog.setdefault("task_models", {})
    entry = models[model_id]
    if task not in (entry.get("profiles") or {}):
        known = [*models.values(), *(catalog.get("_left_out") or {}).values()]
        profile = next((m["profiles"][task] for m in known if task in (m.get("profiles") or {})), None)
        if profile is not None:
            entry["profiles"] = {**(entry.get("profiles") or {}), task: dict(profile)}
    if task not in (entry.get("tasks") or []):
        entry["tasks"] = [*(entry.get("tasks") or []), task]
    chosen[task] = model_id


def _set_fallbacks(catalog: dict[str, Any], names: list[str]) -> None:
    """The fallback order: these models, without the primary, the disabled and those without their key."""
    models = catalog["models"]
    for entry in models.values():
        entry.pop("fallback_order", None)
    primary = _entry_id(catalog.get("routing", {}).get("primary"))
    usable = [n for n in names if n != primary and n in models
              and models[n].get("enabled", True) and _key_is_set(models[n])]
    for order, name in enumerate(usable, 1):
        models[name]["fallback_order"] = order


def _tokens(text: str) -> int:
    """131072 for "131072" and for "128k"; 0 when it is no such number."""
    found = re.fullmatch(r"(\d+)\s*(k?)", text.strip().lower())
    return int(found[1]) * (1024 if found[2] else 1) if found else 0


def _read_context_settings(models: dict[str, Any]) -> None:
    """The context of a server this installation runs is a setting (``context_env``), not a fact of the file."""
    for entry in models.values():
        size = _tokens(os.environ.get(str(entry.get("context_env") or ""), ""))
        if size:
            entry["contextWindow"], entry["safe_prompt_tokens"] = size, int(size * 0.85)


_ON, _OFF = frozenset({"on", "yes", "true", "1", "gpu", "cpu"}), frozenset({"off", "no", "false", "0"})


def _read_vision_settings(models: dict[str, Any]) -> None:
    """Whether a server this installation runs reads pictures is a setting too (``vision_env``). Empty: as written."""
    for entry in models.values():
        said = os.environ.get(str(entry.get("vision_env") or ""), "").strip().lower()
        if said in _ON | _OFF:
            entry["input"] = with_images(entry.get("input"), said in _ON)
            entry["vision"] = said in _ON


def _join_image_model(catalog: dict[str, Any]) -> None:
    """Add the image model that ARIA_IMAGE_MODEL names (an entry of ``optional_models``), whatever the setup.

    A name that is none is said in the log and left out: she can work without drawing.
    """
    name = os.environ.get("ARIA_IMAGE_MODEL", "").strip()
    entry = (catalog.get("optional_models") or {}).get(name) if name else None
    if entry and entry.get("type") == IMAGE:
        catalog["models"][name] = copy.deepcopy(entry)
    elif name:
        logger.warning("ARIA_IMAGE_MODEL=%r is no image model of models.yaml; left out", name)


def list_setups(catalog: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """The setups the catalog offers, by name."""
    return dict((catalog if catalog is not None else _load_yaml_or_json(CATALOG_PATH)).get("setups") or {})


def active_setup(catalog: dict[str, Any] | None = None) -> str:
    """The name of the setup in force: ARIA_MODEL_SETUP, else the catalog's ``default_setup``."""
    known = catalog if catalog is not None else _load_yaml_or_json(CATALOG_PATH)
    return os.environ.get("ARIA_MODEL_SETUP", "").strip() or str(known.get("default_setup") or "")


def _apply_setup(catalog: dict[str, Any], name: str) -> None:
    """Turn the catalog as written into the catalog of one setup."""
    setups = catalog.get("setups") or {}
    if not name or not setups:
        return
    if name not in setups:
        raise ValueError(f"ARIA_MODEL_SETUP={name!r} is no setup of models.yaml; it has: {', '.join(setups)}")
    setup, models, optional = setups[name], catalog["models"], catalog.get("optional_models") or {}
    for model_id in setup.get("models") or []:
        models[model_id] = copy.deepcopy(optional[model_id])
    catalog["_left_out"] = {m: models.pop(m) for m in setup.get("without") or [] if m in models}
    if setup.get("primary"):
        _set_primary(catalog, setup["primary"])
    for task in ("sentiment", "embedding"):
        if setup.get(task):
            _set_task(catalog, task, setup[task])
    if "fallbacks" in setup:
        _set_fallbacks(catalog, setup["fallbacks"])
    catalog.pop("_left_out", None)
    _read_context_settings(models)
    _read_vision_settings(models)


ROUTING_CHOICES = ("timeout", "retries", "stand_in_when", "pause_after", "pause_minutes", "pause_max_minutes")  # of the block `routing`, what the app may change


def _apply_overlay(catalog: dict[str, Any], overlay: dict[str, Any]) -> None:
    """Lay what the app changed over the catalog: {models: {id: fields}, primary, sentiment, fallbacks,
    and what ROUTING_CHOICES names}.

    A choice that names a model which is not there any more is left out: the layer below stands.
    """
    models = catalog["models"]
    for model_id, fields in (overlay.get("models") or {}).items():
        entry = models.setdefault(model_id, {})
        for key, value in fields.items():
            entry[key] = {**(entry.get(key) or {}), **value} if key == "litellm" else copy.deepcopy(value)

    def usable(name: Any) -> bool:
        return name in models and models[name].get("enabled", True)

    if usable(overlay.get("primary")):
        _set_primary(catalog, overlay["primary"])
    if usable(overlay.get("sentiment")):
        _set_task(catalog, "sentiment", overlay["sentiment"])
    standing = [m for m, _ in sorted(((m, e["fallback_order"]) for m, e in models.items() if "fallback_order" in e),
                                     key=lambda pair: pair[1])]
    if overlay.get("fallbacks") is not None or overlay.get("models") or overlay.get("primary"):
        chosen = overlay.get("fallbacks")
        _set_fallbacks(catalog, list(chosen) if chosen is not None else standing)
    catalog.setdefault("routing", {}).update(
        {name: copy.deepcopy(overlay[name]) for name in ROUTING_CHOICES if overlay.get(name) is not None})


def set_overlay(overlay: dict[str, Any] | None) -> bool:
    """Give this process what the app changed; True when that is something new. The next read sees it."""
    global _overlay, _cache_timestamp
    new = overlay or {}
    if new == _overlay:
        return False
    _overlay = copy.deepcopy(new)
    _cache.clear()
    _cache_timestamp = 0.0
    return True


def _build_alias_index(catalog: dict[str, Any] | None) -> dict[str, str]:
    models = catalog.get("models", {}) if catalog else {}
    alias_index: dict[str, str] = {}
    for canonical_id, entry in models.items():
        alias_index[canonical_id] = canonical_id
        if not isinstance(entry, dict):
            continue
        for alias in entry.get("aliases", []):
            alias_index.setdefault(alias, canonical_id)
    return alias_index


def _load_yaml_or_json(path: Path) -> dict[str, Any]:
    content = path.read_text(encoding="utf-8")
    # JSON is valid YAML; parse JSON first for zero dependencies.
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        try:
            import yaml  # type: ignore
        except Exception as exc:  # pragma: no cover - optional dependency
            raise RuntimeError("PyYAML not installed and JSON parse failed") from exc
        return yaml.safe_load(content) or {}


def _materialize_views(catalog: dict[str, Any]) -> dict[str, Any]:
    """Derive v4-compatible aggregated views from v5 per-model tags.

    Builds tasks, routing.fallbacks, agent_aliases, criteria (priority/tiers/
    use_cases/focus_defaults), and profiles from inline model metadata so all
    downstream consumers see the same shape as schema v4.
    """
    models = catalog.get("models", {})
    if not models:
        return catalog

    # 1. tasks: model.tasks list → {task_name: model_id}
    tasks: dict[str, str] = {}
    for mid, m in models.items():
        if not isinstance(m, dict):
            continue
        for t in m.get("tasks", []):
            if t not in tasks:
                tasks[t] = mid
    primary = tasks.get("primary", "")
    if primary:
        tasks["primary_full"] = f"litellm/{primary}"
    catalog["tasks"] = tasks

    # 2. routing.fallbacks: sorted by fallback_order
    fallbacks = [
        (mid, m["fallback_order"])
        for mid, m in models.items()
        if isinstance(m, dict) and "fallback_order" in m
    ]
    fallbacks.sort(key=lambda x: x[1])
    catalog.setdefault("routing", {})["fallbacks"] = [
        f"litellm/{mid}" for mid, _ in fallbacks
    ]

    # 3. agent_aliases: model.alias → {litellm/<id>: alias}
    catalog["agent_aliases"] = {
        f"litellm/{mid}": m["alias"]
        for mid, m in models.items()
        if isinstance(m, dict) and m.get("alias")
    }

    # 4-7. criteria
    criteria: dict[str, Any] = {}

    # criteria.priority: models with explicit priority, sorted ascending
    prioritized = [
        (mid, m["priority"])
        for mid, m in models.items()
        if isinstance(m, dict) and "priority" in m
    ]
    prioritized.sort(key=lambda x: x[1])
    criteria["priority"] = [mid for mid, _ in prioritized]

    # criteria.tiers: group by tier, maintaining YAML insertion order
    tiers: dict[str, list[str]] = {}
    for mid, m in models.items():
        if not isinstance(m, dict):
            continue
        tier = m.get("tier")
        if tier:
            tiers.setdefault(tier, []).append(mid)
    criteria["tiers"] = tiers

    # criteria.use_cases: invert model tags.
    # tags can be a list (unordered) or dict {tag: rank} (rank-ordered).
    use_cases_raw: dict[str, list[tuple[str, int]]] = {}
    for mid, m in models.items():
        if not isinstance(m, dict):
            continue
        tags = m.get("tags", {})
        if isinstance(tags, list):
            for tag in tags:
                use_cases_raw.setdefault(tag, []).append((mid, 999))
        elif isinstance(tags, dict):
            for tag, rank in tags.items():
                use_cases_raw.setdefault(tag, []).append((mid, rank))
    use_cases: dict[str, list[str]] = {}
    for tag, entries in use_cases_raw.items():
        entries.sort(key=lambda x: x[1])
        use_cases[tag] = [mid for mid, _ in entries]
    criteria["use_cases"] = use_cases

    # criteria.focus_defaults: invert model.focus_for (first model wins)
    focus_defaults: dict[str, str] = {}
    for mid, m in models.items():
        if not isinstance(m, dict):
            continue
        for focus in m.get("focus_for", []):
            if focus not in focus_defaults:
                focus_defaults[focus] = mid
    criteria["focus_defaults"] = focus_defaults

    catalog["criteria"] = criteria

    # 8. profiles: model.profiles → {profile_name: {model: id, ...params}}
    profiles: dict[str, dict[str, Any]] = {}
    for mid, m in models.items():
        if not isinstance(m, dict):
            continue
        for pname, pconf in m.get("profiles", {}).items():
            if pname not in profiles:
                profiles[pname] = {"model": mid, **pconf}
    for task, model_id in (catalog.get("task_models") or {}).items():
        if task in profiles and model_id in models:
            profile = (models[model_id].get("profiles") or {}).get(task, {})
            profiles[task] = {"model": model_id, **profile}
    catalog["profiles"] = profiles

    return catalog


def load_catalog(path: Path | None = None) -> dict[str, Any]:
    """Load the model catalog with 5-minute TTL cache.

    The cache is invalidated after ``_CACHE_TTL_SECONDS`` or when
    ``reload_models()`` is called.
    """
    global _cache, _cache_timestamp

    now = time.monotonic()
    cache_key = str(path or CATALOG_PATH)

    if _cache and (now - _cache_timestamp) < _CACHE_TTL_SECONDS:
        if cache_key in _cache:
            return _cache[cache_key]

    catalog_path = path or CATALOG_PATH
    if not catalog_path.exists():
        return {}
    result = _load_yaml_or_json(catalog_path)
    if result.get("models"):
        _apply_setup(result, active_setup(result))
        _join_image_model(result)
        if path is None and _overlay:
            _apply_overlay(result, _overlay)
    # v5+: materialize aggregated views from per-model tags
    if result.get("schema_version", 0) >= 5:
        result = _materialize_views(result)
    _cache[cache_key] = result
    _cache_timestamp = now
    return result


def service_name(model_id: str) -> str:
    """What the LiteLLM service calls a model: its id, or the name of the route the app gave it.

    For code that asks the service itself and not through aria_engine.llm_gateway.
    """
    return str((get_model_entry(model_id) or {}).get("serviceName") or _entry_id(model_id))


def load_base_catalog() -> dict[str, Any]:
    """The catalog of this installation without what the app changed: what "Reload from YAML" goes back to."""
    result = _load_yaml_or_json(CATALOG_PATH)
    _apply_setup(result, active_setup(result))
    _join_image_model(result)
    return _materialize_views(result)


def reload_models() -> dict[str, Any]:
    """Clear the TTL cache and reload models.yaml from disk."""
    global _cache, _cache_timestamp
    _cache = {}
    _cache_timestamp = 0.0
    return load_catalog()


def validate_models(path: Path | None = None) -> list[str]:
    """Validate models.yaml structure. Returns list of error strings (empty = valid).

    Checks:
    - File exists and is valid JSON
    - Has ``schema_version`` and ``models`` keys
    - Each model entry has required fields (provider, litellm, contextWindow)
    - litellm sub-dict has ``model`` key
    """
    errors: list[str] = []
    catalog_path = path or CATALOG_PATH

    if not catalog_path.exists():
        errors.append(f"models.yaml not found at {catalog_path}")
        return errors

    try:
        catalog = _load_yaml_or_json(catalog_path)
    except (json.JSONDecodeError, RuntimeError) as exc:
        errors.append(f"Failed to parse models.yaml: {exc}")
        return errors
    except Exception as exc:
        errors.append(f"Failed to parse models.yaml: {exc}")
        return errors

    if "schema_version" not in catalog:
        errors.append("Missing 'schema_version' key")
    if "models" not in catalog:
        errors.append("Missing 'models' key")
        return errors

    models = catalog["models"]
    if not isinstance(models, dict):
        errors.append("'models' must be a dict")
        return errors

    is_v5 = catalog.get("schema_version", 0) >= 5
    required_fields = {"tier"} if is_v5 else {"provider", "contextWindow"}
    for model_id, entry in models.items():
        if not isinstance(entry, dict):
            errors.append(f"Model '{model_id}': entry must be a dict")
            continue
        for field in required_fields:
            if field not in entry:
                errors.append(f"Model '{model_id}': missing required field '{field}'")
        litellm_block = entry.get("litellm")
        if litellm_block is not None:
            if not isinstance(litellm_block, dict):
                errors.append(f"Model '{model_id}': 'litellm' must be a dict")
            elif "model" not in litellm_block:
                errors.append(f"Model '{model_id}': litellm block missing 'model' key")
            else:
                api_base = litellm_block.get("api_base") or entry.get("api_base")
                if api_base is not None:
                    is_url = isinstance(api_base, str) and api_base.startswith(("http://", "https://"))
                    is_env_ref = isinstance(api_base, str) and re.fullmatch(
                        r"os\.environ/[A-Za-z_][A-Za-z0-9_]*", api_base
                    )
                    if not (is_url or is_env_ref):
                        errors.append(
                            f"Model '{model_id}': 'api_base' must be an http/https URL or os.environ reference, got {api_base!r}"
                        )

    task_models = catalog.get("task_models") or {}
    if not isinstance(task_models, dict):
        errors.append("'task_models' must be a mapping of task names to model IDs")
        return errors
    for task, model_id in task_models.items():
        if not isinstance(model_id, str) or model_id not in models:
            errors.append(f"task_models.{task} must name a model in 'models', got {model_id!r}")
            continue
        entry = models[model_id]
        if not isinstance(entry, dict):
            continue
        supports_task = task in (entry.get("tasks") or []) or task in (entry.get("profiles") or {})
        if not supports_task:
            errors.append(f"task_models.{task} selects model '{model_id}' that does not support task '{task}'")

    return errors


def normalize_model_id(model_id: str, catalog: dict[str, Any] | None = None) -> str:
    if not model_id:
        return model_id
    if "/" in model_id:
        model_id = model_id.split("/", 1)[1]

    try:
        resolved_catalog = catalog or load_catalog()
    except Exception:
        return model_id

    alias_index = _build_alias_index(resolved_catalog)
    return alias_index.get(model_id, model_id)


def get_model_entry(model_id: str, catalog: dict[str, Any] | None = None) -> dict[str, Any] | None:
    catalog = catalog or load_catalog()
    models = catalog.get("models", {}) if catalog else {}
    normalized = normalize_model_id(model_id, catalog=catalog)
    return models.get(normalized)


def is_chat_model(entry: dict[str, Any] | None) -> bool:
    """Whether a catalog entry answers in words: no embedding model, and none that draws."""
    return bool(entry) and entry.get("type") not in _NOT_CHAT


def with_images(kinds: list[str] | None, sees: bool) -> list[str]:
    """The input kinds of a model with "image" there or not."""
    others = [kind for kind in kinds or ["text"] if kind != "image"]
    return [*others, "image"] if sees else others


def sees_images(entry: dict[str, Any] | None) -> bool:
    return is_chat_model(entry) and "image" in (entry.get("input") or [])


def costs_money(entry: dict[str, Any]) -> bool:
    cost = entry.get("cost") or {}
    return entry.get("tier") == "paid" or any(float(cost.get(side) or 0) > 0 for side in ("input", "output"))


def get_vision_model(own: str = "", catalog: dict[str, Any] | None = None) -> str:
    """Who looks at a picture for an agent that runs on ``own``: that model when it sees, else the first that does.

    The order is that of ``routing.tier_order``. A picture never goes from a model at home to the cloud, and a
    model that costs money is not chosen here: the agent has to run on it. "" when nobody sees.
    """
    catalog = catalog or load_catalog()
    own_id, models = normalize_model_id(own, catalog), catalog.get("models", {})
    if sees_images(models.get(own_id)):
        return own_id
    at_home = (models.get(own_id) or {"tier": "local"}).get("tier") == "local"  # a model nobody knows counts as one at home
    order = get_routing_config(catalog)["tier_order"]
    able = [(order.index(entry["tier"]), name) for name, entry in models.items()
            if sees_images(entry) and entry.get("enabled", True) and _key_is_set(entry) and entry.get("tier") in order
            and not costs_money(entry) and (entry["tier"] == "local" or not at_home)]
    return min(able, key=lambda pair: pair[0])[1] if able else ""


def get_image_model(catalog: dict[str, Any] | None = None) -> str:
    """The model that draws: the first enabled one of ``type: image`` whose key is there; "" when there is none."""
    models = (catalog or load_catalog()).get("models", {})
    return next((name for name, entry in models.items()
                 if entry.get("type") == IMAGE and entry.get("enabled", True) and _key_is_set(entry)), "")


def get_picture_settings(kind: str) -> dict[str, Any]:
    """The limits of ``pictures.look`` or ``pictures.make`` in models.yaml; a setting named by ``per_day_env`` wins."""
    settings = dict((load_catalog().get("pictures") or {})[kind])
    said = os.environ.get(str(settings.get("per_day_env") or ""), "").strip()
    if said.isdigit():
        settings["per_day"] = int(said)
    return settings


def get_route_skill(model_id: str, catalog: dict[str, Any] | None = None) -> str | None:
    entry = get_model_entry(model_id, catalog=catalog)
    if not entry:
        return None
    return entry.get("routeSkill")


def get_focus_default(focus_type: str, catalog: dict[str, Any] | None = None) -> str | None:
    catalog = catalog or load_catalog()
    criteria = catalog.get("criteria", {}) if catalog else {}
    focus_defaults = criteria.get("focus_defaults", {}) if criteria else {}
    return focus_defaults.get(focus_type)


# ---------------------------------------------------------------------------
# Task-based resolvers (schema v4) — purpose→model lookups from tasks section
# ---------------------------------------------------------------------------

def get_task_model(task: str, catalog: dict[str, Any] | None = None) -> str:
    """Return the model key assigned to a task/purpose in models.yaml.

    Reads ``tasks.<task>`` from models.yaml.  Returns empty string if not found.
    This is the PRIMARY resolver — all external code should call this
    or one of its shortcuts (get_primary_model, get_embedding_model, etc.).
    """
    catalog = catalog or load_catalog()
    configured = (catalog.get("task_models") or {}).get(task)
    if configured:
        return normalize_model_id(str(configured), catalog)
    tasks = catalog.get("tasks", {}) if catalog else {}
    return tasks.get(task, "")


def get_ollama_model_name(task: str = "ollama_default", catalog: dict[str, Any] | None = None) -> str:
    """Name to pass to the Ollama server for a task, e.g. ``model:tag``.

    Empty when the task's model is not served by Ollama.
    """
    entry = get_model_entry(get_task_model(task, catalog), catalog) or {}
    model = str((entry.get("litellm") or {}).get("model", ""))
    return model.split("/", 1)[1] if model.startswith("ollama/") else ""


def get_primary_model(catalog: dict[str, Any] | None = None) -> str:
    """Return the primary model key (bare name, e.g. 'kimi')."""
    return get_task_model("primary", catalog)


def get_primary_model_full(catalog: dict[str, Any] | None = None) -> str:
    """Return the primary model with litellm/ prefix (e.g. 'litellm/kimi')."""
    return get_task_model("primary_full", catalog)


def get_embedding_model(catalog: dict[str, Any] | None = None) -> str:
    """Return the embedding model key (e.g. 'embedding')."""
    return get_task_model("embedding", catalog)


def get_embedding_dimensions(catalog: dict[str, Any] | None = None) -> int:
    """Length of the vectors of the embedding model: its ``dimensions`` in models.yaml (R11-09).

    The one place the number is read: the ORM columns, the check of a returned vector and the
    dashboard take it from here. Raises when the catalog does not state it.
    """
    catalog = catalog or load_catalog()
    entry = (catalog.get("models") or {}).get(get_embedding_model(catalog)) or {}
    dimensions = entry.get("dimensions")
    if not isinstance(dimensions, int) or isinstance(dimensions, bool) or dimensions <= 0:
        raise ValueError("aria_models/models.yaml: the embedding model states no 'dimensions'")
    return dimensions


def get_embedding_context_window(catalog: dict[str, Any] | None = None) -> int:
    """Maximum input context for the catalog's embedding model."""
    catalog = catalog or load_catalog()
    entry = (catalog.get("models") or {}).get(get_embedding_model(catalog)) or {}
    context = entry.get("contextWindow")
    if not isinstance(context, int) or isinstance(context, bool) or context <= 0:
        raise ValueError("aria_models/models.yaml: the embedding model states no 'contextWindow'")
    return context


def get_embedding_prompt(purpose: str, catalog: dict[str, Any] | None = None) -> str:
    """Return the catalog-owned instruction prefix for a query, document, or similarity vector."""
    if purpose not in {"query", "document", "similarity"}:
        raise ValueError(f"unsupported embedding purpose: {purpose}")
    catalog = catalog or load_catalog()
    model_id = get_embedding_model(catalog)
    entry = (catalog.get("models") or {}).get(model_id) or {}
    prompt = (entry.get("prompts") or {}).get(purpose)
    if not isinstance(prompt, str):
        raise ValueError(
            f"aria_models/models.yaml: embedding model '{model_id}' has no '{purpose}' prompt"
        )
    return prompt


def get_embedding_space(catalog: dict[str, Any] | None = None) -> str:
    """Return the catalog-owned identity of the current embedding vector space."""
    catalog = catalog or load_catalog()
    model_id = get_embedding_model(catalog)
    entry = (catalog.get("models") or {}).get(model_id) or {}
    space = entry.get("embedding_space")
    if not isinstance(space, str) or not space.strip():
        raise ValueError(
            f"aria_models/models.yaml: embedding model '{model_id}' has no 'embedding_space'"
        )
    return space


def get_sentiment_settings(catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    """The ``sentiment`` section of models.yaml (S-241).

    The one place the classifier, the scorer and the calibration read their numbers, the
    fallback and the scored origins. Raises when the catalog has no such section.
    """
    catalog = catalog or load_catalog()
    settings = catalog.get("sentiment")
    if not isinstance(settings, dict):
        raise ValueError("aria_models/models.yaml: no 'sentiment' section")
    return settings


def get_fallback_chain(catalog: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Build structured fallback chain from routing.fallbacks + model tiers.

    Returns list of {"model": "litellm/X", "tier": "free", "priority": 1}.
    No hardcoded models — entirely from models.yaml.
    """
    catalog = catalog or load_catalog()
    routing = catalog.get("routing", {}) if catalog else {}
    models_def = catalog.get("models", {}) if catalog else {}
    chain: list[dict[str, Any]] = []
    for i, model_id in enumerate(routing.get("fallbacks", [])):
        bare = normalize_model_id(model_id, catalog=catalog)
        tier = models_def.get(bare, {}).get("tier", "unknown")
        chain.append({"model": model_id, "tier": tier, "priority": i + 1})
    return chain


def get_provider_label(model_id: str, catalog: dict[str, Any] | None = None) -> str:
    """Return the provider_label for a model (e.g. 'moonshot', 'openrouter').

    Reads ``models.<id>.provider_label`` from models.yaml.
    Returns 'unknown' if not found.
    """
    entry = get_model_entry(model_id, catalog)
    if not entry:
        return "unknown"
    return entry.get("provider_label", entry.get("provider", "unknown"))


def get_model_display_name(
    model_id: str | None,
    response_model: str | None = None,
    provider: str | None = None,
    catalog: dict[str, Any] | None = None,
) -> str:
    """Prefer the provider's answering model; otherwise use the catalog's configured name."""
    if response_model and response_model.strip():
        return response_model.strip()

    catalog = catalog or load_catalog()
    entry = get_model_entry(model_id or "", catalog=catalog)
    if entry and entry.get("name"):
        return str(entry["name"])

    provider_value = (provider or "").strip().casefold()
    for provider_id, provider_config in (catalog.get("providers") or {}).items():
        labels = (provider_id, provider_config.get("provider_label", ""))
        if any(
            provider_value == label.casefold()
            or provider_value.startswith(f"{label.casefold()}/")
            for label in labels
            if label
        ):
            return str(provider_config.get("name") or provider_id)

    return model_id or "unknown"


def normalize_temperature(
    model_id: str,
    temperature: float | None,
    catalog: dict[str, Any] | None = None,
) -> float | None:
    """Normalize temperature for provider-specific constraints.

    Moonshot/Kimi currently rejects arbitrary temperatures on some routes and
    only accepts ``1``. Normalize here so callers can share one rule instead
    of each re-encoding provider quirks.
    """
    if temperature is None:
        return None

    if get_provider_label(model_id, catalog=catalog) == "moonshot":
        return 1.0

    return temperature


def get_thinking_config(model_id: str, catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return thinking/reasoning extra params for a model.

    Reads ``models.<id>.thinking_params`` from models.yaml.
    Returns empty dict if model doesn't support thinking mode.
    """
    entry = get_model_entry(model_id, catalog)
    if not entry:
        return {}
    return entry.get("thinking_params", {})


def build_litellm_models(catalog: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    catalog = catalog or load_catalog()
    models = catalog.get("models", {}) if catalog else {}
    result: list[dict[str, Any]] = []
    for model_id, entry in models.items():
        if entry.get("provider") != "litellm":
            continue
        # maxTokens MUST be a positive integer — UI may send NaN for
        # empty fields, so we provide an explicit value to prevent issues.
        # Providing an explicit value prevents NaN round-trips.
        ctx = entry.get("contextWindow", 8192)
        max_tok = entry.get("maxTokens") or min(8192, ctx)
        result.append({
            "id": model_id,
            "name": entry.get("name", model_id),
            "reasoning": entry.get("reasoning", False),
            "input": entry.get("input", ["text"]),
            "cost": entry.get("cost", {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0}),
            "contextWindow": ctx,
            "maxTokens": max_tok,
        })
    return result


def build_agent_aliases(catalog: dict[str, Any] | None = None) -> dict[str, dict[str, str]]:
    catalog = catalog or load_catalog()
    aliases = catalog.get("agent_aliases", {}) if catalog else {}
    return {key: {"alias": value} for key, value in aliases.items()}


def build_agent_routing(catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build agent model routing (primary + fallbacks only).
    
    Note: Model object must contain ONLY primary and fallbacks.
    Timeout should be set at agents.defaults.timeoutSeconds level, not in model object.
    """
    catalog = catalog or load_catalog()
    routing = catalog.get("routing", {}) if catalog else {}
    return {
        "primary": routing.get("primary"),
        "fallbacks": routing.get("fallbacks", []),
    }


STAND_IN_REASONS = ("quota", "key", "timeout", "error")  # what models.yaml may name under routing.stand_in_when


def get_routing_config(catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return normalized routing config from models.yaml."""
    catalog = catalog or load_catalog()
    routing = catalog.get("routing", {}) if catalog else {}
    tier_order = routing.get("tier_order") or ["local", "free", "paid"]
    if not isinstance(tier_order, list):
        tier_order = ["local", "free", "paid"]
    return {
        "primary": routing.get("primary"),
        "fallbacks": routing.get("fallbacks", []),
        "timeout": routing.get("timeout", 600),
        "retries": routing.get("retries", 2),
        "stand_in_when": [reason for reason in STAND_IN_REASONS if reason in routing.get("stand_in_when", STAND_IN_REASONS)],
        "pause_after": routing.get("pause_after", 3),
        "pause_minutes": routing.get("pause_minutes", 5),
        "pause_max_minutes": routing.get("pause_max_minutes", 60),
        "bypass": bool(routing.get("bypass", False)),
        "tier_order": tier_order,
    }


def get_model_for_task(
    task: str | None = None,
    preferred_tier: str | None = None,
    catalog: dict[str, Any] | None = None,
) -> str | None:
    """Resolve the best model ID for a task from YAML routing + criteria.

    If `routing.bypass` is true, this returns `routing.primary` directly.
    """
    catalog = catalog or load_catalog()
    if not catalog:
        return None

    routing = get_routing_config(catalog)
    if routing.get("bypass"):
        return routing.get("primary")

    criteria = catalog.get("criteria", {})
    use_cases = criteria.get("use_cases", {}) if isinstance(criteria, dict) else {}
    tiers = criteria.get("tiers", {}) if isinstance(criteria, dict) else {}

    if task and isinstance(use_cases.get(task), list) and use_cases.get(task):
        return use_cases[task][0]

    tier_order = routing.get("tier_order", ["local", "free", "paid"])
    if preferred_tier and preferred_tier in tiers and tiers[preferred_tier]:
        return tiers[preferred_tier][0]

    for tier in tier_order:
        tier_models = tiers.get(tier, []) if isinstance(tiers, dict) else []
        if tier_models:
            return tier_models[0]

    return routing.get("primary")


def list_all_model_ids(catalog: dict[str, Any] | None = None) -> list[str]:
    """Return sorted list of all model IDs from the catalog (including aliases)."""
    catalog = catalog or load_catalog()
    models = catalog.get("models", {}) if catalog else {}
    ids: list[str] = []
    for model_id, entry in models.items():
        ids.append(model_id)
        for alias in entry.get("aliases", []):
            ids.append(alias)
    return sorted(ids)


def list_models_with_reasoning(catalog: dict[str, Any] | None = None) -> list[str]:
    """Return model IDs that support reasoning/thinking mode."""
    catalog = catalog or load_catalog()
    models = catalog.get("models", {}) if catalog else {}
    return [mid for mid, entry in models.items() if entry.get("reasoning")]


def get_delegation_models(catalog: dict[str, Any] | None = None) -> dict[str, str | None]:
    """Which catalog ids a delegation may name as the delegate's model, derived from each entry.

    Maps every model id to None when it may be named, else to why not: ``no_tool_calling`` (a
    delegated task calls tools), ``no_tier`` (what it costs is not stated) or ``paid``: a named
    model is the session's own model, and the gateway's spend cap filters only the fallbacks
    behind it. No id is listed here; a new catalog entry is judged by its own fields.
    """
    catalog = catalog or load_catalog()
    models = catalog.get("models", {}) if catalog else {}
    verdicts: dict[str, str | None] = {}
    for model_id, entry in models.items():
        if not isinstance(entry, dict) or entry.get("tool_calling") is not True:
            verdicts[model_id] = "no_tool_calling"
        elif not entry.get("tier"):
            verdicts[model_id] = "no_tier"
        else:
            verdicts[model_id] = "paid" if str(entry["tier"]).strip().lower() == "paid" else None
    return verdicts


def build_litellm_config_entries(catalog: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Generate litellm model_list entries from models.yaml.
    
    Each model with a 'litellm' key produces one entry (plus one per alias).
    This is the bridge that means you only need to edit models.yaml to add a model.
    """
    catalog = catalog or load_catalog()
    models = catalog.get("models", {}) if catalog else {}
    entries: list[dict[str, Any]] = []
    
    for model_id, entry in models.items():
        litellm_params = entry.get("litellm")
        if not litellm_params:
            continue
        
        item: dict[str, Any] = {
            "model_name": model_id,
            "litellm_params": dict(litellm_params),  # copy
            "model_info": {
                # max_tokens = output token cap, NOT context window
                "max_tokens": entry.get("maxTokens") or min(8192, entry.get("contextWindow", 8192)),
            },
        }
        cost = entry.get("cost", {})
        if cost.get("input", 0) == 0 and cost.get("output", 0) == 0:
            item["model_info"]["input_cost_per_token"] = 0
            item["model_info"]["output_cost_per_token"] = 0
        entries.append(item)
        
        # Also emit alias entries so legacy callers can keep working.
        for alias in entry.get("aliases", []):
            alias_item = {
                "model_name": alias,
                "litellm_params": dict(litellm_params),
                "model_info": dict(item["model_info"]),
            }
            entries.append(alias_item)
    
    return entries


def get_timeout_seconds(catalog: dict[str, Any] | None = None) -> int:
    """Get timeout from routing config (for agents.defaults.timeoutSeconds)."""
    catalog = catalog or load_catalog()
    routing = catalog.get("routing", {}) if catalog else {}
    return routing.get("timeout", 600)  # Default 600s


def validate_catalog(path: Path | None = None) -> list[str]:
    """Validate models.yaml against its own validation.required_fields.

    Returns a list of error strings (empty list = valid catalog).
    Uses the ``validation.required_fields`` section from models.yaml itself.
    """
    errors: list[str] = []
    catalog_path = path or CATALOG_PATH

    if not catalog_path.exists():
        errors.append(f"models.yaml not found at {catalog_path}")
        return errors

    try:
        catalog = _load_yaml_or_json(catalog_path)
    except Exception as exc:
        errors.append(f"Failed to parse models.yaml: {exc}")
        return errors

    if "validation" not in catalog:
        errors.append("Missing 'validation' section")
        return errors

    if "models" not in catalog:
        errors.append("Missing 'models' section")
        return errors

    required = catalog["validation"].get("required_fields", [])
    # Map canonical field names to the actual keys used in models.yaml
    field_map = {
        "id": None,  # id is the dict key, checked separately
        "name": "name",
        "provider": "provider",
        "tier": "tier",
        "context_window": "contextWindow",
    }

    models = catalog["models"]
    if not isinstance(models, dict):
        errors.append("'models' must be a dict")
        return errors

    for model_id, entry in models.items():
        if not isinstance(entry, dict):
            errors.append(f"Model '{model_id}': entry must be a dict")
            continue
        for req_field in required:
            actual_key = field_map.get(req_field, req_field)
            if actual_key is None:
                continue  # 'id' is the dict key itself
            if actual_key not in entry:
                errors.append(f"Model '{model_id}': missing required field '{req_field}'")

    return errors


def build_litellm_config_yaml(catalog: dict[str, Any] | None = None) -> str:
    """Generate a complete litellm-config.yaml from models.yaml.

    Returns a YAML-formatted string (actually JSON written as YAML-compatible)
    with an ``# AUTO-GENERATED`` header.  The output is suitable for writing
    directly to ``stacks/brain/litellm-config.yaml``.
    """
    try:
        import yaml as _yaml  # type: ignore
        _has_yaml = True
    except ImportError:
        _has_yaml = False

    entries = build_litellm_config_entries(catalog)

    config: dict[str, Any] = {
        "model_list": entries,
        "litellm_settings": {
            "drop_params": True,
            "disable_streaming": True,
            "set_verbose": False,
        },
    }

    header = "# AUTO-GENERATED from aria_models/models.yaml — do not edit manually\n# Regenerate: python scripts/generate_configs.py\n"

    if _has_yaml:
        body = _yaml.dump(config, default_flow_style=False, sort_keys=False)
    else:
        body = json.dumps(config, indent=2)

    return header + body
