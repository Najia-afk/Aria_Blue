"""S-176: the private session, a conversation that is not kept.

The flag is the column chat_sessions.privacy_mode. It is set when the session is created and
never changed. Archival, the sentiment sync and seeding leave such a session out. When it ends
its messages are deleted and the row stays with the fact and the time: agent, type, model,
counters, when it began and when it ended. No title, no prompt, no metadata of the turns.

No hold applies: nothing here asks whether something wants the messages kept.
What removes the row that stays: DELETE /engine/sessions/{id}.
"""
from __future__ import annotations

from sqlalchemy import delete, func, or_, select, update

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
    "the fact and the time of the session stay. You will not find this conversation later.\n"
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


async def forget_messages(db, *where) -> tuple[int, int]:
    """End private sessions and delete messages plus attributable actor content.

    Returns (sessions, messages deleted). A session that is not private is never touched here.
    """
    from db.models import EngineChatMessage, EngineChatSession, ExternalActorTask

    found = await db.execute(private_session_ids().where(*where).with_for_update())
    ids = [row[0] for row in found.all()]
    if not ids:
        return 0, 0
    # Actor task requests, context snapshots, messages, and results share the
    # owning session's retention. Event rows cascade from each task.
    await db.execute(delete(ExternalActorTask).where(ExternalActorTask.session_id.in_(ids)))
    gone = await db.execute(delete(EngineChatMessage).where(EngineChatMessage.session_id.in_(ids)))
    await db.execute(
        update(EngineChatSession).where(EngineChatSession.id.in_(ids)).values(
            status="ended",
            ended_at=func.coalesce(EngineChatSession.ended_at, func.now()),
            updated_at=func.now(),
            title=TITLE,
            system_prompt=None,
            metadata_json={"ended": True, "messages_deleted": True},
        )
    )
    from aria_engine.chat_attachments import remove_private_after_commit
    remove_private_after_commit(db, ids)
    return len(ids), max(gone.rowcount or 0, 0)
