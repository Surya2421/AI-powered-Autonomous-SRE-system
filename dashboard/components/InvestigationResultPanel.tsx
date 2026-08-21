import type { InvestigationResult } from "@/types/api";

import { EmptyState } from "./EmptyState";

export function InvestigationResultPanel({
  result,
}: {
  result: InvestigationResult | null;
}) {
  if (!result) {
    return (
      <section className="panel">
        <div className="panel-heading"><h2>Investigation</h2></div>
        <EmptyState
          title="No investigation has been run."
          detail="A result will appear only after the backend completes a real investigation."
        />
      </section>
    );
  }

  return (
    <section className="panel investigation-panel">
      <div className="panel-heading">
        <div><span className="eyebrow">Investigation</span><h2>Evidence-grounded result</h2></div>
        <span className="pill">{result.status.replaceAll("_", " ")}</span>
      </div>
      <div className="investigation-summary">
        <p>{result.summary}</p>
        <span>Overall confidence: {(result.confidence * 100).toFixed(0)}%</span>
      </div>
      <div className="investigation-section">
        <h3>Evidence</h3>
        {result.evidence.length === 0 ? <p className="muted">No usable evidence was collected.</p> : (
          <div className="evidence-grid">
            {result.evidence.map((item) => (
              <article className="evidence-card" key={item.id}>
                <span className="eyebrow">{item.kind}</span>
                <strong>{item.producer}</strong>
                <p>{item.summary}</p>
                <dl><dt>Source</dt><dd>{item.source}</dd><dt>Collected</dt><dd>{new Date(item.collected_at).toLocaleString()}</dd><dt>Evidence ID</dt><dd>{item.id}</dd></dl>
                {item.content_reference && <p>Reference: {item.content_reference}</p>}
              </article>
            ))}
          </div>
        )}
      </div>
      <div className="investigation-section">
        <h3>Hypotheses</h3>
        {result.hypotheses.length === 0 ? <p className="muted">No evidence-supported hypothesis was produced.</p> : result.hypotheses.map((item) => (
          <article className="hypothesis" key={item.id}>
            <strong>{item.statement}</strong>
            <span>Confidence: {(item.confidence * 100).toFixed(0)}%</span>
            <p>Supporting evidence: {item.supporting_evidence_ids.join(", ")}</p>
          </article>
        ))}
      </div>
      {(result.missing_evidence.length > 0 || result.errors.length > 0) && (
        <div className="investigation-columns">
          <div><h3>Missing evidence</h3><ul>{result.missing_evidence.map((item) => <li key={item}>{item}</li>)}</ul></div>
          <div><h3>Errors</h3><ul>{result.errors.map((item) => <li key={item}>{item}</li>)}</ul></div>
        </div>
      )}
    </section>
  );
}
