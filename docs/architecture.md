# Architecture

## Final Task 010 control loop

```text
Incident
  -> Evidence-grounded analysis
  -> Resolution proposal
  -> Deterministic Policy
  -> Conditional Human Approval
  -> Typed guarded dry-run Execution
  -> Fresh read-only Verification
  -> NOT_RECOVERED | INCONCLUSIVE
  -> Deterministic Recovery Planner
  -> Rollback proposal | Human-review escalation | No safe action
  -> Deterministic Recovery Policy Gate
  -> FORBIDDEN | REQUIRES_APPROVAL | ELIGIBLE_FOR_FUTURE_EXECUTION
  -> END
```

Task 010 remains an explicit application service. It is not an infrastructure node in LangGraph. `DiagnosticGraph` still stops after Policy and preserves all earlier constructors.

## Authority boundaries

| Component | Authority | No authority to |
| --- | --- | --- |
| Verification | Describe current recovery state from fresh evidence | Trigger recovery actions |
| Recovery Planner | Form one typed proposal from stored state | Execute, retry, rollback, or contact external systems |
| Recovery Policy Gate | Classify proposal safety deterministically | Grant approval or execute |
| Dashboard | Display stored plan and decision | Mutate or approve anything |
| Future executor | Not implemented | No current component performs rollback |

## Stored-state inputs

`RecoveryPlanRequest` contains only Incident, Execution, Resolution, and Verification IDs. The API loads the current stored records plus the current Policy decision. It validates the complete immutable relationship chain:

```text
Incident ID
  = Resolution.incident_id
  = ExecutionResult.incident_id
  = VerificationResult.incident_id

Resolution.id
  = ExecutionResult.resolution_id
  = VerificationResult.resolution_id

ExecutionResult.execution_id
  = VerificationResult.execution_id
  = current Incident execution

ExecutionResult.policy_decision_id
  = current PolicyGateDecision.id
```

The source Policy proposal and action characteristics must still equal the current Resolution. Client-supplied records cannot override repository state.

## Deterministic planning

The planner does not use an LLM. For Not Recovered, it first maps the original structured action type to an explicit rollback type. Supported mappings are configuration restore, feature-flag restore, traffic restore, and scale restore. Unsupported or unknown semantics produce No Safe Action.

The planner requires a matching target service and environment, non-destructive semantics, explicit reversibility, known blast radius, rollback considerations, and all configured required verification evidence types. Generated evidence IDs come directly from the stored VerificationResult.

Inconclusive never becomes rollback. It creates a human-review escalation proposal containing available evidence references and missing information. This proposal is stored only; no ticket, webhook, message, page, or external escalation is sent.

## Recovery policy rules

Rules execute in fail-closed order.

| Rule | Outcome |
| --- | --- |
| No safe action, missing proposal, unknown semantics | Forbidden |
| Evidence IDs outside stored verification evidence | Forbidden |
| Required evidence missing | Forbidden |
| Incident target absent or environment mismatch | Forbidden |
| Destructive or irreversible | Forbidden |
| Unbounded scope | Forbidden |
| Human-review escalation | Requires Approval |
| Production, medium/high/critical risk, or meaningful/multi-service blast radius | Requires Approval |
| Low risk, single-instance/service, bounded, reversible, non-destructive, fully evidenced | Eligible for Future Execution |
| Anything unmatched | Forbidden |

`eligible_for_future_execution` records that a later separately authorized executor could potentially consume the proposal. It neither creates an Approval record nor changes infrastructure.

## Typed execution metadata boundary

Task 010 adds `configuration_change` to `TypedActionType` so an immutable ExecutionResult can accurately identify the historical action being considered for reversal. The Task 008 executor allowlist remains unchanged: only `no_op` and `restart_service` can reach its dry-run dispatch. Configuration changes remain non-executable.

## Persistence and events

`InMemoryRecoveryPlanRepository` stores one immutable latest plan per Incident. Restarting the process loses it.

The API emits `recovery.plan.created` plus exactly one outcome event: `recovery.plan.forbidden`, `recovery.plan.requires_approval`, or `recovery.plan.eligible`. Payloads contain safe IDs, status, proposal type, policy outcome, and matched rule only.

## Non-execution guarantee

Task 010 imports no shell, subprocess, PowerShell, Docker, Kubernetes, AWS, infrastructure client, HTTP escalation client, action executor, rollback executor, or repository writer. It does not automatically retry, rollback, remediate, approve, escalate, close an incident, or mutate any external system.
