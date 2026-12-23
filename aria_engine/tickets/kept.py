"""Sessions that the bulk clean-up of sessions leaves in place (S-226, B-136).

The session the executor started for a queued ticket holds the transcript of the work. While
the ticket is open, the reads that archive old sessions pass it over: the agent that queued the
ticket reads the transcript where the result event points. Once the ticket is closed the
session is archived like any other. A session is still ended or deleted by a call that names it.
"""
from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.orm import aliased

from aria_engine.tickets import catalog


def session_has_no_active_turns():
    """For explicit archive/delete, not ghost retention."""
    from db.models import EngineChatSession

    return EngineChatSession.active_turns == {}


TELEGRAM_CHAT_KEPT_HOURS = 72


def telegram_chat_not_in_use():
    """The clause of the clean-up by age: not the owner's Telegram chat of the last days. The jobs archive after
    12 hours; the owner may answer the morning letter in the evening, and the chat must still hold its question."""
    from db.models import EngineChatSession

    return or_(
        and_(func.coalesce(EngineChatSession.metadata_json["channel"].astext, "") != "telegram",
             func.coalesce(EngineChatSession.title, "") != "Telegram"),
        EngineChatSession.updated_at < func.now() - func.make_interval(0, 0, 0, 0, TELEGRAM_CHAT_KEPT_HOURS),
    )


def sessions_not_held():
    """The clause of the reads that archive sessions: not the session of an executor's claim whose ticket is open."""
    from db.models import EngineChatSession, Ticket, TicketQueueEntry

    open_states = [name for name, entry in catalog.load_catalog()["states"].items() if entry.get("open")]
    held = (
        select(TicketQueueEntry.session_id).join(Ticket, Ticket.id == TicketQueueEntry.ticket_id)
        .where(TicketQueueEntry.session_id.isnot(None), Ticket.state.in_(open_states))
    )
    child = aliased(EngineChatSession)
    abandoned_active = select(child.id).where(
        child.id == TicketQueueEntry.session_id,
        TicketQueueEntry.reserved_turn_id.is_not(None),
        child.active_turns.has_key(cast(TicketQueueEntry.reserved_turn_id, String)),
    ).exists()
    open_chat = (
        TicketQueueEntry.entry_kind == "chat",
        or_(TicketQueueEntry.state.in_(("queued", "claimed", "unknown")),
            # Between two rounds, and while it waits for the answer to its question.
            and_(TicketQueueEntry.state == "closed", TicketQueueEntry.work_state.has_key("return_to"),
                 or_(TicketQueueEntry.work_state.has_key("asks"), ~TicketQueueEntry.work_state.has_key("settled")),
                 ~TicketQueueEntry.work_state.has_key("continued"), ~TicketQueueEntry.work_state.has_key("stop")),
            and_(TicketQueueEntry.state == "abandoned", abandoned_active)),
    )
    chat_parents = select(TicketQueueEntry.queued_by_session).where(
        *open_chat, TicketQueueEntry.queued_by_session.isnot(None),
    )
    chat_children = select(TicketQueueEntry.session_id).where(
        *open_chat, TicketQueueEntry.session_id.isnot(None),
    )
    return and_(
        EngineChatSession.id.notin_(held),
        EngineChatSession.id.notin_(chat_parents),
        EngineChatSession.id.notin_(chat_children),
    )
