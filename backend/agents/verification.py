from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from models import (
    ExecutionResult,
    ExecutionStatus,
    Incident,
    RecoveryCriteria,
    Resolution,
    VerificationAssessment,
    VerificationEvidence,
    VerificationEvidenceType,
    VerificationResult,
    VerificationStatus,
)
from tools import ServiceReadTools, ToolObservation, ToolResultStatus


class VerificationRelationshipError(ValueError):
    pass


class VerificationLifecycleError(ValueError):
    pass


class DeterministicPostExecutionVerificationAgent:
    """Collects fresh read-only observations and evaluates explicit criteria only."""

    verifier_type = "deterministic-read-only"
    _TOOL_TYPES = {
        "get_service_health": VerificationEvidenceType.SERVICE_HEALTH,
        "get_logs": VerificationEvidenceType.LOGS,
        "get_metrics": VerificationEvidenceType.METRICS,
        "get_recent_deployments": VerificationEvidenceType.DEPLOYMENTS,
    }
    _METRIC_NAMES = ["availability", "error_rate", "latency_ms"]
    _SENSITIVE_KEY_PARTS = (
        "password",
        "secret",
        "token",
        "credential",
        "authorization",
        "api_key",
        "apikey",
    )

    def __init__(self, read_tools: ServiceReadTools) -> None:
        self._read_tools = read_tools

    async def verify(
        self,
        incident: Incident,
        execution: ExecutionResult,
        resolution: Resolution,
        criteria: RecoveryCriteria,
    ) -> VerificationResult:
        started_at = datetime.now(UTC)
        self._validate_relationships(incident, execution, resolution, criteria)
        self._validate_lifecycle(execution)

        observations, collection_errors = await self._collect(
            incident, execution, started_at
        )
        evidence: list[VerificationEvidence] = []
        missing: list[str] = []
        errors = list(collection_errors)
        contradictory = False

        for observation in observations:
            tool_name = observation.query.tool_name
            evidence_type = self._TOOL_TYPES[tool_name]
            if observation.status != ToolResultStatus.SUCCESS:
                missing.append(f"{evidence_type.value} evidence unavailable")
                if observation.status == ToolResultStatus.ERROR:
                    errors.append(f"{tool_name}: read-only observation failed")
                continue
            if observation.collected_at < execution.completed_at:
                missing.append(f"{evidence_type.value} evidence is stale")
                continue
            if observation.collected_at > started_at:
                missing.append(f"{evidence_type.value} timestamp is in the future")
                continue
            safe_values = self._sanitize(observation.data)
            contradictory = contradictory or bool(
                isinstance(safe_values, dict) and safe_values.get("contradictory")
            )
            evidence.append(
                VerificationEvidence(
                    evidence_type=evidence_type,
                    tool_name=tool_name,
                    source=observation.source,
                    collected_at=observation.collected_at,
                    query=self._sanitize(observation.query.model_dump(mode="json")),
                    result_status=observation.status.value,
                    observed_values=safe_values,
                    raw_reference=self._safe_reference(observation.raw_reference),
                )
            )

        available_types = {item.evidence_type for item in evidence}
        for required in criteria.required_evidence_types:
            if required not in available_types:
                missing.append(f"required {required.value} evidence missing")

        assessments = self._assess(criteria, evidence)
        status, summary, confidence = self._classify(
            execution,
            criteria,
            evidence,
            assessments,
            missing,
            errors,
            contradictory,
        )
        return VerificationResult(
            incident_id=incident.id,
            execution_id=execution.execution_id,
            resolution_id=resolution.id,
            status=status,
            summary=summary,
            confidence=confidence,
            evidence=evidence,
            criteria=criteria,
            assessments=assessments,
            observed_values={
                item.evidence_type.value: item.observed_values for item in evidence
            },
            missing_evidence=self._unique(missing),
            errors=self._unique(errors),
            started_at=started_at,
            verifier_type=self.verifier_type,
        )

    async def _collect(
        self,
        incident: Incident,
        execution: ExecutionResult,
        end: datetime,
    ) -> tuple[list[ToolObservation], list[str]]:
        calls = [
            self._read_tools.get_service_health(
                incident.service, incident.environment
            ),
            self._read_tools.get_logs(
                incident.service,
                incident.environment,
                execution.completed_at,
                end,
                query=None,
            ),
            self._read_tools.get_metrics(
                incident.service,
                incident.environment,
                execution.completed_at,
                end,
                metric_names=self._METRIC_NAMES,
            ),
            self._read_tools.get_recent_deployments(
                incident.service, incident.environment, limit=10
            ),
        ]
        results = await asyncio.gather(*calls, return_exceptions=True)
        observations: list[ToolObservation] = []
        errors: list[str] = []
        for tool_name, result in zip(self._TOOL_TYPES, results, strict=True):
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
                        message="Read-only tool raised an exception.",
                    )
                )
            else:
                observations.append(result)
        return observations, errors

    def _assess(
        self,
        criteria: RecoveryCriteria,
        evidence: list[VerificationEvidence],
    ) -> list[VerificationAssessment]:
        by_type = {item.evidence_type: item for item in evidence}
        assessments: list[VerificationAssessment] = []

        if criteria.expected_health_state is not None:
            item = by_type.get(VerificationEvidenceType.SERVICE_HEALTH)
            observed = self._extract_health(item.observed_values) if item else None
            assessments.append(
                self._assessment(
                    "expected_health_state",
                    observed,
                    criteria.expected_health_state,
                    (
                        observed.lower() == criteria.expected_health_state.lower()
                        if isinstance(observed, str)
                        else None
                    ),
                    item,
                )
            )

        metrics = by_type.get(VerificationEvidenceType.METRICS)
        metric_values = metrics.observed_values if metrics else {}
        if criteria.minimum_availability is not None:
            observed = self._number(metric_values, "availability")
            assessments.append(
                self._assessment(
                    "minimum_availability",
                    observed,
                    criteria.minimum_availability,
                    observed >= criteria.minimum_availability if observed is not None else None,
                    metrics,
                )
            )
        if criteria.maximum_error_rate is not None:
            observed = self._number(metric_values, "error_rate")
            assessments.append(
                self._assessment(
                    "maximum_error_rate",
                    observed,
                    criteria.maximum_error_rate,
                    observed <= criteria.maximum_error_rate if observed is not None else None,
                    metrics,
                )
            )
        if criteria.maximum_latency_ms is not None:
            observed = self._number(metric_values, "latency_ms")
            assessments.append(
                self._assessment(
                    "maximum_latency_ms",
                    observed,
                    criteria.maximum_latency_ms,
                    observed <= criteria.maximum_latency_ms if observed is not None else None,
                    metrics,
                )
            )
        return assessments

    @staticmethod
    def _classify(
        execution: ExecutionResult,
        criteria: RecoveryCriteria,
        evidence: list[VerificationEvidence],
        assessments: list[VerificationAssessment],
        missing: list[str],
        errors: list[str],
        contradictory: bool,
    ) -> tuple[VerificationStatus, str, float]:
        if not evidence and errors:
            return (
                VerificationStatus.VERIFICATION_FAILED,
                "Verification tools failed before usable fresh evidence was collected.",
                0,
            )
        if execution.execution_status == ExecutionStatus.FAILED:
            return (
                VerificationStatus.INCONCLUSIVE,
                "Fresh state may be observed, but a failed execution cannot be credited "
                "with recovery.",
                0.25 if evidence else 0,
            )
        if not assessments:
            return (
                VerificationStatus.INCONCLUSIVE,
                "No deterministic recovery threshold was configured; expected outcome "
                "text alone is not proof of recovery.",
                0,
            )
        if contradictory:
            return (
                VerificationStatus.INCONCLUSIVE,
                "Fresh evidence was explicitly contradictory.",
                0.25,
            )
        if missing or any(item.satisfied is None for item in assessments):
            known = [item for item in assessments if item.satisfied is not None]
            confidence = min(0.49, len(known) / max(len(assessments), 1) * 0.49)
            return (
                VerificationStatus.INCONCLUSIVE,
                "Fresh evidence was insufficient to evaluate every required recovery "
                "criterion.",
                confidence,
            )
        violated = [item for item in assessments if item.satisfied is False]
        if violated:
            confidence = min(0.95, 0.65 + 0.1 * len(violated))
            return (
                VerificationStatus.NOT_RECOVERED,
                "Fresh read-only evidence demonstrates that one or more recovery "
                "criteria are not satisfied.",
                confidence,
            )
        return (
            VerificationStatus.RECOVERED,
            "Fresh read-only evidence satisfies all configured recovery criteria. This "
            "assesses current state and does not prove that an execution caused recovery.",
            min(0.95, 0.7 + 0.05 * len(assessments)),
        )

    @staticmethod
    def _validate_relationships(
        incident: Incident,
        execution: ExecutionResult,
        resolution: Resolution,
        criteria: RecoveryCriteria,
    ) -> None:
        if execution.incident_id != incident.id:
            raise VerificationRelationshipError(
                "Execution does not belong to the Incident."
            )
        if resolution.incident_id != incident.id:
            raise VerificationRelationshipError(
                "Resolution does not belong to the Incident."
            )
        if execution.resolution_id != resolution.id:
            raise VerificationRelationshipError(
                "Execution does not reference the current Resolution."
            )
        if criteria.service != incident.service:
            raise VerificationRelationshipError(
                "Recovery criteria service does not match the Incident."
            )
        if criteria.environment.strip().lower() != incident.environment.strip().lower():
            raise VerificationRelationshipError(
                "Recovery criteria environment does not match the Incident."
            )

    @staticmethod
    def _validate_lifecycle(execution: ExecutionResult) -> None:
        if execution.execution_status in {
            ExecutionStatus.NOT_STARTED,
            ExecutionStatus.VALIDATING,
            ExecutionStatus.RUNNING,
            ExecutionStatus.REJECTED,
            ExecutionStatus.SKIPPED,
        }:
            raise VerificationLifecycleError(
                f"Execution status {execution.execution_status.value} is not eligible "
                "for post-execution verification."
            )
        if execution.execution_status == ExecutionStatus.IDEMPOTENT_REPLAY:
            raise VerificationLifecycleError(
                "Idempotent replay must resolve to its stored original execution result."
            )

    @staticmethod
    def _assessment(
        criterion: str,
        observed: str | float | bool | None,
        expected: str | float | bool,
        satisfied: bool | None,
        evidence: VerificationEvidence | None,
    ) -> VerificationAssessment:
        reason = (
            f"Observed {observed!r}; required {expected!r}."
            if observed is not None
            else f"No fresh value was available; required {expected!r}."
        )
        return VerificationAssessment(
            criterion=criterion,
            satisfied=satisfied,
            observed_value=observed,
            reason=reason,
            evidence_ids=[evidence.id] if evidence else [],
        )

    @staticmethod
    def _extract_health(values: dict[str, Any]) -> str | None:
        for key in ("status", "state", "health"):
            value = values.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    @staticmethod
    def _number(values: dict[str, Any], key: str) -> float | None:
        source = values.get("metrics") if isinstance(values.get("metrics"), dict) else values
        value = source.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)

    @classmethod
    def _sanitize(cls, value: Any) -> Any:
        if isinstance(value, dict):
            safe: dict[str, Any] = {}
            for key, item in value.items():
                if any(part in key.lower() for part in cls._SENSITIVE_KEY_PARTS):
                    safe[key] = "[REDACTED]"
                else:
                    safe[key] = cls._sanitize(item)
            return safe
        if isinstance(value, list):
            return [cls._sanitize(item) for item in value]
        return value

    @classmethod
    def _safe_reference(cls, value: str | None) -> str | None:
        if value is None:
            return None
        lowered = value.lower()
        if any(part in lowered for part in cls._SENSITIVE_KEY_PARTS):
            return "[REDACTED_REFERENCE]"
        return value

    @staticmethod
    def _unique(values: list[str]) -> list[str]:
        return list(dict.fromkeys(value for value in values if value))
