from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from api.dependencies import (
    approval_repository,
    policy_gate_repository,
    resolution_repository,
)
from models import RiskLevel
from policies import ResolutionPolicyGate
from tests.test_policy_api import create_incident
from tests.test_policy_gate import make_incident, make_resolution


def store_policy_bundle(
    incident_id: UUID,
    *,
    risk_level: RiskLevel = RiskLevel.HIGH,
    destructive: bool = False,
):
    incident = make_incident()
    incident.id = incident_id
    resolution = make_resolution(
        incident,
        risk_level=risk_level,
        destructive=destructive,
    )
    policy = ResolutionPolicyGate().evaluate(incident, resolution)
    resolution_repository._items[incident_id] = resolution
    policy_gate_repository._items[incident_id] = policy
    return policy, resolution


def request_payload(incident_id: UUID, policy_id: UUID) -> dict[str, str]:
    return {
        "incident_id": str(incident_id),
        "policy_decision_id": str(policy_id),
    }


def decision_payload(decision: str) -> dict[str, str]:
    return {
        "decision": decision,
        "approver_identity": "surya-prototype-reviewer",
        "reason": "Reviewed this exact proposal and its rollback considerations.",
    }


def test_approval_request_missing_incident_returns_404(client):
    response = client.post(
        "/api/v1/approvals",
        json=request_payload(
            UUID("00000000-0000-0000-0000-000000000001"), uuid4()
        ),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Incident not found"


def test_approval_request_missing_policy_returns_404(client):
    incident_id = create_incident(client)

    response = client.post(
        "/api/v1/approvals", json=request_payload(incident_id, uuid4())
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Policy decision not found"


def test_auto_allowed_policy_returns_approval_not_required(client):
    incident_id = create_incident(client)
    policy, _ = store_policy_bundle(incident_id, risk_level=RiskLevel.LOW)

    response = client.post(
        "/api/v1/approvals", json=request_payload(incident_id, policy.id)
    )

    assert response.status_code == 409
    assert "not required" in response.json()["detail"]


def test_forbidden_policy_cannot_create_approval(client):
    incident_id = create_incident(client)
    policy, _ = store_policy_bundle(incident_id, destructive=True)

    response = client.post(
        "/api/v1/approvals", json=request_payload(incident_id, policy.id)
    )

    assert response.status_code == 403
    assert "cannot override" in response.json()["detail"]


def test_mismatched_policy_decision_id_returns_422(client):
    incident_id = create_incident(client)
    store_policy_bundle(incident_id)

    response = client.post(
        "/api/v1/approvals", json=request_payload(incident_id, uuid4())
    )

    assert response.status_code == 422


def test_requires_approval_creates_pending_and_retrieves_by_incident(client):
    incident_id = create_incident(client)
    policy, _ = store_policy_bundle(incident_id)

    created = client.post(
        "/api/v1/approvals", json=request_payload(incident_id, policy.id)
    )

    assert created.status_code == 201
    body = created.json()
    assert body["approval_status"] == "pending"
    assert body["policy_decision_id"] == str(policy.id)
    assert body["identity_assurance"] == "prototype_unverified"
    assert len(body["proposal_fingerprint"]) == 64
    assert "execution" not in body

    retrieved = client.get(f"/api/v1/incidents/{incident_id}/approval")
    assert retrieved.status_code == 200
    assert retrieved.json() == body


def test_approve_pending_approval_and_repeated_reject_fails(client):
    incident_id = create_incident(client)
    policy, _ = store_policy_bundle(incident_id)
    pending = client.post(
        "/api/v1/approvals", json=request_payload(incident_id, policy.id)
    ).json()

    approved = client.post(
        f"/api/v1/approvals/{pending['approval_id']}/decision",
        json=decision_payload("approve"),
    )

    assert approved.status_code == 200
    assert approved.json()["approval_status"] == "approved"
    assert approved.json()["approver_identity"] == "surya-prototype-reviewer"

    repeated = client.post(
        f"/api/v1/approvals/{pending['approval_id']}/decision",
        json=decision_payload("reject"),
    )
    assert repeated.status_code == 409
    assert "only pending" in repeated.json()["detail"]


def test_reject_pending_approval_and_repeated_approve_fails(client):
    incident_id = create_incident(client)
    policy, _ = store_policy_bundle(incident_id)
    pending = client.post(
        "/api/v1/approvals", json=request_payload(incident_id, policy.id)
    ).json()

    rejected = client.post(
        f"/api/v1/approvals/{pending['approval_id']}/decision",
        json=decision_payload("reject"),
    )

    assert rejected.status_code == 200
    assert rejected.json()["approval_status"] == "rejected"

    repeated = client.post(
        f"/api/v1/approvals/{pending['approval_id']}/decision",
        json=decision_payload("approve"),
    )
    assert repeated.status_code == 409


def test_expired_approval_becomes_expired_and_cannot_be_approved(client):
    incident_id = create_incident(client)
    policy, _ = store_policy_bundle(incident_id)
    pending = client.post(
        "/api/v1/approvals", json=request_payload(incident_id, policy.id)
    ).json()
    approval_id = UUID(pending["approval_id"])
    current = approval_repository._items[approval_id]
    approval_repository._items[approval_id] = current.model_copy(
        update={"expires_at": datetime.now(UTC) - timedelta(seconds=1)}
    )

    response = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json=decision_payload("approve"),
    )

    assert response.status_code == 409
    fetched = client.get(f"/api/v1/incidents/{incident_id}/approval")
    assert fetched.json()["approval_status"] == "expired"


def test_changed_proposal_invalidates_approval_before_decision(client):
    incident_id = create_incident(client)
    policy, resolution = store_policy_bundle(incident_id)
    pending = client.post(
        "/api/v1/approvals", json=request_payload(incident_id, policy.id)
    ).json()
    resolution_repository._items[incident_id] = resolution.model_copy(
        update={"proposed_action": "A changed proposal."}
    )

    response = client.post(
        f"/api/v1/approvals/{pending['approval_id']}/decision",
        json=decision_payload("approve"),
    )

    assert response.status_code == 409
    fetched = client.get(f"/api/v1/incidents/{incident_id}/approval")
    assert fetched.json()["approval_status"] == "invalidated"


def test_superseded_policy_decision_invalidates_approval(client):
    incident_id = create_incident(client)
    policy, _ = store_policy_bundle(incident_id)
    pending = client.post(
        "/api/v1/approvals", json=request_payload(incident_id, policy.id)
    ).json()
    policy_gate_repository._items[incident_id] = policy.model_copy(
        update={"id": uuid4()}
    )

    response = client.post(
        f"/api/v1/approvals/{pending['approval_id']}/decision",
        json=decision_payload("approve"),
    )

    assert response.status_code == 409
    fetched = client.get(f"/api/v1/incidents/{incident_id}/approval")
    assert fetched.json()["approval_status"] == "invalidated"


def test_missing_approval_retrieval_is_explicit(client):
    incident_id = create_incident(client)

    response = client.get(f"/api/v1/incidents/{incident_id}/approval")

    assert response.status_code == 404
    assert response.json()["detail"] == "No human approval has been requested."
