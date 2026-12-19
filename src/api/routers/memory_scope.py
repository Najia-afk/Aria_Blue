"""S-175: the classes of memories and sessions, as the operator sees and changes them.

  GET   /memory-scope                      — the catalog entry and how many rows hold each class
  PATCH /memory-scope/{kind}/{row_id}      — change the class of one row (operator key)
  POST  /memory-scope/class-by-origin      — class the rows written before the columns by where
                                             they came from; a dry run unless dry_run=false (operator key)

The second command rewrites rows: it runs when the operator sends it, never at start-up.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine import memory_scope
from aria_models import workspace
from db.models import EngineChatSession, EngineChatSessionArchive, Memory, SemanticMemory
from deps import SESSION_STARTER_KEY, get_db

router = APIRouter(tags=["Memory scope"])

OPERATOR_ONLY = "The class of a row is changed with the operator key."
# The value of metadata.origin that the seeders give a memory made of the owner's own words.
OWNER_ORIGIN = "user"
_ROWS = {"memory": Memory, "semantic_memory": SemanticMemory,
         "session": EngineChatSession, "archived_session": EngineChatSessionArchive}


class SetClass(BaseModel):
    sensitivity: str


def _operator_only(request: Request) -> None:
    from auth import is_operator_request

    if not is_operator_request(request):
        raise HTTPException(status_code=403, detail=OPERATOR_ONLY)


def _forget_cached_reads() -> None:
    try:
        from aria_engine.memory_cache import get_memory_cache
        get_memory_cache().invalidate_all()
    except Exception:
        pass


@router.get("/memory-scope")
async def memory_scope_overview(db: AsyncSession = Depends(get_db)):
    """The classes, which reader receives which, and how many rows hold each class."""
    rows = {}
    for kind, model in _ROWS.items():
        counted = await db.execute(select(model.sensitivity, func.count()).group_by(model.sensitivity))
        rows[kind] = {row[0]: int(row[1]) for row in counted.all()}
    return {**workspace.value("memory_scope"), "rows": rows}


@router.patch("/memory-scope/{kind}/{row_id}")
async def set_class_of_row(
    kind: str, row_id: uuid.UUID, body: SetClass, request: Request, db: AsyncSession = Depends(get_db),
):
    """Change the class of one row. The operator key only; a class that is refused at write is refused here."""
    _operator_only(request)
    if kind not in _ROWS:
        raise HTTPException(status_code=400, detail=f"Unknown kind; known: {', '.join(_ROWS)}")
    try:
        wanted = memory_scope.class_of_write(memory_scope.operator_scope(), body.sensitivity)
    except ValueError as refused:
        raise HTTPException(status_code=422, detail=str(refused))
    model = _ROWS[kind]
    changed = await db.execute(
        update(model).where(model.id == row_id).values(sensitivity=wanted).returning(model.id))
    if changed.first() is None:
        raise HTTPException(status_code=404, detail="No such row")
    await db.commit()
    _forget_cached_reads()
    return {"kind": kind, "id": str(row_id), "sensitivity": wanted}


def _by_origin() -> dict:
    """Which rows of before the columns are the owner's own: his chats, and memories made of his words."""
    own_types = workspace.value("memory_scope", "owner_chat_session_types")
    return {
        "session": (EngineChatSession, EngineChatSession.session_type.in_(own_types),
                    ~EngineChatSession.metadata_json.has_key(SESSION_STARTER_KEY)),
        "archived_session": (EngineChatSessionArchive, EngineChatSessionArchive.session_type.in_(own_types),
                             ~EngineChatSessionArchive.metadata_json.has_key(SESSION_STARTER_KEY)),
        "semantic_memory": (SemanticMemory, SemanticMemory.metadata_json["origin"].astext == OWNER_ORIGIN),
    }


@router.post("/memory-scope/class-by-origin")
async def class_rows_by_origin(request: Request, dry_run: bool = True, db: AsyncSession = Depends(get_db)):
    """Give the owner's own rows of before the columns the class of his chats. Counts only unless dry_run=false.

    Touches a row only while it still holds the column defaults (class and provenance): a class
    the operator set, and every row written since, is left as it is.
    """
    _operator_only(request)
    wanted = memory_scope.owner_chat_class()
    rows = {}
    for kind, (model, *own) in _by_origin().items():
        where = (model.sensitivity == memory_scope.default_class(), model.provenance == "unknown", *own)
        if dry_run:
            rows[kind] = (await db.execute(select(func.count()).select_from(model).where(*where))).scalar() or 0
        else:
            rows[kind] = (await db.execute(update(model).where(*where).values(sensitivity=wanted))).rowcount
    if not dry_run:
        await db.commit()
        _forget_cached_reads()
    return {"dry_run": dry_run, "class": wanted, "rows": rows}
