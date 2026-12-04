"""Project a committed signed QA result into its exact independent Review."""

import asyncio
import logging
from uuid import UUID

from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.reconcile_scheduler import BoundStartSchedule
from ai_res.application.worker_reviews import record_independent_review
from ai_res.application.worker_verification import _independent_evidence
from ai_res.db.session import UnitOfWork
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.modules.worker_verification.decision import IndependentReview
from ai_res.platform.problems import ErrorCode, ProblemError

log = logging.getLogger(__name__)
_RETRIES = {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.ACCESS_DENIED, ErrorCode.VALIDATION_ERROR, ErrorCode.STATE_TRANSITION_NOT_ALLOWED}

# Match the persisted event, not a payload supplied by the transport. A bound
# blind-first envelope attests that this is the protected QA execution path.
_SUBMISSIONS = """
    FROM agents.worker_run_events e
    JOIN agents.worker_runs w ON w.id=e.worker_run_id
    JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=
        (w.id,w.started_with_readiness_evaluation_id)
    JOIN platform.operation_execution_assignments p ON (p.id,p.operation_id,p.organization_id,p.project_id)=
        (a.operation_assignment_id,w.operation_id,w.organization_id,w.project_id)
    JOIN execution.worker_result_input_scopes s ON (s.worker_run_id,s.evaluation_id,s.assignment_id,s.organization_id,s.project_id)=
        (w.id,a.evaluation_id,a.id,w.organization_id,w.project_id)
    JOIN governance.worker_result_reviews review ON (review.id,review.organization_id,review.project_id,review.reviewer_worker_run_id)=
        (s.qa_review_id,w.organization_id,w.project_id,w.id)
    JOIN agents.worker_results result ON (result.worker_run_id,result.organization_id,result.project_id)=
        (w.id,w.organization_id,w.project_id)
    WHERE (w.organization_id,w.project_id)=(:org,:project)
      AND w.derivation_reason='INDEPENDENT_REVIEW' AND w.derived_from_worker_run_id=review.source_worker_run_id
      AND s.qa_envelope->>'runPurpose'='INDEPENDENT_QA' AND s.qa_envelope->>'reviewId'=review.id::text
      AND p.namespace=:namespace AND p.workflow_type='PlanExecutionWorkflow' AND p.workflow_contract_version=2
      AND p.start_admitted AND p.workflow_run_id IS NOT NULL AND p.revoked_at IS NULL
      AND e.event_type='worker_run.result_submitted' AND e.schema_version=1 AND e.actor_type='WORKER' AND e.actor_id=w.id
      AND e.correlation_id=p.correlation_id AND result.payload->>'resultStatus'='COMPLETED'
      AND w.result_ref->>'id'=result.id::text AND result.contract_version=w.output_contract_version
      AND e.data->>'resultRef'=result.id::text AND e.data->>'outputContractVersion'=result.contract_version
      AND e.data->>'contentChecksum'=encode(result.payload_hash,'hex')
"""
_READ = text("""
    SELECT review.id AS review_id,w.id AS reviewer_run_id,w.operation_id,result.id AS result_id,e.correlation_id
""" + _SUBMISSIONS + " AND e.event_id=:event FOR SHARE OF p")
_PAGE_FILTER = """
      AND (CAST(:after AS uuid) IS NULL OR e.event_id>:after)
      AND (w.status IN ('RESULT_SUBMITTED','VALIDATING') OR (
          w.status='REVIEW_PENDING' AND NOT EXISTS (
              SELECT 1 FROM governance.worker_review_findings finding WHERE finding.review_id=review.id
          )
      ))
      AND EXISTS (SELECT 1 FROM operations.operations op
          WHERE (op.organization_id,op.project_id,op.id)=(w.organization_id,w.project_id,w.operation_id)
            AND op.status IN ('RUNNING','WAITING_FOR_DEPENDENCY'))
    ORDER BY e.event_id
    LIMIT :limit
"""
# The SQL fragments are module constants. All runtime values are bound.
_PAGE = text("SELECT e.event_id" + _SUBMISSIONS + _PAGE_FILTER)  # noqa: S608


async def record_submitted_qa_review(
    session: AsyncSession, event_id: UUID, *, organization_id: UUID, project_id: UUID, namespace: str,
) -> IndependentReview | None:
    """Validate the admitted QA result and request semantic review in the same UoW."""
    params = {"event": event_id, "org": organization_id, "project": project_id, "namespace": namespace}
    candidate = (await session.execute(_READ, params)).one_or_none()
    if candidate is None:
        return None
    # Keep the same parent → Operation → Run lock order as result acceptance.
    if await session.scalar(text("""
        SELECT id FROM operations.operations
        WHERE (organization_id,project_id,id)=(:org,:project,:operation)
          AND status IN ('RUNNING','WAITING_FOR_DEPENDENCY')
        FOR NO KEY UPDATE
    """), params | {"operation": candidate.operation_id}) is None:
        return None
    # Older result consumers could request review before the independent finding
    # was recorded. Repair that state only for the original signed submission.
    status = await session.scalar(text("""
        SELECT w.status FROM agents.worker_runs w
        WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:run)
          AND w.result_ref->>'id'=:result
          AND (w.status IN ('RESULT_SUBMITTED','VALIDATING') OR (
              w.status='REVIEW_PENDING' AND EXISTS (
                  SELECT 1 FROM agents.worker_run_events requested
                  WHERE requested.worker_run_id=w.id
                    AND requested.event_type='worker_run.review_requested' AND requested.schema_version=1
                    AND requested.actor_type='SYSTEM' AND requested.from_status='VALIDATING' AND requested.to_status='REVIEW_PENDING'
                    AND requested.causation_id=:event AND requested.correlation_id=:correlation
              )
          ))
        FOR NO KEY UPDATE OF w
    """), params | {"operation": candidate.operation_id, "run": candidate.reviewer_run_id,
                    "result": str(candidate.result_id), "correlation": candidate.correlation_id})
    if status is None:
        return None
    finding = await record_independent_review(
        session, review_id=candidate.review_id, reviewer_run_id=candidate.reviewer_run_id,
        reviewer_result_id=candidate.result_id, correlation_id=candidate.correlation_id,
    )
    if await _independent_evidence(session, finding.assignment.target, finding.assignment.review_id) != finding:
        raise ProblemError(ErrorCode.ACCESS_DENIED, "The exact QA evidence is no longer available.")
    if status == "REVIEW_PENDING":
        return finding
    runs = WorkerRunRepository(session)
    run = await runs.get(candidate.reviewer_run_id)
    assert run is not None
    if run.status == "RESULT_SUBMITTED":
        await runs.transition(run, "VALIDATING", EventSpec(
            "worker_run.validation_completed", 1, "SYSTEM", candidate.correlation_id, (DOMAIN_DESTINATION,),
            causation_id=event_id, from_status="RESULT_SUBMITTED", to_status="VALIDATING",
        ))
        run = await runs.get(candidate.reviewer_run_id)
        assert run is not None
    await runs.transition(run, "REVIEW_PENDING", EventSpec(
        "worker_run.review_requested", 1, "SYSTEM", candidate.correlation_id, (DOMAIN_DESTINATION,),
        causation_id=event_id, from_status="VALIDATING", to_status="REVIEW_PENDING",
    ))
    return finding


async def process_worker_review_page(
    factory: async_sessionmaker[AsyncSession], organization_id: UUID, project_id: UUID, *,
    namespace: str, after: UUID | None, page_size: int, timeout_seconds: float,
) -> UUID | None:
    """Continue past individual domain refusals. Wrap the cursor on the next sweep."""
    if page_size < 1 or timeout_seconds <= 0:
        raise ValueError("The Worker review page size and timeout must be positive.")
    async with asyncio.timeout(timeout_seconds / 2), UnitOfWork(factory) as uow:
        await uow.with_tenant(organization_id, project_id)
        events: list[UUID] = list((await uow.session.scalars(_PAGE, {
            "org": organization_id, "project": project_id, "namespace": namespace, "after": after, "limit": page_size + 1,
        })).all())
    outcomes = metrics.get_meter(__name__).create_counter("ai_res.worker.review.submission")
    event_timeout = timeout_seconds / (2 * max(1, min(page_size, len(events))))
    for event_id in events[:page_size]:
        try:
            async with asyncio.timeout(event_timeout), UnitOfWork(factory) as uow:
                await uow.with_tenant(organization_id, project_id)
                finding = await record_submitted_qa_review(
                    uow.session, event_id, organization_id=organization_id, project_id=project_id, namespace=namespace,
                )
        except ProblemError as error:
            if error.code not in _RETRIES:
                raise
            outcomes.add(1, {"outcome": "deferred"})
        except (SQLAlchemyError, TimeoutError) as error:
            log.warning("Worker QA result deferred", extra={"error_class": type(error).__name__})
            outcomes.add(1, {"outcome": "deferred"})
        else:
            outcomes.add(1, {"outcome": "processed" if finding is not None else "unmatched"})
    return events[page_size - 1] if len(events) > page_size else None


async def run_worker_review_consumer(
    factory: async_sessionmaker[AsyncSession], schedule: BoundStartSchedule, *, namespace: str,
) -> None:
    cursors: dict[tuple[UUID, UUID], UUID | None] = {
        (scope.organization_id, scope.project_id): None for scope in schedule.scopes
    }
    while True:
        for (org, project), cursor in cursors.items():
            try:
                cursors[org, project] = await process_worker_review_page(
                    factory, org, project, namespace=namespace, after=cursor, page_size=schedule.page_size,
                    timeout_seconds=schedule.page_timeout_seconds,
                )
            except (ProblemError, SQLAlchemyError, TimeoutError) as error:
                log.warning("Worker QA result page failed", extra={"error_class": type(error).__name__})
        await asyncio.sleep(schedule.interval_seconds)
