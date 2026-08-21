from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from models import (
    Evidence,
    EvidenceKind,
    Hypothesis,
    Incident,
    InvestigationResult,
    InvestigationStatus,
)
from services.llm import LLMProvider, LLMProviderError, LLMResponseValidationError
from tools import ServiceReadTools, ToolObservation, ToolResultStatus


class LLMHypothesis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    supporting_evidence_ids: list[UUID] = Field(min_length=1)
    contradicting_evidence_ids: list[UUID]


class InvestigationAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1)
    hypotheses: list[LLMHypothesis]
    confidence: float = Field(ge=0, le=1)
    missing_evidence: list[str]
    evidence_sufficient: bool


class EvidenceGroundedInvestigationAgent:
    """Collects real read-tool observations and asks an LLM to reason only from them."""

    _missing_labels = {
        "get_service_health": "Service health unavailable",
        "get_logs": "Application logs unavailable",
        "get_metrics": "Service metrics unavailable",
        "get_recent_deployments": "Recent deployment data unavailable",
    }
    _evidence_kinds = {
        "get_service_health": EvidenceKind.SERVICE_HEALTH,
        "get_logs": EvidenceKind.LOG,
        "get_metrics": EvidenceKind.METRIC,
        "get_recent_deployments": EvidenceKind.DEPLOYMENT,
    }

    def __init__(
        self,
        read_tools: ServiceReadTools,
        llm_provider: LLMProvider,
        *,
        lookback_minutes: int = 30,
        metric_names: list[str] | None = None,
    ) -> None:
        self._read_tools = read_tools
        self._llm_provider = llm_provider
        self._lookback_minutes = lookback_minutes
        self._metric_names = metric_names or [
            "request_rate",
            "error_rate",
            "latency",
            "cpu",
            "memory",
        ]

    async def investigate(self, incident: Incident) -> InvestigationResult:
        started_at = datetime.now(UTC)
        observations, errors = await self._collect_observations(incident, started_at)
        evidence: list[Evidence] = []
        missing_evidence: list[str] = []

        for observation in observations:
            tool_name = observation.query.tool_name
            if observation.status == ToolResultStatus.SUCCESS:
                evidence.append(self._to_evidence(incident, observation))
            else:
                missing_evidence.append(
                    self._missing_labels.get(tool_name, f"{tool_name} unavailable")
                )
                if observation.status == ToolResultStatus.ERROR:
                    errors.append(
                        f"{tool_name}: {observation.error_message or 'Unknown tool error'}"
                    )

        if not evidence:
            return InvestigationResult(
                incident_id=incident.id,
                status=InvestigationStatus.INSUFFICIENT_EVIDENCE,
                summary="No usable evidence was available for investigation.",
                evidence=[],
                hypotheses=[],
                confidence=0,
                missing_evidence=self._unique(missing_evidence),
                errors=self._unique(errors),
                started_at=started_at,
            )

        try:
            analysis = await self._analyze(incident, evidence, missing_evidence)
            hypotheses = self._validated_hypotheses(analysis, evidence)
        except (LLMProviderError, LLMResponseValidationError, ValidationError, ValueError) as exc:
            return InvestigationResult(
                incident_id=incident.id,
                status=InvestigationStatus.FAILED,
                summary="Evidence was collected, but LLM analysis failed safely.",
                evidence=evidence,
                hypotheses=[],
                confidence=0,
                missing_evidence=self._unique(missing_evidence),
                errors=self._unique([*errors, str(exc)]),
                started_at=started_at,
            )

        combined_missing = self._unique([*missing_evidence, *analysis.missing_evidence])
        if not analysis.evidence_sufficient or not hypotheses:
            status = InvestigationStatus.INSUFFICIENT_EVIDENCE
            hypotheses = []
            confidence = 0
        elif combined_missing or errors:
            status = InvestigationStatus.PARTIAL
            confidence = analysis.confidence
        else:
            status = InvestigationStatus.COMPLETED
            confidence = analysis.confidence

        return InvestigationResult(
            incident_id=incident.id,
            status=status,
            summary=analysis.summary,
            evidence=evidence,
            hypotheses=hypotheses,
            confidence=confidence,
            missing_evidence=combined_missing,
            errors=self._unique(errors),
            started_at=started_at,
        )

    async def _collect_observations(
        self, incident: Incident, end: datetime
    ) -> tuple[list[ToolObservation], list[str]]:
        start = min(incident.detected_at, end) - timedelta(minutes=self._lookback_minutes)
        calls = [
            self._read_tools.get_service_health(incident.service, incident.environment),
            self._read_tools.get_logs(
                incident.service, incident.environment, start, end, query=None
            ),
            self._read_tools.get_metrics(
                incident.service,
                incident.environment,
                start,
                end,
                metric_names=self._metric_names,
            ),
            self._read_tools.get_recent_deployments(
                incident.service, incident.environment, limit=10
            ),
        ]
        results = await asyncio.gather(*calls, return_exceptions=True)
        observations: list[ToolObservation] = []
        errors: list[str] = []
        tool_names = list(self._missing_labels)
        for tool_name, result in zip(tool_names, results, strict=True):
            if isinstance(result, BaseException):
                errors.append(f"{tool_name}: {type(result).__name__}")
                observations.append(
                    ToolObservation.error(
                        tool_name=tool_name,
                        source="tool-exception",
                        parameters={
                            "service": incident.service,
                            "environment": incident.environment,
                        },
                        message="Read tool raised an exception.",
                    )
                )
            else:
                observations.append(result)
        return observations, errors

    def _to_evidence(self, incident: Incident, observation: ToolObservation) -> Evidence:
        tool_name = observation.query.tool_name
        return Evidence(
            incident_id=incident.id,
            kind=self._evidence_kinds[tool_name],
            source=observation.source,
            producer=tool_name,
            summary=f"Observation collected by {tool_name} from {observation.source}.",
            query=observation.query.model_dump(mode="json"),
            is_raw=True,
            raw_observation=observation.data,
            content_reference=observation.raw_reference,
            attributes={"tool_status": observation.status.value},
            collected_at=observation.collected_at,
        )

    async def _analyze(
        self,
        incident: Incident,
        evidence: list[Evidence],
        missing_evidence: list[str],
    ) -> InvestigationAnalysis:
        allowed_ids = [str(item.id) for item in evidence]
        evidence_payload = [
            {
                "id": str(item.id),
                "kind": item.kind.value,
                "source": item.source,
                "producer": item.producer,
                "collected_at": item.collected_at.isoformat(),
                "query": item.query,
                "raw_observation": self._bounded_json(item.raw_observation),
                "content_reference": item.content_reference,
            }
            for item in evidence
        ]
        system_prompt = (
            "You are an evidence-grounded SRE investigation analyst. Reason only from "
            "the evidence JSON supplied by the user. Never invent logs, metrics, service "
            "state, deployments, code, events, or root causes. Every hypothesis must cite "
            "one or more IDs from ALLOWED_EVIDENCE_IDS. If the evidence cannot support a "
            "hypothesis, return evidence_sufficient=false and an empty hypotheses list. "
            "Confidence must reflect only the supplied evidence. Explicitly list missing "
            "evidence. Do not propose or execute remediation actions."
        )
        user_content = json.dumps(
            {
                "incident": incident.model_dump(mode="json"),
                "allowed_evidence_ids": allowed_ids,
                "evidence": evidence_payload,
                "known_missing_evidence": missing_evidence,
            },
            separators=(",", ":"),
        )
        return await self._llm_provider.generate_structured(
            system_prompt=system_prompt,
            messages=[{"role": "user", "content": user_content}],
            response_model=InvestigationAnalysis,
            metadata={"incident_id": str(incident.id), "operation": "investigation"},
        )

    @staticmethod
    def _validated_hypotheses(
        analysis: InvestigationAnalysis, evidence: list[Evidence]
    ) -> list[Hypothesis]:
        allowed_ids = {item.id for item in evidence}
        hypotheses: list[Hypothesis] = []
        for item in analysis.hypotheses:
            cited_ids = set(item.supporting_evidence_ids) | set(
                item.contradicting_evidence_ids
            )
            unknown = cited_ids - allowed_ids
            if unknown:
                raise ValueError("LLM hypothesis referenced evidence that was not supplied.")
            hypotheses.append(Hypothesis(**item.model_dump()))
        return hypotheses

    @staticmethod
    def _bounded_json(data: dict[str, Any], limit: int = 12_000) -> str:
        serialized = json.dumps(data, default=str, separators=(",", ":"))
        if len(serialized) <= limit:
            return serialized
        return serialized[:limit] + "...[truncated for LLM input]"

    @staticmethod
    def _unique(values: list[str]) -> list[str]:
        return list(dict.fromkeys(value for value in values if value))
