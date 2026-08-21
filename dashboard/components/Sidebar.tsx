import {
  ArchiveBoxIcon,
  BellAlertIcon,
  CheckBadgeIcon,
  CommandLineIcon,
  HomeIcon,
} from "@heroicons/react/24/outline";
import Link from "next/link";

const items = [
  { href: "/", label: "Overview", icon: HomeIcon },
  { href: "/incidents", label: "Active incidents", icon: BellAlertIcon },
  { href: "/approvals", label: "Approvals", icon: CheckBadgeIcon },
  { href: "/history", label: "Incident history", icon: ArchiveBoxIcon },
];

export function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="brand-mark"><CommandLineIcon /></span>
        <span><strong>Autonomous SRE</strong><small>Control plane</small></span>
      </div>
      <nav aria-label="Primary navigation">
        {items.map(({ href, label, icon: Icon }) => (
          <Link href={href} key={href} className="nav-item">
            <Icon /> <span>{label}</span>
          </Link>
        ))}
      </nav>
      <div className="sidebar-note">
        <span className="status-dot" /> Safety mode
        <strong>Default deny</strong>
      </div>
    </aside>
  );
}
