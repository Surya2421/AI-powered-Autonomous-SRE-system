import Link from "next/link";

import type { Incident } from "@/types/api";
import { EmptyState } from "./EmptyState";

export function IncidentTable({ incidents }: { incidents: Incident[] }) {
  if (incidents.length === 0) {
    return <EmptyState title="No active incidents." detail="New incidents will appear only after the backend receives them." />;
  }
  return (
    <div className="table-wrap">
      <table>
        <thead><tr><th>Incident</th><th>Service</th><th>Environment</th><th>Severity</th><th>Status</th><th>Detected</th></tr></thead>
        <tbody>
          {incidents.map((incident) => (
            <tr key={incident.id}>
              <td><Link href={`/incidents/${incident.id}`}>{incident.title}</Link><small>{incident.id}</small></td>
              <td>{incident.service}</td>
              <td>{incident.environment}</td>
              <td><span className={`pill severity-${incident.severity}`}>{incident.severity}</span></td>
              <td><span className="pill">{incident.status.replaceAll("_", " ")}</span></td>
              <td>{new Date(incident.detected_at).toLocaleString()}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
