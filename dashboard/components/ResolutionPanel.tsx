import type { ResolutionResult } from "@/types/api";

import { EmptyState } from "./EmptyState";

function ListSection({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="resolution-section">
      <h3>{title}</h3>
      {items.length === 0 ? (
        <p className="muted">None recorded.</p>
      ) : (
        <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>
      )}
    </div>
  );
}

export function ResolutionPanel({ result }: { result: ResolutionResult | null }) {
  if (!result) {
    return (
      <section className="panel">
        <div className="panel-heading"><h2>Resolution</h2></div>
        <EmptyState
          title="No resolution proposed."
          detail="A proposal appears only after real investigation, code context, and diagnosis results exist."
        />
      </section>
    );
  }

  if (result.resolution_status === "insufficient_evidence") {
    return (
      <section className="panel resolution-panel">
        <div className="panel-heading"><h2>Resolution</h2><span className="pill">insufficient evidence</span></div>
        <EmptyState
          title="Insufficient evidence for a reliable resolution."
          detail={result.rationale}
        />
        <ListSection title="Missing Information" items={result.missing_information} />
      </section>
    );
  }

  if (result.resolution_status === "failed") {
    return (
      <section className="panel resolution-panel">
        <div className="panel-heading"><h2>Resolution</h2><span className="pill">failed</span></div>
        <EmptyState
          title="Resolution proposal failed validation."
          detail={result.rationale}
        />
        <ListSection title="Errors" items={result.errors} />
      </section>
    );
  }

  return (
    <section className="panel resolution-panel">
      <div className="panel-heading">
        <div><span className="eyebrow">Proposal only · not executed</span><h2>Resolution</h2></div>
        <span className="pill">proposed</span>
      </div>
      <div className="resolution-hero">
        <div><span className="eyebrow">Proposed action</span><strong>{result.proposed_action}</strong></div>
        <div className="resolution-badges">
          <span>Confidence: {(result.confidence * 100).toFixed(0)}%</span>
          <span>Risk: {result.risk_level ?? "not accepted"}</span>
        </div>
      </div>
      <div className="resolution-section"><h3>Rationale</h3><p>{result.rationale}</p></div>
      <div className="resolution-section"><h3>Expected Outcome</h3><p>{result.expected_outcome ?? "No expected outcome accepted."}</p></div>
      <div className="resolution-section">
        <h3>Supporting Evidence</h3>
        {result.supporting_evidence_ids.length === 0 ? <p className="muted">No supporting evidence IDs.</p> : <ul className="reference-list">{result.supporting_evidence_ids.map((id) => <li key={id}>{id}</li>)}</ul>}
      </div>
      <div className="resolution-section">
        <h3>Supporting Code</h3>
        {result.supporting_code_references.length === 0 ? <p className="muted">No retrieved code reference was cited.</p> : result.supporting_code_references.map((item) => (
          <article className="diagnosis-reference" key={item.chunk_id}>
            <strong>{item.path} lines {item.line_start}–{item.line_end}</strong>
            <span>{item.repository_id}@{item.revision}</span>
            <span>{item.source_uri}</span>
          </article>
        ))}
      </div>
      <div className="resolution-columns">
        <ListSection title="Prerequisites" items={result.prerequisites} />
        <ListSection title="Rollback Considerations" items={result.rollback_considerations} />
        <ListSection title="Assumptions" items={result.assumptions} />
        <ListSection title="Missing Information" items={result.missing_information} />
      </div>
      <p className="proposal-warning">This is a proposed resolution only. No command, configuration change, approval, rollback, or remediation has been executed.</p>
    </section>
  );
}
