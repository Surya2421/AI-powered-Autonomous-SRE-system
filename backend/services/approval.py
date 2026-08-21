from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta

from models import (
    ApprovalDecisionAction,
    ApprovalStatus,
    PolicyGateDecision,
    PolicyGateOutcome,
    ProposalApproval,
    Resolution,
)


class ApprovalWorkflowError(ValueError):
    """Base error for fail-closed proposal approval transitions."""


class ApprovalNotRequiredError(ApprovalWorkflowError):
    pass


class ApprovalForbiddenError(ApprovalWorkflowError):
    pass


class ApprovalIntegrityError(ApprovalWorkflowError):
    pass


class ApprovalStateError(ApprovalWorkflowError):
    pass


class ProposalApprovalWorkflow:
    """Authorizes an immutable proposal when policy requires it; never executes it."""

    FINGERPRINT_ALGORITHM = "sha256:v1"

    def __init__(self, ttl_minutes: int = 60) -> None:
        if ttl_minutes < 1:
            raise ValueError("Approval TTL must be at least one minute.")
        self._ttl = timedelta(minutes=ttl_minutes)

    def request(
        self,
        policy: PolicyGateDecision,
        resolution: Resolution,
        *,
        now: datetime | None = None,
    ) -> ProposalApproval:
        self._validate_relationship(policy, resolution)
        self._validate_policy_flags(policy)
        if policy.outcome == PolicyGateOutcome.AUTO_ALLOWED:
            raise ApprovalNotRequiredError(
                "Policy auto-allowed this proposal; human approval is not required."
            )
        if policy.outcome == PolicyGateOutcome.FORBIDDEN:
            raise ApprovalForbiddenError(
                "Policy forbids this proposal; human approval cannot override policy."
            )
        if policy.outcome != PolicyGateOutcome.REQUIRES_APPROVAL:
            raise ApprovalIntegrityError("Unknown policy outcome; approval fails closed.")
        if not resolution.proposed_action or resolution.risk_level is None:
            raise ApprovalIntegrityError(
                "The proposal lacks action or risk data required for approval."
            )

        requested_at = self._utc(now)
        return ProposalApproval(
            incident_id=resolution.incident_id,
            policy_decision_id=policy.id,
            policy_decision_version=policy.version,
            proposal_fingerprint=self.fingerprint(policy, resolution),
            fingerprint_algorithm=self.FINGERPRINT_ALGORITHM,
            proposed_action=resolution.proposed_action,
            risk_level=resolution.risk_level,
            requested_at=requested_at,
            expires_at=requested_at + self._ttl,
        )

    def refresh(
        self,
        approval: ProposalApproval,
        policy: PolicyGateDecision | None,
        resolution: Resolution | None,
        *,
        now: datetime | None = None,
    ) -> ProposalApproval:
        if approval.approval_status not in {
            ApprovalStatus.PENDING,
            ApprovalStatus.APPROVED,
        }:
            return approval
        current_time = self._utc(now)
        if current_time >= approval.expires_at:
            return approval.model_copy(
                update={
                    "approval_status": ApprovalStatus.EXPIRED,
                    "decided_at": current_time,
                    "decision_reason": "Approval expired before a decision was accepted.",
                }
            )
        if policy is None or resolution is None:
            return self._invalidate(
                approval,
                current_time,
                "Current policy decision or Resolution is unavailable.",
            )
        if (
            policy.id != approval.policy_decision_id
            or policy.version != approval.policy_decision_version
            or policy.outcome != PolicyGateOutcome.REQUIRES_APPROVAL
        ):
            return self._invalidate(
                approval,
                current_time,
                "The policy decision was superseded or no longer requires approval.",
            )
        try:
            current_fingerprint = self.fingerprint(policy, resolution)
        except ApprovalIntegrityError:
            return self._invalidate(
                approval,
                current_time,
                "The current proposal cannot be validated.",
            )
        if current_fingerprint != approval.proposal_fingerprint:
            return self._invalidate(
                approval,
                current_time,
                "The Resolution proposal changed after approval was requested.",
            )
        return approval

    def decide(
        self,
        approval: ProposalApproval,
        action: ApprovalDecisionAction,
        approver_identity: str,
        reason: str,
        *,
        now: datetime | None = None,
    ) -> ProposalApproval:
        if approval.approval_status != ApprovalStatus.PENDING:
            raise ApprovalStateError(
                f"Approval is {approval.approval_status.value}; only pending approvals "
                "can be decided."
            )
        identity = approver_identity.strip()
        decision_reason = reason.strip()
        if not identity or not decision_reason:
            raise ApprovalIntegrityError(
                "Approver identity and decision reason are required."
            )
        status = (
            ApprovalStatus.APPROVED
            if action == ApprovalDecisionAction.APPROVE
            else ApprovalStatus.REJECTED
        )
        return approval.model_copy(
            update={
                "approval_status": status,
                "decided_at": self._utc(now),
                "approver_identity": identity,
                "decision_reason": decision_reason,
            }
        )

    def authorizes(
        self,
        approval: ProposalApproval,
        policy: PolicyGateDecision | None,
        resolution: Resolution | None,
        *,
        now: datetime | None = None,
    ) -> bool:
        if approval.approval_status != ApprovalStatus.APPROVED:
            return False
        current_time = self._utc(now)
        if current_time >= approval.expires_at or policy is None or resolution is None:
            return False
        if (
            policy.id != approval.policy_decision_id
            or policy.version != approval.policy_decision_version
            or policy.outcome != PolicyGateOutcome.REQUIRES_APPROVAL
        ):
            return False
        try:
            return self.fingerprint(policy, resolution) == approval.proposal_fingerprint
        except ApprovalIntegrityError:
            return False

    @classmethod
    def fingerprint(
        cls, policy: PolicyGateDecision, resolution: Resolution
    ) -> str:
        cls._validate_relationship(policy, resolution)
        if not resolution.proposed_action or resolution.risk_level is None:
            raise ApprovalIntegrityError(
                "The proposal lacks action or risk data required for fingerprinting."
            )
        canonical = {
            "schema": cls.FINGERPRINT_ALGORITHM,
            "incident_id": str(resolution.incident_id),
            "policy_decision_id": str(policy.id),
            "policy_decision_version": policy.version,
            "policy_outcome": policy.outcome.value,
            "proposed_action": resolution.proposed_action,
            "risk_level": resolution.risk_level.value,
            "action_characteristics": resolution.action_characteristics.model_dump(
                mode="json"
            ),
            "prerequisites": resolution.prerequisites,
            "rollback_considerations": resolution.rollback_considerations,
        }
        encoded = json.dumps(
            canonical,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def _validate_relationship(
        policy: PolicyGateDecision, resolution: Resolution
    ) -> None:
        if policy.incident_id != resolution.incident_id:
            raise ApprovalIntegrityError(
                "Policy decision and Resolution belong to different incidents."
            )
        if policy.proposed_action != resolution.proposed_action:
            raise ApprovalIntegrityError(
                "Policy decision does not describe the current Resolution proposal."
            )
        if policy.risk_level != resolution.risk_level:
            raise ApprovalIntegrityError(
                "Policy decision risk does not match the current Resolution."
            )
        if policy.action_characteristics != resolution.action_characteristics:
            raise ApprovalIntegrityError(
                "Policy decision action characteristics do not match the Resolution."
            )

    @staticmethod
    def _validate_policy_flags(policy: PolicyGateDecision) -> None:
        expected_approval = policy.outcome == PolicyGateOutcome.REQUIRES_APPROVAL
        expected_forbidden = policy.outcome == PolicyGateOutcome.FORBIDDEN
        if (
            policy.requires_human_approval != expected_approval
            or policy.forbidden != expected_forbidden
        ):
            raise ApprovalIntegrityError(
                "Policy outcome flags are inconsistent; approval fails closed."
            )

    @staticmethod
    def _invalidate(
        approval: ProposalApproval, now: datetime, reason: str
    ) -> ProposalApproval:
        return approval.model_copy(
            update={
                "approval_status": ApprovalStatus.INVALIDATED,
                "decided_at": now,
                "decision_reason": reason,
            }
        )

    @staticmethod
    def _utc(value: datetime | None) -> datetime:
        if value is None:
            return datetime.now(UTC)
        if value.tzinfo is None:
            raise ValueError("Approval timestamps must be timezone-aware.")
        return value.astimezone(UTC)
