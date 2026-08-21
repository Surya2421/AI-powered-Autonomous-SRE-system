from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest

from agents import EvidenceGroundedInvestigationAgent, InvestigationAnalysis
from models import Incident, InvestigationStatus, Severity
from services import LLMProviderError
from tools import ToolObservation, ToolQuery, ToolResultStatus


class RecordingReadTools:
    def __init__(self, failures: set[str] | None = None) -> None:
        self.failures = failures or set()
        self.calls: list[str] = []

    def _observation(self, tool_name: str, data: dict) -> ToolObservation:
        self.calls.append(tool_name)
        if tool_name in self.failures:
            return ToolObservation.error(
                tool_name=tool_name,
                source="test-boundary",
                parameters={"requested": tool_name},
                message=f"{tool_name} failed at test boundary",
            )
        return ToolObservation(
            status=ToolResultStatus.SUCCESS,
            source="test-boundary",
            query=ToolQuery(
                tool_name=tool_name,
                parameters={"requested": tool_name, "scope": "unit-test"},
            ),
            collected_at=datetime.now(UTC),
            data=data,
            raw_reference=f"test://{tool_name}/raw",
        )

    async def get_service_health(self, service, environment):
        return self._observation("get_service_health", {"state": "degraded"})

    async def get_logs(self, service, environment, start, end, query=None):
        return self._observation("get_logs", {"entries": ["boundary log record"]})

    async def get_metrics(self, service, environment, start, end, metric_names):
        return self._observation("get_metrics", {"error_rate": 0.21})

    async def get_recent_deployments(self, service, environment, limit=10):
        return self._observation("get_recent_deployments", {"deployments": []})

    async def check_health(self, service, environment):
        raise AssertionError("check_health is not part of the investigation plan")


class RecordingLLM:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0
        self.incident_id: UUID | None = None

    async def generate_structured(
        self, *, system_prompt, messages, response_model, metadata=None
    ):
        self.calls += 1
        if self.fail:
            raise LLMProviderError("LLM failed at test boundary")
        import json

        payload = json.loads(messages[0]["content"])
        self.incident_id = UUID(payload["incident"]["id"])
        evidence_ids = payload["allowed_evidence_ids"]
        return response_model.model_validate(
            {
                "summary": "Supplied observations show a degraded service and elevated errors.",
                "hypotheses": [
                    {
                        "statement": "The supplied health and metric observations are correlated.",
                        "confidence": 0.72,
                        "supporting_evidence_ids": evidence_ids[:2],
                        "contradicting_evidence_ids": [],
                    }
                ],
                "confidence": 0.72,
                "missing_evidence": [],
                "evidence_sufficient": True,
            }
        )


def incident() -> Incident:
    return Incident(
        title="Boundary test incident",
        service="checkout",
        environment="staging",
        severity=Severity.HIGH,
        source="unit-test-boundary",
    )


@pytest.mark.asyncio
async def test_valid_incident_reaches_agent_and_tool_results_become_evidence():
    tools = RecordingReadTools()
    llm = RecordingLLM()
    target = incident()

    result = await EvidenceGroundedInvestigationAgent(tools, llm).investigate(target)

    assert llm.incident_id == target.id
    assert set(tools.calls) == {
        "get_service_health",
        "get_logs",
        "get_metrics",
        "get_recent_deployments",
    }
    assert result.status == InvestigationStatus.COMPLETED
    assert len(result.evidence) == 4
    assert all(item.incident_id == target.id for item in result.evidence)


@pytest.mark.asyncio
async def test_evidence_preserves_query_raw_observation_and_reference():
    result = await EvidenceGroundedInvestigationAgent(
        RecordingReadTools(), RecordingLLM()
    ).investigate(incident())

    evidence = result.evidence[0]
    assert evidence.query["parameters"]["scope"] == "unit-test"
    assert evidence.raw_observation
    assert evidence.content_reference.startswith("test://")
    assert evidence.is_raw is True
    assert evidence.producer in {
        "get_service_health",
        "get_logs",
        "get_metrics",
        "get_recent_deployments",
    }


@pytest.mark.asyncio
async def test_llm_output_becomes_result_and_hypothesis_references_supplied_evidence():
    result = await EvidenceGroundedInvestigationAgent(
        RecordingReadTools(), RecordingLLM()
    ).investigate(incident())

    evidence_ids = {item.id for item in result.evidence}
    assert result.summary
    assert result.confidence == 0.72
    assert result.hypotheses
    assert set(result.hypotheses[0].supporting_evidence_ids) <= evidence_ids


@pytest.mark.asyncio
async def test_missing_tool_data_is_recorded_without_fabricated_evidence():
    result = await EvidenceGroundedInvestigationAgent(
        RecordingReadTools(failures={"get_logs"}), RecordingLLM()
    ).investigate(incident())

    assert result.status == InvestigationStatus.PARTIAL
    assert "Application logs unavailable" in result.missing_evidence
    assert all(item.producer != "get_logs" for item in result.evidence)
    assert any("get_logs" in error for error in result.errors)


@pytest.mark.asyncio
async def test_no_usable_tool_data_skips_llm_and_returns_insufficient_evidence():
    failures = {
        "get_service_health",
        "get_logs",
        "get_metrics",
        "get_recent_deployments",
    }
    llm = RecordingLLM()
    result = await EvidenceGroundedInvestigationAgent(
        RecordingReadTools(failures=failures), llm
    ).investigate(incident())

    assert result.status == InvestigationStatus.INSUFFICIENT_EVIDENCE
    assert result.evidence == []
    assert result.hypotheses == []
    assert result.confidence == 0
    assert llm.calls == 0


@pytest.mark.asyncio
async def test_llm_failure_is_handled_safely_and_preserves_collected_evidence():
    result = await EvidenceGroundedInvestigationAgent(
        RecordingReadTools(), RecordingLLM(fail=True)
    ).investigate(incident())

    assert result.status == InvestigationStatus.FAILED
    assert len(result.evidence) == 4
    assert result.hypotheses == []
    assert result.confidence == 0
    assert any("LLM failed" in error for error in result.errors)


@pytest.mark.asyncio
async def test_unknown_evidence_reference_is_rejected_safely():
    class InvalidCitationLLM(RecordingLLM):
        async def generate_structured(self, **kwargs):
            return InvestigationAnalysis.model_validate(
                {
                    "summary": "Invalid citation response",
                    "hypotheses": [
                        {
                            "statement": "Unsupported",
                            "confidence": 0.9,
                            "supporting_evidence_ids": [
                                "00000000-0000-0000-0000-000000000001"
                            ],
                            "contradicting_evidence_ids": [],
                        }
                    ],
                    "confidence": 0.9,
                    "missing_evidence": [],
                    "evidence_sufficient": True,
                }
            )

    result = await EvidenceGroundedInvestigationAgent(
        RecordingReadTools(), InvalidCitationLLM()
    ).investigate(incident())
    assert result.status == InvestigationStatus.FAILED
    assert result.hypotheses == []
    assert any("not supplied" in error for error in result.errors)


def test_agent_has_no_action_tool_dependency():
    target = EvidenceGroundedInvestigationAgent(RecordingReadTools(), RecordingLLM())
    attributes = vars(target)
    assert "action" not in " ".join(attributes).lower()
