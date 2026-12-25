"""The optional parts of this installation (aria_models/modules.yaml) and their switches.

    GET /api/modules            — every part: what it is, whether it is on, what comes with it
    PUT /api/modules/{name}     — switch one on or off; its agents, jobs and data are kept
"""
import logging
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

import installed_modules
from aria_models import modules as catalog
from aria_models.loader import active_setup, get_primary_model, list_setups
from deps import get_db

logger = logging.getLogger("aria.api.modules")

router = APIRouter(tags=["Modules"])


class Switch(BaseModel):
    on: bool


def _shown(name: str, module: dict, on: bool) -> dict:
    return {
        "id": name, "title": module.get("title", name), "about": module.get("about", ""), "on": on,
        **{kind: list(module.get(kind) or []) for kind in ("agents", "skills", "jobs", "pages")},
        # Containers are started by compose, which the app cannot do: the installer switches them.
        "switchable": not module.get("compose_profile"),
        "missing_settings": [key for key in module.get("settings") or [] if not os.environ.get(key)],
        "missing_model": name in catalog.without_model(),
    }


@router.get("/modules")
async def list_modules(db: AsyncSession = Depends(get_db)):
    """Every optional part, and which set of models this installation runs."""
    on = await installed_modules.state(db)
    setup = active_setup()
    return {
        "modules": [_shown(name, module, on[name]) for name, module in catalog.list_modules().items()],
        "setup": {"id": setup, "title": (list_setups().get(setup) or {}).get("title", setup), "primary": get_primary_model()},
    }


@router.put("/modules/{name}")
async def switch_module(name: str, body: Switch, request: Request, db: AsyncSession = Depends(get_db)):
    """Switch a part on or off, then give the agents their skills again."""
    module = catalog.list_modules().get(name)
    if module is None:
        raise HTTPException(404, f"There is no optional part {name!r}.")
    if module.get("compose_profile"):
        raise HTTPException(409, f"{module['title']} runs in containers of its own: run the installer again to switch it. Nothing was changed.")
    done = await installed_modules.switch(db, name, body.on)

    registry = getattr(request.app.state, "tool_registry", None)
    if registry is not None:
        from db import AsyncSessionLocal
        await installed_modules.wire_agent_skills(registry, AsyncSessionLocal)
    pool = getattr(request.app.state, "agent_pool", None)
    if pool is not None:
        await pool.load_agents()
    return {**_shown(name, module, body.on), "switched": done}
