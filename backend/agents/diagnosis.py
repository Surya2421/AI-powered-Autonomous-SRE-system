from __future__ import annotations

import json
from typing import Any, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from company_brain import RetrievedChunk, RetrievedContext, SecretRedactor
from models import (
    AlternativeDiagnosis,
    CodeReference,
    Diagnosis,
    DiagnosisStatus,
    DiagnosticClaim,
    Incident,
    InvestigationResult,
    InvestigationStatus,
)
from services.llm import LLMProvider, LLMProviderError, LLMResponseValidationError

T = TypeVar("T")


class LLMDiagnosticClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1)
    evidence_ids: list[UUID] = Field(default_factory=list)
    code_chunk_ids: list[str] = Field(default_factory=list)


class LLMAlternativeDiagnosis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hypothesis: str = Field(min_length=1)
    supporting_evidence_ids: list[UUID] = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    why_less_likely: str = Field(min_length=1)


class DiagnosisAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diagnosis_status: DiagnosisStatus
    root_cause: str | None
    confidence: float = Field(ge=0, le=1)
    supporting_evidence_ids: list[UUID]
    relevant_code_chunk_ids: list[str]
    observed_facts: list[LLMDiagnosticClaim]
    alternatives: list[LLMAlternativeDiagnosis]
    missing_evidence: list[str]
    reasoning_summary: str = Field(min_length=1)


class EvidenceGroundedDiagnosisAgent:
    """Produces a diagnosis from supplied evidence and retrieved chunks only."""

    def __init__(self, llm_provider: LLMProvider) -> None:
        self._llm_provider = llm_provider
        self._redactor = SecretRedactor()

    async def diagnose(
        self,
        incident: Incident,
        investigation: InvestigationResult,
        code_context: RetrievedContext,
    ) -> Diagnosis:
        self._validate_input_relationships(incident, investigation)
        if (
            not investigation.evidence
            or investigation.status
            in {
                InvestigationStatus.INSUFFICIENT_EVIDENCE,
                InvestigationStatus.FAILED,
            }
        ):
            missing = list(investigation.missing_evidence)
            if not investigation.evidence:
                missing.append("No usable investigation evidence was supplied.")
            if not missing:
                missing.append(
                    "The investigation did not provide sufficient validated "
                    "evidence for diagnosis."
                )
            return Diagnosis(
                incident_id=incident.id,
                diagnosis_status=DiagnosisStatus.INSUFFICIENT_EVIDENCE,
                root_cause=None,
                confidence=0,
                missing_evidence=self._unique(missing),
                reasoning_summary=(
                    "Insufficient evidence for a reliable diagnosis."
                ),
            )

        try:
            analysis = await self._analyze(incident, investigation, code_context)
            return self._validate_and_build(
                incident, investigation, code_context, analysis
            )
        except (
            LLMProviderError,
            LLMResponseValidationError,
            ValidationError,
            ValueError,
        ) as exc:
            return Diagnosis(
                incident_id=incident.id,
                diagnosis_status=DiagnosisStatus.FAILED,
                root_cause=None,
                confidence=0,
                missing_evidence=list(investigation.missing_evidence),
                reasoning_summary=(
                    "Diagnosis output failed deterministic validation; no diagnosis "
                    "was accepted."
                ),
                errors=[str(exc)],
            )

    async def _analyze(
        self,
        incident: Incident,
        investigation: InvestigationResult,
        code_context: RetrievedContext,
    ) -> DiagnosisAnalysis:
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
                "hypotheses": [
                    item.model_dump(mode="json")
                    for item in investigation.hypotheses
                ],
                "missing_evidence": investigation.missing_evidence,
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
            "You are a read-only evidence-grounded SRE diagnosis analyst. Use only "
            "the supplied incident, evidence, investigation hypotheses, and retrieved "
            "repository chunks. Evidence is the source of truth. Never invent logs, "
            "metrics, deployments, files, line numbers, configuration, code, or source "
            "references. Cite evidence only by IDs in allowed_evidence_ids and code only "
            "by chunk IDs in allowed_code_chunk_ids. Do not propose or execute actions. "
            "If the supplied material cannot support a reliable root cause, return "
            "diagnosis_status=insufficient_evidence, root_cause=null, confidence at most "
            "0.49, and meaningful missing_evidence. For diagnosed status, every observed "
            "fact must cite evidence IDs or code chunk IDs and the root cause must cite "
            "at least one evidence ID."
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
            response_model=DiagnosisAnalysis,
            metadata={
                "incident_id": str(incident.id),
                "operation": "diagnosis",
            },
        )

    def _validate_and_build(
        self,
        incident: Incident,
        investigation: InvestigationResult,
        code_context: RetrievedContext,
        analysis: DiagnosisAnalysis,
    ) -> Diagnosis:
        allowed_evidence = {item.id for item in investigation.evidence}
        chunk_ids = [item.chunk_id for item in code_context.chunks]
        if len(chunk_ids) != len(set(chunk_ids)):
            raise ValueError("RetrievedContext contains duplicate code chunk IDs.")
        chunks = {item.chunk_id: item for item in code_context.chunks}
        self._validate_evidence_ids(
            analysis.supporting_evidence_ids,
            allowed_evidence,
            "diagnosis",
        )
        self._validate_chunk_ids(
            analysis.relevant_code_chunk_ids, chunks, "diagnosis"
        )
        for fact in analysis.observed_facts:
            if not fact.evidence_ids and not fact.code_chunk_ids:
                raise ValueError(
                    "Every observed fact must cite evidence or retrieved code."
                )
            self._validate_evidence_ids(
                fact.evidence_ids, allowed_evidence, "observed fact"
            )
            self._validate_chunk_ids(
                fact.code_chunk_ids, chunks, "observed fact"
            )
        for alternative in analysis.alternatives:
            self._validate_evidence_ids(
                alternative.supporting_evidence_ids,
                allowed_evidence,
                "alternative hypothesis",
            )

        if analysis.diagnosis_status == DiagnosisStatus.DIAGNOSED:
            if not analysis.root_cause or not analysis.root_cause.strip():
                raise ValueError("A diagnosed result requires a non-empty root cause.")
            if not analysis.supporting_evidence_ids:
                raise ValueError(
                    "A diagnosed root cause requires supporting evidence IDs."
                )
            if not analysis.observed_facts:
                raise ValueError(
                    "A diagnosed result requires at least one cited observed fact."
                )
        elif analysis.diagnosis_status == DiagnosisStatus.INSUFFICIENT_EVIDENCE:
            if analysis.root_cause is not None:
                raise ValueError(
                    "An insufficient-evidence result cannot assert a root cause."
                )
            if analysis.confidence > 0.49:
                raise ValueError(
                    "Insufficient-evidence confidence must not exceed 0.49."
                )
            if not any(item.strip() for item in analysis.missing_evidence):
                raise ValueError(
                    "Insufficient evidence requires a meaningful explanation."
                )
        else:
            raise ValueError("The LLM cannot directly declare diagnosis failure.")

        references = [
            self._code_reference(chunks[chunk_id])
            for chunk_id in self._unique(analysis.relevant_code_chunk_ids)
        ]
        facts = [
            DiagnosticClaim(
                statement=item.statement,
                evidence_ids=item.evidence_ids,
                code_references=[
                    self._code_reference(chunks[chunk_id])
                    for chunk_id in self._unique(item.code_chunk_ids)
                ],
            )
            for item in analysis.observed_facts
        ]
        alternatives = [
            AlternativeDiagnosis(**item.model_dump())
            for item in analysis.alternatives
        ]
        return Diagnosis(
            incident_id=incident.id,
            diagnosis_status=analysis.diagnosis_status,
            root_cause=analysis.root_cause,
            confidence=analysis.confidence,
            supporting_evidence_ids=self._unique(
                analysis.supporting_evidence_ids
            ),
            relevant_code_references=references,
            observed_facts=facts,
            alternatives=alternatives,
            missing_evidence=self._unique(analysis.missing_evidence),
            reasoning_summary=analysis.reasoning_summary,
        )

    @staticmethod
    def _validate_input_relationships(
        incident: Incident, investigation: InvestigationResult
    ) -> None:
        if investigation.incident_id != incident.id:
            raise ValueError(
                "InvestigationResult does not belong to the supplied incident."
            )
        evidence_ids = [item.id for item in investigation.evidence]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("InvestigationResult contains duplicate evidence IDs.")
        allowed = set(evidence_ids)
        for hypothesis in investigation.hypotheses:
            referenced = set(hypothesis.supporting_evidence_ids) | set(
                hypothesis.contradicting_evidence_ids
            )
            if not referenced <= allowed:
                raise ValueError(
                    "Investigation hypothesis references unknown evidence IDs."
                )

    @staticmethod
    def _validate_evidence_ids(
        values: list[UUID], allowed: set[UUID], label: str
    ) -> None:
        unknown = set(values) - allowed
        if unknown:
            raise ValueError(f"{label} referenced unknown evidence IDs.")

    @staticmethod
    def _validate_chunk_ids(
        values: list[str], chunks: dict[str, RetrievedChunk], label: str
    ) -> None:
        unknown = set(values) - set(chunks)
        if unknown:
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
        return sanitized[:limit] + "...[truncated for diagnosis input]"

    @staticmethod
    def _unique(values: list[T]) -> list[T]:
        return list(dict.fromkeys(values))
