"""
SQLAlchemy 2.0 ORM models for Aria Brain (aria_warehouse).

Canonical source of truth for all database tables.
Driver: psycopg 3 via SQLAlchemy async.

Schemas:
  - aria_data:   Aria's knowledge, memories, activities, execution history
  - aria_engine: Engine infrastructure — sessions, agents, cron, models
  - litellm:     LiteLLM proxy tables (managed by LiteLLM itself)
"""

import uuid as uuid_mod
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, ForeignKeyConstraint, Integer, Numeric,
    String, Text, Index, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy import inspect as sa_inspect

try:
    from pgvector.sqlalchemy import Vector
    HAS_PGVECTOR = True
except ImportError:
    HAS_PGVECTOR = False
    Vector = None  # type: ignore

from aria_models import workspace as _workspace
from aria_models.loader import get_embedding_dimensions

# Length of every embedding column: the catalog's figure (R11-09).
EMBEDDING_DIMENSIONS = get_embedding_dimensions()


# ── Base ─────────────────────────────────────────────────────────────────────

class Base(DeclarativeBase):
    """Shared base for all Aria ORM models."""

    def to_dict(self) -> dict:
        """Serialize model instance to a JSON-friendly dict.

        Uses DB column names as keys (e.g. ``metadata`` not ``metadata_json``).
        Skips large vector/embedding columns to keep responses lean.
        """
        result: dict[str, Any] = {}
        mapper = sa_inspect(type(self))
        for attr in mapper.column_attrs:
            col_name = attr.columns[0].name          # DB column name
            col_type = str(attr.columns[0].type)
            # Skip embedding vectors — too large for API responses
            if "VECTOR" in col_type.upper():
                continue
            val = getattr(self, attr.key)             # Python attribute value
            if isinstance(val, datetime):
                result[col_name] = val.isoformat()
            elif isinstance(val, uuid_mod.UUID):
                result[col_name] = str(val)
            elif isinstance(val, Decimal):
                result[col_name] = float(val)
            else:
                result[col_name] = val
        return result


# ── Core domain ──────────────────────────────────────────────────────────────

# S-175: the defaults of the scope columns are the catalog's (aria_models/workspace.yaml, memory_scope).
_SCOPE_OWNER = text(f"'{_workspace.value('memory_scope', 'default_owner')}'")
_SCOPE_CLASS = text(f"'{_workspace.value('memory_scope', 'default_class')}'")


class Memory(Base):
    __tablename__ = "memories"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    category: Mapped[str] = mapped_column(String(100), server_default=text("'general'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    # S-175: whose the row is, its class and who wrote it (aria_engine/memory_scope.py). Set by the server.
    owner_id: Mapped[str] = mapped_column(String(100), nullable=False, server_default=_SCOPE_OWNER)
    sensitivity: Mapped[str] = mapped_column(String(20), nullable=False, server_default=_SCOPE_CLASS)
    provenance: Mapped[str] = mapped_column(String(50), nullable=False, server_default=text("'unknown'"))
    # The session the row was written from; no key: memory and session outlive each other.
    origin_session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))


Index("idx_memories_key", Memory.key)
Index("idx_memories_category", Memory.category)
Index("idx_memories_updated", Memory.updated_at.desc())
Index("idx_memories_created", Memory.created_at.desc())
Index("idx_memories_value_gin", Memory.value, postgresql_using="gin")


class Thought(Base):
    __tablename__ = "thoughts"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(100), server_default=text("'general'"))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_thoughts_category", Thought.category)
Index("idx_thoughts_created", Thought.created_at.desc())
Index("idx_thoughts_content_trgm", Thought.content, postgresql_using="gin", postgresql_ops={"content": "gin_trgm_ops"})


class Goal(Base):
    __tablename__ = "goals"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    goal_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(50), server_default=text("'pending'"))
    priority: Mapped[int] = mapped_column(Integer, server_default=text("2"))
    progress: Mapped[float] = mapped_column(Numeric(5, 2), server_default=text("0"))
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Sprint Board fields (S3-01)
    sprint: Mapped[str | None] = mapped_column(String(100), server_default=text("'backlog'"))
    board_column: Mapped[str | None] = mapped_column(String(50), server_default=text("'backlog'"))
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    assigned_to: Mapped[str | None] = mapped_column(String(100))
    tags: Mapped[dict | None] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_goals_status", Goal.status)
Index("idx_goals_priority", Goal.priority.desc())
Index("idx_goals_created", Goal.created_at.desc())
Index("idx_goals_status_priority_created", Goal.status, Goal.priority.desc(), Goal.created_at.desc())
Index("idx_goals_sprint", Goal.sprint)
Index("idx_goals_board_column", Goal.board_column)
Index("idx_goals_sprint_column_position", Goal.sprint, Goal.board_column, Goal.position)


class ActivityLog(Base):
    __tablename__ = "activity_log"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    skill: Mapped[str | None] = mapped_column(String(100))
    details: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    success: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_activity_action", ActivityLog.action)
Index("idx_activity_skill", ActivityLog.skill)
Index("idx_activity_created", ActivityLog.created_at.desc())
Index("idx_activity_action_created", ActivityLog.action, ActivityLog.created_at.desc())
Index("idx_activity_skill_created", ActivityLog.skill, ActivityLog.created_at.desc())
Index("idx_activity_details_gin", ActivityLog.details, postgresql_using="gin")


# ── Social / Community ───────────────────────────────────────────────────────

class SocialPost(Base):
    __tablename__ = "social_posts"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    platform: Mapped[str] = mapped_column(String(50), server_default=text("'moltbook'"))
    post_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    visibility: Mapped[str] = mapped_column(String(50), server_default=text("'public'"))
    reply_to: Mapped[str | None] = mapped_column(String(100), ForeignKey("aria_data.social_posts.post_id", ondelete="SET NULL"))
    url: Mapped[str | None] = mapped_column(Text)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))

    parent_post: Mapped["SocialPost | None"] = relationship("SocialPost", remote_side="SocialPost.post_id", lazy="selectin")


Index("idx_posts_platform", SocialPost.platform)
Index("idx_posts_posted", SocialPost.posted_at.desc())
Index("idx_posts_post_id", SocialPost.post_id)


class WebsiteSource(Base):
    """Curated website preferences and reviews for research recall.

    Tracks preferred, cautionary, and avoided sources so Aria (journalist focus
    and any research skill) can build knowledge-graph entities and semantic
    memory from her browsing history.
    """

    __tablename__ = "website_sources"
    __table_args__ = (
        UniqueConstraint("url", name="uq_ws_url"),
        {"schema": "aria_data"},
    )

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    url: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(100), server_default=text("'general'"))
    rating: Mapped[str] = mapped_column(String(20), server_default=text("'preferred'"))
    reason: Mapped[str | None] = mapped_column(Text)
    alternative: Mapped[str | None] = mapped_column(Text)
    last_used: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_ws_url", WebsiteSource.url)
Index("idx_ws_category", WebsiteSource.category)
Index("idx_ws_rating", WebsiteSource.rating)
Index("idx_ws_last_used", WebsiteSource.last_used.desc())
Index("idx_ws_created", WebsiteSource.created_at.desc())
Index("idx_ws_metadata_gin", WebsiteSource.metadata_json, postgresql_using="gin")


# ── Scheduling / Operations ──────────────────────────────────────────────────

class HourlyGoal(Base):
    __tablename__ = "hourly_goals"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hour_slot: Mapped[int] = mapped_column(Integer, nullable=False)
    goal_type: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_hourly_status", HourlyGoal.status)
Index("idx_hourly_hour_slot", HourlyGoal.hour_slot)
Index("idx_hourly_created", HourlyGoal.created_at.desc())


# ── Knowledge Graph ──────────────────────────────────────────────────────────

class KnowledgeEntity(Base):
    __tablename__ = "knowledge_entities"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    name: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    properties: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))

    outgoing_relations: Mapped[list["KnowledgeRelation"]] = relationship("KnowledgeRelation", foreign_keys="KnowledgeRelation.from_entity", back_populates="source_entity", cascade="all, delete-orphan")
    incoming_relations: Mapped[list["KnowledgeRelation"]] = relationship("KnowledgeRelation", foreign_keys="KnowledgeRelation.to_entity", back_populates="target_entity", cascade="all, delete-orphan")


Index("idx_kg_entity_name", KnowledgeEntity.name)
Index("idx_kg_entity_type", KnowledgeEntity.type)
Index("idx_kg_entity_created", KnowledgeEntity.created_at.desc())
Index("idx_kg_properties_gin", KnowledgeEntity.properties, postgresql_using="gin")


class KnowledgeRelation(Base):
    __tablename__ = "knowledge_relations"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    from_entity: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.knowledge_entities.id", ondelete="CASCADE"), nullable=False)
    to_entity: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.knowledge_entities.id", ondelete="CASCADE"), nullable=False)
    relation_type: Mapped[str] = mapped_column(Text, nullable=False)
    properties: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))

    source_entity: Mapped["KnowledgeEntity"] = relationship("KnowledgeEntity", foreign_keys=[from_entity], lazy="selectin")
    target_entity: Mapped["KnowledgeEntity"] = relationship("KnowledgeEntity", foreign_keys=[to_entity], lazy="selectin")


Index("idx_kg_relation_from", KnowledgeRelation.from_entity)
Index("idx_kg_relation_to", KnowledgeRelation.to_entity)
Index("idx_kg_relation_type", KnowledgeRelation.relation_type)
Index("idx_kg_relation_created", KnowledgeRelation.created_at.desc())


# ── Skill Graph (separate from organic knowledge) ────────────────────────────
# Dedicated tables so skill-selection logic never collides with Aria's social /
# research / manual knowledge.  Regenerated idempotently from skill.json files.

class SkillGraphEntity(Base):
    __tablename__ = "skill_graph_entities"

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    type: Mapped[str] = mapped_column(String(100), nullable=False)  # skill, tool, focus_mode, category
    properties: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))

    __table_args__ = (
        UniqueConstraint("name", "type", name="uq_sg_entity_name_type"),
        {"schema": "aria_data"},
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "name": self.name,
            "type": self.type,
            "properties": self.properties or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class SkillGraphRelation(Base):
    __tablename__ = "skill_graph_relations"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    from_entity: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.skill_graph_entities.id", ondelete="CASCADE"), nullable=False)
    to_entity: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.skill_graph_entities.id", ondelete="CASCADE"), nullable=False)
    relation_type: Mapped[str] = mapped_column(String(100), nullable=False)  # provides, belongs_to, affinity, depends_on
    properties: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "from_entity": str(self.from_entity),
            "to_entity": str(self.to_entity),
            "relation_type": self.relation_type,
            "properties": self.properties or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


Index("idx_sg_entity_name", SkillGraphEntity.name)
Index("idx_sg_entity_type", SkillGraphEntity.type)
Index("idx_sg_relation_from", SkillGraphRelation.from_entity)
Index("idx_sg_relation_to", SkillGraphRelation.to_entity)
Index("idx_sg_relation_type", SkillGraphRelation.relation_type)


# S4-05: Knowledge Query Log
class KnowledgeQueryLog(Base):
    __tablename__ = "knowledge_query_log"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    query_type: Mapped[str] = mapped_column(String(50), nullable=False)  # traverse, search, skill_for_task
    params: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    result_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    tokens_saved: Mapped[int | None] = mapped_column(Integer)
    used_result: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    source: Mapped[str | None] = mapped_column(String(100))  # api, graphql, cognitive_loop
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_kql_query_type", KnowledgeQueryLog.query_type)
Index("idx_kql_created", KnowledgeQueryLog.created_at.desc())
Index("idx_kql_source", KnowledgeQueryLog.source)


# ── Performance / Review ─────────────────────────────────────────────────────

class PerformanceLog(Base):
    __tablename__ = "performance_log"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_period: Mapped[str] = mapped_column(String(20), nullable=False)
    successes: Mapped[str | None] = mapped_column(Text)
    failures: Mapped[str | None] = mapped_column(Text)
    improvements: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_perflog_created", PerformanceLog.created_at.desc())


class PendingComplexTask(Base):
    __tablename__ = "pending_complex_tasks"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    task_type: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    agent_type: Mapped[str] = mapped_column(String(50), nullable=False)
    priority: Mapped[str] = mapped_column(String(20), server_default=text("'medium'"))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"))
    result: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index("idx_pct_status", PendingComplexTask.status)
Index("idx_pct_task_id", PendingComplexTask.task_id)
Index("idx_pct_created", PendingComplexTask.created_at.desc())


# ── Heartbeat ────────────────────────────────────────────────────────────────

class HeartbeatLog(Base):
    __tablename__ = "heartbeat_log"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    beat_number: Mapped[int] = mapped_column(Integer, server_default=text("0"), nullable=False)
    job_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(50), server_default=text("'healthy'"))
    details: Mapped[str | None] = mapped_column(JSONB, server_default=text("'{}'::jsonb"), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_heartbeat_job_name", HeartbeatLog.job_name)
Index("idx_heartbeat_created", HeartbeatLog.created_at.desc())


# ── Scheduling ─────────────────────────────────────────────────────────────

class ScheduledJob(Base):
    __tablename__ = "scheduled_jobs"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    agent_id: Mapped[str] = mapped_column(String(50), server_default=text("'aria'"))
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    schedule_kind: Mapped[str] = mapped_column(String(20), server_default=text("'cron'"))
    schedule_expr: Mapped[str] = mapped_column(String(50), nullable=False)
    session_target: Mapped[str | None] = mapped_column(String(50))
    wake_mode: Mapped[str | None] = mapped_column(String(50))
    payload_kind: Mapped[str | None] = mapped_column(String(50))
    payload_text: Mapped[str | None] = mapped_column(Text)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(20))
    last_duration_ms: Mapped[int | None] = mapped_column(Integer)
    run_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    success_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    fail_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    created_at_ms: Mapped[int | None] = mapped_column(Integer)
    updated_at_ms: Mapped[int | None] = mapped_column(Integer)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))

    @property
    def created_at(self) -> datetime | None:
        if self.created_at_ms is None:
            return None
        return datetime.fromtimestamp(self.created_at_ms / 1000, tz=timezone.utc)

    @property
    def updated_at(self) -> datetime | None:
        if self.updated_at_ms is None:
            return None
        return datetime.fromtimestamp(self.updated_at_ms / 1000, tz=timezone.utc)


Index("idx_jobs_name", ScheduledJob.name)
Index("idx_jobs_enabled", ScheduledJob.enabled)
Index("idx_jobs_next_run", ScheduledJob.next_run_at)


# ── Security ─────────────────────────────────────────────────────────────────

class SecurityEvent(Base):
    __tablename__ = "security_events"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    threat_level: Mapped[str] = mapped_column(String(20), nullable=False)
    threat_type: Mapped[str] = mapped_column(String(100), nullable=False)
    threat_patterns: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    input_preview: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(100))
    user_id: Mapped[str | None] = mapped_column(String(100))
    blocked: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    details: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_security_threat_level", SecurityEvent.threat_level)
Index("idx_security_threat_type", SecurityEvent.threat_type)
Index("idx_security_created", SecurityEvent.created_at.desc())
Index("idx_security_blocked", SecurityEvent.blocked)
Index("idx_security_threat_created", SecurityEvent.threat_level, SecurityEvent.created_at.desc())


class StackComponent(Base):
    """A component of the inventory (S-214): a package, an image, a model or a front-end library at one
    version, as src/api/data/stack_components.json names it; filled by a run of the advisory watch.

    Clean-up: a component the inventory no longer names is marked inactive by the next run
    (advisory_watch.py) and deleted by a run `keep_closed_days` later (component_policy.yaml),
    together with its closed advisories; a component that holds an open advisory is never deleted.
    """
    __tablename__ = "stack_components"
    __table_args__ = (
        UniqueConstraint("kind", "name", "version", name="uq_stack_component"),
        {"schema": "aria_data"},
    )

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[str] = mapped_column(String(200), nullable=False, server_default=text("''"))
    ecosystem: Mapped[str | None] = mapped_column(String(40))
    location: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    digest: Mapped[str | None] = mapped_column(String(100))
    licence: Mapped[str | None] = mapped_column(String(200))
    licence_source: Mapped[str | None] = mapped_column(String(300))
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    inactive_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SecurityAdvisory(Base):
    """An advisory a source holds against one component (S-214). Typed fields only: an id, ids of
    aliases, a severity word, a CVSS vector, versions, dates. No text of the feed is stored.

    Clean-up: an open advisory is never deleted, and never closed by age or by a run that did not
    return it. It is closed (`resolved`) when its component leaves the inventory; a closed row is
    deleted by a run `keep_closed_days` later (component_policy.yaml).
    """
    __tablename__ = "security_advisories"
    __table_args__ = (
        UniqueConstraint("advisory_id", "component_id", name="uq_security_advisory_component"),
        {"schema": "aria_data"},
    )

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    advisory_id: Mapped[str] = mapped_column(String(80), nullable=False)
    component_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.stack_components.id", ondelete="CASCADE"), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    aliases: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    severity: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'unknown'"))
    cvss_vector: Mapped[str | None] = mapped_column(String(200))
    fixed_versions: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'open'"))
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index("idx_security_advisory_status", SecurityAdvisory.status)
Index("idx_security_advisory_component", SecurityAdvisory.component_id)


class AdvisoryScanRun(Base):
    """One run of the advisory watch (S-214): what was asked, what answered, what was new. A run
    that failed is a row too (B-92), so an empty list is never read as "nothing found".

    Clean-up: a run row is deleted by a later run `keep_run_days` after it started
    (component_policy.yaml); the last complete run is kept whatever its age.
    """
    __tablename__ = "advisory_scan_runs"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'running'"))
    source: Mapped[str | None] = mapped_column(String(20))
    inventory_hash: Mapped[str | None] = mapped_column(String(64))
    components: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    not_covered: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    queries_ok: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    queries_failed: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    new_advisories: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    open_advisories: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    error: Mapped[str | None] = mapped_column(String(200))


Index("idx_advisory_scan_run_started", AdvisoryScanRun.started_at.desc())


# ── Schedule Tick ────────────────────────────────────────────────────────────

class ScheduleTick(Base):
    __tablename__ = "schedule_tick"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_tick: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    tick_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    heartbeat_interval: Mapped[int] = mapped_column(Integer, server_default=text("3600"))
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    jobs_total: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    jobs_successful: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    jobs_failed: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    last_job_name: Mapped[str | None] = mapped_column(String(255))
    last_job_status: Mapped[str | None] = mapped_column(String(50))
    next_job_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


# ── Operations: Sessions / Usage ─────────────────────────────────────────────

class AgentSession(Base):
    __tablename__ = "agent_sessions"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    session_type: Mapped[str] = mapped_column(String(50), server_default=text("'interactive'"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    messages_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    tokens_used: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    cost_usd: Mapped[float] = mapped_column(Numeric(10, 6), server_default=text("0"))
    status: Mapped[str] = mapped_column(String(50), server_default=text("'active'"))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))

    usage_records: Mapped[list["ModelUsage"]] = relationship("ModelUsage", back_populates="session", lazy="select")


Index("idx_agent_sessions_agent", AgentSession.agent_id)
Index("idx_agent_sessions_started", AgentSession.started_at.desc())
Index("idx_agent_sessions_status", AgentSession.status)
Index("idx_agent_sessions_type", AgentSession.session_type)
Index("idx_agent_sessions_agent_started", AgentSession.agent_id, AgentSession.started_at.desc())
Index("idx_agent_sessions_metadata_gin", AgentSession.metadata_json, postgresql_using="gin")
# On the column, so the index belongs to the table: an Index over text() alone was never created (DA-10).
Index("idx_agent_sessions_aria_sid", AgentSession.metadata_json["aria_session_id"].astext)
Index("idx_agent_sessions_external_sid", AgentSession.metadata_json["external_session_id"].astext)


class SessionMessage(Base):
    __tablename__ = "session_messages"

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.agent_sessions.id", ondelete="SET NULL"))
    external_session_id: Mapped[str | None] = mapped_column(String(120))
    agent_id: Mapped[str | None] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_channel: Mapped[str | None] = mapped_column(String(50))
    # S-241: who writes the `user` messages of the session the row was copied from
    # (sentiment_scoring.session_origin); NULL: not known. Leaves with its row.
    session_origin: Mapped[str | None] = mapped_column(String(50))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))

    __table_args__ = (
        UniqueConstraint("external_session_id", "role", "content_hash", name="uq_session_message_ext_role_hash"),
        {"schema": "aria_data"},
    )


Index("idx_session_messages_session", SessionMessage.session_id)
Index("idx_session_messages_external", SessionMessage.external_session_id)
Index("idx_session_messages_role", SessionMessage.role)
Index("idx_session_messages_created", SessionMessage.created_at.desc())
Index("idx_session_messages_session_created", SessionMessage.session_id, SessionMessage.created_at.desc())
Index("idx_session_messages_ext_created", SessionMessage.external_session_id, SessionMessage.created_at.desc())


class SentimentEvent(Base):
    __tablename__ = "sentiment_events"

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    message_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.session_messages.id", ondelete="CASCADE"), nullable=False)
    session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.agent_sessions.id", ondelete="SET NULL"))
    external_session_id: Mapped[str | None] = mapped_column(String(120))
    speaker: Mapped[str | None] = mapped_column(String(20))       # user | assistant | system
    agent_id: Mapped[str | None] = mapped_column(String(100))     # e.g. "main", "coder", …
    sentiment_label: Mapped[str] = mapped_column(String(20), nullable=False)
    primary_emotion: Mapped[str | None] = mapped_column(String(50))
    valence: Mapped[float] = mapped_column(Float, nullable=False)
    arousal: Mapped[float] = mapped_column(Float, nullable=False)
    dominance: Mapped[float] = mapped_column(Float, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    importance: Mapped[float] = mapped_column(Float, server_default=text("0.3"))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))

    __table_args__ = (
        UniqueConstraint("message_id", name="uq_sentiment_event_message"),
        {"schema": "aria_data"},
    )


Index("idx_sentiment_events_message", SentimentEvent.message_id)
Index("idx_sentiment_events_session", SentimentEvent.session_id)
Index("idx_sentiment_events_external", SentimentEvent.external_session_id)
Index("idx_sentiment_events_label", SentimentEvent.sentiment_label)
Index("idx_sentiment_events_created", SentimentEvent.created_at.desc())
Index("idx_sentiment_events_session_created", SentimentEvent.session_id, SentimentEvent.created_at.desc())
Index("idx_sentiment_events_label_created", SentimentEvent.sentiment_label, SentimentEvent.created_at.desc())
Index("idx_sentiment_events_speaker", SentimentEvent.speaker)
Index("idx_sentiment_events_agent_id", SentimentEvent.agent_id)


class ModelUsage(Base):
    __tablename__ = "model_usage"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(50))
    response_model: Mapped[str | None] = mapped_column(String(200))  # model id in the provider's answer
    call_kind: Mapped[str | None] = mapped_column(String(30))  # kinds: aria_engine/telemetry.py; NULL = before the column
    request_class: Mapped[str | None] = mapped_column(String(20))  # classes: aria_engine/allowance.py; NULL = none known
    run_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))  # aria_engine.runs.id, without a key; NULL = no run
    input_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    output_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    cost_usd: Mapped[float] = mapped_column(Numeric(10, 6), server_default=text("0"))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    success: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    error_message: Mapped[str | None] = mapped_column(Text)
    session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.agent_sessions.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))

    session: Mapped["AgentSession | None"] = relationship("AgentSession", lazy="selectin")


Index("idx_model_usage_model", ModelUsage.model)
Index("idx_model_usage_created", ModelUsage.created_at.desc())
Index("idx_model_usage_session", ModelUsage.session_id)
Index("idx_model_usage_run", ModelUsage.run_id, postgresql_where=ModelUsage.run_id.isnot(None))
Index("idx_model_usage_provider", ModelUsage.provider)
Index("idx_model_usage_success", ModelUsage.success)
Index("idx_model_usage_model_created", ModelUsage.model, ModelUsage.created_at.desc())
Index("idx_model_usage_model_provider", ModelUsage.model, ModelUsage.provider)


class RateLimit(Base):
    __tablename__ = "rate_limits"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    skill: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    last_action: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    action_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    last_post: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_rate_limits_skill", RateLimit.skill)


class ApiKeyRotation(Base):
    __tablename__ = "api_key_rotations"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    service: Mapped[str] = mapped_column(String(100), nullable=False)
    rotated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    reason: Mapped[str | None] = mapped_column(Text)
    rotated_by: Mapped[str] = mapped_column(String(100), server_default=text("'system'"))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))


Index("idx_akr_service", ApiKeyRotation.service)
Index("idx_akr_rotated", ApiKeyRotation.rotated_at.desc())


class SchemaStep(Base):
    """One step of ensure_schema() (db/session.py) that is done on this database (S-207).

    ensure_schema() writes the line when the step's statement runs, or when the object the step
    makes was already there; a step with a line is not run again. Nothing else writes it.
    Clean-up: none. A row is never removed: removing one makes its step run again.
    """

    __tablename__ = "schema_steps"
    __table_args__ = {"schema": "aria_engine"}

    RAN, PRESENT = "ran", "present"  # outcome: the statement ran here / its object was already there

    number: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    step: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))


class EngineSigningKey(Base):
    """A key that the engine signs with and the API verifies with: one row per purpose (S-220).

    The row is made once by ensure_schema() (db/session.py) and read by
    aria_engine/turn_signing.py; no route, tool or generic table reader serves it.
    Clean-up: none. Code never removes a row; the operator replaces a key by hand.
    """

    __tablename__ = "signing_keys"
    __table_args__ = {"schema": "aria_engine"}

    TURN_IDENTITY = "turn_identity"  # the purpose of the key that signs the caller identity

    purpose: Mapped[str] = mapped_column(String(50), primary_key=True)
    secret: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


class OperatorAction(Base):
    """One action of the operator that has no ticket: an approval, a rejection, a deletion, an admin route (C-9).

    Append-only: src/api/operator_log.py inserts, and no code updates or deletes a row (a
    database role enforces it later: DA-7). Clean-up: none; a row is never removed.
    """

    __tablename__ = "operator_actions"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    key_class: Mapped[str] = mapped_column(String(20), nullable=False)  # the classes: auth.key_class
    action: Mapped[str] = mapped_column(String(200), nullable=False)
    target: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))


Index("idx_operator_actions_created", OperatorAction.created_at.desc())


# ── Agent Performance (pheromone scoring) ─────────────────────────────────

class AgentPerformance(Base):
    __tablename__ = "agent_performance"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    task_type: Mapped[str] = mapped_column(String(100), nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    token_cost: Mapped[float | None] = mapped_column(Numeric(10, 6))
    pheromone_score: Mapped[float] = mapped_column(Numeric(5, 3), server_default=text("0.500"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_agent_perf_agent", AgentPerformance.agent_id)
Index("idx_agent_perf_task", AgentPerformance.task_type)
Index("idx_agent_perf_created", AgentPerformance.created_at.desc())


# ── Working Memory ───────────────────────────────────────────────────────────

class WorkingMemory(Base):
    __tablename__ = "working_memory"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    key: Mapped[str] = mapped_column(String(200), nullable=False)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    importance: Mapped[float] = mapped_column(Float, server_default=text("0.5"))
    ttl_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str | None] = mapped_column(String(100))
    checkpoint_id: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    access_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))


Index("idx_wm_category", WorkingMemory.category)
Index("idx_wm_key", WorkingMemory.key)
Index("idx_wm_importance", WorkingMemory.importance.desc())
Index("idx_wm_checkpoint", WorkingMemory.checkpoint_id)
Index("idx_wm_importance_created", WorkingMemory.importance.desc(), WorkingMemory.created_at.desc())
Index("uq_wm_category_key", WorkingMemory.category, WorkingMemory.key, unique=True)


class WorkingMemoryCheckpoint(Base):
    """S-158: the rows of one checkpoint with the values they had when it was taken.

    When automatic working-memory cleanup is enabled, it retains the newest
    WORKING_MEMORY_CHECKPOINTS_KEPT copies and exports older copies before removing them.
    """
    __tablename__ = "working_memory_checkpoints"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    rows: Mapped[list] = mapped_column(JSONB, nullable=False)


class Direction(Base):
    """One line her sessions share: what the owner cares about (kind direction) or what Aria carries herself (own).

    Read into the prompt of every turn that is not of an isolated agent (aria_engine/directions.py);
    it starts nothing. No text of the chat it came from is kept, only the id of the session.
    Clean-up: the operator deletes a line on the Directions page; a line withdrawn or ended more
    than directions.inactive_days ago (aria_models/workspace.yaml) leaves with the next write.
    """
    __tablename__ = "directions"
    __table_args__ = (
        CheckConstraint("kind IN ('direction', 'own')", name="ck_directions_kind"),
        CheckConstraint("state IN ('active', 'withdrawn')", name="ck_directions_state"),
        {"schema": "aria_data"},
    )

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(String(300), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
    # The last day the line is sent; nothing is due then.
    ends_on: Mapped[Any | None] = mapped_column(Date)
    # Who wrote the line down: an agent id, or "operator" for one added on the page.
    written_by: Mapped[str] = mapped_column(String(100), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(100), nullable=False, server_default=_SCOPE_OWNER)
    sensitivity: Mapped[str] = mapped_column(String(20), nullable=False, server_default=_SCOPE_CLASS)
    provenance: Mapped[str] = mapped_column(String(50), nullable=False, server_default=text("'unknown'"))
    origin_session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    # When it was last said: the newer line counts.
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))


# ── Skill Registry ───────────────────────────────────────────────────────────

class SkillStatusRecord(Base):
    __tablename__ = "skill_status"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    skill_name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    canonical_name: Mapped[str] = mapped_column(String(100), nullable=False)
    layer: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'unavailable'"))
    last_health_check: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_execution: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    use_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    error_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    metadata_json: Mapped[dict | None] = mapped_column("metadata", JSONB, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_skill_status_name", SkillStatusRecord.skill_name)
Index("idx_skill_status_status", SkillStatusRecord.status)
Index("idx_skill_status_layer", SkillStatusRecord.layer)


# ── Semantic Memory (S5-01: pgvector) ────────────────────────────────────────

class SemanticMemory(Base):
    __tablename__ = "semantic_memories"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(50), server_default=text("'general'"))
    embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_DIMENSIONS), nullable=False) if HAS_PGVECTOR else mapped_column(JSONB, nullable=False)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))
    importance: Mapped[float] = mapped_column(Float, server_default=text("0.5"))
    source: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    access_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # S-155: the semantic memory that replaced this one. The row stays and stays readable. No key
    # and no index: an additive column on an existing table; who marked, when, why and every
    # contest are under metadata.validity.
    superseded_by: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    # S-175: whose the row is, its class and who wrote it (aria_engine/memory_scope.py). Set by the server.
    owner_id: Mapped[str] = mapped_column(String(100), nullable=False, server_default=_SCOPE_OWNER)
    sensitivity: Mapped[str] = mapped_column(String(20), nullable=False, server_default=_SCOPE_CLASS)
    provenance: Mapped[str] = mapped_column(String(50), nullable=False, server_default=text("'unknown'"))
    # The session the row was written from; no key: memory and session outlive each other.
    origin_session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))


Index("idx_semantic_category", SemanticMemory.category)
Index("idx_semantic_importance", SemanticMemory.importance)
Index("idx_semantic_created", SemanticMemory.created_at.desc())
Index("idx_semantic_source", SemanticMemory.source)
# S-153: serves the write-time lookup "this source already holds this text". Deliberately not unique.
Index("idx_semantic_source_content_md5", SemanticMemory.source, text("md5(content)"))
Index("idx_semantic_cat_importance", SemanticMemory.category, SemanticMemory.importance.desc())
Index("idx_semantic_accessed", SemanticMemory.accessed_at.desc())
if HAS_PGVECTOR:
    Index("idx_semantic_embedding_hnsw", SemanticMemory.embedding, postgresql_using="hnsw", postgresql_with={"m": 16, "ef_construction": 64}, postgresql_ops={"embedding": "vector_cosine_ops"})


# ── Pattern findings (package 15-P) ──────────────────────────────────────────

class PatternFinding(Base):
    """What detection found to recur: one row per kind and subject, brought up to date by each detection.

    Written by pattern_findings.py only and read by the analysis routes. It is no semantic memory:
    no row is embedded and no recall reads the table. ``support`` counts the events of the last
    ``period_days`` and ``recent`` those of the later half of that period; ``evidence`` holds ids
    of the rows counted (tickets, runs, calls, memories), never their text.
    Clean-up rule: a finding that no detection found again for PATTERN_FINDING_KEEP_DAYS (90 by
    default) is removed by the next detection. The rows it counted stay where they are.
    """
    __tablename__ = "pattern_findings"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    kind: Mapped[str] = mapped_column(String(40), nullable=False)      # the kinds: pattern_findings.KINDS
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    support: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    recent: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    period_days: Mapped[int] = mapped_column(Integer, nullable=False)
    trend: Mapped[str] = mapped_column(String(20), nullable=False)     # the trends: pattern_findings.TRENDS
    confidence: Mapped[float] = mapped_column(Float, nullable=False)   # from the support, never a constant
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))


Index("uq_pattern_findings_kind_subject", PatternFinding.kind, PatternFinding.subject, unique=True)
Index("idx_pattern_findings_support", PatternFinding.support.desc())


# ── Recall log (S-156) ───────────────────────────────────────────────────────

class RecallLog(Base):
    """What recall did for a turn (S-156, B-53): one row per recall, with ids and similarities, never text.

    Clean-up rule: a row is kept RECALL_LOG_KEEP_DAYS days (30 by default). The write of a row
    removes the older ones, at most once an hour per process (aria_engine.recall_policy).
    """
    __tablename__ = "recall_log"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    # No key: a row outlives the move of its session to the archive.
    session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    session_type: Mapped[str | None] = mapped_column(String(50))
    agent_id: Mapped[str | None] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)      # semantic | archive
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)   # sent | nothing_found | off_by_policy | isolated_agent
    query_from: Mapped[str | None] = mapped_column(String(20))         # message | goal | job
    query_chars: Mapped[int | None] = mapped_column(Integer)
    # Semantic: [{"id", "similarity", "replaces"?}]; archive: [{"id"}] of archived messages.
    items: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))


Index("idx_recall_log_created", RecallLog.created_at.desc())
Index("idx_recall_log_session", RecallLog.session_id)


# ── Request log (16-R) ───────────────────────────────────────────────────────

class RequestLog(Base):
    """One request the API served (16-R): route template, status, duration, who called, the tables the ORM touched.

    Never a real path, a query string, a body, an address or a key. Written in batches by one
    writer task outside any request (src/api/request_log.py); a row is never updated. Agent,
    session, skill and tool are what the caller said: ``signed`` tells when a signature proved the
    first two. Nothing may grant on a row.
    Clean-up rule: a row is kept ``request_log.days`` days (aria_models/workspace.yaml). The writer
    deletes the older ones once per ``request_log.prune_seconds``, in batches, without an export
    (a row is a measure, not content); ``python cleanup_commands.py request-log`` counts them and,
    with --yes, does the same removal.
    """
    __tablename__ = "request_log"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    method: Mapped[str] = mapped_column(String(10), nullable=False)
    route: Mapped[str] = mapped_column(String(300), nullable=False)    # the path template, never the path
    status: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    caller: Mapped[str] = mapped_column(String(20), nullable=False)    # tool | dashboard | scheduler | operator_chat | other
    agent_id: Mapped[str | None] = mapped_column(String(100))
    # Text, not a UUID: what the caller said is stored as it was said, and a bad value loses no batch.
    session_id: Mapped[str | None] = mapped_column(String(100))
    signed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    skill: Mapped[str | None] = mapped_column(String(100))
    tool: Mapped[str | None] = mapped_column(String(200))
    # schema.table names, sorted.
    tables_read: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    tables_written: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    raw_statements: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


Index("idx_request_log_at", RequestLog.at.desc())
Index("idx_request_log_tool", RequestLog.tool, RequestLog.at.desc())
Index("idx_request_log_route", RequestLog.route, RequestLog.at.desc())
Index("idx_request_log_session", RequestLog.session_id, RequestLog.at.desc())


# ── Artifact index (S-237) ───────────────────────────────────────────────────

class ArtifactIndex(Base):
    """One row per file under aria_memories/: what the file is and whether she keeps it (S-237).

    Path, category, size, time and hash are derived from the file: the artifact routes write a
    row with the file and a reconcile makes the rows equal the files. Clean-up: a row goes when
    its file goes (the delete route, the reconcile); no row outlives its file. The mark and the
    time of the last read are the only values a rebuild from the files would not find again.
    """
    __tablename__ = "artifact_index"
    __table_args__ = {"schema": "aria_data"}

    KEEP, SCRATCH = "keep", "scratch"

    path: Mapped[str] = mapped_column(Text, primary_key=True)  # relative to aria_memories/
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    mark: Mapped[str | None] = mapped_column(String(10))
    marked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    indexed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_artifact_index_category", ArtifactIndex.category)


# ── Lessons Learned (S5-02) ──────────────────────────────────────────────────

class LessonLearned(Base):
    __tablename__ = "lessons_learned"

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    error_pattern: Mapped[str] = mapped_column(String(200), nullable=False)
    error_type: Mapped[str] = mapped_column(String(100), nullable=False)
    skill_name: Mapped[str | None] = mapped_column(String(100))
    context: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    resolution: Mapped[str] = mapped_column(Text, nullable=False)
    resolution_code: Mapped[str | None] = mapped_column(Text)
    occurrences: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    last_occurred: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    effectiveness: Mapped[float] = mapped_column(Float, server_default=text("1.0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))

    __table_args__ = (
        UniqueConstraint("error_pattern", name="uq_lesson_pattern"),
        {"schema": "aria_data"},
    )


Index("idx_lesson_pattern", LessonLearned.error_pattern)
Index("idx_lesson_type", LessonLearned.error_type)
Index("idx_lesson_skill", LessonLearned.skill_name)
Index("idx_lesson_created", LessonLearned.created_at.desc())


# ── Improvement Proposals (S5-06) ────────────────────────────────────────────

class ImprovementProposal(Base):
    __tablename__ = "improvement_proposals"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(String(50))
    risk_level: Mapped[str] = mapped_column(String(20), server_default=text("'low'"))
    file_path: Mapped[str | None] = mapped_column(String(500))
    current_code: Mapped[str | None] = mapped_column(Text)
    proposed_code: Mapped[str | None] = mapped_column(Text)
    rationale: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'proposed'"))
    reviewed_by: Mapped[str | None] = mapped_column(String(100))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # S-283: reviewed_by and reviewed_at are who decided and when; below, the reason of the decision
    # and what became of an approved proposal. Rows are kept: nothing expires a proposal or its
    # decision, and GET /proposals?lean=true is the cheap way to read them.
    decision_note: Mapped[str | None] = mapped_column(Text)
    outcome_by: Mapped[str | None] = mapped_column(Text)
    outcome_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_proposal_status", ImprovementProposal.status)
Index("idx_proposal_risk", ImprovementProposal.risk_level)
Index("idx_proposal_category", ImprovementProposal.category)


# ── Tickets (S-221) and their additive structures (B-39) ────────────────────
# One store of work. The goals and the proposals keep their tables: a command copied them once
# (src/api/tickets_migrate.py), and a write on either side is written on the other (ticket_mirror.py). States,
# kinds, origins, marks and limits: aria_engine/tickets/tickets.yaml.
# Clean-up: none. No row of these six tables is ever removed: tickets and their events are kept.

class Sprint(Base):
    """A sprint: a name with its dates and its capacity (B-39).

    A ticket names its sprint by ``sprint``, as a goal does; a row here gives that name dates.
    """

    __tablename__ = "sprints"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    starts_on: Mapped[Any | None] = mapped_column(Date)
    ends_on: Mapped[Any | None] = mapped_column(Date)
    capacity: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))


class Ticket(Base):
    """One unit of work. A copied goal keeps its id, its goal_id (``ticket_id``) and every column of a goal.

    ``status`` is the word the goal and proposal routes use, kept as it was stored; ``state`` is
    the module's state. ``rank`` is the holder's own order, apart from ``priority`` (B-32).
    Two marks (B-31, B-41): ``met_by_agent`` is what an agent says, ``verified`` what a check
    of the server found; only server code writes the second, and neither overwrites the other.
    ``private``: kept from an isolated agent, public posts, exports and the repository (B-47).
    """

    __tablename__ = "tickets"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    ticket_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    origin: Mapped[str] = mapped_column(String(30), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    block_kind: Mapped[str | None] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(String(50))
    priority: Mapped[int] = mapped_column(Integer, server_default=text("2"))
    rank: Mapped[int | None] = mapped_column(Integer)
    progress: Mapped[float] = mapped_column(Numeric(5, 2), server_default=text("0"))
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sprint: Mapped[str | None] = mapped_column(String(100), server_default=text("'backlog'"))
    board_column: Mapped[str | None] = mapped_column(String(50), server_default=text("'backlog'"))
    position: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    assigned_to: Mapped[str | None] = mapped_column(String(100))
    tags: Mapped[list | None] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    parent_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.tickets.id"))  # B-39
    met_by_agent: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    met_by: Mapped[str | None] = mapped_column(String(100))
    met_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified: Mapped[str | None] = mapped_column(String(30))  # a mark of the catalog; server code only
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    private: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    attention_after_runs: Mapped[int | None] = mapped_column(Integer)  # B-43: the holder's threshold; information only
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))  # a kind's own fields
    migrated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # when the copy last read its old row


Index("idx_tickets_state", Ticket.state)
Index("idx_tickets_status", Ticket.status)
Index("idx_tickets_origin", Ticket.origin)
Index("idx_tickets_parent", Ticket.parent_id)
Index("idx_tickets_rank", Ticket.rank)


class TicketCriterion(Base):
    """One criterion of a ticket, with the same two marks as the ticket (B-31, B-41)."""

    __tablename__ = "ticket_criteria"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    ticket_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.tickets.id"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    criterion: Mapped[str] = mapped_column(Text, nullable=False)
    met_by_agent: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    met_by: Mapped[str | None] = mapped_column(String(100))
    met_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified: Mapped[str | None] = mapped_column(String(30))  # server code only
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evidence: Mapped[str | None] = mapped_column(Text)  # what the check found; server code only
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))


Index("idx_ticket_criteria_ticket", TicketCriterion.ticket_id, TicketCriterion.position)


class TicketLink(Base):
    """A relation from one ticket to another, of a kind of the catalog (the parent is tickets.parent_id)."""

    __tablename__ = "ticket_links"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    ticket_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.tickets.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    target_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.tickets.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))


Index("uq_ticket_links", TicketLink.ticket_id, TicketLink.kind, TicketLink.target_id, unique=True)
Index("idx_ticket_links_target", TicketLink.target_id)


class TicketRun(Base):
    """One piece of work on a ticket by one session; open until ``ended_at`` is set (B-42).

    session_id and engine_run_id (aria_engine.runs) carry no key: a session is archived and
    purged, and this row stays. ``model`` is an id of aria_models/models.yaml (B-40).
    """

    __tablename__ = "ticket_runs"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    ticket_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.tickets.id"), nullable=False)
    agent_id: Mapped[str | None] = mapped_column(String(100))
    session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    specialist: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    engine_run_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    model: Mapped[str | None] = mapped_column(String(200))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # NULL: the run is open
    outcome: Mapped[str | None] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(Text)


# B-42: one open run per ticket, and one per session of a specialist.
Index("uq_ticket_runs_open_ticket", TicketRun.ticket_id, unique=True, postgresql_where=text("ended_at IS NULL"))
Index("uq_ticket_runs_open_specialist_session", TicketRun.session_id, unique=True,
      postgresql_where=text("ended_at IS NULL AND specialist"))
Index("idx_ticket_runs_ticket", TicketRun.ticket_id, TicketRun.started_at.desc())


class TicketQueueEntry(Base):
    """One ticket an agent queued for the executor (S-226): who gets it and where the ticket goes when it is handed in.

    Open until ``ended_at`` is set; one open entry per ticket. ``claim_key`` is the idempotency
    key of the closing call: a new claim makes a new one, so a claim whose lease ran out closes
    nothing. session_id is the specialist's session of the newest claim and carries no key.
    Clean-up: none. An entry ends (the states: the catalog's executor.entry_states) and is kept
    with its ticket; an expired lease returns it to the queue or ends it as expired. Nothing removes a row.
    """

    __tablename__ = "ticket_queue"
    __table_args__ = (
        CheckConstraint(
            "(entry_kind = 'ticket' AND ticket_id IS NOT NULL AND move_to IS NOT NULL) OR "
            "(entry_kind = 'chat' AND ticket_id IS NULL AND queued_by_session IS NOT NULL "
            "AND work_request_id IS NOT NULL AND work_payload IS NOT NULL)",
            name="ck_ticket_queue_entry_kind",
        ),
        CheckConstraint(
            "entry_kind <> 'chat' OR "
            "((claim_generation IS NULL AND reserved_turn_id IS NULL AND reservation_adopted_at IS NULL) OR "
            "(claim_generation IS NOT NULL AND reserved_turn_id IS NOT NULL))",
            name="ck_ticket_queue_chat_reservation",
        ),
        CheckConstraint(
            "entry_kind <> 'chat' OR "
            "((claim_generation IS NULL AND claim_context IS NULL) OR "
            "(claim_generation IS NOT NULL AND claim_context IS NOT NULL "
            "AND jsonb_typeof(claim_context) = 'object'))",
            name="ck_ticket_queue_chat_claim_context",
        ),
        {"schema": "aria_data"},
    )

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    ticket_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.tickets.id"), nullable=True)
    entry_kind: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'ticket'"))
    work_request_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    work_payload: Mapped[dict | None] = mapped_column(JSONB)
    work_result: Mapped[dict | None] = mapped_column(JSONB)
    claim_generation: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    reserved_turn_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    reservation_adopted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claim_context: Mapped[dict | None] = mapped_column(JSONB)
    # What changes while the claimed work may not: whether its result came back, a stop (aria_engine/orchestration.py).
    work_state: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    queued_by: Mapped[str] = mapped_column(String(100), nullable=False)  # the agent its signature proved
    queued_by_session: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    request_class: Mapped[str | None] = mapped_column(String(30))  # aria_engine.allowance: whose share the work spends
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    focus: Mapped[str | None] = mapped_column(String(100))
    move_to: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    paths: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    claim_key: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    run_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.ticket_runs.id"))
    result_event_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))  # the executor_result event of the ticket
    reason: Mapped[str | None] = mapped_column(Text)  # why it ended without a result
    schedule_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))  # S-272: the schedule whose wake-up this is
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # S-272: the time of that wake-up
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # NULL: the entry is open


Index("uq_ticket_queue_open_ticket", TicketQueueEntry.ticket_id, unique=True, postgresql_where=text("ended_at IS NULL"))
Index("idx_ticket_queue_state", TicketQueueEntry.state, TicketQueueEntry.created_at)
Index(
    "uq_ticket_queue_chat_request", TicketQueueEntry.queued_by_session, TicketQueueEntry.work_request_id,
    unique=True, postgresql_where=text("entry_kind = 'chat'"),
)


class EngineChatDelegationBinding(Base):
    """Current queue-to-turn binding, inserted only by the claim transition trigger."""

    __tablename__ = "chat_delegation_bindings"
    __table_args__ = (
        UniqueConstraint("child_session_id", "turn_id", name="uq_chat_delegation_binding_turn"),
        CheckConstraint("binding_version = 1", name="ck_chat_delegation_binding_version"),
        {"schema": "aria_engine"},
    )

    entry_id: Mapped[Any] = mapped_column(
        UUID(as_uuid=True), ForeignKey("aria_data.ticket_queue.id", ondelete="CASCADE",
                                      name="fk_chat_delegation_entry"), primary_key=True,
    )
    parent_session_id: Mapped[Any] = mapped_column(
        UUID(as_uuid=True), ForeignKey("aria_engine.chat_sessions.id", ondelete="CASCADE",
                                      deferrable=True, initially="DEFERRED",
                                      name="fk_chat_delegation_parent"), nullable=False,
    )
    child_session_id: Mapped[Any] = mapped_column(
        UUID(as_uuid=True), ForeignKey("aria_engine.chat_sessions.id", ondelete="CASCADE",
                                      deferrable=True, initially="DEFERRED",
                                      name="fk_chat_delegation_child"), nullable=False,
    )
    claim_generation: Mapped[Any] = mapped_column(UUID(as_uuid=True), nullable=False)
    turn_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), nullable=False)
    binding_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))


class TicketSchedule(Base):
    """A recurrence, or one time, an agent put on a ticket (S-272): when it is due the ticket is queued for the executor.

    ``every`` is a cadence of the catalog (schedule.cadences) with ``at`` (HH:MM, UTC) and, where the
    cadence needs one, ``weekday``; NULL for one time. ``next_due_at`` is the next wake-up, NULL once
    the schedule ended. Each wake-up is a row of ticket_queue that names this row (schedule_id).
    Clean-up: at most schedule.max_active rows are active; at the bound a new one is not stored and
    the agent is asked which to end. An ended row is kept: the archive. Nothing removes a row.
    """

    __tablename__ = "ticket_schedules"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    ticket_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.tickets.id"), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    every: Mapped[str | None] = mapped_column(String(10))
    at: Mapped[str | None] = mapped_column(String(5))
    weekday: Mapped[str | None] = mapped_column(String(3))
    next_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False)  # whose session a wake-up starts
    focus: Mapped[str | None] = mapped_column(String(100))
    move_to: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    paths: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)  # the agent its signature proved
    created_by_session: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    last_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_entry_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))  # the queue entry of the newest wake-up
    fired: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    skipped: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_by: Mapped[str | None] = mapped_column(String(100))
    reason: Mapped[str | None] = mapped_column(Text)  # why it ended


Index("idx_ticket_schedules_due", TicketSchedule.state, TicketSchedule.next_due_at)


class TicketEvent(Base):
    """What happened to a ticket, who did it and with which key. Append-only: nothing updates or deletes a row."""

    __tablename__ = "ticket_events"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    ticket_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.tickets.id"), nullable=False)
    event: Mapped[str] = mapped_column(String(40), nullable=False)  # the events: the catalog
    actor: Mapped[str | None] = mapped_column(String(100))  # the operator, or an agent its signature proves
    key_class: Mapped[str | None] = mapped_column(String(20))  # auth.key_class
    session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    run_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.ticket_runs.id"))
    from_state: Mapped[str | None] = mapped_column(String(20))
    to_state: Mapped[str | None] = mapped_column(String(20))
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))


Index("idx_ticket_events_ticket", TicketEvent.ticket_id, TicketEvent.created_at)


# Evidence of a ticket (S-222). Clean-up: none. A check result is kept with its ticket, and a
# register entry is kept: it is the record of an operator's decision. Nothing removes a row.

class TicketCheck(Base):
    """One result of one check of the catalog's closed list, on a ticket or on one of its criteria (B-133).

    Every run is a new row. A row writes the server's mark only: ``agent_mark`` is the agent's
    mark as it was when the check ran, and no check changes it. ``settled_for`` says who was
    right where the two marks disagreed (her mark said met, the check failed), once that is known.
    """

    __tablename__ = "ticket_checks"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    ticket_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.tickets.id"), nullable=False)
    criterion_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.ticket_criteria.id"))
    kind: Mapped[str] = mapped_column(String(40), nullable=False)  # a check of the catalog
    params: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    result: Mapped[str] = mapped_column(String(30), nullable=False)  # a value of the catalog's verified mark
    evidence: Mapped[str | None] = mapped_column(Text)  # what the check found
    agent_mark: Mapped[bool | None] = mapped_column(Boolean)  # her mark when the check ran; never written by it
    occasion: Mapped[str] = mapped_column(String(20), nullable=False)  # the catalog's check_occasions
    asked_by: Mapped[str | None] = mapped_column(String(100))
    key_class: Mapped[str | None] = mapped_column(String(20))
    session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    settled_for: Mapped[str | None] = mapped_column(String(20))  # who was right: the catalog's disagreement.right
    settled_by: Mapped[str | None] = mapped_column(String(100))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))


Index("idx_ticket_checks_ticket", TicketCheck.ticket_id, TicketCheck.created_at)


class TicketRegisterEntry(Base):
    """An operator's decision on the idea of a ticket (B-33). Only an operator's decision makes a row.

    ``idea_hash`` is the server's hash of the normalised title: a new title is the same idea
    exactly when its hash is equal. The register informs; no route refuses a ticket because of it.
    """

    __tablename__ = "ticket_register"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    ticket_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_data.tickets.id"), nullable=False)
    ticket_ref: Mapped[str | None] = mapped_column(String(100))  # the ticket_id of that ticket, as it is shown
    idea_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)  # the state the decision left the ticket in
    reason: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[str | None] = mapped_column(String(100))
    key_class: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))


Index("idx_ticket_register_hash", TicketRegisterEntry.idea_hash)



# ── Cache Metric Snapshots ───────────────────────────────────────────────────
# Periodic snapshots of in-process cache performance.  Written by the analytics
# endpoints so cache hit-rates, latency, and timeseries survive restarts.

class CacheMetricSnapshot(Base):
    __tablename__ = "cache_metric_snapshots"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    cache_type: Mapped[str] = mapped_column(String(20), nullable=False)  # 'memory' or 'kg'
    total_hits: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    total_misses: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    total_items: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    hit_rate: Mapped[float] = mapped_column(Float, server_default=text("0"))
    latency_p50: Mapped[float | None] = mapped_column(Float, nullable=True)
    latency_p95: Mapped[float | None] = mapped_column(Float, nullable=True)
    latency_p99: Mapped[float | None] = mapped_column(Float, nullable=True)
    details: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_cache_snap_type_created", CacheMetricSnapshot.cache_type, CacheMetricSnapshot.created_at.desc())
Index("idx_cache_snap_created", CacheMetricSnapshot.created_at.desc())


# ── Data health (DA-9) ───────────────────────────────────────────────────────
# One row a day: the row count of every store and the result of the retrieval canary.
# Clean-up: writing a day's row deletes the rows older than DATA_HEALTH_KEEP_DAYS
# (src/api/routers/data_health.py).
from sqlalchemy import Date


class DataHealthDaily(Base):
    __tablename__ = "data_health_daily"
    __table_args__ = {"schema": "aria_data"}

    day: Mapped[Any] = mapped_column(Date, primary_key=True)  # UTC
    counts: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    canary: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


# ── Skill Invocations (S5-07) ────────────────────────────────────────────────

class SkillInvocation(Base):
    __tablename__ = "skill_invocations"
    __table_args__ = {"schema": "aria_data"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    skill_name: Mapped[str] = mapped_column(String(100), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False)
    agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    success: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    error_type: Mapped[str | None] = mapped_column(String(100))
    tokens_used: Mapped[int | None] = mapped_column(Integer)
    model_used: Mapped[str | None] = mapped_column(String(100))
    result_count: Mapped[int | None] = mapped_column(Integer)  # rows a search or read tool answered
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_invocation_skill", SkillInvocation.skill_name)
Index("idx_invocation_created", SkillInvocation.created_at.desc())
Index("idx_invocation_success", SkillInvocation.success)
Index("idx_invocation_agent", SkillInvocation.agent_id)


# ── Aria Engine (v2.0) ───────────────────────────────────────────────────────
# Standalone engine tables — native runtime state


class EngineChatSession(Base):
    __tablename__ = "chat_sessions"
    __table_args__ = (
        CheckConstraint("jsonb_typeof(active_turns) = 'object'", name="ck_chat_sessions_active_turns_object"),
        {"schema": "aria_engine"},
    )

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False, server_default=text("'aria'"))
    session_type: Mapped[str] = mapped_column(String(50), nullable=False, server_default=text("'interactive'"))
    # S-176: 'private' is a session that is not kept (aria_engine/private_session.py); set at creation.
    privacy_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'normal'"))
    # S-175: whose the row is, its class and who wrote it (aria_engine/memory_scope.py). Set by the server.
    owner_id: Mapped[str] = mapped_column(String(100), nullable=False, server_default=_SCOPE_OWNER)
    sensitivity: Mapped[str] = mapped_column(String(20), nullable=False, server_default=_SCOPE_CLASS)
    provenance: Mapped[str] = mapped_column(String(50), nullable=False, server_default=text("'unknown'"))
    title: Mapped[str | None] = mapped_column(String(500))
    system_prompt: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(200))
    temperature: Mapped[float] = mapped_column(Float, server_default=text("0.7"))
    max_tokens: Mapped[int] = mapped_column(Integer, server_default=text("4096"))
    context_window: Mapped[int] = mapped_column(Integer, server_default=text("50"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
    active_turns: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    message_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    total_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    total_cost: Mapped[float] = mapped_column(Numeric(10, 6), server_default=text("0"))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    messages: Mapped[list["EngineChatMessage"]] = relationship("EngineChatMessage", back_populates="session", cascade="all, delete-orphan")


Index("idx_ecs_agent", EngineChatSession.agent_id)
Index("idx_ecs_status", EngineChatSession.status)
Index("idx_ecs_created", EngineChatSession.created_at)
# Performance indexes for session listing (S6-perf)
Index("idx_ecs_updated_desc", EngineChatSession.updated_at.desc())
Index("idx_ecs_session_type", EngineChatSession.session_type)
Index("idx_ecs_status_updated", EngineChatSession.status, EngineChatSession.updated_at.desc())


class EngineChatTurnOrigin(Base):
    """Server-recorded class and agent for one committed turn."""

    __tablename__ = "chat_turn_origins"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "user_message_id"],
            ["aria_engine.chat_messages.session_id", "aria_engine.chat_messages.id"],
            ondelete="CASCADE", name="fk_chat_turn_origin_user_message",
        ),
        UniqueConstraint("user_message_id", name="uq_chat_turn_origin_user_message"),
        CheckConstraint(
            "request_class IN ('agent', 'operator_chat', 'operator_jobs')",
            name="ck_chat_turn_origins_request_class",
        ),
        {"schema": "aria_engine"},
    )

    session_id: Mapped[Any] = mapped_column(
        UUID(as_uuid=True), ForeignKey("aria_engine.chat_sessions.id", ondelete="CASCADE"), primary_key=True,
    )
    turn_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_message_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), nullable=False)
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    request_class: Mapped[str] = mapped_column(String(30), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))


class EngineChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        UniqueConstraint("session_id", "id", name="uq_ecm_session_id"),
        {"schema": "aria_engine"},
    )

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    session_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_engine.chat_sessions.id", ondelete="CASCADE"), nullable=False)
    # External peer attribution is separate from the local execution agent in agent_id.
    participant_kind: Mapped[str | None] = mapped_column(String(30))
    actor_principal_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    agent_id: Mapped[str | None] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    thinking: Mapped[str | None] = mapped_column(Text)
    tool_calls: Mapped[dict | None] = mapped_column(JSONB)
    tool_results: Mapped[dict | None] = mapped_column(JSONB)
    client_message_id: Mapped[str | None] = mapped_column(String(128))
    model: Mapped[str | None] = mapped_column(String(200))
    tokens_input: Mapped[int | None] = mapped_column(Integer)
    tokens_output: Mapped[int | None] = mapped_column(Integer)
    cost: Mapped[float | None] = mapped_column(Numeric(10, 6))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_DIMENSIONS), nullable=True) if HAS_PGVECTOR else mapped_column(JSONB, nullable=True)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))

    session: Mapped["EngineChatSession"] = relationship("EngineChatSession", back_populates="messages")


class EngineChatTurnCompletion(Base):
    """A committed final answer for the exact turn and session that produced it."""

    __tablename__ = "chat_turn_completions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "turn_id"],
            ["aria_engine.chat_turn_origins.session_id", "aria_engine.chat_turn_origins.turn_id"],
            ondelete="CASCADE", name="fk_chat_turn_completion_origin",
        ),
        ForeignKeyConstraint(
            ["session_id", "assistant_message_id"],
            ["aria_engine.chat_messages.session_id", "aria_engine.chat_messages.id"],
            ondelete="CASCADE", name="fk_chat_turn_completion_message",
        ),
        UniqueConstraint("assistant_message_id", name="uq_chat_turn_completion_message"),
        {"schema": "aria_engine"},
    )

    session_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True)
    turn_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True)
    assistant_message_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))


Index("idx_ecm_agent", EngineChatMessage.agent_id)
# The unique index behind message de-duplication: one user message per session and client_message_id (DA-10).
Index(
    "uq_ecm_session_client_message_id_user", EngineChatMessage.session_id, EngineChatMessage.client_message_id,
    unique=True, postgresql_where=text("role = 'user' AND client_message_id IS NOT NULL AND client_message_id <> ''"),
)
Index("idx_ecm_session", EngineChatMessage.session_id)
Index("idx_ecm_role", EngineChatMessage.role)
Index("idx_ecm_created", EngineChatMessage.created_at)
Index("idx_ecm_client_message_id", EngineChatMessage.client_message_id)
# Composite index for message retrieval by session (S6-perf)
Index("idx_ecm_session_created", EngineChatMessage.session_id, EngineChatMessage.created_at)


class EngineChatSessionArchive(Base):
    """Archived copy of engine chat sessions (internal, non-public)."""

    __tablename__ = "chat_sessions_archive"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True)
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    session_type: Mapped[str] = mapped_column(String(50), nullable=False)
    # S-175: whose the row is, its class and who wrote it (aria_engine/memory_scope.py). Set by the server.
    owner_id: Mapped[str] = mapped_column(String(100), nullable=False, server_default=_SCOPE_OWNER)
    sensitivity: Mapped[str] = mapped_column(String(20), nullable=False, server_default=_SCOPE_CLASS)
    provenance: Mapped[str] = mapped_column(String(50), nullable=False, server_default=text("'unknown'"))
    title: Mapped[str | None] = mapped_column(String(500))
    system_prompt: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(200))
    temperature: Mapped[float] = mapped_column(Float, server_default=text("0.7"))
    max_tokens: Mapped[int] = mapped_column(Integer, server_default=text("4096"))
    context_window: Mapped[int] = mapped_column(Integer, server_default=text("50"))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    message_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    total_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    total_cost: Mapped[float] = mapped_column(Numeric(10, 6), server_default=text("0"))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))

    messages: Mapped[list["EngineChatMessageArchive"]] = relationship(
        "EngineChatMessageArchive",
        back_populates="session",
        cascade="all, delete-orphan",
    )


Index("idx_ecsa_archived", EngineChatSessionArchive.archived_at.desc())
Index("idx_ecsa_session_type", EngineChatSessionArchive.session_type)
Index("idx_ecsa_status", EngineChatSessionArchive.status)
Index("idx_ecsa_updated", EngineChatSessionArchive.updated_at.desc())


class EngineChatMessageArchive(Base):
    """Archived copy of engine chat messages (internal, non-public)."""

    __tablename__ = "chat_messages_archive"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True)
    session_id: Mapped[Any] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("aria_engine.chat_sessions_archive.id", ondelete="CASCADE"),
        nullable=False,
    )
    participant_kind: Mapped[str | None] = mapped_column(String(30))
    actor_principal_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    agent_id: Mapped[str | None] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    thinking: Mapped[str | None] = mapped_column(Text)
    tool_calls: Mapped[dict | None] = mapped_column(JSONB)
    tool_results: Mapped[dict | None] = mapped_column(JSONB)
    client_message_id: Mapped[str | None] = mapped_column(String(128))
    model: Mapped[str | None] = mapped_column(String(200))
    tokens_input: Mapped[int | None] = mapped_column(Integer)
    tokens_output: Mapped[int | None] = mapped_column(Integer)
    cost: Mapped[float | None] = mapped_column(Numeric(10, 6))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_DIMENSIONS), nullable=True) if HAS_PGVECTOR else mapped_column(JSONB, nullable=True)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))

    session: Mapped["EngineChatSessionArchive"] = relationship(
        "EngineChatSessionArchive",
        back_populates="messages",
    )


Index("idx_ecma_session", EngineChatMessageArchive.session_id)
Index("idx_ecma_role", EngineChatMessageArchive.role)
Index("idx_ecma_created", EngineChatMessageArchive.created_at)
Index("idx_ecma_archived", EngineChatMessageArchive.archived_at.desc())
Index("idx_ecma_session_created", EngineChatMessageArchive.session_id, EngineChatMessageArchive.created_at)
# GIN trigram index for ILIKE text search on archived message content (P0-1)
Index("idx_ecma_content_trgm", EngineChatMessageArchive.content, postgresql_using="gin", postgresql_ops={"content": "gin_trgm_ops"})
# HNSW vector indexes for embedding similarity search (P1-4)
if HAS_PGVECTOR:
    Index("idx_ecm_embedding_hnsw", EngineChatMessage.embedding, postgresql_using="hnsw", postgresql_with={"m": 16, "ef_construction": 64}, postgresql_ops={"embedding": "vector_cosine_ops"})
    Index("idx_ecma_embedding_hnsw", EngineChatMessageArchive.embedding, postgresql_using="hnsw", postgresql_with={"m": 16, "ef_construction": 64}, postgresql_ops={"embedding": "vector_cosine_ops"})


class EngineCronJob(Base):
    __tablename__ = "cron_jobs"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    schedule: Mapped[str] = mapped_column(String(100), nullable=False)
    agent_id: Mapped[str] = mapped_column(String(100), server_default=text("'aria'"))
    model: Mapped[str | None] = mapped_column(String(200), nullable=True, doc="LLM model override for this cron job")
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    payload_type: Mapped[str] = mapped_column(String(50), server_default=text("'prompt'"))
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    session_mode: Mapped[str] = mapped_column(String(50), server_default=text("'isolated'"))
    max_duration_seconds: Mapped[int] = mapped_column(Integer, server_default=text("300"))
    retry_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(20))
    last_duration_ms: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    run_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    success_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    fail_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_ecj_enabled", EngineCronJob.enabled)
Index("idx_ecj_next_run", EngineCronJob.next_run_at)


class EngineRun(Base):
    """One run: an attempt of a scheduled job, or a turn of a delegated session (DA-4).

    Written by aria_engine/runs.py only: the scheduler writes the runs of its jobs, the engine
    the delegated ones. job_id, session_id and agent_id carry no key: a job can be removed, and
    a session moves to the archive and is purged later (B-60), while its run stays.
    Clean-up: none. A run row is never removed, also not when its session is purged.
    """

    __tablename__ = "runs"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # kinds and outcomes: aria_engine/runs.py
    job_id: Mapped[str | None] = mapped_column(String(100))
    session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    agent_id: Mapped[str | None] = mapped_column(String(100))
    parent_run_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True), ForeignKey("aria_engine.runs.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # NULL: the run is open
    outcome: Mapped[str | None] = mapped_column(String(20))
    provider_requests: Mapped[int | None] = mapped_column(Integer)  # counted from its usage rows when it ended
    error: Mapped[str | None] = mapped_column(Text)


Index("idx_runs_session", EngineRun.session_id)
Index("idx_runs_job_started", EngineRun.job_id, EngineRun.started_at.desc())
Index("idx_runs_started", EngineRun.started_at.desc())


class ExternalActorPrincipal(Base):
    """A separately authenticated peer, never a local agent or operator.

    The label is display-only. The credential digest and the task grants establish
    identity and access; neither an actor id nor a label carries authority.
    """

    __tablename__ = "external_actor_principals"
    __table_args__ = (
        UniqueConstraint("credential_hash", name="uq_external_actor_credential_hash"),
        {"schema": "aria_engine"},
    )

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(100), nullable=False)
    credential_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    created_by_session_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index("idx_external_actor_principals_owner", ExternalActorPrincipal.owner_id)
Index("idx_external_actor_principals_status", ExternalActorPrincipal.status)


class ExternalActorTask(Base):
    """A peer contribution linked to an existing Aria session and run lineage.

    This is an exchange record, not a local agent run or a second task scheduler.
    Session context is the explicit JSON snapshot supplied by Aria at creation;
    the actor API never reads the linked session transcript. Rows stay with normal
    archived sessions and are removed with private-session content.
    """

    __tablename__ = "external_actor_tasks"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    principal_id: Mapped[Any] = mapped_column(
        UUID(as_uuid=True), ForeignKey("aria_engine.external_actor_principals.id", ondelete="CASCADE"), nullable=False,
    )
    owner_id: Mapped[str] = mapped_column(String(100), nullable=False)
    initiated_by_agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    initiated_by_session_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), nullable=False)
    session_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), nullable=False)
    run_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    parent_run_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    request_text: Mapped[str] = mapped_column(Text, nullable=False)
    context_snapshot: Mapped[dict | None] = mapped_column(JSONB)
    allow_aria_request: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'pending'"))
    result: Mapped[dict | None] = mapped_column(JSONB)
    next_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index("idx_external_actor_tasks_principal", ExternalActorTask.principal_id, ExternalActorTask.created_at.desc())
Index("idx_external_actor_tasks_session", ExternalActorTask.session_id)
Index("idx_external_actor_tasks_run", ExternalActorTask.run_id)


class ExternalActorEvent(Base):
    """Durable, replayable peer activity for one explicitly granted task."""

    __tablename__ = "external_actor_events"
    __table_args__ = (
        UniqueConstraint("task_id", "event_id", name="uq_external_actor_event_id"),
        UniqueConstraint("task_id", "sequence", name="uq_external_actor_event_sequence"),
        {"schema": "aria_engine"},
    )

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    task_id: Mapped[Any] = mapped_column(
        UUID(as_uuid=True), ForeignKey("aria_engine.external_actor_tasks.id", ondelete="CASCADE"), nullable=False,
    )
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    event_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), nullable=False)
    sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    principal_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    partial: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    turn_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'not_requested'"))
    turn_result: Mapped[dict | None] = mapped_column(JSONB)
    session_id: Mapped[Any] = mapped_column(UUID(as_uuid=True), nullable=False)
    run_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_external_actor_events_task_sequence", ExternalActorEvent.task_id, ExternalActorEvent.sequence)


class EngineAgentState(Base):
    __tablename__ = "agent_state"
    __table_args__ = {"schema": "aria_engine"}

    agent_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(String(200))
    agent_type: Mapped[str] = mapped_column(String(30), server_default=text("'agent'"), comment="agent, sub_agent, sub_aria, swarm, focus")
    parent_agent_id: Mapped[str | None] = mapped_column(String(100), comment="Parent agent for hierarchy")
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    fallback_model: Mapped[str | None] = mapped_column(String(200), comment="Fallback model if primary fails")
    temperature: Mapped[float] = mapped_column(Float, server_default=text("0.7"))
    max_tokens: Mapped[int] = mapped_column(Integer, server_default=text("4096"))
    system_prompt: Mapped[str | None] = mapped_column(Text)
    focus_type: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'idle'"))
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    skills: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"), comment="Assigned skill names")
    capabilities: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"), comment="Agent capabilities")
    current_session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    current_task: Mapped[str | None] = mapped_column(Text)
    consecutive_failures: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    pheromone_score: Mapped[float] = mapped_column(Numeric(5, 3), server_default=text("0.500"))
    timeout_seconds: Mapped[int] = mapped_column(Integer, server_default=text("600"))
    rate_limit: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"), comment="Rate limit config")
    last_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    app_managed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), comment="True = edited via API/UI, sync will skip")
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


class FocusProfileEntry(Base):
    """
    A named personality layer for agents.
    Composes additively on top of an agent's base system_prompt.
    effective_prompt = base_prompt + "\\n\\n---\\n" + system_prompt_addon
    """
    __tablename__ = "focus_profiles"
    __table_args__ = {"schema": "aria_engine"}

    focus_id: Mapped[str] = mapped_column(
        String(50), primary_key=True,
        comment="Slug key, e.g. 'devsecops', 'creative'"
    )
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    emoji: Mapped[str] = mapped_column(String(10), server_default=text("'🎯'"))
    description: Mapped[str | None] = mapped_column(Text)

    # Personality
    tone: Mapped[str] = mapped_column(
        String(30), server_default=text("'neutral'"),
        comment="precise | analytical | playful | formal | warm | blunt"
    )
    style: Mapped[str] = mapped_column(
        String(30), server_default=text("'directive'"),
        comment="directive | socratic | analytical | narrative | concise"
    )

    # Delegation: 1=L1(orchestrator), 2=L2(specialist), 3=L3(ephemeral)
    delegation_level: Mapped[int] = mapped_column(
        Integer, server_default=text("2")
    )

    # Token discipline — hard ceiling enforced by agent_pool.py S-74
    token_budget_hint: Mapped[int] = mapped_column(
        Integer, server_default=text("2000"),
        comment="Soft max_tokens ceiling when this focus is active"
    )

    # Temperature — additive delta, applied to agent.temperature in S-73
    temperature_delta: Mapped[float] = mapped_column(
        Float, server_default=text("0.0"),
        comment="+0.3 for creative, -0.2 for precise. Clamped 0.0–1.0."
    )

    # Routing keywords — replaces hardcoded SPECIALTY_PATTERNS in S-72
    expertise_keywords: Mapped[list] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb"),
        comment="Keyword fragments for specialty routing. Built into regex alternation."
    )

    # Prompt layer — appended to base system_prompt at call time (S-73)
    system_prompt_addon: Mapped[str | None] = mapped_column(
        Text,
        comment="Injected after agent base prompt. Additive only, never replaces."
    )

    # Optional model override — stores slug from models.yaml, not hardcoded name
    model_override: Mapped[str | None] = mapped_column(
        String(200),
        comment="Model ID slug resolved via models.yaml."
    )

    # Skills auto-injected when focus is activated
    auto_skills: Mapped[list] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )

    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("NOW()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("NOW()")
    )

    def to_dict(self) -> dict:
        """Return JSON-serializable dict. Used by engine_focus router (S-71)."""
        return {
            "focus_id": self.focus_id,
            "display_name": self.display_name,
            "emoji": self.emoji,
            "description": self.description,
            "tone": self.tone,
            "style": self.style,
            "delegation_level": self.delegation_level,
            "token_budget_hint": self.token_budget_hint,
            "temperature_delta": self.temperature_delta,
            "expertise_keywords": self.expertise_keywords or [],
            "system_prompt_addon": self.system_prompt_addon,
            "model_override": self.model_override,
            "auto_skills": self.auto_skills or [],
            "enabled": self.enabled,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


Index("idx_focus_profiles_enabled", FocusProfileEntry.enabled)


class EngineConfigEntry(Base):
    __tablename__ = "config"
    __table_args__ = {"schema": "aria_engine"}

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    updated_by: Mapped[str] = mapped_column(String(100), server_default=text("'system'"))


class EngineAgentTool(Base):
    __tablename__ = "agent_tools"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    skill_name: Mapped[str] = mapped_column(String(100), nullable=False)
    function_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    parameters: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_eat_agent", EngineAgentTool.agent_id)


# ── LLM Model Catalog (DB-backed) ────────────────────────────────────────────
# Persistent model catalog — seeded from models.yaml, editable via API/UI.


class LlmModelEntry(Base):
    """One LLM model available in the system.

    Seeded from ``models.yaml`` at startup. The catalog owns available IDs;
    admin edits to catalog entries are preserved until a forced sync.
    """
    __tablename__ = "llm_models"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[str] = mapped_column(String(100), primary_key=True, comment="Short model catalog ID.")
    name: Mapped[str] = mapped_column(String(300), nullable=False, comment="Human-readable display name")
    provider: Mapped[str] = mapped_column(String(50), nullable=False, server_default=text("'litellm'"), comment="Provider group (litellm, ollama, openrouter …)")
    tier: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'free'"), comment="Cost tier: local / free / paid")
    reasoning: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    vision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    tool_calling: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    input_types: Mapped[list] = mapped_column(JSONB, server_default=text("'[\"text\"]'::jsonb"), comment="['text'], ['text','image'], …")
    context_window: Mapped[int] = mapped_column(Integer, server_default=text("8192"))
    max_tokens: Mapped[int] = mapped_column(Integer, server_default=text("4096"))
    cost_input: Mapped[float] = mapped_column(Numeric(12, 6), server_default=text("0"), comment="$/1M input tokens")
    cost_output: Mapped[float] = mapped_column(Numeric(12, 6), server_default=text("0"), comment="$/1M output tokens")
    cost_cache_read: Mapped[float] = mapped_column(Numeric(12, 6), server_default=text("0"))
    litellm_model: Mapped[str | None] = mapped_column(String(300), comment="litellm SDK model string from models.yaml.")
    litellm_api_key: Mapped[str | None] = mapped_column(String(500), comment="'os.environ/VAR' or raw key")
    litellm_api_base: Mapped[str | None] = mapped_column(String(500), comment="Per-model API base URL")
    route_skill: Mapped[str | None] = mapped_column(String(100))
    aliases: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("100"))
    app_managed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), comment="True = edited via API/UI, sync will skip")
    extra: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"), comment="Arbitrary extra config")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


Index("idx_llm_models_provider", LlmModelEntry.provider)
Index("idx_llm_models_tier", LlmModelEntry.tier)
Index("idx_llm_models_enabled", LlmModelEntry.enabled)


# ── Engine Resilience State (R-01 / R-02) ────────────────────────────────────
# Persisted to aria_engine schema via SQLAlchemy — no Redis, no raw SQL.


class EngineCircuitBreakerState(Base):
    """Persisted circuit-breaker state for cross-restart recovery (R-01).

    Written by ``CircuitBreaker.persist(db)`` and read by
    ``CircuitBreaker.restore(name, db)``.  The in-memory hot-path is
    unchanged; DB writes are fire-and-forget upserts.
    """

    __tablename__ = "circuit_breaker_state"
    __table_args__ = {"schema": "aria_engine"}

    name: Mapped[str] = mapped_column(
        String(100), primary_key=True,
        comment="Breaker identity key, e.g. 'llm' or 'skill:api_client'",
    )
    failures: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    opened_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="Wall-clock UTC instant when breaker was opened; NULL when closed",
    )
    state: Mapped[str] = mapped_column(
        String(20), server_default=text("'closed'"),
        comment="closed | open | half-open",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("NOW()"),
        onupdate=text("NOW()"),
    )


Index("idx_ecb_state", EngineCircuitBreakerState.state)
Index("idx_ecb_updated", EngineCircuitBreakerState.updated_at.desc())


class EngineProviderQuotaState(Base):
    """What a provider last reported for one quota, and until when the gateway holds requests back.

    One row per quota key (``retry_policy.quota_key`` in models.yaml), overwritten: a reported
    fact with its time, never a balance. ``reported_*`` is written by aria_engine/allowance.py
    (S-147); ``blocked_*`` belongs to the gateway's quota block (S-146) and is NULL without it.
    """

    __tablename__ = "provider_quota_state"
    __table_args__ = {"schema": "aria_engine"}

    quota_key: Mapped[str] = mapped_column(String(100), primary_key=True)
    reported_limit: Mapped[int | None] = mapped_column(Integer)
    reported_used: Mapped[int | None] = mapped_column(Integer)
    reported_remaining: Mapped[int | None] = mapped_column(Integer)
    reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    blocked_rule: Mapped[str | None] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))


class EngineAllowanceMove(Base):
    """What the agent moved inside its own share of the allowance (S-276): requests held back, or brought forward.

    Read by aria_engine/allowance.py for the UTC day the row was made on; it never counts after
    ``until_at`` (at the latest the provider's reset) or once ``ended_at`` is set. ``ticket_id`` is the
    ticket a hold is for and carries no key. Never a balance, a reserve or a counter.
    Clean-up: nothing removes a row. Rows of earlier days are the archive; allowance.moves.per_day
    (aria_models/models.yaml) bounds the rows of a day.
    """

    __tablename__ = "allowance_moves"
    __table_args__ = {"schema": "aria_engine"}

    id: Mapped[Any] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # a key of allowance.moves.kinds
    requests: Mapped[int] = mapped_column(Integer, nullable=False)
    ticket_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    note: Mapped[str | None] = mapped_column(Text)
    until_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)  # the agent its signature proved
    created_by_session: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_reason: Mapped[str | None] = mapped_column(Text)


Index("idx_allowance_moves_day", EngineAllowanceMove.created_at)


class EngineRateLimitWindow(Base):
    """Persisted sliding-window event log for rate limiting (R-02).

    Each row is keyed by ``(window_key, window_type)`` and stores a JSONB
    array of ISO-8601 UTC timestamps representing recent events.
    Old timestamps are pruned on every write — rows stay small.

    ``window_type`` is one of ``'session'`` or ``'agent'``.
    ``window_key``  is a session UUID string or an agent_id string.
    """

    __tablename__ = "rate_limit_windows"
    __table_args__ = (
        UniqueConstraint("window_key", "window_type", name="uq_rlw_key_type"),
        {"schema": "aria_engine"},
    )

    id: Mapped[Any] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()"),
    )
    window_key: Mapped[str] = mapped_column(String(200), nullable=False)
    window_type: Mapped[str] = mapped_column(
        String(10), nullable=False,
        comment="'session' or 'agent'",
    )
    events: Mapped[list] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb"),
        comment="ISO-8601 UTC timestamps of rate-limit events within the last hour",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("NOW()"),
        onupdate=text("NOW()"),
    )


Index("idx_rlw_key_type", EngineRateLimitWindow.window_key, EngineRateLimitWindow.window_type)
Index("idx_rlw_updated", EngineRateLimitWindow.updated_at.desc())
