import json
from datetime import UTC, datetime
from uuid import UUID

from agents import EvidenceGroundedResolutionAgent
from api.dependencies import (
    ResolutionRuntime,
    code_context_repository,
    diagnosis_repository,
    get_resolution_runtime,
    investigation_repository,
)
from api.main import app
from company_brain import (
    CodeIntelligenceStatus,
    RetrievedChunk,
    RetrievedContext,
)
from models import (
    CodeReference,
    Diagnosis,
    DiagnosisStatus,
    Evidence,
    EvidenceKind,
    InvestigationResult,
    InvestigationStatus,
)


class ApiResolutionLLM:
    async def generate_structured(
        self, *, system_prompt, messages, response_model, metadata=None
    ):
        payload = json.loads(messages[0]["content"])
        evidence_id = payload["allowed_evidence_ids"][0]
        chunk_id = payload["allowed_code_chunk_ids"][0]
        return response_model.model_validate(
            {
                "resolution_status": "proposed",
                "proposed_action": (
                    "Review the local timeout against the approved upstream latency "
                    "budget before any separately authorized configuration change."
                ),
                "rationale": (
                    "The diagnosis and retrieved configuration support a timeout mismatch."
                ),
                "confidence": 0.8,
                "supporting_evidence_ids": [evidence_id],
                "supporting_code_chunk_ids": [chunk_id],
                "expected_outcome": (
                    "An approved aligned timeout should reduce local timeout failures."
                ),
                "risk_level": "medium",
                "action_characteristics": {
                    "action_type": "configuration_change",
                    "target_service": payload["incident"]["service"],
                    "environment": payload["incident"]["environment"],
                    "destructive": False,
                    "reversible": True,
                    "blast_radius": "single_service",
                    "prerequisites": ["Obtain service-owner review."],
                    "rollback_considerations": [
                        "Preserve the previous timeout value for approved rollback."
                    ],
                },
                "prerequisites": ["Obtain service-owner review."],
                "assumptions": [
                    "The retrieved configuration matches the deployed revision."
                ],
                "missing_information": [],
                "rollback_considerations": [
                    "Preserve the previous timeout value for approved rollback."
                ],
            }
        )


def create_incident(client) -> UUID:
    response = client.post(
        "/api/v1/incidents",
        json={
            "title": "OrderTimeoutError",
            "service": "order-api",
            "environment": "test",
            "severity": "high",
            "source": "resolution-api-test-boundary",
        },
    )
    return UUID(response.json()["id"])


def store_investigation(incident_id: UUID) -> Evidence:
    evidence = Evidence(
        incident_id=incident_id,
        kind=EvidenceKind.LOG,
        source="resolution-api-test-boundary",
        producer="get_logs",
        summary="OrderTimeoutError observed.",
        query={"tool_name": "get_logs"},
        is_raw=True,
        raw_observation={"error": "OrderTimeoutError"},
    )
    investigation_repository._items[incident_id] = InvestigationResult(
        incident_id=incident_id,
        status=InvestigationStatus.COMPLETED,
        summary="Order timeout observed.",
        evidence=[evidence],
        hypotheses=[],
        confidence=0.7,
        started_at=datetime.now(UTC),
    )
    return evidence


def store_context(incident_id: UUID) -> RetrievedChunk:
    chunk = RetrievedChunk(
        chunk_id="resolution-api-test-chunk",
        repository_id="resolution-api-test-repository",
        revision="test-revision",
        path="config/service.yaml",
        language="yaml",
        content="request_timeout_seconds: 15",
        source_uri=(
            "repo://resolution-api-test-repository/config/service.yaml"
        ),
        line_start=2,
        line_end=3,
        ingested_at=datetime.now(UTC),
        relevance=3.0,
        reasons=["Content matched: timeout"],
    )
    code_context_repository._items[incident_id] = RetrievedContext(
        status=CodeIntelligenceStatus.COMPLETED,
        repository_id="resolution-api-test-repository",
        revision="test-revision",
        queries=["OrderTimeoutError timeout"],
        chunks=[chunk],
        summary="Retrieved one chunk.",
    )
    return chunk


def store_diagnosis(
    incident_id: UUID, evidence: Evidence, chunk: RetrievedChunk
) -> None:
    diagnosis_repository._items[incident_id] = Diagnosis(
        incident_id=incident_id,
        diagnosis_status=DiagnosisStatus.DIAGNOSED,
        root_cause="The local timeout is shorter than supported upstream latency.",
        confidence=0.8,
        supporting_evidence_ids=[evidence.id],
        relevant_code_references=[
            CodeReference(
                chunk_id=chunk.chunk_id,
                repository_id=chunk.repository_id,
                revision=chunk.revision,
                path=chunk.path,
                line_start=chunk.line_start,
                line_end=chunk.line_end,
                source_uri=chunk.source_uri,
            )
        ],
        reasoning_summary="Evidence and configuration support a timeout mismatch.",
    )


def store_all_prerequisites(incident_id: UUID) -> None:
    evidence = store_investigation(incident_id)
    chunk = store_context(incident_id)
    store_diagnosis(incident_id, evidence, chunk)


def test_resolution_missing_incident_returns_404(client):
    response = client.post(
        "/api/v1/resolution/run",
        json={"incident_id": "00000000-0000-0000-0000-000000000001"},
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Incident not found"


def test_resolution_without_investigation_returns_409(client):
    incident_id = create_incident(client)
    response = client.post(
        "/api/v1/resolution/run", json={"incident_id": str(incident_id)}
    )
    assert response.status_code == 409
    assert "investigation" in response.json()["detail"]


def test_resolution_without_diagnosis_returns_409(client):
    incident_id = create_incident(client)
    store_investigation(incident_id)
    store_context(incident_id)
    response = client.post(
        "/api/v1/resolution/run", json={"incident_id": str(incident_id)}
    )
    assert response.status_code == 409
    assert "diagnosis" in response.json()["detail"]


def test_unconfigured_resolution_provider_returns_explicit_503(client):
    incident_id = create_incident(client)
    store_all_prerequisites(incident_id)
    response = client.post(
        "/api/v1/resolution/run", json={"incident_id": str(incident_id)}
    )
    assert response.status_code == 503
    assert response.json()["detail"]["message"] == (
        "Resolution dependencies are unavailable."
    )


def test_api_runs_stores_and_retrieves_validated_resolution(client):
    incident_id = create_incident(client)
    store_all_prerequisites(incident_id)
    runtime = ResolutionRuntime(
        agent=EvidenceGroundedResolutionAgent(ApiResolutionLLM()),
        available=True,
        unavailable_reasons=(),
    )
    app.dependency_overrides[get_resolution_runtime] = lambda: runtime
    try:
        executed = client.post(
            "/api/v1/resolution/run",
            json={"incident_id": str(incident_id)},
        )
        assert executed.status_code == 200
        body = executed.json()
        assert body["resolution_status"] == "proposed"
        assert body["supporting_evidence_ids"]
        assert body["supporting_code_references"][0]["path"] == (
            "config/service.yaml"
        )
        assert "parameters" not in body
        assert "execution" not in body

        retrieved = client.get(
            f"/api/v1/incidents/{incident_id}/resolution"
        )
        assert retrieved.status_code == 200
        assert retrieved.json() == body
    finally:
        app.dependency_overrides.clear()


def test_missing_resolution_result_is_explicit(client):
    response = client.get(
        "/api/v1/incidents/00000000-0000-0000-0000-000000000001/resolution"
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "No resolution has been proposed."
