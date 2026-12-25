"""The settings of the machine and the services (aria_models/settings.yaml), for the owner.

    GET  /api/settings          — every setting: default, value, and whether Docker runs with it already
    PUT  /api/settings          — change some; null puts one back to its default
    POST /api/settings/applied  — scripts/aria_settings.py says which values it wrote for Docker

A change is kept in aria_engine.config. The API cannot write .env and cannot recreate a container: the script on the
host does, so that no page and no agent reaches the file with the keys.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from aria_models import settings as catalog
from auth import OPERATOR, is_operator_request
from deps import get_db


def only_the_owner(request: Request) -> None:
    if not is_operator_request(request):
        raise HTTPException(403, "The settings of the machine are the owner's, on the Settings page. Tell him what you would change, and why.")


router = APIRouter(tags=["Settings"], dependencies=[Depends(only_the_owner)])


class Change(BaseModel):
    values: dict[str, str | None] = Field(max_length=200)


class Applied(BaseModel):
    values: dict[str, str] = Field(max_length=200, description="What stands in .env now, without what is as the default")


def _shown(held: dict) -> dict:
    values, applied = held.get("values") or {}, held.get("applied")
    shown, waiting = [], 0
    for group in catalog.groups():
        lines = []
        for name, item in group["items"].items():
            value = values.get(name, item["default"])
            waits = applied is not None and value != applied.get(name, item["default"])
            waiting += waits
            lines.append({"name": name, "about": "", "read_by": "docker", **item, "value": value, "changed": name in values, "waiting": waits})
        shown.append({"title": group["title"], "about": group.get("about", ""), "items": lines})
    return {"groups": shown, "waiting": waiting, "imported": applied is not None, "applied_at": held.get("applied_at")}


async def _row(db: AsyncSession, *, lock: bool = False):
    from db.models import EngineConfigEntry

    row = await db.get(EngineConfigEntry, catalog.SETTINGS_KEY, with_for_update=lock)
    return row, dict(row.value or {}) if row is not None else {}


async def _keep(db: AsyncSession, row, held: dict) -> dict:
    from db.models import EngineConfigEntry

    if row is None:
        db.add(EngineConfigEntry(key=catalog.SETTINGS_KEY, value=held, updated_by=OPERATOR,
                                 description="Settings changed in the app, over aria_models/settings.yaml"))
    else:
        row.value, row.updated_by, row.updated_at = held, OPERATOR, datetime.now(timezone.utc)
    await db.commit()
    return _shown(held)


def _checked(values: dict[str, str]) -> dict[str, str]:
    """The values without what is as the default; 422 for one that does not fit."""
    if found := [text for name, value in values.items() if (text := catalog.problem(name, value))]:
        raise HTTPException(422, " ".join(found) + " Nothing was changed.")
    known = catalog.items()
    return {name: value for name, value in values.items() if value != known[name]["default"]}


@router.get("/settings")
async def read_settings(db: AsyncSession = Depends(get_db)):
    """Every setting with its default, its value, and whether it waits for scripts/aria_settings.py."""
    return _shown((await _row(db))[1])


@router.put("/settings")
async def change_settings(body: Change, db: AsyncSession = Depends(get_db)):
    """Change some settings. They count when the script on the host has written them and the service starts anew."""
    known = catalog.items()
    if unknown := sorted(set(body.values) - set(known)):
        raise HTTPException(422, f"There is no setting {', '.join(unknown)}. Nothing was changed.")
    row, held = await _row(db, lock=True)
    merged = {**(held.get("values") or {}), **body.values}
    values = _checked({name: value.strip() for name, value in merged.items() if value is not None and name in known})
    if twice := catalog.same_port_twice(values):
        raise HTTPException(422, f"{twice} Nothing was changed.")
    return await _keep(db, row, {**held, "values": values})


@router.post("/settings/applied")
async def settings_applied(body: Applied, db: AsyncSession = Depends(get_db)):
    """What stands in .env now. Written by scripts/aria_settings.py after it did its work."""
    applied = _checked(body.values)
    row, held = await _row(db, lock=True)
    return await _keep(db, row, {**held, "applied": applied, "applied_at": datetime.now(timezone.utc).isoformat()})
