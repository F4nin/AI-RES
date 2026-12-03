"""Materialize an already authorized rework candidate from a stored decision."""

from dataclasses import asdict
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.platform.problems import ErrorCode, ProblemError


async def materialize_rework_run(session: AsyncSession, *, decision_event_id: UUID, candidate: NewWorkerRun) -> UUID:
    """Return the exact derived Run ID in the caller's authorized tenant UoW."""
    if candidate.derivation_reason != "REWORK" or candidate.derived_from_worker_run_id is None:
        raise ProblemError(ErrorCode.VALIDATION_ERROR, "Rework requires a candidate with exact source lineage.")

    fields = asdict(candidate)
    args = fields | {"decision": decision_event_id}
    missing = ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker rework scope not found.")
    async with session.begin_nested():
        # A waiter must query committed children with a new statement snapshot
        # once the source lock is acquired, even if the source row did not change.
        if await session.scalar(text("SHOW transaction_isolation")) != "read committed":
            raise ProblemError(ErrorCode.INTERNAL_ERROR, "Worker rework requires a read-committed transaction.")

        # Acquire the same Operation locks as the repository's rework guard
        # before locking the source. This also serializes Operation closure.
        operations = (await session.scalars(text("""
            SELECT operation.id
            FROM operations.operations operation
            WHERE (operation.organization_id,operation.project_id)=(:organization_id,:project_id)
              AND operation.id IN (:operation_id, (
                  SELECT run.operation_id FROM agents.worker_runs run
                  WHERE (run.organization_id,run.project_id,run.id)=(:organization_id,:project_id,:derived_from_worker_run_id)
              ))
            ORDER BY operation.id FOR SHARE OF operation
        """), args)).all()
        if candidate.operation_id not in operations:
            raise missing

        correlation = await session.scalar(text("""
            SELECT decision.correlation_id
            FROM agents.worker_runs source
            JOIN agents.worker_run_events decision
              ON (decision.worker_run_id,decision.aggregate_sequence,decision.aggregate_version)=
                 (source.id,source.last_event_sequence,source.row_version)
            WHERE (source.organization_id,source.project_id,source.id)=(:organization_id,:project_id,:derived_from_worker_run_id)
              AND source.status='REWORK_REQUIRED' AND decision.event_id=:decision
              AND (decision.event_type,decision.schema_version,decision.to_status)=('worker_run.rework_required',1,'REWORK_REQUIRED')
            FOR NO KEY UPDATE OF source
        """), args)
        if correlation is None:
            raise missing

        prior = (await session.execute(text("""
            SELECT id,organization_id,project_id,operation_id,task_id,worker_definition_version_id,context_package_version_id,
                input_contract_version,output_contract_version,derived_from_worker_run_id,derivation_reason,attempt_number,created_by
            FROM agents.worker_runs
            WHERE (organization_id,project_id,derived_from_worker_run_id)=(:organization_id,:project_id,:derived_from_worker_run_id)
              AND rework_source_event_id=:decision
        """), args)).mappings().all()
        if prior:
            if len(prior) != 1 or any(prior[0][key] != value for key, value in fields.items()):
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "Worker rework already has a different derived candidate.")
            existing_id: UUID = prior[0].id
            return existing_id

        run, _ = await WorkerRunRepository(session).create(candidate, EventSpec(
            "worker_run.created", 1, "SYSTEM", correlation, (DOMAIN_DESTINATION,), causation_id=decision_event_id,
        ))
        return run.id
