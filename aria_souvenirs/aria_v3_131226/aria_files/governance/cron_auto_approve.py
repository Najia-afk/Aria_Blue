"""Cron Auto-Approver — Consent Gate for Aria Cron Job Registration.

Provides low-risk cron job auto-approval with 24h override window.
Used to register PatternIdentityUpdater cron jobs without manual intervention.

Classes:
    CronJobRiskLevel — risk level enum
    ApprovalStatus — approval status enum
    CronJobRegistration — registration record dataclass
    CronAutoApprover — main approver engine

Functions:
    register_low_risk_cron_job — register a low-risk cron job
    check_cron_job_approval — check if a job is approved

Singleton:
    cron_auto_approver — default approver instance
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional


class CronJobRiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


@dataclass
class CronJobRegistration:
    """A cron job registration record."""

    job_id: str
    job_name: str
    cron_expression: str
    command: str
    risk_level: CronJobRiskLevel
    status: ApprovalStatus
    requested_by: str
    created_at: str
    override_window_expires: Optional[str] = None
    decided_by: Optional[str] = None
    reason: Optional[str] = None
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "job_name": self.job_name,
            "cron_expression": self.cron_expression,
            "command": self.command,
            "risk_level": self.risk_level.value,
            "status": self.status.value,
            "requested_by": self.requested_by,
            "created_at": self.created_at,
            "override_window_expires": self.override_window_expires,
            "decided_by": self.decided_by,
            "reason": self.reason,
            "metadata": self.metadata,
        }


class CronAutoApprover:
    """Consent gate engine for auto-approving low-risk cron jobs.

    Low-risk jobs are auto-approved with a 24h override window.
    After the window expires, approval lapses unless re-confirmed.
    """

    OVERRIDE_WINDOW_HOURS = 24

    def __init__(self):
        self.low_risk_jobs: set[str] = set()
        self.registrations: dict[str, CronJobRegistration] = {}
        self._counter: int = 0

    def _next_id(self) -> str:
        self._counter += 1
        return f"cron-{self._counter:06d}"

    def register_low_risk_cron_job(
        self,
        job_name: str,
        cron_expression: str,
        command: str,
        requested_by: str = "system",
        metadata: Optional[dict] = None,
    ) -> CronJobRegistration:
        """Register a low-risk cron job with auto-approval.

        Returns a CronJobRegistration with APPROVED status and a 24h override window.
        """
        job_id = self._next_id()

        now = datetime.now(timezone.utc)
        override_expires = now + timedelta(hours=self.OVERRIDE_WINDOW_HOURS)

        registration = CronJobRegistration(
            job_id=job_id,
            job_name=job_name,
            cron_expression=cron_expression,
            command=command,
            risk_level=CronJobRiskLevel.LOW,
            status=ApprovalStatus.APPROVED,
            requested_by=requested_by,
            created_at=now.isoformat(),
            override_window_expires=override_expires.isoformat(),
            decided_by="consent_gate_auto",
            reason="Low-risk job auto-approved with 24h override window",
            metadata=metadata or {},
        )

        self.registrations[job_id] = registration
        self.low_risk_jobs.add(job_name)

        return registration

    def check_cron_job_approval(self, job_id: str) -> bool:
        """Check if a cron job is currently approved.

        Returns True if the job exists, is APPROVED, and the override window hasn't expired.
        """
        reg = self.registrations.get(job_id)
        if reg is None:
            return False

        if reg.status != ApprovalStatus.APPROVED:
            return False

        # Check override window expiration
        if reg.override_window_expires:
            try:
                expires = datetime.fromisoformat(reg.override_window_expires)
                if datetime.now(timezone.utc) > expires:
                    # Window expired — lapse approval
                    reg.status = ApprovalStatus.EXPIRED
                    return False
            except (ValueError, TypeError):
                pass

        return True

    def revoke_approval(self, job_id: str, reason: str = "revoked") -> bool:
        """Revoke approval for a cron job."""
        reg = self.registrations.get(job_id)
        if reg is None:
            return False
        reg.status = ApprovalStatus.REJECTED
        reg.reason = reason
        reg.decided_by = "manual_revoke"
        return True

    def get_registration(self, job_id: str) -> Optional[CronJobRegistration]:
        return self.registrations.get(job_id)

    def list_registrations(self) -> list[CronJobRegistration]:
        return list(self.registrations.values())


# Singleton instance
cron_auto_approver = CronAutoApprover()


# Convenience functions for direct import
def register_low_risk_cron_job(
    job_name: str,
    cron_expression: str,
    command: str,
    requested_by: str = "system",
    metadata: Optional[dict] = None,
) -> CronJobRegistration:
    """Register a low-risk cron job via the default approver."""
    return cron_auto_approver.register_low_risk_cron_job(
        job_name=job_name,
        cron_expression=cron_expression,
        command=command,
        requested_by=requested_by,
        metadata=metadata,
    )


def check_cron_job_approval(job_id: str) -> bool:
    """Check if a cron job is currently approved via the default approver."""
    return cron_auto_approver.check_cron_job_approval(job_id)


__all__ = [
    "CronJobRiskLevel",
    "ApprovalStatus",
    "CronJobRegistration",
    "CronAutoApprover",
    "cron_auto_approver",
    "register_low_risk_cron_job",
    "check_cron_job_approval",
]
