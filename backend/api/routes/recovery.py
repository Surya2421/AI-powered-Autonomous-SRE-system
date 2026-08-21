from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from api.dependencies import (
    RecoveryRuntime,
    get_event_bus,
    get_execution_repository,
    get_incident_repository,
    get_policy_gate_repository,
    get_recovery_plan_repository,
    get_recovery_runtime,
    get_resolution_repository,
    get_verification_repository,
)
from models import (
    EventType,
    IncidentEvent,
    RecoveryActionPlan,
    RecoveryPlanRequest,
    RecoveryPolicyOutcome,
)
from services import (
    IncidentEventBus,
    InMemoryExecutionRepository,
    InMemoryIncidentRepository,
    InMemoryPolicyGateRepository,
    InMemoryRecoveryPlanRepository,
    InMemoryResolutionRepository,
    InMemoryVerificationRepository,
    RecoveryLifecycleError,
    RecoveryRelationshipError,
)

router = APIRouter(tags=["recovery"])


@router.post("/recovery/plan", response_model=RecoveryActionPlan)
async def create_recovery_plan(
    payload: RecoveryPlanRequest,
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
    policies: Annotated[
        InMemoryPolicyGateRepository, Depends(get_policy_gate_repository)
    ],
    plans: Annotated[
        InMemoryRecoveryPlanRepository, Depends(get_recovery_plan_repository)
    ],
    runtime: Annotated[RecoveryRuntime, Depends(get_recovery_runtime)],
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
) -> RecoveryActionPlan:
    incident = await incidents.get(payload.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    execution_record = await executions.get(payload.execution_id)
    if execution_record is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    resolution = await resolutions.get(payload.incident_id)
    if resolution is None:
        raise HTTPException(status_code=404, detail="Resolution not found")
    verification = await verifications.get(payload.incident_id)
    if verification is None:
        raise HTTPException(status_code=404, detail="Verification result not found")
    source_policy = await policies.get(payload.incident_id)
    if source_policy is None:
        raise HTTPException(status_code=404, detail="Policy decision not found")
    latest_execution = await executions.get_for_incident(payload.incident_id)

    if (
        payload.resolution_id != resolution.id
        or payload.verification_id != verification.verification_id
        or execution_record.result.incident_id != incident.id
        or execution_record.result.resolution_id != resolution.id
        or verification.incident_id != incident.id
        or verification.execution_id != execution_record.result.execution_id
        or verification.resolution_id != resolution.id
        or latest_execution is None
        or latest_execution.result.execution_id != execution_record.result.execution_id
    ):
        raise HTTPException(
            status_code=409,
            detail="Recovery planning inputs do not match current stored state.",
        )

    try:
        plan = runtime.planner.plan(
            incident,
            resolution,
            execution_record.result,
            verification,
            source_policy,
        )
    except (RecoveryLifecycleError, RecoveryRelationshipError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    await plans.save(plan)
    await bus.publish(
        IncidentEvent(
            incident_id=plan.incident_id,
            event_type=EventType.RECOVERY_PLAN_CREATED,
            actor="deterministic-recovery-planner",
            payload={
                "plan_id": str(plan.plan_id),
                "execution_id": str(plan.execution_id),
                "verification_id": str(plan.verification_id),
                "proposal_type": plan.proposal_type.value,
                "status": plan.status.value,
            },
        )
    )
    outcome_event = {
        RecoveryPolicyOutcome.FORBIDDEN: EventType.RECOVERY_PLAN_FORBIDDEN,
        RecoveryPolicyOutcome.REQUIRES_APPROVAL: (
            EventType.RECOVERY_PLAN_REQUIRES_APPROVAL
        ),
        RecoveryPolicyOutcome.ELIGIBLE_FOR_FUTURE_EXECUTION: (
            EventType.RECOVERY_PLAN_ELIGIBLE
        ),
    }[plan.decision.outcome]
    await bus.publish(
        IncidentEvent(
            incident_id=plan.incident_id,
            event_type=outcome_event,
            actor="deterministic-recovery-policy-gate",
            payload={
                "plan_id": str(plan.plan_id),
                "decision_id": str(plan.decision.decision_id),
                "proposal_type": plan.proposal_type.value,
                "outcome": plan.decision.outcome.value,
                "matched_rule": plan.decision.matched_rule,
            },
        )
    )
    return plan


@router.get(
    "/incidents/{incident_id}/recovery",
    response_model=RecoveryActionPlan,
)
async def get_recovery_plan(
    incident_id: UUID,
    plans: Annotated[
        InMemoryRecoveryPlanRepository, Depends(get_recovery_plan_repository)
    ],
) -> RecoveryActionPlan:
    plan = await plans.get(incident_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="No recovery plan has been recorded.")
    return plan
