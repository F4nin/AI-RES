"""Exact committed preparation cause for an assigned independent QA Gate."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def load_plan_qa_preparation_event(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, operation_id: UUID, worker_run_id: UUID, require_current: bool = True,
) -> tuple[UUID, datetime] | None:
    row = (await session.execute(text("""
        SELECT preparation.event_id,preparation.occurred_at
        FROM agents.worker_runs w
        JOIN agents.worker_run_events preparation ON
            preparation.worker_run_id=w.id AND (NOT :current OR
                (preparation.aggregate_version,preparation.aggregate_sequence)=(w.row_version,w.last_event_sequence))
        JOIN agents.worker_run_events derived ON (derived.worker_run_id,derived.event_id)=(w.id,preparation.causation_id)
        JOIN governance.worker_result_reviews review ON
            (review.organization_id,review.project_id,review.reviewer_worker_run_id,review.source_worker_run_id)=
            (w.organization_id,w.project_id,w.id,w.derived_from_worker_run_id)
        JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id)=
            (review.organization_id,review.project_id,review.source_worker_run_id)
        JOIN agents.worker_results result ON (result.organization_id,result.project_id,result.worker_run_id,result.id)=
            (source.organization_id,source.project_id,source.id,review.source_result_id)
        JOIN governance.worker_verification_plans obligation ON
            (obligation.organization_id,obligation.project_id,obligation.source_worker_run_id,obligation.source_task_id,
             obligation.source_context_version_id,obligation.qa_definition_version_id,obligation.qa_context_version_id)=
            (source.organization_id,source.project_id,source.id,w.task_id,source.context_package_version_id,
             w.worker_definition_version_id,w.context_package_version_id)
        WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:run)
          AND ((:current AND w.status='PREPARING') OR (NOT :current AND w.status IN ('BLOCKED','WAITING_FOR_GATE')))
          AND w.started_with_readiness_evaluation_id IS NULL
          AND w.derivation_reason='INDEPENDENT_REVIEW' AND source.context_package_version_id<>w.context_package_version_id
          AND source.operation_id=w.operation_id AND source.task_id=w.task_id AND review.visible_result_reason IS NULL
          AND source.status IN ('RESULT_SUBMITTED','VALIDATING','REVIEW_PENDING','QA_PENDING')
          AND result.payload->>'resultStatus'='COMPLETED' AND obligation.independent_qa_required
          AND (preparation.event_type,preparation.schema_version,preparation.actor_type,preparation.from_status,preparation.to_status)=
              ('worker_run.preparation_started',1,'SYSTEM','CREATED','PREPARING')
          AND (derived.event_type,derived.schema_version,derived.actor_type)=('worker_run.derived',1,'SYSTEM')
          AND derived.data->>'sourceWorkerRunId'=source.id::text AND derived.data->>'derivedWorkerRunId'=w.id::text
          AND derived.data->>'derivationReason'='INDEPENDENT_REVIEW'
    """), {"org": organization_id, "project": project_id, "operation": operation_id, "run": worker_run_id, "current": require_current})).one_or_none()
    return None if row is None else (row.event_id, row.occurred_at)
