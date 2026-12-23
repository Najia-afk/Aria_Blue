"""Which routes Aria may call beyond her tools: aria_models/api_access.yaml, read once and again when it changed."""
import re
from pathlib import Path
from typing import Any

import yaml

FILE = next((path for path in (Path(__file__).resolve().parents[2] / "aria_models" / "api_access.yaml",
                               Path("/aria_models/api_access.yaml"), Path("/app/aria_models/api_access.yaml")) if path.is_file()), None)
_read: tuple[float, dict[str, Any]] | None = None
SEGMENT = r"[A-Za-z0-9._:~-]+"


def rules() -> dict[str, Any]:
    global _read
    if FILE is None:
        return {"open": {}, "ask": [], "closed": []}
    changed = FILE.stat().st_mtime
    if _read is None or _read[0] != changed:
        _read = (changed, yaml.safe_load(FILE.read_text(encoding="utf-8")))
    return _read[1]


def _fits(template: str, path: str) -> bool:
    return re.fullmatch("".join(SEGMENT if part.startswith("{") else re.escape(part) for part in re.split(r"(\{[^}]+\})", template)), path) is not None


def refusal(method: str, path: str) -> str:
    """"" when the route is open, else why it is not and what to do instead."""
    known = rules()
    exact = [template for template in known["open"].get(method, {}) if template == path or _fits(template, path)]
    # /engine/cron/status is not the job "status": a path that another method or list names literally is judged by its own name.
    if exact:
        return ""
    if any(path == start or path.startswith(start) for start in known["ask"]):
        return ("Not run: it changes the running system. Propose it with api_client__propose_improvement: what, why, and what "
                "could go wrong. The owner does it.")
    for rule in known["closed"]:
        if path.startswith(rule["start"]):
            return f"Not run: closed. {rule['why']}"
    return ("Not run: this route is not on the list of what you may call directly. api_client__find_endpoint shows the list; "
            "most things have a tool of their own. Miss one? Propose it with api_client__propose_improvement.")


def find(what: str, limit: int = 12) -> list[dict[str, str]]:
    words = [word for word in re.findall(r"[a-z]{3,}", what.lower())]
    rows = [{"method": method, "path": path, "what": told} for method, paths in rules()["open"].items() for path, told in paths.items()]

    def score(row: dict[str, str]) -> int:
        held = set(re.findall(r"[a-z]{3,}", f"{row['path']} {row['what']}".lower()))
        return sum(1 for word in words if any(one.startswith(word[:5]) or word.startswith(one) for one in held))

    ranked = sorted(rows, key=score, reverse=True) if words else rows
    return [row for row in ranked if not words or score(row)][:limit]
