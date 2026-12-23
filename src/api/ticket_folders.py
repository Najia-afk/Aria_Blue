"""The folder of a ticket under aria_memories/tickets/: <ticket_id>-<short-title>/ with result.md in it.

The name is made by aria_models/workspace_files.py; this module finds the ticket. A ticket keeps the
folder it has, also when its title changes.
"""
from __future__ import annotations

import asyncio

from fastapi import HTTPException, Request
from sqlalchemy import select

from aria_models import workspace_files


async def folder_of(ticket_id: str, request: Request, root) -> str:
    """The folder name of the ticket or goal ``ticket_id`` names; 404 when there is none, before anything is written."""
    from db.models import Goal, Ticket
    from db.session import AsyncSessionLocal
    from routers.goals import _goal_uuid
    from routers.tickets import _by_id, _private_kept_from

    asked = ticket_id.strip()
    async with AsyncSessionLocal() as db:
        found = (await db.execute(select(Ticket.ticket_id, Ticket.title, Ticket.private).where(_by_id(asked)))).first()
        if found is not None and found[2] and await _private_kept_from(request, db):
            found = None
        elif found is None:
            try:
                named = Goal.id == _goal_uuid(asked)
            except ValueError:
                named = Goal.goal_id == asked
            found = (await db.execute(select(Goal.goal_id, Goal.title).where(named))).first()
        if found is None:
            raise HTTPException(404, (
                f"No ticket or goal '{asked[:100]}': nothing was written. Pass the ticket_id that the ticket or goal "
                "tools returned, or leave ticket_id out and name a category."))
        others = (await db.execute(
            select(Ticket.ticket_id).where(Ticket.ticket_id.startswith(f"{found[0]}-", autoescape=True)))).scalars().all()
    there = await asyncio.to_thread(workspace_files.ticket_folders, root)
    return workspace_files.ticket_folder(found[0], found[1], there, others)
