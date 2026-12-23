from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ── activities.py ──────────────────────────────────────────────────────────

class CreateActivity(BaseModel):
    """Request body for POST /activities."""
    action: str = ""
    skill: str | None = None
    details: dict = Field(default_factory=dict)
    success: bool = True
    error_message: str | None = None

    @field_validator("skill", mode="before")
    @classmethod
    def coerce_skill(cls, v: object) -> str | None:
        """Accept null/None without raising."""
        if v is None:
            return None
        return str(v)

    @field_validator("details", mode="before")
    @classmethod
    def coerce_details(cls, v: object) -> dict:
        """Accept a plain string and wrap it so agents don't get a 422."""
        if isinstance(v, str):
            return {"message": v}
        return v if isinstance(v, dict) else {"value": str(v)}


# ── goals.py ───────────────────────────────────────────────────────────────

class CreateGoal(BaseModel):
    """Request body for POST /goals."""
    goal_id: str | None = None
    title: str = ""
    description: str = ""
    status: str = "pending"
    progress: int = 0
    priority: int = 2
    due_date: str | None = None
    target_date: str | None = None
    sprint: str = "backlog"
    board_column: str = "backlog"
    position: int = 0
    assigned_to: str | None = None
    tags: list[str] = Field(default_factory=list)


class UpdateGoal(BaseModel):
    """Request body for PUT /goals/{goal_id}."""
    title: str | None = None
    description: str | None = None
    status: str | None = None
    progress: int | None = None
    priority: int | None = None
    sprint: str | None = None
    board_column: str | None = None
    position: int | None = None
    assigned_to: str | None = None
    tags: list[str] | None = None
    due_date: str | None = None


class MoveGoal(BaseModel):
    """Request body for PUT /goals/{goal_id}/move."""
    board_column: str
    position: int = 0


class CreateHourlyGoal(BaseModel):
    """Request body for POST /hourly-goals. hour_slot and goal_type are what the table requires (S-250)."""
    hour_slot: int
    goal_type: str = Field(min_length=1, max_length=50)
    description: str = ""
    status: str = "pending"


class UpdateHourlyGoal(BaseModel):
    """Request body for PUT /goals/hourly/{goal_id}."""
    status: str | None = None


# ── memories.py ────────────────────────────────────────────────────────────

class CreateMemory(BaseModel):
    """Request body for POST /memories."""
    key: str
    value: str = ""
    category: str = "general"
    # S-175: a class to hold the row at; a turn can raise the class of its session, never lower it.
    sensitivity: str | None = None


class CreateSemanticMemory(BaseModel):
    """Request body for POST /memories/semantic."""
    content: str
    category: str = "general"
    importance: float = 0.5
    source: str = "api"
    summary: str | None = None
    metadata: dict = Field(default_factory=dict)
    # S-175: a class to hold the row at; a turn can raise the class of its session, never lower it.
    sensitivity: str | None = None


class SearchByVector(BaseModel):
    """Request body for POST /memories/semantic/search-by-vector."""
    embedding: list[float]
    category: str | None = None
    source: str | None = None
    limit: int = 7
    min_importance: float = 0.0


class SummarizeSession(BaseModel):
    """Request body for POST /memories/summarize."""
    hours_back: int = 24


# ── operations.py ──────────────────────────────────────────────────────────

class RateLimitCheck(BaseModel):
    """Request body for POST /operations/rate-limits/check."""
    skill: str
    max_actions: int = 100
    window_seconds: int = 3600


class RateLimitIncrement(BaseModel):
    """Request body for POST /operations/rate-limits/increment."""
    skill: str
    action_type: str = "action"


class CreateKeyRotation(BaseModel):
    """Request body for POST /operations/key-rotations."""
    service: str | None = None
    reason: str | None = None
    rotated_by: str = "system"
    metadata: dict = Field(default_factory=dict)


class CreateHeartbeat(BaseModel):
    """Request body for POST /operations/heartbeats."""
    beat_number: int = 0
    job_name: str | None = None
    status: str = "healthy"
    details: dict | str | list | None = Field(default_factory=dict)
    executed_at: str | None = None
    duration_ms: int | None = None


class CreatePerformanceReview(BaseModel):
    """Request body for POST /performance. The three texts may be sent as text or as a list of items (S-250)."""
    review_period: str = Field(min_length=1, max_length=20)
    successes: str | list | None = None
    failures: str | list | None = None
    improvements: str | list | None = None


class CreateTask(BaseModel):
    """Request body for POST /operations/tasks."""
    task_id: str | None = None
    task_type: str | None = None
    description: str = ""
    agent_type: str | None = None
    priority: str = "medium"
    status: str = "pending"


class UpdateTask(BaseModel):
    """Request body for PUT /operations/tasks/{task_id}."""
    status: str | None = None
    result: str | None = None


class PurgeTasks(BaseModel):
    """Request body for POST /operations/tasks/purge."""
    task_ids: list[str] = Field(default_factory=list)
    statuses: list[str] = Field(default_factory=list)
    older_than_days: int | None = None
    include_all: bool = False


# ── proposals.py ───────────────────────────────────────────────────────────

class CreateProposal(BaseModel):
    """Request body for POST /proposals."""
    title: str
    description: str
    category: str | None = None
    risk_level: str = "low"
    file_path: str | None = None
    current_code: str | None = None
    proposed_code: str | None = None
    rationale: str | None = None


class ReviewProposal(BaseModel):
    """Request body for PATCH /proposals/{proposal_id}: the operator's decision, or the outcome.

    note: the reason of a decision; for "implemented", what was done.
    done_by: for "implemented" only, who carried it out (the operator when omitted).
    Who decided is not a field: the route records the role it verified.
    """
    status: str
    note: str | None = None
    done_by: str | None = None


# ── tickets.py ─────────────────────────────────────────────────────────────
# No body names `verified`, `verified_at` or `evidence`: only server code writes them (B-31, B-41).
# A field that a body does not have is refused, not dropped, so the caller is told.

class _TicketBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateTicket(_TicketBody):
    """Request body for POST /tickets."""
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    kind: str | None = None
    priority: int = 2
    rank: int | None = None
    assigned_to: str | None = Field(default=None, max_length=100)
    tags: list[str] = Field(default_factory=list)
    sprint: str | None = Field(default=None, max_length=100)
    parent_id: str | None = None
    private: bool = False
    due_date: datetime | None = None
    attention_after_runs: int | None = Field(default=None, ge=1)
    criteria: list[str] = Field(default_factory=list)
    details: dict[str, str | None] | None = None  # the fields of its own that the catalog gives the kind


class UpdateTicket(_TicketBody):
    """Request body for PATCH /tickets/{ticket_id}: only the fields that are sent change."""
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    priority: int | None = None
    rank: int | None = None
    progress: float | None = Field(default=None, ge=0, le=100)
    assigned_to: str | None = Field(default=None, max_length=100)
    tags: list[str] | None = None
    sprint: str | None = Field(default=None, max_length=100)
    board_column: str | None = Field(default=None, max_length=50)
    position: int | None = None
    parent_id: str | None = None
    private: bool | None = None
    due_date: datetime | None = None
    met_by_agent: bool | None = None
    attention_after_runs: int | None = Field(default=None, ge=1)
    deliverable_path: str | None = None  # the gate of PATCH /goals: checked, not stored by itself


class CreateSprint(_TicketBody):
    """Request body for POST /tickets/sprints (B-39)."""
    name: str = Field(min_length=1, max_length=100)
    starts_on: date | None = None
    ends_on: date | None = None
    capacity: int | None = Field(default=None, ge=0)
    note: str | None = None


class MoveTicket(_TicketBody):
    """Request body for POST /tickets/{ticket_id}/transitions."""
    to: str
    reason: str | None = None
    block_kind: str | None = None
    close_as: str | None = None  # a close mode of the catalog, on a move that closes a ticket
    done_by: str | None = Field(default=None, max_length=100)  # the operator names who did the work
    deliverable_path: str | None = None


class CreateCriterion(_TicketBody):
    """Request body for POST /tickets/{ticket_id}/criteria."""
    criterion: str = Field(min_length=1)


class UpdateCriterion(_TicketBody):
    """Request body for PATCH /tickets/{ticket_id}/criteria/{criterion_id}."""
    criterion: str | None = Field(default=None, min_length=1)
    met_by_agent: bool | None = None


class AnalyseTicket(_TicketBody):
    """Request body for POST /tickets/{ticket_id}/analysis. The sections are checked by aria_engine/tickets/analysis.py,
    whose refusals name the entry that is wrong; only the sections that are sent change."""
    must: Any = None
    should: Any = None
    could: Any = None
    wont: Any = None
    risks: Any = None
    opportunities: Any = None
    references: Any = None
    swot: Any = None
    value: Any = None
    effort: Any = None
    steps: Any = None
    learned: Any = None
    risks_came_true: Any = None
    reason: str | None = None
    not_needed: str | None = None
    remove: bool = False


class CreateTicketLink(_TicketBody):
    """Request body for POST /tickets/{ticket_id}/links."""
    kind: str
    target: str


class ClaimTicket(_TicketBody):
    """Request body for POST /tickets/{ticket_id}/runs. Only the operator names an agent or a session."""
    agent_id: str | None = Field(default=None, max_length=100)
    session_id: str | None = None
    model: str | None = None


class CloseTicketRun(_TicketBody):
    """Request body for PATCH /tickets/{ticket_id}/runs/{run_id}."""
    outcome: str
    note: str | None = None
    block_kind: str | None = None
    deliverable_path: str | None = None


class _HandedTicket(_TicketBody):
    """Who gets a ticket, and where it goes when it is handed in."""
    agent: str | None = Field(default=None, max_length=100)
    focus: str | None = Field(default=None, max_length=100)
    move_to: str | None = Field(default=None, max_length=20)
    note: str | None = None
    paths: list[str] = Field(default_factory=list)


class QueueTicket(_HandedTicket):
    """Request body for POST /tickets/{ticket_id}/queue. ``wake``: the chat that asks is woken when the result is there."""
    wake: bool = True


class ScheduleTicket(_HandedTicket):
    """Request body for POST /tickets/{ticket_id}/schedule: a cadence with its time, or one time; then as a queue entry."""
    every: str | None = Field(default=None, max_length=10)
    at: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    weekday: str | None = Field(default=None, max_length=3)
    on: datetime | None = None


class ExecutorResult(_TicketBody):
    """Request body for POST /tickets/queue/{entry_id}/result: how the specialist's turn ended. The key is the claim's."""
    idempotency_key: str
    status: str
    content: str | None = None
    artifacts: list[str] = Field(default_factory=list)
    error: str | None = None


class AskCheck(_TicketBody):
    """Request body for POST /tickets/{ticket_id}/checks: a check of the catalog's list and its parameters."""
    check: str
    params: dict[str, str] = Field(default_factory=dict)
    criterion_id: str | None = None


class SettleCheck(_TicketBody):
    """Request body for PATCH /tickets/{ticket_id}/checks/{check_id}: who was right (the operator's)."""
    right: str
    note: str | None = None


class RegisterTicket(_TicketBody):
    """Request body for POST /tickets/{ticket_id}/register: the reason of the operator's decision."""
    reason: str = Field(min_length=1)


class ProposeCheckKind(_TicketBody):
    """Request body for POST /tickets/checks/kinds: a kind of check the list lacks, proposed to the operator."""
    name: str = Field(min_length=1, max_length=40, pattern=r"^[a-z][a-z0-9_]*$")
    checks_what: str = Field(min_length=1)
    parameters: str | None = None
    why: str | None = None


# ── security.py ────────────────────────────────────────────────────────────

class CreateSecurityEvent(BaseModel):
    """Request body for POST /security/events."""
    threat_level: str = "LOW"
    threat_type: str = "unknown"
    threat_patterns: list = Field(default_factory=list)
    input_preview: str | None = None
    source: str = "api"
    user_id: str | None = None
    blocked: bool = False
    details: dict = Field(default_factory=dict)


# ── sessions.py ────────────────────────────────────────────────────────────

class CreateSession(BaseModel):
    """Request body for POST /sessions."""
    status: str = "active"
    started_at: str | None = None
    ended_at: str | None = None
    metadata: dict = Field(default_factory=dict)
    external_session_id: str | None = None
    agent_id: str = "aria"
    session_type: str = "interactive"
    messages_count: int = 0
    tokens_used: int = 0
    cost_usd: float = 0


class UpdateSession(BaseModel):
    """Request body for PUT /sessions/{session_id}."""
    status: str | None = None
    messages_count: int | None = None
    tokens_used: int | None = None
    cost_usd: float | None = None


# ── sources.py ─────────────────────────────────────────────────────────────

class CreateWebsiteSource(BaseModel):
    """Request body for POST /sources."""
    url: str
    name: str
    category: str = "general"
    rating: str = "preferred"
    reason: str | None = None
    alternative: str | None = None
    last_used: str | None = None
    metadata: dict = Field(default_factory=dict)


class UpdateWebsiteSource(BaseModel):
    """Request body for PATCH /sources/{source_id}."""
    url: str | None = None
    name: str | None = None
    category: str | None = None
    rating: str | None = None
    reason: str | None = None
    alternative: str | None = None
    last_used: str | None = None
    metadata: dict | None = None


# ── social.py ──────────────────────────────────────────────────────────────

class CreateSocialPost(BaseModel):
    """Request body for POST /social/posts."""
    platform: str = "moltbook"
    content: str | None = None
    metadata: dict = Field(default_factory=dict)
    post_id: str | None = None
    visibility: str = "public"
    reply_to: str | None = None
    url: str | None = None


class SocialCleanup(BaseModel):
    """Request body for POST /social/cleanup."""
    patterns: list[str] = Field(default_factory=list)
    platform: str | None = None
    dry_run: bool = False


class SocialDedupe(BaseModel):
    """Request body for POST /social/dedupe."""
    dry_run: bool = True
    platform: str | None = None


class ImportMoltbook(BaseModel):
    """Request body for POST /social/import/moltbook."""
    include_comments: bool = True
    cleanup_test: bool = True
    dry_run: bool = False
    max_items: int = 200
    api_url: str | None = None
    api_key: str | None = None


# ── working_memory.py ──────────────────────────────────────────────────────

class CreateWorkingMemory(BaseModel):
    """Request body for POST /working-memory."""
    key: str
    value: str
    category: str = "general"
    importance: float = 0.5
    ttl_hours: int | None = None
    source: str | None = None


class UpdateWorkingMemory(BaseModel):
    """Request body for PUT /working-memory/{key}."""
    value: str | None = None
    importance: float | None = None


# ── thoughts.py ────────────────────────────────────────────────────────────

class CreateThought(BaseModel):
    """Request body for POST /thoughts."""
    content: str = ""
    category: str = "general"
    metadata: dict = Field(default_factory=dict)


# ── skills.py ──────────────────────────────────────────────────────────────

class CreateSkillInvocation(BaseModel):
    """Request body for POST /skills/invocations."""
    skill_name: str = "unknown"
    tool_name: str = "unknown"
    agent_id: str | None = None
    duration_ms: int | None = None
    success: bool = True
    error_type: str | None = None
    tokens_used: int | None = None
    model_used: str | None = None
    result_count: int | None = None


# ── model_usage.py ─────────────────────────────────────────────────────────

class CreateModelUsage(BaseModel):
    """Request body for POST /model-usage."""
    model: str | None = None
    provider: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0
    latency_ms: int | None = None
    success: bool = True
    error_message: str | None = None
    session_id: str | None = None


# ── lessons.py ─────────────────────────────────────────────────────────────

class CreateLesson(BaseModel):
    """Request body for POST /lessons."""
    error_pattern: str
    error_type: str
    resolution: str | None = None
    skill_name: str | None = None
    context: dict = Field(default_factory=dict)
    resolution_code: str | None = None
    effectiveness: float = 1.0


# ── analysis.py ────────────────────────────────────────────────────────────

class SentimentFeedback(BaseModel):
    """Request body for POST /analysis/sentiment/feedback."""
    event_id: str
    confirmed: bool = True


# ── S-29: Update schemas ───────────────────────────────────────────────────

class UpdateActivity(BaseModel):
    """Request body for PATCH /activities/{activity_id}."""
    action: str | None = None
    content: str | None = None
    metadata_json: dict | None = None


class UpdateThought(BaseModel):
    """Request body for PATCH /thoughts/{thought_id}."""
    content: str | None = None
    category: str | None = None
    tags: list[str] | None = None


class UpdateSocialPost(BaseModel):
    """Request body for PATCH /social/{post_id}."""
    platform: str | None = None
    content: str | None = None
    posted: bool | None = None
    post_id: str | None = None
    url: str | None = None
    metadata: dict | None = None


class UpdateLesson(BaseModel):
    """Request body for PATCH /lessons/{lesson_id}."""
    lesson: str | None = None
    resolution: str | None = None
    skill_name: str | None = None


class UpdateMemory(BaseModel):
    """Request body for PATCH /memories/{key}."""
    value: str | None = None
    category: str | None = None
