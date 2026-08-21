# AI-powered Autonomous SRE System

A production-oriented control-plane prototype for evidence-grounded SRE analysis, guarded dry-run execution, independent verification, and proposal-only recovery planning. The implemented architecture now completes the decision loop from Incident through a deterministic Recovery / Escalation policy gate.

## Implemented flow

```text
Incident
  -> Investigation
  -> Code Intelligence
  -> Diagnosis
  -> Resolution proposal
  -> Deterministic Policy & Risk Gate
  -> Human Approval when required
  -> Guarded typed Execution (dry-run only)
  -> Fresh read-only Verification
  -> Rollback Planning / Recovery Escalation Gate
```

> **Task 010 produces plans and policy decisions only. It does not execute rollback, retry an action, mutate infrastructure, or send an external escalation.**

## Planning eligibility

Only stored `not_recovered` and `inconclusive` Verification results may enter Task 010. Recovered rejects planning because no recovery action is justified. Verification Failed also rejects planning rather than silently becoming a rollback proposal.

| Verification state | Deterministic planning result |
| --- | --- |
| `not_recovered` | Bounded rollback proposal when semantics and evidence are safe; otherwise no safe action |
| `inconclusive` | Human-review escalation proposal only |
| `recovered` | Planning rejected |
| `verification_failed` | Planning rejected |

## Recovery policy outcomes

| Outcome | Meaning |
| --- | --- |
| `forbidden` | The proposal is unknown, unsafe, destructive, irreversible, mismatched, or unsupported |
| `requires_approval` | Consequential, production, medium-or-higher risk, multi-service, or escalation proposal requires explicit future review |
| `eligible_for_future_execution` | Low-risk, bounded, reversible, non-destructive typed rollback could be considered by a future executor |

**Eligible for future execution is not execution authority and is not human approval.** Task 010 contains no rollback executor.

## Typed rollback support

Deterministic mappings exist only for reversing known configuration, feature flag, traffic shift, and scale change semantics. The current safe generated path uses stored configuration-change execution metadata. Service restart, deployment rollback, data change, access change, and unknown action types fail closed because their rollback semantics are not inferred.

`configuration_change` was added only as an immutable execution metadata value. The Task 008 dry-run executor allowlist remains exactly `no_op` and `restart_service`; it was not broadened.

## APIs

```text
POST /api/v1/recovery/plan
GET  /api/v1/incidents/{incident_id}/recovery
```

The POST accepts only Incident, Execution, Resolution, and Verification IDs. All records, current policy, evidence, characteristics, and rollback considerations are loaded from process-local server repositories.

## Dashboard

The Incident page includes a display-only Recovery / Escalation panel. It shows proposal type, target, environment, risk, blast radius, rationale, evidence IDs, assumptions, missing information, rollback considerations, and deterministic policy decision. There are no rollback, retry, auto-remediation, shell, or external escalation controls.

## Verification

| Check | Result |
| --- | --- |
| Backend tests | **210 passed, 0 failed** |
| Ruff | Passed |
| FastAPI startup and `/health` | Passed |
| Recovery OpenAPI routes | Passed |
| Dashboard ESLint | Passed |
| Dashboard TypeScript | Passed |
| Dashboard production build | Passed |
| Forbidden capability scan | Passed |
| Task 008 executor allowlist | Unchanged |
| Real infrastructure actions | **None occurred** |

Two non-blocking warnings originate in installed Starlette and LangGraph dependencies.

## Known limitations

Persistence remains process-local. Live verification remains blocked until a real read-only observability adapter is configured. Authentication, RBAC, durable audit storage, real execution, rollback execution, external escalation, GitHub/GitLab integration, and medical application integration remain absent.
