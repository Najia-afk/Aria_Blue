"""
Goals + hourly goals endpoints.
"""

import asyncio
import logging
import os
import re
import uuid
from datetime import date as calendar_date, datetime, time, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import String, and_, case, cast, false, func, or_, select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine.tickets import analysis, catalog
from auth import is_operator_request
from config import GOAL_BOARD_SETTLE_INTERVAL_SECONDS
from db.models import Goal, HourlyGoal
from deps import get_db, refuse_test_write
from pagination import paginate_query, build_paginated_response
from schemas.requests import CreateGoal, UpdateGoal, MoveGoal, CreateHourlyGoal, UpdateHourlyGoal
import ticket_mirror
from aria_models import workspace_files

router = APIRouter(tags=["Goals"])
logger = logging.getLogger("aria.api.goals")


# ── Deliverable gate (S-122) ─────────────────────────────────────────────────

class UpdateGoalRequest(UpdateGoal):
    """PATCH /goals/{goal_id} body: UpdateGoal plus an optional deliverable claim."""
    deliverable_path: str | None = None


def _memories_root() -> Path:
    """Artifact storage root, resolved the same way as routers/artifacts.py."""
    root = Path(os.environ.get("ARIA_MEMORIES_PATH", "/aria_memories"))
    if not root.exists():
        local = Path(__file__).resolve().parent.parent.parent.parent / "aria_memories"
        if local.exists():
            root = local
    return root


def _deliverable_problem(claimed: str) -> tuple[str | None, Path | None, int]:
    """(problem, file, size) of a claimed path; no problem for a non-empty file under aria_memories."""
    relative = claimed.removeprefix("aria_memories/")
    root = _memories_root().resolve()
    problem = None
    size = 0
    target = None
    try:
        target = (root / relative).resolve()
        if not target.exists() and (moved := workspace_files.moved_to(root, relative)):
            target = (root / moved["to"]).resolve()  # archived or put in order since: the record says where it is
        if target == root or not target.is_relative_to(root):
            problem = "is outside aria_memories"
        elif not target.exists():
            problem = "does not exist under aria_memories"
        elif not target.is_file():
            problem = "is not a file"
        else:
            size = target.stat().st_size
            if size == 0:
                problem = "is empty"
    except (OSError, ValueError):
        problem = "is not a readable path"
    return problem, target, size


def _goal_uuid(goal_id: str) -> uuid.UUID:
    """The row id a caller means. Answers carry both ``id`` and ``goal_id``, and agents join them to
    ``goal-<id>``: that names the same row. Raises ValueError for a plain ``goal_id``."""
    return uuid.UUID(goal_id.removeprefix("goal-"))


def _verify_deliverable_path(goal_id: str, claimed: str, what: str = "Goal") -> dict:
    """Return {"path", "size"} for a non-empty file under aria_memories, else raise 422.

    The path is checked against the disk, not against what the caller intended
    to write, so a goal update cannot be credited to a file that is not there.
    ``what`` names the thing a route writes: the ticket routes hold this same gate.
    """
    claimed = claimed.strip()
    problem, target, size = _deliverable_problem(claimed)

    if problem:
        shown = claimed if len(claimed) <= 200 else claimed[:200] + "..."
        logger.warning("%s %r update rejected: deliverable_path %r %s", what, goal_id, shown, problem)
        raise HTTPException(
            status_code=422,
            detail=(
                f"deliverable_path {shown!r} {problem}. {what} not updated. "
                "Use the `path` value returned by the artifact write call."
            ),
        )
    relative_path = target.relative_to(_memories_root().resolve()).as_posix()
    logger.info("%s %r update names deliverable %s (%d bytes)", what, goal_id, relative_path, size)
    return {"path": relative_path, "size": size}


# ── Goals ────────────────────────────────────────────────────────────────────

# The goal statuses this API stores and charts, and the names the list filter reads as one group.
# The one definition of this router: the list, its note on a wrong name and the history chart read it.
GOAL_STATUSES = ("pending", "active", "completed", "paused", "on_hold", "cancelled")
STATUS_FILTER_GROUPS: dict[str, tuple[str, ...]] = {
    "active": ("active", "in_progress"),
    "in_progress": ("active", "in_progress"),
    "on_hold": ("on_hold", "paused"),
    "paused": ("on_hold", "paused"),
}
STATUS_FILTER_NAMES = (*GOAL_STATUSES, *(name for name in STATUS_FILTER_GROUPS if name not in GOAL_STATUSES))


def _status_filter_note(status: str | None, total: int) -> dict | None:
    """S-236: what to add to a list that is empty because the status asked for is no goal status.

    None for a name the filter knows and whenever a goal matched: those answers stay as they are.
    """
    asked = (status or "").strip().lower()
    if not asked or total or asked in STATUS_FILTER_NAMES:
        return None
    return {
        "asked": asked if re.fullmatch(r"[a-z0-9_-]{1,40}", asked) else None,  # echoed only as a plain word
        "valid": list(STATUS_FILTER_NAMES),
        "read_together": [list(group) for group in sorted(set(STATUS_FILTER_GROUPS.values()))],
        "note": (
            "That name is not a goal status, so no goal matched. Use one of `valid` (the names in one "
            "list of `read_together` return the same goals), or leave status out for goals of every "
            "status. A board column is not a status: the goal board lists goals by column."
        ),
    }


def _goals():
    """What the goal reads select from: the goals, or their tickets seen as goals when the setting is on (S-13S).

    A read binds it to the name Goal, so each query is written once for both.
    """
    return ticket_mirror.source(ticket_mirror.LEGACY_GOAL, Goal)


@router.get("/goals")
async def list_goals(
    page: int = 1,
    limit: int = 25,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    Goal = _goals()
    base = select(Goal).order_by(Goal.priority.asc(), Goal.created_at.desc())  # 1 is the most urgent: first (S-216)
    if status:
        normalized = status.strip().lower()
        allowed_statuses = STATUS_FILTER_GROUPS.get(normalized, (normalized,))
        base = base.where(Goal.status.in_(allowed_statuses))

    count_stmt = select(func.count()).select_from(base.subquery())
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt, _ = paginate_query(base, page, limit)
    result = await db.execute(stmt)
    items = [g.to_dict() for g in result.scalars().all()]

    answer = build_paginated_response(items, total, page, limit)
    if note := _status_filter_note(status, total):
        answer["status_filter"] = note
    return answer


@router.post("/goals")
async def create_goal(body: CreateGoal, request: Request, db: AsyncSession = Depends(get_db)):
    new_id = uuid.uuid4()
    goal_id = body.goal_id or f"goal-{str(new_id)[:8]}"
    title = body.title
    description = body.description

    refuse_test_write(request)

    deadline_text = body.due_date or body.target_date
    deadline = None
    if deadline_text:
        try:
            deadline = datetime.fromisoformat(deadline_text.replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(status_code=422, detail="due_date or target_date must be an ISO date or datetime")

    goal = Goal(
        id=new_id,
        goal_id=goal_id,
        title=title,
        description=description,
        status=body.status,
        progress=body.progress,
        priority=body.priority,
        due_date=deadline,
        sprint=body.sprint,
        board_column=body.board_column,
        position=body.position,
        assigned_to=body.assigned_to,
        tags=body.tags,
    )
    db.add(goal)
    await ticket_mirror.follow(db, ticket_mirror.LEGACY_GOAL, goal)
    await db.commit()
    return {"id": str(goal.id), "goal_id": goal.goal_id, "created": True,
            **analysis.hint(catalog.load_catalog()["default_kind"], description, [])}


# ── Sprint Board (S3-02) ────────────────────────────────────────────────────

# Goals created by cron/agents set status but never update board_column: the column of these
# statuses follows the status. GET /goals/board computes it; settle_goal_board() stores it.
_STATUS_COLUMN = {
    # NOTE: 'in_progress' is intentionally NOT here — users/agents place
    # in_progress goals across columns manually (backlog/todo/doing).
    "completed": "done",
    "paused": "on_hold",
    "on_hold": "on_hold",
    "cancelled": "done",
}
_FINISHED = ("completed", "cancelled")
# A finished goal leaves the board (column "archived") this long after it was completed.
_ARCHIVE_AFTER = timedelta(hours=24)


def _settled_column(cutoff: datetime):
    """The board column of a goal once its status and its age are applied, as SQL (S-181a).

    What GET /goals/board wrote into board_column on every read, as one expression for a row
    that has a column: a finished goal completed before ``cutoff`` is archived; otherwise the
    column of its status, or the stored column.
    """
    Goal = _goals()
    by_status = [(Goal.status == status, column) for status, column in _STATUS_COLUMN.items()]
    old = and_(Goal.status.in_(_FINISHED), Goal.completed_at.isnot(None), Goal.completed_at < cutoff)
    return case((old, "archived"), *by_status, else_=Goal.board_column)


async def settle_goal_board() -> int:
    """Store what the board shows: the column of a status, completed_at, the archive after 24 hours.

    GET /goals/board ran these statements on every read. A read writes nothing now (S-181a): the
    API runs this on a period (goal_board_settle_loop), in a transaction of its own. A row is
    updated only when its value changes: an archived goal is no longer moved to "done" and back.
    Returns the number of rows changed; a failure is logged and changes nothing.
    """
    try:
        from db.session import AsyncSessionLocal

        cutoff = datetime.now(timezone.utc) - _ARCHIVE_AFTER
        old = and_(Goal.completed_at.isnot(None), Goal.completed_at < cutoff)
        async with AsyncSessionLocal() as db:
            changed = 0
            for status_val, col_val in _STATUS_COLUMN.items():
                stays_archived = and_(Goal.board_column == "archived", old) if status_val in _FINISHED else false()
                changed += (await db.execute(
                    update(Goal)
                    .where(Goal.status == status_val, Goal.board_column != col_val, ~stays_archived)
                    .values(board_column=col_val)
                )).rowcount or 0
            # pending goals stuck in backlog are fine; pending+backlog = correct

            # ── Backfill completed_at for completed/cancelled goals missing it ─
            changed += (await db.execute(
                update(Goal)
                .where(Goal.status.in_(_FINISHED), Goal.completed_at.is_(None))
                .values(completed_at=func.now())
            )).rowcount or 0

            # ── Auto-archive: completed/cancelled > 24h → clear from board ───
            changed += (await db.execute(
                update(Goal)
                .where(Goal.status.in_(_FINISHED), old, Goal.board_column != "archived")
                .values(board_column="archived")
            )).rowcount or 0
            if changed:
                await ticket_mirror.follow(db, ticket_mirror.LEGACY_GOAL, None, ("board_column", "completed_at"))
            await db.commit()
    except Exception as exc:
        logger.warning("Goal board not settled: %s", type(exc).__name__)
        return 0
    if changed:
        logger.info("Goal board settled: %d rows", changed)
    return changed


async def goal_board_settle_loop(interval_seconds: int = GOAL_BOARD_SETTLE_INTERVAL_SECONDS) -> None:
    """Settle the board every ``interval_seconds``; 0 switches it off. The first run is one interval after the start."""
    if interval_seconds <= 0:
        logger.warning("Goal board settling is switched off: the board is still shown right, the columns are not stored")
        return
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            await settle_goal_board()
        except asyncio.CancelledError:
            break


async def _sprint_named(db: AsyncSession, sprint: str) -> str:
    """The sprint a request names: "current" is the sprint of the newest goal that has one, or "sprint-1"."""
    Goal = _goals()
    if sprint != "current":
        return sprint
    latest = await db.execute(
        select(Goal.sprint).where(Goal.sprint != "backlog")
        .order_by(Goal.created_at.desc()).limit(1)
    )
    return latest.scalar() or "sprint-1"


def _on_the_board_of(sprint: str):
    """The goals a sprint's board holds: those of the sprint, of the backlog, and those without a sprint."""
    Goal = _goals()
    return or_(
        Goal.sprint.in_([sprint, "backlog"]),
        Goal.sprint.is_(None),
    )


@router.get("/goals/board")
async def goal_board(
    sprint: str = "current",
    db: AsyncSession = Depends(get_db),
):
    """Get goals organized by board column for Kanban view.

    A read: it writes nothing (S-181a). Each goal is shown in the column that its status and its
    age give it, with the completed_at that settle_goal_board() stores at its next run.
    """
    Goal = _goals()
    sprint = await _sprint_named(db, sprint)

    now = datetime.now(timezone.utc)
    settled = _settled_column(now - _ARCHIVE_AFTER)

    # Fetch all goals for this sprint + backlog + NULL sprint (exclude archived)
    stmt = select(Goal, settled.label("settled_column")).where(
        _on_the_board_of(sprint),
        Goal.board_column.isnot(None),
        settled != "archived",
    ).order_by(Goal.position.asc(), Goal.priority.asc())
    result = await db.execute(stmt)

    columns = {
        "backlog": [],
        "todo": [],
        "doing": [],
        "on_hold": [],
        "done": [],
    }

    for g, settled_column in result.all():
        d = g.to_dict()
        d["board_column"] = settled_column
        if g.status in _FINISHED and g.completed_at is None:
            d["completed_at"] = now.isoformat()
        col = settled_column or "backlog"
        if col in columns:
            columns[col].append(d)

    return {
        "sprint": sprint,
        "columns": columns,
        "counts": {k: len(v) for k, v in columns.items()},
        "total": sum(len(v) for v in columns.values()),
    }


@router.get("/goals/archive")
async def goal_archive(
    page: int = 1,
    limit: int = 25,
    db: AsyncSession = Depends(get_db),
):
    """Get completed and cancelled goals for archive view."""
    from sqlalchemy import or_
    base = select(Goal).where(
        or_(
            Goal.status.in_(["completed", "cancelled"]),
            Goal.board_column == "archived",
        )
    ).order_by(Goal.completed_at.desc().nulls_last())

    count_stmt = select(func.count()).select_from(base.subquery())
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt, _ = paginate_query(base, page, limit)
    result = await db.execute(stmt)
    items = [g.to_dict() for g in result.scalars().all()]

    return build_paginated_response(items, total, page, limit)


@router.get("/goals/sprint-summary")
async def goal_sprint_summary(
    sprint: str = "current",
    db: AsyncSession = Depends(get_db),
):
    """Lightweight sprint summary — optimized for Aria's token budget (~200 tokens).

    Counts the goals that the board of the sprint holds (GET /goals/board): those of the sprint,
    of the backlog and without a sprint. ``sprint_goals`` is how many carry the sprint's own name.
    """
    Goal = _goals()
    sprint = await _sprint_named(db, sprint)
    on_board = _on_the_board_of(sprint)
    stmt = select(
        Goal.status,
        func.count(Goal.id).label("count"),
        func.count(Goal.id).filter(Goal.sprint == sprint).label("named"),
    ).where(on_board).group_by(Goal.status)

    result = await db.execute(stmt)
    counted = result.all()
    status_counts = {row.status: row.count for row in counted}

    active = await db.execute(
        select(Goal.goal_id, Goal.title, Goal.priority, Goal.progress)
        .where(Goal.status == "active", on_board)
        .order_by(Goal.priority.asc(), Goal.progress.desc())
        .limit(3)
    )
    top_goals = [
        {"id": r.goal_id, "title": r.title, "priority": r.priority, "progress": float(r.progress or 0)}
        for r in active.all()
    ]

    return {
        "sprint": sprint,
        "sprint_goals": sum(row.named for row in counted),
        "scope": f"goals of sprint '{sprint}', of the backlog and without a sprint",
        "status_counts": status_counts,
        "total": sum(status_counts.values()),
        "top_active": top_goals,
        "summary": f"{status_counts.get('active', 0)} active, {status_counts.get('pending', 0)} pending, {status_counts.get('completed', 0)} done",
    }


@router.get("/goals/history")
async def goal_history(
    days: int = 14,
    db: AsyncSession = Depends(get_db),
):
    """Get goal activity by day for stacked chart.

    Uses completed_at for terminal statuses (completed/cancelled) so the bars
    reflect WHEN goals were finished, not when they were created.
    Uses created_at for non-terminal statuses (pending/active/on_hold/paused).
    """
    from sqlalchemy import cast, Date, case, literal_column
    from datetime import timedelta, timezone as tz

    since = datetime.now(tz.utc) - timedelta(days=days)

    # Non-terminal statuses: group by created_at
    non_terminal = select(
        cast(Goal.created_at, Date).label("day"),
        Goal.status,
        func.count(Goal.id).label("count"),
    ).where(
        Goal.created_at >= since,
        Goal.status.in_(["pending", "active", "on_hold", "paused"]),
    ).group_by("day", Goal.status)

    # Terminal statuses: group by completed_at (when they were actually done)
    terminal = select(
        cast(Goal.completed_at, Date).label("day"),
        Goal.status,
        func.count(Goal.id).label("count"),
    ).where(
        Goal.completed_at >= since,
        Goal.completed_at.isnot(None),
        Goal.status.in_(["completed", "cancelled"]),
    ).group_by("day", Goal.status)

    all_statuses = set(GOAL_STATUSES)
    data = {}

    for stmt in (non_terminal, terminal):
        result = await db.execute(stmt)
        for row in result.all():
            day = str(row.day)
            if day not in data:
                data[day] = {s: 0 for s in sorted(all_statuses)}
            status_key = row.status if row.status in all_statuses else "active"
            data[day][status_key] += row.count

    return {
        "days": days,
        "data": data,
        "labels": sorted(data.keys()),
    }


# ── Parameterized goal routes (catch-all MUST come after named routes) ───────

@router.get("/goals/{goal_id}")
async def get_goal(goal_id: str, db: AsyncSession = Depends(get_db)):
    """Fetch a single goal by UUID, goal_id string, or short hex prefix."""
    Goal = _goals()
    goal = None
    try:
        uid = _goal_uuid(goal_id)
        result = await db.execute(select(Goal).where(Goal.id == uid))
        goal = result.scalars().first()
    except ValueError:
        result = await db.execute(select(Goal).where(Goal.goal_id == goal_id))
        goal = result.scalars().first()
        if goal is None and re.fullmatch(r"[0-9a-fA-F]{6,32}", goal_id):
            # Agents sometimes reference a goal by a bare hex prefix — e.g.
            # the first 8 chars of the UUID `id`, without the "goal-"
            # prefix used in the human-friendly `goal_id` string. Fall back
            # to a prefix match on both identifiers as a last resort.
            prefix = goal_id.lower()
            result = await db.execute(
                select(Goal).where(
                    or_(
                        cast(Goal.id, String).like(f"{prefix}%"),
                        Goal.goal_id.like(f"goal-{prefix}%"),
                    )
                ).limit(2)
            )
            candidates = result.scalars().all()
            if len(candidates) == 1:
                goal = candidates[0]
    if not goal:
        raise HTTPException(status_code=404, detail=f"Goal {goal_id!r} not found")
    return goal.to_dict()


@router.delete("/goals/{goal_id}")
async def delete_goal(goal_id: str, db: AsyncSession = Depends(get_db)):
    try:
        uid = _goal_uuid(goal_id)
        result = await db.execute(delete(Goal).where(Goal.id == uid))
    except ValueError:
        result = await db.execute(delete(Goal).where(Goal.goal_id == goal_id))
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail=f"Goal {goal_id} not found")
    await ticket_mirror.withdraw(db, ticket_mirror.LEGACY_GOAL, goal_id)
    await db.commit()
    return {"deleted": True}


_HOLD_STATUSES = ("on_hold", "paused")


async def _goal_state(db: AsyncSession, goal_id: str) -> tuple[str | None, str | None] | None:
    """(status, board_column) of a goal, or None if it does not exist."""
    columns = select(Goal.status, Goal.board_column)
    try:
        query = columns.where(Goal.id == _goal_uuid(goal_id))
    except ValueError:
        query = columns.where(Goal.goal_id == goal_id)
    row = (await db.execute(query)).first()
    return (row[0], row[1]) if row else None


async def _require_operator_to_resume(
    db: AsyncSession, goal_id: str, request: Request,
    new_status: str | None, new_column: str | None,
) -> None:
    """A goal on hold is waiting for the operator: only the dashboard may resume it."""
    leaves_hold = (
        (new_status is not None and new_status not in _HOLD_STATUSES)
        or (new_column is not None and new_column != "on_hold")
    )
    if not leaves_hold or is_operator_request(request):
        return
    state = await _goal_state(db, goal_id)
    if state and (state[0] in _HOLD_STATUSES or state[1] == "on_hold"):
        raise HTTPException(
            status_code=403,
            detail="This goal is on hold. Only the operator can resume it; work on another goal.",
        )


async def _named_by(request: Request) -> str | None:
    """The agent that names a deliverable, for the page of results. A name, not a proof of anything."""
    import workspace_history

    name, _ = await workspace_history.author_of(request)
    return None if name == "unknown" else name


@router.patch("/goals/{goal_id}")
async def update_goal(
    goal_id: str, body: UpdateGoalRequest, request: Request,
    db: AsyncSession = Depends(get_db),
):
    data = body.model_dump(exclude_none=True)
    refuse_test_write(request)

    # A named deliverable must exist before anything is written; callers that
    # send no deliverable_path are not checked.
    response: dict = {"updated": True}
    if body.deliverable_path and body.deliverable_path.strip():
        response["deliverable"] = _verify_deliverable_path(goal_id, body.deliverable_path)

    values: dict = {}
    if body.status is not None:
        values["status"] = body.status
        if body.status == "completed":
            from sqlalchemy import text
            values["completed_at"] = text("NOW()")
        # Auto-sync board_column when status changes (unless explicitly set)
        if "board_column" not in data:
            status_col_map = {"active": "doing", "completed": "done", "paused": "on_hold", "on_hold": "on_hold", "cancelled": "done", "pending": "todo"}
            if body.status in status_col_map:
                values["board_column"] = status_col_map[body.status]
    if body.progress is not None:
        values["progress"] = body.progress
    if body.priority is not None:
        values["priority"] = body.priority
    # Sprint board fields (S3-01)
    for field in ("sprint", "board_column", "position", "assigned_to", "tags", "title", "description", "due_date"):
        if field in data:
            values[field] = data[field]

    if values:
        await _require_operator_to_resume(
            db, goal_id, request, values.get("status"), values.get("board_column"),
        )
        try:
            uid = _goal_uuid(goal_id)
            result = await db.execute(update(Goal).where(Goal.id == uid).values(**values))
        except ValueError:
            result = await db.execute(update(Goal).where(Goal.goal_id == goal_id).values(**values))
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"Goal {goal_id} not found")
        await ticket_mirror.follow(db, ticket_mirror.LEGACY_GOAL, goal_id, values)
        if "deliverable" in response:
            await ticket_mirror.deliverable(db, goal_id, response["deliverable"]["path"], await _named_by(request))
        await db.commit()
    else:
        # S-284: a request with nothing to store is not "updated", whether or not the goal exists.
        raise HTTPException(
            status_code=422,
            detail=(
                "Goal not updated: the request holds no field this route stores "
                f"({', '.join(UpdateGoal.model_fields)})."
                + (" deliverable_path was checked and is not stored by itself." if "deliverable" in response else "")
            ),
        )
    return response


@router.patch("/goals/{goal_id}/move")
async def move_goal(
    goal_id: str,
    body: MoveGoal,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Move goal to new board column (for drag-and-drop)."""
    new_column = body.board_column
    new_position = body.position

    column_to_status = {
        "backlog": "pending",
        "todo": "pending",
        "doing": "active",
        "on_hold": "paused",
        "done": "completed",
    }

    # Validate board_column
    if not new_column or new_column not in column_to_status:
        raise HTTPException(
            status_code=400,
            detail=f"board_column is required and must be one of: {list(column_to_status.keys())}",
        )

    values = {
        "board_column": new_column,
        "position": new_position,
    }

    new_status = column_to_status[new_column]
    await _require_operator_to_resume(db, goal_id, request, new_status, new_column)
    values["status"] = new_status
    if new_status == "completed":
        values["completed_at"] = datetime.now()
    elif new_column != "done":
        # Clear completed_at when moving away from done
        values["completed_at"] = None

    try:
        uid = _goal_uuid(goal_id)
        result = await db.execute(update(Goal).where(Goal.id == uid).values(**values))
    except ValueError:
        result = await db.execute(update(Goal).where(Goal.goal_id == goal_id).values(**values))

    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail=f"Goal {goal_id} not found")

    await ticket_mirror.follow(db, ticket_mirror.LEGACY_GOAL, goal_id, values)
    await db.commit()
    return {"moved": True, "board_column": new_column, "position": new_position}


# ── Hourly goals ─────────────────────────────────────────────────────────────

@router.get("/hourly-goals")
async def get_hourly_goals(
    status: str | None = None, hour: int | None = None, date: calendar_date | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Hourly goals; ``hour`` keeps one hour slot and ``date`` the goals created on that day (UTC)."""
    stmt = select(HourlyGoal).order_by(HourlyGoal.hour_slot, HourlyGoal.created_at.desc())
    if status:
        stmt = stmt.where(HourlyGoal.status == status)
    if hour is not None:
        stmt = stmt.where(HourlyGoal.hour_slot == hour)
    if date is not None:
        day = datetime.combine(date, time.min, tzinfo=timezone.utc)
        stmt = stmt.where(HourlyGoal.created_at >= day, HourlyGoal.created_at < day + timedelta(days=1))
    result = await db.execute(stmt)
    rows = result.scalars().all()
    return {"goals": [g.to_dict() for g in rows], "count": len(rows)}


@router.post("/hourly-goals")
async def create_hourly_goal(body: CreateHourlyGoal, request: Request, db: AsyncSession = Depends(get_db)):
    refuse_test_write(request)

    goal = HourlyGoal(
        hour_slot=body.hour_slot,
        goal_type=body.goal_type,
        description=body.description,
        status=body.status,
    )
    db.add(goal)
    await db.commit()
    return {"created": True, "id": goal.id}


@router.patch("/hourly-goals/{goal_id}")
async def update_hourly_goal(
    goal_id: int, body: UpdateHourlyGoal, db: AsyncSession = Depends(get_db)
):
    status = body.status
    if status is None:
        # S-284: without a status there is nothing to store; writing NULL is not an update.
        raise HTTPException(
            status_code=422,
            detail="Hourly goal not updated: the request holds no status, the only field this route stores.",
        )
    values: dict = {"status": status}
    if status == "completed":
        from sqlalchemy import text
        values["completed_at"] = text("NOW()")
    result = await db.execute(update(HourlyGoal).where(HourlyGoal.id == goal_id).values(**values))
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail=f"Hourly goal {goal_id} not found; nothing was updated.")
    await db.commit()
    return {"updated": True}
