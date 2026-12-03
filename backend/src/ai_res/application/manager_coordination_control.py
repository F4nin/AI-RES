"""Exact Plan v2 Manager access to one immutable coordination proposal."""

from asyncio import timeout
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from math import isfinite
from typing import ClassVar, Protocol
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import context_resources_current
from ai_res.application.plan_acceptance_policy import PlanAcceptancePolicy
from ai_res.application.plan_execution import is_plan_materialization_wait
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
from ai_res.application.worker_coordination_authority import lock_coordination_source
from ai_res.application.worker_input_policy import worker_context_resources
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.context.repository import ContextPackageSnapshot, ContextRepository
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.iam.platform_credentials import PlatformAction, VerifiedPlatformCredential
from ai_res.modules.tasks.plan_versions import PlanItemSpec
from ai_res.modules.worker_coordination.admission import CoordinationLimits
from ai_res.modules.worker_coordination.contracts import CoordinationType, EvidenceRef, WorkerCoordinationRequest
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.orchestration.contracts import OperationRef
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets
from ai_res.worker_contracts.coordination import HandoffSourceDisposition


@dataclass(frozen=True, slots=True, repr=False)
class CoordinationDecisionInput:
    request_hash: bytes
    outcome: ManagerCoordinationOutcome
    rationale: str
    source_run_disposition: HandoffSourceDisposition | None = None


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
class AssignedCoordinationEventCommand:
    operation_id: UUID
    workflow_id: str
    workflow_run_id: UUID
    event_id: UUID
    action: ClassVar[PlatformAction] = PlatformAction.READ_COORDINATION_EVENT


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
        candidate: CoordinationCandidateResolver | None = None, candidate_limits: CoordinationLimits | None = None,
        candidate_acceptance: PlanAcceptancePolicy | None = None,
        allow_handoff_reservation: bool = False,
    ) -> None:
        if not isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Manager coordination requires a positive Policy timeout.")
        if (candidate_limits is None) != (candidate_acceptance is None) or (
            candidate_limits is not None and (
                not isinstance(candidate_limits, CoordinationLimits) or candidate is not None or not isinstance(candidate_acceptance, PlanAcceptancePolicy)
            )
        ):
            raise ValueError("Prepared candidate selection requires limits and an approved acceptance binding.")
        if type(allow_handoff_reservation) is not bool or (allow_handoff_reservation and candidate_limits is None):
            raise ValueError("HANDOFF reservation requires configured candidate selection.")
        self._factory, self._policy, self._timeout = factory, policy, timeout_seconds
        self._candidate_limits, self._candidate_acceptance = candidate_limits, candidate_acceptance
        self._candidate = candidate if candidate is not None else (self._select_prepared_candidate if candidate_limits is not None else None)
        self._allow_handoff_reservation = allow_handoff_reservation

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
                    if (current.request.request_type is CoordinationType.DELEGATED_SUBTASK and self._candidate_limits is not None
                            and await self._select_prepared_candidate(uow.session, current) is None):
                        # The Manager workflow already retries an unavailable preflight without a paid review.
                        raise _hidden()
                    result = await read_pending_manager_coordination_proposal(
                        uow.session, current.reference, allowed_input_refs=grant.allowed_input_refs,
                    )
                else:
                    required_disposition = (
                        HandoffSourceDisposition.CANCEL_ON_SUCCESSOR_START
                        if current.request.request_type is CoordinationType.HANDOFF
                        and command.decision.outcome is ManagerCoordinationOutcome.APPROVE
                        else None
                    )
                    if command.decision.source_run_disposition is not required_disposition:
                        raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid source disposition for the assigned coordination decision.")
                    child = None
                    if command.decision.outcome in {ManagerCoordinationOutcome.APPROVE, ManagerCoordinationOutcome.CONVERT_TO_TASK}:
                        child = await self._approved_candidate(uow.session, current, context)
                    result = await record_manager_coordination_decision(
                        uow.session, current.reference, authenticated_manager_id=credential.assignment_id,
                        outcome=command.decision.outcome, rationale=command.decision.rationale,
                        approved_child_run_id=child, source_run_disposition=required_disposition,
                    )
                if min(grant.expires_at, credential.expires_at) <= utc_now():
                    raise _hidden()
        except ProblemError as error:
            if error.code is ErrorCode.ACCESS_DENIED:
                raise _hidden() from None
            raise
        return result

    async def read_event(
        self, credential: VerifiedPlatformCredential, command: AssignedCoordinationEventCommand, tenant: OperationRef,
    ) -> dict[str, object]:
        if credential.issuer is not ServiceName.MANAGER_RUNTIME:
            raise _hidden()
        async with UnitOfWork(self._factory) as uow:
            binding, _ = await self._resolve_event(uow, credential, command, tenant)
        try:
            async with timeout(self._timeout):
                grant = await self._policy.authorize(binding)
        except Exception:
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Coordination Policy unavailable.") from None
        if not isinstance(grant, CoordinationPolicyGrant) or grant.binding != binding or grant.expires_at.tzinfo is None:
            raise _hidden()
        async with UnitOfWork(self._factory) as uow:
            current, current_resolved = await self._resolve_event(uow, credential, command, tenant)
            if current != binding or not _covers_refs(current.request, grant.allowed_input_refs):
                raise _hidden()
            expires_at = await uow.session.scalar(text("""
                SELECT LEAST(g.expires_at,w.deadline_at)
                FROM agents.worker_runs w JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=
                    (w.organization_id,w.project_id,w.operation_id,w.task_id)
                JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                    (w.organization_id,w.project_id,w.id,:grant)
                WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:run)
                  AND g.revoked_at IS NULL AND (:resolved OR (w.status='RUNNING' AND t.status IN ('READY','SCHEDULED','IN_PROGRESS')))
                FOR SHARE OF w,t,g
            """), current.reference.scope.params() | {"resolved": current_resolved})
            if not isinstance(expires_at, datetime):
                raise _hidden()
            if current.request.input_refs:
                scope = current.reference.scope
                try:
                    context = await ContextRepository(uow.session).load(scope.organization_id, scope.project_id, current.context_version_id)
                except ProblemError as error:
                    if error.code is ErrorCode.STATE_TRANSITION_NOT_ALLOWED:
                        raise _hidden() from None
                    raise
                if not await context_resources_current(uow.session, context, lock=True):
                    raise _hidden()
            allowed = await self._revalidate_policy(uow.session, grant)
            live = await uow.session.scalar(text("SELECT :expiry>clock_timestamp()"), {
                "expiry": min(expires_at, grant.expires_at, credential.expires_at),
            })
            if not allowed or live is not True:
                raise _hidden()
        return {
            "operationId": str(command.operation_id), "eventId": str(command.event_id),
            "sourceWorkerRunId": str(binding.reference.scope.worker_run_id),
            "coordinationRequestId": str(binding.reference.request_id),
            "status": "RESOLVED" if current_resolved else "PENDING",
        }

    @staticmethod
    async def _resolve_event(
        uow: UnitOfWork, credential: VerifiedPlatformCredential, command: AssignedCoordinationEventCommand, tenant: OperationRef,
    ) -> tuple[CoordinationPolicyInput, bool]:
        await ManagerCoordinationControl._lock_assigned_operation(uow, credential, command, tenant)
        # The request insertion trigger commits the exact requested v1 Outbox event.
        # Its unique event ID identifies the persisted event without an Outbox read grant.
        row = (await uow.session.execute(text("""
            SELECT request.id,source.id AS source_id,decision.id IS NOT NULL AS resolved
            FROM agents.worker_coordination_requests request
            JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id,source.task_id)=
                (request.organization_id,request.project_id,request.source_worker_run_id,request.task_id)
            LEFT JOIN agents.worker_coordination_manager_decisions decision ON
                (decision.organization_id,decision.project_id,decision.source_worker_run_id,decision.request_id)=
                    (request.organization_id,request.project_id,request.source_worker_run_id,request.id)
            WHERE (source.organization_id,source.project_id,source.operation_id,request.requested_event_id)=(:org,:project,:operation,:event)
              AND (decision.manager_id=:assignment OR (decision.id IS NULL AND request.status='REQUESTED' AND source.status='RUNNING'
                   AND (source.deadline_at IS NULL OR source.deadline_at>clock_timestamp())))
        """), {"org": UUID(tenant.organization_id), "project": UUID(tenant.project_id), "operation": command.operation_id,
               "event": command.event_id, "assignment": credential.assignment_id})).one_or_none()
        if row is None:
            raise _hidden()
        reference = AssignedCoordinationCommand(
            command.operation_id, command.workflow_id, command.workflow_run_id, command.action, row.source_id, row.id, None,
        )
        return await _read_binding(uow.session, credential, reference, resolved=row.resolved), row.resolved

    async def _select_prepared_candidate(self, session: AsyncSession, current: CoordinationPolicyInput) -> UUID | None:
        """Select a unique previously prepared target within the assigned Epic."""
        proposal, scope = current.request, current.reference.scope
        acceptance = self._candidate_acceptance
        if acceptance is None or not all(criterion.mandatory for criterion in proposal.acceptance_criteria):
            return None
        rows = (await session.execute(text("""
            SELECT w.id,version.id AS plan_version_id,encode(version.content_hash,'hex') AS plan_hash,planned.spec,
                   o.id AS operation_id,o.status AS operation_status,target.correlation_id
            FROM agents.worker_runs w
            JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(w.organization_id,w.project_id,w.operation_id)
            JOIN platform.operation_execution_assignments target ON (target.organization_id,target.project_id,target.operation_id)=
                (w.organization_id,w.project_id,w.operation_id)
            JOIN platform.operation_execution_assignments source ON source.id=:assignment AND source.namespace=target.namespace
            JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=(w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN context.context_package_versions cv ON (cv.organization_id,cv.project_id,cv.id)=
                (w.organization_id,w.project_id,w.context_package_version_id)
            JOIN context.context_packages cp ON (cp.organization_id,cp.project_id,cp.id)=(cv.organization_id,cv.project_id,cv.context_package_id)
            JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                (t.organization_id,t.project_id,t.operation_id,t.id)
            JOIN work.plan_executions plan ON (plan.organization_id,plan.project_id,plan.operation_id)=
                (item.organization_id,item.project_id,item.operation_id)
            JOIN work.plan_versions version ON (version.organization_id,version.project_id,version.id)=
                (plan.organization_id,plan.project_id,plan.plan_version_id)
            JOIN work.plans plan_def ON (plan_def.id,plan_def.organization_id,plan_def.project_id,plan_def.epic_id)=
                (version.plan_id,version.organization_id,version.project_id,t.epic_id)
            JOIN governance.plan_version_decisions approved ON
                (approved.organization_id,approved.project_id,approved.plan_version_id,approved.id,approved.content_hash)=
                (plan.organization_id,plan.project_id,plan.plan_version_id,plan.decision_id,version.content_hash)
            JOIN LATERAL jsonb_array_elements(version.snapshot->'items') planned(spec)
                ON planned.spec->>'id'=item.item_id::text
            JOIN agents.worker_definition_versions v ON v.id=w.worker_definition_version_id
            JOIN agents.worker_definitions d ON d.id=v.worker_definition_id
            JOIN execution.worker_run_budgets budget ON (budget.organization_id,budget.project_id,budget.worker_run_id)=
                (w.organization_id,w.project_id,w.id)
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                (w.organization_id,w.project_id,w.id,budget.grant_id)
            WHERE (w.organization_id,w.project_id,t.epic_id)=(:org,:project,:epic)
              AND o.operation_type='PLAN_EXECUTION'
              AND (o.status='RUNNING' OR (:purpose IN ('CONSULTATION','DELEGATED_SUBTASK') AND o.status='WAITING_FOR_DEPENDENCY'))
              AND CASE WHEN :handoff THEN
                    (o.id,t.id,target.id)=(:operation,:task,:assignment) AND w.id<>:run
                    AND 'plan.read_worker_readiness_input'=ANY(target.allowed_actions)
                    AND w.attempt_number>(SELECT origin.attempt_number FROM agents.worker_runs origin WHERE origin.id=:run)
                    AND (cp.epic_id IS NULL OR cp.epic_id=t.epic_id) AND (cp.task_id IS NULL OR cp.task_id=t.id)
                    AND NOT EXISTS (
                        SELECT 1 FROM agents.worker_coordination_manager_decisions prior
                        JOIN agents.worker_runs reserved ON (reserved.organization_id,reserved.project_id,reserved.id)=
                            (prior.organization_id,prior.project_id,prior.approved_child_run_id)
                        WHERE (reserved.organization_id,reserved.project_id,reserved.operation_id,reserved.context_package_version_id)=
                              (w.organization_id,w.project_id,w.operation_id,w.context_package_version_id)
                    )
                  ELSE o.id<>:operation END
              AND (target.workflow_type,target.workflow_contract_version,target.task_queue)=
                  (source.workflow_type,source.workflow_contract_version,source.task_queue)
              AND target.start_admitted AND target.workflow_run_id IS NOT NULL AND target.revoked_at IS NULL
              AND ARRAY['plan.materialize_tasks','plan.read_worker_dispatch','plan.record_worker_readiness']::text[] <@ target.allowed_actions
              AND w.context_package_version_id<>:context AND w.status IN ('PREPARING','WAITING_FOR_GATE')
              AND w.latest_readiness_evaluation_id IS NULL AND w.started_at IS NULL
              AND w.derived_from_worker_run_id IS NULL AND w.derivation_reason IS NULL
              AND CASE WHEN :purpose='DELEGATED_SUBTASK' THEN
                    t.derived_from_task_id=:task
                    AND planned.spec #>> '{delegated_coordination,source_worker_run_id}'=CAST(:run AS text)
                    AND planned.spec #>> '{delegated_coordination,coordination_request_id}'=CAST(:request AS text)
                  ELSE t.derived_from_task_id IS NULL AND NOT jsonb_exists(planned.spec,'delegated_coordination') END
              AND approved.decision='APPROVE' AND item.item_id=ANY(approved.approved_items)
              AND plan_def.last_version=version.version_number
              AND (t.title,t.description,t.task_type,t.acceptance_criteria) IS NOT DISTINCT FROM
                  (planned.spec->>'title',planned.spec->>'description',planned.spec->>'task_type',planned.spec->'acceptance_criteria')
              AND (:handoff OR :goal IN (t.title,t.description))
              AND t.acceptance_criteria=CAST(:criteria AS jsonb)
              AND v.status='ACTIVE' AND (v.output_schema_id,v.output_schema_version,d.worker_role)=(:schema,:version,:role)
              AND g.revoked_at IS NULL AND least(g.expires_at,w.deadline_at)>clock_timestamp()
              AND NOT EXISTS (
                  SELECT 1 FROM agents.worker_coordination_manager_decisions m
                  WHERE (m.organization_id,m.project_id,m.approved_child_run_id)=(w.organization_id,w.project_id,w.id)
              )
            ORDER BY w.id LIMIT 2
        """), scope.params() | {
            "assignment": current.assignment_id, "epic": proposal.epic_id, "context": current.context_version_id,
            "request": current.reference.request_id,
            "purpose": proposal.request_type.value, "task": proposal.task_id, "schema": proposal.expected_output_schema.schema_id,
            "version": proposal.expected_output_schema.schema_version, "role": proposal.target_capability, "goal": proposal.purpose,
            "handoff": proposal.request_type is CoordinationType.HANDOFF,
            "criteria": canonical_json([criterion.description for criterion in proposal.acceptance_criteria]),
        })).all()
        if len(rows) != 1:
            return None
        row = rows[0]
        if row.operation_status == "WAITING_FOR_DEPENDENCY" and not await is_plan_materialization_wait(
            session, row.operation_id, row.correlation_id,
        ):
            return None
        approved_item = PlanItemSpec.model_validate(row.spec)
        verification = acceptance.resolve(plan_version_id=row.plan_version_id, plan_hash=row.plan_hash, item=approved_item)
        if verification is None or verification.binding.methods != tuple(item.verification_method for item in proposal.acceptance_criteria):
            return None
        return row.id if isinstance(row.id, UUID) else None

    async def _approved_candidate(
        self, session: AsyncSession, current: CoordinationPolicyInput, source_context: ContextPackageSnapshot | None,
    ) -> UUID:
        reference, proposal = current.reference, current.request
        unavailable = ProblemError(ErrorCode.OPERATION_NOT_READY, "Coordination execution candidate unavailable.")
        handoff = proposal.request_type is CoordinationType.HANDOFF
        params = reference.scope.params() | {"request": reference.request_id}
        if handoff:
            # Keep the reservation path opt-in while native successor admission is unavailable.
            if not self._allow_handoff_reservation:
                raise unavailable
            await lock_coordination_source(session, reference.scope)
            if not await session.scalar(text("""
                SELECT EXISTS (
                    SELECT 1 FROM agents.worker_runs origin
                    JOIN platform.operation_execution_assignments p
                      ON (p.organization_id,p.project_id,p.operation_id)=(origin.organization_id,origin.project_id,origin.operation_id)
                    JOIN platform.worker_dispatch_assignments dispatch ON
                         (dispatch.operation_assignment_id,dispatch.worker_run_id,dispatch.evaluation_id,dispatch.grant_id)=
                         (p.id,origin.id,origin.started_with_readiness_evaluation_id,:grant)
                    WHERE (origin.organization_id,origin.project_id,origin.operation_id,origin.id,origin.task_id)=
                          (:org,:project,:operation,:run,:task)
                      AND p.id=:assignment AND (origin.workflow_id,origin.workflow_run_id)=(p.workflow_id,p.workflow_run_id::text)
                )
            """), params | {"task": proposal.task_id, "assignment": current.assignment_id}):
                raise unavailable
        prior = (await session.execute(text("""
            SELECT id,approved_child_run_id,handoff_disposition_ref FROM agents.worker_coordination_manager_decisions
            WHERE (organization_id,project_id,source_worker_run_id,request_id)=(:org,:project,:run,:request)
        """), params)).one_or_none()
        if prior is not None:
            if isinstance(prior.approved_child_run_id, UUID) and (not handoff or prior.handoff_disposition_ref == prior.id):
                return prior.approved_child_run_id
            raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "Worker coordination already has a different record.")
        if handoff and self._candidate_limits is not None and await session.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM agents.worker_coordination_manager_decisions decision
                JOIN agents.worker_coordination_requests request
                  ON (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
                     (decision.organization_id,decision.project_id,decision.source_worker_run_id,decision.request_id)
                JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.id)=
                    (decision.organization_id,decision.project_id,decision.approved_child_run_id)
                JOIN execution.worker_run_budgets budget ON (budget.organization_id,budget.project_id,budget.worker_run_id)=
                    (child.organization_id,child.project_id,child.id)
                JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                    (child.organization_id,child.project_id,child.id,budget.grant_id)
                LEFT JOIN agents.worker_coordination_executions binding
                  ON (binding.organization_id,binding.project_id,binding.parent_worker_run_id,binding.coordination_request_id,
                      binding.manager_decision_id,binding.child_worker_run_id)=
                     (decision.organization_id,decision.project_id,decision.source_worker_run_id,decision.request_id,
                      decision.id,child.id)
                WHERE (decision.organization_id,decision.project_id,decision.source_worker_run_id)=(:org,:project,:run)
                  AND request.request_type='HANDOFF'
                  AND g.revoked_at IS NULL AND least(g.expires_at,child.deadline_at)>clock_timestamp()
                  AND child.status NOT IN ('COMPLETED','REWORK_REQUIRED','REJECTED','UNVERIFIED','FAILED','TIMED_OUT','CANCELLED')
                  AND NOT EXISTS (
                      SELECT 1 FROM agents.worker_coordination_policy_decisions denied
                      WHERE (denied.organization_id,denied.project_id,denied.source_worker_run_id,denied.request_id,denied.manager_decision_id)=
                            (decision.organization_id,decision.project_id,decision.source_worker_run_id,decision.request_id,decision.id)
                        AND denied.effect='DENY'
                  )
                  AND (child.started_with_readiness_evaluation_id IS NOT NULL OR (
                       request.received_at>clock_timestamp()-CAST(:age AS interval)
                       AND (binding.child_worker_run_id IS NULL OR binding.policy_expires_at>clock_timestamp())
                  ))
            )
        """), params | {"age": self._candidate_limits.max_request_age}):
            raise unavailable

        if self._candidate is None:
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
                          "schema_id": proposal.expected_output_schema.schema_id, "schema_version": proposal.expected_output_schema.schema_version,
                          "handoff": handoff}
        target_correlation = None
        try:
            if self._candidate_limits is not None:
                target_correlation = await session.scalar(text("""
                    SELECT p.correlation_id FROM platform.operation_execution_assignments p
                    JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.operation_id)=
                        (p.organization_id,p.project_id,p.operation_id)
                    JOIN platform.operation_execution_assignments source ON source.id=:assignment
                    WHERE (child.organization_id,child.project_id,child.id)=(:org,:project,:child)
                      AND (p.namespace,p.workflow_type,p.workflow_contract_version,p.task_queue)=
                          (source.namespace,source.workflow_type,source.workflow_contract_version,source.task_queue)
                      AND p.start_admitted AND p.workflow_run_id IS NOT NULL AND p.revoked_at IS NULL
                      AND (NOT :handoff OR p.id=:assignment)
                      AND ARRAY['plan.materialize_tasks','plan.read_worker_dispatch','plan.record_worker_readiness']::text[] <@ p.allowed_actions
                    FOR SHARE OF p NOWAIT
                """), facts | {"assignment": current.assignment_id})
                if target_correlation is None:
                    raise unavailable
            if self._candidate_limits is not None or proposal.request_type is CoordinationType.DELEGATED_SUBTASK:
                plan = await session.scalar(text("""
                    SELECT p.id FROM work.plan_executions execution
                    JOIN work.plan_versions version ON (version.organization_id,version.project_id,version.id)=
                        (execution.organization_id,execution.project_id,execution.plan_version_id)
                    JOIN work.plans p ON (p.id,p.organization_id,p.project_id,p.last_version)=
                        (version.plan_id,version.organization_id,version.project_id,version.version_number)
                    JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.operation_id)=
                        (execution.organization_id,execution.project_id,execution.operation_id)
                    WHERE (child.organization_id,child.project_id,child.id)=(:org,:project,:child)
                    FOR SHARE OF p NOWAIT
                """), facts)
                if plan is None:
                    raise unavailable
            # The source Operation is already locked. A busy target must not
            # wait behind a reciprocal cross-Operation approval.
            target = (await session.execute(text("""
                SELECT w.worker_definition_version_id,o.id AS operation_id,o.status
                FROM agents.worker_runs w
                JOIN operations.operations o ON (o.organization_id,o.project_id,o.id)=(w.organization_id,w.project_id,w.operation_id)
                WHERE (w.organization_id,w.project_id,w.id)=(:org,:project,:child)
                  AND (o.status='RUNNING' OR (:request_type IN ('CONSULTATION','DELEGATED_SUBTASK') AND o.status='WAITING_FOR_DEPENDENCY'))
                FOR SHARE OF o NOWAIT
            """), facts)).one_or_none()
        except OperationalError as error:
            if getattr(error.orig, "sqlstate", None) == "55P03":
                raise unavailable from None
            raise
        if target is None or (target.status == "WAITING_FOR_DEPENDENCY" and (
            target_correlation is None or not await is_plan_materialization_wait(session, target.operation_id, target_correlation)
        )):
            raise unavailable
        await session.execute(text("""
            SELECT pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS text),0))
        """), {"definition": target.worker_definition_version_id})
        candidate = (await session.execute(text("""
            SELECT w.context_package_version_id,w.status,w.deadline_at,w.created_at,w.latest_readiness_evaluation_id
            FROM agents.worker_runs w
            JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=(w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN agents.worker_definition_versions v ON v.id=w.worker_definition_version_id
            JOIN agents.worker_definitions d ON d.id=v.worker_definition_id
            WHERE (w.organization_id,w.project_id,w.id)=(:org,:project,:child) AND t.epic_id=:epic AND d.worker_role=:role
              AND w.operation_id=:child_operation
              AND t.status IN ('READY','SCHEDULED','IN_PROGRESS')
              AND v.id=:definition AND (v.output_schema_id,v.output_schema_version)=(:schema_id,:schema_version)
              AND (v.input_contract_version,v.output_contract_version)=(w.input_contract_version,w.output_contract_version)
              AND v.status='ACTIVE' AND (w.status='WAITING_FOR_GATE' OR (:prepared AND w.status='PREPARING'))
              AND w.started_with_readiness_evaluation_id IS NULL
              AND w.started_at IS NULL AND w.derived_from_worker_run_id IS NULL AND w.derivation_reason IS NULL
              AND w.context_package_version_id<>:source_context
              AND CASE WHEN :request_type='DELEGATED_SUBTASK' THEN
                    t.derived_from_task_id=:source_task AND EXISTS (
                        SELECT 1 FROM work.plan_item_tasks item
                        JOIN work.plan_executions plan ON (plan.organization_id,plan.project_id,plan.operation_id)=
                            (item.organization_id,item.project_id,item.operation_id)
                        JOIN work.plan_versions version ON (version.organization_id,version.project_id,version.id)=
                            (plan.organization_id,plan.project_id,plan.plan_version_id)
                        JOIN work.plans current_plan ON (current_plan.organization_id,current_plan.project_id,current_plan.id,
                                                       current_plan.epic_id,current_plan.last_version)=
                            (version.organization_id,version.project_id,version.plan_id,t.epic_id,version.version_number)
                        JOIN governance.plan_version_decisions approved ON
                            (approved.organization_id,approved.project_id,approved.plan_version_id,approved.id,approved.content_hash)=
                            (plan.organization_id,plan.project_id,plan.plan_version_id,plan.decision_id,version.content_hash)
                        JOIN LATERAL jsonb_array_elements(version.snapshot->'items') planned(spec)
                            ON planned.spec->>'id'=item.item_id::text
                        WHERE (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                              (t.organization_id,t.project_id,t.operation_id,t.id)
                          AND approved.decision='APPROVE' AND item.item_id=ANY(approved.approved_items)
                          AND planned.spec #>> '{delegated_coordination,source_worker_run_id}'=CAST(:run AS text)
                          AND planned.spec #>> '{delegated_coordination,coordination_request_id}'=CAST(:request AS text)
                    )
                  ELSE t.derived_from_task_id IS NULL END
              AND (NOT :handoff OR (w.operation_id,t.id)=(:operation,:source_task))
            FOR NO KEY UPDATE OF w FOR SHARE OF t
        """), facts | {
            "definition": target.worker_definition_version_id, "child_operation": target.operation_id,
            "prepared": self._candidate_limits is not None,
        })).one_or_none()
        if candidate is None or await session.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM agents.worker_coordination_manager_decisions
                WHERE (organization_id,project_id,approved_child_run_id)=(:org,:project,:child)
            )
        """), facts):
            raise unavailable
        try:
            candidate_context = await ContextRepository(session).load(
                reference.scope.organization_id, reference.scope.project_id, candidate.context_package_version_id,
            )
        except ProblemError as error:
            if error.code in {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.STATE_TRANSITION_NOT_ALLOWED}:
                raise unavailable from None
            raise
        if source_context is not None and not set(proposal.input_refs) <= shared_coordination_input_refs(
            proposal.input_refs, source_context, candidate_context,
        ):
            raise unavailable
        if handoff:
            context_scope = await session.scalar(text("""
                SELECT cp.id FROM context.context_packages cp
                WHERE (cp.organization_id,cp.project_id,cp.id)=(:org,:project,:package)
                  AND (cp.epic_id IS NULL OR cp.epic_id=:epic) AND (cp.task_id IS NULL OR cp.task_id=:source_task)
                FOR SHARE OF cp
            """), facts | {"package": candidate_context.package_id})
            if context_scope is None or not await context_resources_current(session, candidate_context, lock=True):
                raise unavailable
        limits = self._candidate_limits
        if limits is not None:
            if candidate.latest_readiness_evaluation_id is not None or (target.operation_id == reference.scope.operation_id) != handoff:
                raise unavailable
            maximum = limits.max_budget
            expires = await session.scalar(text("""
                SELECT g.expires_at
                FROM execution.worker_run_budgets b
                JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                    (b.organization_id,b.project_id,b.worker_run_id,b.grant_id)
                WHERE (b.organization_id,b.project_id,b.worker_run_id)=(:org,:project,:child)
                  AND b.max_total_tokens<=:tokens AND b.max_cost<=:cost AND b.currency=:currency
                  AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
                  AND (NOT :handoff OR (
                    jsonb_exists(g.scope_snapshot->'actions','worker_run.read_input')
                    AND (g.scope_snapshot->'resources') @> CAST(:required_resources AS jsonb)
                    AND b.budget_profile_version=g.scope_snapshot->>'budgetProfileVersion'
                  ))
                FOR SHARE OF g
            """), facts | {"tokens": maximum.tokens, "cost": maximum.cost, "currency": maximum.currency,
                           "required_resources": canonical_json(worker_context_resources(candidate_context)) if handoff else "[]"})
            if not isinstance(expires, datetime):
                raise unavailable
            request_correlation = await session.scalar(text("""
                SELECT correlation_id FROM agents.worker_coordination_requests
                WHERE (organization_id,project_id,source_worker_run_id,id)=(:org,:project,:run,:request)
                  AND received_at<=clock_timestamp() AND received_at>clock_timestamp()-CAST(:age AS interval)
            """), params | {"age": limits.max_request_age})
            if not isinstance(request_correlation, UUID) or child != await self._select_prepared_candidate(session, current):
                raise unavailable
            deadline = min(expires, candidate.created_at + maximum.timeout)
            if candidate.deadline_at is not None:
                deadline = min(deadline, candidate.deadline_at)
            if deadline <= utc_now():
                raise unavailable
            if candidate.status == "PREPARING":
                runs = WorkerRunRepository(session)
                run = await runs.get(child)
                if run is None:
                    raise unavailable
                await runs.transition(run, "WAITING_FOR_GATE", EventSpec(
                    "worker_run.gate_evaluation_requested", 1, "SYSTEM", request_correlation, (DOMAIN_DESTINATION,),
                    from_status="PREPARING", to_status="WAITING_FOR_GATE",
                ), deadline_at=deadline)
            elif candidate.deadline_at is None or candidate.deadline_at > deadline:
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
        await ManagerCoordinationControl._lock_assigned_operation(uow, credential, command, tenant)
        return await _read_binding(uow.session, credential, command)

    @staticmethod
    async def _lock_assigned_operation(
        uow: UnitOfWork, credential: VerifiedPlatformCredential, command: AssignedCoordinationCommand | AssignedCoordinationEventCommand,
        tenant: OperationRef,
    ) -> None:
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


def _covers_refs(request: WorkerCoordinationRequest, allowed: frozenset[EvidenceRef]) -> bool:
    def identity(ref: EvidenceRef) -> str:
        return ref.model_dump_json(by_alias=True, exclude_none=True, exclude={"quote", "locator"})

    return {identity(ref) for ref in request.input_refs} <= {identity(ref) for ref in allowed}


async def _read_binding(
    session: AsyncSession, credential: VerifiedPlatformCredential, command: AssignedCoordinationCommand, *, resolved: bool = False,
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
          AND o.operation_type='PLAN_EXECUTION' AND o.status='RUNNING' AND (w.status='RUNNING' OR :resolved)
          AND (w.id,r.id)=(:source,:request) AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
    """), {
        "assignment": credential.assignment_id, "operation": command.operation_id, "workflow": command.workflow_id,
        "workflow_run": command.workflow_run_id, "action": command.action.value,
        "source": command.source_worker_run_id, "request": command.request_id, "resolved": resolved,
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
