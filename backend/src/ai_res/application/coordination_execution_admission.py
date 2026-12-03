"""Admit prepared coordination executions from persisted decisions and Gate facts."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.plan_execution import lock_plan_worker_assignment
from ai_res.application.plan_primary_producer import PlanPrimaryProducer, PreparedPrimaryAuthority
from ai_res.application.readiness_dispatch import DispatchLease
from ai_res.application.worker_coordination import (
    CoordinationExecutionAssignment,
    CoordinationExecutionCandidate,
    CoordinationExecutionPolicy,
    CoordinationExecutionRef,
    CoordinationRequestRef,
    CoordinationRunScope,
    ManagerCoordinationDecision,
    ManagerCoordinationOutcome,
    bind_coordination_execution,
)
from ai_res.application.worker_coordination_authority import HandoffGateReservation, lock_handoff_gate_reservation
from ai_res.application.worker_dispatch import prepare_worker_dispatch
from ai_res.db.session import UnitOfWork
from ai_res.modules.iam.platform_credentials import PlatformAction
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.worker_coordination.admission import CoordinationLimits
from ai_res.modules.worker_coordination.contracts import CoordinationType
from ai_res.orchestration.contracts import MANAGER_TASK_QUEUE, PLAN_EXECUTION_WORKFLOW, PLAN_WORKFLOW_CONTRACT_VERSION
from ai_res.platform.problems import ErrorCode, ProblemError

_log = logging.getLogger(__name__)
_admissions = metrics.get_meter(__name__).create_counter("ai_res.plan.coordination_execution.admission")


@dataclass(frozen=True, slots=True)
class CoordinationAdmission:
    policy: CoordinationExecutionPolicy
    limits: CoordinationLimits

    def __post_init__(self) -> None:
        if not isinstance(self.limits, CoordinationLimits) or not callable(getattr(self.policy, "decide_coordination", None)):
            raise ValueError("Coordination admission requires a Policy adapter and explicit limits")


async def admit_coordination_execution_page(
    factory: async_sessionmaker[AsyncSession], admission: CoordinationAdmission,
    organization_id: UUID, project_id: UUID, *,
    namespace: str, after: UUID | None, page_size: int, timeout_seconds: float, publish_dispatch: bool = False,
    publish_handoff: bool = False,
) -> UUID | None:
    """Publish bounded candidates. HANDOFF requires a caller that supports active successor scheduling."""
    if type(page_size) is not int or not 0 < page_size < 2**63 - 1 or not 0 < timeout_seconds < float("inf"):
        raise ValueError("Coordination execution admission requires bounded limits")
    async with asyncio.timeout(timeout_seconds), UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        rows = (await uow.session.execute(text("""
            SELECT m.id AS decision_id,m.outcome,m.approved_child_run_id,m.handoff_disposition_ref,r.id AS request_id,
                   r.source_worker_run_id,r.source_grant_id,r.request_hash,source.operation_id,
                   assignment.id AS assignment_id,assignment.workflow_run_id,gate.id AS evaluation_id,grant_row.id AS grant_id
            FROM agents.worker_coordination_manager_decisions m
            JOIN agents.worker_coordination_requests r ON (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=
                (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)
            JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id)=
                (r.organization_id,r.project_id,r.source_worker_run_id)
            JOIN operations.operations operation ON (operation.organization_id,operation.project_id,operation.id)=
                (source.organization_id,source.project_id,source.operation_id)
            JOIN execution.worker_run_grants source_grant ON
                (source_grant.organization_id,source_grant.project_id,source_grant.worker_run_id,source_grant.id)=
                (r.organization_id,r.project_id,r.source_worker_run_id,r.source_grant_id)
            JOIN platform.operation_execution_assignments assignment ON
                (assignment.organization_id,assignment.project_id,assignment.operation_id,assignment.id)=
                (source.organization_id,source.project_id,source.operation_id,m.manager_id)
            JOIN platform.worker_dispatch_assignments source_dispatch ON
                (source_dispatch.operation_assignment_id,source_dispatch.worker_run_id,source_dispatch.evaluation_id,source_dispatch.grant_id)=
                (assignment.id,source.id,source.started_with_readiness_evaluation_id,r.source_grant_id)
            JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.id)=
                (m.organization_id,m.project_id,m.approved_child_run_id)
            JOIN execution.readiness_evaluations gate ON (gate.worker_run_id,gate.id)=
                (child.id,child.latest_readiness_evaluation_id)
            JOIN execution.readiness_dispatch_leases lease ON (lease.worker_run_id,lease.evaluation_id,lease.snapshot_hash)=
                (child.id,gate.id,gate.snapshot_hash)
            JOIN execution.worker_run_grants grant_row ON
                (grant_row.organization_id,grant_row.project_id,grant_row.worker_run_id,grant_row.id::text,encode(grant_row.scope_hash,'hex'))=
                (child.organization_id,child.project_id,child.id,gate.grant_snapshot_ref->>'id',gate.grant_snapshot_ref->>'scopeHash')
            JOIN execution.worker_run_budgets budget ON (budget.worker_run_id,budget.grant_id,budget.budget_profile_version)=
                (child.id,grant_row.id,gate.budget_profile_version)
            LEFT JOIN agents.worker_coordination_executions done
              ON (done.organization_id,done.project_id,done.parent_worker_run_id,done.coordination_request_id)=
                 (r.organization_id,r.project_id,r.source_worker_run_id,r.id)
            WHERE (m.organization_id,m.project_id)=(:org,:project) AND (CAST(:after AS uuid) IS NULL OR m.id>:after)
              AND ((r.request_type,m.outcome) IN (('CONSULTATION','APPROVE'),('DELEGATED_SUBTASK','CONVERT_TO_TASK'))
                   OR (:publish_handoff AND (r.request_type,m.outcome)=('HANDOFF','APPROVE')
                       AND m.handoff_disposition_ref=m.id AND child.status='WAITING_FOR_GATE'
                       AND (child.operation_id,child.task_id)=(source.operation_id,source.task_id)
                       AND gate.ready_snapshot#>>'{snapshot,handoff_decision_id}'=m.id::text
                       AND (done.child_worker_run_id IS NULL OR done.policy_expires_at>clock_timestamp())))
              AND operation.status='RUNNING' AND source.status='RUNNING' AND child.status IN ('WAITING_FOR_GATE','QUEUED')
              AND r.received_at<=clock_timestamp() AND r.received_at>clock_timestamp()-CAST(:request_age AS interval)
              AND source_grant.revoked_at IS NULL AND least(source_grant.expires_at,source.deadline_at)>clock_timestamp()
              AND child.started_with_readiness_evaluation_id IS NULL AND child.deadline_at IS NOT NULL
              AND gate.evaluation_status='COMPLETED' AND gate.gate_outcome='READY'
              AND gate.ready_snapshot#>>'{snapshot,runtime_readiness_hash}' ~ '^[0-9a-f]{64}$'
              AND gate.ready_snapshot#>>'{snapshot,coordination_run_purpose}'=r.request_type
              AND grant_row.revoked_at IS NULL AND least(grant_row.expires_at,lease.expires_at,child.deadline_at)>clock_timestamp()
              AND assignment.start_admitted AND assignment.revoked_at IS NULL AND assignment.workflow_run_id IS NOT NULL
              AND (assignment.namespace,assignment.workflow_type,assignment.workflow_contract_version,assignment.task_queue)=
                (:namespace,:workflow_type,:major,:queue)
              AND :decision_action=ANY(assignment.allowed_actions)
              AND (source.workflow_id,source.workflow_run_id)=(assignment.workflow_id,assignment.workflow_run_id::text)
              AND (done.child_worker_run_id IS NULL OR (:publish AND NOT EXISTS (
                  SELECT 1 FROM platform.worker_dispatch_assignments dispatched
                  WHERE (dispatched.worker_run_id,dispatched.evaluation_id)=(child.id,gate.id)
              )))
              AND (NOT :publish OR ((child.operation_id<>source.operation_id OR r.request_type='HANDOFF') AND EXISTS (
                  SELECT 1 FROM platform.operation_execution_assignments owner
                  WHERE (owner.organization_id,owner.project_id,owner.operation_id,owner.namespace)=
                        (child.organization_id,child.project_id,child.operation_id,assignment.namespace)
                    AND (owner.workflow_type,owner.workflow_contract_version,owner.task_queue)=(:workflow_type,:major,:queue)
                    AND owner.start_admitted AND owner.revoked_at IS NULL AND owner.workflow_run_id IS NOT NULL
                    AND 'plan.read_worker_dispatch'=ANY(owner.allowed_actions)
              )))
              AND NOT EXISTS (SELECT 1 FROM agents.worker_coordination_policy_decisions denied
                  WHERE (denied.organization_id,denied.project_id,denied.source_worker_run_id,denied.request_id,denied.manager_decision_id)=
                      (r.organization_id,r.project_id,r.source_worker_run_id,r.id,m.id) AND denied.effect='DENY')
            ORDER BY m.id LIMIT :limit
        """), {"org": organization_id, "project": project_id, "after": after, "limit": page_size + 1, "namespace": namespace,
               "workflow_type": PLAN_EXECUTION_WORKFLOW, "major": PLAN_WORKFLOW_CONTRACT_VERSION, "queue": MANAGER_TASK_QUEUE,
               "request_age": admission.limits.max_request_age, "publish": publish_dispatch, "publish_handoff": publish_dispatch and publish_handoff,
               "decision_action": PlatformAction.RECORD_COORDINATION_DECISION.value})).all()

    for row in rows[:page_size]:
        scope = CoordinationRunScope(organization_id, project_id, row.operation_id, row.source_worker_run_id, row.source_grant_id)
        manager = ManagerCoordinationDecision(
            CoordinationRequestRef(scope, row.request_id, bytes(row.request_hash)), row.decision_id,
            ManagerCoordinationOutcome(row.outcome), row.approved_child_run_id, row.handoff_disposition_ref,
        )
        candidate = CoordinationExecutionCandidate(
            manager, row.evaluation_id, row.grant_id,
            CoordinationExecutionAssignment(row.assignment_id, row.workflow_run_id, namespace),
        )
        try:
            async with asyncio.timeout(timeout_seconds):
                binding = await bind_coordination_execution(factory, admission.policy, candidate, admission.limits, timeout_seconds=timeout_seconds)
                if publish_dispatch:
                    await _publish_dispatch(
                        factory, organization_id, project_id, namespace, binding,
                        handoff_max_request_age=admission.limits.max_request_age if publish_handoff else None,
                    )
        except (ProblemError, SQLAlchemyError, TimeoutError) as error:
            _admissions.add(1, {"outcome": "deferred"})
            _log.warning("Coordination execution admission deferred", extra={"error_class": type(error).__name__})
        else:
            _admissions.add(1, {"outcome": "bound"})
    return rows[page_size - 1].decision_id if len(rows) > page_size else None



async def _publish_dispatch(
    factory: async_sessionmaker[AsyncSession], organization_id: UUID, project_id: UUID, namespace: str,
    binding: CoordinationExecutionRef, *, handoff_max_request_age: timedelta | None,
) -> None:
    """The child Plan owns its dispatch. Native admission checks both sides again."""
    is_handoff = binding.run_purpose is CoordinationType.HANDOFF
    if is_handoff and handoff_max_request_age is None:
        raise ProblemError(ErrorCode.ACCESS_DENIED, "Coordination dispatch assignment unavailable.")
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        child = (await uow.session.execute(text("""
            SELECT b.child_evaluation_id,b.child_lease_id,b.child_grant_id,l.expires_at,run.operation_id,p.id AS assignment_id,
                   b.manager_decision_id,b.policy_expires_at
            FROM agents.worker_coordination_executions b
            JOIN agents.worker_runs run ON (run.organization_id,run.project_id,run.id)=
                (b.organization_id,b.project_id,b.child_worker_run_id)
            JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id)=
                (b.organization_id,b.project_id,b.parent_worker_run_id)
            JOIN execution.readiness_dispatch_leases l ON (l.worker_run_id,l.evaluation_id,l.id)=
                (b.child_worker_run_id,b.child_evaluation_id,b.child_lease_id)
            JOIN platform.operation_execution_assignments p ON (p.organization_id,p.project_id,p.operation_id)=
                (run.organization_id,run.project_id,run.operation_id)
            WHERE (b.organization_id,b.project_id,b.child_worker_run_id,b.parent_worker_run_id,b.coordination_request_id)=
                  (:org,:project,:child,:source,:request)
              AND p.namespace=:namespace AND b.run_purpose=:purpose
              AND CASE WHEN :handoff THEN (run.operation_id,run.task_id)=(source.operation_id,source.task_id)
                       ELSE run.operation_id<>source.operation_id END
              AND least(b.policy_expires_at,l.expires_at)>clock_timestamp()
        """), {"org": organization_id, "project": project_id, "child": binding.child_worker_run_id,
               "source": binding.parent_worker_run_id, "request": binding.coordination_request_id, "namespace": namespace,
               "purpose": binding.run_purpose.value, "handoff": is_handoff})).one_or_none()
        if child is None or await lock_plan_worker_assignment(
            uow.session, assignment_id=child.assignment_id, operation_id=child.operation_id,
            organization_id=organization_id, project_id=project_id,
        ) is None:
            raise ProblemError(ErrorCode.ACCESS_DENIED, "Coordination dispatch assignment unavailable.")
        if is_handoff:
            assert handoff_max_request_age is not None
            current_actions = await uow.session.scalar(text("""
                SELECT allowed_actions @> CAST(:actions AS text[])
                FROM platform.operation_execution_assignments WHERE id=:assignment
            """), {"assignment": child.assignment_id, "actions": [
                PlatformAction.RECORD_COORDINATION_DECISION.value, PlatformAction.READ_WORKER_READINESS_INPUT.value,
            ]})
            if current_actions is not True:
                raise ProblemError(ErrorCode.ACCESS_DENIED, "Coordination dispatch assignment unavailable.")
            operation = await OperationRepository(uow.session).get(child.operation_id, lock=True)
            if operation is None or operation.status != "RUNNING":
                raise ProblemError(ErrorCode.ACCESS_DENIED, "Coordination dispatch assignment unavailable.")
            bound_source_expires = await lock_handoff_gate_reservation(
                uow.session, CoordinationRunScope(
                    organization_id, project_id, child.operation_id, binding.child_worker_run_id, child.child_grant_id,
                ), child.assignment_id, HandoffGateReservation(child.manager_decision_id, handoff_max_request_age),
            )
            child_live = await uow.session.scalar(text("""
                SELECT true FROM agents.worker_runs w
                JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id)=
                    (w.organization_id,w.project_id,w.id)
                WHERE (w.organization_id,w.project_id,w.operation_id,w.id,w.latest_readiness_evaluation_id,g.id)=
                      (:org,:project,:operation,:run,:evaluation,:grant)
                  AND w.status='WAITING_FOR_GATE' AND w.started_with_readiness_evaluation_id IS NULL
                  AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
                FOR NO KEY UPDATE OF w FOR SHARE OF g
            """), {"org": organization_id, "project": project_id, "operation": child.operation_id,
                   "run": binding.child_worker_run_id, "evaluation": child.child_evaluation_id, "grant": child.child_grant_id})
            now = await uow.session.scalar(text("SELECT clock_timestamp()"))
            if child_live is not True or min(bound_source_expires, child.policy_expires_at, child.expires_at) <= now:
                raise ProblemError(ErrorCode.ACCESS_DENIED, "Coordination dispatch assignment unavailable.")
        await prepare_worker_dispatch(
            uow.session, operation_assignment_id=child.assignment_id, operation_id=child.operation_id,
            lease=DispatchLease(child.child_lease_id, binding.child_worker_run_id, child.child_evaluation_id, child.expires_at),
            grant_id=child.child_grant_id,
        )



async def prepare_coordination_gate_page(
    factory: async_sessionmaker[AsyncSession], producer: PlanPrimaryProducer,
    organization_id: UUID, project_id: UUID, *, namespace: str, after: UUID | None, page_size: int, timeout_seconds: float,
    max_request_age: timedelta,
) -> UUID | None:
    """Evaluate reserved candidates with the target Plan's signed assessment and grant."""
    if type(page_size) is not int or not 0 < page_size < 2**63 - 1 or not 0 < timeout_seconds < float("inf"):
        raise ValueError("Coordination Gate preparation requires bounded limits")
    async with asyncio.timeout(timeout_seconds), UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        rows = (await uow.session.execute(text("""
            SELECT m.id AS decision_id,r.request_type,child.id AS run_id,child.operation_id,p.id AS assignment_id,g.id AS grant_id,g.expires_at,
                   child.latest_readiness_evaluation_id AS previous_gate
            FROM agents.worker_coordination_manager_decisions m
            JOIN agents.worker_coordination_requests r
              ON (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=
                 (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)
            JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id)=
                (r.organization_id,r.project_id,r.source_worker_run_id)
            JOIN execution.worker_run_grants origin_grant ON
                (origin_grant.organization_id,origin_grant.project_id,origin_grant.worker_run_id,origin_grant.id)=
                (r.organization_id,r.project_id,r.source_worker_run_id,r.source_grant_id)
            JOIN platform.operation_execution_assignments origin ON (origin.organization_id,origin.project_id,origin.operation_id,origin.id)=
                (source.organization_id,source.project_id,source.operation_id,m.manager_id)
            JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.id)=
                (m.organization_id,m.project_id,m.approved_child_run_id)
            JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(child.organization_id,child.project_id,child.operation_id)
            JOIN platform.operation_execution_assignments p ON (p.organization_id,p.project_id,p.operation_id)=
                (child.organization_id,child.project_id,child.operation_id)
            JOIN execution.worker_run_budgets budget ON (budget.organization_id,budget.project_id,budget.worker_run_id)=
                (child.organization_id,child.project_id,child.id)
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                (budget.organization_id,budget.project_id,budget.worker_run_id,budget.grant_id)
            LEFT JOIN execution.readiness_evaluations prior ON (prior.worker_run_id,prior.id)=(child.id,child.latest_readiness_evaluation_id)
            LEFT JOIN execution.readiness_dispatch_leases prior_lease ON (prior_lease.worker_run_id,prior_lease.evaluation_id)=(child.id,prior.id)
            WHERE (m.organization_id,m.project_id)=(:org,:project) AND (CAST(:after AS uuid) IS NULL OR m.id>:after)
              AND (
                   ((r.request_type,m.outcome) IN (('CONSULTATION','APPROVE'),('DELEGATED_SUBTASK','CONVERT_TO_TASK'))
                      AND p.operation_id<>origin.operation_id)
                   OR ((r.request_type,m.outcome)=('HANDOFF','APPROVE') AND m.id=m.handoff_disposition_ref
                       AND p.id=origin.id AND child.task_id=source.task_id)
              )
              AND p.namespace=:namespace AND origin.namespace=p.namespace
              AND p.workflow_type=:workflow_type AND p.workflow_contract_version=:major AND p.task_queue=:queue
              AND p.start_admitted AND p.revoked_at IS NULL AND p.workflow_run_id IS NOT NULL
              AND origin.start_admitted AND origin.revoked_at IS NULL AND :decision_action=ANY(origin.allowed_actions)
              AND (source.workflow_id,source.workflow_run_id)=(origin.workflow_id,origin.workflow_run_id::text)
              AND source.status='RUNNING' AND o.operation_type='PLAN_EXECUTION'
              AND (o.status='RUNNING' OR (r.request_type IN ('CONSULTATION','DELEGATED_SUBTASK') AND o.status='WAITING_FOR_DEPENDENCY'))
              AND origin_grant.revoked_at IS NULL AND least(origin_grant.expires_at,source.deadline_at)>clock_timestamp()
              AND r.received_at<=clock_timestamp() AND r.received_at>clock_timestamp()-CAST(:request_age AS interval)
              AND child.status='WAITING_FOR_GATE' AND child.started_with_readiness_evaluation_id IS NULL
              AND (prior.id IS NULL OR prior.evaluation_status='EVALUATOR_ERROR'
                   OR (r.request_type='HANDOFF' AND (prior.evaluation_status,prior.gate_outcome)=('COMPLETED','READY')
                       AND prior_lease.expires_at<=clock_timestamp()))
              AND g.revoked_at IS NULL AND least(g.expires_at,child.deadline_at)>clock_timestamp()
              AND NOT EXISTS (SELECT 1 FROM agents.worker_coordination_executions bound WHERE bound.child_worker_run_id=child.id)
            ORDER BY m.id LIMIT :limit
        """), {"org": organization_id, "project": project_id, "namespace": namespace, "after": after, "limit": page_size + 1,
               "workflow_type": PLAN_EXECUTION_WORKFLOW, "major": PLAN_WORKFLOW_CONTRACT_VERSION, "queue": MANAGER_TASK_QUEUE,
               "decision_action": PlatformAction.RECORD_COORDINATION_DECISION.value, "request_age": max_request_age})).all()
    for row in rows[:page_size]:
        authority = PreparedPrimaryAuthority(row.run_id, row.grant_id, organization_id, project_id, row.operation_id, row.expires_at)
        handoff = HandoffGateReservation(row.decision_id, max_request_age) if row.request_type == "HANDOFF" else None
        try:
            async with asyncio.timeout(timeout_seconds):
                await producer.evaluate(authority, assignment_id=row.assignment_id, previous_evaluation_id=row.previous_gate, handoff=handoff)
        except (ProblemError, SQLAlchemyError, TimeoutError) as error:
            _log.warning("Coordination Gate preparation deferred", extra={"error_class": type(error).__name__})
    return rows[page_size - 1].decision_id if len(rows) > page_size else None
