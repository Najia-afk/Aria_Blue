"""Switches the optional parts of aria_models/modules.yaml, and gives each agent its skills.

The answer of the owner is one row of ``aria_engine.config`` (key ``modules``). A part is applied
when its switch moves, not at every start: an agent somebody switched on by hand afterwards stays on.
A changed ARIA_MODULES (the installer ran again) counts as a move of the parts it changed.
"""
import logging
import os
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from aria_engine.job_attributes import PAUSED_KEY
from aria_models import modules as catalog
from db.models import EngineAgentState, EngineConfigEntry, EngineCronJob, FocusProfileEntry

logger = logging.getLogger("aria.api.installed_modules")

KEY = "modules"
BY_MODULE = "module"  # who paused a job


async def _stored(db) -> dict[str, Any]:
    row = await db.get(EngineConfigEntry, KEY)
    return dict(row.value or {}) if row is not None else {}


async def _keep(db, value: dict[str, Any], by: str) -> None:
    row = await db.get(EngineConfigEntry, KEY)
    if row is None:
        db.add(EngineConfigEntry(key=KEY, value=value, description="Which optional parts are on (aria_models/modules.yaml)", updated_by=by))
    else:
        row.value, row.updated_by, row.updated_at = value, by, datetime.now(timezone.utc)


async def state(db) -> dict[str, bool]:
    """Which part is on. A part without an answer yet follows ARIA_MODULES."""
    held, first = (await _stored(db)).get("on") or {}, catalog.chosen()
    return {name: bool(held.get(name, name in first)) for name in catalog.list_modules()}


async def _apply(db, module: dict[str, Any], on: bool) -> dict[str, list[str]]:
    now, done = datetime.now(timezone.utc), {"agents": [], "jobs": [], "personas": []}
    for row in (await db.execute(select(EngineAgentState).where(EngineAgentState.agent_id.in_(module.get("agents") or [])))).scalars():
        row.enabled, row.status, row.updated_at = on, "idle" if on else "disabled", now
        done["agents"].append(row.agent_id)
    for row in (await db.execute(select(FocusProfileEntry).where(FocusProfileEntry.focus_id.in_(module.get("personas") or [])))).scalars():
        row.enabled = on
        done["personas"].append(row.focus_id)
    for row in (await db.execute(select(EngineCronJob).where(EngineCronJob.id.in_(module.get("jobs") or [])))).scalars():
        held = dict(row.metadata_json or {})
        paused = held.get(PAUSED_KEY) or {}
        if not on and not paused:
            row.metadata_json = {**held, PAUSED_KEY: {"by": BY_MODULE, "was_on": bool(row.enabled), "at": now.isoformat()}}
            row.enabled = False
        elif on and paused.get("by") == BY_MODULE:
            held.pop(PAUSED_KEY)
            row.metadata_json, row.enabled = held, bool(paused.get("was_on"))
        else:
            continue
        done["jobs"].append(row.id)
    return done


async def apply_at_start(session_factory) -> dict[str, bool]:
    """Apply the parts whose switch moved since the last start. A part that was never off is left untouched."""
    async with session_factory() as db:
        stored, wanted = await _stored(db), catalog.chosen()
        setting, held = os.environ.get(catalog.SETTING, catalog.ALL), dict(stored.get("on") or {})
        before_setting = catalog.chosen(stored["setting"]) if stored.get("setting") is not None else wanted
        on = {}
        for name, module in catalog.list_modules().items():
            before = held.get(name, True)
            on[name] = name in wanted if name not in held or (name in wanted) != (name in before_setting) else before
            if on[name] != before:
                logger.info("Optional part %s: %s %s", name, "on" if on[name] else "off", await _apply(db, module, on[name]))
        if stored != {"on": on, "setting": setting}:
            await _keep(db, {"on": on, "setting": setting}, "installer")
        await db.commit()
        return on


async def switch(db, name: str, on: bool) -> dict[str, Any]:
    """The owner's switch. Returns what was switched with it."""
    now_on, stored = await state(db), await _stored(db)
    done = await _apply(db, catalog.list_modules()[name], on)
    await _keep(db, {"on": {**now_on, name: on}, "setting": stored.get("setting", os.environ.get(catalog.SETTING, catalog.ALL))}, "owner")
    await db.commit()
    return done


async def wire_agent_skills(registry, session_factory) -> tuple[int, int]:
    """Compute agent -> skills from the manifests and keep it; the skills of a part that is off go to its own agents only."""
    async with session_factory() as db:
        # A part without the model it needs is as good as off: nobody is offered a tool that cannot work.
        on = {name: standing and name not in catalog.without_model() for name, standing in (await state(db)).items()}
        off = catalog.members(on, "skills", state=False)
        rows = (await db.execute(select(EngineAgentState))).scalars().all()
        own = {agent: set(module.get("skills") or []) for module in catalog.list_modules().values() for agent in module.get("agents") or []}
        skill_map = registry.build_agent_skill_map([
            {
                "agent_id": row.agent_id,
                "focus_type": row.focus_type,
                "skills": row.skills or [],
                "exclude_skills": [*((row.metadata_json or {}).get("exclude_skills") or []), *(off - own.get(row.agent_id, set()))],
                "isolated": bool((row.metadata_json or {}).get("isolated")),
            }
            for row in rows
        ])
        wired = 0
        for row in rows:
            skills = skill_map.get(row.agent_id)
            if skills is not None and sorted(row.skills or []) != skills:
                row.skills = skills
                wired += 1
        await db.commit()
        return wired, len(skill_map)
