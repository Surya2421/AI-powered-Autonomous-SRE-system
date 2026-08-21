from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from agents import VerificationLifecycleError, VerificationRelationshipError
from api.dependencies import (
    VerificationRuntime,
    get_event_bus,
    get_execution_repository,
    get_incident_repository,
    get_resolution_repository,
    get_verification_repository,
    get_verification_runtime,
)
from models import (
    EventType,
    IncidentEvent,
    VerificationRequest,
    VerificationResult,
    VerificationStatus,
)
from services import (
    IncidentEventBus,
    InMemoryExecutionRepository,
    InMemoryIncidentRepository,
    InMemoryResolutionRepository,
    InMemoryVerificationRepository,
)

router = APIRouter(tags=["verification"])


@router.post("/verification/run", response_model=VerificationResult)
async def run_verification(
    payload: VerificationRequest,
    incidents: Annotated[
        InMemoryIncidentRepository, Depends(get_incident_repository)
    ],
    executions: Annotated[
        InMemoryExecutionRepository, Depends(get_execution_repository)
    ],
    resolutions: Annotated[
        InMemoryResolutionRepository, Depends(get_resolution_repository)
    ],
    verifications: Annotated[
        InMemoryVerificationRepository, Depends(get_verification_repository)
    ],
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
    runtime: Annotated[VerificationRuntime, Depends(get_verification_runtime)],
) -> VerificationResult:
    incident = await incidents.get(payload.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    execution_record = await executions.get(payload.execution_id)
    if execution_record is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    resolution = await resolutions.get(payload.incident_id)
    if resolution is None:
        raise HTTPException(status_code=404, detail="Resolution not found")
    latest_execution = await executions.get_for_incident(payload.incident_id)
    if (
        execution_record.result.incident_id != incident.id
        or resolution.incident_id != incident.id
        or payload.resolution_id != resolution.id
        or execution_record.result.resolution_id != resolution.id
    ):
        raise HTTPException(
            status_code=409,
            detail="Verification relationships do not match current stored state.",
        )
    if (
        latest_execution is None
        or latest_execution.result.execution_id != execution_record.result.execution_id
    ):
        raise HTTPException(
            status_code=409,
            detail="Execution is not the current stored attempt for this Incident.",
        )
    if not runtime.available:
        raise HTTPException(
            status_code=503,
            detail="; ".join(runtime.unavailable_reasons),
        )

    await bus.publish(
        IncidentEvent(
            incident_id=incident.id,
            event_type=EventType.VERIFICATION_STARTED,
            actor="deterministic-read-only-verifier",
            payload={
                "execution_id": str(execution_record.result.execution_id),
                "resolution_id": str(resolution.id),
                "verifier_type": runtime.agent.verifier_type,
            },
        )
    )
    try:
        result = await runtime.agent.verify(
            incident,
            execution_record.result,
            resolution,
            payload.criteria,
        )
    except (VerificationRelationshipError, VerificationLifecycleError) as exc:
        await _publish_failed(
            bus,
            incident.id,
            execution_record.result.execution_id,
            resolution.id,
            type(exc).__name__,
        )
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        await _publish_failed(
            bus,
            incident.id,
            execution_record.result.execution_id,
            resolution.id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=500,
            detail="Verification failed safely without a recovery claim.",
        ) from exc

    await verifications.save(result)
    event_type = {
        VerificationStatus.VERIFICATION_FAILED: EventType.VERIFICATION_FAILED,
        VerificationStatus.INCONCLUSIVE: EventType.VERIFICATION_INCONCLUSIVE,
    }.get(result.status, EventType.VERIFICATION_COMPLETED)
    await bus.publish(
        IncidentEvent(
            incident_id=result.incident_id,
            event_type=event_type,
            actor="deterministic-read-only-verifier",
            payload={
                "verification_id": str(result.verification_id),
                "execution_id": str(result.execution_id),
                "resolution_id": str(result.resolution_id),
                "status": result.status.value,
                "confidence": result.confidence,
                "evidence_count": len(result.evidence),
                "verifier_type": result.verifier_type,
            },
        )
    )
    return result


@router.get(
    "/incidents/{incident_id}/verification",
    response_model=VerificationResult,
)
async def get_verification(
    incident_id: UUID,
    verifications: Annotated[
        InMemoryVerificationRepository, Depends(get_verification_repository)
    ],
) -> VerificationResult:
    result = await verifications.get(incident_id)
    if result is None:
        raise HTTPException(status_code=404, detail="No verification has been recorded.")
    return result


async def _publish_failed(
    bus: IncidentEventBus,
    incident_id: UUID,
    execution_id: UUID,
    resolution_id: UUID,
    error_type: str,
) -> None:
    await bus.publish(
        IncidentEvent(
            incident_id=incident_id,
            event_type=EventType.VERIFICATION_FAILED,
            actor="deterministic-read-only-verifier",
            payload={
                "execution_id": str(execution_id),
                "resolution_id": str(resolution_id),
                "error_type": error_type,
            },
        )
    )
