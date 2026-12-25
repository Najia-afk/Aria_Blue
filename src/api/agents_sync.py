"""
Agent Sync — parse AGENTS.md and upsert into aria_engine.agent_state.

Called by POST /agents/db/sync and optionally on startup.
Respects ``app_managed`` flag — rows edited via API/UI are skipped
unless ``force=True`` is passed. A model reference missing from the active
catalog is repaired from AGENTS.md because the configured route no longer exists.
One exception: ``isolated`` and the skills of an isolated agent are declared
in AGENTS.md only, so they are written on every row, app-managed or not.

When ``ARIA_SKILL_AUTO_WIRE=true`` (default), the ``skills`` column is
only added to, NOT overwritten, on existing rows — the auto-wiring engine in
ToolRegistry.build_agent_skill_map() manages it instead.
"""
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from aria_engine.config import AT_HOME, NO_STAND_IN
from aria_models.loader import (
    get_fallback_chain,
    get_model_entry,
    get_primary_model_full,
)

logger = logging.getLogger("aria.api.agents_sync")

# Known paths to AGENTS.md (try in order)
_AGENTS_MD_PATHS = [
    Path("/aria_mind/AGENTS.md"),       # Docker mount
    Path("aria_mind/AGENTS.md"),         # Local dev
]


def _find_agents_md() -> Path | None:
    for p in _AGENTS_MD_PATHS:
        if p.exists():
            return p
    return None


def _parse_agents_md(text: str) -> list[dict[str, Any]]:
    """
    Parse AGENTS.md and extract agent YAML blocks.

    Each agent section has a ```yaml block with fields like:
    id, display_name, focus, model, fallback, parent, delegate_focus, skills, capabilities,
    timeout, rate_limit
    """
    agents: list[dict[str, Any]] = []

    # Find all yaml code blocks
    yaml_blocks = re.findall(r"```yaml\s*\n(.*?)```", text, re.DOTALL)

    for block in yaml_blocks:
        try:
            data = yaml.safe_load(block)
        except yaml.YAMLError:
            continue

        if not isinstance(data, dict):
            continue

        # Skip non-agent blocks (e.g. "Web Access Rules")
        if "id" not in data:
            continue

        agent_id = str(data["id"])
        focus = data.get("focus", "")
        model_value = str(data.get("model", "primary")).strip()
        fallback_value = str(data.get("fallback", "fallback")).strip()

        if model_value.lower() in {"", "primary", "primary_model", "models.yaml"}:
            model = get_primary_model_full()
        else:
            model = model_value

        if fallback_value.lower() in {"", "fallback", "fallback_model"}:
            chain = get_fallback_chain()
            primary = get_primary_model_full()
            fallback = next(
                (item["model"] for item in chain if item["model"] != primary),
                None,
            )
        else:
            fallback = fallback_value
        parent = data.get("parent")
        skills = data.get("skills", [])
        capabilities = data.get("capabilities", [])
        timeout_str = data.get("timeout", "600s")
        rate_limit = data.get("rate_limit", {})

        # Parse timeout: "600s" → 600
        timeout_seconds = 600
        if isinstance(timeout_str, str) and timeout_str.endswith("s"):
            try:
                timeout_seconds = int(timeout_str[:-1])
            except ValueError:
                pass
        elif isinstance(timeout_str, (int, float)):
            timeout_seconds = int(timeout_str)

        agent_type = "sub_agent" if parent else "agent"
        delegate_focus = data.get("delegate_focus", [])

        # Parse mind_files (per-agent aria_mind file selection)
        mind_files = data.get("mind_files", [])
        if not isinstance(mind_files, list):
            mind_files = []

        agents.append({
            "agent_id": agent_id,
            "display_name": str(data.get("display_name") or agent_id.title()),
            "agent_type": agent_type,
            "parent_agent_id": parent,
            "model": model,
            "fallback_model": fallback,
            "focus_type": focus if focus else None,
            "skills": skills if isinstance(skills, list) else [],
            "capabilities": capabilities if isinstance(capabilities, list) else [],
            "timeout_seconds": timeout_seconds,
            "max_tokens": data.get("max_tokens") or 4096,
            "rate_limit": rate_limit if isinstance(rate_limit, dict) else {},
            "mind_files": mind_files,
            "isolated": data.get("isolated") is True,
            # What it is asked for, in words: read by who_can.py and by the line about the team (aria_engine/team.py)
            "good_for": " ".join(str(data.get("good_for") or "").split()),
            # The focuses whose tasks are delegated to this agent; none: never a delegate (S-255)
            "delegate_focus": [str(f).lower() for f in delegate_focus] if isinstance(delegate_focus, list) else [],
        })

    return agents


_declared: tuple[Path, float, dict[str, dict[str, Any]]] | None = None
# What she added to her team herself (src/api/team_members.py), read from the table by load_added().
_added_agents: dict[str, dict[str, Any]] = {}
_added_focus: dict[str, list[str]] = {}
MIND_FILES = ["IDENTITY.md", "SOUL.md", "TOOLS.md"]  # what an agent reads that was added in the app


def declared_agents() -> dict[str, dict[str, Any]]:
    """The agents as AGENTS.md declares them, by id: the file is read again when it changed.
    What only the file states (isolation, who is a delegate and for which focuses) is served
    from here, so a row edited through the API or the UI cannot hold another answer (S-255)."""
    global _declared
    md_path = _find_agents_md()
    if not md_path:
        return {}
    changed = md_path.stat().st_mtime
    if _declared is None or _declared[:2] != (md_path, changed):
        agents = _parse_agents_md(md_path.read_text(encoding="utf-8"))
        _declared = (md_path, changed, {a["agent_id"]: a for a in agents})
    if not _added_agents and not _added_focus:
        return _declared[2]
    team = {**_added_agents, **_declared[2]}  # the file wins: an added agent never replaces a declared one
    for agent_id, focuses in _added_focus.items():
        if (agent := team.get(agent_id)) and agent.get("delegate_focus") and not agent.get("isolated"):
            team[agent_id] = {**agent, "added_focus": focuses,
                              "delegate_focus": list(dict.fromkeys([*agent["delegate_focus"], *focuses]))}
    return team


async def load_added(db) -> None:
    """Read the personas and agents that were added, by her or by the owner in the app, at the start and after each change.
    ``added`` marks what she added herself: only that counts towards her limit and only that she may retire."""
    global _added_agents, _added_focus
    from db.models import EngineAgentState

    rows = (await db.execute(select(EngineAgentState).where(EngineAgentState.enabled.is_(True)))).scalars().all()
    agents, focuses = {}, {}
    for row in rows:
        held = row.metadata_json if isinstance(row.metadata_json, dict) else {}
        if added := held.get("added"):
            agents[row.agent_id] = {
                "agent_id": row.agent_id, "display_name": row.display_name or row.agent_id, "agent_type": "sub_agent",
                "parent_agent_id": "aria", "focus_type": row.focus_type, "skills": list(row.skills or []), "capabilities": [],
                "mind_files": held.get("mind_files", []), "isolated": False, "in_app": True, "added": bool(added.get("roundtable")),
                "good_for": added.get("good_for", ""), "delegate_focus": [row.agent_id],
            }
        if names := [one["focus"] for one in held.get("added_focus", [])]:
            focuses[row.agent_id] = names
    _added_agents, _added_focus = agents, focuses


async def sync_agents_from_markdown(
    session_factory: async_sessionmaker,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """
    Parse AGENTS.md and upsert into aria_engine.agent_state.

    Args:
        session_factory: Async session factory.
        force: If True, overwrite even ``app_managed`` rows.

    Returns stats: {inserted, updated, skipped, total, agents[]}.
    """
    from db.models import EngineAgentState

    md_path = _find_agents_md()
    if not md_path:
        return {"inserted": 0, "updated": 0, "total": 0, "error": "AGENTS.md not found"}

    text = md_path.read_text(encoding="utf-8")
    agents_data = _parse_agents_md(text)

    if not agents_data:
        return {"inserted": 0, "updated": 0, "total": 0, "error": "No agent definitions found in AGENTS.md"}

    inserted = 0
    updated = 0
    skipped = 0
    now = datetime.now(timezone.utc)
    auto_wire = os.getenv("ARIA_SKILL_AUTO_WIRE", "true").lower() in {"1", "true", "yes"}

    async with session_factory() as db:
        for agent in agents_data:
            result = await db.execute(
                select(EngineAgentState).where(
                    EngineAgentState.agent_id == agent["agent_id"]
                )
            )
            existing = result.scalar_one_or_none()

            if existing:
                # Isolation is declared in AGENTS.md only, so it is written before the
                # app_managed test: a row edited through the API or the UI keeps (or
                # regains) the flag and the exact skill list of an isolated agent.
                meta = dict(existing.metadata_json or {})
                if agent["isolated"]:
                    meta["isolated"] = True
                    existing.skills = agent["skills"]
                else:
                    meta.pop("isolated", None)
                if meta != (existing.metadata_json or {}):
                    existing.metadata_json = meta
                if existing.app_managed and not force:
                    model_repaired = False
                    if not get_model_entry(existing.model):
                        existing.model = agent["model"]
                        model_repaired = True
                    if existing.fallback_model not in (None, "", NO_STAND_IN, AT_HOME) and not get_model_entry(existing.fallback_model):
                        existing.fallback_model = agent["fallback_model"]
                        model_repaired = True
                    if model_repaired:
                        existing.updated_at = now
                        logger.warning(
                            "Agent %s referenced a model absent from the catalog; "
                            "reset only unavailable model routes to AGENTS.md defaults",
                            agent["agent_id"],
                        )
                        updated += 1
                    # Preserve API/UI edits except for routes that no longer exist.
                    skipped += 1
                    continue

                # Update only config fields, preserve runtime state
                existing.display_name = agent["display_name"]
                existing.agent_type = agent["agent_type"]
                existing.parent_agent_id = agent["parent_agent_id"]
                existing.model = agent["model"]
                existing.fallback_model = agent["fallback_model"]
                existing.focus_type = agent["focus_type"]
                if not auto_wire or agent["isolated"]:
                    existing.skills = agent["skills"]
                else:
                    # The row of aria is made by the database script, without skills: what the file declares is
                    # added to it. The wiring takes nothing of it away.
                    held = existing.skills or []
                    existing.skills = [*held, *(skill for skill in agent["skills"] if skill not in held)]
                existing.capabilities = agent["capabilities"]
                existing.timeout_seconds = agent["timeout_seconds"]
                existing.max_tokens = agent["max_tokens"]
                existing.rate_limit = agent["rate_limit"]
                # Persist mind_files in metadata_json
                meta = dict(existing.metadata_json or {})
                if agent.get("mind_files"):
                    meta["mind_files"] = agent["mind_files"]
                if agent["isolated"]:
                    meta["isolated"] = True
                else:
                    meta.pop("isolated", None)
                existing.metadata_json = meta
                existing.app_managed = False
                existing.updated_at = now
                updated += 1
            else:
                row = EngineAgentState(
                    agent_id=agent["agent_id"],
                    display_name=agent["display_name"],
                    agent_type=agent["agent_type"],
                    parent_agent_id=agent["parent_agent_id"],
                    model=agent["model"],
                    fallback_model=agent["fallback_model"],
                    focus_type=agent["focus_type"],
                    skills=agent["skills"],
                    capabilities=agent["capabilities"],
                    enabled=True,
                    timeout_seconds=agent["timeout_seconds"],
                    max_tokens=agent["max_tokens"],
                    rate_limit=agent["rate_limit"],
                    metadata_json={
                        **({"mind_files": agent["mind_files"]} if agent.get("mind_files") else {}),
                        **({"isolated": True} if agent["isolated"] else {}),
                    },
                )
                db.add(row)
                inserted += 1

        await db.commit()

        # Count total
        total_result = await db.execute(select(func.count()).select_from(EngineAgentState))
        total = total_result.scalar() or 0

    logger.info("Agent sync complete: %d inserted, %d updated, %d skipped, %d total", inserted, updated, skipped, total)
    return {
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "total": total,
        "agents": [a["agent_id"] for a in agents_data],
    }
