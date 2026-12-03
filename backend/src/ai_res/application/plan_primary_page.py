"""Select committed PRIMARY candidates that still need preparation or a first Gate."""

from asyncio import timeout
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.plan_acceptance_policy import PlanAcceptanceBinding
from ai_res.application.plan_primary_producer import PlanPrimaryProducer, PreparedPrimaryAuthority
from ai_res.db.session import UnitOfWork
from ai_res.llm.errors import BudgetNotEstablished, BudgetUnenforceable
from ai_res.modules.iam.platform_credentials import PlatformAction
from ai_res.orchestration.contracts import PLAN_EXECUTION_WORKFLOW, PLAN_WORKFLOW_CONTRACT_VERSION
from ai_res.platform.problems import ErrorCode, ProblemError

_DEFERRED = metrics.get_meter(__name__).create_counter("ai_res.plan.primary_page.deferred")
_CANDIDATE_UNAVAILABLE = frozenset({
    ErrorCode.ACCESS_DENIED, ErrorCode.VERSION_CONFLICT, ErrorCode.AGGREGATE_VERSION_CONFLICT,
    ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.STATE_TRANSITION_NOT_ALLOWED,
})

_CANDIDATE = text("""
                SELECT decision.operation_id,decision.assignment_id,decision.id AS decision_id,
                       run.id AS run_id,CASE WHEN run.status='WAITING_FOR_GATE' THEN retry.id END AS retry_id,
                       retry.gate_outcome AS prior_outcome,grant_row.id AS grant_id,grant_row.expires_at,
                       task.derived_from_task_id IS NOT NULL AS delegated_task
                FROM governance.plan_worker_readiness_decisions decision
                JOIN platform.operation_execution_assignments assignment
                  ON (assignment.organization_id,assignment.project_id,assignment.id,assignment.operation_id,assignment.workflow_run_id)=
                     (decision.organization_id,decision.project_id,decision.assignment_id,decision.operation_id,decision.workflow_run_id)
                JOIN operations.operations operation ON (operation.organization_id,operation.project_id,operation.id)=
                     (decision.organization_id,decision.project_id,decision.operation_id)
                JOIN agents.worker_definition_versions definition
                  ON definition.id::text=decision.decision->>'workerDefinitionVersionId' AND definition.status='ACTIVE'
                JOIN work.tasks task ON (task.organization_id,task.project_id,task.operation_id)=
                     (decision.organization_id,decision.project_id,decision.operation_id)
                   AND task.id::text=decision.decision->>'taskId'
                LEFT JOIN LATERAL (
                    SELECT candidate.* FROM agents.worker_runs candidate
                    WHERE (candidate.organization_id,candidate.project_id,candidate.operation_id,candidate.task_id)=
                         (task.organization_id,task.project_id,task.operation_id,task.id)
                      AND (candidate.attempt_number=1 OR candidate.derivation_reason='REWORK')
                    ORDER BY candidate.attempt_number DESC LIMIT 1
                ) run ON TRUE
                LEFT JOIN agents.worker_run_events derived ON (derived.worker_run_id,derived.aggregate_sequence)=(run.id,2)
                LEFT JOIN execution.readiness_evaluations retry
                  ON (retry.worker_run_id,retry.id)=(run.id,run.latest_readiness_evaluation_id)
                LEFT JOIN execution.readiness_dispatch_leases lease
                  ON (lease.worker_run_id,lease.evaluation_id)=(run.id,retry.id)
                LEFT JOIN execution.worker_run_budgets budget
                  ON (budget.organization_id,budget.project_id,budget.worker_run_id)=(run.organization_id,run.project_id,run.id)
                LEFT JOIN execution.worker_run_grants grant_row
                  ON (grant_row.organization_id,grant_row.project_id,grant_row.worker_run_id,grant_row.id)=
                     (budget.organization_id,budget.project_id,budget.worker_run_id,budget.grant_id)
                 AND grant_row.revoked_at IS NULL
                WHERE (decision.organization_id,decision.project_id,assignment.namespace)=(:org,:project,:namespace)
                  AND (assignment.workflow_type,assignment.workflow_contract_version)=(:workflow,:major)
                  AND assignment.start_admitted AND assignment.workflow_run_id IS NOT NULL AND assignment.revoked_at IS NULL
                  AND CAST(:actions AS text[]) <@ assignment.allowed_actions
                  AND operation.status IN ('RUNNING','WAITING_FOR_DEPENDENCY') AND task.status='READY'
                  AND decision.decision->>'outcome'='READY'
                  AND NOT EXISTS (
                      SELECT 1 FROM governance.plan_worker_readiness_decisions later
                      WHERE (later.organization_id,later.project_id,later.operation_id,later.plan_item_id)=
                            (decision.organization_id,decision.project_id,decision.operation_id,decision.plan_item_id)
                        AND later.ordinal>decision.ordinal
                  )
                  AND (CAST(:after_operation AS uuid) IS NULL OR (decision.operation_id,decision.id)>(:after_operation,:after_decision))
                  AND (CASE WHEN :rework THEN run.derivation_reason='REWORK' AND operation.status='RUNNING'
                          AND decision.recorded_at>derived.occurred_at
                          AND decision.plan_item_id=:item AND decision.decision->>'planVersionId'=:plan
                          AND decision.decision->>'planHash'=:plan_hash
                      ELSE run.derivation_reason IS DISTINCT FROM 'REWORK' END)
                  AND (
                        run.id IS NULL OR run.status='CREATED'
                        OR (run.status='PREPARING' AND (
                            budget.worker_run_id IS NULL
                            OR (:gate_enabled AND task.derived_from_task_id IS NULL AND run.latest_readiness_evaluation_id IS NULL
                                AND LEAST(grant_row.expires_at,run.deadline_at)>clock_timestamp() AND grant_row.id IS NOT NULL)
                        ))
                        OR (:gate_enabled AND task.derived_from_task_id IS NULL AND run.status='WAITING_FOR_GATE'
                            AND LEAST(grant_row.expires_at,run.deadline_at)>clock_timestamp()
                            AND run.started_with_readiness_evaluation_id IS NULL
                            AND retry.grant_snapshot_ref->>'id'=grant_row.id::text
                            AND (
                                (retry.evaluation_status='EVALUATOR_ERROR' AND retry.gate_outcome IS NULL
                                    AND COALESCE(retry.evaluated_at,retry.created_at) + CAST(:error_retry_delay AS interval)<=clock_timestamp())
                                OR (retry.evaluation_status='COMPLETED' AND retry.gate_outcome='READY'
                                    AND lease.expires_at<=clock_timestamp() AND retry.task_version=task.row_version)
                            ))
                  )
                ORDER BY decision.operation_id,decision.id LIMIT 1
""")


@dataclass(frozen=True, slots=True)
class PrimaryPageCursor:
    operation_id: UUID
    decision_id: UUID


async def prepare_plan_primary_page(
    factory: async_sessionmaker[AsyncSession], producer: PlanPrimaryProducer, organization_id: UUID, project_id: UUID, *,
    namespace: str, page_size: int, after: PrimaryPageCursor | None = None, error_retry_delay: timedelta | None = None,
    rework_binding: PlanAcceptanceBinding | None = None, candidate_timeout_seconds: float | None = None,
) -> PrimaryPageCursor | None:
    """Advance a bounded tenant page and retry technical failures within the grant lifetime."""
    if page_size < 1:
        raise ValueError("A PRIMARY preparation page must contain at least one candidate.")

    for _ in range(page_size):
        async with timeout(candidate_timeout_seconds), UnitOfWork(factory) as uow:
            await uow.with_tenant(organization_id, project_id)
            candidate = (await uow.session.execute(_CANDIDATE, {
                "org": organization_id, "project": project_id, "namespace": namespace,
                "workflow": PLAN_EXECUTION_WORKFLOW, "major": PLAN_WORKFLOW_CONTRACT_VERSION,
                "after_operation": None if after is None else after.operation_id,
                "after_decision": None if after is None else after.decision_id,
                "gate_enabled": producer.gate_enabled, "error_retry_delay": error_retry_delay, "rework": rework_binding is not None,
                "item": None if rework_binding is None else rework_binding.plan_item_id,
                "plan": None if rework_binding is None else str(rework_binding.plan_version_id),
                "plan_hash": None if rework_binding is None else rework_binding.plan_hash,
                "actions": [PlatformAction.MATERIALIZE_PLAN_TASKS.value, PlatformAction.READ_WORKER_DISPATCH.value,
                            PlatformAction.RECORD_WORKER_READINESS.value],
            })).mappings().one_or_none()

        if candidate is None:
            return None
        after = PrimaryPageCursor(candidate.operation_id, candidate.decision_id)
        rework_run_id = candidate.run_id if rework_binding is not None else None
        try:
            async with timeout(candidate_timeout_seconds):
                if candidate.retry_id is None:
                    authority = await producer.prepare(
                        organization_id=organization_id, project_id=project_id, operation_id=candidate.operation_id,
                        assignment_id=candidate.assignment_id, decision_id=candidate.decision_id, rework_run_id=rework_run_id,
                        rework_binding=rework_binding,
                    )
                else:
                    authority = PreparedPrimaryAuthority(
                        candidate.run_id, candidate.grant_id, organization_id, project_id, candidate.operation_id, candidate.expires_at,
                    )
                if producer.gate_enabled and not candidate.delegated_task:
                    await producer.evaluate(authority, assignment_id=candidate.assignment_id, previous_evaluation_id=candidate.retry_id)
        except ProblemError as error:
            expired_retry_failed = candidate.prior_outcome == "READY" and error.code is ErrorCode.DEPENDENCY_UNAVAILABLE
            if error.code not in _CANDIDATE_UNAVAILABLE and not expired_retry_failed and rework_binding is None:
                raise
            _DEFERRED.add(1, {"reason": error.code.value})
        except (BudgetNotEstablished, BudgetUnenforceable) as error:
            _DEFERRED.add(1, {"reason": error.code.value})
        except (SQLAlchemyError, TimeoutError) as error:
            if rework_binding is None:
                raise
            _DEFERRED.add(1, {"reason": type(error).__name__})
    return after
