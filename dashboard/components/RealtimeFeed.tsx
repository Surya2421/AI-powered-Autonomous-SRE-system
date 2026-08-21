"use client";

import { useIncidentEvents } from "@/hooks/useIncidentEvents";
import { EmptyState } from "./EmptyState";

export function RealtimeFeed({ incidentId }: { incidentId?: string }) {
  const { events, connected } = useIncidentEvents(incidentId);
  return (
    <section className="panel">
      <div className="panel-heading">
        <div><span className="eyebrow">Event stream</span><h2>Live lifecycle events</h2></div>
        <span className={connected ? "connection online" : "connection"}>{connected ? "Connected" : "Disconnected"}</span>
      </div>
      {events.length === 0 ? (
        <EmptyState title="No lifecycle events received." detail="The feed will update when the backend publishes a real incident event." />
      ) : (
        <ol className="event-list">
          {events.map((event) => (
            <li key={event.id}><span className="event-line" /><div><strong>{event.event_type}</strong><p>{event.actor} · {new Date(event.occurred_at).toLocaleString()}</p></div></li>
          ))}
        </ol>
      )}
    </section>
  );
}
