"""S-175: the scope of a request, from the caller the server verified (S-220), never from a body.

No turn: the operator (dashboard, scheduler, operator key). A proven turn: the scope of its
session (aria_engine/memory_scope.py). A turn that is named and not proven reads as agent work.
"""
import uuid

from fastapi import Request
from sqlalchemy import select

from aria_engine import memory_scope
from aria_engine.memory_scope import Scope


async def caller_scope(request: Request) -> Scope:
    import deps
    from aria_engine.tool_registry import is_agent_isolated
    from db.models import EngineChatSession

    caller = await deps.verified_caller(request)
    if not caller.session and not caller.agent:
        if deps.names_a_turn(request):
            return memory_scope.operator_scope()._replace(reader=memory_scope.AGENT_WORK)
        return memory_scope.operator_scope()
    try:
        session_id = uuid.UUID(str(caller.session))
    except ValueError:
        session_id = None
    isolated, row = False, None
    try:
        async with deps.AsyncSessionLocal() as db:
            isolated = await is_agent_isolated(db, caller.agent)
            if session_id is not None:
                row = (await db.execute(
                    select(EngineChatSession.id, EngineChatSession.owner_id, EngineChatSession.sensitivity)
                    .where(EngineChatSession.id == session_id)
                )).first()
    except Exception:
        row = None  # the session cannot be read: the turn reads as agent work
    return memory_scope.scope_of_session(row, isolated=isolated)._replace(session_id=session_id)
