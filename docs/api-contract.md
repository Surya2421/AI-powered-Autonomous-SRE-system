# API contract

All operational routes use `/api/v1`. Task 010 contracts are strict and frozen where appropriate.

## Recovery endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/recovery/plan` | Generate and gate one proposal from current stored state |
| `GET` | `/api/v1/incidents/{incident_id}/recovery` | Return the latest stored RecoveryActionPlan |

## RecoveryPlanRequest

```json
{
  "incident_id": "<uuid>",
  "execution_id": "<uuid>",
  "resolution_id": "<uuid>",
  "verification_id": "<uuid>"
}
```

Extra fields—including commands, ExecutionResult, VerificationResult, shell input, rollback parameters, and external escalation destinations—are rejected with 422.

## Responses

| Status | Condition |
| --- | --- |
| `200` | Proposal or explicit No Safe Action plan created and persisted |
| `404` | Incident, Execution, Resolution, Verification, or Policy missing |
| `409` | Stale/mismatched relationships or ineligible Verification lifecycle |
| `422` | Malformed request or extra fields |

No external dependency is required, so Task 010 does not return 503 under normal deterministic operation.

## RecoveryActionPlan

| Field | Meaning |
| --- | --- |
| `plan_id` | Immutable plan UUID |
| relationship IDs | Exact Incident, Execution, Resolution, Verification, and source Policy IDs |
| `verification_status` | Eligible source state: Not Recovered or Inconclusive |
| `status` | `rollback_proposed`, `escalation_proposed`, or `no_safe_action` |
| `proposal_type` | `rollback`, `escalation`, or `none` |
| `rollback_proposal` | Typed bounded reversal proposal or null |
| `escalation_proposal` | Human-review proposal or null |
| `no_safe_action_reason` | Fail-closed reason or null |
| `decision` | Deterministic RecoveryEscalationDecision |
| `created_at` | UTC creation time |

Exactly one of rollback proposal, escalation proposal, or no-safe-action reason must be present.

## RollbackProposal

The model contains rollback type, target services, environment, risk, blast radius, reversible/destructive/bounded flags, rationale, stored verification evidence IDs, assumptions, missing information, rollback considerations, and creation time. It has no command, executable parameter, credential, endpoint, or infrastructure client field.

## EscalationProposal

The model identifies a human review category and descriptive target team, plus evidence IDs, assumptions, missing information, and rollback considerations. It does not invoke an external paging or ticketing system.

## RecoveryEscalationDecision

| Outcome | Flags |
| --- | --- |
| `forbidden` | `forbidden=true`, no approval requirement, not eligible |
| `requires_approval` | `requires_human_approval=true`, not eligible |
| `eligible_for_future_execution` | eligible flag true, no approval object created |

The decision also records its plan relationship, source IDs, proposal type, rationale, matched rule, and timestamp.

## Events

| Event | Meaning |
| --- | --- |
| `recovery.plan.created` | Immutable plan persisted |
| `recovery.plan.forbidden` | Deterministic gate forbids future execution |
| `recovery.plan.requires_approval` | Proposal requires a later explicit approval workflow |
| `recovery.plan.eligible` | Proposal could be considered by a future executor |

Event payloads contain only identifiers and status metadata. They exclude evidence bodies, commands, secrets, credentials, authorization headers, and infrastructure output.

## Critical non-equivalence

`eligible_for_future_execution` does not execute rollback, grant approval, retry the original action, send an escalation, or mutate infrastructure. It is a planning-policy state only.
