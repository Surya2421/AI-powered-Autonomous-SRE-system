from __future__ import annotations

from typing import Protocol

from langgraph.graph import END, START, StateGraph

from agents import (
    CodeIntelligenceAgent,
    DiagnosisAgent,
    InvestigationAgent,
    ResolutionAgent,
)
from models import (
    AuthorizationState,
    Incident,
    PolicyGateDecision,
    PolicyGateOutcome,
    Resolution,
)
from orchestration.contracts import OrchestrationState


class IncidentGraphFactory(Protocol):
    def build(self): ...


class PolicyGate(Protocol):
    def evaluate(
        self, incident: Incident, resolution: Resolution
    ) -> PolicyGateDecision: ...


class InvestigationGraph:
    """Task 002 graph retained for investigation-only API execution."""

    def __init__(self, investigation_agent: InvestigationAgent) -> None:
        self._agent = investigation_agent
        builder = StateGraph(OrchestrationState)
        builder.add_node("investigation", self._investigation_node)
        builder.add_edge(START, "investigation")
        builder.add_edge("investigation", END)
        self._compiled = builder.compile()

    async def _investigation_node(self, state: OrchestrationState) -> dict[str, object]:
        try:
            result = await self._agent.investigate(state.incident)
            return {"investigation": result}
        except Exception as exc:
            return {"errors": [f"Investigation node failed: {type(exc).__name__}"]}

    async def run(self, incident: Incident) -> OrchestrationState:
        result = await self._compiled.ainvoke(OrchestrationState(incident=incident))
        return OrchestrationState.model_validate(result)


class DiagnosticGraph:
    """Investigation -> code intelligence -> diagnosis -> optional resolution/policy."""

    def __init__(
        self,
        investigation_agent: InvestigationAgent,
        code_intelligence_agent: CodeIntelligenceAgent,
        diagnosis_agent: DiagnosisAgent,
        resolution_agent: ResolutionAgent | None = None,
        policy_gate: PolicyGate | None = None,
    ) -> None:
        if policy_gate is not None and resolution_agent is None:
            raise ValueError("Policy gate requires a configured resolution agent.")
        self._investigation_agent = investigation_agent
        self._code_intelligence_agent = code_intelligence_agent
        self._diagnosis_agent = diagnosis_agent
        self._resolution_agent = resolution_agent
        self._policy_gate = policy_gate
        builder = StateGraph(OrchestrationState)
        builder.add_node("investigation", self._investigation_node)
        builder.add_node("code_intelligence", self._code_intelligence_node)
        builder.add_node("diagnosis", self._diagnosis_node)
        builder.add_edge(START, "investigation")
        builder.add_edge("investigation", "code_intelligence")
        builder.add_edge("code_intelligence", "diagnosis")
        if resolution_agent is None:
            builder.add_edge("diagnosis", END)
        else:
            builder.add_node("resolution", self._resolution_node)
            builder.add_edge("diagnosis", "resolution")
            if policy_gate is None:
                builder.add_edge("resolution", END)
            else:
                builder.add_node("policy_gate", self._policy_gate_node)
                builder.add_edge("resolution", "policy_gate")
                builder.add_edge("policy_gate", END)
        self._compiled = builder.compile()

    async def _investigation_node(self, state: OrchestrationState) -> dict[str, object]:
        try:
            result = await self._investigation_agent.investigate(state.incident)
            return {"investigation": result}
        except Exception as exc:
            return {"errors": [f"Investigation node failed: {type(exc).__name__}"]}

    async def _code_intelligence_node(
        self, state: OrchestrationState
    ) -> dict[str, object]:
        if state.investigation is None:
            return {"errors": ["Code Intelligence skipped: investigation unavailable."]}
        try:
            result = await self._code_intelligence_agent.retrieve_context(
                state.incident, state.investigation
            )
            return {"code_context": result}
        except Exception as exc:
            return {
                "errors": [
                    f"Code Intelligence node failed: {type(exc).__name__}"
                ]
            }

    async def _diagnosis_node(self, state: OrchestrationState) -> dict[str, object]:
        if state.investigation is None or state.code_context is None:
            return {"errors": ["Diagnosis skipped: required inputs unavailable."]}
        try:
            result = await self._diagnosis_agent.diagnose(
                state.incident, state.investigation, state.code_context
            )
            return {"diagnosis": result}
        except Exception as exc:
            return {"errors": [f"Diagnosis node failed: {type(exc).__name__}"]}

    async def _resolution_node(self, state: OrchestrationState) -> dict[str, object]:
        if (
            state.investigation is None
            or state.code_context is None
            or state.diagnosis is None
            or self._resolution_agent is None
        ):
            return {"errors": ["Resolution skipped: required inputs unavailable."]}
        try:
            result = await self._resolution_agent.propose_resolution(
                state.incident,
                state.investigation,
                state.code_context,
                state.diagnosis,
            )
            return {"resolution": result}
        except Exception as exc:
            return {"errors": [f"Resolution node failed: {type(exc).__name__}"]}

    async def _policy_gate_node(self, state: OrchestrationState) -> dict[str, object]:
        if state.resolution is None or self._policy_gate is None:
            return {"errors": ["Policy gate skipped: required inputs unavailable."]}
        try:
            result = self._policy_gate.evaluate(state.incident, state.resolution)
            authorization_state = {
                PolicyGateOutcome.AUTO_ALLOWED: AuthorizationState.AUTO_AUTHORIZED,
                PolicyGateOutcome.REQUIRES_APPROVAL: (
                    AuthorizationState.AWAITING_HUMAN_APPROVAL
                ),
                PolicyGateOutcome.FORBIDDEN: AuthorizationState.FORBIDDEN,
            }[result.outcome]
            return {
                "policy_gate_decision": result,
                "authorization_state": authorization_state,
            }
        except Exception as exc:
            return {"errors": [f"Policy gate node failed: {type(exc).__name__}"]}

    async def run(self, incident: Incident) -> OrchestrationState:
        result = await self._compiled.ainvoke(OrchestrationState(incident=incident))
        return OrchestrationState.model_validate(result)
