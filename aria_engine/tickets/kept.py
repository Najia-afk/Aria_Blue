"""Sessions that the bulk clean-up of sessions leaves in place (S-226, B-136).

The session the executor started for a queued ticket holds the transcript of the work. While
the ticket is open, the reads that archive old sessions pass it over: the agent that queued the
ticket reads the transcript where the result event points. Once the ticket is closed the
session is archived like any other. A session is still ended or deleted by a call that names it.
"""
from sqlalchemy import select

from aria_engine.tickets import catalog


def sessions_not_held():
    """The clause of the reads that archive sessions: not the session of an executor's claim whose ticket is open."""
    from db.models import EngineChatSession, Ticket, TicketQueueEntry

    open_states = [name for name, entry in catalog.load_catalog()["states"].items() if entry.get("open")]
    held = (
        select(TicketQueueEntry.session_id).join(Ticket, Ticket.id == TicketQueueEntry.ticket_id)
        .where(TicketQueueEntry.session_id.isnot(None), Ticket.state.in_(open_states))
    )
    return EngineChatSession.id.notin_(held)
