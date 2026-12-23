"""
Native Session Manager — PostgreSQL-backed session lifecycle (ORM).

Uses SQLAlchemy ORM models (EngineChatSession, EngineChatMessage) instead of
raw SQL.  All schema-awareness comes from the model __table_args__.

Replaces aria_skills/session_manager with direct DB access:
- No sessions.json, no JSONL files
- Full CRUD via ORM on chat_sessions + chat_messages
- Native pagination, search, and filtering
- Backward-compatible method signatures
- Agent-scoped queries via agent_id parameter
"""
import asyncio
import logging
import time
from datetime import datetime, timezone, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select, insert, update, delete, func, and_, or_, cast, literal
from sqlalchemy.dialects.postgresql import JSONB as PG_JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from aria_engine.config import EngineConfig
from aria_engine.conversation_summary import without_summary
from aria_engine.exceptions import EngineError, SessionBusy
from aria_engine import private_session
from aria_engine.session_titles import resolve_session_title
from aria_engine.tickets.kept import sessions_not_held, telegram_chat_not_in_use
from aria_engine.turns_in_progress import running_sessions
from db.models import (
    Base,
    EngineChatSession,
    EngineChatMessage,
    EngineChatSessionArchive,
    EngineChatMessageArchive,
    ExternalActorTask,
)

logger = logging.getLogger("aria.engine.session_manager")


class _SessionHeld(Exception):
    pass


LIFECYCLE_WAIT_SECONDS = 5.0


async def _wait_for_lifecycle(attempt):
    """Try until the session is free; SessionBusy when it is not in time, so the caller is told."""
    deadline = time.monotonic() + LIFECYCLE_WAIT_SECONDS
    while True:
        try:
            return await attempt()
        except _SessionHeld:
            if time.monotonic() >= deadline:
                raise SessionBusy(
                    "The session is still answering, or work it handed to another agent is not finished. "
                    "Nothing was changed; try again when it is done."
                ) from None
            await asyncio.sleep(0.5)


async def _normal_lifecycle_unheld(session, session_id: str) -> bool:
    from aria_engine.tickets.kept import session_has_no_active_turns

    check = await session.execute(
        select(EngineChatSession.id).where(
            EngineChatSession.id == session_id,
            sessions_not_held(),
            session_has_no_active_turns(),
        )
    )
    return check.first() is not None

# Defaults
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 200
MAX_CHILD_ROWS = 500  # sub-sessions one read of list_sessions_started_by answers


def _started_by(model, metadata_key: str, parent_ids: list[str], limit: int):
    """SELECT of the sessions of ``model`` (working or archive table) that the given sessions started."""
    starter = model.metadata_json[metadata_key].astext
    return select(model).where(starter.in_(parent_ids)).order_by(model.created_at.asc()).limit(limit)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _child_session(row, archived: bool, metadata_key: str) -> dict[str, Any]:
    """A session another session started, as the lists show it under its parent."""
    metadata = dict(row.metadata_json) if row.metadata_json else {}
    return {
        "session_id": str(row.id),
        "parent_session_id": str(metadata.get(metadata_key)),
        "archived": archived,
        "agent_id": row.agent_id or "unknown",
        "session_type": row.session_type,
        "title": resolve_session_title(row.title, row.session_type, metadata or None, row.created_at),
        "job_name": metadata.get("job_name"),
        "model": row.model,
        "status": "archived" if archived else (row.status or "active"),
        "message_count": row.message_count or 0,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
        "archived_at": _iso(getattr(row, "archived_at", None)),
    }
MAX_TITLE_LENGTH = 200
MAX_MESSAGE_LENGTH = EngineConfig.limits.max_message_length  # 100KB per message


def _sessions_at_work() -> list[UUID]:
    """The sessions whose turn is running now: their messages are stored when the turn ends."""
    at_work = []
    for session_id in running_sessions():
        try:
            at_work.append(UUID(session_id))
        except ValueError:
            continue
    return at_work


class NativeSessionManager:
    """
    PostgreSQL-backed session manager (ORM).

    Manages the full lifecycle of chat sessions and messages
    using aria_engine.chat_sessions and aria_engine.chat_messages.

    Usage:
        mgr = NativeSessionManager(db_engine)

        # Create session
        session = await mgr.create_session(
            agent_id="aria-talk",
            title="Morning chat",
        )

        # Add messages
        await mgr.add_message(
            session_id=session["session_id"],
            role="user",
            content="Hello!",
        )

        # Get full conversation
        messages = await mgr.get_messages(session["session_id"])

        # List sessions with search
        sessions = await mgr.list_sessions(
            agent_id="aria-talk",
            search="morning",
            limit=10,
        )
    """

    def __init__(self, db_engine: AsyncEngine):
        self._db = db_engine
        self._async_session = async_sessionmaker(
            db_engine, expire_on_commit=False,
        )

    # ── Session CRUD ──────────────────────────────────────────

    async def create_session(
        self,
        agent_id: str = "main",
        title: str | None = None,
        session_type: str = "chat",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Create a new chat session.

        Args:
            agent_id: Owning agent ID.
            title: Session title (auto-generated if None).
            session_type: Type ('chat', 'roundtable', 'cron').
            metadata: Optional JSON metadata.

        Returns:
            Session dict with session_id, title, agent_id, etc.
        """
        session_id = str(uuid4())
        if not title:
            title = f"Session {session_id[:8]}"
        title = title[:MAX_TITLE_LENGTH]

        async with self._async_session() as session:
            async with session.begin():
                obj = EngineChatSession(
                    id=session_id,
                    title=title,
                    agent_id=agent_id,
                    session_type=session_type,
                    metadata_json=metadata or {},
                )
                session.add(obj)
                await session.flush()

                logger.info(
                    "Created session %s for %s: %s",
                    session_id, agent_id, title,
                )

                return {
                    "session_id": str(obj.id),
                    "title": resolve_session_title(
                        obj.title,
                        obj.session_type,
                        dict(obj.metadata_json) if obj.metadata_json else None,
                        obj.created_at,
                    ),
                    "agent_id": obj.agent_id,
                    "session_type": obj.session_type,
                    "created_at": obj.created_at.isoformat(),
                    "message_count": 0,
                }

    async def stored_agent_id(self, session_id: str) -> str | None:
        """
        The agent of a session as its row stores it, in the working table or the archive.

        None for a session stored nowhere and for a row without an agent
        (get_session answers "unknown" for that row, and for an agent of that name).
        """
        async with self._async_session() as session:
            for model in (EngineChatSession, EngineChatSessionArchive):
                row = (await session.execute(select(model.agent_id).where(model.id == session_id))).first()
                if row:
                    return row[0] or None
        return None

    async def get_session(
        self,
        session_id: str,
    ) -> dict[str, Any] | None:
        """
        Get session details by ID.

        Returns:
            Session dict or None if not found.
        """
        stmt = (
            select(
                EngineChatSession,
                func.count(EngineChatMessage.id).label("message_count"),
                func.max(EngineChatMessage.created_at).label("last_message_at"),
            )
            .outerjoin(
                EngineChatMessage,
                EngineChatMessage.session_id == EngineChatSession.id,
            )
            .where(EngineChatSession.id == session_id)
            .group_by(EngineChatSession.id)
        )

        archive_stmt = (
            select(
                EngineChatSessionArchive,
                func.count(EngineChatMessageArchive.id).label("message_count"),
                func.max(EngineChatMessageArchive.created_at).label("last_message_at"),
            )
            .outerjoin(
                EngineChatMessageArchive,
                EngineChatMessageArchive.session_id == EngineChatSessionArchive.id,
            )
            .where(EngineChatSessionArchive.id == session_id)
            .group_by(EngineChatSessionArchive.id)
        )

        async with self._async_session() as session:
            result = await session.execute(stmt)
            row = result.first()

            if row:
                s = row[0]
                return {
                    "session_id": str(s.id),
                    "title": resolve_session_title(
                        s.title,
                        s.session_type,
                        dict(s.metadata_json) if s.metadata_json else None,
                        s.created_at,
                    ),
                    "agent_id": s.agent_id or "unknown",
                    "session_type": s.session_type,
                    "model": s.model,
                    "status": s.status or "active",
                    "metadata": without_summary(s.metadata_json) or None,
                    "message_count": row.message_count,
                    "created_at": s.created_at.isoformat(),
                    "updated_at": s.updated_at.isoformat() if s.updated_at else None,
                    "last_message_at": (
                        row.last_message_at.isoformat()
                        if row.last_message_at
                        else None
                    ),
                    "source_table": "working",
                    "privacy_mode": s.privacy_mode or private_session.NORMAL,
                "sensitivity": s.sensitivity,
                }

            archive_result = await session.execute(archive_stmt)
            archive_row = archive_result.first()

        if not archive_row:
            return None

        s = archive_row[0]
        return {
            "session_id": str(s.id),
            "title": resolve_session_title(
                s.title,
                s.session_type,
                dict(s.metadata_json) if s.metadata_json else None,
                s.created_at,
            ),
            "agent_id": s.agent_id or "unknown",
            "session_type": s.session_type,
            "model": s.model,
            "status": s.status or "archived",
            "metadata": without_summary(s.metadata_json) or None,
            "message_count": archive_row.message_count,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None,
            "last_message_at": (
                archive_row.last_message_at.isoformat()
                if archive_row.last_message_at
                else None
            ),
            "source_table": "archive",
        }

    async def list_sessions(
        self,
        agent_id: str | None = None,
        session_type: str | None = None,
        exclude_types: list[str] | None = None,
        search: str | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
        offset: int = 0,
        sort: str = "updated_at",
        order: str = "desc",
        exclude_metadata_key: str | None = None,
    ) -> dict[str, Any]:
        """
        List sessions with filtering, search, and pagination.

        Args:
            agent_id: Filter by agent.
            session_type: Filter by type ('chat', 'roundtable', 'cron').
            exclude_types: Exclude sessions with these session_type values.
            exclude_metadata_key: Exclude sessions whose metadata holds this key.
            search: Full-text search in title and messages.
            limit: Page size (max 100).
            offset: Offset for pagination.
            sort: Sort field ('created_at', 'updated_at', 'title').
            order: Sort order ('asc', 'desc').

        Returns:
            Dict with 'sessions' list, 'total' count, pagination info.
        """
        limit = min(max(limit, 1), MAX_PAGE_SIZE)

        # Validate sort
        allowed_sorts = {"created_at", "updated_at", "title"}
        if sort not in allowed_sorts:
            sort = "updated_at"
        if order not in ("asc", "desc"):
            order = "desc"

        # Build WHERE filters
        filters = []
        if agent_id:
            filters.append(EngineChatSession.agent_id == agent_id)
        if session_type:
            filters.append(EngineChatSession.session_type == session_type)
        if exclude_types:
            filters.append(EngineChatSession.session_type.not_in(exclude_types))
        if exclude_metadata_key:
            filters.append(EngineChatSession.metadata_json[exclude_metadata_key].astext.is_(None))
        if search:
            pattern = f"%{search}%"
            search_in_messages = (
                select(literal(1))
                .where(
                    and_(
                        EngineChatMessage.session_id == EngineChatSession.id,
                        EngineChatMessage.content.ilike(pattern),
                    )
                )
                .correlate(EngineChatSession)
                .exists()
            )
            filters.append(
                or_(
                    EngineChatSession.title.ilike(pattern),
                    search_in_messages,
                )
            )

        where = and_(*filters) if filters else True

        # Sort column
        sort_col = getattr(EngineChatSession, sort, EngineChatSession.updated_at)
        order_clause = sort_col.desc() if order == "desc" else sort_col.asc()

        async with self._async_session() as session:
            # Count total
            count_stmt = (
                select(func.count())
                .select_from(EngineChatSession)
                .where(where)
            )
            total = (await session.execute(count_stmt)).scalar() or 0

            # Fetch page
            data_stmt = (
                select(
                    EngineChatSession,
                    func.count(EngineChatMessage.id).label("message_count"),
                    func.max(EngineChatMessage.created_at).label("last_message_at"),
                )
                .outerjoin(
                    EngineChatMessage,
                    EngineChatMessage.session_id == EngineChatSession.id,
                )
                .where(where)
                .group_by(EngineChatSession.id)
                .order_by(order_clause)
                .limit(limit)
                .offset(offset)
            )
            rows = (await session.execute(data_stmt)).all()

        sessions_list = []
        for row in rows:
            s = row[0]
            sessions_list.append({
                "session_id": str(s.id),
                "title": resolve_session_title(
                    s.title,
                    s.session_type,
                    dict(s.metadata_json) if s.metadata_json else None,
                    s.created_at,
                ),
                "agent_id": s.agent_id or "unknown",
                "session_type": s.session_type,
                "model": s.model,
                "status": s.status or "active",
                "privacy_mode": s.privacy_mode or private_session.NORMAL,
                "sensitivity": s.sensitivity,
                "metadata": without_summary(s.metadata_json) or None,
                "message_count": row.message_count,
                "created_at": s.created_at.isoformat(),
                "updated_at": s.updated_at.isoformat() if s.updated_at else None,
                "last_message_at": (
                    row.last_message_at.isoformat()
                    if row.last_message_at
                    else None
                ),
            })

        return {
            "sessions": sessions_list,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": (offset + limit) < total,
        }

    async def update_session(
        self,
        session_id: str,
        title: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Update session title and/or metadata."""
        values: dict[str, Any] = {"updated_at": func.now()}

        if title is not None:
            values["title"] = title[:MAX_TITLE_LENGTH]
        if metadata is not None:
            values["metadata_json"] = metadata

        stmt = (
            update(EngineChatSession)
            .where(EngineChatSession.id == session_id)
            .values(**values)
            .returning(EngineChatSession.id)
        )

        async with self._async_session() as session:
            async with session.begin():
                result = await session.execute(stmt)
                if not result.first():
                    return None

        return await self.get_session(session_id)

    async def delete_session(
        self,
        session_id: str,
    ) -> bool:
        """
        Remove a session from the live tables.

        Normal sessions are archived with their messages first. Private sessions are
        deleted without an archive, as requested when they were opened.

        Returns:
            True if session existed and was deleted.
        """
        async with self._async_session() as session:
            async with session.begin():
                forgotten, _ = await private_session.forget_messages(
                    session, EngineChatSession.id == session_id, preserve_roots=True,
                )
                if forgotten:
                    removed = await session.execute(
                        delete(EngineChatSession).where(
                            EngineChatSession.id == session_id,
                            EngineChatSession.privacy_mode == private_session.PRIVATE,
                        )
                    )
                    if removed.rowcount != 1:
                        raise RuntimeError("private session changed during deletion")
                    logger.info("Deleted private session %s", session_id)
                    return True
        return await self.archive_session(session_id)

    async def end_session(
        self,
        session_id: str,
    ) -> bool:
        """
        Mark a session as ended (set updated_at, add end marker).

        Does not delete — just marks as inactive. A private session loses its messages here (S-176).

        Returns:
            True if session exists.
        """
        return await _wait_for_lifecycle(lambda: self._end_session_once(session_id))

    async def _end_session_once(self, session_id: str) -> bool:
        stmt = (
            update(EngineChatSession)
            .where(EngineChatSession.id == session_id)
            .values(
                status="ended",
                ended_at=func.now(),
                updated_at=func.now(),
                metadata_json=func.coalesce(
                    EngineChatSession.metadata_json,
                    cast("{}", PG_JSONB),
                ).op("||")(cast({"ended": True}, PG_JSONB)),
            )
            .returning(EngineChatSession.id)
        )

        async with self._async_session() as session:
            async with session.begin():
                forgotten, _ = await private_session.forget_messages(
                    session, EngineChatSession.id == session_id,
                )
                if forgotten:
                    return True
                from aria_engine.durable_turns import ensure_read_committed

                await ensure_read_committed(session)
                parent = await session.execute(
                    select(EngineChatSession.id)
                    .where(EngineChatSession.id == session_id, private_session.kept_sessions())
                    .with_for_update()
                )
                if not parent.first():
                    return False
                if not await _normal_lifecycle_unheld(session, session_id):
                    raise _SessionHeld()
                result = await session.execute(stmt)
                return result.first() is not None

    async def end_idle_private_sessions(self, hours: int) -> dict[str, int]:
        """S-176: end the private sessions nobody ended and delete their messages. 0 hours: off."""
        if hours <= 0:
            return {"sessions": 0, "messages": 0}
        async with self._async_session() as session:
            idle = (await session.execute(
                private_session.private_session_ids().where(*private_session.idle_for(hours)))).scalars().all()
        sessions = messages = 0
        for session_id in idle:  # each on its own: one that cannot be erased yet does not keep the others
            try:
                async with self._async_session() as session:
                    async with session.begin():
                        ended, gone = await private_session.forget_messages(
                            session, EngineChatSession.id == session_id, *private_session.idle_for(hours))
                sessions, messages = sessions + ended, messages + gone
            except Exception as exc:
                logger.error("Private session %s is idle and could not be erased: %s", session_id, exc)
        if sessions:
            logger.info("Private sessions ended after %dh idle: %d (%d messages deleted)", hours, sessions, messages)
        return {"sessions": sessions, "messages": messages}

    # ── Message Operations ────────────────────────────────────

    async def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        agent_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Add a message to a session.

        Args:
            session_id: Session to add to.
            role: Message role ('user', 'assistant', 'system').
            content: Message content (max 100KB).
            agent_id: Agent that created the message.
            metadata: Optional JSON metadata (token_count, latency, etc).

        Returns:
            Message dict.

        Raises:
            EngineError: If session not found.
        """
        content = content[:MAX_MESSAGE_LENGTH]

        async with self._async_session() as session:
            async with session.begin():
                # Verify session exists
                check = await session.execute(
                    select(EngineChatSession.id)
                    .where(EngineChatSession.id == session_id, private_session.accepting_messages())
                    .with_for_update()
                )
                if not check.first():
                    raise EngineError(f"Session {session_id} not found or private session ended")

                # Build metadata with agent_id
                meta = dict(metadata) if metadata else {}
                if agent_id:
                    meta["agent_id"] = agent_id

                # Insert message
                msg = EngineChatMessage(
                    session_id=session_id,
                    role=role,
                    content=content,
                    metadata_json=meta,
                )
                session.add(msg)
                await session.flush()

                # Touch session updated_at and increment message_count
                await session.execute(
                    update(EngineChatSession)
                    .where(EngineChatSession.id == session_id)
                    .values(
                        updated_at=func.now(),
                        message_count=EngineChatSession.message_count + 1,
                    )
                )

                return {
                    "id": str(msg.id),
                    "session_id": str(msg.session_id),
                    "role": msg.role,
                    "content": msg.content,
                    "agent_id": agent_id,
                    "created_at": msg.created_at.isoformat(),
                }

    async def get_messages(
        self,
        session_id: str,
        limit: int = 100,
        offset: int = 0,
        since: datetime | None = None,
        latest: bool = False,
    ) -> list[dict[str, Any]]:
        """
        Get messages for a session, ordered chronologically.

        Args:
            session_id: Session ID.
            limit: Max messages to return.
            offset: Offset for pagination.
            since: Only return messages after this datetime.
            latest: Take the newest ``limit`` messages, not the oldest; ``offset`` counts back from the newest.

        Returns:
            List of message dicts.
        """
        filters = [EngineChatMessage.session_id == session_id]
        if since:
            filters.append(EngineChatMessage.created_at > since)

        stmt = (
            select(EngineChatMessage)
            .where(and_(*filters))
            .order_by(EngineChatMessage.created_at.desc() if latest else EngineChatMessage.created_at.asc())
            .limit(min(limit, 500))
            .offset(offset)
        )

        archive_filters = [EngineChatMessageArchive.session_id == session_id]
        if since:
            archive_filters.append(EngineChatMessageArchive.created_at > since)

        archive_stmt = (
            select(EngineChatMessageArchive)
            .where(and_(*archive_filters))
            .order_by(EngineChatMessageArchive.created_at.desc() if latest else EngineChatMessageArchive.created_at.asc())
            .limit(min(limit, 500))
            .offset(offset)
        )

        async with self._async_session() as session:
            result = await session.execute(stmt)
            messages = result.scalars().all()

            if not messages:
                working_exists_stmt = select(EngineChatSession.id).where(
                    EngineChatSession.id == session_id
                )
                working_exists = (await session.execute(working_exists_stmt)).scalar_one_or_none()
                if working_exists is None:
                    archive_result = await session.execute(archive_stmt)
                    messages = archive_result.scalars().all()

        if latest:
            messages = list(reversed(messages))
        return [
            {
                "id": str(m.id),
                "session_id": str(m.session_id),
                "role": m.role,
                "participant_kind": getattr(m, "participant_kind", None),
                "actor_principal_id": (
                    str(m.actor_principal_id) if getattr(m, "actor_principal_id", None) else None
                ),
                "content": m.content or "",
                "thinking": m.thinking if hasattr(m, "thinking") else None,
                "tool_calls": m.tool_calls if hasattr(m, "tool_calls") else None,
                "tool_results": m.tool_results if hasattr(m, "tool_results") else None,
                "tool_call_id": (
                    (m.tool_results or {}).get("tool_call_id")
                    if hasattr(m, "tool_results") and isinstance(m.tool_results, dict)
                    else None
                ),
                "client_message_id": (
                    m.client_message_id
                    if hasattr(m, "client_message_id") and m.client_message_id
                    else ((m.metadata_json or {}).get("client_message_id") if m.metadata_json else None)
                ),
                "model": m.model if hasattr(m, "model") else None,
                "agent_id": (m.metadata_json or {}).get("agent_id"),
                "metadata": dict(m.metadata_json) if m.metadata_json else None,
                "created_at": m.created_at.isoformat(),
            }
            for m in messages
        ]

    async def delete_message(
        self,
        message_id: int,
        session_id: str,
    ) -> bool:
        """Delete a single message (must match session_id for safety)."""
        stmt = (
            delete(EngineChatMessage)
            .where(
                and_(
                    EngineChatMessage.id == message_id,
                    EngineChatMessage.session_id == session_id,
                )
            )
            .returning(EngineChatMessage.id)
        )

        async with self._async_session() as session:
            async with session.begin():
                parent = await session.execute(
                    select(EngineChatSession.id)
                    .where(EngineChatSession.id == session_id)
                    .with_for_update()
                )
                if parent.first() is None:
                    return False
                result = await session.execute(stmt)
                return result.first() is not None

    # ── Maintenance ───────────────────────────────────────────

    async def _ensure_archive_tables(self) -> None:
        """Create archive tables/indexes lazily if they do not exist yet."""
        async with self._db.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: Base.metadata.create_all(
                    bind=sync_conn,
                    tables=[
                        EngineChatSessionArchive.__table__,
                        EngineChatMessageArchive.__table__,
                    ],
                    checkfirst=True,
                )
            )

    async def prune_old_sessions(
        self,
        days: int = 30,
        dry_run: bool = False,
        max_age_hours: int | None = None,
    ) -> dict[str, Any]:
        """
        Archive + delete sessions older than N days (or hours if max_age_hours given).

        Also auto-closes any scoped/cron sessions that are still marked
        'active' but have not been updated in the last 2 hours (zombie sessions
        that never got end_session() called on them).

        Args:
            days: Sessions inactive for this many days are pruned.
            dry_run: If True, only count without deleting.
            max_age_hours: When set, overrides `days` with hour-level precision
                           (useful for sub-day cleanup thresholds like 1h or 6h).

        Returns:
            Dict with 'pruned_count', 'archived_count', 'message_count', and
            'zombies_closed'.
        """
        await self._ensure_archive_tables()

        # ── Step 0: auto-close zombie scoped/cron sessions ──────────────────
        zombie_cutoff = func.now() - func.make_interval(0, 0, 0, 0, 2)  # 2h
        zombie_stmt = (
            update(EngineChatSession)
            .where(
                EngineChatSession.status == "active",
                EngineChatSession.session_type.in_(["scoped", "cron"]),
                EngineChatSession.updated_at < zombie_cutoff,
            )
            .values(status="ended", ended_at=func.now(), updated_at=func.now())
            .returning(EngineChatSession.id)
        )

        zombies_closed = 0
        if not dry_run:
            async with self._async_session() as session:
                async with session.begin():
                    result = await session.execute(zombie_stmt)
                    zombies_closed = len(result.all())
            if zombies_closed:
                logger.info("prune_old_sessions: closed %d zombie sessions", zombies_closed)

        if max_age_hours is not None:
            cutoff = func.now() - func.make_interval(0, 0, 0, 0, max_age_hours)
        else:
            cutoff = func.now() - func.make_interval(0, 0, 0, days)

        stale_filter = and_(
            EngineChatSession.updated_at < cutoff,
            private_session.kept_sessions(),
            sessions_not_held(),
            telegram_chat_not_in_use(),
        )

        # Find stale working sessions.
        stale_stmt = (
            select(
                EngineChatSession.id,
                func.count(EngineChatMessage.id).label("msg_count"),
            )
            .outerjoin(
                EngineChatMessage,
                EngineChatMessage.session_id == EngineChatSession.id,
            )
            .where(stale_filter)
            .group_by(EngineChatSession.id)
        )

        async with self._async_session() as session:
            async with session.begin():
                from aria_engine.durable_turns import ensure_read_committed

                await ensure_read_committed(session)
                if dry_run:
                    result = await session.execute(stale_stmt)
                    stale = result.all()
                    return {
                        "pruned_count": len(stale),
                        "archived_count": len(stale),
                        "message_count": sum(r.msg_count for r in stale),
                        "zombies_closed": zombies_closed,
                        "dry_run": dry_run,
                    }

                result = await session.execute(
                    select(EngineChatSession.id)
                    .where(stale_filter)
                    .order_by(EngineChatSession.id)
                    .with_for_update(skip_locked=True)
                )
                stale_ids = list(result.scalars())
                if stale_ids:
                    # Recheck hold state under the locked parent at READ COMMITTED.
                    result = await session.execute(
                        select(EngineChatSession.id)
                        .where(EngineChatSession.id.in_(stale_ids), sessions_not_held())
                        .order_by(EngineChatSession.id)
                    )
                    stale_ids = list(result.scalars())
                if not stale_ids:
                    return {
                        "pruned_count": 0,
                        "archived_count": 0,
                        "message_count": 0,
                        "zombies_closed": zombies_closed,
                        "dry_run": False,
                    }

                # Archive sessions (idempotent by PK id).
                session_archive_select = (
                    select(
                        EngineChatSession.id,
                        EngineChatSession.agent_id,
                        EngineChatSession.session_type,
                        EngineChatSession.title,
                        EngineChatSession.system_prompt,
                        EngineChatSession.model,
                        EngineChatSession.temperature,
                        EngineChatSession.max_tokens,
                        EngineChatSession.context_window,
                        EngineChatSession.status,
                        EngineChatSession.message_count,
                        EngineChatSession.total_tokens,
                        EngineChatSession.total_cost,
                        EngineChatSession.metadata_json,
                        EngineChatSession.created_at,
                        EngineChatSession.updated_at,
                        EngineChatSession.ended_at,
                        EngineChatSession.owner_id,
                        EngineChatSession.sensitivity,
                        EngineChatSession.provenance,
                        func.now(),
                    )
                    .where(EngineChatSession.id.in_(stale_ids))
                )
                await session.execute(
                    pg_insert(EngineChatSessionArchive)
                    .from_select(
                        [
                            "id", "agent_id", "session_type", "title", "system_prompt", "model",
                            "temperature", "max_tokens", "context_window", "status", "message_count",
                            "total_tokens", "total_cost", "metadata", "created_at", "updated_at",
                            "ended_at", "owner_id", "sensitivity", "provenance", "archived_at",
                        ],
                        session_archive_select,
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                )

                # Archive messages (idempotent by PK id).
                message_archive_select = (
                    select(
                        EngineChatMessage.id,
                        EngineChatMessage.session_id,
                        EngineChatMessage.participant_kind,
                        EngineChatMessage.actor_principal_id,
                        EngineChatMessage.agent_id,
                        EngineChatMessage.role,
                        EngineChatMessage.content,
                        EngineChatMessage.thinking,
                        EngineChatMessage.tool_calls,
                        EngineChatMessage.tool_results,
                        EngineChatMessage.client_message_id,
                        EngineChatMessage.model,
                        EngineChatMessage.tokens_input,
                        EngineChatMessage.tokens_output,
                        EngineChatMessage.cost,
                        EngineChatMessage.latency_ms,
                        EngineChatMessage.embedding,
                        EngineChatMessage.metadata_json,
                        EngineChatMessage.created_at,
                        func.now(),
                    )
                    .where(EngineChatMessage.session_id.in_(stale_ids))
                )
                await session.execute(
                    pg_insert(EngineChatMessageArchive)
                    .from_select(
                        [
                            "id", "session_id", "participant_kind", "actor_principal_id",
                            "agent_id", "role", "content", "thinking",
                            "tool_calls", "tool_results", "client_message_id", "model", "tokens_input", "tokens_output",
                            "cost", "latency_ms", "embedding", "metadata", "created_at", "archived_at",
                        ],
                        message_archive_select,
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                )

                # Delete messages
                msg_result = await session.execute(
                    delete(EngineChatMessage)
                    .where(EngineChatMessage.session_id.in_(stale_ids))
                )
                msg_count = msg_result.rowcount or 0

                # Delete sessions
                await session.execute(
                    delete(EngineChatSession)
                    .where(EngineChatSession.id.in_(stale_ids))
                )

        logger.info(
            "Pruned %d sessions after archive (%d messages, >%d days old)",
            len(stale_ids), msg_count, days,
        )

        return {
            "pruned_count": len(stale_ids),
            "archived_count": len(stale_ids),
            "message_count": msg_count,
            "zombies_closed": zombies_closed,
            "dry_run": False,
        }

    async def get_stats(self) -> dict[str, Any]:
        """Get session statistics including ghost session count."""
        stmt = (
            select(
                func.count(func.distinct(EngineChatSession.id)).label("total_sessions"),
                func.count(EngineChatMessage.id).label("total_messages"),
                func.count(func.distinct(EngineChatSession.agent_id)).label("active_agents"),
                func.min(EngineChatSession.created_at).label("oldest_session"),
                func.max(EngineChatSession.updated_at).label("newest_activity"),
            )
            .select_from(EngineChatSession)
            .outerjoin(
                EngineChatMessage,
                EngineChatMessage.session_id == EngineChatSession.id,
            )
        )

        ghost_stmt = select(
            func.count(EngineChatSession.id).label("ghost_count")
        ).where(EngineChatSession.message_count == 0)

        async with self._async_session() as session:
            result = await session.execute(stmt)
            row = result.first()
            ghost_result = await session.execute(ghost_stmt)
            ghost_row = ghost_result.first()

        return {
            "total_sessions": row.total_sessions,
            "total_messages": row.total_messages,
            "active_agents": row.active_agents,
            "ghost_sessions": ghost_row.ghost_count if ghost_row else 0,
            "oldest_session": (
                row.oldest_session.isoformat()
                if row.oldest_session
                else None
            ),
            "newest_activity": (
                row.newest_activity.isoformat()
                if row.newest_activity
                else None
            ),
        }

    async def prune_sessions_by_type(
        self,
        session_type: str,
        days: int = 1,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """
        Archive then delete sessions of a specific type older than N days.

        All pruned sessions (cron/swarm/subagent) are copied to the archive tables
        first so the full audit trail is preserved.  They are not visible in the
        normal session list — only accessible via roundtable/swarm audit queries.

        Args:
            session_type: Session type to target (e.g. ``"cron"``, ``"swarm"``).
            days: Sessions of this type inactive for this many days are removed.
            dry_run: If True, only count without deleting.

        Returns:
            Dict with ``pruned_count``, ``archived_count``, ``message_count`` and ``dry_run`` keys.
        """
        await self._ensure_archive_tables()

        cutoff = func.now() - func.make_interval(0, 0, 0, days)

        where_clause = and_(
            EngineChatSession.session_type == session_type,
            EngineChatSession.updated_at < cutoff,
            private_session.kept_sessions(),
            sessions_not_held(),
        )

        async with self._async_session() as session:
            async with session.begin():
                from aria_engine.durable_turns import ensure_read_committed

                await ensure_read_committed(session)
                # Get IDs to prune
                id_stmt = select(EngineChatSession.id).where(where_clause)
                if not dry_run:
                    id_stmt = id_stmt.order_by(EngineChatSession.id).with_for_update(skip_locked=True)
                id_result = await session.execute(id_stmt)
                stale_ids = [r[0] for r in id_result.all()]

                if not stale_ids:
                    return {"pruned_count": 0, "archived_count": 0, "message_count": 0, "dry_run": dry_run}

                if dry_run:
                    return {"pruned_count": len(stale_ids), "archived_count": 0, "message_count": 0, "dry_run": True}

                id_result = await session.execute(
                    select(EngineChatSession.id)
                    .where(EngineChatSession.id.in_(stale_ids), sessions_not_held())
                    .order_by(EngineChatSession.id)
                )
                stale_ids = list(id_result.scalars())
                if not stale_ids:
                    return {"pruned_count": 0, "archived_count": 0, "message_count": 0, "dry_run": False}

                # Archive sessions → EngineChatSessionArchive
                session_archive_select = (
                    select(
                        EngineChatSession.id,
                        EngineChatSession.agent_id,
                        EngineChatSession.session_type,
                        EngineChatSession.title,
                        EngineChatSession.system_prompt,
                        EngineChatSession.model,
                        EngineChatSession.temperature,
                        EngineChatSession.max_tokens,
                        EngineChatSession.context_window,
                        EngineChatSession.status,
                        EngineChatSession.message_count,
                        EngineChatSession.total_tokens,
                        EngineChatSession.total_cost,
                        EngineChatSession.metadata_json,
                        EngineChatSession.created_at,
                        EngineChatSession.updated_at,
                        EngineChatSession.ended_at,
                        EngineChatSession.owner_id,
                        EngineChatSession.sensitivity,
                        EngineChatSession.provenance,
                        func.now(),
                    )
                    .where(EngineChatSession.id.in_(stale_ids))
                )
                await session.execute(
                    pg_insert(EngineChatSessionArchive)
                    .from_select(
                        [
                            "id", "agent_id", "session_type", "title", "system_prompt", "model",
                            "temperature", "max_tokens", "context_window", "status", "message_count",
                            "total_tokens", "total_cost", "metadata", "created_at", "updated_at",
                            "ended_at", "owner_id", "sensitivity", "provenance", "archived_at",
                        ],
                        session_archive_select,
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                )

                # Archive messages → EngineChatMessageArchive
                message_archive_select = (
                    select(
                        EngineChatMessage.id,
                        EngineChatMessage.session_id,
                        EngineChatMessage.participant_kind,
                        EngineChatMessage.actor_principal_id,
                        EngineChatMessage.agent_id,
                        EngineChatMessage.role,
                        EngineChatMessage.content,
                        EngineChatMessage.thinking,
                        EngineChatMessage.tool_calls,
                        EngineChatMessage.tool_results,
                        EngineChatMessage.client_message_id,
                        EngineChatMessage.model,
                        EngineChatMessage.tokens_input,
                        EngineChatMessage.tokens_output,
                        EngineChatMessage.cost,
                        EngineChatMessage.latency_ms,
                        EngineChatMessage.embedding,
                        EngineChatMessage.metadata_json,
                        EngineChatMessage.created_at,
                        func.now(),
                    )
                    .where(EngineChatMessage.session_id.in_(stale_ids))
                )
                await session.execute(
                    pg_insert(EngineChatMessageArchive)
                    .from_select(
                        [
                            "id", "session_id", "participant_kind", "actor_principal_id",
                            "agent_id", "role", "content", "thinking",
                            "tool_calls", "tool_results", "client_message_id", "model", "tokens_input", "tokens_output",
                            "cost", "latency_ms", "embedding", "metadata", "created_at", "archived_at",
                        ],
                        message_archive_select,
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                )

                # Delete messages then sessions
                msg_result = await session.execute(
                    delete(EngineChatMessage)
                    .where(EngineChatMessage.session_id.in_(stale_ids))
                )
                msg_count = msg_result.rowcount or 0

                await session.execute(
                    delete(EngineChatSession)
                    .where(EngineChatSession.id.in_(stale_ids))
                )

        logger.info(
            "Type purge: archived+deleted %d '%s' sessions (%d messages, >%d days old)",
            len(stale_ids), session_type, msg_count, days,
        )
        return {"pruned_count": len(stale_ids), "archived_count": len(stale_ids), "message_count": msg_count, "dry_run": False}

    async def archive_session(self, session_id: str) -> bool:
        """
        Physically archive a session: copy session + messages to archive tables,
        then delete from working tables. A private session is never archived (S-176).

        Returns:
            True if session existed and was archived, False if not found or private.
        """
        await self._ensure_archive_tables()
        return await _wait_for_lifecycle(lambda: self._archive_session_once(session_id))

    async def _archive_session_once(self, session_id: str) -> bool:
        from aria_engine.durable_turns import ensure_read_committed

        async with self._async_session() as session:
            async with session.begin():
                await ensure_read_committed(session)
                # Verify session exists first
                check = await session.execute(
                    select(EngineChatSession.id)
                    .where(EngineChatSession.id == session_id, private_session.kept_sessions())
                    .with_for_update()
                )
                if not check.first():
                    return False
                if not await _normal_lifecycle_unheld(session, session_id):
                    raise _SessionHeld()

                # Copy session row to archive
                session_archive_select = (
                    select(
                        EngineChatSession.id,
                        EngineChatSession.agent_id,
                        EngineChatSession.session_type,
                        EngineChatSession.title,
                        EngineChatSession.system_prompt,
                        EngineChatSession.model,
                        EngineChatSession.temperature,
                        EngineChatSession.max_tokens,
                        EngineChatSession.context_window,
                        EngineChatSession.status,
                        EngineChatSession.message_count,
                        EngineChatSession.total_tokens,
                        EngineChatSession.total_cost,
                        EngineChatSession.metadata_json,
                        EngineChatSession.created_at,
                        EngineChatSession.updated_at,
                        EngineChatSession.ended_at,
                        EngineChatSession.owner_id,
                        EngineChatSession.sensitivity,
                        EngineChatSession.provenance,
                        func.now(),
                    )
                    .where(EngineChatSession.id == session_id)
                )
                await session.execute(
                    pg_insert(EngineChatSessionArchive)
                    .from_select(
                        [
                            "id", "agent_id", "session_type", "title", "system_prompt", "model",
                            "temperature", "max_tokens", "context_window", "status", "message_count",
                            "total_tokens", "total_cost", "metadata", "created_at", "updated_at",
                            "ended_at", "owner_id", "sensitivity", "provenance", "archived_at",
                        ],
                        session_archive_select,
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                )

                # Copy messages to archive
                message_archive_select = (
                    select(
                        EngineChatMessage.id,
                        EngineChatMessage.session_id,
                        EngineChatMessage.participant_kind,
                        EngineChatMessage.actor_principal_id,
                        EngineChatMessage.agent_id,
                        EngineChatMessage.role,
                        EngineChatMessage.content,
                        EngineChatMessage.thinking,
                        EngineChatMessage.tool_calls,
                        EngineChatMessage.tool_results,
                        EngineChatMessage.client_message_id,
                        EngineChatMessage.model,
                        EngineChatMessage.tokens_input,
                        EngineChatMessage.tokens_output,
                        EngineChatMessage.cost,
                        EngineChatMessage.latency_ms,
                        EngineChatMessage.embedding,
                        EngineChatMessage.metadata_json,
                        EngineChatMessage.created_at,
                        func.now(),
                    )
                    .where(EngineChatMessage.session_id == session_id)
                )
                await session.execute(
                    pg_insert(EngineChatMessageArchive)
                    .from_select(
                        [
                            "id", "session_id", "participant_kind", "actor_principal_id",
                            "agent_id", "role", "content", "thinking",
                            "tool_calls", "tool_results", "client_message_id", "model", "tokens_input", "tokens_output",
                            "cost", "latency_ms", "embedding", "metadata", "created_at", "archived_at",
                        ],
                        message_archive_select,
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                )

                # Delete messages then session from working tables
                await session.execute(
                    delete(EngineChatMessage)
                    .where(EngineChatMessage.session_id == session_id)
                )
                await session.execute(
                    delete(EngineChatSession)
                    .where(EngineChatSession.id == session_id)
                )

        logger.info("Archived session %s to archive tables", session_id)
        return True

    async def list_sessions_started_by(
        self,
        parent_ids: list[str],
        metadata_key: str,
        limit: int = MAX_CHILD_ROWS,
    ) -> dict[str, Any]:
        """
        List the sessions that the given sessions started, working and archived, oldest first.

        ``metadata_key`` names where a session keeps the id of the session that started it.
        Reads only: nothing is written.

        Returns:
            Dict with 'children' (each names its 'parent_session_id' and whether it is
            'archived') and 'truncated' (more than ``limit`` rows exist).
        """
        found: list[tuple[Any, bool]] = []
        async with self._async_session() as session:
            for model, archived in ((EngineChatSession, False), (EngineChatSessionArchive, True)):
                result = await session.execute(_started_by(model, metadata_key, parent_ids, limit + 1))
                found.extend((row, archived) for row in result.scalars().all())
        found.sort(key=lambda pair: pair[0].created_at.timestamp() if pair[0].created_at else 0.0)
        return {
            "children": [_child_session(row, archived, metadata_key) for row, archived in found[:limit]],
            "truncated": len(found) > limit,
        }

    async def list_archived_sessions(
        self,
        limit: int = 200,
        offset: int = 0,
        agent_id: str | None = None,
    ) -> dict[str, Any]:
        """
        List sessions that have been archived.

        Returns:
            Dict with 'sessions' list and 'total' count.
        """
        await self._ensure_archive_tables()

        filters = []
        if agent_id:
            filters.append(EngineChatSessionArchive.agent_id == agent_id)

        count_stmt = select(func.count(EngineChatSessionArchive.id))
        if filters:
            count_stmt = count_stmt.where(and_(*filters))

        stmt = (
            select(EngineChatSessionArchive)
            .where(and_(*filters)) if filters
            else select(EngineChatSessionArchive)
        )
        stmt = stmt.order_by(EngineChatSessionArchive.archived_at.desc()).limit(limit).offset(offset)

        async with self._async_session() as session:
            total_result = await session.execute(count_stmt)
            total = total_result.scalar() or 0

            result = await session.execute(stmt)
            rows = result.scalars().all()

        sessions = []
        for r in rows:
            sessions.append({
                "session_id": str(r.id),
                "agent_id": r.agent_id,
                "session_type": r.session_type,
                "title": resolve_session_title(
                    r.title,
                    r.session_type,
                    dict(r.metadata_json) if r.metadata_json else None,
                    r.created_at,
                ),
                "model": r.model,
                "status": r.status,
                "message_count": r.message_count,
                "total_tokens": r.total_tokens,
                "total_cost": float(r.total_cost) if r.total_cost else 0,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
                "archived_at": r.archived_at.isoformat() if r.archived_at else None,
            })

        return {
            "sessions": sessions,
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    async def purge_orphaned_actor_tasks(self, batch_size: int = 200) -> int:
        """Purge one bounded batch whose owning session is absent from both stores."""
        if not 1 <= batch_size <= 1000:
            raise ValueError("batch_size must be between 1 and 1000")

        has_live_session = (
            select(EngineChatSession.id)
            .where(EngineChatSession.id == ExternalActorTask.session_id)
            .exists()
        )
        has_archived_session = (
            select(EngineChatSessionArchive.id)
            .where(EngineChatSessionArchive.id == ExternalActorTask.session_id)
            .exists()
        )
        orphan_ids = (
            select(ExternalActorTask.id)
            .where(~has_live_session, ~has_archived_session)
            .order_by(ExternalActorTask.created_at.asc(), ExternalActorTask.id.asc())
            .limit(batch_size)
        )
        async with self._async_session() as session:
            async with session.begin():
                deleted = await session.execute(
                    delete(ExternalActorTask)
                    .where(ExternalActorTask.id.in_(orphan_ids))
                    .returning(ExternalActorTask.id)
                )
                count = len(deleted.all())
        if count:
            logger.info("Purged %d actor tasks with no live or archived owning session", count)
        return count

    async def delete_ghost_sessions(self, older_than_minutes: int = 15) -> int:
        """
        Delete sessions with 0 messages older than ``older_than_minutes``.

        These are sessions created by agents or page loads that never received
        a message. No archival — pure garbage collection.

        A session whose counter is 0 but that holds messages is not a ghost: a
        roundtable and a swarm store their turns without counting them. Such a
        session is archived with its messages, as every other clean-up does.

        A session whose turn is running is not a ghost either: a turn stores its
        messages when it ends, so a first turn has none yet. It is left as it is.

        Args:
            older_than_minutes: Sessions with message_count=0 older than this
                are deleted. Pass 0 to delete all ghosts regardless of age.

        Returns:
            Number of sessions deleted (the archived ones are not counted).
        """
        has_messages = (
            select(EngineChatMessage.id)
            .where(EngineChatMessage.session_id == EngineChatSession.id)
            .exists()
        )
        has_actor_tasks = (
            select(ExternalActorTask.id)
            .where(ExternalActorTask.session_id == EngineChatSession.id)
            .exists()
        )
        async with self._async_session() as session:
            async with session.begin():
                from aria_engine.durable_turns import ensure_read_committed

                await ensure_read_committed(session)
                if older_than_minutes > 0:
                    cutoff = datetime.now(timezone.utc) - timedelta(minutes=older_than_minutes)
                    where_clause = and_(
                        EngineChatSession.message_count == 0,
                        EngineChatSession.created_at < cutoff,
                    )
                else:
                    where_clause = EngineChatSession.message_count == 0
                at_work = _sessions_at_work()
                if at_work:
                    where_clause = and_(where_clause, EngineChatSession.id.notin_(at_work))

                candidates = await session.execute(
                    select(EngineChatSession.id)
                    .where(where_clause, private_session.kept_sessions())
                    .order_by(EngineChatSession.id)
                    .with_for_update(skip_locked=True)
                )
                candidate_ids = [row[0] for row in candidates.all()]
                eligible_ids = []
                if candidate_ids:
                    eligible = await session.execute(
                        select(EngineChatSession.id)
                        .where(EngineChatSession.id.in_(candidate_ids), sessions_not_held())
                        .order_by(EngineChatSession.id)
                    )
                    eligible_ids = [row[0] for row in eligible.all()]

                not_ghosts = []
                deleted = 0
                if eligible_ids:
                    kept = await session.execute(
                        select(EngineChatSession.id).where(
                            EngineChatSession.id.in_(eligible_ids),
                            or_(has_messages, has_actor_tasks),
                            private_session.kept_sessions(),
                        )
                    )
                    not_ghosts = [str(row[0]) for row in kept.all()]

                    result = await session.execute(
                        delete(EngineChatSession)
                        .where(
                            EngineChatSession.id.in_(eligible_ids),
                            ~has_messages,
                            ~has_actor_tasks,
                            private_session.kept_sessions(),
                        )
                        .returning(EngineChatSession.id)
                    )
                    deleted = len(result.all())

        archived = 0
        for session_id in not_ghosts:
            archived += bool(await self.archive_session(session_id))
        if archived:
            logger.info(
                "Ghost purge: archived %d sessions that hold messages under a zero counter",
                archived,
            )

        if deleted:
            logger.info(
                "Ghost purge: deleted %d empty sessions (older_than=%d min)",
                deleted, older_than_minutes,
            )
        await self.purge_orphaned_actor_tasks()
        return deleted
