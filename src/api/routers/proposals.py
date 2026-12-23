"""
Improvement Proposals endpoints — self-improvement PR loop (S5-06).

Safety rules:
- Low risk (cron, params): Can auto-implement after 24h if no rejection
- Medium risk (new skills, API changes): Requires explicit approval
- High risk (architecture, security): Requires approval + review by Claude/human
- Proposals CANNOT modify soul/ directory
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from auth import OPERATOR, is_operator_request
from operator_log import name_action
from db.models import ImprovementProposal
from deps import get_db
from pagination import paginate_query, build_paginated_response
from schemas.requests import CreateProposal, ReviewProposal
import ticket_mirror

router = APIRouter(tags=["Proposals"])
logger = logging.getLogger("aria.api.proposals")

# Paths that proposals cannot touch
_FORBIDDEN_PATHS = ["soul/", "aria_mind/soul/", "aria_mind/SOUL.md", "aria_mind/SOUL_EVIL.md"]

# The lean list (S-283): enough to read the queue and the answers, without description, code or
# rationale. A column added later is not in it unless it is named here.
_LEAN_FIELDS = (
    "id", "title", "status", "created_at", "reviewed_by", "reviewed_at", "decision_note",
    "outcome_by", "outcome_at", "outcome_note",
)


def _require_operator(request: Request) -> str:
    """Refuse anyone but the operator. Returns the name a decision is recorded under."""
    if not is_operator_request(request):
        raise HTTPException(
            status_code=403,
            detail="Only the operator reviews proposals, on the dashboard's Proposals page.",
        )
    return OPERATOR


def _record_decision(proposal, note: str | None, decided_by: str) -> None:
    """approved or rejected: the note, who decided and when. An outcome belonged to the earlier decision."""
    proposal.decision_note = note
    proposal.reviewed_by = decided_by
    proposal.reviewed_at = func.now()
    proposal.outcome_by = proposal.outcome_at = proposal.outcome_note = None


def only_an_approved_one(status: str | None) -> None:
    """409 for an outcome on a proposal that was not approved; the ticket of a proposal is held to it too."""
    if status not in ("approved", "implemented"):
        raise HTTPException(
            status_code=409,
            detail=(
                f"Only an approved proposal can be marked implemented; this one is '{status}'. "
                "Approve it first. Nothing was stored."
            ),
        )


def _record_outcome(proposal, note: str | None, done_by: str) -> None:
    """implemented: who carried an approved proposal out, when, and what was done. The decision stays."""
    only_an_approved_one(proposal.status)
    proposal.outcome_by = done_by
    proposal.outcome_at = func.now()
    proposal.outcome_note = note


@router.post("/proposals")
async def create_proposal(body: CreateProposal, db: AsyncSession = Depends(get_db)):
    """Aria proposes an improvement."""
    file_path = body.file_path or ""
    if any(fp in (file_path or "") for fp in _FORBIDDEN_PATHS):
        raise HTTPException(status_code=403, detail="Proposals cannot modify soul/ directory")

    proposal = ImprovementProposal(
        title=body.title,
        description=body.description,
        category=body.category,
        risk_level=body.risk_level,
        file_path=file_path,
        current_code=body.current_code,
        proposed_code=body.proposed_code,
        rationale=body.rationale or "",
    )
    db.add(proposal)
    await ticket_mirror.follow(db, ticket_mirror.LEGACY_PROPOSAL, proposal)
    await db.commit()
    await db.refresh(proposal)
    return {"created": True, "id": str(proposal.id)}


def _proposals():
    """What the proposal reads select from: the proposals, or their tickets seen as proposals when the setting is on (S-13S)."""
    return ticket_mirror.source(ticket_mirror.LEGACY_PROPOSAL, ImprovementProposal)


@router.get("/proposals")
async def list_proposals(
    status: str = None,
    page: int = 1,
    per_page: int = 25,
    lean: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """List proposals with optional status filter. `lean` returns the short rows, without bodies."""
    ImprovementProposal = _proposals()
    base = select(ImprovementProposal).order_by(ImprovementProposal.created_at.desc())
    if status:
        base = base.where(ImprovementProposal.status == status)

    count_stmt = select(func.count()).select_from(base.subquery())
    total = (await db.execute(count_stmt)).scalar() or 0
    stmt, _ = paginate_query(base, page, per_page)
    result = await db.execute(stmt)
    items = [p.to_dict() for p in result.scalars().all()]
    if lean:
        items = [{name: item.get(name) for name in _LEAN_FIELDS} for item in items]
    return build_paginated_response(items, total, page, per_page)


@router.get("/proposals/{proposal_id}")
async def get_proposal(proposal_id: str, db: AsyncSession = Depends(get_db)):
    """Get a single proposal by ID."""
    ImprovementProposal = _proposals()
    result = await db.execute(
        select(ImprovementProposal).where(ImprovementProposal.id == proposal_id)
    )
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return proposal.to_dict()


@router.patch("/proposals/{proposal_id}")
async def review_proposal(
    proposal_id: str,
    body: ReviewProposal,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Approve or reject a proposal. Operator only: Aria cannot review her own proposals.

    approved, rejected: the decision with its note, who decided and when. A rejection needs a note.
    implemented: the outcome of an approved proposal (who carried it out, when, what was done).
    """
    decided_by = _require_operator(request)
    new_status = body.status
    if new_status not in ("approved", "rejected", "implemented"):
        raise HTTPException(status_code=400, detail="status must be 'approved', 'rejected', or 'implemented'")
    note = (body.note or "").strip() or None
    # Enforced here and not in the schema: the rows rejected before the note existed have none.
    if new_status == "rejected" and not note:
        raise HTTPException(
            status_code=422,
            detail=(
                "A rejection needs a note: say why in 'note', so that the agent can read the reason. "
                "Nothing was stored."
            ),
        )

    result = await db.execute(
        select(ImprovementProposal).where(ImprovementProposal.id == proposal_id)
    )
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")

    if new_status == "implemented":
        _record_outcome(proposal, note, (body.done_by or "").strip() or decided_by)
    else:
        _record_decision(proposal, note, decided_by)
    proposal.status = new_status
    name_action(request, f"proposal.{new_status}", str(proposal.id))  # C-9: the log names the decision
    await ticket_mirror.follow(db, ticket_mirror.LEGACY_PROPOSAL, proposal)
    await db.commit()
    return {"updated": True, "id": str(proposal.id), "status": new_status}


@router.delete("/proposals/{proposal_id}")
async def delete_proposal(proposal_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    _require_operator(request)
    result = await db.execute(
        select(ImprovementProposal).where(ImprovementProposal.id == proposal_id)
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Proposal not found")
    await db.delete(row)
    await ticket_mirror.withdraw(db, ticket_mirror.LEGACY_PROPOSAL, proposal_id)
    name_action(request, "proposal.deleted", proposal_id)
    await db.commit()
    return {"deleted": True, "id": proposal_id}
