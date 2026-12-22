"""S-176: the private session, a conversation that is not kept.

The flag is the column chat_sessions.privacy_mode. It is set when the session is created and
never changed. Archival, the sentiment sync and seeding leave such a session out. When it ends
its messages are deleted and the row stays with the fact and the time: agent, type, model,
counters, when it began and when it ended. No title, no prompt, no metadata of the turns.

Reserved background work is withdrawn or left UNKNOWN, with its prompt and result scrubbed;
UNKNOWN does not mean that an external worker or provider was stopped.
What removes the row that stays: DELETE /engine/sessions/{id}.
"""
from __future__ import annotations

from sqlalchemy import delete, func, or_, select

from aria_engine.exceptions import SessionError

NORMAL = "normal"
PRIVATE = "private"
# The only title such a session has: a title made from the first message would keep its words.
TITLE = "Private session"
# The only type that can be private: the owner's own chat.
SESSION_TYPE = "interactive"
OVER = "This private session has ended and its messages are deleted. Start a new session."
NOT_ARCHIVED = "A private session is not archived. End it: its messages are deleted."
ONLY_INTERACTIVE = f"Only a session of type '{SESSION_TYPE}' can be private."
NOT_ON_A_TURN = "A private session is opened by the owner, not from a turn."
# What a private session leaves behind. The chat page and the API answer say these lines.
REMAINS = (
    "The fact and the time of the session: agent, model, counters, start and end. No message, no title.",
    "Non-sensitive identifiers and UNKNOWN/withdrawn state for reserved background work; no queued prompt or result.",
    "Log lines written while the session ran.",
    "That night's backup, when the session is still open while the backup runs.",
    "What the model provider received.",
    "What Aria wrote to memory or to a file because she was asked to in the session.",
)
# Written by the server into the system prompt of a private session.
NOTICE = (
    "## Private session\n"
    "The owner opened this session as private. It is not kept: when it ends its messages are "
    "deleted, it is not archived, not scored for sentiment and not seeded into your memory. Only "
    "the fact and the time of the session stay, along with non-sensitive UNKNOWN/withdrawn markers "
    "for reserved work. Ending the session does not prove an external worker or provider stopped. "
    "You will not find this conversation later.\n"
    "Your tools work as always. What you write to memory or to a file from here is kept like "
    "any other write: write only what the owner asks you to keep."
)


def is_private(session) -> bool:
    return getattr(session, "privacy_mode", None) == PRIVATE


def is_over(session) -> bool:
    """A private session that ended is not opened again: its messages are gone."""
    return is_private(session) and getattr(session, "status", None) == "ended"


def with_notice(system_prompt: str | None) -> str:
    return f"{system_prompt}\n\n{NOTICE}" if system_prompt else NOTICE


def kept_sessions():
    """The clause of every read that archives, scores or seeds: the sessions that are kept."""
    from db.models import EngineChatSession

    return EngineChatSession.privacy_mode != PRIVATE


def private_session_ids():
    from db.models import EngineChatSession

    return select(EngineChatSession.id).where(EngineChatSession.privacy_mode == PRIVATE)


def idle_for(hours: int) -> tuple:
    """Clauses of a private session nobody ended: untouched for ``hours`` and still open or holding messages."""
    from db.models import EngineChatMessage, EngineChatSession

    has_messages = select(EngineChatMessage.id).where(EngineChatMessage.session_id == EngineChatSession.id).exists()
    return (
        EngineChatSession.updated_at < func.now() - func.make_interval(0, 0, 0, 0, hours),
        or_(EngineChatSession.status != "ended", has_messages),
    )


def _tombstone_chat_entry(entry, now):
    """Clear private queued text while retaining the schema-required uncertainty fence."""
    previous_state = entry.state
    entry.work_payload = {}
    entry.work_result = None
    entry.claim_key = None
    entry.claim_context = {} if entry.claim_generation is not None else None
    if previous_state == "queued":
        entry.state = "withdrawn"
        entry.ended_at = now
    elif previous_state in {"claimed", "unknown", "abandoned"}:
        entry.state = "unknown"
        entry.ended_at = None
    return previous_state in {"claimed", "unknown", "abandoned"}


async def _private_descendants(db, roots) -> set:
    from db.models import EngineChatSession, TicketQueueEntry

    session_ids = set(roots)
    frontier = set(roots)
    while frontier:
        child_result = await db.execute(
            select(TicketQueueEntry.session_id)
            .where(
                TicketQueueEntry.entry_kind == "chat",
                TicketQueueEntry.ticket_id.is_(None),
                TicketQueueEntry.queued_by_session.in_(frontier),
                TicketQueueEntry.session_id.is_not(None),
            )
        )
        child_ids = {row[0] for row in child_result.all()} - session_ids
        if not child_ids:
            break
        private_children = await db.execute(
            select(EngineChatSession.id).where(
                EngineChatSession.id.in_(child_ids),
                EngineChatSession.privacy_mode == PRIVATE,
            )
        )
        frontier = {row[0] for row in private_children.all()} - session_ids
        session_ids.update(frontier)
    return session_ids


async def forget_messages(db, *where) -> tuple[int, int]:
    """Fence, scrub and end private sessions and their private queued children.

    Session rows are locked in UUID order before queue rows. Queue tombstones preserve
    uncertainty without keeping prompt, result, or claim-context text.
    """
    from db.models import (
        EngineChatMessage,
        EngineChatSession,
        ExternalActorTask,
        TicketQueueEntry,
    )
    from aria_engine.durable_turns import _active_turns, ensure_read_committed

    required_queue_fields = (
        "entry_kind", "ticket_id", "state", "session_id", "queued_by_session",
        "claim_key", "claim_generation", "reserved_turn_id", "work_payload",
        "work_result", "claim_context",
    )
    if any(not hasattr(TicketQueueEntry, field) for field in required_queue_fields):
        raise SessionError("Private-session erasure requires the durable chat queue schema.")

    await ensure_read_committed(db)
    roots_result = await db.execute(private_session_ids().where(*where))
    roots = {row[0] for row in roots_result.all()}
    if not roots:
        return 0, 0

    # Follow every linked private generation without recursive Python calls.
    session_ids = await _private_descendants(db, roots)

    locked_result = await db.execute(
        select(EngineChatSession)
        .where(
            EngineChatSession.id.in_(session_ids),
            EngineChatSession.privacy_mode == PRIVATE,
        )
        .order_by(EngineChatSession.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    locked_sessions = locked_result.scalars().all()
    locked_ids = {row.id for row in locked_sessions}
    if not roots.issubset(locked_ids):
        raise SessionError("A private session changed while it was being erased.")

    # Enqueue/adoption must lock the parent session first. If a private child
    # appeared during discovery, abort this transaction and let the caller retry.
    current_children = await db.execute(
        select(TicketQueueEntry.session_id)
        .where(
            TicketQueueEntry.entry_kind == "chat",
            TicketQueueEntry.ticket_id.is_(None),
            TicketQueueEntry.queued_by_session.in_(locked_ids),
            TicketQueueEntry.session_id.is_not(None),
        )
    )
    new_child_ids = {row[0] for row in current_children.all()} - locked_ids
    if new_child_ids:
        private_new = await db.execute(
            select(EngineChatSession.id).where(
                EngineChatSession.id.in_(new_child_ids),
                EngineChatSession.privacy_mode == PRIVATE,
            ).limit(1)
        )
        if private_new.scalar_one_or_none() is not None:
            raise SessionError("Private work changed during erasure; retry the operation.")

    for session in locked_sessions:
        active = _active_turns(session)
        if active:
            session.active_turns = {turn_id: "unknown" for turn_id in active}

    related_entries = await db.execute(
        select(TicketQueueEntry)
        .where(
            TicketQueueEntry.entry_kind == "chat",
            TicketQueueEntry.ticket_id.is_(None),
            or_(
                TicketQueueEntry.queued_by_session.in_(locked_ids),
                TicketQueueEntry.session_id.in_(locked_ids),
            ),
        )
        .order_by(TicketQueueEntry.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    queue_entries = related_entries.scalars().all()
    now = func.now()
    for entry in queue_entries:
        was_uncertain = _tombstone_chat_entry(entry, now)
        if was_uncertain:
            child = next((row for row in locked_sessions if row.id == entry.session_id), None)
            if child is not None:
                active = _active_turns(child)
                if not active and entry.reserved_turn_id is not None:
                    child.active_turns = {str(entry.reserved_turn_id): "unknown"}

    ids = list(locked_ids)
    await db.execute(delete(ExternalActorTask).where(ExternalActorTask.session_id.in_(ids)))
    gone = await db.execute(delete(EngineChatMessage).where(EngineChatMessage.session_id.in_(ids)))
    for session in locked_sessions:
        session.status = "ended"
        session.ended_at = func.coalesce(session.ended_at, func.now())
        session.updated_at = func.now()
        session.title = TITLE
        session.system_prompt = None
        session.metadata_json = {"ended": True, "messages_deleted": True}
    from aria_engine.chat_attachments import remove_private_after_commit
    remove_private_after_commit(db, locked_ids)
    return len(locked_ids), max(gone.rowcount or 0, 0)
