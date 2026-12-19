"""S-245: what the API process knows about the memory of its container."""

from fastapi import APIRouter

import memory_guard

router = APIRouter(tags=["Memory guard"])


@router.get("/memory-guard")
async def memory_guard_report():
    """Container memory against its limit, this process's share and the state of the guard."""
    return memory_guard.report()
