from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from api.dependencies import get_incident_repository
from api.schemas import DashboardOverviewResponse
from models import IncidentStatus
from services import InMemoryIncidentRepository

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/overview", response_model=DashboardOverviewResponse)
async def overview(
    repository: Annotated[
        InMemoryIncidentRepository, Depends(get_incident_repository)
    ],
) -> DashboardOverviewResponse:
    incidents = await repository.list()
    terminal = {IncidentStatus.RESOLVED, IncidentStatus.ROLLED_BACK}
    counts = {status: 0 for status in IncidentStatus}
    for incident in incidents:
        counts[incident.status] += 1
    return DashboardOverviewResponse(
        active_incidents=sum(incident.status not in terminal for incident in incidents),
        pending_approvals=counts[IncidentStatus.AWAITING_APPROVAL],
        incidents_by_status=counts,
        last_updated_at=datetime.now(UTC),
    )
