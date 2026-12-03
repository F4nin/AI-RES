"""Project successful Plan v2 completion from accepted Task facts."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.worker_coordination import cancel_unstarted_handoff_candidate
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.iam.platform_credentials import PlatformAction
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.rules.types import canonical_hash
from ai_res.modules.tasks.plan_versions import PlanSnapshot
from ai_res.platform.ports import AuditOutcome, AuditRecord


async def reconciled_rework_lineage(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, operation_id: UUID, task_id: UUID,
    run_id: UUID, assignment_id: UUID, workflow_run_id: UUID, qa_review_id: UUID,
) -> tuple[list[UUID], list[UUID]] | None:
    """Prove every superseded attempt and its accepted independent QA finding."""
    rows = (await session.execute(text("""
        WITH RECURSIVE attempts(id,parent_id,attempt_number,review_id,expected_outcome) AS (
            SELECT leaf.id,leaf.derived_from_worker_run_id,leaf.attempt_number,CAST(:review AS uuid),'PASS'::text
            FROM agents.worker_runs leaf
            WHERE (leaf.organization_id,leaf.project_id,leaf.operation_id,leaf.task_id,leaf.id)=
                (:org,:project,:operation,:task,:run)
              AND leaf.status='COMPLETED' AND leaf.derivation_reason='REWORK'
            UNION ALL
            SELECT parent.id,parent.derived_from_worker_run_id,parent.attempt_number,opinion.qa_review_id,'FAIL'
            FROM attempts child
            JOIN agents.worker_runs parent ON (parent.organization_id,parent.project_id,parent.operation_id,parent.task_id,parent.id)=
                (:org,:project,:operation,:task,child.parent_id)
            JOIN agents.worker_run_events event ON (event.worker_run_id,event.aggregate_sequence,event.aggregate_version)=
                (parent.id,parent.last_event_sequence,parent.row_version)
            JOIN governance.manager_worker_result_decisions opinion ON (opinion.organization_id,opinion.project_id,
                opinion.operation_id,opinion.assignment_id,opinion.workflow_run_id,opinion.worker_run_id,opinion.id,
                opinion.context_package_version_id)=
                (:org,:project,:operation,:assignment,:workflow,parent.id,event.causation_id,parent.context_package_version_id)
            JOIN governance.worker_result_verifications verified ON (verified.organization_id,verified.project_id,
                verified.source_worker_run_id,verified.source_result_id,verified.id,verified.review_id)=
                (:org,:project,parent.id,opinion.worker_result_id,opinion.verification_id,opinion.qa_review_id)
            WHERE parent.attempt_number<child.attempt_number AND parent.status='REWORK_REQUIRED'
              AND execution.matches_primary_worker_lineage(:org,:project,child.id,parent.id)
              AND (event.actor_type,event.actor_id)=('MANAGER',:assignment)
              AND event.data->>'reviewId'=opinion.qa_review_id::text
              AND parent.result_ref->>'id'=opinion.worker_result_id::text
              AND opinion.decision->>'outcome'='REQUIRE_REWORK'
              AND opinion.qa_outcome='FAIL' AND verified.qa_outcome='FAIL'
              AND NOT opinion.human_approval_required AND NOT opinion.escalation_required
              AND NOT verified.human_approval_required AND NOT verified.escalation_required
        )
        SELECT attempt.id,attempt.parent_id,
               attempt.parent_id IS NULL AND execution.matches_primary_worker_lineage(:org,:project,attempt.id,NULL) AS root,
               qa.id AS qa_id
        FROM attempts attempt
        JOIN agents.worker_runs author ON (author.organization_id,author.project_id,author.operation_id,author.task_id,author.id)=
            (:org,:project,:operation,:task,attempt.id)
        JOIN governance.worker_result_reviews review ON (review.organization_id,review.project_id,review.id,review.source_worker_run_id)=
            (:org,:project,attempt.review_id,attempt.id) AND author.result_ref->>'id'=review.source_result_id::text
        JOIN agents.worker_runs qa ON (qa.organization_id,qa.project_id,qa.operation_id,qa.task_id,qa.id,qa.derived_from_worker_run_id)=
            (:org,:project,:operation,:task,review.reviewer_worker_run_id,attempt.id)
        JOIN agents.worker_run_events completed ON (completed.worker_run_id,completed.aggregate_sequence,completed.aggregate_version)=
            (qa.id,qa.last_event_sequence,qa.row_version)
        JOIN governance.manager_qa_result_decisions opinion ON (opinion.organization_id,opinion.project_id,
            opinion.operation_id,opinion.assignment_id,opinion.workflow_run_id,opinion.worker_run_id,opinion.id,opinion.review_id,
            opinion.context_package_version_id,opinion.readiness_evaluation_id)=
            (:org,:project,:operation,:assignment,:workflow,qa.id,completed.causation_id,review.id,
             qa.context_package_version_id,qa.started_with_readiness_evaluation_id)
        JOIN governance.worker_review_findings finding ON (finding.organization_id,finding.project_id,finding.review_id,
            finding.reviewer_worker_run_id,finding.reviewer_result_id,finding.readiness_evaluation_id)=
            (:org,:project,review.id,qa.id,opinion.worker_result_id,opinion.readiness_evaluation_id)
        WHERE finding.outcome=attempt.expected_outcome
          AND qa.derivation_reason='INDEPENDENT_REVIEW' AND qa.status='COMPLETED'
          AND qa.result_ref->>'id'=opinion.worker_result_id::text
          AND (completed.event_type,completed.schema_version,completed.actor_type,completed.actor_id,completed.to_status)=
              ('worker_run.completed',1,'MANAGER',:assignment,'COMPLETED')
          AND opinion.decision->>'outcome'='ACCEPT_FOR_ORCHESTRATION'
        ORDER BY attempt.attempt_number DESC
    """), {"org": organization_id, "project": project_id, "operation": operation_id, "task": task_id, "run": run_id,
           "assignment": assignment_id, "workflow": workflow_run_id, "review": qa_review_id})).all()
    if (len(rows) < 2 or rows[0].id != run_id or not rows[-1].root
            or any(child.parent_id != parent.id for child, parent in zip(rows, rows[1:], strict=False))):
        return None
    return [row.id for row in rows[1:]], [row.qa_id for row in rows]


async def retire_unstarted_handoff_reservations(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, operation_id: UUID,
    source_id: UUID, rework_ancestors: list[UUID], source_completion_event_id: UUID,
    task_id: UUID, assignment_id: UUID, policy_version: str,
) -> None:
    """Reconcile denied or superseded reservations under the accepted Task locks."""
    candidates = (await session.execute(text("""
        SELECT child.id,request.id AS request_id,request.source_worker_run_id,request.correlation_id,
               policy.effect,
               coalesce(policy.decision_event_id,CAST(:completed AS uuid)) AS cause
        FROM agents.worker_coordination_requests request
        JOIN agents.worker_coordination_manager_decisions manager
            ON (manager.organization_id,manager.project_id,manager.source_worker_run_id,manager.request_id)=
               (request.organization_id,request.project_id,request.source_worker_run_id,request.id)
        LEFT JOIN agents.worker_coordination_policy_decisions policy
            ON (policy.organization_id,policy.project_id,policy.source_worker_run_id,policy.request_id,policy.manager_decision_id,policy.manager_outcome)=
               (manager.organization_id,manager.project_id,manager.source_worker_run_id,manager.request_id,manager.id,manager.outcome)
        JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.id)=
            (manager.organization_id,manager.project_id,manager.approved_child_run_id)
        WHERE (request.organization_id,request.project_id,request.task_id)=(:org,:project,:task)
          AND request.source_worker_run_id=ANY(CAST(:sources AS uuid[]))
          AND (child.operation_id,child.task_id)=(:operation,:task) AND child.id<>request.source_worker_run_id
          AND (request.request_type,manager.outcome,manager.manager_id,manager.handoff_disposition_ref)=
              ('HANDOFF','APPROVE',:assignment,manager.id)
          AND ((policy.effect='DENY' AND policy.decision_event_id IS NOT NULL)
               OR (policy.id IS NULL AND request.source_worker_run_id=:source))
          AND child.status IN ('WAITING_FOR_GATE','QUEUED')
          AND NOT EXISTS (
              SELECT 1 FROM agents.worker_coordination_manager_decisions other
              WHERE (other.organization_id,other.project_id,other.approved_child_run_id)=(child.organization_id,child.project_id,child.id)
                AND other.id<>manager.id
          )
        ORDER BY child.id
    """), {"org": organization_id, "project": project_id, "operation": operation_id,
           "sources": [source_id, *rework_ancestors], "source": source_id, "completed": source_completion_event_id,
           "task": task_id, "assignment": assignment_id})).all()
    for candidate in candidates:
        cancelled = await cancel_unstarted_handoff_candidate(
            session, organization_id=organization_id, project_id=project_id, operation_id=operation_id,
            child_id=candidate.id, correlation_id=candidate.correlation_id, cause=candidate.cause,
        )
        if cancelled is not None:
            policy_denied = candidate.effect == "DENY"
            await SqlAuditWriter(session).write(AuditRecord(
                action=("WORKER_COORDINATION_DENIED_HANDOFF_RECONCILED" if policy_denied else "WORKER_COORDINATION_HANDOFF_SOURCE_COMPLETED"),
                outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
                organization_id=str(organization_id), project_id=str(project_id),
                resource_type="WORKER_RUN", resource_id=str(candidate.id),
                request_id=str(candidate.correlation_id), policy_version=policy_version,
                details={"coordinationRequestId": str(candidate.request_id), "sourceWorkerRunId": str(candidate.source_worker_run_id),
                         "policyDecisionEventId" if policy_denied else "sourceCompletedEventId": str(candidate.cause),
                         "candidateCancelledEventId": str(cancelled)},
            ))


async def reconciled_handoff_reservations(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, operation_id: UUID, assignment_id: UUID,
) -> dict[tuple[UUID, UUID], UUID]:
    """Return exact request and child IDs whose causal retirement is proven."""
    rows = (await session.execute(text("""
        SELECT request.source_worker_run_id,request.id,child.id FROM agents.worker_runs child
        JOIN agents.worker_run_events cancelled
            ON (cancelled.worker_run_id,cancelled.aggregate_sequence,cancelled.aggregate_version)=
               (child.id,child.last_event_sequence,child.row_version)
        JOIN agents.worker_coordination_manager_decisions manager
            ON (manager.organization_id,manager.project_id,manager.approved_child_run_id)=
               (child.organization_id,child.project_id,child.id)
        JOIN agents.worker_coordination_requests request
            ON (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
               (manager.organization_id,manager.project_id,manager.source_worker_run_id,manager.request_id)
        LEFT JOIN agents.worker_coordination_policy_decisions policy
            ON (policy.organization_id,policy.project_id,policy.source_worker_run_id,policy.request_id,policy.manager_decision_id,policy.manager_outcome)=
               (manager.organization_id,manager.project_id,manager.source_worker_run_id,manager.request_id,manager.id,manager.outcome)
        JOIN agents.worker_runs source
            ON (source.organization_id,source.project_id,source.operation_id,source.task_id,source.id)=
               (child.organization_id,child.project_id,child.operation_id,child.task_id,request.source_worker_run_id)
        WHERE (child.organization_id,child.project_id,child.operation_id)=(:org,:project,:operation)
          AND child.status='CANCELLED' AND child.started_at IS NULL AND child.started_with_readiness_evaluation_id IS NULL
          AND child.derived_from_worker_run_id IS NULL AND child.derivation_reason IS NULL
          AND (cancelled.event_type,cancelled.schema_version,cancelled.actor_type,cancelled.to_status)=('worker_run.cancelled',1,'SYSTEM','CANCELLED')
          AND cancelled.from_status IN ('WAITING_FOR_GATE','QUEUED')
          AND (manager.approved_child_run_id,manager.handoff_disposition_ref,manager.outcome)=(child.id,manager.id,'APPROVE')
          AND manager.manager_id=:assignment
          AND (request.request_type,request.task_id)=('HANDOFF',child.task_id)
          AND ((policy.effect,policy.decision_event_id)=('DENY',cancelled.causation_id)
              OR (policy.id IS NULL AND EXISTS (
                  SELECT 1 FROM agents.worker_run_events completed
                  JOIN governance.manager_worker_result_decisions opinion ON (opinion.organization_id,opinion.project_id,opinion.operation_id,
                      opinion.assignment_id,opinion.worker_run_id,opinion.id)=
                      (source.organization_id,source.project_id,source.operation_id,:assignment,source.id,completed.causation_id)
                  WHERE (completed.worker_run_id,completed.event_id,completed.aggregate_sequence,completed.aggregate_version)=
                      (source.id,cancelled.causation_id,source.last_event_sequence,source.row_version)
                    AND (completed.event_type,completed.schema_version,completed.actor_type,completed.actor_id,completed.to_status,source.status)=
                      ('worker_run.completed',1,'MANAGER',:assignment,'COMPLETED','COMPLETED')
                    AND source.result_ref->>'id'=opinion.worker_result_id::text
                    AND opinion.decision->>'outcome'='ACCEPT_FOR_ORCHESTRATION' AND opinion.verification_status='VERIFIED'
                    AND NOT opinion.human_approval_required AND NOT opinion.escalation_required
              )))
          AND NOT EXISTS (
              SELECT 1 FROM agents.worker_coordination_manager_decisions other
              WHERE (other.organization_id,other.project_id,other.approved_child_run_id)=(child.organization_id,child.project_id,child.id)
                AND other.id<>manager.id
          )
          AND NOT EXISTS (SELECT 1 FROM execution.worker_run_grants g WHERE g.worker_run_id=child.id AND g.revoked_at IS NULL)
          AND NOT EXISTS (SELECT 1 FROM platform.worker_dispatch_assignments d WHERE d.worker_run_id=child.id)
          AND NOT EXISTS (SELECT 1 FROM agents.worker_coordination_executions e WHERE e.child_worker_run_id=child.id)
    """), {"org": organization_id, "project": project_id, "operation": operation_id, "assignment": assignment_id})).tuples().all()
    return {(source_id, request_id): child_id for source_id, request_id, child_id in rows}


async def complete_plan_operation(
    session: AsyncSession, *, operation_id: UUID, assignment_id: UUID, task_event_id: UUID, correlation_id: UUID, policy_version: str,
) -> None:
    """Called inside the locked, Policy-authorized Task completion transaction."""
    operations = OperationRepository(session)
    operation = await operations.get(operation_id)
    if operation is None or operation.operation_type != "PLAN_EXECUTION" or operation.status != "RUNNING":
        return
    params = {"org": operation.organization_id, "project": operation.project_id, "operation": operation_id,
              "assignment": assignment_id, "action": PlatformAction.RECORD_QA_RESULT_REVIEW.value}
    plan = (await session.execute(text("""
        SELECT version.snapshot,version.content_hash,plan.epic_id,decision.approved_items
        FROM work.plan_executions execution
        JOIN work.plan_versions version ON (version.organization_id,version.project_id,version.id)=
            (execution.organization_id,execution.project_id,execution.plan_version_id)
        JOIN work.plans plan ON (plan.organization_id,plan.project_id,plan.id,plan.last_version)=
            (version.organization_id,version.project_id,version.plan_id,version.version_number)
        JOIN governance.plan_version_decisions decision ON (decision.organization_id,decision.project_id,decision.id,
            decision.plan_version_id,decision.content_hash)=(version.organization_id,version.project_id,execution.decision_id,version.id,version.content_hash)
        JOIN operations.operations operation ON operation.id=execution.operation_id
        JOIN platform.operation_execution_assignments assignment ON (assignment.organization_id,assignment.project_id,assignment.operation_id)=
            (execution.organization_id,execution.project_id,execution.operation_id)
        WHERE (execution.organization_id,execution.project_id,execution.operation_id,assignment.id)=(:org,:project,:operation,:assignment)
          AND assignment.start_admitted AND assignment.revoked_at IS NULL AND assignment.workflow_run_id IS NOT NULL
          AND assignment.workflow_type='PlanExecutionWorkflow' AND assignment.workflow_contract_version=2
          AND :action=ANY(assignment.allowed_actions) AND decision.decision='APPROVE'
          AND EXISTS (SELECT 1 FROM work.plan_version_events approved
              WHERE approved.plan_version_id=version.id AND approved.actor_id=decision.approver_id
                AND (approved.event_type,approved.schema_version,approved.actor_type)=('plan.version.approved',1,'USER'))
          AND operation.completion_policy_version='plan-approved-items/1'
          AND operation.completion_policy_snapshot=jsonb_build_object('requiredPlanItems',to_jsonb(decision.approved_items))
          AND NOT EXISTS (SELECT 1 FROM operations.operations child WHERE child.parent_operation_id=operation.id)
        FOR SHARE OF plan
    """), params)).one_or_none()
    if plan is None or canonical_hash(plan.snapshot) != bytes(plan.content_hash).hex():
        return
    try:
        snapshot = PlanSnapshot.model_validate(plan.snapshot)
        approved = frozenset(plan.approved_items)
        snapshot.graph().validate_approval(approved)
    except ValueError:
        return

    # Read all Tasks, including unmapped ones. Only the current, causally
    # accepted Task transition establishes completion of a required item.
    tasks = (await session.execute(text("""
        SELECT mapped.item_id,task.id,task.epic_id,task.title,task.description,task.task_type,task.acceptance_criteria,
               proven.event_id,proven.run_id,proven.rework_parent_id,proven.workflow_run_id,proven.qa_review_id
        FROM work.tasks task
        LEFT JOIN work.plan_item_tasks mapped ON (mapped.organization_id,mapped.project_id,mapped.operation_id,mapped.task_id)=
            (task.organization_id,task.project_id,task.operation_id,task.id)
        LEFT JOIN LATERAL (
            SELECT done.event_id,run.id AS run_id,run.derived_from_worker_run_id AS rework_parent_id,
                   opinion.workflow_run_id,opinion.qa_review_id
            FROM work.task_events done
            JOIN agents.worker_run_events cause ON cause.event_id=done.causation_id
            JOIN agents.worker_runs run ON (run.organization_id,run.project_id,run.operation_id,run.task_id,run.id)=
                (task.organization_id,task.project_id,task.operation_id,task.id,cause.worker_run_id)
            JOIN governance.manager_worker_result_decisions opinion ON (opinion.organization_id,opinion.project_id,
                opinion.operation_id,opinion.assignment_id,opinion.worker_run_id,opinion.id)=
                (run.organization_id,run.project_id,run.operation_id,:assignment,run.id,cause.causation_id)
            WHERE done.task_id=task.id AND done.aggregate_sequence=task.last_event_sequence AND done.aggregate_version=task.row_version
              AND (done.event_type,done.schema_version,done.actor_type,done.from_status,done.to_status)=
                   ('task.completed',1,'SYSTEM','REVIEW_PENDING','COMPLETED')
              AND (cause.event_type,cause.schema_version,cause.actor_type,cause.actor_id,cause.to_status)=
                   ('worker_run.completed',1,'MANAGER',:assignment,'COMPLETED')
              AND (run.status,run.last_event_sequence,run.row_version)=('COMPLETED',cause.aggregate_sequence,cause.aggregate_version)
              AND run.result_ref->>'id'=opinion.worker_result_id::text
              AND opinion.decision->>'outcome'='ACCEPT_FOR_ORCHESTRATION' AND opinion.verification_status='VERIFIED'
              AND NOT opinion.human_approval_required AND NOT opinion.escalation_required
        ) proven ON task.status='COMPLETED'
        WHERE (task.organization_id,task.project_id,task.operation_id)=(:org,:project,:operation)
        ORDER BY task.id FOR SHARE OF task
    """), params)).all()
    mapped = {task.item_id: task for task in tasks}
    if len(tasks) != len(approved) or mapped.keys() != approved or task_event_id not in {task.event_id for task in tasks}:
        return

    # A rework predecessor is terminal evidence of the accepted Task lineage.
    # Every other non-completed Run still prevents Operation completion.
    rework_parents: list[UUID] = []
    for task in tasks:
        if task.rework_parent_id is None:
            continue
        lineage = await reconciled_rework_lineage(
            session, organization_id=operation.organization_id, project_id=operation.project_id, operation_id=operation_id,
            task_id=task.id, run_id=task.run_id, assignment_id=assignment_id,
            workflow_run_id=task.workflow_run_id, qa_review_id=task.qa_review_id,
        )
        if lineage is None:
            return
        rework_parents.extend(lineage[0])
    # A HANDOFF successor that closed its Task took over all remaining work: its stopped source and the candidates
    # retired at its first start are terminal and hold no authority, so they do not keep the Operation open.
    handoff = (await session.execute(text("""
        SELECT e.parent_worker_run_id AS source_id,child.task_id,
               EXISTS (
                   SELECT 1 FROM agents.worker_coordination_executions other
                   JOIN agents.worker_runs other_child ON (other_child.organization_id,other_child.project_id,other_child.id)=
                       (other.organization_id,other.project_id,other.child_worker_run_id)
                   WHERE (other.organization_id,other.project_id,other_child.operation_id,other_child.task_id)=
                         (e.organization_id,e.project_id,child.operation_id,child.task_id)
                     AND other.run_purpose='HANDOFF' AND other.child_worker_run_id<>child.id
                     AND (other.child_worker_run_id=parent.id OR other.parent_worker_run_id=child.id
                          OR (other_child.started_at IS NOT NULL AND other_child.started_with_readiness_evaluation_id=other.child_evaluation_id))
               ) AS conflicting
        FROM agents.worker_coordination_executions e
        JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.id)=
            (e.organization_id,e.project_id,e.child_worker_run_id)
        JOIN agents.worker_runs parent ON (parent.organization_id,parent.project_id,parent.id)=
            (e.organization_id,e.project_id,e.parent_worker_run_id)
        WHERE (e.organization_id,e.project_id,child.operation_id)=(:org,:project,:operation)
          AND e.run_purpose='HANDOFF' AND child.status='COMPLETED' AND parent.status='CANCELLED'
          AND e.child_worker_run_id=ANY(CAST(:proven AS uuid[]))
          AND (parent.operation_id,parent.task_id)=(child.operation_id,child.task_id)
    """), params | {"proven": [task.run_id for task in tasks if task.run_id is not None]})).all()
    if any(row.conflicting for row in handoff):
        return
    retired = await reconciled_handoff_reservations(
        session, organization_id=operation.organization_id, project_id=operation.project_id, operation_id=operation_id,
        assignment_id=assignment_id,
    )
    if await session.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM agents.worker_runs run
            WHERE (run.organization_id,run.project_id,run.operation_id)=(:org,:project,:operation)
              AND run.status<>'COMPLETED'
              AND NOT (run.status='REWORK_REQUIRED' AND run.id=ANY(CAST(:rework_parents AS uuid[])))
              AND NOT (run.status='CANCELLED' AND (run.id=ANY(CAST(:handoff_sources AS uuid[]))
                   OR (run.started_at IS NULL AND run.task_id=ANY(CAST(:handoff_tasks AS uuid[]))))))
    """), params | {"rework_parents": rework_parents, "handoff_sources": [row.source_id for row in handoff] + list(retired.values()),
                    "handoff_tasks": [row.task_id for row in handoff]}):
        return

    dependencies: dict[UUID, set[UUID]] = {}
    edges = (await session.execute(text("""
        SELECT dependency.task_id,dependency.depends_on_task_id
        FROM work.task_dependencies dependency
        JOIN work.tasks task ON (task.organization_id,task.project_id,task.id)=
            (dependency.organization_id,dependency.project_id,dependency.task_id)
        WHERE (task.organization_id,task.project_id,task.operation_id)=(:org,:project,:operation)
    """), params)).all()
    for task_id, predecessor_id in edges:
        dependencies.setdefault(task_id, set()).add(predecessor_id)
    for item in snapshot.items:
        if item.id not in approved:
            continue
        task = mapped[item.id]
        if (task.event_id is None or (task.epic_id, task.title, task.description, task.task_type, task.acceptance_criteria)
                != (plan.epic_id, item.title, item.description, item.task_type, list(item.acceptance_criteria))
                or dependencies.get(task.id, set()) != {mapped[predecessor].id for predecessor in item.predecessors}):
            return

    await operations.transition(operation, "SUCCEEDED", EventSpec(
        "operation.succeeded", 1, "SYSTEM", correlation_id, (DOMAIN_DESTINATION,),
        causation_id=task_event_id, from_status="RUNNING", to_status="SUCCEEDED",
    ))
    await SqlAuditWriter(session).write(AuditRecord(
        action="PLAN_OPERATION_SUCCEEDED", outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
        resource_type="OPERATION", resource_id=str(operation_id), organization_id=str(operation.organization_id),
        project_id=str(operation.project_id), request_id=str(correlation_id), policy_version=policy_version,
        details={"completedTaskCount": len(tasks)},
    ))
