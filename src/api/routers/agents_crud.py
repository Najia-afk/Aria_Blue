"""
Agent CRUD Router — manage the agent catalog stored in ``aria_engine.agent_state``.

Endpoints:
  GET    /agents/db                    — list all agents (with filtering)
  GET    /agents/db/{agent_id}         — get one agent
  POST   /agents/db                    — create a new agent
  PUT    /agents/db/{agent_id}         — update an agent
  DELETE /agents/db/{agent_id}         — delete an agent
  POST   /agents/db/{agent_id}/enable  — enable agent
  POST   /agents/db/{agent_id}/disable — disable agent
  POST   /agents/db/enable-core        — enable core agents derived from DB hierarchy
  POST   /agents/db/enable-all         — enable all non-terminated agents
  POST   /agents/db/sync               — re-sync from AGENTS.md → DB
"""
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

import agents_sync

logger = logging.getLogger("aria.api.agents_crud")

router = APIRouter(tags=["Agents DB"])


# ── Pydantic Schemas ─────────────────────────────────────────────────────────

class AgentCreate(BaseModel):
    agent_id: str = Field(..., min_length=1, max_length=100)
    display_name: str = Field(default="", max_length=200)
    agent_type: str = Field(default="agent", max_length=30)
    parent_agent_id: str | None = None
    model: str = Field(..., min_length=1, max_length=200)
    fallback_model: str | None = None
    temperature: float = 0.7
    max_tokens: int = Field(default=4096, ge=1)
    system_prompt: str | None = None
    focus_type: str | None = None
    skills: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    enabled: bool = True
    timeout_seconds: int = 600
    rate_limit: dict = Field(default_factory=dict)
    metadata: dict = Field(default_factory=dict)
    good_for: str = Field(default="", max_length=300, description="What Aria can hand to it; empty: only the owner talks to it")


class AgentUpdate(BaseModel):
    display_name: str | None = None
    agent_type: str | None = None
    parent_agent_id: str | None = None
    model: str | None = None
    fallback_model: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    system_prompt: str | None = None
    focus_type: str | None = None
    skills: list[str] | None = None
    capabilities: list[str] | None = None
    enabled: bool | None = None
    status: str | None = None
    timeout_seconds: int | None = None
    rate_limit: dict | None = None
    metadata: dict | None = None
    good_for: str | None = Field(default=None, max_length=300)


class AgentResponse(BaseModel):
    agent_id: str
    display_name: str
    agent_type: str
    parent_agent_id: str | None
    model: str
    fallback_model: str | None
    temperature: float
    max_tokens: int
    system_prompt: str | None
    focus_type: str | None
    status: str
    enabled: bool
    skills: list[str]
    capabilities: list[str]
    current_session_id: str | None
    current_task: str | None
    consecutive_failures: int
    pheromone_score: float
    timeout_seconds: int
    rate_limit: dict
    last_active_at: str | None
    app_managed: bool = False
    metadata: dict
    good_for: str = ""
    in_file: bool = False  # aria_mind/AGENTS.md declares it: what it is good for is written there
    created_at: str | None
    updated_at: str | None


# ── Helpers ──────────────────────────────────────────────────────────────────

async def _get_db():
    try:
        from db import AsyncSessionLocal
    except ImportError:
        from .db import AsyncSessionLocal
    async with AsyncSessionLocal() as db:
        yield db


def _declared_in_file(agent_id: str) -> dict[str, Any] | None:
    declared = agents_sync.declared_agents().get(agent_id)
    return None if declared is None or declared.get("in_app") else declared


def _set_good_for(row, text: str) -> None:
    """Make an agent of the owner one Aria can hand work to, or take that back."""
    declared, text = _declared_in_file(row.agent_id), " ".join(text.split())
    if declared is not None:
        if text != declared.get("good_for", ""):
            raise HTTPException(409, f"What '{row.agent_id}' is good for is written in aria_mind/AGENTS.md. Nothing was changed.")
        return
    held = dict(row.metadata_json or {})
    if text:
        held = {"mind_files": agents_sync.MIND_FILES, **held, "added": {**held.get("added", {}), "good_for": text}}
    else:
        held.pop("added", None)
    row.metadata_json = held


async def _reload_pool(request: Request | None) -> None:
    """Give the change to the agents in memory: a roundtable or a swarm uses those, not the rows,
    and Aria hands work to the ones that say what they are good for."""
    try:
        async for db in _get_db():
            await agents_sync.load_added(db)
    except Exception as exc:
        logger.warning("Added agents not read again: %s", exc)
    pool = getattr(request.app.state, "agent_pool", None) if request is not None else None
    if pool is not None:
        try:
            await pool.load_agents()
        except Exception as exc:
            logger.warning("Agents in memory not reloaded: %s", exc)


def _dt_iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    dt = value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat()


def _row_to_response(row) -> AgentResponse:
    declared = _declared_in_file(row.agent_id)
    return AgentResponse(
        good_for=(declared or (row.metadata_json or {}).get("added") or {}).get("good_for", ""),
        in_file=declared is not None,
        agent_id=row.agent_id,
        display_name=row.display_name or "",
        agent_type=getattr(row, "agent_type", None) or "agent",
        parent_agent_id=getattr(row, "parent_agent_id", None),
        model=row.model,
        fallback_model=getattr(row, "fallback_model", None),
        temperature=0.7 if row.temperature is None else float(row.temperature),
        max_tokens=row.max_tokens or 4096,
        system_prompt=row.system_prompt,
        focus_type=row.focus_type,
        status=row.status or "idle",
        enabled=getattr(row, "enabled", True) if hasattr(row, "enabled") else True,
        skills=getattr(row, "skills", None) or [],
        capabilities=getattr(row, "capabilities", None) or [],
        current_session_id=str(row.current_session_id) if row.current_session_id else None,
        current_task=row.current_task,
        consecutive_failures=row.consecutive_failures or 0,
        pheromone_score=0.5 if row.pheromone_score is None else float(row.pheromone_score),
        timeout_seconds=getattr(row, "timeout_seconds", None) or 600,
        rate_limit=getattr(row, "rate_limit", None) or {},
        last_active_at=_dt_iso_utc(row.last_active_at),
        app_managed=getattr(row, "app_managed", False) or False,
        metadata=row.metadata_json if hasattr(row, "metadata_json") else (getattr(row, "metadata", None) or {}),
        created_at=_dt_iso_utc(row.created_at),
        updated_at=_dt_iso_utc(row.updated_at),
    )


def _keep_isolation(row, updates: dict[str, Any]) -> None:
    """Keep ``isolated``, and the skills, prompt and mind files of an isolated agent, as stored.

    An isolated agent is declared in aria_mind/AGENTS.md and written by the agent sync only.
    An update that asks for other values is refused, so isolation is not switched off and
    neither the skills, the prompt nor the mind files are replaced through this route.
    """
    from aria_engine.tool_registry import isolation_refusal, metadata_marks_isolated

    reason = isolation_refusal(row.metadata_json, row.skills, row.system_prompt, updates)
    if reason:
        raise HTTPException(409, reason)
    isolated = metadata_marks_isolated(row.metadata_json)
    if "metadata" in updates:
        new_meta = dict(updates["metadata"] or {})
        new_meta.pop("isolated", None)
        if isolated:
            new_meta["isolated"] = True
            new_meta.pop("mind_files", None)
            if "mind_files" in row.metadata_json:
                new_meta["mind_files"] = row.metadata_json["mind_files"]
        updates["metadata"] = new_meta
    if isolated:
        updates.pop("skills", None)
        updates.pop("system_prompt", None)


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/agents/db", response_model=list[AgentResponse])
async def list_agents_db(
    agent_type: str | None = Query(default=None, description="Filter by type: agent, sub_agent, sub_aria, swarm, focus"),
    focus_type: str | None = Query(default=None, description="Filter by focus type"),
    status: str | None = Query(default=None, description="Filter by status: idle, busy, error, disabled"),
    enabled: bool | None = Query(default=None, description="Filter by enabled state"),
    parent: str | None = Query(default=None, description="Filter by parent agent ID"),
):
    """List all agents from DB, with optional filtering."""
    from db.models import EngineAgentState

    async for db in _get_db():
        q = select(EngineAgentState).order_by(EngineAgentState.agent_id.asc())
        if agent_type is not None:
            q = q.where(EngineAgentState.agent_type == agent_type)
        if focus_type is not None:
            q = q.where(EngineAgentState.focus_type == focus_type)
        if status is not None:
            q = q.where(EngineAgentState.status == status)
        if enabled is not None:
            q = q.where(EngineAgentState.enabled == enabled)
        if parent is not None:
            q = q.where(EngineAgentState.parent_agent_id == parent)

        result = await db.execute(q)
        rows = result.scalars().all()
        return [_row_to_response(r) for r in rows]


@router.get("/agents/db/{agent_id}", response_model=AgentResponse)
async def get_agent_db(agent_id: str):
    """Get a single agent by ID."""
    from db.models import EngineAgentState

    async for db in _get_db():
        result = await db.execute(
            select(EngineAgentState).where(EngineAgentState.agent_id == agent_id)
        )
        row = result.scalar_one_or_none()
        if not row:
            raise HTTPException(404, f"Agent '{agent_id}' not found")
        return _row_to_response(row)


@router.post("/agents/db", response_model=AgentResponse, status_code=201)
async def create_agent_db(body: AgentCreate, request: Request = None):
    """Create a new agent entry.

    ``isolated`` is not accepted in the metadata, whatever the agent id: no route sets the flag.
    """
    from db.models import EngineAgentState

    from aria_engine.tool_registry import DECLARED_ISOLATED

    if "isolated" in body.metadata:
        raise HTTPException(
            409, f"'isolated' is not set here: {DECLARED_ISOLATED}. Nothing was saved."
        )

    async for db in _get_db():
        existing = await db.execute(
            select(EngineAgentState).where(EngineAgentState.agent_id == body.agent_id)
        )
        if existing.scalar_one_or_none():
            raise HTTPException(409, f"Agent '{body.agent_id}' already exists")

        row = EngineAgentState(
            agent_id=body.agent_id,
            display_name=body.display_name,
            agent_type=body.agent_type,
            parent_agent_id=body.parent_agent_id,
            model=body.model,
            fallback_model=body.fallback_model,
            temperature=body.temperature,
            max_tokens=body.max_tokens,
            system_prompt=body.system_prompt,
            focus_type=body.focus_type,
            skills=body.skills,
            capabilities=body.capabilities,
            enabled=body.enabled,
            timeout_seconds=body.timeout_seconds,
            rate_limit=body.rate_limit,
            metadata_json=body.metadata,
        )
        _set_good_for(row, body.good_for)
        db.add(row)
        await db.commit()
        registry = getattr(request.app.state, "tool_registry", None) if request is not None else None
        if registry is not None:  # the skills every agent has, which the others get at the start
            import installed_modules
            from db import AsyncSessionLocal
            await installed_modules.wire_agent_skills(registry, AsyncSessionLocal)
        await _reload_pool(request)
        await db.refresh(row)
        return _row_to_response(row)


@router.put("/agents/db/{agent_id}", response_model=AgentResponse)
async def update_agent_db(agent_id: str, body: AgentUpdate, request: Request = None):
    """Update an existing agent. Only provided fields are changed.

    ``isolated``, and the skills, the system prompt and the mind files of an isolated
    agent, are kept as stored; a request that asks for other values is refused with 409.
    """
    from db.models import EngineAgentState

    async for db in _get_db():
        result = await db.execute(
            select(EngineAgentState).where(EngineAgentState.agent_id == agent_id)
        )
        row = result.scalar_one_or_none()
        if not row:
            raise HTTPException(404, f"Agent '{agent_id}' not found")

        updates = body.model_dump(exclude_unset=True)
        _keep_isolation(row, updates)
        if "metadata" in updates:
            updates["metadata_json"] = updates.pop("metadata")
        good_for = updates.pop("good_for", None)
        for key, value in updates.items():
            setattr(row, key, value)
        if good_for is not None:
            _set_good_for(row, good_for)
        row.app_managed = True
        row.updated_at = datetime.now(timezone.utc)
        await db.commit()
        await _reload_pool(request)
        await db.refresh(row)
        return _row_to_response(row)


@router.delete("/agents/db/{agent_id}")
async def delete_agent_db(agent_id: str, request: Request = None):
    """Delete an agent entry. The row of an isolated agent is not deleted (409)."""
    from db.models import EngineAgentState

    from aria_engine.tool_registry import DECLARED_ISOLATED, metadata_marks_isolated

    async for db in _get_db():
        result = await db.execute(
            select(EngineAgentState).where(EngineAgentState.agent_id == agent_id)
        )
        row = result.scalar_one_or_none()
        if not row:
            raise HTTPException(404, f"Agent '{agent_id}' not found")
        if metadata_marks_isolated(row.metadata_json):
            raise HTTPException(
                409,
                f"An isolated agent is not deleted here: {DECLARED_ISOLATED}. Nothing was deleted.",
            )
        await db.delete(row)
        await db.commit()
        await _reload_pool(request)
        return {"status": "deleted", "agent_id": agent_id}


@router.post("/agents/db/{agent_id}/enable")
async def enable_agent(agent_id: str, request: Request = None):
    """Enable an agent."""
    from db.models import EngineAgentState

    async for db in _get_db():
        result = await db.execute(
            select(EngineAgentState).where(EngineAgentState.agent_id == agent_id)
        )
        row = result.scalar_one_or_none()
        if not row:
            raise HTTPException(404, f"Agent '{agent_id}' not found")
        row.enabled = True
        row.status = "idle"
        row.updated_at = datetime.now(timezone.utc)
        await db.commit()
        await _reload_pool(request)
        return {"status": "enabled", "agent_id": agent_id}


@router.post("/agents/db/{agent_id}/disable")
async def disable_agent(agent_id: str, request: Request = None):
    """Disable an agent."""
    from db.models import EngineAgentState

    async for db in _get_db():
        result = await db.execute(
            select(EngineAgentState).where(EngineAgentState.agent_id == agent_id)
        )
        row = result.scalar_one_or_none()
        if not row:
            raise HTTPException(404, f"Agent '{agent_id}' not found")
        row.enabled = False
        row.status = "disabled"
        row.updated_at = datetime.now(timezone.utc)
        await db.commit()
        await _reload_pool(request)
        return {"status": "disabled", "agent_id": agent_id}


@router.post("/agents/db/enable-core")
async def enable_core_agents():
    """Enable top-level agents derived from AGENTS.md-imported table state."""
    from db.models import EngineAgentState

    async for db in _get_db():
        core_stmt = select(EngineAgentState.agent_id).where(
            EngineAgentState.parent_agent_id.is_(None)
        )
        core_result = await db.execute(core_stmt)
        core_agent_ids = {row[0] for row in core_result.fetchall() if row and row[0]}

        if not core_agent_ids:
            return {
                "status": "enabled_core",
                "enabled_count": 0,
                "enabled_agents": [],
                "core_agents": [],
                "missing_agents": [],
            }

        result = await db.execute(
            select(EngineAgentState).where(EngineAgentState.agent_id.in_(core_agent_ids))
        )
        rows = result.scalars().all()

        now = datetime.now(timezone.utc)
        enabled_ids: list[str] = []
        existing_ids = {row.agent_id for row in rows}
        missing_ids = sorted(core_agent_ids.difference(existing_ids))

        for row in rows:
            row.enabled = True
            row.status = "idle"
            row.updated_at = now
            enabled_ids.append(row.agent_id)

        await db.commit()
        return {
            "status": "enabled_core",
            "enabled_count": len(enabled_ids),
            "enabled_agents": sorted(enabled_ids),
            "core_agents": sorted(core_agent_ids),
            "missing_agents": missing_ids,
        }


@router.post("/agents/db/enable-all")
async def enable_all_agents():
    """Enable all agents except explicitly terminated ones."""
    from db.models import EngineAgentState

    async for db in _get_db():
        result = await db.execute(
            select(EngineAgentState).where(EngineAgentState.status != "terminated")
        )
        rows = result.scalars().all()

        now = datetime.now(timezone.utc)
        enabled_ids: list[str] = []

        for row in rows:
            row.enabled = True
            row.status = "idle"
            row.updated_at = now
            enabled_ids.append(row.agent_id)

        await db.commit()
        return {
            "status": "enabled_all",
            "enabled_count": len(enabled_ids),
            "enabled_agents": sorted(enabled_ids),
        }


@router.post("/agents/db/sync")
async def sync_agents_from_md(request: Request, force: bool = False, agent_id: str | None = Query(default=None, max_length=100)):
    """Sync agents from AGENTS.md → DB (upsert), then reload in-memory pool.

    Pass ``?force=true`` to overwrite every edited row, ``?agent_id=`` to reset that one to the file.
    """
    try:
        from agents_sync import sync_agents_from_markdown
    except ImportError:
        from .agents_sync import sync_agents_from_markdown
    try:
        from db import AsyncSessionLocal
    except ImportError:
        from .db import AsyncSessionLocal

    if agent_id is not None:
        from db.models import EngineAgentState
        if _declared_in_file(agent_id) is None:
            raise HTTPException(404, f"'{agent_id}' is not in AGENTS.md. Nothing was changed.")
        async with AsyncSessionLocal() as db:
            if (row := (await db.execute(select(EngineAgentState).where(EngineAgentState.agent_id == agent_id))).scalar_one_or_none()) is not None:
                row.app_managed = False
                await db.commit()
    stats = await sync_agents_from_markdown(AsyncSessionLocal, force=force)

    # Reload the in-memory agent pool so roundtable/swarm see the new state
    pool = getattr(request.app.state, "agent_pool", None)
    if pool is not None:
        try:
            reloaded = await pool.load_agents()
            stats["pool_reloaded"] = reloaded
        except Exception as e:
            stats["pool_reload_error"] = str(e)

    return {"status": "synced", **stats}
