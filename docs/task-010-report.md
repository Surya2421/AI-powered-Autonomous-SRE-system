# Task 010 — Rollback Planning and Recovery Escalation Gate

**Author:** Manus AI  
**Project:** AI-powered Autonomous SRE System  
**Windows path:** `D:\Development\AI-powered Autonomous SRE system`

## Executive result

Task 010 completes the proposal and decision architecture after Post-Execution Verification. It consumes current server-stored Incident, Resolution, ExecutionResult, VerificationResult, fresh verification evidence, original action characteristics, rollback considerations, and source Policy decision. It then produces one immutable rollback proposal, human-review escalation proposal, or explicit No Safe Action result, followed by a deterministic fail-closed policy decision.

> **Task 010 is proposal-only. It did not execute rollback, retry an action, mutate infrastructure, grant approval, or send an external escalation.**

## Files added

| File | Purpose |
| --- | --- |
| `backend/services/recovery.py` | Deterministic recovery planner, policy gate, relationship checks, mappings, and fail-closed errors |
| `backend/api/routes/recovery.py` | Stored-state planning and retrieval APIs plus safe lifecycle events |
| `backend/tests/test_recovery.py` | Planner, lifecycle, policy, evidence-integrity, relationship, and no-execution tests |
| `backend/tests/test_recovery_api.py` | API missing/stale state, retrieval, strict request, and event-safety tests |
| `dashboard/components/RecoveryPlanPanel.tsx` | Display-only proposal, decision, evidence, risk, and safety panel |
| `docs/task-010-report.md` | This implementation report |

## Files modified

| Area | Files |
| --- | --- |
| Domain contracts | `backend/models/domain.py`, `backend/models/__init__.py` |
| Service exports/persistence | `backend/services/__init__.py`, `backend/services/repositories.py` |
| API wiring | `backend/api/dependencies.py`, `backend/api/routes/__init__.py`, `backend/api/main.py` |
| Test isolation | `backend/tests/conftest.py` |
| Dashboard | `dashboard/types/api.ts`, `dashboard/lib/api.ts`, `dashboard/app/incidents/[id]/page.tsx`, `dashboard/hooks/useIncidentEvents.ts`, `dashboard/app/globals.css` |
| Documentation | `README.md`, `docs/architecture.md`, `docs/api-contract.md`, `docs/repository-tree.txt` |

## Architecture changes

The explicit application-layer control flow is now:

```text
VerificationResult
  -> eligibility check
  -> exact stored relationship validation
  -> deterministic proposal generation
  -> deterministic Recovery Policy Gate
  -> immutable process-local RecoveryActionPlan
```

No rollback step was added to LangGraph. The graph still stops after Policy. Approval, Execution, Verification, and Recovery Planning remain explicit application services that consume immutable stored state.

## Domain contracts

| Contract | Role |
| --- | --- |
| `RollbackProposal` | Typed target, environment, risk, blast radius, characteristics, evidence, assumptions, and rollback context |
| `EscalationProposal` | Descriptive human-review escalation with evidence and missing information |
| `RecoveryActionPlan` | Exactly one rollback, escalation, or no-safe-action result plus deterministic decision |
| `RecoveryEscalationDecision` | Policy outcome, matched rule, authority flags, and immutable relationship IDs |
| `RecoveryPlanRequest` | Incident, Execution, Resolution, and Verification IDs only |
| enums | Proposal type, plan status, rollback type, escalation type, and recovery policy outcome |

All new request, proposal, plan, and decision models use `extra="forbid"` and frozen configuration. A plan validator enforces exactly one proposal shape and ensures the decision references the containing plan.

## Stored relationship validation

The API and planner validate all of the following before accepting a plan:

| Relationship | Enforcement |
| --- | --- |
| Incident | Resolution, Execution, Verification, and Policy must belong to the same Incident |
| Resolution | Request ID must be current; Execution and Verification must reference it |
| Execution | Request ID must exist and be the current Incident attempt |
| Verification | Request ID must be current and reference the exact Execution and Resolution |
| Source Policy | Execution must reference the current Policy ID |
| Proposal integrity | Policy proposal text and action characteristics must still equal the Resolution |
| Typed action | Historical execution metadata must match the original action type when a mapping exists |

The client cannot submit alternative ExecutionResult, VerificationResult, Policy, evidence, rollback proposal, or command objects. Extra fields return 422.

## Planning lifecycle

| Verification status | Behavior |
| --- | --- |
| `not_recovered` | Attempt deterministic bounded rollback planning |
| `inconclusive` | Create a conservative human-review escalation proposal |
| `recovered` | Reject with 409 because recovery planning is not justified |
| `verification_failed` | Reject with 409 rather than convert failure into rollback |

Inconclusive does not mean rollback. The escalation proposal is stored only and explicitly says no external escalation was sent.

## Deterministic rollback mappings

| Original structured type | Typed rollback proposal |
| --- | --- |
| `configuration_change` | `restore_configuration` |
| `feature_flag_change` | `restore_feature_flag` |
| `traffic_shift` | `restore_traffic` |
| `scale_change` | `restore_scale` |
| service restart, deployment rollback, data/access change, unknown | No Safe Action |

Task 010 never infers semantics from free-form text. Unknown mappings fail closed.

## Proposal prerequisites

A generated rollback requires a matching service and environment, explicitly non-destructive original semantics, explicit reversibility, known blast radius, rollback considerations, nonempty fresh verification evidence, and every evidence type required by the Verification criteria. Supporting evidence IDs are copied only from the stored VerificationResult.

The generated plan contains no shell command, script, infrastructure parameters, credentials, endpoint, manifest, or executable action object.

## Deterministic policy rules

The gate applies rules in fail-closed order.

| Condition | Outcome |
| --- | --- |
| No Safe Action, missing/unclassified proposal | Forbidden |
| Fabricated or unknown evidence IDs | Forbidden |
| Required evidence types missing | Forbidden |
| Environment mismatch or Incident target absent | Forbidden |
| Destructive or irreversible rollback | Forbidden |
| Unbounded rollback | Forbidden |
| Inconclusive human-review escalation | Requires Approval |
| Production rollback | Requires Approval |
| Medium, high, or critical rollback risk | Requires Approval |
| Multi-service, environment-wide, or global blast radius | Requires Approval |
| Low-risk, bounded, reversible, non-destructive, single-instance/service, fully evidenced | Eligible for Future Execution |
| Unmatched condition | Forbidden |

`eligible_for_future_execution` means only that a future separately designed executor could potentially consume the proposal. It does not execute anything, create approval, or bypass future authorization.

## Typed execution metadata safety

`configuration_change` was added to `TypedActionType` to represent immutable historical execution metadata accurately. It was not added to `GuardedExecutionService._ACTION_MAP` or `PrototypeDryRunActionExecutor._ALLOWLIST`. A dedicated verification command confirmed that the Task 008 executor allowlist remains exactly `no_op` and `restart_service`.

Therefore Task 010 can reason about a stored configuration-change execution record without creating configuration execution capability.

## API changes

| Method | Path | Behavior |
| --- | --- | --- |
| `POST` | `/api/v1/recovery/plan` | Loads current records, validates relationships, creates and gates one proposal, persists it, emits safe events |
| `GET` | `/api/v1/incidents/{incident_id}/recovery` | Returns latest process-local plan or 404 |

The deterministic planner has no configured dependency that could become unavailable, so 503 is not used by this route. Missing records return 404, stale/lifecycle mismatches return 409, and malformed requests return 422.

## Persistence and events

`InMemoryRecoveryPlanRepository` stores one latest immutable plan per Incident. State is lost on process restart.

The API emits `recovery.plan.created` and one of `recovery.plan.forbidden`, `recovery.plan.requires_approval`, or `recovery.plan.eligible`. Event payloads contain only plan, decision, Execution, and Verification IDs plus status, proposal type, outcome, and matched rule. Tests verified that credentials, authorization data, commands, shell terms, raw observations, and Kubernetes input are absent.

## Dashboard

The display-only Recovery / Escalation panel shows Not Applicable, No Recovery Plan, Rollback Proposed, Escalation Proposed, Forbidden, Requires Approval, and Eligible for Future Execution states. It displays verification state, proposal type, target, environment, risk, blast radius, rationale, evidence IDs, assumptions, missing information, rollback considerations, and deterministic policy decision.

The panel has no Execute Rollback, Retry, Auto-remediate, shell input, approval control, or external escalation action.

## Safety boundaries

Runtime scans found no shell, subprocess, PowerShell, Docker, Kubernetes, AWS, HTTP escalation, infrastructure client, action executor, rollback executor, or repository writer in Task 010 service and routes. No LLM is used. No schedule, background worker, webhook, or external system integration was added.

No GitHub/GitLab integration or write capability was added. No medical application, patient data, clinical workflow, or medical API is connected.

## Test results

Task 010 added 31 backend tests, increasing the complete suite from 179 to 210.

| Verification | Result |
| --- | --- |
| Ruff | Passed |
| Complete backend suite | **210 passed, 0 failed** |
| Not Recovered → rollback proposal | Passed |
| Inconclusive → human-review escalation proposal | Passed |
| Recovered and Verification Failed rejected | Passed |
| Missing Verification result | Passed |
| Stale/mismatched relationships | Passed |
| Unknown/unsupported rollback types | Passed |
| Destructive/irreversible/unknown semantics forbidden | Passed |
| Production and medium-risk require approval | Passed |
| Multi-service requires approval | Passed |
| Safe bounded low-risk eligible | Passed |
| Missing evidence fails closed | Passed |
| Evidence IDs belong to stored verification | Passed |
| Strict client request and command rejection | Passed |
| Safe recovery event payloads | Passed |
| No execution/LLM/tool/client dependency | Passed |
| Prior Task 001–009 regressions | Passed |
| FastAPI startup and `/health` | Passed |
| Recovery OpenAPI registration | Passed |
| Dashboard ESLint | Passed |
| Dashboard TypeScript | Passed |
| Dashboard production build | Passed |
| Forbidden capability scan | Passed |
| Task 008 executor allowlist unchanged | Passed |
| Real infrastructure action | **None occurred** |
| Windows synchronization | **23 files verified byte-for-byte** |

Two non-blocking warnings originate in installed Starlette and LangGraph dependencies.

## Windows synchronization

The first synchronization attempt could not begin because the mounted Windows project was disconnected. After reconnection, the explicit script copied and byte-verified all 23 Task 010 backend, dashboard, and documentation files. A complete second comparison then verified the finalized report and every other changed file against the stable sources.

## Known limitations

All storage is process-local. The current production observability adapter is still unavailable, so live Verification remains dependency-blocked. Task 010 has no authenticated operator, RBAC, durable audit ledger, approval flow for recovery plans, real rollback executor, external escalation connector, distributed idempotency, or deployment environment.

## Recommended next phase

**TASK 011 — Durable Control-Plane Persistence and Authenticated Operator Identity.**

The architecture should not add a real rollback executor next. That would be unsafe while approvals use unverified labels and all policy, approval, execution, verification, and recovery records disappear on restart. Task 011 should introduce durable transactional storage, append-only audit history, authenticated identities, RBAC, separation of duties, optimistic concurrency/versioning, and migration of in-memory repositories behind existing protocols—while keeping all execution adapters simulation-only. Only after Task 011 should a narrowly scoped real infrastructure adapter be considered.
