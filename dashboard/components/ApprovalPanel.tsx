"use client";

import { useState } from "react";

import { decideApproval, requestApproval } from "@/lib/api";
import type { PolicyGateDecision, ProposalApproval } from "@/types/api";

import { EmptyState } from "./EmptyState";

const statusLabels = {
  not_required: "Not required",
  pending: "Pending",
  approved: "Approved",
  rejected: "Rejected",
  expired: "Expired",
  invalidated: "Invalidated",
} as const;

export function ApprovalPanel({
  incidentId,
  policy,
  initialApproval,
}: {
  incidentId: string;
  policy: PolicyGateDecision | null;
  initialApproval: ProposalApproval | null;
}) {
  const [approval, setApproval] = useState(initialApproval);
  const [identity, setIdentity] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function createRequest() {
    if (!policy) return;
    setBusy(true);
    setError(null);
    try {
      setApproval(await requestApproval(incidentId, policy.id));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Approval request failed.");
    } finally {
      setBusy(false);
    }
  }

  async function submitDecision(decision: "approve" | "reject") {
    if (!approval) return;
    if (!identity.trim() || !reason.trim()) {
      setError("Prototype approver identity and a decision reason are required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      setApproval(await decideApproval(approval.approval_id, decision, identity, reason));
      setReason("");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Approval decision failed.");
    } finally {
      setBusy(false);
    }
  }

  if (!policy) {
    return (
      <section className="panel approval-panel">
        <div className="panel-heading"><h2>Human Approval</h2><span className="pill">Not evaluated</span></div>
        <EmptyState title="Approval state unavailable." detail="Policy must evaluate the exact Resolution before approval can be considered." />
      </section>
    );
  }

  if (policy.outcome === "auto_allowed") {
    return (
      <section className="panel approval-panel approval-not_required">
        <div className="panel-heading"><div><span className="eyebrow">Conditional human gate</span><h2>Human Approval</h2></div><span className="pill approval-status-not_required">Not required</span></div>
        <div className="approval-message"><strong>Policy allowed this proposal without human approval.</strong><p>No approval record is created. Execution is not implemented and nothing has been executed.</p></div>
      </section>
    );
  }

  if (policy.outcome === "forbidden") {
    return (
      <section className="panel approval-panel approval-invalidated">
        <div className="panel-heading"><div><span className="eyebrow">Policy authority</span><h2>Human Approval</h2></div><span className="pill approval-status-invalidated">Forbidden</span></div>
        <div className="approval-message"><strong>Human approval cannot override this policy decision.</strong><p>The workflow stops before Approval and Execution.</p></div>
      </section>
    );
  }

  if (!approval) {
    return (
      <section className="panel approval-panel">
        <div className="panel-heading"><div><span className="eyebrow">Conditional human gate</span><h2>Human Approval</h2></div><span className="pill approval-status-pending">Required</span></div>
        <div className="approval-message"><strong>Policy requires a human decision for this exact proposal.</strong><p>Creating the request fingerprints the full structured proposal and starts its expiration window.</p><button className="approval-button" disabled={busy} onClick={createRequest}>{busy ? "Creating…" : "Create approval request"}</button>{error ? <p className="approval-error">{error}</p> : null}</div>
      </section>
    );
  }

  const status = approval.approval_status;
  return (
    <section className={`panel approval-panel approval-${status}`}>
      <div className="panel-heading">
        <div><span className="eyebrow">Conditional human gate</span><h2>Human Approval</h2></div>
        <span className={`pill approval-status-${status}`}>{statusLabels[status]}</span>
      </div>
      <div className="approval-summary">
        <div><span>Approval ID</span><strong>{approval.approval_id}</strong></div>
        <div><span>Policy decision</span><strong>{approval.policy_decision_id}</strong></div>
        <div><span>Risk</span><strong>{approval.risk_level}</strong></div>
        <div><span>Expires</span><strong>{new Date(approval.expires_at).toLocaleString()}</strong></div>
      </div>
      <div className="approval-message">
        <strong>{status === "approved" ? "Human approved this exact proposal." : status === "rejected" ? "Human rejected this proposal." : status === "expired" ? "The authorization window expired." : status === "invalidated" ? "The proposal or policy decision changed." : "A human decision is required."}</strong>
        <p>{approval.decision_reason ?? approval.proposed_action}</p>
        {approval.approver_identity ? <p>Prototype approver: <strong>{approval.approver_identity}</strong></p> : null}
      </div>
      {status === "pending" ? (
        <div className="approval-controls">
          <label>Prototype approver identity<input value={identity} onChange={(event) => setIdentity(event.target.value)} placeholder="Unverified display identity" /></label>
          <label>Decision reason<textarea value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Explain the approval or rejection" /></label>
          <p className="approval-identity-warning">Authentication and RBAC are not implemented. This identity is user-entered and unverified.</p>
          <div><button className="approval-button" disabled={busy} onClick={() => submitDecision("approve")}>Approve exact proposal</button><button className="approval-button approval-reject" disabled={busy} onClick={() => submitDecision("reject")}>Reject</button></div>
          {error ? <p className="approval-error">{error}</p> : null}
        </div>
      ) : null}
      <p className="approval-execution-warning"><strong>APPROVED ≠ EXECUTED.</strong> Task 007 records authorization state only. No infrastructure action has occurred.</p>
    </section>
  );
}
