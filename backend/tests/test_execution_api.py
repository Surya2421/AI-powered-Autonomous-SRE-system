from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from api.dependencies import (
    ExecutionRuntime,
    approval_repository,
    approval_workflow,
    execution_repository,
    get_execution_runtime,
    policy_gate_repository,
    resolution_repository,
)
from api.main import app
from api.routes.execution import _publish_rejection
from models import (
    ApprovalDecisionAction,
    EventType,
    ExecutionRequest,
    Incident,
    ResolutionActionType,
    RiskLevel,
    TypedAction,
    TypedActionType,
)
from policies import ResolutionPolicyGate
from services import (
    GuardedExecutionService,
    IncidentEventBus,
    PrototypeDryRunActionExecutor,
)
from tests.test_policy_api import create_incident
from tests.test_policy_gate import make_incident, make_resolution


def store_bundle(
    incident_id: UUID,
    *,
    risk_level: RiskLevel = RiskLevel.LOW,
    destructive: bool = False,
    approval_state: str | None = None,
):
    incident = make_incident()
    incident.id = incident_id
    resolution = make_resolution(
        incident,
        risk_level=risk_level,
        action_type=ResolutionActionType.SERVICE_RESTART,
        destructive=destructive,
    )
    resolution.proposed_action = "Restart the checkout service through the typed adapter."
    resolution.expected_outcome = "The service would return to a healthy state."
    policy = ResolutionPolicyGate().evaluate(incident, resolution)
    resolution_repository._items[incident_id] = resolution
    policy_gate_repository._items[incident_id] = policy
    approval = None
    if approval_state is not None:
        pending = approval_workflow.request(policy, resolution)
        if approval_state == "approved":
            approval = approval_workflow.decide(
                pending,
                ApprovalDecisionAction.APPROVE,
                "prototype-reviewer",
                "Approved exact dry-run proposal.",
            )
        elif approval_state == "rejected":
            approval = approval_workflow.decide(
                pending,
                ApprovalDecisionAction.REJECT,
                "prototype-reviewer",
                "Rejected.",
            )
        elif approval_state == "expired":
            approval = pending.model_copy(
                update={
                    "approval_status": "approved",
                    "expires_at": datetime.now(UTC) - timedelta(seconds=1),
                }
            )
        else:
            approval = pending
        approval_repository._items[approval.approval_id] = approval
        approval_repository._by_incident[incident_id] = approval.approval_id
    return policy, resolution, approval


def execution_payload(
    incident_id: UUID,
    resolution_id: UUID,
    policy_id: UUID,
    *,
    approval_id: UUID | None = None,
    idempotency_key: str = "api-execution-key-001",
) -> dict:
    return {
        "incident_id": str(incident_id),
        "resolution_id": str(resolution_id),
        "policy_decision_id": str(policy_id),
        "approval_id": str(approval_id) if approval_id else None,
        "action": {
            "action_type": "restart_service",
            "service": "checkout-api",
            "environment": "test",
            "target": "checkout-api",
            "reason": "Restart the checkout service through the typed adapter.",
            "expected_outcome": "The service would return to a healthy state.",
        },
        "idempotency_key": idempotency_key,
    }


def test_execution_missing_incident_returns_404(client):
    response = client.post(
        "/api/v1/execution/run",
        json=execution_payload(uuid4(), uuid4(), uuid4()),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Incident not found"


def test_auto_allowed_executes_in_simulation_and_is_retrievable(client):
    incident_id = create_incident(client)
    policy, resolution, _ = store_bundle(incident_id)

    response = client.post(
        "/api/v1/execution/run",
        json=execution_payload(incident_id, resolution.id, policy.id),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["execution_status"] == "succeeded"
    assert body["simulation"] is True
    assert body["executor_type"] == "prototype-dry-run"
    assert body["approval_status"] == "not_required"
    assert "no external action occurred" in body["safe_result_summary"]
    assert "secret" not in body

    retrieved = client.get(f"/api/v1/incidents/{incident_id}/execution")
    assert retrieved.status_code == 200
    assert retrieved.json() == body


def test_requires_approval_without_approval_returns_403(client):
    incident_id = create_incident(client)
    policy, resolution, _ = store_bundle(
        incident_id, risk_level=RiskLevel.HIGH
    )

    response = client.post(
        "/api/v1/execution/run",
        json=execution_payload(incident_id, resolution.id, policy.id),
    )

    assert response.status_code == 403
    assert "Approved approval is required" in response.json()["detail"]


@pytest.mark.parametrize("approval_state", ["rejected", "expired"])
def test_rejected_or_expired_approval_returns_403(client, approval_state):
    incident_id = create_incident(client)
    policy, resolution, approval = store_bundle(
        incident_id,
        risk_level=RiskLevel.HIGH,
        approval_state=approval_state,
    )

    response = client.post(
        "/api/v1/execution/run",
        json=execution_payload(
            incident_id,
            resolution.id,
            policy.id,
            approval_id=approval.approval_id,
        ),
    )

    assert response.status_code == 403


def test_requires_approval_with_approved_record_succeeds(client):
    incident_id = create_incident(client)
    policy, resolution, approval = store_bundle(
        incident_id,
        risk_level=RiskLevel.HIGH,
        approval_state="approved",
    )

    response = client.post(
        "/api/v1/execution/run",
        json=execution_payload(
            incident_id,
            resolution.id,
            policy.id,
            approval_id=approval.approval_id,
        ),
    )

    assert response.status_code == 200
    assert response.json()["approval_status"] == "approved"
    assert response.json()["approval_id"] == str(approval.approval_id)


def test_forbidden_policy_returns_403_and_no_record(client):
    incident_id = create_incident(client)
    policy, resolution, _ = store_bundle(incident_id, destructive=True)

    response = client.post(
        "/api/v1/execution/run",
        json=execution_payload(incident_id, resolution.id, policy.id),
    )

    assert response.status_code == 403
    assert execution_repository._items == {}


def test_stale_policy_and_changed_proposal_return_conflict(client):
    incident_id = create_incident(client)
    policy, resolution, _ = store_bundle(incident_id)
    stale = client.post(
        "/api/v1/execution/run",
        json=execution_payload(incident_id, resolution.id, uuid4()),
    )
    assert stale.status_code == 409

    resolution_repository._items[incident_id] = resolution.model_copy(
        update={"proposed_action": "Changed after policy."}
    )
    changed = client.post(
        "/api/v1/execution/run",
        json=execution_payload(
            incident_id,
            resolution.id,
            policy.id,
            idempotency_key="changed-proposal-key",
        ),
    )
    assert changed.status_code == 409


def test_idempotent_replay_does_not_create_second_record(client):
    incident_id = create_incident(client)
    policy, resolution, _ = store_bundle(incident_id)
    payload = execution_payload(incident_id, resolution.id, policy.id)

    first = client.post("/api/v1/execution/run", json=payload)
    replay = client.post("/api/v1/execution/run", json=payload)

    assert first.status_code == 200
    assert replay.status_code == 200
    assert replay.json()["execution_status"] == "idempotent_replay"
    assert replay.json()["execution_id"] == first.json()["execution_id"]
    assert len(execution_repository._items) == 1


def test_different_idempotency_keys_create_distinct_attempts(client):
    incident_id = create_incident(client)
    policy, resolution, _ = store_bundle(incident_id)

    first = client.post(
        "/api/v1/execution/run",
        json=execution_payload(
            incident_id, resolution.id, policy.id, idempotency_key="different-key-001"
        ),
    )
    second = client.post(
        "/api/v1/execution/run",
        json=execution_payload(
            incident_id, resolution.id, policy.id, idempotency_key="different-key-002"
        ),
    )

    assert first.json()["execution_id"] != second.json()["execution_id"]
    assert len(execution_repository._items) == 2


def test_raw_shell_subprocess_and_unknown_action_input_are_422(client):
    incident_id = create_incident(client)
    policy, resolution, _ = store_bundle(incident_id)
    payload = execution_payload(incident_id, resolution.id, policy.id)
    payload["command"] = "powershell Restart-Service"
    payload["subprocess_args"] = ["sh", "-c", "restart"]
    payload["action"]["action_type"] = "shell"

    response = client.post("/api/v1/execution/run", json=payload)

    assert response.status_code == 422
    assert execution_repository._items == {}


def test_unavailable_execution_backend_returns_503(client):
    incident_id = create_incident(client)
    policy, resolution, _ = store_bundle(incident_id)
    current = app.dependency_overrides.get(get_execution_runtime)
    base_service = GuardedExecutionService(
        PrototypeDryRunActionExecutor(),
        execution_repository,
        approval_workflow,
    )
    app.dependency_overrides[get_execution_runtime] = lambda: ExecutionRuntime(
        service=base_service,
        available=False,
        executor_type="production-unavailable",
        simulation=False,
    )
    try:
        response = client.post(
            "/api/v1/execution/run",
            json=execution_payload(incident_id, resolution.id, policy.id),
        )
    finally:
        if current is None:
            app.dependency_overrides.pop(get_execution_runtime, None)
        else:
            app.dependency_overrides[get_execution_runtime] = current

    assert response.status_code == 503
    assert execution_repository._items == {}


def test_missing_execution_retrieval_is_explicit(client):
    incident_id = create_incident(client)

    response = client.get(f"/api/v1/incidents/{incident_id}/execution")

    assert response.status_code == 404
    assert response.json()["detail"] == "No execution has been recorded."


@pytest.mark.asyncio
async def test_rejection_event_contains_safe_metadata_only():
    incident = Incident(
        title="Safe event test",
        service="checkout-api",
        environment="test",
        severity="high",
        source="test",
    )
    request = ExecutionRequest(
        incident_id=incident.id,
        resolution_id=uuid4(),
        policy_decision_id=uuid4(),
        action=TypedAction(
            action_type=TypedActionType.NO_OP,
            service=incident.service,
            environment=incident.environment,
            target=incident.service,
            reason="No operation.",
            expected_outcome="No change.",
        ),
        idempotency_key="safe-event-key-001",
    )
    bus = IncidentEventBus()
    async with bus.subscribe(incident.id) as queue:
        await _publish_rejection(bus, request, "forbidden", "TestError")
        event = await queue.get()

    assert event.event_type == EventType.EXECUTION_REJECTED
    serialized = event.model_dump_json().lower()
    for forbidden in ("password", "credential", "authorization", "token", "secret"):
        assert forbidden not in serialized
