"""Backend Unit of Work for a WorkerRun readiness decision."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from uuid import UUID

from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.context import worker_context_resources
from ai_res.application.plan_execution import is_plan_materialization_wait, lock_plan_worker_assignment
from ai_res.application.plan_primary_preparation import load_plan_primary_preparation_event, load_plan_rework_preparation_event
from ai_res.application.readiness_dispatch import load_primary_manager_assessment
from ai_res.db.cas import canonical_json
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.events.aggregate_events import EventSpec, append_event
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.readiness.gate import CheckCode, CheckResult, Verdict
from ai_res.modules.readiness.repository import GateEventScope, NewCheck, NewEvaluation, ReadinessRepository
from ai_res.modules.readiness.snapshot import GateSnapshot, ManagerAssessment, evaluate_snapshot
from ai_res.modules.worker_runs.repository import WORKER_RUN_KIND, WorkerRunRepository
from ai_res.platform.clock import require_utc, utc_now
from ai_res.platform.ports import AuditOutcome, AuditRecord
from ai_res.platform.problems import ErrorCode, ProblemError

_EVALUATED = metrics.get_meter(__name__).create_counter("ai_res.readiness.evaluation.prepared")
_AUDIT_OUTCOMES = {"READY": AuditOutcome.SUCCEEDED, "BLOCKED": AuditOutcome.DENIED}
_PREPARED_GATE_REQUEST = "PLAN_PRIMARY_GATE_REQUESTED"


async def record_current_evaluation(
    session: AsyncSession, evaluation: NewEvaluation, checks: Sequence[NewCheck], *,
    snapshot: GateSnapshot, manager: ManagerAssessment | None, correlation_id: UUID, requested_at: datetime,
    stale_evaluation_id: UUID | None = None, rework_decision_event_id: UUID | None = None,
    previous_blocked_evaluation_id: UUID | None = None,
    preparing_plan_assignment_id: UUID | None = None,
    previous_prepared_error_evaluation_id: UUID | None = None,
) -> UUID:
    """Evaluate trusted Backend inputs and commit the evidence, audit and current pointer together."""
    runs = WorkerRunRepository(session)
    run = await runs.get(evaluation.worker_run_id)
    if run is None:
        raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
    if previous_blocked_evaluation_id is not None and (
        run.status != "BLOCKED" or rework_decision_event_id is not None or stale_evaluation_id is not None
        or evaluation.evaluation_number < 2 or evaluation.evaluation_status != "COMPLETED"
    ):
        raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The WorkerRun is unavailable for blocked readiness retry.")
    retry_error = previous_prepared_error_evaluation_id is not None
    if (retry_error and preparing_plan_assignment_id is None) or (preparing_plan_assignment_id is not None and (
        run.status != ("WAITING_FOR_GATE" if retry_error else "PREPARING")
        or (evaluation.evaluation_number < 2 if retry_error else evaluation.evaluation_number != 1)
        or rework_decision_event_id is not None or previous_blocked_evaluation_id is not None or stale_evaluation_id is not None
    )):
        raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The WorkerRun is unavailable for prepared readiness.")
    if (rework_decision_event_id is None and previous_blocked_evaluation_id is None
            and preparing_plan_assignment_id is None and run.status != "WAITING_FOR_GATE"):
        raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The WorkerRun is unavailable for evaluation.")
    if rework_decision_event_id is not None and (evaluation.evaluation_number != 1 or stale_evaluation_id is not None):
        raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "Rework preparation requires its own initial evaluation.")
    request_cause_id = None
    if (rework_decision_event_id is not None or previous_blocked_evaluation_id is not None or preparing_plan_assignment_id is not None) and (
        evaluation.evaluated_at is not None and require_utc(evaluation.evaluated_at) > utc_now()
    ):
        raise ProblemError(ErrorCode.VALIDATION_ERROR, "The evaluation completion cannot be in the future.")
    if (
        (snapshot.organization_id, snapshot.project_id, snapshot.operation_id, snapshot.worker_run_id, snapshot.task.task_id)
        != (run.organization_id, run.project_id, run.operation_id, run.id, run.task_id)
        or snapshot.task.task_version != evaluation.task_version
        or snapshot.task.plan_version_id != evaluation.plan_version_id
        or snapshot.task.context_package_version_id != evaluation.context_package_version_id
        or snapshot.definition_version_id != evaluation.worker_definition_version_id
        or snapshot.policy_engine_version != evaluation.policy_engine_version
    ):
        raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The current readiness snapshot does not match the evaluation.")
    if evaluation.evaluation_status == "COMPLETED":
        verdicts = tuple(CheckResult(CheckCode(check.check_code), Verdict(check.result)) for check in checks)
        result = evaluate_snapshot(snapshot, verdicts, manager)
        if result.assessment.outcome is None:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "The submitted readiness checks are invalid.")
        observed = {check.check_code: check for check in checks}
        if manager is not None and manager.check(snapshot).verdict is Verdict.PASS:
            observed[CheckCode.SEMANTIC_ASSESSMENT.value] = NewCheck(
                CheckCode.SEMANTIC_ASSESSMENT.value, Verdict.PASS.value, "INFO",
                evidence_refs=tuple({"id": str(ref)} for ref in manager.evidence_refs),
                details={"assessmentId": str(manager.id), "policyVersion": manager.policy_version},
            )
        checks = tuple(
            observed.get(check.code.value, NewCheck(check.code.value, check.verdict.value, "INFO" if check.verdict is Verdict.PASS else "HIGH"))
            for check in result.assessment.checks
        )
        evaluation = replace(evaluation, gate_outcome=result.assessment.outcome, snapshot_hash=result.snapshot_hash,
                             blockers=tuple(code.value for code in result.assessment.blockers),
                              output_contract_hash=bytes.fromhex(snapshot.output_contract_hash) or None)
    elif preparing_plan_assignment_id is not None or snapshot.handoff_decision_id is not None:
        evaluation = replace(evaluation, output_contract_hash=bytes.fromhex(snapshot.output_contract_hash) or None)

    async with session.begin_nested():
        if preparing_plan_assignment_id is not None:
            request_cause_id, correlation_id = await _load_prepared_plan_gate_cause(
                session, snapshot, evaluation, manager, preparing_plan_assignment_id, requested_at, previous_prepared_error_evaluation_id,
            )
        if previous_blocked_evaluation_id is not None:
            request_cause_id = await _load_blocked_retry_cause(
                session, snapshot, evaluation, previous_blocked_evaluation_id, requested_at,
            )
        if rework_decision_event_id is not None:
            ids = {"org": run.organization_id, "project": run.project_id, "operation": run.operation_id, "run": run.id,
                   "decision": rework_decision_event_id, "requested_at": requested_at}
            operation = await session.scalar(text("""
                SELECT id FROM operations.operations
                WHERE (organization_id,project_id,id)=(:org,:project,:operation) AND status='RUNNING'
                FOR SHARE
            """), ids)
            if operation is None:
                raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The rework Operation is unavailable for evaluation.")
            bound = await session.scalar(text("""
                SELECT w.id FROM agents.worker_runs w
                JOIN agents.worker_run_events history ON (history.worker_run_id,history.aggregate_sequence,history.aggregate_version)=
                    (w.id,w.last_event_sequence,w.row_version)
                WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:run)
                  AND w.derivation_reason='REWORK' AND w.rework_source_event_id=:decision
                  AND w.status='CREATED' AND w.latest_readiness_evaluation_id IS NULL AND w.started_with_readiness_evaluation_id IS NULL
                  AND history.occurred_at<=:requested_at
                FOR NO KEY UPDATE OF w
            """), ids)
            if bound is None:
                raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The WorkerRun is unavailable for initial rework evaluation.")
            prepared = await runs.transition(run, "PREPARING", EventSpec(
                "worker_run.preparation_started", 1, "SYSTEM", correlation_id, (DOMAIN_DESTINATION,),
                {"contextPackageVersionId": str(run.context_package_version_id)}, causation_id=rework_decision_event_id,
                from_status="CREATED", to_status="PREPARING", occurred_at=requested_at,
            ))
            run = replace(run, status="PREPARING", row_version=prepared.row_version)
            request_cause_id = prepared.event_id
        evaluation_id = await ReadinessRepository(session).record_with_events(
            evaluation, checks, requested_at=requested_at, stale_evaluation_id=stale_evaluation_id,
            ready_snapshot=snapshot if evaluation.gate_outcome == "READY" else None,
            scope=GateEventScope(organization_id=run.organization_id, project_id=run.project_id, operation_id=run.operation_id,
                                 task_id=run.task_id, correlation_id=correlation_id),
        )
        fields = {
            "readinessEvaluationId": str(evaluation_id), "evaluationStatus": evaluation.evaluation_status,
            "snapshotHash": evaluation.snapshot_hash.hex(),
        }
        if evaluation.gate_outcome is not None:
            fields["outcome"] = evaluation.gate_outcome
        request_event_id = None
        if request_cause_id is not None:
            request = EventSpec(
                "worker_run.gate_evaluation_requested", 1, "SYSTEM", correlation_id, (DOMAIN_DESTINATION,),
                {"readinessEvaluationId": str(evaluation_id)}, causation_id=request_cause_id,
                reason_code=_PREPARED_GATE_REQUEST if preparing_plan_assignment_id is not None else None,
                occurred_at=requested_at,
            )
            if retry_error:
                requested = await append_event(
                    session, WORKER_RUN_KIND, aggregate_id=run.id, organization_id=run.organization_id, project_id=run.project_id,
                    operation_id=run.operation_id, expected_version=run.row_version, spec=request,
                )
            else:
                requested = await runs.transition(run, "WAITING_FOR_GATE", replace(
                    request, from_status=run.status, to_status="WAITING_FOR_GATE",
                ))
            request_event_id = requested.event_id
            run = replace(run, status="WAITING_FOR_GATE", row_version=requested.row_version)
        event = EventSpec(
            "worker_run.gate_evaluation_completed", 1, "SYSTEM", correlation_id, (DOMAIN_DESTINATION,), fields,
            causation_id=request_event_id, occurred_at=evaluation.evaluated_at if request_cause_id is not None else None,
        )
        if evaluation.gate_outcome == "BLOCKED":
            await runs.transition(run, "BLOCKED", replace(event, from_status=run.status, to_status="BLOCKED"),
                                  latest_readiness_evaluation_id=evaluation_id)
        else:
            await append_event(
                session, WORKER_RUN_KIND, aggregate_id=run.id, organization_id=run.organization_id, project_id=run.project_id,
                operation_id=run.operation_id, expected_version=run.row_version, spec=event,
                changes={"latest_readiness_evaluation_id": evaluation_id},
            )
        outcome = evaluation.gate_outcome or "EVALUATOR_ERROR"
        await SqlAuditWriter(session).write(AuditRecord(
            action="READINESS_EVALUATED", outcome=_AUDIT_OUTCOMES.get(outcome, AuditOutcome.FAILED),
            actor_type="SYSTEM", resource_type="WORKER_RUN", resource_id=str(run.id),
            organization_id=str(run.organization_id), project_id=str(run.project_id), request_id=str(correlation_id), details=fields,
        ))
    _EVALUATED.add(1, {"outcome": outcome})
    return evaluation_id


async def _load_prepared_plan_gate_cause(
    session: AsyncSession, snapshot: GateSnapshot, evaluation: NewEvaluation, manager: ManagerAssessment | None,
    assignment_id: UUID, requested_at: datetime, previous_error_id: UUID | None,
) -> tuple[UUID, UUID]:
    unavailable = ProblemError(ErrorCode.VERSION_CONFLICT, "The initial Plan Worker preparation changed.")
    correlation = await lock_plan_worker_assignment(
        session, assignment_id=assignment_id, operation_id=snapshot.operation_id,
        organization_id=snapshot.organization_id, project_id=snapshot.project_id,
    )
    if correlation is None:
        raise unavailable
    operation = await OperationRepository(session).get(snapshot.operation_id, lock=True)
    if operation is None or operation.operation_type != "PLAN_EXECUTION" or operation.status not in {"RUNNING", "WAITING_FOR_DEPENDENCY"}:
        raise unavailable
    if operation.status == "WAITING_FOR_DEPENDENCY" and not await is_plan_materialization_wait(session, operation.id, correlation):
        raise unavailable
    scope = {"org": snapshot.organization_id, "project": snapshot.project_id, "operation": snapshot.operation_id,
             "run": snapshot.worker_run_id, "task": snapshot.task.task_id, "task_version": snapshot.task.task_version}
    locked = await session.scalar(text("""
        SELECT w.id FROM agents.worker_runs w
        JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=(w.organization_id,w.project_id,w.operation_id,w.task_id)
        WHERE (w.organization_id,w.project_id,w.operation_id,w.id,w.task_id)=(:org,:project,:operation,:run,:task)
          AND t.row_version=:task_version
        FOR NO KEY UPDATE OF w FOR SHARE OF t
    """), scope)
    if locked is None:
        raise unavailable
    if previous_error_id is None:
        cause = await _prepared_rework_cause(session, snapshot, require_current=True)
        if cause is None:
            cause = await load_plan_primary_preparation_event(
                session, organization_id=snapshot.organization_id, project_id=snapshot.project_id,
                operation_id=snapshot.operation_id, worker_run_id=snapshot.worker_run_id,
            )
        if cause is None:
            from ai_res.application.plan_qa_gate import load_plan_qa_preparation_event
            cause = await load_plan_qa_preparation_event(
                session, organization_id=snapshot.organization_id, project_id=snapshot.project_id,
                operation_id=snapshot.operation_id, worker_run_id=snapshot.worker_run_id,
            )
    else:
        cause = await _load_prepared_gate_error_cause(session, snapshot, evaluation, previous_error_id)
    if cause is None:
        raise unavailable
    event_id, prepared_at = cause
    if not prepared_at <= require_utc(requested_at) <= utc_now():
        raise unavailable
    current = await load_primary_manager_assessment(session, snapshot, required=True, operation_assignment_id=assignment_id)
    if manager is None or manager != current:
        raise unavailable
    grant = snapshot.worker_grant
    if grant is None or evaluation.grant_snapshot_ref != grant.as_snapshot_ref():
        raise ProblemError(ErrorCode.VERSION_CONFLICT, "The preparing WorkerRun requires its exact grant and budget.")
    context = await ContextRepository(session).load(snapshot.organization_id, snapshot.project_id, snapshot.task.context_package_version_id)
    if context.content_hash != snapshot.task.context_manifest_hash:
        raise unavailable
    resources = worker_context_resources(context)
    expires_at = await session.scalar(text("""
        SELECT LEAST(g.expires_at,w.deadline_at) FROM execution.worker_run_grants g
        JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.id)=(g.organization_id,g.project_id,g.worker_run_id)
        JOIN execution.worker_run_budgets b ON (b.organization_id,b.project_id,b.worker_run_id,b.grant_id)=
            (g.organization_id,g.project_id,g.worker_run_id,g.id)
        WHERE (g.organization_id,g.project_id,g.worker_run_id,g.id)=(:org,:project,:run,:grant)
          AND g.policy_version=:policy AND encode(g.scope_hash,'hex')=:hash
          AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
          AND g.scope_snapshot->'resources' @> CAST(:resources AS jsonb)
          AND jsonb_array_length(g.scope_snapshot->'resources')=:resource_count
          AND g.scope_snapshot->>'budgetProfileVersion'=:profile AND b.budget_profile_version=:profile
          AND g.revoked_at IS NULL
        FOR SHARE OF g
    """), scope | {"grant": grant.id, "hash": grant.scope_hash, "policy": snapshot.policy_engine_version,
                   "profile": evaluation.budget_profile_version, "resources": canonical_json(resources), "resource_count": len(resources)})
    if expires_at is None or not await session.scalar(text("SELECT :expiry > clock_timestamp()"), {"expiry": expires_at}):
        raise ProblemError(ErrorCode.VERSION_CONFLICT, "The preparing WorkerRun requires its exact grant and budget.")
    return event_id, correlation


async def _prepared_rework_cause(
    session: AsyncSession, snapshot: GateSnapshot, *, require_current: bool = False,
) -> tuple[UUID, datetime] | None:
    if snapshot.manager_assessment_id is None:
        return None
    return await load_plan_rework_preparation_event(
        session, organization_id=snapshot.organization_id, project_id=snapshot.project_id, worker_run_id=snapshot.worker_run_id,
        decision_id=snapshot.manager_assessment_id, require_current=require_current,
    )


async def _load_prepared_gate_error_cause(
    session: AsyncSession, snapshot: GateSnapshot, evaluation: NewEvaluation, previous_id: UUID,
) -> tuple[UUID, datetime] | None:
    """Verify the latest technical failure and unchanged Worker intent before retry."""
    from ai_res.application.plan_qa_gate import load_plan_qa_preparation_event
    rework_prepared = await _prepared_rework_cause(session, snapshot) is not None
    qa_prepared = await load_plan_qa_preparation_event(
        session, organization_id=snapshot.organization_id, project_id=snapshot.project_id,
        operation_id=snapshot.operation_id, worker_run_id=snapshot.worker_run_id, require_current=False,
    ) is not None
    previous = (await session.execute(text("""
        SELECT completed.event_id,completed.occurred_at FROM agents.worker_runs w
        JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.latest_readiness_evaluation_id)
        JOIN agents.worker_run_events completed ON (completed.worker_run_id,completed.aggregate_version,completed.aggregate_sequence)=
            (w.id,w.row_version,w.last_event_sequence)
        LEFT JOIN agents.worker_run_events requested ON (requested.worker_run_id,requested.event_id)=(w.id,completed.causation_id)
        WHERE (w.organization_id,w.project_id,w.operation_id,w.id) = (:org,:project,:operation,:run)
          AND w.status='WAITING_FOR_GATE' AND w.started_with_readiness_evaluation_id IS NULL
          AND ((w.attempt_number=1 AND w.derivation_reason IS NULL AND w.derived_from_worker_run_id IS NULL)
            OR (:qa_prepared AND w.derivation_reason='INDEPENDENT_REVIEW' AND w.derived_from_worker_run_id IS NOT NULL)
            OR (:rework_prepared AND w.derivation_reason='REWORK')
            OR (w.derivation_reason IS NULL AND w.derived_from_worker_run_id IS NULL AND EXISTS (
                SELECT 1 FROM agents.worker_coordination_manager_decisions m
                JOIN agents.worker_coordination_requests r
                  ON (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=(m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)
                WHERE (m.organization_id,m.project_id,m.approved_child_run_id,m.id,m.handoff_disposition_ref)=
                      (:org,:project,:run,:handoff,:handoff)
                  AND r.request_type='HANDOFF' AND m.outcome='APPROVE'
            )))
          AND (e.id,e.evaluation_number,e.evaluation_status)=(:previous,:number,'EVALUATOR_ERROR') AND e.gate_outcome IS NULL
          AND (e.task_version,e.plan_version_id,e.worker_definition_version_id,e.context_package_version_id)=
              (:task_version,:plan,:definition,:context)
           AND (e.output_contract_version,e.budget_profile_version,e.grant_snapshot_ref)=(:output_version,:budget,CAST(:grant AS jsonb))
           AND e.output_contract_hash IS NOT DISTINCT FROM :output_hash
          AND (completed.event_type,completed.schema_version,completed.actor_type)=('worker_run.gate_evaluation_completed',1,'SYSTEM')
          AND completed.data->>'evaluationStatus'='EVALUATOR_ERROR' AND completed.data->>'readinessEvaluationId'=e.id::text
          AND completed.data->>'snapshotHash'=encode(e.snapshot_hash,'hex')
          AND (
              ((requested.event_type,requested.schema_version,requested.actor_type,requested.reason_code)=
                  ('worker_run.gate_evaluation_requested',1,'SYSTEM',:request_reason)
               AND requested.data->>'readinessEvaluationId'=e.id::text)
              OR (CAST(:handoff AS uuid) IS NOT NULL AND e.evaluation_number=1 AND completed.causation_id IS NULL)
          )
          AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
              WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number)
          AND NOT EXISTS (SELECT 1 FROM execution.readiness_dispatch_leases lease WHERE lease.worker_run_id=w.id)
          AND NOT EXISTS (SELECT 1 FROM platform.worker_dispatch_assignments assignment WHERE assignment.worker_run_id=w.id)
          AND NOT EXISTS (SELECT 1 FROM agents.worker_coordination_executions binding WHERE binding.child_worker_run_id=w.id)
    """), {"org": snapshot.organization_id, "project": snapshot.project_id, "operation": snapshot.operation_id, "run": snapshot.worker_run_id,
           "previous": previous_id, "number": evaluation.evaluation_number - 1, "task_version": snapshot.task.task_version,
           "plan": snapshot.task.plan_version_id, "definition": snapshot.definition_version_id, "context": snapshot.task.context_package_version_id,
           "output_version": evaluation.output_contract_version, "output_hash": bytes.fromhex(snapshot.output_contract_hash) or None,
           "budget": evaluation.budget_profile_version, "grant": canonical_json(evaluation.grant_snapshot_ref),
           "request_reason": _PREPARED_GATE_REQUEST, "qa_prepared": qa_prepared, "rework_prepared": rework_prepared,
           "handoff": snapshot.handoff_decision_id})).one_or_none()
    return (previous.event_id, previous.occurred_at) if previous is not None else None


async def _load_blocked_retry_cause(
    session: AsyncSession, snapshot: GateSnapshot, evaluation: NewEvaluation, previous_id: UUID, requested_at: datetime,
) -> UUID:
    """Lock the exact unstarted root Run and verify its prior denial and intent."""
    grant = snapshot.worker_grant
    if grant is None or evaluation.grant_snapshot_ref != grant.as_snapshot_ref():
        raise ProblemError(ErrorCode.VERSION_CONFLICT, "The blocked WorkerRun requires its existing grant.")
    from ai_res.application.plan_qa_gate import load_plan_qa_preparation_event
    rework_prepared = await _prepared_rework_cause(session, snapshot) is not None
    qa_prepared = await load_plan_qa_preparation_event(
        session, organization_id=snapshot.organization_id, project_id=snapshot.project_id,
        operation_id=snapshot.operation_id, worker_run_id=snapshot.worker_run_id, require_current=False,
    ) is not None
    event_id: UUID | None = await session.scalar(text("""
        SELECT history.event_id
        FROM agents.worker_runs w
        JOIN work.tasks t ON (t.id,t.organization_id,t.project_id,t.operation_id)=(w.task_id,w.organization_id,w.project_id,w.operation_id)
        JOIN execution.readiness_evaluations previous ON (previous.worker_run_id,previous.id)=(w.id,w.latest_readiness_evaluation_id)
        JOIN agents.worker_run_events history ON (history.worker_run_id,history.aggregate_sequence,history.aggregate_version)=
            (w.id,w.last_event_sequence,w.row_version)
        WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:run)
          AND (w.task_id,w.worker_definition_version_id,w.context_package_version_id,w.output_contract_version)=
            (:task,:definition,:context,:output_version)
          AND t.row_version=:task_version AND w.status='BLOCKED' AND w.started_with_readiness_evaluation_id IS NULL
          AND ((w.derivation_reason IS NULL AND w.derived_from_worker_run_id IS NULL)
            OR (:qa_prepared AND w.derivation_reason='INDEPENDENT_REVIEW' AND w.derived_from_worker_run_id IS NOT NULL)
            OR (:rework_prepared AND w.derivation_reason='REWORK'))
          AND NOT EXISTS (SELECT 1 FROM agents.worker_coordination_executions binding
              WHERE (binding.organization_id,binding.project_id,binding.child_worker_run_id)=(w.organization_id,w.project_id,w.id))
          AND previous.id=:previous AND previous.evaluation_number=:number
          AND (previous.evaluation_status,previous.gate_outcome)=('COMPLETED','BLOCKED')
          AND (previous.task_version,previous.plan_version_id,previous.worker_definition_version_id,previous.context_package_version_id)=
            (:task_version,:plan,:definition,:context)
           AND (previous.output_contract_version,previous.budget_profile_version)=(:output_version,:budget)
           AND previous.output_contract_hash IS NOT DISTINCT FROM :output_hash
          AND previous.grant_snapshot_ref=CAST(:grant AS jsonb)
          AND (history.event_type,history.schema_version,history.from_status,history.to_status)=
            ('worker_run.gate_evaluation_completed',1,'WAITING_FOR_GATE','BLOCKED')
          AND history.data->>'readinessEvaluationId'=CAST(:previous AS text)
          AND history.data->>'snapshotHash'=encode(previous.snapshot_hash,'hex')
          AND history.actor_type='SYSTEM' AND history.occurred_at<=:requested_at
          AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
              WHERE newer.worker_run_id=w.id AND newer.evaluation_number>previous.evaluation_number)
          AND NOT EXISTS (
              SELECT 1 FROM execution.readiness_dispatch_leases lease WHERE lease.worker_run_id=w.id
                AND (lease.expires_at>:requested_at OR NOT EXISTS (
                    SELECT 1 FROM execution.readiness_evaluation_events stale
                    JOIN execution.readiness_evaluations replacement ON
                        replacement.worker_run_id=w.id AND replacement.id::text=stale.data->>'supersededBy'
                    WHERE stale.evaluation_id=lease.evaluation_id AND stale.event_type='readiness_evaluation.stale'
                      AND replacement.evaluation_number<=previous.evaluation_number
                ))
          )
          AND NOT EXISTS (
              SELECT 1 FROM platform.worker_dispatch_assignments assignment WHERE assignment.worker_run_id=w.id
                AND NOT EXISTS (SELECT 1 FROM execution.readiness_dispatch_leases lease
                    WHERE (lease.worker_run_id,lease.evaluation_id)=(w.id,assignment.evaluation_id))
          )
        FOR NO KEY UPDATE OF w FOR SHARE OF t
    """), {
        "qa_prepared": qa_prepared, "rework_prepared": rework_prepared,
        "org": snapshot.organization_id, "project": snapshot.project_id, "operation": snapshot.operation_id,
        "run": snapshot.worker_run_id, "task": snapshot.task.task_id, "previous": previous_id, "number": evaluation.evaluation_number - 1,
        "task_version": snapshot.task.task_version, "plan": snapshot.task.plan_version_id, "definition": snapshot.definition_version_id,
        "context": snapshot.task.context_package_version_id, "output_version": evaluation.output_contract_version,
        "output_hash": bytes.fromhex(snapshot.output_contract_hash) or None, "budget": evaluation.budget_profile_version,
        "grant": canonical_json(grant.as_snapshot_ref()), "requested_at": require_utc(requested_at),
    })
    if event_id is None:
        raise ProblemError(ErrorCode.VERSION_CONFLICT, "The previous blocked evaluation or WorkerRun intent changed.")
    return event_id
