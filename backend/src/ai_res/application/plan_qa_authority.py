"""Prepare separate QA grant/budget authority without claiming a passing Gate.

The parent Operation must already be RUNNING. Resuming a waiting Operation,
evaluating QA readiness, dispatch, model calls and accepting findings belong to
the orchestration composition. This preparation alone is not a running consumer.
"""

import math
from datetime import timedelta
from uuid import UUID, uuid4

from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import worker_context_resources
from ai_res.application.plan_primary_producer import PreparedPrimaryAuthority
from ai_res.application.plan_qa_producer import PlanQAProducer, PreparedPlanQA
from ai_res.application.plan_verification_plan import PlanVerificationConfig
from ai_res.application.plan_worker_grant_policy import PlanWorkerGrantPolicy
from ai_res.application.worker_budget import PostgresWorkerBudgetLedger, WorkerBudgetScope
from ai_res.application.worker_dispatch import WorkerGrant, WorkerGrantScope, authorize_worker_grant, record_worker_grant, worker_grant_policy_request
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.model_registry.admission import lock_profile_lifecycle
from ai_res.modules.worker_runs.repository import WorkerRunRepository, WorkerRunRow
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import Effect
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.worker_runtime_contract import WORKER_CHECKPOINT_ACTIONS, WorkerPlatformAction

_PREPARED = metrics.get_meter(__name__).create_counter("ai_res.plan.qa_authority.prepared")
_ACTIONS = frozenset({
    WorkerPlatformAction.READ_INPUT.value, WorkerPlatformAction.STORE_NOTICE.value, WorkerPlatformAction.STORE_RESULT.value,
    *(action.value for action in WORKER_CHECKPOINT_ACTIONS),
})


def _denied() -> ProblemError:
    return ProblemError(ErrorCode.ACCESS_DENIED, "The exact QA authority is unavailable.")


class PlanQAAuthorityPreparer:
    """Compose the actual Policy and saved QA producer with explicit local limits."""

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], policy: PlanWorkerGrantPolicy, producer: PlanQAProducer,
        config: PlanVerificationConfig, *, policy_version: str, grant_lifetime: timedelta, actions: tuple[str, ...],
        authorization_timeout_seconds: float,
    ) -> None:
        if (not isinstance(policy, PlanWorkerGrantPolicy) or not isinstance(producer, PlanQAProducer)
                or not producer.supports(config) or not isinstance(policy_version, str) or not policy_version
                or not isinstance(grant_lifetime, timedelta) or grant_lifetime <= timedelta(0)
                or not isinstance(actions, tuple) or len(set(actions)) != len(actions)
                or frozenset(actions) not in {_ACTIONS, _ACTIONS | {WorkerPlatformAction.CALL_MODEL.value}}
                or isinstance(authorization_timeout_seconds, bool) or not isinstance(authorization_timeout_seconds, (int, float))
                or not math.isfinite(authorization_timeout_seconds) or authorization_timeout_seconds <= 0):
            raise ValueError("QA authority requires actual Policy, exact producer configuration and explicit positive limits.")
        self._factory, self._policy, self._producer, self._config = factory, policy, producer, config
        self._policy_version, self._grant_lifetime = policy_version, grant_lifetime
        self._actions, self._timeout = tuple(sorted(actions)), authorization_timeout_seconds

    async def _prepare_locked(
        self, session: AsyncSession, *, organization_id: UUID, project_id: UUID, operation_id: UUID, assignment_id: UUID,
        source_worker_run_id: UUID, source_result_id: UUID,
    ) -> tuple[PreparedPlanQA, WorkerRunRow, WorkerGrantScope]:
        # Maintain model-before-domain order through source/task/QA locks. The
        # producer rechecks the complete immutable obligation and exact Result,
        # active parent assignment and newest signed Manager readiness tuple.
        await lock_profile_lifecycle(session, self._config.model_profile_id, shared=True)
        prepared = await self._producer.prepare(
            session, organization_id=organization_id, project_id=project_id, operation_id=operation_id,
            assignment_id=assignment_id, source_worker_run_id=source_worker_run_id, source_result_id=source_result_id,
        )
        state = await session.scalar(text("""
            SELECT status FROM operations.operations WHERE (id,organization_id,project_id)=(:operation,:org,:project)
        """), {"operation": operation_id, "org": organization_id, "project": project_id})
        if state != "RUNNING":
            raise _denied()
        run = await WorkerRunRepository(session).get(prepared.reviewer_run_id)
        if run is None or run.status not in {"PREPARING", "WAITING_FOR_GATE"} or run.started_with_readiness_evaluation_id is not None:
            raise _denied()
        context = await ContextRepository(session).load(organization_id, project_id, prepared.reviewer_context_version_id)
        config = self._config
        scope = WorkerGrantScope.model_validate({
            "resources": tuple(sorted(worker_context_resources(context))), "actions": self._actions, "tools": (),
            "modelProfileId": str(config.model_profile_id), "classification": config.classification,
            "egressPolicy": config.egress_policy, "budgetProfileVersion": config.budget_profile_version,
        })
        return prepared, run, scope

    async def prepare(
        self, *, organization_id: UUID, project_id: UUID, operation_id: UUID, assignment_id: UUID,
        source_worker_run_id: UUID, source_result_id: UUID,
    ) -> PreparedPrimaryAuthority:
        """Replays preserve one Review/Run/grant/budget; no network inside any UoW."""
        params = {
            "organization_id": organization_id, "project_id": project_id, "operation_id": operation_id,
            "assignment_id": assignment_id, "source_worker_run_id": source_worker_run_id, "source_result_id": source_result_id,
        }
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(organization_id, project_id)
            prepared, run, scope = await self._prepare_locked(uow.session, **params)
        authorized = await authorize_worker_grant(
            self._policy, run, scope, expires_at=utc_now() + self._grant_lifetime, timeout_seconds=self._timeout,
        )
        if authorized.policy_version != self._policy_version:
            raise _denied()

        async def revalidate(session: AsyncSession) -> None:
            current, current_run, current_scope = await self._prepare_locked(session, **params)
            if current != prepared or current_run != run or current_scope != scope:
                raise _denied()
            decision = await self._policy.revalidate(session, worker_grant_policy_request(current_run, scope, authorized.expires_at))
            if decision.effect is not Effect.ALLOW or decision.policy_version != authorized.policy_version:
                raise _denied()

        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(organization_id, project_id)
            await revalidate(uow.session)
            grant = await record_worker_grant(uow.session, authorized, correlation_id=uuid4())
            bound_grant = await uow.session.scalar(text("""
                SELECT grant_id FROM execution.worker_run_budgets WHERE worker_run_id=:run
            """), {"run": run.id})
            if bound_grant is not None and bound_grant != grant.id:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "The QA budget is already bound to another grant.")

        async def revalidate_budget(session: AsyncSession) -> None:
            await revalidate(session)
            await self._require_grant(session, run, scope, grant)

        budget_scope = WorkerBudgetScope(organization_id, project_id, operation_id, run.id, grant.id, self._config.budget_profile_version)
        await PostgresWorkerBudgetLedger(self._factory, budget_scope).establish(
            self._config.budget, waiting_plan_assignment_id=assignment_id, authority_revalidate=revalidate_budget,
        )
        _PREPARED.add(1, {"outcome": "prepared"})
        return PreparedPrimaryAuthority(run.id, grant.id, organization_id, project_id, operation_id, grant.expires_at)

    async def _require_grant(self, session: AsyncSession, run: WorkerRunRow, scope: WorkerGrantScope, grant: WorkerGrant) -> None:
        current = await session.scalar(text("""
            SELECT id FROM execution.worker_run_grants
            WHERE (id,organization_id,project_id,worker_run_id,policy_version)=(:grant,:org,:project,:run,:policy)
              AND scope_snapshot=CAST(:scope AS jsonb) AND revoked_at IS NULL AND expires_at>clock_timestamp()
            FOR SHARE
        """), {"grant": grant.id, "org": run.organization_id, "project": run.project_id, "run": run.id,
               "policy": self._policy_version, "scope": canonical_json(scope.model_dump(by_alias=True, mode="json"))})
        if current is None:
            raise _denied()
