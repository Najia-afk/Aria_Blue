"""
16-R: GET /flow/measured, what the request log measured between a tool call and the database.

A pure read of aria_engine.request_log (src/api/request_flow.py). The route itself is not
recorded: it is one of ``request_log.left_out`` of the catalog.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

import request_flow
from deps import get_db

router = APIRouter(tags=["Flow"])


@router.get("/flow/measured")
async def read_measured(
    minutes: int | None = Query(None, ge=1),
    tool: str | None = None,
    skill: str | None = None,
    agent: str | None = None,
    session: str | None = None,
    route: str | None = None,
    table: str | None = None,
    limit: int | None = Query(None, ge=1),
    db: AsyncSession = Depends(get_db),
):
    """Measured paths (tool, route, table, read or write) and callers of the last ``minutes``, with what was cut."""
    return await request_flow.measured(db, minutes, limit=limit, tool=tool, skill=skill, agent=agent,
                                       session=session, route=route, table=table)
