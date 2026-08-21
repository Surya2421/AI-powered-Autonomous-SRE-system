from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Protocol

from models import (
    ActionExecutionRecord,
    ApprovalStatus,
    ExecutionContext,
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    Incident,
    PolicyGateDecision,
    PolicyGateOutcome,
    ProposalApproval,
    Resolution,
    ResolutionActionType,
    TypedAction,
    TypedActionType,
)
from services.approval import ProposalApprovalWorkflow
from services.repositories import InMemoryExecutionRepository


class ExecutionGuardError(ValueError):
    """Base error for a rejected pre-execution safety gate."""


class ExecutionForbiddenError(ExecutionGuardError):
    pass


class ExecutionConflictError(ExecutionGuardError):
    pass


class ExecutionValidationError(ExecutionGuardError):
    pass


class ExecutionBackendUnavailableError(RuntimeError):
    pass


class ActionExecutor(Protocol):
    executor_type: str
    simulation: bool
    available: bool

    async def execute(
        self, action: TypedAction, context: ExecutionContext
    ) -> ExecutionResult: ...


class PrototypeDryRunActionExecutor:
    """Simulates allowlisted actions; cannot touch processes or infrastructure."""

    executor_type = "prototype-dry-run"
    simulation = True
    available = True
    _ALLOWLIST = frozenset({TypedActionType.NO_OP, TypedActionType.RESTART_SERVICE})

    def __init__(self, *, fail_actions: frozenset[TypedActionType] | None = None) -> None:
        self._fail_actions = fail_actions or frozenset()
        self.execute_calls = 0

    async def execute(
        self, action: TypedAction, context: ExecutionContext
    ) -> ExecutionResult:
        self.execute_calls += 1
        started_at = datetime.now(UTC)
        if action.action_type not in self._ALLOWLIST:
            raise ExecutionForbiddenError("Action type is not allowlisted by the executor.")
        if action.action_type in self._fail_actions:
            return self._result(
                action,
                context,
                started_at,
                ExecutionStatus.FAILED,
                "Dry-run simulation reported a deterministic test failure; no external "
                "action occurred.",
                error_code="dry_run_failure",
                error_summary="Configured deterministic dry-run failure.",
            )
        if action.action_type == TypedActionType.NO_OP:
            summary = "Simulation completed NO_OP; no external action was attempted."
        else:
            summary = (
                f"Simulation: would request a restart of {action.service} target "
                f"{action.target} in {action.environment}; no external action occurred."
            )
        return self._result(
            action,
            context,
            started_at,
            ExecutionStatus.SUCCEEDED,
            summary,
        )

    @staticmethod
    def _result(
        action: TypedAction,
        context: ExecutionContext,
        started_at: datetime,
        status: ExecutionStatus,
        summary: str,
        *,
        error_code: str | None = None,
        error_summary: str | None = None,
    ) -> ExecutionResult:
        return ExecutionResult(
            execution_id=context.execution_id,
            incident_id=context.incident_id,
            resolution_id=context.resolution_id,
            policy_decision_id=context.policy_decision_id,
            approval_id=context.approval_id,
            action_type=action.action_type,
            target_service=action.service,
            target=action.target,
            environment=action.environment,
            policy_outcome=context.policy_outcome,
            approval_status=context.approval_status,
            execution_status=status,
            started_at=started_at,
            completed_at=datetime.now(UTC),
            executor_type=context.executor_type,
            simulation=context.simulation,
            idempotency_key=context.idempotency_key,
            safe_result_summary=summary,
            error_code=error_code,
            error_summary=error_summary,
        )


class UnavailableProductionActionExecutor:
    """Explicit non-adapter: real infrastructure execution is not configured."""

    executor_type = "production-unavailable"
    simulation = False
    available = False

    async def execute(
        self, action: TypedAction, context: ExecutionContext
    ) -> ExecutionResult:
        raise ExecutionBackendUnavailableError(
            "No production infrastructure executor is configured."
        )


class GuardedExecutionService:
    """Validates current authority, claims idempotency, then calls one typed executor."""

    _ACTION_MAP = {
        ResolutionActionType.NO_OP: TypedActionType.NO_OP,
        ResolutionActionType.SERVICE_RESTART: TypedActionType.RESTART_SERVICE,
    }

    def __init__(
        self,
        executor: ActionExecutor,
        repository: InMemoryExecutionRepository,
        approval_workflow: ProposalApprovalWorkflow,
    ) -> None:
        self._executor = executor
        self._repository = repository
        self._approval_workflow = approval_workflow

    async def run(
        self,
        request: ExecutionRequest,
        incident: Incident,
        resolution: Resolution,
        policy: PolicyGateDecision,
        approval: ProposalApproval | None,
        on_started: Callable[[ExecutionResult], Awaitable[None]] | None = None,
    ) -> tuple[ExecutionResult, bool]:
        if not self._executor.available:
            raise ExecutionBackendUnavailableError(
                "The configured execution backend is unavailable."
            )
        self._validate_relationships(request, incident, resolution, policy)
        approval_status = self._validate_authorization(
            request, resolution, policy, approval
        )
        self._validate_action(request.action, incident, resolution)

        existing = await self._repository.get_by_idempotency_key(
            request.idempotency_key
        )
        if existing is not None:
            return self._replay(request, existing), True

        context = ExecutionContext(
            incident_id=incident.id,
            resolution_id=resolution.id,
            policy_decision_id=policy.id,
            approval_id=approval.approval_id if approval else None,
            policy_outcome=policy.outcome,
            approval_status=approval_status,
            executor_type=self._executor.executor_type,
            simulation=self._executor.simulation,
            idempotency_key=request.idempotency_key,
        )
        started_at = datetime.now(UTC)
        running = ExecutionResult(
            execution_id=context.execution_id,
            incident_id=incident.id,
            resolution_id=resolution.id,
            policy_decision_id=policy.id,
            approval_id=context.approval_id,
            action_type=request.action.action_type,
            target_service=request.action.service,
            target=request.action.target,
            environment=request.action.environment,
            policy_outcome=policy.outcome,
            approval_status=approval_status,
            execution_status=ExecutionStatus.RUNNING,
            started_at=started_at,
            completed_at=started_at,
            executor_type=context.executor_type,
            simulation=context.simulation,
            idempotency_key=request.idempotency_key,
            safe_result_summary=(
                "Typed action accepted by all safety gates; dry-run executor starting."
            ),
        )
        claimed, existing = await self._repository.claim(
            ActionExecutionRecord(request=request, context=context, result=running)
        )
        if not claimed:
            if existing is None:
                raise ExecutionConflictError("Idempotency claim failed closed.")
            return self._replay(request, existing), True

        if on_started is not None:
            await on_started(running)

        try:
            result = await self._executor.execute(request.action, context)
        except Exception as exc:
            result = running.model_copy(
                update={
                    "execution_status": ExecutionStatus.FAILED,
                    "completed_at": datetime.now(UTC),
                    "safe_result_summary": (
                        "Executor failed safely; no successful external action is "
                        "reported."
                    ),
                    "error_code": "executor_exception",
                    "error_summary": type(exc).__name__,
                }
            )
        record = ActionExecutionRecord(
            request=request,
            context=context,
            result=result,
        )
        await self._repository.save(record)
        return result, False

    def _validate_relationships(
        self,
        request: ExecutionRequest,
        incident: Incident,
        resolution: Resolution,
        policy: PolicyGateDecision,
    ) -> None:
        if request.incident_id != incident.id:
            raise ExecutionValidationError("Execution request Incident ID mismatch.")
        if request.resolution_id != resolution.id:
            raise ExecutionConflictError("Execution request Resolution is stale or mismatched.")
        if resolution.incident_id != incident.id:
            raise ExecutionValidationError("Resolution does not belong to the Incident.")
        if request.policy_decision_id != policy.id:
            raise ExecutionConflictError("Policy decision is stale or mismatched.")
        if policy.incident_id != incident.id:
            raise ExecutionValidationError("Policy decision does not belong to the Incident.")
        if (
            policy.proposed_action != resolution.proposed_action
            or policy.risk_level != resolution.risk_level
            or policy.action_characteristics != resolution.action_characteristics
        ):
            raise ExecutionConflictError(
                "Current Policy decision no longer matches the Resolution proposal."
            )
        if policy.outcome == PolicyGateOutcome.FORBIDDEN or policy.forbidden:
            raise ExecutionForbiddenError("Forbidden Policy decisions cannot execute.")

    def _validate_authorization(
        self,
        request: ExecutionRequest,
        resolution: Resolution,
        policy: PolicyGateDecision,
        approval: ProposalApproval | None,
    ) -> ApprovalStatus | None:
        if policy.outcome == PolicyGateOutcome.AUTO_ALLOWED:
            if request.approval_id is not None:
                raise ExecutionConflictError(
                    "AUTO_ALLOWED execution must not depend on an approval record."
                )
            return ApprovalStatus.NOT_REQUIRED
        if policy.outcome != PolicyGateOutcome.REQUIRES_APPROVAL:
            raise ExecutionForbiddenError("Unknown Policy outcome fails closed.")
        if approval is None:
            raise ExecutionForbiddenError("A valid Approved approval is required.")
        if request.approval_id != approval.approval_id:
            raise ExecutionForbiddenError("Approval ID does not match the request.")
        if approval.approval_status != ApprovalStatus.APPROVED:
            raise ExecutionForbiddenError(
                f"Approval is {approval.approval_status.value}; execution is forbidden."
            )
        if not self._approval_workflow.authorizes(approval, policy, resolution):
            raise ExecutionForbiddenError(
                "Approval is expired, stale, invalidated, or does not match the proposal."
            )
        return approval.approval_status

    def _validate_action(
        self, action: TypedAction, incident: Incident, resolution: Resolution
    ) -> None:
        expected_type = self._ACTION_MAP.get(
            resolution.action_characteristics.action_type
        )
        if expected_type is None or action.action_type != expected_type:
            raise ExecutionForbiddenError(
                "Resolution action type is not allowlisted or does not match the request."
            )
        if action.service != incident.service:
            raise ExecutionValidationError("Action service does not match the Incident.")
        if action.environment.strip().lower() != incident.environment.strip().lower():
            raise ExecutionValidationError(
                "Action environment does not match the Incident."
            )
        if action.target != resolution.action_characteristics.target_service:
            raise ExecutionValidationError(
                "Action target does not match the policy-evaluated proposal."
            )
        if action.reason != resolution.proposed_action:
            raise ExecutionConflictError(
                "Typed action reason must exactly match the Resolution proposal."
            )
        if action.expected_outcome != resolution.expected_outcome:
            raise ExecutionConflictError(
                "Typed action expected outcome must match the Resolution."
            )

    @staticmethod
    def _replay(
        request: ExecutionRequest, existing: ActionExecutionRecord
    ) -> ExecutionResult:
        if request != existing.request:
            raise ExecutionConflictError(
                "Idempotency key is already bound to a different execution request."
            )
        original = existing.result
        return original.model_copy(
            update={
                "execution_status": ExecutionStatus.IDEMPOTENT_REPLAY,
                "completed_at": datetime.now(UTC),
                "safe_result_summary": (
                    f"Idempotent replay: original execution {original.execution_id} "
                    f"finished with status {original.execution_status.value}; action was "
                    "not executed again."
                ),
            }
        )
