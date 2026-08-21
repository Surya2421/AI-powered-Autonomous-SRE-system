"use client";

import { useEffect, useState } from "react";

import { API_URL } from "@/lib/api";
import type { IncidentEvent } from "@/types/api";

export function useIncidentEvents(incidentId?: string) {
  const [events, setEvents] = useState<IncidentEvent[]>([]);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    const path = incidentId ? `/events/incidents/${incidentId}/stream` : "/events/stream";
    const source = new EventSource(`${API_URL}${path}`);
    source.onopen = () => setConnected(true);
    source.onerror = () => setConnected(false);

    const eventTypes = [
      "incident.created", "investigation.started", "investigation.completed",
      "evidence.collected", "code_context.retrieved", "diagnosis.created",
      "resolution.proposed", "policy.gate.evaluated",
      "action.proposed", "policy.decided", "approval.requested", "approval.approved",
      "approval.rejected", "approval.expired", "approval.invalidated", "approval.decided",
      "execution.started", "execution.succeeded", "execution.failed",
      "execution.rejected", "execution.idempotent_replay",
      "action.executed", "verification.started", "verification.completed",
      "verification.failed", "verification.inconclusive", "recovery.plan.created",
      "recovery.plan.forbidden", "recovery.plan.requires_approval",
      "recovery.plan.eligible", "incident.resolved", "incident.escalated",
    ];
    const receive = (message: MessageEvent<string>) => {
      const parsed = JSON.parse(message.data) as IncidentEvent;
      setEvents((current) => [parsed, ...current].slice(0, 100));
    };
    eventTypes.forEach((type) => source.addEventListener(type, receive as EventListener));
    return () => source.close();
  }, [incidentId]);

  return { events, connected };
}
