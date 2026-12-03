"""Prepare root or same-Task rework PRIMARY through Policy, grant and durable budget."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import worker_context_resources
from ai_res.application.plan_acceptance_policy import PlanAcceptanceBinding, PlanAcceptancePolicy
from ai_res.application.plan_primary_preparation import begin_plan_primary_preparation, begin_plan_rework_preparation, prepare_plan_primary_candidate
from ai_res.application.plan_verification_plan import PlanVerificationConfig, VerificationPlanMechanism
from ai_res.application.plan_worker_grant_policy import PlanWorkerGrantPolicy
from ai_res.application.worker_budget import PostgresWorkerBudgetLedger, WorkerBudgetScope
from ai_res.application.worker_dispatch import WorkerGrantScope, authorize_worker_grant, record_worker_grant, worker_grant_policy_request
from ai_res.db.session import UnitOfWork
from ai_res.llm.budget import Budget
from ai_res.llm.observed_identity import ManagedVersions
from ai_res.modules.context.repository import ContextPackageSnapshot, ContextRepository
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import Effect
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.worker_runtime_contract import WORKER_CHECKPOINT_ACTIONS, WorkerPlatformAction

if TYPE_CHECKING:
    from ai_res.application.plan_primary_gate import EvaluatedPrimaryAuthority
    from ai_res.application.worker_coordination_authority import HandoffGateReservation

_PREPARED = metrics.get_meter(__name__).create_counter("ai_res.plan.primary_authority.prepared")
_DEFAULT_ACTIONS = (
    WorkerPlatformAction.READ_INPUT.value,
    WorkerPlatformAction.STORE_NOTICE.value,
    WorkerPlatformAction.STORE_RESULT.value,
    *(action.value for action in WORKER_CHECKPOINT_ACTIONS),
)


@dataclass(frozen=True, slots=True)
class PlanPrimaryProducerConfig:
    policy_version: str
    model_profile_id: UUID | None
    classification: str
    egress_policy: str
    budget_profile_version: str
    grant_lifetime: timedelta
    budget: Budget
    actions: tuple[str, ...] = _DEFAULT_ACTIONS
    tools: tuple[str, ...] = ()
    lease_lifetime: timedelta | None = None
    acceptance_policy: PlanAcceptancePolicy | None = None
    verification_plan: PlanVerificationConfig | None = None

    def with_model_profile(self, profile_id: UUID) -> "PlanPrimaryProducerConfig":
        return replace(self, model_profile_id=profile_id)


@dataclass(frozen=True, slots=True)
class PreparedPrimaryAuthority:
    worker_run_id: UUID
    grant_id: UUID
    organization_id: UUID
    project_id: UUID
    operation_id: UUID
    expires_at: datetime


class PlanPrimaryProducer:
    """Compose the existing candidate, preparation, grant and budget commands.

    Preparation and evaluation are separate: the optional Gate observes
    only committed grant and budget authority.
    """

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], policy: PlanWorkerGrantPolicy, config: PlanPrimaryProducerConfig,
        *, verification_mechanism: VerificationPlanMechanism | None = None, runtime_managed_versions: ManagedVersions | None = None,
    ) -> None:
        if config.grant_lifetime <= timedelta(0):
            raise ValueError("The PRIMARY grant lifetime must be positive.")
        self._factory, self._policy, self._config = factory, policy, config
        self._verification_mechanism = verification_mechanism
        self._runtime_managed_versions = runtime_managed_versions

    async def prepare(
        self, *, organization_id: UUID, project_id: UUID, operation_id: UUID, assignment_id: UUID, decision_id: UUID | str,
        rework_run_id: UUID | None = None, rework_binding: PlanAcceptanceBinding | None = None,
    ) -> PreparedPrimaryAuthority:
        config = self._config
        if config.model_profile_id is None:
            raise ValueError("An exact approved Model profile is required for PRIMARY preparation.")
        if (rework_run_id is None) != (rework_binding is None):
            raise ValueError("A rework Run requires an exact Plan acceptance binding.")
        decision_id = UUID(str(decision_id))

        async def begin_bound(session: AsyncSession, run_id: UUID) -> None:
            if rework_run_id is None:
                await begin_plan_primary_preparation(
                    session, organization_id=organization_id, project_id=project_id, operation_id=operation_id,
                    assignment_id=assignment_id, decision_id=decision_id, policy_version=config.policy_version, worker_run_id=run_id,
                )
            else:
                assert rework_binding is not None
                await begin_plan_rework_preparation(
                    session, organization_id=organization_id, project_id=project_id, operation_id=operation_id,
                    assignment_id=assignment_id, decision_id=decision_id, policy_version=config.policy_version, worker_run_id=run_id,
                    binding=rework_binding,
                )

        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(organization_id, project_id)
            run_id = rework_run_id
            if run_id is None:
                run_id = await prepare_plan_primary_candidate(
                    uow.session, organization_id=organization_id, project_id=project_id, operation_id=operation_id,
                    assignment_id=assignment_id, decision_id=decision_id, policy_version=config.policy_version,
                )
            await begin_bound(uow.session, run_id)
            run = await WorkerRunRepository(uow.session).get(run_id)
            if run is None:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "The PRIMARY candidate is unavailable.")
            context = await ContextRepository(uow.session).load(organization_id, project_id, run.context_package_version_id)
            scope = self._scope(context)
        expires_at = utc_now() + config.grant_lifetime
        authorized = await authorize_worker_grant(self._policy, run, scope, expires_at=expires_at, timeout_seconds=5)

        async def revalidate(session: AsyncSession) -> None:
            await begin_bound(session, run_id)
            request = worker_grant_policy_request(run, scope, authorized.expires_at)
            revalidated = await self._policy.revalidate(session, request)
            if revalidated.effect is not Effect.ALLOW:
                raise ProblemError(ErrorCode.ACCESS_DENIED, "The PRIMARY grant was not revalidated.")

        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(organization_id, project_id)
            await revalidate(uow.session)
            grant = await record_worker_grant(uow.session, authorized, correlation_id=uuid4())
            budget_grant_id = await uow.session.scalar(text("""
                SELECT grant_id FROM execution.worker_run_budgets WHERE worker_run_id=:run
            """), {"run": run_id})
            if budget_grant_id is not None and budget_grant_id != grant.id:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "The PRIMARY budget is already bound to another grant.")
        budget_scope = WorkerBudgetScope(organization_id, project_id, operation_id, run_id, grant.id, config.budget_profile_version)
        await PostgresWorkerBudgetLedger(self._factory, budget_scope).establish(
            config.budget, waiting_plan_assignment_id=assignment_id,
            authority_revalidate=revalidate if rework_run_id is not None else None,
        )
        _PREPARED.add(1, {"outcome": "prepared"})
        return PreparedPrimaryAuthority(run_id, grant.id, organization_id, project_id, operation_id, grant.expires_at)

    @property
    def gate_enabled(self) -> bool:
        return self._config.lease_lifetime is not None

    async def evaluate(
        self, authority: PreparedPrimaryAuthority, *, assignment_id: UUID, previous_evaluation_id: UUID | None = None,
        handoff: "HandoffGateReservation | None" = None,
    ) -> "EvaluatedPrimaryAuthority":
        """Evaluate an already prepared Run; do not repeat grant or budget issuance."""
        from ai_res.application.plan_primary_gate import evaluate_prepared_primary
        return await evaluate_prepared_primary(
            self._factory, self._policy, self._config, authority, assignment_id=assignment_id, previous_evaluation_id=previous_evaluation_id,
            verification_mechanism=self._verification_mechanism, runtime_managed_versions=self._runtime_managed_versions,
            handoff=handoff,
        )

    def _scope(self, context: ContextPackageSnapshot) -> WorkerGrantScope:
        config = self._config
        assert config.model_profile_id is not None
        return WorkerGrantScope.model_validate({
            "resources": tuple(sorted(worker_context_resources(context))),
            "actions": tuple(sorted(config.actions)), "tools": tuple(sorted(config.tools)), "modelProfileId": str(config.model_profile_id),
            "classification": config.classification, "egressPolicy": config.egress_policy, "budgetProfileVersion": config.budget_profile_version,
        })
