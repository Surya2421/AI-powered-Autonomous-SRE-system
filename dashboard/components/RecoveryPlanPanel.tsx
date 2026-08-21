import { EmptyState } from "@/components/EmptyState";
import type { RecoveryActionPlan, VerificationResult } from "@/types/api";

const outcomeLabels = {
  forbidden: "Forbidden",
  requires_approval: "Requires approval",
  eligible_for_future_execution: "Eligible for future execution",
} as const;

export function RecoveryPlanPanel({
  verification,
  plan,
}: {
  verification: VerificationResult | null;
  plan: RecoveryActionPlan | null;
}) {
  if (!plan) {
    const notApplicable = verification?.status === "recovered" || verification?.status === "verification_failed";
    return (
      <section className="panel recovery-panel">
        <div className="panel-heading"><div><span className="eyebrow">Proposal-only safety gate</span><h2>Recovery / Escalation</h2></div><span className="pill recovery-outcome-forbidden">{notApplicable ? "Not applicable" : "No recovery plan"}</span></div>
        <EmptyState title={notApplicable ? "Recovery planning is not applicable." : "No recovery plan recorded."} detail={verification?.status === "recovered" ? "Verification reports the configured recovery criteria are satisfied." : verification?.status === "verification_failed" ? "Verification failure cannot be converted silently into rollback planning." : "Only stored Not Recovered or Inconclusive verification results may enter the deterministic planning gate."} />
        <p className="recovery-warning"><strong>No rollback or escalation is executed here.</strong> This panel contains no retry, rollback, remediation, or external escalation controls.</p>
      </section>
    );
  }

  const proposal = plan.rollback_proposal ?? plan.escalation_proposal;
  const proposalName = plan.rollback_proposal?.rollback_type ?? plan.escalation_proposal?.escalation_type ?? "No safe action";
  const target = plan.rollback_proposal?.target_services.join(", ") ?? plan.escalation_proposal?.target_team ?? "Unavailable";
  const environment = proposal?.environment ?? "Unavailable";
  const risk = proposal?.risk_level ?? "Unknown";
  const evidenceIds = proposal?.supporting_evidence_ids ?? [];
  const assumptions = proposal?.assumptions ?? [];
  const missing = proposal?.missing_information ?? [];
  const rollbackConsiderations = proposal?.rollback_considerations ?? [];

  return (
    <section className={`panel recovery-panel recovery-${plan.proposal_type}`}>
      <div className="panel-heading">
        <div><span className="eyebrow">Proposal-only safety gate</span><h2>Recovery / Escalation</h2></div>
        <div className="recovery-badges"><span className="pill">{plan.status.replaceAll("_", " ")}</span><span className={`pill recovery-outcome-${plan.decision.outcome}`}>{outcomeLabels[plan.decision.outcome]}</span></div>
      </div>
      <div className="recovery-hero">
        <div><strong>{proposal?.rationale ?? plan.no_safe_action_reason}</strong><p>Verification: {plan.verification_status.replaceAll("_", " ")}</p></div>
        <dl><div><dt>Plan ID</dt><dd>{plan.plan_id}</dd></div><div><dt>Proposal</dt><dd>{proposalName.replaceAll("_", " ")}</dd></div><div><dt>Target</dt><dd>{target}</dd></div><div><dt>Environment</dt><dd>{environment}</dd></div><div><dt>Risk</dt><dd>{risk}</dd></div><div><dt>Blast radius</dt><dd>{plan.rollback_proposal?.blast_radius.replaceAll("_", " ") ?? "Not applicable"}</dd></div></dl>
      </div>
      <div className="recovery-section"><h3>Deterministic policy decision</h3><p>{plan.decision.rationale.join(" ")}</p><dl className="recovery-decision"><div><dt>Outcome</dt><dd>{outcomeLabels[plan.decision.outcome]}</dd></div><div><dt>Rule</dt><dd>{plan.decision.matched_rule}</dd></div><div><dt>Human approval</dt><dd>{plan.decision.requires_human_approval ? "Required" : "Not required by this decision"}</dd></div><div><dt>Future execution</dt><dd>{plan.decision.eligible_for_future_execution ? "Potentially eligible; not executed" : "Not eligible"}</dd></div></dl></div>
      <div className="recovery-columns">
        <div className="recovery-section"><h3>Supporting evidence IDs</h3>{evidenceIds.length ? <ul>{evidenceIds.map((id) => <li key={id}>{id}</li>)}</ul> : <p>No evidence IDs were available.</p>}</div>
        <div className="recovery-section"><h3>Assumptions</h3>{assumptions.length ? <ul>{assumptions.map((item) => <li key={item}>{item}</li>)}</ul> : <p>No assumptions recorded.</p>}</div>
        <div className="recovery-section"><h3>Missing information</h3>{missing.length ? <ul>{missing.map((item) => <li key={item}>{item}</li>)}</ul> : <p>No missing information recorded.</p>}</div>
        <div className="recovery-section"><h3>Rollback considerations</h3>{rollbackConsiderations.length ? <ul>{rollbackConsiderations.map((item) => <li key={item}>{item}</li>)}</ul> : <p>No rollback considerations available.</p>}</div>
      </div>
      <p className="recovery-warning"><strong>Proposal only.</strong> Eligible for future execution is not execution authority and does not grant human approval. No rollback, retry, remediation, or external escalation occurred.</p>
    </section>
  );
}
