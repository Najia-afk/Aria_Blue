# aria_skills/api_client.py
"""
Aria API Client Skill.

Centralized HTTP client for all aria-api interactions.
Skills should use this instead of direct database access.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import uuid
from urllib.parse import unquote
import time
from typing import Any
from datetime import datetime

from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus
from aria_engine.env import env
from aria_engine.exceptions import ALLOWANCE_REFUSED, ERROR_CODE_HEADER
from aria_skills.turn_identity import turn_headers
from aria_skills.request_origin import tool_headers
from aria_skills.latency import log_latency
from aria_skills.registry import SkillRegistry

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False


def _actor_uuid_segment(value: str) -> str:
    """Keep model-provided actor identifiers inside one canonical UUID path segment."""
    return str(uuid.UUID(str(value)))


@SkillRegistry.register
class AriaAPIClient(BaseSkill):
    """
    HTTP client for Aria's FastAPI backend.
    
    Config:
        api_url: Base URL for aria-api (default: http://aria-api:8000/api)
        timeout: Request timeout in seconds (default: 30)
    """
    
    def __init__(self, config: SkillConfig):
        super().__init__(config)
        self._client: "httpx.AsyncClient" | None = None
        self._api_url: str = ""
        self._max_retries: int = int(self.config.config.get("max_retries", 3))
        self._base_backoff_seconds: float = float(self.config.config.get("base_backoff_seconds", 0.5))
        # Trip only after 10 consecutive hard failures (not 5) to avoid false-open
        # on brief error bursts during cron work cycles.
        self._circuit_failure_threshold: int = int(self.config.config.get("circuit_failure_threshold", 10))
        self._circuit_reset_seconds: float = float(self.config.config.get("circuit_reset_seconds", 60.0))
        self._consecutive_failures: int = 0
        self._circuit_open_until: float = 0.0
    
    @property
    def name(self) -> str:
        return "api_client"
    
    async def initialize(self) -> bool:
        """Initialize HTTP client."""
        if not HAS_HTTPX:
            self.logger.error("httpx not installed")
            self._status = SkillStatus.UNAVAILABLE
            return False
        
        self._api_url = self.config.config.get(
            "api_url", 
            env("ARIA_API_URL")
        ).rstrip("/")
        
        timeout = self.config.config.get("timeout", 30)
        
        # S-103: Include API key header for authenticated endpoints
        _headers = {"Content-Type": "application/json"}
        _api_key = os.environ.get("ARIA_API_KEY", "")
        if _api_key:
            _headers["X-API-Key"] = _api_key

        self._client = httpx.AsyncClient(
            base_url=self._api_url,
            timeout=timeout,
            headers=_headers,
        )
        
        self._status = SkillStatus.AVAILABLE
        self.logger.info(f"API client initialized: {self._api_url}")
        return True
    
    async def health_check(self) -> SkillStatus:
        """Check API connectivity."""
        if not self._client:
            self._status = SkillStatus.UNAVAILABLE
            return self._status
        
        try:
            if self._is_circuit_open():
                self._status = SkillStatus.ERROR
                return self._status
            resp = await self._request_with_retry("GET", "/health")
            if resp.status_code == 200:
                self._status = SkillStatus.AVAILABLE
            else:
                self._status = SkillStatus.ERROR
        except Exception as e:
            self.logger.error(f"Health check failed: {e}")
            self._status = SkillStatus.ERROR
        
        return self._status
    
    async def close(self) -> None:
        """Close HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None
            self._status = SkillStatus.UNAVAILABLE

    @staticmethod
    def _note_ignored(handler: Any, data: Any, ignored: dict[str, Any]) -> Any:
        """A read tool ignores an argument it does not have; its answer says so and names those it has."""
        if not ignored:
            return data
        import inspect
        accepted = [
            name for name, parameter in inspect.signature(handler).parameters.items()
            if parameter.kind is not parameter.VAR_KEYWORD
        ]
        note = {"ignored_arguments": sorted(ignored), "accepted_arguments": accepted}
        return {**note, **data} if isinstance(data, dict) else {**note, "items": data}
    
    # ========================================
    # Activities
    # ========================================
    async def get_activities(self, limit: int = 50, page: int = 1, **ignored: Any) -> SkillResult:
        """Get recent activities (paginated)."""
        try:
            resp = await self._request_with_retry("GET", f"/activities?limit={limit}&page={page}")
            return SkillResult.ok(self._note_ignored(self.get_activities, resp.json(), ignored))
        except Exception as e:
            return SkillResult.fail(f"Failed to get activities: {e}")
    
    async def create_activity(
        self, 
        action: str, 
        skill: str | None = None,
        details: dict | None = None,
        success: bool = True,
        error_message: str | None = None
    ) -> SkillResult:
        """Log an activity."""
        try:
            resp = await self._request_with_retry("POST", "/activities", json={
                "action": action,
                "skill": skill,
                "details": details or {},
                "success": success,
                "error_message": error_message
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to create activity: {e}")
    
    # ========================================
    # Security Events
    # ========================================
    async def get_security_events(
        self, 
        limit: int = 25, 
        page: int = 1,
        threat_level: str | None = None,
        blocked_only: bool = False
    ) -> SkillResult:
        """Get security events (paginated)."""
        try:
            url = f"/security-events?limit={limit}&page={page}"
            if threat_level:
                url += f"&threat_level={threat_level}"
            if blocked_only:
                url += "&blocked_only=true"
            resp = await self._request_with_retry("GET", url)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get security events: {e}")
    
    async def create_security_event(
        self,
        threat_level: str = "LOW",
        threat_type: str = "unknown",
        threat_patterns: list[str] | None = None,
        input_preview: str | None = None,
        source: str = "api",
        user_id: str | None = None,
        blocked: bool = False,
        details: dict | None = None
    ) -> SkillResult:
        """Log a security event."""
        try:
            resp = await self._request_with_retry("POST", "/security-events", json={
                "threat_level": threat_level,
                "threat_type": threat_type,
                "threat_patterns": threat_patterns or [],
                "input_preview": input_preview,
                "source": source,
                "user_id": user_id,
                "blocked": blocked,
                "details": details or {}
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to create security event: {e}")
    
    async def get_security_stats(self) -> SkillResult:
        """Get security event statistics."""
        try:
            resp = await self._request_with_retry("GET", "/security-events/stats")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get security stats: {e}")

    async def run_advisory_scan(self, timeout_seconds: float | None = None) -> SkillResult:
        """Run the advisory watch once (S-214): the API reads the component inventory and asks OSV about it.

        Calls POST /security/advisory-scans. No model call. The answer holds the status of the run
        (``ok``, ``partial``, ``failed`` or ``already_running``) and its counts. A run that is not
        ``ok`` fails the call, so the scheduled job shows it.
        """
        result = await self.post("/security/advisory-scans", timeout=timeout_seconds)
        run = result.data if isinstance(result.data, dict) else {}
        if result.success and run.get("status") not in ("ok", "already_running"):
            return SkillResult.fail(f"Advisory watch: the run is {run.get('status')} ({run.get('error')})")
        return result
    
    # ========================================
    # Thoughts
    # ========================================
    async def get_thoughts(self, limit: int = 25, page: int = 1, **ignored: Any) -> SkillResult:
        """Get recent thoughts (paginated)."""
        try:
            resp = await self._request_with_retry("GET", f"/thoughts?limit={limit}&page={page}")
            data = resp.json()
            return SkillResult.ok(self._note_ignored(self.get_thoughts, data.get("thoughts", data), ignored))
        except Exception as e:
            return SkillResult.fail(f"Failed to get thoughts: {e}")
    
    async def create_thought(
        self, 
        content: str, 
        category: str = "general",
        metadata: dict | None = None
    ) -> SkillResult:
        """Create a thought."""
        try:
            resp = await self._request_with_retry("POST", "/thoughts", json={
                "content": content,
                "category": category,
                "metadata": metadata or {}
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to create thought: {e}")
    
    # ========================================
    # Memories
    # ========================================
    async def get_memories(
        self, 
        limit: int = 25, 
        page: int = 1,
        category: str | None = None,
        **ignored: Any,
    ) -> SkillResult:
        """Get memories (paginated)."""
        try:
            url = f"/memories?limit={limit}&page={page}"
            if category:
                url += f"&category={category}"
            resp = await self._request_with_retry("GET", url)
            data = resp.json()
            return SkillResult.ok(self._note_ignored(self.get_memories, data.get("memories", data), ignored))
        except Exception as e:
            return SkillResult.fail(f"Failed to get memories: {e}")
    
    @staticmethod
    def _withheld(response: Any) -> dict | None:
        """S-175: a row that is there and withheld from this session is told as such; None is "no such memory"."""
        try:
            detail = response.json().get("detail")
        except Exception:
            return None
        return detail if isinstance(detail, dict) and "withheld" in detail else None

    @staticmethod
    def _stored_or_fail(action: str, data: Any) -> SkillResult:
        """S-144: a 2xx body that says the write was not kept is a failure."""
        if isinstance(data, dict) and (data.get("skipped") is True or data.get("stored") is False or data.get("created") is False):
            return SkillResult.fail(f"Failed to {action}: the API did not store it ({data.get('reason') or 'no reason given'})")
        return SkillResult.ok(data)

    @staticmethod
    def _unknown_arguments(write, extra: dict) -> str | None:
        """S-144: why a write must not run with these extra arguments, or None when it may.

        An argument the write does not take would be dropped unseen, so the call is refused
        before anything is sent, with the arguments it does take. A null value drops nothing.
        """
        import inspect
        unknown = sorted(repr(name) for name, value in extra.items() if value is not None)
        if not unknown:
            return None
        accepted = [name for name, p in inspect.signature(write).parameters.items() if p.kind is not p.VAR_KEYWORD]
        return (
            f"{write.__name__} was not run and nothing was written: it does not take {', '.join(unknown)}. "
            f"It accepts: {', '.join(accepted)}."
        )

    @staticmethod
    def _failure_reason(exc: Exception) -> str:
        """S-284: why an API call failed, in words for a tool answer.

        The status and the first line of the reason the route wrote. Never the URL or a host name,
        and nothing from a 5xx body, which can hold a database message.
        """
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
        if not isinstance(status, int):
            if HAS_HTTPX and isinstance(exc, httpx.HTTPError):
                return f"the API could not be reached ({type(exc).__name__})"
            return str(exc) or type(exc).__name__
        if status >= 500:
            return f"the API failed (HTTP {status})"
        try:
            detail = response.json().get("detail")
        except Exception:
            detail = None
        if isinstance(detail, list):  # request validation: one entry per field
            detail = "; ".join(
                f"{'.'.join(str(part) for part in (item.get('loc') or ())[1:]) or 'request'}: {item.get('msg')}"
                for item in detail if isinstance(item, dict)
            )
        if not (isinstance(detail, str) and detail.strip()):
            return f"the API answered HTTP {status}"
        return f"the API answered HTTP {status}: {detail.strip().splitlines()[0][:300]}"

    @staticmethod
    def _embedding_failure(exc: Exception) -> str | None:
        """S-164: the reason a route wrote when it could not embed (its HTTP 502), else None."""
        response = getattr(exc, "response", None)
        if getattr(response, "status_code", None) != 502:
            return None
        try:
            detail = response.json().get("detail")
        except Exception:
            return None
        if isinstance(detail, str) and detail.startswith("Embedding generation failed"):
            return detail.splitlines()[0][:300]
        return None

    _RETRY_OR_CORRECT = (
        "What you can do: if the reason names a problem with the call, correct it and call again; "
        "otherwise call again later."
    )

    @staticmethod
    def _not_stored(what: str, outcome: Any, next_step: str = "") -> str | None:
        """S-284: the failure a write tool answers when the API did not confirm the write; None when it did.

        ``outcome`` is the result of the API call, or the exception it raised. The text names what
        was not stored, why (the API's status and own reason) and what to do next. The caller keeps
        no copy in the process: a write that is not confirmed is never reported as saved.
        """
        if isinstance(outcome, Exception):
            why = AriaAPIClient._failure_reason(outcome)
        elif outcome:
            checked = AriaAPIClient._stored_or_fail("store it", getattr(outcome, "data", outcome))
            if checked.success:
                return None
            why = checked.error.removeprefix("Failed to store it: ")
        else:
            why = getattr(outcome, "error", None) or "the API gave no reason"
        why = re.sub(r"^(POST|PATCH|PUT|DELETE) \S+ failed: ", "", str(why)).rstrip(". ")
        logging.getLogger("aria.skills.api_client").warning("Write not stored: %s (%s)", what, why)
        return (
            f"{what} was NOT stored: {why}. No copy of it was kept. "
            f"{next_step or AriaAPIClient._RETRY_OR_CORRECT}"
        )

    @staticmethod
    def _use_instead(tool: str, **arguments: Any) -> str:
        """S-250: a registered tool written as the call to make: name({"argument": value})."""
        return f"{tool}({json.dumps(arguments, ensure_ascii=False)})"

    @staticmethod
    def _not_run(name: str, why: str, instead: str) -> str:
        """S-250: what a tool answers when the API has no route or no store for it.

        Nothing is sent: the caller returns this before any request. ``why`` says what is missing;
        ``instead`` names the registered tool that does the closest thing, written with ``_use_instead``.
        """
        return f"{name} was not run and nothing was written: {why} What you can do: {instead}"

    @staticmethod
    def _schedule_not_changed(name: str) -> str:
        """S-250: what a method that would change the job schedule answers: the schedule is the operator's."""
        read = AriaAPIClient._use_instead("api_client__get_jobs")
        ask = AriaAPIClient._use_instead(
            "api_client__propose_improvement", title="<the job>", description="<what it runs, when, and why>",
        )
        return AriaAPIClient._not_run(
            name,
            "cron jobs are registered by the operator; no tool creates, changes, enables, disables or deletes a job.",
            f"read the jobs with {read} and ask for a new or changed job with {ask}.",
        )

    async def find_endpoint(self, what: str = "", limit: int = 12) -> SkillResult:
        """Find functions of the API you can call directly, beside your tools."""
        from .endpoint_access import find

        found = find(what or "", max(1, min(int(limit or 12), 80)))
        return SkillResult.ok({"endpoints": found, "count": len(found), "call": "api_client__call_endpoint(method, path, params, body)"})

    async def call_endpoint(self, method: str, path: str, params: dict | None = None, body: dict | None = None) -> SkillResult:
        """Call one of these functions; aria_models/api_access.yaml says which are open, and why the others are not."""
        from .endpoint_access import refusal

        method, path = (method or "").strip().upper(), "/" + (path or "").strip().removeprefix("/api/").lstrip("/")
        if "?" in path or ".." in path:
            return SkillResult.fail("Not run: put what follows the ? into params, and name the path plainly.")
        if why := refusal(method, path):
            return SkillResult.fail(why)
        try:
            answer = await self._request_with_retry(method, path, params=params, **({"json": body or {}} if method != "GET" else {}))
            text = answer.text
            if len(text) > 24000:
                return SkillResult.ok({"shortened": True, "characters": len(text), "beginning": text[:24000],
                                       "note": "Ask for less: a limit, a shorter period or one item."})
            return SkillResult.ok(answer.json() if text else {})
        except Exception as exc:
            return SkillResult.fail(f"{method} {path} failed: {self._failure_reason(exc)}")

    async def get_memory(self, key: str) -> SkillResult:
        """Get a specific memory by key."""
        try:
            resp = await self._request_with_retry("GET", f"/memories/{key}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            if hasattr(e, "response") and getattr(e.response, "status_code", None) == 404:
                return SkillResult.ok(self._withheld(e.response))
            return SkillResult.fail(f"Failed to get memory: {e}")
    
    async def set_memory(
        self, 
        key: str, 
        value: Any, 
        category: str = "general",
        **kwargs,
    ) -> SkillResult:
        """Create or update a memory."""
        if refused := self._unknown_arguments(self.set_memory, kwargs):
            return SkillResult.fail(refused)
        try:
            resp = await self._request_with_retry("POST", "/memories", json={
                "key": key,
                "value": value,
                "category": category
            })
            return self._stored_or_fail("set memory", resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("set memory", e))
    
    async def delete_memory(self, key: str) -> SkillResult:
        """Delete a memory. A key that holds no memory deletes nothing, and the answer says so."""
        try:
            resp = await self._request_with_retry("DELETE", f"/memories/{key}")
            return SkillResult.ok({"deleted": True, "key": key})
        except Exception as e:
            if getattr(getattr(e, "response", None), "status_code", None) == 404:
                return SkillResult.fail(f"Nothing was deleted: {self._failure_reason(e)}")
            return SkillResult.fail(f"Failed to delete memory: {e}")

    async def get_data_health(self, days: int = 7) -> SkillResult:
        """DA-9: the daily data-health rows, newest first: rows per store and the retrieval canary."""
        try:
            resp = await self._request_with_retry("GET", "/data-health", params={"days": days})
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get data health: {self._failure_reason(e)}")
    
    # ========================================
    # Goals
    # ========================================
    async def get_goals(
        self, 
        limit: int = 25, 
        page: int = 1,
        status: str | None = None,
        **ignored: Any,
    ) -> SkillResult:
        """Get goals (paginated)."""
        try:
            url = f"/goals?limit={limit}&page={page}"
            if status:
                url += f"&status={status}"
            resp = await self._request_with_retry("GET", url)
            return SkillResult.ok(self._note_ignored(self.get_goals, resp.json(), ignored))
        except Exception as e:
            return SkillResult.fail(f"Failed to get goals: {e}")
    
    async def create_goal(
        self,
        title: str,
        description: str = "",
        priority: int = 2,
        status: str = "pending",
        progress: int = 0,
        due_date: str | None = None,
        goal_id: str | None = None,
        sprint: str | None = None,
        board_column: str | None = None,
        assigned_to: str | None = None,
        tags: list | None = None,
        **kwargs,
    ) -> SkillResult:
        """Create a goal."""
        if refused := self._unknown_arguments(self.create_goal, kwargs):
            return SkillResult.fail(refused)
        try:
            data = {
                "title": title,
                "description": description,
                "priority": priority,
                "status": status,
                "progress": progress,
            }
            if due_date:
                data["due_date"] = due_date
            if goal_id:
                data["goal_id"] = goal_id
            if sprint:
                data["sprint"] = sprint
            if board_column:
                data["board_column"] = board_column
            if assigned_to:
                data["assigned_to"] = assigned_to
            if tags:
                data["tags"] = tags
            
            resp = await self._request_with_retry("POST", "/goals", json=data)
            return self._stored_or_fail("create goal", resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("create goal", e))
    
    async def update_goal(
        self,
        goal_id: str,
        status: str | None = None,
        progress: int | None = None,
        priority: int | None = None,
        board_column: str | None = None,
        due_date: str | None = None,
        sprint: str | None = None,
        assigned_to: str | None = None,
        tags: list | None = None,
        title: str | None = None,
        description: str | None = None,
        position: int | None = None,
        deliverable_path: str | None = None,
        **kwargs,
    ) -> SkillResult:
        """Update a goal."""
        if refused := self._unknown_arguments(self.update_goal, kwargs):
            return SkillResult.fail(refused)
        try:
            data = {}
            if status is not None:
                data["status"] = status
            if progress is not None:
                data["progress"] = progress
            if priority is not None:
                data["priority"] = priority
            if board_column is not None:
                data["board_column"] = board_column
            if due_date is not None:
                data["due_date"] = due_date
            if sprint is not None:
                data["sprint"] = sprint
            if assigned_to is not None:
                data["assigned_to"] = assigned_to
            if tags is not None:
                data["tags"] = tags

            if title is not None:
                data["title"] = title
            if description is not None:
                data["description"] = description
            if position is not None:
                data["position"] = position
            if deliverable_path is not None:
                data["deliverable_path"] = deliverable_path
            
            resp = await self._request_with_retry("PATCH", f"/goals/{goal_id}", json=data)
            return self._stored_or_fail("update goal", resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("update goal", e))
    
    async def delete_goal(self, goal_id: str) -> SkillResult:
        """Delete a goal."""
        try:
            resp = await self._request_with_retry("DELETE", f"/goals/{goal_id}")
            return SkillResult.ok({"deleted": True})
        except Exception as e:
            return SkillResult.fail(f"Failed to delete goal: {e}")

    # ========================================
    # Sprint Board (S3-05)
    # ========================================
    async def get_goal_board(self, sprint: str = "current") -> SkillResult:
        """Get goals organized by board column."""
        try:
            resp = await self._request_with_retry("GET", f"/goals/board?sprint={sprint}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get goal board: {e}")

    async def get_goal_archive(self, page: int = 1, limit: int = 25) -> SkillResult:
        """Get completed/cancelled goals archive."""
        try:
            resp = await self._request_with_retry("GET", f"/goals/archive?page={page}&limit={limit}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get goal archive: {e}")

    async def move_goal(self, goal_id: str, board_column: str, position: int = 0) -> SkillResult:
        """Move goal to a different board column."""
        try:
            resp = await self._request_with_retry("PATCH", f"/goals/{goal_id}/move", json={
                "board_column": board_column,
                "position": position,
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to move goal: {e}")

    async def get_sprint_summary(self, sprint: str = "current") -> SkillResult:
        """Get lightweight sprint summary (token-efficient)."""
        try:
            resp = await self._request_with_retry("GET", f"/goals/sprint-summary?sprint={sprint}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get sprint summary: {e}")

    async def get_goal_history(self, days: int = 14) -> SkillResult:
        """Get goal status distribution by day for charts."""
        try:
            resp = await self._request_with_retry("GET", f"/goals/history?days={days}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get goal history: {e}")
    
    # ========================================
    # Hourly Goals
    # ========================================
    async def get_hourly_goals(self, status: str | None = None, hour: int | None = None) -> SkillResult:
        """Get hourly goals, optionally filtered by status or hour."""
        try:
            params: dict[str, Any] = {}
            if status:
                params["status"] = status
            if hour is not None:
                params["hour"] = hour
            resp = await self._request_with_retry("GET", "/hourly-goals", params=params)
            data = resp.json()
            return SkillResult.ok(data.get("goals", data))
        except Exception as e:
            return SkillResult.fail(f"Failed to get hourly goals: {e}")
    
    async def create_hourly_goal(
        self,
        hour_slot: int,
        goal_type: str,
        description: str,
        status: str = "pending"
    ) -> SkillResult:
        """Create an hourly goal."""
        try:
            resp = await self._request_with_retry("POST", "/hourly-goals", json={
                "hour_slot": hour_slot,
                "goal_type": goal_type,
                "description": description,
                "status": status
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to create hourly goal: {e}")
    
    async def update_hourly_goal(
        self,
        goal_id: int,
        status: str
    ) -> SkillResult:
        """Update an hourly goal status."""
        try:
            resp = await self._request_with_retry("PATCH", f"/hourly-goals/{goal_id}", json={
                "status": status
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("update hourly goal", e))
    
    # ========================================
    # Knowledge Graph
    # ========================================
    async def get_knowledge_graph(self) -> SkillResult:
        """Get full knowledge graph."""
        try:
            resp = await self._request_with_retry("GET", "/knowledge-graph")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get knowledge graph: {e}")
    
    async def get_entities(
        self, 
        limit: int = 100, 
        entity_type: str | None = None,
        relation_type: str | None = None,
    ) -> SkillResult:
        """Get knowledge entities."""
        try:
            params = {"limit": limit, "type": entity_type, "relation_type": relation_type}
            resp = await self._request_with_retry("GET", "/knowledge-graph/entities", params={
                name: value for name, value in params.items() if value})
            data = resp.json()
            if isinstance(data, dict) and data.get("error"):
                return SkillResult.fail(f"Failed to get entities: {data['error']}")
            entities = data.get("entities") if isinstance(data, dict) else data
            if not isinstance(entities, list):
                return SkillResult.fail("Failed to get entities: malformed response")
            return SkillResult.ok(entities)
        except Exception as e:
            return SkillResult.fail(f"Failed to get entities: {e}")
    
    async def create_entity(
        self,
        name: str,
        entity_type: str,
        properties: dict | None = None,
        **kwargs,
    ) -> SkillResult:
        """Create a knowledge entity."""
        if refused := self._unknown_arguments(self.create_entity, kwargs):
            return SkillResult.fail(refused)
        try:
            resp = await self._request_with_retry("POST", "/knowledge-graph/entities", json={
                "name": name,
                "type": entity_type,
                "properties": properties or {}
            })
            try:
                from aria_skills.api_client.cache import get_shared_cache
                get_shared_cache().invalidate(name)
            except Exception as e:
                self.logger.debug(f"Cache invalidate skipped (create_entity): {e}")
            return self._stored_or_fail("create entity", resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("create entity", e))
    
    async def create_relation(
        self,
        from_entity: str,
        to_entity: str,
        relation_type: str,
        properties: dict | None = None,
        **kwargs,
    ) -> SkillResult:
        """Create a knowledge relation."""
        if refused := self._unknown_arguments(self.create_relation, kwargs):
            return SkillResult.fail(refused)
        try:
            resp = await self._request_with_retry("POST", "/knowledge-graph/relations", json={
                "from_entity": from_entity,
                "to_entity": to_entity,
                "relation_type": relation_type,
                "properties": properties or {}
            })
            try:
                from aria_skills.api_client.cache import get_shared_cache
                cache = get_shared_cache()
                cache.invalidate(from_entity)
                cache.invalidate(to_entity)
            except Exception as e:
                self.logger.debug(f"Cache invalidate skipped (create_relation): {e}")
            return self._stored_or_fail("create relation", resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("create relation", e))
    
    async def graph_traverse(
        self,
        start: str,
        relation_type: str | None = None,
        max_depth: int = 3,
        direction: str = "outgoing",
        refresh: bool = False,
    ) -> SkillResult:
        """BFS traversal from a starting entity. Token-efficient graph exploration."""
        try:
            from aria_skills.api_client.cache import get_shared_cache
            cache = get_shared_cache()
            generation = cache._traversals.begin_refresh() if refresh else cache._traversals.generation
            cached = None if refresh else cache.get_traversal(
                start, max_depth, relation_type, namespace="skill", direction=direction,
                representation="api", with_metadata=True)
            if cached is not None:
                return SkillResult.ok(cached)
        except Exception as e:
            if refresh:
                return SkillResult.fail(f"Failed to refresh graph cache: {e}")
            self.logger.debug(f"Cache read skipped (graph_traverse): {e}")
            cache = None
        try:
            params = {"start": start, "max_depth": max_depth, "direction": direction}
            if relation_type:
                params["relation_type"] = relation_type
            resp = await self._request_with_retry("GET", "/knowledge-graph/traverse", params=params)
            data = resp.json()
            if data.get("error"):
                return SkillResult.fail(f"Failed to traverse graph: {data['error']}")
            if not isinstance(data.get("nodes"), list) or not isinstance(data.get("edges"), list):
                return SkillResult.fail("Failed to traverse graph: malformed response")
            if cache and not data.get("error"):
                from aria_skills.api_client.cache import cache_metadata
                data = cache_metadata(data, cache._traversals.ttl_seconds, cached=False)
                cache.put_traversal(start, max_depth, data, relation_type,
                                    namespace="skill", direction=direction, representation="api",
                                    expected_generation=generation, refresh=refresh)
            return SkillResult.ok(data)
        except Exception as e:
            return SkillResult.fail(f"Failed to traverse graph: {e}")

    async def graph_search(
        self,
        query: str,
        entity_type: str | None = None,
        limit: int = 25,
        refresh: bool = False,
    ) -> SkillResult:
        """ILIKE text search for entities matching a query string."""
        try:
            from aria_skills.api_client.cache import get_shared_cache, query_key
            cache = get_shared_cache()
            generation = cache._entities.begin_refresh() if refresh else cache._entities.generation
            cache_key = query_key("skill-search", query, entity_type, limit)
            cached = None if refresh else cache._entities.get_with_metadata(cache_key)
            if cached is not None:
                return SkillResult.ok(cached)
        except Exception as e:
            if refresh:
                return SkillResult.fail(f"Failed to refresh graph search cache: {e}")
            self.logger.debug(f"Cache read skipped (graph_search): {e}")
            cache = None
            cache_key = None
        try:
            params: dict[str, Any] = {"q": query, "limit": limit}
            if refresh:
                params["refresh"] = True
            if entity_type:
                params["entity_type"] = entity_type
            resp = await self._request_with_retry("GET", "/knowledge-graph/search", params=params)
            data = resp.json()
            if data.get("error"):
                return SkillResult.fail(f"Failed to search graph: {data['error']}")
            if not isinstance(data.get("results"), list):
                return SkillResult.fail("Failed to search graph: malformed response")
            if cache and cache_key:
                from aria_skills.api_client.cache import cache_metadata
                data = cache_metadata(data, cache._entities.ttl_seconds, cached=data.get("_cache", {}).get("cached", False))
                if refresh:
                    cache._entities.put_after_refresh(generation, {cache_key: data})
                else:
                    cache._entities.put(cache_key, data, expected_generation=generation)
            return SkillResult.ok(data)
        except Exception as e:
            return SkillResult.fail(f"Failed to search graph: {e}")

    async def kg_traverse(
        self,
        start: str,
        relation_type: str | None = None,
        max_depth: int = 2,
        direction: str = "both",
        refresh: bool = False,
    ) -> SkillResult:
        """BFS traversal on the organic knowledge graph (not skill graph)."""
        try:
            from aria_skills.api_client.cache import get_shared_cache
            cache = get_shared_cache()
            generation = cache._traversals.begin_refresh() if refresh else cache._traversals.generation
            cached = None if refresh else cache.get_traversal(
                start, max_depth, relation_type, namespace="organic", direction=direction,
                representation="api", with_metadata=True)
            if cached is not None:
                return SkillResult.ok(cached)
        except Exception as e:
            if refresh:
                return SkillResult.fail(f"Failed to refresh KG cache: {e}")
            self.logger.debug(f"Cache read skipped (kg_traverse): {e}")
            cache = None
        try:
            params: dict[str, Any] = {"start": start, "max_depth": max_depth, "direction": direction}
            if refresh:
                params["refresh"] = True
            if relation_type:
                params["relation_type"] = relation_type
            resp = await self._request_with_retry("GET", "/knowledge-graph/kg-traverse", params=params)
            data = resp.json()
            if data.get("error"):
                return SkillResult.fail(f"Failed to traverse KG: {data['error']}")
            if not isinstance(data.get("nodes"), list) or not isinstance(data.get("edges"), list):
                return SkillResult.fail("Failed to traverse KG: malformed response")
            if cache and not data.get("error"):
                from aria_skills.api_client.cache import cache_metadata
                data = cache_metadata(data, cache._traversals.ttl_seconds, cached=data.get("_cache", {}).get("cached", False))
                cache.put_traversal(start, max_depth, data, relation_type,
                                    namespace="organic", direction=direction, representation="api",
                                    expected_generation=generation, refresh=refresh)
            return SkillResult.ok(data)
        except Exception as e:
            return SkillResult.fail(f"Failed to traverse KG: {e}")

    async def kg_search(
        self,
        query: str,
        entity_type: str | None = None,
        limit: int = 25,
        refresh: bool = False,
    ) -> SkillResult:
        """ILIKE text search on the organic knowledge graph."""
        try:
            from aria_skills.api_client.cache import get_shared_cache, query_key
            cache = get_shared_cache()
            generation = cache._entities.begin_refresh() if refresh else cache._entities.generation
            cache_key = query_key("organic-search", query, entity_type, limit)
            cached = None if refresh else cache._entities.get_with_metadata(cache_key)
            if cached is not None:
                return SkillResult.ok(cached)
        except Exception as e:
            if refresh:
                return SkillResult.fail(f"Failed to refresh KG search cache: {e}")
            self.logger.debug(f"Cache read skipped (kg_search): {e}")
            cache = None
            cache_key = None
        try:
            params: dict[str, Any] = {"q": query, "limit": limit}
            if refresh:
                params["refresh"] = True
            if entity_type:
                params["entity_type"] = entity_type
            resp = await self._request_with_retry("GET", "/knowledge-graph/kg-search", params=params)
            data = resp.json()
            if data.get("error"):
                return SkillResult.fail(f"Failed to search KG: {data['error']}")
            if not isinstance(data.get("results"), list):
                return SkillResult.fail("Failed to search KG: malformed response")
            if cache and cache_key:
                from aria_skills.api_client.cache import cache_metadata
                data = cache_metadata(data, cache._entities.ttl_seconds, cached=data.get("_cache", {}).get("cached", False))
                if refresh:
                    cache._entities.put_after_refresh(generation, {cache_key: data})
                else:
                    cache._entities.put(cache_key, data, expected_generation=generation)
            return SkillResult.ok(data)
        except Exception as e:
            return SkillResult.fail(f"Failed to search KG: {e}")

    async def find_skill_for_task(self, task: str, limit: int = 5, refresh: bool = False) -> SkillResult:
        """Find the best skill for a given task description. ~100-200 tokens."""
        try:
            from aria_skills.api_client.cache import get_shared_cache, query_key
            cache = get_shared_cache()
            generation = cache._entities.begin_refresh() if refresh else cache._entities.generation
            cache_key = query_key("skill-for-task", task, limit)
            cached = None if refresh else cache._entities.get_with_metadata(cache_key)
            if cached is not None:
                return SkillResult.ok(cached)
        except Exception as e:
            if refresh:
                return SkillResult.fail(f"Failed to refresh skill search cache: {e}")
            self.logger.debug(f"Cache read skipped (find_skill_for_task): {e}")
            cache = None
            cache_key = None
        try:
            resp = await self._request_with_retry("GET", 
                "/knowledge-graph/skill-for-task",
                params={"task": task, "limit": limit, **({"refresh": True} if refresh else {})},
            )
            data = resp.json()
            if cache and cache_key:
                from aria_skills.api_client.cache import cache_metadata
                data = cache_metadata(data, cache._entities.ttl_seconds, cached=data.get("_cache", {}).get("cached", False))
                if refresh:
                    cache._entities.put_after_refresh(generation, {cache_key: data})
                else:
                    cache._entities.put(cache_key, data, expected_generation=generation)
            return SkillResult.ok(data)
        except Exception as e:
            return SkillResult.fail(f"Failed to find skill for task: {e}")

    async def delete_auto_generated_graph(self) -> SkillResult:
        """Delete all auto-generated knowledge graph entities + relations."""
        try:
            resp = await self._request_with_retry("DELETE", "/knowledge-graph/auto-generated")
            from aria_skills.api_client.cache import get_shared_cache
            get_shared_cache().clear()
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to delete auto-generated graph: {e}")

    async def sync_skill_graph(self) -> SkillResult:
        """Trigger skill graph sync (idempotent regeneration)."""
        try:
            resp = await self._request_with_retry("POST", "/knowledge-graph/sync-skills")
            from aria_skills.api_client.cache import get_shared_cache
            get_shared_cache().clear()
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to sync skill graph: {e}")

    async def get_query_log(self, limit: int = 50) -> SkillResult:
        """Get recent knowledge graph query log entries."""
        try:
            resp = await self._request_with_retry("GET", "/knowledge-graph/query-log", params={"limit": limit})
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get query log: {e}")
    
    # ========================================
    # Social Posts
    # ========================================
    async def get_social_posts(
        self, 
        limit: int = 25, 
        page: int = 1,
        platform: str | None = None,
        **ignored: Any,
    ) -> SkillResult:
        """Get social posts (paginated)."""
        try:
            url = f"/social?limit={limit}&page={page}"
            if platform:
                url += f"&platform={platform}"
            resp = await self._request_with_retry("GET", url)
            data = resp.json()
            return SkillResult.ok(self._note_ignored(self.get_social_posts, data.get("posts", data), ignored))
        except Exception as e:
            return SkillResult.fail(f"Failed to get social posts: {e}")
    
    async def create_social_post(
        self,
        content: str,
        platform: str = "unknown",
        visibility: str = "public",
        post_id: str | None = None,
        reply_to: str | None = None,
        url: str | None = None,
        metadata: dict | None = None
    ) -> SkillResult:
        """Create a social post."""
        try:
            data = {
                "content": content,
                "platform": platform,
                "visibility": visibility
            }
            if post_id:
                data["post_id"] = post_id
            if reply_to:
                data["reply_to"] = reply_to
            if url:
                data["url"] = url
            if metadata:
                data["metadata"] = metadata
            
            resp = await self._request_with_retry("POST", "/social", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("create social post", e))

    # ========================================
    # Website Sources
    # ========================================
    async def get_sources(
        self,
        limit: int = 50,
        page: int = 1,
        category: str | None = None,
        rating: str | None = None,
        q: str | None = None,
    ) -> SkillResult:
        """Get website sources (paginated, filterable)."""
        try:
            url = f"/sources?limit={limit}&page={page}"
            if category:
                url += f"&category={category}"
            if rating:
                url += f"&rating={rating}"
            if q:
                url += f"&q={q}"
            resp = await self._request_with_retry("GET", url)
            data = resp.json()
            return SkillResult.ok(data)
        except Exception as e:
            return SkillResult.fail(f"Failed to get sources: {e}")

    async def create_source(
        self,
        url: str,
        name: str,
        category: str = "general",
        rating: str = "preferred",
        reason: str | None = None,
        alternative: str | None = None,
        last_used: str | None = None,
        metadata: dict | None = None,
    ) -> SkillResult:
        """Create or upsert a website source."""
        try:
            data = {
                "url": url,
                "name": name,
                "category": category,
                "rating": rating,
            }
            if reason:
                data["reason"] = reason
            if alternative:
                data["alternative"] = alternative
            if last_used:
                data["last_used"] = last_used
            if metadata:
                data["metadata"] = metadata
            resp = await self._request_with_retry("POST", "/sources", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to create source: {e}")

    async def update_source(self, source_id: str, data: dict) -> SkillResult:
        """Update a website source."""
        try:
            resp = await self._request_with_retry("PATCH", f"/sources/{source_id}", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to update source: {e}")

    async def delete_source(self, source_id: str) -> SkillResult:
        """Delete a website source."""
        try:
            resp = await self._request_with_retry("DELETE", f"/sources/{source_id}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to delete source: {e}")

    async def get_sources_stats(self) -> SkillResult:
        """Get website sources summary statistics."""
        try:
            resp = await self._request_with_retry("GET", "/sources/stats/summary")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get sources stats: {e}")

    # ========================================
    # Heartbeat
    # ========================================
    async def get_heartbeats(self, limit: int = 50) -> SkillResult:
        """Get heartbeat logs."""
        try:
            resp = await self._request_with_retry("GET", f"/heartbeat?limit={limit}")
            data = resp.json()
            return SkillResult.ok(data.get("heartbeats", data))
        except Exception as e:
            return SkillResult.fail(f"Failed to get heartbeats: {e}")
    
    async def get_latest_heartbeat(self) -> SkillResult:
        """Get latest heartbeat."""
        try:
            resp = await self._request_with_retry("GET", "/heartbeat/latest")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get latest heartbeat: {e}")
    
    async def create_heartbeat(
        self,
        beat_number: int = 0,
        status: str = "healthy",
        details: dict | str | list | None = None,
        job_name: str | None = None,
    ) -> SkillResult:
        """Log a heartbeat."""
        try:
            payload: dict[str, Any] = {
                "beat_number": beat_number,
                "status": status,
                "details": details or {},
            }
            if job_name:
                payload["job_name"] = job_name
            resp = await self._request_with_retry("POST", "/heartbeat", json=payload)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to create heartbeat: {e}")
    
    # ========================================
    # Performance
    # ========================================
    async def get_performance_logs(self, limit: int = 50) -> SkillResult:
        """Get performance logs."""
        try:
            resp = await self._request_with_retry("GET", f"/performance?limit={limit}")
            data = resp.json()
            return SkillResult.ok(data.get("logs", data))
        except Exception as e:
            return SkillResult.fail(f"Failed to get performance logs: {e}")
    
    async def create_performance_log(
        self,
        review_period: str,
        successes: str | None = None,
        failures: str | None = None,
        improvements: str | None = None
    ) -> SkillResult:
        """Create a performance log."""
        try:
            resp = await self._request_with_retry("POST", "/performance", json={
                "review_period": review_period,
                "successes": successes,
                "failures": failures,
                "improvements": improvements
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to create performance log: {e}")
    
    # ========================================
    # Tasks
    # ========================================
    async def list_external_actors(self) -> SkillResult:
        """List owner-scoped external peers Aria may choose to collaborate with."""
        try:
            response = await self._request_with_retry("GET", "/engine/actors/principals")
            return SkillResult.ok(response.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to list external actors: {e}")

    async def create_external_actor_task(
        self,
        principal_id: str,
        request: str,
        context: dict | None = None,
        allow_aria_request: bool = False,
    ) -> SkillResult:
        """Create a task for one selected peer using only the supplied context snapshot."""
        try:
            data = {
                "principal_id": _actor_uuid_segment(principal_id),
                "request": request,
                "allow_aria_request": allow_aria_request,
            }
            if context is not None:
                data["context"] = context
            response = await self._request_with_retry("POST", "/engine/actors/tasks", json=data)
            return SkillResult.ok(response.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to create external actor task: {e}")

    async def get_external_actor_task(self, task_id: str) -> SkillResult:
        """Read one peer task started by the current verified session."""
        try:
            task_segment = _actor_uuid_segment(task_id)
            response = await self._request_with_retry("GET", f"/engine/actors/tasks/{task_segment}")
            return SkillResult.ok(response.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get external actor task: {e}")

    async def get_external_actor_events(
        self,
        task_id: str,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> SkillResult:
        """Reconnect to a task's ordered actor events after the last seen sequence."""
        try:
            task_segment = _actor_uuid_segment(task_id)
            response = await self._request_with_retry(
                "GET",
                f"/engine/actors/tasks/{task_segment}/events",
                params={"after_sequence": after_sequence, "limit": limit},
            )
            return SkillResult.ok(response.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get external actor events: {e}")

    async def cancel_external_actor_task(self, task_id: str, event_id: str) -> SkillResult:
        """Cancel only the selected peer task; this does not cancel its parent run."""
        try:
            task_segment = _actor_uuid_segment(task_id)
            response = await self._request_with_retry(
                "POST",
                f"/engine/actors/tasks/{task_segment}/cancel",
                json={"event_id": _actor_uuid_segment(event_id)},
            )
            return SkillResult.ok(response.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to cancel external actor task: {e}")

    async def get_tasks(self, status: str | None = None) -> SkillResult:
        """Get pending complex tasks."""
        try:
            url = "/tasks"
            if status:
                url += f"?status={status}"
            resp = await self._request_with_retry("GET", url)
            data = resp.json()
            return SkillResult.ok(data.get("tasks", data))
        except Exception as e:
            return SkillResult.fail(f"Failed to get tasks: {e}")
    
    async def create_task(
        self,
        task_type: str,
        description: str,
        agent_type: str,
        priority: str = "medium",
        task_id: str | None = None
    ) -> SkillResult:
        """Create a pending complex task."""
        try:
            data = {
                "task_type": task_type,
                "description": description,
                "agent_type": agent_type,
                "priority": priority
            }
            if task_id:
                data["task_id"] = task_id
            
            resp = await self._request_with_retry("POST", "/tasks", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to create task: {e}")
    
    async def update_task(
        self,
        task_id: str,
        status: str,
        result: str | None = None
    ) -> SkillResult:
        """Update a task status."""
        try:
            resp = await self._request_with_retry("PATCH", f"/tasks/{task_id}", json={
                "status": status,
                "result": result
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to update task: {e}")
    
    # ========================================
    # Schedule
    # ========================================
    async def get_schedule(self) -> SkillResult:
        """Get schedule tick status."""
        try:
            resp = await self._request_with_retry("GET", "/schedule")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get schedule: {e}")
    
    async def trigger_schedule_tick(self) -> SkillResult:
        """Trigger a manual schedule tick."""
        try:
            resp = await self._request_with_retry("POST", "/schedule/tick")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to trigger tick: {e}")
    
    async def get_jobs(self, live: bool = False) -> SkillResult:
        """Get scheduled jobs."""
        try:
            url = "/jobs/live" if live else "/jobs"
            resp = await self._request_with_retry("GET", url)
            data = resp.json()
            return SkillResult.ok(data.get("jobs", data))
        except Exception as e:
            return SkillResult.fail(f"Failed to get jobs: {e}")
    
    async def get_allowance(self) -> SkillResult:
        """Read the daily allowance of model requests (the numbers of the line in a cycle prompt)."""
        try:
            resp = await self._request_with_retry("GET", "/engine/allowance")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get the allowance: {self._failure_reason(e)}")

    async def move_allowance(
        self, action: str, requests: int | None = None, ticket_id: str | None = None, until: str | None = None,
        note: str | None = None, move_id: str | None = None, day: str | None = None,
    ) -> SkillResult:
        """Move requests inside your own share of the allowance: hold back, advance, release a move, or list a day's moves (S-276)."""
        what = f"The move of your allowance ({action})"
        try:
            if action == "list":
                resp = await self._request_with_retry("GET", "/engine/allowance/moves", params={"day": day} if day else None)
            elif action == "release":
                if not move_id:
                    return SkillResult.fail(self._not_run(
                        "move_allowance", "'release' names no move.", "give move_id: the id of the move, from the answer "
                        "that made it or from action 'list'."))
                resp = await self._request_with_retry("POST", f"/engine/allowance/moves/{move_id}/release", json={})
            else:
                body = {"kind": action, "requests": requests, "ticket_id": ticket_id, "until": until, "note": note}
                resp = await self._request_with_retry(
                    "POST", "/engine/allowance/moves", json={name: value for name, value in body.items() if value is not None})
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._not_stored(what, e) if action != "list" else
                                    f"The moves of your allowance were not read: {self._failure_reason(e)}")

    async def get_job_failures(self, hours: int | None = None, job: str | None = None, **ignored: Any) -> SkillResult:
        """Why a scheduled job failed or was skipped: the runs of the period that did not finish, with the reason (read-only)."""
        try:
            params = {name: value for name, value in (("hours", hours), ("job", job)) if value is not None}
            resp = await self._request_with_retry("GET", "/digests/job-failures", params=params)
            return SkillResult.ok(self._note_ignored(self.get_job_failures, resp.json(), ignored))
        except Exception as e:
            return SkillResult.fail(
                f"get_job_failures failed: {self._failure_reason(e)}. The last status of each job is still read "
                f"with {self._use_instead('api_client__get_jobs')}."
            )

    async def get_consent_queue(self, **ignored: Any) -> SkillResult:
        """The high-impact tool calls that were blocked and queued for the operator, with their status (read-only)."""
        try:
            resp = await self._request_with_retry("GET", "/digests/consent-queue")
            return SkillResult.ok(self._note_ignored(self.get_consent_queue, resp.json(), ignored))
        except Exception as e:
            return SkillResult.fail(f"get_consent_queue failed: {self._failure_reason(e)}. Call again later.")

    async def sync_jobs(self) -> SkillResult:
        """Sync jobs from scheduler."""
        try:
            resp = await self._request_with_retry("POST", "/jobs/sync")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to sync jobs: {e}")
    
    # ========================================
    # Agent Sessions
    # ========================================
    async def get_sessions(
        self,
        limit: int = 25,
        page: int = 1,
        status: str | None = None,
    ) -> SkillResult:
        """Get agent sessions (paginated)."""
        try:
            url = f"/sessions?limit={limit}&page={page}"
            if status:
                url += f"&status={status}"
            resp = await self._request_with_retry("GET", url)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get sessions: {e}")

    async def create_session(
        self,
        agent_id: str,
        session_type: str = "interactive",
        metadata: dict | None = None,
    ) -> SkillResult:
        """Start a new agent session."""
        try:
            resp = await self._request_with_retry("POST", "/sessions", json={
                "agent_id": agent_id,
                "session_type": session_type,
                "metadata": metadata or {},
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to create session: {e}")

    async def update_session(
        self,
        session_id: str,
        status: str | None = None,
        messages_count: int | None = None,
        tokens_used: int | None = None,
        cost_usd: float | None = None,
    ) -> SkillResult:
        """Update agent session."""
        try:
            data = {}
            if status is not None:
                data["status"] = status
            if messages_count is not None:
                data["messages_count"] = messages_count
            if tokens_used is not None:
                data["tokens_used"] = tokens_used
            if cost_usd is not None:
                data["cost_usd"] = cost_usd
            resp = await self._request_with_retry("PATCH", f"/sessions/{session_id}", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to update session: {e}")

    async def get_session_stats(self) -> SkillResult:
        """Get session statistics."""
        try:
            resp = await self._request_with_retry("GET", "/sessions/stats")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get session stats: {e}")

    # ========================================
    # Model Usage
    # ========================================
    async def get_model_usage(self, limit: int = 50, page: int = 1) -> SkillResult:
        """Get model usage records (paginated)."""
        try:
            resp = await self._request_with_retry("GET", f"/model-usage?limit={limit}&page={page}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get model usage: {e}")

    async def create_model_usage(
        self,
        model: str,
        provider: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_usd: float = 0.0,
        latency_ms: int | None = None,
        success: bool = True,
        error_message: str | None = None,
        session_id: str | None = None,
    ) -> SkillResult:
        """Log model usage."""
        try:
            data: dict[str, Any] = {
                "model": model,
                "provider": provider,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost_usd": cost_usd,
                "success": success,
            }
            if latency_ms is not None:
                data["latency_ms"] = latency_ms
            if error_message:
                data["error_message"] = error_message
            if session_id:
                data["session_id"] = session_id
            resp = await self._request_with_retry("POST", "/model-usage", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to log model usage: {e}")

    async def get_model_usage_stats(self, hours: int = 24) -> SkillResult:
        """Get model usage statistics (merged with LiteLLM data)."""
        try:
            resp = await self._request_with_retry("GET", f"/model-usage/stats?hours={hours}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get model usage stats: {e}")

    # ========================================
    # LiteLLM
    # ========================================
    async def get_litellm_models(self) -> SkillResult:
        """Get available LiteLLM models."""
        try:
            resp = await self._request_with_retry("GET", "/litellm/models")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get LiteLLM models: {e}")

    async def get_litellm_health(self) -> SkillResult:
        """Get LiteLLM health status."""
        try:
            resp = await self._request_with_retry("GET", "/litellm/health")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get LiteLLM health: {e}")

    async def get_litellm_spend(self, limit: int = 100) -> SkillResult:
        """Get LiteLLM spend logs."""
        try:
            resp = await self._request_with_retry("GET", f"/litellm/spend?limit={limit}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get LiteLLM spend: {e}")

    # ========================================
    # Provider Balances
    # ========================================
    async def get_provider_balances(self) -> SkillResult:
        """Get provider balance info (Kimi, OpenRouter, local)."""
        try:
            resp = await self._request_with_retry("GET", "/providers/balances")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get provider balances: {e}")

    # ========================================
    # Working Memory
    # ========================================
    async def remember(self, key: str, value: Any, category: str = "general",
                       importance: float = 0.5, ttl_hours: int | None = None,
                       source: str | None = None) -> SkillResult:
        """Store a working memory item."""
        try:
            resp = await self._request_with_retry("POST", "/working-memory", json={
                "key": key, "value": value, "category": category,
                "importance": importance, "ttl_hours": ttl_hours, "source": source,
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to store working memory: {e}")

    async def recall(self, key: str | None = None,
                     category: str | None = None,
                     limit: int = 25, page: int = 1) -> SkillResult:
        """Retrieve working memory items (paginated)."""
        try:
            params: dict[str, Any] = {"limit": limit, "page": page}
            if key:
                params["key"] = key
            if category:
                params["category"] = category
            resp = await self._request_with_retry("GET", "/working-memory", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to recall working memory: {e}")

    async def get_working_memory_context(self, limit: int = 20,
                                          category: str | None = None) -> SkillResult:
        """Get weighted-ranked context for LLM injection."""
        try:
            # touch_access: this read counts as an access; the route records it after it answered.
            params: dict[str, Any] = {"limit": limit, "touch_access": True}
            if category:
                params["category"] = category
            resp = await self._request_with_retry("GET", "/working-memory/context", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get working memory context: {e}")

    async def working_memory_checkpoint(self) -> SkillResult:
        """Snapshot current working memory."""
        try:
            resp = await self._request_with_retry("POST", "/working-memory/checkpoint", json={})
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to checkpoint working memory: {e}")

    async def restore_working_memory_checkpoint(self) -> SkillResult:
        """Restore from latest working memory checkpoint."""
        try:
            resp = await self._request_with_retry("GET", "/working-memory/checkpoint")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to restore checkpoint: {e}")

    async def forget_working_memory(self, item_id: str) -> SkillResult:
        """Delete a working memory item."""
        try:
            resp = await self._request_with_retry("DELETE", f"/working-memory/{item_id}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to forget working memory item: {e}")

    async def update_working_memory(self, item_id: str, **kwargs) -> SkillResult:
        """Update a working memory item."""
        try:
            resp = await self._request_with_retry("PATCH", f"/working-memory/{item_id}", json=kwargs)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to update working memory item: {e}")

    # ========================================
    # Generic / Raw
    # ========================================
    def _is_circuit_open(self) -> bool:
        return time.monotonic() < self._circuit_open_until

    def _record_success(self) -> None:
        self._consecutive_failures = 0
        self._circuit_open_until = 0.0

    def _record_failure(self) -> None:
        self._consecutive_failures += 1
        if self._consecutive_failures >= self._circuit_failure_threshold:
            self._circuit_open_until = time.monotonic() + self._circuit_reset_seconds
            self.logger.warning(
                "api_client circuit opened for %.1fs after %d failures",
                self._circuit_reset_seconds,
                self._consecutive_failures,
            )

    @staticmethod
    def _is_allowance_refusal(response) -> bool:
        return (response.status_code == 429
                and response.headers.get(ERROR_CODE_HEADER) == ALLOWANCE_REFUSED)

    async def _request_with_retry(self, method: str, path: str, **kwargs):
        if not self._client:
            raise RuntimeError("API client is not initialized")

        # Tool arguments are model-written and are interpolated into paths; httpx
        # collapses "../", which would let one tool reach another router.
        if ".." in unquote(path.split("?", 1)[0]).split("/"):
            raise ValueError(f"Unsafe API path (dot segment): {path!r}")

        if self._is_circuit_open():
            raise RuntimeError("API circuit breaker is open")

        # S-220a: every request of a turn names the agent and the session that act. The engine
        # sets them (aria_skills/turn_identity.py); a tool argument cannot.
        if identity := turn_headers():
            kwargs["headers"] = {**(kwargs.get("headers") or {}), **identity}
        # 16-R: inside a tool, the skill and the tool too. They describe the request and prove nothing.
        if origin := tool_headers():
            kwargs["headers"] = {**(kwargs.get("headers") or {}), **origin}

        attempts = max(1, self._max_retries)
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                resp = await self._client.request(method, path, **kwargs)
                if self._is_allowance_refusal(resp):
                    resp.raise_for_status()
                if (resp.status_code >= 500 or resp.status_code == 429) and attempt < attempts - 1:
                    delay = self._base_backoff_seconds * (2 ** attempt)
                    await asyncio.sleep(delay)
                    continue
                resp.raise_for_status()
                self._record_success()
                return resp
            except Exception as exc:
                last_error = exc

                # Do not retry client-side request errors (except 429 throttling).
                # These are usually validation/schema issues and should not open the
                # connectivity circuit breaker.
                if HAS_HTTPX and isinstance(exc, httpx.HTTPStatusError):
                    status = exc.response.status_code
                    if self._is_allowance_refusal(exc.response):
                        raise
                    if 400 <= status < 500 and status != 429:
                        raise

                self._record_failure()
                if attempt < attempts - 1:
                    delay = self._base_backoff_seconds * (2 ** attempt)
                    await asyncio.sleep(delay)
                    continue
                raise

        raise RuntimeError(f"request failed: {last_error}")

    @log_latency
    async def get(self, path: str, params: dict | None = None) -> SkillResult:
        """Generic GET request."""
        try:
            resp = await self._request_with_retry("GET", path, params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"GET {path} failed: {e}")
    
    @log_latency
    async def post(
        self,
        path: str,
        data: dict | None = None,
        params: dict | None = None,
        timeout: float | None = None,
    ) -> SkillResult:
        """Generic POST request."""
        try:
            kwargs: dict[str, Any] = {"json": data, "params": params}
            if timeout is not None:
                kwargs["timeout"] = timeout
            resp = await self._request_with_retry(
                "POST", path, **kwargs
            )
            return SkillResult.ok(resp.json())
        except Exception as e:
            if HAS_HTTPX and isinstance(e, httpx.HTTPStatusError) and self._is_allowance_refusal(e.response):
                try:
                    detail = e.response.json().get("detail")
                except (ValueError, AttributeError):
                    detail = None
                if not isinstance(detail, str):
                    detail = "Allowance refused"
                return SkillResult(success=False, data={"error_code": ALLOWANCE_REFUSED}, error=detail)
            return SkillResult.fail(f"POST {path} failed: {self._failure_reason(e)}")
    
    async def patch(self, path: str, data: dict | None = None) -> SkillResult:
        """Generic PATCH request."""
        try:
            resp = await self._request_with_retry("PATCH", path, json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"PATCH {path} failed: {self._failure_reason(e)}")

    async def put(self, path: str, data: dict | None = None) -> SkillResult:
        """Generic PUT request."""
        try:
            resp = await self._request_with_retry("PUT", path, json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"PUT {path} failed: {self._failure_reason(e)}")
    
    async def delete(self, path: str) -> SkillResult:
        """Generic DELETE request."""
        try:
            resp = await self._request_with_retry("DELETE", path)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"DELETE {path} failed: {self._failure_reason(e)}")

    # ── Source Read Access (E12-S124) — read-only, GET only ─────────

    @staticmethod
    def _source_error(action: str, path: str, exc: Exception) -> str:
        """Turn a /source failure into a message that says what to do next."""
        response = getattr(exc, "response", None)
        if response is None:
            return (
                f"{action} could not reach the source API ({exc}). "
                "Retry once later; do not guess file contents in the meantime."
            )
        try:
            detail = response.json().get("detail")
        except Exception:
            detail = None
        if isinstance(detail, str) and detail:
            if response.status_code == 404 and detail == "Not Found":
                # FastAPI's answer for an unknown route: the running API predates /source.
                return (
                    f"{action} failed (404): the source API is not available on the running aria-api "
                    "(it needs an operator restart). This says nothing about whether the file exists; "
                    "report it, do not retry and do not guess file contents."
                )
            if response.status_code in (401, 503):
                detail += " This is an operator-side configuration problem; report it and do not retry."
            return f"{action} failed ({response.status_code}): {detail}"
        return (
            f"{action} failed ({response.status_code}) for '{path}'. Check the arguments "
            "(path is a relative string, start_line and max_lines are integers) and call "
            "list_source on the parent directory; do not guess file contents."
        )

    async def list_source(self, path: str = "") -> SkillResult:
        """List one directory of Aria's own source code (read-only, non-recursive)."""
        try:
            resp = await self._request_with_retry("GET", "/source/tree", params={"path": path or ""})
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._source_error("list_source", path, e))

    async def read_source(self, path: str, start_line: int = 1, max_lines: int | None = None) -> SkillResult:
        """Read numbered lines of one text file of Aria's own source code (read-only).

        Without max_lines the route applies the default of the workspace catalog.
        """
        try:
            params = {"path": path or "", "start_line": int(start_line)}
            if max_lines is not None:
                params["max_lines"] = int(max_lines)
        except (TypeError, ValueError):
            return SkillResult.fail(
                "read_source: start_line and max_lines must be integers, e.g. start_line=1, max_lines=200."
            )
        try:
            resp = await self._request_with_retry("GET", "/source/file", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._source_error("read_source", path, e))

    async def workspace_search(
        self, query: str, scope: str = "both", path: str | None = None,
        where: str = "content", limit: int | None = None, **ignored: Any,
    ) -> SkillResult:
        """Find text (or file names) in the artifacts and in the readable source, in one call (read-only)."""
        try:
            params: dict = {"q": query or "", "scope": scope, "where": where}
            if path:
                params["path"] = path
            if limit is not None:
                params["limit"] = int(limit)
            resp = await self._request_with_retry("GET", "/workspace/search", params=params)
            return SkillResult.ok(self._note_ignored(self.workspace_search, resp.json(), ignored))
        except Exception as e:
            return SkillResult.fail(self._artifact_error("search workspace", e))

    async def artifact_history(
        self, category: str, filename: str, limit: int | None = None, commit: str | None = None, **ignored: Any,
    ) -> SkillResult:
        """What changed in one file of the workspace, when and by which agent; with commit, its diff (read-only)."""
        try:
            params: dict = {"category": category or "", "filename": filename or ""}
            if limit is not None:
                params["limit"] = int(limit)
            if commit:
                params["commit"] = commit
            resp = await self._request_with_retry("GET", "/workspace/history", params=params)
            return SkillResult.ok(self._note_ignored(self.artifact_history, resp.json(), ignored))
        except Exception as e:
            return SkillResult.fail(self._artifact_error("read the history of an artifact", e))

    # ── Digests (S-235) — pure reads computed by the API ───────────

    async def review_inputs(self, hours: int | None = None, **ignored: Any) -> SkillResult:
        """What a review reads, in one call: goals moved, failed jobs, proposals decided, posts (read-only)."""
        try:
            params = {"hours": int(hours)} if hours is not None else {}
            resp = await self._request_with_retry("GET", "/digests/review", params=params)
            return SkillResult.ok(self._note_ignored(self.review_inputs, resp.json(), ignored))
        except Exception as e:
            return SkillResult.fail(
                f"review_inputs failed: {self._failure_reason(e)}. The tools it replaces still work: "
                "get_goals, get_jobs, get_proposals, get_social_posts."
            )

    async def brief_inputs(self, **ignored: Any) -> SkillResult:
        """What the social brief reads, in one call: reader feedback, last posts, X budget, today's activities."""
        try:
            resp = await self._request_with_retry("GET", "/digests/brief")
            return SkillResult.ok(self._note_ignored(self.brief_inputs, resp.json(), ignored))
        except Exception as e:
            return SkillResult.fail(
                f"brief_inputs failed: {self._failure_reason(e)}. The tools it replaces still work: "
                "get_social_posts, get_memory, get_activities."
            )

    # ── Batch Operations (S-167) ────────────────────────────────────

    async def batch_get(
        self, operations: list[dict[str, Any]]
    ) -> list[SkillResult]:
        """Execute multiple GET requests concurrently.

        Args:
            operations: List of dicts with "path" and optional "params" keys.
                Example: [{"path": "/goals"}, {"path": "/activities", "params": {"limit": 5}}]

        Returns:
            List of SkillResult in the same order as the input operations.
        """
        tasks = [
            self.get(op["path"], params=op.get("params"))
            for op in operations
        ]
        return list(await asyncio.gather(*tasks, return_exceptions=False))

    async def batch_post(
        self, operations: list[dict[str, Any]]
    ) -> list[SkillResult]:
        """Execute multiple POST requests concurrently.

        Args:
            operations: List of dicts with "path" and optional "data" keys.
                Example: [{"path": "/activities", "data": {"action": "x"}}]

        Returns:
            List of SkillResult in the same order as the input operations.
        """
        tasks = [
            self.post(op["path"], data=op.get("data"))
            for op in operations
        ]
        return list(await asyncio.gather(*tasks, return_exceptions=False))

    # ── Performance logging (S-21) ──────────────────────────────────

    async def log_agent_performance(self, data: dict) -> SkillResult:
        """POST agent performance record to aria-api."""
        return await self.post("/performance", data=data)

    async def get_agent_performance(
        self, agent_id: str | None = None, limit: int = 100
    ) -> list:
        """GET agent performance records, optionally filtered by agent."""
        params: dict[str, Any] = {"limit": limit}
        if agent_id:
            params["agent_id"] = agent_id
        result = await self.get("/performance", params=params)
        if result.success:
            return result.data.get("records", []) if isinstance(result.data, dict) else []
        return []

    async def get_all_pages(self, method_name: str, **kwargs) -> SkillResult:
        """Fetch all pages of a paginated endpoint."""
        all_items: list = []
        page = 1
        while True:
            result = await getattr(self, method_name)(page=page, **kwargs)
            if not result.success:
                return result
            data = result.data
            if isinstance(data, dict):
                all_items.extend(data.get("items", []))
                if page >= data.get("pages", 1):
                    break
            else:
                all_items.extend(data if isinstance(data, list) else [])
                break
            page += 1
        return SkillResult.ok({"items": all_items, "total": len(all_items)})

    # ========================================
    # Semantic Memory (S5-01)
    # ========================================
    async def store_memory_semantic(
        self, content: str, category: str = "general",
        importance: float = 0.5, source: str = "aria",
        summary: str = None, metadata: dict | None = None, **kwargs,
    ) -> SkillResult:
        """Store a memory with vector embedding for semantic search."""
        if refused := self._unknown_arguments(self.store_memory_semantic, kwargs):
            return SkillResult.fail(refused)
        try:
            data = {
                "content": content, "category": category,
                "importance": importance, "source": source,
            }
            if summary:
                data["summary"] = summary
            if metadata:
                data["metadata"] = metadata
            resp = await self._request_with_retry("POST", "/memories/semantic", json=data)
            return self._stored_or_fail("store semantic memory", resp.json())
        except Exception as e:
            if reason := self._embedding_failure(e):
                return SkillResult.fail(
                    f"The semantic memory was NOT stored: {reason}. No copy of it was kept. Call again later."
                )
            return SkillResult.fail(self._artifact_error("store semantic memory", e))

    async def supersede_memory(
        self, memory_id: str, correction: str | None = None, superseded_by: str | None = None,
        reason: str | None = None, **kwargs,
    ) -> SkillResult:
        """Mark a semantic memory as superseded by a correction (S-155). The memory stays readable."""
        if refused := self._unknown_arguments(self.supersede_memory, kwargs):
            return SkillResult.fail(refused)
        try:
            given = {"correction": correction, "superseded_by": superseded_by, "reason": reason}
            resp = await self._request_with_retry(
                "POST", f"/memories/semantic/{memory_id}/supersede",
                json={name: value for name, value in given.items() if value})
            return SkillResult.ok(resp.json())
        except Exception as e:
            if why := self._embedding_failure(e):
                return SkillResult.fail(f"Nothing was marked and no correction was stored: {why}. Call again later.")
            return SkillResult.fail(f"Nothing was marked: {self._failure_reason(e)}")

    async def contest_memory_mark(self, memory_id: str, evidence: str, **kwargs) -> SkillResult:
        """Contest the superseded mark on a semantic memory, with evidence (S-155). The mark stays, contested."""
        if refused := self._unknown_arguments(self.contest_memory_mark, kwargs):
            return SkillResult.fail(refused)
        try:
            resp = await self._request_with_retry(
                "POST", f"/memories/semantic/{memory_id}/contest", json={"evidence": evidence})
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"The contest was not recorded: {self._failure_reason(e)}")

    async def manage_memory_weight(
        self, memory_id: str, action: str, weight: float | None = None,
        reason: str | None = None, **kwargs,
    ) -> SkillResult:
        """Inspect, set or reset a semantic-memory weight without changing its base importance."""
        if refused := self._unknown_arguments(self.manage_memory_weight, kwargs):
            return SkillResult.fail(refused)
        if action not in {"inspect", "set", "reset"}:
            return SkillResult.fail("Action must be inspect, set or reset.")
        if action == "set" and weight is None:
            return SkillResult.fail("Set requires a weight between 0 and 1.")
        if action != "set" and weight is not None:
            return SkillResult.fail("Only set accepts a weight.")
        if action != "inspect" and (not isinstance(reason, str) or not reason.strip()):
            return SkillResult.fail("Set and reset require a reason.")
        try:
            path = f"/memories/semantic/{memory_id}/weight"
            if action == "inspect":
                response = await self._request_with_retry("GET", path)
            else:
                response = await self._request_with_retry("POST", path, json={
                    "weight": weight if action == "set" else None,
                    "reason": reason, "request_id": str(uuid.uuid4()),
                })
            return SkillResult.ok(response.json())
        except Exception as e:
            return SkillResult.fail(f"The memory weight was not changed: {self._failure_reason(e)}")

    # ── Directions: the lines all her sessions share (aria_engine/directions.py) ──

    async def _directions_answer(self, request) -> SkillResult:
        try:
            return SkillResult.ok((await request).json())
        except Exception as e:
            return SkillResult.fail(f"The list of directions: {self._failure_reason(e)}")

    async def note_direction(
        self, text: str, replaces: list[str] | None = None, ends_on: str | None = None, **kwargs,
    ) -> SkillResult:
        """Note one sentence the owner said in this chat, for all sessions. The API checks that he started the turn."""
        if refused := self._unknown_arguments(self.note_direction, kwargs):
            return SkillResult.fail(refused)
        return await self._directions_answer(self._request_with_retry("POST", "/directions", json={
            "kind": "direction", "text": text, "replaces": replaces or [], "ends_on": ends_on or None}))

    async def note_intention(self, text: str, replaces: list[str] | None = None, **kwargs) -> SkillResult:
        """Keep one line of her own for her other sessions: an intention or an open question."""
        if refused := self._unknown_arguments(self.note_intention, kwargs):
            return SkillResult.fail(refused)
        return await self._directions_answer(self._request_with_retry("POST", "/directions", json={
            "kind": "own", "text": text, "replaces": replaces or []}))

    async def list_directions(self) -> SkillResult:
        """The lines in force that this session reads, the owner's and her own apart, with their ids."""
        return await self._directions_answer(self._request_with_retry("GET", "/directions"))

    async def withdraw_direction(self, line_id: str, **kwargs) -> SkillResult:
        """Stop sending a line: the owner's from his own chat, her own from any session that reads it."""
        if refused := self._unknown_arguments(self.withdraw_direction, kwargs):
            return SkillResult.fail(refused)
        try:
            line_id = str(uuid.UUID(str(line_id)))
        except ValueError:
            return SkillResult.fail("line_id is the id of a line: read it with list_directions.")
        return await self._directions_answer(self._request_with_retry("POST", f"/directions/{line_id}/withdraw"))

    async def get_recall_log(
        self, limit: int = 20, session_id: str | None = None, kind: str | None = None,
    ) -> SkillResult:
        """What recall sent into recent turns (S-156): ids and similarities, never text."""
        try:
            params: dict[str, Any] = {"limit": limit}
            if session_id:
                params["session_id"] = session_id
            if kind:
                params["kind"] = kind
            resp = await self._request_with_retry("GET", "/recall-log", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to read the recall log: {self._failure_reason(e)}")

    # ========================================
    # Sentiment Events (S-47)
    # ========================================
    async def store_sentiment_event(
        self, message: str, session_id: str = None,
        external_session_id: str = None, agent_id: str = None,
        source_channel: str = None, store_semantic: bool = True,
        metadata: dict | None = None,
    ) -> SkillResult:
        """Analyze and persist sentiment for a user message via /analysis/sentiment/reply."""
        try:
            data: dict[str, Any] = {
                "message": message,
                "store_semantic": store_semantic,
            }
            if session_id:
                data["session_id"] = session_id
            if external_session_id:
                data["external_session_id"] = external_session_id
            if agent_id:
                data["agent_id"] = agent_id
            if source_channel:
                data["source_channel"] = source_channel
            if metadata:
                data["metadata"] = metadata
            resp = await self._request_with_retry("POST", "/analysis/sentiment/reply", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to store sentiment event: {e}")

    async def search_memories_semantic(
        self, query: str, limit: int = 5,
        category: str = None, min_importance: float = 0.0,
    ) -> SkillResult:
        """Search memories by semantic similarity."""
        try:
            # touch_access: this search counts as an access; the route records it after it answered.
            params: dict[str, Any] = {"query": query, "limit": limit, "touch_access": True}
            if category:
                params["category"] = category
            if min_importance > 0:
                params["min_importance"] = min_importance
            resp = await self._request_with_retry("GET", "/memories/search", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            if reason := self._embedding_failure(e):
                return SkillResult.fail(f"Semantic search was not run: {reason}")
            return SkillResult.fail(f"Failed to search semantic memories: {e}")

    async def search_memories_by_vector(
        self, embedding: list[float], limit: int = 5, category: str = None,
    ) -> SkillResult:
        """Search memories by a vector the caller already holds (the sentiment classifier, S-241)."""
        try:
            body: dict[str, Any] = {"embedding": embedding, "limit": limit}
            if category:
                body["category"] = category
            resp = await self._request_with_retry("POST", "/memories/search-by-vector", json=body)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to search memories by vector: {e}")

    async def search_memories_text(
        self, query: str, limit: int = 10,
        types: str = "kv", category: str | None = None,
    ) -> SkillResult:
        """Text search over the memory stores (GET /memory-search); by default the key-value store, by words."""
        try:
            params: dict[str, Any] = {"query": query, "limit": limit, "types": types}
            if category:
                params["category"] = category
            resp = await self._request_with_retry("GET", "/memory-search", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to search memories by text: {self._failure_reason(e)}")

    async def search_archived_conversations(
        self, query: str, limit: int = 10,
        role: str | None = None,
        session_type: str | None = None,
    ) -> SkillResult:
        """Search archived conversation messages by text content.

        Queries chat_messages_archive for past conversations that match
        the query string.  Returns matching messages with session context.
        """
        try:
            params: dict[str, Any] = {"query": query, "limit": limit}
            if role:
                params["role"] = role
            if session_type:
                params["session_type"] = session_type
            resp = await self._request_with_retry(
                "GET", "/archive-search", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to search archived conversations: {e}")

    async def search_archived_conversations_semantic(
        self, query: str, limit: int = 10, role: str | None = None,
    ) -> SkillResult:
        """Search locally embedded archived messages by meaning."""
        try:
            params: dict[str, Any] = {"query": query, "limit": limit}
            if role:
                params["role"] = role
            response = await self._request_with_retry("GET", "/archive-semantic-search", params=params)
            return SkillResult.ok(response.json())
        except Exception as e:
            return SkillResult.fail(f"Archive semantic search failed: {self._failure_reason(e)}")

    async def list_semantic_memories(
        self, category: str = None, source: str = None,
        limit: int = 50, page: int = 1,
        min_importance: float = 0.0,
    ) -> SkillResult:
        """List semantic memories with optional category/source filter (no embedding query needed)."""
        try:
            params: dict[str, Any] = {"limit": limit, "page": page}
            if category:
                params["category"] = category
            if source:
                params["source"] = source
            if min_importance > 0:
                params["min_importance"] = min_importance
            resp = await self._request_with_retry("GET", "/memories/semantic", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to list semantic memories: {e}")

    async def summarize_session(self, hours_back: int = 24) -> SkillResult:
        """Summarize recent session into episodic memory."""
        try:
            resp = await self._request_with_retry("POST", 
                "/memories/summarize-session", json={"hours_back": hours_back}
            )
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to summarize session: {e}")

    # ========================================
    # Memory Bridge / Seed (analysis)
    # ========================================
    async def seed_memories(
        self, limit: int = 100, skip_existing: bool | None = True, **kwargs,
    ) -> SkillResult:
        """Backfill semantic_memories from recent activities, thoughts, and archived session summaries.

        Calls POST /analysis/seed-memories which generates embeddings via
        LiteLLM and stores them in pgvector for pattern recognition,
        sentiment analysis, and semantic search.

        S-153: an item already stored is never stored again. ``skip_existing`` is still
        accepted and no longer switches that off; with false the answer says so in ``note``.

        S-163: an activity is stored by its outcome; a bare label and a tool call printed as
        text are not stored; the answer then counts by reason, in ``not_stored``, what it did not store.
        """
        if refused := self._unknown_arguments(self.seed_memories, kwargs):
            return SkillResult.fail(refused)
        try:
            params: dict[str, Any] = {"limit": limit}
            if skip_existing is not None:
                params["skip_existing"] = skip_existing
            resp = await self._request_with_retry("POST", 
                "/analysis/seed-memories",
                params=params,
            )
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to seed memories: {e}")

    async def ingest_souvenirs(
        self, max_files: int | None = None, timeout_seconds: float | None = None,
    ) -> SkillResult:
        """Index new and changed files of aria_souvenirs/ into semantic memory, whole and in chunks (S-159).

        Calls POST /memories/ingest-souvenirs. A file of a held folder is never indexed
        (aria_souvenirs/ingest_include.yaml). ``max_files`` bounds the files of one call. One pass
        runs at a time: a call made while one runs answers ``already_running``.
        """
        params = {"max_files": max_files} if max_files is not None else None
        return await self.post("/memories/ingest-souvenirs", params=params, timeout=timeout_seconds)

    async def detect_patterns(
        self, category: str = None, limit: int = None, memories: list | None = None,
        min_confidence: float | None = None, store: bool | None = None,
    ) -> SkillResult:
        """Have the API find what recurs in what happened, and keep it in the findings store (15-P).

        Calls POST /analysis/patterns/detect, which reads the tickets and their events, the runs of
        jobs, the tool calls and the memories. ``category``, ``limit`` and ``memories`` change what
        the subject detector reads: its subjects are then answered and not kept. Nothing is
        written to semantic memory.
        """
        try:
            data: dict[str, Any] = {}
            if category:
                data["category"] = category
            if limit:
                data["limit"] = limit
            if memories:
                data["memories"] = memories
            if min_confidence is not None:
                data["min_confidence"] = min_confidence
            if store is not None:
                data["store"] = store
            resp = await self._request_with_retry("POST", "/analysis/patterns/detect", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to detect patterns: {e}")

    async def get_memory_stats(self) -> SkillResult:
        """Get statistics about semantic memories (counts, categories, sources)."""
        try:
            resp = await self._request_with_retry("GET", "/memories/semantic/stats")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get memory stats: {e}")

    # ========================================
    # Lessons Learned (S5-02)
    # ========================================
    async def record_lesson(
        self, error_pattern: str, error_type: str,
        resolution: str, skill_name: str = None,
        context: dict | None = None,
    ) -> SkillResult:
        """Record a lesson learned from an error."""
        try:
            data = {
                "error_pattern": error_pattern, "error_type": error_type,
                "resolution": resolution,
            }
            if skill_name:
                data["skill_name"] = skill_name
            if context:
                data["context"] = context
            resp = await self._request_with_retry("POST", "/lessons", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to record lesson: {e}")

    async def check_known_errors(
        self, error_type: str = None, skill_name: str = None,
    ) -> SkillResult:
        """Check if a known resolution exists for an error type."""
        try:
            params: dict[str, Any] = {}
            if error_type:
                params["error_type"] = error_type
            if skill_name:
                params["skill_name"] = skill_name
            resp = await self._request_with_retry("GET", "/lessons/check", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to check known errors: {e}")

    async def derive_lessons(self, days: int | None = None, **ignored: Any) -> SkillResult:
        """Have the API count the repeated failures of the stored events into lessons (no model call)."""
        try:
            params = {"days": int(days)} if days is not None else {}
            resp = await self._request_with_retry("POST", "/lessons/derive", params=params)
            return SkillResult.ok(self._note_ignored(self.derive_lessons, resp.json(), ignored))
        except Exception as e:
            return SkillResult.fail(
                f"Failed to derive lessons: {self._failure_reason(e)}. Nothing was guessed; "
                "get_lessons still lists what is stored."
            )

    async def get_lessons(self, page: int = 1, per_page: int = 25) -> SkillResult:
        """List lessons learned."""
        try:
            resp = await self._request_with_retry("GET", 
                "/lessons", params={"page": page, "per_page": per_page}
            )
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get lessons: {e}")

    # ========================================
    # Improvement Proposals (S5-06)
    # ========================================
    async def propose_improvement(
        self, title: str, description: str, category: str = "general",
        risk_level: str = "low", file_path: str = None,
        current_code: str = None, proposed_code: str = None,
        rationale: str = "",
    ) -> SkillResult:
        """Submit an improvement proposal."""
        try:
            data: dict[str, Any] = {
                "title": title, "description": description,
                "category": category, "risk_level": risk_level,
                "rationale": rationale,
            }
            if file_path:
                data["file_path"] = file_path
            if current_code is not None:
                data["current_code"] = current_code
            if proposed_code is not None:
                data["proposed_code"] = proposed_code
            resp = await self._request_with_retry("POST", "/proposals", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to propose improvement: {e}")

    async def get_proposals(
        self, status: str = None, page: int = 1, limit: int | None = None, lean: bool = False,
        **ignored: Any,
    ) -> SkillResult:
        """List improvement proposals. `limit` is the page size; omitted, the route's default applies.

        `lean` asks for the short rows: title, status, dates, the decision and the outcome, no bodies.
        """
        try:
            params: dict[str, Any] = {"page": page}
            if limit is not None:
                params["per_page"] = int(limit)
            if status:
                params["status"] = status
            if str(lean).strip().lower() in ("true", "1", "yes"):  # a model may send the word
                params["lean"] = "true"
            resp = await self._request_with_retry("GET", "/proposals", params=params)
            return SkillResult.ok(self._note_ignored(self.get_proposals, resp.json(), ignored))
        except Exception as e:
            return SkillResult.fail(f"Failed to get proposals: {e}")

    async def get_proposal(self, proposal_id: str) -> SkillResult:
        """Get a single improvement proposal by ID."""
        try:
            resp = await self._request_with_retry("GET", f"/proposals/{proposal_id}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get proposal: {e}")

    async def review_proposal(
        self,
        proposal_id: str,
        status: str,
        reviewed_by: str = "aria",
    ) -> SkillResult:
        """Review a proposal with status approved/rejected/implemented."""
        if status not in ("approved", "rejected", "implemented"):
            return SkillResult.fail("status must be approved, rejected, or implemented")
        try:
            resp = await self._request_with_retry("PATCH", 
                f"/proposals/{proposal_id}",
                json={"status": status, "reviewed_by": reviewed_by},
            )
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to review proposal: {e}")

    async def mark_proposal_implemented(
        self,
        proposal_id: str,
        reviewed_by: str = "aria",
    ) -> SkillResult:
        """Mark an approved proposal as implemented."""
        return await self.review_proposal(
            proposal_id=proposal_id,
            status="implemented",
            reviewed_by=reviewed_by,
        )

    # ========================================
    # Skill Invocations (S5-07)
    # ========================================
    async def record_invocation(
        self, skill_name: str, tool_name: str,
        duration_ms: int = 0, success: bool = True,
        error_type: str = None, tokens_used: int = None,
        model_used: str = None, result_count: int | None = None,
    ) -> SkillResult:
        """Record a skill invocation for observability."""
        try:
            data: dict[str, Any] = {
                "skill_name": skill_name, "tool_name": tool_name,
                "duration_ms": duration_ms, "success": success,
            }
            if error_type:
                data["error_type"] = error_type
            if tokens_used is not None:
                data["tokens_used"] = tokens_used
            if model_used:
                data["model_used"] = model_used
            if result_count is not None:
                data["result_count"] = result_count
            resp = await self._request_with_retry("POST", "/skills/invocations", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to record invocation: {e}")

    async def get_skill_stats(self, hours: int = 24) -> SkillResult:
        """Get skill performance stats."""
        try:
            resp = await self._request_with_retry("GET", "/skills/stats", params={"hours": hours})
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get skill stats: {e}")

    # ── File Artifacts (aria_memories) ──────────────────────────────────────

    @staticmethod
    def _artifact_error(action: str, exc: Exception, hint: str = "") -> str:
        """Failure text for an artifact call, including the API's ``detail``.

        str(httpx.HTTPStatusError) names only the status and the URL, so the
        reason the API gave (and the next step) would never reach the caller.
        ``hint`` is appended to a 404 that does not already list alternatives.
        """
        response = getattr(exc, "response", None)
        detail = None
        if response is not None:
            try:
                detail = response.json().get("detail")
            except Exception:
                detail = None
        if not (isinstance(detail, str) and detail):
            return f"Failed to {action}: {exc}"
        message = f"Failed to {action} ({response.status_code}): {detail}"
        if hint and response.status_code == 404 and "use one of" not in detail:
            message = f"{message.rstrip('.')}. {hint}"
        return message

    async def write_artifact(
        self,
        content: str,
        filename: str,
        category: str = "memory",
        subfolder: str | None = None,
        mode: str | None = None,
        ticket_id: str | None = None,
        encoding: str | None = None,
    ) -> SkillResult:
        """Write a file artifact (diary, plan, research, draft, etc.) to persistent storage in aria_memories/.

        The returned ``path`` and ``filename`` are canonical; log those, not the arguments. The answer
        is a receipt of the file on disk (size in bytes, lines, sha256, head): no read-back is needed.
        mode: 'create' refuses to overwrite, 'append' adds to the end; without it the file is overwritten.
        ticket_id: the file goes into the folder of that ticket or goal and category is not used;
        filename='result.md' there is the one document the operator reads.
        encoding: 'base64' when another skill hands over a file as it is; the manifest does not offer it.
        """
        try:
            data: dict = {"content": content, "filename": filename, "category": category}
            if encoding:
                data["encoding"] = encoding
            if subfolder:
                data["subfolder"] = subfolder
            if mode:
                data["mode"] = mode
            if ticket_id:
                data["ticket_id"] = ticket_id
            resp = await self._request_with_retry("POST", "/artifacts", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("write artifact", e))

    async def read_artifact(
        self, category: str, filename: str, subfolder: str | None = None,
        offset: int | None = None, limit: int | None = None,
        start_line: int | None = None, max_lines: int | None = None, tail: int | None = None,
        **ignored: Any,
    ) -> SkillResult:
        """Read a file artifact from aria_memories/<category>/[<subfolder>/]<filename>.

        offset and limit (characters) read one part of a long file; the answer then carries
        total_chars and next_offset. start_line, max_lines and tail read by lines; the answer
        then carries total_lines and next_start_line. Without them the whole file is returned, as before.
        """
        try:
            if subfolder:
                filename = f"{subfolder.strip('/')}/{filename.lstrip('/')}"
            ranges = (("offset", offset), ("limit", limit), ("start_line", start_line),
                      ("max_lines", max_lines), ("tail", tail))
            params = {k: int(v) for k, v in ranges if v is not None}
            # No params keyword at all for a plain read: the request is the one sent today.
            resp = await self._request_with_retry(
                "GET", f"/artifacts/{category}/{filename}", **({"params": params} if params else {})
            )
            return SkillResult.ok(self._note_ignored(self.read_artifact, resp.json(), ignored))
        except Exception as e:
            if getattr(getattr(e, "response", None), "status_code", None) == 422:
                # The read route validates nothing but the range.
                return SkillResult.fail(
                    "Failed to read artifact (422): offset must be 0 or more and limit 1 or more, "
                    "both in characters; start_line, max_lines and tail must be 1 or more, in lines. "
                    "Omit both kinds of range to get the whole file."
                )
            # Search hint: the file's base name up to its date stamp, so a guessed
            # date or time does not hide the files that do exist.
            import re
            stem = str(filename).rsplit("/", 1)[-1].rsplit(".", 1)[0]
            prefix = re.split(r"[_-]?\d{4}[-_]?\d{2}", stem, maxsplit=1)[0]
            if len(prefix) < 3:
                prefix = stem
            hint = (
                f"Call api_client__list_artifacts(category='{category}', pattern='*{prefix}*') "
                "and pass a returned `filename` to api_client__read_artifact unchanged. "
                "Do not guess filenames."
            )
            return SkillResult.fail(self._artifact_error("read artifact", e, hint))

    async def read_artifact_by_path(self, path: str) -> SkillResult:
        """Read an artifact using canonical list_artifacts path, e.g. memory/logs/file.json.

        Use this when you have a full relative path returned by list_artifacts
        (e.g. ``memory/logs/work_cycle_2026-02-27_0416.json``) and want a safe
        read without manually splitting category from nested filename.
        """
        try:
            clean = path.strip("/")
            if "/" not in clean:
                return SkillResult.fail(
                    f"Path must include category and filename, got: '{path}'"
                )
            category, filename = clean.split("/", 1)
            return await self.read_artifact(category=category, filename=filename)
        except Exception as e:
            return SkillResult.fail(f"Failed to read artifact by path: {e}")

    async def list_artifacts(
        self,
        category: str | None = None,
        pattern: str | None = None,
        limit: int | None = None,
        sort: str | None = None,
    ) -> SkillResult:
        """List file artifacts in aria_memories/; limit and order default to the catalog's (newest first)."""
        try:
            from aria_models.workspace import value as workspace_value

            default = workspace_value("artifacts", "listing", "tool")
            params: dict = {"limit": limit or default["limit"], "sort": sort or default["sort"]}
            if category:
                params["category"] = category
            if pattern:
                params["pattern"] = pattern
            resp = await self._request_with_retry("GET", "/artifacts", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("list artifacts", e))

    async def delete_artifact(self, category: str, filename: str) -> SkillResult:
        """Delete a file artifact from aria_memories/<category>/<filename>."""
        try:
            resp = await self._request_with_retry("DELETE", f"/artifacts/{category}/{filename}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("delete artifact", e))

    async def archive_artifact(
        self, category: str, filename: str, reason: str | None = None, undo: bool = False,
    ) -> SkillResult:
        """Move one working file to archive/<YYYY-MM>/; undo=True with the same category and filename moves it back."""
        try:
            data: dict = {"category": category, "filename": filename}
            if reason:
                data["reason"] = reason
            if undo:
                data["undo"] = True
            resp = await self._request_with_retry("POST", "/artifacts/archive", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("archive artifact", e))

    async def mark_artifact(self, path: str, mark: str) -> SkillResult:
        """Mark a file of aria_memories/, or every file below a folder, as 'keep' or 'scratch'."""
        try:
            resp = await self._request_with_retry("PUT", "/artifact-index/mark", json={"path": path, "mark": mark})
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("mark artifact", e))

    async def get_artifact_index(self, prefix: str = "", limit: int = 0) -> SkillResult:
        """Files, bytes and marks per category; with a limit, the index rows at or below ``prefix``."""
        try:
            resp = await self._request_with_retry("GET", "/artifact-index", params={"prefix": prefix, "limit": limit})
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("read the artifact index", e))

    # ========================================
    # Convenience Aliases & CRUD Shortcuts (S-112)
    # ========================================

    # -- Goals ---------------------------------------------------------------

    async def get_goal(self, goal_id: str) -> SkillResult:
        """Get a single goal by ID."""
        try:
            resp = await self._request_with_retry("GET", f"/goals/{goal_id}")
            if resp.status_code == 404:
                return SkillResult.fail(f"Goal not found: {goal_id}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get goal: {e}")

    async def list_goals(
        self, limit: int = 25, page: int = 1, status: str | None = None
    ) -> SkillResult:
        """List goals (alias for get_goals)."""
        return await self.get_goals(limit=limit, page=page, status=status)

    # -- Activities ----------------------------------------------------------

    async def list_activities(self, limit: int = 50, page: int = 1) -> SkillResult:
        """List activities (alias for get_activities)."""
        return await self.get_activities(limit=limit, page=page)

    # -- Agents --------------------------------------------------------------

    async def list_agents(self, limit: int = 50, page: int = 1) -> SkillResult:
        """List registered agents. The route answers the whole list: limit and page are applied here."""
        try:
            resp = await self._request_with_retry("GET", "/agents/db")
            agents = resp.json()
            first = (max(page, 1) - 1) * limit
            return SkillResult.ok(agents[first:first + limit] if isinstance(agents, list) else agents)
        except Exception as e:
            return SkillResult.fail(f"Failed to list agents: {e}")

    async def get_agent(self, agent_id: str) -> SkillResult:
        """Get agent details by ID."""
        try:
            resp = await self._request_with_retry("GET", f"/agents/db/{agent_id}")
            if resp.status_code == 404:
                return SkillResult.fail(f"Agent not found: {agent_id}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get agent: {e}")

    async def spawn_agent(
        self,
        agent_type: str,
        config: dict | None = None,
        name: str | None = None,
    ) -> SkillResult:
        """Not available: no route spawns an agent for the client. Answers with the tool that starts a session."""
        start = self._use_instead("agent_manager__spawn_agent", agent_type=str(agent_type)[:80])
        return SkillResult.fail(self._not_run(
            "spawn_agent", "the API has no route that spawns an agent for the client.",
            f"start an agent session with {start}.",
        ))

    async def terminate_agent(self, agent_id: str) -> SkillResult:
        """Not available: no route terminates an agent. Answers with the tool that ends an agent's session."""
        end = self._use_instead("agent_manager__terminate_agent", session_id="<session id>")
        return SkillResult.fail(self._not_run(
            "terminate_agent", "the API has no route that terminates an agent.",
            f"end an agent's session with {end}.",
        ))

    # -- Knowledge Graph convenience -----------------------------------------

    async def kg_add_entity(
        self,
        name: str,
        entity_type: str,
        properties: dict | None = None,
    ) -> SkillResult:
        """Add a knowledge-graph entity (alias for create_entity)."""
        return await self.create_entity(
            name=name, entity_type=entity_type, properties=properties,
        )

    async def kg_add_relation(
        self,
        from_entity: str,
        to_entity: str,
        relation_type: str,
        properties: dict | None = None,
    ) -> SkillResult:
        """Add a knowledge-graph relation (alias for create_relation)."""
        return await self.create_relation(
            from_entity=from_entity,
            to_entity=to_entity,
            relation_type=relation_type,
            properties=properties,
        )

    async def kg_query(
        self,
        entity_name: str | None = None,
        entity_type: str | None = None,
        relation_type: str | None = None,
        depth: int = 2,
        refresh: bool = False,
    ) -> SkillResult:
        """Query the knowledge graph.

        When *entity_name* is provided a BFS traversal is performed.
        Otherwise entities are listed by *entity_type*.
        """
        if entity_name:
            return await self.kg_traverse(
                start=entity_name,
                relation_type=relation_type,
                max_depth=depth,
                refresh=refresh,
            )
        return await self.get_entities(entity_type=entity_type, relation_type=relation_type)

    async def kg_get_entity(
        self,
        name: str,
        entity_type: str | None = None,
        refresh: bool = False,
    ) -> SkillResult:
        """Get a single knowledge-graph entity by name."""
        try:
            params: dict[str, Any] = {"q": name, "limit": 1}
            if entity_type:
                params["entity_type"] = entity_type
            if refresh:
                params["refresh"] = True
            resp = await self._request_with_retry("GET", "/knowledge-graph/kg-search", params=params)
            data = resp.json()
            if data.get("error"):
                return SkillResult.fail(f"Failed to get KG entity: {data['error']}")
            results = data["results"]
            if results:
                entity = dict(results[0])
                if "_cache" in data:
                    entity["_cache"] = data["_cache"]
                return SkillResult.ok(entity)
            return SkillResult.fail(f"Entity not found: {name}")
        except Exception as e:
            return SkillResult.fail(f"Failed to get KG entity: {e}")

    # -- Schedule CRUD -------------------------------------------------------

    async def create_job(self, job: dict) -> SkillResult:
        """Not available: the schedule is the operator's. Answers with the tools that read it and ask for a job."""
        return SkillResult.fail(self._schedule_not_changed("create_job"))

    async def get_job(self, job_id: str) -> SkillResult:
        """Get a scheduled job by ID."""
        try:
            resp = await self._request_with_retry("GET", f"/jobs/{job_id}")
            if resp.status_code == 404:
                return SkillResult.fail(f"Job not found: {job_id}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get job: {e}")

    async def list_jobs(
        self, enabled: bool | None = None, due: bool = False,
    ) -> SkillResult:
        """List scheduled jobs with optional filters."""
        try:
            params: dict[str, Any] = {}
            if enabled is not None:
                params["enabled"] = enabled
            if due:
                params["due"] = True
            resp = await self._request_with_retry("GET", "/schedule", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to list jobs: {e}")

    async def update_job(self, job_id: str, data: dict) -> SkillResult:
        """Not available: the schedule is the operator's. Answers with the tools that read it and ask for a change."""
        return SkillResult.fail(self._schedule_not_changed("update_job"))

    async def delete_job(self, job_id: str) -> SkillResult:
        """Not available: the schedule is the operator's. Answers with the tools that read it and ask for a change."""
        return SkillResult.fail(self._schedule_not_changed("delete_job"))

    # -- Working Memory convenience ------------------------------------------

    async def checkpoint(self) -> SkillResult:
        """Snapshot working memory (alias for working_memory_checkpoint)."""
        return await self.working_memory_checkpoint()

    async def forget(self, item_id: str) -> SkillResult:
        """Forget a working memory item (alias for forget_working_memory)."""
        return await self.forget_working_memory(item_id)

    # -- Performance convenience ---------------------------------------------

    async def log_review(
        self,
        period: str,
        successes: str | None = None,
        failures: str | None = None,
        improvements: str | None = None,
    ) -> SkillResult:
        """Log a performance review."""
        try:
            resp = await self._request_with_retry("POST", "/performance", json={
                "review_period": period,
                "successes": successes,
                "failures": failures,
                "improvements": improvements,
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to log review: {e}")

    async def get_reviews(self, limit: int = 25) -> SkillResult:
        """Get performance reviews."""
        try:
            resp = await self._request_with_retry("GET", "/performance", params={"limit": limit})
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to get reviews: {e}")

    # -- Sprint convenience --------------------------------------------------

    async def sprint_status(self, sprint: str = "current") -> SkillResult:
        """Get sprint status (alias for get_sprint_summary)."""
        return await self.get_sprint_summary(sprint=sprint)

    async def sprint_plan(
        self, sprint_name: str, goal_ids: list[str],
    ) -> SkillResult:
        """Assign goals to a sprint (batch update)."""
        results: list[dict] = []
        for gid in goal_ids:
            try:
                resp = await self._request_with_retry("PATCH", f"/goals/{gid}", json={
                    "sprint": sprint_name,
                    "board_column": "todo",
                })
                results.append({"goal_id": gid, "success": True})
            except Exception as e:
                results.append({"goal_id": gid, "success": False, "error": str(e)})
        return SkillResult.ok({"sprint": sprint_name, "assigned": results})

    async def update_sprint(
        self, goal_id: str, board_column: str, position: int = 0,
    ) -> SkillResult:
        """Move a goal within a sprint board (alias for move_goal)."""
        return await self.move_goal(
            goal_id=goal_id, board_column=board_column, position=position,
        )

    # -- Hourly Goals convenience --------------------------------------------

    async def set_hourly_goal(
        self,
        hour: int,
        goal: str,
        priority: str = "normal",
    ) -> SkillResult:
        """Set an hourly goal."""
        try:
            resp = await self._request_with_retry("POST", "/hourly-goals", json={
                "hour_slot": hour,
                "goal_type": priority,
                "description": goal,
                "status": "pending",
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to set hourly goal: {e}")

    async def complete_hourly_goal(self, goal_id: str) -> SkillResult:
        """Mark an hourly goal as completed."""
        try:
            resp = await self._request_with_retry("PATCH", f"/hourly-goals/{goal_id}", json={
                "status": "completed",
            })
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to complete hourly goal: {e}")

    # -- Social CRUD completions ---------------------------------------------

    async def update_social_post(
        self, post_id: str, data: dict,
    ) -> SkillResult:
        """Update a social post."""
        try:
            resp = await self._request_with_retry("PATCH", f"/social/{post_id}", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to update social post: {e}")

    async def delete_social_post(self, post_id: str) -> SkillResult:
        """Delete a social post."""
        try:
            resp = await self._request_with_retry("DELETE", f"/social/{post_id}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to delete social post: {e}")


# Singleton instance for convenience
_client: AriaAPIClient | None = None


async def get_api_client() -> AriaAPIClient:
    """Get or create the API client singleton."""
    global _client
    if _client is None:
        config = SkillConfig(name="api_client", config={})
        _client = AriaAPIClient(config)
        await _client.initialize()
    return _client
