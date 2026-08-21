from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from models import (
    ApprovalDecisionAction,
    ApprovalStatus,
    PolicyGateOutcome,
    ProposalApproval,
    RiskLevel,
)
from policies import ResolutionPolicyGate
from services import (
    ApprovalForbiddenError,
    ApprovalNotRequiredError,
    ApprovalStateError,
    ProposalApprovalWorkflow,
)
from tests.test_policy_gate import make_incident, make_resolution


def make_policy_and_resolution(
    *, risk_level: RiskLevel = RiskLevel.HIGH, environment: str = "test"
):
    incident = make_incident(environment)
    resolution = make_resolution(incident, risk_level=risk_level)
    policy = ResolutionPolicyGate().evaluate(incident, resolution)
    return incident, policy, resolution


def test_auto_allowed_policy_does_not_create_approval():
    _, policy, resolution = make_policy_and_resolution(risk_level=RiskLevel.LOW)

    with pytest.raises(ApprovalNotRequiredError, match="not required"):
        ProposalApprovalWorkflow().request(policy, resolution)


def test_requires_approval_creates_pending_immutable_record():
    _, policy, resolution = make_policy_and_resolution()
    approval = ProposalApprovalWorkflow().request(policy, resolution)

    assert policy.outcome == PolicyGateOutcome.REQUIRES_APPROVAL
    assert approval.approval_status == ApprovalStatus.PENDING
    assert approval.policy_decision_id == policy.id
    assert approval.policy_decision_version == policy.version
    assert approval.proposal_fingerprint
    assert approval.identity_assurance == "prototype_unverified"
    with pytest.raises(ValidationError):
        approval.approval_status = ApprovalStatus.APPROVED


def test_forbidden_policy_cannot_be_overridden_by_human_approval():
    incident = make_incident()
    resolution = make_resolution(incident, destructive=True)
    policy = ResolutionPolicyGate().evaluate(incident, resolution)

    with pytest.raises(ApprovalForbiddenError, match="cannot override"):
        ProposalApprovalWorkflow().request(policy, resolution)


def test_pending_approval_can_be_approved_with_identity_and_reason():
    _, policy, resolution = make_policy_and_resolution()
    workflow = ProposalApprovalWorkflow()
    pending = workflow.request(policy, resolution)

    approved = workflow.decide(
        pending,
        ApprovalDecisionAction.APPROVE,
        "surya-prototype",
        "Reviewed the exact proposal and bounded rollback plan.",
    )

    assert approved.approval_status == ApprovalStatus.APPROVED
    assert approved.approver_identity == "surya-prototype"
    assert workflow.authorizes(approved, policy, resolution) is True


def test_pending_approval_can_be_rejected():
    _, policy, resolution = make_policy_and_resolution()
    workflow = ProposalApprovalWorkflow()
    pending = workflow.request(policy, resolution)

    rejected = workflow.decide(
        pending,
        ApprovalDecisionAction.REJECT,
        "surya-prototype",
        "Risk is not acceptable for the current incident window.",
    )

    assert rejected.approval_status == ApprovalStatus.REJECTED
    assert workflow.authorizes(rejected, policy, resolution) is False


def test_rejected_approval_cannot_later_be_approved():
    _, policy, resolution = make_policy_and_resolution()
    workflow = ProposalApprovalWorkflow()
    rejected = workflow.decide(
        workflow.request(policy, resolution),
        ApprovalDecisionAction.REJECT,
        "prototype-reviewer",
        "Rejected.",
    )

    with pytest.raises(ApprovalStateError, match="only pending"):
        workflow.decide(
            rejected,
            ApprovalDecisionAction.APPROVE,
            "prototype-reviewer",
            "Changed mind.",
        )


def test_approved_approval_cannot_later_be_rejected():
    _, policy, resolution = make_policy_and_resolution()
    workflow = ProposalApprovalWorkflow()
    approved = workflow.decide(
        workflow.request(policy, resolution),
        ApprovalDecisionAction.APPROVE,
        "prototype-reviewer",
        "Approved.",
    )

    with pytest.raises(ApprovalStateError, match="only pending"):
        workflow.decide(
            approved,
            ApprovalDecisionAction.REJECT,
            "prototype-reviewer",
            "Changed mind.",
        )


def test_expired_approval_becomes_expired_and_cannot_authorize():
    _, policy, resolution = make_policy_and_resolution()
    workflow = ProposalApprovalWorkflow(ttl_minutes=5)
    requested_at = datetime(2026, 8, 21, 0, 0, tzinfo=UTC)
    pending = workflow.request(policy, resolution, now=requested_at)

    expired = workflow.refresh(
        pending,
        policy,
        resolution,
        now=requested_at + timedelta(minutes=5),
    )

    assert expired.approval_status == ApprovalStatus.EXPIRED
    assert workflow.authorizes(
        expired,
        policy,
        resolution,
        now=requested_at + timedelta(minutes=6),
    ) is False
    with pytest.raises(ApprovalStateError):
        workflow.decide(
            expired,
            ApprovalDecisionAction.APPROVE,
            "prototype-reviewer",
            "Too late.",
        )


def test_changed_proposal_invalidates_pending_approval():
    _, policy, resolution = make_policy_and_resolution()
    workflow = ProposalApprovalWorkflow()
    pending = workflow.request(policy, resolution)
    changed = resolution.model_copy(
        update={"proposed_action": "A materially different action."}
    )

    invalidated = workflow.refresh(pending, policy, changed)

    assert invalidated.approval_status == ApprovalStatus.INVALIDATED
    assert workflow.authorizes(invalidated, policy, changed) is False


def test_changed_policy_decision_invalidates_approval():
    _, policy, resolution = make_policy_and_resolution()
    workflow = ProposalApprovalWorkflow()
    pending = workflow.request(policy, resolution)
    superseding_policy = policy.model_copy(update={"id": uuid4()})

    invalidated = workflow.refresh(pending, superseding_policy, resolution)

    assert invalidated.approval_status == ApprovalStatus.INVALIDATED
    assert "superseded" in (invalidated.decision_reason or "")


def test_unknown_approval_status_fails_structured_validation():
    _, policy, resolution = make_policy_and_resolution()
    payload = ProposalApprovalWorkflow().request(policy, resolution).model_dump()
    payload["approval_status"] = "unknown"

    with pytest.raises(ValidationError):
        ProposalApproval.model_validate(payload)


def test_fingerprint_is_deterministic_and_covers_structured_proposal():
    _, policy, resolution = make_policy_and_resolution()
    first = ProposalApprovalWorkflow.fingerprint(policy, resolution)
    second = ProposalApprovalWorkflow.fingerprint(policy, resolution.model_copy(deep=True))

    assert first == second
    assert len(first) == 64


def test_two_different_proposals_produce_different_fingerprints():
    _, policy, resolution = make_policy_and_resolution()
    changed_resolution = resolution.model_copy(
        update={"proposed_action": "Use a different bounded proposal."}
    )
    changed_policy = policy.model_copy(
        update={"proposed_action": changed_resolution.proposed_action}
    )

    assert ProposalApprovalWorkflow.fingerprint(
        policy, resolution
    ) != ProposalApprovalWorkflow.fingerprint(changed_policy, changed_resolution)


def test_approval_workflow_has_no_llm_action_tool_or_execution_dependency():
    workflow = ProposalApprovalWorkflow()
    names = " ".join(vars(workflow)).lower()

    assert "llm" not in names
    assert "tool" not in names
    assert "execution" not in names
    assert "action" not in names
