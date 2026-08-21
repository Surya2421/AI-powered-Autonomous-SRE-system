from __future__ import annotations

from models import (
    BlastRadius,
    Incident,
    PolicyGateDecision,
    PolicyGateOutcome,
    Resolution,
    ResolutionActionType,
    ResolutionStatus,
    RiskLevel,
)


class ResolutionPolicyGate:
    """Deterministically evaluates a stored Resolution proposal; never executes it."""

    _KNOWN_ENVIRONMENTS = frozenset(
        {
            "production",
            "prod",
            "staging",
            "stage",
            "test",
            "testing",
            "development",
            "dev",
            "sandbox",
        }
    )
    _PRODUCTION_ENVIRONMENTS = frozenset({"production", "prod"})
    _SENSITIVE_ACTION_TYPES = frozenset(
        {ResolutionActionType.DATA_CHANGE, ResolutionActionType.ACCESS_CHANGE}
    )
    _WIDE_BLAST_RADII = frozenset(
        {BlastRadius.ENVIRONMENT_WIDE, BlastRadius.GLOBAL}
    )

    def evaluate(
        self, incident: Incident, resolution: Resolution
    ) -> PolicyGateDecision:
        if resolution.incident_id != incident.id:
            raise ValueError("Resolution does not belong to the supplied incident.")

        characteristics = resolution.action_characteristics
        environment = (characteristics.environment or "").strip().lower()

        if (
            resolution.resolution_status != ResolutionStatus.PROPOSED
            or not resolution.proposed_action
        ):
            return self._decision(
                resolution,
                PolicyGateOutcome.FORBIDDEN,
                "proposal-not-evaluable",
                ["Only a validated proposed resolution can pass the policy gate."],
            )

        unknown_reasons: list[str] = []
        if resolution.risk_level is None:
            unknown_reasons.append("Risk level is not classified.")
        if characteristics.action_type == ResolutionActionType.UNKNOWN:
            unknown_reasons.append("Action type is not classified.")
        if characteristics.destructive is None:
            unknown_reasons.append("Destructive impact is not classified.")
        if characteristics.reversible is None:
            unknown_reasons.append("Reversibility is not classified.")
        if characteristics.blast_radius == BlastRadius.UNKNOWN:
            unknown_reasons.append("Blast radius is not classified.")
        if not characteristics.target_service:
            unknown_reasons.append("Target service is not identified.")
        if environment not in self._KNOWN_ENVIRONMENTS:
            unknown_reasons.append("Environment is missing or not recognized.")
        if not characteristics.prerequisites or not resolution.prerequisites:
            unknown_reasons.append("Prerequisites are missing.")
        if (
            not characteristics.rollback_considerations
            or not resolution.rollback_considerations
        ):
            unknown_reasons.append("Rollback considerations are missing.")
        if unknown_reasons:
            return self._decision(
                resolution,
                PolicyGateOutcome.FORBIDDEN,
                "fail-closed-unclassified",
                unknown_reasons,
            )

        if characteristics.target_service != incident.service:
            return self._decision(
                resolution,
                PolicyGateOutcome.FORBIDDEN,
                "target-mismatch",
                ["The proposed target service does not match the incident service."],
            )
        if environment != incident.environment.strip().lower():
            return self._decision(
                resolution,
                PolicyGateOutcome.FORBIDDEN,
                "environment-mismatch",
                ["The proposed environment does not match the incident environment."],
            )
        if characteristics.destructive:
            return self._decision(
                resolution,
                PolicyGateOutcome.FORBIDDEN,
                "destructive-action-forbidden",
                ["Destructive resolution actions are forbidden by default."],
            )
        if not characteristics.reversible:
            return self._decision(
                resolution,
                PolicyGateOutcome.FORBIDDEN,
                "irreversible-action-forbidden",
                ["Irreversible resolution actions are forbidden by default."],
            )
        if characteristics.action_type in self._SENSITIVE_ACTION_TYPES:
            return self._decision(
                resolution,
                PolicyGateOutcome.FORBIDDEN,
                "sensitive-action-forbidden",
                [
                    "Data and access changes are outside the gate's allowed proposal "
                    "classes."
                ],
            )
        if characteristics.blast_radius in self._WIDE_BLAST_RADII:
            return self._decision(
                resolution,
                PolicyGateOutcome.FORBIDDEN,
                "wide-blast-radius-forbidden",
                ["Environment-wide and global blast radii are forbidden by default."],
            )

        if resolution.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}:
            return self._decision(
                resolution,
                PolicyGateOutcome.REQUIRES_APPROVAL,
                "high-risk-requires-approval",
                [
                    f"{resolution.risk_level.value.title()}-risk proposals require "
                    "human approval."
                ],
            )
        if resolution.risk_level == RiskLevel.MEDIUM:
            return self._decision(
                resolution,
                PolicyGateOutcome.REQUIRES_APPROVAL,
                "medium-risk-requires-approval",
                ["Medium-risk proposals require human approval."],
            )
        if environment in self._PRODUCTION_ENVIRONMENTS:
            return self._decision(
                resolution,
                PolicyGateOutcome.REQUIRES_APPROVAL,
                "production-requires-approval",
                ["Production proposals require human approval, including low-risk ones."],
            )
        if characteristics.blast_radius == BlastRadius.MULTI_SERVICE:
            return self._decision(
                resolution,
                PolicyGateOutcome.REQUIRES_APPROVAL,
                "multi-service-requires-approval",
                ["Multi-service proposals require human approval."],
            )

        return self._decision(
            resolution,
            PolicyGateOutcome.AUTO_ALLOWED,
            "low-risk-reversible-nonproduction",
            [
                "The proposal is low risk, reversible, non-destructive, bounded to one "
                "service or instance, and targets a non-production environment."
            ],
        )

    @staticmethod
    def _decision(
        resolution: Resolution,
        outcome: PolicyGateOutcome,
        matched_rule: str,
        rationale: list[str],
    ) -> PolicyGateDecision:
        return PolicyGateDecision(
            incident_id=resolution.incident_id,
            proposed_action=resolution.proposed_action,
            risk_level=resolution.risk_level,
            action_characteristics=resolution.action_characteristics,
            outcome=outcome,
            rationale=rationale,
            matched_rule=matched_rule,
            requires_human_approval=(
                outcome == PolicyGateOutcome.REQUIRES_APPROVAL
            ),
            forbidden=(outcome == PolicyGateOutcome.FORBIDDEN),
        )
