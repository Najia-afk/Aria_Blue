"""
Tool Registry — Translates aria_skills into LiteLLM tool definitions.

Bridges the gap between:
- aria_skills with their skill.json manifests and Python methods
- LiteLLM's OpenAI-compatible function calling format

Handles:
- Auto-discovery from skill.json manifests
- Function signature → JSON Schema conversion
- Direct Python execution (no subprocess)
- Result formatting for LLM consumption
- Timeout enforcement and error handling
"""
import asyncio
import difflib
import inspect
import json
import logging
import os
import time
from datetime import datetime, timezone
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from aria_engine import guard_events
from aria_engine.exceptions import ToolError
from aria_engine.limits import LIMITS

logger = logging.getLogger("aria.engine.tools")


@dataclass
class ToolDefinition:
    """A tool that can be called by the LLM."""
    name: str
    description: str
    parameters: dict[str, Any]
    skill_name: str
    function_name: str
    _handler: Callable | None = field(default=None, repr=False)


@dataclass
class ToolResult:
    """Result of a tool execution."""
    tool_call_id: str
    name: str
    content: str
    success: bool = True
    duration_ms: int = 0
    error_type: str | None = None
    result_count: int | None = None  # rows a search or read tool answered (S-160)


def _rows_answered(result: Any) -> int | None:
    """Rows in a tool's answer, for telemetry; None when the answer is not a list of rows."""
    from aria_skills.base import result_count

    return result_count(getattr(result, "data", result))


def _encode_tool_payload(payload: Any) -> str:
    """JSON-encode a tool result; a value JSON cannot represent becomes its string form."""
    try:
        return json.dumps(payload, default=str)
    except (TypeError, ValueError):
        # Unsupported dict keys or a circular reference: default= is not consulted.
        if not isinstance(payload, dict):
            return json.dumps(str(payload))
        safe: dict[str, Any] = {}
        for key, value in payload.items():
            try:
                json.dumps(value, default=str)
            except (TypeError, ValueError):
                value = str(value)
            safe[str(key)] = value
        return json.dumps(safe, default=str)


def metadata_marks_isolated(metadata: Any) -> bool:
    """The reading rule for ``isolated`` in ``aria_engine.agent_state.metadata``.

    ``src/api/agents_sync.py`` copies ``isolated: true`` from ``aria_mind/AGENTS.md``
    into that column; nothing else decides whether an agent is isolated.
    """
    return isinstance(metadata, dict) and bool(metadata.get("isolated"))


# Said by every route that keeps what the agent sync alone writes.
DECLARED_ISOLATED = (
    "an isolated agent is declared in aria_mind/AGENTS.md (isolated: true) "
    "and written by the agent sync only"
)


def isolation_refusal(
    metadata: Any, skills: Any, system_prompt: Any, changes: dict[str, Any],
) -> str | None:
    """Why a route may not write ``changes`` to an agent's row, or None when it may.

    ``metadata``, ``skills`` and ``system_prompt`` are the stored columns; ``changes`` holds the
    values asked for under the same three names. No route sets or removes the flag. The skills,
    the system prompt and the mind files of an isolated agent stay as stored: a value equal to
    the stored one is no change, any other is refused. A row that is not isolated is refused
    nothing but the flag.
    """
    isolated = metadata_marks_isolated(metadata)
    asked = changes.get("metadata") or {}
    every_agent = ToolRegistry.ALLOWED_L0_SKILLS  # held whether the row lists them or not
    if "isolated" in asked and metadata_marks_isolated(asked) != isolated:
        what = "'isolated' is"
    elif not isolated:
        return None
    elif "skills" in changes and (
        set(changes["skills"] or []) | every_agent != set(skills or []) | every_agent
    ):
        what = "The skills of an isolated agent are"
    elif "system_prompt" in changes and (changes["system_prompt"] or "") != (system_prompt or ""):
        what = "The system prompt of an isolated agent is"
    elif "mind_files" in asked and asked["mind_files"] != metadata.get("mind_files"):
        what = "The mind files of an isolated agent are"
    else:
        return None
    return f"{what} not changed here: {DECLARED_ISOLATED}. Nothing was saved."


async def specialists_with(db: Any, skill: str) -> list[str]:
    """The agents a task can be handed to that hold ``skill``; an isolated agent is never one."""
    from agents_sync import declared_agents
    from db.models import EngineAgentState
    from sqlalchemy import select

    targets = [agent_id for agent_id, declared in declared_agents().items()
               if declared.get("delegate_focus") and not declared.get("isolated")]
    rows = await db.execute(
        select(EngineAgentState.agent_id, EngineAgentState.skills)
        .where(EngineAgentState.agent_id.in_(targets), EngineAgentState.enabled.is_(True)))
    return sorted(agent_id for agent_id, skills in rows.all() if skill in (skills or []))


async def capability_refusal(db_factory: Any, agent_id: str, skill: str) -> str:
    """Why a tool was refused, and which specialist has it: a refusal without that ends the work there."""
    refusal = f"Capability denied: agent '{agent_id}' does not have access to skill '{skill}'"
    try:
        async with db_factory() as db:
            holders = await specialists_with(db, skill)
    except Exception as exc:
        logger.warning("Specialists with skill %s not read: %s", skill, exc)
        return refusal
    if not holders:
        return f"{refusal}. No specialist you can hand a task to has it."
    return (f"{refusal}. It belongs to: {', '.join(holders)}. The orchestrator hands such a task to one of them with "
            f"agent_manager__start_background_delegation (goes on without waiting) or "
            f"agent_manager__spawn_focused_agent (waits for the answer).")


async def is_agent_isolated(db: Any, agent_id: str | None) -> bool:
    """Whether ``agent_id`` is declared isolated. Isolated agents are given no memory.

    Fails closed. A lookup that fails counts as isolated: one turn without memory
    costs little, memory in the context of the agent that writes to the internet does
    not. A session without an agent counts as isolated too: the engines offer it every
    tool, the exclusive public-channel skills included. An agent id with no
    ``agent_state`` row is offered core infrastructure only, which holds no exclusive
    skill, so it is not isolated.
    """
    if not agent_id:
        return True
    try:
        from db.models import EngineAgentState
        from sqlalchemy import select

        result = await db.execute(
            select(EngineAgentState.metadata_json).where(EngineAgentState.agent_id == agent_id)
        )
        row = result.first()
    except Exception as exc:
        logger.warning("Isolation lookup failed for agent %s, treated as isolated: %s", agent_id, exc)
        return True
    return metadata_marks_isolated(row[0]) if row else False


def _max_skills_per_agent(default: int = 32) -> int:
    """The setting ARIA_MAX_SKILLS_PER_AGENT; ``default`` when it is unset or not a positive number.

    The most skills one agent is wired with (ToolRegistry.build_agent_skill_map). It bounds the
    tool schemas sent with every call and is not a provider limit. The default holds every
    candidate skill of every declared agent (the orchestrator has the most, 29), with room for
    skills added by hand in the agent table.
    """
    raw = os.getenv("ARIA_MAX_SKILLS_PER_AGENT", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    if raw:
        logger.warning("ARIA_MAX_SKILLS_PER_AGENT=%r is not a positive number; using %d", raw, default)
    return default


# The queue of the high-impact calls that the consent gate blocked: the key of the memory that holds
# it, how many entries it keeps and the status an entry is queued with. GET /digests/consent-queue
# reads it by the same names (A-5).
CONSENT_QUEUE_KEY = "pending_consent_actions"
CONSENT_QUEUE_KEPT = 50
CONSENT_QUEUED_STATUS = "pending_human_consent"


class ToolRegistry:
    """
    Discovers and manages tools from aria_skills.

    Usage:
        registry = ToolRegistry()
        registry.discover_from_skills(skill_registry)

        # Get tool definitions for LLM:
        tools = registry.get_tools_for_llm()

        # Execute a tool call:
        result = await registry.execute(tool_call_id, function_name, arguments)
    """

    def __init__(self, timeout_seconds: int = 300):
        self._tools: dict[str, ToolDefinition] = {}
        self._skill_instances: dict[str, Any] = {}
        self._manifests: dict[str, dict] = {}  # skill_name → full skill.json
        self._initialized_skills: set[str] = set()
        self._timeout = timeout_seconds
        self._consent_mode = os.getenv("ARIA_CONSENT_MODE", "enforced").strip().lower()
        # ARIA-REV-115: Idempotency cache for tool calls (prevents double-execution on retry)
        self._executed_cache: dict[str, ToolResult] = {}
        self._executed_cache_max = LIMITS.executed_cache_entries
        self._executed_cache_max_chars = LIMITS.executed_cache_chars
        self._executed_cache_chars = 0

    @staticmethod
    def _is_high_impact(function_name: str) -> tuple[bool, str]:
        """Classify tool calls that require human consent before execution."""
        fn = function_name.lower()

        # Explicitly safe categories (always allowed)
        safe_prefixes = (
            "working_memory__",
            "sandbox__",
            "pytest_runner__",
        )
        safe_exact = {
            "api_client__set_memory",
            "api_client__get_memory",
            "api_client__create_thought",
            "api_client__create_activity",
            "api_client__propose_improvement",
            "schedule__delete_job",  # the API deletes only a job she added herself (src/api/team_jobs.py)
        }
        if fn.startswith(safe_prefixes) or fn in safe_exact:
            return False, "safe"

        # External posting / outward actions
        # Social presence (moltbook, social, telegram, x) posting/reading is NOT
        # destructive — Aria is allowed to post autonomously without consent.
        # Destructive operations on those platforms (delete, wipe, purge, etc.)
        # fall through to the destructive_tokens check below so they remain gated.
        _social_destructive = ("delete", "remove", "drop", "wipe", "purge", "destroy", "reset", "cleanup")
        if fn.startswith(("social__", "moltbook__", "telegram__", "x__")):
            if not any(token in fn for token in _social_destructive):
                return False, "safe"
            # fall through → picked up by destructive_tokens check

        # Raw SQL executor is high-impact
        if fn == "database__execute":
            return True, "raw_sql_execute"

        # Destructive patterns across tools
        destructive_tokens = (
            "delete",
            "remove",
            "drop",
            "truncate",
            "wipe",
            "purge",
            "destroy",
            "reset",
            "cleanup",
        )
        if any(token in fn for token in destructive_tokens):
            return True, "destructive_operation"

        # Config/scope modifying actions
        config_tokens = (
            "set_config",
            "update_config",
            "apply_config",
            "sync_jobs",
            "create_task",
            "update_job",
            "remove_job",
        )
        if any(token in fn for token in config_tokens):
            return True, "config_or_scope_change"

        return False, "safe"

    async def _invoke_handler(self, handler: Callable, kwargs: dict[str, Any]) -> Any:
        """Invoke a skill handler with timeout support for async/sync handlers."""
        if asyncio.iscoroutinefunction(handler):
            return await asyncio.wait_for(handler(**kwargs), timeout=self._timeout)
        loop = asyncio.get_running_loop()
        return await asyncio.wait_for(
            loop.run_in_executor(None, lambda: handler(**kwargs)),
            timeout=self._timeout,
        )

    async def _queue_pending_consent_action(
        self,
        function_name: str,
        args: dict[str, Any],
        reason: str,
    ) -> None:
        """Best-effort queue for blocked actions: API memory key first, file fallback."""
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tool": function_name,
            "reason": reason,
            "arguments": args,
            "status": CONSENT_QUEUED_STATUS,
        }

        # Primary path: persistent key-value memory for UI consumption
        try:
            get_tool = self._tools.get("api_client__get_memory")
            set_tool = self._tools.get("api_client__set_memory")
            if get_tool and set_tool:
                if not get_tool._handler:
                    get_tool._handler = self._lazy_import_handler(get_tool)
                if not set_tool._handler:
                    set_tool._handler = self._lazy_import_handler(set_tool)

                if get_tool._handler and set_tool._handler:
                    skill_name = set_tool.skill_name
                    if skill_name not in self._initialized_skills:
                        instance = self._skill_instances.get(skill_name)
                        if instance is not None and hasattr(instance, "initialize"):
                            try:
                                await instance.initialize()
                            except Exception:
                                pass
                        self._initialized_skills.add(skill_name)

                    existing_items: list[Any] = []
                    get_result = await self._invoke_handler(
                        get_tool._handler,
                        {"key": CONSENT_QUEUE_KEY},
                    )

                    get_data = getattr(get_result, "data", None)
                    current_value: Any = None
                    if isinstance(get_data, dict) and "value" in get_data:
                        current_value = get_data.get("value")
                    elif isinstance(get_data, list):
                        current_value = get_data
                    elif isinstance(get_data, dict):
                        current_value = get_data
                    else:
                        current_value = get_data

                    if isinstance(current_value, list):
                        existing_items = current_value
                    elif isinstance(current_value, dict):
                        existing_items = [current_value]

                    existing_items.append(entry)
                    existing_items = existing_items[-CONSENT_QUEUE_KEPT:]

                    await self._invoke_handler(
                        set_tool._handler,
                        {
                            "key": CONSENT_QUEUE_KEY,
                            "value": existing_items,
                            "category": "governance",
                        },
                    )
                    return
        except Exception:
            pass

        # Fallback path: local artifact log (non-blocking)
        try:
            consent_dir = Path("aria_memories/memory")
            consent_dir.mkdir(parents=True, exist_ok=True)
            consent_file = consent_dir / f"{CONSENT_QUEUE_KEY}.jsonl"
            with consent_file.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _replaced_by(self, function_name: str) -> dict[str, Any]:
        """Z-39: a name that is no tool any more answers with the tools a manifest names for it (``replaces``)."""
        for skill_name, manifest in self._manifests.items():
            named = (manifest.get("replaces") or {}).get(function_name)
            if named:
                tools = [self._qualified_name(skill_name, tool) for tool in named]
                return {"replaced_by": tools, "instruction": (
                    f"{function_name} was retired. Call {' or '.join(tools)} instead, with the arguments "
                    "of the supplied tool definitions."
                )}
        return {}

    @staticmethod
    def _qualified_name(skill_name: str, function_name: str) -> str:
        prefix = f"{skill_name}__"
        return function_name if function_name.startswith(prefix) else prefix + function_name

    def discover_from_skills(self, skill_registry) -> int:
        """
        Auto-discover tools from the skill registry.

        Reads skill.json manifests and public methods to build tool definitions.
        Returns count of registered tools.
        """
        count = 0
        skills_dir = Path(__file__).parent.parent / "aria_skills"

        for skill_dir in skills_dir.iterdir():
            if not skill_dir.is_dir() or skill_dir.name.startswith("_"):
                continue

            manifest_path = skill_dir / "skill.json"
            if not manifest_path.exists():
                continue

            try:
                manifest = json.loads(manifest_path.read_text())
                skill_name = manifest.get("name", skill_dir.name)

                # Get the skill instance from registry
                skill = skill_registry.get(skill_dir.name)
                if not skill:
                    continue

                self._skill_instances[skill_dir.name] = skill

                # Register each tool from manifest
                tools = manifest.get("tools", [])
                for tool_def in tools:
                    tool_name = self._qualified_name(skill_dir.name, tool_def["name"])
                    self._tools[tool_name] = ToolDefinition(
                        name=tool_name,
                        description=tool_def.get("description", ""),
                        parameters=tool_def.get("parameters") or tool_def.get("input_schema", {"type": "object", "properties": {}}),
                        skill_name=skill_dir.name,
                        function_name=tool_def["name"],
                        _handler=getattr(skill, tool_def["name"], None),
                    )
                    count += 1

            except Exception as e:
                logger.warning("Failed to discover tools from %s: %s", skill_dir.name, e)

        logger.info("Discovered %d tools from %d skills", count, len(self._skill_instances))
        return count

    def discover_from_manifests(self, skills_base: str | Path | None = None) -> int:
        """
        Auto-discover tools from skill.json manifests only (no live instances needed).

        Reads each aria_skills/*/skill.json to register tool definitions for
        LLM function calling. Handlers are bound lazily on first execution via
        _lazy_import_handler().

        After registration, validates each handler is importable and removes
        orphan tools (manifest exists but no Python handler).

        Args:
            skills_base: Optional path to aria_skills directory. Defaults to
                ``/aria_skills`` (Docker mount) or sibling ``aria_skills/``.

        Returns:
            Number of verified tools registered.
        """
        if skills_base:
            skills_dir = Path(skills_base)
        else:
            # Try Docker mount path first, then relative to this file
            docker_path = Path("/aria_skills")
            local_path = Path(__file__).parent.parent / "aria_skills"
            skills_dir = docker_path if docker_path.is_dir() else local_path

        if not skills_dir.is_dir():
            logger.warning("Skills directory not found: %s", skills_dir)
            return 0

        count = 0
        skill_stats: dict[str, dict] = {}
        for skill_dir in sorted(skills_dir.iterdir()):
            if not skill_dir.is_dir() or skill_dir.name.startswith("_"):
                continue

            manifest_path = skill_dir / "skill.json"
            if not manifest_path.exists():
                continue

            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                self._manifests[skill_dir.name] = manifest
                tools = manifest.get("tools", [])
                registered = 0
                for tool_def in tools:
                    tool_name = self._qualified_name(skill_dir.name, tool_def["name"])
                    if tool_name in self._tools:
                        continue  # Already registered by discover_from_skills

                    self._tools[tool_name] = ToolDefinition(
                        name=tool_name,
                        description=tool_def.get("description", ""),
                        parameters=tool_def.get("parameters") or tool_def.get("input_schema", {
                            "type": "object", "properties": {},
                        }),
                        skill_name=skill_dir.name,
                        function_name=tool_def["name"],
                        _handler=None,  # Lazy — bound on first call
                    )
                    registered += 1
                    count += 1

                skill_stats[skill_dir.name] = {"manifest_tools": len(tools), "registered": registered}

            except Exception as e:
                logger.warning("Failed to read manifest from %s: %s", skill_dir.name, e)

        logger.info("Discovered %d tool definitions from %d skill manifests", count, len(skill_stats))

        # ── Handler Validation ────────────────────────────────────────────
        # Try to import each skill and bind handlers eagerly.
        # Skills that fail to import stay registered with lazy handlers.
        # Only truly un-importable skills (no __init__.py) are removed.
        verified = 0
        lazy = 0
        removed = 0
        verified_skills: list[str] = []
        removed_skills: list[str] = []

        for skill_name, stats in skill_stats.items():
            try:
                import importlib
                mod = importlib.import_module(f"aria_skills.{skill_name}")

                # Find the primary skill class (inherits BaseSkill or has execute methods)
                skill_cls = None
                for attr_name in dir(mod):
                    cls = getattr(mod, attr_name)
                    if not isinstance(cls, type) or cls.__module__ != mod.__name__:
                        continue
                    # Prefer classes that inherit BaseSkill
                    if any(base.__name__ == "BaseSkill" for base in cls.__mro__):
                        skill_cls = cls
                        break
                    # Fallback: any class defined in this module
                    if skill_cls is None:
                        skill_cls = cls

                if skill_cls is None:
                    # Namespace package or empty module — no usable class, remove tools
                    skill_tools = [name for name, t in self._tools.items() if t.skill_name == skill_name]
                    for tool_name in skill_tools:
                        del self._tools[tool_name]
                    removed += len(skill_tools)
                    removed_skills.append(f"{skill_name}({len(skill_tools)})")
                    continue

                # Try instantiation with SkillConfig (most skills need it)
                instance = None
                try:
                    from aria_skills.base import SkillConfig
                    instance = skill_cls(SkillConfig(name=skill_name))
                except TypeError:
                    try:
                        instance = skill_cls()
                    except Exception as e:
                        logger.debug("Cannot instantiate skill %s: %s", skill_name, e)

                if instance is None:
                    # Can't instantiate — keep tools as lazy (will try again at call time)
                    lazy += stats["registered"]
                    continue

                self._skill_instances[skill_name] = instance

                # Bind handlers for all tools from this skill
                skill_tools = [t for t in self._tools.values() if t.skill_name == skill_name]
                bound = 0
                for tool in skill_tools:
                    handler = getattr(instance, tool.function_name, None)
                    if handler is not None:
                        tool._handler = handler
                        bound += 1
                    else:
                        lazy += 1  # Method name mismatch — stays lazy

                if bound > 0:
                    verified += bound
                    verified_skills.append(f"{skill_name}({bound})")

            except ImportError:
                # No __init__.py — genuine orphan, remove tools
                skill_tools = [name for name, t in self._tools.items() if t.skill_name == skill_name]
                for tool_name in skill_tools:
                    del self._tools[tool_name]
                removed += len(skill_tools)
                removed_skills.append(f"{skill_name}({len(skill_tools)})")
            except Exception as e:
                # Other error (syntax, dependency) — keep as lazy
                lazy += stats["registered"]
                logger.debug("Skill %s init failed (kept lazy): %s", skill_name, e)

        logger.info(
            "Tool validation: %d verified, %d lazy, %d removed. "
            "Verified: [%s]. Removed: [%s]",
            verified, lazy, removed,
            ", ".join(verified_skills[:15]),
            ", ".join(removed_skills) if removed_skills else "none",
        )
        return len(self._tools)

    def _lazy_import_handler(self, tool: ToolDefinition) -> Callable | None:
        """Attempt to import and bind a skill handler on first call."""
        if tool.skill_name in self._skill_instances:
            handler = getattr(self._skill_instances[tool.skill_name], tool.function_name, None)
            tool._handler = handler
            return handler

        # Try dynamic import: aria_skills.<skill>
        try:
            import importlib
            mod = importlib.import_module(f"aria_skills.{tool.skill_name}")

            # Find the primary skill class
            skill_cls = None
            for attr_name in dir(mod):
                cls = getattr(mod, attr_name)
                if not isinstance(cls, type) or cls.__module__ != mod.__name__:
                    continue
                if any(base.__name__ == "BaseSkill" for base in cls.__mro__):
                    skill_cls = cls
                    break
                if skill_cls is None:
                    skill_cls = cls

            if skill_cls is None:
                return None

            # Try instantiation with SkillConfig, then without
            instance = None
            try:
                from aria_skills.base import SkillConfig
                instance = skill_cls(SkillConfig(name=tool.skill_name))
            except (TypeError, ImportError):
                try:
                    instance = skill_cls()
                except Exception as e:
                    logger.debug("Cannot instantiate skill %s: %s", tool.skill_name, e)

            if instance is None:
                return None

            self._skill_instances[tool.skill_name] = instance
            handler = getattr(instance, tool.function_name, None)
            tool._handler = handler
            return handler
        except Exception as e:
            logger.debug("Lazy import failed for %s: %s", tool.skill_name, e)

        return None

    def register_tool(
        self,
        name: str,
        description: str,
        parameters: dict[str, Any],
        handler: Callable,
        skill_name: str = "custom",
    ):
        """Manually register a tool."""
        self._tools[name] = ToolDefinition(
            name=name,
            description=description,
            parameters=parameters,
            skill_name=skill_name,
            function_name=name,
            _handler=handler,
        )

    def get_tools_for_llm(self, filter_skills: list[str] | None = None) -> list[dict[str, Any]]:
        """
        Get tool definitions in OpenAI function calling format.

        Returns list of tool dicts compatible with litellm's tools parameter.
        """
        tools = []
        for name, tool in self._tools.items():
            if filter_skills and tool.skill_name not in filter_skills:
                continue

            tools.append({
                "type": "function",
                "function": {
                    "name": name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            })

        return tools

    # ── Agent Skill Auto-Wiring ──────────────────────────────────────────

    # Focus types that map to affinity tags in skill.json manifests.
    FOCUS_TYPE_TO_AFFINITIES: dict[str, list[str]] = {
        "orchestrator":   ["orchestrator"],
        "devsecops":      ["devsecops"],
        "data":           ["data", "trader", "research"],
        "social":         ["social", "creative", "journalist"],
        "memory":         ["memory", "cognitive"],
        "rpg_master":     ["rpg_master"],
        "conversational": [],
    }

    # Only these skills may declare layer 0 (global injection).
    ALLOWED_L0_SKILLS: frozenset[str] = frozenset(["input_guard"])

    # Hard cap to prevent token explosion: a setting, see _max_skills_per_agent.
    MAX_SKILLS_PER_AGENT: int = _max_skills_per_agent()

    def build_agent_skill_map(
        self,
        agents: list[dict[str, Any]],
    ) -> dict[str, list[str]]:
        """
        Compute agent → skills mapping using manifest metadata.

        Rules:
        1. Layer 0 skills → ALL agents (if in ALLOWED_L0_SKILLS allowlist)
        2. Layer 1-2 skills → ALL agents (core infrastructure)
        3. Layer 3-4 skills → agents whose focus_type matches any focus_affinity
        4. Manual skills from the current DB list are preserved (union)
        5. exclude_skills removes specific skills (opt-out)
        6. Dependencies are auto-included (transitive, cycle-safe)
        7. An agent flagged ``isolated`` gets exactly its declared skills plus
           the L0 allowlist: no core infrastructure, no affinity, no dependencies.
        8. A skill whose manifest says ``"exclusive": true`` (public channels) is
           held by isolated agents only, whatever the other rules computed.
        9. At most MAX_SKILLS_PER_AGENT skills: the ones that sort last by
           ``_trim_rank`` fall off, the same ones at every start.

        Args:
            agents: list of dicts with keys: agent_id, focus_type, skills, exclude_skills

        Returns:
            {agent_id: sorted_skill_list}
        """
        result: dict[str, list[str]] = {}

        for agent in agents:
            agent_id = agent["agent_id"]
            if agent.get("isolated"):
                result[agent_id] = sorted(
                    set(agent.get("skills") or []) | set(self.ALLOWED_L0_SKILLS)
                )
                continue
            focus_type = agent.get("focus_type") or ""
            agent_affinities = self.FOCUS_TYPE_TO_AFFINITIES.get(focus_type, [])
            computed: set[str] = set(agent.get("skills") or [])

            for skill_name, manifest in self._manifests.items():
                layer = manifest.get("layer", 3)
                if not isinstance(layer, int) or not (0 <= layer <= 4):
                    layer = 4
                affinity = manifest.get("focus_affinity", [])
                if not isinstance(affinity, list):
                    affinity = []

                if layer == 0:
                    if skill_name not in self.ALLOWED_L0_SKILLS:
                        logger.warning(
                            "Blocked skill '%s' claiming layer 0 — not in allowlist",
                            skill_name,
                        )
                        continue
                    computed.add(skill_name)
                elif layer <= 2:
                    # Core infrastructure — available to all agents
                    computed.add(skill_name)
                else:
                    # Domain (L3-L4) — affinity match required
                    if any(a in agent_affinities for a in affinity):
                        computed.add(skill_name)

            # Resolve transitive dependencies (cycle-safe)
            computed |= self._resolve_deps(computed)

            # Apply exclusions
            for ex in agent.get("exclude_skills") or []:
                computed.discard(ex)
            computed -= {
                name for name, manifest in self._manifests.items() if manifest.get("exclusive") is True
            }

            # Cap skill count (keep L0 + L1-L2 first, then by layer)
            if len(computed) > self.MAX_SKILLS_PER_AGENT:
                prioritized = sorted(computed, key=self._trim_rank)
                logger.warning(
                    "Agent %s has %d skills (cap=%d) — trimming: %s",
                    agent_id, len(computed), self.MAX_SKILLS_PER_AGENT,
                    ", ".join(sorted(prioritized[self.MAX_SKILLS_PER_AGENT:])),
                )
                computed = set(prioritized[: self.MAX_SKILLS_PER_AGENT])

            result[agent_id] = sorted(computed)

        return result

    def _trim_rank(self, skill_name: str) -> tuple[int, int, str]:
        """Sort key of the cap: the skills that sort last fall off.

        The layer first, as before: core before domain before orchestration. Within a layer
        the skill with fewer tools first, because the cap bounds what is sent with every call.
        Then the name, which makes the key total: the same skills fall off at every start,
        whatever order the set is walked in.
        """
        layer = self._manifests.get(skill_name, {}).get("layer", 3)
        if not isinstance(layer, int) or not (0 <= layer <= 4):
            layer = 4
        tool_count = sum(tool.skill_name == skill_name for tool in self._tools.values())
        return layer, tool_count, str(skill_name)

    def _resolve_deps(self, skills: set[str], _max_depth: int = 3) -> set[str]:
        """Resolve transitive dependencies for a skill set (cycle-safe)."""
        added: set[str] = set()
        visited: set[str] = set()

        def _walk(name: str, depth: int) -> None:
            if depth > _max_depth or name in visited:
                return
            visited.add(name)
            for dep in self._manifests.get(name, {}).get("dependencies", []):
                if dep not in skills and dep not in added:
                    added.add(dep)
                _walk(dep, depth + 1)

        for skill in list(skills):
            _walk(skill, 0)
        return added

    def _core_infra_skills(self) -> list[str]:
        """Return L0 + L1 + L2 skills (core infrastructure fallback)."""
        core = set(self.ALLOWED_L0_SKILLS)
        for skill_name, manifest in self._manifests.items():
            layer = manifest.get("layer", 3)
            if isinstance(layer, int) and layer <= 2:
                core.add(skill_name)
        return sorted(core)

    async def get_allowed_skills(self, db: Any, agent_id: str) -> list[str] | None:
        """
        Read the per-agent skill filter from the DB.

        Shared by ChatEngine and StreamingEngine to avoid DRY violations.
        Returns the allowed skills list, or None if no filtering.
        Falls closed: if skills column is NULL/empty, returns core infra (L0-L2).
        """
        from sqlalchemy import select

        try:
            from db.models import EngineAgentState
        except ImportError:
            return None

        result = await db.execute(
            select(EngineAgentState.skills).where(
                EngineAgentState.agent_id == agent_id
            )
        )
        row = result.first()
        if row and row[0]:
            try:
                skills_list = (
                    json.loads(row[0]) if isinstance(row[0], str) else row[0]
                )
                if isinstance(skills_list, list) and skills_list:
                    # Ensure L0 global skills are always present
                    for l0 in self.ALLOWED_L0_SKILLS:
                        if l0 not in skills_list:
                            skills_list.append(l0)
                    return skills_list
            except (json.JSONDecodeError, TypeError, KeyError):
                logger.error(
                    "Failed to parse skills for agent %s — falling back to core infra",
                    agent_id,
                    exc_info=True,
                )

        # Fail-closed: NULL or empty skills → core infrastructure (L0+L1+L2)
        logger.warning(
            "Agent %s has no skills in DB — returning core infra (L0-L2)",
            agent_id,
        )
        return self._core_infra_skills()

    def _executed_key(self, tool_call_id: str, scope_id: str | None) -> str:
        scope = str(scope_id or "").strip()
        return f"{scope}:{tool_call_id}" if scope else tool_call_id

    def _remember_executed(self, tool_call_id: str, tool_result: ToolResult, scope_id: str | None = None) -> None:
        """Keep a result for a replay of its id; the oldest leave when the count or the size is over (S-245).

        The newest always stays, whatever its size.
        """
        key = self._executed_key(tool_call_id, scope_id)
        previous = self._executed_cache.pop(key, None)
        if previous is not None:
            self._executed_cache_chars -= len(previous.content or "")
        self._executed_cache[key] = tool_result
        self._executed_cache_chars += len(tool_result.content or "")
        while len(self._executed_cache) > 1 and (
            len(self._executed_cache) > self._executed_cache_max
            or self._executed_cache_chars > self._executed_cache_max_chars
        ):
            oldest = self._executed_cache.pop(next(iter(self._executed_cache)))
            self._executed_cache_chars -= len(oldest.content or "")

    async def execute(
        self,
        tool_call_id: str,
        function_name: str,
        arguments: str | dict[str, Any],
        scope_id: str | None = None,
        *,
        timeout_seconds: float | None = None,
    ) -> ToolResult:
        """
        Execute a tool call from the LLM.

        Args:
            tool_call_id: ID from the LLM's tool call
            function_name: Function name (format: skill__method)
            arguments: JSON string or dict of arguments

        Returns:
            ToolResult with stringified content
        """
        # ARIA-REV-115: Idempotency — return cached result for duplicate tool_call_id
        key = self._executed_key(tool_call_id, scope_id)
        if tool_call_id and key in self._executed_cache:
            logger.debug("Idempotent replay for tool_call_id=%s", tool_call_id)
            return self._executed_cache[key]

        start = time.monotonic()

        tool = self._tools.get(function_name)
        if tool is None and "__" in function_name:
            skill_name, remainder = function_name.split("__", 1)
            prefix = f"{skill_name}__"
            while remainder.startswith(prefix):
                remainder = remainder[len(prefix):]
            canonical_name = prefix + remainder
            tool = self._tools.get(canonical_name)
            if tool is not None:
                function_name = canonical_name
        if not tool:
            return ToolResult(
                tool_call_id=tool_call_id,
                name=function_name,
                content=json.dumps({
                    "error": f"Unknown tool: {function_name}",
                    "available_matches": difflib.get_close_matches(function_name, self._tools, n=3),
                    "instruction": "Use only the exact tool names and arguments in the supplied tool definitions.",
                    **self._replaced_by(function_name),
                }),
                success=False,
                error_type="UnknownToolError",
            )

        if not tool._handler:
            # Try lazy import before giving up
            tool._handler = self._lazy_import_handler(tool)
            if not tool._handler:
                return ToolResult(
                    tool_call_id=tool_call_id,
                    name=function_name,
                    content=json.dumps({"error": f"No handler for tool: {function_name}"}),
                    success=False,
                    error_type="HandlerNotFoundError",
                )

        # Lazy-initialize skill instance on first use
        skill_name = tool.skill_name
        if skill_name not in self._initialized_skills:
            instance = self._skill_instances.get(skill_name)
            if instance is not None and hasattr(instance, "initialize"):
                try:
                    ok = await instance.initialize()
                    if ok:
                        logger.info("Lazy-initialized skill: %s", skill_name)
                    else:
                        logger.warning("Skill %s initialize() returned False", skill_name)
                except Exception as init_err:
                    logger.warning("Skill %s initialize() failed: %s", skill_name, init_err)
            self._initialized_skills.add(skill_name)

        # Parse arguments
        if isinstance(arguments, str):
            try:
                args = json.loads(arguments)
            except json.JSONDecodeError:
                args = {"input": arguments}
        else:
            args = arguments

        if not isinstance(args, dict):
            args = {"input": str(args)}

        # Parameter name mapping for common LLM variations.
        # Some models use generic "input" field instead of specific parameter names.
        if "input" in args and "content" not in args and function_name == "api_client__write_artifact":
            args["content"] = args.pop("input")
            logger.debug("Mapped 'input' -> 'content' for %s", function_name)

        # Consent checkpoint (small central guardrail)
        if self._consent_mode == "enforced":
            requires_consent, reason = self._is_high_impact(function_name)
            # Consent cannot come from tool arguments: the model writes those.
            if requires_consent:
                await self._queue_pending_consent_action(function_name, args, reason)
                elapsed_ms = int((time.monotonic() - start) * 1000)
                guard_events.record("consent_gate", function_name,
                                    f"Tool {function_name} was held for the operator: {reason}.",
                                    source="tool_registry")
                return ToolResult(
                    tool_call_id=tool_call_id,
                    name=function_name,
                    content=json.dumps({
                        "error": "human_consent_required",
                        "reason": reason,
                        "message": (
                            "High-impact action blocked: only the human operator can perform it, "
                            "and no argument or memory entry grants consent. It has been queued for "
                            "the operator; do not retry it. Allowed alternatives: write proposal, "
                            "run sandbox tests, write memory, or produce a draft plan."
                        ),
                    }),
                    success=False,
                    duration_ms=elapsed_ms,
                    error_type="ConsentRequired",
                )

        timeout = self._timeout if timeout_seconds is None else timeout_seconds
        try:
            inspect.signature(tool._handler).bind(**args)
            # Execute with timeout
            # 16-R: the requests the handler makes say which skill and tool they are for.
            from aria_skills.request_origin import running_tool

            with running_tool(skill_name, function_name):
                if asyncio.iscoroutinefunction(tool._handler):
                    result = await asyncio.wait_for(
                        tool._handler(**args),
                        timeout=timeout,
                    )
                else:
                    loop = asyncio.get_running_loop()
                    result = await asyncio.wait_for(
                        loop.run_in_executor(None, lambda: tool._handler(**args)),
                        timeout=timeout,
                    )

            elapsed_ms = int((time.monotonic() - start) * 1000)

            # Format result
            if hasattr(result, "to_dict"):
                content = _encode_tool_payload(result.to_dict())
            elif hasattr(result, "data"):
                # Preserve error message from SkillResult.fail()
                payload: dict[str, Any] = {
                    "success": getattr(result, "success", True),
                    "data": result.data,
                }
                error_msg = getattr(result, "error", None)
                if error_msg:
                    payload["error"] = str(error_msg)
                content = _encode_tool_payload(payload)
            elif isinstance(result, (dict, list)):
                content = _encode_tool_payload(result)
            else:
                content = str(result)

            # Propagate skill-level success/failure
            skill_success = getattr(result, "success", True) if hasattr(result, "success") else True

            tool_result = ToolResult(
                tool_call_id=tool_call_id,
                name=function_name,
                content=content,
                success=bool(skill_success),
                duration_ms=elapsed_ms,
                error_type=None if skill_success else "SkillExecutionError",
                result_count=_rows_answered(result) if skill_success else None,
            )

            # ARIA-REV-115: Cache successful results for idempotency
            if tool_call_id and tool_result.success:
                self._remember_executed(tool_call_id, tool_result, scope_id)

            return tool_result

        except asyncio.TimeoutError:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            return ToolResult(
                tool_call_id=tool_call_id,
                name=function_name,
                content=json.dumps({"error": f"Tool timed out after {timeout}s"}),
                success=False,
                duration_ms=elapsed_ms,
                error_type="TimeoutError",
            )
        except Exception as e:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            logger.error("Tool execution failed: %s — %s", function_name, e)
            return ToolResult(
                tool_call_id=tool_call_id,
                name=function_name,
                content=json.dumps({"error": str(e)}),
                success=False,
                duration_ms=elapsed_ms,
                error_type=type(e).__name__,
            )

    async def close(self) -> None:
        """At the end of the process: a skill in use that holds something open (``cleanup``) lets go of it."""
        for skill_name in sorted(self._initialized_skills):
            cleanup = getattr(self._skill_instances.get(skill_name), "cleanup", None)
            if cleanup is None:
                continue
            try:
                await asyncio.wait_for(cleanup(), timeout=5)
            except Exception as exc:
                logger.warning("Skill %s not closed cleanly: %s", skill_name, type(exc).__name__)

    def list_tools(self) -> list[dict[str, str]]:
        """List all registered tools (for debugging)."""
        return [
            {
                "name": t.name,
                "skill": t.skill_name,
                "function": t.function_name,
                "description": t.description[:100],
            }
            for t in self._tools.values()
        ]
