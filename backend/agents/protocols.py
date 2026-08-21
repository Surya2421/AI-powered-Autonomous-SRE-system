from typing import Protocol

from company_brain.protocols import RetrievedContext
from models import (
    Diagnosis,
    ExecutionResult,
    Incident,
    InvestigationResult,
    RecoveryCriteria,
    Resolution,
    VerificationResult,
)


class InvestigationAgent(Protocol):
    async def investigate(self, incident: Incident) -> InvestigationResult: ...


class CodeIntelligenceAgent(Protocol):
    async def retrieve_context(
        self,
        incident: Incident,
        investigation: InvestigationResult,
        *,
        query: str | None = None,
        limit: int = 10,
        repository_id: str | None = None,
    ) -> RetrievedContext: ...


class DiagnosisAgent(Protocol):
    async def diagnose(
        self,
        incident: Incident,
        investigation: InvestigationResult,
        code_context: RetrievedContext,
    ) -> Diagnosis: ...


class ResolutionAgent(Protocol):
    async def propose_resolution(
        self,
        incident: Incident,
        investigation: InvestigationResult,
        code_context: RetrievedContext,
        diagnosis: Diagnosis,
    ) -> Resolution: ...


class VerificationAgent(Protocol):
    async def verify(
        self,
        incident: Incident,
        execution: ExecutionResult,
        resolution: Resolution,
        criteria: RecoveryCriteria,
    ) -> VerificationResult: ...
