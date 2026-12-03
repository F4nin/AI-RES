"""Resolve the source Activity from a committed HANDOFF transfer in the tenant Backend."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.worker_handoff_transfer import HANDOFF_CANCEL_REASON
from ai_res.db.session import UnitOfWork
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.orchestration.client import AssignedPlanHandoffCanceller
from ai_res.orchestration.contracts import (
    MANAGER_TASK_QUEUE,
    PLAN_EXECUTION_WORKFLOW,
    PLAN_WORKFLOW_CONTRACT_VERSION,
    PlanHandoffCancellation,
    workflow_id_for,
)
from ai_res.platform.ports import AuditOutcome, AuditRecord


@dataclass(frozen=True)
class HandoffCancellationTarget:
    worker_run_id: UUID
    dispatch_id: UUID
    correlation_id: UUID
    settled: bool = False


async def resolve_handoff_cancellation(
    session: AsyncSession, *, event_id: UUID, operation_id: UUID, workflow_run_id: UUID, namespace: str, include_settled: bool = False, confirmed: bool = False,
) -> HandoffCancellationTarget | None:
    """Use the caller's existing tenant context and derive the target from immutable events."""
    target = (await session.execute(text("""
        SELECT source.id AS worker_run_id, origin.id AS dispatch_id, cancel.correlation_id, source.status
        FROM agents.worker_run_events cancel
        JOIN agents.worker_runs source ON source.id=cancel.worker_run_id
        JOIN agents.worker_coordination_executions binding
          ON (binding.organization_id,binding.project_id,binding.parent_worker_run_id)=
             (source.organization_id,source.project_id,source.id)
        JOIN agents.worker_coordination_requests request
          ON (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
             (binding.organization_id,binding.project_id,source.id,binding.coordination_request_id)
        JOIN agents.worker_coordination_manager_decisions decision
          ON (decision.organization_id,decision.project_id,decision.source_worker_run_id,decision.request_id,decision.id)=
             (binding.organization_id,binding.project_id,source.id,request.id,binding.manager_decision_id)
        JOIN platform.operation_execution_assignments parent
          ON (parent.organization_id,parent.project_id,parent.operation_id,parent.id)=
             (source.organization_id,source.project_id,source.operation_id,decision.manager_id)
        JOIN agents.worker_runs successor
          ON (successor.organization_id,successor.project_id,successor.operation_id,successor.task_id,successor.id)=
             (source.organization_id,source.project_id,source.operation_id,source.task_id,binding.child_worker_run_id)
        JOIN agents.worker_run_events started ON (started.worker_run_id,started.event_id)=(successor.id,cancel.causation_id)
        JOIN platform.worker_dispatch_assignments origin
          ON (origin.operation_assignment_id,origin.worker_run_id,origin.evaluation_id,origin.grant_id)=
             (parent.id,source.id,source.started_with_readiness_evaluation_id,request.source_grant_id)
        JOIN execution.worker_run_grants grant_row
          ON (grant_row.organization_id,grant_row.project_id,grant_row.worker_run_id,grant_row.id)=
             (source.organization_id,source.project_id,source.id,request.source_grant_id)
        WHERE (cancel.event_id,parent.operation_id,parent.workflow_id,parent.workflow_run_id,parent.namespace)=
              (:event,:operation,:workflow,:workflow_run,:namespace)
          AND (parent.workflow_type,parent.workflow_contract_version,parent.task_queue)=(:workflow_type,:major,:queue)
          AND parent.start_admitted AND (parent.revoked_at IS NULL OR (:include_settled AND source.status='CANCELLED')
                                  OR (:confirmed AND source.status IN ('FAILED','TIMED_OUT')))
          AND (source.workflow_id,source.workflow_run_id)=(parent.workflow_id,parent.workflow_run_id::text)
          AND (successor.workflow_id,successor.workflow_run_id)=(parent.workflow_id,parent.workflow_run_id::text)
          AND (binding.run_purpose,request.request_type,decision.outcome)=('HANDOFF','HANDOFF','APPROVE')
          AND (binding.handoff_disposition_ref,decision.handoff_disposition_ref)=(decision.id,decision.id)
          AND (decision.approved_child_run_id,successor.started_with_readiness_evaluation_id)=
              (binding.child_worker_run_id,binding.child_evaluation_id)
          AND grant_row.revoked_at IS NOT NULL
          AND (source.status='CANCEL_REQUESTED' OR (:confirmed AND source.status IN ('FAILED','TIMED_OUT')) OR (
              :include_settled AND source.status='CANCELLED' AND EXISTS (
                  SELECT 1 FROM agents.worker_run_events settled
                  WHERE settled.worker_run_id=source.id AND settled.causation_id=cancel.event_id
                    AND (settled.event_type,settled.from_status,settled.to_status)=
                        ('worker_run.cancelled','CANCEL_REQUESTED','CANCELLED')
              )
          ))
          AND (cancel.event_type,cancel.reason_code,cancel.from_status,cancel.to_status)=
              ('worker_run.cancel_requested',:reason,'RUNNING','CANCEL_REQUESTED')
          AND (cancel.data->>'requestedBy',cancel.data->>'cancelReasonCode')=(parent.id::text,:reason)
          AND (started.event_type,started.from_status,started.to_status,started.correlation_id)=
              ('worker_run.started','WAITING_FOR_GATE','RUNNING',cancel.correlation_id)
          AND (started.data->>'workflowId',started.data->>'workflowRunId',started.data->>'startedWithReadinessEvaluationId')=
              (parent.workflow_id,parent.workflow_run_id::text,binding.child_evaluation_id::text)
    """), {
        "event": event_id, "operation": operation_id, "workflow": workflow_id_for(operation_id),
        "workflow_run": workflow_run_id, "namespace": namespace, "reason": HANDOFF_CANCEL_REASON, "include_settled": include_settled, "confirmed": confirmed,
        "workflow_type": PLAN_EXECUTION_WORKFLOW, "major": PLAN_WORKFLOW_CONTRACT_VERSION, "queue": MANAGER_TASK_QUEUE,
    })).one_or_none()
    if target is None:
        return None
    return HandoffCancellationTarget(target.worker_run_id, target.dispatch_id, target.correlation_id, target.status != "CANCEL_REQUESTED")


async def publish_handoff_cancellation(
    factory: async_sessionmaker[AsyncSession], canceller: AssignedPlanHandoffCanceller, *,
    organization_id: UUID, project_id: UUID, event_id: UUID, operation_id: UUID, workflow_run_id: UUID,
) -> bool:
    """Signal outside the transaction. Only an already settled outcome returns success."""
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        target = await resolve_handoff_cancellation(
            uow.session, event_id=event_id, operation_id=operation_id, workflow_run_id=workflow_run_id, namespace=canceller.namespace,
            include_settled=True,
        )
    if target is None:
        return False
    if not target.settled:
        await canceller.signal(
            operation_id, workflow_run_id, PlanHandoffCancellation(str(event_id), str(target.dispatch_id), str(target.worker_run_id)),
        )
    return target.settled


async def confirm_handoff_source_stopped(
    factory: async_sessionmaker[AsyncSession], *,
    organization_id: UUID, project_id: UUID, event_id: UUID, operation_id: UUID, workflow_run_id: UUID, namespace: str,
) -> bool:
    """Called only when the signed lease authorizer found a trusted native history receipt."""
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        target = await resolve_handoff_cancellation(
            uow.session, event_id=event_id, operation_id=operation_id, workflow_run_id=workflow_run_id,
            namespace=namespace, include_settled=True, confirmed=True,
        )
        if target is None or target.settled:
            return target is not None
        await uow.session.execute(text("SELECT id FROM agents.worker_runs WHERE id=:id FOR UPDATE"), {"id": target.worker_run_id})
        target = await resolve_handoff_cancellation(
            uow.session, event_id=event_id, operation_id=operation_id, workflow_run_id=workflow_run_id,
            namespace=namespace, include_settled=True, confirmed=True,
        )
        if target is None or target.settled:
            return target is not None
        runs = WorkerRunRepository(uow.session)
        source = await runs.get(target.worker_run_id)
        if source is None or source.status != "CANCEL_REQUESTED":
            return False
        await runs.transition(source, "CANCELLED", EventSpec(
            "worker_run.cancelled", 1, "SYSTEM", target.correlation_id, (DOMAIN_DESTINATION,),
            {"cancellationOutcome": "CANCELLED", "sideEffectRefs": []}, causation_id=event_id,
            from_status="CANCEL_REQUESTED", to_status="CANCELLED",
        ))
        await SqlAuditWriter(uow.session).write(AuditRecord(
            action="WORKER_RUN_HANDOFF_SOURCE_CANCELLED", outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
            resource_type="WORKER_RUN", resource_id=str(target.worker_run_id), organization_id=str(organization_id),
            project_id=str(project_id), request_id=str(target.correlation_id), details={"cancellationEventId": str(event_id)},
        ))
        return True
