"""
Auto-sync cron jobs from aria_mind/cron_jobs.yaml → engine_cron_jobs DB table.

Called at API startup to ensure the DB always reflects the YAML source of truth.
Non-destructive: inserts new jobs, updates changed jobs, never deletes. A job that was edited in the
app keeps its edits (``edited_in_app`` in its metadata) until it is reset to the file.
"""

import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import yaml
from sqlalchemy import select

from aria_engine.allowance import CLASS_KEY, job_class
from aria_engine.job_attributes import ATTRIBUTE_KEYS, EDITED_KEY, PAUSED_KEY, job_attributes
from db import AsyncSessionLocal
from db.models import EngineCronJob

logger = logging.getLogger("aria.cron_sync")


# ── Path resolution ──────────────────────────────────────────────────────────

def _resolve_yaml_path() -> Path:
    """Resolve the cron_jobs.yaml path, supporting Docker and local dev."""
    env_path = os.getenv("CRON_JOBS_YAML")
    if env_path:
        return Path(env_path)

    # Docker default (aria_mind is mounted at /aria_mind in compose)
    docker_path = Path("/aria_mind/cron_jobs.yaml")
    if docker_path.exists():
        return docker_path

    # Local dev fallback (relative to project root)
    local_path = Path(__file__).resolve().parent.parent.parent / "aria_mind" / "cron_jobs.yaml"
    if local_path.exists():
        return local_path

    raise FileNotFoundError(
        "cron_jobs.yaml not found. Set CRON_JOBS_YAML env var or ensure "
        "aria_mind/cron_jobs.yaml exists."
    )


# ── YAML parsing helpers ─────────────────────────────────────────────────────

def _parse_schedule(job: Dict[str, Any]) -> str:
    """Extract schedule string from a YAML job ('every' or 'cron')."""
    if "every" in job:
        return str(job["every"])
    if "cron" in job:
        return str(job["cron"])
    raise ValueError(f"Job '{job.get('name', '?')}' has no 'every' or 'cron' field")


# The time limit of a job that states none. Every job of the file states its own (S-256).
DEFAULT_MAX_DURATION_SECONDS = 300


def _transform_job(job: Dict[str, Any]) -> Dict[str, Any]:
    """Transform a YAML job dict into column values for EngineCronJob."""
    name = job["name"]
    payload_type = job.get("payload_type", "prompt")
    if payload_type not in {"prompt", "skill", "pipeline"}:
        raise ValueError(f"Unsupported payload_type for job {name}: {payload_type}")
    return {
        "id": name,
        "name": name.replace("_", " ").title(),
        "schedule": _parse_schedule(job),
        "agent_id": job.get("agent", "aria"),
        "enabled": job.get("enabled", True),
        "payload_type": payload_type,
        "payload": job.get("text", ""),
        "session_mode": job.get("session", "isolated"),
        "max_duration_seconds": int(job.get("max_duration_seconds", DEFAULT_MAX_DURATION_SECONDS)),
        "retry_count": int(job.get("retry_count", 1 if job.get("enabled", True) else 0)),
        # Whose requests the job makes (S-147): the agent's own only when the file says so.
        # What else the file says of the job (S-256): read from the row by the scheduler and the routes.
        "metadata_json": {CLASS_KEY: job_class(job.get(CLASS_KEY)), **job_attributes(job)},
    }


# ── Who owns the switch of a job (U-3) ───────────────────────────────────────

def _start_disabled() -> bool:
    """Whether a job new to the database starts disabled and a row keeps the switch it has.
    Off unless CRON_JOBS_START_DISABLED says so: then the file decides at every start, as before."""
    return os.getenv("CRON_JOBS_START_DISABLED", "false").strip().lower() in ("true", "1", "yes")


def _with_operator_switch(job_data: Dict[str, Any], existing_row: Any, start_disabled: bool) -> Dict[str, Any]:
    """The job as it is written when the operator owns the switch: disabled when it is new,
    with the switch of its row otherwise. Unchanged when the setting is off."""
    if not start_disabled:
        return job_data
    return {**job_data, "enabled": existing_row.enabled if existing_row is not None else False}


# ── Core sync function ──────────────────────────────────────────────────────

async def sync_cron_jobs_from_yaml(*, reset: str | None = None) -> Dict[str, int]:
    """
    Read cron_jobs.yaml and sync into the engine_cron_jobs DB table.

    - INSERT jobs present in YAML but missing from DB.
    - UPDATE schedule/payload if they changed (preserves runtime state).
    - SKIP jobs that are already up-to-date.
    - Never DELETE DB rows missing from YAML.
    - KEEP a job edited in the app, unless ``reset`` names it (or is "*": every one).

    Returns:
        {"inserted": N, "updated": N, "unchanged": N}
    """
    yaml_path = _resolve_yaml_path()
    logger.info("Loading cron jobs from %s", yaml_path)

    with open(yaml_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    raw_jobs: List[Dict[str, Any]] = data.get("jobs", [])
    if not raw_jobs:
        logger.warning("No jobs found in %s", yaml_path)
        return {"inserted": 0, "updated": 0, "unchanged": 0}

    transformed = [_transform_job(j) for j in raw_jobs]
    stats = {"inserted": 0, "updated": 0, "unchanged": 0}
    start_disabled = _start_disabled()

    async with AsyncSessionLocal() as session:
        async with session.begin():
            # Fetch all existing cron jobs in one query
            result = await session.execute(select(EngineCronJob))
            existing = {row.id: row for row in result.scalars().all()}

            for job_data in transformed:
                job_id = job_data["id"]
                existing_row = existing.get(job_id)
                job_data = _with_operator_switch(job_data, existing_row, start_disabled)
                if existing_row is not None and (existing_row.metadata_json or {}).get(PAUSED_KEY):
                    job_data = {**job_data, "enabled": False}
                if existing_row is not None and (existing_row.metadata_json or {}).get(EDITED_KEY):
                    if reset not in (job_id, "*"):
                        stats["unchanged"] += 1
                        continue
                    existing_row.metadata_json = {k: v for k, v in existing_row.metadata_json.items() if k != EDITED_KEY}

                if existing_row is None:
                    # INSERT new job
                    new_job = EngineCronJob(**job_data)
                    session.add(new_job)
                    stats["inserted"] += 1
                    logger.info("Inserted cron job: %s", job_id)
                else:
                    # Check if schedule or payload changed
                    changed = False
                    if existing_row.schedule != job_data["schedule"]:
                        changed = True
                    if existing_row.payload != job_data["payload"]:
                        changed = True
                    if existing_row.payload_type != job_data["payload_type"]:
                        changed = True
                    if existing_row.agent_id != job_data["agent_id"]:
                        changed = True
                    if existing_row.enabled != job_data["enabled"]:
                        changed = True
                    if existing_row.session_mode != job_data["session_mode"]:
                        changed = True
                    if existing_row.max_duration_seconds != job_data["max_duration_seconds"]:
                        changed = True
                    if existing_row.retry_count != job_data["retry_count"]:
                        changed = True
                    job_class_now = job_data["metadata_json"][CLASS_KEY]
                    if (existing_row.metadata_json or {}).get(CLASS_KEY) != job_class_now:
                        changed = True
                    attributes_now = job_attributes(job_data["metadata_json"])
                    if job_attributes(existing_row.metadata_json) != attributes_now:
                        changed = True

                    if changed:
                        # UPDATE only config fields — preserve runtime state
                        existing_row.name = job_data["name"]
                        existing_row.schedule = job_data["schedule"]
                        existing_row.agent_id = job_data["agent_id"]
                        existing_row.enabled = job_data["enabled"]
                        existing_row.payload_type = job_data["payload_type"]
                        existing_row.payload = job_data["payload"]
                        existing_row.session_mode = job_data["session_mode"]
                        existing_row.max_duration_seconds = job_data["max_duration_seconds"]
                        existing_row.retry_count = job_data["retry_count"]
                        # The other keys of the row's metadata are kept.
                        kept = {k: v for k, v in (existing_row.metadata_json or {}).items() if k not in ATTRIBUTE_KEYS}
                        existing_row.metadata_json = {**kept, CLASS_KEY: job_class_now, **attributes_now}
                        existing_row.updated_at = datetime.now(timezone.utc)
                        stats["updated"] += 1
                        logger.info("Updated cron job: %s", job_id)
                    else:
                        stats["unchanged"] += 1
                        logger.debug("Unchanged cron job: %s", job_id)

    logger.info(
        "Cron sync complete: %d inserted, %d updated, %d unchanged",
        stats["inserted"], stats["updated"], stats["unchanged"],
    )
    return stats
