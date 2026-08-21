import { IncidentTable } from "@/components/IncidentTable";
import { RealtimeFeed } from "@/components/RealtimeFeed";
import { getIncidents, getOverview } from "@/lib/api";

export default async function OverviewPage() {
  try {
    const [overview, incidents] = await Promise.all([getOverview(), getIncidents()]);
    const active = incidents.items.filter((item) => !["resolved", "rolled_back"].includes(item.status));
    return (
      <>
        <div className="page-heading"><div><span className="eyebrow">System overview</span><h1>Operational state</h1><p>Live backend state. No generated statistics or synthetic incidents.</p></div></div>
        <section className="grid" aria-label="Operational summary">
          <article className="metric"><span>Active incidents</span><strong className="accent">{overview.active_incidents}</strong></article>
          <article className="metric"><span>Pending approvals</span><strong>{overview.pending_approvals}</strong></article>
          <article className="metric"><span>Investigating</span><strong>{overview.incidents_by_status.investigating}</strong></article>
          <article className="metric"><span>Escalated</span><strong>{overview.incidents_by_status.escalated}</strong></article>
        </section>
        <section className="panel"><div className="panel-heading"><div><span className="eyebrow">Queue</span><h2>Active incidents</h2></div></div><IncidentTable incidents={active} /></section>
        <RealtimeFeed />
      </>
    );
  } catch (error) {
    return <div className="error-panel"><strong>Backend unavailable.</strong><p>{error instanceof Error ? error.message : "Unknown request failure"}</p></div>;
  }
}
