"""Persist server-owned Worker authority and prepare compact native dispatch arguments."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from pydantic.alias_generators import to_camel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.context import context_resources_current, worker_context_resources
from ai_res.application.plan_execution import is_plan_materialization_wait, lock_plan_worker_assignment
from ai_res.application.plan_primary_preparation import load_plan_rework_preparation_event
from ai_res.application.readiness import record_current_evaluation
from ai_res.application.readiness_dispatch import (
    DispatchLease,
    issue_dispatch_lease,
    load_bound_gate_plan_item,
    load_primary_manager_assessment,
    locked_task_predecessors_complete,
)
from ai_res.application.worker_coordination_authority import coordination_run_purpose
from ai_res.db.cas import canonical_json
from ai_res.llm.observed_identity import ManagedVersions
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.operations.repository import OperationRepository, OperationRow
from ai_res.modules.readiness.gate import CheckCode, CheckResult, Verdict
from ai_res.modules.readiness.repository import NewCheck, NewEvaluation, ReadinessRepository
from ai_res.modules.readiness.snapshot import GateSnapshot, WorkerGrantRef
from ai_res.modules.worker_runs.repository import WorkerRunRow
from ai_res.orchestration.contracts import PLAN_WORKFLOW_CONTRACT_VERSION
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import require_utc, utc_now
from ai_res.platform.ids import new_id
from ai_res.platform.ports import AuditOutcome, AuditRecord, PolicyDecisionPort, PolicyRequest, ServiceName, decide_fail_closed
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import assert_no_sensitive_keys
from ai_res.worker_contracts.output import WorkerOutputContracts

_DISPATCH_OPERATION_STATES = frozenset({"RUNNING", "WAITING_FOR_DEPENDENCY"})
_WORKER_DISPATCH_READY = "WORKER_DISPATCH_READY"


@dataclass(frozen=True, slots=True)
class WorkerGrant:
    id: UUID
    scope_hash: str
    expires_at: datetime

    def reference(self) -> WorkerGrantRef:
        return WorkerGrantRef(self.id, self.scope_hash)

    def snapshot_ref(self) -> dict[str, str]:
        return self.reference().as_snapshot_ref()


ScopeValue = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class WorkerGrantScope(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", frozen=True)

    resources: tuple[ScopeValue, ...]
    actions: tuple[ScopeValue, ...] = Field(min_length=1)
    tools: tuple[ScopeValue, ...]
    model_profile_id: UUID
    classification: ScopeValue
    egress_policy: ScopeValue
    budget_profile_version: ScopeValue


@dataclass(frozen=True, slots=True)
class AuthorizedWorkerGrant:
    run: WorkerRunRow
    policy_version: str
    scope_json: str
    expires_at: datetime


def worker_grant_policy_request(run: WorkerRunRow, scope: WorkerGrantScope, expires_at: datetime) -> PolicyRequest:
    return PolicyRequest(
        actor_id=ServiceName.MANAGER_RUNTIME, action="worker_run.issue_grant", resource_type="WORKER_RUN",
        resource_id=str(run.id), organization_id=str(run.organization_id), project_id=str(run.project_id),
        attributes={
            "actor_type": "MANAGER", "worker_service": ServiceName.WORKER_RUNTIME, "scope": scope.model_dump(by_alias=True, mode="json"),
            "task_id": str(run.task_id), "definition_version_id": str(run.worker_definition_version_id),
            "context_package_version_id": str(run.context_package_version_id), "expires_at": expires_at.isoformat(),
        },
    )


async def authorize_worker_grant(
    policy: PolicyDecisionPort, run: WorkerRunRow, scope: WorkerGrantScope, *,
    expires_at: datetime, timeout_seconds: float,
) -> AuthorizedWorkerGrant:
    """Ask Policy for the exact Manager request before entering a persistence transaction."""
    expires_at = require_utc(expires_at)
    if expires_at <= utc_now() or (run.deadline_at is not None and expires_at > run.deadline_at):
        raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "Worker grant expiry is outside the run lifetime.")
    request = worker_grant_policy_request(run, scope, expires_at)
    snapshot = request.attributes["scope"]
    assert_no_sensitive_keys(snapshot, "worker grant")
    scope_json = canonical_json(snapshot)
    decision = await decide_fail_closed(policy, request, timeout_seconds=timeout_seconds)
    return AuthorizedWorkerGrant(run, decision.policy_version, scope_json, expires_at)


async def record_worker_grant(
    session: AsyncSession, authorized: AuthorizedWorkerGrant, *, correlation_id: UUID,
) -> WorkerGrant:
    """Record the scope already resolved by the trusted Manager and Policy composition."""
    run, expires_at = authorized.run, authorized.expires_at
    if run.status not in {"CREATED", "PREPARING", "WAITING_FOR_GATE"}:
        raise ProblemError(ErrorCode.ACCESS_DENIED, "Worker grant denied.")
    if expires_at <= utc_now():
        raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "Worker grant has expired.")
    async with session.begin_nested():
        scope_hash = await session.scalar(text("""
            SELECT encode(sha256(convert_to(CAST(:scope AS jsonb)::text,'UTF8')),'hex')
        """), {"scope": authorized.scope_json})
        await session.execute(text("""
            SELECT pg_advisory_xact_lock(hashtextextended('ai_res.worker_grant:' || CAST(:run AS text),0))
        """), {"run": run.id})
        existing = (await session.execute(text("""
            SELECT id,expires_at FROM execution.worker_run_grants
            WHERE (organization_id,project_id,worker_run_id,policy_version,scope_hash)=
                (:org,:project,:run,:version,decode(:scope_hash,'hex'))
              AND revoked_at IS NULL AND expires_at>clock_timestamp()
            ORDER BY issued_at,id LIMIT 2
        """), {"org": run.organization_id, "project": run.project_id, "run": run.id,
               "version": authorized.policy_version, "scope_hash": scope_hash})).all()
        if len(existing) > 1:
            raise ProblemError(ErrorCode.AGGREGATE_VERSION_CONFLICT, "Worker grant authority is ambiguous.")
        if existing:
            return WorkerGrant(existing[0].id, scope_hash, existing[0].expires_at)
        grant_id = new_id()
        digest = (await session.execute(text("""
            WITH envelope AS (SELECT CAST(:scope AS jsonb) AS scope)
            INSERT INTO execution.worker_run_grants(
                id,organization_id,project_id,worker_run_id,policy_version,scope_snapshot,scope_hash,expires_at
            )
            SELECT :grant,:org,:project,:run,:version,scope,sha256(convert_to(scope::text,'UTF8')),:expires
            FROM envelope CROSS JOIN agents.worker_runs w
            WHERE w.id=:run AND w.organization_id=:org AND w.project_id=:project AND w.row_version=:row_version
              AND w.status IN ('CREATED','PREPARING','WAITING_FOR_GATE') AND :expires>clock_timestamp()
              AND (w.deadline_at IS NULL OR :expires<=w.deadline_at)
            FOR SHARE OF w
            RETURNING encode(scope_hash,'hex')
        """), {"grant": grant_id, "org": run.organization_id, "project": run.project_id, "run": run.id,
               "version": authorized.policy_version, "scope": authorized.scope_json, "expires": expires_at,
               "row_version": run.row_version})).scalar_one_or_none()
        if digest is None:
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "Worker grant authority changed.")
        await SqlAuditWriter(session).write(AuditRecord(
            action="WORKER_RUN_GRANT_ISSUED", outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
            resource_type="WORKER_RUN", resource_id=str(run.id), organization_id=str(run.organization_id),
            project_id=str(run.project_id), request_id=str(correlation_id), policy_version=authorized.policy_version,
            details={"grantId": str(grant_id)},
        ))
    return WorkerGrant(grant_id, digest, expires_at)


async def prepare_worker_dispatch(
    session: AsyncSession, *, operation_assignment_id: UUID, operation_id: UUID, lease: DispatchLease, grant_id: UUID,
) -> WorkerDispatch:
    """Create one assignment per evaluated Run. The native verifier checks current authority before scheduling."""
    values = {"id": new_id(), "parent": operation_assignment_id, "operation": operation_id, "major": PLAN_WORKFLOW_CONTRACT_VERSION,
              "run": lease.worker_run_id, "evaluation": lease.evaluation_id, "lease": lease.id, "grant": grant_id}
    await session.execute(text("""
        INSERT INTO platform.worker_dispatch_assignments(id,operation_assignment_id,worker_run_id,evaluation_id,grant_id)
        SELECT :id,p.id,l.worker_run_id,l.evaluation_id,g.id
        FROM platform.operation_execution_assignments p
        JOIN agents.worker_runs w ON w.operation_id=p.operation_id AND w.id=:run
        JOIN operations.operations o ON o.id=p.operation_id
        JOIN execution.readiness_dispatch_leases l ON l.id=:lease AND l.worker_run_id=w.id AND l.evaluation_id=:evaluation
        JOIN execution.worker_run_grants g ON g.id=:grant AND g.worker_run_id=w.id
        JOIN execution.readiness_evaluations e ON e.id=l.evaluation_id AND e.worker_run_id=w.id
        WHERE p.id=:parent AND p.operation_id=:operation AND p.workflow_type='PlanExecutionWorkflow'
          AND p.workflow_contract_version=:major AND p.workflow_run_id IS NOT NULL AND p.start_admitted
          AND p.revoked_at IS NULL AND o.status='RUNNING' AND w.status='WAITING_FOR_GATE'
          AND l.expires_at>clock_timestamp() AND g.expires_at>clock_timestamp() AND g.revoked_at IS NULL
          AND l.expires_at<=g.expires_at AND (w.deadline_at IS NULL OR l.expires_at<=w.deadline_at)
          AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
          AND w.latest_readiness_evaluation_id=e.id AND e.policy_engine_version=g.policy_version
          AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY' AND l.snapshot_hash=e.snapshot_hash
          AND e.grant_snapshot_ref->>'id'=g.id::text AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
          AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                          WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number)
        ON CONFLICT (worker_run_id,evaluation_id) DO NOTHING
    """), values)
    assignment_id = (await session.execute(text("""
        SELECT a.id FROM platform.worker_dispatch_assignments a
        JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id AND p.operation_id=:operation
        JOIN operations.operations o ON o.id=p.operation_id
        JOIN agents.worker_runs w ON w.id=a.worker_run_id AND w.operation_id=o.id
        JOIN execution.readiness_dispatch_leases l ON l.worker_run_id=a.worker_run_id AND l.evaluation_id=a.evaluation_id AND l.id=:lease
        JOIN execution.worker_run_grants g ON g.worker_run_id=a.worker_run_id AND g.id=a.grant_id
        JOIN execution.readiness_evaluations e ON e.id=a.evaluation_id AND e.worker_run_id=w.id
        WHERE a.operation_assignment_id=:parent AND a.worker_run_id=:run AND a.evaluation_id=:evaluation AND a.grant_id=:grant
          AND p.workflow_type='PlanExecutionWorkflow' AND p.workflow_contract_version=:major
          AND p.revoked_at IS NULL AND p.start_admitted
          AND p.workflow_run_id IS NOT NULL AND o.status='RUNNING'
          AND w.status='WAITING_FOR_GATE' AND w.latest_readiness_evaluation_id=a.evaluation_id
          AND l.expires_at>clock_timestamp() AND g.expires_at>clock_timestamp() AND g.revoked_at IS NULL
          AND l.expires_at<=g.expires_at AND (w.deadline_at IS NULL OR l.expires_at<=w.deadline_at)
          AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
          AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY' AND l.snapshot_hash=e.snapshot_hash
          AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                          WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number)
    """), values)).scalar_one_or_none()
    if assignment_id is None:
        raise ProblemError(ErrorCode.VERSION_CONFLICT, "Worker dispatch authority is unavailable.")
    return WorkerDispatch(operation_id, lease.worker_run_id, assignment_id, lease.evaluation_id, grant_id)


async def record_plan_worker_dispatch(
    session: AsyncSession, *, operation_assignment_id: UUID, evaluation: NewEvaluation, checks: Sequence[NewCheck],
    snapshot: GateSnapshot, output_contracts: WorkerOutputContracts,
    lifetime: timedelta, authority_expires_at: datetime, correlation_id: UUID, requested_at: datetime,
    previous_blocked_evaluation_id: UUID | None = None,
    previous_prepared_error_evaluation_id: UUID | None = None,
    previous_expired_evaluation_id: UUID | None = None,
    runtime_managed_versions: ManagedVersions | None = None,
) -> tuple[UUID, WorkerDispatch | None]:
    """Record an initial or retried Plan PRIMARY/assigned independent-QA Gate.

    Policy and other external lookups must finish before entering this UoW.
    The existing grant and budget must already be established. The Manager
    assessment comes from the signed decision for this assigned PlanItem.
    Wake delivery is the responsibility of the committed dispatch scanner.
    """
    retry = previous_blocked_evaluation_id is not None
    retry_error = previous_prepared_error_evaluation_id is not None
    refresh = previous_expired_evaluation_id is not None
    retries = sum((retry, retry_error, refresh))
    if retries > 1 or (evaluation.evaluation_number < 2 if retries else evaluation.evaluation_number != 1):
        raise ProblemError(ErrorCode.AGGREGATE_VERSION_CONFLICT, "The readiness evaluation number does not match the command.")
    if (retry or refresh) and evaluation.evaluation_status != "COMPLETED":
        raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "Replacing a blocked or expired evaluation requires a completed assessment.")
    async with session.begin_nested():
        operations = OperationRepository(session)
        operation = await operations.get(snapshot.operation_id)
        if operation is None or (operation.organization_id, operation.project_id) != (snapshot.organization_id, snapshot.project_id):
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
        if operation.operation_type != "PLAN_EXECUTION" or operation.status not in _DISPATCH_OPERATION_STATES:
            raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The Plan Operation is unavailable for dispatch.")
        parent_correlation = await lock_plan_worker_assignment(
            session, assignment_id=operation_assignment_id, operation_id=operation.id,
            organization_id=operation.organization_id, project_id=operation.project_id,
        )
        if parent_correlation is None:
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "Worker dispatch authority is unavailable.")
        # Use the parent-before-Operation order of cancellation and first entry.
        operation = await operations.get(snapshot.operation_id, lock=True)
        if operation is None or operation.status not in _DISPATCH_OPERATION_STATES:
            raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The Plan Operation is unavailable for dispatch.")
        waiting = operation.status == "WAITING_FOR_DEPENDENCY"
        if waiting:
            correlation_id = parent_correlation
            if not await is_plan_materialization_wait(session, operation.id, correlation_id):
                raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The Plan Operation is waiting for another dependency.")

        task = snapshot.task
        await session.execute(text("""
            SELECT pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS text),0))
        """), {"definition": snapshot.definition_version_id})
        primary = (await session.execute(text("""
            SELECT w.status,w.derivation_reason,t.epic_id,t.title,t.description,t.task_type,t.acceptance_criteria,t.derived_from_task_id,
                (definition.status='ACTIVE' AND definition.input_contract_version=w.input_contract_version
                    AND definition.output_contract_version=w.output_contract_version) AS definition_available,
                definition.acceptance_schema <> '{}'::jsonb AS acceptance_schema_available
            FROM agents.worker_runs w
            JOIN agents.worker_definition_versions definition ON definition.id=w.worker_definition_version_id
            JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id) =
                (w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id) =
                (t.organization_id,t.project_id,t.operation_id,t.id)
            JOIN work.plan_executions execution ON (execution.organization_id,execution.project_id,execution.operation_id) =
                (item.organization_id,item.project_id,item.operation_id)
            JOIN work.plan_versions v ON (v.organization_id,v.project_id,v.id) =
                (execution.organization_id,execution.project_id,execution.plan_version_id)
            JOIN work.plans p ON (p.organization_id,p.project_id,p.id,p.epic_id) = (v.organization_id,v.project_id,v.plan_id,t.epic_id)
            JOIN governance.plan_version_decisions d ON (d.organization_id,d.project_id,d.id,d.plan_version_id,d.content_hash) =
                (v.organization_id,v.project_id,execution.decision_id,v.id,v.content_hash)
            WHERE (w.organization_id,w.project_id,w.operation_id,w.id,w.task_id) = (:org,:project,:operation,:run,:task)
              AND (w.context_package_version_id,w.worker_definition_version_id) = (:context,:definition)
              AND (w.status=:status OR (:initial AND w.status='PREPARING'))
              AND w.started_with_readiness_evaluation_id IS NULL
              AND ((w.derivation_reason IS NULL AND w.derived_from_worker_run_id IS NULL
                AND NOT EXISTS (SELECT 1 FROM agents.worker_coordination_executions binding
                    WHERE (binding.organization_id,binding.project_id,binding.child_worker_run_id)=(w.organization_id,w.project_id,w.id)))
                OR (w.derivation_reason='REWORK' AND :running AND (w.status='PREPARING' OR :retry))
                OR (NOT :refresh AND w.derivation_reason='INDEPENDENT_REVIEW' AND EXISTS (
                    SELECT 1 FROM governance.worker_result_reviews review
                    JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id)=
                        (review.organization_id,review.project_id,review.source_worker_run_id)
                    JOIN agents.worker_results result ON (result.organization_id,result.project_id,result.worker_run_id,result.id)=
                        (source.organization_id,source.project_id,source.id,review.source_result_id)
                    WHERE (review.organization_id,review.project_id,review.reviewer_worker_run_id,source.id)=
                        (w.organization_id,w.project_id,w.id,w.derived_from_worker_run_id)
                      AND source.operation_id=w.operation_id AND source.task_id=w.task_id
                      AND source.context_package_version_id<>w.context_package_version_id AND review.visible_result_reason IS NULL
                      AND source.status IN ('RESULT_SUBMITTED','VALIDATING','REVIEW_PENDING','QA_PENDING')
                      AND result.payload->>'resultStatus'='COMPLETED'
                )))
              AND (v.id,v.content_hash,item.item_id,t.row_version) = (:plan,:plan_hash,:item,:task_version)
              AND d.decision='APPROVE' AND item.item_id=ANY(d.approved_items)
              AND t.status IN ('READY','SCHEDULED','IN_PROGRESS')
            FOR NO KEY UPDATE OF w FOR SHARE OF t
        """), {
            "org": snapshot.organization_id, "project": snapshot.project_id, "operation": snapshot.operation_id,
            "run": snapshot.worker_run_id, "task": task.task_id, "task_version": task.task_version,
            "context": task.context_package_version_id, "definition": snapshot.definition_version_id,
            "plan": task.plan_version_id, "plan_hash": bytes.fromhex(task.plan_hash) if task.plan_hash is not None else None,
            "item": task.plan_item_id, "status": "BLOCKED" if retry else "WAITING_FOR_GATE", "initial": not retries,
            "running": not waiting, "retry": bool(retries), "refresh": refresh,
        })).one_or_none()
        if primary is None:
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The primary Worker readiness scope changed.")
        plan_item = await load_bound_gate_plan_item(
            session, snapshot, epic_id=primary.epic_id, operation_type=operation.operation_type,
        )
        if plan_item is None:
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The primary Worker requires an approved PlanItem.")
        origin = plan_item.delegated_coordination if primary.derivation_reason is None else None
        if origin is not None and (origin.source_task_id is None or origin.source_task_id != primary.derived_from_task_id):
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The approved delegated task lineage changed.")
        coordination_purpose = await coordination_run_purpose(
            session, organization_id=snapshot.organization_id, project_id=snapshot.project_id, worker_run_id=snapshot.worker_run_id,
            handoff_decision_id=snapshot.handoff_decision_id, delegated_origin=origin,
        )
        if coordination_purpose != snapshot.coordination_run_purpose or (
            coordination_purpose is not None and (
                primary.derivation_reason is not None or (waiting and origin is None and coordination_purpose != "CONSULTATION")
            )
        ) or (primary.derivation_reason is None and primary.derived_from_task_id is not None and origin is None):
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The Worker coordination reservation changed.")
        from_preparation = primary.status == "PREPARING" or retry_error
        manager = await load_primary_manager_assessment(
            session, snapshot, required=True, operation_assignment_id=operation_assignment_id,
        )
        if manager is None:
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The signed Manager readiness decision is unavailable.")
        if primary.derivation_reason == "REWORK" and await load_plan_rework_preparation_event(
            session, organization_id=snapshot.organization_id, project_id=snapshot.project_id, worker_run_id=snapshot.worker_run_id,
            decision_id=manager.id, require_current=not retries,
        ) is None:
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The prepared rework authority is unavailable.")
        snapshot = replace(snapshot, manager_assessment_id=manager.id)
        if refresh and (waiting or not await session.scalar(text("""
                SELECT EXISTS (
                    SELECT 1 FROM agents.worker_runs w
                    JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.latest_readiness_evaluation_id)
                    JOIN execution.readiness_dispatch_leases lease ON (lease.worker_run_id,lease.evaluation_id)=(w.id,e.id)
                    LEFT JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=(w.id,e.id)
                    WHERE w.id=:run AND e.id=:previous AND (
                        (NOT :handoff AND a.operation_assignment_id=:assignment)
                        OR (:handoff AND a.id IS NULL AND e.ready_snapshot#>>'{snapshot,handoff_decision_id}'=:decision
                            AND e.ready_snapshot#>>'{snapshot,coordination_run_purpose}'='HANDOFF')
                    )
                      AND (e.evaluation_status,e.gate_outcome)=('COMPLETED','READY') AND lease.expires_at<=clock_timestamp()
                      AND (e.task_version,e.plan_version_id,e.worker_definition_version_id,e.context_package_version_id)=
                          (:task_version,:plan,:definition,:context)
                      AND (e.output_contract_version,e.budget_profile_version,e.grant_snapshot_ref)=
                          (:output,:budget,CAST(:grant AS jsonb))
                      AND e.output_contract_hash=:output_hash AND e.evaluation_number=:number
                )
            """), {"run": snapshot.worker_run_id, "previous": previous_expired_evaluation_id,
                   "handoff": coordination_purpose == "HANDOFF",
                   "decision": None if snapshot.handoff_decision_id is None else str(snapshot.handoff_decision_id),
                   "assignment": operation_assignment_id, "task_version": task.task_version, "plan": task.plan_version_id,
                   "definition": snapshot.definition_version_id, "context": task.context_package_version_id,
                   "output": evaluation.output_contract_version, "budget": evaluation.budget_profile_version,
                   "grant": canonical_json(evaluation.grant_snapshot_ref), "output_hash": bytes.fromhex(snapshot.output_contract_hash),
                   "number": evaluation.evaluation_number - 1})):
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The expired evaluation or WorkerRun intent changed.")
        if evaluation.evaluation_status == "COMPLETED":
            task_matches_plan = (primary.title, primary.description, primary.task_type, primary.acceptance_criteria) == (
                plan_item.title, plan_item.description, plan_item.task_type, list(plan_item.acceptance_criteria),
            )
            vetoes = []
            if not primary.definition_available:
                vetoes.append(NewCheck(CheckCode.WORKER, Verdict.FAIL, "HIGH", reason_code="WORKER_DEFINITION_UNAVAILABLE"))
            if not primary.acceptance_schema_available:
                vetoes.append(NewCheck(CheckCode.OUTPUT, Verdict.FAIL, "HIGH", reason_code="WORKER_ACCEPTANCE_SCHEMA_UNAVAILABLE"))
            context_veto, resources = await _observe_context(
                session, snapshot, epic_id=primary.epic_id, evidence_refs=manager.evidence_refs,
            )
            if context_veto is not None:
                vetoes.append(context_veto)
            predecessors_complete = await locked_task_predecessors_complete(session, snapshot, plan_item.predecessors)
            authority_veto = await _observe_grant_and_budget(session, snapshot, evaluation, resources=resources)
            if authority_veto is not None:
                if retry:
                    raise ProblemError(ErrorCode.VERSION_CONFLICT, "The blocked WorkerRun's grant or budget is unavailable.")
                if refresh:
                    raise ProblemError(ErrorCode.VERSION_CONFLICT, "The WorkerRun's existing grant or budget is unavailable.")
                if from_preparation:
                    raise ProblemError(ErrorCode.VERSION_CONFLICT, "The preparing WorkerRun's grant or budget is unavailable.")
                vetoes.append(authority_veto)
            checks = _merge_plan_gate_checks(
                checks, task_matches_plan=task_matches_plan, predecessors_complete=predecessors_complete, vetoes=vetoes,
            )
        evaluation_id = await record_current_evaluation(
            session, evaluation, checks, snapshot=snapshot, manager=manager, correlation_id=correlation_id,
            requested_at=requested_at, previous_blocked_evaluation_id=previous_blocked_evaluation_id,
            preparing_plan_assignment_id=operation_assignment_id if from_preparation else None,
            previous_prepared_error_evaluation_id=previous_prepared_error_evaluation_id,
            stale_evaluation_id=previous_expired_evaluation_id,
        )
        outcome = await ReadinessRepository(session).outcome(evaluation_id)
        if outcome is None:
            raise ProblemError(ErrorCode.INTERNAL_ERROR, "The readiness evaluation is unavailable.")
        if outcome != ("COMPLETED", "READY"):
            return evaluation_id, None

        grant = snapshot.worker_grant
        if grant is None:
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "The Worker dispatch requires an exact grant.")
        if waiting:
            await _resume_plan(session, operations, operation, evaluation_id, correlation_id)
        verdicts = tuple(CheckResult(CheckCode(check.check_code), Verdict(check.result)) for check in checks)
        lease = await issue_dispatch_lease(
            session, evaluation_id, snapshot=snapshot, checks=verdicts, manager=manager,
            output_contracts=output_contracts, lifetime=lifetime, authority_expires_at=authority_expires_at,
            runtime_managed_versions=runtime_managed_versions,
        )
        # Coordination Policy and publication run after this Gate.
        dispatch = None
        if coordination_purpose is None:
            dispatch = await prepare_worker_dispatch(
                session, operation_assignment_id=operation_assignment_id, operation_id=operation.id, lease=lease, grant_id=grant.id,
            )
        if waiting:
            details = {"readinessEvaluationId": str(evaluation_id)}
            if dispatch is not None:
                details["dispatchAssignmentId"] = str(dispatch.assignment_id)
            await SqlAuditWriter(session).write(AuditRecord(
                action="PLAN_EXECUTION_RESUMED", outcome=AuditOutcome.SUCCEEDED, actor_type="SERVICE",
                resource_type="OPERATION", resource_id=str(operation.id), organization_id=str(operation.organization_id),
                project_id=str(operation.project_id), request_id=str(correlation_id), details=details,
            ))
        return evaluation_id, dispatch


async def _observe_context(
    session: AsyncSession, snapshot: GateSnapshot, *, epic_id: UUID, evidence_refs: tuple[UUID, ...],
) -> tuple[NewCheck | None, tuple[str, ...] | None]:
    scope = await session.scalar(text("""
        SELECT 1 FROM context.context_package_versions version
        JOIN context.context_packages package ON (package.organization_id,package.project_id,package.id)=
            (version.organization_id,version.project_id,version.context_package_id)
        WHERE (version.organization_id,version.project_id,version.id)=(:org,:project,:context)
          AND (package.epic_id IS NULL OR package.epic_id=:epic)
          AND (package.task_id IS NULL OR package.task_id=:task)
        FOR SHARE OF package
    """), {"org": snapshot.organization_id, "project": snapshot.project_id, "context": snapshot.task.context_package_version_id,
           "epic": epic_id, "task": snapshot.task.task_id})
    if scope is None:
        return NewCheck(CheckCode.CONTEXT, Verdict.FAIL, "HIGH", reason_code="CONTEXT_SCOPE_CHANGED"), None
    local_lookup_failures = {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.STATE_TRANSITION_NOT_ALLOWED}
    try:
        context = await ContextRepository(session).load(
            snapshot.organization_id, snapshot.project_id, snapshot.task.context_package_version_id,
        )
    except ProblemError as error:
        if error.code not in local_lookup_failures:
            raise
        return NewCheck(CheckCode.CONTEXT, Verdict.FAIL, "HIGH", reason_code="CONTEXT_MANIFEST_UNAVAILABLE"), None
    if context.content_hash != snapshot.task.context_manifest_hash:
        return NewCheck(CheckCode.CONTEXT, Verdict.FAIL, "HIGH", reason_code="CONTEXT_MANIFEST_CHANGED"), None
    if not set(evidence_refs) <= {item.ref.version_id for item in context.manifest.items}:
        return NewCheck(CheckCode.CONTEXT, Verdict.FAIL, "HIGH", reason_code="CONTEXT_EVIDENCE_MISMATCH"), None
    try:
        if await context_resources_current(session, context, lock=True):
            return None, worker_context_resources(context)
    except ProblemError as error:
        if error.code not in local_lookup_failures:
            raise
    return NewCheck(CheckCode.SOURCES, Verdict.FAIL, "HIGH", reason_code="CONTEXT_SOURCES_UNAVAILABLE"), None


async def _observe_grant_and_budget(
    session: AsyncSession, snapshot: GateSnapshot, evaluation: NewEvaluation, *, resources: tuple[str, ...] | None,
) -> NewCheck | None:
    """Veto stale or insufficient persisted authority before recording the primary Gate."""
    unavailable = NewCheck(CheckCode.GRANT, Verdict.FAIL, "HIGH", reason_code="WORKER_GRANT_UNAVAILABLE")
    grant = snapshot.worker_grant
    if grant is None or evaluation.grant_snapshot_ref != grant.as_snapshot_ref():
        return unavailable
    stored = (await session.execute(text("""
        SELECT g.scope_snapshot, g.expires_at
        FROM execution.worker_run_grants g
        WHERE (g.organization_id,g.project_id,g.worker_run_id,g.id)=(:org,:project,:run,:grant)
          AND encode(g.scope_hash,'hex')=:hash AND g.policy_version=:policy AND g.revoked_at IS NULL
        FOR SHARE OF g
    """), {"org": snapshot.organization_id, "project": snapshot.project_id, "run": snapshot.worker_run_id,
           "grant": grant.id, "hash": grant.scope_hash, "policy": snapshot.policy_engine_version})).one_or_none()
    # Evaluate expiry after the row lock has been acquired.
    if stored is None or not await session.scalar(text("SELECT :expiry > clock_timestamp()"), {"expiry": stored.expires_at}):
        return unavailable
    try:
        approved = WorkerGrantScope.model_validate(stored.scope_snapshot)
    except ValidationError:
        return unavailable
    if approved.model_dump(by_alias=True, mode="json") != stored.scope_snapshot or "worker_run.read_input" not in approved.actions:
        return unavailable
    if resources is not None and (len(approved.resources) != len(resources) or set(approved.resources) != set(resources)):
        return NewCheck(CheckCode.GRANT, Verdict.FAIL, "HIGH", reason_code="WORKER_GRANT_RESOURCES_MISMATCH")

    profile = evaluation.budget_profile_version
    budget_mismatch = NewCheck(CheckCode.BUDGET, Verdict.FAIL, "HIGH", reason_code="WORKER_BUDGET_BINDING_MISMATCH")
    if profile != approved.budget_profile_version:
        return budget_mismatch
    account = (await session.execute(text("""
        SELECT grant_id,budget_profile_version FROM execution.worker_run_budgets
        WHERE (organization_id,project_id,worker_run_id)=(:org,:project,:run)
    """), {"org": snapshot.organization_id, "project": snapshot.project_id, "run": snapshot.worker_run_id})).one_or_none()
    if account is None:
        # Budget establishment is a separate preparation transaction. A blocked
        # evaluation would prevent establishment for this still-pending Run.
        raise ProblemError(ErrorCode.VERSION_CONFLICT, "The Worker budget has not been established.")
    if (account.grant_id, account.budget_profile_version) != (grant.id, profile):
        return budget_mismatch
    return None


def _merge_plan_gate_checks(
    checks: Sequence[NewCheck], *, task_matches_plan: bool, predecessors_complete: bool, vetoes: Sequence[NewCheck],
) -> tuple[NewCheck, ...]:
    observed: dict[str, NewCheck] = {
        CheckCode.PLAN: NewCheck(CheckCode.PLAN, Verdict.PASS, "INFO"),
        CheckCode.DEPENDENCIES: (
            NewCheck(CheckCode.DEPENDENCIES, Verdict.PASS, "INFO") if predecessors_complete
            else NewCheck(CheckCode.DEPENDENCIES, Verdict.FAIL, "HIGH", reason_code="TASK_PREDECESSORS_INCOMPLETE")
        ),
    }
    # The approved payload check can veto TASK. Its other requirements still need supplied evidence.
    if not task_matches_plan:
        observed[CheckCode.TASK] = NewCheck(CheckCode.TASK, Verdict.FAIL, "HIGH", reason_code="TASK_DIFFERS_FROM_APPROVED_PLAN")
    observed.update((check.check_code, check) for check in vetoes)
    merged = []
    present = set()
    for check in checks:
        fact = observed.get(check.check_code)
        if fact is not None:
            asserted = Verdict(check.result)
            if fact.result == Verdict.FAIL or asserted is Verdict.PASS:
                check = fact
            elif asserted is Verdict.NOT_APPLICABLE:
                check = NewCheck(check.check_code, Verdict.FAIL, "HIGH", reason_code="MANDATORY_PLAN_CHECK")
        present.add(check.check_code)
        merged.append(check)
    return (*merged, *(fact for code, fact in observed.items() if code not in present))


async def _resume_plan(
    session: AsyncSession, operations: OperationRepository, operation: OperationRow, evaluation_id: UUID, correlation_id: UUID,
) -> None:
    cause = (await session.execute(text("""
        SELECT event_id FROM execution.readiness_evaluation_events
        WHERE evaluation_id=:evaluation AND event_type='readiness_evaluation.completed' AND schema_version=1
          AND correlation_id=:correlation
    """), {"evaluation": evaluation_id, "correlation": correlation_id})).scalar_one_or_none()
    if cause is None:
        raise ProblemError(ErrorCode.INTERNAL_ERROR, "The completed readiness event is unavailable.")
    await operations.transition(operation, "RUNNING", EventSpec(
        "operation.resumed", 1, "SERVICE", correlation_id, (DOMAIN_DESTINATION,),
        {"resumeReason": _WORKER_DISPATCH_READY, "resumedBy": ServiceName.API},
        causation_id=cause, reason_code=_WORKER_DISPATCH_READY, from_status="WAITING_FOR_DEPENDENCY", to_status="RUNNING",
    ))
