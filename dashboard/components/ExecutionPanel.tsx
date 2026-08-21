"use client";

import { useState } from "react";

import { runExecution } from "@/lib/api";
import type {
  ExecutionResult,
  Incident,
  PolicyGateDecision,
  ProposalApproval,
  ResolutionResult,
  TypedAction,
  TypedActionType,
} from "@/types/api";

import { EmptyState } from "./EmptyState";

const statusLabels: Record<string, string> = {
  not_started: "Not executed",
  validating: "Validating",
  running: "Running",
  succeeded: "Succeeded",
  failed: "Failed",
  rejected: "Rejected",
  skipped: "Skipped",
  idempotent_replay: "Idempotent replay",
};

function deriveAction(
  incident: Incident,
  resolution: ResolutionResult,
): TypedAction | null {
  const sourceType = resolution.action_characteristics.action_type;
  let actionType: TypedActionType;
  if (sourceType === "service_restart") actionType = "restart_service";
  else if (sourceType === "no_op") actionType = "no_op";
  else return null;
  if (
    !resolution.proposed_action ||
    !resolution.expected_outcome ||
    !resolution.action_characteristics.target_service
  ) return null;
  return {
    action_type: actionType,
    service: incident.service,
    environment: incident.environment,
    target: resolution.action_characteristics.target_service,
    reason: resolution.proposed_action,
    expected_outcome: resolution.expected_outcome,
  };
}

export function ExecutionPanel({
  incident,
  resolution,
  policy,
  approval,
  initialExecution,
}: {
  incident: Incident;
  resolution: ResolutionResult | null;
  policy: PolicyGateDecision | null;
  approval: ProposalApproval | null;
  initialExecution: ExecutionResult | null;
}) {
  const [execution, setExecution] = useState(initialExecution);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const action = resolution ? deriveAction(incident, resolution) : null;
  const waitingForApproval = policy?.outcome === "requires_approval" && approval?.approval_status !== "approved";
  const forbidden = policy?.outcome === "forbidden";
  const ready = Boolean(resolution && policy && action && !waitingForApproval && !forbidden);

  async function simulate() {
    if (!resolution || !policy || !action) return;
    setBusy(true);
    setError(null);
    try {
      const result = await runExecution({
        incidentId: incident.id,
        resolutionId: resolution.id,
        policyDecisionId: policy.id,
        approvalId: policy.outcome === "requires_approval" ? approval?.approval_id ?? null : null,
        action,
        idempotencyKey: `dry-run:${incident.id}:${resolution.id}:${policy.id}`,
      });
      setExecution(result);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Execution validation failed.");
    } finally {
      setBusy(false);
    }
  }

  const displayedStatus = execution
    ? statusLabels[execution.execution_status] ?? execution.execution_status
    : waitingForApproval
      ? "Waiting for approval"
      : error
        ? "Validation failed"
        : "Not executed";

  return (
    <section className="panel execution-panel">
      <div className="panel-heading">
        <div><span className="eyebrow">Guarded typed boundary</span><h2>Execution</h2></div>
        <div className="execution-badges"><span className="pill execution-simulation">Simulation / Dry Run</span><span className={`pill execution-status-${execution?.execution_status ?? "not_started"}`}>{displayedStatus}</span></div>
      </div>
      {!resolution || !policy ? (
        <EmptyState title="Execution prerequisites unavailable." detail="A stored Resolution and current Policy decision are required." />
      ) : (
        <>
          <div className="execution-grid">
            <div><span>Action</span><strong>{action?.action_type.replaceAll("_", " ") ?? "Not allowlisted"}</strong></div>
            <div><span>Target</span><strong>{action?.target ?? resolution.action_characteristics.target_service ?? "Unavailable"}</strong></div>
            <div><span>Environment</span><strong>{incident.environment}</strong></div>
            <div><span>Policy</span><strong>{policy.outcome.replaceAll("_", " ")}</strong></div>
            <div><span>Approval</span><strong>{policy.outcome === "auto_allowed" ? "not required" : approval?.approval_status.replaceAll("_", " ") ?? "missing"}</strong></div>
            <div><span>Executor</span><strong>{execution?.executor_type ?? "prototype-dry-run"}</strong></div>
          </div>
          {execution ? (
            <div className="execution-result">
              <strong>{execution.safe_result_summary}</strong>
              <p>Execution ID: {execution.execution_id}</p>
              <p>Completed: {new Date(execution.completed_at).toLocaleString()}</p>
              {execution.error_summary ? <p className="approval-error">{execution.error_code}: {execution.error_summary}</p> : null}
            </div>
          ) : null}
          <div className="execution-controls">
            {forbidden ? <p>Policy forbids this proposal. Execution cannot be requested.</p> : null}
            {waitingForApproval ? <p>A current Approved approval is required before simulation.</p> : null}
            {!action ? <p>The Resolution action type is not in the Task 008 allowlist. Only NO_OP and RESTART_SERVICE are supported.</p> : null}
            <button className="approval-button" disabled={!ready || busy} onClick={simulate}>{busy ? "Validating…" : execution ? "Replay same dry run" : "Run guarded dry simulation"}</button>
            {error ? <p className="approval-error">{error}</p> : null}
          </div>
        </>
      )}
      <p className="execution-warning"><strong>Execution status does not imply that an external infrastructure change occurred unless a real execution adapter is configured.</strong> This Task 008 executor only simulates the typed action. It cannot restart a service or run a command.</p>
    </section>
  );
}
