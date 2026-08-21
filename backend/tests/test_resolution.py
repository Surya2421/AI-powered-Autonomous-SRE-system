from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from agents import EvidenceGroundedResolutionAgent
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
    Incident,
    InvestigationResult,
    InvestigationStatus,
    Resolution,
    ResolutionStatus,
    RiskLevel,
    Severity,
)
from orchestration import DiagnosticGraph
from services import LLMResponseValidationError


class DeterministicResolutionLLM:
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
            "resolution_status": "proposed",
            "proposed_action": (
                "Review and align the order-service timeout configuration with the "
                "documented upstream latency budget before any approved change."
            ),
            "rationale": (
                "The validated diagnosis and retrieved configuration identify a "
                "timeout mismatch as the supported cause."
            ),
            "confidence": 0.81,
            "supporting_evidence_ids": [evidence_id],
            "supporting_code_chunk_ids": [chunk_id],
            "expected_outcome": (
                "Order requests should stop failing at the shorter local timeout."
            ),
            "risk_level": "medium",
            "action_characteristics": {
                "action_type": "configuration_change",
                "target_service": payload["incident"]["service"],
                "environment": payload["incident"]["environment"],
                "destructive": False,
                "reversible": True,
                "blast_radius": "single_service",
                "prerequisites": [
                    "Confirm the approved upstream latency budget with the service owner."
                ],
                "rollback_considerations": [
                    "Preserve the previous timeout value for a separately approved rollback."
                ],
            },
            "prerequisites": [
                "Confirm the approved upstream latency budget with the service owner."
            ],
            "assumptions": [
                "The retrieved configuration reflects the deployed revision."
            ],
            "missing_information": [],
            "rollback_considerations": [
                "Preserve the previous timeout value for a separately approved rollback."
            ],
        }
        if self.mode == "unknown_evidence":
            response["supporting_evidence_ids"] = [str(uuid4())]
        elif self.mode == "unknown_code":
            response["supporting_code_chunk_ids"] = ["invented-file-chunk"]
        elif self.mode == "invalid_confidence":
            response["confidence"] = 1.4
        elif self.mode == "insufficient":
            response = {
                "resolution_status": "insufficient_evidence",
                "proposed_action": None,
                "rationale": "The supplied material cannot support a safe proposal.",
                "confidence": 0.2,
                "supporting_evidence_ids": [],
                "supporting_code_chunk_ids": [],
                "expected_outcome": None,
                "risk_level": None,
                "action_characteristics": {
                    "action_type": "unknown",
                    "target_service": None,
                    "environment": None,
                    "destructive": None,
                    "reversible": None,
                    "blast_radius": "unknown",
                    "prerequisites": [],
                    "rollback_considerations": [],
                },
                "prerequisites": [],
                "assumptions": [],
                "missing_information": [
                    "The deployed timeout value must be confirmed."
                ],
                "rollback_considerations": [],
            }
        return response_model.model_validate(response)


class FailingResolutionLLM:
    async def generate_structured(self, **kwargs):
        raise LLMResponseValidationError(
            "test boundary invalid resolution output"
        )


def make_inputs():
    incident = Incident(
        title="OrderTimeoutError in order API",
        service="order-api",
        environment="test",
        severity=Severity.HIGH,
        source="resolution-test-boundary",
    )
    evidence = Evidence(
        incident_id=incident.id,
        kind=EvidenceKind.LOG,
        source="resolution-test-boundary",
        producer="get_logs",
        summary="OrderTimeoutError occurred for /api/orders/42.",
        query={"tool_name": "get_logs"},
        is_raw=True,
        raw_observation={"error": "OrderTimeoutError"},
    )
    investigation = InvestigationResult(
        incident_id=incident.id,
        status=InvestigationStatus.COMPLETED,
        summary="Order request exceeded its local timeout.",
        evidence=[evidence],
        hypotheses=[],
        confidence=0.75,
        started_at=datetime.now(UTC),
    )
    chunk = RetrievedChunk(
        chunk_id="orders-timeout-chunk",
        repository_id="resolution-test-repository",
        revision="test-revision",
        path="config/service.yaml",
        language="yaml",
        content="request_timeout_seconds: 15",
        source_uri="repo://resolution-test-repository/config/service.yaml",
        line_start=2,
        line_end=3,
        ingested_at=datetime.now(UTC),
        relevance=3.2,
        reasons=["Content matched: request_timeout_seconds"],
    )
    context = RetrievedContext(
        status=CodeIntelligenceStatus.COMPLETED,
        repository_id="resolution-test-repository",
        revision="test-revision",
        queries=["OrderTimeoutError request timeout"],
        chunks=[chunk],
        summary="Retrieved one verified repository chunk.",
    )
    reference = CodeReference(
        chunk_id=chunk.chunk_id,
        repository_id=chunk.repository_id,
        revision=chunk.revision,
        path=chunk.path,
        line_start=chunk.line_start,
        line_end=chunk.line_end,
        source_uri=chunk.source_uri,
    )
    diagnosis = Diagnosis(
        incident_id=incident.id,
        diagnosis_status=DiagnosisStatus.DIAGNOSED,
        root_cause="The local timeout is shorter than the supported upstream latency.",
        confidence=0.82,
        supporting_evidence_ids=[evidence.id],
        relevant_code_references=[reference],
        reasoning_summary="Evidence and retrieved configuration support a mismatch.",
    )
    return incident, investigation, context, diagnosis


@pytest.mark.asyncio
async def test_valid_resolution_is_grounded_and_proposal_only():
    incident, investigation, context, diagnosis = make_inputs()
    result = await EvidenceGroundedResolutionAgent(
        DeterministicResolutionLLM()
    ).propose_resolution(incident, investigation, context, diagnosis)

    assert result.resolution_status == ResolutionStatus.PROPOSED
    assert result.proposed_action
    assert result.supporting_evidence_ids == [investigation.evidence[0].id]
    assert result.supporting_code_references[0].path == "config/service.yaml"
    assert result.supporting_code_references[0].line_start == 2
    assert result.risk_level == RiskLevel.MEDIUM
    assert "parameters" not in Resolution.model_fields
    assert "tool_name" not in Resolution.model_fields


@pytest.mark.asyncio
async def test_non_diagnosed_input_returns_insufficient_without_llm():
    incident, investigation, context, diagnosis = make_inputs()
    diagnosis.diagnosis_status = DiagnosisStatus.INSUFFICIENT_EVIDENCE
    diagnosis.root_cause = None
    diagnosis.missing_evidence = ["A correlated latency metric is required."]
    llm = DeterministicResolutionLLM()

    result = await EvidenceGroundedResolutionAgent(llm).propose_resolution(
        incident, investigation, context, diagnosis
    )

    assert result.resolution_status == ResolutionStatus.INSUFFICIENT_EVIDENCE
    assert result.proposed_action is None
    assert result.confidence == 0
    assert result.missing_information
    assert llm.calls == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode,error_text",
    [
        ("unknown_evidence", "unknown evidence IDs"),
        ("unknown_code", "unknown code chunk IDs"),
    ],
)
async def test_invalid_evidence_and_code_citations_are_rejected(mode, error_text):
    incident, investigation, context, diagnosis = make_inputs()
    result = await EvidenceGroundedResolutionAgent(
        DeterministicResolutionLLM(mode)
    ).propose_resolution(incident, investigation, context, diagnosis)

    assert result.resolution_status == ResolutionStatus.FAILED
    assert result.proposed_action is None
    assert result.supporting_evidence_ids == []
    assert result.supporting_code_references == []
    assert any(error_text in error for error in result.errors)


@pytest.mark.asyncio
async def test_invalid_confidence_is_rejected_by_structured_validation():
    incident, investigation, context, diagnosis = make_inputs()
    result = await EvidenceGroundedResolutionAgent(
        DeterministicResolutionLLM("invalid_confidence")
    ).propose_resolution(incident, investigation, context, diagnosis)

    assert result.resolution_status == ResolutionStatus.FAILED
    assert result.confidence == 0
    assert result.proposed_action is None


@pytest.mark.asyncio
async def test_llm_insufficient_evidence_is_represented_explicitly():
    incident, investigation, context, diagnosis = make_inputs()
    result = await EvidenceGroundedResolutionAgent(
        DeterministicResolutionLLM("insufficient")
    ).propose_resolution(incident, investigation, context, diagnosis)

    assert result.resolution_status == ResolutionStatus.INSUFFICIENT_EVIDENCE
    assert result.proposed_action is None
    assert result.confidence <= 0.49
    assert result.missing_information


@pytest.mark.asyncio
async def test_hallucinated_diagnosis_code_reference_is_rejected_before_llm():
    incident, investigation, context, diagnosis = make_inputs()
    diagnosis.relevant_code_references[0].path = "invented/service.py"
    llm = DeterministicResolutionLLM()

    with pytest.raises(ValueError, match="not present in RetrievedContext"):
        await EvidenceGroundedResolutionAgent(llm).propose_resolution(
            incident, investigation, context, diagnosis
        )
    assert llm.calls == 0


@pytest.mark.asyncio
async def test_invalid_structured_output_fails_without_proposal():
    incident, investigation, context, diagnosis = make_inputs()
    result = await EvidenceGroundedResolutionAgent(
        FailingResolutionLLM()
    ).propose_resolution(incident, investigation, context, diagnosis)

    assert result.resolution_status == ResolutionStatus.FAILED
    assert result.proposed_action is None
    assert result.supporting_evidence_ids == []
    assert result.supporting_code_references == []


def test_resolution_agent_has_no_action_or_execution_tool_dependency():
    agent = EvidenceGroundedResolutionAgent(DeterministicResolutionLLM())
    attribute_names = " ".join(vars(agent)).lower()
    assert "action" not in attribute_names
    assert "execution" not in attribute_names
    assert "tool" not in attribute_names


@pytest.mark.asyncio
async def test_diagnostic_graph_executes_resolution_as_fourth_and_final_node():
    incident, investigation, context, diagnosis = make_inputs()
    resolution = Resolution(
        incident_id=incident.id,
        resolution_status=ResolutionStatus.PROPOSED,
        proposed_action="Review the timeout configuration before an approved change.",
        rationale="The supplied diagnosis supports this review.",
        confidence=0.8,
        supporting_evidence_ids=[investigation.evidence[0].id],
        expected_outcome="A separately approved change can align timeout behavior.",
        risk_level=RiskLevel.MEDIUM,
        prerequisites=["Service-owner review is required."],
        rollback_considerations=["Preserve the previous value."],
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

    class ResolutionStub:
        async def propose_resolution(
            self, supplied, supplied_investigation, supplied_context, supplied_diagnosis
        ):
            calls.append("resolution")
            return resolution

    state = await DiagnosticGraph(
        InvestigationStub(), CodeStub(), DiagnosisStub(), ResolutionStub()
    ).run(incident)

    assert calls == [
        "investigation",
        "code_intelligence",
        "diagnosis",
        "resolution",
    ]
    assert state.resolution == resolution
    assert state.proposed_actions == []
    assert state.policy_decisions == []
    assert state.verification is None
