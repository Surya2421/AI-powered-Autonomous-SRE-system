from models import (
    ActionKind,
    Incident,
    PolicyOutcome,
    RemediationAction,
    RiskLevel,
    Severity,
)
from policies import DeterministicPolicyEngine, PolicyRule


def action(kind=ActionKind.RESTART_SERVICE, parameters=None):
    incident = Incident(
        title="Alert", service="api", environment="staging", severity=Severity.HIGH, source="test"
    )
    return RemediationAction(
        incident_id=incident.id,
        kind=kind,
        target="api",
        parameters=parameters or {},
        rationale="Evidence-backed proposal",
        expected_effect="Restore health",
        proposed_by="test",
    )


def test_unknown_action_is_default_denied():
    decision = DeterministicPolicyEngine().evaluate(action(), "production")
    assert decision.outcome == PolicyOutcome.DENY
    assert decision.policy_id == "default-deny"
    assert decision.risk.level == RiskLevel.CRITICAL


def test_explicit_rule_controls_permission():
    engine = DeterministicPolicyEngine([
        PolicyRule(
            policy_id="staging-restart-v1",
            action_kind=ActionKind.RESTART_SERVICE,
            allowed_environments=frozenset({"staging"}),
            risk_level=RiskLevel.LOW,
            risk_score=20,
            outcome=PolicyOutcome.AUTO_APPROVE,
        )
    ])
    assert engine.evaluate(action(), "staging").outcome == PolicyOutcome.AUTO_APPROVE
    assert engine.evaluate(action(), "production").outcome == PolicyOutcome.DENY
