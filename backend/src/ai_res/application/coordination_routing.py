"""Resolve a stored coordination event to its current Manager assignment."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.modules.iam.platform_credentials import PlatformAction
from ai_res.orchestration.contracts import (
    MANAGER_TASK_QUEUE,
    PLAN_EXECUTION_WORKFLOW,
    PLAN_WORKFLOW_CONTRACT_VERSION,
    OperationRef,
    workflow_id_for,
)
from ai_res.orchestration.manager_workflows import BoundWorkflowCall


@dataclass(frozen=True, slots=True)
class CoordinationNoticeRoute:
    reference: BoundWorkflowCall
    source_worker_run_id: UUID
    request_id: UUID


# Trusted static SQL shared by the exact resolver and the bounded delivery scan.
_ROUTE_SQL = """
        SELECT r.id AS request_id,r.source_worker_run_id,o.id AS operation_id,p.id AS assignment_id,
               p.workflow_id,p.workflow_run_id,r.requested_event_id AS event_id
        FROM agents.worker_coordination_requests r
        JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.id,w.task_id)=
            (r.organization_id,r.project_id,r.source_worker_run_id,r.task_id)
        JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(w.organization_id,w.project_id,w.operation_id)
        JOIN platform.operation_execution_assignments p ON (p.organization_id,p.project_id,p.operation_id)=
            (o.organization_id,o.project_id,o.id)
        JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
            (r.organization_id,r.project_id,r.source_worker_run_id,r.source_grant_id)
        WHERE (r.organization_id,r.project_id)=(:org,:project) AND r.requested_event_id IS NOT NULL
          AND r.status='REQUESTED' AND w.status='RUNNING' AND o.operation_type='PLAN_EXECUTION' AND o.status='RUNNING'
          AND (w.deadline_at IS NULL OR w.deadline_at>clock_timestamp())
          AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
          AND p.namespace=:namespace AND p.workflow_type=:workflow_type AND p.workflow_contract_version=:major AND p.task_queue=:queue
          AND p.start_admitted AND p.revoked_at IS NULL AND p.workflow_run_id IS NOT NULL
          AND p.workflow_id='operation-' || o.id::text
          AND (NOT :delivery OR :event_action=ANY(p.allowed_actions))
          AND :read_action=ANY(p.allowed_actions) AND :decision_action=ANY(p.allowed_actions)
          AND NOT EXISTS (
              SELECT 1 FROM agents.worker_coordination_manager_decisions d
              WHERE (d.organization_id,d.project_id,d.source_worker_run_id,d.request_id)=
                    (r.organization_id,r.project_id,r.source_worker_run_id,r.id)
          )
"""


def _route_scope(organization_id: UUID, project_id: UUID, namespace: str, *, delivery: bool) -> dict[str, object]:
    return {
        "org": organization_id, "project": project_id, "namespace": namespace, "delivery": delivery,
        "event_action": PlatformAction.READ_COORDINATION_EVENT.value,
        "workflow_type": PLAN_EXECUTION_WORKFLOW, "major": PLAN_WORKFLOW_CONTRACT_VERSION, "queue": MANAGER_TASK_QUEUE,
        "read_action": PlatformAction.READ_COORDINATION_REQUEST.value, "decision_action": PlatformAction.RECORD_COORDINATION_DECISION.value,
    }


async def pending_coordination_notices(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, namespace: str,
    after: UUID | None, limit: int,
) -> list[UUID]:
    # Static clauses only, with all values bound.
    page = text(_ROUTE_SQL + """
        AND (CAST(:after AS uuid) IS NULL OR r.requested_event_id>:after)
        AND NOT EXISTS (
            SELECT 1 FROM platform.plan_coordination_deliveries receipt
            WHERE (receipt.organization_id,receipt.project_id,receipt.event_id,receipt.assignment_id,receipt.workflow_run_id)=
                (r.organization_id,r.project_id,r.requested_event_id,p.id,p.workflow_run_id)
        )
        ORDER BY r.requested_event_id LIMIT :limit
    """)  # noqa: S608
    rows = (await session.execute(page, _route_scope(organization_id, project_id, namespace, delivery=True)
                                  | {"after": after, "limit": limit})).all()
    return [row.event_id for row in rows]


async def resolve_coordination_notice(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, namespace: str, event_id: UUID, delivery: bool = False,
) -> CoordinationNoticeRoute | None:
    """Resolve only routing references in the caller's trusted tenant UoW."""
    row = (await session.execute(text(_ROUTE_SQL + " AND r.requested_event_id=:event"),
        _route_scope(organization_id, project_id, namespace, delivery=delivery) | {"event": event_id})).one_or_none()
    if row is None or row.workflow_id != workflow_id_for(row.operation_id):
        return None
    return CoordinationNoticeRoute(
        BoundWorkflowCall(
            OperationRef(str(row.operation_id), str(organization_id), str(project_id)),
            str(row.assignment_id), row.workflow_id, str(row.workflow_run_id),
        ),
        row.source_worker_run_id, row.request_id,
    )
