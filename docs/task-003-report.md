# Task 003 — Real Code Intelligence Agent

**Author:** Manus AI  
**Project:** AI-powered Autonomous SRE System  
**Windows path:** `D:\Development\AI-powered Autonomous SRE system`

## Executive result

Task 003 implements the first reusable Company Brain component and concrete Code Intelligence Agent. The system can ingest an explicitly allowed local repository, discover and filter files, redact common secret patterns, normalize multi-language documents, preserve paths and line ranges, create logical source chunks, build a process-local lexical index, and retrieve only context that exists in that index.

No external repository was cloned or accessed. No target application was created. The included repository under `backend/tests/fixtures/repository` is automated-test input only and is labeled as such. No diagnosis, remediation, action execution, or repository modification was implemented.

## Files added

| Area | Files |
| --- | --- |
| Company Brain | `company_brain/models.py`, `security.py`, `repository.py`, `chunking.py`, `ingestion.py`, `index.py` |
| Agent | `agents/code_intelligence.py` |
| API | `api/routes/code_intelligence.py` |
| Tests | `tests/test_company_brain.py`, `tests/test_code_intelligence_api.py`, test-only fixture repository |
| Dashboard | `components/CodeIntelligencePanel.tsx` |
| Documentation | `docs/task-003-report.md` |

## Files modified

| Area | Files |
| --- | --- |
| Contracts and exports | `company_brain/protocols.py`, `company_brain/__init__.py`, `agents/protocols.py`, `agents/__init__.py` |
| API and runtime | `api/dependencies.py`, `api/main.py`, `api/schemas.py`, `api/routes/__init__.py` |
| Models and services | `models/domain.py`, `services/config.py`, `services/repositories.py`, `services/__init__.py` |
| Test isolation | `tests/conftest.py` |
| Dashboard | `types/api.ts`, `lib/api.ts`, `hooks/useIncidentEvents.ts`, `app/incidents/[id]/page.tsx`, `app/globals.css` |
| Configuration and docs | `.env.example`, `README.md`, `docs/api-contract.md`, `docs/architecture.md`, `docs/repository-tree.txt`, `docs/task-002-report.md` |

## Repository ingestion implementation

`LocalRepository` implements the repository abstraction without assuming a host, organization, repository name, branch, language, framework, or directory layout. It recursively discovers regular files, does not follow symlinks, and can read a local Git HEAD when available without executing Git commands.

The ingestion stages are explicit:

```text
LocalRepository
  -> discovery
  -> RepositoryFilter
  -> UTF-8 loading
  -> SecretRedactor
  -> SourceDocument normalization
  -> CodeAwareChunker
  -> InMemoryLexicalCodeIndex
```

Generated and irrelevant directories are excluded by default, including `.git`, `node_modules`, `__pycache__`, `.next`, `dist`, `build`, `coverage`, virtual environments, caches, and common language build directories. Binary suffixes, NUL-containing content, undecodable content, symlinks, unreadable files, and files exceeding the configurable size limit are skipped.

## Document model and provenance

Every document and chunk stores repository ID, revision, repository-relative path, language/type, exact line range, redacted content, `repo://` source URI, ingestion timestamp, and metadata. Original paths are never replaced by anonymous IDs. Chunk IDs are deterministic hashes of repository, revision, path, and line range.

## Chunking implementation

The chunker recognizes common Python functions/classes, JavaScript and TypeScript functions/classes/interfaces/types/enums, common method declarations, Markdown headings, and INI-style sections. Logical sections are retained when they fit the line limit. Oversized sections are split into bounded overlapping line windows. This approach supports mixed-language repositories now while leaving a clear replacement point for future AST-specific parsers.

## Indexing implementation

`InMemoryLexicalCodeIndex` is a real process-local normalized document store and lexical metadata index. It tokenizes paths and content, stores term frequencies and document frequencies, and ranks matches with BM25-style length-normalized scoring. It supports multiple repository IDs, one current snapshot per ID, deterministic ordering, and explicit indexed-state checks.

This is not a vector database. The index is not durable and is rebuilt after backend restart.

## Retrieval implementation

Retrieval accepts the incident, investigation result, query, result limit, and optional repository ID. It searches only the chosen indexed snapshot. Matching terms may come from error names, endpoint paths, service names, configuration names, file paths, evidence text, and other technical terminology.

Every returned `RetrievedChunk` is created from an existing `IndexedChunk`. Results contain exact path, line range, revision, source URI, redacted content, relevance score, and human-readable path/content match reasons. A query with no matching index terms returns `no_relevant_context` and an empty chunk list.

## Code Intelligence Agent implementation

`RepositoryCodeIntelligenceAgent` extracts and sanitizes technical signals from the incident and investigation. It creates deterministic queries, performs repository retrieval, merges duplicate chunks, retains strongest relevance, combines retrieval reasons, and applies the configured result limit.

An optional LLM can propose additional search queries. It cannot generate code context or source paths. LLM failure is caught, recorded as a warning, and deterministic retrieval continues. Tests verify that an LLM failure cannot add a nonexistent file.

The agent does not diagnose root cause, recommend remediation, or invoke action tools.

## Security and secret handling

| Control | Behavior |
| --- | --- |
| Allowed filesystem roots | API indexing is disabled without configuration; out-of-root paths return 403 |
| Symlinks | Directory and file symlinks are not followed |
| Secret filenames | Environment files, key stores, private keys, registry credentials, and common credential files are skipped |
| Content redaction | Private-key blocks, secret-like assignments, bearer tokens, and common token prefixes are replaced before indexing |
| Binary handling | Extension filtering plus NUL-byte and UTF-8 checks |
| Large files | Configurable byte limit, default 1 MB |
| Execution | Retrieved code is never executed and no command tool exists |
| Modification | Repository files are never written or changed |
| LLM exposure | Only sanitized incident/investigation signals are available to optional query planning; indexed code is not sent by this agent |

Secret detection is intentionally conservative but cannot guarantee detection of every organization-specific credential format. Production deployment still needs tenant-specific classification, authorization, encrypted credentials, and audit controls.

## API changes

`POST /api/v1/company-brain/repositories/index` indexes a real local path only when it resolves under `CODE_REPOSITORY_ALLOWED_ROOTS`. It returns a real `IngestionReport`.

`POST /api/v1/code-intelligence/run` requires an existing incident, stored investigation, and indexed repository. It runs the concrete agent, stores the result, emits `code_context.retrieved`, and returns `RetrievedContext`.

`GET /api/v1/incidents/{id}/code-intelligence` returns only an actually stored result, otherwise 404 with `No code intelligence result.`

## Dashboard changes

The existing incident page now includes a minimal Code Intelligence panel. It displays status, repository, revision, paths, line ranges, relevance, retrieval reasons, source URIs, and redacted chunk content. It displays **No code intelligence result.** before execution and **No relevant code context found.** when retrieval completes without matches. No dashboard redesign was performed.

## Tests executed

| Verification | Result |
| --- | --- |
| Backend import | Passed |
| Ruff | Passed |
| Backend suite | **35 passed, 0 failed** |
| Repository discovery | Passed |
| Ignored directories | Passed |
| Binary exclusion | Passed |
| Large-file exclusion | Passed |
| Secret-file exclusion and content redaction | Passed |
| Provenance and line ranges | Passed |
| Logical chunking | Passed |
| Multi-language ingestion | Passed |
| Index creation | Passed |
| Relevant retrieval | Passed |
| Nonexistent-file rejection | Passed |
| Explicit no-context state | Passed |
| LLM failure safety | Passed |
| Allowed-root API enforcement | Passed |
| Index/run/store/retrieve API flow | Passed |
| Existing Investigation Agent tests | Passed |
| FastAPI live `/health` | Passed |
| Dashboard ESLint | Passed |
| Dashboard TypeScript | Passed |
| Dashboard production build | Passed |
| Windows synchronization | **40 files verified byte-for-byte** |

Two non-blocking warnings come from installed dependencies: a Starlette test-client deprecation warning and a LangGraph serializer pending-deprecation warning.

The live FastAPI check passed from the stable source workspace used for all tests. A final launch directly through the attached Windows filesystem did not reach `/health` within the extended check window; its log contained only the LangGraph dependency warning and no application traceback. This is recorded as a mounted-filesystem startup limitation. The 40 synchronized code, fixture, and dashboard files were independently compared byte-for-byte with the passing source before this check, and the six documentation/configuration files were also checksum-verified after synchronization.

## What is genuinely working

The local repository ingestion, filtering, redaction, normalization, chunking, indexing, lexical retrieval, concrete agent, API, process-local result storage, SSE event, and dashboard result rendering are implemented and tested. The retrieval system returns real content from the test fixture and rejects nonexistent paths.

## What is still missing

External Git hosting integration, cloning, credential handling, automatic repository synchronization, incremental indexing, durable index persistence, vector/embedding retrieval, organization-specific secret classification, authentication/RBAC, tenant isolation, code ownership metadata, AST parsers, diagnosis, resolution, approvals, execution, remediation, rollback, and verification remain unimplemented.

## Assumptions

A real customer repository will later be supplied through a repository connector or an allowed local checkout. Task 003 uses lexical retrieval because it is reliable, transparent, and requires no unprovided embedding service. The index and retrieval-result repositories are process-local prototypes. The optional LLM is not required for core retrieval and cannot author returned code context.
