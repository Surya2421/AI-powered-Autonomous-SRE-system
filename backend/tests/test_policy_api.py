from uuid import UUID

from api.dependencies import resolution_repository
from models import (
    ActionCharacteristics,
    BlastRadius,
    Resolution,
    ResolutionActionType,
    ResolutionStatus,
    RiskLevel,
)


def create_incident(client, environment: str = "test") -> UUID:
    response = client.post(
        "/api/v1/incidents",
        json={
            "title": "Checkout timeout",
            "service": "checkout-api",
            "environment": environment,
            "severity": "high",
            "source": "policy-api-test",
        },
    )
    assert response.status_code == 201
    return UUID(response.json()["id"])


def store_resolution(
    incident_id: UUID,
    *,
    environment: str = "test",
    risk_level: RiskLevel = RiskLevel.LOW,
    known: bool = True,
) -> None:
    prerequisites = ["Confirm the current timeout value."]
    rollback = ["Preserve the previous timeout value."]
    characteristics = (
        ActionCharacteristics(
            action_type=ResolutionActionType.CONFIGURATION_CHANGE,
            target_service="checkout-api",
            environment=environment,
            destructive=False,
            reversible=True,
            blast_radius=BlastRadius.SINGLE_SERVICE,
            prerequisites=prerequisites,
            rollback_considerations=rollback,
        )
        if known
        else ActionCharacteristics()
    )
    resolution_repository._items[incident_id] = Resolution(
        incident_id=incident_id,
        resolution_status=ResolutionStatus.PROPOSED,
        proposed_action="Align the checkout timeout with the validated latency budget.",
        rationale="The validated diagnosis supports the proposal.",
        confidence=0.82,
        expected_outcome="Timeout failures should decrease.",
        risk_level=risk_level,
        action_characteristics=characteristics,
        prerequisites=prerequisites,
        rollback_considerations=rollback,
    )


def test_policy_evaluate_missing_incident_returns_404(client):
    response = client.post(
        "/api/v1/policy/evaluate",
        json={"incident_id": "00000000-0000-0000-0000-000000000001"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Incident not found"


def test_policy_evaluate_without_resolution_returns_409(client):
    incident_id = create_incident(client)

    response = client.post(
        "/api/v1/policy/evaluate", json={"incident_id": str(incident_id)}
    )

    assert response.status_code == 409
    assert "stored resolution proposal" in response.json()["detail"]


def test_policy_evaluate_stores_and_retrieves_decision(client):
    incident_id = create_incident(client)
    store_resolution(incident_id)

    evaluated = client.post(
        "/api/v1/policy/evaluate", json={"incident_id": str(incident_id)}
    )

    assert evaluated.status_code == 200
    body = evaluated.json()
    assert body["outcome"] == "auto_allowed"
    assert body["requires_human_approval"] is False
    assert body["forbidden"] is False
    assert body["matched_rule"] == "low-risk-reversible-nonproduction"
    assert "execution" not in body
    assert "approval_record" not in body

    retrieved = client.get(f"/api/v1/incidents/{incident_id}/policy")
    assert retrieved.status_code == 200
    assert retrieved.json() == body


def test_policy_api_unknown_characteristics_are_forbidden(client):
    incident_id = create_incident(client)
    store_resolution(incident_id, known=False)

    response = client.post(
        "/api/v1/policy/evaluate", json={"incident_id": str(incident_id)}
    )

    assert response.status_code == 200
    assert response.json()["outcome"] == "forbidden"
    assert response.json()["matched_rule"] == "fail-closed-unclassified"


def test_missing_policy_decision_is_explicit(client):
    response = client.get(
        "/api/v1/incidents/00000000-0000-0000-0000-000000000001/policy"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "No policy gate decision has been evaluated."
