"""The team: personas and agents Aria adds after a vote, and takes back (src/api/team_members.py)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

import team_jobs
import team_members
from deps import get_db, verified_caller
from routers.engine_agents import get_pool

router = APIRouter(prefix="/engine/team", tags=["engine-team"])


class NewPersona(BaseModel):
    name: str = Field(min_length=3, max_length=40)
    description: str = Field(min_length=20, max_length=400, description="What it is for, in one or two sentences")
    how_it_works: str = Field(min_length=40, max_length=1200, description="What the agent is told: how this persona works and what it looks at first")
    keywords: list[str] = Field(min_length=3, max_length=14)
    agent: str = Field(description="The agent that works in it")
    roundtable_id: str | None = None
    emoji: str = Field(default="🎭", max_length=10)


class NewAgent(BaseModel):
    name: str = Field(min_length=3, max_length=40)
    good_for: str = Field(min_length=20, max_length=300, description="What it is asked for")
    focus: str = Field(min_length=3, max_length=50, description="An existing persona")
    skills: list[str] = Field(default_factory=list, max_length=12)
    roundtable_id: str | None = None


class NewJob(BaseModel):
    name: str = Field(min_length=3, max_length=40)
    schedule: str = Field(min_length=2, max_length=80)
    text: str = Field(min_length=60, max_length=4000, description="What the agent is told at each run, complete in itself")
    agent: str = "aria"
    max_minutes: int = Field(default=5, ge=1, le=15)
    roundtable_id: str | None = None
    emoji: str = Field(default="🗓️", max_length=10)


class JobSwitch(BaseModel):
    on: bool
    reason: str = Field(min_length=5, max_length=300)


async def _may_change_the_team(request: Request) -> None:
    from agents_sync import declared_agents
    from aria_engine.team import HANDS_ON

    caller = await verified_caller(request)
    if caller.operator or HANDS_ON in declared_agents().get(caller.agent or "", {}).get("skills", []):
        return
    raise HTTPException(403, "Only the orchestrator, or the owner, changes the team.")


async def _reload(pool) -> None:
    await pool.load_agents()


@router.post("/personas", status_code=201, dependencies=[Depends(_may_change_the_team)])
async def add_persona(body: NewPersona, db: AsyncSession = Depends(get_db)):
    """Add a persona: nothing like it exists and a roundtable voted for it."""
    return await team_members.add_persona(db, **body.model_dump())


@router.post("/agents", status_code=201, dependencies=[Depends(_may_change_the_team)])
async def add_agent(body: NewAgent, db: AsyncSession = Depends(get_db), pool=Depends(get_pool)):
    """Add an agent: nothing like it exists, a roundtable voted for it, and its skills are held by a delegate already."""
    told = await team_members.add_agent(db, **body.model_dump())
    await _reload(pool)
    return told


@router.post("/jobs", status_code=201, dependencies=[Depends(_may_change_the_team)])
async def add_job(body: NewJob, db: AsyncSession = Depends(get_db)):
    """Add a job: no job does it already, a roundtable voted for it, at most once an hour, on her own allowance."""
    return await team_jobs.add_job(db, **body.model_dump())


@router.patch("/jobs/{job_id}", dependencies=[Depends(_may_change_the_team)])
async def switch_job(job_id: str, body: JobSwitch, db: AsyncSession = Depends(get_db)):
    """Pause a job that is not core, or let it run again."""
    return await team_jobs.switch_job(db, job_id, body.on, body.reason)


@router.post("/jobs/{job_id}/run", status_code=202, dependencies=[Depends(_may_change_the_team)])
async def run_job(job_id: str, db: AsyncSession = Depends(get_db)):
    """Start a job that is not core now, at most once an hour."""
    return await team_jobs.run_job(db, job_id)


@router.delete("/jobs/{job_id}", dependencies=[Depends(_may_change_the_team)])
async def delete_job(job_id: str, db: AsyncSession = Depends(get_db)):
    """Delete a job she added; one of the project can only be paused."""
    return await team_jobs.delete_job(db, job_id)


@router.delete("/{name}", dependencies=[Depends(_may_change_the_team)])
async def retire(name: str, db: AsyncSession = Depends(get_db), pool=Depends(get_pool)):
    """Take back a persona or an agent that was added; what the project declares stays."""
    told = await team_members.retire(db, name)
    await _reload(pool)
    return told
