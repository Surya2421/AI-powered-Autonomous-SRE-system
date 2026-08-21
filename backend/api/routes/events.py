from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from api.dependencies import get_event_bus
from services import IncidentEventBus

router = APIRouter(prefix="/events", tags=["events"])


def _format_event(event_json: str, event_id: str, event_type: str) -> str:
    return f"id: {event_id}\nevent: {event_type}\ndata: {event_json}\n\n"


async def _stream(
    request: Request, bus: IncidentEventBus, incident_id: UUID | None
) -> AsyncIterator[str]:
    async with bus.subscribe(incident_id) as queue:
        while not await request.is_disconnected():
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            yield _format_event(
                event.model_dump_json(), str(event.id), event.event_type.value
            )


@router.get("/stream")
async def global_event_stream(
    request: Request,
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
) -> StreamingResponse:
    return StreamingResponse(
        _stream(request, bus, None),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/incidents/{incident_id}/stream")
async def incident_event_stream(
    incident_id: UUID,
    request: Request,
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
) -> StreamingResponse:
    return StreamingResponse(
        _stream(request, bus, incident_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
