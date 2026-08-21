# Task 007 — Conditional Human Approval Gate

**Author:** Manus AI  
**Project:** AI-powered Autonomous SRE System  
**Windows path:** `D:\Development\AI-powered Autonomous SRE system`

## Executive result

Task 007 implements the third control layer in the system: conditional Human Approval. It consumes the existing `PolicyGateDecision`, creates an immutable approval only for `requires_approval`, refuses unnecessary approval for `auto_allowed`, and prevents human override of `forbidden`.

The implementation adds deterministic proposal fingerprinting, approval expiration, proposal and Policy invalidation, immutable audit state, explicit API transitions, process-local events, and dashboard controls. It adds no remediation or infrastructure execution capability.

> **APPROVED ≠ EXECUTED.** An Approved record means only that a human authorized one exact proposal fingerprint.

## Files added

| File | Purpose |
| --- | --- |
| `backend/services/approval.py` | Deterministic approval workflow, fingerprinting, expiration, invalidation, and authorization check |
| `backend/tests/test_approval.py` | Domain/service integrity, transitions, expiration, fingerprint, and safety tests |
| `backend/tests/test_approval_api.py` | Conditional API, decision, retrieval, expiry, and supersession tests |
| `dashboard/components/ApprovalPanel.tsx` | Incident approval display and prototype decision controls |
| `docs/task-007-report.md` | This implementation and verification report |

## Files modified

| Area | Files |
| --- | --- |
| Domain | `backend/models/domain.py`, `backend/models/__init__.py` |
| Configuration | `backend/services/config.py`, `.env.example` |
| Persistence/exports | `backend/services/repositories.py`, `backend/services/__init__.py` |
| Orchestration | `backend/orchestration/contracts.py`, `backend/orchestration/graph.py` |
| API | `backend/api/schemas.py`, `backend/api/dependencies.py`, `backend/api/routes/approvals.py`, `backend/api/main.py` |
| Tests | `backend/tests/conftest.py`, `backend/tests/test_policy_gate.py` |
| Dashboard | `dashboard/types/api.ts`, `dashboard/lib/api.ts`, `dashboard/hooks/useIncidentEvents.ts`, `dashboard/app/incidents/[id]/page.tsx`, `dashboard/app/approvals/page.tsx`, `dashboard/app/globals.css` |
| Documentation | `README.md`, `docs/architecture.md`, `docs/api-contract.md`, `docs/repository-tree.txt` |

## Approval state machine

| Current state | Input or condition | Next state | Authorization meaning |
| --- | --- | --- | --- |
| No record | Policy `auto_allowed` | `not_required` view only | Human approval is unnecessary; no execution exists |
| No record | Policy `requires_approval` | `pending` | Human decision required |
| No record | Policy `forbidden` | No record; request rejected | Human override prohibited |
| `pending` | Valid Approve | `approved` | Exact proposal authorized, not executed |
| `pending` | Valid Reject | `rejected` | Proposal not authorized |
| `pending` or `approved` | Expiration reached | `expired` | No authorization |
| `pending` or `approved` | Proposal changes | `invalidated` | No authorization |
| `pending` or `approved` | Policy decision changes | `invalidated` | No authorization |
| Any terminal state | Repeated decision | No mutation; conflict | Fail closed |

`ProposalApproval` is a frozen Pydantic model. State transitions create replacement records rather than mutating the approved object in place.

## Policy-to-approval relationship

The Policy Gate remains the only authority for action risk and approval requirement. The Approval workflow contains no risk thresholds or duplicated safety rules.

| Policy result | Approval response |
| --- | --- |
| `auto_allowed` | `409` approval not required; no record created |
| `requires_approval` | Create or return the matching Pending/Approved record |
| `forbidden` | `403`; human approval cannot override Policy |
| Missing or unknown | Fail closed |

Every `PolicyGateDecision` now has a UUID and integer version. Re-evaluation creates a new decision ID, which supersedes prior approval authority.

## Fingerprint and integrity mechanism

The approval fingerprint is a deterministic SHA-256 digest over sorted canonical JSON. The version label is `sha256:v1`.

| Fingerprinted input | Protection |
| --- | --- |
| Incident ID | Prevents cross-incident reuse |
| Policy decision ID and version | Prevents reuse after reevaluation |
| Policy outcome | Binds approval to `requires_approval` |
| Proposed action | Binds displayed intent |
| Risk level | Binds the policy risk classification |
| Full `ActionCharacteristics` | Binds action type, target service, environment, destructive/reversible state, blast radius, prerequisites, and rollback context |
| Resolution prerequisites | Prevents approval reuse when preconditions change |
| Resolution rollback considerations | Prevents approval reuse when rollback context changes |

Identical validated inputs produce the same 64-character digest. Different proposals or Policy decisions produce different digests. Before a decision or later authorization check, the workflow compares the current Policy and Resolution to the stored fingerprint.

## Expiration behavior

`APPROVAL_TTL_MINUTES` configures approval lifetime and defaults to 60 minutes. The accepted range is 1 to 10,080 minutes. At or after `expires_at`, a Pending or Approved record refreshes to `expired` and cannot authorize future Execution.

Expiration is checked before a decision, during incident approval retrieval, and by the future-facing `authorizes()` guard. Expiry is never silently treated as valid.

## API endpoints

| Method | Path | Behavior |
| --- | --- | --- |
| `POST` | `/api/v1/approvals` | Conditional approval request bound to Incident and current Policy ID |
| `GET` | `/api/v1/approvals` | Process-local approval queue |
| `GET` | `/api/v1/incidents/{incident_id}/approval` | Latest approval with expiration/integrity refresh |
| `POST` | `/api/v1/approvals/{approval_id}/decision` | Approve or reject a valid Pending record |

Approve and Reject require an approver identity plus reason. The endpoint rejects missing incidents, missing Policy decisions, mismatched Policy IDs, missing Resolution, invalid relationships, unnecessary approval, forbidden proposals, expired records, invalidated records, and repeated terminal decisions.

## Events

The process-local event bus now supports:

| Event | Meaning |
| --- | --- |
| `approval.requested` | Pending request created |
| `approval.approved` | Human approved the exact fingerprint |
| `approval.rejected` | Human rejected the proposal |
| `approval.expired` | Authorization lifetime ended |
| `approval.invalidated` | Proposal or Policy integrity changed |

Payloads exclude secrets and executable action parameters.

## Graph integration

Task 007 does not add a blocking human node to every LangGraph run. The existing Policy node records one of three authorization states:

| Policy outcome | Orchestration state |
| --- | --- |
| `auto_allowed` | `auto_authorized` |
| `requires_approval` | `awaiting_human_approval` |
| `forbidden` | `forbidden` |

All paths stop before Execution because Execution is not implemented. Existing `InvestigationGraph` and `DiagnosticGraph` constructor forms remain compatible.

## Dashboard behavior

The Incident detail page now shows a conditional Approval panel. `auto_allowed` displays **Not required** and does not offer an approval control. `forbidden` states that human approval cannot override Policy. `requires_approval` allows a Pending request to be created, then shows prototype Approve and Reject controls.

The panel distinguishes Pending, Approved, Rejected, Expired, and Invalidated. It displays approval and Policy IDs, risk, expiry, decision reason, and prototype identity. Every decided view states **APPROVED ≠ EXECUTED**. The global Approval queue now reads actual process-local records instead of showing a permanent placeholder.

## Authentication limitation

Authentication and RBAC are not implemented. `approver_identity` is a required user-entered string labeled `prototype_unverified`. It is not evidence of account ownership, organizational authority, separation of duties, or a signed identity assertion.

Production approval requires authenticated sessions, RBAC, identity assurance, tamper-resistant durable auditing, authorization policies, and likely dual control for sensitive actions.

## Persistence limitation

`InMemoryProposalApprovalRepository` stores records by approval ID and latest Incident ID in the current backend process. Restarting the service loses all approval and event state. Task 007 intentionally does not add a database.

## Tests and validation

Task 007 added 26 backend tests, increasing the full suite from 82 to 108 tests.

| Verification | Result |
| --- | --- |
| Ruff | Passed |
| Full backend suite | **108 passed, 0 failed** |
| AUTO_ALLOWED approval not required | Passed |
| REQUIRES_APPROVAL creates Pending | Passed |
| FORBIDDEN cannot be approved | Passed |
| Missing Incident / Policy | Passed |
| Approve Pending | Passed |
| Reject Pending | Passed |
| Repeated terminal decisions rejected | Passed |
| Expiration and no authorization | Passed |
| Changed proposal invalidation | Passed |
| Superseding Policy invalidation | Passed |
| Unknown approval state validation | Passed |
| Deterministic fingerprint | Passed |
| Different proposal fingerprint | Passed |
| No LLM/action/execution dependency | Passed |
| Conditional graph authorization state | Passed |
| Prior Task 001–006 regressions | Passed |
| FastAPI live `/health` | Passed |
| Three required OpenAPI paths | Passed |
| Dashboard ESLint | Passed |
| Dashboard TypeScript | Passed |
| Dashboard production build | Passed |
| Focused execution-dependency scan | Passed |
| Windows synchronization | **29 files verified byte-for-byte** |

Two non-blocking warnings originate in installed Starlette and LangGraph dependencies.

## Windows synchronization

The explicit synchronization copied 16 backend files, 7 dashboard files, and 6 configuration/documentation files. The Windows connection aborted after 26 successful comparisons while writing `docs/api-contract.md`; only the three unfinished documentation files were retried. A final complete comparison verified all 29 source/destination pairs byte-for-byte.

## Safety verification

The Task 007 service and route files import no action tools, subprocess interface, AWS SDK, Docker client, Kubernetes client, execution module, database writer, or repository writer. Approval cannot restart, scale, deploy, modify, remediate, roll back, or verify anything.

**No execution capability was added.** The system records authorization state only.

## Exact recommended Task 008

**TASK 008 — Guarded Execution Layer for Allowlisted, Typed, Idempotent Actions.**

Task 008 should consume the latest Incident, Resolution, Policy decision, and authorization state immediately before execution. It must reject `forbidden`, require no approval record for `auto_allowed`, require a current valid Approved fingerprint for `requires_approval`, and re-run the complete expiry/supersession/fingerprint check at consumption time.

It should support only explicitly allowlisted typed actions through constrained adapters, with idempotency keys, dry-run or plan output where supported, strict parameter schemas, timeouts, audit events, and rollback metadata. It should **not** begin with arbitrary shell command execution. Verification should remain a separate later task.
