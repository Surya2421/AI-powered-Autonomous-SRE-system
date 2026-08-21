from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from agents import RepositoryCodeIntelligenceAgent
from api.dependencies import (
    CompanyBrainRuntime,
    get_company_brain_runtime,
    investigation_repository,
)
from api.main import app
from company_brain import (
    InMemoryLexicalCodeIndex,
    LocalCodebaseIngestor,
    RepositoryIngestionPipeline,
)
from models import (
    Evidence,
    EvidenceKind,
    InvestigationResult,
    InvestigationStatus,
)

FIXTURE = Path(__file__).parent / "fixtures" / "repository"


def make_runtime(allowed_roots: tuple[Path, ...]) -> CompanyBrainRuntime:
    index = InMemoryLexicalCodeIndex()
    return CompanyBrainRuntime(
        index=index,
        pipeline=RepositoryIngestionPipeline(LocalCodebaseIngestor(), index),
        agent=RepositoryCodeIntelligenceAgent(index),
        allowed_roots=allowed_roots,
        max_file_bytes=1_000_000,
    )


def test_repository_indexing_requires_an_explicit_allowed_root(client):
    app.dependency_overrides[get_company_brain_runtime] = lambda: make_runtime(())
    try:
        response = client.post(
            "/api/v1/company-brain/repositories/index",
            json={"path": str(FIXTURE)},
        )
        assert response.status_code == 503
        assert "No repository roots are allowed" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_repository_outside_allowed_root_is_rejected(client, tmp_path):
    runtime = make_runtime((tmp_path.resolve(),))
    app.dependency_overrides[get_company_brain_runtime] = lambda: runtime
    try:
        response = client.post(
            "/api/v1/company-brain/repositories/index",
            json={"path": str(FIXTURE)},
        )
        assert response.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_code_intelligence_requires_an_indexed_repository(client):
    created = client.post(
        "/api/v1/incidents",
        json={
            "title": "OrderTimeoutError",
            "service": "order-api",
            "environment": "test",
            "severity": "high",
            "source": "api-test-boundary",
        },
    )
    incident_id = UUID(created.json()["id"])
    investigation_repository._items[incident_id] = InvestigationResult(
        incident_id=incident_id,
        status=InvestigationStatus.COMPLETED,
        summary="OrderTimeoutError observed.",
        evidence=[],
        hypotheses=[],
        confidence=0.5,
        started_at=datetime.now(UTC),
    )

    response = client.post(
        "/api/v1/code-intelligence/run",
        json={"incident_id": str(incident_id)},
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "The requested repository has not been indexed."


def test_api_indexes_allowed_fixture_and_runs_real_retrieval(client):
    runtime = make_runtime((FIXTURE.parent.resolve(),))
    app.dependency_overrides[get_company_brain_runtime] = lambda: runtime
    try:
        indexed = client.post(
            "/api/v1/company-brain/repositories/index",
            json={
                "path": str(FIXTURE),
                "repository_id": "api-test-fixture",
                "revision": "api-test-revision",
            },
        )
        assert indexed.status_code == 200
        assert indexed.json()["indexed_chunks"] > 0

        created = client.post(
            "/api/v1/incidents",
            json={
                "title": "OrderTimeoutError at order endpoint",
                "service": "order-api",
                "environment": "test",
                "severity": "high",
                "source": "api-test-boundary",
            },
        )
        incident_id = UUID(created.json()["id"])
        evidence = Evidence(
            incident_id=incident_id,
            kind=EvidenceKind.LOG,
            source="api-test-boundary",
            producer="get_logs",
            summary="OrderTimeoutError from /api/orders/42",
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

        executed = client.post(
            "/api/v1/code-intelligence/run",
            json={
                "incident_id": str(incident_id),
                "repository_id": "api-test-fixture",
            },
        )
        assert executed.status_code == 200
        assert executed.json()["status"] == "completed"
        assert any(
            item["path"] == "backend/orders.py"
            for item in executed.json()["chunks"]
        )

        retrieved = client.get(
            f"/api/v1/incidents/{incident_id}/code-intelligence"
        )
        assert retrieved.status_code == 200
        assert retrieved.json()["repository_id"] == "api-test-fixture"
    finally:
        app.dependency_overrides.clear()


def test_missing_code_intelligence_result_is_explicit(client):
    response = client.get(
        "/api/v1/incidents/00000000-0000-0000-0000-000000000001/code-intelligence"
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "No code intelligence result."
