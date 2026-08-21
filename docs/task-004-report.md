# Task 004 — Real Diagnosis Agent

**Author:** Manus AI  
**Project:** AI-powered Autonomous SRE System  
**Windows path:** `D:\Development\AI-powered Autonomous SRE system`

## Executive result

Task 004 implements a concrete, read/reason-only Diagnosis Agent. It accepts existing Pydantic `Incident`, `InvestigationResult`, and `RetrievedContext` objects; invokes the existing structured-output LLM provider; validates every evidence and code citation against the supplied inputs; and returns a typed `Diagnosis`. It cannot execute commands, mutate repositories, access infrastructure, or invoke action tools.

The pipeline now has a three-node LangGraph:

```text
Incident -> Investigation -> Code Intelligence -> Diagnosis
```

No Resolution, Approval, Execution, Remediation, Rollback, or Verification stage was added.

## Files added

| File | Purpose |
| --- | --- |
| `backend/agents/diagnosis.py` | Concrete Diagnosis Agent, strict LLM schemas, input and output validation |
| `backend/api/routes/diagnosis.py` | Diagnosis execution and stored-result retrieval API |
| `backend/tests/test_diagnosis.py` | Agent, citation, failure, insufficiency, safety, and graph tests |
| `backend/tests/test_diagnosis_api.py` | API prerequisites, dependency errors, execution, persistence, and retrieval tests |
| `dashboard/components/DiagnosisPanel.tsx` | Minimal real Diagnosis display |
| `docs/task-004-report.md` | This report |

## Files modified

| Area | Files |
| --- | --- |
| Domain models | `backend/models/domain.py`, `backend/models/__init__.py` |
| Agent exports | `backend/agents/__init__.py` |
| Orchestration | `backend/orchestration/graph.py`, `backend/orchestration/__init__.py` |
| Runtime and API | `backend/api/dependencies.py`, `backend/api/main.py`, `backend/api/routes/__init__.py` |
| Persistence | `backend/services/repositories.py`, `backend/services/__init__.py` |
| Test isolation | `backend/tests/conftest.py` |
| Dashboard | `dashboard/types/api.ts`, `dashboard/lib/api.ts`, `dashboard/app/incidents/[id]/page.tsx`, `dashboard/app/globals.css` |
| Documentation | `README.md`, `docs/api-contract.md`, `docs/architecture.md`, `docs/repository-tree.txt` |

## Diagnosis Agent implementation

`EvidenceGroundedDiagnosisAgent` receives only three domain inputs and one dependency: the existing `LLMProvider`. It validates that the investigation belongs to the incident, that evidence IDs are unique, and that investigation hypotheses cite only supplied evidence. A missing or failed investigation returns `insufficient_evidence` without calling the LLM.

The model receives the incident, sanitized evidence, provenance, investigation hypotheses, missing evidence, and retrieved code chunks. The prompt includes two explicit allowlists: evidence UUIDs and code chunk IDs. It instructs the model not to invent logs, metrics, deployments, configuration, files, lines, or actions.

## Model changes

`Diagnosis` now contains:

| Field | Meaning |
| --- | --- |
| `diagnosis_status` | `diagnosed`, `insufficient_evidence`, or `failed` |
| `root_cause` | Accepted likely cause, or `null` |
| `confidence` | Pydantic-bounded value from 0 to 1 |
| `supporting_evidence_ids` | Validated evidence UUIDs |
| `relevant_code_references` | Deterministically expanded source references |
| `observed_facts` | Claims with evidence and/or code citations |
| `alternatives` | Evidence-supported alternatives, confidence, and why less likely |
| `missing_evidence` | Explicit information gaps |
| `reasoning_summary` | Concise evidence-grounded reasoning |
| `errors` | Provider or validation failures |
| `created_at` | Diagnosis timestamp |

`CodeReference` stores chunk ID, repository ID, revision, path, exact line range, and source URI. `AlternativeDiagnosis` stores hypothesis, evidence IDs, confidence, and why it is less likely. `DiagnosticClaim` stores a factual statement and its accepted citations.

## Deterministic validation rules

| Rule | Enforcement |
| --- | --- |
| Evidence IDs must exist | Set comparison against `InvestigationResult.evidence` |
| Code references must exist | Model cites chunk IDs; set comparison against `RetrievedContext.chunks` |
| Paths and line ranges cannot be invented | Copied from the matched chunk, never accepted from LLM output |
| Confidence must be 0–1 | Pydantic validation |
| Diagnosed root cause must be non-empty | Post-output deterministic check |
| Diagnosed root cause needs evidence | At least one validated supporting evidence ID |
| Diagnosed result needs observed facts | At least one fact citing evidence or code |
| Insufficient result cannot assert root cause | Deterministic check |
| Insufficient confidence is limited | Maximum `0.49` |
| Insufficient result needs meaningful gaps | Non-empty missing-evidence check and deterministic fallback |
| Alternative evidence must exist | Same evidence allowlist validation |
| Duplicate retrieved chunk IDs are rejected | Deterministic uniqueness check |
| LLM cannot declare internal failure | Direct `failed` output is rejected; failure is generated by trusted code |

Any invalid structured output, unknown citation, empty diagnosed root cause, malformed alternative, or unsupported claim rejects the entire model result. The returned Diagnosis has status `failed`, confidence zero, no root cause, no evidence citations, and no code references.

## LangGraph changes

`DiagnosticGraph` executes exactly:

```text
START -> investigation -> code_intelligence -> diagnosis -> END
```

Each node accepts and returns `OrchestrationState`. Missing prerequisite state produces an explicit graph error. The existing `InvestigationGraph` remains available for investigation-only API execution. No action or future lifecycle nodes were added.

## API changes

`POST /api/v1/diagnosis/run` requires an existing incident, stored investigation, stored Code Intelligence result, and configured OpenRouter provider. Missing inputs return explicit `404`, `409`, or `503` responses. Malformed input relationships return `422`.

The endpoint stores the real Diagnosis in `InMemoryDiagnosisRepository`, emits `diagnosis.created`, and returns the typed result. `GET /api/v1/incidents/{id}/diagnosis` returns only a stored result, otherwise `404 No diagnosis has been run.`

## Dashboard changes

The existing incident detail page now fetches and displays the stored Diagnosis. The panel shows status, root cause, confidence, reasoning summary, supporting evidence IDs, immutable code references, observed facts, alternatives, missing evidence, and errors. It displays **No diagnosis has been run.** before execution and **Insufficient evidence for a reliable diagnosis.** for insufficient results. No dashboard redesign was performed.

## Tests and results

Mocks are used only for deterministic LLM boundary responses. They do not claim real OpenRouter or infrastructure validation.

| Verification | Result |
| --- | --- |
| Backend imports | Passed |
| Ruff | Passed |
| Full backend suite | **52 passed, 0 failed** |
| Valid diagnosis | Passed |
| Evidence allowlist | Passed |
| Unknown evidence rejection | Passed |
| Unknown code chunk rejection | Passed |
| Confidence bounds | Passed |
| Empty root-cause rejection | Passed |
| Insufficient-evidence state | Passed |
| Meaningful missing-evidence fallback | Passed |
| Alternative hypothesis validation | Passed |
| Structured-output failure safety | Passed |
| Malformed input relationship rejection | Passed |
| No mutating dependency | Passed |
| Three-node LangGraph | Passed |
| Diagnosis API prerequisites | Passed |
| Diagnosis API dependency error | Passed |
| Diagnosis API run/store/retrieve | Passed |
| Investigation Agent regression | Passed |
| Code Intelligence regression | Passed |
| FastAPI live `/health` | Passed from stable verified source |
| Dashboard ESLint | Passed |
| Dashboard TypeScript | Passed |
| Dashboard production build | Passed |
| Windows synchronization | **20 files verified byte-for-byte** |

Two non-blocking warnings originate in installed dependencies: a Starlette test-client deprecation warning and a LangGraph serializer pending-deprecation warning.

## What genuinely works

The Diagnosis Agent consumes real domain objects, calls the existing provider abstraction, produces structured results, validates all citations, creates code references only from retrieved chunks, explicitly handles insufficient evidence, persists results, emits an event, and renders results in the dashboard. The complete backend regression suite for Tasks 001–004 passes.

## What remains missing

A live Diagnosis call using user-provided OpenRouter credentials and a selected supported model was not performed. Diagnosis persistence is process-local. Durable database storage, authentication/RBAC, tenant isolation, audit persistence, production secret management, Resolution Agent, approval workflow, Execution, remediation, rollback, and Verification Agent remain unimplemented.

## Assumptions

A diagnosis may be evidence-supported without code context citations when the retrieved repository has no relevant chunks, but it must always cite investigation evidence. Optional code citations must refer to supplied chunks. The model is advisory; deterministic validation is authoritative. Task 004 stops after Diagnosis.
