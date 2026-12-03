"""Reconcile a failed or timed-out Plan v2 Worker without replaying the Worker."""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from temporalio.service import RPCError

from ai_res.application.worker_terminal_observer import (
    NativeWorkerTerminalObservation,
    NativeWorkerTerminalOutcome,
    NativeWorkerTerminalRequest,
    WorkerTerminalObservationUnavailable,
)
from ai_res.db.session import UnitOfWork
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import to_rfc3339
from ai_res.platform.ports import AuditOutcome, AuditRecord

WORKER_ACTIVITY_RECONCILED = "WORKER_ACTIVITY_RECONCILED"
_OBSERVATIONS = metrics.get_meter(__name__).create_counter("ai_res.worker.activity_reconciliation.observations")
_MILLISECOND = timedelta(milliseconds=1)
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class WorkerTerminalObserver(Protocol):
    async def observe(self, request: NativeWorkerTerminalRequest) -> NativeWorkerTerminalObservation | None: ...


@dataclass(frozen=True, slots=True, repr=False)
class WorkerTerminalTarget:
    operation_id: UUID
    manager_assignment_id: UUID
    workflow_run_id: UUID
    worker_run_id: UUID
    worker_dispatch_id: UUID


@dataclass(frozen=True, slots=True, repr=False)
class _TerminalFacts:
    request: NativeWorkerTerminalRequest
    correlation_id: UUID
    row_version: int
    deadline: datetime | None


def _unix_ms(instant: datetime) -> int:
    elapsed = instant - _EPOCH
    return -(-elapsed // _MILLISECOND)


async def _lock_facts(
    session: AsyncSession, target: WorkerTerminalTarget, *, organization_id: UUID, project_id: UUID,
) -> _TerminalFacts | None:
    row = (await session.execute(text("""
        SELECT * FROM platform.lock_worker_terminal_facts(:org,:project,:operation,:parent,:workflow_run,:worker_run,:dispatch)
    """), {
        "org": organization_id, "project": project_id, "operation": target.operation_id, "parent": target.manager_assignment_id,
        "workflow_run": target.workflow_run_id, "worker_run": target.worker_run_id, "dispatch": target.worker_dispatch_id,
    })).one_or_none()
    if row is None or row.effects_settled is not True:
        return None
    dispatch = WorkerDispatch(target.operation_id, target.worker_run_id, target.worker_dispatch_id, row.evaluation_id, row.grant_id)
    return _TerminalFacts(
        NativeWorkerTerminalRequest(
            target.manager_assignment_id, row.namespace, target.workflow_run_id, dispatch,
            row.scheduled_event_id, row.attempt, row.start_request_id,
        ),
        row.correlation_id, row.row_version, row.deadline_at,
    )


async def reconcile_worker_activity(
    factory: async_sessionmaker[AsyncSession], observer: WorkerTerminalObserver, target: WorkerTerminalTarget, *,
    organization_id: UUID, project_id: UUID,
) -> bool:
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        original = await _lock_facts(uow.session, target, organization_id=organization_id, project_id=project_id)
    if original is None:
        return False
    try:
        observation = await observer.observe(original.request)
    except (RPCError, WorkerTerminalObservationUnavailable, TimeoutError):
        _OBSERVATIONS.add(1, {"outcome": "unavailable"})
        return False
    if observation is None:
        _OBSERVATIONS.add(1, {"outcome": "unproved"})
        return False
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        current = await _lock_facts(uow.session, target, organization_id=organization_id, project_id=project_id)
        if current != original:
            return False
        now_ms = await uow.session.scalar(text("SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint"))
        if now_ms is None or observation.occurred_at_unix_ms > now_ms:
            return False
        timed_out = observation.outcome is NativeWorkerTerminalOutcome.TIMED_OUT
        deadline = original.deadline or _EPOCH + observation.activity_deadline_unix_ms * _MILLISECOND
        if timed_out and observation.occurred_at_unix_ms < _unix_ms(deadline):
            return False
        runs = WorkerRunRepository(uow.session)
        run = await runs.get(target.worker_run_id)
        if run is None or run.row_version != original.row_version or run.status != "RUNNING":
            return False
        details = {
            "workerDispatchAssignmentId": str(target.worker_dispatch_id),
            "scheduledEventId": original.request.scheduled_event_id,
            "activityAttempt": original.request.attempt,
            "terminalEventId": observation.terminal_event_id,
        }
        problem = None
        if timed_out:
            details |= {"deadlineAt": to_rfc3339(deadline), "reconciliationOutcome": "TIMED_OUT"}
        else:
            problem = {"code": "WORKER_ACTIVITY_FAILED"}
            details |= {"failureCode": problem["code"], "problemRef": problem, "retryPermitted": False}
        appended = await runs.transition(run, observation.outcome.value, EventSpec(
            "worker_run.timed_out" if timed_out else "worker_run.failed", 1, "SYSTEM", original.correlation_id,
            (DOMAIN_DESTINATION,), details, reason_code=WORKER_ACTIVITY_RECONCILED, from_status="RUNNING",
            to_status=observation.outcome.value,
        ), problem_ref=problem)
        await SqlAuditWriter(uow.session).write(AuditRecord(
            action=WORKER_ACTIVITY_RECONCILED, outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
            resource_type="WORKER_RUN", resource_id=str(run.id), organization_id=str(organization_id),
            project_id=str(project_id), request_id=str(original.correlation_id),
            details=details | {"workerRunEventId": str(appended.event_id), "outcome": observation.outcome.value},
        ))
    _OBSERVATIONS.add(1, {"outcome": observation.outcome.value})
    return True


async def reconcile_worker_activity_page(
    factory: async_sessionmaker[AsyncSession], observer: WorkerTerminalObserver, *,
    organization_id: UUID, project_id: UUID, after: UUID | None, page_size: int, timeout_seconds: float,
) -> UUID | None:
    last = after
    try:
        async with asyncio.timeout(timeout_seconds):
            async with UnitOfWork(factory) as uow:
                await uow.with_tenant(organization_id, project_id)
                rows = (await uow.session.execute(text("""
                    SELECT w.operation_id,p.id AS manager_assignment_id,p.workflow_run_id,w.id AS worker_run_id,
                           a.id AS worker_dispatch_id
                    FROM agents.worker_runs w
                    JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=
                        (w.id,w.started_with_readiness_evaluation_id)
                    JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
                    WHERE (w.organization_id,w.project_id)=(:org,:project) AND w.status='RUNNING'
                      AND w.result_ref IS NULL AND w.workflow_run_id=p.workflow_run_id::text
                      AND p.workflow_contract_version=2 AND p.workflow_type='PlanExecutionWorkflow' AND p.revoked_at IS NULL
                      AND (CAST(:after AS uuid) IS NULL OR w.id>:after)
                    ORDER BY w.id LIMIT :limit
                """), {"org": organization_id, "project": project_id, "after": after, "limit": page_size + 1})).all()
            for row in rows[:page_size]:
                last = row.worker_run_id
                await reconcile_worker_activity(
                    factory, observer, WorkerTerminalTarget(*row), organization_id=organization_id, project_id=project_id,
                )
        return rows[page_size - 1].worker_run_id if len(rows) > page_size else None
    except TimeoutError:
        _OBSERVATIONS.add(1, {"outcome": "page_timed_out"})
        return last
