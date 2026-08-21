import type { DiagnosisResult } from "@/types/api";

import { EmptyState } from "./EmptyState";

export function DiagnosisPanel({ result }: { result: DiagnosisResult | null }) {
  if (!result) {
    return (
      <section className="panel">
        <div className="panel-heading"><h2>Diagnosis</h2></div>
        <EmptyState
          title="No diagnosis has been run."
          detail="A diagnosis appears only after real investigation and code context are available."
        />
      </section>
    );
  }

  if (result.diagnosis_status === "insufficient_evidence") {
    return (
      <section className="panel diagnosis-panel">
        <div className="panel-heading"><h2>Diagnosis</h2><span className="pill">insufficient evidence</span></div>
        <EmptyState
          title="Insufficient evidence for a reliable diagnosis."
          detail={result.reasoning_summary}
        />
        <div className="diagnosis-section"><h3>Missing Evidence</h3><ul>{result.missing_evidence.map((item) => <li key={item}>{item}</li>)}</ul></div>
      </section>
    );
  }

  return (
    <section className="panel diagnosis-panel">
      <div className="panel-heading">
        <div><span className="eyebrow">Evidence-grounded analysis</span><h2>Diagnosis</h2></div>
        <span className="pill">{result.diagnosis_status.replaceAll("_", " ")}</span>
      </div>
      <div className="diagnosis-hero">
        <div><span className="eyebrow">Likely root cause</span><strong>{result.root_cause ?? "No root cause accepted."}</strong></div>
        <span>Confidence: {(result.confidence * 100).toFixed(0)}%</span>
      </div>
      <div className="diagnosis-section"><h3>Reasoning Summary</h3><p>{result.reasoning_summary}</p></div>
      <div className="diagnosis-section">
        <h3>Supporting Evidence</h3>
        {result.supporting_evidence_ids.length === 0 ? <p className="muted">No supporting evidence IDs.</p> : <ul className="reference-list">{result.supporting_evidence_ids.map((id) => <li key={id}>{id}</li>)}</ul>}
      </div>
      <div className="diagnosis-section">
        <h3>Relevant Code</h3>
        {result.relevant_code_references.length === 0 ? <p className="muted">No retrieved code reference was cited.</p> : result.relevant_code_references.map((item) => (
          <article className="diagnosis-reference" key={item.chunk_id}>
            <strong>{item.path} lines {item.line_start}–{item.line_end}</strong>
            <span>{item.repository_id}@{item.revision}</span>
            <span>{item.source_uri}</span>
          </article>
        ))}
      </div>
      <div className="diagnosis-section">
        <h3>Observed Facts</h3>
        {result.observed_facts.map((fact) => (
          <article className="diagnostic-fact" key={fact.statement}>
            <strong>{fact.statement}</strong>
            <p>Evidence: {fact.evidence_ids.join(", ") || "none"}</p>
            <p>Code: {fact.code_references.map((item) => `${item.path}:${item.line_start}-${item.line_end}`).join(", ") || "none"}</p>
          </article>
        ))}
      </div>
      <div className="diagnosis-section">
        <h3>Alternative Hypotheses</h3>
        {result.alternatives.length === 0 ? <p className="muted">No validated alternatives.</p> : result.alternatives.map((item) => (
          <article className="diagnostic-fact" key={item.hypothesis}>
            <strong>{item.hypothesis}</strong><span>Confidence: {(item.confidence * 100).toFixed(0)}%</span>
            <p>{item.why_less_likely}</p>
            <p>Evidence: {item.supporting_evidence_ids.join(", ")}</p>
          </article>
        ))}
      </div>
      {(result.missing_evidence.length > 0 || result.errors.length > 0) && (
        <div className="investigation-columns">
          <div><h3>Missing Evidence</h3><ul>{result.missing_evidence.map((item) => <li key={item}>{item}</li>)}</ul></div>
          <div><h3>Errors</h3><ul>{result.errors.map((item) => <li key={item}>{item}</li>)}</ul></div>
        </div>
      )}
    </section>
  );
}
