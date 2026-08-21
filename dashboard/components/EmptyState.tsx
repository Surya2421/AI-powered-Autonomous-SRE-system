import { ShieldCheckIcon } from "@heroicons/react/24/outline";

export function EmptyState({ title, detail }: { title: string; detail: string }) {
  return (
    <div className="empty-state">
      <span className="empty-icon"><ShieldCheckIcon /></span>
      <h3>{title}</h3>
      <p>{detail}</p>
    </div>
  );
}
