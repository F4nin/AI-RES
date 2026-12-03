"""Deliver the compact coordination event reference and acknowledge the exact target."""

import asyncio
import logging
from typing import Protocol
from uuid import UUID

from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from temporalio.service import RPCError

from ai_res.application.coordination_routing import pending_coordination_notices, resolve_coordination_notice
from ai_res.application.reconcile_scheduler import BoundStartSchedule
from ai_res.db.session import UnitOfWork

_log = logging.getLogger(__name__)
_deliveries = metrics.get_meter(__name__).create_counter("ai_res.plan.coordination_notice.delivery")


class CoordinationNotifier(Protocol):
    @property
    def namespace(self) -> str: ...

    async def signal(self, operation_id: UUID, run_id: UUID, event_id: UUID) -> None: ...


async def publish_plan_coordination_notice(
    factory: async_sessionmaker[AsyncSession], notifier: CoordinationNotifier, *,
    organization_id: UUID, project_id: UUID, event_id: UUID, delivery: bool = False,
) -> bool:
    """Retry ambiguous delivery using the same event/Temporal request ID."""
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        route = await resolve_coordination_notice(
            uow.session, organization_id=organization_id, project_id=project_id, namespace=notifier.namespace, event_id=event_id, delivery=delivery,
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


async def run_plan_coordination_notice_delivery(
    factory: async_sessionmaker[AsyncSession], notifier: CoordinationNotifier, schedule: BoundStartSchedule,
) -> None:
    cursors: dict[tuple[UUID, UUID], UUID | None] = {(scope.organization_id, scope.project_id): None for scope in schedule.scopes}
    while True:
        for (organization_id, project_id), cursor in cursors.items():
            try:
                async with asyncio.timeout(schedule.page_timeout_seconds):
                    cursors[organization_id, project_id] = await deliver_coordination_notice_page(
                        factory, notifier, organization_id, project_id, after=cursor, page_size=schedule.page_size,
                    )
            except (SQLAlchemyError, TimeoutError) as exc:
                _deliveries.add(1, {"outcome": "page_failed"})
                _log.warning("Plan coordination notice page failed", extra={"error_class": type(exc).__name__})
        await asyncio.sleep(schedule.interval_seconds)


async def deliver_coordination_notice_page(
    factory: async_sessionmaker[AsyncSession], notifier: CoordinationNotifier, organization_id: UUID, project_id: UUID, *,
    after: UUID | None, page_size: int,
) -> UUID | None:
    if not 0 < page_size < 2**63 - 1:
        raise ValueError("A coordination delivery page requires a bounded size")
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        candidates = await pending_coordination_notices(
            uow.session, organization_id=organization_id, project_id=project_id, namespace=notifier.namespace,
            after=after, limit=page_size + 1,
        )
    for event_id in candidates[:page_size]:
        try:
            sent = await publish_plan_coordination_notice(
                factory, notifier, organization_id=organization_id, project_id=project_id, event_id=event_id, delivery=True,
            )
        except (RPCError, TimeoutError) as exc:
            _deliveries.add(1, {"outcome": "retry"})
            _log.warning("Plan coordination notice delivery will retry", extra={"error_class": type(exc).__name__})
        else:
            _deliveries.add(1, {"outcome": "delivered" if sent else "superseded"})
    return candidates[page_size - 1] if len(candidates) > page_size else None
