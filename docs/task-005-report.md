# Task 005 — Resolution Agent

**Author:** Manus AI  
**Project:** AI-powered Autonomous SRE System  
**Windows path:** `D:\Development\AI-powered Autonomous SRE system`

## Executive result

Task 005 implements a concrete, proposal-only `EvidenceGroundedResolutionAgent`. It consumes the existing `Incident`, `InvestigationResult`, `RetrievedContext`, and `Diagnosis`; calls the existing structured-output `LLMProvider`; validates every evidence UUID and code chunk citation against supplied upstream objects; and returns a typed `Resolution`.

The implemented runtime flow is:

```text
START
  -> Investigation
  -> Code Intelligence
  -> Diagnosis
  -> Resolution
  -> END
```

The agent cannot execute commands, invoke action or remediation tools, modify repositories, approve proposals, execute rollback, or verify outcomes. Task 005 ends after producing and storing a proposed Resolution.

## Files added

| File | Purpose |
| --- | --- |
| `backend/agents/resolution.py` | Concrete proposal-only Resolution Agent and strict LLM response model |
| `backend/api/routes/resolution.py` | Resolution run and stored-result retrieval endpoints |
| `backend/tests/test_resolution.py` | Deterministic agent, validation, safety, and four-node graph tests |
| `backend/tests/test_resolution_api.py` | API prerequisites, fail-closed configuration, execution, storage, and retrieval tests |
| `dashboard/components/ResolutionPanel.tsx` | Minimal Resolution display with four explicit states |
| `docs/task-005-report.md` | This implementation and verification report |

## Files modified

| Area | Files |
| --- | --- |
| Domain | `backend/models/domain.py`, `backend/models/__init__.py` |
| Agent contracts and exports | `backend/agents/protocols.py`, `backend/agents/__init__.py` |
| Orchestration | `backend/orchestration/contracts.py`, `backend/orchestration/graph.py` |
| Persistence | `backend/services/repositories.py`, `backend/services/__init__.py` |
| API wiring | `backend/api/dependencies.py`, `backend/api/main.py`, `backend/api/routes/__init__.py` |
| Test isolation | `backend/tests/conftest.py` |
| Dashboard | `dashboard/types/api.ts`, `dashboard/lib/api.ts`, `dashboard/hooks/useIncidentEvents.ts`, `dashboard/app/incidents/[id]/page.tsx`, `dashboard/app/globals.css` |
| Documentation | `README.md`, `docs/api-contract.md`, `docs/architecture.md`, `docs/repository-tree.txt` |

## Resolution model

`Resolution` contains only proposal and review context:

| Field | Meaning |
| --- | --- |
| `resolution_status` | `proposed`, `insufficient_evidence`, or `failed` |
| `proposed_action` | Descriptive proposal or `null`; not executable parameters |
| `rationale` | Evidence-grounded reasoning or trusted failure explanation |
| `confidence` | Pydantic-bounded value from 0 to 1 |
| `supporting_evidence_ids` | UUIDs validated against the supplied investigation |
| `supporting_code_references` | References expanded from validated retrieved chunks |
| `expected_outcome` | Intended outcome if later reviewed, approved, and executed |
| `risk_level` | `low`, `medium`, `high`, `critical`, or `null` |
| `prerequisites` | Conditions requiring confirmation before later action |
| `assumptions` | Explicit proposal assumptions |
| `missing_information` | Evidence or operational gaps |
| `rollback_considerations` | Planning considerations only; no rollback execution |
| `errors` | Trusted provider or deterministic validation failures |
| `created_at` | Proposal timestamp |

The model has no target resource, executable parameters, tool name, approval state, execution result, or idempotency key.

## Agent behavior

`EvidenceGroundedResolutionAgent` first validates that all supplied upstream results belong to the same incident. It validates unique evidence and chunk identifiers, verifies diagnosis evidence against the investigation, and requires every diagnosis code reference to exactly match a retrieved chunk, including repository ID, revision, path, URI, and line range.

If the diagnosis is not `diagnosed`, the agent returns `insufficient_evidence` without calling the LLM. Otherwise, it provides sanitized evidence, diagnosis context, retrieved chunks, and citation allowlists to the configured `LLMProvider`.

The system prompt explicitly prohibits commands, API calls, credentials, executable parameters, approval decisions, invented operational state, and claims that an action occurred.

## Deterministic validation

| Rule | Enforcement |
| --- | --- |
| Upstream incident IDs must match | Deterministic relationship check before LLM invocation |
| Diagnosis evidence must exist | Comparison with investigation evidence UUIDs |
| Diagnosis code references must exist exactly | Full reference comparison with retrieved chunks |
| Resolution evidence citations must exist | Evidence UUID allowlist comparison |
| Resolution code citations must exist | Retrieved chunk ID allowlist comparison |
| Paths and line ranges cannot be invented | Trusted code constructs references from matched chunks |
| Confidence must be between 0 and 1 | Pydantic validation |
| Proposed confidence must be at least 0.5 | Deterministic proposal threshold |
| Proposed action must be non-empty | Deterministic check |
| Expected outcome and risk are required | Deterministic check |
| Prerequisites are required | Deterministic non-empty check |
| Rollback considerations are required | Deterministic non-empty check |
| Insufficient result cannot propose an action | Deterministic check |
| Insufficient confidence cannot exceed 0.49 | Deterministic check |
| LLM cannot declare trusted failure | Direct `failed` output is rejected |

Any invalid structured output or unsupported citation rejects the complete proposal. The returned trusted failure contains no accepted proposal, evidence IDs, or code references.

## LangGraph changes

`DiagnosticGraph` now accepts an optional `ResolutionAgent`. This preserves existing three-agent construction and tests. The application runtime supplies all four agents, so its graph executes Resolution after Diagnosis.

`InvestigationGraph` was not changed. No approval, policy, execution, rollback, remediation, or verification node was added.

## API changes

| Method | Path | Behavior |
| --- | --- | --- |
| `POST` | `/api/v1/resolution/run` | Requires stored incident, investigation, code context, diagnosis, and configured LLM; proposes but does not execute |
| `GET` | `/api/v1/incidents/{incident_id}/resolution` | Returns only an actually stored Resolution; otherwise 404 |

The POST uses the existing repository, dependency, and event-bus patterns. It stores results in `InMemoryResolutionRepository` and emits `resolution.proposed` with non-sensitive summary fields.

Missing incident returns 404. Missing investigation, Code Intelligence result, or diagnosis returns 409. Missing OpenRouter configuration returns explicit 503. Malformed upstream relationships return 422.

## Dashboard changes

The incident detail page fetches the stored Resolution and adds a Resolution stage and panel. The panel distinguishes:

| State | Display |
| --- | --- |
| No result | **No resolution proposed.** |
| Insufficient evidence | **Insufficient evidence for a reliable resolution.** |
| Failed validation/provider | **Resolution proposal failed validation.** |
| Proposed | Action, rationale, confidence, risk, evidence IDs, immutable code references, expected outcome, prerequisites, assumptions, missing information, and rollback considerations |

The proposal view includes an explicit warning that no command, configuration change, approval, rollback, or remediation has been executed.

## Tests and results

Task 005 added 16 deterministic tests, increasing the full backend suite from 52 to 68 tests.

| Verification | Result |
| --- | --- |
| Backend imports | Passed |
| Ruff | Passed |
| Full backend suite | **68 passed, 0 failed** |
| Valid resolution | Passed |
| Insufficient evidence before LLM | Passed |
| LLM insufficient-evidence state | Passed |
| Invalid evidence UUID rejection | Passed |
| Invalid code citation rejection | Passed |
| Hallucinated diagnosis code reference rejection | Passed |
| Invalid confidence rejection | Passed |
| Invalid structured output handling | Passed |
| No action/execution dependency | Passed |
| Four-node LangGraph order | Passed |
| Resolution without incident | Passed |
| Resolution without investigation | Passed |
| Resolution without diagnosis | Passed |
| Unconfigured provider 503 | Passed |
| API run/store/retrieve | Passed |
| Explicit missing-result 404 | Passed |
| Prior Investigation regression | Passed |
| Prior Code Intelligence regression | Passed |
| Prior Diagnosis regression | Passed |
| FastAPI live `/health` | Passed |
| Resolution OpenAPI registration | Passed |
| Dashboard ESLint | Passed |
| Dashboard TypeScript | Passed |
| Dashboard production build | Passed |
| Windows source synchronization | **22 files verified byte-for-byte** |

Two non-blocking warnings originate in installed dependencies: a Starlette test-client deprecation warning and a LangGraph serializer pending-deprecation warning.

## Known limitations

Live Resolution calls require user-supplied OpenRouter key and model configuration. No credential was added. Investigation remains blocked in the default runtime because no real observability `ServiceReadTools` adapter is configured; Task 005 does not treat that environment limitation as an implementation defect.

Resolution persistence and events are process-local. Durable database persistence, authentication, RBAC, tenant isolation, audit retention, production secret management, Approval, policy execution, remediation, rollback execution, and Verification are not implemented.

## Operational-data and execution confirmation

No hardcoded operational data, fake incident, fake logs, fake metrics, fake deployment data, or production response behavior was introduced. Deterministic test fixtures exist only under the automated test suite and are explicitly labeled as test-boundary data.

**Resolution only proposes actions. It does not execute them.** No action tool, command runner, repository writer, infrastructure client, approval mechanism, rollback executor, or verification system is connected to the Resolution Agent.
