import { EmptyState } from "@/components/EmptyState";
import { getApprovals } from "@/lib/api";

export default async function ApprovalsPage() {
  const approvals = await getApprovals();
  return (
    <>
      <div className="page-heading"><div><span className="eyebrow">Human control</span><h1>Approval queue</h1><p>Only proposals classified as requires approval appear here. Identity is prototype-only.</p></div></div>
      <section className="panel">
        <div className="panel-heading"><h2>Proposal approvals</h2><span className="pill">{approvals.length} records</span></div>
        {approvals.length === 0 ? (
          <EmptyState title="No approval requests." detail="AUTO_ALLOWED proposals do not create requests, and FORBIDDEN proposals cannot be approved." />
        ) : (
          <div className="table-wrap"><table><thead><tr><th>Incident</th><th>Proposal</th><th>Risk</th><th>Status</th><th>Expires</th></tr></thead><tbody>{approvals.map((approval) => <tr key={approval.approval_id}><td><a href={`/incidents/${approval.incident_id}`}>{approval.incident_id}</a></td><td>{approval.proposed_action}<small>{approval.approval_id}</small></td><td>{approval.risk_level}</td><td><span className={`pill approval-status-${approval.approval_status}`}>{approval.approval_status.replaceAll("_", " ")}</span></td><td>{new Date(approval.expires_at).toLocaleString()}</td></tr>)}</tbody></table></div>
        )}
      </section>
    </>
  );
}
