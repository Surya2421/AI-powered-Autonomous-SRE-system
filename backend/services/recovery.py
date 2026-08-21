from __future__ import annotations

from uuid import uuid4

from models import (
    BlastRadius,
    EscalationProposal,
    EscalationType,
    ExecutionResult,
    Incident,
    PolicyGateDecision,
    RecoveryActionPlan,
    RecoveryEscalationDecision,
    RecoveryPlanStatus,
    RecoveryPolicyOutcome,
    RecoveryProposalType,
    Resolution,
    ResolutionActionType,
    RiskLevel,
    RollbackProposal,
    RollbackType,
    TypedActionType,
    VerificationResult,
    VerificationStatus,
)


class RecoveryPlanningError(ValueError):
    pass


class RecoveryLifecycleError(RecoveryPlanningError):
    pass


class RecoveryRelationshipError(RecoveryPlanningError):
    pass


class RecoveryPolicyGate:
    """Deterministic gate for proposal-only rollback and escalation plans."""

    def decide(
        self,
        *,
        plan_id,
        incident: Incident,
        resolution: Resolution,
        execution: ExecutionResult,
        verification: VerificationResult,
        source_policy: PolicyGateDecision,
        proposal_type: RecoveryProposalType,
        rollback: RollbackProposal | None,
        escalation: EscalationProposal | None,
        no_safe_reason: str | None,
    ) -> RecoveryEscalationDecision:
        common = {
            "plan_id": plan_id,
            "incident_id": incident.id,
            "execution_id": execution.execution_id,
            "resolution_id": resolution.id,
            "verification_id": verification.verification_id,
            "source_policy_decision_id": source_policy.id,
            "proposal_type": proposal_type,
        }
        if no_safe_reason is not None or proposal_type == RecoveryProposalType.NONE:
            return RecoveryEscalationDecision(
                **common,
                outcome=RecoveryPolicyOutcome.FORBIDDEN,
                rationale=[
                    no_safe_reason
                    or "No bounded, evidence-grounded recovery proposal is available."
                ],
                matched_rule="no_safe_recovery_action",
                requires_human_approval=False,
                eligible_for_future_execution=False,
                forbidden=True,
            )
        if escalation is not None:
            return RecoveryEscalationDecision(
                **common,
                outcome=RecoveryPolicyOutcome.REQUIRES_APPROVAL,
                rationale=[
                    "Inconclusive recovery state requires explicit human SRE review; "
                    "no external escalation is performed automatically."
                ],
                matched_rule="conservative_human_escalation",
                requires_human_approval=True,
                eligible_for_future_execution=False,
                forbidden=False,
            )
        if rollback is None:
            return RecoveryEscalationDecision(
                **common,
                outcome=RecoveryPolicyOutcome.FORBIDDEN,
                rationale=["Rollback proposal is missing or unclassified."],
                matched_rule="missing_rollback_proposal",
                requires_human_approval=False,
                eligible_for_future_execution=False,
                forbidden=True,
            )

        allowed_evidence = {item.id for item in verification.evidence}
        supplied_evidence = set(rollback.supporting_evidence_ids)
        required_types = set(verification.criteria.required_evidence_types)
        available_types = {item.evidence_type for item in verification.evidence}
        if not supplied_evidence or not supplied_evidence <= allowed_evidence:
            return self._forbidden(
                common,
                "Rollback evidence IDs are missing or do not belong to stored "
                "verification evidence.",
                "invalid_evidence_references",
            )
        if not required_types <= available_types:
            return self._forbidden(
                common,
                "Required verification evidence is missing.",
                "missing_required_evidence",
            )
        if (
            rollback.environment.strip().lower()
            != incident.environment.strip().lower()
            or incident.service not in rollback.target_services
        ):
            return self._forbidden(
                common,
                "Rollback target or environment does not match the Incident.",
                "target_environment_mismatch",
            )
        if rollback.destructive or not rollback.reversible:
            return self._forbidden(
                common,
                "Destructive or irreversible rollback proposals are forbidden.",
                "unsafe_rollback_characteristics",
            )
        if not rollback.bounded:
            return self._forbidden(
                common,
                "Rollback scope is not bounded sufficiently for future execution.",
                "unbounded_rollback",
            )
        if (
            incident.environment.strip().lower() == "production"
            or rollback.risk_level
            in {RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.CRITICAL}
            or rollback.blast_radius
            in {
                BlastRadius.MULTI_SERVICE,
                BlastRadius.ENVIRONMENT_WIDE,
                BlastRadius.GLOBAL,
            }
            or len(rollback.target_services) > 1
        ):
            return RecoveryEscalationDecision(
                **common,
                outcome=RecoveryPolicyOutcome.REQUIRES_APPROVAL,
                rationale=[
                    "Consequential rollback risk, production scope, or meaningful blast "
                    "radius requires explicit human approval."
                ],
                matched_rule="consequential_rollback_requires_approval",
                requires_human_approval=True,
                eligible_for_future_execution=False,
                forbidden=False,
            )
        if (
            rollback.risk_level == RiskLevel.LOW
            and rollback.blast_radius
            in {BlastRadius.SINGLE_INSTANCE, BlastRadius.SINGLE_SERVICE}
        ):
            return RecoveryEscalationDecision(
                **common,
                outcome=RecoveryPolicyOutcome.ELIGIBLE_FOR_FUTURE_EXECUTION,
                rationale=[
                    "The typed rollback is low-risk, bounded, reversible, non-destructive, "
                    "and supported by required fresh evidence."
                ],
                matched_rule="safe_bounded_low_risk_rollback",
                requires_human_approval=False,
                eligible_for_future_execution=True,
                forbidden=False,
            )
        return self._forbidden(
            common,
            "Rollback characteristics did not satisfy a known safe policy rule.",
            "fail_closed_default",
        )

    @staticmethod
    def _forbidden(common, reason: str, rule: str) -> RecoveryEscalationDecision:
        return RecoveryEscalationDecision(
            **common,
            outcome=RecoveryPolicyOutcome.FORBIDDEN,
            rationale=[reason],
            matched_rule=rule,
            requires_human_approval=False,
            eligible_for_future_execution=False,
            forbidden=True,
        )


class DeterministicRecoveryPlanner:
    """Builds evidence-grounded proposals only; never executes or escalates externally."""

    _ROLLBACK_TYPES = {
        ResolutionActionType.CONFIGURATION_CHANGE: RollbackType.RESTORE_CONFIGURATION,
        ResolutionActionType.FEATURE_FLAG_CHANGE: RollbackType.RESTORE_FEATURE_FLAG,
        ResolutionActionType.TRAFFIC_SHIFT: RollbackType.RESTORE_TRAFFIC,
        ResolutionActionType.SCALE_CHANGE: RollbackType.RESTORE_SCALE,
    }
    _EXECUTED_TYPES = {
        ResolutionActionType.CONFIGURATION_CHANGE: TypedActionType.CONFIGURATION_CHANGE,
    }

    def __init__(self, policy_gate: RecoveryPolicyGate | None = None) -> None:
        self._policy_gate = policy_gate or RecoveryPolicyGate()

    def plan(
        self,
        incident: Incident,
        resolution: Resolution,
        execution: ExecutionResult,
        verification: VerificationResult,
        source_policy: PolicyGateDecision,
    ) -> RecoveryActionPlan:
        self._validate_relationships(
            incident, resolution, execution, verification, source_policy
        )
        if verification.status not in {
            VerificationStatus.NOT_RECOVERED,
            VerificationStatus.INCONCLUSIVE,
        }:
            raise RecoveryLifecycleError(
                f"Verification status {verification.status.value} is not eligible for "
                "recovery planning."
            )

        plan_id = uuid4()
        rollback: RollbackProposal | None = None
        escalation: EscalationProposal | None = None
        no_safe_reason: str | None = None

        if verification.status == VerificationStatus.INCONCLUSIVE:
            proposal_type = RecoveryProposalType.ESCALATION
            status = RecoveryPlanStatus.ESCALATION_PROPOSED
            escalation = self._escalation(incident, resolution, verification)
        else:
            rollback_type = self._ROLLBACK_TYPES.get(
                resolution.action_characteristics.action_type
            )
            unsafe_reason = self._rollback_blocker(
                incident, resolution, verification, rollback_type
            )
            if unsafe_reason:
                proposal_type = RecoveryProposalType.NONE
                status = RecoveryPlanStatus.NO_SAFE_ACTION
                no_safe_reason = unsafe_reason
            else:
                proposal_type = RecoveryProposalType.ROLLBACK
                status = RecoveryPlanStatus.ROLLBACK_PROPOSED
                rollback = self._rollback(
                    incident, resolution, verification, rollback_type
                )

        decision = self._policy_gate.decide(
            plan_id=plan_id,
            incident=incident,
            resolution=resolution,
            execution=execution,
            verification=verification,
            source_policy=source_policy,
            proposal_type=proposal_type,
            rollback=rollback,
            escalation=escalation,
            no_safe_reason=no_safe_reason,
        )
        return RecoveryActionPlan(
            plan_id=plan_id,
            incident_id=incident.id,
            execution_id=execution.execution_id,
            resolution_id=resolution.id,
            verification_id=verification.verification_id,
            source_policy_decision_id=source_policy.id,
            verification_status=verification.status,
            status=status,
            proposal_type=proposal_type,
            rollback_proposal=rollback,
            escalation_proposal=escalation,
            no_safe_action_reason=no_safe_reason,
            decision=decision,
        )

    @staticmethod
    def _validate_relationships(
        incident: Incident,
        resolution: Resolution,
        execution: ExecutionResult,
        verification: VerificationResult,
        source_policy: PolicyGateDecision,
    ) -> None:
        if resolution.incident_id != incident.id:
            raise RecoveryRelationshipError("Resolution does not belong to the Incident.")
        if execution.incident_id != incident.id:
            raise RecoveryRelationshipError("Execution does not belong to the Incident.")
        if verification.incident_id != incident.id:
            raise RecoveryRelationshipError("Verification does not belong to the Incident.")
        if execution.resolution_id != resolution.id:
            raise RecoveryRelationshipError(
                "Execution does not reference the current Resolution."
            )
        if verification.resolution_id != resolution.id:
            raise RecoveryRelationshipError(
                "Verification does not reference the current Resolution."
            )
        if verification.execution_id != execution.execution_id:
            raise RecoveryRelationshipError(
                "Verification does not reference the exact Execution."
            )
        if source_policy.incident_id != incident.id:
            raise RecoveryRelationshipError("Policy does not belong to the Incident.")
        if execution.policy_decision_id != source_policy.id:
            raise RecoveryRelationshipError(
                "Execution does not reference the current source Policy decision."
            )
        if source_policy.proposed_action != resolution.proposed_action:
            raise RecoveryRelationshipError(
                "Source Policy no longer matches the current Resolution proposal."
            )
        if source_policy.action_characteristics != resolution.action_characteristics:
            raise RecoveryRelationshipError(
                "Source Policy characteristics no longer match the Resolution."
            )
        expected_execution_type = DeterministicRecoveryPlanner._EXECUTED_TYPES.get(
            resolution.action_characteristics.action_type
        )
        if expected_execution_type is not None and execution.action_type != expected_execution_type:
            raise RecoveryRelationshipError(
                "Execution action type does not match the original Resolution action."
            )

    @staticmethod
    def _rollback_blocker(
        incident: Incident,
        resolution: Resolution,
        verification: VerificationResult,
        rollback_type: RollbackType | None,
    ) -> str | None:
        characteristics = resolution.action_characteristics
        if rollback_type is None:
            return "Rollback semantics are unknown or unsupported for the original action type."
        if characteristics.target_service != incident.service:
            return "A safe rollback target cannot be identified for the Incident service."
        if (
            characteristics.environment is None
            or characteristics.environment.strip().lower()
            != incident.environment.strip().lower()
        ):
            return "Rollback environment does not match the original Incident."
        if characteristics.destructive is not False:
            return "Destructive or unknown rollback semantics are forbidden."
        if characteristics.reversible is not True:
            return "Irreversible or unknown rollback semantics are forbidden."
        if characteristics.blast_radius == BlastRadius.UNKNOWN:
            return "Rollback blast radius is unknown."
        if not resolution.rollback_considerations:
            return "Original Resolution did not provide rollback considerations."
        required_types = set(verification.criteria.required_evidence_types)
        available_types = {item.evidence_type for item in verification.evidence}
        if not verification.evidence or not required_types <= available_types:
            return "Required fresh verification evidence is missing."
        return None

    @staticmethod
    def _rollback(
        incident: Incident,
        resolution: Resolution,
        verification: VerificationResult,
        rollback_type: RollbackType | None,
    ) -> RollbackProposal:
        if rollback_type is None:
            raise RecoveryPlanningError("Rollback type must be classified before proposal.")
        characteristics = resolution.action_characteristics
        bounded = characteristics.blast_radius in {
            BlastRadius.SINGLE_INSTANCE,
            BlastRadius.SINGLE_SERVICE,
            BlastRadius.MULTI_SERVICE,
            BlastRadius.ENVIRONMENT_WIDE,
            BlastRadius.GLOBAL,
        }
        return RollbackProposal(
            rollback_type=rollback_type,
            target_services=[incident.service],
            environment=incident.environment,
            risk_level=resolution.risk_level or RiskLevel.CRITICAL,
            blast_radius=characteristics.blast_radius,
            reversible=True,
            destructive=False,
            bounded=bounded,
            rationale=(
                "Fresh verification evidence shows the recovery criteria remain violated. "
                "This proposal describes a bounded reversal of the original typed change; "
                "it does not execute that reversal."
            ),
            supporting_evidence_ids=[item.id for item in verification.evidence],
            assumptions=list(resolution.assumptions),
            missing_information=list(resolution.missing_information),
            rollback_considerations=list(resolution.rollback_considerations),
        )

    @staticmethod
    def _escalation(
        incident: Incident,
        resolution: Resolution,
        verification: VerificationResult,
    ) -> EscalationProposal:
        missing = list(
            dict.fromkeys(
                [
                    *verification.missing_evidence,
                    *verification.errors,
                    *resolution.missing_information,
                ]
            )
        )
        if not missing:
            missing = [
                "Verification evidence was inconclusive and requires human interpretation."
            ]
        escalation_type = (
            EscalationType.INCIDENT_COMMANDER_REVIEW
            if incident.environment.strip().lower() == "production"
            else EscalationType.HUMAN_SRE_REVIEW
        )
        return EscalationProposal(
            escalation_type=escalation_type,
            target_team="human-sre-review",
            environment=incident.environment,
            risk_level=resolution.risk_level or RiskLevel.HIGH,
            rationale=(
                "Verification was inconclusive. A human should review the stored evidence "
                "and missing information before any recovery action is proposed. No "
                "external escalation is sent automatically."
            ),
            supporting_evidence_ids=[item.id for item in verification.evidence],
            assumptions=list(resolution.assumptions),
            missing_information=missing,
            rollback_considerations=list(resolution.rollback_considerations),
        )
