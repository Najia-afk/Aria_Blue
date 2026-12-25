"""The settings ``settings.yaml`` lists: what there is, the default of each, and whether a value fits. Holds no state."""
from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

SETTINGS_PATH = Path(__file__).resolve().parent / "settings.yaml"
SETTINGS_KEY = "settings"  # the row of aria_engine.config
_TEXT = re.compile(r"[\w.,:/@+=*\[\] -]{0,300}")


@lru_cache(maxsize=1)
def groups() -> list[dict[str, Any]]:
    import yaml

    return yaml.safe_load(SETTINGS_PATH.read_text(encoding="utf-8"))["groups"]


def items() -> dict[str, dict[str, Any]]:
    """Every setting by name, in the order of the file."""
    return {name: item for group in groups() for name, item in group["items"].items()}


def problem(name: str, value: str) -> str:
    """Why the value does not fit the setting; empty when it does."""
    item = items().get(name)
    if item is None:
        return f"There is no setting {name}."
    title, kind = item["title"], item["kind"]
    if value == item["default"]:
        return ""
    if kind == "port" and not (re.fullmatch(r"[1-9][0-9]{0,4}", value) and int(value) <= 65535):
        return f"{title}: a port is a whole number from 1 to 65535."
    if kind == "size" and not re.fullmatch(r"[1-9][0-9]{0,5}[mg]", value):
        return f"{title}: a size is written like 512m or 2g."
    if kind == "number" and not (re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,3})?", value) and item["min"] <= float(value) <= item["max"]):
        return f"{title}: a number from {item['min']} to {item['max']}."
    if kind == "number" and "." in value and "." not in item["default"]:
        return f"{title}: a whole number."
    if kind == "switch" and value not in ("true", "false"):
        return f"{title}: true or false."
    if kind == "choice" and value not in item["choices"]:
        return f"{title}: one of {', '.join(item['choices'])}."
    if kind == "link" and not re.fullmatch(r"https?://[\w.:/\[\]-]{1,300}", value):
        return f"{title}: a link that starts with http:// or https://."
    if kind == "text" and not _TEXT.fullmatch(value):
        return f"{title}: one line without quotes, $, # or backslashes."
    return ""


def same_port_twice(values: dict[str, str]) -> str:
    """Two services on one port cannot both start. ``values``: what differs from the defaults."""
    ports = {name: values.get(name, item["default"]) for name, item in items().items() if item["kind"] == "port"}
    twice = [port for port, times in Counter(ports.values()).items() if times > 1]
    if not twice:
        return ""
    return f"Port {twice[0]} is used twice: " + ", ".join(items()[name]["title"] for name, port in ports.items() if port == twice[0]) + "."
