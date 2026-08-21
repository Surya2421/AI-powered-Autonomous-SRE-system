import type { PolicyGateDecision } from "@/types/api";

import { EmptyState } from "./EmptyState";

const outcomeLabels = {
  auto_allowed: "Auto allowed",
  requires_approval: "Requires approval",
  forbidden: "Forbidden",
} as const;

export function PolicyGatePanel({
  decision,
}: {
  decision: PolicyGateDecision | null;
}) {
  if (!decision) {
    return (
      <section className="panel policy-panel">
        <div className="panel-heading"><h2>Policy &amp; Risk Gate</h2><span className="pill">Not evaluated</span></div>
        <EmptyState
          title="Policy not evaluated."
          detail="The deterministic gate evaluates only a stored resolution proposal. No approval or execution occurs here."
        />
      </section>
    );
  }

  const characteristics = decision.action_characteristics;
  return (
    <section className={`panel policy-panel policy-${decision.outcome}`}>
      <div className="panel-heading">
        <div><span className="eyebrow">Deterministic evaluation only</span><h2>Policy &amp; Risk Gate</h2></div>
        <span className={`pill policy-outcome policy-outcome-${decision.outcome}`}>
          {outcomeLabels[decision.outcome]}
        </span>
      </div>
      <div className="policy-hero">
        <div>
          <span className="eyebrow">Decision</span>
          <strong>{outcomeLabels[decision.outcome]}</strong>
          <p>{decision.proposed_action ?? "No proposal was accepted for evaluation."}</p>
        </div>
        <dl>
          <div><dt>Risk</dt><dd>{decision.risk_level ?? "unclassified"}</dd></div>
          <div><dt>Rule</dt><dd>{decision.matched_rule}</dd></div>
          <div><dt>Evaluated</dt><dd>{new Date(decision.evaluated_at).toLocaleString()}</dd></div>
        </dl>
      </div>
      <div className="policy-section">
        <h3>Rationale</h3>
        <ul>{decision.rationale.map((reason) => <li key={reason}>{reason}</li>)}</ul>
      </div>
      <div className="policy-characteristics">
        <div><span>Action type</span><strong>{characteristics.action_type.replaceAll("_", " ")}</strong></div>
        <div><span>Target service</span><strong>{characteristics.target_service ?? "unknown"}</strong></div>
        <div><span>Environment</span><strong>{characteristics.environment ?? "unknown"}</strong></div>
        <div><span>Blast radius</span><strong>{characteristics.blast_radius.replaceAll("_", " ")}</strong></div>
        <div><span>Destructive</span><strong>{characteristics.destructive === null ? "unknown" : characteristics.destructive ? "yes" : "no"}</strong></div>
        <div><span>Reversible</span><strong>{characteristics.reversible === null ? "unknown" : characteristics.reversible ? "yes" : "no"}</strong></div>
      </div>
      <p className="policy-warning">
        This decision does not approve, execute, remediate, roll back, or verify any action.
      </p>
    </section>
  );
}
