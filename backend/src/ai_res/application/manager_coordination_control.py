"""Exact Plan v2 Manager access to one immutable coordination proposal."""

from asyncio import timeout
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from math import isfinite
from typing import Protocol
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import context_resources_current
from ai_res.application.worker_coordination import (
    CoordinationRequestRef,
    CoordinationRunScope,
    ManagerCoordinationDecision,
    ManagerCoordinationOutcome,
    ManagerCoordinationProposal,
    read_pending_manager_coordination_proposal,
    record_manager_coordination_decision,
    shared_coordination_input_refs,
)
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.context.repository import ContextPackageSnapshot, ContextRepository
from ai_res.modules.iam.platform_credentials import PlatformAction, VerifiedPlatformCredential
from ai_res.modules.worker_coordination.contracts import CoordinationType, EvidenceRef, WorkerCoordinationRequest
from ai_res.orchestration.contracts import OperationRef
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets


@dataclass(frozen=True, slots=True, repr=False)
class CoordinationDecisionInput:
    request_hash: bytes
    outcome: ManagerCoordinationOutcome
    rationale: str


@dataclass(frozen=True, slots=True, repr=False)
class AssignedCoordinationCommand:
    operation_id: UUID
    workflow_id: str
    workflow_run_id: UUID
    action: PlatformAction
    source_worker_run_id: UUID
    request_id: UUID
    decision: CoordinationDecisionInput | None


@dataclass(frozen=True, slots=True, repr=False)
class CoordinationPolicyInput:
    assignment_id: UUID
    workflow_run_id: UUID
    action: PlatformAction
    reference: CoordinationRequestRef
    classification: str
    context_version_id: UUID
    request: WorkerCoordinationRequest
    decision: CoordinationDecisionInput | None


@dataclass(frozen=True, slots=True)
class CoordinationPolicyGrant:
    binding: CoordinationPolicyInput
    allowed_input_refs: frozenset[EvidenceRef]
    expires_at: datetime
    allow_unmodified_proposal: bool = False


class ManagerCoordinationPolicy(Protocol):
    async def authorize(self, request: CoordinationPolicyInput) -> CoordinationPolicyGrant | None:
        """Authorize the command, classify the request text and resolve current ACL for each input reference."""
        ...

    async def revalidate(self, session: AsyncSession, grant: CoordinationPolicyGrant) -> bool:
        """Recheck and lock current classification and ACL facts using the caller's tenant transaction."""
        ...


CoordinationCandidateResolver = Callable[[AsyncSession, CoordinationPolicyInput], Awaitable[UUID | None]]


def _hidden() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Coordination request not found.")


class ManagerCoordinationControl:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], policy: ManagerCoordinationPolicy, *, timeout_seconds: float,
        candidate: CoordinationCandidateResolver | None = None,
    ) -> None:
        if not isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Manager coordination requires a positive Policy timeout.")
        self._factory, self._policy, self._timeout = factory, policy, timeout_seconds
        self._candidate = candidate

    async def execute(
        self, credential: VerifiedPlatformCredential, command: AssignedCoordinationCommand, tenant: OperationRef,
    ) -> ManagerCoordinationProposal | ManagerCoordinationDecision:
        if credential.issuer is not ServiceName.MANAGER_RUNTIME or command.action not in {
            PlatformAction.READ_COORDINATION_REQUEST, PlatformAction.RECORD_COORDINATION_DECISION,
        } or (command.action is PlatformAction.RECORD_COORDINATION_DECISION) != (command.decision is not None):
            raise _hidden()
        if command.decision is not None and scan_secrets(command.decision.rationale).found:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid coordination decision.")
        async with UnitOfWork(self._factory) as uow:
            binding = await self._resolve(uow, credential, command, tenant)
        try:
            async with timeout(self._timeout):
                grant = await self._policy.authorize(binding)
        except Exception:
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Coordination Policy unavailable.") from None
        if (not isinstance(grant, CoordinationPolicyGrant) or grant.binding != binding
                or grant.expires_at.tzinfo is None or grant.allow_unmodified_proposal is not True):
            raise _hidden()

        result: ManagerCoordinationProposal | ManagerCoordinationDecision
        try:
            async with UnitOfWork(self._factory) as uow:
                current = await self._resolve(uow, credential, command, tenant)
                if current != binding or not _covers_refs(current.request, grant.allowed_input_refs):
                    raise _hidden()
                context = None
                if current.request.input_refs:
                    scope = current.reference.scope
                    context = await ContextRepository(uow.session).load(scope.organization_id, scope.project_id, current.context_version_id)
                    if not await context_resources_current(uow.session, context, lock=True):
                        raise _hidden()
                if not await self._revalidate_policy(uow.session, grant):
                    raise _hidden()
                if command.decision is None:
                    result = await read_pending_manager_coordination_proposal(
                        uow.session, current.reference, allowed_input_refs=grant.allowed_input_refs,
                    )
                else:
                    child = None
                    if command.decision.outcome in {ManagerCoordinationOutcome.APPROVE, ManagerCoordinationOutcome.CONVERT_TO_TASK}:
                        child = await self._approved_candidate(uow.session, current, context)
                    result = await record_manager_coordination_decision(
                        uow.session, current.reference, authenticated_manager_id=credential.assignment_id,
                        outcome=command.decision.outcome, rationale=command.decision.rationale,
                        approved_child_run_id=child,
                    )
                if min(grant.expires_at, credential.expires_at) <= utc_now():
                    raise _hidden()
        except ProblemError as error:
            if error.code is ErrorCode.ACCESS_DENIED:
                raise _hidden() from None
            raise
        return result

    async def _approved_candidate(
        self, session: AsyncSession, current: CoordinationPolicyInput, source_context: ContextPackageSnapshot | None,
    ) -> UUID:
        reference, proposal = current.reference, current.request
        params = reference.scope.params() | {"request": reference.request_id}
        prior = (await session.execute(text("""
            SELECT approved_child_run_id FROM agents.worker_coordination_manager_decisions
            WHERE (organization_id,project_id,source_worker_run_id,request_id)=(:org,:project,:run,:request)
        """), params)).one_or_none()
        if prior is not None:
            if isinstance(prior.approved_child_run_id, UUID):
                return prior.approved_child_run_id
            raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "Worker coordination already has a different record.")

        unavailable = ProblemError(ErrorCode.OPERATION_NOT_READY, "Coordination execution candidate unavailable.")
        if self._candidate is None or proposal.request_type is CoordinationType.HANDOFF:
            raise unavailable
        try:
            async with timeout(self._timeout):
                child = await self._candidate(session, current)
        except Exception:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Coordination candidate selector unavailable.") from None
        if not isinstance(child, UUID) or child == reference.scope.worker_run_id:
            raise unavailable
        facts = params | {"child": child, "epic": proposal.epic_id, "role": proposal.target_capability,
                          "request_type": proposal.request_type.value, "source_task": proposal.task_id, "source_context": current.context_version_id,
                          "schema_id": proposal.expected_output_schema.schema_id, "schema_version": proposal.expected_output_schema.schema_version}
        try:
            # The source Operation is already locked. A busy target must not
            # wait behind a reciprocal cross-Operation approval.
            target = (await session.execute(text("""
                SELECT w.worker_definition_version_id,o.id AS operation_id
                FROM agents.worker_runs w
                JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(w.organization_id,w.project_id,w.operation_id)
                WHERE (w.organization_id,w.project_id,w.id)=(:org,:project,:child) AND o.status='RUNNING'
                FOR SHARE OF o NOWAIT
            """), facts)).one_or_none()
        except OperationalError as error:
            if getattr(error.orig, "sqlstate", None) == "55P03":
                raise unavailable from None
            raise
        if target is None:
            raise unavailable
        await session.execute(text("""
            SELECT pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS text),0))
        """), {"definition": target.worker_definition_version_id})
        candidate_context_id = await session.scalar(text("""
            SELECT w.context_package_version_id FROM agents.worker_runs w
            JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=(w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN agents.worker_definition_versions v ON v.id=w.worker_definition_version_id
            JOIN agents.worker_definitions d ON d.id=v.worker_definition_id
            WHERE (w.organization_id,w.project_id,w.id)=(:org,:project,:child) AND t.epic_id=:epic AND d.worker_role=:role
              AND w.operation_id=:child_operation
              AND t.status IN ('READY','SCHEDULED','IN_PROGRESS')
              AND v.id=:definition AND (v.output_schema_id,v.output_schema_version)=(:schema_id,:schema_version)
              AND (v.input_contract_version,v.output_contract_version)=(w.input_contract_version,w.output_contract_version)
              AND v.status='ACTIVE' AND w.status='WAITING_FOR_GATE' AND w.started_with_readiness_evaluation_id IS NULL
              AND w.started_at IS NULL AND w.derived_from_worker_run_id IS NULL AND w.derivation_reason IS NULL
              AND w.context_package_version_id<>:source_context
              AND (:request_type<>'DELEGATED_SUBTASK' OR t.derived_from_task_id=:source_task)
            FOR NO KEY UPDATE OF w FOR SHARE OF t
        """), facts | {"definition": target.worker_definition_version_id, "child_operation": target.operation_id})
        if candidate_context_id is None or await session.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM agents.worker_coordination_manager_decisions
                WHERE (organization_id,project_id,approved_child_run_id)=(:org,:project,:child)
            )
        """), facts):
            raise unavailable
        try:
            candidate_context = await ContextRepository(session).load(
                reference.scope.organization_id, reference.scope.project_id, candidate_context_id,
            )
        except ProblemError as error:
            if error.code in {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.STATE_TRANSITION_NOT_ALLOWED}:
                raise unavailable from None
            raise
        if source_context is not None and not set(proposal.input_refs) <= shared_coordination_input_refs(
            proposal.input_refs, source_context, candidate_context,
        ):
            raise unavailable
        return child

    async def _revalidate_policy(self, session: AsyncSession, grant: CoordinationPolicyGrant) -> bool:
        try:
            # Only the local Backend policy adapter receives the current transaction.
            async with timeout(self._timeout):
                return await self._policy.revalidate(session, grant) is True
        except Exception:
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Coordination Policy unavailable.") from None

    @staticmethod
    async def _resolve(
        uow: UnitOfWork, credential: VerifiedPlatformCredential, command: AssignedCoordinationCommand,
        tenant: OperationRef,
    ) -> CoordinationPolicyInput:
        if tenant.operation_id != str(command.operation_id):
            raise _hidden()
        await uow.with_tenant(UUID(tenant.organization_id), UUID(tenant.project_id))
        params = {
            "org": UUID(tenant.organization_id), "project": UUID(tenant.project_id), "operation": command.operation_id,
            "assignment": credential.assignment_id, "workflow": command.workflow_id, "workflow_run": command.workflow_run_id,
            "action": command.action.value,
        }
        # Cancellation, dispatch and first entry lock the assigned workflow
        # before its Operation. Use separate statements to enforce that order.
        parent = await uow.session.scalar(text("""
            SELECT id FROM platform.operation_execution_assignments
            WHERE (id,organization_id,project_id,operation_id,workflow_id,workflow_run_id)=
                  (:assignment,:org,:project,:operation,:workflow,:workflow_run)
              AND workflow_type='PlanExecutionWorkflow' AND workflow_contract_version=2 AND task_queue='ai-res-manager'
              AND start_admitted AND revoked_at IS NULL AND :action=ANY(allowed_actions)
            FOR SHARE
        """), params)
        if parent is None:
            raise _hidden()
        operation = await uow.session.scalar(text("""
            SELECT id FROM operations.operations
            WHERE (id,organization_id,project_id)=(:operation,:org,:project)
              AND operation_type='PLAN_EXECUTION' AND status='RUNNING'
            FOR NO KEY UPDATE
        """), params)
        if operation is None:
            raise _hidden()
        return await _read_binding(uow.session, credential, command)


def _covers_refs(request: WorkerCoordinationRequest, allowed: frozenset[EvidenceRef]) -> bool:
    def identity(ref: EvidenceRef) -> str:
        return ref.model_dump_json(by_alias=True, exclude_none=True, exclude={"quote", "locator"})

    return {identity(ref) for ref in request.input_refs} <= {identity(ref) for ref in allowed}


async def _read_binding(
    session: AsyncSession, credential: VerifiedPlatformCredential, command: AssignedCoordinationCommand,
) -> CoordinationPolicyInput:
    row = (await session.execute(text("""
        SELECT r.organization_id,r.project_id,r.source_grant_id,r.request_hash,r.request_payload,w.context_package_version_id,
               r.task_id,r.epic_id,r.request_type,
               g.scope_snapshot->>'classification' AS classification
        FROM platform.operation_execution_assignments p
        JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(p.organization_id,p.project_id,p.operation_id)
        JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.operation_id)=(o.organization_id,o.project_id,o.id)
        JOIN agents.worker_coordination_requests r ON (r.organization_id,r.project_id,r.source_worker_run_id)=(w.organization_id,w.project_id,w.id)
        JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(r.source_worker_run_id,r.source_grant_id)
        WHERE (p.id,p.operation_id,p.workflow_id,p.workflow_run_id)=(:assignment,:operation,:workflow,:workflow_run)
          AND p.workflow_type='PlanExecutionWorkflow' AND p.workflow_contract_version=2 AND p.task_queue='ai-res-manager'
          AND p.start_admitted AND p.revoked_at IS NULL AND :action=ANY(p.allowed_actions)
          AND o.operation_type='PLAN_EXECUTION' AND o.status='RUNNING' AND w.status='RUNNING'
          AND (w.id,r.id)=(:source,:request) AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
    """), {
        "assignment": credential.assignment_id, "operation": command.operation_id, "workflow": command.workflow_id,
        "workflow_run": command.workflow_run_id, "action": command.action.value,
        "source": command.source_worker_run_id, "request": command.request_id,
    })).one_or_none()
    if row is None or not row.classification or credential.expires_at <= utc_now():
        raise _hidden()
    digest = bytes(row.request_hash)
    if command.decision is not None and command.decision.request_hash != digest:
        raise _hidden()
    scope = CoordinationRunScope(row.organization_id, row.project_id, command.operation_id, command.source_worker_run_id, row.source_grant_id)
    try:
        stored = WorkerCoordinationRequest.model_validate(row.request_payload)
        computed = sha256(canonical_json(row.request_payload).encode("utf-8")).digest()
    except ValidationError:
        raise _hidden() from None
    if (computed != digest or (
        stored.coordination_request_id, stored.source_worker_run_id, stored.project_id, stored.task_id, stored.epic_id, stored.request_type.value,
    ) != (command.request_id, command.source_worker_run_id, row.project_id, row.task_id, row.epic_id, row.request_type)):
        raise _hidden()
    if scan_secrets(stored.model_dump_json(exclude={"idempotency_key", "input_refs"})).found:
        raise _hidden()
    return CoordinationPolicyInput(
        credential.assignment_id, command.workflow_run_id, command.action, CoordinationRequestRef(scope, command.request_id, digest),
        row.classification, row.context_package_version_id, stored, command.decision,
    )
