"""Record the source-side transfer in the transaction that confirms a HANDOFF start."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.events.aggregate_events import AppendedEvent, EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION, EventRef
from ai_res.modules.worker_runs.repository import WorkerRunRepository, WorkerRunRow
from ai_res.orchestration.contracts import (
    EXECUTION_ASSIGNMENT_REF,
    HANDOFF_CANCEL_DESTINATION,
    MANAGER_TASK_QUEUE,
    PLAN_EXECUTION_WORKFLOW,
    PLAN_WORKFLOW_CONTRACT_VERSION,
)
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.ports import AuditOutcome, AuditRecord
from ai_res.platform.problems import ErrorCode, ProblemError

HANDOFF_CANCEL_REASON = "HANDOFF_SUCCESSOR_STARTED"
WORKER_DISPATCH_ASSIGNMENT_REF = "WORKER_DISPATCH_ASSIGNMENT"


async def confirm_handoff_execution(
    session: AsyncSession, successor: WorkerRunRow, dispatch: WorkerDispatch, start: EventSpec, *,
    workflow_id: str, workflow_run_id: UUID,
) -> None:
    """Confirm the revalidated start and retire its exact source in the same savepoint."""
    if (successor.id, successor.operation_id, successor.status) != (dispatch.worker_run_id, dispatch.operation_id, "WAITING_FOR_GATE"):
        raise ProblemError(ErrorCode.ACCESS_DENIED, "Current HANDOFF transfer authority required.")
    async with session.begin_nested():
        started = await WorkerRunRepository(session).confirm_first_execution(
            successor, dispatch.readiness_evaluation_id, start, workflow_id=workflow_id, workflow_run_id=workflow_run_id,
        )
        await _retire_source(session, successor, dispatch, started)


async def _retire_source(
    session: AsyncSession, successor: WorkerRunRow, dispatch: WorkerDispatch, started: AppendedEvent,
) -> None:
    denied = ProblemError(ErrorCode.ACCESS_DENIED, "Current HANDOFF transfer authority required.")
    scope = {
        "org": successor.organization_id, "project": successor.project_id, "operation": successor.operation_id,
        "child": successor.id, "task": successor.task_id, "evaluation": dispatch.readiness_evaluation_id,
        "grant": dispatch.run_grant_id, "assignment": dispatch.assignment_id, "started": started.event_id,
        "version": started.row_version, "sequence": started.aggregate_sequence, "workflow_type": PLAN_EXECUTION_WORKFLOW,
        "major": PLAN_WORKFLOW_CONTRACT_VERSION, "queue": MANAGER_TASK_QUEUE,
    }
    target = (await session.execute(text("""
        SELECT source.id AS source_id, source_dispatch.id AS source_dispatch_id,
               parent.id AS assignment_id, parent.workflow_run_id, manager.id AS decision_id,
               event.correlation_id,request.source_grant_id
        FROM agents.worker_coordination_executions b
        JOIN agents.worker_coordination_requests request
          ON (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
             (b.organization_id,b.project_id,b.parent_worker_run_id,b.coordination_request_id)
        JOIN agents.worker_coordination_manager_decisions manager ON manager.id=b.manager_decision_id
        JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id)=
             (b.organization_id,b.project_id,b.parent_worker_run_id)
        JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.id)=
             (b.organization_id,b.project_id,b.child_worker_run_id)
        JOIN agents.worker_run_events event ON (event.worker_run_id,event.event_id)=(child.id,:started)
        JOIN platform.worker_dispatch_assignments child_dispatch ON
             (child_dispatch.id,child_dispatch.worker_run_id,child_dispatch.evaluation_id,child_dispatch.grant_id)=
             (:assignment,child.id,b.child_evaluation_id,b.child_grant_id)
        JOIN platform.operation_execution_assignments parent ON
             (parent.organization_id,parent.project_id,parent.operation_id,parent.id)=
             (source.organization_id,source.project_id,source.operation_id,child_dispatch.operation_assignment_id)
        JOIN platform.worker_dispatch_assignments source_dispatch ON
             (source_dispatch.operation_assignment_id,source_dispatch.worker_run_id,source_dispatch.evaluation_id,source_dispatch.grant_id)=
             (parent.id,source.id,source.started_with_readiness_evaluation_id,request.source_grant_id)
        JOIN operations.operations operation ON (operation.organization_id,operation.project_id,operation.id)=
             (child.organization_id,child.project_id,child.operation_id)
        WHERE (b.organization_id,b.project_id,b.child_worker_run_id,b.child_evaluation_id,b.child_grant_id)=
              (:org,:project,:child,:evaluation,:grant)
          AND (b.run_purpose,manager.outcome,b.handoff_disposition_ref,manager.handoff_disposition_ref)=
              ('HANDOFF','APPROVE',manager.id,manager.id)
          AND (parent.workflow_type,parent.workflow_contract_version,parent.task_queue)=(:workflow_type,:major,:queue)
          AND parent.start_admitted AND parent.revoked_at IS NULL AND manager.manager_id=parent.id
          AND parent.allowed_actions @> ARRAY[
              'manager.record_coordination_decision','plan.read_worker_readiness_input','plan.record_worker_readiness']
          AND parent.workflow_id='operation-'||parent.operation_id::text AND parent.workflow_run_id IS NOT NULL
          AND (operation.id,operation.operation_type,operation.status)=(:operation,'PLAN_EXECUTION','RUNNING')
          AND (source.operation_id,source.task_id,source.workflow_id,source.workflow_run_id)=
              (:operation,:task,parent.workflow_id,parent.workflow_run_id::text)
          AND (child.operation_id,child.task_id,child.workflow_id,child.workflow_run_id)=
              (:operation,:task,parent.workflow_id,parent.workflow_run_id::text)
          AND child.status='RUNNING' AND child.started_with_readiness_evaluation_id=:evaluation
          AND (child.row_version,child.last_event_sequence)=(event.aggregate_version,event.aggregate_sequence)
          AND (event.aggregate_version,event.aggregate_sequence,event.event_type,event.from_status,event.to_status)=
              (:version,:sequence,'worker_run.started','WAITING_FOR_GATE','RUNNING')
          AND source.status='RUNNING' AND source.started_at IS NOT NULL
          AND (source.deadline_at IS NULL OR source.deadline_at>clock_timestamp())
          AND b.policy_expires_at>clock_timestamp()
          AND b.child_lease_id::text=current_setting('app.revalidated_worker_dispatch_lease',true)
          AND child_dispatch.id::text=current_setting('app.worker_start_assignment',true)
        FOR NO KEY UPDATE OF source
    """), scope)).one_or_none()
    if target is None:
        raise denied

    # The first-start transaction already holds the Operation and exact source Run.
    # Revoke every still-live grant for this source, including the exact grant used
    # by the saved request. Status and cancellation delivery are written below.
    revoked = (await session.scalars(text("""
        UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp()
        WHERE (organization_id,project_id,worker_run_id)=(:org,:project,:source)
          AND revoked_at IS NULL AND expires_at>clock_timestamp()
        RETURNING id
    """), {"org": successor.organization_id, "project": successor.project_id, "source": target.source_id})).all()
    if target.source_grant_id not in revoked:
        raise denied

    runs = WorkerRunRepository(session)
    source = await runs.get(target.source_id)
    if source is None or source.status != "RUNNING":
        raise denied
    event = await runs.transition(source, "CANCEL_REQUESTED", EventSpec(
        "worker_run.cancel_requested", 1, "SYSTEM", target.correlation_id, (DOMAIN_DESTINATION, HANDOFF_CANCEL_DESTINATION),
        {"requestedBy": str(target.assignment_id), "cancelReasonCode": HANDOFF_CANCEL_REASON},
        causation_id=started.event_id, reason_code=HANDOFF_CANCEL_REASON, from_status="RUNNING", to_status="CANCEL_REQUESTED",
        refs=(
            EventRef(EXECUTION_ASSIGNMENT_REF, target.assignment_id, target.workflow_run_id),
            EventRef(WORKER_DISPATCH_ASSIGNMENT_REF, target.source_dispatch_id),
        ),
    ))
    await _retire_unstarted_candidates(session, successor, target.source_id, started, target.correlation_id)
    await SqlAuditWriter(session).write(AuditRecord(
        action="WORKER_RUN_HANDOFF_TRANSFERRED", outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
        resource_type="WORKER_RUN", resource_id=str(source.id), organization_id=str(source.organization_id),
        project_id=str(source.project_id), request_id=str(target.correlation_id),
        details={
            "successorWorkerRunId": str(successor.id), "handoffDecisionId": str(target.decision_id),
            "cancellationEventId": str(event.event_id), "successorStartEventId": str(started.event_id),
        },
    ))


async def _retire_unstarted_candidates(
    session: AsyncSession, successor: WorkerRunRow, source_id: UUID, started: AppendedEvent, correlation_id: UUID,
) -> None:
    """The successor owns all remaining work: other prepared, never-started Runs of this Task can no longer be selected.

    A candidate is only a prepared Run of the same Task and Operation (candidate selection binds no request to it), so
    every such Run is retired together with its live grants in the same first-start savepoint. Started Runs are untouched.
    """
    runs = WorkerRunRepository(session)
    retired = (await session.scalars(text("""
        SELECT w.id FROM agents.worker_runs w
        WHERE (w.organization_id,w.project_id,w.operation_id,w.task_id)=(:org,:project,:operation,:task)
          AND w.id NOT IN (:successor,:source) AND w.started_with_readiness_evaluation_id IS NULL AND w.started_at IS NULL
          AND w.status IN ('CREATED','PREPARING','WAITING_FOR_GATE','BLOCKED','QUEUED')
          -- Same shape as candidate selection: never an INDEPENDENT_QA reviewer or a REWORK/derived Run.
          AND w.derived_from_worker_run_id IS NULL AND w.derivation_reason IS NULL
          AND NOT EXISTS (
              SELECT 1 FROM governance.worker_result_reviews review
              WHERE (review.organization_id,review.project_id,review.reviewer_worker_run_id)=(w.organization_id,w.project_id,w.id))
          AND EXISTS (
              SELECT 1 FROM agents.worker_definition_versions candidate_version
              JOIN agents.worker_definitions candidate_definition ON candidate_definition.id=candidate_version.worker_definition_id
              JOIN agents.worker_definition_versions own_version ON own_version.id=:definition
              JOIN agents.worker_definitions own_definition ON own_definition.id=own_version.worker_definition_id
              WHERE candidate_version.id=w.worker_definition_version_id
                AND (candidate_version.output_schema_id,candidate_version.output_schema_version,candidate_definition.worker_role)=
                    (own_version.output_schema_id,own_version.output_schema_version,own_definition.worker_role))
        ORDER BY w.id FOR NO KEY UPDATE OF w
    """), {"org": successor.organization_id, "project": successor.project_id, "operation": successor.operation_id,
           "task": successor.task_id, "successor": successor.id, "source": source_id,
           "definition": successor.worker_definition_version_id})).all()
    for candidate_id in retired:
        candidate = await runs.get(candidate_id)
        if candidate is None:
            raise ProblemError(ErrorCode.ACCESS_DENIED, "Current HANDOFF transfer authority required.")
        await session.execute(text("""
            UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp()
            WHERE (organization_id,project_id,worker_run_id)=(:org,:project,:run) AND revoked_at IS NULL
        """), {"org": candidate.organization_id, "project": candidate.project_id, "run": candidate.id})
        await runs.transition(candidate, "CANCELLED", EventSpec(
            "worker_run.cancelled", 1, "SYSTEM", correlation_id, (DOMAIN_DESTINATION,),
            {"cancellationOutcome": "CANCELLED", "sideEffectRefs": []}, causation_id=started.event_id,
            reason_code=HANDOFF_CANCEL_REASON, from_status=candidate.status, to_status="CANCELLED",
        ))
        await SqlAuditWriter(session).write(AuditRecord(
            action="WORKER_RUN_HANDOFF_CANDIDATE_RETIRED", outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
            resource_type="WORKER_RUN", resource_id=str(candidate.id), organization_id=str(candidate.organization_id),
            project_id=str(candidate.project_id), request_id=str(correlation_id),
            details={"successorWorkerRunId": str(successor.id), "successorStartEventId": str(started.event_id)},
        ))
