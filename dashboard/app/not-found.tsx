import Link from "next/link";

export default function NotFound() {
  return <div className="empty-state"><h3>Incident not found.</h3><p>The backend has no incident with this identifier.</p><Link href="/incidents">Return to active incidents</Link></div>;
}
