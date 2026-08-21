from dataclasses import dataclass
from pathlib import Path

from agents import (
    DeterministicPostExecutionVerificationAgent,
    EvidenceGroundedDiagnosisAgent,
    EvidenceGroundedInvestigationAgent,
    EvidenceGroundedResolutionAgent,
    RepositoryCodeIntelligenceAgent,
)
from company_brain import (
    InMemoryLexicalCodeIndex,
    LocalCodebaseIngestor,
    RepositoryIngestionPipeline,
)
from orchestration import DiagnosticGraph, InvestigationGraph
from policies import ResolutionPolicyGate
from services import (
    DeterministicRecoveryPlanner,
    GuardedExecutionService,
    IncidentEventBus,
    InMemoryCodeContextRepository,
    InMemoryDiagnosisRepository,
    InMemoryExecutionRepository,
    InMemoryIncidentRepository,
    InMemoryInvestigationRepository,
    InMemoryPolicyGateRepository,
    InMemoryProposalApprovalRepository,
    InMemoryRecoveryPlanRepository,
    InMemoryResolutionRepository,
    InMemoryVerificationRepository,
    OpenRouterProvider,
    ProposalApprovalWorkflow,
    PrototypeDryRunActionExecutor,
    get_settings,
)
from tools import ServiceReadTools, UnavailableServiceReadTools


@dataclass(frozen=True, slots=True)
class InvestigationRuntime:
    graph: InvestigationGraph
    available: bool
    unavailable_reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CompanyBrainRuntime:
    index: InMemoryLexicalCodeIndex
    pipeline: RepositoryIngestionPipeline
    agent: RepositoryCodeIntelligenceAgent
    allowed_roots: tuple[Path, ...]
    max_file_bytes: int


@dataclass(frozen=True, slots=True)
class DiagnosisRuntime:
    agent: EvidenceGroundedDiagnosisAgent
    available: bool
    unavailable_reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ResolutionRuntime:
    agent: EvidenceGroundedResolutionAgent
    available: bool
    unavailable_reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PolicyGateRuntime:
    gate: ResolutionPolicyGate


@dataclass(frozen=True, slots=True)
class ApprovalRuntime:
    workflow: ProposalApprovalWorkflow


@dataclass(frozen=True, slots=True)
class ExecutionRuntime:
    service: GuardedExecutionService
    available: bool
    executor_type: str
    simulation: bool


@dataclass(frozen=True, slots=True)
class VerificationRuntime:
    agent: DeterministicPostExecutionVerificationAgent
    available: bool
    unavailable_reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RecoveryRuntime:
    planner: DeterministicRecoveryPlanner


settings = get_settings()
incident_repository = InMemoryIncidentRepository()
investigation_repository = InMemoryInvestigationRepository()
code_context_repository = InMemoryCodeContextRepository()
diagnosis_repository = InMemoryDiagnosisRepository()
resolution_repository = InMemoryResolutionRepository()
policy_gate_repository = InMemoryPolicyGateRepository()
approval_repository = InMemoryProposalApprovalRepository()
execution_repository = InMemoryExecutionRepository()
verification_repository = InMemoryVerificationRepository()
recovery_plan_repository = InMemoryRecoveryPlanRepository()
event_bus = IncidentEventBus()
read_tools: ServiceReadTools = UnavailableServiceReadTools()
llm_provider = OpenRouterProvider(
    api_key=settings.openrouter_api_key,
    base_url=settings.openrouter_base_url,
    model=settings.openrouter_model,
    timeout_seconds=settings.openrouter_timeout_seconds,
    max_retries=settings.openrouter_max_retries,
)
investigation_agent = EvidenceGroundedInvestigationAgent(read_tools, llm_provider)
investigation_graph = InvestigationGraph(investigation_agent)
code_index = InMemoryLexicalCodeIndex()
code_ingestion_pipeline = RepositoryIngestionPipeline(
    LocalCodebaseIngestor(), code_index
)
code_intelligence_agent = RepositoryCodeIntelligenceAgent(code_index)
diagnosis_agent = EvidenceGroundedDiagnosisAgent(llm_provider)
resolution_agent = EvidenceGroundedResolutionAgent(llm_provider)
policy_gate = ResolutionPolicyGate()
approval_workflow = ProposalApprovalWorkflow(settings.approval_ttl_minutes)
execution_executor = PrototypeDryRunActionExecutor()
execution_service = GuardedExecutionService(
    execution_executor,
    execution_repository,
    approval_workflow,
)
verification_agent = DeterministicPostExecutionVerificationAgent(read_tools)
recovery_planner = DeterministicRecoveryPlanner()
diagnostic_graph = DiagnosticGraph(
    investigation_agent,
    code_intelligence_agent,
    diagnosis_agent,
    resolution_agent,
    policy_gate,
)
company_brain_runtime = CompanyBrainRuntime(
    index=code_index,
    pipeline=code_ingestion_pipeline,
    agent=code_intelligence_agent,
    allowed_roots=tuple(
        Path(root).expanduser().resolve()
        for root in settings.code_repository_allowed_roots
    ),
    max_file_bytes=settings.code_repository_max_file_bytes,
)


def _unavailable_reasons() -> tuple[str, ...]:
    reasons: list[str] = []
    if isinstance(read_tools, UnavailableServiceReadTools):
        reasons.append("No real service observability read-tool adapter is configured.")
    if not llm_provider.configured:
        reasons.append("OpenRouter API key and model must be configured.")
    return tuple(reasons)


def get_incident_repository() -> InMemoryIncidentRepository:
    return incident_repository


def get_investigation_repository() -> InMemoryInvestigationRepository:
    return investigation_repository


def get_code_context_repository() -> InMemoryCodeContextRepository:
    return code_context_repository


def get_diagnosis_repository() -> InMemoryDiagnosisRepository:
    return diagnosis_repository


def get_resolution_repository() -> InMemoryResolutionRepository:
    return resolution_repository


def get_policy_gate_repository() -> InMemoryPolicyGateRepository:
    return policy_gate_repository


def get_approval_repository() -> InMemoryProposalApprovalRepository:
    return approval_repository


def get_execution_repository() -> InMemoryExecutionRepository:
    return execution_repository


def get_verification_repository() -> InMemoryVerificationRepository:
    return verification_repository


def get_recovery_plan_repository() -> InMemoryRecoveryPlanRepository:
    return recovery_plan_repository


def get_event_bus() -> IncidentEventBus:
    return event_bus


def get_policy_gate_runtime() -> PolicyGateRuntime:
    return PolicyGateRuntime(gate=policy_gate)


def get_approval_runtime() -> ApprovalRuntime:
    return ApprovalRuntime(workflow=approval_workflow)


def get_execution_runtime() -> ExecutionRuntime:
    return ExecutionRuntime(
        service=execution_service,
        available=execution_executor.available,
        executor_type=execution_executor.executor_type,
        simulation=execution_executor.simulation,
    )


def get_verification_runtime() -> VerificationRuntime:
    reasons = (
        ("No real service observability read-tool adapter is configured.",)
        if isinstance(read_tools, UnavailableServiceReadTools)
        else ()
    )
    return VerificationRuntime(
        agent=verification_agent,
        available=not reasons,
        unavailable_reasons=reasons,
    )


def get_recovery_runtime() -> RecoveryRuntime:
    return RecoveryRuntime(planner=recovery_planner)


def get_investigation_runtime() -> InvestigationRuntime:
    reasons = _unavailable_reasons()
    return InvestigationRuntime(
        graph=investigation_graph,
        available=not reasons,
        unavailable_reasons=reasons,
    )


def get_company_brain_runtime() -> CompanyBrainRuntime:
    return company_brain_runtime


def get_diagnosis_runtime() -> DiagnosisRuntime:
    reasons = () if llm_provider.configured else (
        "OpenRouter API key and model must be configured.",
    )
    return DiagnosisRuntime(
        agent=diagnosis_agent,
        available=not reasons,
        unavailable_reasons=reasons,
    )


def get_resolution_runtime() -> ResolutionRuntime:
    reasons = () if llm_provider.configured else (
        "OpenRouter API key and model must be configured.",
    )
    return ResolutionRuntime(
        agent=resolution_agent,
        available=not reasons,
        unavailable_reasons=reasons,
    )
