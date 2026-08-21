from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from models import (
    ActionKind,
    PolicyDecision,
    PolicyOutcome,
    RemediationAction,
    RiskAssessment,
    RiskLevel,
)


@dataclass(frozen=True, slots=True)
class PolicyRule:
    policy_id: str
    action_kind: ActionKind
    allowed_environments: frozenset[str]
    risk_level: RiskLevel
    risk_score: int
    outcome: PolicyOutcome
    max_scale_replicas: int | None = None


class PolicyEngine(Protocol):
    def evaluate(self, action: RemediationAction, environment: str) -> PolicyDecision: ...


class DeterministicPolicyEngine:
    """Exact-match rules with default deny. No model output can alter these rules."""

    def __init__(self, rules: list[PolicyRule] | None = None) -> None:
        self._rules = tuple(rules or [])

    def evaluate(self, action: RemediationAction, environment: str) -> PolicyDecision:
        rule = next(
            (
                candidate
                for candidate in self._rules
                if candidate.action_kind == action.kind
                and environment in candidate.allowed_environments
            ),
            None,
        )
        if rule is None:
            return self._deny(
                action, "No explicit policy rule permits this action and environment."
            )

        if action.kind == ActionKind.SCALE_SERVICE and rule.max_scale_replicas is not None:
            requested = action.parameters.get("replicas")
            if not isinstance(requested, int) or requested > rule.max_scale_replicas:
                return self._deny(
                    action,
                    "Requested replica count exceeds the configured policy limit.",
                )

        risk = RiskAssessment(
            action_id=action.id,
            level=rule.risk_level,
            score=rule.risk_score,
            reasons=[f"Matched deterministic rule {rule.policy_id}."],
        )
        return PolicyDecision(
            action_id=action.id,
            outcome=rule.outcome,
            policy_id=rule.policy_id,
            reasons=["Decision produced by an explicit deterministic policy rule."],
            risk=risk,
        )

    @staticmethod
    def _deny(action: RemediationAction, reason: str) -> PolicyDecision:
        risk = RiskAssessment(
            action_id=action.id,
            level=RiskLevel.CRITICAL,
            score=100,
            reasons=[reason],
        )
        return PolicyDecision(
            action_id=action.id,
            outcome=PolicyOutcome.DENY,
            policy_id="default-deny",
            reasons=[reason],
            risk=risk,
        )
