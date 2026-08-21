import type { CodeIntelligenceResult } from "@/types/api";

import { EmptyState } from "./EmptyState";

export function CodeIntelligencePanel({
  result,
}: {
  result: CodeIntelligenceResult | null;
}) {
  if (!result) {
    return (
      <section className="panel">
        <div className="panel-heading"><h2>Code Intelligence</h2></div>
        <EmptyState
          title="No code intelligence result."
          detail="Repository context appears only after a real indexed repository is searched."
        />
      </section>
    );
  }

  if (result.status === "no_relevant_context") {
    return (
      <section className="panel">
        <div className="panel-heading"><h2>Code Intelligence</h2><span className="pill">no relevant context</span></div>
        <EmptyState
          title="No relevant code context found."
          detail={result.summary}
        />
      </section>
    );
  }

  return (
    <section className="panel code-intelligence-panel">
      <div className="panel-heading">
        <div><span className="eyebrow">Company Brain</span><h2>Retrieved Context</h2></div>
        <span className="pill">{result.status.replaceAll("_", " ")}</span>
      </div>
      <div className="code-context-meta">
        <p>{result.summary}</p>
        <dl>
          <dt>Repository</dt><dd>{result.repository_id ?? "Unavailable"}</dd>
          <dt>Revision</dt><dd>{result.revision ?? "Unavailable"}</dd>
        </dl>
      </div>
      <div className="code-context-list">
        {result.chunks.map((chunk) => (
          <article className="code-context-card" key={chunk.chunk_id}>
            <div className="code-context-heading">
              <div><span className="eyebrow">{chunk.language}</span><strong>{chunk.path}</strong></div>
              <span>Lines {chunk.line_start}–{chunk.line_end}</span>
            </div>
            <div className="code-context-provenance">
              <span>Relevance: {chunk.relevance.toFixed(3)}</span>
              <span>Source: {chunk.source_uri}</span>
            </div>
            <p>{chunk.reasons.join(" · ")}</p>
            <pre><code>{chunk.content}</code></pre>
          </article>
        ))}
      </div>
      {result.errors.length > 0 && (
        <div className="investigation-section"><h3>Retrieval warnings</h3><ul>{result.errors.map((error) => <li key={error}>{error}</li>)}</ul></div>
      )}
    </section>
  );
}
