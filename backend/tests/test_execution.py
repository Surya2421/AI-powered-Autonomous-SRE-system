from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from models import (
    ActionCharacteristics,
    ApprovalDecisionAction,
    BlastRadius,
    ExecutionRequest,
    ExecutionStatus,
    PolicyGateOutcome,
    ResolutionActionType,
    RiskLevel,
    TypedAction,
    TypedActionType,
)
from policies import ResolutionPolicyGate
from services import (
    ExecutionConflictError,
    ExecutionForbiddenError,
    ExecutionValidationError,
    GuardedExecutionService,
    InMemoryExecutionRepository,
    ProposalApprovalWorkflow,
    PrototypeDryRunActionExecutor,
)
from tests.test_policy_gate import make_incident, make_resolution


def make_bundle(
    *,
    risk_level: RiskLevel = RiskLevel.LOW,
    action_type: ResolutionActionType = ResolutionActionType.SERVICE_RESTART,
):
    incident = make_incident()
    resolution = make_resolution(
        incident,
        risk_level=risk_level,
        action_type=action_type,
    )
    resolution.proposed_action = "Restart the checkout service through the typed adapter."
    resolution.expected_outcome = "The service would return to a healthy state."
    policy = ResolutionPolicyGate().evaluate(incident, resolution)
    approval = None
    workflow = ProposalApprovalWorkflow()
    if policy.outcome == PolicyGateOutcome.REQUIRES_APPROVAL:
        approval = workflow.decide(
            workflow.request(policy, resolution),
            ApprovalDecisionAction.APPROVE,
            "prototype-reviewer",
            "Approved the exact typed dry-run proposal.",
        )
    action = TypedAction(
        action_type=(
            TypedActionType.NO_OP
            if action_type == ResolutionActionType.NO_OP
            else TypedActionType.RESTART_SERVICE
        ),
        service=incident.service,
        environment=incident.environment,
        target=incident.service,
        reason=resolution.proposed_action,
        expected_outcome=resolution.expected_outcome,
    )
    request = ExecutionRequest(
        incident_id=incident.id,
        resolution_id=resolution.id,
        policy_decision_id=policy.id,
        approval_id=approval.approval_id if approval else None,
        action=action,
        idempotency_key="execution-test-key-001",
    )
    return incident, resolution, policy, approval, request, workflow


def make_service(*, executor=None):
    repository = InMemoryExecutionRepository()
    selected = executor or PrototypeDryRunActionExecutor()
    return (
        GuardedExecutionService(
            selected,
            repository,
            ProposalApprovalWorkflow(),
        ),
        repository,
        selected,
    )


@pytest.mark.asyncio
async def test_auto_allowed_executes_without_approval_in_dry_run():
    incident, resolution, policy, _, request, _ = make_bundle()
    service, _, executor = make_service()

    result, replayed = await service.run(
        request, incident, resolution, policy, None
    )

    assert replayed is False
    assert result.execution_status == ExecutionStatus.SUCCEEDED
    assert result.approval_status.value == "not_required"
    assert result.simulation is True
    assert "no external action occurred" in result.safe_result_summary
    assert executor.execute_calls == 1


@pytest.mark.asyncio
async def test_requires_approval_with_approved_record_executes():
    incident, resolution, policy, approval, request, _ = make_bundle(
        risk_level=RiskLevel.HIGH
    )
    service, _, executor = make_service()

    result, _ = await service.run(
        request, incident, resolution, policy, approval
    )

    assert result.execution_status == ExecutionStatus.SUCCEEDED
    assert result.approval_id == approval.approval_id
    assert result.approval_status.value == "approved"
    assert executor.execute_calls == 1


@pytest.mark.asyncio
async def test_forbidden_policy_never_calls_executor():
    incident, resolution, _, _, request, _ = make_bundle()
    resolution.action_characteristics = resolution.action_characteristics.model_copy(
        update={"destructive": True}
    )
    policy = ResolutionPolicyGate().evaluate(incident, resolution)
    request = request.model_copy(update={"policy_decision_id": policy.id})
    service, _, executor = make_service()

    with pytest.raises(ExecutionForbiddenError, match="Forbidden"):
        await service.run(request, incident, resolution, policy, None)

    assert executor.execute_calls == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("approval_state", ["missing", "rejected", "expired"])
async def test_requires_approval_rejects_invalid_approval_states(approval_state):
    incident, resolution, policy, approval, request, workflow = make_bundle(
        risk_level=RiskLevel.HIGH
    )
    if approval_state == "missing":
        supplied = None
        request = request.model_copy(update={"approval_id": None})
    elif approval_state == "rejected":
        pending = workflow.request(policy, resolution)
        supplied = workflow.decide(
            pending,
            ApprovalDecisionAction.REJECT,
            "prototype-reviewer",
            "Rejected.",
        )
        request = request.model_copy(update={"approval_id": supplied.approval_id})
    else:
        supplied = approval.model_copy(
            update={"expires_at": datetime.now(UTC) - timedelta(seconds=1)}
        )
        request = request.model_copy(update={"approval_id": supplied.approval_id})
    service, _, executor = make_service()

    with pytest.raises(ExecutionForbiddenError):
        await service.run(request, incident, resolution, policy, supplied)

    assert executor.execute_calls == 0


@pytest.mark.asyncio
async def test_incident_relationship_mismatch_rejected():
    incident, resolution, policy, _, request, _ = make_bundle()
    other = make_incident()
    service, _, _ = make_service()

    with pytest.raises(ExecutionValidationError, match="Incident ID mismatch"):
        await service.run(request, other, resolution, policy, None)


@pytest.mark.asyncio
async def test_resolution_id_mismatch_rejected():
    incident, resolution, policy, _, request, _ = make_bundle()
    request = request.model_copy(update={"resolution_id": uuid4()})
    service, _, _ = make_service()

    with pytest.raises(ExecutionConflictError, match="Resolution"):
        await service.run(request, incident, resolution, policy, None)


@pytest.mark.asyncio
async def test_stale_policy_id_rejected():
    incident, resolution, policy, _, request, _ = make_bundle()
    request = request.model_copy(update={"policy_decision_id": uuid4()})
    service, _, _ = make_service()

    with pytest.raises(ExecutionConflictError, match="Policy decision"):
        await service.run(request, incident, resolution, policy, None)


@pytest.mark.asyncio
async def test_approval_id_mismatch_rejected():
    incident, resolution, policy, approval, request, _ = make_bundle(
        risk_level=RiskLevel.HIGH
    )
    request = request.model_copy(update={"approval_id": uuid4()})
    service, _, _ = make_service()

    with pytest.raises(ExecutionForbiddenError, match="Approval ID"):
        await service.run(request, incident, resolution, policy, approval)


@pytest.mark.asyncio
async def test_changed_resolution_after_policy_rejected():
    incident, resolution, policy, _, request, _ = make_bundle()
    changed = resolution.model_copy(
        update={"proposed_action": "A changed proposal after policy evaluation."}
    )
    service, _, _ = make_service()

    with pytest.raises(ExecutionConflictError, match="no longer matches"):
        await service.run(request, incident, changed, policy, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("service", "other-service", "service"),
        ("environment", "production", "environment"),
        ("target", "other-target", "target"),
    ],
)
async def test_action_target_fields_must_match_policy_proposal(field, value, message):
    incident, resolution, policy, _, request, _ = make_bundle()
    request = request.model_copy(
        update={"action": request.action.model_copy(update={field: value})}
    )
    service, _, _ = make_service()

    with pytest.raises(ExecutionValidationError, match=message):
        await service.run(request, incident, resolution, policy, None)


@pytest.mark.asyncio
async def test_non_allowlisted_resolution_action_rejected():
    incident, resolution, policy, _, request, _ = make_bundle(
        action_type=ResolutionActionType.CONFIGURATION_CHANGE
    )
    service, _, executor = make_service()

    with pytest.raises(ExecutionForbiddenError, match="not allowlisted"):
        await service.run(request, incident, resolution, policy, None)

    assert executor.execute_calls == 0


@pytest.mark.asyncio
async def test_malformed_characteristics_fail_closed():
    incident, resolution, policy, _, request, _ = make_bundle()
    malformed = ActionCharacteristics(
        action_type=ResolutionActionType.UNKNOWN,
        target_service=None,
        environment=None,
        destructive=None,
        reversible=None,
        blast_radius=BlastRadius.UNKNOWN,
    )
    resolution = resolution.model_copy(update={"action_characteristics": malformed})
    policy = policy.model_copy(update={"action_characteristics": malformed})
    service, _, _ = make_service()

    with pytest.raises(ExecutionForbiddenError, match="not allowlisted"):
        await service.run(request, incident, resolution, policy, None)


@pytest.mark.asyncio
async def test_same_idempotency_key_replays_without_second_call():
    incident, resolution, policy, _, request, _ = make_bundle()
    service, _, executor = make_service()

    first, replayed_first = await service.run(
        request, incident, resolution, policy, None
    )
    replay, replayed_second = await service.run(
        request, incident, resolution, policy, None
    )

    assert replayed_first is False
    assert replayed_second is True
    assert replay.execution_status == ExecutionStatus.IDEMPOTENT_REPLAY
    assert replay.execution_id == first.execution_id
    assert executor.execute_calls == 1


@pytest.mark.asyncio
async def test_same_idempotency_key_with_different_request_conflicts():
    incident, resolution, policy, _, request, _ = make_bundle()
    service, _, executor = make_service()
    await service.run(request, incident, resolution, policy, None)
    conflicting = request.model_copy(
        update={"action": request.action.model_copy(update={"target": "different"})}
    )

    with pytest.raises(ExecutionValidationError):
        await service.run(conflicting, incident, resolution, policy, None)

    assert executor.execute_calls == 1


@pytest.mark.asyncio
async def test_different_idempotency_keys_create_separate_attempts():
    incident, resolution, policy, _, request, _ = make_bundle()
    service, repository, executor = make_service()
    first, _ = await service.run(request, incident, resolution, policy, None)
    second_request = request.model_copy(update={"idempotency_key": "execution-key-002"})
    second, _ = await service.run(
        second_request, incident, resolution, policy, None
    )

    assert first.execution_id != second.execution_id
    assert executor.execute_calls == 2
    assert len(repository._items) == 2


@pytest.mark.asyncio
async def test_executor_reported_failure_is_failed_not_success():
    incident, resolution, policy, _, request, _ = make_bundle()
    executor = PrototypeDryRunActionExecutor(
        fail_actions=frozenset({TypedActionType.RESTART_SERVICE})
    )
    service, _, _ = make_service(executor=executor)

    result, _ = await service.run(request, incident, resolution, policy, None)

    assert result.execution_status == ExecutionStatus.FAILED
    assert result.error_code == "dry_run_failure"
    assert "external action occurred" in result.safe_result_summary


@pytest.mark.asyncio
async def test_executor_exception_converts_to_safe_failed_result():
    class ExplodingExecutor(PrototypeDryRunActionExecutor):
        async def execute(self, action, context):
            self.execute_calls += 1
            raise RuntimeError("secret-token-should-not-leak")

    incident, resolution, policy, _, request, _ = make_bundle()
    service, _, _ = make_service(executor=ExplodingExecutor())

    result, _ = await service.run(request, incident, resolution, policy, None)

    assert result.execution_status == ExecutionStatus.FAILED
    assert result.error_summary == "RuntimeError"
    assert "secret-token" not in result.model_dump_json()


def test_raw_shell_and_subprocess_fields_are_rejected_by_contract():
    _, _, _, _, request, _ = make_bundle()
    payload = request.model_dump(mode="json")
    payload["command"] = "rm -rf /"
    payload["subprocess_args"] = ["powershell", "Restart-Service"]

    with pytest.raises(ValidationError):
        ExecutionRequest.model_validate(payload)


def test_unknown_action_type_and_missing_target_are_rejected():
    _, _, _, _, request, _ = make_bundle()
    payload = request.model_dump(mode="json")
    payload["action"]["action_type"] = "arbitrary_shell"
    payload["action"]["target"] = ""

    with pytest.raises(ValidationError):
        ExecutionRequest.model_validate(payload)


def test_execution_contract_has_no_secret_or_credential_fields():
    fields = set(ExecutionRequest.model_fields) | set(TypedAction.model_fields)

    assert not fields & {
        "secret",
        "token",
        "credential",
        "password",
        "authorization",
        "command",
        "shell",
        "subprocess_args",
    }
