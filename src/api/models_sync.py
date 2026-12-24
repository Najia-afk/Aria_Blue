"""
Sync models.yaml → llm_models DB table on startup.

Idempotent: inserts and updates catalog models, and removes rows no longer in the catalog.
Respects ``app_managed``: a row edited in the app is skipped unless ``force=True``, and a model
added in the app stays, forced or not: the catalog has nothing to put in its place.
Called from main.py lifespan.
"""
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

logger = logging.getLogger("aria.api.models_sync")


async def sync_models_from_yaml(db_factory, *, force: bool = False) -> dict[str, int]:
    """Read models.yaml and upsert every entry into ``llm_models``.

    Args:
        db_factory: Async session factory.
        force: If True, overwrite even ``app_managed`` rows.

    Returns counts for inserted, updated, skipped, removed, and total catalog rows.
    """
    from aria_engine.catalog_overlay import is_added
    from db.models import LlmModelEntry

    # Load catalog from disk
    try:
        from aria_models.loader import load_base_catalog
    except ImportError:
        # Fallback: load directly from file
        import json
        from pathlib import Path
        yaml_path = Path("/models/models.yaml")
        if not yaml_path.exists():
            yaml_path = Path(__file__).resolve().parent.parent.parent / "aria_models" / "models.yaml"
        if not yaml_path.exists():
            logger.warning("models.yaml not found — skipping seed")
            return {"inserted": 0, "updated": 0, "total": 0}
        content = yaml_path.read_text(encoding="utf-8")
        try:
            catalog = json.loads(content)
        except json.JSONDecodeError:
            import yaml
            catalog = yaml.safe_load(content) or {}
        load_base_catalog = lambda: catalog  # noqa: E731

    catalog = load_base_catalog()
    models_raw: dict[str, Any] = catalog.get("models", {})

    if not models_raw:
        logger.info("No models in catalog — nothing to seed")
        return {"inserted": 0, "updated": 0, "total": 0}

    inserted = 0
    updated = 0
    skipped = 0
    deleted = 0

    async with db_factory() as db:
        # The catalog is authoritative for available model IDs. Historical usage rows are untouched.
        catalog_ids = set(models_raw)
        stale = await db.execute(select(LlmModelEntry))
        for row in stale.scalars().all():
            if row.id not in catalog_ids and not is_added(row):
                await db.delete(row)
                deleted += 1

        for model_id, entry in models_raw.items():
            litellm_block = entry.get("litellm", {})
            cost = entry.get("cost", {})
            input_types = entry.get("input", ["text"])

            values = {
                "name": entry.get("name", model_id),
                "provider": entry.get("provider", "litellm"),
                "tier": entry.get("tier", "free"),
                "reasoning": entry.get("reasoning", False),
                "vision": "image" in input_types,
                "tool_calling": entry.get("tool_calling", False),
                "input_types": input_types,
                "context_window": entry.get("contextWindow", 8192),
                "max_tokens": entry.get("maxTokens", 4096),
                "cost_input": cost.get("input", 0),
                "cost_output": cost.get("output", 0),
                "cost_cache_read": cost.get("cacheRead", 0),
                "litellm_model": litellm_block.get("model", ""),
                "litellm_api_key": litellm_block.get("api_key", ""),
                "litellm_api_base": litellm_block.get("api_base", ""),
                "route_skill": entry.get("routeSkill", ""),
                "aliases": entry.get("aliases", []),
                "enabled": entry.get("enabled", True),
            }

            existing = await db.execute(
                select(LlmModelEntry).where(LlmModelEntry.id == model_id)
            )
            row = existing.scalar_one_or_none()

            if row is None:
                row = LlmModelEntry(id=model_id, **values)
                db.add(row)
                inserted += 1
            elif row.app_managed and not force:
                # Row was edited through the API/UI — don't overwrite
                skipped += 1
            else:
                for k, v in values.items():
                    setattr(row, k, v)
                row.app_managed = False
                row.updated_at = datetime.now(timezone.utc)
                updated += 1

        await db.commit()

    total = inserted + updated
    logger.info(
        "Models sync: %d inserted, %d updated, %d skipped, %d removed (%d total)",
        inserted, updated, skipped, deleted, total,
    )
    return {
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "deleted": deleted,
        "total": total,
    }
