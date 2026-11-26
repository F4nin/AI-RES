"""Deliver the compact coordination event reference and acknowledge the exact target."""

from typing import Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.coordination_routing import resolve_coordination_notice
from ai_res.db.session import UnitOfWork


class CoordinationNotifier(Protocol):
    @property
    def namespace(self) -> str: ...

    async def signal(self, operation_id: UUID, run_id: UUID, event_id: UUID) -> None: ...


async def publish_plan_coordination_notice(
    factory: async_sessionmaker[AsyncSession], notifier: CoordinationNotifier, *,
    organization_id: UUID, project_id: UUID, event_id: UUID,
) -> bool:
    """Retry ambiguous delivery using the same event/Temporal request ID."""
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        route = await resolve_coordination_notice(
            uow.session, organization_id=organization_id, project_id=project_id, namespace=notifier.namespace, event_id=event_id,
        )
        if route is None:
            return False
        reference = route.reference
        operation, target = UUID(reference.operation.operation_id), UUID(reference.workflow_run_id)
        params = {"org": organization_id, "project": project_id, "event": event_id,
                  "assignment": UUID(reference.assignment_id), "run": target}
        acked = await uow.session.scalar(text("""
            SELECT 1 FROM platform.plan_coordination_deliveries
            WHERE (organization_id,project_id,event_id,assignment_id,workflow_run_id)=(:org,:project,:event,:assignment,:run)
        """), params)
        if acked:
            return True
    await notifier.signal(operation, target, event_id)
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        await uow.session.execute(text("""
            INSERT INTO platform.plan_coordination_deliveries(organization_id,project_id,event_id,assignment_id,workflow_run_id)
            VALUES (:org,:project,:event,:assignment,:run)
            ON CONFLICT (organization_id,project_id,event_id,assignment_id,workflow_run_id) DO NOTHING
        """), params)
    return True
