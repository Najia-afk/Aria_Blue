"""S-176: the private session, a conversation that is not kept.

The flag is the column chat_sessions.privacy_mode. It is set when the session is created and
never changed. Archival, the sentiment sync and seeding leave such a session out. When it ends
its messages are deleted and the row stays with the fact and the time: agent, type, model,
counters, when it began and when it ended. No title, no prompt, no metadata of the turns.

Work it handed to other agents goes with it: the queue entries, the sessions they opened with their
messages, archived copies, sentiment and recall rows. The request log and the recall log never name
a private session. Work whose origin is not clear is not guessed at: the erasure stops and says so.
Ending a session does not prove that a model provider stopped.
What removes the row that stays: DELETE /engine/sessions/{id}.
"""
from __future__ import annotations

from sqlalchemy import column, delete, func, or_, select, table, update
from sqlalchemy.dialects.postgresql import UUID

from aria_engine.exceptions import SessionError

STARTER_KEY = "started_by_session"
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
NOT_FROM_PRIVATE = (
    "Refused: this chat is private and is deleted when it ends, but what this call writes would be kept. Hand the "
    "work to one agent instead (agent_manager__spawn_focused_agent or start_background_delegation): that is deleted too."
)
_SENTIMENT_SYNC_QUEUE = table(
    "sentiment_sync_queue", column("session_id", UUID(as_uuid=True)), schema="aria_engine",
)
# What a private session leaves behind. The chat page and the API answer say these lines.
REMAINS = (
    "The fact and the time of the session: agent, model, counters, start and end. No message, no title.",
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
    "the fact and the time of the session stay. Work you hand to other agents from here is deleted with it. "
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


def accepting_messages():
    from db.models import EngineChatSession

    return or_(EngineChatSession.privacy_mode != PRIVATE, EngineChatSession.status != "ended")


def private_session_ids():
    from db.models import EngineChatSession

    return select(EngineChatSession.id).where(EngineChatSession.privacy_mode == PRIVATE)


def idle_for(hours: int) -> tuple:
    """Clauses of a private chat nobody ended: untouched for ``hours`` and still open or holding messages.

    A helper is never named on its own: it goes when the chat that started it does.
    """
    from db.models import EngineChatMessage, EngineChatSession

    has_messages = select(EngineChatMessage.id).where(EngineChatMessage.session_id == EngineChatSession.id).exists()
    return (
        EngineChatSession.updated_at < func.now() - func.make_interval(0, 0, 0, 0, hours),
        func.coalesce(EngineChatSession.metadata_json[STARTER_KEY].astext, "") == "",
        or_(EngineChatSession.status != "ended", has_messages),
    )


def _started_by(session_ids):
    """The sessions a turn of these sessions opened: the server records the starter (deps.metadata_with_starter)."""
    from db.models import EngineChatSession

    return EngineChatSession.metadata_json[STARTER_KEY].astext.in_([str(session_id) for session_id in session_ids])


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
        private_children = await db.execute(
            select(EngineChatSession.id).where(
                or_(EngineChatSession.id.in_(child_ids), _started_by(frontier)),
                EngineChatSession.privacy_mode == PRIVATE,
            )
        )
        frontier = {row[0] for row in private_children.all()} - session_ids
        session_ids.update(frontier)
    return session_ids


async def forget_messages(db, *where, preserve_roots: bool = False) -> tuple[int, int]:
    """Fence, scrub and end private sessions and their private queued children.

    Session rows are locked in UUID order before queue rows. The work a private session handed on is
    deleted with it; with ``preserve_roots`` the selected sessions themselves keep their row.
    """
    from db.models import (
        EngineChatMessage,
        EngineChatMessageArchive,
        EngineChatSession,
        EngineChatSessionArchive,
        ExternalActorTask,
        RecallLog,
        RequestLog,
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
    rechecked = await db.execute(private_session_ids().where(*where, EngineChatSession.id.in_(roots)))
    if {row[0] for row in rechecked.all()} != roots:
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
    deleted_children = set()
    if queue_entries:
        from db.models import EngineChatDelegationBinding

        sessions_by_id = {session.id: session for session in locked_sessions}
        parents_by_child = {}
        for entry in queue_entries:
            child = sessions_by_id.get(entry.session_id)
            parent = sessions_by_id.get(entry.queued_by_session)
            payload = entry.work_payload
            if parent is None or (entry.session_id is not None and child is None):
                raise SessionError("External private delegation reference; erasure requires review.")
            if entry.session_id is not None and entry.session_id == entry.queued_by_session:
                raise SessionError("Self-linked private delegation; erasure requires review.")
            if parent is not None and (
                entry.queued_by != parent.agent_id
                or not isinstance(payload, dict)
                or payload.get("parent_owner") != parent.owner_id
                or payload.get("parent_sensitivity") != parent.sensitivity
            ):
                raise SessionError("Ambiguous private delegation; erasure requires review.")
            if child is not None:
                # A child is agent work: its class is lower than an owner's own chat (memory_scope).
                if (
                    not isinstance(payload, dict)
                    or payload.get("parent_owner") != child.owner_id
                    or entry.agent_id != child.agent_id
                    or entry.queued_by_session is None
                ):
                    raise SessionError("Ambiguous private delegation; erasure requires review.")
                parents_by_child.setdefault(child.id, set()).add(entry.queued_by_session)
        if any(len(parents) != 1 for parents in parents_by_child.values()):
            raise SessionError("Shared private delegation; erasure requires review.")
        checked = set()
        for start in parents_by_child:
            path = set()
            current = start
            while current in parents_by_child and current not in checked:
                if current in path:
                    raise SessionError("Cyclic private delegation; erasure requires review.")
                path.add(current)
                current = next(iter(parents_by_child[current]))
            checked.update(path)
        deleted_children = {
            entry.session_id for entry in queue_entries
            if entry.session_id in locked_ids and entry.session_id != entry.queued_by_session
        }
        if preserve_roots:
            if deleted_children & roots:
                raise SessionError("Selected private session is a child; erasure requires review.")
            deleted_children.difference_update(roots)
        entry_ids = [entry.id for entry in queue_entries]
        started = {session.id for session in locked_sessions
                   if (session.metadata_json or {}).get(STARTER_KEY) in {str(session_id) for session_id in locked_ids}}
        if entry_ids:
            bindings_result = await db.execute(
                select(EngineChatDelegationBinding).where(or_(
                    EngineChatDelegationBinding.entry_id.in_(entry_ids),
                    EngineChatDelegationBinding.parent_session_id.in_(deleted_children),
                    EngineChatDelegationBinding.child_session_id.in_(deleted_children),
                )).order_by(EngineChatDelegationBinding.entry_id).with_for_update()
            )
            bindings = bindings_result.scalars().all()
            entries_by_id = {entry.id: entry for entry in queue_entries}
            for binding in bindings:
                entry = entries_by_id.get(binding.entry_id)
                if (
                    entry is None or binding.binding_version != 1
                    or binding.parent_session_id != entry.queued_by_session
                    or binding.child_session_id != entry.session_id
                    or binding.claim_generation != entry.claim_generation
                    or binding.turn_id != entry.reserved_turn_id
                ):
                    raise SessionError("Ambiguous delegation binding; erasure requires review.")
            bindings_by_id = {binding.entry_id: binding for binding in bindings}
            # Work that was claimed left a binding. A follow-up that was only queued, and perhaps withdrawn, has
            # none: its session is this chat's when the server recorded that a turn of this chat started it.
            if any(
                (entry.claim_generation is not None or entry.reserved_turn_id is not None)
                and entry.id not in bindings_by_id
                for entry in queue_entries
            ) or not deleted_children.issubset({binding.child_session_id for binding in bindings} | started):
                raise SessionError("Unbound private delegation; erasure requires review.")
        if deleted_children:
            shared_queue = await db.execute(
                select(TicketQueueEntry.id).where(
                    or_(TicketQueueEntry.session_id.in_(deleted_children),
                        TicketQueueEntry.queued_by_session.in_(deleted_children)),
                    or_(TicketQueueEntry.entry_kind != "chat", TicketQueueEntry.ticket_id.is_not(None)),
                ).limit(1)
            )
            if shared_queue.first() is not None:
                raise SessionError("Shared child session; erasure requires review.")
        actor_result = await db.execute(
            select(ExternalActorTask.id)
            .where(ExternalActorTask.session_id.in_(locked_ids))
            .limit(1)
        )
        if actor_result.first() is not None:
            raise SessionError("Private actor task; erasure requires review.")
        if entry_ids:
            await db.execute(delete(TicketQueueEntry).where(TicketQueueEntry.id.in_(entry_ids)))
    # Helpers a turn opened directly have no queue entry; they go with the chat all the same.
    deleted_children |= {
        session.id for session in locked_sessions if session.id not in roots
        and (session.metadata_json or {}).get(STARTER_KEY) in {str(session_id) for session_id in locked_ids}
    }

    ids = list(locked_ids)
    archived = (await db.execute(
        select(EngineChatSessionArchive)
        .where(EngineChatSessionArchive.id.in_(ids))
        .order_by(EngineChatSessionArchive.id)
        .with_for_update()
    )).scalars().all()
    sessions_by_id = {session.id: session for session in locked_sessions}
    if any(
        (row.agent_id, row.owner_id, row.sensitivity)
        != (sessions_by_id[row.id].agent_id, sessions_by_id[row.id].owner_id,
            sessions_by_id[row.id].sensitivity)
        for row in archived
    ):
        raise SessionError("Archived session scope changed; erasure requires review.")
    if archived:
        archived_ids = [row.id for row in archived]
        await db.execute(delete(EngineChatMessageArchive).where(
            EngineChatMessageArchive.session_id.in_(archived_ids)))
        await db.execute(delete(EngineChatSessionArchive).where(
            EngineChatSessionArchive.id.in_(archived_ids)))
    await db.execute(delete(_SENTIMENT_SYNC_QUEUE).where(_SENTIMENT_SYNC_QUEUE.c.session_id.in_(ids)))
    await db.execute(delete(RecallLog).where(RecallLog.session_id.in_(ids)))
    # Rows written before a private session's requests stopped being named (src/api/request_log.py).
    await db.execute(update(RequestLog).where(RequestLog.session_id.in_([str(session_id) for session_id in ids]))
                     .values(session_id=None, agent_id=None))
    await db.execute(delete(ExternalActorTask).where(ExternalActorTask.session_id.in_(ids)))
    gone = await db.execute(delete(EngineChatMessage).where(EngineChatMessage.session_id.in_(ids)))
    if deleted_children:
        await db.execute(delete(EngineChatSession).where(EngineChatSession.id.in_(deleted_children)))
    for session in locked_sessions:
        if session.id in deleted_children:
            continue
        session.status = "ended"
        session.ended_at = func.coalesce(session.ended_at, func.now())
        session.updated_at = func.now()
        session.title = TITLE
        session.system_prompt = None
        session.metadata_json = {"ended": True, "messages_deleted": True}
    from aria_engine.chat_attachments import remove_private_after_commit
    remove_private_after_commit(db, locked_ids)
    return len(locked_ids), max(gone.rowcount or 0, 0)
