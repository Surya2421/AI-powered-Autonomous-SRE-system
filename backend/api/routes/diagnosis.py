from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from api.dependencies import (
    DiagnosisRuntime,
    get_code_context_repository,
    get_diagnosis_repository,
    get_diagnosis_runtime,
    get_event_bus,
    get_incident_repository,
    get_investigation_repository,
)
from api.schemas import AgentRunRequest
from models import Diagnosis, EventType, IncidentEvent
from services import (
    IncidentEventBus,
    InMemoryCodeContextRepository,
    InMemoryDiagnosisRepository,
    InMemoryIncidentRepository,
    InMemoryInvestigationRepository,
)

router = APIRouter(tags=["diagnosis"])


@router.post("/diagnosis/run", response_model=Diagnosis)
async def run_diagnosis(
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
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
    runtime: Annotated[DiagnosisRuntime, Depends(get_diagnosis_runtime)],
) -> Diagnosis:
    incident = await incidents.get(payload.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    investigation = await investigations.get(payload.incident_id)
    if investigation is None:
        raise HTTPException(
            status_code=409,
            detail="A completed investigation is required before diagnosis.",
        )
    code_context = await contexts.get(payload.incident_id)
    if code_context is None:
        raise HTTPException(
            status_code=409,
            detail="Code Intelligence must run before diagnosis.",
        )
    if not runtime.available:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Diagnosis dependencies are unavailable.",
                "reasons": list(runtime.unavailable_reasons),
            },
        )
    try:
        result = await runtime.agent.diagnose(
            incident, investigation, code_context
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await diagnoses.save(result)
    await bus.publish(
        IncidentEvent(
            incident_id=incident.id,
            event_type=EventType.DIAGNOSIS_CREATED,
            actor="diagnosis-agent",
            payload={
                "diagnosis_status": result.diagnosis_status.value,
                "confidence": result.confidence,
                "evidence_count": len(result.supporting_evidence_ids),
                "code_reference_count": len(
                    result.relevant_code_references
                ),
            },
        )
    )
    return result


@router.get("/incidents/{incident_id}/diagnosis", response_model=Diagnosis)
async def get_diagnosis(
    incident_id: UUID,
    diagnoses: Annotated[
        InMemoryDiagnosisRepository, Depends(get_diagnosis_repository)
    ],
) -> Diagnosis:
    result = await diagnoses.get(incident_id)
    if result is None:
        raise HTTPException(status_code=404, detail="No diagnosis has been run.")
    return result
