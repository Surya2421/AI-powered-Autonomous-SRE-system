from __future__ import annotations

from contextlib import contextmanager
from uuid import UUID, uuid4

from agents import DeterministicPostExecutionVerificationAgent
from api.dependencies import VerificationRuntime, execution_repository, get_verification_runtime
from api.main import app
from models import ExecutionStatus
from tests.test_execution_api import execution_payload, store_bundle
from tests.test_policy_api import create_incident
from tests.test_verification import healthy_tools, observation


def criteria_payload() -> dict:
    return {
        "service": "checkout-api",
        "environment": "test",
        "expected_health_state": "healthy",
        "minimum_availability": 0.99,
        "maximum_error_rate": 0.01,
        "maximum_latency_ms": 250,
        "expected_outcome": "The service would return to a healthy state.",
        "required_evidence_types": ["service_health", "metrics"],
    }


def verification_payload(incident_id, execution_id, resolution_id) -> dict:
    return {
        "incident_id": str(incident_id),
        "execution_id": str(execution_id),
        "resolution_id": str(resolution_id),
        "criteria": criteria_payload(),
    }


def create_stored_execution(client, incident_id, *, key="verification-execution-001"):
    policy, resolution, _ = store_bundle(incident_id)
    response = client.post(
        "/api/v1/execution/run",
        json=execution_payload(
            incident_id,
            resolution.id,
            policy.id,
            idempotency_key=key,
        ),
    )
    assert response.status_code == 200
    return response.json(), resolution


@contextmanager
def verification_tools(tools):
    previous = app.dependency_overrides.get(get_verification_runtime)
    app.dependency_overrides[get_verification_runtime] = lambda: VerificationRuntime(
        agent=DeterministicPostExecutionVerificationAgent(tools),
        available=True,
        unavailable_reasons=(),
    )
    try:
        yield
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_verification_runtime, None)
        else:
            app.dependency_overrides[get_verification_runtime] = previous


def test_verification_missing_incident_returns_404(client):
    response = client.post(
        "/api/v1/verification/run",
        json=verification_payload(uuid4(), uuid4(), uuid4()),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Incident not found"


def test_verification_missing_execution_returns_404(client):
    incident_id = create_incident(client)

    response = client.post(
        "/api/v1/verification/run",
        json=verification_payload(incident_id, uuid4(), uuid4()),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Execution not found"


def test_unconfigured_read_tools_return_503(client):
    incident_id = create_incident(client)
    execution, resolution = create_stored_execution(client, incident_id)

    response = client.post(
        "/api/v1/verification/run",
        json=verification_payload(
            incident_id, execution["execution_id"], resolution.id
        ),
    )

    assert response.status_code == 503
    assert "observability" in response.json()["detail"]


def test_healthy_fresh_evidence_recovers_and_persists(client):
    incident_id = create_incident(client)
    execution, resolution = create_stored_execution(client, incident_id)

    with verification_tools(healthy_tools()):
        response = client.post(
            "/api/v1/verification/run",
            json=verification_payload(
                incident_id, execution["execution_id"], resolution.id
            ),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "recovered"
    assert body["execution_id"] == execution["execution_id"]
    assert body["confidence"] >= 0.7
    assert body["verifier_type"] == "deterministic-read-only"
    assert body["evidence"]

    fetched = client.get(f"/api/v1/incidents/{incident_id}/verification")
    assert fetched.status_code == 200
    assert fetched.json() == body


def test_unhealthy_evidence_returns_not_recovered(client):
    incident_id = create_incident(client)
    execution, resolution = create_stored_execution(client, incident_id)
    tools = healthy_tools()
    tools.results["get_service_health"] = observation(
        "get_service_health", {"status": "unhealthy"}
    )
    tools.results["get_metrics"] = observation(
        "get_metrics",
        {"availability": 0.5, "error_rate": 0.4, "latency_ms": 5000},
    )

    with verification_tools(tools):
        response = client.post(
            "/api/v1/verification/run",
            json=verification_payload(
                incident_id, execution["execution_id"], resolution.id
            ),
        )

    assert response.status_code == 200
    assert response.json()["status"] == "not_recovered"


def test_wrong_resolution_relationship_returns_409(client):
    incident_id = create_incident(client)
    execution, _ = create_stored_execution(client, incident_id)

    with verification_tools(healthy_tools()):
        response = client.post(
            "/api/v1/verification/run",
            json=verification_payload(incident_id, execution["execution_id"], uuid4()),
        )

    assert response.status_code == 409


def test_stale_execution_attempt_returns_409(client):
    incident_id = create_incident(client)
    first, resolution = create_stored_execution(
        client, incident_id, key="verification-first-001"
    )
    second = client.post(
        "/api/v1/execution/run",
        json=execution_payload(
            incident_id,
            resolution.id,
            UUID(first["policy_decision_id"]),
            idempotency_key="verification-second-002",
        ),
    )
    assert second.status_code == 200

    with verification_tools(healthy_tools()):
        response = client.post(
            "/api/v1/verification/run",
            json=verification_payload(
                incident_id, first["execution_id"], resolution.id
            ),
        )

    assert response.status_code == 409
    assert "not the current" in response.json()["detail"]


def test_idempotent_replay_resolves_stored_original_execution(client):
    incident_id = create_incident(client)
    execution, resolution = create_stored_execution(client, incident_id)
    policy_id = execution["policy_decision_id"]
    replay = client.post(
        "/api/v1/execution/run",
        json=execution_payload(
            incident_id,
            resolution.id,
            UUID(policy_id),
            idempotency_key="verification-execution-001",
        ),
    )
    assert replay.json()["execution_status"] == "idempotent_replay"
    assert replay.json()["execution_id"] == execution["execution_id"]

    with verification_tools(healthy_tools()):
        verified = client.post(
            "/api/v1/verification/run",
            json=verification_payload(
                incident_id, replay.json()["execution_id"], resolution.id
            ),
        )

    assert verified.status_code == 200
    assert verified.json()["status"] == "recovered"


def test_running_execution_is_not_eligible(client):
    incident_id = create_incident(client)
    execution, resolution = create_stored_execution(client, incident_id)
    execution_id = UUID(execution["execution_id"])
    record = execution_repository._items[execution_id]
    execution_repository._items[execution_id] = record.model_copy(
        update={
            "result": record.result.model_copy(
                update={"execution_status": ExecutionStatus.RUNNING}
            )
        }
    )

    with verification_tools(healthy_tools()):
        response = client.post(
            "/api/v1/verification/run",
            json=verification_payload(incident_id, execution_id, resolution.id),
        )

    assert response.status_code == 409
    assert "not eligible" in response.json()["detail"]


def test_unsupported_criteria_and_extra_execution_payload_are_422(client):
    incident_id = create_incident(client)
    execution, resolution = create_stored_execution(client, incident_id)
    payload = verification_payload(
        incident_id, execution["execution_id"], resolution.id
    )
    payload["criteria"]["shell_check"] = "curl service"
    payload["execution_result"] = execution

    response = client.post("/api/v1/verification/run", json=payload)

    assert response.status_code == 422


def test_missing_verification_retrieval_is_explicit(client):
    incident_id = create_incident(client)

    response = client.get(f"/api/v1/incidents/{incident_id}/verification")

    assert response.status_code == 404
    assert response.json()["detail"] == "No verification has been recorded."
