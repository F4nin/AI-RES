"""Refresh configured Plan Gate facts instead of replaying saved PASS verdicts."""

from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.plan_execution import lock_plan_worker_assignment
from ai_res.application.plan_primary_gate import _EVALUATOR_VERSION, _facts
from ai_res.application.plan_primary_producer import PlanPrimaryProducerConfig, PreparedPrimaryAuthority
from ai_res.application.plan_verification_plan import VerificationPlanMechanism
from ai_res.application.plan_worker_grant_policy import PlanWorkerGrantPolicy
from ai_res.application.readiness_dispatch import load_primary_manager_assessment
from ai_res.application.worker_coordination_authority import CoordinationRunScope, HandoffGateReservation, lock_handoff_gate_reservation
from ai_res.application.worker_input_authority import AuthorizedWorkerFirstInput
from ai_res.application.worker_input_start import WorkerStartFacts
from ai_res.db.session import UnitOfWork
from ai_res.llm.observed_identity import ManagedVersions
from ai_res.modules.model_registry.admission import lock_profile_lifecycle
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.readiness.gate import CheckCode, CheckResult, Verdict
from ai_res.modules.rules.repository import RulesRepository
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.platform.problems import ErrorCode, ProblemError


class PlanWorkerStartFactsSource:
    """Trusted API-pool source; no grant, Gate, budget or model call is issued.

    Actual Gateway ManagedVersions belong to host composition, never an HTTP
    claim. The first-entry command repeats locked local checks in its final UoW.
    """

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], policy: PlanWorkerGrantPolicy, config: PlanPrimaryProducerConfig, *,
        verification_mechanism: VerificationPlanMechanism | None = None, runtime_managed_versions: ManagedVersions | None = None,
        handoff_max_request_age: timedelta | None = None,
    ) -> None:
        self._factory, self._policy, self._config = factory, policy, config
        self._mechanism, self._managed = verification_mechanism, runtime_managed_versions
        self._handoff_max_request_age = handoff_max_request_age

    async def __call__(self, first: AuthorizedWorkerFirstInput) -> WorkerStartFacts | None:
        if self._config.model_profile_id is None:
            return None
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(first.organization_id, first.project_id)
            return await self.load_in_session(uow.session, first)

    async def load_in_session(self, session: AsyncSession, first: AuthorizedWorkerFirstInput) -> WorkerStartFacts | None:
        """DB-only refresh retaining Rules, model and QA fences until caller commit."""
        dispatch, config = first.dispatch, self._config
        if config.model_profile_id is None:
            return None
        await RulesRepository(session).lock_registry()
        model_ids = {config.model_profile_id}
        if config.verification_plan is not None:
            model_ids.add(config.verification_plan.model_profile_id)
        for model_id in sorted(model_ids):
            await lock_profile_lifecycle(session, model_id, shared=True)
        assignment_id = await session.scalar(text("""
            SELECT a.operation_assignment_id FROM platform.worker_dispatch_assignments a
            JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
            WHERE (p.organization_id,p.project_id,p.operation_id) = (:org,:project,:operation)
              AND (a.id,a.worker_run_id,a.evaluation_id,a.grant_id)=(:assignment,:run,:evaluation,:grant)
        """), {"org": first.organization_id, "project": first.project_id, "operation": dispatch.operation_id,
               "assignment": dispatch.assignment_id, "run": dispatch.worker_run_id,
               "evaluation": dispatch.readiness_evaluation_id, "grant": dispatch.run_grant_id})
        if assignment_id is None:
            return None
        parent = await lock_plan_worker_assignment(
            session, assignment_id=assignment_id, operation_id=dispatch.operation_id,
            organization_id=first.organization_id, project_id=first.project_id,
        )
        if parent is None:
            return None
        operation = await OperationRepository(session).get(dispatch.operation_id, lock=True)
        run = await WorkerRunRepository(session).get(dispatch.worker_run_id)
        if (operation is None or operation.status != "RUNNING" or run is None or run.status != "WAITING_FOR_GATE"
                or run.operation_id != dispatch.operation_id):
            return None
        current = (await session.execute(text("""
            SELECT e.evaluation_number,g.expires_at,
                   e.ready_snapshot#>>'{snapshot,coordination_run_purpose}' AS coordination_purpose,
                   handoff.manager_decision_id AS handoff_decision_id
            FROM execution.readiness_evaluations e
            JOIN agents.worker_runs w ON (w.id,w.latest_readiness_evaluation_id)=(e.worker_run_id,e.id)
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                (:org,:project,e.worker_run_id,:grant)
            LEFT JOIN agents.worker_coordination_executions handoff
              ON (handoff.organization_id,handoff.project_id,handoff.child_worker_run_id,handoff.child_evaluation_id,
                  handoff.child_grant_id,handoff.child_grant_scope_hash)=
                 (g.organization_id,g.project_id,e.worker_run_id,e.id,g.id,g.scope_hash)
              AND handoff.run_purpose='HANDOFF' AND handoff.policy_expires_at>clock_timestamp()
              AND handoff.manager_decision_id::text=e.ready_snapshot#>>'{snapshot,handoff_decision_id}'
            WHERE (e.id,e.worker_run_id,e.evaluator_version) = (:evaluation,:run,:evaluator)
              AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY'
              AND encode(g.scope_hash,'hex')=:scope AND g.policy_version=:policy
              AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
        """), {
            "org": first.organization_id, "project": first.project_id, "grant": dispatch.run_grant_id,
            "evaluation": dispatch.readiness_evaluation_id, "run": run.id, "evaluator": _EVALUATOR_VERSION,
            "scope": first.grant_scope_hash, "policy": config.policy_version,
        })).one_or_none()
        if current is None:
            return None
        handoff_expiry = None
        if current.coordination_purpose == "HANDOFF":
            if current.handoff_decision_id is None or self._handoff_max_request_age is None:
                return None
            try:
                handoff_expiry = await lock_handoff_gate_reservation(
                    session, CoordinationRunScope(run.organization_id, run.project_id, run.operation_id, run.id, dispatch.run_grant_id),
                    assignment_id, HandoffGateReservation(current.handoff_decision_id, self._handoff_max_request_age),
                )
            except ProblemError as error:
                if error.code is not ErrorCode.ACCESS_DENIED:
                    raise
                return None
        authority = PreparedPrimaryAuthority(run.id, dispatch.run_grant_id, run.organization_id, run.project_id,
                                             run.operation_id, current.expires_at)
        facts = await _facts(
            session, self._policy, config, authority, run, evaluation_number=current.evaluation_number,
            verification_mechanism=self._mechanism, runtime_managed_versions=self._managed, record_verification_plan=False,
            handoff_decision_id=current.handoff_decision_id,
        )
        manager = await load_primary_manager_assessment(session, facts.snapshot, required=True,
                                                        operation_assignment_id=assignment_id)
        if manager is None:
            return None
        checks = tuple(CheckResult(CheckCode(check.check_code), Verdict(check.result)) for check in facts.checks)
        expires = facts.authority_expires_at if handoff_expiry is None else min(facts.authority_expires_at, handoff_expiry)
        return WorkerStartFacts(facts.snapshot, checks, manager, expires, self._managed)
