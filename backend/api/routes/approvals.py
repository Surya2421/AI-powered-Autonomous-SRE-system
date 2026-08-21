from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from api.dependencies import (
    ApprovalRuntime,
    get_approval_repository,
    get_approval_runtime,
    get_event_bus,
    get_incident_repository,
    get_policy_gate_repository,
    get_resolution_repository,
)
from api.schemas import ApprovalCreateRequest, ApprovalDecisionRequest
from models import ApprovalStatus, EventType, IncidentEvent, ProposalApproval
from services import (
    ApprovalForbiddenError,
    ApprovalIntegrityError,
    ApprovalNotRequiredError,
    ApprovalStateError,
    IncidentEventBus,
    InMemoryIncidentRepository,
    InMemoryPolicyGateRepository,
    InMemoryProposalApprovalRepository,
    InMemoryResolutionRepository,
)

router = APIRouter(prefix="/approvals", tags=["approvals"])
incident_router = APIRouter(tags=["approvals"])


@router.post("", response_model=ProposalApproval, status_code=status.HTTP_201_CREATED)
async def request_approval(
    payload: ApprovalCreateRequest,
    incidents: Annotated[
        InMemoryIncidentRepository, Depends(get_incident_repository)
    ],
    policies: Annotated[
        InMemoryPolicyGateRepository, Depends(get_policy_gate_repository)
    ],
    resolutions: Annotated[
        InMemoryResolutionRepository, Depends(get_resolution_repository)
    ],
    approvals: Annotated[
        InMemoryProposalApprovalRepository, Depends(get_approval_repository)
    ],
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
    runtime: Annotated[ApprovalRuntime, Depends(get_approval_runtime)],
) -> ProposalApproval:
    incident = await incidents.get(payload.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    policy = await policies.get(payload.incident_id)
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy decision not found")
    if policy.id != payload.policy_decision_id:
        raise HTTPException(
            status_code=422,
            detail="Policy decision ID does not match the current incident decision.",
        )
    resolution = await resolutions.get(payload.incident_id)
    if resolution is None:
        raise HTTPException(status_code=409, detail="Resolution proposal not found")

    existing = await approvals.get_for_incident(payload.incident_id)
    if existing is not None:
        refreshed = runtime.workflow.refresh(existing, policy, resolution)
        if refreshed != existing:
            await approvals.save(refreshed)
            await _publish_transition(bus, refreshed)
        if refreshed.approval_status in {
            ApprovalStatus.PENDING,
            ApprovalStatus.APPROVED,
        }:
            if (
                refreshed.policy_decision_id == policy.id
                and refreshed.proposal_fingerprint
                == runtime.workflow.fingerprint(policy, resolution)
            ):
                return refreshed

    try:
        approval = runtime.workflow.request(policy, resolution)
    except ApprovalNotRequiredError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ApprovalForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ApprovalIntegrityError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    await approvals.save(approval)
    await bus.publish(
        IncidentEvent(
            incident_id=approval.incident_id,
            event_type=EventType.APPROVAL_REQUESTED,
            actor="proposal-approval-workflow",
            payload={
                "approval_id": str(approval.approval_id),
                "policy_decision_id": str(approval.policy_decision_id),
                "approval_status": approval.approval_status.value,
                "expires_at": approval.expires_at.isoformat(),
            },
        )
    )
    return approval


@router.get("", response_model=list[ProposalApproval])
async def list_approvals(
    approvals: Annotated[
        InMemoryProposalApprovalRepository, Depends(get_approval_repository)
    ],
) -> list[ProposalApproval]:
    return await approvals.list()


@router.get("/incidents/{incident_id}", response_model=ProposalApproval)
async def get_incident_approval_legacy_path(
    incident_id: UUID,
    approvals: Annotated[
        InMemoryProposalApprovalRepository, Depends(get_approval_repository)
    ],
) -> ProposalApproval:
    return await _get_current_approval(incident_id, approvals)


@incident_router.get(
    "/incidents/{incident_id}/approval", response_model=ProposalApproval
)
async def get_incident_approval(
    incident_id: UUID,
    approvals: Annotated[
        InMemoryProposalApprovalRepository, Depends(get_approval_repository)
    ],
    policies: Annotated[
        InMemoryPolicyGateRepository, Depends(get_policy_gate_repository)
    ],
    resolutions: Annotated[
        InMemoryResolutionRepository, Depends(get_resolution_repository)
    ],
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
    runtime: Annotated[ApprovalRuntime, Depends(get_approval_runtime)],
) -> ProposalApproval:
    approval = await _get_current_approval(incident_id, approvals)
    refreshed = runtime.workflow.refresh(
        approval,
        await policies.get(incident_id),
        await resolutions.get(incident_id),
    )
    if refreshed != approval:
        await approvals.save(refreshed)
        await _publish_transition(bus, refreshed)
    return refreshed


@router.post("/{approval_id}/decision", response_model=ProposalApproval)
async def decide_approval(
    approval_id: UUID,
    payload: ApprovalDecisionRequest,
    approvals: Annotated[
        InMemoryProposalApprovalRepository, Depends(get_approval_repository)
    ],
    policies: Annotated[
        InMemoryPolicyGateRepository, Depends(get_policy_gate_repository)
    ],
    resolutions: Annotated[
        InMemoryResolutionRepository, Depends(get_resolution_repository)
    ],
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
    runtime: Annotated[ApprovalRuntime, Depends(get_approval_runtime)],
) -> ProposalApproval:
    approval = await approvals.get(approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    policy = await policies.get(approval.incident_id)
    resolution = await resolutions.get(approval.incident_id)
    refreshed = runtime.workflow.refresh(approval, policy, resolution)
    if refreshed != approval:
        await approvals.save(refreshed)
        await _publish_transition(bus, refreshed)
        approval = refreshed
    try:
        decided = runtime.workflow.decide(
            approval,
            payload.decision,
            payload.approver_identity,
            payload.reason,
        )
    except (ApprovalStateError, ApprovalIntegrityError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await approvals.save(decided)
    await _publish_transition(bus, decided)
    return decided


@router.get("/by-id/{approval_id}", response_model=ProposalApproval)
async def get_approval_by_id(
    approval_id: UUID,
    approvals: Annotated[
        InMemoryProposalApprovalRepository, Depends(get_approval_repository)
    ],
) -> ProposalApproval:
    approval = await approvals.get(approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    return approval


async def _get_current_approval(
    incident_id: UUID, approvals: InMemoryProposalApprovalRepository
) -> ProposalApproval:
    approval = await approvals.get_for_incident(incident_id)
    if approval is None:
        raise HTTPException(
            status_code=404, detail="No human approval has been requested."
        )
    return approval


async def _publish_transition(
    bus: IncidentEventBus, approval: ProposalApproval
) -> None:
    event_type = {
        ApprovalStatus.APPROVED: EventType.APPROVAL_APPROVED,
        ApprovalStatus.REJECTED: EventType.APPROVAL_REJECTED,
        ApprovalStatus.EXPIRED: EventType.APPROVAL_EXPIRED,
        ApprovalStatus.INVALIDATED: EventType.APPROVAL_INVALIDATED,
    }.get(approval.approval_status)
    if event_type is None:
        return
    await bus.publish(
        IncidentEvent(
            incident_id=approval.incident_id,
            event_type=event_type,
            actor="prototype-human-approval",
            payload={
                "approval_id": str(approval.approval_id),
                "policy_decision_id": str(approval.policy_decision_id),
                "approval_status": approval.approval_status.value,
                "approver_identity": approval.approver_identity,
                "identity_assurance": approval.identity_assurance,
            },
        )
    )
