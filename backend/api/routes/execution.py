from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from api.dependencies import (
    ExecutionRuntime,
    get_approval_repository,
    get_event_bus,
    get_execution_repository,
    get_execution_runtime,
    get_incident_repository,
    get_policy_gate_repository,
    get_resolution_repository,
)
from models import (
    EventType,
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    IncidentEvent,
)
from services import (
    ExecutionBackendUnavailableError,
    ExecutionConflictError,
    ExecutionForbiddenError,
    ExecutionValidationError,
    IncidentEventBus,
    InMemoryExecutionRepository,
    InMemoryIncidentRepository,
    InMemoryPolicyGateRepository,
    InMemoryProposalApprovalRepository,
    InMemoryResolutionRepository,
)

router = APIRouter(tags=["execution"])


@router.post("/execution/run", response_model=ExecutionResult)
async def run_execution(
    payload: ExecutionRequest,
    incidents: Annotated[
        InMemoryIncidentRepository, Depends(get_incident_repository)
    ],
    resolutions: Annotated[
        InMemoryResolutionRepository, Depends(get_resolution_repository)
    ],
    policies: Annotated[
        InMemoryPolicyGateRepository, Depends(get_policy_gate_repository)
    ],
    approvals: Annotated[
        InMemoryProposalApprovalRepository, Depends(get_approval_repository)
    ],
    executions: Annotated[
        InMemoryExecutionRepository, Depends(get_execution_repository)
    ],
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
    runtime: Annotated[ExecutionRuntime, Depends(get_execution_runtime)],
) -> ExecutionResult:
    incident = await incidents.get(payload.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    resolution = await resolutions.get(payload.incident_id)
    if resolution is None:
        raise HTTPException(status_code=404, detail="Resolution not found")
    policy = await policies.get(payload.incident_id)
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy decision not found")
    approval = None
    if payload.approval_id is not None:
        approval = await approvals.get(payload.approval_id)
        if approval is None:
            raise HTTPException(status_code=404, detail="Approval not found")
    if not runtime.available:
        raise HTTPException(
            status_code=503,
            detail="Execution backend is unavailable.",
        )

    async def publish_started(running: ExecutionResult) -> None:
        await _publish_execution_event(bus, EventType.EXECUTION_STARTED, running)

    try:
        result, replayed = await runtime.service.run(
            payload,
            incident,
            resolution,
            policy,
            approval,
            on_started=publish_started,
        )
    except ExecutionForbiddenError as exc:
        await _publish_rejection(bus, payload, "forbidden", type(exc).__name__)
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ExecutionConflictError as exc:
        await _publish_rejection(bus, payload, "conflict", type(exc).__name__)
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ExecutionValidationError as exc:
        await _publish_rejection(bus, payload, "validation", type(exc).__name__)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ExecutionBackendUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if replayed:
        event_type = EventType.EXECUTION_IDEMPOTENT_REPLAY
    elif result.execution_status == ExecutionStatus.SUCCEEDED:
        event_type = EventType.EXECUTION_SUCCEEDED
    else:
        event_type = EventType.EXECUTION_FAILED
    await _publish_execution_event(bus, event_type, result)
    return result


@router.get(
    "/incidents/{incident_id}/execution", response_model=ExecutionResult
)
async def get_execution(
    incident_id: UUID,
    executions: Annotated[
        InMemoryExecutionRepository, Depends(get_execution_repository)
    ],
) -> ExecutionResult:
    record = await executions.get_for_incident(incident_id)
    if record is None:
        raise HTTPException(status_code=404, detail="No execution has been recorded.")
    return record.result


async def _publish_execution_event(
    bus: IncidentEventBus,
    event_type: EventType,
    result: ExecutionResult,
) -> None:
    await bus.publish(
        IncidentEvent(
            incident_id=result.incident_id,
            event_type=event_type,
            actor="guarded-execution-layer",
            payload={
                "execution_id": str(result.execution_id),
                "resolution_id": str(result.resolution_id),
                "policy_decision_id": str(result.policy_decision_id),
                "approval_id": (
                    str(result.approval_id) if result.approval_id else None
                ),
                "action_type": result.action_type.value,
                "execution_status": result.execution_status.value,
                "executor_type": result.executor_type,
                "simulation": result.simulation,
                "idempotency_key": result.idempotency_key,
            },
        )
    )


async def _publish_rejection(
    bus: IncidentEventBus,
    payload: ExecutionRequest,
    rejection_category: str,
    error_type: str,
) -> None:
    await bus.publish(
        IncidentEvent(
            incident_id=payload.incident_id,
            event_type=EventType.EXECUTION_REJECTED,
            actor="guarded-execution-layer",
            payload={
                "resolution_id": str(payload.resolution_id),
                "policy_decision_id": str(payload.policy_decision_id),
                "approval_id": (
                    str(payload.approval_id) if payload.approval_id else None
                ),
                "action_type": payload.action.action_type.value,
                "rejection_category": rejection_category,
                "error_type": error_type,
                "idempotency_key": payload.idempotency_key,
            },
        )
    )
