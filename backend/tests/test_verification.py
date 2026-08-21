from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from agents import (
    DeterministicPostExecutionVerificationAgent,
    VerificationLifecycleError,
    VerificationRelationshipError,
)
from models import (
    ApprovalStatus,
    ExecutionResult,
    ExecutionStatus,
    PolicyGateOutcome,
    RecoveryCriteria,
    RiskLevel,
    TypedActionType,
    VerificationStatus,
)
from tests.test_policy_gate import make_incident, make_resolution
from tools import ToolObservation, ToolQuery, ToolResultStatus, UnavailableServiceReadTools


def observation(tool_name, data, *, collected_at=None, status=ToolResultStatus.SUCCESS):
    return ToolObservation(
        status=status,
        source="verification-test-adapter",
        query=ToolQuery(tool_name=tool_name, parameters={"scope": "fresh"}),
        collected_at=collected_at or datetime.now(UTC),
        data=data,
    )


class FakeReadTools:
    def __init__(self, *, health, logs, metrics, deployments):
        self.results = {
            "get_service_health": health,
            "get_logs": logs,
            "get_metrics": metrics,
            "get_recent_deployments": deployments,
        }
        self.calls: list[str] = []

    async def get_service_health(self, service, environment):
        self.calls.append("get_service_health")
        return self.results["get_service_health"]

    async def get_logs(self, service, environment, start, end, query=None):
        self.calls.append("get_logs")
        return self.results["get_logs"]

    async def get_metrics(self, service, environment, start, end, metric_names):
        self.calls.append("get_metrics")
        return self.results["get_metrics"]

    async def get_recent_deployments(self, service, environment, limit=10):
        self.calls.append("get_recent_deployments")
        return self.results["get_recent_deployments"]

    async def check_health(self, service, environment):
        return self.results["get_service_health"]


def make_inputs(*, execution_status=ExecutionStatus.SUCCEEDED, simulation=True):
    incident = make_incident()
    resolution = make_resolution(incident, risk_level=RiskLevel.LOW)
    completed = datetime.now(UTC) - timedelta(minutes=2)
    execution = ExecutionResult(
        execution_id=uuid4(),
        incident_id=incident.id,
        resolution_id=resolution.id,
        policy_decision_id=uuid4(),
        action_type=TypedActionType.RESTART_SERVICE,
        target_service=incident.service,
        target=incident.service,
        environment=incident.environment,
        policy_outcome=PolicyGateOutcome.AUTO_ALLOWED,
        approval_status=ApprovalStatus.NOT_REQUIRED,
        execution_status=execution_status,
        started_at=completed - timedelta(seconds=1),
        completed_at=completed,
        executor_type="prototype-dry-run" if simulation else "test-read-only-fixture",
        simulation=simulation,
        idempotency_key="verification-input-001",
        safe_result_summary="Execution metadata only; not recovery evidence.",
    )
    criteria = RecoveryCriteria(
        service=incident.service,
        environment=incident.environment,
        expected_health_state="healthy",
        minimum_availability=0.99,
        maximum_error_rate=0.01,
        maximum_latency_ms=250,
        expected_outcome=resolution.expected_outcome,
    )
    return incident, resolution, execution, criteria


def healthy_tools(*, contradictory=False):
    return FakeReadTools(
        health=observation(
            "get_service_health",
            {"status": "healthy", "contradictory": contradictory},
        ),
        logs=observation("get_logs", {"error_count": 0}),
        metrics=observation(
            "get_metrics",
            {
                "availability": 0.999,
                "error_rate": 0.002,
                "latency_ms": 120,
            },
        ),
        deployments=observation("get_recent_deployments", {"items": []}),
    )


@pytest.mark.asyncio
async def test_successful_execution_and_healthy_fresh_evidence_is_recovered():
    incident, resolution, execution, criteria = make_inputs()
    tools = healthy_tools()

    result = await DeterministicPostExecutionVerificationAgent(tools).verify(
        incident, execution, resolution, criteria
    )

    assert result.status == VerificationStatus.RECOVERED
    assert result.confidence >= 0.7
    assert len(result.evidence) == 4
    assert all(item.collected_at >= execution.completed_at for item in result.evidence)
    assert all(item.satisfied is True for item in result.assessments)


@pytest.mark.asyncio
async def test_successful_execution_and_unhealthy_evidence_is_not_recovered():
    incident, resolution, execution, criteria = make_inputs()
    tools = healthy_tools()
    tools.results["get_service_health"] = observation(
        "get_service_health", {"status": "unhealthy"}
    )
    tools.results["get_metrics"] = observation(
        "get_metrics",
        {"availability": 0.8, "error_rate": 0.25, "latency_ms": 2200},
    )

    result = await DeterministicPostExecutionVerificationAgent(tools).verify(
        incident, execution, resolution, criteria
    )

    assert result.status == VerificationStatus.NOT_RECOVERED
    assert any(item.satisfied is False for item in result.assessments)


@pytest.mark.asyncio
async def test_successful_execution_with_insufficient_evidence_is_inconclusive():
    incident, resolution, execution, criteria = make_inputs()
    tools = healthy_tools()
    tools.results["get_metrics"] = ToolObservation.unavailable(
        tool_name="get_metrics",
        source="test",
        parameters={},
        reason="metrics unavailable",
    )

    result = await DeterministicPostExecutionVerificationAgent(tools).verify(
        incident, execution, resolution, criteria
    )

    assert result.status == VerificationStatus.INCONCLUSIVE
    assert result.confidence < 0.5
    assert "required metrics evidence missing" in result.missing_evidence


@pytest.mark.asyncio
async def test_contradictory_fresh_evidence_is_inconclusive():
    incident, resolution, execution, criteria = make_inputs()

    result = await DeterministicPostExecutionVerificationAgent(
        healthy_tools(contradictory=True)
    ).verify(incident, execution, resolution, criteria)

    assert result.status == VerificationStatus.INCONCLUSIVE
    assert "contradictory" in result.summary.lower()


@pytest.mark.asyncio
async def test_execution_success_alone_never_produces_recovered():
    incident, resolution, execution, criteria = make_inputs()

    result = await DeterministicPostExecutionVerificationAgent(
        UnavailableServiceReadTools()
    ).verify(incident, execution, resolution, criteria)

    assert execution.execution_status == ExecutionStatus.SUCCEEDED
    assert result.status == VerificationStatus.INCONCLUSIVE
    assert result.status != VerificationStatus.RECOVERED
    assert result.confidence < 0.5


@pytest.mark.asyncio
async def test_failed_execution_with_healthy_evidence_cannot_claim_recovery():
    incident, resolution, execution, criteria = make_inputs(
        execution_status=ExecutionStatus.FAILED
    )

    result = await DeterministicPostExecutionVerificationAgent(
        healthy_tools()
    ).verify(incident, execution, resolution, criteria)

    assert result.status == VerificationStatus.INCONCLUSIVE
    assert "failed execution" in result.summary.lower()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status",
    [
        ExecutionStatus.REJECTED,
        ExecutionStatus.NOT_STARTED,
        ExecutionStatus.VALIDATING,
        ExecutionStatus.RUNNING,
        ExecutionStatus.SKIPPED,
        ExecutionStatus.IDEMPOTENT_REPLAY,
    ],
)
async def test_nonterminal_rejected_and_replay_statuses_are_not_verified(status):
    incident, resolution, execution, criteria = make_inputs(execution_status=status)

    with pytest.raises(VerificationLifecycleError):
        await DeterministicPostExecutionVerificationAgent(healthy_tools()).verify(
            incident, execution, resolution, criteria
        )


@pytest.mark.asyncio
async def test_all_read_tool_exceptions_are_verification_failed():
    class ExplodingTools(FakeReadTools):
        async def get_service_health(self, service, environment):
            raise RuntimeError("secret should not leak")

        async def get_logs(self, service, environment, start, end, query=None):
            raise RuntimeError("boom")

        async def get_metrics(self, service, environment, start, end, metric_names):
            raise RuntimeError("boom")

        async def get_recent_deployments(self, service, environment, limit=10):
            raise RuntimeError("boom")

    incident, resolution, execution, criteria = make_inputs()
    tools = ExplodingTools(health=None, logs=None, metrics=None, deployments=None)

    result = await DeterministicPostExecutionVerificationAgent(tools).verify(
        incident, execution, resolution, criteria
    )

    assert result.status == VerificationStatus.VERIFICATION_FAILED
    assert result.confidence == 0
    assert "secret should not leak" not in result.model_dump_json()


@pytest.mark.asyncio
async def test_stale_evidence_is_rejected_and_inconclusive():
    incident, resolution, execution, criteria = make_inputs()
    stale = execution.completed_at - timedelta(seconds=1)
    tools = healthy_tools()
    for name in tools.results:
        current = tools.results[name]
        tools.results[name] = current.model_copy(update={"collected_at": stale})

    result = await DeterministicPostExecutionVerificationAgent(tools).verify(
        incident, execution, resolution, criteria
    )

    assert result.status == VerificationStatus.INCONCLUSIVE
    assert result.evidence == []
    assert any("stale" in item for item in result.missing_evidence)


@pytest.mark.asyncio
async def test_missing_threshold_criteria_is_inconclusive_even_with_evidence():
    incident, resolution, execution, _ = make_inputs()
    criteria = RecoveryCriteria(
        service=incident.service,
        environment=incident.environment,
        expected_outcome=resolution.expected_outcome,
    )

    result = await DeterministicPostExecutionVerificationAgent(healthy_tools()).verify(
        incident, execution, resolution, criteria
    )

    assert result.status == VerificationStatus.INCONCLUSIVE
    assert result.assessments == []


def test_unsupported_criteria_field_is_rejected():
    incident, _, _, _ = make_inputs()

    with pytest.raises(ValidationError):
        RecoveryCriteria.model_validate(
            {
                "service": incident.service,
                "environment": incident.environment,
                "arbitrary_script_check": "curl localhost",
            }
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("mismatch", ["incident", "resolution", "service", "environment"])
async def test_relationship_and_criteria_mismatches_fail_closed(mismatch):
    incident, resolution, execution, criteria = make_inputs()
    if mismatch == "incident":
        execution = execution.model_copy(update={"incident_id": uuid4()})
    elif mismatch == "resolution":
        execution = execution.model_copy(update={"resolution_id": uuid4()})
    elif mismatch == "service":
        criteria = criteria.model_copy(update={"service": "other-service"})
    else:
        criteria = criteria.model_copy(update={"environment": "production"})

    with pytest.raises(VerificationRelationshipError):
        await DeterministicPostExecutionVerificationAgent(healthy_tools()).verify(
            incident, execution, resolution, criteria
        )


@pytest.mark.asyncio
async def test_credentials_are_redacted_from_evidence_and_references():
    incident, resolution, execution, criteria = make_inputs()
    tools = healthy_tools()
    tools.results["get_service_health"] = observation(
        "get_service_health",
        {
            "status": "healthy",
            "api_token": "do-not-store",
            "nested": {"password": "do-not-store"},
        },
    ).model_copy(update={"raw_reference": "https://example/?token=do-not-store"})

    result = await DeterministicPostExecutionVerificationAgent(tools).verify(
        incident, execution, resolution, criteria
    )
    serialized = result.model_dump_json()

    assert "do-not-store" not in serialized
    assert "[REDACTED]" in serialized
    assert "[REDACTED_REFERENCE]" in serialized


def test_verifier_has_no_llm_execution_rollback_or_mutation_dependency():
    verifier = DeterministicPostExecutionVerificationAgent(healthy_tools())
    names = " ".join(vars(verifier)).lower()

    assert "llm" not in names
    assert "execution" not in names
    assert "rollback" not in names
    assert "write" not in names
