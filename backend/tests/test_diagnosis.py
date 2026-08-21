from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from agents import EvidenceGroundedDiagnosisAgent
from company_brain import (
    CodeIntelligenceStatus,
    RetrievedChunk,
    RetrievedContext,
)
from models import (
    Diagnosis,
    DiagnosisStatus,
    Evidence,
    EvidenceKind,
    Incident,
    InvestigationResult,
    InvestigationStatus,
    Severity,
)
from orchestration import DiagnosticGraph
from services import LLMResponseValidationError


class DeterministicDiagnosisLLM:
    def __init__(self, mode: str = "valid") -> None:
        self.mode = mode
        self.calls = 0

    async def generate_structured(
        self, *, system_prompt, messages, response_model, metadata=None
    ):
        self.calls += 1
        payload = json.loads(messages[0]["content"])
        evidence_id = payload["allowed_evidence_ids"][0]
        chunk_id = payload["allowed_code_chunk_ids"][0]
        response = {
            "diagnosis_status": "diagnosed",
            "root_cause": (
                "Order requests exceed the configured provider timeout."
            ),
            "confidence": 0.82,
            "supporting_evidence_ids": [evidence_id],
            "relevant_code_chunk_ids": [chunk_id],
            "observed_facts": [
                {
                    "statement": "OrderTimeoutError was observed.",
                    "evidence_ids": [evidence_id],
                    "code_chunk_ids": [chunk_id],
                }
            ],
            "alternatives": [
                {
                    "hypothesis": "The upstream order provider is unavailable.",
                    "supporting_evidence_ids": [evidence_id],
                    "confidence": 0.35,
                    "why_less_likely": (
                        "The retrieved configuration directly supports a timeout."
                    ),
                }
            ],
            "missing_evidence": ["Upstream provider latency trace is unavailable."],
            "reasoning_summary": (
                "The observed error and retrieved timeout configuration align."
            ),
        }
        if self.mode == "unknown_evidence":
            response["supporting_evidence_ids"] = [str(uuid4())]
        elif self.mode == "unknown_code":
            response["relevant_code_chunk_ids"] = ["missing-chunk"]
        elif self.mode == "invalid_confidence":
            response["confidence"] = 1.2
        elif self.mode == "invalid_alternative":
            response["alternatives"][0]["supporting_evidence_ids"] = [
                str(uuid4())
            ]
        elif self.mode == "empty_root":
            response["root_cause"] = ""
        elif self.mode == "insufficient":
            response = {
                "diagnosis_status": "insufficient_evidence",
                "root_cause": None,
                "confidence": 0.2,
                "supporting_evidence_ids": [],
                "relevant_code_chunk_ids": [],
                "observed_facts": [],
                "alternatives": [],
                "missing_evidence": [
                    "A correlated service metric is required."
                ],
                "reasoning_summary": (
                    "The supplied evidence does not support one reliable cause."
                ),
            }
        return response_model.model_validate(response)


class FailingDiagnosisLLM:
    async def generate_structured(self, **kwargs):
        raise LLMResponseValidationError("test boundary invalid structured output")


def make_inputs():
    incident = Incident(
        title="OrderTimeoutError in order API",
        service="order-api",
        environment="test",
        severity=Severity.HIGH,
        source="diagnosis-test-boundary",
    )
    evidence = Evidence(
        incident_id=incident.id,
        kind=EvidenceKind.LOG,
        source="diagnosis-test-boundary",
        producer="get_logs",
        summary="OrderTimeoutError occurred for /api/orders/42.",
        query={"tool_name": "get_logs"},
        is_raw=True,
        raw_observation={"error": "OrderTimeoutError"},
    )
    investigation = InvestigationResult(
        incident_id=incident.id,
        status=InvestigationStatus.COMPLETED,
        summary="Order request exceeded its timeout.",
        evidence=[evidence],
        hypotheses=[],
        confidence=0.75,
        started_at=datetime.now(UTC),
    )
    chunk = RetrievedChunk(
        chunk_id="orders-timeout-chunk",
        repository_id="diagnosis-test-repository",
        revision="test-revision",
        path="config/service.yaml",
        language="yaml",
        content="request_timeout_seconds: 15",
        source_uri="repo://diagnosis-test-repository/config/service.yaml",
        line_start=2,
        line_end=3,
        ingested_at=datetime.now(UTC),
        relevance=3.2,
        reasons=["Content matched: request_timeout_seconds"],
    )
    context = RetrievedContext(
        status=CodeIntelligenceStatus.COMPLETED,
        repository_id="diagnosis-test-repository",
        revision="test-revision",
        queries=["OrderTimeoutError request timeout"],
        chunks=[chunk],
        summary="Retrieved one verified repository chunk.",
    )
    return incident, investigation, context


@pytest.mark.asyncio
async def test_valid_inputs_produce_grounded_diagnosis():
    incident, investigation, context = make_inputs()
    result = await EvidenceGroundedDiagnosisAgent(
        DeterministicDiagnosisLLM()
    ).diagnose(incident, investigation, context)

    assert result.diagnosis_status == DiagnosisStatus.DIAGNOSED
    assert result.root_cause
    assert result.supporting_evidence_ids == [investigation.evidence[0].id]
    reference = result.relevant_code_references[0]
    assert reference.chunk_id == context.chunks[0].chunk_id
    assert reference.path == "config/service.yaml"
    assert reference.line_start == 2
    assert result.alternatives[0].supporting_evidence_ids == [
        investigation.evidence[0].id
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode,error_text",
    [
        ("unknown_evidence", "unknown evidence IDs"),
        ("unknown_code", "unknown code chunk IDs"),
        ("invalid_alternative", "unknown evidence IDs"),
        ("empty_root", "non-empty root cause"),
    ],
)
async def test_invalid_citations_and_claims_are_rejected(mode, error_text):
    incident, investigation, context = make_inputs()
    result = await EvidenceGroundedDiagnosisAgent(
        DeterministicDiagnosisLLM(mode)
    ).diagnose(incident, investigation, context)

    assert result.diagnosis_status == DiagnosisStatus.FAILED
    assert result.root_cause is None
    assert result.relevant_code_references == []
    assert any(error_text in error for error in result.errors)


@pytest.mark.asyncio
async def test_confidence_bounds_are_enforced_by_structured_validation():
    incident, investigation, context = make_inputs()
    result = await EvidenceGroundedDiagnosisAgent(
        DeterministicDiagnosisLLM("invalid_confidence")
    ).diagnose(incident, investigation, context)

    assert result.diagnosis_status == DiagnosisStatus.FAILED
    assert result.confidence == 0
    assert result.root_cause is None


@pytest.mark.asyncio
async def test_insufficient_evidence_is_explicit_and_meaningful():
    incident, investigation, context = make_inputs()
    result = await EvidenceGroundedDiagnosisAgent(
        DeterministicDiagnosisLLM("insufficient")
    ).diagnose(incident, investigation, context)

    assert result.diagnosis_status == DiagnosisStatus.INSUFFICIENT_EVIDENCE
    assert result.root_cause is None
    assert result.confidence <= 0.49
    assert result.missing_evidence


@pytest.mark.asyncio
async def test_empty_investigation_skips_llm_and_returns_insufficient_evidence():
    incident, investigation, context = make_inputs()
    investigation.evidence = []
    investigation.status = InvestigationStatus.INSUFFICIENT_EVIDENCE
    llm = DeterministicDiagnosisLLM()
    result = await EvidenceGroundedDiagnosisAgent(llm).diagnose(
        incident, investigation, context
    )

    assert result.diagnosis_status == DiagnosisStatus.INSUFFICIENT_EVIDENCE
    assert llm.calls == 0
    assert "No usable investigation evidence" in result.missing_evidence[0]


@pytest.mark.asyncio
async def test_failed_investigation_gets_meaningful_missing_evidence_fallback():
    incident, investigation, context = make_inputs()
    investigation.status = InvestigationStatus.FAILED
    investigation.missing_evidence = []
    result = await EvidenceGroundedDiagnosisAgent(
        DeterministicDiagnosisLLM()
    ).diagnose(incident, investigation, context)

    assert result.diagnosis_status == DiagnosisStatus.INSUFFICIENT_EVIDENCE
    assert result.missing_evidence
    assert "sufficient validated evidence" in result.missing_evidence[0]


@pytest.mark.asyncio
async def test_structured_output_failure_never_fabricates_diagnosis():
    incident, investigation, context = make_inputs()
    result = await EvidenceGroundedDiagnosisAgent(
        FailingDiagnosisLLM()
    ).diagnose(incident, investigation, context)

    assert result.diagnosis_status == DiagnosisStatus.FAILED
    assert result.root_cause is None
    assert result.supporting_evidence_ids == []
    assert result.relevant_code_references == []


@pytest.mark.asyncio
async def test_malformed_investigation_relationship_is_rejected():
    incident, investigation, context = make_inputs()
    investigation.incident_id = uuid4()
    with pytest.raises(ValueError, match="does not belong"):
        await EvidenceGroundedDiagnosisAgent(
            DeterministicDiagnosisLLM()
        ).diagnose(incident, investigation, context)


def test_diagnosis_agent_has_no_mutating_tool_dependency():
    agent = EvidenceGroundedDiagnosisAgent(DeterministicDiagnosisLLM())
    attribute_names = " ".join(vars(agent)).lower()
    assert "action" not in attribute_names
    assert "shell" not in attribute_names
    assert "restart" not in attribute_names


@pytest.mark.asyncio
async def test_diagnostic_graph_runs_only_three_read_reason_stages():
    incident, investigation, context = make_inputs()
    diagnosis = Diagnosis(
        incident_id=incident.id,
        diagnosis_status=DiagnosisStatus.DIAGNOSED,
        root_cause="Validated test-boundary cause.",
        confidence=0.8,
        supporting_evidence_ids=[investigation.evidence[0].id],
        reasoning_summary="Three-node graph test result.",
    )
    calls: list[str] = []

    class InvestigationStub:
        async def investigate(self, supplied):
            calls.append("investigation")
            return investigation

    class CodeStub:
        async def retrieve_context(self, supplied, supplied_investigation, **kwargs):
            calls.append("code_intelligence")
            return context

    class DiagnosisStub:
        async def diagnose(self, supplied, supplied_investigation, supplied_context):
            calls.append("diagnosis")
            return diagnosis

    state = await DiagnosticGraph(
        InvestigationStub(), CodeStub(), DiagnosisStub()
    ).run(incident)

    assert calls == ["investigation", "code_intelligence", "diagnosis"]
    assert state.investigation == investigation
    assert state.code_context == context
    assert state.diagnosis == diagnosis
    assert state.proposed_actions == []
    assert state.verification is None
