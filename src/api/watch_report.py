"""How old the last backup is, and which provider refuses its key: the two things that once went unseen.

`scripts/aria_backup.sh` leaves instance/backup_report.json at the end of each run; the gateway of this
process knows a refused key. This module turns both into states, ages and the sentences that the home page,
System health and Aria's health tool show as they are. It reads one file, writes nothing and asks nobody.
"""
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from aria_mind.operator_profile import load_operator_profile
from aria_models import workspace

REPORT_MAX_BYTES = 65536
# The two parts of the report: what each is called when nothing is known of it.
PARTS = {"local": "No backup on this machine is recorded.", "nas": "No delivery to the NAS is recorded."}
SET_UP = ("No backup is recorded yet: scripts/aria_backup.sh leaves a report at each run. "
          "How to let it run every night: docs/operations/backups-and-restore.md.")
RED, AMBER = "red", "amber"


def read_instance_report(instance_path: str, name: str) -> dict | None:
    """A report the host left in the instance directory; None: no directory, no report, or not a readable one."""
    if not instance_path:
        return None
    path = Path(instance_path) / name
    try:
        if not path.is_file() or path.stat().st_size > REPORT_MAX_BYTES:
            return None
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return report if isinstance(report, dict) else None


def _when(at: datetime) -> str:
    """An instant as the owner reads it: his own time zone, named."""
    try:
        zone = ZoneInfo(load_operator_profile().timezone)
    except (ValueError, OSError, KeyError):
        zone = timezone.utc
    local = at.astimezone(zone)
    return f"{local.day} {local:%B %Y, %H:%M} ({zone})"


def _how_long(seconds: float) -> str:
    hours = int(seconds // 3600)
    if hours < 1:
        return "less than an hour"
    if hours < 48:
        return f"{hours} hour{'s' if hours > 1 else ''}"
    days = hours // 24
    return f"{days} day{'s' if days > 1 else ''}"


def _entry(part: object, name: str) -> tuple[dict, datetime | None]:
    """One entry of the report and its time; a time without a zone, or none, is no entry."""
    entry = part.get(name) if isinstance(part, dict) else None
    if not isinstance(entry, dict):
        return {}, None
    try:
        at = datetime.fromisoformat(str(entry.get("at")))
    except ValueError:
        return {}, None
    return (entry, at) if at.tzinfo else ({}, None)


def _words(name: str, good_at: datetime | None, age: float, failed_at: datetime | None, reason: str, fresh: bool) -> str:
    """The sentence for one part. ``failed_at`` is given only when the last run failed."""
    tried = f" The last try failed on {_when(failed_at)}: {reason}." if failed_at else ""
    if name == "local":
        if good_at is None:
            return f"No backup has succeeded yet.{tried}"
        if not fresh:
            return f"No backup for {_how_long(age)}.{tried}"
        if failed_at:
            return f"The last backup failed on {_when(failed_at)}: {reason}. The newest good one is {_how_long(age)} old."
        return f"The last backup is {_how_long(age)} old."
    if good_at is None:
        return f"No backup has reached the NAS yet.{tried}"
    if not fresh:
        return f"The backup did not reach the NAS since {_when(good_at)}, {_how_long(age)} ago.{tried}"
    if failed_at:
        return (f"The last backup did not reach the NAS on {_when(failed_at)}: {reason}. "
                f"The newest copy there is {_how_long(age)} old.")
    return f"The newest copy on the NAS is {_how_long(age)} old."


def _part_answer(name: str, part: object, now: datetime, old_after_hours: float) -> dict:
    """State, age and sentence of one part. ``level``: red without a good copy in time, amber when only the last run failed."""
    good, good_at = _entry(part, "last_success")
    bad, bad_at = _entry(part, "last_failure")
    failed = bad_at is not None and (good_at is None or bad_at > good_at)
    age = max(0.0, (now - good_at).total_seconds()) if good_at else 0.0
    fresh = good_at is not None and age <= old_after_hours * 3600
    state = "failed" if failed else "unknown" if good_at is None else "ok" if fresh else "old"
    reason = str(bad.get("reason") or "no reason is recorded")[:120]
    return {
        "state": state,
        "level": "" if state in ("ok", "unknown") else AMBER if fresh else RED,
        "text": PARTS[name] if state == "unknown" else _words(name, good_at, age, bad_at if failed else None, reason, fresh),
        "age_hours": round(age / 3600, 1) if good_at else None,
        "last_success_at": good_at.isoformat() if good_at else None,
        "run": str(good.get("run") or "")[:40] or None,
        "bytes": good["bytes"] if type(good.get("bytes")) is int else None,
        "last_failure_at": bad_at.isoformat() if bad_at else None,
    }


def backup_answer(report: dict | None, now: datetime) -> dict:
    """The part ``backup`` of GET /health/degraded. ``set_up`` says once how to begin when nothing is recorded."""
    report = report or {}
    limit = float(workspace.value("retention", "backups", "old_after_hours"))
    parts = {name: _part_answer(name, report.get(name), now, limit) for name in PARTS}
    known = [part for part in parts.values() if part["state"] != "unknown"]
    encrypted = report.get("settings_copy_encrypted")
    return {
        **parts,
        "old_after_hours": limit,
        "settings_copy_encrypted": encrypted if isinstance(encrypted, bool) else None,
        "set_up": "" if known else SET_UP,
        "text": " ".join(part["text"] for part in known) or SET_UP,
    }


def keys_answer(keys: list[dict]) -> list[dict]:
    """The part ``provider_keys``: one entry per key the gateway can judge. Neither a key nor a part of one."""
    answer = []
    for key in keys:
        since = key["refused_since"]
        at = datetime.fromtimestamp(since, tz=timezone.utc) if since is not None else None
        answer.append({
            "provider": key["provider"],
            "state": "refused" if at else "no_refusal",
            "refused_since": at.isoformat(timespec="seconds") if at else None,
            "text": f"The key for {key['provider']} is refused since {_when(at)}. "
                    "Put a new one into the settings file and restart." if at
                    else f"No refusal of the key for {key['provider']} was seen since the last start.",
        })
    return answer


def notices(backup: dict, keys: list[dict]) -> list[dict]:
    """The lines at the top of the home page, the worst first; [] when all is well."""
    found = [{"level": RED, "text": key["text"]} for key in keys if key["state"] == "refused"]
    found += [{"level": backup[name]["level"], "text": backup[name]["text"]} for name in PARTS if backup[name]["level"]]
    return sorted(found, key=lambda notice: notice["level"] != RED)
