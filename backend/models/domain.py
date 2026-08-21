from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


def utc_now() -> datetime:
    return datetime.now(UTC)


class Severity(StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class IncidentStatus(StrEnum):
    DETECTED = "detected"
    INVESTIGATING = "investigating"
    DIAGNOSED = "diagnosed"
    AWAITING_APPROVAL = "awaiting_approval"
    REMEDIATING = "remediating"
    VERIFYING = "verifying"
    RESOLVED = "resolved"
    ROLLED_BACK = "rolled_back"
    ESCALATED = "escalated"


class EventType(StrEnum):
    INCIDENT_CREATED = "incident.created"
    INVESTIGATION_STARTED = "investigation.started"
    INVESTIGATION_COMPLETED = "investigation.completed"
    EVIDENCE_COLLECTED = "evidence.collected"
    CODE_CONTEXT_RETRIEVED = "code_context.retrieved"
    DIAGNOSIS_CREATED = "diagnosis.created"
    RESOLUTION_PROPOSED = "resolution.proposed"
    POLICY_GATE_EVALUATED = "policy.gate.evaluated"
    ACTION_PROPOSED = "action.proposed"
    POLICY_DECIDED = "policy.decided"
    APPROVAL_REQUESTED = "approval.requested"
    APPROVAL_APPROVED = "approval.approved"
    APPROVAL_REJECTED = "approval.rejected"
    APPROVAL_EXPIRED = "approval.expired"
    APPROVAL_INVALIDATED = "approval.invalidated"
    APPROVAL_DECIDED = "approval.decided"
    EXECUTION_STARTED = "execution.started"
    EXECUTION_SUCCEEDED = "execution.succeeded"
    EXECUTION_FAILED = "execution.failed"
    EXECUTION_REJECTED = "execution.rejected"
    EXECUTION_IDEMPOTENT_REPLAY = "execution.idempotent_replay"
    ACTION_EXECUTED = "action.executed"
    VERIFICATION_STARTED = "verification.started"
    VERIFICATION_COMPLETED = "verification.completed"
    VERIFICATION_FAILED = "verification.failed"
    VERIFICATION_INCONCLUSIVE = "verification.inconclusive"
    RECOVERY_PLAN_CREATED = "recovery.plan.created"
    RECOVERY_PLAN_FORBIDDEN = "recovery.plan.forbidden"
    RECOVERY_PLAN_REQUIRES_APPROVAL = "recovery.plan.requires_approval"
    RECOVERY_PLAN_ELIGIBLE = "recovery.plan.eligible"
    INCIDENT_RESOLVED = "incident.resolved"
    INCIDENT_ESCALATED = "incident.escalated"


class EvidenceKind(StrEnum):
    LOG = "log"
    METRIC = "metric"
    SERVICE_HEALTH = "service_health"
    DEPLOYMENT = "deployment"
    CODE = "code"
    DOCUMENTATION = "documentation"
    INCIDENT_MEMORY = "incident_memory"


class ActionKind(StrEnum):
    RUN_TESTS = "run_tests"
    RESTART_SERVICE = "restart_service"
    SCALE_SERVICE = "scale_service"
    ROLLBACK_DEPLOYMENT = "rollback_deployment"


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class PolicyOutcome(StrEnum):
    AUTO_APPROVE = "auto_approve"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


class ApprovalStatus(StrEnum):
    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    INVALIDATED = "invalidated"


class ApprovalDecisionAction(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class AuthorizationState(StrEnum):
    AUTO_AUTHORIZED = "auto_authorized"
    AWAITING_HUMAN_APPROVAL = "awaiting_human_approval"
    FORBIDDEN = "forbidden"


class ExecutionStatus(StrEnum):
    NOT_STARTED = "not_started"
    VALIDATING = "validating"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REJECTED = "rejected"
    SKIPPED = "skipped"
    IDEMPOTENT_REPLAY = "idempotent_replay"


class InvestigationStatus(StrEnum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    FAILED = "failed"


class DiagnosisStatus(StrEnum):
    DIAGNOSED = "diagnosed"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    FAILED = "failed"


class ResolutionStatus(StrEnum):
    PROPOSED = "proposed"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    FAILED = "failed"


class ResolutionActionType(StrEnum):
    NO_OP = "no_op"
    CONFIGURATION_CHANGE = "configuration_change"
    FEATURE_FLAG_CHANGE = "feature_flag_change"
    SERVICE_RESTART = "service_restart"
    DEPLOYMENT_ROLLBACK = "deployment_rollback"
    TRAFFIC_SHIFT = "traffic_shift"
    SCALE_CHANGE = "scale_change"
    DATA_CHANGE = "data_change"
    ACCESS_CHANGE = "access_change"
    UNKNOWN = "unknown"


class BlastRadius(StrEnum):
    SINGLE_INSTANCE = "single_instance"
    SINGLE_SERVICE = "single_service"
    MULTI_SERVICE = "multi_service"
    ENVIRONMENT_WIDE = "environment_wide"
    GLOBAL = "global"
    UNKNOWN = "unknown"


class PolicyGateOutcome(StrEnum):
    AUTO_ALLOWED = "auto_allowed"
    REQUIRES_APPROVAL = "requires_approval"
    FORBIDDEN = "forbidden"


class TypedActionType(StrEnum):
    NO_OP = "no_op"
    RESTART_SERVICE = "restart_service"
    CONFIGURATION_CHANGE = "configuration_change"


class VerificationStatus(StrEnum):
    RECOVERED = "recovered"
    NOT_RECOVERED = "not_recovered"
    INCONCLUSIVE = "inconclusive"
    VERIFICATION_FAILED = "verification_failed"


class VerificationEvidenceType(StrEnum):
    SERVICE_HEALTH = "service_health"
    LOGS = "logs"
    METRICS = "metrics"
    DEPLOYMENTS = "deployments"


class RecoveryProposalType(StrEnum):
    ROLLBACK = "rollback"
    ESCALATION = "escalation"
    NONE = "none"


class RecoveryPlanStatus(StrEnum):
    ROLLBACK_PROPOSED = "rollback_proposed"
    ESCALATION_PROPOSED = "escalation_proposed"
    NO_SAFE_ACTION = "no_safe_action"


class RollbackType(StrEnum):
    RESTORE_CONFIGURATION = "restore_configuration"
    RESTORE_FEATURE_FLAG = "restore_feature_flag"
    RESTORE_TRAFFIC = "restore_traffic"
    RESTORE_SCALE = "restore_scale"


class EscalationType(StrEnum):
    HUMAN_SRE_REVIEW = "human_sre_review"
    INCIDENT_COMMANDER_REVIEW = "incident_commander_review"


class RecoveryPolicyOutcome(StrEnum):
    FORBIDDEN = "forbidden"
    REQUIRES_APPROVAL = "requires_approval"
    ELIGIBLE_FOR_FUTURE_EXECUTION = "eligible_for_future_execution"


class Incident(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    external_id: str | None = None
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    service: str = Field(min_length=1, max_length=200)
    environment: str = Field(min_length=1, max_length=100)
    severity: Severity
    status: IncidentStatus = IncidentStatus.DETECTED
    source: str = Field(min_length=1, max_length=200)
    labels: dict[str, str] = Field(default_factory=dict)
    detected_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class IncidentEvent(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    event_type: EventType
    actor: str
    payload: dict[str, Any] = Field(default_factory=dict)
    occurred_at: datetime = Field(default_factory=utc_now)


class Evidence(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    kind: EvidenceKind
    source: str
    producer: str
    summary: str
    query: dict[str, Any]
    is_raw: bool
    raw_observation: dict[str, Any]
    content_reference: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    collected_at: datetime = Field(default_factory=utc_now)


class Hypothesis(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    statement: str
    confidence: float = Field(ge=0, le=1)
    supporting_evidence_ids: list[UUID] = Field(min_length=1)
    contradicting_evidence_ids: list[UUID] = Field(default_factory=list)


class InvestigationResult(BaseModel):
    incident_id: UUID
    status: InvestigationStatus
    summary: str
    evidence: list[Evidence] = Field(default_factory=list)
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    missing_evidence: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    started_at: datetime
    completed_at: datetime = Field(default_factory=utc_now)


class CodeReference(BaseModel):
    chunk_id: str
    repository_id: str
    revision: str
    path: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    source_uri: str


class ActionCharacteristics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_type: ResolutionActionType = ResolutionActionType.UNKNOWN
    target_service: str | None = None
    environment: str | None = None
    destructive: bool | None = None
    reversible: bool | None = None
    blast_radius: BlastRadius = BlastRadius.UNKNOWN
    prerequisites: list[str] = Field(default_factory=list)
    rollback_considerations: list[str] = Field(default_factory=list)


class DiagnosticClaim(BaseModel):
    statement: str = Field(min_length=1)
    evidence_ids: list[UUID] = Field(default_factory=list)
    code_references: list[CodeReference] = Field(default_factory=list)


class AlternativeDiagnosis(BaseModel):
    hypothesis: str = Field(min_length=1)
    supporting_evidence_ids: list[UUID] = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    why_less_likely: str = Field(min_length=1)


class Diagnosis(BaseModel):
    incident_id: UUID
    diagnosis_status: DiagnosisStatus
    root_cause: str | None = None
    confidence: float = Field(ge=0, le=1)
    supporting_evidence_ids: list[UUID] = Field(default_factory=list)
    relevant_code_references: list[CodeReference] = Field(default_factory=list)
    observed_facts: list[DiagnosticClaim] = Field(default_factory=list)
    alternatives: list[AlternativeDiagnosis] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    reasoning_summary: str
    errors: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class Resolution(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    resolution_status: ResolutionStatus
    proposed_action: str | None = None
    rationale: str
    confidence: float = Field(ge=0, le=1)
    supporting_evidence_ids: list[UUID] = Field(default_factory=list)
    supporting_code_references: list[CodeReference] = Field(default_factory=list)
    expected_outcome: str | None = None
    risk_level: RiskLevel | None = None
    action_characteristics: ActionCharacteristics = Field(
        default_factory=ActionCharacteristics
    )
    prerequisites: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    rollback_considerations: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class PolicyGateDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    version: int = Field(default=1, ge=1)
    incident_id: UUID
    proposed_action: str | None = None
    risk_level: RiskLevel | None = None
    action_characteristics: ActionCharacteristics
    outcome: PolicyGateOutcome
    rationale: list[str] = Field(min_length=1)
    matched_rule: str
    requires_human_approval: bool
    forbidden: bool
    evaluated_at: datetime = Field(default_factory=utc_now)


class ProposalApproval(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    approval_id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    policy_decision_id: UUID
    policy_decision_version: int = Field(ge=1)
    proposal_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    fingerprint_algorithm: str = "sha256:v1"
    proposed_action: str
    risk_level: RiskLevel
    approval_status: ApprovalStatus = ApprovalStatus.PENDING
    requested_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime
    decided_at: datetime | None = None
    approver_identity: str | None = None
    decision_reason: str | None = None
    identity_assurance: str = "prototype_unverified"


class RemediationAction(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    kind: ActionKind
    target: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    rationale: str
    expected_effect: str
    rollback_plan: str | None = None
    proposed_by: str
    created_at: datetime = Field(default_factory=utc_now)


class RiskAssessment(BaseModel):
    action_id: UUID
    level: RiskLevel
    score: int = Field(ge=0, le=100)
    reasons: list[str]
    assessed_by: str = "deterministic-policy-engine"
    assessed_at: datetime = Field(default_factory=utc_now)


class PolicyDecision(BaseModel):
    action_id: UUID
    outcome: PolicyOutcome
    policy_id: str
    reasons: list[str]
    risk: RiskAssessment
    decided_at: datetime = Field(default_factory=utc_now)


class ApprovalRequest(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    action: RemediationAction
    policy_decision: PolicyDecision
    status: ApprovalStatus = ApprovalStatus.PENDING
    requested_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime | None = None
    decided_at: datetime | None = None
    decided_by: str | None = None
    decision_reason: str | None = None


class TypedAction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    action_type: TypedActionType
    service: str = Field(min_length=1, max_length=200)
    environment: str = Field(min_length=1, max_length=100)
    target: str = Field(min_length=1, max_length=300)
    reason: str = Field(min_length=1, max_length=2000)
    expected_outcome: str = Field(min_length=1, max_length=2000)


class ExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    incident_id: UUID
    resolution_id: UUID
    policy_decision_id: UUID
    approval_id: UUID | None = None
    action: TypedAction
    idempotency_key: str = Field(
        min_length=8,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$",
    )


class ExecutionContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    execution_id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    resolution_id: UUID
    policy_decision_id: UUID
    approval_id: UUID | None = None
    policy_outcome: PolicyGateOutcome
    approval_status: ApprovalStatus | None = None
    executor_type: str
    simulation: bool
    idempotency_key: str


class ExecutionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    execution_id: UUID
    incident_id: UUID
    resolution_id: UUID
    policy_decision_id: UUID
    approval_id: UUID | None = None
    action_type: TypedActionType
    target_service: str
    target: str
    environment: str
    policy_outcome: PolicyGateOutcome
    approval_status: ApprovalStatus | None = None
    execution_status: ExecutionStatus
    started_at: datetime
    completed_at: datetime
    executor_type: str
    simulation: bool
    idempotency_key: str
    safe_result_summary: str
    error_code: str | None = None
    error_summary: str | None = None


class ActionExecutionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    request: ExecutionRequest
    context: ExecutionContext
    result: ExecutionResult
    recorded_at: datetime = Field(default_factory=utc_now)


class RecoveryCriteria(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    service: str = Field(min_length=1, max_length=200)
    environment: str = Field(min_length=1, max_length=100)
    expected_health_state: str | None = Field(default=None, max_length=100)
    minimum_availability: float | None = Field(default=None, ge=0, le=1)
    maximum_error_rate: float | None = Field(default=None, ge=0, le=1)
    maximum_latency_ms: float | None = Field(default=None, ge=0)
    expected_outcome: str | None = Field(default=None, max_length=2000)
    required_evidence_types: list[VerificationEvidenceType] = Field(
        default_factory=lambda: [
            VerificationEvidenceType.SERVICE_HEALTH,
            VerificationEvidenceType.METRICS,
        ]
    )


class VerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    incident_id: UUID
    execution_id: UUID
    resolution_id: UUID
    criteria: RecoveryCriteria


class VerificationEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID = Field(default_factory=uuid4)
    evidence_type: VerificationEvidenceType
    tool_name: str
    source: str
    collected_at: datetime
    query: dict[str, Any]
    result_status: str
    observed_values: dict[str, Any] = Field(default_factory=dict)
    raw_reference: str | None = None


class VerificationAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    criterion: str
    satisfied: bool | None
    observed_value: str | float | bool | None = None
    reason: str
    evidence_ids: list[UUID] = Field(default_factory=list)


class VerificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    verification_id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    execution_id: UUID
    resolution_id: UUID
    status: VerificationStatus
    summary: str
    confidence: float = Field(ge=0, le=1)
    evidence: list[VerificationEvidence] = Field(default_factory=list)
    criteria: RecoveryCriteria
    assessments: list[VerificationAssessment] = Field(default_factory=list)
    observed_values: dict[str, Any] = Field(default_factory=dict)
    missing_evidence: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    started_at: datetime
    completed_at: datetime = Field(default_factory=utc_now)
    verifier_type: str = "deterministic-read-only"


class RollbackProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    proposal_id: UUID = Field(default_factory=uuid4)
    rollback_type: RollbackType
    target_services: list[str] = Field(min_length=1)
    environment: str = Field(min_length=1, max_length=100)
    risk_level: RiskLevel
    blast_radius: BlastRadius
    reversible: bool
    destructive: bool
    bounded: bool
    rationale: str = Field(min_length=1, max_length=3000)
    supporting_evidence_ids: list[UUID] = Field(min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    rollback_considerations: list[str] = Field(min_length=1)
    created_at: datetime = Field(default_factory=utc_now)


class EscalationProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    proposal_id: UUID = Field(default_factory=uuid4)
    escalation_type: EscalationType
    target_team: str = Field(min_length=1, max_length=200)
    environment: str = Field(min_length=1, max_length=100)
    risk_level: RiskLevel
    rationale: str = Field(min_length=1, max_length=3000)
    supporting_evidence_ids: list[UUID] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(min_length=1)
    rollback_considerations: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class RecoveryEscalationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    decision_id: UUID = Field(default_factory=uuid4)
    plan_id: UUID
    incident_id: UUID
    execution_id: UUID
    resolution_id: UUID
    verification_id: UUID
    source_policy_decision_id: UUID
    proposal_type: RecoveryProposalType
    outcome: RecoveryPolicyOutcome
    rationale: list[str] = Field(min_length=1)
    matched_rule: str
    requires_human_approval: bool
    eligible_for_future_execution: bool
    forbidden: bool
    decided_at: datetime = Field(default_factory=utc_now)


class RecoveryActionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    plan_id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    execution_id: UUID
    resolution_id: UUID
    verification_id: UUID
    source_policy_decision_id: UUID
    verification_status: VerificationStatus
    status: RecoveryPlanStatus
    proposal_type: RecoveryProposalType
    rollback_proposal: RollbackProposal | None = None
    escalation_proposal: EscalationProposal | None = None
    no_safe_action_reason: str | None = None
    decision: RecoveryEscalationDecision
    created_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_proposal_shape(self) -> RecoveryActionPlan:
        populated = sum(
            item is not None
            for item in (
                self.rollback_proposal,
                self.escalation_proposal,
                self.no_safe_action_reason,
            )
        )
        if populated != 1:
            raise ValueError("A recovery plan must contain exactly one proposal result.")
        if self.decision.plan_id != self.plan_id:
            raise ValueError("Recovery decision must reference its containing plan.")
        return self


class RecoveryPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    incident_id: UUID
    execution_id: UUID
    resolution_id: UUID
    verification_id: UUID
