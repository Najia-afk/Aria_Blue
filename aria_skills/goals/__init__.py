# aria_skills/goals.py
"""
Goal and task management skill.

Handles goal creation, scheduling, and tracking.
Persists via REST API (TICKET-12: eliminate in-memory stubs).
"""
from datetime import date, datetime, timezone
from typing import Any

from aria_skills.api_client import AriaAPIClient, get_api_client
from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus, logged_method
from aria_skills.registry import SkillRegistry


@SkillRegistry.register
class GoalSchedulerSkill(BaseSkill):
    """
    Goal and task scheduling.
    
    Config:
        max_active_goals: Maximum concurrent active goals
        default_priority: Default priority level (1-5)
    """

    # S-250: why the two subtask tools answer before any request.
    _NO_SUBTASKS = "the API has no route and no table for subtasks of a goal."
    
    def __init__(self, config: SkillConfig):
        super().__init__(config)
        self._goals: dict[str, dict] = {}  # goals the API confirmed, kept for reads in this process
        self._goal_counter = 0
        self._api = None
    
    @property
    def name(self) -> str:
        return "goals"
    
    async def initialize(self) -> bool:
        """Initialize goal scheduler."""
        self._max_active = self.config.config.get("max_active_goals", 10)
        self._default_priority = self.config.config.get("default_priority", 3)
        self._api = await get_api_client()
        self._status = SkillStatus.AVAILABLE
        self.logger.info("Goal scheduler initialized (API-backed)")
        return True
    
    async def close(self):
        """Cleanup (shared API client is managed by api_client module)."""
        self._api = None
    
    async def health_check(self) -> SkillStatus:
        """Check scheduler availability."""
        return self._status
    
    @logged_method()
    async def create_goal(
        self,
        title: str,
        description: str = "",
        priority: int | None = None,
        due_date: date | datetime | str | None = None,
        parent_id: str | None = None,
        tags: list[str] | None = None,
        **kwargs,
    ) -> SkillResult:
        """
        Create a new goal.
        
        Args:
            title: Goal title
            description: Detailed description
            priority: 1-5 (1 is highest)
            due_date: ISO date/datetime accepted by datetime.fromisoformat (including Z),
                or a Python date/datetime. Naive values remain naive.
            parent_id: Not stored (a goal has no parent link); a call that passes it is refused
            tags: Optional categorization tags
            
        Returns:
            SkillResult with goal data
        """
        # S-284: a goal has no parent link and no field for an unknown argument; neither is dropped unseen.
        if parent_id:
            return SkillResult.fail(
                "create_goal was not run and nothing was written: a goal has no parent link, so parent_id "
                "cannot be stored. Call again without parent_id and name the parent goal in the description or in tags."
            )
        if refused := AriaAPIClient._unknown_arguments(self.create_goal, kwargs):
            return SkillResult.fail(refused)

        if due_date is None or due_date == "":
            deadline = None
        elif isinstance(due_date, date):
            deadline = due_date.isoformat()
        elif isinstance(due_date, str):
            try:
                datetime.fromisoformat(due_date.replace("Z", "+00:00"))
            except ValueError:
                return SkillResult.fail("create_goal was not run and nothing was written: due_date must be an ISO date or datetime.")
            deadline = due_date
        else:
            return SkillResult.fail("create_goal was not run and nothing was written: due_date must be an ISO date or datetime.")

        # Check active goal limit
        active_count = sum(1 for g in self._goals.values() if g["status"] == "active")
        if active_count >= self._max_active:
            return SkillResult.fail(f"Maximum active goals ({self._max_active}) reached")
        
        self._goal_counter += 1
        goal_id = f"goal_{self._goal_counter}"
        
        goal = {
            "id": goal_id,
            "title": title,
            "description": description,
            "priority": priority or self._default_priority,
            "status": "active",
            "progress": 0,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "due_date": deadline,
            "parent_id": parent_id,
            "tags": tags or [],
            "subtasks": [],
            "notes": [],
        }
        
        try:
            result = await self._api.post("/goals", data=goal)
            if refused := AriaAPIClient._not_stored(f"Goal '{title}'", result):
                self._log_usage("create_goal", False)
                return SkillResult.fail(refused)
            api_data = result.data
            # Kept for reads in this process, only now that the API confirmed the write
            self._goals[goal_id] = goal
            # Merge API response with local goal data
            if isinstance(api_data, dict):
                self._goals[goal_id].update(api_data)
            self._log_usage("create_goal", True)
            return SkillResult.ok(self._goals[goal_id])
        except Exception as e:
            self._log_usage("create_goal", False)
            return SkillResult.fail(AriaAPIClient._not_stored(f"Goal '{title}'", e))
    
    @logged_method()
    async def update_goal(
        self,
        goal_id: str,
        status: str | None = None,
        progress: int | None = None,
        priority: int | None = None,
        notes: str | None = None,
    ) -> SkillResult:
        """
        Update a goal.
        
        Args:
            goal_id: Goal to update
            status: New status (active, completed, paused, cancelled)
            progress: Progress percentage (0-100)
            priority: New priority
            notes: Not stored (a goal has no notes field); a call that passes it is refused
            
        Returns:
            SkillResult with updated goal
        """
        if notes:
            return SkillResult.fail(
                "update_goal was not run and nothing was written: a goal has no notes field, so notes cannot "
                "be stored. Call again without notes; to keep the text, put it in the goal's description "
                "with api_client__update_goal."
            )

        update_data: dict[str, Any] = {}
        if status:
            update_data["status"] = status
            if status == "completed":
                update_data["progress"] = 100
                update_data["completed_at"] = datetime.now(timezone.utc).isoformat()
        if progress is not None:
            update_data["progress"] = min(max(progress, 0), 100)
            if update_data["progress"] == 100:
                update_data["status"] = "completed"
                update_data["completed_at"] = datetime.now(timezone.utc).isoformat()
        if priority is not None:
            update_data["priority"] = min(max(priority, 1), 5)
        
        try:
            resp = await self._api.patch(f"/goals/{goal_id}", data=update_data)
            if refused := AriaAPIClient._not_stored(f"The update of goal {goal_id}", resp):
                self._log_usage("update_goal", False)
                return SkillResult.fail(refused)
            api_data = resp.data
            self._log_usage("update_goal", True)
            return SkillResult.ok(api_data if api_data else update_data)
        except Exception as e:
            self._log_usage("update_goal", False)
            return SkillResult.fail(AriaAPIClient._not_stored(f"The update of goal {goal_id}", e))
    
    @logged_method()
    async def get_goal(self, goal_id: str) -> SkillResult:
        """Get a specific goal."""
        try:
            result = await self._api.get(f"/goals/{goal_id}")
            if not result:
                raise Exception(result.error)
            return SkillResult.ok(result.data)
        except Exception as e:
            self.logger.warning(f"API get_goal failed, using fallback: {e}")
            # Look up by dict key first, then by "id"/"goal_id" fields (the
            # API may return a UUID or "goal-xxxxxxxx" string that differs
            # from the local cache's internal counter-based key).
            goal = self._goals.get(goal_id)
            if goal is None:
                for g in self._goals.values():
                    if g.get("id") == goal_id or g.get("goal_id") == goal_id:
                        goal = g
                        break
            if goal is None:
                return SkillResult.fail(f"Goal not found: {goal_id}")
            return SkillResult.ok(goal)
    
    @logged_method()
    async def list_goals(
        self,
        status: str | None = None,
        priority: int | None = None,
        tag: str | None = None,
        limit: int = 20,
    ) -> SkillResult:
        """
        List goals with filters.
        
        Args:
            status: Filter by status
            priority: Filter by priority
            tag: Filter by tag
            limit: Maximum results
            
        Returns:
            SkillResult with goal list
        """
        normalized_status = (status or "").strip().lower() or None
        board_column_statuses = {"backlog", "todo", "doing", "on_hold", "done"}

        def _normalize_goal_list(payload: Any) -> list[dict[str, Any]]:
            if isinstance(payload, list):
                return [g for g in payload if isinstance(g, dict)]
            if isinstance(payload, dict):
                if isinstance(payload.get("goals"), list):
                    return [g for g in payload["goals"] if isinstance(g, dict)]
                if isinstance(payload.get("items"), list):
                    return [g for g in payload["items"] if isinstance(g, dict)]
            return []

        def _priority_value(goal: dict[str, Any]) -> int:
            try:
                return int(goal.get("priority", 3) or 3)
            except Exception:
                return 3

        def _date_value(goal: dict[str, Any]) -> str:
            return str(goal.get("updated_at") or goal.get("created_at") or "")

        try:
            params: dict[str, Any] = {"limit": limit}
            if status:
                params["status"] = status
            if priority:
                params["priority"] = priority
            if tag:
                params["tag"] = tag

            resp = await self._api.get("/goals", params=params)
            if not resp:
                raise Exception(resp.error)

            api_goals = _normalize_goal_list(resp.data)

            board_columns: dict[str, list[dict[str, Any]]] = {}
            archive_goals: list[dict[str, Any]] = []

            board_resp = await self._api.get_goal_board("current")
            if board_resp and board_resp.success and isinstance(board_resp.data, dict):
                raw_columns = board_resp.data.get("columns") or {}
                if isinstance(raw_columns, dict):
                    for col in ("backlog", "todo", "doing", "on_hold", "done"):
                        board_columns[col] = _normalize_goal_list(raw_columns.get(col))

            archive_resp = await self._api.get_goal_archive(page=1, limit=max(limit, 100))
            if archive_resp and archive_resp.success:
                archive_goals = _normalize_goal_list(archive_resp.data)

            goals: list[dict[str, Any]]
            status_note = None
            if normalized_status in board_column_statuses and board_columns:
                goals = list(board_columns.get(normalized_status or "", []))
            elif normalized_status in {"archived", "archive"}:
                goals = list(archive_goals)
            elif normalized_status in {"active", "in_progress"} and board_columns:
                goals = [
                    *board_columns.get("backlog", []),
                    *board_columns.get("todo", []),
                    *board_columns.get("doing", []),
                    *board_columns.get("on_hold", []),
                ]
            elif normalized_status == "all" and board_columns:
                goals = [
                    *board_columns.get("backlog", []),
                    *board_columns.get("todo", []),
                    *board_columns.get("doing", []),
                    *board_columns.get("on_hold", []),
                    *board_columns.get("done", []),
                    *archive_goals,
                ]
            else:
                goals = list(api_goals)
                # The API says so when the name is no goal status and matched nothing (S-236)
                status_note = resp.data.get("status_filter") if isinstance(resp.data, dict) else None

            if priority is not None:
                goals = [g for g in goals if _priority_value(g) == int(priority)]

            if tag:
                goals = [g for g in goals if tag in (g.get("tags") or [])]

            goals.sort(key=lambda g: (_priority_value(g), _date_value(g)), reverse=False)
            goals = goals[:limit]

            board_counts = {
                "backlog": len(board_columns.get("backlog", [])),
                "todo": len(board_columns.get("todo", [])),
                "doing": len(board_columns.get("doing", [])),
                "on_hold": len(board_columns.get("on_hold", [])),
                "done": len(board_columns.get("done", [])),
                "archived": len(archive_goals),
            }

            return SkillResult.ok({
                "goals": goals,
                "total": len(goals),
                "filters_applied": {"status": status, "priority": priority, "tag": tag, "limit": limit},
                "board_counts": board_counts,
                **({"status_filter": status_note} if status_note else {}),
            })
        except Exception as e:
            self.logger.warning(f"API list_goals failed, using fallback: {e}")
            goals = list(self._goals.values())
            if status:
                goals = [g for g in goals if g["status"] == status]
            if priority:
                goals = [g for g in goals if g["priority"] == priority]
            if tag:
                goals = [g for g in goals if tag in g.get("tags", [])]
            goals.sort(key=lambda g: (g["priority"], g.get("due_date") or "9999"))
            return SkillResult.ok({
                "goals": goals[:limit],
                "total": len(goals),
                "filters_applied": {"status": status, "priority": priority, "tag": tag},
            })

    @logged_method()
    async def get_next_actions(self, limit: int = 5) -> SkillResult:
        """
        Get prioritized next actions.
        
        Returns the API's prioritized active-goal page in its original order.
        """
        try:
            result = await self._api.get("/goals", params={"status": "active", "limit": limit})
            if not result:
                raise ValueError(getattr(result, "error", None) or "goals request failed")
            goals, total = self._goal_page(result.data)
            return SkillResult.ok({"next_actions": goals[:limit], "total_active": total})
        except Exception as e:
            return SkillResult.fail(f"Cannot get next actions: {e}")

    @staticmethod
    def _goal_page(payload: Any) -> tuple[list[dict[str, Any]], int | None]:
        if isinstance(payload, list):
            goals, total = payload, None
        elif isinstance(payload, dict):
            goals = payload.get("items", payload.get("goals"))
            total = payload.get("total")
        else:
            raise ValueError("invalid goals response")
        if not isinstance(goals, list) or not all(isinstance(goal, dict) for goal in goals):
            raise ValueError("invalid goals items")
        if total is not None and (type(total) is not int or total < len(goals)):
            raise ValueError("invalid goals total")
        return goals, total

    async def _all_goal_pages(self) -> list[dict[str, Any]]:
        result = await self._api.get("/goals")
        if not result:
            raise ValueError(getattr(result, "error", None) or "goals request failed")
        payload = result.data
        goals, total = self._goal_page(payload)
        if total is None:
            raise ValueError("goals response has no total; completeness is unknown")
        goals = list(goals)
        if isinstance(payload, dict) and any(key in payload for key in ("page", "limit", "pages")):
            page_size = payload.get("limit")
            pages = payload.get("pages")
            if (type(page_size) is not int or page_size <= 0 or payload.get("page") != 1
                    or type(pages) is not int or pages != (total + page_size - 1) // page_size
                    or len(goals) != min(page_size, total)):
                raise ValueError("invalid goals pagination metadata")
        if total > len(goals):
            if not isinstance(payload, dict) or not all(key in payload for key in ("page", "limit", "pages")):
                raise ValueError("goals pagination metadata is missing")
            page_size = payload["limit"]
            pages = payload["pages"]
            for page in range(2, pages + 1):
                result = await self._api.get("/goals", params={"page": page, "limit": page_size})
                if not result:
                    raise ValueError(getattr(result, "error", None) or f"goals page {page} failed")
                part, part_total = self._goal_page(result.data)
                if (not isinstance(result.data, dict) or part_total != total
                        or result.data.get("page") != page or result.data.get("limit") != page_size
                        or result.data.get("pages") != pages
                        or len(part) != min(page_size, total - len(goals))):
                    raise ValueError("goals pages changed or are incomplete")
                goals.extend(part)
        if len(goals) != total:
            raise ValueError("goals pages are incomplete")
        ids = [goal.get("id") for goal in goals]
        if total and (not all(isinstance(goal_id, str) and goal_id for goal_id in ids)
                      or len(set(ids)) != len(ids)):
            raise ValueError("goals pages contain missing or duplicate IDs")
        return goals
    
    @logged_method()
    async def add_subtask(
        self,
        parent_id: str,
        title: str,
        description: str = "",
    ) -> SkillResult:
        """Add a subtask to a goal. Not available: answers with the call that creates the step as its own goal."""
        step = AriaAPIClient._use_instead(
            "api_client__create_goal", title="<title of the step>",
            description=f"Step of goal {str(parent_id)[:80]}: <what to do>",
        )
        return SkillResult.fail(AriaAPIClient._not_run(
            "add_subtask", self._NO_SUBTASKS,
            f"create the step as its own goal and name its parent in the description: {step}.",
        ))
    
    @logged_method()
    async def complete_subtask(self, parent_id: str, subtask_id: str) -> SkillResult:
        """Mark a subtask as complete. Not available: answers with the call that closes a step kept as a goal."""
        close = AriaAPIClient._use_instead(
            "api_client__update_goal", goal_id="<id of the step's own goal>", status="completed", progress=100,
        )
        return SkillResult.fail(AriaAPIClient._not_run(
            "complete_subtask", self._NO_SUBTASKS, f"if the step is its own goal, close that goal: {close}.",
        ))
    
    @logged_method()
    async def get_summary(self) -> SkillResult:
        """Get goal statistics across pages; fail when completeness cannot be checked."""
        try:
            goals = await self._all_goal_pages()

            board_counts = {
                "backlog": 0,
                "todo": 0,
                "doing": 0,
                "on_hold": 0,
                "done": 0,
                "archived": 0,
            }
            board_resp = await self._api.get_goal_board("current")
            if not board_resp:
                raise ValueError(getattr(board_resp, "error", None) or "goal board request failed")
            if not isinstance(board_resp.data, dict) or not isinstance(board_resp.data.get("columns"), dict):
                raise ValueError("invalid goal board response")
            cols = board_resp.data["columns"]
            for col in ("backlog", "todo", "doing", "on_hold", "done"):
                values = cols.get(col)
                if not isinstance(values, list):
                    raise ValueError("invalid goal board column")
                board_counts[col] = len(values)
            archive_resp = await self._api.get_goal_archive(page=1, limit=1)
            if not archive_resp:
                raise ValueError(getattr(archive_resp, "error", None) or "goal archive request failed")
            archive_data = archive_resp.data
            if (not isinstance(archive_data, dict) or type(archive_data.get("total")) is not int
                    or archive_data["total"] < 0):
                raise ValueError("goal archive total is unavailable")
            board_counts["archived"] = archive_data["total"]

            return SkillResult.ok({
                "total": len(goals),
                "by_status": {
                    "active": sum(1 for g in goals if g.get("status") == "active"),
                    "completed": sum(1 for g in goals if g.get("status") == "completed"),
                    "paused": sum(1 for g in goals if g.get("status") == "paused"),
                    "cancelled": sum(1 for g in goals if g.get("status") == "cancelled"),
                },
                "by_board_column": board_counts,
                "by_priority": {
                    p: sum(1 for g in goals if g.get("priority") == p) for p in range(1, 6)
                },
                "aggregation_note": "Counts span all returned pages; separate requests do not provide a snapshot and concurrent changes may affect them.",
            })
        except Exception as e:
            return SkillResult.fail(f"Cannot get complete goal summary: {e}")
