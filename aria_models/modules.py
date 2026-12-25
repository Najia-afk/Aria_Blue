"""The optional parts of an installation, as ``modules.yaml`` lists them. Reads the file, holds no state."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

MODULES_PATH = Path(__file__).resolve().parent / "modules.yaml"
SETTING = "ARIA_MODULES"
ALL = "all"


def list_modules(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Every optional part by id, in the order of the file."""
    import yaml

    return dict((yaml.safe_load((path or MODULES_PATH).read_text(encoding="utf-8")) or {}).get("modules") or {})


def chosen(value: str | None = None) -> set[str]:
    """The parts ARIA_MODULES names. Not set, or "all": every one. Set and empty: none. An unknown name is left out."""
    known = list_modules()
    text = os.environ.get(SETTING, ALL) if value is None else value
    names = {name.strip().lower() for name in text.split(",") if name.strip()}
    return set(known) if ALL in names else names & set(known)


def members(on: dict[str, bool], kind: str, *, state: bool) -> set[str]:
    """What the parts in ``state`` list under ``kind`` (agents, skills, jobs, personas, pages)."""
    return {str(item) for name, module in list_modules().items() if on.get(name, True) is state
            for item in module.get(kind) or []}


def without_model() -> set[str]:
    """The parts whose kind of model (``needs_model``) this installation does not have."""
    from aria_models.loader import get_image_model

    return {name for name, module in list_modules().items() if module.get("needs_model") == "image" and not get_image_model()}
