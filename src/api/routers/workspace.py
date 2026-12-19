"""
Workspace API — what Aria's workspace is.

    GET /workspace/config    the workspace catalog (aria_models/workspace.yaml), as the API loaded it

Read-only. The catalog is the one place categories, protected files, source roots, limits and
periods are written; the artifact and source routes read the same values.
"""
import logging

from fastapi import APIRouter

from aria_models import workspace as workspace_catalog

router = APIRouter(tags=["Workspace"])
logger = logging.getLogger("aria.api.workspace")


@router.get("/workspace/config")
def workspace_config():
    """The workspace catalog: categories, protected files, source roots, limits and periods."""
    return workspace_catalog.load_workspace()
