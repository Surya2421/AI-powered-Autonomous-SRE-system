from __future__ import annotations

from asyncio import Lock
from typing import Protocol
from uuid import UUID

from company_brain import RetrievedContext
from models import (
    ActionExecutionRecord,
    Diagnosis,
    Incident,
    IncidentEvent,
    InvestigationResult,
    PolicyGateDecision,
    ProposalApproval,
    RecoveryActionPlan,
    Resolution,
    VerificationResult,
)


class IncidentRepository(Protocol):
    async def add(self, incident: Incident) -> Incident: ...
    async def get(self, incident_id: UUID) -> Incident | None: ...
    async def list(self) -> list[Incident]: ...


class IncidentEventRepository(Protocol):
    async def append(self, event: IncidentEvent) -> IncidentEvent: ...
    async def list_for_incident(self, incident_id: UUID) -> list[IncidentEvent]: ...


class InvestigationRepository(Protocol):
    async def save(self, result: InvestigationResult) -> InvestigationResult: ...
    async def get(self, incident_id: UUID) -> InvestigationResult | None: ...


class CodeContextRepository(Protocol):
    async def save(self, incident_id: UUID, result: RetrievedContext) -> RetrievedContext: ...
    async def get(self, incident_id: UUID) -> RetrievedContext | None: ...


class DiagnosisRepository(Protocol):
    async def save(self, result: Diagnosis) -> Diagnosis: ...
    async def get(self, incident_id: UUID) -> Diagnosis | None: ...


class ResolutionRepository(Protocol):
    async def save(self, result: Resolution) -> Resolution: ...
    async def get(self, incident_id: UUID) -> Resolution | None: ...


class PolicyGateRepository(Protocol):
    async def save(self, decision: PolicyGateDecision) -> PolicyGateDecision: ...
    async def get(self, incident_id: UUID) -> PolicyGateDecision | None: ...


class ProposalApprovalRepository(Protocol):
    async def save(self, approval: ProposalApproval) -> ProposalApproval: ...
    async def get(self, approval_id: UUID) -> ProposalApproval | None: ...
    async def get_for_incident(self, incident_id: UUID) -> ProposalApproval | None: ...
    async def list(self) -> list[ProposalApproval]: ...


class ExecutionRepository(Protocol):
    async def claim(
        self, record: ActionExecutionRecord
    ) -> tuple[bool, ActionExecutionRecord | None]: ...
    async def save(self, record: ActionExecutionRecord) -> ActionExecutionRecord: ...
    async def get_by_idempotency_key(
        self, idempotency_key: str
    ) -> ActionExecutionRecord | None: ...
    async def get_for_incident(
        self, incident_id: UUID
    ) -> ActionExecutionRecord | None: ...
    async def get(self, execution_id: UUID) -> ActionExecutionRecord | None: ...


class VerificationRepository(Protocol):
    async def save(self, result: VerificationResult) -> VerificationResult: ...
    async def get(self, incident_id: UUID) -> VerificationResult | None: ...


class RecoveryPlanRepository(Protocol):
    async def save(self, plan: RecoveryActionPlan) -> RecoveryActionPlan: ...
    async def get(self, incident_id: UUID) -> RecoveryActionPlan | None: ...


class InMemoryIncidentRepository:
    """Development adapter that stores only real submissions; not production persistence."""

    def __init__(self) -> None:
        self._items: dict[UUID, Incident] = {}
        self._lock = Lock()

    async def add(self, incident: Incident) -> Incident:
        async with self._lock:
            self._items[incident.id] = incident
        return incident

    async def get(self, incident_id: UUID) -> Incident | None:
        return self._items.get(incident_id)

    async def list(self) -> list[Incident]:
        return sorted(self._items.values(), key=lambda item: item.detected_at, reverse=True)


class InMemoryInvestigationRepository:
    """Process-local storage for investigation results produced by real agent runs."""

    def __init__(self) -> None:
        self._items: dict[UUID, InvestigationResult] = {}
        self._lock = Lock()

    async def save(self, result: InvestigationResult) -> InvestigationResult:
        async with self._lock:
            self._items[result.incident_id] = result
        return result

    async def get(self, incident_id: UUID) -> InvestigationResult | None:
        return self._items.get(incident_id)


class InMemoryCodeContextRepository:
    """Process-local storage for real retrieval results produced by indexed content."""

    def __init__(self) -> None:
        self._items: dict[UUID, RetrievedContext] = {}
        self._lock = Lock()

    async def save(
        self, incident_id: UUID, result: RetrievedContext
    ) -> RetrievedContext:
        async with self._lock:
            self._items[incident_id] = result
        return result

    async def get(self, incident_id: UUID) -> RetrievedContext | None:
        return self._items.get(incident_id)


class InMemoryDiagnosisRepository:
    """Process-local storage for validated Diagnosis Agent results."""

    def __init__(self) -> None:
        self._items: dict[UUID, Diagnosis] = {}
        self._lock = Lock()

    async def save(self, result: Diagnosis) -> Diagnosis:
        async with self._lock:
            self._items[result.incident_id] = result
        return result

    async def get(self, incident_id: UUID) -> Diagnosis | None:
        return self._items.get(incident_id)


class InMemoryResolutionRepository:
    """Process-local storage for validated proposal-only Resolution results."""

    def __init__(self) -> None:
        self._items: dict[UUID, Resolution] = {}
        self._lock = Lock()

    async def save(self, result: Resolution) -> Resolution:
        async with self._lock:
            self._items[result.incident_id] = result
        return result

    async def get(self, incident_id: UUID) -> Resolution | None:
        return self._items.get(incident_id)


class InMemoryPolicyGateRepository:
    """Process-local storage for deterministic policy gate decisions."""

    def __init__(self) -> None:
        self._items: dict[UUID, PolicyGateDecision] = {}
        self._lock = Lock()

    async def save(self, decision: PolicyGateDecision) -> PolicyGateDecision:
        async with self._lock:
            self._items[decision.incident_id] = decision
        return decision

    async def get(self, incident_id: UUID) -> PolicyGateDecision | None:
        return self._items.get(incident_id)


class InMemoryProposalApprovalRepository:
    """Process-local approval state; no execution or infrastructure capability."""

    def __init__(self) -> None:
        self._items: dict[UUID, ProposalApproval] = {}
        self._by_incident: dict[UUID, UUID] = {}
        self._lock = Lock()

    async def save(self, approval: ProposalApproval) -> ProposalApproval:
        async with self._lock:
            self._items[approval.approval_id] = approval
            self._by_incident[approval.incident_id] = approval.approval_id
        return approval

    async def get(self, approval_id: UUID) -> ProposalApproval | None:
        return self._items.get(approval_id)

    async def get_for_incident(self, incident_id: UUID) -> ProposalApproval | None:
        approval_id = self._by_incident.get(incident_id)
        return self._items.get(approval_id) if approval_id else None

    async def list(self) -> list[ProposalApproval]:
        return sorted(
            self._items.values(),
            key=lambda item: item.requested_at,
            reverse=True,
        )


class InMemoryExecutionRepository:
    """Process-local execution records with atomic idempotency-key ownership."""

    def __init__(self) -> None:
        self._items: dict[UUID, ActionExecutionRecord] = {}
        self._by_idempotency: dict[str, UUID] = {}
        self._by_incident: dict[UUID, UUID] = {}
        self._lock = Lock()

    async def claim(
        self, record: ActionExecutionRecord
    ) -> tuple[bool, ActionExecutionRecord | None]:
        key = record.request.idempotency_key
        async with self._lock:
            existing_id = self._by_idempotency.get(key)
            if existing_id is not None:
                return False, self._items.get(existing_id)
            execution_id = record.result.execution_id
            self._items[execution_id] = record
            self._by_idempotency[key] = execution_id
            self._by_incident[record.result.incident_id] = execution_id
            return True, None

    async def save(self, record: ActionExecutionRecord) -> ActionExecutionRecord:
        async with self._lock:
            execution_id = record.result.execution_id
            self._items[execution_id] = record
            self._by_idempotency[record.request.idempotency_key] = execution_id
            self._by_incident[record.result.incident_id] = execution_id
        return record

    async def get_by_idempotency_key(
        self, idempotency_key: str
    ) -> ActionExecutionRecord | None:
        execution_id = self._by_idempotency.get(idempotency_key)
        return self._items.get(execution_id) if execution_id else None

    async def get_for_incident(
        self, incident_id: UUID
    ) -> ActionExecutionRecord | None:
        execution_id = self._by_incident.get(incident_id)
        return self._items.get(execution_id) if execution_id else None

    async def get(self, execution_id: UUID) -> ActionExecutionRecord | None:
        return self._items.get(execution_id)


class InMemoryVerificationRepository:
    """Process-local storage for immutable read-only recovery assessments."""

    def __init__(self) -> None:
        self._items: dict[UUID, VerificationResult] = {}
        self._lock = Lock()

    async def save(self, result: VerificationResult) -> VerificationResult:
        async with self._lock:
            self._items[result.incident_id] = result
        return result

    async def get(self, incident_id: UUID) -> VerificationResult | None:
        return self._items.get(incident_id)


class InMemoryRecoveryPlanRepository:
    """Process-local proposal-only recovery plans; never executes a proposal."""

    def __init__(self) -> None:
        self._items: dict[UUID, RecoveryActionPlan] = {}
        self._lock = Lock()

    async def save(self, plan: RecoveryActionPlan) -> RecoveryActionPlan:
        async with self._lock:
            self._items[plan.incident_id] = plan
        return plan

    async def get(self, incident_id: UUID) -> RecoveryActionPlan | None:
        return self._items.get(incident_id)
