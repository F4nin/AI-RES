"""Build the initial blind-first input for an assigned independent QA Run."""

from hashlib import sha256
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.context import context_evidence_refs, context_resources_current, worker_context_resources
from ai_res.db.cas import canonical_json
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.readiness.snapshot import GateSnapshot
from ai_res.modules.tasks.plan_versions import PlanSnapshot
from ai_res.orchestration.contracts import PLAN_EXECUTION_WORKFLOW, PLAN_WORKFLOW_CONTRACT_VERSION
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import ContractViolation, ValidationPoint, WorkerContracts

_QA_GOAL = "Independently evaluate the approved acceptance criteria against the assigned evidence."


async def build_blind_first_qa_envelope(
    session: AsyncSession, dispatch: WorkerDispatch, snapshot: GateSnapshot, contracts: WorkerContracts,
) -> dict[str, Any]:
    """Project a QA envelope in the trusted first-start UoW after Gate revalidation."""
    denied = ProblemError(ErrorCode.ACCESS_DENIED, "Blind-first QA input is unavailable for this assignment.")
    task, grant = snapshot.task, snapshot.worker_grant
    if ((snapshot.worker_run_id, snapshot.operation_id) != (dispatch.worker_run_id, dispatch.operation_id)
            or grant is None or grant.id != dispatch.run_grant_id):
        raise denied

    row = (await session.execute(text("""
        SELECT t.epic_id,w.input_contract_version,w.attempt_number,d.worker_definition_id,d.output_schema_id,d.output_schema_version,
               d.runtime_profile_version,
               parent.correlation_id,review.id AS review_id,review.source_worker_run_id,plan_version.snapshot AS plan,
               g.scope_snapshot->'resources' AS grant_resources
        FROM agents.worker_runs w
        JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=(w.organization_id,w.project_id,w.operation_id,w.task_id)
        JOIN execution.readiness_evaluations gate ON (gate.worker_run_id,gate.id)=(w.id,w.latest_readiness_evaluation_id)
        JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=(w.id,gate.id)
        JOIN platform.operation_execution_assignments parent ON (parent.organization_id,parent.project_id,parent.operation_id,parent.id)=
            (w.organization_id,w.project_id,w.operation_id,a.operation_assignment_id)
        JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=(w.organization_id,w.project_id,w.id,a.grant_id)
        JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id
        JOIN agents.worker_definitions definition ON definition.id=d.worker_definition_id
        JOIN governance.worker_result_reviews review ON (review.organization_id,review.project_id,review.reviewer_worker_run_id,review.source_worker_run_id)=
            (w.organization_id,w.project_id,w.id,w.derived_from_worker_run_id)
        JOIN work.plan_executions execution ON (execution.organization_id,execution.project_id,execution.operation_id,execution.plan_version_id)=
            (w.organization_id,w.project_id,w.operation_id,gate.plan_version_id)
        JOIN work.plan_versions plan_version ON (plan_version.organization_id,plan_version.project_id,plan_version.id)=
            (execution.organization_id,execution.project_id,execution.plan_version_id)
        JOIN work.plans plan ON (plan.organization_id,plan.project_id,plan.epic_id,plan.id)=
            (w.organization_id,w.project_id,t.epic_id,plan_version.plan_id)
        JOIN governance.plan_version_decisions decision ON
            (decision.organization_id,decision.project_id,decision.plan_version_id,decision.id,decision.content_hash)=
            (execution.organization_id,execution.project_id,plan_version.id,execution.decision_id,plan_version.content_hash)
        JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
            (execution.organization_id,execution.project_id,execution.operation_id,t.id)
        WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:run)
          AND w.derivation_reason='INDEPENDENT_REVIEW' AND definition.worker_role='QUALITY_ASSURANCE'
          AND review.visible_result_reason IS NULL AND w.status='WAITING_FOR_GATE' AND w.started_with_readiness_evaluation_id IS NULL
          AND (t.id,t.row_version,w.context_package_version_id,d.id)=(:task,:task_version,:context,:definition)
          AND (gate.id,gate.task_version,gate.context_package_version_id,gate.worker_definition_version_id)=(:evaluation,t.row_version,:context,d.id)
          AND gate.evaluation_status='COMPLETED' AND gate.gate_outcome='READY'
          AND encode(gate.output_contract_hash,'hex')=:output_hash AND gate.output_contract_version=d.output_contract_version
          AND d.status='ACTIVE' AND d.input_contract_version=w.input_contract_version AND d.output_contract_version=w.output_contract_version
          AND (a.id,a.grant_id)=(:assignment,:grant)
          AND parent.workflow_type=:workflow AND parent.workflow_contract_version=:workflow_major
          AND parent.start_admitted AND parent.workflow_run_id IS NOT NULL AND parent.revoked_at IS NULL
          AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp() AND g.scope_snapshot->'actions' ? 'worker_run.read_input'
          AND g.policy_version=gate.policy_engine_version AND g.policy_version=:policy_version
          AND gate.grant_snapshot_ref->>'id'=g.id::text AND gate.grant_snapshot_ref->>'scopeHash'=:grant_hash
          AND encode(g.scope_hash,'hex')=:grant_hash
          AND plan_version.id=:plan_version AND encode(plan_version.content_hash,'hex')=:plan_hash
          AND decision.decision='APPROVE' AND item.item_id=:item AND item.item_id=ANY(decision.approved_items)
          AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                          WHERE newer.worker_run_id=w.id AND newer.evaluation_number>gate.evaluation_number)
          AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluation_events invalidated
                          WHERE invalidated.evaluation_id=gate.id AND invalidated.event_type='readiness_evaluation.stale')
        FOR NO KEY UPDATE OF w FOR SHARE OF t
    """), {
        "org": snapshot.organization_id, "project": snapshot.project_id, "operation": dispatch.operation_id, "run": dispatch.worker_run_id,
        "task": task.task_id, "task_version": task.task_version, "context": task.context_package_version_id, "definition": snapshot.definition_version_id,
        "evaluation": dispatch.readiness_evaluation_id, "output_hash": snapshot.output_contract_hash,
        "assignment": dispatch.assignment_id, "grant": grant.id, "grant_hash": grant.scope_hash, "policy_version": snapshot.policy_engine_version,
        "workflow": PLAN_EXECUTION_WORKFLOW, "workflow_major": PLAN_WORKFLOW_CONTRACT_VERSION,
        "plan_version": task.plan_version_id, "plan_hash": task.plan_hash, "item": task.plan_item_id,
    })).one_or_none()
    if row is None:
        raise denied

    try:
        plan = PlanSnapshot.model_validate(row.plan)
        hash_matches = sha256(canonical_json(row.plan).encode()).hexdigest() == task.plan_hash
    except ValueError:
        raise denied from None
    items = [item for item in plan.items if item.id == task.plan_item_id]
    if not hash_matches or len(items) != 1 or not items[0].acceptance_criteria or any(not criterion.strip() for criterion in items[0].acceptance_criteria):
        raise denied
    approved_item = items[0]

    context = await ContextRepository(session).load(snapshot.organization_id, snapshot.project_id, task.context_package_version_id)
    if context.content_hash != task.context_manifest_hash or not await context_resources_current(session, context, lock=True):
        raise denied
    expected_resources = worker_context_resources(context)
    resources = row.grant_resources
    if (not isinstance(resources, list) or len(resources) != len(expected_resources)
            or not all(isinstance(resource, str) for resource in resources) or set(resources) != set(expected_resources)):
        raise denied

    candidate = {
        "contractVersion": row.input_contract_version, "workerRunId": str(dispatch.worker_run_id),
        "organizationId": str(snapshot.organization_id), "projectId": str(snapshot.project_id), "epicId": str(row.epic_id),
        "taskId": str(task.task_id), "workerDefinitionId": str(row.worker_definition_id), "workerRole": "QUALITY_ASSURANCE",
        "contextPackageVersionId": str(context.version_id), "contextChecksum": context.content_hash, "planVersionId": str(task.plan_version_id),
        "goal": _QA_GOAL, "scope": {}, "inputRefs": context_evidence_refs(context),
        "expectedOutputSchema": {"schemaId": row.output_schema_id, "schemaVersion": row.output_schema_version},
        "acceptanceCriteria": [
            {"criterionId": f"{approved_item.id}:{index}", "description": criterion, "verificationMethod": "INDEPENDENT_QA"}
            for index, criterion in enumerate(approved_item.acceptance_criteria, start=1)
        ],
        "allowedTools": [], "correlationId": str(row.correlation_id), "attempt": row.attempt_number,
        "idempotencyKey": f"qa-input:{dispatch.assignment_id}", "runPurpose": "INDEPENDENT_QA",
        "parentWorkerRunId": str(row.source_worker_run_id), "reviewId": str(row.review_id),
    }
    if row.runtime_profile_version is not None:
        candidate["runtimeProfileVersion"] = row.runtime_profile_version
    try:
        _, envelope = contracts.check_snapshot("envelope", candidate, ValidationPoint.PRE_EXECUTION)
    except ContractViolation:
        raise denied from None
    return envelope
