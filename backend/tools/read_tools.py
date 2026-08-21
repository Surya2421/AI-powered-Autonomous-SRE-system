from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, Field

from models.domain import utc_now


class ToolResultStatus(StrEnum):
    SUCCESS = "success"
    UNAVAILABLE = "unavailable"
    ERROR = "error"


class ToolQuery(BaseModel):
    tool_name: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    requested_at: datetime = Field(default_factory=utc_now)


class ToolObservation(BaseModel):
    status: ToolResultStatus
    source: str
    query: ToolQuery
    collected_at: datetime = Field(default_factory=utc_now)
    data: dict[str, Any] = Field(default_factory=dict)
    raw_reference: str | None = None
    error_code: str | None = None
    error_message: str | None = None

    @classmethod
    def unavailable(
        cls, *, tool_name: str, source: str, parameters: dict[str, Any], reason: str
    ) -> ToolObservation:
        return cls(
            status=ToolResultStatus.UNAVAILABLE,
            source=source,
            query=ToolQuery(tool_name=tool_name, parameters=parameters),
            error_code="tool_unavailable",
            error_message=reason,
        )

    @classmethod
    def error(
        cls, *, tool_name: str, source: str, parameters: dict[str, Any], message: str
    ) -> ToolObservation:
        return cls(
            status=ToolResultStatus.ERROR,
            source=source,
            query=ToolQuery(tool_name=tool_name, parameters=parameters),
            error_code="tool_error",
            error_message=message,
        )


class ServiceReadTools(Protocol):
    async def get_service_health(self, service: str, environment: str) -> ToolObservation: ...

    async def get_logs(
        self,
        service: str,
        environment: str,
        start: datetime,
        end: datetime,
        query: str | None = None,
    ) -> ToolObservation: ...

    async def get_metrics(
        self,
        service: str,
        environment: str,
        start: datetime,
        end: datetime,
        metric_names: list[str],
    ) -> ToolObservation: ...

    async def get_recent_deployments(
        self, service: str, environment: str, limit: int = 10
    ) -> ToolObservation: ...

    async def check_health(self, service: str, environment: str) -> ToolObservation: ...


class CodeReadTools(Protocol):
    async def search_code(
        self, query: str, repository: str, revision: str
    ) -> ToolObservation: ...

    async def read_code(
        self, path: str, repository: str, revision: str
    ) -> ToolObservation: ...
