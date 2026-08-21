from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from api.dependencies import (
    get_event_bus,
    get_incident_repository,
    get_investigation_repository,
)
from api.schemas import IncidentCreateRequest, IncidentListResponse
from models import EventType, Incident, IncidentEvent, InvestigationResult
from services import (
    IncidentEventBus,
    InMemoryIncidentRepository,
    InMemoryInvestigationRepository,
)

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.get("", response_model=IncidentListResponse)
async def list_incidents(
    repository: Annotated[
        InMemoryIncidentRepository, Depends(get_incident_repository)
    ],
) -> IncidentListResponse:
    items = await repository.list()
    return IncidentListResponse(items=items, total=len(items))


@router.post("", response_model=Incident, status_code=status.HTTP_201_CREATED)
async def create_incident(
    payload: IncidentCreateRequest,
    repository: Annotated[
        InMemoryIncidentRepository, Depends(get_incident_repository)
    ],
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
) -> Incident:
    incident = Incident(**payload.model_dump())
    await repository.add(incident)
    await bus.publish(
        IncidentEvent(
            incident_id=incident.id,
            event_type=EventType.INCIDENT_CREATED,
            actor="api",
            payload={"status": incident.status.value, "source": incident.source},
        )
    )
    return incident


@router.get("/{incident_id}", response_model=Incident)
async def get_incident(
    incident_id: UUID,
    repository: Annotated[
        InMemoryIncidentRepository, Depends(get_incident_repository)
    ],
) -> Incident:
    incident = await repository.get(incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


@router.get("/{incident_id}/investigation", response_model=InvestigationResult)
async def get_investigation(
    incident_id: UUID,
    investigations: Annotated[
        InMemoryInvestigationRepository, Depends(get_investigation_repository)
    ],
) -> InvestigationResult:
    result = await investigations.get(incident_id)
    if result is None:
        raise HTTPException(status_code=404, detail="No investigation has been run.")
    return result
