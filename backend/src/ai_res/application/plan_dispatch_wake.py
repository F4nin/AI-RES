"""Publish an exact signal only after its Backend wake record commits."""

import asyncio
import logging
from uuid import UUID

from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from temporalio.service import RPCError

from ai_res.application.reconcile_scheduler import BoundStartSchedule
from ai_res.db.session import UnitOfWork
from ai_res.orchestration.client import AssignedPlanDispatchWaker
from ai_res.orchestration.contracts import PlanDispatchWake

_log = logging.getLogger(__name__)
_deliveries = metrics.get_meter(__name__).create_counter("ai_res.plan.dispatch_wake.delivery")


async def publish_plan_dispatch_wake(
    factory: async_sessionmaker[AsyncSession], waker: AssignedPlanDispatchWaker, *,
    organization_id: UUID, project_id: UUID, dispatch_id: UUID, invalidate: bool,
) -> bool:
    """The trusted caller can repeat this command after an ambiguous or failed delivery."""
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        intent = (await uow.session.execute(text("""
            SELECT event_id,operation_id,workflow_run_id,namespace,delivered
            FROM platform.stage_plan_dispatch_wake(:dispatch,:invalidate)
        """), {"dispatch": dispatch_id, "invalidate": invalidate})).one_or_none()
    if intent is None or intent.namespace != waker.namespace:
        return False
    if intent.delivered:
        return True
    wake = PlanDispatchWake(str(intent.event_id), str(dispatch_id) if invalidate else "")
    await waker.signal(intent.operation_id, intent.workflow_run_id, wake)
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        await uow.session.execute(text("SELECT platform.record_plan_dispatch_wake_delivered(:event)"), {"event": intent.event_id})
    return True


async def run_plan_dispatch_wake_delivery(
    factory: async_sessionmaker[AsyncSession], waker: AssignedPlanDispatchWaker, schedule: BoundStartSchedule,
) -> None:
    """Scan only explicitly configured projects. Failed or ambiguous sends are retried with the same event ID."""
    after: dict[tuple[UUID, UUID], UUID | None] = {
        (scope.organization_id, scope.project_id): None for scope in schedule.scopes
    }
    while True:
        for (organization_id, project_id), cursor in after.items():
            try:
                async with asyncio.timeout(schedule.page_timeout_seconds):
                    after[organization_id, project_id] = await _deliver_page(
                        factory, waker, organization_id, project_id, cursor, schedule.page_size,
                    )
            except (SQLAlchemyError, TimeoutError) as exc:
                _deliveries.add(1, {"outcome": "page_failed"})
                _log.warning("Plan dispatch wake page failed", extra={"error_class": type(exc).__name__})
        await asyncio.sleep(schedule.interval_seconds)


async def _deliver_page(
    factory: async_sessionmaker[AsyncSession], waker: AssignedPlanDispatchWaker,
    organization_id: UUID, project_id: UUID, cursor: UUID | None, page_size: int,
) -> UUID | None:
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        candidates = (await uow.session.execute(text("""
            SELECT dispatch_id,invalidate FROM platform.pending_plan_dispatch_wakes(:after,:limit,:namespace)
        """), {"after": cursor, "limit": page_size + 1, "namespace": waker.namespace})).all()
    for candidate in candidates[:page_size]:
        try:
            sent = await publish_plan_dispatch_wake(
                factory, waker, organization_id=organization_id, project_id=project_id,
                dispatch_id=candidate.dispatch_id, invalidate=candidate.invalidate,
            )
        except (RPCError, TimeoutError) as exc:
            _deliveries.add(1, {"outcome": "retry"})
            _log.warning("Plan dispatch wake delivery will retry", extra={"error_class": type(exc).__name__})
        else:
            _deliveries.add(1, {"outcome": "delivered" if sent else "superseded"})
    return candidates[page_size - 1].dispatch_id if len(candidates) > page_size else None
