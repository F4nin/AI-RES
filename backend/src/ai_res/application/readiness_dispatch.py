"""Lease issuance after comparing a newly evaluated snapshot with the persisted Gate."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.context import context_resources_current
from ai_res.application.plan_completeness import load_plan_completeness
from ai_res.application.worker_qa_input import build_blind_first_qa_envelope
from ai_res.application.worker_result_input_scope import (
    PrimaryWorkerInputForAdmission,
    WorkerInputForAdmission,
    build_primary_worker_envelope,
    record_worker_result_input_scope,
)
from ai_res.db.cas import canonical_json
from ai_res.llm.observed_identity import ManagedVersions
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.iam.platform_credentials import PlatformAction
from ai_res.modules.readiness.gate import CheckCode, CheckResult, Verdict
from ai_res.modules.readiness.repository import ReadinessRepository
from ai_res.modules.readiness.snapshot import GateSnapshot, ManagerAssessment, SemanticOutcome, evaluate_snapshot, revalidate_snapshot
from ai_res.modules.tasks.plan_versions import PlanItemSpec, PlanSnapshot
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.orchestration.contracts import PLAN_EXECUTION_WORKFLOW, PLAN_WORKFLOW_CONTRACT_VERSION
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.ids import new_id
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision
from ai_res.platform.ports import AuditOutcome, AuditRecord
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts


@dataclass(frozen=True, slots=True)
class DispatchLease:
    id: UUID
    worker_run_id: UUID
    evaluation_id: UUID
    expires_at: datetime


@dataclass(frozen=True, slots=True, repr=False)
class WorkerStartProof:
    assignment_id: UUID
    token_digest: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.token_digest, bytes) or len(self.token_digest) != 32:
            raise ValueError("Worker receipt requires a SHA-256 digest")


def _stale_evaluation() -> ProblemError:
    return ProblemError(ErrorCode.VERSION_CONFLICT, "The WorkerRun requires a new readiness evaluation.")


async def load_bound_gate_plan_item(
    session: AsyncSession, snapshot: GateSnapshot, *, epic_id: UUID, operation_type: str,
) -> PlanItemSpec | None:
    """Read the approved binding under the owning Operation and Task locks."""
    task = snapshot.task
    scope = {"org": snapshot.organization_id, "project": snapshot.project_id, "operation": snapshot.operation_id,
             "task": task.task_id, "epic": epic_id}
    plan = (await session.execute(text("""
        SELECT execution.plan_version_id, v.content_hash, v.snapshot, item.item_id, d.approved_items
        FROM work.plan_executions execution
        JOIN work.plan_versions v ON v.id=execution.plan_version_id
        JOIN work.plans p ON p.id=v.plan_id AND p.epic_id=:epic
        JOIN governance.plan_version_decisions d ON d.id=execution.decision_id
            AND d.plan_version_id=v.id AND d.content_hash=v.content_hash AND d.decision='APPROVE'
        JOIN work.plan_item_tasks item ON item.operation_id=execution.operation_id
            AND item.task_id=:task AND item.item_id=ANY(d.approved_items)
        WHERE execution.operation_id=:operation AND execution.organization_id=:org AND execution.project_id=:project
    """), scope)).one_or_none()
    if plan is None:
        if operation_type == "PLAN_EXECUTION" or (task.plan_version_id, task.plan_item_id, task.plan_hash) != (None, None, None):
            raise _stale_evaluation()
        return None
    content_hash = bytes(plan.content_hash)
    if (
        (task.plan_version_id, task.plan_item_id, task.plan_hash) != (plan.plan_version_id, plan.item_id, content_hash.hex())
        or sha256(canonical_json(plan.snapshot).encode()).digest() != content_hash
    ):
        raise _stale_evaluation()
    try:
        plan_snapshot = PlanSnapshot.model_validate(plan.snapshot)
        plan_snapshot.graph().validate_approval(frozenset(plan.approved_items))
    except ValueError:
        raise _stale_evaluation() from None
    plan_item = next((item for item in plan_snapshot.items if item.id == plan.item_id), None)
    if plan_item is None:
        raise _stale_evaluation()
    return plan_item


async def locked_task_predecessors_complete(
    session: AsyncSession, snapshot: GateSnapshot, required: tuple[UUID, ...],
) -> bool:
    """Hold the current predecessor rows through evaluation or lease admission."""
    dependencies = (await session.execute(text("""
        SELECT predecessor.status, item.item_id
        FROM work.task_dependencies dependency
        JOIN work.tasks predecessor ON predecessor.id=dependency.depends_on_task_id
            AND predecessor.organization_id=dependency.organization_id AND predecessor.project_id=dependency.project_id
        LEFT JOIN work.plan_item_tasks item ON item.task_id=predecessor.id AND item.operation_id=:operation
        WHERE dependency.task_id=:task AND dependency.organization_id=:org AND dependency.project_id=:project
        ORDER BY predecessor.id
        FOR SHARE OF predecessor
    """), {"org": snapshot.organization_id, "project": snapshot.project_id,
           "operation": snapshot.operation_id, "task": snapshot.task.task_id})).all()
    return all(row.status == "COMPLETED" for row in dependencies) and set(required) <= {row.item_id for row in dependencies}


async def load_primary_manager_assessment(
    session: AsyncSession, snapshot: GateSnapshot, *, required: bool, operation_assignment_id: UUID | None = None,
) -> ManagerAssessment | None:
    """Bind the newest signed decision under the caller's Task lock.

    A producer names its exact parent and requires recorded evidence.
    Legacy dispatch revalidation can recognize assignments without evidence.
    """
    if await session.scalar(text("SHOW transaction_isolation")) != "read committed":
        raise _stale_evaluation()
    task = snapshot.task
    evidence = (await session.execute(text("""
        SELECT evidence.decision,evidence.policy_version,evidence.assignment_id,assignment.revoked_at,assignment.start_admitted
        FROM governance.plan_worker_readiness_decisions evidence
        JOIN platform.operation_execution_assignments assignment
          ON (assignment.organization_id,assignment.project_id,assignment.id,assignment.operation_id,assignment.workflow_run_id)=
             (evidence.organization_id,evidence.project_id,evidence.assignment_id,evidence.operation_id,evidence.workflow_run_id)
        WHERE (evidence.organization_id,evidence.project_id,evidence.operation_id,evidence.plan_item_id)=
              (:org,:project,:operation,:item)
        ORDER BY evidence.ordinal DESC LIMIT 1
    """), {"org": snapshot.organization_id, "project": snapshot.project_id,
           "operation": snapshot.operation_id, "item": task.plan_item_id})).one_or_none()
    if evidence is None:
        if required:
            raise _stale_evaluation()
        return None
    if (evidence.revoked_at is not None or not evidence.start_admitted or evidence.policy_version != snapshot.policy_engine_version
            or (operation_assignment_id is not None and evidence.assignment_id != operation_assignment_id)):
        raise _stale_evaluation()
    try:
        recorded = PlanWorkerReadinessDecision.model_validate(evidence.decision)
    except ValidationError:
        raise _stale_evaluation() from None
    if (
        recorded.task_id, recorded.task_version, recorded.plan_version_id,
        recorded.plan_item_id, recorded.plan_hash, recorded.context_package_version_id, recorded.context_manifest_hash,
        recorded.worker_definition_version_id, recorded.semantic_policy_version,
    ) != (
        task.task_id, task.task_version, task.plan_version_id,
        task.plan_item_id, task.plan_hash, task.context_package_version_id, task.context_manifest_hash,
        snapshot.definition_version_id, snapshot.semantic_policy_version,
    ):
        raise _stale_evaluation()
    if snapshot.manager_assessment_id is not None and snapshot.manager_assessment_id != recorded.decision_id:
        raise _stale_evaluation()
    return ManagerAssessment(
        id=recorded.decision_id, organization_id=snapshot.organization_id, project_id=snapshot.project_id,
        worker_run_id=snapshot.worker_run_id, task=task, policy_version=recorded.semantic_policy_version,
        outcome=SemanticOutcome(recorded.outcome), evidence_refs=recorded.evidence_refs,
    )


async def _lock_dispatch_grant(session: AsyncSession, evaluation_id: UUID, snapshot: GateSnapshot) -> datetime:
    """Read the exact persisted grant and serialize lease admission with revocation."""
    grant = snapshot.worker_grant
    if grant is None:
        raise _stale_evaluation()
    expires_at = (await session.execute(text("""
        SELECT g.expires_at
        FROM execution.readiness_evaluations e
        JOIN execution.worker_run_grants g ON g.worker_run_id=e.worker_run_id AND g.id=:grant
        WHERE e.id=:evaluation AND e.worker_run_id=:run
          AND (g.organization_id,g.project_id)=(:org,:project)
          AND g.id::text=e.grant_snapshot_ref->>'id'
          AND g.policy_version=e.policy_engine_version
          AND e.grant_snapshot_ref->>'scopeHash'=:scope_hash AND encode(g.scope_hash,'hex')=:scope_hash
          AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
          AND g.scope_snapshot->>'budgetProfileVersion'=e.budget_profile_version
          AND EXISTS (SELECT 1 FROM execution.worker_run_budgets b
              WHERE (b.worker_run_id,b.organization_id,b.project_id,b.grant_id,b.budget_profile_version)=
                    (g.worker_run_id,g.organization_id,g.project_id,g.id,e.budget_profile_version))
          AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
        FOR SHARE OF g
    """), {"evaluation": evaluation_id, "run": snapshot.worker_run_id, "grant": grant.id, "scope_hash": grant.scope_hash,
           "org": snapshot.organization_id, "project": snapshot.project_id})).scalar_one_or_none()
    if not isinstance(expires_at, datetime):
        raise _stale_evaluation()
    return expires_at


async def issue_dispatch_lease(
    session: AsyncSession, evaluation_id: UUID, *, snapshot: GateSnapshot, checks: Iterable[CheckResult],
    manager: ManagerAssessment | None, output_contracts: WorkerOutputContracts, lifetime: timedelta, authority_expires_at: datetime,
    runtime_managed_versions: ManagedVersions | None = None,
) -> DispatchLease:
    """Use live checks from the trusted Backend caller under the same tenant UoW.

    The caller supplies the configured lease lifetime and the earliest current
    authority expiry. Dispatch consumes the returned identity on the protected path.
    """
    if lifetime <= timedelta(0) or authority_expires_at.utcoffset() != timedelta(0):
        raise ValueError("readiness lease requires positive configuration and a UTC authority expiry")
    current = evaluate_snapshot(snapshot, checks, manager)
    if current.assessment.outcome != "READY":
        raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "Current readiness checks deny dispatch.")
    if snapshot.runtime_readiness_hash is not None:
        # Lock current model/definition before parent/run locks, then hold the
        # current configured compatibility through this final admission UoW.
        from ai_res.application.worker_dispatch import WorkerGrantScope
        from ai_res.application.worker_runtime_readiness import load_worker_runtime_readiness
        binding = (await session.execute(text("""
            SELECT g.scope_snapshot,CASE WHEN w.derivation_reason='INDEPENDENT_REVIEW' THEN 'INDEPENDENT_QA' ELSE 'PRIMARY' END AS purpose
            FROM execution.worker_run_grants g JOIN agents.worker_runs w
              ON (w.organization_id,w.project_id,w.id)=(g.organization_id,g.project_id,g.worker_run_id)
            WHERE (g.organization_id,g.project_id,g.worker_run_id,g.id)=(:org,:project,:run,:grant)
              AND encode(g.scope_hash,'hex')=:hash AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
        """), {"org": snapshot.organization_id, "project": snapshot.project_id, "run": snapshot.worker_run_id,
               "grant": None if snapshot.worker_grant is None else snapshot.worker_grant.id,
               "hash": snapshot.grant_set_hash})).one_or_none()
        if binding is None:
            raise _stale_evaluation()
        runtime = await load_worker_runtime_readiness(
            session, definition_version_id=snapshot.definition_version_id, scope=WorkerGrantScope.model_validate(binding.scope_snapshot),
            run_purpose=binding.purpose, managed_versions=runtime_managed_versions,
        )
        if not runtime.ready or runtime.snapshot_hash != snapshot.runtime_readiness_hash:
            raise _stale_evaluation()
    # Obtain the Operation lock before Task/Run locks, as in creation and cancellation.
    operation = (await session.execute(text("""
        SELECT o.operation_type, EXISTS (
            SELECT 1 FROM platform.operation_execution_assignments a
            WHERE (a.operation_id,a.organization_id,a.project_id)=(o.id,o.organization_id,o.project_id)
              AND a.workflow_type=:workflow_type AND a.workflow_contract_version=:workflow_major
        ) AS requires_worker_grant, EXISTS (
            SELECT 1 FROM platform.operation_execution_assignments a
            WHERE (a.operation_id,a.organization_id,a.project_id)=(o.id,o.organization_id,o.project_id)
              AND a.workflow_type=:workflow_type AND a.workflow_contract_version=:workflow_major
              AND :manager_readiness=ANY(a.allowed_actions)
        ) AS requires_signed_manager
        FROM operations.operations o
        WHERE o.id=:operation AND o.organization_id=:org AND o.project_id=:project AND o.status='RUNNING'
        FOR NO KEY UPDATE OF o
    """), {"operation": snapshot.operation_id, "org": snapshot.organization_id, "project": snapshot.project_id,
           "workflow_type": PLAN_EXECUTION_WORKFLOW, "workflow_major": PLAN_WORKFLOW_CONTRACT_VERSION,
           "manager_readiness": PlatformAction.RECORD_WORKER_READINESS.value})).one_or_none()
    if operation is None:
        raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The parent Operation is unavailable for dispatch.")

    # Registry transitions take the exclusive side of this lock. The Backend
    # keeps SELECT-only privileges on WorkerDefinition versions.
    await session.execute(text("""
        SELECT pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS text), 0))
    """), {"definition": snapshot.definition_version_id})
    current_gate = (await session.execute(text("""
        SELECT t.epic_id,w.deadline_at,d.output_contract_version,d.output_schema_id,d.output_schema_version,
            (w.derivation_reason IS NULL AND w.derived_from_worker_run_id IS NULL AND NOT EXISTS (
                SELECT 1 FROM agents.worker_coordination_executions binding
                WHERE (binding.organization_id,binding.project_id,binding.child_worker_run_id)=(w.organization_id,w.project_id,w.id)
            )) AS primary_run
        FROM agents.worker_runs w JOIN work.tasks t ON t.id=w.task_id AND t.operation_id=w.operation_id
        JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id
        JOIN execution.readiness_evaluations e ON e.worker_run_id=w.id AND e.id=w.latest_readiness_evaluation_id
        JOIN execution.readiness_event_streams history ON history.id=e.id
        JOIN context.context_package_versions cv ON cv.id=w.context_package_version_id
            AND cv.organization_id=w.organization_id AND cv.project_id=w.project_id
        JOIN context.context_packages cp ON cp.id=cv.context_package_id
            AND cp.organization_id=w.organization_id AND cp.project_id=w.project_id
        WHERE w.id=:run AND w.organization_id=:org AND w.project_id=:project AND w.operation_id=:operation
          AND w.status='WAITING_FOR_GATE' AND w.started_with_readiness_evaluation_id IS NULL
          AND w.task_id=:task AND t.row_version=:task_version AND e.task_version=t.row_version
          AND t.status IN ('READY','SCHEDULED','IN_PROGRESS') AND jsonb_array_length(t.acceptance_criteria)>0
          AND (cp.epic_id IS NULL OR cp.epic_id=t.epic_id) AND (cp.task_id IS NULL OR cp.task_id=t.id)
          AND w.context_package_version_id=:context AND w.worker_definition_version_id=:definition
          AND d.status='ACTIVE' AND d.acceptance_schema <> '{}'::jsonb
          AND d.input_contract_version=w.input_contract_version AND d.output_contract_version=w.output_contract_version
          AND w.output_contract_version=e.output_contract_version AND e.context_package_version_id=w.context_package_version_id
          AND e.plan_version_id IS NOT DISTINCT FROM CAST(:plan_version AS uuid)
          AND e.output_contract_hash=:output_binding
          AND e.worker_definition_version_id=w.worker_definition_version_id AND e.policy_engine_version=:policy
          AND e.id=:evaluation AND e.snapshot_hash=:hash AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY'
          AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations next
                          WHERE next.worker_run_id=w.id AND next.evaluation_number>e.evaluation_number)
        FOR NO KEY UPDATE OF w FOR SHARE OF t
    """), {
        "operation": snapshot.operation_id, "org": snapshot.organization_id, "project": snapshot.project_id,
        "run": snapshot.worker_run_id, "task": snapshot.task.task_id, "task_version": snapshot.task.task_version,
        "context": snapshot.task.context_package_version_id, "definition": snapshot.definition_version_id, "plan_version": snapshot.task.plan_version_id,
        "policy": snapshot.policy_engine_version, "evaluation": evaluation_id, "hash": current.snapshot_hash,
        "output_binding": bytes.fromhex(snapshot.output_contract_hash),
    })).one_or_none()
    if current_gate is None:
        raise _stale_evaluation()
    if operation.requires_worker_grant:
        recorded = await ReadinessRepository(session).load_ready_gate(snapshot.worker_run_id, evaluation_id)
        if recorded is None or not revalidate_snapshot(recorded.evaluation, current):
            raise _stale_evaluation()
    try:
        context = await ContextRepository(session).load(
            snapshot.organization_id, snapshot.project_id, snapshot.task.context_package_version_id,
        )
        if operation.requires_worker_grant:
            evidence = {item.ref.version_id for item in context.manifest.items}
            if manager is None or not set(manager.evidence_refs) <= evidence or not await context_resources_current(session, context, lock=True):
                raise _stale_evaluation()
            if current_gate.primary_run or operation.requires_signed_manager:
                recorded_manager = await load_primary_manager_assessment(session, snapshot, required=operation.requires_signed_manager)
                if recorded_manager is not None and (
                    recorded_manager.outcome != manager.outcome or set(recorded_manager.evidence_refs) != set(manager.evidence_refs)
                ):
                    raise _stale_evaluation()
    except ProblemError as error:
        if error.code not in {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.STATE_TRANSITION_NOT_ALLOWED}:
            raise
        raise _stale_evaluation() from None
    if context.content_hash != snapshot.task.context_manifest_hash:
        raise _stale_evaluation()
    if snapshot.completeness_hash is not None:
        completeness = await load_plan_completeness(
            session, organization_id=snapshot.organization_id, project_id=snapshot.project_id,
            task_id=snapshot.task.task_id, context=context,
        )
        if not completeness.ready or completeness.snapshot_hash != snapshot.completeness_hash:
            raise _stale_evaluation()
    plan_verdict = next(check.verdict for check in current.assessment.checks if check.code is CheckCode.PLAN)
    plan_item = await load_bound_gate_plan_item(
        session, snapshot, epic_id=current_gate.epic_id, operation_type=operation.operation_type,
    )
    expected_plan = Verdict.NOT_APPLICABLE if plan_item is None else Verdict.PASS
    if plan_verdict is not expected_plan or not await locked_task_predecessors_complete(
        session, snapshot, plan_item.predecessors if plan_item is not None else (),
    ):
        raise _stale_evaluation()
    output_ref = OutputContractRef(snapshot.definition_version_id, current_gate.output_contract_version,
                                   current_gate.output_schema_id, current_gate.output_schema_version)
    if output_contracts.fingerprint(output_ref) != bytes.fromhex(snapshot.output_contract_hash):
        raise ProblemError(ErrorCode.VERSION_CONFLICT, "The Worker output contract changed.")

    if operation.requires_worker_grant:
        grant_expires_at = await _lock_dispatch_grant(session, evaluation_id, snapshot)
        authority_expires_at = min(authority_expires_at, grant_expires_at)
        if current_gate.deadline_at is not None:
            authority_expires_at = min(authority_expires_at, current_gate.deadline_at)

    params = {
        "id": new_id(), "run": snapshot.worker_run_id, "evaluation": evaluation_id, "hash": current.snapshot_hash,
        "lifetime": lifetime, "authority_expires": authority_expires_at,
    }
    await session.execute(text("""
        WITH now AS MATERIALIZED (SELECT clock_timestamp() AS issued)
        INSERT INTO execution.readiness_dispatch_leases(id,worker_run_id,evaluation_id,snapshot_hash,issued_at,expires_at)
        SELECT :id,:run,:evaluation,:hash,issued,least(issued + CAST(:lifetime AS interval), :authority_expires)
        FROM now WHERE issued < :authority_expires
        ON CONFLICT (worker_run_id,evaluation_id) DO NOTHING
    """), params)
    lease = (await session.execute(text("""
        SELECT id,worker_run_id,evaluation_id,expires_at FROM execution.readiness_dispatch_leases
        WHERE worker_run_id=:run AND evaluation_id=:evaluation AND snapshot_hash=:hash
          AND expires_at>clock_timestamp() AND expires_at<=:authority_expires
          AND expires_at<=issued_at + CAST(:lifetime AS interval)
    """), params)).mappings().first()
    if lease is None:
        raise ProblemError(ErrorCode.VERSION_CONFLICT, "The readiness dispatch authority expired.")
    return DispatchLease(**lease)


async def _assigned_workflow(
    session: AsyncSession, dispatch: WorkerDispatch,
) -> tuple[str, UUID]:
    """Resolve event references from the exact persisted assignment."""
    row = (await session.execute(text("""
        SELECT parent.workflow_id,parent.workflow_run_id
        FROM platform.worker_dispatch_assignments a
        JOIN platform.operation_execution_assignments parent ON parent.id=a.operation_assignment_id
        WHERE a.id=:assignment AND a.worker_run_id=:run AND a.evaluation_id=:evaluation
          AND a.grant_id=:grant AND parent.operation_id=:operation
          AND parent.workflow_type=:workflow_type AND parent.workflow_contract_version=:workflow_major
          AND parent.workflow_run_id IS NOT NULL AND parent.start_admitted AND parent.revoked_at IS NULL
    """), {
        "assignment": dispatch.assignment_id, "run": dispatch.worker_run_id, "evaluation": dispatch.readiness_evaluation_id,
        "grant": dispatch.run_grant_id, "operation": dispatch.operation_id,
        "workflow_type": PLAN_EXECUTION_WORKFLOW, "workflow_major": PLAN_WORKFLOW_CONTRACT_VERSION,
    })).one_or_none()
    if row is None:
        raise ProblemError(ErrorCode.ACCESS_DENIED, "Current Worker Activity issuance required.")
    return row.workflow_id, row.workflow_run_id


async def start_worker_run(
    session: AsyncSession, scheduled: DispatchLease, *, snapshot: GateSnapshot, checks: Iterable[CheckResult],
    manager: ManagerAssessment | None, output_contracts: WorkerOutputContracts, lifetime: timedelta,
    authority_expires_at: datetime, correlation_id: UUID, issuance: WorkerStartProof | None = None,
    worker_input: WorkerInputForAdmission | PrimaryWorkerInputForAdmission | None = None,
    runtime_managed_versions: ManagedVersions | None = None,
) -> dict[str, Any] | None:
    """Bind the first start to fresh checks. The admitted input is usable only after commit."""
    if scheduled.worker_run_id != snapshot.worker_run_id:
        raise _stale_evaluation()
    qa_envelope = None
    async with session.begin_nested():
        admission = await session.scalar(text(
            "SELECT NULLIF(current_setting('app.revalidated_worker_dispatch_lease', true), '')",
        ))
        if admission is not None:
            raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "Start one WorkerRun per transaction.")
        revalidated = await issue_dispatch_lease(
            session, scheduled.evaluation_id, snapshot=snapshot, checks=checks, manager=manager,
            output_contracts=output_contracts, lifetime=lifetime, authority_expires_at=authority_expires_at,
            runtime_managed_versions=runtime_managed_versions,
        )
        if revalidated != scheduled:
            raise _stale_evaluation()
        if worker_input is not None:
            dispatch = worker_input.dispatch
            if issuance is None or (dispatch.worker_run_id, dispatch.readiness_evaluation_id, dispatch.assignment_id) != (
                scheduled.worker_run_id, scheduled.evaluation_id, issuance.assignment_id,
            ):
                raise ProblemError(ErrorCode.ACCESS_DENIED, "Worker input does not match the latest authorized Activity.")
            envelope: Mapping[str, Any] | None
            if isinstance(worker_input, PrimaryWorkerInputForAdmission):
                envelope = await build_primary_worker_envelope(session, worker_input, snapshot)
            else:
                envelope = worker_input.envelope
                if envelope is None or envelope.get("runPurpose") == "INDEPENDENT_QA":
                    qa_envelope = await build_blind_first_qa_envelope(session, dispatch, snapshot, worker_input.contracts)
                    if envelope is not None and envelope != qa_envelope:
                        raise ProblemError(ErrorCode.ACCESS_DENIED, "Independent QA input differs from the approved blind-first envelope.")
                    envelope = qa_envelope
            await record_worker_result_input_scope(
                session, dispatch, worker_input.contracts, envelope,
                persist_qa_envelope=qa_envelope is not None, persist_worker_envelope=qa_envelope is None,
            )
        runs = WorkerRunRepository(session)
        run = await runs.get(scheduled.worker_run_id)
        if run is None:
            raise _stale_evaluation()
        details = {"readinessEvaluationId": str(revalidated.evaluation_id)}
        await session.execute(text("SELECT set_config('app.revalidated_worker_dispatch_lease', :lease, true)"),
                              {"lease": str(revalidated.id)})
        if issuance is not None:
            await session.execute(text("""
                SELECT set_config('app.worker_start_assignment', :assignment, true),
                       set_config('app.worker_start_token_digest', :digest, true)
            """), {"assignment": str(issuance.assignment_id), "digest": issuance.token_digest.hex()})
        try:
            if worker_input is None:
                if issuance is not None:
                    raise ProblemError(ErrorCode.ACCESS_DENIED, "Current Worker input scope required.")
                await runs.start(run, revalidated.evaluation_id, EventSpec(
                    "worker_run.started", 1, "SYSTEM", correlation_id, (DOMAIN_DESTINATION,),
                    from_status=run.status, to_status="STARTING", data=details,
                ))
            else:
                workflow_id, workflow_run_id = await _assigned_workflow(session, worker_input.dispatch)
                confirmed_details = {
                    "startedWithReadinessEvaluationId": str(revalidated.evaluation_id),
                    "workflowId": workflow_id, "workflowRunId": str(workflow_run_id),
                    "workerDefinitionVersionId": str(run.worker_definition_version_id),
                }
                await runs.confirm_first_execution(
                    run, revalidated.evaluation_id, EventSpec(
                        "worker_run.started", 1, "SYSTEM", correlation_id, (DOMAIN_DESTINATION,),
                        from_status=run.status, to_status="RUNNING", data=confirmed_details,
                    ),
                    workflow_id=workflow_id, workflow_run_id=workflow_run_id,
                )
                details = confirmed_details
        except IntegrityError as error:
            constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
            if constraint not in {"worker_start_native_receipt", "worker_confirmed_first_entry"}:
                raise
            raise ProblemError(ErrorCode.ACCESS_DENIED, "Current Worker Activity issuance required.") from None
        await SqlAuditWriter(session).write(AuditRecord(
            action="WORKER_RUN_START_ADMITTED", outcome=AuditOutcome.SUCCEEDED,
            actor_type="SYSTEM", resource_type="WORKER_RUN", resource_id=str(run.id),
            organization_id=str(run.organization_id), project_id=str(run.project_id),
            request_id=str(correlation_id), details=details,
        ))
    return qa_envelope
