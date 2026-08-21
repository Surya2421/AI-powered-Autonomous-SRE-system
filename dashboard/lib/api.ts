import type {
  CodeIntelligenceResult,
  DashboardOverview,
  DiagnosisResult,
  ExecutionResult,
  Incident,
  IncidentListResponse,
  InvestigationResult,
  PolicyGateDecision,
  ProposalApproval,
  RecoveryActionPlan,
  ResolutionResult,
  TypedAction,
  VerificationResult,
} from "@/types/api";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

async function request<T>(path: string): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`Backend request failed with status ${response.status}`);
  }
  return response.json() as Promise<T>;
}

async function mutation<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(payload?.detail ?? `Backend mutation failed with status ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export function getIncidents(): Promise<IncidentListResponse> {
  return request<IncidentListResponse>("/incidents");
}

export function getIncident(id: string): Promise<Incident> {
  return request<Incident>(`/incidents/${id}`);
}

export async function getInvestigation(id: string): Promise<InvestigationResult | null> {
  const response = await fetch(`${API_URL}/incidents/${id}/investigation`, {
    cache: "no-store",
  });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error(`Investigation request failed with status ${response.status}`);
  }
  return response.json() as Promise<InvestigationResult>;
}

export async function getCodeIntelligence(
  id: string,
): Promise<CodeIntelligenceResult | null> {
  const response = await fetch(`${API_URL}/incidents/${id}/code-intelligence`, {
    cache: "no-store",
  });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error(`Code Intelligence request failed with status ${response.status}`);
  }
  return response.json() as Promise<CodeIntelligenceResult>;
}

export async function getDiagnosis(id: string): Promise<DiagnosisResult | null> {
  const response = await fetch(`${API_URL}/incidents/${id}/diagnosis`, {
    cache: "no-store",
  });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error(`Diagnosis request failed with status ${response.status}`);
  }
  return response.json() as Promise<DiagnosisResult>;
}

export async function getResolution(id: string): Promise<ResolutionResult | null> {
  const response = await fetch(`${API_URL}/incidents/${id}/resolution`, {
    cache: "no-store",
  });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error(`Resolution request failed with status ${response.status}`);
  }
  return response.json() as Promise<ResolutionResult>;
}

export async function getPolicyDecision(id: string): Promise<PolicyGateDecision | null> {
  const response = await fetch(`${API_URL}/incidents/${id}/policy`, {
    cache: "no-store",
  });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error(`Policy request failed with status ${response.status}`);
  }
  return response.json() as Promise<PolicyGateDecision>;
}

export async function getApproval(id: string): Promise<ProposalApproval | null> {
  const response = await fetch(`${API_URL}/incidents/${id}/approval`, {
    cache: "no-store",
  });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error(`Approval request failed with status ${response.status}`);
  }
  return response.json() as Promise<ProposalApproval>;
}

export function getApprovals(): Promise<ProposalApproval[]> {
  return request<ProposalApproval[]>("/approvals");
}

export function requestApproval(
  incidentId: string,
  policyDecisionId: string,
): Promise<ProposalApproval> {
  return mutation<ProposalApproval>("/approvals", {
    incident_id: incidentId,
    policy_decision_id: policyDecisionId,
  });
}

export function decideApproval(
  approvalId: string,
  decision: "approve" | "reject",
  approverIdentity: string,
  reason: string,
): Promise<ProposalApproval> {
  return mutation<ProposalApproval>(`/approvals/${approvalId}/decision`, {
    decision,
    approver_identity: approverIdentity,
    reason,
  });
}

export async function getExecution(id: string): Promise<ExecutionResult | null> {
  const response = await fetch(`${API_URL}/incidents/${id}/execution`, {
    cache: "no-store",
  });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error(`Execution request failed with status ${response.status}`);
  }
  return response.json() as Promise<ExecutionResult>;
}

export function runExecution(input: {
  incidentId: string;
  resolutionId: string;
  policyDecisionId: string;
  approvalId: string | null;
  action: TypedAction;
  idempotencyKey: string;
}): Promise<ExecutionResult> {
  return mutation<ExecutionResult>("/execution/run", {
    incident_id: input.incidentId,
    resolution_id: input.resolutionId,
    policy_decision_id: input.policyDecisionId,
    approval_id: input.approvalId,
    action: input.action,
    idempotency_key: input.idempotencyKey,
  });
}

export async function getVerification(id: string): Promise<VerificationResult | null> {
  const response = await fetch(`${API_URL}/incidents/${id}/verification`, {
    cache: "no-store",
  });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error(`Verification request failed with status ${response.status}`);
  }
  return response.json() as Promise<VerificationResult>;
}

export async function getRecoveryPlan(id: string): Promise<RecoveryActionPlan | null> {
  const response = await fetch(`${API_URL}/incidents/${id}/recovery`, {
    cache: "no-store",
  });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error(`Recovery plan request failed with status ${response.status}`);
  }
  return response.json() as Promise<RecoveryActionPlan>;
}

export function getOverview(): Promise<DashboardOverview> {
  return request<DashboardOverview>("/dashboard/overview");
}
