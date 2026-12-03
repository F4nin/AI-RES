"""Transaction-scoped storage for Backend-resolved coordination authority.

The caller authenticates the Worker or Manager and resolves project ACLs before
opening the tenant UnitOfWork. Decisions enter through their distinct Backend
boundaries. Proposal storage does not give permission to dispatch a WorkerRun.
"""

from asyncio import timeout
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from typing import Any, Protocol
from uuid import UUID

from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import context_resources_current
from ai_res.application.worker_coordination_authority import CoordinationRunScope as CoordinationRunScope
from ai_res.application.worker_coordination_authority import HandoffGateReservation, lock_coordination_source, lock_handoff_gate_reservation
from ai_res.application.worker_dispatch import WorkerGrantScope
from ai_res.application.worker_input_policy import worker_context_resources
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextPackageSnapshot, ContextRepository
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.iam.platform_credentials import PlatformAction
from ai_res.modules.worker_coordination.admission import (
    CoordinationBudget,
    CoordinationLimits,
    CoordinationSource,
    DerivativeRun,
    ManagerApproval,
    PolicyApproval,
    RunAuthority,
    check_coordination_request,
    check_derivative,
)
from ai_res.modules.worker_coordination.contracts import CoordinationType, EvidenceRef, OutputSchemaRef, WorkerCoordinationRequest
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.orchestration.contracts import MANAGER_TASK_QUEUE, PLAN_EXECUTION_WORKFLOW, PLAN_WORKFLOW_CONTRACT_VERSION, workflow_id_for
from ai_res.platform.ids import new_id
from ai_res.platform.ports import AuditOutcome, AuditRecord, Effect, PolicyDecision
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts.coordination import HandoffSourceDisposition

_TRACE_CONTEXT = TraceContextTextMapPropagator()


def _current_traceparent() -> str | None:
    headers: dict[str, str] = {}
    _TRACE_CONTEXT.inject(headers)
    return headers.get("traceparent")


@dataclass(frozen=True, slots=True)
class CoordinationRequestRef:
    scope: CoordinationRunScope
    request_id: UUID
    request_hash: bytes


class ManagerCoordinationOutcome(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    CONVERT_TO_TASK = "CONVERT_TO_TASK"


@dataclass(frozen=True, slots=True)
class ManagerCoordinationDecision:
    request: CoordinationRequestRef
    id: UUID
    outcome: ManagerCoordinationOutcome
    approved_child_run_id: UUID | None = None
    handoff_disposition_ref: UUID | None = None


@dataclass(frozen=True, slots=True)
class CoordinationPolicyObservation:
    """A separate Policy adapter's verdict bound to the exact stored Manager record."""

    manager: ManagerCoordinationDecision
    decision: PolicyDecision


@dataclass(frozen=True, slots=True)
class CoordinationExecutionAssignment:
    id: UUID
    workflow_run_id: UUID
    namespace: str


@dataclass(frozen=True, slots=True)
class CoordinationExecutionCandidate:
    manager: ManagerCoordinationDecision
    child_evaluation_id: UUID
    child_grant_id: UUID
    assignment: CoordinationExecutionAssignment | None = None


@dataclass(frozen=True, slots=True, repr=False)
class PreparedCoordinationExecution:
    candidate: CoordinationExecutionCandidate
    derivative: DerivativeRun
    lease_id: UUID
    grant_scope_hash: bytes
    allowed_resources: tuple[str, ...]
    allowed_actions: tuple[str, ...]
    policy_version: str
    correlation_id: UUID
    authority_expires_at: datetime


@dataclass(frozen=True, slots=True, repr=False)
class CoordinationPolicyEnvelope:
    """Authoritative Policy response for one previously resolved execution."""

    execution: PreparedCoordinationExecution
    authority_id: UUID
    decision: PolicyDecision
    expires_at: datetime


class CoordinationExecutionPolicy(Protocol):
    async def decide_coordination(self, execution: PreparedCoordinationExecution) -> CoordinationPolicyEnvelope: ...


@dataclass(frozen=True, slots=True)
class CoordinationExecutionRef:
    child_worker_run_id: UUID
    parent_worker_run_id: UUID
    coordination_request_id: UUID
    run_purpose: CoordinationType

    def envelope_fields(self) -> dict[str, str]:
        return {"runPurpose": self.run_purpose.value, "parentWorkerRunId": str(self.parent_worker_run_id),
                "coordinationRequestId": str(self.coordination_request_id)}


def _unavailable() -> ProblemError:
    return ProblemError(ErrorCode.ACCESS_DENIED, "Worker coordination is unavailable.")


def _conflict() -> ProblemError:
    return ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "Worker coordination already has a different record.")


async def _live_time(session: AsyncSession, expires: datetime) -> datetime:
    now = await session.scalar(text("SELECT clock_timestamp()"))
    if not isinstance(now, datetime) or now >= expires:
        raise _unavailable()
    return now


async def _source_history(
    session: AsyncSession, params: dict[str, Any], limits: CoordinationLimits,
) -> tuple[tuple[UUID, ...], int]:
    ancestry = (await session.execute(text("""
        WITH RECURSIVE lineage(id,parent,depth) AS (
            SELECT w.id,coalesce(binding.parent_worker_run_id,w.derived_from_worker_run_id),0 FROM agents.worker_runs w
            LEFT JOIN agents.worker_coordination_executions binding ON binding.child_worker_run_id=w.id
            WHERE (w.id,w.organization_id,w.project_id)=(:run,:org,:project)
            UNION ALL
            SELECT w.id,coalesce(binding.parent_worker_run_id,w.derived_from_worker_run_id),l.depth+1 FROM lineage l
            JOIN agents.worker_runs w ON (w.id,w.organization_id,w.project_id)=(l.parent,:org,:project)
            LEFT JOIN agents.worker_coordination_executions binding ON binding.child_worker_run_id=w.id
            WHERE l.depth<:depth
        ) CYCLE id SET repeated USING ancestry_path
        SELECT id FROM lineage WHERE depth>0 ORDER BY depth
    """), params | {"depth": limits.max_depth})).scalars().all()
    outstanding = await session.scalar(text("""
        SELECT agents.count_outstanding_worker_coordination(:org,:project,:run,:id)
    """), params)
    return tuple(ancestry), int(outstanding)


async def store_coordination_request(
    session: AsyncSession, scope: CoordinationRunScope, request: WorkerCoordinationRequest, limits: CoordinationLimits, *,
    received_at: datetime, allowed_input_refs: frozenset[EvidenceRef], correlation: UUID,
) -> CoordinationRequestRef:
    """Store a canonical Worker proposal under an already authenticated Run and ACL."""
    if (request.source_worker_run_id, request.project_id) != (scope.worker_run_id, scope.project_id):
        raise _unavailable()
    authority, expires = await lock_coordination_source(session, scope)
    payload = canonical_json(request.model_dump(mode="json", by_alias=True, exclude_none=True))
    digest = sha256(payload.encode()).digest()
    params: dict[str, Any] = scope.params() | {"id": request.coordination_request_id, "key": request.idempotency_key}
    reference = CoordinationRequestRef(scope, request.coordination_request_id, digest)
    existing = (await session.execute(text("""
        SELECT id,request_hash,source_grant_id FROM agents.worker_coordination_requests
        WHERE (organization_id,project_id,source_worker_run_id)=(:org,:project,:run)
          AND (idempotency_key=:key OR id=:id)
    """), params)).all()
    if existing:
        await _live_time(session, expires)
        if len(existing) != 1 or tuple(existing[0]) != (reference.request_id, digest, scope.grant_id):
            raise ProblemError(ErrorCode.IDEMPOTENCY_KEY_REUSED, "Worker coordination proposal identity was already used.")
        return reference

    ancestry, outstanding = await _source_history(session, params, limits)
    source = CoordinationSource(authority, "RUNNING", ancestry, outstanding, received_at, allowed_input_refs)
    # The source Run lock serializes this comparison with competing submissions.
    # Ignore transport IDs, timestamps, rationale and ordering of the evidence refs.
    repeated = await session.scalar(text("""
        WITH candidate AS (SELECT CAST(:payload AS jsonb) AS body)
        SELECT EXISTS (
            SELECT 1 FROM agents.worker_coordination_requests prior CROSS JOIN candidate
            WHERE (prior.organization_id,prior.project_id,prior.source_worker_run_id,prior.source_grant_id,prior.request_type)
                =(:org,:project,:run,:grant,:type)
              AND regexp_replace(prior.request_payload->>'purpose','^[[:space:]]+|[[:space:]]+$','','g')=
                  regexp_replace(candidate.body->>'purpose','^[[:space:]]+|[[:space:]]+$','','g')
              AND prior.request_payload->'targetCapability'=candidate.body->'targetCapability'
              AND prior.request_payload->'expectedOutputSchema'=candidate.body->'expectedOutputSchema'
              AND prior.request_payload->'acceptanceCriteria'=candidate.body->'acceptanceCriteria'
              AND prior.request_payload->'proposedDependency' IS NOT DISTINCT FROM candidate.body->'proposedDependency'
              AND ARRAY(SELECT DISTINCT value FROM jsonb_array_elements(prior.request_payload->'inputRefs') ORDER BY value)=
                  ARRAY(SELECT DISTINCT value FROM jsonb_array_elements(candidate.body->'inputRefs') ORDER BY value)
        )
    """), params | {"payload": payload, "type": request.request_type.value})
    if repeated or check_coordination_request(request, source, limits, now=await _live_time(session, expires)) is not None:
        raise _unavailable()
    await session.execute(text("""
        INSERT INTO agents.worker_coordination_requests(
            organization_id,project_id,source_worker_run_id,id,task_id,epic_id,source_grant_id,
            request_type,request_payload,request_hash,idempotency_key,requested_at,received_at,correlation_id,requested_traceparent
        ) VALUES (:org,:project,:run,:id,:task,:epic,:grant,:type,CAST(:payload AS jsonb),:digest,:key,:requested,:received,:correlation,:traceparent)
    """), params | {"task": authority.task_id, "epic": authority.epic_id, "type": request.request_type.value,
                      "payload": payload, "digest": digest, "requested": request.requested_at, "received": received_at,
                      "correlation": correlation, "traceparent": _current_traceparent()})
    return reference


async def _decision_scope(
    session: AsyncSession, reference: CoordinationRequestRef,
) -> tuple[dict[str, Any], CoordinationType, datetime]:
    _, expires = await lock_coordination_source(session, reference.scope)
    params: dict[str, Any] = reference.scope.params() | {"id": reference.request_id, "digest": reference.request_hash}
    request_type = await session.scalar(text("""
        SELECT request_type FROM agents.worker_coordination_requests
        WHERE (organization_id,project_id,source_worker_run_id,id)=(:org,:project,:run,:id)
          AND request_hash=:digest AND source_grant_id=:grant
    """), params)
    if request_type is None:
        raise _unavailable()
    return params, CoordinationType(request_type), expires


@dataclass(frozen=True, slots=True, repr=False)
class ManagerCoordinationProposal:
    request_sha256: str
    proposal: dict[str, Any]


async def read_pending_manager_coordination_proposal(
    session: AsyncSession, reference: CoordinationRequestRef, *, allowed_input_refs: frozenset[EvidenceRef],
) -> ManagerCoordinationProposal:
    """Build private Manager input after the caller resolved assignment, text classification and ACL."""
    params, _, expires = await _decision_scope(session, reference)
    stored = (await session.execute(text("""
        SELECT r.request_payload FROM agents.worker_coordination_requests r
        WHERE (r.organization_id,r.project_id,r.source_worker_run_id,r.id,r.source_grant_id)=(:org,:project,:run,:id,:grant)
          AND r.request_hash=:digest AND NOT EXISTS (
              SELECT 1 FROM agents.worker_coordination_manager_decisions d
              WHERE (d.organization_id,d.project_id,d.source_worker_run_id,d.request_id)=
                    (r.organization_id,r.project_id,r.source_worker_run_id,r.id)
          )
    """), params)).scalar_one_or_none()
    await _live_time(session, expires)
    if stored is None:
        raise _unavailable()
    try:
        request = WorkerCoordinationRequest.model_validate(stored)
    except ValidationError:
        raise _unavailable() from None
    def evidence(ref: EvidenceRef) -> str:
        return ref.model_dump_json(exclude={"locator", "quote"}, exclude_none=True, by_alias=True)

    if not {evidence(ref) for ref in request.input_refs} <= {evidence(ref) for ref in allowed_input_refs}:
        raise _unavailable()
    proposal = request.model_dump(
        mode="json", by_alias=True, exclude_none=True,
        exclude={"idempotency_key": True, "input_refs": {"__all__": {"locator", "quote"}}},
    )
    return ManagerCoordinationProposal(reference.request_hash.hex(), proposal)


async def record_manager_coordination_decision(
    session: AsyncSession, reference: CoordinationRequestRef, *, authenticated_manager_id: UUID,
    outcome: ManagerCoordinationOutcome, rationale: str, approved_child_run_id: UUID | None = None,
    handoff_disposition_ref: UUID | None = None, source_run_disposition: HandoffSourceDisposition | None = None,
) -> ManagerCoordinationDecision:
    """Persist the authenticated Manager's decision about the exact immutable proposal."""
    params, request_type, expires = await _decision_scope(session, reference)
    explicit_handoff = source_run_disposition is HandoffSourceDisposition.CANCEL_ON_SUCCESSOR_START
    if source_run_disposition is not None and (
        not explicit_handoff or handoff_disposition_ref is not None or request_type is not CoordinationType.HANDOFF
        or outcome is not ManagerCoordinationOutcome.APPROVE or approved_child_run_id is None
    ):
        raise _unavailable()
    if ((outcome is ManagerCoordinationOutcome.CONVERT_TO_TASK and request_type is not CoordinationType.DELEGATED_SUBTASK)
            or (outcome is ManagerCoordinationOutcome.APPROVE and request_type is CoordinationType.DELEGATED_SUBTASK)
            or (approved_child_run_id is not None and (
                approved_child_run_id == reference.scope.worker_run_id or outcome not in {
                    ManagerCoordinationOutcome.APPROVE, ManagerCoordinationOutcome.CONVERT_TO_TASK,
                }
            ))
            or ((approved_child_run_id is not None and request_type is CoordinationType.HANDOFF)
                != (explicit_handoff or handoff_disposition_ref is not None))
            or not 1 <= len(rationale) <= 4000 or not rationale.strip()):
        raise _unavailable()
    existing = (await session.execute(text("""
        SELECT id,manager_id,outcome,rationale,approved_child_run_id,handoff_disposition_ref FROM agents.worker_coordination_manager_decisions
        WHERE (organization_id,project_id,source_worker_run_id,request_id)=(:org,:project,:run,:id)
    """), params)).one_or_none()
    await _live_time(session, expires)
    if existing is not None:
        disposition_ref = existing.id if explicit_handoff else handoff_disposition_ref
        if tuple(existing)[1:] != (authenticated_manager_id, outcome.value, rationale, approved_child_run_id, disposition_ref):
            raise _conflict()
        return ManagerCoordinationDecision(reference, existing.id, outcome, approved_child_run_id, disposition_ref)
    if approved_child_run_id is not None:
        # Serialize a new reservation against the Run's first start.
        child = await session.scalar(text("""
            SELECT id FROM agents.worker_runs
            WHERE (organization_id,project_id,id)=(:org,:project,:child)
              AND status IN ('CREATED','PREPARING','WAITING_FOR_GATE','QUEUED')
              AND derived_from_worker_run_id IS NULL AND derivation_reason IS NULL
              AND started_with_readiness_evaluation_id IS NULL AND started_at IS NULL
            FOR NO KEY UPDATE
        """), params | {"child": approved_child_run_id})
        if child is None:
            raise _unavailable()
        await _live_time(session, expires)
    decision_id = new_id()
    # The immutable decision is itself the disposition record for DOC-090.
    disposition_ref = decision_id if explicit_handoff else handoff_disposition_ref
    decision = ManagerCoordinationDecision(reference, decision_id, outcome, approved_child_run_id, disposition_ref)
    await session.execute(text("""
        INSERT INTO agents.worker_coordination_manager_decisions(
            organization_id,project_id,source_worker_run_id,request_id,id,manager_id,outcome,rationale,approved_child_run_id,
            handoff_disposition_ref,decision_traceparent
        ) VALUES (:org,:project,:run,:id,:decision,:manager,:outcome,:rationale,:child,:handoff,:traceparent)
    """), params | {"decision": decision.id, "manager": authenticated_manager_id, "outcome": outcome.value, "rationale": rationale,
                      "child": approved_child_run_id, "handoff": disposition_ref, "traceparent": _current_traceparent()})
    return decision


async def record_policy_coordination_decision(
    session: AsyncSession, observation: CoordinationPolicyObservation,
) -> UUID:
    """Record a denial; a positive decision must bind a prepared execution."""
    if observation.decision.effect is not Effect.DENY:
        raise _unavailable()
    return await _record_policy_coordination_decision(session, observation)


async def _record_policy_coordination_decision(
    session: AsyncSession, observation: CoordinationPolicyObservation,
) -> UUID:
    manager, decision = observation.manager, observation.decision
    params, _, expires = await _decision_scope(session, manager.request)
    if (decision.effect not in (Effect.ALLOW, Effect.DENY)
            or manager.outcome not in (ManagerCoordinationOutcome.APPROVE, ManagerCoordinationOutcome.CONVERT_TO_TASK)):
        raise _unavailable()
    bound = await session.scalar(text("""
        SELECT id FROM agents.worker_coordination_manager_decisions
        WHERE (organization_id,project_id,source_worker_run_id,request_id)=(:org,:project,:run,:id)
          AND (outcome,id)=(:outcome,:manager)
    """), params | {"outcome": manager.outcome.value, "manager": manager.id})
    if bound is None:
        raise _unavailable()
    existing = (await session.execute(text("""
        SELECT id,manager_decision_id,effect,policy_version,reason_code FROM agents.worker_coordination_policy_decisions
        WHERE (organization_id,project_id,source_worker_run_id,request_id)=(:org,:project,:run,:id)
    """), params)).one_or_none()
    await _live_time(session, expires)
    decision_values = (manager.id, decision.effect.value, decision.policy_version, decision.reason_code)
    if existing is not None:
        if tuple(existing)[1:] != decision_values:
            raise _conflict()
        return UUID(str(existing.id))
    decision_id = new_id()
    await session.execute(text("""
        INSERT INTO agents.worker_coordination_policy_decisions(
            organization_id,project_id,source_worker_run_id,request_id,id,manager_decision_id,manager_outcome,
            effect,policy_version,reason_code,decision_traceparent
        ) VALUES (:org,:project,:run,:id,:decision,:manager,:outcome,:effect,:version,:reason,:traceparent)
    """), params | {"decision": decision_id, "manager": manager.id, "outcome": manager.outcome.value,
                      "effect": decision.effect.value, "version": decision.policy_version, "reason": decision.reason_code,
                      "traceparent": _current_traceparent()})
    return decision_id


def shared_coordination_input_refs(
    refs: tuple[EvidenceRef, ...], source: ContextPackageSnapshot, candidate: ContextPackageSnapshot,
) -> frozenset[EvidenceRef]:
    """Return only whole versions sealed into both execution contexts."""
    shared = set(source.manifest.items).intersection(candidate.manifest.items)
    return frozenset(ref for ref in refs if ref.fragment_id is None and ref.locator is None and ref.quote is None and any(
        ref.object_id == item.object_id and ref.version_id == item.ref.version_id
        and ref.object_type.replace("_", "").casefold() in {
            item.ref.kind.value.replace("_", "").casefold(), item.ref.kind.value.removesuffix("_VERSION").replace("_", "").casefold(),
        }
        and ref.checksum in {None, item.content_digest}
        for item in shared
    ))


async def _prepare_execution(
    session: AsyncSession, candidate: CoordinationExecutionCandidate, limits: CoordinationLimits,
) -> tuple[PreparedCoordinationExecution, WorkerCoordinationRequest, CoordinationSource, datetime]:
    manager = candidate.manager
    if manager.approved_child_run_id is None:
        raise _unavailable()
    reference = manager.request
    scope = reference.scope
    assigned = candidate.assignment
    if assigned is not None:
        # Match and lock the Manager assignment before the Operation, as in the
        # signed decision path. Repeated in both transactions around Policy.
        live = await session.scalar(text("""
            SELECT p.id FROM platform.operation_execution_assignments p
            JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.operation_id)=
                (p.organization_id,p.project_id,p.operation_id)
            JOIN platform.worker_dispatch_assignments dispatch ON
                (dispatch.operation_assignment_id,dispatch.worker_run_id,dispatch.evaluation_id,dispatch.grant_id)=
                (p.id,source.id,source.started_with_readiness_evaluation_id,:grant)
            JOIN agents.worker_coordination_manager_decisions decision ON
                (decision.organization_id,decision.project_id,decision.source_worker_run_id,decision.manager_id)=
                (source.organization_id,source.project_id,source.id,p.id)
            WHERE (p.organization_id,p.project_id,p.operation_id,p.id,p.workflow_id,p.workflow_run_id,p.namespace)=
                (:org,:project,:operation,:assignment,:workflow,:workflow_run,:namespace)
              AND p.start_admitted AND p.revoked_at IS NULL AND p.workflow_type=:workflow_type
              AND p.workflow_contract_version=:major AND p.task_queue=:queue
              AND :decision_action=ANY(p.allowed_actions)
              AND (source.id,source.workflow_id,source.workflow_run_id)=(:run,p.workflow_id,p.workflow_run_id::text)
              AND (decision.request_id,decision.id)=(:request,:decision)
              AND (decision.handoff_disposition_ref IS DISTINCT FROM decision.id
                   OR p.allowed_actions @> CAST(ARRAY[:read_readiness,:record_readiness] AS text[]))
            FOR SHARE OF p
        """), scope.params() | {
            "assignment": assigned.id, "workflow": workflow_id_for(scope.operation_id), "workflow_run": assigned.workflow_run_id,
            "namespace": assigned.namespace, "request": reference.request_id, "decision": manager.id, "workflow_type": PLAN_EXECUTION_WORKFLOW,
            "major": PLAN_WORKFLOW_CONTRACT_VERSION, "queue": MANAGER_TASK_QUEUE,
            "decision_action": PlatformAction.RECORD_COORDINATION_DECISION.value,
            "read_readiness": PlatformAction.READ_WORKER_READINESS_INPUT.value,
            "record_readiness": PlatformAction.RECORD_WORKER_READINESS.value,
        })
        if live != assigned.id:
            raise _unavailable()
    parent_scope, parent_expires = await lock_coordination_source(session, scope)
    params: dict[str, Any] = scope.params() | {
        "id": reference.request_id, "digest": reference.request_hash, "manager": manager.id, "outcome": manager.outcome.value,
        "child": manager.approved_child_run_id, "evaluation": candidate.child_evaluation_id, "child_grant": candidate.child_grant_id,
    }
    parent = (await session.execute(text("""
        SELECT request.request_payload,request.request_type,request.received_at,request.correlation_id,
               w.context_package_version_id,w.started_with_readiness_evaluation_id,g.scope_snapshot
        FROM agents.worker_coordination_requests request
        JOIN agents.worker_coordination_manager_decisions m
          ON (m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)=
             (request.organization_id,request.project_id,request.source_worker_run_id,request.id)
        JOIN agents.worker_runs w ON w.id=request.source_worker_run_id
        JOIN execution.worker_run_budgets b ON (b.worker_run_id,b.grant_id)=(w.id,request.source_grant_id)
        JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(w.id,request.source_grant_id)
        WHERE (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=(:org,:project,:run,:id)
          AND request.source_grant_id=:grant AND request.request_hash=:digest
          AND (request.request_type IN ('CONSULTATION','DELEGATED_SUBTASK')
               OR (:signed AND request.request_type='HANDOFF' AND m.outcome='APPROVE' AND m.handoff_disposition_ref=m.id))
          AND (m.id,m.outcome,m.approved_child_run_id)=(:manager,:outcome,:child)
          AND m.outcome IN ('APPROVE','CONVERT_TO_TASK')
          AND m.handoff_disposition_ref IS NOT DISTINCT FROM CAST(:handoff AS uuid)
          AND NOT EXISTS (
              SELECT 1 FROM agents.worker_coordination_policy_decisions p
              WHERE (p.organization_id,p.project_id,p.source_worker_run_id,p.request_id,p.manager_decision_id)=
                    (request.organization_id,request.project_id,request.source_worker_run_id,request.id,m.id)
                AND p.effect='DENY'
          )
    """), params | {"handoff": manager.handoff_disposition_ref, "signed": assigned is not None})).one_or_none()
    if parent is None:
        raise _unavailable()
    handoff = parent.request_type == CoordinationType.HANDOFF
    if handoff:
        if assigned is None:
            raise _unavailable()
        parent_expires = await lock_handoff_gate_reservation(
            session, CoordinationRunScope(scope.organization_id, scope.project_id, scope.operation_id,
                                          manager.approved_child_run_id, candidate.child_grant_id),
            assigned.id, HandoffGateReservation(manager.id, limits.max_request_age),
        )
    operations = await session.scalar(text("""
        SELECT o.id FROM operations.operations o
        JOIN agents.worker_runs w ON (w.operation_id,w.organization_id,w.project_id)=(o.id,o.organization_id,o.project_id)
        WHERE (w.id,w.organization_id,w.project_id)=(:child,:org,:project) AND o.status='RUNNING'
        FOR SHARE OF o
    """), params)
    if operations is None:
        raise _unavailable()
    version_id = await session.scalar(text("""
        SELECT worker_definition_version_id FROM agents.worker_runs
        WHERE (id,operation_id,organization_id,project_id)=(:child,:child_operation,:org,:project)
    """), params | {"child_operation": operations})
    if not isinstance(version_id, UUID):
        raise _unavailable()
    await session.execute(text("""
        SELECT pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS text),0))
    """), {"definition": version_id})
    child = (await session.execute(text("""
        SELECT w.worker_definition_version_id,w.context_package_version_id,w.created_at,w.deadline_at,
               t.id AS task_id,t.epic_id,d.output_schema_id,d.output_schema_version,
               l.id AS lease_id,least(l.expires_at,g.expires_at,w.deadline_at) AS expires_at,
               g.scope_snapshot,g.scope_hash,g.policy_version,b.max_total_tokens,b.max_cost,b.currency,
               e.ready_snapshot#>>'{snapshot,task,plan_item_id}' AS plan_item_id,
               (SELECT checks.details->'verificationMethods' FROM execution.readiness_check_results checks
                WHERE (checks.worker_run_id,checks.readiness_evaluation_id,checks.check_code,checks.result)=(w.id,e.id,'OUTPUT','PASS')
               ) AS verification_methods
        FROM agents.worker_runs w
        JOIN work.tasks t ON (t.id,t.operation_id,t.organization_id,t.project_id)=(w.task_id,w.operation_id,w.organization_id,w.project_id)
        JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id
        JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.latest_readiness_evaluation_id)
        JOIN execution.readiness_dispatch_leases l ON (l.worker_run_id,l.evaluation_id,l.snapshot_hash)=(w.id,e.id,e.snapshot_hash)
        JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id,g.organization_id,g.project_id)=(w.id,:child_grant,w.organization_id,w.project_id)
        JOIN execution.worker_run_budgets b ON (b.worker_run_id,b.grant_id,b.budget_profile_version)=
                                               (w.id,g.id,e.budget_profile_version)
        WHERE (w.id,w.organization_id,w.project_id,w.operation_id)=(:child,:org,:project,:child_operation)
          AND w.worker_definition_version_id=:definition
          AND w.status IN ('WAITING_FOR_GATE','QUEUED') AND w.started_at IS NULL AND w.started_with_readiness_evaluation_id IS NULL
          AND w.derived_from_worker_run_id IS NULL
          AND w.deadline_at IS NOT NULL AND t.epic_id=:epic AND t.status IN ('READY','SCHEDULED','IN_PROGRESS')
          AND d.status='ACTIVE' AND (d.input_contract_version,d.output_contract_version)=(w.input_contract_version,w.output_contract_version)
          AND (e.id,e.task_version,e.context_package_version_id,e.worker_definition_version_id,e.output_contract_version)=
              (:evaluation,t.row_version,w.context_package_version_id,w.worker_definition_version_id,w.output_contract_version)
          AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY' AND e.output_contract_hash IS NOT NULL
          AND (NOT :signed OR (
              e.ready_snapshot#>>'{snapshot,runtime_readiness_hash}' ~ '^[0-9a-f]{64}$'
              AND e.ready_snapshot#>>'{snapshot,coordination_run_purpose}'=:request_type
          ))
          AND (NOT :handoff OR e.ready_snapshot#>>'{snapshot,handoff_decision_id}'=CAST(:manager AS text))
          AND g.revoked_at IS NULL AND g.policy_version=e.policy_engine_version
          AND e.grant_snapshot_ref->>'id'=g.id::text AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
          AND g.scope_snapshot->>'budgetProfileVersion'=e.budget_profile_version
          AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                          WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number)
          AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluation_events invalidated
                          WHERE invalidated.evaluation_id=e.id AND invalidated.event_type='readiness_evaluation.stale')
        FOR NO KEY UPDATE OF w FOR SHARE OF t,g
    """), params | {
        "child_operation": operations, "epic": parent_scope.epic_id, "definition": version_id,
        "signed": assigned is not None, "request_type": parent.request_type, "handoff": handoff,
    })).one_or_none()
    if child is None:
        raise _unavailable()
    try:
        request = WorkerCoordinationRequest.model_validate(parent.request_payload)
        if sha256(canonical_json(request.model_dump(mode="json", by_alias=True, exclude_none=True)).encode()).digest() != reference.request_hash:
            raise _unavailable()
        source_grant = WorkerGrantScope.model_validate(parent.scope_snapshot)
        grant = WorkerGrantScope.model_validate(child.scope_snapshot)
        budget = CoordinationBudget(child.deadline_at - child.created_at, child.max_total_tokens, child.max_cost, child.currency)
        output_schema = OutputSchemaRef.model_validate({"schemaId": child.output_schema_id, "schemaVersion": child.output_schema_version})
    except ValueError:
        raise _unavailable() from None
    if assigned is not None:
        if not isinstance(child.plan_item_id, str) or not all(criterion.mandatory for criterion in request.acceptance_criteria):
            raise _unavailable()
        expected_methods = {
            f"{child.plan_item_id}:{number}": criterion.verification_method
            for number, criterion in enumerate(request.acceptance_criteria, 1)
        }
        if child.verification_methods != expected_methods:
            raise _unavailable()
    context = await ContextRepository(session).load(scope.organization_id, scope.project_id, child.context_package_version_id)
    if len(set(grant.resources)) != len(grant.resources) or set(grant.resources) != set(worker_context_resources(context)):
        raise _unavailable()
    if len(set(grant.actions)) != len(grant.actions):
        raise _unavailable()
    parent_context = await ContextRepository(session).load(scope.organization_id, scope.project_id, parent.context_package_version_id)
    if (len(set(source_grant.resources)) != len(source_grant.resources)
            or set(source_grant.resources) != set(worker_context_resources(parent_context))):
        raise _unavailable()
    for locked_context in sorted((parent_context, context), key=lambda snapshot: snapshot.version_id):
        if not await context_resources_current(session, locked_context, lock=True):
            raise _unavailable()
    input_refs = shared_coordination_input_refs(request.input_refs, parent_context, context)
    ancestry, count = await _source_history(session, params, limits)
    parent_authority = RunAuthority(
        parent_scope.run_id, parent_scope.organization_id, parent_scope.project_id, parent_scope.epic_id, parent_scope.task_id,
        parent.context_package_version_id, parent.started_with_readiness_evaluation_id, frozenset({scope.grant_id}), parent_scope.run_id,
    )
    source = CoordinationSource(parent_authority, "RUNNING", ancestry, count, parent.received_at, input_refs)
    child_authority = RunAuthority(
        manager.approved_child_run_id, scope.organization_id, scope.project_id, child.epic_id, child.task_id, child.context_package_version_id,
        candidate.child_evaluation_id, frozenset({candidate.child_grant_id}), manager.approved_child_run_id,
    )
    derivative = DerivativeRun(child_authority, scope.worker_run_id, reference.request_id, request.request_type, budget,
                               child.worker_definition_version_id, output_schema, True, child.expires_at)
    authority_expires_at = min(parent_expires, child.expires_at)
    prepared = PreparedCoordinationExecution(
        candidate, derivative, child.lease_id, bytes(child.scope_hash), tuple(sorted(grant.resources)), tuple(sorted(grant.actions)),
        child.policy_version, parent.correlation_id, authority_expires_at,
    )
    now = await _live_time(session, authority_expires_at)
    if not request.requested_at <= source.received_at <= now or now - source.received_at >= limits.max_request_age:
        raise _unavailable()
    return prepared, request, source, now


async def bind_coordination_execution(
    factory: async_sessionmaker[AsyncSession], policy: CoordinationExecutionPolicy, candidate: CoordinationExecutionCandidate,
    limits: CoordinationLimits, *, timeout_seconds: float,
) -> CoordinationExecutionRef:
    """Resolve, authorize, revalidate and atomically persist a prepared child's canonical link."""
    manager = candidate.manager
    reference = manager.request
    scope = reference.scope
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(scope.organization_id, scope.project_id)
        prepared, request, source, now = await _prepare_execution(uow.session, candidate, limits)
        result = CoordinationExecutionRef(
            prepared.derivative.authority.run_id, scope.worker_run_id, reference.request_id, prepared.derivative.purpose,
        )
        if await _replay_execution(uow.session, result, prepared, request, source, limits, now):
            return result
    if not 0 < timeout_seconds < float("inf"):
        raise ValueError("Coordination Policy requires a finite positive timeout.")
    try:
        async with timeout(timeout_seconds):
            approved = await policy.decide_coordination(prepared)
    except Exception:
        raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Coordination Policy unavailable.") from None
    if (not isinstance(approved, CoordinationPolicyEnvelope) or approved.execution != prepared
            or not isinstance(approved.decision, PolicyDecision) or approved.decision.effect not in (Effect.ALLOW, Effect.DENY)
            or approved.decision.policy_version != prepared.policy_version or approved.authority_id == manager.id
            or not isinstance(approved.authority_id, UUID) or not isinstance(approved.expires_at, datetime)
            or approved.expires_at.utcoffset() is None or approved.expires_at > prepared.authority_expires_at):
        raise _unavailable()
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(scope.organization_id, scope.project_id)
        current, request, source, now = await _prepare_execution(uow.session, candidate, limits)
        if current != prepared or approved.expires_at <= now:
            raise _unavailable()
        if approved.decision.effect is Effect.DENY:
            await _audit_execution_denied(uow.session, result, approved)
        elif not await _replay_execution(uow.session, result, current, request, source, limits, now):
            derivative = current.derivative
            if check_derivative(
                request, source, derivative, limits, ManagerApproval(manager.id, reference.request_id, derivative, manager.handoff_disposition_ref),
                PolicyApproval(approved.authority_id, manager.id, derivative, approved.decision.effect, approved.expires_at), now=now,
            ) is not None:
                raise _unavailable()
            await _insert_execution(uow.session, result, approved)
    if approved.decision.effect is Effect.DENY:
        raise _unavailable()
    return result


async def _replay_execution(
    session: AsyncSession, result: CoordinationExecutionRef, prepared: PreparedCoordinationExecution, request: WorkerCoordinationRequest,
    source: CoordinationSource, limits: CoordinationLimits, now: datetime,
) -> bool:
    manager = prepared.candidate.manager
    existing = (await session.execute(text("""
        SELECT child_worker_run_id,parent_worker_run_id,coordination_request_id,run_purpose,child_evaluation_id,child_lease_id,
               child_grant_id,child_grant_scope_hash,manager_decision_id,authorized_actions,authorized_resources,
               handoff_disposition_ref,policy_authority_id,policy_expires_at
        FROM agents.worker_coordination_executions
        WHERE (organization_id,project_id,parent_worker_run_id,coordination_request_id)=(:org,:project,:run,:request)
           OR (organization_id,project_id,child_worker_run_id)=(:org,:project,:child)
    """), manager.request.scope.params() | {"request": result.coordination_request_id, "child": result.child_worker_run_id})).all()
    if not existing:
        return False
    expected = (
        result.child_worker_run_id, result.parent_worker_run_id, result.coordination_request_id, result.run_purpose.value,
        prepared.candidate.child_evaluation_id, prepared.lease_id, prepared.candidate.child_grant_id, prepared.grant_scope_hash,
        manager.id, list(prepared.allowed_actions), list(prepared.allowed_resources), manager.handoff_disposition_ref,
    )
    if len(existing) != 1 or tuple(existing[0])[:-2] != expected:
        raise _conflict()
    row = existing[0]
    if check_derivative(
        request, source, prepared.derivative, limits,
        ManagerApproval(manager.id, result.coordination_request_id, prepared.derivative, manager.handoff_disposition_ref),
        PolicyApproval(row.policy_authority_id, manager.id, prepared.derivative, Effect.ALLOW, row.policy_expires_at), now=now,
    ) is not None:
        raise _unavailable()
    return True


async def _insert_execution(session: AsyncSession, result: CoordinationExecutionRef, approved: CoordinationPolicyEnvelope) -> None:
    prepared = approved.execution
    manager = prepared.candidate.manager
    params = manager.request.scope.params()
    details: dict[str, Any] = params | {
        "request": result.coordination_request_id, "purpose": result.run_purpose.value, "child": result.child_worker_run_id,
        "gate": prepared.candidate.child_evaluation_id, "lease": prepared.lease_id, "child_grant": prepared.candidate.child_grant_id,
        "scope_hash": prepared.grant_scope_hash, "manager": manager.id, "authority": approved.authority_id,
        "actions": list(prepared.allowed_actions), "resources": list(prepared.allowed_resources),
        "expires": approved.expires_at, "disposition": manager.handoff_disposition_ref,
    }
    async with session.begin_nested():
        decision_id = await _record_policy_coordination_decision(session, CoordinationPolicyObservation(manager, approved.decision))
        await session.execute(text("""
            INSERT INTO agents.worker_coordination_executions (
                organization_id,project_id,parent_worker_run_id,coordination_request_id,run_purpose,child_worker_run_id,child_evaluation_id,
                child_lease_id,child_grant_id,child_grant_scope_hash,manager_decision_id,policy_decision_id,policy_authority_id,
                authorized_actions,authorized_resources,policy_expires_at,handoff_disposition_ref
            ) VALUES (:org,:project,:run,:request,:purpose,:child,:gate,:lease,:child_grant,:scope_hash,:manager,:policy,:authority,
                      :actions,:resources,:expires,:disposition)
        """), details | {"policy": decision_id})
        await SqlAuditWriter(session).write(AuditRecord(
            actor_type="SERVICE", action="WORKER_COORDINATION_EXECUTION_BOUND", resource_type="WORKER_COORDINATION_REQUEST",
            resource_id=str(result.coordination_request_id), outcome=AuditOutcome.SUCCEEDED,
            organization_id=str(params["org"]), project_id=str(params["project"]), request_id=str(prepared.correlation_id),
            details={"childWorkerRunId": str(result.child_worker_run_id), "parentWorkerRunId": str(result.parent_worker_run_id),
                     "policyDecisionId": str(decision_id), "runPurpose": result.run_purpose.value},
        ))


async def _audit_execution_denied(session: AsyncSession, result: CoordinationExecutionRef, denied: CoordinationPolicyEnvelope) -> None:
    prepared = denied.execution
    candidate = prepared.candidate
    scope = candidate.manager.request.scope
    prior_allow = await session.scalar(text("""
        SELECT id FROM agents.worker_coordination_policy_decisions
        WHERE (organization_id,project_id,source_worker_run_id,request_id,manager_decision_id)=(:org,:project,:run,:request,:manager)
          AND effect='ALLOW'
    """), scope.params() | {"request": result.coordination_request_id, "manager": candidate.manager.id})
    if prior_allow is None:
        decision_id = await _record_policy_coordination_decision(session, CoordinationPolicyObservation(candidate.manager, denied.decision))
        decision_ref = {"policyDecisionId": str(decision_id)}
        if result.run_purpose is CoordinationType.HANDOFF:
            cancelled_event = await _retire_denied_handoff_candidate(session, result, prepared, decision_id)
            if cancelled_event is not None:
                decision_ref["candidateCancelledEventId"] = str(cancelled_event)
    else:
        decision_ref = {"priorAllowDecisionId": str(prior_allow)}
    await SqlAuditWriter(session).write(AuditRecord(
        actor_type="SERVICE", action="WORKER_COORDINATION_EXECUTION_DENIED", resource_type="WORKER_COORDINATION_REQUEST",
        resource_id=str(result.coordination_request_id), outcome=AuditOutcome.DENIED, reason_code=denied.decision.reason_code,
        organization_id=str(scope.organization_id), project_id=str(scope.project_id), request_id=str(prepared.correlation_id),
        policy_version=denied.decision.policy_version,
        details={"childWorkerRunId": str(result.child_worker_run_id), "parentWorkerRunId": str(result.parent_worker_run_id),
                 "evaluationId": str(candidate.child_evaluation_id), "leaseId": str(prepared.lease_id), "grantId": str(candidate.child_grant_id),
                 "grantScopeHash": prepared.grant_scope_hash.hex(), "policyAuthorityId": str(denied.authority_id),
                 "policyExpiresAt": denied.expires_at.isoformat(), **decision_ref},
    ))


async def _retire_denied_handoff_candidate(
    session: AsyncSession, result: CoordinationExecutionRef, prepared: PreparedCoordinationExecution, decision_id: UUID,
) -> UUID | None:
    """Reconcile the reserved successor while the final admission locks are held."""
    manager = prepared.candidate.manager
    scope = manager.request.scope
    child = result.child_worker_run_id
    cause = await session.scalar(text("""
        SELECT denial.decision_event_id FROM agents.worker_coordination_policy_decisions denial
        WHERE (denial.organization_id,denial.project_id,denial.source_worker_run_id,denial.request_id,denial.manager_decision_id,denial.id)=
            (:org,:project,:run,:request,:manager,:decision)
          AND denial.effect='DENY'
    """), scope.params() | {"request": result.coordination_request_id, "manager": manager.id, "decision": decision_id})
    if cause is None:
        return None
    return await cancel_unstarted_handoff_candidate(
        session, organization_id=scope.organization_id, project_id=scope.project_id, operation_id=scope.operation_id,
        child_id=child, correlation_id=prepared.correlation_id, cause=cause,
    )


async def cancel_unstarted_handoff_candidate(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, operation_id: UUID,
    child_id: UUID, correlation_id: UUID, cause: UUID,
) -> UUID | None:
    """Apply a verified reservation outcome under the caller's Operation lock."""
    params = {"org": organization_id, "project": project_id, "operation": operation_id, "child": child_id}
    locked = await session.scalar(text("""
        SELECT id FROM agents.worker_runs child
        WHERE (child.organization_id,child.project_id,child.operation_id,child.id)=(:org,:project,:operation,:child)
          AND child.status IN ('WAITING_FOR_GATE','QUEUED')
          AND child.started_at IS NULL AND child.started_with_readiness_evaluation_id IS NULL
          AND child.derived_from_worker_run_id IS NULL AND child.derivation_reason IS NULL AND child.result_ref IS NULL
        FOR NO KEY UPDATE
    """), params)
    if locked is None:
        return None
    # Check after acquiring the Run lock so any dispatch or completed first-start
    # that committed while acquiring it is visible under READ COMMITTED.
    if await session.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM platform.worker_dispatch_assignments WHERE worker_run_id=:child)
            OR EXISTS (SELECT 1 FROM agents.worker_coordination_executions WHERE child_worker_run_id=:child)
            OR EXISTS (SELECT 1 FROM agents.worker_results WHERE worker_run_id=:child)
            OR EXISTS (SELECT 1 FROM governance.worker_result_reviews WHERE reviewer_worker_run_id=:child OR source_worker_run_id=:child)
    """), params):
        return None
    runs = WorkerRunRepository(session)
    run = await runs.get(child_id)
    if run is None:
        raise _unavailable()
    await session.execute(text("""
        UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp()
        WHERE (organization_id,project_id,worker_run_id)=(:org,:project,:child) AND revoked_at IS NULL
    """), params)
    cancelled = await runs.transition(run, "CANCELLED", EventSpec(
        "worker_run.cancelled", 1, "SYSTEM", correlation_id, (DOMAIN_DESTINATION,),
        {"cancellationOutcome": "CANCELLED", "sideEffectRefs": []}, causation_id=cause,
        from_status=run.status, to_status="CANCELLED",
    ))
    return cancelled.event_id
