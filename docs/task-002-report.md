# Task 002 — First Real Investigation Agent

> **Historical milestone.** Task 003 adds the Company Brain and Code Intelligence Agent. See [`task-003-report.md`](./task-003-report.md) for the current project status.

**Author:** Manus AI  
**Project:** AI-powered Autonomous SRE System  
**Windows path:** `D:\Development\AI-powered Autonomous SRE system`

## Executive result

Task 002 implements a concrete, evidence-grounded Investigation Agent. The agent accepts a validated incident, invokes four injected read-only tool methods, converts only successful observations into provenance-aware evidence, sends the supplied evidence through the replaceable LLM abstraction, validates structured output, enforces evidence-ID citations, and returns a typed `InvestigationResult`.

The OpenRouter transport is real HTTP implementation code, but no live OpenRouter request was made because project credentials and a configured model were not provided. Likewise, no infrastructure adapter was invented. The default API returns HTTP 503 until a real `ServiceReadTools` adapter and OpenRouter configuration are available.

## Files added

| File | Purpose |
| --- | --- |
| `backend/agents/investigation.py` | Concrete evidence-grounded Investigation Agent and strict LLM analysis schemas |
| `backend/tools/unavailable.py` | Default adapter that returns typed unavailable outcomes instead of fake operational data |
| `backend/tests/test_investigation.py` | Agent, evidence, failure, citation, and safety tests |
| `backend/tests/test_investigation_api.py` | API-to-concrete-agent-to-LangGraph execution and stored-result test |
| `backend/tests/test_openrouter.py` | OpenRouter request-shape, validation, and retry tests using mocked HTTP boundary |
| `dashboard/components/InvestigationResultPanel.tsx` | Minimal real investigation result display and no-result empty state |
| `docs/task-002-report.md` | This implementation and verification report |

## Files changed

| Area | Files changed |
| --- | --- |
| Domain contracts | `backend/models/domain.py`, `backend/models/__init__.py` |
| Agent exports | `backend/agents/__init__.py` |
| Read tools | `backend/tools/read_tools.py`, `backend/tools/__init__.py` |
| LLM and persistence | `backend/services/config.py`, `backend/services/llm.py`, `backend/services/repositories.py`, `backend/services/__init__.py` |
| Orchestration | `backend/orchestration/graph.py`, `backend/orchestration/__init__.py` |
| API | `backend/api/dependencies.py`, `backend/api/routes/agents.py`, `backend/api/routes/incidents.py` |
| Tests | `backend/tests/conftest.py`, `backend/tests/test_api.py` |
| Dashboard | `dashboard/app/incidents/[id]/page.tsx`, `dashboard/app/globals.css`, `dashboard/hooks/useIncidentEvents.ts`, `dashboard/lib/api.ts`, `dashboard/types/api.ts` |
| Configuration and documentation | `.env.example`, `README.md`, `docs/api-contract.md`, `docs/architecture.md`, `docs/repository-tree.txt` |

No action-tool implementation was changed. `restart_service`, `scale_service`, and `rollback_deployment` remain protocols only.

## Architecture changes

The implemented path is:

```text
Incident
  -> InvestigationGraph
  -> EvidenceGroundedInvestigationAgent
  -> ServiceReadTools
  -> ToolObservation[]
  -> Evidence[]
  -> LLMProvider
  -> validated hypotheses
  -> InvestigationResult
  -> process-local repository / SSE / dashboard
```

The LangGraph contains only `START -> investigation -> END`. It does not contain diagnosis, resolution, policy, approval, execution, rollback, or verification nodes.

The agent constructor accepts only `ServiceReadTools` and `LLMProvider`. It cannot access action tools through its dependency graph. The four investigation calls execute concurrently and use `asyncio.gather(..., return_exceptions=True)` so one failed source does not erase successful evidence from other sources.

## OpenRouter implementation

`OpenRouterProvider` performs non-streaming HTTP calls to the configured `/chat/completions` endpoint. The API key, base URL, model, timeout, and retry count come from settings/environment variables. Credentials are never logged.

The request uses `response_format.type=json_schema`, strict mode, a Pydantic-generated JSON Schema, and `provider.require_parameters=true`, matching OpenRouter's documented structured-output shape.[1] This provider-routing setting requests only endpoints supporting the required structured-output parameter.[1] Responses are parsed and validated again with Pydantic; malformed JSON, missing response fields, or schema-invalid content raises `LLMResponseValidationError`.

Network timeouts, network errors, and transient statuses `408`, `409`, `429`, `500`, `502`, `503`, and `504` receive bounded exponential retry handling. Other HTTP errors fail immediately without logging sensitive request content. Temperature is fixed at zero for more deterministic evidence analysis.[2]

## Investigation Agent behavior

The agent collects:

1. Service health
2. Application logs
3. Service metrics
4. Recent deployments

Successful observations become `Evidence` with:

- Incident ID
- Evidence kind
- Source
- Producing tool
- Original query and parameters
- Collection timestamp
- Raw observation
- Optional raw source reference
- Tool status metadata

The raw observation is preserved in the returned evidence object. A bounded serialization is used only for the LLM prompt to prevent unbounded request growth; this does not overwrite the stored raw observation.

The LLM receives the incident, the collected evidence, an explicit allowlist of evidence IDs, and known missing evidence. The system instruction prohibits invented logs, metrics, service state, deployments, code, root causes, or actions. Every hypothesis requires at least one supporting evidence ID. The agent rejects any cited ID that was not supplied.

| Condition | Result |
| --- | --- |
| All evidence sources succeed and analysis is supported | `completed` |
| Some evidence or tool calls are missing but supported analysis remains | `partial` |
| No usable evidence, or LLM says evidence is insufficient | `insufficient_evidence` |
| LLM/provider/validation/citation failure | `failed` |

When no usable evidence exists, the LLM is not called and confidence is zero.

## Tool implementation status

| Tool | Contract | Runtime implementation |
| --- | --- | --- |
| `get_service_health` | Implemented typed interface | Real adapter not provided; default returns unavailable |
| `get_logs` | Implemented typed interface | Real adapter not provided; default returns unavailable |
| `get_metrics` | Implemented typed interface | Real adapter not provided; default returns unavailable |
| `get_recent_deployments` | Implemented typed interface | Real adapter not provided; default returns unavailable |
| `check_health` | Existing read interface | Not used by the investigation plan |
| Action tools | Existing separate protocols | Not implemented and not injected into the agent |

A failed or unavailable tool never creates an `Evidence` object. It creates a missing-evidence entry and, for errors, an investigation error.

## API and dashboard

`POST /api/v1/agents/run` now executes the real one-node graph when dependencies are available. It stores the result, emits real investigation lifecycle events, and returns the `InvestigationResult`. Missing runtime dependencies return HTTP 503 with explicit reasons.

`GET /api/v1/incidents/{id}/investigation` returns a stored result. If no result exists, it returns HTTP 404 with `No investigation has been run.`

The incident details page displays investigation status, summary, overall confidence, evidence source and producer, collection time, evidence IDs, hypotheses, cited evidence IDs, missing evidence, and errors. Without a stored result it displays **No investigation has been run.** No fake result is rendered.

## Tests executed

Mocks exist only at the external read-tool, LLM, and HTTP boundaries. Tests do not claim real infrastructure or live OpenRouter integration.

| Verification | Result |
| --- | --- |
| Backend imports | Passed in stable verified source copy |
| Ruff | Passed |
| Backend tests | **21 passed, 0 failed** |
| OpenRouter strict request shape | Passed with `httpx.MockTransport` |
| OpenRouter invalid structured output rejection | Passed |
| OpenRouter transient retry | Passed |
| Agent evidence/provenance conversion | Passed |
| Missing/error tool handling | Passed |
| No-evidence LLM skip | Passed |
| LLM failure safety | Passed |
| Unknown evidence citation rejection | Passed |
| No action-tool dependency | Passed |
| API -> concrete agent -> LangGraph -> stored result | Passed with external boundaries mocked |
| Dashboard ESLint | Passed |
| Dashboard TypeScript | Passed |
| Dashboard production build | Passed |
| Stable-copy FastAPI live `/health` | Passed |
| Windows file synchronization | **21 backend files matched byte-for-byte** with passing source |

Two non-blocking warnings originate in installed dependencies: a Starlette test-client deprecation warning and a LangGraph serializer pending-deprecation warning.

The final Windows-mounted Uvicorn check was repeatedly interrupted by `Transport endpoint is not connected` while Python read unchanged files from the attached device. This is a mount/sidecar transport failure, not an application exception. The byte-identical stable backend started successfully and returned:

```json
{"status":"ok","service":"company-ai-sre-backend","version":"0.1.0"}
```

## What is genuinely working

- Concrete Investigation Agent logic
- Concurrent read-only observation collection
- Typed unavailable and error handling
- Provenance-aware evidence conversion
- Evidence-only LLM prompt construction
- Real OpenRouter HTTP transport code
- Strict structured-output validation
- Evidence citation enforcement
- Safe insufficient-evidence and failure results
- One-node LangGraph execution
- API execution, storage, retrieval, and SSE behavior when dependencies are injected
- Investigation dashboard rendering
- Fail-closed default API behavior

## What is still missing

- A real adapter to the target application's health, logs, metrics, and deployment sources
- A live OpenRouter verification using project credentials and the chosen structured-output-capable model
- PostgreSQL persistence and migrations
- Durable/replayable event delivery
- Authentication, RBAC, tenant isolation, secret management, redaction policy, and audit persistence
- Codebase ingestion/retrieval
- Diagnosis, resolution, policy-routing, approval, execution, rollback, and verification graph stages
- Production hosting and observability

## Assumptions

The separately developed target application will provide concrete connection details and credentials later. Until then, the correct behavior is dependency unavailability, not generated operational data. Investigation results remain process-local because PostgreSQL integration was outside Task 002. The model configured for OpenRouter must support structured outputs; `require_parameters=true` prevents silent routing to an endpoint lacking the required schema parameter.

## References

[1]: https://openrouter.ai/docs/guides/features/structured-outputs "OpenRouter — Structured Outputs"
[2]: https://openrouter.ai/docs/api_reference/parameters "OpenRouter — API Parameters"
