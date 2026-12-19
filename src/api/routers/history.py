"""
History API (S-228) — what changed in a file of Aria's workspace, when, by which agent.

    GET /workspace/history?category=&filename=            the newest changes of one file
    GET /workspace/history?category=&filename=&commit=    what one of them changed (a diff)

Read-only. The commits are made by the artifact routes (workspace_history.py); this route
only reads them. A file without history is answered with the reason, not with an error.
"""
import asyncio

from fastapi import APIRouter, HTTPException, Query

import workspace_history
from aria_models import workspace as workspace_catalog
from routers import artifacts

router = APIRouter(tags=["Workspace"])

_HISTORY = workspace_catalog.value("artifacts", "history")


def _why_empty(path: str, off: str) -> str:
    if off:
        return f"No history is kept: {off}. Your files are written as before; tell the operator."
    if not workspace_history.kept_for(path):
        return (
            f"No history is kept for '{path.split('/')[0]}': only categories whose lifetime is 'forever' "
            "in the workspace catalog are recorded."
        )
    return (
        "No change of this file is recorded. History starts with the first write or delete made "
        "through write_artifact or delete_artifact after it was switched on; check the path with list_artifacts."
    )


@router.get("/workspace/history")
async def artifact_history(
    category: str,
    filename: str,
    limit: int | None = Query(None, ge=1, description="Changes to return, newest first."),
    commit: str | None = Query(None, description="A commit of the list: return what it changed."),
):
    """Changes of aria_memories/<category>/<filename>, newest first; with ``commit``, its diff.

    A deleted file keeps its history: the path is the one it had.
    """
    artifacts._validate_path_segment(category)
    artifacts._validate_path_segment(filename)
    root = artifacts._storage_root()
    parts = artifacts._canonical_artifact_parts(category, None, filename)
    path = "/".join([category, *parts])
    if not artifacts._is_inside_root(root / path):
        raise HTTPException(status_code=404, detail=f"Artifact not found: {path}")
    off = workspace_history.unavailable(root)
    count = min(limit or _HISTORY["default_entries"], _HISTORY["max_entries"])
    found = [] if off else await asyncio.to_thread(workspace_history.entries, root, path, count)
    answer = {"path": path, "kept": not off and workspace_history.kept_for(path), "entries": found, "count": len(found)}
    if not found:
        answer["note"] = _why_empty(path, off)
    if commit and found:
        diff = await asyncio.to_thread(workspace_history.change, root, path, commit)
        if diff is None:
            raise HTTPException(
                status_code=404,
                detail=f"'{commit}' is no change of {path}. Pass a 'commit' of the entries, unchanged.",
            )
        answer.update(commit=commit, diff=diff[:_HISTORY["diff_chars"]], diff_truncated=len(diff) > _HISTORY["diff_chars"])
    return answer
