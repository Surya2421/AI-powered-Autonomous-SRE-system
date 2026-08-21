from datetime import datetime

from tools.read_tools import ToolObservation


class UnavailableServiceReadTools:
    """Default adapter used until real observability integrations are configured."""

    def __init__(self, reason: str = "No service observability adapter is configured.") -> None:
        self._reason = reason

    def _result(self, tool_name: str, parameters: dict[str, object]) -> ToolObservation:
        return ToolObservation.unavailable(
            tool_name=tool_name,
            source="unconfigured",
            parameters=parameters,
            reason=self._reason,
        )

    async def get_service_health(self, service: str, environment: str) -> ToolObservation:
        return self._result(
            "get_service_health", {"service": service, "environment": environment}
        )

    async def get_logs(
        self,
        service: str,
        environment: str,
        start: datetime,
        end: datetime,
        query: str | None = None,
    ) -> ToolObservation:
        return self._result(
            "get_logs",
            {
                "service": service,
                "environment": environment,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "query": query,
            },
        )

    async def get_metrics(
        self,
        service: str,
        environment: str,
        start: datetime,
        end: datetime,
        metric_names: list[str],
    ) -> ToolObservation:
        return self._result(
            "get_metrics",
            {
                "service": service,
                "environment": environment,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "metric_names": metric_names,
            },
        )

    async def get_recent_deployments(
        self, service: str, environment: str, limit: int = 10
    ) -> ToolObservation:
        return self._result(
            "get_recent_deployments",
            {"service": service, "environment": environment, "limit": limit},
        )

    async def check_health(self, service: str, environment: str) -> ToolObservation:
        return self._result("check_health", {"service": service, "environment": environment})
