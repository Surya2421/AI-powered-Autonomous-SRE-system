from __future__ import annotations

import pytest

from models import (
    ActionCharacteristics,
    AuthorizationState,
    BlastRadius,
    Incident,
    PolicyGateOutcome,
    Resolution,
    ResolutionActionType,
    ResolutionStatus,
    RiskLevel,
    Severity,
)
from orchestration import DiagnosticGraph
from policies import ResolutionPolicyGate
from tests.test_resolution import make_inputs


def make_incident(environment: str = "test") -> Incident:
    return Incident(
        title="Checkout timeout",
        service="checkout-api",
        environment=environment,
        severity=Severity.HIGH,
        source="policy-gate-test",
    )


def make_resolution(
    incident: Incident,
    *,
    risk_level: RiskLevel = RiskLevel.LOW,
    action_type: ResolutionActionType = ResolutionActionType.CONFIGURATION_CHANGE,
    destructive: bool | None = False,
    reversible: bool | None = True,
    blast_radius: BlastRadius = BlastRadius.SINGLE_SERVICE,
) -> Resolution:
    prerequisites = ["Confirm the current value and service-owner scope."]
    rollback = ["Preserve the previous value for rollback."]
    return Resolution(
        incident_id=incident.id,
        resolution_status=ResolutionStatus.PROPOSED,
        proposed_action="Align the checkout timeout with the validated upstream budget.",
        rationale="The validated diagnosis supports a bounded configuration change.",
        confidence=0.84,
        expected_outcome="Timeout failures should decrease.",
        risk_level=risk_level,
        action_characteristics=ActionCharacteristics(
            action_type=action_type,
            target_service=incident.service,
            environment=incident.environment,
            destructive=destructive,
            reversible=reversible,
            blast_radius=blast_radius,
            prerequisites=prerequisites,
            rollback_considerations=rollback,
        ),
        prerequisites=prerequisites,
        rollback_considerations=rollback,
    )


def test_low_risk_reversible_nonproduction_action_is_auto_allowed():
    incident = make_incident()
    decision = ResolutionPolicyGate().evaluate(
        incident, make_resolution(incident)
    )

    assert decision.outcome == PolicyGateOutcome.AUTO_ALLOWED
    assert decision.matched_rule == "low-risk-reversible-nonproduction"
    assert decision.requires_human_approval is False
    assert decision.forbidden is False


def test_high_risk_action_requires_human_approval():
    incident = make_incident()
    decision = ResolutionPolicyGate().evaluate(
        incident, make_resolution(incident, risk_level=RiskLevel.HIGH)
    )

    assert decision.outcome == PolicyGateOutcome.REQUIRES_APPROVAL
    assert decision.requires_human_approval is True
    assert decision.forbidden is False


def test_destructive_action_is_forbidden():
    incident = make_incident()
    decision = ResolutionPolicyGate().evaluate(
        incident, make_resolution(incident, destructive=True)
    )

    assert decision.outcome == PolicyGateOutcome.FORBIDDEN
    assert decision.matched_rule == "destructive-action-forbidden"
    assert decision.forbidden is True


def test_unknown_action_characteristics_fail_closed_to_forbidden():
    incident = make_incident()
    resolution = make_resolution(incident)
    resolution.action_characteristics = ActionCharacteristics()

    decision = ResolutionPolicyGate().evaluate(incident, resolution)

    assert decision.outcome == PolicyGateOutcome.FORBIDDEN
    assert decision.matched_rule == "fail-closed-unclassified"
    assert decision.forbidden is True
    assert len(decision.rationale) >= 1


def test_irreversible_and_wide_blast_actions_are_forbidden():
    incident = make_incident()
    irreversible = ResolutionPolicyGate().evaluate(
        incident, make_resolution(incident, reversible=False)
    )
    wide = ResolutionPolicyGate().evaluate(
        incident,
        make_resolution(incident, blast_radius=BlastRadius.ENVIRONMENT_WIDE),
    )

    assert irreversible.outcome == PolicyGateOutcome.FORBIDDEN
    assert irreversible.matched_rule == "irreversible-action-forbidden"
    assert wide.outcome == PolicyGateOutcome.FORBIDDEN
    assert wide.matched_rule == "wide-blast-radius-forbidden"


def test_low_risk_production_action_still_requires_approval():
    incident = make_incident("production")
    decision = ResolutionPolicyGate().evaluate(
        incident, make_resolution(incident)
    )

    assert decision.outcome == PolicyGateOutcome.REQUIRES_APPROVAL
    assert decision.matched_rule == "production-requires-approval"


def test_resolution_for_another_incident_is_rejected():
    incident = make_incident()
    other = make_incident()

    with pytest.raises(ValueError, match="does not belong"):
        ResolutionPolicyGate().evaluate(incident, make_resolution(other))


def test_policy_gate_has_no_llm_or_execution_dependency():
    gate = ResolutionPolicyGate()
    attribute_names = " ".join(vars(gate)).lower()
    assert "llm" not in attribute_names
    assert "execution" not in attribute_names
    assert "tool" not in attribute_names


@pytest.mark.asyncio
async def test_diagnostic_graph_runs_policy_as_optional_fifth_node():
    incident, investigation, context, diagnosis = make_inputs()
    resolution = make_resolution(incident, risk_level=RiskLevel.MEDIUM)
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

    class PolicyStub:
        def evaluate(self, supplied, supplied_resolution):
            calls.append("policy_gate")
            return ResolutionPolicyGate().evaluate(supplied, supplied_resolution)

    state = await DiagnosticGraph(
        InvestigationStub(),
        CodeStub(),
        DiagnosisStub(),
        ResolutionStub(),
        PolicyStub(),
    ).run(incident)

    assert calls == [
        "investigation",
        "code_intelligence",
        "diagnosis",
        "resolution",
        "policy_gate",
    ]
    assert state.policy_gate_decision is not None
    assert state.policy_gate_decision.outcome == PolicyGateOutcome.REQUIRES_APPROVAL
    assert state.authorization_state == AuthorizationState.AWAITING_HUMAN_APPROVAL
