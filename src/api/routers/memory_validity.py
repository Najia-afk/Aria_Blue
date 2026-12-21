"""
Validity of semantic memories (S-155): a memory can be marked as superseded by another one.

Nothing is deleted and nothing is hidden. The marked row stays where it was and stays readable,
every answer that shows it shows ``superseded_by``, and the row that replaced it is a semantic
memory of its own that a search finds. A mark can be contested with evidence: it then stays, reads
as contested, and recall sends the memory again (aria_engine.memory_cache).
"""

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine import memory_scope
from aria_engine.memory_cache import CONTESTS_KEY, SUPERSEDED_CHAIN_MAX, VALIDITY_KEY, get_memory_cache
from caller_scope import caller_scope
from db.models import SemanticMemory
from deps import get_db, refuse_test_write, registered_caller
from routers.memories import store_semantic_memory
from schemas.requests import CreateSemanticMemory

router = APIRouter(tags=["Memories"])

CORRECTION_CATEGORY = "correction"
# A correction is never stored as less important than this, whatever the memory it replaces was.
CORRECTION_MIN_IMPORTANCE = 0.7
# Who put a mark when the request names nobody and was not made on an agent's turn.
UNNAMED_CALLER = "api"


class SupersedeMemory(BaseModel):
    """Request body for POST /memories/semantic/{id}/supersede: the correction, or the id of a stored memory."""
    correction: str | None = Field(None, min_length=1)
    superseded_by: uuid.UUID | None = None
    reason: str | None = None
    marked_by: str | None = None


class ContestMemoryMark(BaseModel):
    """Request body for POST /memories/semantic/{id}/contest."""
    evidence: str = Field(min_length=1)
    contested_by: str | None = None


async def _memory(db: AsyncSession, memory_id: uuid.UUID, reader: str) -> SemanticMemory:
    row = (await db.execute(select(SemanticMemory).where(
        SemanticMemory.id == memory_id, memory_scope.readable(SemanticMemory, reader),
    ).limit(1))).scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Semantic memory not found")
    return row


async def _refuse_a_circle(db: AsyncSession, old_id: uuid.UUID, replacement: SemanticMemory, reader: str) -> None:
    """A mark never leads back to the row it is on, directly or through the marks behind it."""
    row = replacement
    for _ in range(SUPERSEDED_CHAIN_MAX):
        if row.id == old_id:
            raise HTTPException(status_code=422, detail=(
                "Nothing was marked: the memory named as the replacement is this memory, or is itself superseded by it."))
        if row.superseded_by is None:
            return
        row = await _memory(db, row.superseded_by, reader)
    raise HTTPException(status_code=422, detail=(
        f"Nothing was marked: the memory named as the replacement has more than {SUPERSEDED_CHAIN_MAX} marks behind it."))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def mark_superseded(old: SemanticMemory, new_id: uuid.UUID, marked_by: str, reason: str | None) -> None:
    """Put the mark on a row: the pointer, and who put it, when and why. Its text and the rest stay."""
    old.superseded_by = new_id
    old.metadata_json = {**(old.metadata_json or {}), VALIDITY_KEY: {
        "marked_at": _now(), "marked_by": marked_by, **({"reason": reason} if reason else {})}}


async def store_correction(
    db: AsyncSession, request, text: str, marked_by: str, reason: str | None,
    corrects: SemanticMemory | None = None, scope: Any = None, sensitivity: str | None = None,
) -> uuid.UUID:
    """Store a correction as a semantic memory, the way any semantic memory is stored, and answer its id.

    ``corrects`` is the one memory it replaces; a correction of a selection of memories names none.
    """
    metadata = {**({"corrects": str(corrects.id)} if corrects is not None else {}), **({"reason": reason} if reason else {})}
    importance = max(float(getattr(corrects, "importance", None) or 0), CORRECTION_MIN_IMPORTANCE)
    stored = await store_semantic_memory(CreateSemanticMemory(
        content=text, category=CORRECTION_CATEGORY, importance=importance, source=marked_by, metadata=metadata,
        sensitivity=sensitivity or getattr(corrects, "sensitivity", None),
    ), request, scope=memory_scope.as_scope(scope), db=db)
    return uuid.UUID(stored["id"])


@router.post("/memories/semantic/{memory_id}/supersede")
async def supersede_memory(
    memory_id: uuid.UUID, body: SupersedeMemory, request: Request,
    db: AsyncSession = Depends(get_db),
    scope: Any = Depends(caller_scope),
):
    """Mark a semantic memory as superseded, by a correction given as text or by a stored memory.

    The memory is kept as it is and stays readable. A correction given as text is stored as a
    semantic memory (category ``correction``), so a search finds it. A memory that carries a mark
    is not marked again (409): the row it points to can be marked, and the mark can be contested.
    """
    marked_by = body.marked_by or await registered_caller(request, db) or UNNAMED_CALLER
    refuse_test_write(request, source=marked_by)
    if (body.correction is None) == (body.superseded_by is None):
        raise HTTPException(status_code=422, detail=(
            "Nothing was marked: give 'correction' (the text that replaces the memory) or "
            "'superseded_by' (the id of a stored memory), one of the two."))
    caller = memory_scope.as_scope(scope)
    old = await _memory(db, memory_id, caller.reader)
    if old.superseded_by is not None:
        raise HTTPException(status_code=409, detail=(
            f"Nothing was marked: this memory is already superseded by {old.superseded_by}. "
            "To correct it again, mark that memory; to dispute the mark, contest it."))
    if body.superseded_by is not None:
        await _refuse_a_circle(db, old.id, await _memory(db, body.superseded_by, caller.reader), caller.reader)
        new_id = body.superseded_by
    else:
        assert body.correction is not None
        new_id = await store_correction(db, request, body.correction, marked_by, body.reason,
                                        corrects=old, scope=caller)
    mark_superseded(old, new_id, marked_by, body.reason)
    await db.commit()
    get_memory_cache().invalidate_semantic()
    return {"id": str(old.id), "superseded_by": str(new_id), "marked": True,
            "correction_stored": body.correction is not None}


@router.post("/memories/semantic/{memory_id}/contest")
async def contest_memory_mark(
    memory_id: uuid.UUID, body: ContestMemoryMark, request: Request,
    db: AsyncSession = Depends(get_db),
    scope: Any = Depends(caller_scope),
):
    """Contest the mark on a semantic memory, with evidence.

    The mark stays and every contest is kept with its evidence under ``metadata.validity.contests``.
    A contested memory is recalled again, labelled as marked and contested.
    """
    contested_by = body.contested_by or await registered_caller(request, db) or UNNAMED_CALLER
    refuse_test_write(request, source=contested_by)
    old = await _memory(db, memory_id, memory_scope.as_scope(scope).reader)
    if old.superseded_by is None:
        raise HTTPException(status_code=409, detail="Nothing was recorded: this memory carries no mark to contest.")
    metadata = dict(old.metadata_json or {})
    validity = dict(metadata.get(VALIDITY_KEY) or {})
    validity[CONTESTS_KEY] = [*(validity.get(CONTESTS_KEY) or []), {
        "evidence": body.evidence, "contested_by": contested_by, "contested_at": _now()}]
    old.metadata_json = {**metadata, VALIDITY_KEY: validity}
    await db.commit()
    get_memory_cache().invalidate_semantic()
    return {"id": str(old.id), "superseded_by": str(old.superseded_by), "contested": True,
            "contests": len(validity[CONTESTS_KEY]),
            "note": "The mark stays and reads as contested. Recall sends this memory again, labelled."}
