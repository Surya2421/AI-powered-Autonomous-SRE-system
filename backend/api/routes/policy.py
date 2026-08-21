from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from api.dependencies import (
    PolicyGateRuntime,
    get_event_bus,
    get_incident_repository,
    get_policy_gate_repository,
    get_policy_gate_runtime,
    get_resolution_repository,
)
from api.schemas import AgentRunRequest
from models import EventType, IncidentEvent, PolicyGateDecision
from services import (
    IncidentEventBus,
    InMemoryIncidentRepository,
    InMemoryPolicyGateRepository,
    InMemoryResolutionRepository,
)

router = APIRouter(tags=["policy"])


@router.post("/policy/evaluate", response_model=PolicyGateDecision)
async def evaluate_policy(
    payload: AgentRunRequest,
    incidents: Annotated[
        InMemoryIncidentRepository, Depends(get_incident_repository)
    ],
    resolutions: Annotated[
        InMemoryResolutionRepository, Depends(get_resolution_repository)
    ],
    decisions: Annotated[
        InMemoryPolicyGateRepository, Depends(get_policy_gate_repository)
    ],
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
    runtime: Annotated[PolicyGateRuntime, Depends(get_policy_gate_runtime)],
) -> PolicyGateDecision:
    incident = await incidents.get(payload.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    resolution = await resolutions.get(payload.incident_id)
    if resolution is None:
        raise HTTPException(
            status_code=409,
            detail="A stored resolution proposal is required before policy evaluation.",
        )
    try:
        decision = runtime.gate.evaluate(incident, resolution)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await decisions.save(decision)
    await bus.publish(
        IncidentEvent(
            incident_id=incident.id,
            event_type=EventType.POLICY_GATE_EVALUATED,
            actor="deterministic-policy-gate",
            payload={
                "outcome": decision.outcome.value,
                "matched_rule": decision.matched_rule,
                "requires_human_approval": decision.requires_human_approval,
                "forbidden": decision.forbidden,
            },
        )
    )
    return decision


@router.get("/incidents/{incident_id}/policy", response_model=PolicyGateDecision)
async def get_policy_decision(
    incident_id: UUID,
    decisions: Annotated[
        InMemoryPolicyGateRepository, Depends(get_policy_gate_repository)
    ],
) -> PolicyGateDecision:
    decision = await decisions.get(incident_id)
    if decision is None:
        raise HTTPException(
            status_code=404,
            detail="No policy gate decision has been evaluated.",
        )
    return decision
