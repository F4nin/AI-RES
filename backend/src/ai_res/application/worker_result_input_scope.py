"""Record evidence and independent review identity in the admitted Worker envelope."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.context import context_evidence_refs, context_resources_current, worker_context_resources
from ai_res.db.cas import canonical_json
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.readiness.gate import CheckCode, Verdict
from ai_res.modules.readiness.snapshot import CoordinationRunPurpose, GateSnapshot
from ai_res.modules.tasks.plan_versions import PlanSnapshot
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import ContractViolation, ValidationPoint, WorkerContracts, WorkerRunEnvelopeModel


@dataclass(frozen=True, slots=True, repr=False)
class WorkerInputForAdmission:
    dispatch: WorkerDispatch
    contracts: WorkerContracts
    envelope: Mapping[str, Any] | None = None


@dataclass(frozen=True, slots=True, repr=False)
class PrimaryWorkerInputForAdmission:
    dispatch: WorkerDispatch
    contracts: WorkerContracts


@dataclass(frozen=True, slots=True, repr=False)
class CoordinationWorkerInputForAdmission:
    dispatch: WorkerDispatch
    contracts: WorkerContracts
    purpose: CoordinationRunPurpose


async def _input_binding(session: AsyncSession, params: Mapping[str, Any]) -> Row[Any] | None:
    return (await session.execute(text("""
        SELECT w.task_id,w.context_package_version_id,w.input_contract_version,w.attempt_number,w.derivation_reason,w.derived_from_worker_run_id,
            execution.matches_primary_worker_lineage(w.organization_id,w.project_id,w.id,w.derived_from_worker_run_id)
                AS primary_lineage_matches,
            b.run_purpose AS coordination_purpose,b.parent_worker_run_id AS coordination_parent,b.coordination_request_id,
            EXISTS (
                SELECT 1 FROM agents.worker_coordination_manager_decisions m
                WHERE (m.organization_id,m.project_id,m.approved_child_run_id)=(w.organization_id,w.project_id,w.id)
            ) AS reserved_for_coordination,
            t.epic_id,p.correlation_id,e.plan_version_id,v.worker_definition_id,d.worker_role,v.output_schema_id,v.output_schema_version,
            g.scope_snapshot->'resources' AS grant_resources,qa.id AS qa_review_id, g.scope_snapshot->'tools' AS grant_tools,
            e.tool_allowlist_snapshot,v.runtime_profile_version,t.title,t.description,t.task_type,t.acceptance_criteria
        FROM agents.worker_runs w
        JOIN work.tasks t ON (t.organization_id,t.project_id,t.id)=(w.organization_id,w.project_id,w.task_id)
        JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=(w.id,w.latest_readiness_evaluation_id)
        JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
        JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,a.evaluation_id)
        JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=(w.organization_id,w.project_id,w.id,a.grant_id)
        JOIN agents.worker_definition_versions v ON v.id=w.worker_definition_version_id
        JOIN agents.worker_definitions d ON d.id=v.worker_definition_id
        LEFT JOIN agents.worker_coordination_executions b ON
            (b.organization_id,b.project_id,b.child_worker_run_id,b.child_evaluation_id,b.child_grant_id,b.child_grant_scope_hash)=
            (w.organization_id,w.project_id,w.id,e.id,g.id,g.scope_hash)
        LEFT JOIN governance.worker_result_reviews qa ON (qa.organization_id,qa.project_id,qa.reviewer_worker_run_id,qa.source_worker_run_id)=
            (w.organization_id,w.project_id,w.id,w.derived_from_worker_run_id)
        WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:run)
          AND w.status='WAITING_FOR_GATE' AND w.started_with_readiness_evaluation_id IS NULL
          AND (a.id,a.evaluation_id,a.grant_id)=(:assignment,:evaluation,:grant) AND p.operation_id=w.operation_id
        FOR NO KEY UPDATE OF w
    """), params)).one_or_none()


async def build_primary_worker_envelope(
    session: AsyncSession, request: PrimaryWorkerInputForAdmission, snapshot: GateSnapshot,
) -> dict[str, Any]:
    """Project the primary input after the first-start Gate has been revalidated."""
    return await _build_planned_worker_envelope(session, request.dispatch, snapshot, coordination_purpose=None)


async def build_coordination_worker_envelope(
    session: AsyncSession, request: CoordinationWorkerInputForAdmission, snapshot: GateSnapshot,
) -> dict[str, Any]:
    """Project the exact child assignment without inheriting source input."""
    return await _build_planned_worker_envelope(session, request.dispatch, snapshot, coordination_purpose=request.purpose)


async def _build_planned_worker_envelope(
    session: AsyncSession, dispatch: WorkerDispatch, snapshot: GateSnapshot, *, coordination_purpose: CoordinationRunPurpose | None,
) -> dict[str, Any]:
    task, grant = snapshot.task, snapshot.worker_grant
    denied = ProblemError(ErrorCode.ACCESS_DENIED, "Planned Worker input is unavailable for this assignment.")
    if ((dispatch.operation_id, dispatch.worker_run_id) != (snapshot.operation_id, snapshot.worker_run_id)
            or grant is None or grant.id != dispatch.run_grant_id):
        raise denied
    params = {
        "org": snapshot.organization_id, "project": snapshot.project_id, "operation": dispatch.operation_id, "run": dispatch.worker_run_id,
        "assignment": dispatch.assignment_id, "evaluation": dispatch.readiness_evaluation_id, "grant": dispatch.run_grant_id,
    }
    bound = await _input_binding(session, params)
    if (bound is None or bound.grant_tools != [] or bound.tool_allowlist_snapshot != []
            or (bound.task_id, bound.plan_version_id, bound.context_package_version_id)
            != (task.task_id, task.plan_version_id, task.context_package_version_id)):
        raise denied
    if coordination_purpose is None:
        if not bound.primary_lineage_matches or bound.reserved_for_coordination:
            raise denied
    elif (
        coordination_purpose != snapshot.coordination_run_purpose or coordination_purpose != bound.coordination_purpose
        or bound.coordination_parent is None or bound.coordination_request_id is None
    ):
        raise denied
    plan_data = await session.scalar(text("""
        SELECT v.snapshot
        FROM work.plan_executions e
        JOIN work.plan_versions v ON (v.id,v.organization_id,v.project_id)=(e.plan_version_id,e.organization_id,e.project_id)
        JOIN work.plans p ON (p.id,p.organization_id,p.project_id)=(v.plan_id,v.organization_id,v.project_id)
        JOIN governance.plan_version_decisions d
          ON (d.id,d.plan_version_id,d.content_hash,d.organization_id,d.project_id)=
             (e.decision_id,v.id,v.content_hash,v.organization_id,v.project_id)
        JOIN work.plan_item_tasks t ON (t.operation_id,t.organization_id,t.project_id)=(e.operation_id,e.organization_id,e.project_id)
        WHERE (e.operation_id,e.organization_id,e.project_id,v.id,p.epic_id,t.task_id,t.item_id)=
              (:operation,:org,:project,:plan,:epic,:task,:item)
          AND d.decision='APPROVE' AND t.item_id=ANY(d.approved_items)
          AND encode(v.content_hash,'hex')=:plan_hash
    """), params | {"plan": task.plan_version_id, "epic": bound.epic_id, "task": task.task_id, "item": task.plan_item_id, "plan_hash": task.plan_hash})
    if plan_data is None or sha256(canonical_json(plan_data).encode()).hexdigest() != task.plan_hash:
        raise denied
    try:
        plan = PlanSnapshot.model_validate(plan_data)
    except ValueError:
        raise denied from None
    items = [item for item in plan.items if item.id == task.plan_item_id]
    if len(items) != 1:
        raise denied
    item = items[0]
    if (
        (bound.title, bound.description, bound.task_type, bound.acceptance_criteria)
        != (item.title, item.description, item.task_type, list(item.acceptance_criteria))
        or not item.acceptance_criteria or any(not criterion.strip() for criterion in item.acceptance_criteria)
    ):
        raise denied
    criterion_ids = tuple(f"{item.id}:{number}" for number in range(1, len(item.acceptance_criteria) + 1))
    methods = await session.scalar(text("""
        SELECT details->'verificationMethods' FROM execution.readiness_check_results
        WHERE (worker_run_id,readiness_evaluation_id,check_code,result)=(:run,:evaluation,:check,:pass)
    """), params | {"check": CheckCode.OUTPUT.value, "pass": Verdict.PASS.value})
    if not isinstance(methods, dict) or methods.keys() != set(criterion_ids):
        raise denied

    context = await ContextRepository(session).load(snapshot.organization_id, snapshot.project_id, task.context_package_version_id)
    if context.content_hash != task.context_manifest_hash:
        raise denied
    envelope: dict[str, Any] = {
        "contractVersion": bound.input_contract_version, "workerRunId": str(dispatch.worker_run_id),
        "organizationId": str(snapshot.organization_id), "projectId": str(snapshot.project_id), "epicId": str(bound.epic_id),
        "taskId": str(task.task_id), "workerDefinitionId": str(bound.worker_definition_id), "workerRole": bound.worker_role,
        "runtimeProfileVersion": bound.runtime_profile_version,
        "contextPackageVersionId": str(context.version_id), "contextChecksum": context.content_hash, "planVersionId": str(task.plan_version_id),
        "goal": item.title,
        "scope": {"included": [
            *([item.description] if item.description else []),
            *([f"Expected output: {item.expected_output}"] if item.expected_output else []),
        ]} if item.description or item.expected_output else {},
        "inputRefs": context_evidence_refs(context),
        "expectedOutputSchema": {"schemaId": bound.output_schema_id, "schemaVersion": bound.output_schema_version},
        "acceptanceCriteria": [
            {"criterionId": criterion_id, "description": criterion, "verificationMethod": methods[criterion_id]}
            for criterion_id, criterion in zip(criterion_ids, item.acceptance_criteria, strict=True)
        ],
        "allowedTools": [], "correlationId": str(bound.correlation_id), "attempt": bound.attempt_number,
        "idempotencyKey": f"primary-input:{dispatch.assignment_id}", "runPurpose": "PRIMARY",
    }
    if coordination_purpose is not None:
        envelope.update(
            runPurpose=coordination_purpose, parentWorkerRunId=str(bound.coordination_parent),
            coordinationRequestId=str(bound.coordination_request_id), idempotencyKey=f"coordination-input:{dispatch.assignment_id}",
        )
    elif bound.derived_from_worker_run_id is not None:
        envelope["parentWorkerRunId"] = str(bound.derived_from_worker_run_id)
    return envelope


async def record_worker_result_input_scope(
    session: AsyncSession, dispatch: WorkerDispatch, contracts: WorkerContracts, payload: Mapping[str, Any],
    *, persist_qa_envelope: bool = False, persist_worker_envelope: bool = False,
) -> None:
    """Called by the trusted Backend before confirming the first execution, in that same UoW."""
    try:
        envelope, validated = contracts.check_snapshot("envelope", payload, ValidationPoint.PRE_EXECUTION)
    except ContractViolation:
        raise ProblemError(ErrorCode.VALIDATION_ERROR, "Worker input violates its envelope contract.") from None
    denied = ProblemError(ErrorCode.ACCESS_DENIED, "Worker input does not match the admitted assignment.")
    if not isinstance(envelope, WorkerRunEnvelopeModel) or envelope.worker_run_id != dispatch.worker_run_id:
        raise denied
    params = {
        "org": envelope.organization_id, "project": envelope.project_id, "operation": dispatch.operation_id, "run": dispatch.worker_run_id,
        "assignment": dispatch.assignment_id, "evaluation": dispatch.readiness_evaluation_id, "grant": dispatch.run_grant_id,
    }
    row = await _input_binding(session, params)
    if row is None or (
        envelope.task_id, envelope.context_package_version_id, envelope.contract_version, envelope.attempt,
        envelope.epic_id, envelope.correlation_id, envelope.plan_version_id, envelope.worker_definition_id, envelope.worker_role,
        envelope.expected_output_schema,
    ) != (
        row.task_id, row.context_package_version_id, row.input_contract_version, row.attempt_number,
        row.epic_id, row.correlation_id, row.plan_version_id, row.worker_definition_id, row.worker_role,
        {"schemaId": row.output_schema_id, "schemaVersion": row.output_schema_version},
    ):
        raise denied

    independent = row.derivation_reason == "INDEPENDENT_REVIEW"
    if (persist_qa_envelope and (not independent or persist_worker_envelope)) or (persist_worker_envelope and independent):
        raise denied
    if independent != (envelope.run_purpose == "INDEPENDENT_QA") or envelope.review_id != row.qa_review_id:
        raise denied
    if independent and (row.qa_review_id is None or envelope.worker_role != "QUALITY_ASSURANCE"
                        or envelope.parent_worker_run_id != row.derived_from_worker_run_id
                        or envelope.coordination_request_id is not None or not envelope.input_refs):
        raise denied

    if row.reserved_for_coordination:
        if row.coordination_purpose is None or (
            envelope.run_purpose, envelope.parent_worker_run_id, envelope.coordination_request_id,
        ) != (row.coordination_purpose, row.coordination_parent, row.coordination_request_id):
            raise denied
    elif envelope.run_purpose not in {"PRIMARY", "INDEPENDENT_QA"}:
        raise denied

    context = await ContextRepository(session).load(envelope.organization_id, envelope.project_id, envelope.context_package_version_id)
    if context.content_hash != envelope.context_checksum or not await context_resources_current(session, context, lock=True):
        raise denied
    required_resources = set(worker_context_resources(context))
    if (not isinstance(row.grant_resources, list) or len(row.grant_resources) != len(required_resources)
            or not all(isinstance(resource, str) for resource in row.grant_resources) or set(row.grant_resources) != required_resources):
        raise denied
    allowed = set()
    for reference in context_evidence_refs(context):
        allowed.add(canonical_json(reference))
        allowed.add(canonical_json({key: value for key, value in reference.items() if key != "checksum"}))
    if not {canonical_json(reference) for reference in envelope.input_refs} <= allowed:
        raise ProblemError(ErrorCode.ACCESS_DENIED, "Worker input evidence is outside the sealed Context.")
    await session.execute(text("""
        INSERT INTO execution.worker_result_input_scopes(organization_id,project_id,worker_run_id,assignment_id,evaluation_id,
            context_version_id,evidence,qa_review_id,qa_envelope,worker_envelope)
        VALUES (:org,:project,:run,:assignment,:evaluation,:context,CAST(:evidence AS jsonb),:qa_review,
                CAST(:qa_envelope AS jsonb),CAST(:worker_envelope AS jsonb))
    """), params | {"context": context.version_id, "evidence": canonical_json(envelope.input_refs), "qa_review": row.qa_review_id,
                     "qa_envelope": canonical_json(validated) if persist_qa_envelope else None,
                     "worker_envelope": canonical_json(validated) if persist_worker_envelope else None})
