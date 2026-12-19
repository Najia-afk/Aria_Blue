"""
Artifact index API (S-237): what her workspace holds, and the mark "keep" or "scratch".

Under /artifact-index, not /artifacts: GET /artifacts/{category}/{filename} takes every path there.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import artifact_index
from db.models import ArtifactIndex
from deps import get_db
from routers.artifacts import _validate_path_segment

router = APIRouter(tags=["Artifacts"])


class MarkRequest(BaseModel):
    path: str
    mark: str


def _clean(path: str) -> str:
    """A path relative to aria_memories/ as the index holds it; 400 when it could leave the root."""
    path = path.strip().strip("/").removeprefix("aria_memories/")
    if path:
        _validate_path_segment(path)
    return path


@router.get("/artifact-index")
async def read_artifact_index(
    prefix: str = "",
    limit: int = Query(0, ge=0, le=500, description="Rows at or below prefix to return; 0 for the summary only."),
    db: AsyncSession = Depends(get_db),
):
    """Files, bytes and marks per category; with ``limit`` also the rows at or below ``prefix``."""
    scope = artifact_index._at_or_below(_clean(prefix))
    marked = [func.count().filter(ArtifactIndex.mark == mark) for mark in artifact_index.MARKS]
    totals = select(
        ArtifactIndex.category, func.count(), func.coalesce(func.sum(ArtifactIndex.size_bytes), 0), *marked,
    ).where(scope).group_by(ArtifactIndex.category).order_by(ArtifactIndex.category)
    categories = [
        {"category": category, "files": files, "bytes": int(size), "keep": keep, "scratch": scratch}
        for category, files, size, keep, scratch in (await db.execute(totals)).all()
    ]
    answer = {
        "files": sum(item["files"] for item in categories), "bytes": sum(item["bytes"] for item in categories),
        "categories": categories,
    }
    if limit:
        rows = select(ArtifactIndex).where(scope).order_by(ArtifactIndex.path).limit(limit)
        answer["rows"] = [row.to_dict() for row in (await db.execute(rows)).scalars().all()]
    return answer


@router.put("/artifact-index/mark")
async def mark_artifact(body: MarkRequest, db: AsyncSession = Depends(get_db)):
    """Mark a file, or every file below a folder, "keep" or "scratch". Nothing moves and nothing is deleted."""
    path = _clean(body.path)
    if not path:
        raise HTTPException(status_code=400, detail="path names a file or a folder below aria_memories/")
    try:
        marked = await artifact_index.set_mark(db, path, body.mark)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"mark is one of: {', '.join(artifact_index.MARKS)}")
    except LookupError:
        raise HTTPException(
            status_code=404,
            detail=f"No file at or below '{path}'. Pass a `path` that list_artifacts returned, or a folder of it.",
        )
    await db.commit()
    return marked


@router.post("/artifact-index/reconcile")
async def reconcile_artifact_index(db: AsyncSession = Depends(get_db)):
    """Make the index equal the files: new and changed files get a row, a row without a file goes."""
    counts = await artifact_index.reconcile(db)
    await db.commit()
    return counts
