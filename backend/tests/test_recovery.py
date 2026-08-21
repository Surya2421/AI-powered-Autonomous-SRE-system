from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from models import (
    ApprovalStatus,
    BlastRadius,
    ExecutionResult,
    ExecutionStatus,
    PolicyGateOutcome,
    RecoveryCriteria,
    RecoveryPolicyOutcome,
    RecoveryProposalType,
    ResolutionActionType,
    RiskLevel,
    RollbackType,
    TypedActionType,
    VerificationEvidence,
    VerificationEvidenceType,
    VerificationResult,
    VerificationStatus,
)
from policies import ResolutionPolicyGate
from services import (
    DeterministicRecoveryPlanner,
    RecoveryLifecycleError,
    RecoveryPolicyGate,
    RecoveryRelationshipError,
)
from tests.test_policy_gate import make_incident, make_resolution


def make_recovery_inputs(
    *,
    verification_status=VerificationStatus.NOT_RECOVERED,
    environment="test",
    risk_level=RiskLevel.LOW,
    action_type=ResolutionActionType.CONFIGURATION_CHANGE,
    destructive=False,
    reversible=True,
    blast_radius=BlastRadius.SINGLE_SERVICE,
    missing_evidence=None,
):
    incident = make_incident(environment)
    resolution = make_resolution(
        incident,
        risk_level=risk_level,
        action_type=action_type,
        destructive=destructive,
        reversible=reversible,
        blast_radius=blast_radius,
    )
    policy = ResolutionPolicyGate().evaluate(incident, resolution)
    completed = datetime.now(UTC) - timedelta(minutes=2)
    execution = ExecutionResult(
        execution_id=uuid4(),
        incident_id=incident.id,
        resolution_id=resolution.id,
        policy_decision_id=policy.id,
        action_type=(
            TypedActionType.CONFIGURATION_CHANGE
            if action_type == ResolutionActionType.CONFIGURATION_CHANGE
            else TypedActionType.RESTART_SERVICE
        ),
        target_service=incident.service,
        target=incident.service,
        environment=incident.environment,
        policy_outcome=policy.outcome,
        approval_status=(
            ApprovalStatus.APPROVED
            if policy.outcome == PolicyGateOutcome.REQUIRES_APPROVAL
            else ApprovalStatus.NOT_REQUIRED
        ),
        execution_status=ExecutionStatus.SUCCEEDED,
        started_at=completed - timedelta(seconds=1),
        completed_at=completed,
        executor_type="stored-future-adapter-result",
        simulation=True,
        idempotency_key="recovery-test-execution-001",
        safe_result_summary="Stored execution metadata; not recovery evidence.",
    )
    health = VerificationEvidence(
        evidence_type=VerificationEvidenceType.SERVICE_HEALTH,
        tool_name="get_service_health",
        source="test-read-only",
        collected_at=completed + timedelta(seconds=10),
        query={"service": incident.service},
        result_status="success",
        observed_values={"status": "unhealthy"},
    )
    metrics = VerificationEvidence(
        evidence_type=VerificationEvidenceType.METRICS,
        tool_name="get_metrics",
        source="test-read-only",
        collected_at=completed + timedelta(seconds=10),
        query={"service": incident.service},
        result_status="success",
        observed_values={
            "availability": 0.7,
            "error_rate": 0.3,
            "latency_ms": 3000,
        },
    )
    verification = VerificationResult(
        incident_id=incident.id,
        execution_id=execution.execution_id,
        resolution_id=resolution.id,
        status=verification_status,
        summary="Fresh evidence did not confirm recovery.",
        confidence=0.85 if verification_status == VerificationStatus.NOT_RECOVERED else 0.3,
        evidence=[health, metrics],
        criteria=RecoveryCriteria(
            service=incident.service,
            environment=incident.environment,
            expected_health_state="healthy",
            minimum_availability=0.99,
            maximum_error_rate=0.01,
            maximum_latency_ms=250,
        ),
        missing_evidence=missing_evidence or [],
        started_at=completed + timedelta(seconds=5),
    )
    return incident, resolution, execution, verification, policy


def test_not_recovered_produces_safe_bounded_rollback_proposal():
    inputs = make_recovery_inputs()

    plan = DeterministicRecoveryPlanner().plan(*inputs)

    assert plan.proposal_type == RecoveryProposalType.ROLLBACK
    assert plan.rollback_proposal is not None
    assert plan.rollback_proposal.rollback_type == RollbackType.RESTORE_CONFIGURATION
    assert plan.rollback_proposal.target_services == [inputs[0].service]
    assert set(plan.rollback_proposal.supporting_evidence_ids) == {
        item.id for item in inputs[3].evidence
    }
    assert plan.decision.outcome == RecoveryPolicyOutcome.ELIGIBLE_FOR_FUTURE_EXECUTION
    assert plan.decision.eligible_for_future_execution is True


def test_inconclusive_produces_conservative_human_escalation_proposal():
    inputs = make_recovery_inputs(
        verification_status=VerificationStatus.INCONCLUSIVE,
        missing_evidence=["required metrics evidence missing"],
    )

    plan = DeterministicRecoveryPlanner().plan(*inputs)

    assert plan.proposal_type == RecoveryProposalType.ESCALATION
    assert plan.escalation_proposal is not None
    assert "required metrics evidence missing" in plan.escalation_proposal.missing_information
    assert plan.decision.outcome == RecoveryPolicyOutcome.REQUIRES_APPROVAL
    assert plan.decision.eligible_for_future_execution is False


@pytest.mark.parametrize(
    "status",
    [VerificationStatus.RECOVERED, VerificationStatus.VERIFICATION_FAILED],
)
def test_recovered_and_verification_failed_states_reject_planning(status):
    inputs = make_recovery_inputs(verification_status=status)

    with pytest.raises(RecoveryLifecycleError):
        DeterministicRecoveryPlanner().plan(*inputs)


@pytest.mark.parametrize(
    "action_type",
    [
        ResolutionActionType.UNKNOWN,
        ResolutionActionType.SERVICE_RESTART,
        ResolutionActionType.DEPLOYMENT_ROLLBACK,
        ResolutionActionType.DATA_CHANGE,
        ResolutionActionType.ACCESS_CHANGE,
    ],
)
def test_unknown_or_unsupported_rollback_semantics_are_forbidden(action_type):
    inputs = make_recovery_inputs(action_type=action_type)

    plan = DeterministicRecoveryPlanner().plan(*inputs)

    assert plan.proposal_type == RecoveryProposalType.NONE
    assert plan.rollback_proposal is None
    assert plan.decision.outcome == RecoveryPolicyOutcome.FORBIDDEN
    assert plan.decision.matched_rule == "no_safe_recovery_action"


@pytest.mark.parametrize(
    ("destructive", "reversible"),
    [(True, True), (False, False), (None, True), (False, None)],
)
def test_destructive_irreversible_or_unknown_characteristics_are_forbidden(
    destructive, reversible
):
    inputs = make_recovery_inputs(
        destructive=destructive,
        reversible=reversible,
    )

    plan = DeterministicRecoveryPlanner().plan(*inputs)

    assert plan.decision.outcome == RecoveryPolicyOutcome.FORBIDDEN
    assert plan.proposal_type == RecoveryProposalType.NONE


def test_production_rollback_requires_human_approval():
    inputs = make_recovery_inputs(environment="production")

    plan = DeterministicRecoveryPlanner().plan(*inputs)

    assert plan.rollback_proposal is not None
    assert plan.decision.outcome == RecoveryPolicyOutcome.REQUIRES_APPROVAL
    assert plan.decision.requires_human_approval is True
    assert plan.decision.eligible_for_future_execution is False


def test_medium_risk_rollback_requires_human_approval():
    inputs = make_recovery_inputs(risk_level=RiskLevel.MEDIUM)

    plan = DeterministicRecoveryPlanner().plan(*inputs)

    assert plan.decision.outcome == RecoveryPolicyOutcome.REQUIRES_APPROVAL


def test_missing_required_verification_evidence_fails_closed():
    incident, resolution, execution, verification, policy = make_recovery_inputs()
    verification = verification.model_copy(update={"evidence": verification.evidence[:1]})

    plan = DeterministicRecoveryPlanner().plan(
        incident, resolution, execution, verification, policy
    )

    assert plan.decision.outcome == RecoveryPolicyOutcome.FORBIDDEN
    assert "evidence" in plan.no_safe_action_reason.lower()


def test_wrong_incident_execution_resolution_verification_or_policy_is_rejected():
    incident, resolution, execution, verification, policy = make_recovery_inputs()
    planner = DeterministicRecoveryPlanner()

    with pytest.raises(RecoveryRelationshipError):
        planner.plan(
            incident,
            resolution,
            execution.model_copy(update={"incident_id": uuid4()}),
            verification,
            policy,
        )
    with pytest.raises(RecoveryRelationshipError):
        planner.plan(
            incident,
            resolution,
            execution,
            verification.model_copy(update={"execution_id": uuid4()}),
            policy,
        )
    with pytest.raises(RecoveryRelationshipError):
        planner.plan(
            incident,
            resolution.model_copy(update={"incident_id": uuid4()}),
            execution,
            verification,
            policy,
        )
    with pytest.raises(RecoveryRelationshipError):
        planner.plan(
            incident,
            resolution,
            execution,
            verification,
            policy.model_copy(update={"incident_id": uuid4()}),
        )


def test_policy_gate_forbids_destructive_and_irreversible_rollback_proposals():
    incident, resolution, execution, verification, policy = make_recovery_inputs()
    base = DeterministicRecoveryPlanner().plan(
        incident, resolution, execution, verification, policy
    ).rollback_proposal
    gate = RecoveryPolicyGate()
    for altered in (
        base.model_copy(update={"destructive": True}),
        base.model_copy(update={"reversible": False}),
    ):
        decision = gate.decide(
            plan_id=uuid4(),
            incident=incident,
            resolution=resolution,
            execution=execution,
            verification=verification,
            source_policy=policy,
            proposal_type=RecoveryProposalType.ROLLBACK,
            rollback=altered,
            escalation=None,
            no_safe_reason=None,
        )
        assert decision.outcome == RecoveryPolicyOutcome.FORBIDDEN
        assert decision.matched_rule == "unsafe_rollback_characteristics"


def test_multi_service_rollback_requires_approval_when_incident_target_is_included():
    incident, resolution, execution, verification, policy = make_recovery_inputs()
    base = DeterministicRecoveryPlanner().plan(
        incident, resolution, execution, verification, policy
    ).rollback_proposal
    multi = base.model_copy(
        update={
            "target_services": [incident.service, "checkout-worker"],
            "blast_radius": BlastRadius.MULTI_SERVICE,
        }
    )

    decision = RecoveryPolicyGate().decide(
        plan_id=uuid4(),
        incident=incident,
        resolution=resolution,
        execution=execution,
        verification=verification,
        source_policy=policy,
        proposal_type=RecoveryProposalType.ROLLBACK,
        rollback=multi,
        escalation=None,
        no_safe_reason=None,
    )

    assert decision.outcome == RecoveryPolicyOutcome.REQUIRES_APPROVAL


def test_evidence_ids_must_belong_to_stored_verification_evidence():
    incident, resolution, execution, verification, policy = make_recovery_inputs()
    base = DeterministicRecoveryPlanner().plan(
        incident, resolution, execution, verification, policy
    ).rollback_proposal
    fabricated = base.model_copy(update={"supporting_evidence_ids": [uuid4()]})

    decision = RecoveryPolicyGate().decide(
        plan_id=uuid4(),
        incident=incident,
        resolution=resolution,
        execution=execution,
        verification=verification,
        source_policy=policy,
        proposal_type=RecoveryProposalType.ROLLBACK,
        rollback=fabricated,
        escalation=None,
        no_safe_reason=None,
    )

    assert decision.outcome == RecoveryPolicyOutcome.FORBIDDEN
    assert decision.matched_rule == "invalid_evidence_references"


def test_recovery_planner_has_no_execution_llm_tool_or_external_escalation_dependency():
    planner = DeterministicRecoveryPlanner()
    names = " ".join(vars(planner)).lower()

    assert "executor" not in names
    assert "llm" not in names
    assert "tool" not in names
    assert "client" not in names
    assert "rollback_executor" not in names
