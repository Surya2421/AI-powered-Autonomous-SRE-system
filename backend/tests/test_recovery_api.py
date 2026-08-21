from __future__ import annotations

from contextlib import contextmanager
from uuid import uuid4

from api.dependencies import (
    execution_repository,
    get_event_bus,
    incident_repository,
    policy_gate_repository,
    resolution_repository,
    verification_repository,
)
from api.main import app
from models import (
    ActionExecutionRecord,
    ExecutionContext,
    ExecutionRequest,
    RecoveryPolicyOutcome,
    TypedAction,
    VerificationStatus,
)
from tests.test_recovery import make_recovery_inputs


def store_recovery_bundle(*, verification_status=VerificationStatus.NOT_RECOVERED):
    incident, resolution, execution, verification, policy = make_recovery_inputs(
        verification_status=verification_status
    )
    incident_repository._items[incident.id] = incident
    resolution_repository._items[incident.id] = resolution
    policy_gate_repository._items[incident.id] = policy
    verification_repository._items[incident.id] = verification
    action = TypedAction(
        action_type=execution.action_type,
        service=incident.service,
        environment=incident.environment,
        target=incident.service,
        reason=resolution.proposed_action,
        expected_outcome=resolution.expected_outcome,
    )
    request = ExecutionRequest(
        incident_id=incident.id,
        resolution_id=resolution.id,
        policy_decision_id=policy.id,
        action=action,
        idempotency_key=execution.idempotency_key,
    )
    context = ExecutionContext(
        execution_id=execution.execution_id,
        incident_id=incident.id,
        resolution_id=resolution.id,
        policy_decision_id=policy.id,
        policy_outcome=policy.outcome,
        approval_status=execution.approval_status,
        executor_type=execution.executor_type,
        simulation=execution.simulation,
        idempotency_key=execution.idempotency_key,
    )
    record = ActionExecutionRecord(request=request, context=context, result=execution)
    execution_repository._items[execution.execution_id] = record
    execution_repository._by_idempotency[execution.idempotency_key] = execution.execution_id
    execution_repository._by_incident[incident.id] = execution.execution_id
    return incident, resolution, execution, verification, policy


def recovery_payload(incident_id, execution_id, resolution_id, verification_id):
    return {
        "incident_id": str(incident_id),
        "execution_id": str(execution_id),
        "resolution_id": str(resolution_id),
        "verification_id": str(verification_id),
    }


class CapturingEventBus:
    def __init__(self):
        self.events = []

    async def publish(self, event):
        self.events.append(event)


@contextmanager
def capture_events():
    bus = CapturingEventBus()
    previous = app.dependency_overrides.get(get_event_bus)
    app.dependency_overrides[get_event_bus] = lambda: bus
    try:
        yield bus
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_event_bus, None)
        else:
            app.dependency_overrides[get_event_bus] = previous


def test_missing_incident_returns_404(client):
    response = client.post(
        "/api/v1/recovery/plan",
        json=recovery_payload(uuid4(), uuid4(), uuid4(), uuid4()),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Incident not found"


def test_missing_verification_returns_404(client):
    incident, resolution, execution, _, _ = store_recovery_bundle()
    verification_repository._items.pop(incident.id)

    response = client.post(
        "/api/v1/recovery/plan",
        json=recovery_payload(
            incident.id, execution.execution_id, resolution.id, uuid4()
        ),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Verification result not found"


def test_not_recovered_creates_eligible_rollback_plan_and_retrieves_it(client):
    incident, resolution, execution, verification, _ = store_recovery_bundle()

    response = client.post(
        "/api/v1/recovery/plan",
        json=recovery_payload(
            incident.id,
            execution.execution_id,
            resolution.id,
            verification.verification_id,
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "rollback_proposed"
    assert body["proposal_type"] == "rollback"
    assert body["decision"]["outcome"] == "eligible_for_future_execution"
    assert body["rollback_proposal"]["target_services"] == [incident.service]
    assert "command" not in body["rollback_proposal"]

    fetched = client.get(f"/api/v1/incidents/{incident.id}/recovery")
    assert fetched.status_code == 200
    assert fetched.json() == body


def test_inconclusive_creates_escalation_proposal_without_external_action(client):
    incident, resolution, execution, verification, _ = store_recovery_bundle(
        verification_status=VerificationStatus.INCONCLUSIVE
    )

    response = client.post(
        "/api/v1/recovery/plan",
        json=recovery_payload(
            incident.id,
            execution.execution_id,
            resolution.id,
            verification.verification_id,
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "escalation_proposed"
    assert body["decision"]["outcome"] == "requires_approval"
    assert body["decision"]["eligible_for_future_execution"] is False
    assert "webhook" not in body["escalation_proposal"]


def test_recovered_verification_rejects_planning(client):
    incident, resolution, execution, verification, _ = store_recovery_bundle(
        verification_status=VerificationStatus.RECOVERED
    )

    response = client.post(
        "/api/v1/recovery/plan",
        json=recovery_payload(
            incident.id,
            execution.execution_id,
            resolution.id,
            verification.verification_id,
        ),
    )

    assert response.status_code == 409
    assert "not eligible" in response.json()["detail"]


def test_stale_verification_id_returns_409(client):
    incident, resolution, execution, _, _ = store_recovery_bundle()

    response = client.post(
        "/api/v1/recovery/plan",
        json=recovery_payload(
            incident.id, execution.execution_id, resolution.id, uuid4()
        ),
    )

    assert response.status_code == 409


def test_mismatched_stored_execution_relationship_returns_409(client):
    incident, resolution, execution, verification, _ = store_recovery_bundle()
    verification_repository._items[incident.id] = verification.model_copy(
        update={"execution_id": uuid4()}
    )

    response = client.post(
        "/api/v1/recovery/plan",
        json=recovery_payload(
            incident.id,
            execution.execution_id,
            resolution.id,
            verification_repository._items[incident.id].verification_id,
        ),
    )

    assert response.status_code == 409


def test_client_supplied_records_and_commands_are_rejected(client):
    incident, resolution, execution, verification, _ = store_recovery_bundle()
    payload = recovery_payload(
        incident.id,
        execution.execution_id,
        resolution.id,
        verification.verification_id,
    )
    payload["execution_result"] = execution.model_dump(mode="json")
    payload["verification_result"] = verification.model_dump(mode="json")
    payload["command"] = "kubectl rollout undo"

    response = client.post("/api/v1/recovery/plan", json=payload)

    assert response.status_code == 422


def test_safe_recovery_event_payloads_contain_only_identifiers_and_status(client):
    incident, resolution, execution, verification, _ = store_recovery_bundle()

    with capture_events() as bus:
        response = client.post(
            "/api/v1/recovery/plan",
            json=recovery_payload(
                incident.id,
                execution.execution_id,
                resolution.id,
                verification.verification_id,
            ),
        )

    assert response.status_code == 200
    assert len(bus.events) == 2
    serialized = " ".join(event.model_dump_json() for event in bus.events).lower()
    for forbidden in (
        "password",
        "credential",
        "authorization",
        "shell",
        "kubectl",
        "rollback command",
        "raw_observation",
    ):
        assert forbidden not in serialized
    assert bus.events[1].payload["outcome"] == (
        RecoveryPolicyOutcome.ELIGIBLE_FOR_FUTURE_EXECUTION.value
    )


def test_missing_recovery_plan_retrieval_is_explicit(client):
    response = client.get(f"/api/v1/incidents/{uuid4()}/recovery")

    assert response.status_code == 404
    assert response.json()["detail"] == "No recovery plan has been recorded."
