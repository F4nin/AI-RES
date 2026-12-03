"""Materialize an unstarted root PRIMARY from a committed Manager decision."""

from datetime import datetime
from hashlib import sha256
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.context import context_resources_current
from ai_res.application.plan_acceptance_policy import PlanAcceptanceBinding
from ai_res.application.plan_execution import is_plan_materialization_wait, lock_plan_worker_assignment
from ai_res.db.cas import canonical_json
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.rules.types import canonical_hash
from ai_res.modules.tasks.plan_versions import PlanSnapshot
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision
from ai_res.platform.ports import AuditOutcome, AuditRecord
from ai_res.platform.problems import ErrorCode, ProblemError

PLAN_PRIMARY_CANDIDATE_PREPARED = "PLAN_PRIMARY_CANDIDATE_PREPARED"
PLAN_PRIMARY_PREPARATION_STARTED = "PLAN_PRIMARY_PREPARATION_STARTED"
PLAN_REWORK_PREPARATION_STARTED = "PLAN_REWORK_PREPARATION_STARTED"


async def load_plan_primary_preparation_event(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, operation_id: UUID, worker_run_id: UUID,
) -> tuple[UUID, datetime] | None:
    """Read the current Task-ready and preparation chain under the caller's Run and Task locks."""
    prepared = (await session.execute(text("""
        SELECT preparation.event_id,preparation.occurred_at
        FROM agents.worker_runs w
        JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=(w.organization_id,w.project_id,w.operation_id,w.task_id)
        JOIN agents.worker_run_events preparation ON (preparation.worker_run_id,preparation.aggregate_version,preparation.aggregate_sequence)=
            (w.id,w.row_version,w.last_event_sequence)
        JOIN agents.worker_run_events creation ON (creation.worker_run_id,creation.event_id)=
            (w.id,preparation.causation_id)
        JOIN work.task_events ready ON (ready.task_id,ready.event_id,ready.aggregate_version,ready.aggregate_sequence)=
            (t.id,creation.causation_id,t.row_version,t.last_event_sequence)
        WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:run)
          AND w.status='PREPARING' AND t.status='READY'
          AND (t.derived_from_task_id IS NULL OR EXISTS (
              SELECT 1 FROM work.plan_item_tasks item
              JOIN work.plan_executions execution ON (execution.organization_id,execution.project_id,execution.operation_id)=
                  (item.organization_id,item.project_id,item.operation_id)
              JOIN work.plan_versions version ON (version.organization_id,version.project_id,version.id)=
                  (execution.organization_id,execution.project_id,execution.plan_version_id)
              JOIN LATERAL jsonb_array_elements(version.snapshot->'items') planned(spec) ON planned.spec->>'id'=item.item_id::text
              WHERE (item.organization_id,item.project_id,item.operation_id,item.task_id)=(t.organization_id,t.project_id,t.operation_id,t.id)
                AND planned.spec #>> '{delegated_coordination,source_task_id}'=t.derived_from_task_id::text
          ))
          AND w.attempt_number=1 AND w.latest_readiness_evaluation_id IS NULL AND w.started_with_readiness_evaluation_id IS NULL
          AND w.derivation_reason IS NULL AND w.derived_from_worker_run_id IS NULL
          AND NOT EXISTS (SELECT 1 FROM agents.worker_coordination_executions binding
              WHERE (binding.organization_id,binding.project_id,binding.child_worker_run_id)=(w.organization_id,w.project_id,w.id))
          AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations evaluation WHERE evaluation.worker_run_id=w.id)
          AND (preparation.event_type,preparation.schema_version,preparation.actor_type,
               preparation.from_status,preparation.to_status,preparation.reason_code)=
              ('worker_run.preparation_started',1,'SYSTEM','CREATED','PREPARING',:preparation_reason)
          AND preparation.data->>'contextPackageVersionId'=w.context_package_version_id::text
          AND (creation.aggregate_sequence,creation.event_type,creation.schema_version,creation.actor_type,creation.reason_code)=
              (1,'worker_run.created',1,'SYSTEM',:creation_reason)
          AND (ready.event_type,ready.schema_version,ready.actor_type,ready.from_status,ready.to_status)=
              ('task.ready',1,'SYSTEM','APPROVED','READY')
    """), {"org": organization_id, "project": project_id, "operation": operation_id, "run": worker_run_id,
           "preparation_reason": PLAN_PRIMARY_PREPARATION_STARTED, "creation_reason": PLAN_PRIMARY_CANDIDATE_PREPARED})).one_or_none()
    return (prepared.event_id, prepared.occurred_at) if prepared is not None else None


async def load_plan_rework_preparation_event(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, worker_run_id: UUID,
    decision_id: UUID, require_current: bool = False,
) -> tuple[UUID, datetime] | None:
    """Bind the signed current assessment to the immutable same-Task rework preparation."""
    prepared = (await session.execute(text("""
        SELECT preparation.event_id,preparation.occurred_at
        FROM agents.worker_runs run
        JOIN agents.worker_runs parent ON (parent.organization_id,parent.project_id,parent.operation_id,parent.task_id,parent.id)=
            (run.organization_id,run.project_id,run.operation_id,run.task_id,run.derived_from_worker_run_id)
        JOIN agents.worker_run_events rejected ON (rejected.worker_run_id,rejected.event_id)=(parent.id,run.rework_source_event_id)
        JOIN agents.worker_run_events preparation ON (preparation.worker_run_id,preparation.aggregate_sequence)=(run.id,3)
        JOIN agents.worker_run_events derived ON (derived.worker_run_id,derived.event_id,derived.aggregate_sequence)=
            (run.id,preparation.causation_id,2)
        JOIN governance.plan_worker_readiness_decisions original ON (original.organization_id,original.project_id,original.operation_id)=
            (run.organization_id,run.project_id,run.operation_id) AND original.id::text=preparation.data->>'decisionId'
        JOIN governance.manager_worker_result_decisions opinion ON
            (opinion.organization_id,opinion.project_id,opinion.operation_id,opinion.assignment_id,opinion.workflow_run_id,
             opinion.worker_run_id,opinion.id)=
            (run.organization_id,run.project_id,run.operation_id,original.assignment_id,original.workflow_run_id,parent.id,rejected.causation_id)
        JOIN governance.plan_worker_readiness_decisions assessment ON
            (assessment.organization_id,assessment.project_id,assessment.operation_id,assessment.assignment_id,assessment.workflow_run_id,
             assessment.plan_item_id,assessment.policy_version)=
            (original.organization_id,original.project_id,original.operation_id,original.assignment_id,original.workflow_run_id,
             original.plan_item_id,original.policy_version)
        JOIN work.plan_executions execution ON (execution.organization_id,execution.project_id,execution.operation_id)=
            (run.organization_id,run.project_id,run.operation_id)
        JOIN work.plan_versions version ON (version.organization_id,version.project_id,version.id)=
            (execution.organization_id,execution.project_id,execution.plan_version_id)
        JOIN work.plans plan ON (plan.organization_id,plan.project_id,plan.id,plan.last_version)=
            (version.organization_id,version.project_id,version.plan_id,version.version_number)
        WHERE (run.organization_id,run.project_id,run.id)=(:org,:project,:run)
          AND run.derivation_reason='REWORK' AND run.started_with_readiness_evaluation_id IS NULL
          AND execution.matches_primary_worker_lineage(run.organization_id,run.project_id,run.id,parent.id)
          AND opinion.decision->>'outcome'='REQUIRE_REWORK' AND rejected.actor_id=opinion.assignment_id
          AND (preparation.event_type,preparation.schema_version,preparation.actor_type,preparation.reason_code,
               preparation.from_status,preparation.to_status)=('worker_run.preparation_started',1,'SYSTEM',:reason,'CREATED','PREPARING')
          AND preparation.data->>'contextPackageVersionId'=run.context_package_version_id::text
          AND assessment.id=:decision AND original.ordinal<=assessment.ordinal AND original.recorded_at>derived.occurred_at
          AND original.decision->>'outcome'='READY'
          AND (original.decision->>'taskId',original.decision->>'workerDefinitionVersionId',original.decision->>'contextPackageVersionId')=
              (run.task_id::text,run.worker_definition_version_id::text,run.context_package_version_id::text)
          AND (assessment.decision->>'taskId',assessment.decision->>'workerDefinitionVersionId',assessment.decision->>'contextPackageVersionId')=
              (run.task_id::text,run.worker_definition_version_id::text,run.context_package_version_id::text)
          AND (NOT :require_current OR (run.status,run.last_event_sequence,run.row_version)=('PREPARING',3,preparation.aggregate_version)
               AND run.latest_readiness_evaluation_id IS NULL
               AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations e WHERE e.worker_run_id=run.id))
          AND NOT EXISTS (SELECT 1 FROM agents.worker_coordination_executions binding
              WHERE (binding.organization_id,binding.project_id,binding.child_worker_run_id)=(run.organization_id,run.project_id,run.id))
          AND NOT EXISTS (SELECT 1 FROM agents.worker_runs newer
              WHERE (newer.organization_id,newer.project_id,newer.operation_id,newer.task_id)=
                    (run.organization_id,run.project_id,run.operation_id,run.task_id)
                AND newer.derivation_reason IS DISTINCT FROM 'INDEPENDENT_REVIEW' AND newer.attempt_number>run.attempt_number)
        FOR SHARE OF plan
    """), {"org": organization_id, "project": project_id, "run": worker_run_id, "decision": decision_id,
           "reason": PLAN_REWORK_PREPARATION_STARTED, "require_current": require_current})).one_or_none()
    return (prepared.event_id, prepared.occurred_at) if prepared is not None else None


def _unavailable() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Plan Worker candidate unavailable.")


async def prepare_plan_primary_candidate(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, operation_id: UUID, assignment_id: UUID,
    decision_id: UUID, policy_version: str,
) -> UUID:
    """Prepare one candidate in a trusted tenant UoW with the applicable Policy release."""
    return await _prepare_plan_primary(
        session, organization_id=organization_id, project_id=project_id, operation_id=operation_id, assignment_id=assignment_id,
        decision_id=decision_id, policy_version=policy_version, worker_run_id=None,
    )


async def begin_plan_primary_preparation(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, operation_id: UUID, assignment_id: UUID,
    decision_id: UUID, policy_version: str, worker_run_id: UUID,
) -> UUID:
    """Begin preparation of the exact already-created candidate after refreshing its binding."""
    return await _prepare_plan_primary(
        session, organization_id=organization_id, project_id=project_id, operation_id=operation_id, assignment_id=assignment_id,
        decision_id=decision_id, policy_version=policy_version, worker_run_id=worker_run_id,
    )


async def begin_plan_rework_preparation(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, operation_id: UUID, assignment_id: UUID,
    decision_id: UUID, policy_version: str, worker_run_id: UUID, binding: PlanAcceptanceBinding,
) -> UUID:
    """Bind an existing same-Task rework candidate to a new Manager assessment."""
    if not isinstance(binding, PlanAcceptanceBinding):
        raise ValueError("A rework Run requires an exact Plan acceptance binding.")
    return await _prepare_plan_primary(
        session, organization_id=organization_id, project_id=project_id, operation_id=operation_id, assignment_id=assignment_id,
        decision_id=decision_id, policy_version=policy_version, worker_run_id=worker_run_id, rework=True, rework_binding=binding,
    )


async def _prepare_plan_primary(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, operation_id: UUID, assignment_id: UUID,
    decision_id: UUID, policy_version: str, worker_run_id: UUID | None, rework: bool = False,
    rework_binding: PlanAcceptanceBinding | None = None,
) -> UUID:
    async with session.begin_nested():
        if await session.scalar(text("SHOW transaction_isolation")) != "read committed":
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Plan Worker preparation requires read committed isolation.")
        correlation = await lock_plan_worker_assignment(
            session, assignment_id=assignment_id, operation_id=operation_id, organization_id=organization_id, project_id=project_id,
        )
        if correlation is None:
            raise _unavailable()
        operation = await OperationRepository(session).get(operation_id, lock=True)
        if (operation is None or (operation.organization_id, operation.project_id) != (organization_id, project_id)
                or operation.operation_type != "PLAN_EXECUTION" or operation.status not in {"RUNNING", "WAITING_FOR_DEPENDENCY"}):
            raise _unavailable()
        if rework and operation.status != "RUNNING":
            raise _unavailable()
        if operation.status == "WAITING_FOR_DEPENDENCY" and not await is_plan_materialization_wait(session, operation_id, correlation):
            raise _unavailable()
        scope = {"org": organization_id, "project": project_id, "operation": operation_id}
        # Manager recording holds an Operation SHARE lock through decision insertion.
        raw = await session.scalar(text("""
            SELECT decision.decision FROM governance.plan_worker_readiness_decisions decision
            JOIN platform.operation_execution_assignments parent
              ON (parent.organization_id,parent.project_id,parent.operation_id,parent.id,parent.workflow_run_id)=
                 (decision.organization_id,decision.project_id,decision.operation_id,decision.assignment_id,decision.workflow_run_id)
            WHERE (decision.organization_id,decision.project_id,decision.operation_id,decision.assignment_id,decision.id)=
                  (:org,:project,:operation,:assignment,:decision)
              AND decision.policy_version=:policy AND decision.decision->>'outcome'='READY'
              AND NOT EXISTS (
                  SELECT 1 FROM governance.plan_worker_readiness_decisions later
                  WHERE (later.organization_id,later.project_id,later.operation_id,later.plan_item_id)=
                        (decision.organization_id,decision.project_id,decision.operation_id,decision.plan_item_id)
                    AND later.ordinal>decision.ordinal
              )
        """), scope | {"assignment": assignment_id, "decision": decision_id, "policy": policy_version})
        if raw is None:
            raise _unavailable()
        try:
            decision = PlanWorkerReadinessDecision.model_validate(raw)
        except ValidationError:
            raise _unavailable() from None
        await session.execute(text("""
            SELECT pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS text),0))
        """), {"definition": decision.worker_definition_version_id})
        bound = (await session.execute(text("""
            SELECT t.title,t.description,t.task_type,t.acceptance_criteria,t.derived_from_task_id,ready.event_id,
                   v.snapshot,v.content_hash,approval.approved_items,definition.input_contract_version,definition.output_contract_version
            FROM work.tasks t
            JOIN work.task_events ready ON (ready.task_id,ready.aggregate_version,ready.aggregate_sequence)=
                (t.id,t.row_version,t.last_event_sequence)
            JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                (t.organization_id,t.project_id,t.operation_id,t.id)
            JOIN work.plan_executions execution ON (execution.organization_id,execution.project_id,execution.operation_id)=
                (item.organization_id,item.project_id,item.operation_id)
            JOIN work.plan_versions v ON (v.organization_id,v.project_id,v.id)=(execution.organization_id,execution.project_id,execution.plan_version_id)
            JOIN work.plans p ON (p.organization_id,p.project_id,p.id,p.epic_id)=
                (v.organization_id,v.project_id,v.plan_id,t.epic_id)
            JOIN governance.plan_version_decisions approval ON (approval.organization_id,approval.project_id,approval.id,approval.plan_version_id,
                approval.content_hash)=(v.organization_id,v.project_id,execution.decision_id,v.id,v.content_hash)
            JOIN context.context_package_versions cv ON (cv.organization_id,cv.project_id,cv.id)=(t.organization_id,t.project_id,:context)
            JOIN context.context_packages cp ON (cp.organization_id,cp.project_id,cp.id)=(cv.organization_id,cv.project_id,cv.context_package_id)
            JOIN agents.worker_definition_versions definition ON definition.id=:definition AND definition.status='ACTIVE'
            WHERE (t.organization_id,t.project_id,t.operation_id,t.id,t.row_version) = (:org,:project,:operation,:task,:task_version)
              AND t.status='READY' AND (NOT :rework OR t.derived_from_task_id IS NULL)
              AND (ready.event_type,ready.schema_version,ready.actor_type,ready.from_status,ready.to_status)=
                  ('task.ready',1,'SYSTEM','APPROVED','READY')
              AND (v.id,v.content_hash,item.item_id)=(:plan,:plan_hash,:item)
              AND ((NOT :rework AND t.derived_from_task_id IS NULL) OR v.version_number=p.last_version)
              AND approval.decision='APPROVE' AND item.item_id=ANY(approval.approved_items)
              AND (cp.epic_id IS NULL OR cp.epic_id=t.epic_id) AND (cp.task_id IS NULL OR cp.task_id=t.id)
            FOR NO KEY UPDATE OF t FOR SHARE OF p,cp
        """), scope | {"task": decision.task_id, "task_version": decision.task_version, "item": decision.plan_item_id,
                       "rework": rework, "plan": decision.plan_version_id, "plan_hash": bytes.fromhex(decision.plan_hash),
                       "context": decision.context_package_version_id, "definition": decision.worker_definition_version_id})).one_or_none()
        if bound is None or sha256(canonical_json(bound.snapshot).encode()).digest() != bytes(bound.content_hash):
            raise _unavailable()
        try:
            plan = PlanSnapshot.model_validate(bound.snapshot)
            plan.graph().validate_approval(frozenset(bound.approved_items))
            context = await ContextRepository(session).load(organization_id, project_id, decision.context_package_version_id)
            sources_current = await context_resources_current(session, context, lock=True)
        except ValueError:
            raise _unavailable() from None
        except ProblemError as error:
            if error.code in {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.STATE_TRANSITION_NOT_ALLOWED}:
                raise _unavailable() from None
            raise
        item = next((item for item in plan.items if item.id == decision.plan_item_id), None)
        if (item is None or not item.acceptance_criteria
                or (bound.title, bound.description, bound.task_type, bound.acceptance_criteria)
                != (item.title, item.description, item.task_type, list(item.acceptance_criteria))
                or context.content_hash != decision.context_manifest_hash
                or not set(decision.evidence_refs) <= {entry.ref.version_id for entry in context.manifest.items}
                or not sources_current):
            raise _unavailable()
        origin = item.delegated_coordination
        if origin is not None and origin.source_task_id is None:
            raise _unavailable()
        if bound.derived_from_task_id != (None if origin is None else origin.source_task_id):
            raise _unavailable()
        if rework_binding is not None and (
            (decision.plan_version_id, decision.plan_hash, decision.plan_item_id, canonical_hash(list(item.acceptance_criteria)))
            != (rework_binding.plan_version_id, rework_binding.plan_hash, rework_binding.plan_item_id, rework_binding.criteria_hash)
            or len(item.acceptance_criteria) != len(rework_binding.methods)
        ):
            raise _unavailable()
        if rework:
            assert worker_run_id is not None
            await _begin_rework_candidate(
                session, decision, organization_id=organization_id, project_id=project_id, operation_id=operation_id,
                worker_run_id=worker_run_id, assignment_id=assignment_id, correlation=correlation, policy_version=policy_version,
            )
            return worker_run_id
        return await _prepare_candidate(
            session, NewWorkerRun(
                organization_id=organization_id, project_id=project_id, operation_id=operation_id, task_id=decision.task_id,
                worker_definition_version_id=decision.worker_definition_version_id, context_package_version_id=decision.context_package_version_id,
                input_contract_version=bound.input_contract_version, output_contract_version=bound.output_contract_version,
            ), ready_event_id=bound.event_id, correlation=correlation, decision_id=decision_id, policy_version=policy_version,
            worker_run_id=worker_run_id,
        )


async def _begin_rework_candidate(
    session: AsyncSession, decision: PlanWorkerReadinessDecision, *, organization_id: UUID, project_id: UUID,
    operation_id: UUID, worker_run_id: UUID, assignment_id: UUID, correlation: UUID, policy_version: str,
) -> None:
    lineage = (await session.execute(text("""
        SELECT derived.event_id,derived.aggregate_version
        FROM agents.worker_runs run
        JOIN agents.worker_runs author ON (author.organization_id,author.project_id,author.operation_id,author.task_id,author.id)=
            (run.organization_id,run.project_id,run.operation_id,run.task_id,run.derived_from_worker_run_id)
        JOIN agents.worker_run_events rejected ON (rejected.worker_run_id,rejected.event_id)=(author.id,run.rework_source_event_id)
        JOIN governance.manager_worker_result_decisions opinion ON
            (opinion.organization_id,opinion.project_id,opinion.operation_id,opinion.assignment_id,opinion.worker_run_id,opinion.id)=
            (author.organization_id,author.project_id,author.operation_id,:assignment,author.id,rejected.causation_id)
        JOIN agents.worker_run_events derived ON (derived.worker_run_id,derived.aggregate_sequence)=(run.id,2)
        JOIN governance.plan_worker_readiness_decisions ready ON (ready.organization_id,ready.project_id,ready.operation_id,
            ready.assignment_id,ready.workflow_run_id,ready.id)=(run.organization_id,run.project_id,run.operation_id,
            opinion.assignment_id,opinion.workflow_run_id,:decision)
        WHERE (run.organization_id,run.project_id,run.operation_id,run.id,run.task_id)=(:org,:project,:operation,:run,:task)
          AND (run.worker_definition_version_id,run.context_package_version_id)=(:definition,:context)
          AND run.derivation_reason='REWORK' AND run.status IN ('CREATED','PREPARING')
          AND run.latest_readiness_evaluation_id IS NULL AND run.started_with_readiness_evaluation_id IS NULL
          AND opinion.decision->>'outcome'='REQUIRE_REWORK' AND rejected.actor_id=opinion.assignment_id
          AND ready.recorded_at>derived.occurred_at
          AND execution.matches_primary_worker_lineage(run.organization_id,run.project_id,run.id,author.id)
          AND NOT EXISTS (SELECT 1 FROM agents.worker_runs other
              WHERE (other.organization_id,other.project_id,other.operation_id,other.task_id)=
                    (run.organization_id,run.project_id,run.operation_id,run.task_id)
                AND other.id<>run.id AND other.derivation_reason IS DISTINCT FROM 'INDEPENDENT_REVIEW'
                AND other.attempt_number>run.attempt_number)
        FOR NO KEY UPDATE OF run
    """), {"org": organization_id, "project": project_id, "operation": operation_id, "run": worker_run_id, "task": decision.task_id,
           "assignment": assignment_id, "decision": decision.decision_id, "definition": decision.worker_definition_version_id,
           "context": decision.context_package_version_id})).one_or_none()
    if lineage is None:
        raise _unavailable()
    await _begin_preparation(
        session, worker_run_id, created_event_id=lineage.event_id, created_version=lineage.aggregate_version,
        correlation=correlation, decision_id=decision.decision_id, policy_version=policy_version, rework=True,
    )


async def _prepare_candidate(
    session: AsyncSession, candidate: NewWorkerRun, *, ready_event_id: UUID, correlation: UUID, decision_id: UUID, policy_version: str,
    worker_run_id: UUID | None,
) -> UUID:
    existing = (await session.execute(text("""
        SELECT w.id,created.event_id,created.aggregate_version,
          w.latest_readiness_evaluation_id IS NULL
          AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations evaluation WHERE evaluation.worker_run_id=w.id) AS unevaluated,
          (w.operation_id,w.worker_definition_version_id,w.context_package_version_id,w.input_contract_version,w.output_contract_version)=
          (:operation,:definition,:context,:input_contract,:output_contract)
          AND w.derived_from_worker_run_id IS NULL AND w.derivation_reason IS NULL
          AND NOT EXISTS (SELECT 1 FROM agents.worker_coordination_executions binding
              WHERE (binding.organization_id,binding.project_id,binding.child_worker_run_id)=(w.organization_id,w.project_id,w.id)) AS matches
        FROM agents.worker_runs w
        LEFT JOIN agents.worker_run_events created ON created.worker_run_id=w.id
          AND (created.aggregate_sequence,created.event_type,created.schema_version,created.actor_type,created.reason_code,created.causation_id)=
              (1,'worker_run.created',1,'SYSTEM',:reason,:ready_event)
        WHERE (w.organization_id,w.project_id,w.task_id,w.attempt_number)=(:org,:project,:task,1)
        FOR NO KEY UPDATE OF w
    """), {"org": candidate.organization_id, "project": candidate.project_id, "task": candidate.task_id, "operation": candidate.operation_id,
           "definition": candidate.worker_definition_version_id, "context": candidate.context_package_version_id, "reason": PLAN_PRIMARY_CANDIDATE_PREPARED,
           "input_contract": candidate.input_contract_version, "output_contract": candidate.output_contract_version,
           "ready_event": ready_event_id})).one_or_none()
    if worker_run_id is not None:
        if (existing is None or existing.id != worker_run_id or not existing.matches or existing.event_id is None
                or not existing.unevaluated):
            raise _unavailable()
        await _begin_preparation(
            session, worker_run_id, created_event_id=existing.event_id, created_version=existing.aggregate_version,
            correlation=correlation, decision_id=decision_id, policy_version=policy_version,
        )
        return worker_run_id
    if existing is not None:
        if not existing.matches or existing.event_id is None:
            raise ProblemError(ErrorCode.AGGREGATE_VERSION_CONFLICT, "The Plan Task already has a different primary candidate.")
        return UUID(str(existing.id))
    run, _ = await WorkerRunRepository(session).create(candidate, EventSpec(
        "worker_run.created", 1, "SYSTEM", correlation, (DOMAIN_DESTINATION,), {
            "taskId": str(candidate.task_id), "workerDefinitionVersionId": str(candidate.worker_definition_version_id),
            "attemptNumber": candidate.attempt_number,
        }, reason_code=PLAN_PRIMARY_CANDIDATE_PREPARED, causation_id=ready_event_id,
    ))
    await SqlAuditWriter(session).write(AuditRecord(
        action=PLAN_PRIMARY_CANDIDATE_PREPARED, outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM", resource_type="WORKER_RUN", resource_id=str(run.id),
        organization_id=str(candidate.organization_id), project_id=str(candidate.project_id), request_id=str(correlation),
        policy_version=policy_version, details={"decisionId": str(decision_id), "taskId": str(candidate.task_id)},
    ))
    return run.id


async def _begin_preparation(
    session: AsyncSession, run_id: UUID, *, created_event_id: UUID, created_version: int,
    correlation: UUID, decision_id: UUID, policy_version: str, rework: bool = False,
) -> None:
    runs = WorkerRunRepository(session)
    run = await runs.get(run_id)
    if run is None or run.started_with_readiness_evaluation_id is not None:
        raise _unavailable()
    reason = PLAN_REWORK_PREPARATION_STARTED if rework else PLAN_PRIMARY_PREPARATION_STARTED
    if run.status == "PREPARING":
        prepared = await session.scalar(text("""
            SELECT event_id FROM agents.worker_run_events
            WHERE (worker_run_id,aggregate_version,aggregate_sequence)=(:run,:version,:sequence)
              AND (event_type,schema_version,actor_type,from_status,to_status,reason_code,causation_id)=
                  ('worker_run.preparation_started',1,'SYSTEM','CREATED','PREPARING',:reason,:cause)
              AND data->>'contextPackageVersionId'=:context
              AND (NOT :rework OR EXISTS (
                  SELECT 1 FROM governance.plan_worker_readiness_decisions original
                  JOIN governance.plan_worker_readiness_decisions current ON
                      (current.organization_id,current.project_id,current.operation_id,current.assignment_id,current.workflow_run_id,current.plan_item_id)=
                      (original.organization_id,original.project_id,original.operation_id,original.assignment_id,original.workflow_run_id,original.plan_item_id)
                  WHERE current.id=:decision AND original.id::text=agents.worker_run_events.data->>'decisionId'
                    AND original.ordinal<=current.ordinal AND original.policy_version=current.policy_version
                    AND original.decision->>'outcome'='READY'
                    AND (original.decision->>'taskId',original.decision->>'workerDefinitionVersionId',original.decision->>'contextPackageVersionId')=
                        (current.decision->>'taskId',current.decision->>'workerDefinitionVersionId',current.decision->>'contextPackageVersionId')
              ))
        """), {"run": run.id, "version": run.row_version, "sequence": run.last_event_sequence,
               "reason": reason, "cause": created_event_id, "context": str(run.context_package_version_id),
               "rework": rework, "decision": decision_id})
        if prepared is None:
            raise _unavailable()
        return
    if (run.status, run.last_event_sequence, run.row_version) != ("CREATED", 2 if rework else 1, created_version):
        raise _unavailable()
    details = {"contextPackageVersionId": str(run.context_package_version_id)}
    if rework:
        details["decisionId"] = str(decision_id)
    await runs.transition(run, "PREPARING", EventSpec(
        "worker_run.preparation_started", 1, "SYSTEM", correlation, (DOMAIN_DESTINATION,),
        details, reason_code=reason,
        causation_id=created_event_id, from_status="CREATED", to_status="PREPARING",
    ))
    await SqlAuditWriter(session).write(AuditRecord(
        action=reason, outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM", resource_type="WORKER_RUN",
        resource_id=str(run.id), organization_id=str(run.organization_id), project_id=str(run.project_id), request_id=str(correlation),
        policy_version=policy_version, details={"decisionId": str(decision_id), "taskId": str(run.task_id)},
    ))
