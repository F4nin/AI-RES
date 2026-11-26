"""Prepare materialized tasks for the approved branches of an admitted Plan v2."""

import hashlib
from collections.abc import Mapping
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.plan_execution import PLAN_TASK_AGGREGATE
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.events.aggregate_events import AppendedEvent, EventSpec, append_event
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.iam.platform_credentials import PlatformAction
from ai_res.modules.operations.repository import OperationRepository, OperationRow
from ai_res.modules.tasks.plan_versions import PlanSnapshot
from ai_res.orchestration.contracts import PLAN_EXECUTION_WORKFLOW, PLAN_WORKFLOW_CONTRACT_VERSION
from ai_res.platform.ports import AuditOutcome, AuditRecord


async def prepare_plan_task_page(
    factory: async_sessionmaker[AsyncSession], org: UUID, project: UUID, *,
    namespace: str, page_size: int, after: UUID | None = None,
) -> UUID | None:
    """Advance one bounded page and return the last Operation for the next scan."""
    for _ in range(page_size):
        async with UnitOfWork(factory) as uow:
            await uow.with_tenant(org, project)
            session = uow.session
            binding = (await session.execute(text("""
                SELECT a.operation_id,a.correlation_id FROM platform.operation_execution_assignments a
                JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(a.organization_id,a.project_id,a.operation_id)
                WHERE (a.organization_id,a.project_id,a.namespace,a.workflow_type,a.workflow_contract_version)=
                    (:org,:project,:namespace,:workflow,:major)
                  AND a.start_admitted AND a.workflow_run_id IS NOT NULL AND a.revoked_at IS NULL
                  AND CAST(:actions AS text[]) <@ a.allowed_actions
                  AND o.operation_type='PLAN_EXECUTION' AND o.status IN ('RUNNING','WAITING_FOR_DEPENDENCY')
                  AND (CAST(:after AS uuid) IS NULL OR a.operation_id>:after)
                  AND EXISTS (SELECT 1 FROM work.tasks t WHERE t.operation_id=o.id AND t.status IN ('PROPOSED','APPROVED'))
                ORDER BY a.operation_id LIMIT 1 FOR SHARE OF a SKIP LOCKED
            """), {"org": org, "project": project, "namespace": namespace, "workflow": PLAN_EXECUTION_WORKFLOW,
                   "major": PLAN_WORKFLOW_CONTRACT_VERSION, "after": after,
                   "actions": [PlatformAction.MATERIALIZE_PLAN_TASKS.value, PlatformAction.RECORD_WORKER_READINESS.value]})).one_or_none()
            if binding is None:
                return None
            after = binding.operation_id
            locked = await session.scalar(text("""
                SELECT id FROM operations.operations
                WHERE id=:operation AND status IN ('RUNNING','WAITING_FOR_DEPENDENCY')
                FOR NO KEY UPDATE SKIP LOCKED
            """), {"operation": binding.operation_id})
            operation = await OperationRepository(session).get(locked) if locked is not None else None
            if operation is not None:
                await _prepare_tasks(session, operation, binding.correlation_id)
    return after


async def _prepare_tasks(session: AsyncSession, operation: OperationRow, correlation_id: UUID) -> None:
    scope = {"org": operation.organization_id, "project": operation.project_id, "operation": operation.id}
    plan = (await session.execute(text("""
        SELECT v.snapshot,v.content_hash,p.epic_id,d.approved_items,approved.event_id
        FROM work.plan_executions e
        JOIN work.plan_versions v ON (v.organization_id,v.project_id,v.id)=(e.organization_id,e.project_id,e.plan_version_id)
        JOIN work.plans p ON (p.organization_id,p.project_id,p.id)=(v.organization_id,v.project_id,v.plan_id)
        JOIN governance.plan_version_decisions d ON (d.organization_id,d.project_id,d.id,d.plan_version_id,d.content_hash)=
            (v.organization_id,v.project_id,e.decision_id,v.id,v.content_hash)
        JOIN work.plan_version_events approved ON (approved.plan_version_id,approved.actor_id)=(v.id,d.approver_id)
        WHERE (e.organization_id,e.project_id,e.operation_id)=(:org,:project,:operation)
          AND d.decision='APPROVE' AND approved.event_type='plan.version.approved'
          AND approved.schema_version=1 AND approved.actor_type='USER'
          AND EXISTS (SELECT 1 FROM operations.operation_events finished WHERE finished.operation_id=e.operation_id
              AND finished.event_type='operation.waiting_for_dependency' AND finished.actor_type='MANAGER')
    """), scope)).one_or_none()
    if plan is None or hashlib.sha256(canonical_json(plan.snapshot).encode()).digest() != bytes(plan.content_hash):
        return
    try:
        snapshot = PlanSnapshot.model_validate(plan.snapshot)
        graph = snapshot.graph()
        approved = frozenset(plan.approved_items)
        graph.validate_approval(approved)
    except ValueError:
        return

    mapped = (await session.execute(text("""
        SELECT item.item_id,t.id,t.epic_id,t.status,t.row_version,t.title,t.description,t.task_type,t.acceptance_criteria
        FROM work.plan_item_tasks item JOIN work.tasks t ON
            (t.organization_id,t.project_id,t.operation_id,t.id)=(item.organization_id,item.project_id,item.operation_id,item.task_id)
        WHERE (item.organization_id,item.project_id,item.operation_id)=(:org,:project,:operation)
        ORDER BY t.id FOR NO KEY UPDATE OF t SKIP LOCKED
    """), scope)).all()
    tasks = {row.item_id: row for row in mapped}
    if tasks.keys() != approved:
        return
    linked: dict[UUID, set[UUID]] = {}
    for source, predecessor in (await session.execute(text("""
        SELECT dependency.task_id,dependency.depends_on_task_id
        FROM work.task_dependencies dependency JOIN work.plan_item_tasks item
          ON (item.organization_id,item.project_id,item.task_id)=(dependency.organization_id,dependency.project_id,dependency.task_id)
        WHERE (item.organization_id,item.project_id,item.operation_id)=(:org,:project,:operation)
    """), scope)).all():
        linked.setdefault(source, set()).add(predecessor)
    completed = frozenset(item_id for item_id, row in tasks.items() if row.status == "COMPLETED")
    ready = frozenset(graph.ready(approved, completed))

    for item in snapshot.items:
        task = tasks.get(item.id)
        if task is None or task.status not in {"PROPOSED", "APPROVED"}:
            continue
        if (
            (task.epic_id, task.title, task.description, task.task_type, task.acceptance_criteria)
            != (plan.epic_id, item.title, item.description, item.task_type, list(item.acceptance_criteria))
            or linked.get(task.id, set()) != {tasks[pred].id for pred in item.predecessors}
        ):
            continue
        version, cause = task.row_version, plan.event_id
        identifiers = {"taskId": str(task.id), "epicId": str(plan.epic_id)}
        if task.status == "PROPOSED":
            event = await _transition_task(
                session, operation, task.id, version, cause, correlation_id, "PROPOSED", "APPROVED", "task.state.changed",
                identifiers | {"previousStatus": "PROPOSED", "currentStatus": "APPROVED"},
            )
            version, cause = event.row_version, event.event_id
        if item.id in ready and item.acceptance_criteria and all(criterion.strip() for criterion in item.acceptance_criteria):
            await _transition_task(session, operation, task.id, version, cause, correlation_id, "APPROVED", "READY", "task.ready", identifiers)


async def _transition_task(
    session: AsyncSession, operation: OperationRow, task_id: UUID, version: int, cause: UUID, correlation_id: UUID, before: str, after: str,
    event_type: str, details: Mapping[str, str],
) -> AppendedEvent:
    event = await append_event(
        session, PLAN_TASK_AGGREGATE, aggregate_id=task_id, organization_id=operation.organization_id, project_id=operation.project_id,
        operation_id=None, expected_version=version, changes={"status": after}, spec=EventSpec(
            event_type, 1, "SYSTEM", correlation_id, (DOMAIN_DESTINATION,),
            details, causation_id=cause, from_status=before, to_status=after,
        ),
    )
    await SqlAuditWriter(session).write(AuditRecord(
        action="PLAN_TASK_PREPARED", outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
        resource_type="TASK", resource_id=str(task_id), organization_id=str(operation.organization_id),
        project_id=str(operation.project_id), request_id=str(correlation_id), details={"status": after},
    ))
    return event
