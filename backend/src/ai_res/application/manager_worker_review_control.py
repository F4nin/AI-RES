"""NCP-30: an assigned Manager opinion is separate from Backend verification.

Only this trusted tenant Backend reads domain state. Policy authorizes the
exact bounded projection outside the transaction and revalidates it locally
before any text is returned or an immutable opinion is recorded.
"""

import json
from asyncio import timeout
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from math import isfinite
from typing import Any, Protocol
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import context_evidence_refs, context_resources_current
from ai_res.application.worker_verification import VerificationAssessment, _independent_evidence, record_worker_verification
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.iam.platform_credentials import PlatformAction, VerifiedPlatformCredential
from ai_res.modules.tasks.plan_versions import PlanSnapshot
from ai_res.modules.worker_runs.repository import TERMINAL, WorkerRunRepository
from ai_res.modules.worker_verification.decision import ManagerVerification, RiskTier, VerificationMode, VerificationTarget
from ai_res.orchestration.contracts import OperationRef
from ai_res.platform.clock import utc_now
from ai_res.platform.manager_worker_review_contract import ManagerWorkerReviewDecision as ManagerWorkerReviewDecision
from ai_res.platform.manager_worker_review_contract import consultation_projection_sha256
from ai_res.platform.ports import AuditOutcome, AuditRecord, ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets

_READ = "manager.read_worker_result_review"
_RECORD = "manager.record_worker_result_review"
_RECORD_QA = "manager.record_qa_result_review"
_METHODS = frozenset({"MANAGER_REVIEW", "INDEPENDENT_QA", "SCHEMA_VALIDATION", "TEST_EXECUTION", "HUMAN_REVIEW", "OTHER"})


def _hidden() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker result review unavailable.")


def _decision_body(decision: ManagerWorkerReviewDecision) -> dict[str, Any]:
    body = decision.model_dump(by_alias=True, mode="json")
    body["evidenceRefs"], body["reasonCodes"] = sorted(body["evidenceRefs"]), sorted(body["reasonCodes"])
    disclosure = body.get("consultationDisclosure")
    if disclosure is not None:
        disclosure["findingIds"] = sorted(disclosure["findingIds"])
        disclosure["limitationIndexes"] = sorted(disclosure["limitationIndexes"])
    return body


def _decision_fingerprint(decision: ManagerWorkerReviewDecision) -> bytes:
    return sha256(canonical_json(_decision_body(decision)).encode()).digest()


@dataclass(frozen=True, slots=True, repr=False)
class AssignedWorkerReviewCommand:
    operation_id: UUID
    workflow_id: str
    workflow_run_id: UUID
    action: PlatformAction
    worker_run_id: UUID
    worker_result_id: UUID
    decision: ManagerWorkerReviewDecision | None = None
    include_consultation: bool = False
    receipt_decision_id: UUID | None = None


@dataclass(frozen=True, slots=True, repr=False)
class WorkerReviewPolicyInput:
    assignment_id: UUID
    organization_id: UUID
    project_id: UUID
    correlation_id: UUID
    command: AssignedWorkerReviewCommand
    projection_json: str
    input_hash: str
    classification: str
    qa_classification: str | None
    evidence_version_ids: frozenset[UUID]
    proposal_targets: frozenset[tuple[str, str, str | None]]
    qa_gate_id: UUID | None = None
    requires_qa_completion: bool = False
    alternate_input_hash: str | None = None


@dataclass(frozen=True, slots=True, repr=False)
class WorkerReviewPolicyGrant:
    binding: WorkerReviewPolicyInput
    policy_version: str
    expires_at: datetime
    allowed_evidence_refs: frozenset[UUID]
    allowed_proposal_targets: frozenset[tuple[str, str, str | None]]
    allow_result_payloads: bool = False


class ManagerWorkerReviewPolicy(Protocol):
    async def authorize(self, binding: WorkerReviewPolicyInput) -> WorkerReviewPolicyGrant | None:
        """Authorize each exact Result, QA, classification, evidence and proposal target."""
        ...

    async def revalidate(self, session: AsyncSession, grant: WorkerReviewPolicyGrant) -> bool:
        """Recheck current ACL/classification locally in the tenant transaction."""
        ...


class ManagerWorkerReviewControl:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], policy: ManagerWorkerReviewPolicy, *,
        timeout_seconds: float, max_projection_bytes: int,
    ) -> None:
        if not isfinite(timeout_seconds) or timeout_seconds <= 0 or type(max_projection_bytes) is not int or max_projection_bytes <= 0:
            raise ValueError("Manager review requires explicit positive timeout and projection limits.")
        self._factory, self._policy, self._timeout, self._max_bytes = factory, policy, timeout_seconds, max_projection_bytes

    async def execute(
        self, credential: VerifiedPlatformCredential, command: AssignedWorkerReviewCommand, tenant: OperationRef,
    ) -> dict[str, Any]:
        if (credential.issuer is not ServiceName.MANAGER_RUNTIME or credential.expires_at <= utc_now()
                or command.action.value not in {_READ, _RECORD, _RECORD_QA}
                or (command.action.value != _READ) != (command.decision is not None)
                or (command.include_consultation and command.action.value != _READ)
                or (command.receipt_decision_id is not None and (command.action.value != _READ or command.include_consultation))):
            raise _hidden()
        if command.decision is not None:
            # Frozen model_copy is not a validation boundary.
            command = AssignedWorkerReviewCommand(
                command.operation_id, command.workflow_id, command.workflow_run_id, command.action,
                command.worker_run_id, command.worker_result_id,
                ManagerWorkerReviewDecision.model_validate(command.decision.model_dump(by_alias=True, mode="json")),
            )
            if command.decision is not None and command.decision.consultation_disclosure is not None and command.action.value != _RECORD:
                raise _hidden()
        async with UnitOfWork(self._factory) as uow:
            binding = await self._resolve(uow, credential, command, tenant)
        try:
            async with timeout(self._timeout):
                grant = await self._policy.authorize(binding)
        except Exception:
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Worker review Policy unavailable.") from None
        if (not isinstance(grant, WorkerReviewPolicyGrant) or grant.binding != binding
                or grant.allow_result_payloads is not True or not grant.policy_version or scan_secrets(grant.policy_version).found
                or not isinstance(grant.expires_at, datetime) or grant.expires_at.utcoffset() is None
                or not binding.evidence_version_ids <= grant.allowed_evidence_refs
                or not binding.proposal_targets <= grant.allowed_proposal_targets):
            raise _hidden()
        async with UnitOfWork(self._factory) as uow:
            current = await self._resolve(uow, credential, command, tenant)
            if current != binding:
                raise _hidden()
            try:
                async with timeout(self._timeout):
                    allowed = await self._policy.revalidate(uow.session, grant)
            except Exception:
                raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Worker review Policy unavailable.") from None
            if allowed is not True or min(grant.expires_at, credential.expires_at) <= utc_now():
                raise _hidden()
            if command.receipt_decision_id is not None:
                return {"operationId": str(command.operation_id), "workerRunId": str(command.worker_run_id),
                        "workerResultId": str(command.worker_result_id), "decisionId": str(command.receipt_decision_id)}
            result: dict[str, Any] = json.loads(current.projection_json) | {"inputHash": current.input_hash}
            if command.decision is not None:
                result = await (
                    self._record_qa(uow.session, current, grant) if command.action.value == _RECORD_QA
                    else self._record(uow.session, current, grant)
                )
            if min(grant.expires_at, credential.expires_at) <= utc_now():
                raise _hidden()
        return result

    async def _resolve(
        self, uow: UnitOfWork, credential: VerifiedPlatformCredential, command: AssignedWorkerReviewCommand, tenant: OperationRef,
    ) -> WorkerReviewPolicyInput:
        if tenant.operation_id != str(command.operation_id):
            raise _hidden()
        org, project = UUID(tenant.organization_id), UUID(tenant.project_id)
        await uow.with_tenant(org, project)
        session = uow.session
        if await session.scalar(text("SHOW transaction_isolation")) != "read committed":
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker review requires read committed isolation.")
        params = {
            "org": org, "project": project, "operation": command.operation_id, "assignment": credential.assignment_id,
            "workflow": command.workflow_id, "workflow_run": command.workflow_run_id, "action": command.action.value,
            "expires": credential.expires_at, "run": command.worker_run_id, "result": command.worker_result_id,
            "replay": False, "terminal": sorted(TERMINAL), "read_action": _READ, "qa_action": _RECORD_QA,
            "receipt": command.receipt_decision_id is not None, "record_action": _RECORD,
        }
        if command.decision is not None:
            # The immutable key spans Operations and Runs within this tenant.
            # Take it before assignment/Operation/source locks in both short
            # transactions; never retain it while calling external Policy.
            await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {
                "key": f"ai_res.manager_worker_result_decision:{org}:{project}:{command.decision.decision_id}",
            })
        parent = await session.scalar(text("""
            SELECT id FROM platform.operation_execution_assignments
            WHERE (organization_id,project_id,operation_id,id,workflow_id,workflow_run_id)=
                (:org,:project,:operation,:assignment,:workflow,:workflow_run)
              AND workflow_type='PlanExecutionWorkflow' AND workflow_contract_version=2 AND task_queue='ai-res-manager'
              AND start_admitted AND revoked_at IS NULL AND :action=ANY(allowed_actions) AND :expires>clock_timestamp()
              AND (NOT :receipt OR :record_action=ANY(allowed_actions))
            FOR SHARE
        """), params)
        if parent is None or await session.scalar(text("""
            SELECT id FROM operations.operations WHERE (organization_id,project_id,id)=(:org,:project,:operation)
              AND operation_type='PLAN_EXECUTION' AND status IN ('RUNNING','WAITING_FOR_DEPENDENCY') FOR NO KEY UPDATE
        """), params) is None:
            raise _hidden()
        if command.decision is not None:
            decisions = "manager_qa_result_decisions" if command.action.value == _RECORD_QA else "manager_worker_result_decisions"
            params["replay"] = await session.scalar(text(f"""
                SELECT EXISTS(SELECT 1 FROM governance.{decisions}
                    WHERE (organization_id,project_id,id,operation_id,assignment_id,workflow_run_id,worker_run_id,worker_result_id,command_hash)=
                        (:org,:project,:id,:operation,:assignment,:workflow_run,:run,:result,:fingerprint))
            """), params | {"id": command.decision.decision_id, "fingerprint": _decision_fingerprint(command.decision)}) is True  # noqa: S608
        if command.receipt_decision_id is not None:
            committed = await session.scalar(text("""
                SELECT id FROM governance.manager_worker_result_decisions
                WHERE (organization_id,project_id,id,operation_id,assignment_id,workflow_run_id,worker_run_id,worker_result_id)=
                    (:org,:project,:id,:operation,:assignment,:workflow_run,:run,:result)
            """), params | {"id": command.receipt_decision_id})
            if committed is None:
                raise _hidden()
            params["replay"] = True
        source = (await session.execute(text("""
            SELECT w.task_id,w.context_package_version_id,w.row_version,w.started_with_readiness_evaluation_id,
                   r.payload,r.payload_hash,g.scope_snapshot->>'classification' AS classification,
                   t.title,t.description,t.task_type,t.acceptance_criteria,pi.item_id,pe.plan_version_id,pv.snapshot,pv.content_hash AS plan_hash,
                   p.correlation_id,p.allowed_actions,w.derivation_reason
            FROM agents.worker_runs w
            JOIN agents.worker_results r ON (r.organization_id,r.project_id,r.worker_run_id,r.id)=(w.organization_id,w.project_id,w.id,:result)
            JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=(w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN work.plan_item_tasks pi ON (pi.organization_id,pi.project_id,pi.operation_id,pi.task_id)=(t.organization_id,t.project_id,t.operation_id,t.id)
            JOIN work.plan_executions pe ON (pe.organization_id,pe.project_id,pe.operation_id)=(pi.organization_id,pi.project_id,pi.operation_id)
            JOIN work.plan_versions pv ON (pv.organization_id,pv.project_id,pv.id)=(pe.organization_id,pe.project_id,pe.plan_version_id)
            JOIN governance.plan_version_decisions pd ON (pd.organization_id,pd.project_id,pd.id,pd.plan_version_id,pd.content_hash)=
                (pe.organization_id,pe.project_id,pe.decision_id,pv.id,pv.content_hash)
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.started_with_readiness_evaluation_id)
            JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(w.id,(e.grant_snapshot_ref->>'id')::uuid)
            JOIN platform.operation_execution_assignments p ON (p.organization_id,p.project_id,p.operation_id,p.id)=
                (w.organization_id,w.project_id,w.operation_id,:assignment)
            WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:run)
              AND (w.status IN ('REVIEW_PENDING','QA_PENDING') OR (w.status=ANY(CAST(:terminal AS text[])) AND (
                  :replay OR (:action=:read_action AND :qa_action=ANY(p.allowed_actions) AND EXISTS (
                      SELECT 1 FROM governance.manager_qa_result_decisions decided
                      WHERE (decided.organization_id,decided.project_id,decided.operation_id,decided.assignment_id,
                             decided.workflow_run_id,decided.worker_run_id,decided.worker_result_id)=
                            (w.organization_id,w.project_id,w.operation_id,p.id,p.workflow_run_id,w.id,r.id)
                  ))
              )))
              AND (:action<>:qa_action OR w.derivation_reason='INDEPENDENT_REVIEW')
              AND (NOT :receipt OR (w.derivation_reason IS DISTINCT FROM 'INDEPENDENT_REVIEW' AND w.result_ref->>'id'=r.id::text))
              AND (w.derivation_reason IS DISTINCT FROM 'INDEPENDENT_REVIEW' OR :qa_action=ANY(p.allowed_actions) OR NOT EXISTS (
                  SELECT 1 FROM platform.worker_dispatch_assignments dispatched
                  WHERE (dispatched.operation_assignment_id,dispatched.worker_run_id,dispatched.evaluation_id)=
                        (p.id,w.id,w.started_with_readiness_evaluation_id)
              ))
              AND (w.derivation_reason IS DISTINCT FROM 'INDEPENDENT_REVIEW' OR (:action IN (:read_action,:qa_action) AND EXISTS (
                  SELECT 1 FROM governance.worker_result_reviews own_review
                  JOIN governance.worker_review_findings finding ON
                      (finding.organization_id,finding.project_id,finding.review_id,finding.reviewer_worker_run_id,finding.reviewer_result_id)=
                      (own_review.organization_id,own_review.project_id,own_review.id,w.id,r.id)
                  JOIN agents.worker_runs author ON (author.organization_id,author.project_id,author.id)=
                      (own_review.organization_id,own_review.project_id,own_review.source_worker_run_id)
                  WHERE (own_review.organization_id,own_review.project_id,own_review.reviewer_worker_run_id,own_review.source_worker_run_id)=
                      (w.organization_id,w.project_id,w.id,w.derived_from_worker_run_id)
                    AND author.operation_id=w.operation_id AND author.task_id=w.task_id
                    AND author.context_package_version_id<>w.context_package_version_id
                    AND finding.outcome=r.payload->>'outcome' AND r.payload->>'resultStatus'='COMPLETED'
              )))
              AND pd.decision='APPROVE' AND pi.item_id=ANY(pd.approved_items)
            FOR NO KEY UPDATE OF w FOR SHARE OF t
        """), params)).one_or_none()
        if (source is None or not source.classification
                or sha256(canonical_json(source.payload).encode()).digest() != bytes(source.payload_hash)
                or sha256(canonical_json(source.snapshot).encode()).digest() != bytes(source.plan_hash)):
            raise _hidden()
        plan = PlanSnapshot.model_validate(source.snapshot)
        items = [item for item in plan.items if item.id == source.item_id]
        if len(items) != 1:
            raise _hidden()
        item = items[0]
        if (source.title, source.description, source.task_type, source.acceptance_criteria) != (
            item.title, item.description, item.task_type, list(item.acceptance_criteria),
        ):
            raise _hidden()
        context = await ContextRepository(session).load(org, project, source.context_package_version_id)
        if not await context_resources_current(session, context, lock=True):
            raise _hidden()
        refs = context_evidence_refs(context)
        methods = await session.scalar(text("""
            SELECT details->'verificationMethods' FROM execution.readiness_check_results
            WHERE (worker_run_id,readiness_evaluation_id,check_code,result)=(:run,:gate,'OUTPUT','PASS')
        """), params | {"gate": source.started_with_readiness_evaluation_id})
        keys = tuple(f"{item.id}:{n}" for n in range(1, len(item.acceptance_criteria) + 1))
        if (not keys or not isinstance(methods, dict) or methods.keys() != set(keys)
                or not all(value in _METHODS for value in methods.values())):
            raise _hidden()
        qa_id, qa, qa_refs, qa_classification, requires_qa_completion = await _read_qa(
            session, params, source.context_package_version_id, require_completion=_RECORD_QA in source.allowed_actions,
        )
        refs = sorted({canonical_json(ref): ref for ref in [*refs, *qa_refs]}.values(), key=canonical_json)
        result_projection = _result_projection(source.payload)
        risk = (await session.execute(text("""
            SELECT risk_tier,verification_mode,independent_qa_required,plan_hash,
                   qa_definition_version_id,qa_context_version_id,model_profile_id FROM governance.worker_verification_plans
            WHERE (organization_id,project_id,source_worker_run_id,source_task_id,source_context_version_id)=(:org,:project,:run,:task,:context)
        """), params | {"task": source.task_id, "context": source.context_package_version_id})).one_or_none()
        if risk is not None and qa is not None and await session.scalar(text("""
            SELECT EXISTS(SELECT 1 FROM agents.worker_runs qa
                JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(qa.id,qa.started_with_readiness_evaluation_id)
                JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(qa.id,(e.grant_snapshot_ref->>'id')::uuid)
                WHERE (qa.organization_id,qa.project_id,qa.id,qa.worker_definition_version_id,qa.context_package_version_id)=
                    (:org,:project,:qa_run,:definition,:qa_context) AND g.scope_snapshot->>'modelProfileId'=:profile)
        """), params | {"qa_run": UUID(qa["reviewerWorkerRunId"]), "definition": risk.qa_definition_version_id,
                       "qa_context": risk.qa_context_version_id, "profile": str(risk.model_profile_id)}) is not True:
            raise _hidden()
        verification_plan = {
            "riskTier": "UNKNOWN" if risk is None else RiskTier(risk.risk_tier).value,
            "verificationMode": "CRITICAL" if risk is None else VerificationMode(risk.verification_mode).value,
            "independentQaRequired": True if risk is None else risk.independent_qa_required,
            "verificationPlanHash": None if risk is None else bytes(risk.plan_hash).hex(),
        }
        projection = {
            "operationId": str(command.operation_id), "workerRunId": str(command.worker_run_id), "workerResultId": str(command.worker_result_id),
            "workerRunVersion": source.row_version, "contextPackageVersionId": str(source.context_package_version_id),
            "qaReviewId": None if qa_id is None else str(qa_id), "reviewInput": {
                "taskId": str(source.task_id), "planVersionId": str(source.plan_version_id), "planItemId": str(source.item_id),
                "contextManifestHash": context.content_hash, "sourceResultChecksum": bytes(source.payload_hash).hex(),
                "sourceResult": result_projection, "acceptanceCriteria": [
                    {"criterionId": key, "description": criterion, "verificationMethod": methods[key]}
                    for key, criterion in zip(keys, item.acceptance_criteria, strict=True)
                ], "evidenceRefs": refs, "verificationPlan": verification_plan, "qa": qa,
            },
        }
        qa_gate_id = None
        if source.derivation_reason == "INDEPENDENT_REVIEW" and _RECORD_QA in source.allowed_actions:
            own = (await session.execute(text("""
                SELECT review.id,review.source_worker_run_id,review.source_result_id,author.context_package_version_id
                FROM governance.worker_result_reviews review
                JOIN agents.worker_runs author ON author.id=review.source_worker_run_id
                JOIN agents.worker_runs reviewer ON reviewer.id=review.reviewer_worker_run_id
                JOIN platform.worker_dispatch_assignments dispatch ON (dispatch.worker_run_id,dispatch.evaluation_id)=
                    (reviewer.id,reviewer.started_with_readiness_evaluation_id)
                JOIN agents.worker_run_events requested ON requested.worker_run_id=reviewer.id
                JOIN agents.worker_run_events submitted ON submitted.event_id=requested.causation_id
                JOIN governance.worker_review_findings finding ON (finding.review_id,finding.reviewer_worker_run_id,finding.reviewer_result_id)=
                    (review.id,review.reviewer_worker_run_id,:result)
                WHERE (review.organization_id,review.project_id,review.reviewer_worker_run_id)=(:org,:project,:run)
                  AND finding.readiness_evaluation_id=:gate
                  AND dispatch.operation_assignment_id=:assignment AND reviewer.result_ref->>'id'=CAST(:result AS text)
                  AND requested.event_type='worker_run.review_requested' AND requested.actor_type='SYSTEM'
                  AND requested.to_status='REVIEW_PENDING'
                  AND submitted.worker_run_id=reviewer.id AND submitted.event_type='worker_run.result_submitted'
                  AND submitted.actor_type='WORKER' AND submitted.actor_id=reviewer.id
                  AND submitted.data->>'resultRef'=CAST(:result AS text)
            """), params | {"gate": source.started_with_readiness_evaluation_id})).one_or_none()
            if own is None:
                raise _hidden()
            independent = await _independent_evidence(
                session, VerificationTarget(own.source_worker_run_id, own.source_result_id, own.context_package_version_id), own.id,
            )
            if independent is None or independent.qa_result_id != command.worker_result_id:
                raise _hidden()
            projection["qaRunReviewId"] = str(own.id)
            qa_gate_id = independent.assignment.readiness_evaluation_id
            committed = await session.scalar(text("""
                SELECT id FROM governance.manager_qa_result_decisions
                WHERE (organization_id,project_id,operation_id,assignment_id,workflow_run_id,worker_run_id,worker_result_id)=
                      (:org,:project,:operation,:assignment,:workflow_run,:run,:result)
            """), params)
            if committed is not None:
                projection["qaRunDecisionId"] = str(committed)
        encoded = canonical_json(projection)
        input_hash = sha256(encoded.encode()).hexdigest()
        decision = command.decision
        disclosure = None if decision is None else decision.consultation_disclosure
        matched = alternate_hash = None
        if command.include_consultation or command.action.value == _RECORD:
            matched = await session.scalar(text("""
                SELECT coordination_request_id FROM agents.worker_coordination_executions
                WHERE (organization_id,project_id,child_worker_run_id,child_evaluation_id)=(:org,:project,:run,:gate)
                  AND run_purpose='CONSULTATION'
            """), params | {"gate": source.started_with_readiness_evaluation_id})
            if matched is not None and result_projection["resultStatus"] == "COMPLETED":
                expanded = canonical_json(projection | {"consultationRequestId": str(matched)})
                expanded_hash = sha256(expanded.encode()).hexdigest()
                alternate_hash = expanded_hash
                if command.include_consultation or (decision is not None and decision.input_hash == expanded_hash):
                    projection["consultationRequestId"] = str(matched)
                    encoded, input_hash, alternate_hash = expanded, expanded_hash, input_hash
        wire_bytes = len(canonical_json(projection | {"inputHash": input_hash}).encode())
        # Canonical hash bytes intentionally escape Unicode. Security scanning
        # must see decoded text so normalization can expose masked credentials.
        if wire_bytes > self._max_bytes or scan_secrets(json.dumps(projection, ensure_ascii=False, allow_nan=False)).found:
            raise ProblemError(ErrorCode.OPERATION_NOT_READY, "Worker review projection is unavailable within its configured limits.")
        evidence = frozenset(UUID(ref["versionId"]) for ref in refs)
        targets: set[tuple[str, str, str | None]] = set()
        for payload in (result_projection, None if qa is None else qa["result"]):
            if payload is None:
                continue
            for reference in [*payload["artifactRefs"], *(ref for finding in payload["findings"] for ref in finding["evidenceRefs"])]:
                normalized = _whole_ref(reference)
                if not any(
                    all(normalized[key] == permitted[key] for key in ("objectType", "objectId", "versionId"))
                    and ("checksum" not in normalized or normalized["checksum"] == permitted.get("checksum"))
                    for permitted in refs
                ):
                    raise _hidden()
            targets.update((change["targetObjectType"], change["targetObjectId"], change.get("expectedVersionId")) for change in payload["proposedChanges"])
        if disclosure is not None:
            if matched != disclosure.coordination_request_id:
                raise _hidden()
            try:
                digest = consultation_projection_sha256(result_projection, command.worker_result_id, matched, disclosure)
            except ValueError:
                raise _hidden() from None
            if digest != disclosure.projection_sha256:
                raise _hidden()
        return WorkerReviewPolicyInput(
            credential.assignment_id, org, project, source.correlation_id, command, encoded, input_hash, source.classification,
            qa_classification, evidence, frozenset(targets), qa_gate_id, requires_qa_completion, alternate_hash,
        )

    async def _record_qa(self, session: AsyncSession, current: WorkerReviewPolicyInput, grant: WorkerReviewPolicyGrant) -> dict[str, Any]:
        command, snapshot = current.command, json.loads(current.projection_json)
        decision = command.decision
        assert decision is not None
        fingerprint = _decision_fingerprint(decision)
        params = {"org": current.organization_id, "project": current.project_id, "id": decision.decision_id,
                  "operation": command.operation_id, "assignment": current.assignment_id, "workflow": command.workflow_run_id,
                  "run": command.worker_run_id, "result": command.worker_result_id}
        prior = (await session.execute(text("""
            SELECT id,command_hash,operation_id,assignment_id,workflow_run_id,worker_run_id,worker_result_id
            FROM governance.manager_qa_result_decisions
            WHERE (organization_id,project_id)=(:org,:project) AND (id=:id OR worker_run_id=:run)
        """), params)).all()
        receipt = {"operationId": str(command.operation_id), "decisionId": str(decision.decision_id), "outcome": decision.outcome}
        expected = (decision.decision_id, fingerprint, command.operation_id, current.assignment_id, command.workflow_run_id,
                    command.worker_run_id, command.worker_result_id)
        if prior:
            if len(prior) != 1 or tuple(prior[0]) != expected:
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "QA review differs from its prior decision.")
            return receipt
        if (current.qa_gate_id is None or decision.qa_review_id is None
                or decision.input_hash != current.input_hash or decision.expected_worker_run_version != snapshot["workerRunVersion"]
                or str(decision.qa_review_id) != snapshot.get("qaRunReviewId")
                or decision.context_package_version_id != UUID(snapshot["contextPackageVersionId"])
                or (decision.worker_run_id, decision.worker_result_id) != (command.worker_run_id, command.worker_result_id)
                or (decision.outcome == "ACCEPT_FOR_ORCHESTRATION"
                    and set(decision.reason_codes) != {"ACCEPTANCE_CRITERIA_SATISFIED"})
                or not set(decision.evidence_refs) <= current.evidence_version_ids):
            raise _hidden()
        runs = WorkerRunRepository(session)
        run = await runs.get(command.worker_run_id)
        if run is None or run.status != "REVIEW_PENDING":
            raise _hidden()
        await session.execute(text("""
            INSERT INTO governance.manager_qa_result_decisions(id,organization_id,project_id,operation_id,assignment_id,workflow_run_id,
                worker_run_id,worker_result_id,review_id,readiness_evaluation_id,context_package_version_id,
                expected_worker_run_version,command_hash,decision)
            VALUES (:id,:org,:project,:operation,:assignment,:workflow,:run,:result,:review,:gate,:context,:version,:fingerprint,CAST(:body AS jsonb))
        """), params | {"review": decision.qa_review_id, "gate": current.qa_gate_id, "context": decision.context_package_version_id,
                       "version": run.row_version, "fingerprint": fingerprint, "body": canonical_json(_decision_body(decision))})
        if decision.outcome == "ACCEPT_FOR_ORCHESTRATION":
            status, event = "COMPLETED", "worker_run.completed"
        elif decision.outcome == "REQUIRE_REWORK":
            status, event = "REJECTED", "worker_run.rejected"
        else:
            status, event = "UNVERIFIED", "worker_run.unverified"
        await runs.transition(run, status, EventSpec(
            event, 1, "MANAGER", current.correlation_id, (DOMAIN_DESTINATION,), actor_id=current.assignment_id,
            causation_id=decision.decision_id, from_status="REVIEW_PENDING", to_status=status,
        ))
        await SqlAuditWriter(session).write(AuditRecord(
            action="MANAGER_QA_RESULT_REVIEW_RECORDED", outcome=AuditOutcome.SUCCEEDED, actor_type="MANAGER",
            actor_id=str(current.assignment_id), resource_type="WORKER_RUN", resource_id=str(run.id),
            organization_id=str(current.organization_id), project_id=str(current.project_id), request_id=str(current.correlation_id),
            policy_version=grant.policy_version, details={"decisionId": str(decision.decision_id), "outcome": decision.outcome},
        ))
        return receipt

    async def _record(self, session: AsyncSession, current: WorkerReviewPolicyInput, grant: WorkerReviewPolicyGrant) -> dict[str, Any]:
        command, snapshot = current.command, json.loads(current.projection_json)
        decision = command.decision
        assert decision is not None
        body = _decision_body(decision)
        fingerprint = _decision_fingerprint(decision)
        params: dict[str, Any] = {
            "org": current.organization_id, "project": current.project_id, "id": decision.decision_id,
            "operation": command.operation_id, "assignment": current.assignment_id, "workflow_run": command.workflow_run_id,
            "run": command.worker_run_id, "result": command.worker_result_id,
        }
        prior = (await session.execute(text("""
            SELECT command_hash,operation_id,assignment_id,workflow_run_id,worker_run_id,worker_result_id
            FROM governance.manager_worker_result_decisions WHERE (organization_id,project_id,id)=(:org,:project,:id)
        """), params)).one_or_none()
        receipt = {"operationId": str(command.operation_id), "decisionId": str(decision.decision_id), "outcome": decision.outcome}
        if prior is not None:
            if bytes(prior.command_hash) != fingerprint or (
                prior.operation_id, prior.assignment_id, prior.workflow_run_id, prior.worker_run_id, prior.worker_result_id,
            ) != (command.operation_id, current.assignment_id, command.workflow_run_id, command.worker_run_id, command.worker_result_id):
                raise ProblemError(ErrorCode.VERSION_CONFLICT, "Manager review differs from its prior opinion.")
            return receipt
        if (decision.input_hash != current.input_hash or decision.expected_worker_run_version != snapshot["workerRunVersion"]
                or (str(decision.worker_run_id), str(decision.worker_result_id), str(decision.context_package_version_id),
                    None if decision.qa_review_id is None else str(decision.qa_review_id))
                != (snapshot["workerRunId"], snapshot["workerResultId"], snapshot["contextPackageVersionId"], snapshot["qaReviewId"])
                or not set(decision.evidence_refs) <= current.evidence_version_ids):
            raise _hidden()
        if await session.scalar(text("""
            SELECT EXISTS(SELECT 1 FROM governance.manager_worker_result_decisions
                WHERE (organization_id,project_id,worker_run_id)=(:org,:project,:run)
                  AND input_hash IN (:hash, :alternate))
        """), params | {"hash": bytes.fromhex(current.input_hash),
                       "alternate": None if current.alternate_input_hash is None else bytes.fromhex(current.alternate_input_hash)}):
            raise ProblemError(ErrorCode.VERSION_CONFLICT, "This Worker review projection already has an opinion.")
        view = snapshot["reviewInput"]
        plan = view["verificationPlan"]
        target = VerificationTarget(command.worker_run_id, command.worker_result_id, decision.context_package_version_id)
        accepted = decision.outcome == "ACCEPT_FOR_ORCHESTRATION"
        qa = view["qa"]
        if current.requires_qa_completion and snapshot["qaReviewId"] is not None and qa is None:
            raise ProblemError(ErrorCode.OPERATION_NOT_READY, "Assigned QA result acceptance is pending.")
        disagreement = "MATERIAL_DISAGREEMENT" in decision.reason_codes or (not accepted and qa is not None and qa["outcome"] == "PASS")
        verification = await record_worker_verification(session, VerificationAssessment(
            id=uuid4(), source_result_id=command.worker_result_id, mode=VerificationMode(plan["verificationMode"]), risk=RiskTier(plan["riskTier"]),
            manager=None if plan["verificationPlanHash"] is None else ManagerVerification(
                target, accepted, decision.evidence_refs, has_limitations=bool(view["sourceResult"]["limitations"]),
            ),
            review_id=decision.qa_review_id, independent_qa_required=plan["independentQaRequired"],
            material_disagreement=disagreement, reserved_authority=decision.outcome == "ESCALATE",
        ), correlation_id=current.correlation_id)
        verified = verification.decision
        await session.execute(text("""
            INSERT INTO governance.manager_worker_result_decisions(id,organization_id,project_id,operation_id,assignment_id,workflow_run_id,
                worker_run_id,worker_result_id,context_package_version_id,qa_review_id,expected_worker_run_version,input_hash,
                decision,command_hash,verification_id,verification_status,qa_outcome,human_approval_required,escalation_required,policy_version)
            VALUES(:id,:org,:project,:operation,:assignment,:workflow_run,:run,:result,:context,:review,:version,:hash,
                CAST(:body AS jsonb),:fingerprint,:verification,:status,:qa_outcome,:human,:escalation,:policy)
        """), params | {
            "context": decision.context_package_version_id, "review": decision.qa_review_id, "version": decision.expected_worker_run_version,
            "hash": bytes.fromhex(current.input_hash), "body": canonical_json(body), "fingerprint": fingerprint,
            "verification": verification.id, "status": verified.status.value, "qa_outcome": verified.qa_outcome,
            "human": verified.human_approval_required, "escalation": verified.escalation_required, "policy": grant.policy_version,
        })
        await SqlAuditWriter(session).write(AuditRecord(
            action="MANAGER_WORKER_RESULT_REVIEW_RECORDED", outcome=AuditOutcome.SUCCEEDED, actor_type="MANAGER",
            actor_id=str(current.assignment_id), resource_type="WORKER_RUN", resource_id=str(command.worker_run_id),
            organization_id=str(current.organization_id), project_id=str(current.project_id), request_id=str(current.correlation_id),
            policy_version=grant.policy_version, details={"decisionId": str(decision.decision_id), "workerResultId": str(command.worker_result_id),
                "outcome": decision.outcome, "verificationStatus": verified.status.value},
        ))
        return receipt


def _whole_ref(raw: dict[str, Any]) -> dict[str, Any]:
    if (not isinstance(raw, dict) or not {"objectType", "objectId", "versionId"} <= raw.keys()
            or not raw.keys() <= {"objectType", "objectId", "versionId", "checksum"}):
        raise _hidden()
    return dict(raw)


def _result_projection(payload: dict[str, Any]) -> dict[str, Any]:
    required = ("contractVersion", "workerRunId", "taskId", "workerRole", "resultStatus", "summary", "findings", "proposedChanges",
                "artifactRefs", "questions", "blockers", "limitations", "completedAt")
    if not isinstance(payload, dict) or not set(required) <= payload.keys():
        raise _hidden()
    projected = {key: payload[key] for key in required}
    projected["outcome"], projected["risks"] = payload.get("outcome"), payload.get("risks", [])
    findings = []
    for finding in payload["findings"]:
        if not isinstance(finding, dict) or not {"findingId", "classification", "statement", "evidenceRefs"} <= finding.keys():
            raise _hidden()
        findings.append({key: value for key, value in finding.items() if key in {
            "findingId", "classification", "statement", "evidenceRefs", "rationale", "uncertainty", "limitations",
        }})
    projected["findings"] = findings
    projected["proposedChanges"] = [{key: value for key, value in change.items() if key in {
        "proposalId", "targetObjectType", "targetObjectId", "changeType", "rationale", "expectedVersionId", "impactHints",
    }} for change in payload["proposedChanges"]]
    return projected


async def _read_qa(
    session: AsyncSession, params: dict[str, Any], context_id: UUID, *, require_completion: bool = False,
) -> tuple[UUID | None, dict[str, Any] | None, list[dict[str, str]], str | None, bool]:
    reviews = (await session.execute(text("""
        SELECT review.id,qa.status,EXISTS (
            SELECT 1 FROM platform.worker_dispatch_assignments dispatched
            WHERE (dispatched.operation_assignment_id,dispatched.worker_run_id,dispatched.evaluation_id)=
                  (:assignment,qa.id,qa.started_with_readiness_evaluation_id)
        ) AS assigned FROM governance.worker_result_reviews review
        JOIN agents.worker_runs qa ON (qa.organization_id,qa.project_id,qa.id)=
            (review.organization_id,review.project_id,review.reviewer_worker_run_id)
        WHERE (review.organization_id,review.project_id,review.source_worker_run_id,review.source_result_id)=(:org,:project,:run,:result)
        ORDER BY review.id FOR NO KEY UPDATE OF qa
    """), params)).all()
    if not reviews:
        return None, None, [], None, require_completion
    if len(reviews) != 1:
        raise ProblemError(ErrorCode.OPERATION_NOT_READY, "An unambiguous Worker review is required.")
    review_id, status, assigned = reviews[0]
    require_completion = require_completion or assigned
    if require_completion and status != "COMPLETED":
        return review_id, None, [], None, require_completion
    independent = await _independent_evidence(session, VerificationTarget(params["run"], params["result"], context_id), review_id)
    if independent is None:
        return review_id, None, [], None, require_completion
    qa = (await session.execute(text("""
        SELECT r.payload,r.payload_hash,g.scope_snapshot->>'classification' AS classification
        FROM agents.worker_results r
        JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(r.worker_run_id,:gate)
        JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(r.worker_run_id,(e.grant_snapshot_ref->>'id')::uuid)
        WHERE (r.organization_id,r.project_id,r.worker_run_id,r.id)=(:org,:project,:reviewer,:qa_result)
    """), params | {"gate": independent.assignment.readiness_evaluation_id, "reviewer": independent.assignment.reviewer_run_id,
                    "qa_result": independent.qa_result_id})).one_or_none()
    if qa is None or not qa.classification or sha256(canonical_json(qa.payload).encode()).digest() != bytes(qa.payload_hash):
        raise _hidden()
    context = await ContextRepository(session).load(params["org"], params["project"], independent.assignment.reviewer_context_version_id)
    if not await context_resources_current(session, context, lock=True):
        raise _hidden()
    output = {
        "reviewerWorkerRunId": str(independent.assignment.reviewer_run_id), "reviewerResultId": str(independent.qa_result_id),
        "contextPackageVersionId": str(context.version_id), "readinessEvaluationId": str(independent.assignment.readiness_evaluation_id),
        "outcome": independent.outcome.value, "evidenceRefs": [str(ref) for ref in independent.evidence_refs],
        "findingsRecordedAt": independent.findings_recorded_at.isoformat(),
        "authorDisclosedAt": None if independent.author_disclosed_at is None else independent.author_disclosed_at.isoformat(),
        "visibleResultReason": independent.visible_result_reason, "result": _result_projection(qa.payload),
    }
    return review_id, output, context_evidence_refs(context), qa.classification, require_completion
