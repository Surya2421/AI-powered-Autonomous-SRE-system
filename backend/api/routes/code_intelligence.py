from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from api.dependencies import (
    CompanyBrainRuntime,
    get_code_context_repository,
    get_company_brain_runtime,
    get_event_bus,
    get_incident_repository,
    get_investigation_repository,
)
from api.schemas import CodeIntelligenceRunRequest, RepositoryIndexRequest
from company_brain import (
    CodeIntelligenceStatus,
    IngestionReport,
    LocalRepository,
    RepositoryFilter,
    RetrievedContext,
)
from models import EventType, IncidentEvent
from services import (
    IncidentEventBus,
    InMemoryCodeContextRepository,
    InMemoryIncidentRepository,
    InMemoryInvestigationRepository,
)

router = APIRouter(tags=["code-intelligence"])


@router.post("/company-brain/repositories/index", response_model=IngestionReport)
async def index_repository(
    payload: RepositoryIndexRequest,
    runtime: Annotated[CompanyBrainRuntime, Depends(get_company_brain_runtime)],
) -> IngestionReport:
    if not runtime.allowed_roots:
        raise HTTPException(
            status_code=503,
            detail=(
                "No repository roots are allowed. Configure "
                "CODE_REPOSITORY_ALLOWED_ROOTS before indexing."
            ),
        )
    requested = Path(payload.path).expanduser().resolve()
    if not any(requested.is_relative_to(root) for root in runtime.allowed_roots):
        raise HTTPException(
            status_code=403,
            detail="Repository path is outside the configured allowed roots.",
        )
    try:
        repository = LocalRepository(
            requested,
            identifier=payload.repository_id,
            revision=payload.revision,
            filter_rules=RepositoryFilter(
                max_file_bytes=runtime.max_file_bytes
            ),
        )
        return await runtime.pipeline.run(repository)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/code-intelligence/run", response_model=RetrievedContext)
async def run_code_intelligence(
    payload: CodeIntelligenceRunRequest,
    incidents: Annotated[
        InMemoryIncidentRepository, Depends(get_incident_repository)
    ],
    investigations: Annotated[
        InMemoryInvestigationRepository, Depends(get_investigation_repository)
    ],
    results: Annotated[
        InMemoryCodeContextRepository, Depends(get_code_context_repository)
    ],
    bus: Annotated[IncidentEventBus, Depends(get_event_bus)],
    runtime: Annotated[CompanyBrainRuntime, Depends(get_company_brain_runtime)],
) -> RetrievedContext:
    incident = await incidents.get(payload.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    investigation = await investigations.get(payload.incident_id)
    if investigation is None:
        raise HTTPException(
            status_code=409,
            detail="A completed investigation is required before code intelligence.",
        )
    if not runtime.index.is_indexed(payload.repository_id):
        raise HTTPException(
            status_code=503,
            detail="The requested repository has not been indexed.",
        )
    context = await runtime.agent.retrieve_context(
        incident,
        investigation,
        query=payload.query,
        limit=payload.limit,
        repository_id=payload.repository_id,
    )
    if context.status == CodeIntelligenceStatus.REPOSITORY_NOT_INDEXED:
        raise HTTPException(
            status_code=503,
            detail="The requested repository has not been indexed.",
        )
    await results.save(incident.id, context)
    await bus.publish(
        IncidentEvent(
            incident_id=incident.id,
            event_type=EventType.CODE_CONTEXT_RETRIEVED,
            actor="code-intelligence-agent",
            payload={
                "status": context.status.value,
                "repository_id": context.repository_id,
                "chunk_count": len(context.chunks),
            },
        )
    )
    return context


@router.get(
    "/incidents/{incident_id}/code-intelligence",
    response_model=RetrievedContext,
)
async def get_code_intelligence(
    incident_id: UUID,
    results: Annotated[
        InMemoryCodeContextRepository, Depends(get_code_context_repository)
    ],
) -> RetrievedContext:
    context = await results.get(incident_id)
    if context is None:
        raise HTTPException(
            status_code=404, detail="No code intelligence result."
        )
    return context
