export type Severity = "info" | "low" | "medium" | "high" | "critical";
export type IncidentStatus =
  | "detected"
  | "investigating"
  | "diagnosed"
  | "awaiting_approval"
  | "remediating"
  | "verifying"
  | "resolved"
  | "rolled_back"
  | "escalated";

export type InvestigationStatus =
  | "completed"
  | "partial"
  | "insufficient_evidence"
  | "failed";

export interface Incident {
  id: string;
  external_id: string | null;
  title: string;
  description: string | null;
  service: string;
  environment: string;
  severity: Severity;
  status: IncidentStatus;
  source: string;
  labels: Record<string, string>;
  detected_at: string;
  updated_at: string;
}

export interface IncidentListResponse {
  items: Incident[];
  total: number;
}

export interface DashboardOverview {
  active_incidents: number;
  pending_approvals: number;
  incidents_by_status: Record<IncidentStatus, number>;
  last_updated_at: string;
}

export interface Evidence {
  id: string;
  incident_id: string;
  kind: string;
  source: string;
  producer: string;
  summary: string;
  query: Record<string, unknown>;
  is_raw: boolean;
  raw_observation: Record<string, unknown>;
  content_reference: string | null;
  attributes: Record<string, unknown>;
  collected_at: string;
}

export interface Hypothesis {
  id: string;
  statement: string;
  confidence: number;
  supporting_evidence_ids: string[];
  contradicting_evidence_ids: string[];
}

export interface InvestigationResult {
  incident_id: string;
  status: InvestigationStatus;
  summary: string;
  evidence: Evidence[];
  hypotheses: Hypothesis[];
  confidence: number;
  missing_evidence: string[];
  errors: string[];
  started_at: string;
  completed_at: string;
}

export type CodeIntelligenceStatus =
  | "completed"
  | "no_relevant_context"
  | "repository_not_indexed"
  | "failed";

export interface RetrievedCodeChunk {
  chunk_id: string;
  repository_id: string;
  revision: string;
  path: string;
  language: string;
  content: string;
  source_uri: string;
  line_start: number;
  line_end: number;
  ingested_at: string;
  metadata: Record<string, unknown>;
  relevance: number;
  reasons: string[];
}

export interface CodeIntelligenceResult {
  status: CodeIntelligenceStatus;
  repository_id: string | null;
  revision: string | null;
  queries: string[];
  chunks: RetrievedCodeChunk[];
  summary: string;
  errors: string[];
  retrieved_at: string;
}

export type DiagnosisStatus = "diagnosed" | "insufficient_evidence" | "failed";

export interface DiagnosisCodeReference {
  chunk_id: string;
  repository_id: string;
  revision: string;
  path: string;
  line_start: number;
  line_end: number;
  source_uri: string;
}

export interface DiagnosticClaim {
  statement: string;
  evidence_ids: string[];
  code_references: DiagnosisCodeReference[];
}

export interface AlternativeDiagnosis {
  hypothesis: string;
  supporting_evidence_ids: string[];
  confidence: number;
  why_less_likely: string;
}

export interface DiagnosisResult {
  incident_id: string;
  diagnosis_status: DiagnosisStatus;
  root_cause: string | null;
  confidence: number;
  supporting_evidence_ids: string[];
  relevant_code_references: DiagnosisCodeReference[];
  observed_facts: DiagnosticClaim[];
  alternatives: AlternativeDiagnosis[];
  missing_evidence: string[];
  reasoning_summary: string;
  errors: string[];
  created_at: string;
}

export type ResolutionStatus = "proposed" | "insufficient_evidence" | "failed";

export interface ResolutionResult {
  id: string;
  incident_id: string;
  resolution_status: ResolutionStatus;
  proposed_action: string | null;
  rationale: string;
  confidence: number;
  supporting_evidence_ids: string[];
  supporting_code_references: DiagnosisCodeReference[];
  expected_outcome: string | null;
  risk_level: "low" | "medium" | "high" | "critical" | null;
  action_characteristics: ActionCharacteristics;
  prerequisites: string[];
  assumptions: string[];
  missing_information: string[];
  rollback_considerations: string[];
  errors: string[];
  created_at: string;
}

export type PolicyGateOutcome = "auto_allowed" | "requires_approval" | "forbidden";

export interface ActionCharacteristics {
  action_type: "no_op" | "configuration_change" | "feature_flag_change" | "service_restart" | "deployment_rollback" | "traffic_shift" | "scale_change" | "data_change" | "access_change" | "unknown";
  target_service: string | null;
  environment: string | null;
  destructive: boolean | null;
  reversible: boolean | null;
  blast_radius: "single_instance" | "single_service" | "multi_service" | "environment_wide" | "global" | "unknown";
  prerequisites: string[];
  rollback_considerations: string[];
}

export interface PolicyGateDecision {
  id: string;
  version: number;
  incident_id: string;
  proposed_action: string | null;
  risk_level: "low" | "medium" | "high" | "critical" | null;
  action_characteristics: ActionCharacteristics;
  outcome: PolicyGateOutcome;
  rationale: string[];
  matched_rule: string;
  requires_human_approval: boolean;
  forbidden: boolean;
  evaluated_at: string;
}

export type ApprovalStatus = "not_required" | "pending" | "approved" | "rejected" | "expired" | "invalidated";

export interface ProposalApproval {
  approval_id: string;
  incident_id: string;
  policy_decision_id: string;
  policy_decision_version: number;
  proposal_fingerprint: string;
  fingerprint_algorithm: string;
  proposed_action: string;
  risk_level: "low" | "medium" | "high" | "critical";
  approval_status: ApprovalStatus;
  requested_at: string;
  expires_at: string;
  decided_at: string | null;
  approver_identity: string | null;
  decision_reason: string | null;
  identity_assurance: "prototype_unverified";
}

export type TypedActionType = "no_op" | "restart_service" | "configuration_change";
export type ExecutionStatus = "not_started" | "validating" | "running" | "succeeded" | "failed" | "rejected" | "skipped" | "idempotent_replay";

export interface TypedAction {
  action_type: TypedActionType;
  service: string;
  environment: string;
  target: string;
  reason: string;
  expected_outcome: string;
}

export interface ExecutionResult {
  execution_id: string;
  incident_id: string;
  resolution_id: string;
  policy_decision_id: string;
  approval_id: string | null;
  action_type: TypedActionType;
  target_service: string;
  target: string;
  environment: string;
  policy_outcome: PolicyGateOutcome;
  approval_status: ApprovalStatus | null;
  execution_status: ExecutionStatus;
  started_at: string;
  completed_at: string;
  executor_type: string;
  simulation: boolean;
  idempotency_key: string;
  safe_result_summary: string;
  error_code: string | null;
  error_summary: string | null;
}

export type VerificationStatus = "recovered" | "not_recovered" | "inconclusive" | "verification_failed";
export type VerificationEvidenceType = "service_health" | "logs" | "metrics" | "deployments";

export interface RecoveryCriteria {
  service: string;
  environment: string;
  expected_health_state: string | null;
  minimum_availability: number | null;
  maximum_error_rate: number | null;
  maximum_latency_ms: number | null;
  expected_outcome: string | null;
  required_evidence_types: VerificationEvidenceType[];
}

export interface VerificationEvidence {
  id: string;
  evidence_type: VerificationEvidenceType;
  tool_name: string;
  source: string;
  collected_at: string;
  query: Record<string, unknown>;
  result_status: string;
  observed_values: Record<string, unknown>;
  raw_reference: string | null;
}

export interface VerificationAssessment {
  criterion: string;
  satisfied: boolean | null;
  observed_value: string | number | boolean | null;
  reason: string;
  evidence_ids: string[];
}

export interface VerificationResult {
  verification_id: string;
  incident_id: string;
  execution_id: string;
  resolution_id: string;
  status: VerificationStatus;
  summary: string;
  confidence: number;
  evidence: VerificationEvidence[];
  criteria: RecoveryCriteria;
  assessments: VerificationAssessment[];
  observed_values: Record<string, unknown>;
  missing_evidence: string[];
  errors: string[];
  started_at: string;
  completed_at: string;
  verifier_type: string;
}

export type RecoveryProposalType = "rollback" | "escalation" | "none";
export type RecoveryPlanStatus = "rollback_proposed" | "escalation_proposed" | "no_safe_action";
export type RecoveryPolicyOutcome = "forbidden" | "requires_approval" | "eligible_for_future_execution";
export type RollbackType = "restore_configuration" | "restore_feature_flag" | "restore_traffic" | "restore_scale";
export type EscalationType = "human_sre_review" | "incident_commander_review";

export interface RollbackProposal {
  proposal_id: string;
  rollback_type: RollbackType;
  target_services: string[];
  environment: string;
  risk_level: "low" | "medium" | "high" | "critical";
  blast_radius: ActionCharacteristics["blast_radius"];
  reversible: boolean;
  destructive: boolean;
  bounded: boolean;
  rationale: string;
  supporting_evidence_ids: string[];
  assumptions: string[];
  missing_information: string[];
  rollback_considerations: string[];
  created_at: string;
}

export interface EscalationProposal {
  proposal_id: string;
  escalation_type: EscalationType;
  target_team: string;
  environment: string;
  risk_level: "low" | "medium" | "high" | "critical";
  rationale: string;
  supporting_evidence_ids: string[];
  assumptions: string[];
  missing_information: string[];
  rollback_considerations: string[];
  created_at: string;
}

export interface RecoveryEscalationDecision {
  decision_id: string;
  plan_id: string;
  incident_id: string;
  execution_id: string;
  resolution_id: string;
  verification_id: string;
  source_policy_decision_id: string;
  proposal_type: RecoveryProposalType;
  outcome: RecoveryPolicyOutcome;
  rationale: string[];
  matched_rule: string;
  requires_human_approval: boolean;
  eligible_for_future_execution: boolean;
  forbidden: boolean;
  decided_at: string;
}

export interface RecoveryActionPlan {
  plan_id: string;
  incident_id: string;
  execution_id: string;
  resolution_id: string;
  verification_id: string;
  source_policy_decision_id: string;
  verification_status: VerificationStatus;
  status: RecoveryPlanStatus;
  proposal_type: RecoveryProposalType;
  rollback_proposal: RollbackProposal | null;
  escalation_proposal: EscalationProposal | null;
  no_safe_action_reason: string | null;
  decision: RecoveryEscalationDecision;
  created_at: string;
}

export interface IncidentEvent {
  id: string;
  incident_id: string;
  event_type: string;
  actor: string;
  payload: Record<string, unknown>;
  occurred_at: string;
}
