"""Scheduled jobs Aria runs her team with: she adds her own, pauses what is not core, and deletes her own.

Core jobs keep her awake and safe (``core: true`` in aria_mind/cron_jobs.yaml); no route here touches them. A job of
hers needs a roundtable that voted for it, runs at most once an hour on her own share of the daily requests, and is
compared by meaning with the jobs that exist. A pause outlives a restart: the sync of the file keeps it.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select

import agents_sync
from aria_engine.allowance import CLASS_KEY
from aria_engine.job_attributes import CORE_KEY, ICON_KEY, PAUSED_KEY
from aria_engine.scheduler import RUN_REQUESTED_KEY
from db.models import ActivityLog, EngineCronJob
from team_members import ALIKE, _nearest, _vote, slug

MOST_JOBS = 8
OWN_CLASS = "agent"  # her own share, never the one kept for the operator's jobs
_TEXT = 700


def checked_schedule(schedule: str) -> str:
    """The schedule when it starts at most once an hour: "6h", or six cron fields (UTC), with CRON_TZ= before them."""
    text = " ".join(schedule.split())
    if re.fullmatch(r"([1-9]|[1-9]\d|1[0-5]\d|16[0-8])h", text):
        return text
    fields = re.sub(r"^CRON_TZ=[A-Za-z_/+-]+ ", "", text).split()
    if len(fields) == 6 and fields[0] == "0" and re.fullmatch(r"[0-5]?\d", fields[1]) and all(re.fullmatch(r"[\d*/,-]+", one) for one in fields[2:]):
        return text
    raise HTTPException(422, "schedule: at most once an hour. '6h' for every six hours, or six cron fields in UTC: '0 30 7 * * *' is "
                             "every day at 07:30, '0 0 9 * * 1' each Monday at 09:00. 'CRON_TZ=Europe/Zurich ' may stand before them.")


def _held(row: Any) -> dict[str, Any]:
    return dict(row.metadata_json) if isinstance(row.metadata_json, dict) else {}


async def _job(db, job_id: str):
    row = (await db.execute(select(EngineCronJob).where(EngineCronJob.id == job_id).with_for_update())).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, f"There is no job {job_id}. schedule__list_jobs shows them.")
    if _held(row).get(CORE_KEY):
        raise HTTPException(403, f"{job_id} is a core job: it keeps you awake and safe. Nothing was changed. If it is wrong, say so "
                                 "with api_client__propose_improvement.")
    return row


def _shown(row: Any) -> dict[str, Any]:
    held = _held(row)
    return {"job": row.id, "schedule": row.schedule, "agent": row.agent_id, "enabled": row.enabled, "yours": bool(held.get("added")),
            **({"paused": held[PAUSED_KEY]} if held.get(PAUSED_KEY) else {})}


async def add_job(db, *, name: str, schedule: str, agent: str, text: str, max_minutes: int, roundtable_id: str | None, emoji: str) -> dict[str, Any]:
    job_id, when, team = slug(name), checked_schedule(schedule), agents_sync.declared_agents()
    if agent != "aria" and (not team.get(agent, {}).get("delegate_focus") or team[agent].get("isolated")):
        raise HTTPException(422, "agent: aria, or one of your team (agent_manager__who_can).")
    rows = (await db.execute(select(EngineCronJob))).scalars().all()
    if any(row.id == job_id for row in rows):
        raise HTTPException(409, f"A job {job_id} exists already. Nothing was changed.")
    if sum(1 for row in rows if _held(row).get("added")) >= MOST_JOBS:
        raise HTTPException(409, f"You have {MOST_JOBS} jobs of your own, the most there can be. Delete one first.")
    near, score = await _nearest(f"{name}: {text}"[:_TEXT], {row.id: f"{row.name}: {row.payload}"[:_TEXT] for row in rows if row.enabled})
    if score >= ALIKE:
        raise HTTPException(409, f"Nothing was added: the job {near} does almost the same (likeness {score:.2f}, the limit is {ALIKE}).")
    vote = await _vote(db, roundtable_id, "job", name, near)
    row = EngineCronJob(
        id=job_id, name=name.strip()[:200], schedule=when, agent_id=agent, enabled=True, payload_type="prompt", payload=text.strip(),
        session_mode="isolated", max_duration_seconds=max_minutes * 60, retry_count=0,
        metadata_json={CLASS_KEY: OWN_CLASS, ICON_KEY: emoji, "added": {"by": "aria", **vote}})
    db.add(row)
    db.add(ActivityLog(action="team.job_added", skill="schedule", success=True, details={"job": job_id, "schedule": when, "agent": agent,
                                                                                        "yes": vote["yes"], "no": vote["no"]}))
    await db.commit()
    return {**_shown(row), "nearest": near, "likeness": round(score, 2), "starts": "The scheduler reads it within a minute."}


async def switch_job(db, job_id: str, on: bool, reason: str) -> dict[str, Any]:
    row = await _job(db, job_id)
    held = _held(row)
    if on and not row.enabled and (held.get(PAUSED_KEY) or {}).get("by") != "aria":
        raise HTTPException(403, f"{job_id} was switched off by the owner, not by you. Ask with api_client__propose_improvement.")
    held.pop(PAUSED_KEY, None)
    if not on:
        held[PAUSED_KEY] = {"by": "aria", "reason": reason.strip()[:300], "at": datetime.now(timezone.utc).isoformat()}
    row.enabled, row.metadata_json = on, held
    db.add(ActivityLog(action="team.job_resumed" if on else "team.job_paused", skill="schedule", success=True,
                       details={"job": job_id, "reason": reason.strip()[:300]}))
    await db.commit()
    return _shown(row)


async def run_job(db, job_id: str) -> dict[str, Any]:
    """Start a job now, beside its schedule: not a core one, not one that is off, and at most once an hour."""
    row = await _job(db, job_id)
    held, now = _held(row), datetime.now(timezone.utc)
    if not row.enabled:
        raise HTTPException(409, f"{job_id} is switched off, so it was not started. schedule__switch_job lets it run again if you paused it.")
    if held.get(RUN_REQUESTED_KEY) or row.last_status == "running":
        raise HTTPException(409, f"{job_id} is starting or at work already. Nothing was added.")
    if row.last_run_at and now - row.last_run_at < timedelta(hours=1):
        raise HTTPException(409, f"{job_id} ran at {row.last_run_at:%H:%M} UTC, less than an hour ago. It was not started again.")
    row.metadata_json = {**held, RUN_REQUESTED_KEY: now.isoformat()}
    db.add(ActivityLog(action="team.job_started", skill="schedule", success=True, details={"job": job_id}))
    await db.commit()
    return {**_shown(row), "starts": "Within a minute, in a session of its own. How it went: schedule__list_jobs (last_run_at, last_status)."}


async def delete_job(db, job_id: str) -> dict[str, Any]:
    row = await _job(db, job_id)
    if not _held(row).get("added"):
        raise HTTPException(403, f"{job_id} belongs to the project, so it is not deleted. You can pause it: schedule__switch_job.")
    kept = {"job": row.id, "schedule": row.schedule, "agent": row.agent_id, "text": row.payload}
    await db.delete(row)
    db.add(ActivityLog(action="team.job_deleted", skill="schedule", success=True, details=kept))
    await db.commit()
    return {"deleted": job_id, "kept_in": "your activities (team.job_deleted), with its text"}
