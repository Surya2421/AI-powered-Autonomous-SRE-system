import { IncidentTable } from "@/components/IncidentTable";
import { getIncidents } from "@/lib/api";

export default async function HistoryPage() {
  try {
    const response = await getIncidents();
    const history = response.items.filter((item) => ["resolved", "rolled_back", "escalated"].includes(item.status));
    return <><div className="page-heading"><div><span className="eyebrow">Audit trail</span><h1>Incident history</h1><p>Terminal incident records received from the backend.</p></div></div><section className="panel"><IncidentTable incidents={history} /></section></>;
  } catch (error) {
    return <div className="error-panel">Backend unavailable: {error instanceof Error ? error.message : "Unknown error"}</div>;
  }
}
