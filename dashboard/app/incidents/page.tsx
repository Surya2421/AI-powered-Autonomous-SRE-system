import { IncidentTable } from "@/components/IncidentTable";
import { getIncidents } from "@/lib/api";

export default async function IncidentsPage() {
  try {
    const response = await getIncidents();
    const active = response.items.filter((item) => !["resolved", "rolled_back"].includes(item.status));
    return <><div className="page-heading"><div><span className="eyebrow">Response queue</span><h1>Active incidents</h1><p>Incidents currently requiring investigation, action, verification, or escalation.</p></div></div><section className="panel"><IncidentTable incidents={active} /></section></>;
  } catch (error) {
    return <div className="error-panel">Backend unavailable: {error instanceof Error ? error.message : "Unknown error"}</div>;
  }
}
