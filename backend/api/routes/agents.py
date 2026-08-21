from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from api.dependencies import (
    InvestigationRuntime,
    get_event_bus,
    get_incident_repository,
    get_investigation_repository,
    get_investigation_runtime,
)
from api.schemas import AgentRunRequest
from models import EventType, IncidentEvent, InvestigationResult
from services import (
    IncidentEventBus,
    InMemoryIncidentRepository,
    InMemoryInvestigationRepository,
)

router = APIRouter(prefix="/agents", tags=["agents"])


@router.post("/run", response_model=InvestigationResult)
async def run_agent(
    payload: AgentRunRequest,
    repository: Annotated[
        InMemoryIncidentRepository, Depends(get_incident_repository)
    ],
    investigations: Annotated[
        InMemoryInvestigationRepository, Depends(get_investigation_repository)
    ],
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
    runtime: Annotated[InvestigationRuntime, Depends(get_investigation_runtime)],
) -> InvestigationResult:
    incident = await repository.get(payload.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    if not runtime.available:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Investigation dependencies are unavailable.",
                "reasons": list(runtime.unavailable_reasons),
            },
        )

    await bus.publish(
        IncidentEvent(
            incident_id=incident.id,
            event_type=EventType.INVESTIGATION_STARTED,
            actor="investigation-graph",
        )
    )
    state = await runtime.graph.run(incident)
    if state.investigation is None:
        raise HTTPException(
            status_code=500,
            detail={
                "message": "Investigation graph failed without producing a result.",
                "errors": state.errors,
            },
        )

    result = await investigations.save(state.investigation)
    for evidence in result.evidence:
        await bus.publish(
            IncidentEvent(
                incident_id=incident.id,
                event_type=EventType.EVIDENCE_COLLECTED,
                actor="investigation-agent",
                payload={
                    "evidence_id": str(evidence.id),
                    "kind": evidence.kind.value,
                    "source": evidence.source,
                },
            )
        )
    await bus.publish(
        IncidentEvent(
            incident_id=incident.id,
            event_type=EventType.INVESTIGATION_COMPLETED,
            actor="investigation-graph",
            payload={
                "status": result.status.value,
                "evidence_count": len(result.evidence),
                "hypothesis_count": len(result.hypotheses),
            },
        )
    )
    return result
