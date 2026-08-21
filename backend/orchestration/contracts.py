from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, Field

from company_brain import RetrievedContext
from models import (
    AuthorizationState,
    Diagnosis,
    Incident,
    InvestigationResult,
    PolicyDecision,
    PolicyGateDecision,
    RemediationAction,
    Resolution,
    VerificationResult,
)


class OrchestrationState(BaseModel):
    incident: Incident
    investigation: InvestigationResult | None = None
    code_context: RetrievedContext | None = None
    diagnosis: Diagnosis | None = None
    resolution: Resolution | None = None
    policy_gate_decision: PolicyGateDecision | None = None
    authorization_state: AuthorizationState | None = None
    proposed_actions: list[RemediationAction] = Field(default_factory=list)
    policy_decisions: list[PolicyDecision] = Field(default_factory=list)
    verification: VerificationResult | None = None
    errors: list[str] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}


class IncidentOrchestrator(Protocol):
    async def run(self, incident: Incident) -> OrchestrationState: ...


class OrchestratorNotConfiguredError(RuntimeError):
    pass


class NotConfiguredOrchestrator:
    async def run(self, incident: Incident) -> OrchestrationState:
        raise OrchestratorNotConfiguredError(
            "No real agent graph is configured. The skeleton will not fabricate agent output."
        )
