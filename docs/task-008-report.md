# Task 008 — Guarded Execution Layer

**Author:** Manus AI  
**Project:** AI-powered Autonomous SRE System  
**Windows path:** `D:\Development\AI-powered Autonomous SRE system`

## Executive result

Task 008 adds the first Execution architecture after Resolution, Policy, and conditional Approval. The implementation uses immutable typed contracts, deterministic pre-execution safety gates, an atomic process-local idempotency claim, an explicit executor protocol, and a simulation-only dry-run executor.

> **Task 008 introduces an execution architecture, but no real production infrastructure execution capability.**

No real server, service, process, container, Kubernetes workload, AWS resource, deployment, database, repository, GitHub project, GitLab project, rollback, or medical application was modified. All successful results came from `PrototypeDryRunActionExecutor`.

## Files added

| File | Purpose |
| --- | --- |
| `backend/services/execution.py` | Guarded service, executor protocol, typed dry-run executor, unavailable production boundary, and errors |
| `backend/api/routes/execution.py` | Guarded run/retrieval APIs and safe lifecycle events |
| `backend/tests/test_execution.py` | Service, relationship, action, replay, failure, and security tests |
| `backend/tests/test_execution_api.py` | API status, approval, replay, unavailable backend, retrieval, and safe event tests |
| `dashboard/components/ExecutionPanel.tsx` | Typed Simulation / Dry Run panel with no command input |
| `docs/task-008-report.md` | This report |

## Files modified

| Area | Files |
| --- | --- |
| Domain | `backend/models/domain.py`, `backend/models/__init__.py` |
| Persistence and exports | `backend/services/repositories.py`, `backend/services/__init__.py` |
| API | `backend/api/dependencies.py`, `backend/api/routes/__init__.py`, `backend/api/main.py` |
| Test isolation | `backend/tests/conftest.py` |
| Dashboard | `dashboard/types/api.ts`, `dashboard/lib/api.ts`, `dashboard/hooks/useIncidentEvents.ts`, `dashboard/app/incidents/[id]/page.tsx`, `dashboard/app/globals.css` |
| Documentation | `README.md`, `docs/architecture.md`, `docs/api-contract.md`, `docs/repository-tree.txt` |

## Core execution contracts

| Contract | Role |
| --- | --- |
| `TypedActionType` | Closed enum containing `no_op` and `restart_service` |
| `TypedAction` | Frozen structured service/environment/target/reason/outcome action |
| `ExecutionRequest` | Frozen relationship IDs, action, optional Approval ID, and idempotency key |
| `ExecutionContext` | Immutable authority and executor metadata used at dispatch |
| `ExecutionResult` | Immutable safe result, status, timestamps, IDs, and sanitized error fields |
| `ActionExecutionRecord` | Immutable request/context/result persistence unit |

`Resolution` now has a UUID so an Execution request can be bound to an exact proposal version. Existing Resolution endpoint behavior remains compatible because the field is additive.

## Execution statuses

The domain supports `not_started`, `validating`, `running`, `succeeded`, `failed`, `rejected`, `skipped`, and `idempotent_replay`. The current service creates a Running record only after all gates and idempotency ownership pass, then replaces it with Succeeded or Failed. A rejected request never reaches executor dispatch and is represented by an HTTP error plus `execution.rejected`.

## Typed allowlist and dispatch

| Action | Executor behavior | External effect |
| --- | --- | --- |
| `NO_OP` | Returns a deterministic no-operation result | None |
| `RESTART_SERVICE` | Records that a restart would be requested | None |
| Unknown/unmapped | Rejected before dispatch | None |

The executor never receives a shell command. `TypedAction` forbids extra fields and requires service, environment, target, reason, and expected outcome. The guarded service maps only `ResolutionActionType.NO_OP` and `ResolutionActionType.SERVICE_RESTART` into executable Task 008 types.

## Pre-execution safety results

| Required gate | Implementation result |
| --- | --- |
| Incident exists | API 404 when absent |
| Resolution exists and belongs to Incident | 404 or fail-closed validation |
| Resolution ID current | Stale/mismatched ID returns 409 |
| Policy exists and belongs to Incident | 404 or validation rejection |
| Policy ID current | Stale/mismatched ID returns 409 |
| Policy matches current proposal | Text, risk, and characteristics compared exactly |
| Forbidden Policy | Always 403; executor not called |
| Requires Approval | Exact current Approved Task 007 fingerprint required |
| Approval expiry/status | Rejected, expired, pending, missing, or invalidated cannot execute |
| Auto Allowed | Proceeds without Approval; supplied Approval dependency is rejected |
| Service/environment/target | Must match Incident and policy-evaluated proposal |
| Action type | Must map through closed allowlist |
| Action semantics | Reason and expected outcome must equal Resolution |
| Idempotency key | Strict format and atomic claim |

All gates fail closed. There is no fallback that converts unrecognized Resolution output into a command.

## Approval enforcement

The guarded service consumes Task 007 authorization immediately before the idempotency claim. For `requires_approval`, it checks Approval ID, Approved status, expiry, current Policy ID/version, Policy outcome, and full proposal fingerprint. Approved does not bypass relationship, action, or idempotency checks.

`auto_allowed` must not include an Approval ID. `forbidden` can never be overridden.

## Idempotency results

`InMemoryExecutionRepository.claim()` performs key ownership under an `asyncio.Lock`. Identical retries return an `idempotent_replay` result using the original execution ID; the executor call counter remains one. Different keys create separate attempts. A key already bound to another request fails closed.

The repository stores records by execution ID and indexes them by idempotency key and latest Incident ID. Storage is process-local and temporary.

## Failure and secret safety

Executor-reported failures become Failed records. Executor exceptions are caught and converted into Failed results. Only the exception class name is stored; exception messages are deliberately excluded because they may contain sensitive values. No partial successful result is emitted.

Execution contracts have no password, token, credential, authorization, command, shell, or subprocess argument fields. Rejection event tests confirm sensitive key names are absent. Runtime scans found no subprocess, shell, PowerShell, Docker, Kubernetes, AWS SDK, action-tools, or OS command APIs in the Task 008 service and routes.

## API

| Method | Path | Behavior |
| --- | --- | --- |
| `POST` | `/api/v1/execution/run` | Revalidate all authority and execute one typed simulation |
| `GET` | `/api/v1/incidents/{incident_id}/execution` | Retrieve latest persisted result or 404 |

The API returns 403 for forbidden authority/action, 404 for missing required stored inputs, 409 for stale/conflicting state, 422 for malformed or mismatched typed requests, and 503 when the configured backend is unavailable.

## Events

| Event | Safe meaning |
| --- | --- |
| `execution.started` | Gates passed and idempotency was claimed |
| `execution.succeeded` | Dry-run executor returned Succeeded |
| `execution.failed` | Dry-run failed or executor raised safely |
| `execution.rejected` | Pre-execution validation refused dispatch |
| `execution.idempotent_replay` | Identical request returned stored result without a second call |

Events contain safe identifiers and status metadata only. They contain no command, credential, token, authorization header, or raw infrastructure output.

## LangGraph decision

Task 008 does not add an infrastructure node to LangGraph. `DiagnosticGraph` remains backward compatible and stops after Policy. The Execution boundary is an explicit deterministic application service called only by the Execution API after human authorization can exist. The LLM has no reference to `ActionExecutor` and cannot invoke it directly.

## Dashboard

The Incident detail page now contains an Execution panel labeled **Simulation / Dry Run**. It derives a typed action from the stored Resolution and has no command input or executor parameter editor. It blocks the button for forbidden Policy, missing approval, or non-allowlisted action. It displays action, target, environment, Policy, Approval, execution status, timestamps, executor type, and safe summary.

The panel explicitly states: **Execution status does not imply that an external infrastructure change occurred unless a real execution adapter is configured.**

## Verification results

Task 008 added 38 backend tests, increasing the full suite from 108 to 146 tests.

| Verification | Result |
| --- | --- |
| Ruff | Passed |
| Complete backend suite | **146 passed, 0 failed** |
| Forbidden Policy cannot execute | Passed |
| Requires Approval without valid approval | Passed |
| Approved approval can reach dry-run | Passed |
| Auto Allowed without approval | Passed |
| Incident/Resolution/Policy/Approval mismatch | Passed |
| Stale Policy and changed proposal | Passed |
| Unknown/malformed action | Passed |
| Target/environment mismatch | Passed |
| Same-key replay and no duplicate call | Passed |
| Different-key separate attempts | Passed |
| Executor reported failure | Passed |
| Executor exception sanitization | Passed |
| Raw shell/subprocess input rejected | Passed |
| Safe records and events | Passed |
| Prior Task 001–007 regressions | Passed |
| FastAPI startup and `/health` | Passed |
| Execution OpenAPI registration | Passed |
| Dashboard ESLint | Passed |
| Dashboard TypeScript | Passed |
| Dashboard production build | Passed |
| Forbidden API import scan | Passed |
| Real infrastructure action | **None occurred** |
| Windows synchronization | **23 files verified byte-for-byte** |

Two non-blocking warnings originate in installed Starlette and LangGraph dependencies.

## Windows synchronization

The first synchronization attempt verified four files before the mounted device returned `Transport endpoint is not connected`. After reconnection, the explicit script recopied and byte-verified all 23 Task 008 backend, dashboard, and documentation files successfully. A final complete comparison was then run against the finalized report.

## External integration status

Repository support remains local-filesystem only through `LocalRepository` and `os.walk`. No GitHub or GitLab integration was added. No medical application, clinical system, patient data, or medical API is connected.

## Remaining limitations

The executor is simulation-only. There is no real credential handling, authentication, RBAC, durable database, distributed idempotency, queue worker, lease recovery, production infrastructure adapter, rollback execution, or Verification Agent. Process restart loses all execution records.

## Exact recommended Task 009

**TASK 009 — Post-Execution Verification Agent and Recovery Assessment.**

Task 009 should consume an immutable ExecutionResult, collect fresh read-only evidence through `ServiceReadTools`, compare current health to explicit pre-execution and expected-outcome criteria, and return `RECOVERED`, `NOT_RECOVERED`, `INCONCLUSIVE`, or `VERIFICATION_FAILED`. It must not trust `execution_status: succeeded` as proof of recovery, must preserve dry-run semantics, and must not add rollback execution. Rollback remains a separate later task.
