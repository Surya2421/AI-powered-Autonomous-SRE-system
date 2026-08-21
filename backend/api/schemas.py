from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from models import ApprovalDecisionAction, Incident, IncidentStatus, Severity


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


class IncidentCreateRequest(BaseModel):
    external_id: str | None = None
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    service: str = Field(min_length=1, max_length=200)
    environment: str = Field(min_length=1, max_length=100)
    severity: Severity
    source: str = Field(min_length=1, max_length=200)
    labels: dict[str, str] = Field(default_factory=dict)


class IncidentListResponse(BaseModel):
    items: list[Incident]
    total: int


class AgentRunRequest(BaseModel):
    incident_id: UUID


class AgentRunResponse(BaseModel):
    incident_id: UUID
    accepted: bool
    message: str


class RepositoryIndexRequest(BaseModel):
    path: str = Field(min_length=1, max_length=2000)
    repository_id: str | None = Field(default=None, min_length=1, max_length=200)
    revision: str | None = Field(default=None, min_length=1, max_length=200)


class CodeIntelligenceRunRequest(BaseModel):
    incident_id: UUID
    repository_id: str | None = Field(default=None, min_length=1, max_length=200)
    query: str | None = Field(default=None, max_length=2000)
    limit: int = Field(default=10, ge=1, le=50)


class ApprovalCreateRequest(BaseModel):
    incident_id: UUID
    policy_decision_id: UUID


class ApprovalDecisionRequest(BaseModel):
    decision: ApprovalDecisionAction
    reason: str = Field(min_length=1, max_length=2000)
    approver_identity: str = Field(min_length=1, max_length=200)


class DashboardOverviewResponse(BaseModel):
    active_incidents: int
    pending_approvals: int
    incidents_by_status: dict[IncidentStatus, int]
    last_updated_at: datetime
