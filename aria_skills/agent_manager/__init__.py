# aria_skills/agent_manager/__init__.py
"""
Agent Manager Skill — runtime agent lifecycle management.

Provides Aria with programmatic control over agent sessions:
spawn, monitor, terminate, prune stale sessions, generate reports.
All data access through aria-api (httpx HTTP client).
"""
import json
import logging
import re
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any

from aria_engine.limits import LIMITS
from aria_engine.exceptions import ALLOWANCE_REFUSED
from aria_engine.turn_outcome import TURN_CUT, UNANSWERED, fault_of, only_greets, unanswered
from aria_skills.api_client import AriaAPIClient, get_api_client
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
        read_delegate_transcript(session_id) — what a delegated session did, in pages
    """

    def __init__(self, config: SkillConfig):
        super().__init__(config)
        self._api = None
        self._subagent_circuit_until: datetime | None = None
        self._delegation_read: tuple[datetime, tuple[str, ...], dict[str, str]] | None = None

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

    # Why a delegation may not name a model, by the verdict of aria_models.loader.get_delegation_models.
    MODEL_REFUSALS = {
        "no_tool_calling": "does not support tool calling, which a delegated task needs",
        "no_tier": "has no tier in the catalog, so what it costs is not known",
        "paid": (
            "is of the paid tier: named in a delegation it becomes the delegate's own model and spends "
            "money, and whether a delegation may name it is the owner's decision, which is not taken yet"
        ),
    }
    MODEL_UNKNOWN = (
        "is not a model id of the catalog (aria_models/models.yaml); a provider's own model name "
        "is not accepted"
    )

    def _delegation_model(self, model: Any) -> tuple[str | None, str | None]:
        """(catalog id, None) when a delegation may name ``model``, else (None, why not).

        The ids come from aria_models/models.yaml through its loader: the entries that support
        tool calling and are not paid. No id is typed here and no request is made. A blank name
        is no name: (None, None).
        """
        asked = str(model).strip()
        if not asked:
            return None, None
        try:
            from aria_models.loader import get_delegation_models, normalize_model_id

            verdicts = get_delegation_models()
            model_id = normalize_model_id(asked)
        except Exception as exc:
            return None, (
                f"Nothing was started: the model catalog could not be read ({type(exc).__name__}), so "
                f"model {asked[:60]!r} was not accepted. Leave `model` out to use the default model."
            )
        usable = [name for name, why_not in verdicts.items() if why_not is None]
        if model_id in usable:
            return model_id, None
        reason = self.MODEL_REFUSALS.get(verdicts.get(model_id), self.MODEL_UNKNOWN)
        return None, (
            f"Nothing was started: model {asked[:60]!r} {reason}. Model ids a delegation can name: "
            f"{', '.join(usable) or 'none'}. Leave `model` out to use the default model."
        )

    # The file that the API's refusal of a session of an isolated agent or of no agent names (S-236).
    ISOLATED_SESSION_MARK = "aria_mind/AGENTS.md"

    async def _isolated_session_refusal(self, result: Any) -> str | None:
        """What to answer when the API refused, with 403, to open or drive such a session; else None."""
        error = getattr(result, "error", None)
        if not isinstance(error, str) or "HTTP 403: " not in error or self.ISOLATED_SESSION_MARK not in error:
            return None
        delegates, _ = await self._delegation()
        return (
            f"{error.split('HTTP 403: ', 1)[1]} Agents you can delegate to: "
            f"{', '.join(delegates)} (agent_manager__spawn_focused_agent)."
        )

    async def _delegation(self) -> tuple[tuple[str, ...], dict[str, str]]:
        """The agents a task can be delegated to and the agent of each focus, as the API serves
        them. Kept a few minutes; when the API does not answer, the last answer read is used."""
        now = datetime.now(timezone.utc)
        kept = self._delegation_read
        if kept and now - kept[0] < self.DELEGATION_KEPT:
            return kept[1], kept[2]
        try:
            result = await self._api.get("/engine/agents")
            agents = result.data.get("agents", []) if result and result.success else []
        except Exception as exc:
            self.logger.warning("Delegable agents could not be read: %s", exc)
            agents = []
        delegates = [a for a in agents if isinstance(a, dict) and a.get("delegable")]
        if not delegates:
            return (kept[1], kept[2]) if kept else ((), {})
        ids = tuple(str(a["agent_id"]) for a in delegates)
        by_focus = {str(f).lower(): str(a["agent_id"]) for a in delegates for f in a.get("delegate_focus") or []}
        self._delegation_read = (now, ids, by_focus)
        return ids, by_focus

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
            agent_type: Agent ID (e.g. "analyst", "creator", "devops"). The API refuses, on a
                turn, a session of an isolated agent or of no agent (aria_mind/AGENTS.md).
            context: Optional dict with context protocol fields:
                task, constraints, budget_tokens, deadline_seconds,
                parent_id, priority, tools_allowed, memory_scope
            model: Optional model id of the catalog that supports tool calling and is not
                paid (_delegation_model). If None, the system default model is used.
        """
        if not self._api:
            return SkillResult.fail("Not initialized")

        # Validate context if provided
        if context and not context.get("task"):
            return SkillResult.fail("Context must include a non-empty 'task' field")

        # A named model must be one a delegation may name; refused before anything is sent (S-236)
        if model:
            model, refusal = self._delegation_model(model)
            if refusal:
                return SkillResult.fail(refusal)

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
            if refused := await self._isolated_session_refusal(result):
                self._log_usage("spawn_agent", False, error=refused)
                return SkillResult.fail(f"No session was opened. {refused}")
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

        Ends an engine session (from spawn_focused_agent).  When the engine
        does not end it, the status change is still sent to the legacy
        data-layer route; that route confirms nothing, so the answer is
        then an error that says what the engine answered.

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
            engine_answer = (getattr(result, "error", None) or "no answer").splitlines()[0]

            # Fallback: legacy data-layer PATCH
            result = await self._api.patch(
                f"/sessions/{session_id}",
                data={"status": "terminated"},
            )
            if not result:
                raise Exception(result.error)
            # That route answers "updated" for any id, matched or not: it confirms nothing (S-167).
            raise Exception(
                f"nothing confirms that session {session_id} ended. The engine answered: "
                f"{engine_answer} (a 404 means it holds no open session with this id: the id is "
                "wrong, or the session is already archived). The legacy session route accepted "
                "the status change, but it does so for any id, whether a session matched or not"
            )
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
    # Who these agents are is written once, in aria_mind/AGENTS.md (`delegate_focus`),
    # and read from the API (S-255).
    DELEGATION_KEPT = timedelta(minutes=5)
    DELEGATION_UNREAD = (
        "Nothing was started: the list of agents a task can be delegated to could not be "
        "read from the API. Try again in a minute."
    )
    ROUNDTABLE_TOPIC_MAX = 4000
    # The engine stops the delegate's tool loop at these bounds, below the caller's timeout.
    DELEGATE_BUDGET = {"max_iterations": LIMITS.delegate_max_iterations, "max_seconds": LIMITS.delegate_max_seconds}
    _TASK_RULES = (
        "You are doing ONE delegated task for the orchestrator. Budget: at most {calls} tool calls "
        "and about {minutes} minutes. If a tool answers human_consent_required, or the task needs "
        "something your tools cannot do (changing source code, restarting a service, bypassing "
        "a guard), stop at once and answer 'BLOCKED: <reason>'. Do not look for another way, "
        "do not submit proposals and do not create or update goals: the orchestrator does that. "
        "Write one result, not several reports: when the task names a ticket or goal, pass its id as ticket_id "
        "and filename 'result.md' to the write call; working files go to the same ticket_id under other names. "
        "Answer with what you produced: the path returned by the write call and the evidence.\n\n"
        "TASK: "
    )

    @staticmethod
    def with_limits(text: str, budget: dict[str, Any], **more: Any) -> str:
        """A text of rules with the limits of the turn it is for."""
        minutes = int(budget["max_seconds"] // 60)
        return text.format(calls=budget["max_iterations"], minutes={2: "two"}.get(minutes, minutes), **more)

    DELEGATE_RULES = with_limits(_TASK_RULES, DELEGATE_BUDGET)  # of a task she waits for
    QUESTION_RULE = (
        "If one answer of the orchestrator decides how to go on, answer 'QUESTION: <your one question>' instead: you "
        "get another round with the answer.\n\n"
    )
    LONG_RULES = (
        "You are doing ONE longer task for the orchestrator, in rounds: up to {rounds} rounds or {hours} hours. In each "
        "round you have at most {calls} tool calls and about {minutes} minutes; then the next round begins in this same "
        "session, and older messages are kept as a summary. Work step by step and save what you make as you go. End "
        "each round with one short answer that begins with one of these words:\n"
        "CONTINUE: what is done, and what comes next\n"
        "DONE: the result, with paths and evidence\n"
        "BLOCKED: the reason, when your tools cannot do it or a tool answers human_consent_required\n"
        "QUESTION: one question, when an answer of the orchestrator decides how to go on\n"
        "Do not look for a way around a guard, do not submit proposals and do not create or update goals. When the task "
        "names a ticket or goal, pass its id as ticket_id and filename 'result.md' to the write call for the result; "
        "working files go to the same ticket_id under other names.\n\nTASK: "
    )
    ROUND_RULES = (
        "Round {round} of at most {rounds}. Go on with your task where the last round ended; do not start again. End "
        "with CONTINUE:, DONE:, BLOCKED: or QUESTION: as before.\n\nTASK (unchanged): "
    )
    # A delegation returns how it ended; this tool returns what the delegate did (S-167).
    TRANSCRIPT_TOOL = "agent_manager__read_delegate_transcript"
    ARTIFACT_WRITE_TOOL = "api_client__write_artifact"
    ARTIFACT_WRITE_TOOLS = (ARTIFACT_WRITE_TOOL, "sandbox__save_file")
    CUT_REASON = (
        "The engine stopped the delegate at its iteration or time limit before it ended its "
        "turn itself: content is its last text or its closing summary, and the task may be "
        "unfinished."
    )
    NOT_ADDRESSED = "The delegate greeted and offered help instead of doing the task: it called no tool, and the task needs one."
    TRANSCRIPT_REFUSED = (
        "No transcript: no session of yours started this session, or the id names no session. "
        "A transcript is read by the agent that delegated it, in the session that delegated it "
        "or in a later one (a later work cycle, a later chat), with the session_id that "
        "agent_manager__spawn_focused_agent returned. A session that another agent delegated is "
        "refused, and so is one delegated before this tool existed: it has no recorded starter."
    )
    TRANSCRIPT_ARGUMENTS = (
        "No transcript: session_id must be the session UUID that "
        "agent_manager__spawn_focused_agent returned; offset (0 or more) and limit (1 or more) "
        "count characters."
    )

    def _written_paths(self, tool_results: list[dict[str, Any]]) -> list[str]:
        """Paths returned by the delegate's successful artifact writes, in order, once each."""
        paths: list[str] = []
        for result in tool_results:
            if result.get("success") is False or result.get("name") not in self.ARTIFACT_WRITE_TOOLS:
                continue
            try:
                path = (json.loads(result.get("content") or "{}").get("data") or {}).get("path")
            except (TypeError, ValueError, AttributeError):
                path = None
            if path and str(path) not in paths:
                paths.append(str(path))
        return paths

    def _delegate_outcome(self, response_data: dict[str, Any]) -> dict[str, Any]:
        """How a delegate's turn ended, in place of its transcript.

        status is what the engine reports: done, or cut when it ended the tool loop itself. failed: there is
        no answer; or, where ``tools_expected`` says that the task needs a tool, none was called and the
        answer is a greeting.
        """
        results = [r for r in (response_data.get("tool_results") or []) if isinstance(r, dict)]
        outcome: dict[str, Any] = {"status": "done"}
        if response_data.get("finish_reason") == TURN_CUT:
            outcome = {"status": "cut", "reason": self.CUT_REASON}
        content = response_data.get("content")
        if response_data.get("finish_reason") == UNANSWERED:
            outcome = {"status": "failed", "reason": content or unanswered("the turn ended without one")}
        elif isinstance(content, str) and (fault := fault_of(content)):
            outcome = {"status": "failed", "reason": unanswered(fault, bool(results))}
        elif response_data.get("tools_expected") and not response_data.get("tool_calls") and only_greets(content):
            outcome = {"status": "failed", "reason": self.NOT_ADDRESSED}
        outcome.update(
            artifacts=self._written_paths(results),
            tool_calls_count=len(response_data.get("tool_calls") or []),
            iterations=int(response_data.get("iterations") or 0),
            transcript_tool=self.TRANSCRIPT_TOOL,
        )
        return outcome

    def _delegation_failed(self, error: str, session_id: str | None) -> SkillResult:
        """A delegation that failed: the reason is the error, as before; the rest is data."""
        data: dict[str, Any] = {"status": "failed"}
        if session_id:
            data.update(session_id=session_id, transcript_tool=self.TRANSCRIPT_TOOL)
        return SkillResult(success=False, data=data, error=error)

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
            model: Optional model id of the catalog that supports tool calling and is
                not paid (_delegation_model). If None, the system default model is used.
            persistent: If False (default), the session is closed after the
                first response (ephemeral / one-shot).  If True, the session
                stays open so the caller can send follow-ups via
                send_to_agent() and close it later with terminate_agent().

        An allowance refusal retains the session, even when ephemeral, so its
        transcript can be inspected. The failure data includes session_retained.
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

        # A named model must be one a delegation may name; refused before anything is sent (S-236)
        if model:
            model, refusal = self._delegation_model(model)
            if refusal:
                return SkillResult.fail(refusal)

        tools = list(tools or [])
        focus = (focus or "").strip()
        delegates, by_focus = await self._delegation()
        if not delegates:
            return SkillResult.fail(self.DELEGATION_UNREAD)
        target = (agent or "").strip().lower() or by_focus.get(focus.lower())
        if agent and target not in delegates:
            return SkillResult.fail(
                f"Cannot delegate to '{agent}'. Choose one of: {', '.join(delegates)}."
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
            if (msg_result is not None and not msg_result.success
                    and isinstance(msg_result.data, dict)
                    and msg_result.data.get("error_code") == ALLOWANCE_REFUSED):
                self._log_usage("spawn_focused_agent", False, error=msg_result.error)
                detail = msg_result.error if msg_result.error is not None else "Allowance refused"
                refused = self._delegation_failed(detail, session_id)
                refused.data["error_code"] = ALLOWANCE_REFUSED
                refused.data["session_retained"] = True
                return refused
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

            # 4. Return the answer and how the turn ended; the transcript stays in the session
            outcome = self._delegate_outcome({**response_data, "tools_expected": bool(tools)})
            if outcome["status"] == "failed":
                failed = self._delegation_failed(outcome["reason"], session_id)
                failed.data.update(agent_id=agent_id, artifacts=outcome["artifacts"], tool_calls_count=outcome["tool_calls_count"])
                return failed
            return SkillResult.ok({
                "session_id": session_id,
                "agent_id": agent_id,
                "focus": focus,
                "display_name": display_name,
                "badge": badge,
                "model": resp_model,
                "persistent": persistent,
                "content": content,
                **outcome,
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
            return self._delegation_failed(f"Focused agent failed: {e}", session_id)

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
        delegates, _ = await self._delegation()
        if not delegates:
            return SkillResult.fail(self.DELEGATION_UNREAD)
        refused = [a for a in ids if a not in delegates]
        if refused or not 2 <= len(set(ids)) <= 4:
            return SkillResult.fail(
                f"agent_ids must be 2 to 4 of: {', '.join(delegates)}"
                + (f" (not allowed: {', '.join(refused)})" if refused else "")
            )
        rounds = max(1, min(int(rounds or 2), 3))
        # The participants see only the topic: a placeholder left in it gives them nothing to talk about.
        if blank := re.search(r"<[a-z][a-z _-]*>", topic or "", re.I):
            return SkillResult.fail(
                f"The topic still holds the placeholder {blank.group(0)}. Put the facts themselves in its place and call again; "
                "the participants see nothing but the topic.")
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
            SkillResult with the sub-agent's answer (content), status,
            artifact paths, counts and cost.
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
            if (msg_result is not None and not msg_result.success
                    and isinstance(msg_result.data, dict)
                    and msg_result.data.get("error_code") == ALLOWANCE_REFUSED):
                self._log_usage("send_to_agent", False, error=msg_result.error)
                detail = msg_result.error if msg_result.error is not None else "Allowance refused"
                refused = self._delegation_failed(detail, session_id)
                refused.data["error_code"] = ALLOWANCE_REFUSED
                return refused
            # A refusal is an answer, not a failed channel: the circuit stays closed (S-236)
            if refused := await self._isolated_session_refusal(msg_result):
                self._log_usage("send_to_agent", False, error=refused)
                return SkillResult.fail(f"The message was not sent. {refused}")
            if msg_result is None or not msg_result.success:
                err = getattr(msg_result, "error", None) or "No response"
                raise Exception(f"Message send failed: {err}")

            response_data = msg_result.data or {}
            self._subagent_circuit_until = None
            self._log_usage(
                "send_to_agent", True,
                session_id=session_id,
                tokens=response_data.get("total_tokens", 0),
            )

            outcome = self._delegate_outcome(response_data)
            if outcome["status"] == "failed":
                failed = self._delegation_failed(outcome["reason"], session_id)
                failed.data.update(artifacts=outcome["artifacts"], tool_calls_count=outcome["tool_calls_count"])
                return failed
            return SkillResult.ok({
                "session_id": session_id,
                "content": response_data.get("content", ""),
                **outcome,
                "model": response_data.get("model", ""),
                "total_tokens": response_data.get("total_tokens", 0),
                "cost_usd": response_data.get("cost_usd", 0),
            })
        except Exception as e:
            self._log_usage("send_to_agent", False, error=str(e))
            self._trip_subagent_circuit(str(e))
            return self._delegation_failed(f"Follow-up failed: {e}", session_id)

    async def start_background_delegation(
        self, task: str, focus: str, agent: str | None = None, tools: list[str] | None = None,
        model: str | None = None, session_id: str | None = None, request_id: str | None = None,
        ticket_id: str | None = None, wake: bool = True, effort: str = "normal",
    ) -> SkillResult:
        """Hand on work without waiting; its result comes back by itself. Reuse request_id after an uncertain response."""
        if not self._api:
            return SkillResult.fail("Not initialized")
        try:
            request_id = str(uuid.UUID(request_id)) if request_id else str(uuid.uuid4())
            session_id = str(uuid.UUID(session_id)) if session_id else None
        except (ValueError, TypeError, AttributeError):
            return SkillResult.fail("request_id and session_id must be UUIDs.")
        if model:
            model, refusal = self._delegation_model(model)
            if refusal:
                return SkillResult.fail(refusal)
        body = {
            "request_id": request_id, "task": task, "focus": focus, "agent": agent,
            "tools": list(tools or []), "model": model, "session_id": session_id,
            **({"ticket_id": ticket_id} if ticket_id else {}), **({} if wake else {"wake": False}),
            **({"effort": effort} if effort != "normal" else {}),
        }
        try:
            result = await self._api.post("/engine/chat/delegations", data=body)
        except Exception as exc:
            return SkillResult.fail(f"Request {request_id}: outcome unknown ({exc}); reuse this request_id.")
        if result is None or not result.success:
            detail = getattr(result, "error", None) or "No response"
            return SkillResult.fail(f"Request {request_id}: {detail}; reuse this request_id if checking.")
        return SkillResult.ok({**(result.data or {}), "request_id": request_id})

    async def _team_changed(self, answer: Any) -> SkillResult:
        self._delegation_read = None  # the next hand-off reads the team again
        return answer if answer is not None else SkillResult.fail("No response from API")

    async def create_persona(self, name: str, description: str, how_it_works: str, keywords: list[str], agent: str,
                             roundtable_id: str | None = None, emoji: str = "🎭") -> SkillResult:
        """Add a persona to the team, after a roundtable voted for it."""
        if not self._api:
            return SkillResult.fail("Not initialized")
        return await self._team_changed(await self._api.post("/engine/team/personas", data={
            "name": name, "description": description, "how_it_works": how_it_works, "keywords": keywords, "agent": agent,
            "roundtable_id": roundtable_id, "emoji": emoji}))

    async def create_agent(self, name: str, good_for: str, focus: str, skills: list[str] | None = None,
                           roundtable_id: str | None = None) -> SkillResult:
        """Add an agent to the team, after a roundtable voted for it."""
        if not self._api:
            return SkillResult.fail("Not initialized")
        return await self._team_changed(await self._api.post("/engine/team/agents", data={
            "name": name, "good_for": good_for, "focus": focus, "skills": skills or [], "roundtable_id": roundtable_id}))

    async def retire_team_member(self, name: str) -> SkillResult:
        """Take back a persona or an agent you added yourself."""
        if not re.fullmatch(r"[A-Za-z0-9 _-]{3,40}", name or ""):
            return SkillResult.fail("name: the persona or agent you added.")
        if not self._api:
            return SkillResult.fail("Not initialized")
        member = name.strip().replace(" ", "_")
        return await self._team_changed(await self._api.delete(f"/engine/team/{member}"))

    async def who_can(self, task: str, limit: int = 3) -> SkillResult:
        """Which persona, agent and skills fit a task, how such work ended lately, and the lessons of those skills."""
        if not self._api:
            return SkillResult.fail("Not initialized")
        if not str(task or "").strip():
            return SkillResult.fail("task is required: the task in words.")
        result = await self._api.get("/knowledge-graph/who-can", params={"task": task.strip()[:2000], "limit": limit})
        return result if result is not None else SkillResult.fail("No response from API")

    async def list_background_delegations(
        self, limit: int = 20, request_id: str | None = None, this_chat: bool = False,
    ) -> SkillResult:
        """What the agents are doing: the work you handed on, from any of your chats and jobs, as it is stored."""
        if not self._api:
            return SkillResult.fail("Not initialized")
        params: dict[str, int | str] = {"limit": limit, "scope": "chat" if this_chat else "all"}
        if request_id:
            params["request_id"] = request_id
        result = await self._api.get("/engine/chat/delegations", params=params)
        return result if result is not None else SkillResult.fail("No response from API")

    async def cancel_background_delegation(self, entry_id: str, abandon_unknown: bool = False) -> SkillResult:
        """Stop work you handed on, with everything below it; or give up an uncertain outcome without stopping it."""
        if not self._api:
            return SkillResult.fail("Not initialized")
        try:
            entry_id = str(uuid.UUID(entry_id))
        except (ValueError, TypeError, AttributeError):
            return SkillResult.fail("entry_id must be a UUID.")
        try:
            result = await self._api.post(
                f"/engine/chat/delegations/{entry_id}/cancel", data={"abandon_unknown": abandon_unknown, "stop": True}
            )
        except Exception:
            return SkillResult.fail(f"Cancellation of {entry_id} is uncertain; check status.")
        return result if result is not None else SkillResult.fail(
            f"Cancellation of {entry_id} is uncertain; check status."
        )

    async def message_background_delegation(self, entry_id: str, message: str) -> SkillResult:
        """Say something to an agent at work for you, or answer its question; it reads it at its next round."""
        if not self._api:
            return SkillResult.fail("Not initialized")
        try:
            entry_id = str(uuid.UUID(entry_id))
        except (ValueError, TypeError, AttributeError):
            return SkillResult.fail("entry_id must be a UUID.")
        result = await self._api.post(f"/engine/chat/delegations/{entry_id}/message", data={"message": message})
        return result if result is not None else SkillResult.fail("No response from API")

    async def read_delegation_events(self, limit: int = 20) -> SkillResult:
        """Read a bounded snapshot of this session's recorded delegation tool outputs."""
        if not self._api:
            return SkillResult.fail("Not initialized")
        result = await self._api.get("/engine/chat/delegation-events", params={"limit": limit})
        return result if result is not None else SkillResult.fail("No response from API")

    async def read_delegate_transcript(
        self, session_id: str, offset: int = 0, limit: int | None = None, **ignored: Any,
    ) -> SkillResult:
        """Read the stored messages of a session that the calling agent delegated, in pages.

        Args:
            session_id: The session UUID that spawn_focused_agent returned, in this session or
                in an earlier session of the same agent.
            offset: First character of message text to return (default 0); pass the
                next_offset of the previous answer to read on.
            limit: Characters to return; the API caps a page and reports the limit it used.

        The API answers for a session that the calling session started, and for one that an
        earlier session of the same agent started. The engine names and signs the calling agent
        and session on the request (aria_skills/turn_identity.py); no argument can.
        """
        if not self._api:
            return SkillResult.fail("Not initialized")
        try:
            path = f"/engine/sessions/{uuid.UUID(str(session_id).strip())}/transcript"
            params = {"offset": int(offset or 0)}
            if limit is not None:
                params["limit"] = int(limit)
            if params["offset"] < 0 or params.get("limit", 1) < 1:
                raise ValueError("out of range")
        except (TypeError, ValueError):
            return SkillResult.fail(self.TRANSCRIPT_ARGUMENTS)
        result = await self._api.get(path, params=params)
        if result is None or not result.success:
            detail = (getattr(result, "error", None) or "the API gave no answer").splitlines()[0]
            # 404 is the API's one answer for a session that no session of the calling agent started.
            if "'404 Not Found'" in detail:
                return SkillResult.fail(self.TRANSCRIPT_REFUSED)
            self._log_usage("read_delegate_transcript", False, error=detail)
            return SkillResult.fail(f"Transcript read failed: {detail}")
        self._log_usage("read_delegate_transcript", True)
        return SkillResult.ok(
            AriaAPIClient._note_ignored(self.read_delegate_transcript, result.data, ignored)
        )

    # ── (delegate_task removed — use spawn_focused_agent instead) ──
