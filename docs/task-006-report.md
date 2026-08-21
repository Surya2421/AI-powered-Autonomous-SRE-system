# Task 006 — Deterministic Policy & Risk Gate

**Author:** Manus AI  
**Project:** AI-powered Autonomous SRE System  
**Windows path:** `D:\Development\AI-powered Autonomous SRE system`

## Executive result

Task 006 implements a deterministic, fail-closed Policy & Risk Gate for stored `Resolution` proposals. The gate evaluates structured action type, target service, environment, proposal risk, destructiveness, reversibility, blast radius, prerequisites, and rollback considerations. It returns one of three explicit outcomes: `auto_allowed`, `requires_approval`, or `forbidden`.

The implemented runtime flow is:

```text
START
  -> Investigation
  -> Code Intelligence
  -> Diagnosis
  -> Resolution
  -> Deterministic Policy & Risk Gate
  -> END
```

The gate does not call an LLM and does not execute anything. It does not implement Approval, Execution, Remediation, rollback execution, or Verification. `auto_allowed` is a policy classification only.

## Scope delivered

| Area | Delivered behavior |
| --- | --- |
| Domain | Distinct `PolicyGateOutcome`, `ActionCharacteristics`, and `PolicyGateDecision` contracts |
| Policy | Separate `ResolutionPolicyGate`; existing legacy `DeterministicPolicyEngine` remains unchanged |
| Orchestration | Optional fifth `DiagnosticGraph` node after Resolution |
| Persistence | Process-local `InMemoryPolicyGateRepository` keyed by incident ID |
| API | Policy evaluation and stored-decision retrieval endpoints |
| Events | `policy.gate.evaluated` event with non-sensitive decision summary |
| Dashboard | Four explicit states: Auto allowed, Requires approval, Forbidden, and Not evaluated |
| Tests | Required outcome scenarios, API behavior, safety boundaries, and graph ordering |

## Files added

| File | Purpose |
| --- | --- |
| `backend/policies/gate.py` | Deterministic fail-closed proposal policy engine |
| `backend/api/routes/policy.py` | Policy evaluation and retrieval endpoints |
| `backend/tests/test_policy_gate.py` | Outcome, safety, relationship, and fifth-node graph tests |
| `backend/tests/test_policy_api.py` | API prerequisites, persistence, retrieval, and fail-closed tests |
| `dashboard/components/PolicyGatePanel.tsx` | Explicit policy decision and not-evaluated display |
| `docs/task-006-report.md` | This implementation and verification report |

## Files modified

| Area | Files |
| --- | --- |
| Domain | `backend/models/domain.py`, `backend/models/__init__.py` |
| Resolution | `backend/agents/resolution.py`, `backend/tests/test_resolution.py`, `backend/tests/test_resolution_api.py` |
| Policy exports | `backend/policies/__init__.py` |
| Orchestration | `backend/orchestration/contracts.py`, `backend/orchestration/graph.py` |
| Persistence | `backend/services/repositories.py`, `backend/services/__init__.py` |
| API wiring | `backend/api/dependencies.py`, `backend/api/main.py`, `backend/api/routes/__init__.py` |
| Test isolation | `backend/tests/conftest.py` |
| Dashboard | `dashboard/types/api.ts`, `dashboard/lib/api.ts`, `dashboard/hooks/useIncidentEvents.ts`, `dashboard/app/incidents/[id]/page.tsx`, `dashboard/app/globals.css` |
| Documentation | `README.md`, `docs/api-contract.md`, `docs/architecture.md`, `docs/repository-tree.txt` |

## Domain contracts

### Action characteristics

`Resolution` now carries structured `ActionCharacteristics` in addition to proposal text. This prevents the policy gate from inferring operational semantics through keyword matching.

| Field | Purpose |
| --- | --- |
| `action_type` | Typed action class or explicit `unknown` |
| `target_service` | Intended service target |
| `environment` | Intended environment |
| `destructive` | Boolean or `null` when unclassified |
| `reversible` | Boolean or `null` when unclassified |
| `blast_radius` | Single instance, single service, multi-service, environment-wide, global, or unknown |
| `prerequisites` | Preconditions required before any later action |
| `rollback_considerations` | Planning context only; no rollback execution |

The Resolution Agent emits these fields through its strict Pydantic response model. Trusted validation requires target service and environment to exactly match the Incident for an accepted proposal. Unsupported information remains `unknown` or `null` rather than being guessed.

### Policy decision

`PolicyGateDecision` records the incident, proposal text, risk, action characteristics, outcome, rationale, matched rule, approval-required flag, forbidden flag, and evaluation timestamp. It is intentionally separate from the legacy `PolicyDecision` used by the future `RemediationAction` execution layer.

## Deterministic rule order

The gate evaluates rules in fail-closed order.

| Priority | Rule | Outcome |
| --- | --- | --- |
| 1 | Resolution is not a validated proposal | `forbidden` |
| 2 | Risk or any required characteristic is unknown/missing | `forbidden` |
| 3 | Target service or environment does not match the Incident | `forbidden` |
| 4 | Action is destructive or irreversible | `forbidden` |
| 5 | Action type is data or access change | `forbidden` |
| 6 | Blast radius is environment-wide or global | `forbidden` |
| 7 | Risk is high or critical | `requires_approval` |
| 8 | Risk is medium | `requires_approval` |
| 9 | Environment is production | `requires_approval` |
| 10 | Blast radius is multi-service | `requires_approval` |
| 11 | Remaining low-risk, reversible, non-destructive, bounded, non-production proposal | `auto_allowed` |

This order ensures dangerous or unclassified proposals cannot be downgraded into an approval or auto-allowed state.

## LangGraph compatibility

`DiagnosticGraph` now accepts an optional fifth `policy_gate` argument. Existing three-agent and four-agent constructors continue to work unchanged. Supplying a policy gate without a Resolution Agent is rejected because the gate requires a Resolution input.

The original `InvestigationGraph` was not changed.

## API changes

| Method | Path | Behavior |
| --- | --- | --- |
| `POST` | `/api/v1/policy/evaluate` | Requires a stored Incident and Resolution, evaluates synchronously, stores the decision, and emits an event |
| `GET` | `/api/v1/incidents/{incident_id}/policy` | Returns only an actually stored decision; otherwise 404 |

A missing Incident returns 404. A missing Resolution returns 409. A malformed incident-to-resolution relationship returns 422. Evaluation does not depend on OpenRouter or any other LLM provider.

## Dashboard changes

The Incident detail page now loads the stored policy decision, shows a Policy Gate response stage, and renders `PolicyGatePanel`.

| State | Display |
| --- | --- |
| No result | **Not evaluated** |
| `auto_allowed` | **Auto allowed** in green |
| `requires_approval` | **Requires approval** in amber |
| `forbidden` | **Forbidden** in red |

The panel displays the matched rule, rationale, evaluated time, risk, action type, target, environment, blast radius, destructiveness, and reversibility. It includes an explicit warning that the decision does not approve, execute, remediate, roll back, or verify an action.

## Verification results

Task 006 added 14 tests, increasing the backend suite from 68 to 82 tests.

| Verification | Result |
| --- | --- |
| Ruff | Passed |
| Full backend suite | **82 passed, 0 failed** |
| Required low-risk outcome | `auto_allowed` passed |
| Required high-risk outcome | `requires_approval` passed |
| Required destructive outcome | `forbidden` passed |
| Required unknown outcome | Fail-closed `forbidden` passed |
| Irreversible action | `forbidden` passed |
| Environment-wide blast radius | `forbidden` passed |
| Low-risk production proposal | `requires_approval` passed |
| Cross-incident Resolution | Rejected passed |
| No LLM/execution dependency | Passed |
| Optional fifth LangGraph order | Passed |
| API missing Incident | 404 passed |
| API missing Resolution | 409 passed |
| API evaluate/store/retrieve | Passed |
| API unknown characteristics | `forbidden` passed |
| Missing policy result | 404 passed |
| All prior Task 001–005 regressions | Passed |
| FastAPI live `/health` | Passed |
| Policy OpenAPI registration | Both routes passed |
| Dashboard ESLint | Passed |
| Dashboard TypeScript | Passed |
| Dashboard production build | Passed |
| Windows synchronization | **29 files verified byte-for-byte** |

Two non-blocking warnings originate in installed dependencies: a Starlette test-client deprecation warning and a LangGraph serializer pending-deprecation warning.

The sandbox `pnpm` wrapper refused dependency build scripts for `sharp` and `unrs-resolver`. This was an environment policy, not a source error. The already installed `eslint`, `tsc`, and `next` binaries were run directly; all three passed, including a successful production build.

## Windows synchronization

After the Windows device reconnected, the explicit synchronization script copied 18 backend files, 6 dashboard files, and 5 documentation files to the project. Every source/destination pair passed `cmp`, producing `TASK006_SYNC_VERIFIED 29 files`.

## Execution capability confirmation

**No execution capability was introduced.** Task 006 adds no AWS, Docker, Kubernetes, shell, database-write, repository-write, deployment, restart, scaling, traffic-shift, approval, rollback, remediation, or verification adapter. It does not call the existing action-tool abstraction.

The policy endpoint only reads process-local Incident and Resolution objects, calculates a deterministic decision, stores that decision in process-local memory, and publishes a process-local SSE event.

## GitHub and GitLab integration status

No GitHub or GitLab integration exists. Current repository support is `LocalRepository`, which uses `os.walk` on an allowed local filesystem root. The `RepositorySource` contract exposes an identifier, revision, and document discovery behavior.

Future GitHub or GitLab support would require a new provider-specific repository implementation that securely clones or fetches a pinned revision or uses a provider API, then yields the existing `SourceDocument` model. It would also require credential management. Task 006 intentionally does not add any of these capabilities.

## Medical application status

No medical application is connected. No medical dataset, health-system API, patient record, clinical workflow, or medical connector was added or accessed.

## Known limitations

Policy decisions, incidents, Resolution results, and events remain process-local. Restarting the backend clears them. The project still lacks durable persistence, authentication, RBAC, tenancy controls, production audit retention, Approval, Execution, Remediation, rollback execution, and Verification.

Live Investigation remains blocked until a real observability `ServiceReadTools` adapter is configured. Live Investigation, Diagnosis, and Resolution LLM calls require user-supplied OpenRouter configuration. Deterministic policy evaluation does not.
