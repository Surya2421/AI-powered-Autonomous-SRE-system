from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from models import IncidentEvent


class IncidentEventBus:
    def __init__(self) -> None:
        self._global: set[asyncio.Queue[IncidentEvent]] = set()
        self._incident: dict[UUID, set[asyncio.Queue[IncidentEvent]]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def publish(self, event: IncidentEvent) -> None:
        async with self._lock:
            queues = tuple(self._global | self._incident[event.incident_id])
        for queue in queues:
            await queue.put(event)

    @asynccontextmanager
    async def subscribe(
        self, incident_id: UUID | None = None
    ) -> AsyncIterator[asyncio.Queue[IncidentEvent]]:
        queue: asyncio.Queue[IncidentEvent] = asyncio.Queue(maxsize=100)
        async with self._lock:
            target = self._global if incident_id is None else self._incident[incident_id]
            target.add(queue)
        try:
            yield queue
        finally:
            async with self._lock:
                target.discard(queue)
                if incident_id is not None and not target:
                    self._incident.pop(incident_id, None)
