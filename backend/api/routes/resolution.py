from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from api.dependencies import (
    ResolutionRuntime,
    get_code_context_repository,
    get_diagnosis_repository,
    get_event_bus,
    get_incident_repository,
    get_investigation_repository,
    get_resolution_repository,
    get_resolution_runtime,
)
from api.schemas import AgentRunRequest
from models import EventType, IncidentEvent, Resolution
from services import (
    IncidentEventBus,
    InMemoryCodeContextRepository,
    InMemoryDiagnosisRepository,
    InMemoryIncidentRepository,
    InMemoryInvestigationRepository,
    InMemoryResolutionRepository,
)

router = APIRouter(tags=["resolution"])


@router.post("/resolution/run", response_model=Resolution)
async def run_resolution(
    payload: AgentRunRequest,
    incidents: Annotated[
        InMemoryIncidentRepository, Depends(get_incident_repository)
    ],
    investigations: Annotated[
        InMemoryInvestigationRepository, Depends(get_investigation_repository)
    ],
    contexts: Annotated[
        InMemoryCodeContextRepository, Depends(get_code_context_repository)
    ],
    diagnoses: Annotated[
        InMemoryDiagnosisRepository, Depends(get_diagnosis_repository)
    ],
    resolutions: Annotated[
        InMemoryResolutionRepository, Depends(get_resolution_repository)
    ],
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
    runtime: Annotated[ResolutionRuntime, Depends(get_resolution_runtime)],
) -> Resolution:
    incident = await incidents.get(payload.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    investigation = await investigations.get(payload.incident_id)
    if investigation is None:
        raise HTTPException(
            status_code=409,
            detail="A completed investigation is required before resolution.",
        )
    code_context = await contexts.get(payload.incident_id)
    if code_context is None:
        raise HTTPException(
            status_code=409,
            detail="Code Intelligence must run before resolution.",
        )
    diagnosis = await diagnoses.get(payload.incident_id)
    if diagnosis is None:
        raise HTTPException(
            status_code=409,
            detail="A completed diagnosis is required before resolution.",
        )
    if not runtime.available:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Resolution dependencies are unavailable.",
                "reasons": list(runtime.unavailable_reasons),
            },
        )
    try:
        result = await runtime.agent.propose_resolution(
            incident, investigation, code_context, diagnosis
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await resolutions.save(result)
    await bus.publish(
        IncidentEvent(
            incident_id=incident.id,
            event_type=EventType.RESOLUTION_PROPOSED,
            actor="resolution-agent",
            payload={
                "resolution_status": result.resolution_status.value,
                "confidence": result.confidence,
                "risk_level": (
                    result.risk_level.value if result.risk_level else None
                ),
                "evidence_count": len(result.supporting_evidence_ids),
                "code_reference_count": len(
                    result.supporting_code_references
                ),
            },
        )
    )
    return result


@router.get("/incidents/{incident_id}/resolution", response_model=Resolution)
async def get_resolution(
    incident_id: UUID,
    resolutions: Annotated[
        InMemoryResolutionRepository, Depends(get_resolution_repository)
    ],
) -> Resolution:
    result = await resolutions.get(incident_id)
    if result is None:
        raise HTTPException(
            status_code=404, detail="No resolution has been proposed."
        )
    return result
