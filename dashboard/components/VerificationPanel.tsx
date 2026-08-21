import { EmptyState } from "@/components/EmptyState";
import type { ExecutionResult, VerificationResult } from "@/types/api";

const labels = {
  recovered: "Recovered",
  not_recovered: "Not recovered",
  inconclusive: "Inconclusive",
  verification_failed: "Verification failed",
} as const;

export function VerificationPanel({
  execution,
  result,
}: {
  execution: ExecutionResult | null;
  result: VerificationResult | null;
}) {
  if (!result) {
    return (
      <section className="panel verification-panel">
        <div className="panel-heading"><div><span className="eyebrow">Fresh read-only assessment</span><h2>Post-Execution Verification</h2></div><span className="pill verification-status-inconclusive">Not verified</span></div>
        <EmptyState title="No recovery assessment recorded." detail={execution ? "Execution metadata exists, but it is not proof of recovery. Verification requires fresh ServiceReadTools evidence and explicit criteria." : "A stored execution attempt is required before post-execution verification."} />
        <p className="verification-warning"><strong>Execution success does not imply recovery.</strong> Recovery is determined from fresh read-only evidence.</p>
        {execution?.simulation ? <p className="verification-simulation">Simulation / Dry Run cannot prove real infrastructure recovery.</p> : null}
      </section>
    );
  }

  return (
    <section className={`panel verification-panel verification-${result.status}`}>
      <div className="panel-heading">
        <div><span className="eyebrow">Fresh read-only assessment</span><h2>Post-Execution Verification</h2></div>
        <span className={`pill verification-status-${result.status}`}>{labels[result.status]}</span>
      </div>
      <div className="verification-hero">
        <div><strong>{result.summary}</strong><p>{Math.round(result.confidence * 100)}% evidence confidence</p></div>
        <dl><div><dt>Verification ID</dt><dd>{result.verification_id}</dd></div><div><dt>Execution ID</dt><dd>{result.execution_id}</dd></div><div><dt>Verifier</dt><dd>{result.verifier_type}</dd></div><div><dt>Completed</dt><dd>{new Date(result.completed_at).toLocaleString()}</dd></div></dl>
      </div>
      <div className="verification-section">
        <h3>Recovery criteria</h3>
        <div className="verification-criteria">
          <div><span>Health state</span><strong>{result.criteria.expected_health_state ?? "Not configured"}</strong></div>
          <div><span>Availability ≥</span><strong>{result.criteria.minimum_availability ?? "Not configured"}</strong></div>
          <div><span>Error rate ≤</span><strong>{result.criteria.maximum_error_rate ?? "Not configured"}</strong></div>
          <div><span>Latency ≤</span><strong>{result.criteria.maximum_latency_ms === null ? "Not configured" : `${result.criteria.maximum_latency_ms} ms`}</strong></div>
        </div>
        <div className="verification-assessments">{result.assessments.map((assessment) => <div key={assessment.criterion}><span className={`assessment-${assessment.satisfied === true ? "pass" : assessment.satisfied === false ? "fail" : "unknown"}`}>{assessment.satisfied === true ? "Satisfied" : assessment.satisfied === false ? "Violated" : "Unavailable"}</span><strong>{assessment.criterion.replaceAll("_", " ")}</strong><p>{assessment.reason}</p></div>)}</div>
      </div>
      <div className="verification-section">
        <h3>Fresh evidence ({result.evidence.length})</h3>
        <div className="verification-evidence">{result.evidence.map((item) => <article key={item.id}><div><strong>{item.evidence_type.replaceAll("_", " ")}</strong><span>{item.result_status}</span></div><p>{item.tool_name} · {item.source}</p><p>{new Date(item.collected_at).toLocaleString()}</p><pre>{JSON.stringify(item.observed_values, null, 2)}</pre></article>)}</div>
      </div>
      {(result.missing_evidence.length > 0 || result.errors.length > 0) ? <div className="verification-section verification-missing"><h3>Missing evidence and safe errors</h3><ul>{result.missing_evidence.map((item) => <li key={item}>{item}</li>)}{result.errors.map((item) => <li key={item}>{item}</li>)}</ul></div> : null}
      <p className="verification-warning"><strong>Execution success does not imply recovery.</strong> This result is based only on fresh read-only evidence and configured criteria. No rollback or automatic retry is available.</p>
      {execution?.simulation ? <p className="verification-simulation">Simulation / Dry Run cannot prove that a simulated action changed real infrastructure. A Recovered result describes observed current state, not causation.</p> : null}
    </section>
  );
}
