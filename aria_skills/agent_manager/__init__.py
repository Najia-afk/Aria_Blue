# aria_skills/agent_manager/__init__.py
"""
Agent Manager Skill — runtime agent lifecycle management.

Provides Aria with programmatic control over agent sessions:
spawn, monitor, terminate, prune stale sessions, generate reports.
All data access through aria-api (httpx HTTP client).
"""
import logging
from datetime import datetime, timezone, timedelta
from typing import Any

from aria_skills.api_client import get_api_client
from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus
from aria_skills.latency import log_latency
from aria_skills.registry import SkillRegistry


@SkillRegistry.register
class AgentManagerSkill(BaseSkill):
    """
    Runtime agent lifecycle management via aria-api.

    Methods:
        list_agents() — list active agent sessions
        spawn_agent(agent_type, context) — create session with context protocol
        terminate_agent(session_id) — graceful shutdown
        get_agent_stats(session_id) — usage metrics for one session
        prune_stale_sessions(max_age_hours) — bulk cleanup
        get_performance_report() — aggregate metrics
    """

    def __init__(self, config: SkillConfig):
        super().__init__(config)
        self._api = None
        self._subagent_circuit_until: datetime | None = None

    _SUBAGENT_CIRCUIT_SECONDS = 120

    @property
    def name(self) -> str:
        return "agent_manager"

    async def initialize(self) -> bool:
        """Initialize via centralized API client."""
        try:
            self._api = await get_api_client()
        except Exception as e:
            self.logger.error(f"API client init failed: {e}")
            self._status = SkillStatus.UNAVAILABLE
            return False
        hc = await self._api.health_check()
        if hc != SkillStatus.AVAILABLE:
            self.logger.error("API client not available")
            self._status = SkillStatus.UNAVAILABLE
            return False
        self._status = SkillStatus.AVAILABLE
        return True

    async def health_check(self) -> SkillStatus:
        """Check aria-api health."""
        if not self._api:
            return SkillStatus.UNAVAILABLE
        try:
            result = await self._api.get("/health")
            if result.success:
                self._status = SkillStatus.AVAILABLE
            else:
                self._status = SkillStatus.ERROR
        except Exception:
            self._status = SkillStatus.ERROR
        return self._status

    # ── Helpers ───────────────────────────────────────────────────

    async def _validate_model(self, model: str) -> bool:
        """Check that *model* exists and is enabled in models.yaml via API."""
        try:
            result = await self._api.get("/models")
            if not result or not result.data:
                return False
            models = result.data if isinstance(result.data, list) else result.data.get("models", [])
            for m in models:
                mid = m.get("id") or m.get("model_id") or ""
                if mid == model and m.get("enabled", True):
                    return True
            return False
        except Exception:
            # If we can't validate, allow it through (fail-open)
            self.logger.warning(f"Could not validate model '{model}', allowing")
            return True

    def _trip_subagent_circuit(self, reason: str) -> None:
        self._subagent_circuit_until = datetime.now(timezone.utc) + timedelta(
            seconds=self._SUBAGENT_CIRCUIT_SECONDS
        )
        self.logger.warning(
            "sub-agent circuit opened for %ss: %s",
            self._SUBAGENT_CIRCUIT_SECONDS,
            reason,
        )

    def _subagent_circuit_remaining_seconds(self) -> int:
        if not self._subagent_circuit_until:
            return 0
        remaining = int((self._subagent_circuit_until - datetime.now(timezone.utc)).total_seconds())
        return max(0, remaining)

    # ── Core methods ─────────────────────────────────────────────

    @log_latency
    async def list_agents(
        self,
        status: str | None = None,
        agent_id: str | None = None,
        limit: int = 50,
    ) -> SkillResult:
        """List agent sessions, optionally filtered by status or agent_id."""
        if not self._api:
            return SkillResult.fail("Not initialized")

        params: dict[str, Any] = {"limit": limit}
        if status:
            params["status"] = status
        if agent_id:
            params["agent_id"] = agent_id

        try:
            result = await self._api.get("/sessions", params=params)
            if not result:
                raise Exception(result.error)
            data = result.data
            self._log_usage("list_agents", True, count=data.get("count", 0))
            return SkillResult.ok(data)
        except Exception as e:
            self._log_usage("list_agents", False, error=str(e))
            return SkillResult.fail(f"Failed to list agents: {e}")

    async def spawn_agent(
        self,
        agent_type: str,
        context: dict | None = None,
        model: str | None = None,
    ) -> SkillResult:
        """Spawn an agent session with optional context protocol.

        Args:
            agent_type: Agent ID (e.g. "analyst", "creator", "devops")
            context: Optional dict with context protocol fields:
                task, constraints, budget_tokens, deadline_seconds,
                parent_id, priority, tools_allowed, memory_scope
            model: Optional LLM model ID from models.yaml to use for this agent.
                If None, the system default model is used.
        """
        if not self._api:
            return SkillResult.fail("Not initialized")

        # Validate context if provided
        if context and not context.get("task"):
            return SkillResult.fail("Context must include a non-empty 'task' field")

        # Validate model if specified
        if model:
            valid = await self._validate_model(model)
            if not valid:
                return SkillResult.fail(f"Unknown or disabled model: {model}")

        body: dict[str, Any] = {
            "agent_id": agent_type,
            "session_type": "managed",
            "title": f"Agent: {agent_type}",
            "metadata": context or {},
        }
        if model:
            body["model"] = model

        try:
            result = await self._api.post("/engine/chat/sessions", data=body)
            if not result:
                raise Exception(result.error)
            data = result.data
            self._log_usage("spawn_agent", True, agent_type=agent_type)
            return SkillResult.ok(data)
        except Exception as e:
            self._log_usage("spawn_agent", False, error=str(e))
            return SkillResult.fail(f"Failed to spawn agent: {e}")

    async def terminate_agent(self, session_id: str) -> SkillResult:
        """Terminate an agent session gracefully.

        Works for both engine sessions (from spawn_focused_agent) and
        legacy data-layer sessions.  Tries the engine endpoint first,
        falls back to data-layer PATCH.

        Args:
            session_id: UUID of the session to terminate
        """
        if not self._api:
            return SkillResult.fail("Not initialized")

        try:
            # Try engine endpoint first (covers spawn_focused_agent sessions)
            result = await self._api.delete(
                f"/engine/chat/sessions/{session_id}",
            )
            if result and result.success:
                self._log_usage("terminate_agent", True, session_id=session_id)
                return SkillResult.ok({"session_id": session_id, "status": "ended"})

            # Fallback: legacy data-layer PATCH
            result = await self._api.patch(
                f"/sessions/{session_id}",
                data={"status": "terminated"},
            )
            if not result:
                raise Exception(result.error)
            self._log_usage("terminate_agent", True, session_id=session_id)
            return SkillResult.ok({"session_id": session_id, "status": "terminated"})
        except Exception as e:
            self._log_usage("terminate_agent", False, error=str(e))
            return SkillResult.fail(f"Failed to terminate agent: {e}")

    async def get_agent_stats(self, session_id: str | None = None) -> SkillResult:
        """Get session statistics, optionally for a specific session.

        Args:
            session_id: Optional specific session UUID. If None, returns aggregate stats.
        """
        if not self._api:
            return SkillResult.fail("Not initialized")

        try:
            if session_id:
                # Get specific session by listing with agent filter
                # The API doesn't have a GET /sessions/{id} endpoint,
                # so we use the stats endpoint for aggregate and filter list for specific
                result = await self._api.get("/sessions", params={"limit": 100})
                if not result:
                    raise Exception(result.error)
                sessions = result.data.get("sessions", [])
                match = [s for s in sessions if s.get("id") == session_id]
                if not match:
                    return SkillResult.fail(f"Session {session_id} not found")
                data = match[0]
            else:
                result = await self._api.get("/sessions/stats")
                if not result:
                    raise Exception(result.error)
                data = result.data

            self._log_usage("get_agent_stats", True)
            return SkillResult.ok(data)
        except Exception as e:
            self._log_usage("get_agent_stats", False, error=str(e))
            return SkillResult.fail(f"Failed to get agent stats: {e}")

    async def prune_stale_sessions(self, max_age_hours: int = 6) -> SkillResult:
        """Archive sessions older than max_age_hours into the archive tables.

        Uses the engine cleanup endpoint which archives atomically in a single
        DB transaction (copy to archive tables → delete from working tables).
        No per-session loop — safe to call with hundreds of sessions.

        Args:
            max_age_hours: Archive sessions last updated more than this many hours ago.
        """
        if not self._api:
            return SkillResult.fail("Not initialized")

        try:
            result = await self._api.post(
                "/engine/sessions/cleanup",
                params={"max_age_hours": int(max_age_hours), "dry_run": False},
            )
            if not result.success:
                raise Exception(result.error)

            data = result.data if isinstance(result.data, dict) else {}
            pruned = data.get("pruned_count", 0)
            archived = data.get("archived_count", 0)
            self._log_usage("prune_stale_sessions", True, pruned_count=pruned)
            return SkillResult.ok({
                "pruned": pruned,
                "archived": archived,
                "zombies_closed": data.get("zombies_closed", 0),
                "message_count": data.get("message_count", 0),
                "cutoff_hours": max_age_hours,
            })
        except Exception as e:
            self._log_usage("prune_stale_sessions", False, error=str(e))
            return SkillResult.fail(f"Failed to prune sessions: {e}")

    async def get_performance_report(self) -> SkillResult:
        """Generate aggregate performance report across all agents."""
        if not self._api:
            return SkillResult.fail("Not initialized")

        try:
            result = await self._api.get("/sessions/stats")
            if not result:
                raise Exception(result.error)
            stats = result.data

            report = {
                "total_sessions": stats.get("total_sessions", 0),
                "active_sessions": stats.get("active_sessions", 0),
                "total_tokens": stats.get("total_tokens", 0),
                "total_cost_usd": stats.get("total_cost", 0),
                "by_agent": stats.get("by_agent", []),
                "by_status": stats.get("by_status", []),
                "generated_at": datetime.now(timezone.utc).isoformat(),
            }

            self._log_usage("get_performance_report", True)
            return SkillResult.ok(report)
        except Exception as e:
            self._log_usage("get_performance_report", False, error=str(e))
            return SkillResult.fail(f"Failed to generate report: {e}")

    async def get_agent_health(self) -> SkillResult:
        """Check all active agents, their status, and recent performance."""
        if not self._api:
            return SkillResult.fail("Not initialized")
        try:
            # Get active sessions
            sessions_result = await self._api.get(
                "/sessions", params={"status": "active", "limit": 100}
            )
            if not sessions_result:
                raise Exception(sessions_result.error)
            sessions = sessions_result.data.get("sessions", [])

            # Get performance stats
            stats = {}
            try:
                stats_result = await self._api.get("/sessions/stats")
                if stats_result.success:
                    stats = stats_result.data
            except Exception:
                pass

            now = datetime.now(timezone.utc)
            agents = []
            for s in sessions:
                started = s.get("started_at", "")
                try:
                    started_dt = datetime.fromisoformat(started.replace("Z", "+00:00"))
                    uptime_min = int((now - started_dt).total_seconds() / 60)
                except (ValueError, TypeError):
                    uptime_min = 0
                agents.append({
                    "id": s.get("agent_id"),
                    "status": s.get("status"),
                    "model": s.get("model", "unknown"),
                    "uptime_minutes": uptime_min,
                    "last_active": s.get("last_active"),
                })

            self._log_usage("get_agent_health", True)
            return SkillResult.ok({
                "agents": agents,
                "total_active": len([a for a in agents if a["status"] == "active"]),
                "total_stale": len([a for a in agents if a["status"] == "stale"]),
                "stats": stats,
            })
        except Exception as e:
            self._log_usage("get_agent_health", False, error=str(e))
            return SkillResult.fail(f"Health check failed: {e}")

    # A delegated task runs as the declared agent that owns the focus, so it gets
    # that agent's prompt files and skills. Isolated agents are never a target.
    DELEGATE_AGENTS = ("devops", "analyst", "creator", "memory")
    ROUNDTABLE_TOPIC_MAX = 4000
    # The engine stops the delegate's tool loop at these bounds, below the caller's timeout.
    DELEGATE_BUDGET = {"max_iterations": 10, "max_seconds": 150}
    DELEGATE_RULES = (
        "You are doing ONE delegated task for the orchestrator. Budget: at most 10 tool calls "
        "and about two minutes. If a tool answers human_consent_required, or the task needs "
        "something your tools cannot do (changing source code, restarting a service, bypassing "
        "a guard), stop at once and answer 'BLOCKED: <reason>'. Do not look for another way, "
        "do not submit proposals and do not create or update goals: the orchestrator does that. "
        "Answer with what you produced: the path returned by the write call and the evidence.\n\n"
        "TASK: "
    )
    FOCUS_TO_AGENT = {
        "devsecops": "devops", "devops": "devops", "security": "devops", "code": "devops", "testing": "devops",
        "data": "analyst", "trader": "analyst", "analysis": "analyst", "analyst": "analyst",
        "creative": "creator", "social": "creator", "journalist": "creator", "research": "creator",
        "writing": "creator", "creator": "creator",
        "memory": "memory",
    }

    async def spawn_focused_agent(
        self,
        task: str,
        focus: str,
        tools: list[str] | None = None,
        model: str | None = None,
        persistent: bool = False,
        agent: str | None = None,
    ) -> SkillResult:
        """Give a task to a specialist agent and return its response.

        Args:
            task: Task description for the sub-agent
            focus: Focus area (e.g. "research", "devsecops", "creative")
            tools: Tool/skill names the task is expected to need (a hint; the
                agent's own skill list decides what it can call)
            agent: Declared agent to run the task: devops, analyst, creator or
                memory. Chosen from the focus when omitted.
            model: Optional LLM model ID from models.yaml to use.
                If None, the system default model is used.
            persistent: If False (default), the session is closed after the
                first response (ephemeral / one-shot).  If True, the session
                stays open so the caller can send follow-ups via
                send_to_agent() and close it later with terminate_agent().
        """
        if not self._api:
            return SkillResult.fail("Not initialized")

        remaining = self._subagent_circuit_remaining_seconds()
        if remaining > 0:
            return SkillResult.fail(
                "Sub-agent comms temporarily unavailable "
                f"(circuit open, retry in ~{remaining}s). "
                "Use direct tools in this session instead."
            )

        # Validate model if specified
        if model:
            valid = await self._validate_model(model)
            if not valid:
                return SkillResult.fail(f"Unknown or disabled model: {model}")

        tools = list(tools or [])
        focus = (focus or "").strip()
        target = (agent or "").strip().lower() or self.FOCUS_TO_AGENT.get(focus.lower())
        if agent and target not in self.DELEGATE_AGENTS:
            return SkillResult.fail(
                f"Cannot delegate to '{agent}'. Choose one of: {', '.join(self.DELEGATE_AGENTS)}."
            )
        agent_id = target or f"sub-{focus}"

        session_id = None
        try:
            # Derive human-readable identity from focus
            _FOCUS_BADGES: dict[str, str] = {
                "research": "\U0001f50d",
                "devsecops": "\U0001f6e1\ufe0f",
                "creative": "\U0001f3a8",
                "data": "\U0001f4ca",
                "orchestrator": "\U0001f3af",
                "social": "\U0001f310",
            }
            display_name = focus.replace("_", " ").title()
            badge = _FOCUS_BADGES.get(focus.lower(), "\u2699\ufe0f")

            # 1. Create the scoped session (engine table so messages work)
            body = {
                "agent_id": agent_id,
                "session_type": "scoped",
                "title": f"Agent: {focus} \u2014 {task[:80]}",
                "metadata": {
                    "task": task,
                    "focus": focus,
                    "display_name": display_name,
                    "badge": badge,
                    "tools_allowed": tools,
                    "constraints": [f"Use ONLY these tools: {', '.join(tools)}"] if tools else [],
                    "parent_id": "agent_manager",
                    "persistent": persistent,
                    "tool_budget": dict(self.DELEGATE_BUDGET),
                },
            }
            if model:
                body["model"] = model
            result = await self._api.post("/engine/chat/sessions", data=body)
            if result is None or not result.success:
                raise Exception(getattr(result, "error", None) or "No response from API")
            session_id = (result.data or {}).get("id")
            if not session_id:
                raise Exception("Session created but no id returned")

            self.logger.info(
                "spawn_focused_agent: session %s created (focus=%s, persistent=%s)",
                session_id, focus, persistent,
            )

            # 2. Send the task as a message and get the LLM response.
            # Engine chat /messages triggers LLM inference + tool loops, which
            # routinely takes 60-120s.  Use an extended timeout (180s) so the
            # request isn't killed by the default 30s client timeout.
            msg_result = await self._api.post(
                f"/engine/chat/sessions/{session_id}/messages",
                data={
                    "content": self.DELEGATE_RULES + task,
                    "enable_thinking": False,
                    "enable_tools": bool(tools) or bool(target),
                },
                timeout=240,
            )
            if msg_result is None or not msg_result.success:
                err = getattr(msg_result, "error", None) or "No response"
                raise Exception(f"Task send failed: {err}")

            response_data = msg_result.data or {}
            content = response_data.get("content", "")
            total_tokens = response_data.get("total_tokens", 0)
            resp_model = response_data.get("model", model or "default")
            self._subagent_circuit_until = None

            self._log_usage(
                "spawn_focused_agent", True,
                focus=focus,
                model=resp_model,
                tokens=total_tokens,
                persistent=persistent,
            )

            # 3. Ephemeral: close session.  Persistent: leave open.
            if not persistent:
                try:
                    await self._api.delete(
                        f"/engine/chat/sessions/{session_id}"
                    )
                    self.logger.debug(
                        "spawn_focused_agent: ephemeral session %s closed",
                        session_id,
                    )
                except Exception as ce:
                    self.logger.warning(
                        "spawn_focused_agent: cleanup failed for %s: %s",
                        session_id, ce,
                    )

            # 4. Return the full result so the parent can read & decide
            return SkillResult.ok({
                "session_id": session_id,
                "agent_id": agent_id,
                "focus": focus,
                "display_name": display_name,
                "badge": badge,
                "model": resp_model,
                "persistent": persistent,
                "content": content,
                "tool_calls": response_data.get("tool_calls"),
                "tool_results": response_data.get("tool_results"),
                "total_tokens": total_tokens,
                "cost_usd": response_data.get("cost_usd", 0),
            })
        except Exception as e:
            self._log_usage("spawn_focused_agent", False, error=str(e))
            self._trip_subagent_circuit(str(e))
            # Clean up engine session on failure if it was created
            if session_id:
                try:
                    await self._api.delete(
                        f"/engine/chat/sessions/{session_id}"
                    )
                except Exception:
                    pass
            return SkillResult.fail(f"Focused agent failed: {e}")

    @log_latency
    async def start_roundtable(self, topic: str, agent_ids: list[str], rounds: int = 2) -> SkillResult:
        """Run a roundtable between declared agents and return its synthesis.

        Args:
            topic: What the agents discuss
            agent_ids: 2 to 4 of devops, analyst, creator, memory
            rounds: Number of rounds, 1 to 3 (default 2)
        """
        if not self._api:
            return SkillResult.fail("Not initialized")
        ids = [str(a).strip().lower() for a in (agent_ids or []) if str(a).strip()]
        refused = [a for a in ids if a not in self.DELEGATE_AGENTS]
        if refused or not 2 <= len(set(ids)) <= 4:
            return SkillResult.fail(
                f"agent_ids must be 2 to 4 of: {', '.join(self.DELEGATE_AGENTS)}"
                + (f" (not allowed: {', '.join(refused)})" if refused else "")
            )
        rounds = max(1, min(int(rounds or 2), 3))
        if len(topic or "") > self.ROUNDTABLE_TOPIC_MAX:
            return SkillResult.fail(
                f"Topic is {len(topic)} characters; the limit is {self.ROUNDTABLE_TOPIC_MAX}. Shorten the facts."
            )
        result = await self._api.post(
            "/engine/roundtable",
            data={
                "topic": topic,
                "agent_ids": sorted(set(ids)),
                "rounds": rounds,
                "synthesizer_id": "aria",
                "agent_timeout": 120,
                "total_timeout": 540,
            },
            timeout=570,
        )
        if result is None or not result.success:
            return SkillResult.fail(f"Roundtable failed: {getattr(result, 'error', None) or 'no response'}")
        data = result.data or {}
        return SkillResult.ok({
            key: data.get(key)
            for key in ("session_id", "topic", "participants", "rounds", "turn_count", "synthesis", "total_duration_ms")
        })

    # ── Follow-up messaging ──────────────────────────────────────

    @log_latency
    async def send_to_agent(
        self,
        session_id: str,
        message: str,
        enable_tools: bool = True,
    ) -> SkillResult:
        """Send a follow-up message to a persistent sub-agent session.

        Use this after spawn_focused_agent(persistent=True) to continue
        the conversation with the same sub-agent.

        Args:
            session_id: The session UUID returned by spawn_focused_agent.
            message: The follow-up message / instruction to send.
            enable_tools: Whether the sub-agent may call tools (default True).

        Returns:
            SkillResult with the sub-agent's response content,
            tool_calls, cost, etc.
        """
        if not self._api:
            return SkillResult.fail("Not initialized")

        remaining = self._subagent_circuit_remaining_seconds()
        if remaining > 0:
            return SkillResult.fail(
                "Sub-agent comms temporarily unavailable "
                f"(circuit open, retry in ~{remaining}s). "
                "Continue directly in this session."
            )

        try:
            msg_result = await self._api.post(
                f"/engine/chat/sessions/{session_id}/messages",
                data={
                    "content": message,
                    "enable_thinking": False,
                    "enable_tools": enable_tools,
                },
                timeout=180,
            )
            if not msg_result or not msg_result.success:
                err = msg_result.error if msg_result else "No response"
                raise Exception(f"Message send failed: {err}")

            response_data = msg_result.data or {}
            self._subagent_circuit_until = None
            self._log_usage(
                "send_to_agent", True,
                session_id=session_id,
                tokens=response_data.get("total_tokens", 0),
            )

            return SkillResult.ok({
                "session_id": session_id,
                "content": response_data.get("content", ""),
                "tool_calls": response_data.get("tool_calls"),
                "tool_results": response_data.get("tool_results"),
                "model": response_data.get("model", ""),
                "total_tokens": response_data.get("total_tokens", 0),
                "cost_usd": response_data.get("cost_usd", 0),
            })
        except Exception as e:
            self._log_usage("send_to_agent", False, error=str(e))
            self._trip_subagent_circuit(str(e))
            return SkillResult.fail(f"Follow-up failed: {e}")

    # ── (delegate_task removed — use spawn_focused_agent instead) ──
