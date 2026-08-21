from datetime import UTC, datetime
from pathlib import Path

import pytest

from agents import RepositoryCodeIntelligenceAgent
from company_brain import (
    CodeAwareChunker,
    CodeIntelligenceStatus,
    InMemoryLexicalCodeIndex,
    LocalCodebaseIngestor,
    LocalRepository,
    RepositoryFilter,
    RepositoryIngestionPipeline,
)
from models import (
    Evidence,
    EvidenceKind,
    Incident,
    InvestigationResult,
    InvestigationStatus,
    Severity,
)
from services import LLMProviderError

FIXTURE = Path(__file__).parent / "fixtures" / "repository"
TEST_SECRET = "TEST_ONLY_SECRET_MUST_BE_REDACTED_123456789"
ENV_SECRET = "TEST_ONLY_ENV_SECRET_MUST_NEVER_BE_INDEXED"


def make_incident() -> Incident:
    return Incident(
        title="Order service timeout with OrderTimeoutError",
        description="The order lookup endpoint exceeded request_timeout_seconds.",
        service="order-api",
        environment="test",
        severity=Severity.HIGH,
        source="unit-test-boundary",
    )


def make_investigation(incident: Incident) -> InvestigationResult:
    evidence = Evidence(
        incident_id=incident.id,
        kind=EvidenceKind.LOG,
        source="test-boundary",
        producer="get_logs",
        summary="Observed OrderTimeoutError while calling /api/orders/42.",
        query={"tool_name": "get_logs"},
        is_raw=True,
        raw_observation={
            "error": "OrderTimeoutError",
            "endpoint": "/api/orders/42",
        },
    )
    return InvestigationResult(
        incident_id=incident.id,
        status=InvestigationStatus.COMPLETED,
        summary="Order requests exceeded the configured timeout.",
        evidence=[evidence],
        hypotheses=[],
        confidence=0.7,
        started_at=datetime.now(UTC),
    )


async def build_index():
    index = InMemoryLexicalCodeIndex()
    repository = LocalRepository(
        FIXTURE,
        identifier="test-fixture-repository",
        revision="test-revision",
    )
    report = await RepositoryIngestionPipeline(
        LocalCodebaseIngestor(), index
    ).run(repository)
    return index, report


@pytest.mark.asyncio
async def test_repository_discovery_filtering_and_multilanguage_ingestion():
    repository = LocalRepository(
        FIXTURE, identifier="fixture", revision="test-revision"
    )
    documents = [document async for document in repository.discover()]
    paths = {document.path for document in documents}
    languages = {document.language for document in documents}

    assert "backend/orders.py" in paths
    assert "frontend/order-client.ts" in paths
    assert "config/service.yaml" in paths
    assert "docs/runbook.md" in paths
    assert ".env" not in paths
    assert "node_modules/generated.js" not in paths
    assert "dist/bundle.js" not in paths
    assert "assets/blob.dat" not in paths
    assert {"python", "typescript", "yaml", "markdown"} <= languages
    assert repository.skipped_by_reason["secret_file"] == 1
    assert repository.skipped_by_reason["binary_content"] == 1


@pytest.mark.asyncio
async def test_secrets_are_excluded_or_redacted_before_indexing():
    repository = LocalRepository(
        FIXTURE, identifier="fixture", revision="test-revision"
    )
    documents = [document async for document in repository.discover()]
    all_content = "\n".join(document.content for document in documents)
    redaction_file = next(
        item for item in documents if item.path == "config/redaction_example.py"
    )

    assert TEST_SECRET not in all_content
    assert ENV_SECRET not in all_content
    assert "[REDACTED]" in redaction_file.content
    assert redaction_file.metadata["redacted"] is True


@pytest.mark.asyncio
async def test_large_files_are_excluded_by_configurable_limit(tmp_path):
    (tmp_path / "small.py").write_text("def useful():\n    return True\n")
    (tmp_path / "generated.txt").write_text("generated " * 200)
    repository = LocalRepository(
        tmp_path,
        identifier="size-filter-fixture",
        revision="test-revision",
        filter_rules=RepositoryFilter(max_file_bytes=100),
    )
    documents = [document async for document in repository.discover()]

    assert [document.path for document in documents] == ["small.py"]
    assert repository.skipped_by_reason["too_large"] == 1


@pytest.mark.asyncio
async def test_provenance_and_logical_line_ranges_are_preserved():
    repository = LocalRepository(
        FIXTURE, identifier="fixture", revision="test-revision"
    )
    documents = [document async for document in repository.discover()]
    orders = next(item for item in documents if item.path == "backend/orders.py")
    chunks = CodeAwareChunker(max_lines=30).chunk(orders)

    assert orders.source_uri == "repo://fixture/backend/orders.py"
    assert orders.revision == "test-revision"
    assert any(
        chunk.line_start == 4 and "class OrderTimeoutError" in chunk.content
        for chunk in chunks
    )
    assert any(
        chunk.line_start == 8 and "calculate_order_total" in chunk.content
        for chunk in chunks
    )
    assert all(chunk.line_end >= chunk.line_start for chunk in chunks)


@pytest.mark.asyncio
async def test_repository_is_indexed_and_retrieval_finds_actual_files():
    index, report = await build_index()
    incident = make_incident()
    investigation = make_investigation(incident)
    context = await index.retrieve_code(
        incident,
        investigation,
        "OrderTimeoutError request_timeout_seconds /api/orders",
        limit=10,
        repository_id="test-fixture-repository",
    )

    paths = {chunk.path for chunk in context.chunks}
    assert report.indexed_files >= 5
    assert report.indexed_chunks >= report.indexed_files
    assert index.is_indexed("test-fixture-repository")
    assert context.status == CodeIntelligenceStatus.COMPLETED
    assert "backend/orders.py" in paths
    assert paths <= {
        "TEST_FIXTURE_ONLY.md",
        "backend/orders.py",
        "config/redaction_example.py",
        "config/service.yaml",
        "docs/runbook.md",
        "frontend/order-client.ts",
    }
    assert all(chunk.source_uri.startswith("repo://") for chunk in context.chunks)


@pytest.mark.asyncio
async def test_nonexistent_file_is_never_returned():
    index, _ = await build_index()
    incident = make_incident()
    context = await index.retrieve_code(
        incident,
        make_investigation(incident),
        "backend/payment/service.py",
        repository_id="test-fixture-repository",
    )

    assert all(chunk.path != "backend/payment/service.py" for chunk in context.chunks)
    assert context.status == CodeIntelligenceStatus.NO_RELEVANT_CONTEXT


@pytest.mark.asyncio
async def test_code_intelligence_agent_returns_real_context():
    index, _ = await build_index()
    incident = make_incident()
    result = await RepositoryCodeIntelligenceAgent(index).retrieve_context(
        incident,
        make_investigation(incident),
        repository_id="test-fixture-repository",
        limit=8,
    )

    assert result.status == CodeIntelligenceStatus.COMPLETED
    assert result.chunks
    assert any(chunk.path == "backend/orders.py" for chunk in result.chunks)
    assert all(chunk.line_start >= 1 for chunk in result.chunks)
    assert all(chunk.reasons for chunk in result.chunks)


@pytest.mark.asyncio
async def test_no_relevant_result_has_explicit_state():
    index, _ = await build_index()
    incident = Incident(
        title="Xylophonium nebula flux",
        service="quantum-orchard",
        environment="test",
        severity=Severity.LOW,
        source="unit-test-boundary",
    )
    investigation = InvestigationResult(
        incident_id=incident.id,
        status=InvestigationStatus.INSUFFICIENT_EVIDENCE,
        summary="Zephyrite only",
        evidence=[],
        hypotheses=[],
        confidence=0,
        started_at=datetime.now(UTC),
    )
    result = await RepositoryCodeIntelligenceAgent(index).retrieve_context(
        incident,
        investigation,
        query="quasar xylophonium zephyrite",
        repository_id="test-fixture-repository",
    )

    assert result.status == CodeIntelligenceStatus.NO_RELEVANT_CONTEXT
    assert result.chunks == []
    assert result.summary == "No relevant code context found."


@pytest.mark.asyncio
async def test_llm_failure_falls_back_without_fake_context():
    class FailingLLM:
        async def generate_structured(self, **kwargs):
            raise LLMProviderError("test boundary failure")

    index, _ = await build_index()
    incident = make_incident()
    result = await RepositoryCodeIntelligenceAgent(
        index, FailingLLM()
    ).retrieve_context(
        incident,
        make_investigation(incident),
        repository_id="test-fixture-repository",
    )

    indexed_paths = index._snapshots["test-fixture-repository"].chunks.values()
    allowed_paths = {chunk.path for chunk in indexed_paths}
    assert result.status == CodeIntelligenceStatus.COMPLETED
    assert all(chunk.path in allowed_paths for chunk in result.chunks)
    assert any("LLM query planning failed safely" in item for item in result.errors)
