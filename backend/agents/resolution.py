from __future__ import annotations

import json
from typing import Any, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from company_brain import RetrievedChunk, RetrievedContext, SecretRedactor
from models import (
    ActionCharacteristics,
    CodeReference,
    Diagnosis,
    DiagnosisStatus,
    Incident,
    InvestigationResult,
    Resolution,
    ResolutionStatus,
    RiskLevel,
)
from services.llm import LLMProvider, LLMProviderError, LLMResponseValidationError

T = TypeVar("T")


class ResolutionAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution_status: ResolutionStatus
    proposed_action: str | None
    rationale: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    supporting_evidence_ids: list[UUID]
    supporting_code_chunk_ids: list[str]
    expected_outcome: str | None
    risk_level: RiskLevel | None
    action_characteristics: ActionCharacteristics
    prerequisites: list[str]
    assumptions: list[str]
    missing_information: list[str]
    rollback_considerations: list[str]


class EvidenceGroundedResolutionAgent:
    """Proposes a resolution from validated upstream results; never executes it."""

    def __init__(self, llm_provider: LLMProvider) -> None:
        self._llm_provider = llm_provider
        self._redactor = SecretRedactor()

    async def propose_resolution(
        self,
        incident: Incident,
        investigation: InvestigationResult,
        code_context: RetrievedContext,
        diagnosis: Diagnosis,
    ) -> Resolution:
        self._validate_input_relationships(
            incident, investigation, code_context, diagnosis
        )
        if diagnosis.diagnosis_status != DiagnosisStatus.DIAGNOSED:
            missing = self._unique(
                [
                    *investigation.missing_evidence,
                    *diagnosis.missing_evidence,
                ]
            )
            if not missing:
                missing.append(
                    "A validated diagnosed root cause is required before proposing "
                    "a resolution."
                )
            return Resolution(
                incident_id=incident.id,
                resolution_status=ResolutionStatus.INSUFFICIENT_EVIDENCE,
                proposed_action=None,
                rationale=(
                    "Insufficient evidence for a reliable resolution proposal."
                ),
                confidence=0,
                missing_information=missing,
            )

        try:
            analysis = await self._analyze(
                incident, investigation, code_context, diagnosis
            )
            return self._validate_and_build(
                incident, investigation, code_context, analysis
            )
        except (
            LLMProviderError,
            LLMResponseValidationError,
            ValidationError,
            ValueError,
        ) as exc:
            return Resolution(
                incident_id=incident.id,
                resolution_status=ResolutionStatus.FAILED,
                proposed_action=None,
                rationale=(
                    "Resolution output failed deterministic validation; no proposal "
                    "was accepted."
                ),
                confidence=0,
                missing_information=self._unique(
                    [
                        *investigation.missing_evidence,
                        *diagnosis.missing_evidence,
                    ]
                ),
                errors=[str(exc)],
            )

    async def _analyze(
        self,
        incident: Incident,
        investigation: InvestigationResult,
        code_context: RetrievedContext,
        diagnosis: Diagnosis,
    ) -> ResolutionAnalysis:
        evidence_payload = [
            {
                "id": str(item.id),
                "kind": item.kind.value,
                "source": item.source,
                "producer": item.producer,
                "summary": self._sanitize(item.summary),
                "query": item.query,
                "raw_observation": self._bounded_sanitized_json(
                    item.raw_observation
                ),
                "content_reference": item.content_reference,
                "collected_at": item.collected_at.isoformat(),
            }
            for item in investigation.evidence
        ]
        code_payload = [
            {
                "chunk_id": item.chunk_id,
                "repository_id": item.repository_id,
                "revision": item.revision,
                "path": item.path,
                "line_start": item.line_start,
                "line_end": item.line_end,
                "source_uri": item.source_uri,
                "content": item.content,
                "reasons": item.reasons,
            }
            for item in code_context.chunks
        ]
        payload = {
            "incident": incident.model_dump(mode="json"),
            "investigation": {
                "status": investigation.status.value,
                "summary": self._sanitize(investigation.summary),
                "confidence": investigation.confidence,
                "missing_evidence": investigation.missing_evidence,
            },
            "diagnosis": {
                "status": diagnosis.diagnosis_status.value,
                "root_cause": self._sanitize(diagnosis.root_cause or ""),
                "confidence": diagnosis.confidence,
                "supporting_evidence_ids": [
                    str(item) for item in diagnosis.supporting_evidence_ids
                ],
                "reasoning_summary": self._sanitize(
                    diagnosis.reasoning_summary
                ),
                "missing_evidence": diagnosis.missing_evidence,
            },
            "allowed_evidence_ids": [
                str(item.id) for item in investigation.evidence
            ],
            "evidence": evidence_payload,
            "allowed_code_chunk_ids": [
                item.chunk_id for item in code_context.chunks
            ],
            "retrieved_context": code_payload,
        }
        system_prompt = (
            "You are a read-only SRE resolution proposal analyst. Propose one safe, "
            "reviewable resolution using only the supplied incident, investigation, "
            "diagnosis, evidence, and retrieved repository chunks. The proposal is not "
            "authorization and must never execute anything. Never invent logs, metrics, "
            "services, deployments, infrastructure state, files, line numbers, or source "
            "references. Cite evidence only by IDs in allowed_evidence_ids and code only "
            "by chunk IDs in allowed_code_chunk_ids. Do not provide shell commands, API "
            "calls, credentials, executable parameters, approval decisions, or claims "
            "that an action has occurred. If the material cannot support a reliable "
            "proposal, return resolution_status=insufficient_evidence, proposed_action=null, "
            "confidence at most 0.49, and meaningful missing_information. A proposed "
            "resolution must cite evidence, state prerequisites, expected outcome, risk, "
            "and rollback considerations. Classify it with action_characteristics: "
            "action_type, target_service, environment, destructive, reversible, "
            "blast_radius, prerequisites, and rollback_considerations. target_service "
            "and environment must exactly match the incident. Use unknown/null for any "
            "characteristic that is not supported; never guess."
        )
        return await self._llm_provider.generate_structured(
            system_prompt=system_prompt,
            messages=[
                {
                    "role": "user",
                    "content": json.dumps(
                        payload, separators=(",", ":"), default=str
                    ),
                }
            ],
            response_model=ResolutionAnalysis,
            metadata={
                "incident_id": str(incident.id),
                "operation": "resolution-proposal",
            },
        )

    def _validate_and_build(
        self,
        incident: Incident,
        investigation: InvestigationResult,
        code_context: RetrievedContext,
        analysis: ResolutionAnalysis,
    ) -> Resolution:
        allowed_evidence = {item.id for item in investigation.evidence}
        chunk_ids = [item.chunk_id for item in code_context.chunks]
        if len(chunk_ids) != len(set(chunk_ids)):
            raise ValueError("RetrievedContext contains duplicate code chunk IDs.")
        chunks = {item.chunk_id: item for item in code_context.chunks}
        self._validate_evidence_ids(
            analysis.supporting_evidence_ids,
            allowed_evidence,
            "resolution",
        )
        self._validate_chunk_ids(
            analysis.supporting_code_chunk_ids,
            chunks,
            "resolution",
        )

        if analysis.resolution_status == ResolutionStatus.PROPOSED:
            if not analysis.proposed_action or not analysis.proposed_action.strip():
                raise ValueError(
                    "A proposed resolution requires a non-empty proposed action."
                )
            if analysis.confidence < 0.5:
                raise ValueError(
                    "A proposed resolution requires confidence of at least 0.5."
                )
            if not analysis.supporting_evidence_ids:
                raise ValueError(
                    "A proposed resolution requires supporting evidence IDs."
                )
            if not analysis.expected_outcome or not analysis.expected_outcome.strip():
                raise ValueError(
                    "A proposed resolution requires an expected outcome."
                )
            if analysis.risk_level is None:
                raise ValueError("A proposed resolution requires a risk level.")
            if analysis.action_characteristics.target_service != incident.service:
                raise ValueError(
                    "Resolution action target service must match the incident service."
                )
            if analysis.action_characteristics.environment != incident.environment:
                raise ValueError(
                    "Resolution action environment must match the incident environment."
                )
            if not any(item.strip() for item in analysis.prerequisites):
                raise ValueError(
                    "A proposed resolution requires explicit prerequisites."
                )
            if not any(
                item.strip() for item in analysis.rollback_considerations
            ):
                raise ValueError(
                    "A proposed resolution requires rollback considerations."
                )
        elif analysis.resolution_status == ResolutionStatus.INSUFFICIENT_EVIDENCE:
            if analysis.proposed_action is not None:
                raise ValueError(
                    "An insufficient-evidence result cannot contain a proposal."
                )
            if analysis.confidence > 0.49:
                raise ValueError(
                    "Insufficient-evidence confidence must not exceed 0.49."
                )
            if not any(item.strip() for item in analysis.missing_information):
                raise ValueError(
                    "Insufficient evidence requires meaningful missing information."
                )
        else:
            raise ValueError("The LLM cannot directly declare resolution failure.")

        references = [
            self._code_reference(chunks[chunk_id])
            for chunk_id in self._unique(
                analysis.supporting_code_chunk_ids
            )
        ]
        return Resolution(
            incident_id=incident.id,
            resolution_status=analysis.resolution_status,
            proposed_action=analysis.proposed_action,
            rationale=analysis.rationale,
            confidence=analysis.confidence,
            supporting_evidence_ids=self._unique(
                analysis.supporting_evidence_ids
            ),
            supporting_code_references=references,
            expected_outcome=analysis.expected_outcome,
            risk_level=analysis.risk_level,
            action_characteristics=analysis.action_characteristics,
            prerequisites=self._unique(analysis.prerequisites),
            assumptions=self._unique(analysis.assumptions),
            missing_information=self._unique(
                analysis.missing_information
            ),
            rollback_considerations=self._unique(
                analysis.rollback_considerations
            ),
        )

    @staticmethod
    def _validate_input_relationships(
        incident: Incident,
        investigation: InvestigationResult,
        code_context: RetrievedContext,
        diagnosis: Diagnosis,
    ) -> None:
        if investigation.incident_id != incident.id:
            raise ValueError(
                "InvestigationResult does not belong to the supplied incident."
            )
        if diagnosis.incident_id != incident.id:
            raise ValueError("Diagnosis does not belong to the supplied incident.")
        evidence_ids = [item.id for item in investigation.evidence]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("InvestigationResult contains duplicate evidence IDs.")
        allowed_evidence = set(evidence_ids)
        if not set(diagnosis.supporting_evidence_ids) <= allowed_evidence:
            raise ValueError("Diagnosis references unknown evidence IDs.")
        chunks = {item.chunk_id: item for item in code_context.chunks}
        if len(chunks) != len(code_context.chunks):
            raise ValueError("RetrievedContext contains duplicate code chunk IDs.")
        for reference in diagnosis.relevant_code_references:
            chunk = chunks.get(reference.chunk_id)
            if chunk is None or EvidenceGroundedResolutionAgent._code_reference(
                chunk
            ) != reference:
                raise ValueError(
                    "Diagnosis references code not present in RetrievedContext."
                )

    @staticmethod
    def _validate_evidence_ids(
        values: list[UUID], allowed: set[UUID], label: str
    ) -> None:
        if set(values) - allowed:
            raise ValueError(f"{label} referenced unknown evidence IDs.")

    @staticmethod
    def _validate_chunk_ids(
        values: list[str], chunks: dict[str, RetrievedChunk], label: str
    ) -> None:
        if set(values) - set(chunks):
            raise ValueError(f"{label} referenced unknown code chunk IDs.")

    @staticmethod
    def _code_reference(chunk: RetrievedChunk) -> CodeReference:
        return CodeReference(
            chunk_id=chunk.chunk_id,
            repository_id=chunk.repository_id,
            revision=chunk.revision,
            path=chunk.path,
            line_start=chunk.line_start,
            line_end=chunk.line_end,
            source_uri=chunk.source_uri,
        )

    def _sanitize(self, value: str) -> str:
        return self._redactor.redact(value)[0]

    def _bounded_sanitized_json(
        self, value: dict[str, Any], limit: int = 12_000
    ) -> str:
        serialized = json.dumps(value, default=str, separators=(",", ":"))
        sanitized = self._sanitize(serialized)
        if len(sanitized) <= limit:
            return sanitized
        return sanitized[:limit] + "...[truncated for resolution input]"

    @staticmethod
    def _unique(values: list[T]) -> list[T]:
        return list(dict.fromkeys(item for item in values if item))
