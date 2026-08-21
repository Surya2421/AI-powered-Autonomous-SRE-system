import json
from datetime import UTC, datetime
from uuid import UUID

from agents import EvidenceGroundedDiagnosisAgent
from api.dependencies import (
    DiagnosisRuntime,
    code_context_repository,
    get_diagnosis_runtime,
    investigation_repository,
)
from api.main import app
from company_brain import (
    CodeIntelligenceStatus,
    RetrievedChunk,
    RetrievedContext,
)
from models import (
    Evidence,
    EvidenceKind,
    InvestigationResult,
    InvestigationStatus,
)


class ApiDiagnosisLLM:
    async def generate_structured(
        self, *, system_prompt, messages, response_model, metadata=None
    ):
        payload = json.loads(messages[0]["content"])
        evidence_id = payload["allowed_evidence_ids"][0]
        chunk_id = payload["allowed_code_chunk_ids"][0]
        return response_model.model_validate(
            {
                "diagnosis_status": "diagnosed",
                "root_cause": "Order timeout configuration matches the observed error.",
                "confidence": 0.8,
                "supporting_evidence_ids": [evidence_id],
                "relevant_code_chunk_ids": [chunk_id],
                "observed_facts": [
                    {
                        "statement": "OrderTimeoutError was observed.",
                        "evidence_ids": [evidence_id],
                        "code_chunk_ids": [chunk_id],
                    }
                ],
                "alternatives": [],
                "missing_evidence": [],
                "reasoning_summary": "Evidence and retrieved configuration align.",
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
            "source": "diagnosis-api-test-boundary",
        },
    )
    return UUID(response.json()["id"])


def store_prerequisites(incident_id: UUID) -> None:
    evidence = Evidence(
        incident_id=incident_id,
        kind=EvidenceKind.LOG,
        source="diagnosis-api-test-boundary",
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
    code_context_repository._items[incident_id] = RetrievedContext(
        status=CodeIntelligenceStatus.COMPLETED,
        repository_id="diagnosis-api-test-repository",
        revision="test-revision",
        queries=["OrderTimeoutError timeout"],
        chunks=[
            RetrievedChunk(
                chunk_id="diagnosis-api-test-chunk",
                repository_id="diagnosis-api-test-repository",
                revision="test-revision",
                path="config/service.yaml",
                language="yaml",
                content="request_timeout_seconds: 15",
                source_uri=(
                    "repo://diagnosis-api-test-repository/config/service.yaml"
                ),
                line_start=2,
                line_end=3,
                ingested_at=datetime.now(UTC),
                relevance=3.0,
                reasons=["Content matched: timeout"],
            )
        ],
        summary="Retrieved one chunk.",
    )


def test_diagnosis_requires_investigation_and_code_context(client):
    incident_id = create_incident(client)
    no_investigation = client.post(
        "/api/v1/diagnosis/run", json={"incident_id": str(incident_id)}
    )
    assert no_investigation.status_code == 409
    assert "investigation" in no_investigation.json()["detail"]

    investigation_repository._items[incident_id] = InvestigationResult(
        incident_id=incident_id,
        status=InvestigationStatus.INSUFFICIENT_EVIDENCE,
        summary="No usable evidence.",
        evidence=[],
        hypotheses=[],
        confidence=0,
        started_at=datetime.now(UTC),
    )
    no_context = client.post(
        "/api/v1/diagnosis/run", json={"incident_id": str(incident_id)}
    )
    assert no_context.status_code == 409
    assert "Code Intelligence" in no_context.json()["detail"]


def test_unconfigured_diagnosis_provider_returns_explicit_503(client):
    incident_id = create_incident(client)
    store_prerequisites(incident_id)
    response = client.post(
        "/api/v1/diagnosis/run", json={"incident_id": str(incident_id)}
    )
    assert response.status_code == 503
    assert response.json()["detail"]["message"] == (
        "Diagnosis dependencies are unavailable."
    )


def test_api_runs_and_retrieves_real_validated_diagnosis(client):
    incident_id = create_incident(client)
    store_prerequisites(incident_id)
    runtime = DiagnosisRuntime(
        agent=EvidenceGroundedDiagnosisAgent(ApiDiagnosisLLM()),
        available=True,
        unavailable_reasons=(),
    )
    app.dependency_overrides[get_diagnosis_runtime] = lambda: runtime
    try:
        executed = client.post(
            "/api/v1/diagnosis/run", json={"incident_id": str(incident_id)}
        )
        assert executed.status_code == 200
        body = executed.json()
        assert body["diagnosis_status"] == "diagnosed"
        assert body["supporting_evidence_ids"]
        assert body["relevant_code_references"][0]["path"] == (
            "config/service.yaml"
        )

        retrieved = client.get(
            f"/api/v1/incidents/{incident_id}/diagnosis"
        )
        assert retrieved.status_code == 200
        assert retrieved.json() == body
    finally:
        app.dependency_overrides.clear()


def test_missing_diagnosis_result_is_explicit(client):
    response = client.get(
        "/api/v1/incidents/00000000-0000-0000-0000-000000000001/diagnosis"
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "No diagnosis has been run."
