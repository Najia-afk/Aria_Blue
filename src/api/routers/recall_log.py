"""
The recall log (S-156): what recall put into each turn, read only.

A row holds ids and similarities, never text: the ids of semantic memories (kind ``semantic``) or
of archived messages (kind ``archive``). The engine writes the rows and removes the old ones
(aria_engine.recall_policy).
"""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine.recall_policy import RECALL_LOG_KEEP_DAYS
from db.models import RecallLog
from deps import get_db

router = APIRouter(tags=["Memories"])


@router.get("/recall-log")
async def read_recall_log(
    limit: int = Query(50, ge=1, le=500),
    session_id: uuid.UUID | None = None,
    agent_id: str | None = None,
    kind: str | None = None,
    outcome: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """The newest rows of the recall log, with how long a row is kept."""
    stmt = select(RecallLog).order_by(RecallLog.created_at.desc()).limit(limit)
    asked = ((RecallLog.session_id, session_id), (RecallLog.agent_id, agent_id),
             (RecallLog.kind, kind), (RecallLog.outcome, outcome))
    for column, value in asked:
        if value is not None:
            stmt = stmt.where(column == value)
    rows = (await db.execute(stmt)).scalars().all()
    return {"entries": [row.to_dict() for row in rows], "count": len(rows), "kept_days": RECALL_LOG_KEEP_DAYS}
