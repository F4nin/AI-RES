"""Lock the current source Run authority before coordination writes and first starts."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import cast
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.modules.readiness.snapshot import CoordinationRunPurpose
from ai_res.modules.tasks.plan_versions import DelegatedCoordinationOrigin
from ai_res.modules.worker_coordination.admission import RunScope
from ai_res.platform.problems import ErrorCode, ProblemError


@dataclass(frozen=True, slots=True)
class CoordinationRunScope:
    organization_id: UUID
    project_id: UUID
    operation_id: UUID
    worker_run_id: UUID
    grant_id: UUID

    def params(self) -> dict[str, UUID]:
        return {"org": self.organization_id, "project": self.project_id, "operation": self.operation_id,
                "run": self.worker_run_id, "grant": self.grant_id}


async def coordination_run_purpose(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, worker_run_id: UUID,
    handoff_decision_id: UUID | None = None, delegated_origin: DelegatedCoordinationOrigin | None = None,
) -> CoordinationRunPurpose | None:
    """Resolve purpose from immutable Backend decisions, even before Policy binds the Gate."""
    rows = (await session.execute(text("""
        SELECT r.request_type,b.run_purpose AS bound_purpose,m.id,m.handoff_disposition_ref,m.outcome,r.id AS request_id,r.source_worker_run_id
        FROM agents.worker_coordination_manager_decisions m
        JOIN agents.worker_coordination_requests r
          ON (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=
             (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)
        LEFT JOIN agents.worker_coordination_executions b
          ON (b.organization_id,b.project_id,b.manager_decision_id,b.child_worker_run_id)=
             (m.organization_id,m.project_id,m.id,m.approved_child_run_id)
        WHERE (m.organization_id,m.project_id,m.approved_child_run_id)=(:org,:project,:run)
        ORDER BY (b.run_purpose IS NOT NULL) DESC LIMIT 2
    """), {"org": organization_id, "project": project_id, "run": worker_run_id})).all()
    if not rows:
        if handoff_decision_id is not None or delegated_origin is not None:
            raise ProblemError(ErrorCode.ACCESS_DENIED, "Worker coordination purpose is unavailable.")
        return None
    decision = rows[0]
    purpose = decision.bound_purpose or decision.request_type
    if delegated_origin is not None and (
        len(rows) != 1 or purpose != "DELEGATED_SUBTASK" or decision.outcome != "CONVERT_TO_TASK"
        or (decision.source_worker_run_id, decision.request_id)
        != (delegated_origin.source_worker_run_id, delegated_origin.coordination_request_id)
    ):
        raise ProblemError(ErrorCode.ACCESS_DENIED, "Worker delegation reservation is unavailable.")
    if purpose == "HANDOFF" and len(rows) == 1 and handoff_decision_id is not None and (
        decision.id == decision.handoff_disposition_ref == handoff_decision_id and decision.outcome == "APPROVE"
    ):
        return "HANDOFF"
    if handoff_decision_id is not None:
        raise ProblemError(ErrorCode.ACCESS_DENIED, "Worker coordination purpose is unavailable.")
    if (decision.bound_purpose is None and len(rows) != 1) or purpose not in {"CONSULTATION", "DELEGATED_SUBTASK"}:
        raise ProblemError(ErrorCode.ACCESS_DENIED, "Worker coordination purpose is unavailable.")
    return cast(CoordinationRunPurpose, purpose)


@dataclass(frozen=True, slots=True)
class HandoffGateReservation:
    decision_id: UUID
    max_request_age: timedelta


async def lock_handoff_gate_reservation(
    session: AsyncSession, scope: CoordinationRunScope, assignment_id: UUID, reservation: HandoffGateReservation,
) -> datetime:
    """Verify the exact reservation under the assigned Plan Operation lock."""
    unavailable = ProblemError(ErrorCode.ACCESS_DENIED, "HANDOFF Gate reservation is unavailable.")
    params = scope.params() | {"assignment": assignment_id, "decision": reservation.decision_id, "age": reservation.max_request_age}
    binding = (await session.execute(text("""
        SELECT source.id AS source_id,r.source_grant_id,r.received_at
        FROM agents.worker_coordination_manager_decisions m
        JOIN agents.worker_coordination_requests r
          ON (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=(m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)
        JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id)=
            (r.organization_id,r.project_id,r.source_worker_run_id)
        JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.id)=
            (m.organization_id,m.project_id,m.approved_child_run_id)
        JOIN platform.operation_execution_assignments assignment ON (assignment.organization_id,assignment.project_id,assignment.operation_id,assignment.id)=
            (source.organization_id,source.project_id,source.operation_id,m.manager_id)
        JOIN platform.worker_dispatch_assignments started ON (started.operation_assignment_id,started.worker_run_id,started.evaluation_id,started.grant_id)=
            (assignment.id,source.id,source.started_with_readiness_evaluation_id,r.source_grant_id)
        JOIN execution.worker_run_budgets budget ON (budget.organization_id,budget.project_id,budget.worker_run_id,budget.grant_id)=
            (child.organization_id,child.project_id,child.id,:grant)
        WHERE (child.organization_id,child.project_id,child.operation_id,child.id)=(:org,:project,:operation,:run)
          AND (child.operation_id,child.task_id)=(source.operation_id,source.task_id)
          AND (r.task_id,assignment.id,m.id,m.handoff_disposition_ref)=(source.task_id,:assignment,:decision,:decision)
          AND (source.workflow_id,source.workflow_run_id)=(assignment.workflow_id,assignment.workflow_run_id::text)
          AND assignment.start_admitted AND assignment.revoked_at IS NULL AND 'manager.record_coordination_decision'=ANY(assignment.allowed_actions)
          AND r.request_type='HANDOFF' AND m.outcome='APPROVE' AND child.status='WAITING_FOR_GATE'
          AND child.context_package_version_id<>source.context_package_version_id AND child.started_with_readiness_evaluation_id IS NULL
          AND child.attempt_number>source.attempt_number
          AND r.received_at<=clock_timestamp() AND r.received_at>clock_timestamp()-CAST(:age AS interval)
          AND NOT EXISTS (SELECT 1 FROM agents.worker_coordination_policy_decisions denied
              WHERE (denied.organization_id,denied.project_id,denied.source_worker_run_id,denied.request_id,denied.manager_decision_id)=
                    (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id,m.id) AND denied.effect='DENY')
          AND NOT EXISTS (
              SELECT 1 FROM agents.worker_coordination_manager_decisions later
              JOIN agents.worker_coordination_requests request ON
                  (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
                  (later.organization_id,later.project_id,later.source_worker_run_id,later.request_id)
              WHERE (later.organization_id,later.project_id,later.source_worker_run_id)=(m.organization_id,m.project_id,m.source_worker_run_id)
                AND later.id<>m.id AND later.decided_at>=m.decided_at
                AND later.id=later.handoff_disposition_ref AND later.outcome='APPROVE' AND request.request_type='HANDOFF'
          )
    """), params)).one_or_none()
    if binding is None or not isinstance(binding.received_at, datetime):
        raise unavailable
    _, source_expires = await lock_coordination_source(session, CoordinationRunScope(
        scope.organization_id, scope.project_id, scope.operation_id, binding.source_id, binding.source_grant_id,
    ))
    expires = min(source_expires, binding.received_at + reservation.max_request_age)
    if await session.scalar(text("SELECT clock_timestamp()")) >= expires:
        raise unavailable
    return expires


async def lock_coordination_source(session: AsyncSession, scope: CoordinationRunScope) -> tuple[RunScope, datetime]:
    unavailable = ProblemError(ErrorCode.ACCESS_DENIED, "Worker coordination is unavailable.")
    params = scope.params()
    if await session.scalar(text("SELECT current_setting('transaction_isolation')")) != "read committed":
        raise unavailable
    operation = await session.scalar(text("""
        SELECT id FROM operations.operations
        WHERE (id,organization_id,project_id)=(:operation,:org,:project) AND status='RUNNING'
        FOR SHARE
    """), params)
    if operation is None:
        raise unavailable
    definition = await session.scalar(text("""
        SELECT worker_definition_version_id FROM agents.worker_runs
        WHERE (id,operation_id,organization_id,project_id)=(:run,:operation,:org,:project)
    """), params)
    if not isinstance(definition, UUID):
        raise unavailable
    await session.execute(text("""
        SELECT pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS text),0))
    """), {"definition": definition})
    run = (await session.execute(text("""
        SELECT w.task_id,t.epic_id,t.row_version,w.deadline_at FROM agents.worker_runs w
        JOIN work.tasks t ON (t.id,t.operation_id,t.organization_id,t.project_id)=
            (w.task_id,w.operation_id,w.organization_id,w.project_id)
        WHERE (w.id,w.operation_id,w.organization_id,w.project_id)=(:run,:operation,:org,:project)
          AND w.status='RUNNING' AND w.started_at IS NOT NULL
          AND w.worker_definition_version_id=:definition AND t.status IN ('READY','SCHEDULED','IN_PROGRESS')
        FOR NO KEY UPDATE OF w FOR SHARE OF t
    """), params | {"definition": definition})).one_or_none()
    if run is None:
        raise unavailable
    expires = await session.scalar(text("""
        SELECT g.expires_at FROM execution.worker_run_grants g
        JOIN agents.worker_runs w ON w.id=g.worker_run_id
        JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.started_with_readiness_evaluation_id)
        JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id
        JOIN execution.readiness_dispatch_leases l ON (l.worker_run_id,l.evaluation_id,l.snapshot_hash)=(w.id,e.id,e.snapshot_hash)
        WHERE (g.id,g.worker_run_id,g.organization_id,g.project_id)=(:grant,:run,:org,:project)
          AND g.revoked_at IS NULL AND jsonb_exists(g.scope_snapshot->'actions','worker_run.store_notice')
          AND w.latest_readiness_evaluation_id=e.id AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY'
          AND e.task_version=:task_version AND e.context_package_version_id=w.context_package_version_id
          AND d.status='ACTIVE' AND e.worker_definition_version_id=d.id AND e.output_contract_version=w.output_contract_version
          AND (d.input_contract_version,d.output_contract_version)=(w.input_contract_version,w.output_contract_version)
          AND e.policy_engine_version=g.policy_version AND (e.grant_snapshot_ref->>'id')=g.id::text
          AND (e.grant_snapshot_ref->>'scopeHash')=encode(g.scope_hash,'hex')
          AND NOT EXISTS (
              SELECT 1 FROM execution.readiness_evaluations newer
              WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number
          )
          AND NOT EXISTS (
              SELECT 1 FROM execution.readiness_evaluation_events invalidated
              WHERE invalidated.evaluation_id=e.id AND invalidated.event_type='readiness_evaluation.stale'
          )
        FOR SHARE OF g
    """), params | {"task_version": run.row_version})
    if not isinstance(expires, datetime):
        raise unavailable
    authority = RunScope(scope.worker_run_id, scope.organization_id, scope.project_id, run.epic_id, run.task_id)
    return authority, min(expires, run.deadline_at) if run.deadline_at is not None else expires
