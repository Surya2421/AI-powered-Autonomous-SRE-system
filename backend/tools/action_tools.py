from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class ActionToolResult:
    operation_id: str
    accepted: bool
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


class TestActionTool(Protocol):
    async def run_tests(
        self, repository: str, revision: str, test_scope: list[str]
    ) -> ActionToolResult: ...


class ServiceActionTools(Protocol):
    async def restart_service(
        self, service: str, environment: str, idempotency_key: str
    ) -> ActionToolResult: ...
    async def scale_service(
        self, service: str, environment: str, replicas: int, idempotency_key: str
    ) -> ActionToolResult: ...
    async def rollback_deployment(
        self, service: str, environment: str, deployment_id: str, idempotency_key: str
    ) -> ActionToolResult: ...
