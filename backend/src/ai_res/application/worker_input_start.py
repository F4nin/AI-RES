"""Compose the authorized first Worker entry with the trusted domain start."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.readiness_dispatch import revalidate_worker_start_lease, start_worker_run
from ai_res.application.worker_input_authority import (
    AdmittedModelEnvelope,
    AuthorizedWorkerFirstInput,
    WorkerInputGrant,
    WorkerInputModelBinding,
)
from ai_res.application.worker_qa_input import build_blind_first_qa_envelope
from ai_res.application.worker_result_input_scope import (
    CoordinationWorkerInputForAdmission,
    PrimaryWorkerInputForAdmission,
    WorkerInputForAdmission,
    build_coordination_worker_envelope,
    build_primary_worker_envelope,
)
from ai_res.db.session import UnitOfWork
from ai_res.llm.observed_identity import ManagedVersions
from ai_res.modules.model_registry.admission import lock_profile_lifecycle
from ai_res.modules.readiness.gate import CheckResult
from ai_res.modules.readiness.snapshot import GateSnapshot, ManagerAssessment
from ai_res.orchestration.contracts import PLAN_EXECUTION_WORKFLOW, PLAN_WORKFLOW_CONTRACT_VERSION
from ai_res.platform.clock import utc_now
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import ContractViolation, ValidationPoint, WorkerContracts
from ai_res.worker_contracts.output import WorkerOutputContracts


@dataclass(frozen=True, slots=True, repr=False)
class WorkerStartFacts:
    snapshot: GateSnapshot
    checks: tuple[CheckResult, ...]
    manager: ManagerAssessment
    authority_expires_at: datetime
    runtime_managed_versions: ManagedVersions | None = None


WorkerStartFactsSource = Callable[[AuthorizedWorkerFirstInput], Awaitable[WorkerStartFacts | None]]
WorkerStartTransactionFactsSource = Callable[[AsyncSession, AuthorizedWorkerFirstInput], Awaitable[WorkerStartFacts | None]]


class WorkerStartPurpose(StrEnum):
    PRIMARY = "PRIMARY"
    CONSULTATION = "CONSULTATION"
    DELEGATED_SUBTASK = "DELEGATED_SUBTASK"
    HANDOFF = "HANDOFF"
    INDEPENDENT_QA = "INDEPENDENT_QA"


@dataclass(frozen=True, slots=True, repr=False)
class PreparedWorkerStart:
    authorized: AuthorizedWorkerFirstInput
    purpose: WorkerStartPurpose
    input: AdmittedModelEnvelope


def _denied() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker input assignment not found.")


async def _lock_parent(session: AsyncSession, first: AuthorizedWorkerFirstInput) -> WorkerStartPurpose:
    if await session.scalar(text("SELECT current_setting('transaction_isolation')")) != "read committed":
        raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker start requires read committed isolation.")
    dispatch = first.dispatch
    # Cancellation takes the parent before the Operation.
    purpose = await session.scalar(text("""
        SELECT CASE
            WHEN b.run_purpose IS NOT NULL THEN b.run_purpose
            WHEN execution.matches_primary_worker_lineage(w.organization_id,w.project_id,w.id,w.derived_from_worker_run_id)
                THEN 'PRIMARY'
            WHEN w.derivation_reason='INDEPENDENT_REVIEW' THEN 'INDEPENDENT_QA'
        END
        FROM platform.worker_dispatch_assignments a
        JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
        JOIN agents.worker_runs w ON (w.id,w.operation_id,w.organization_id,w.project_id)=
            (a.worker_run_id,p.operation_id,p.organization_id,p.project_id)
        LEFT JOIN agents.worker_coordination_executions b ON
            (b.organization_id,b.project_id,b.child_worker_run_id,b.child_evaluation_id,b.child_lease_id,b.child_grant_id)=
            (w.organization_id,w.project_id,w.id,a.evaluation_id,:lease,a.grant_id)
        WHERE (p.organization_id,p.project_id,p.operation_id,p.correlation_id)=(:org,:project,:operation,:correlation)
          AND (a.id,a.worker_run_id,a.evaluation_id,a.grant_id)=(:assignment,:run,:evaluation,:grant)
          AND p.workflow_type=:workflow_type AND p.workflow_contract_version=:major
          AND p.start_admitted AND p.workflow_run_id IS NOT NULL AND p.revoked_at IS NULL
          AND (b.run_purpose IS NOT NULL OR NOT EXISTS (
                SELECT 1 FROM agents.worker_coordination_manager_decisions decision
                WHERE (decision.organization_id,decision.project_id,decision.approved_child_run_id)=(w.organization_id,w.project_id,w.id)
            ))
        FOR SHARE OF p
    """), {
        "org": first.organization_id, "project": first.project_id, "operation": dispatch.operation_id,
        "correlation": first.correlation_id, "assignment": dispatch.assignment_id, "run": dispatch.worker_run_id,
        "evaluation": dispatch.readiness_evaluation_id, "grant": dispatch.run_grant_id, "lease": first.lease.id,
        "workflow_type": PLAN_EXECUTION_WORKFLOW, "major": PLAN_WORKFLOW_CONTRACT_VERSION,
    })
    if purpose is None:
        raise _denied()
    return WorkerStartPurpose(purpose)


class WorkerInputStart:
    """Prepare model input without starting the Run, then confirm it in a short tenant transaction."""

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], contracts: WorkerContracts, output_contracts: WorkerOutputContracts,
        source: WorkerStartFactsSource, *, lease_lifetime: timedelta,
        purposes: frozenset[WorkerStartPurpose] = frozenset({WorkerStartPurpose.PRIMARY}),
        facts_in_session: WorkerStartTransactionFactsSource | None = None,
    ) -> None:
        if lease_lifetime <= timedelta(0):
            raise ValueError("The Worker dispatch lifetime must be positive.")
        if not purposes or not purposes <= frozenset(WorkerStartPurpose):
            raise ValueError("At least one supported Worker first-entry purpose is required.")
        self._purposes = purposes
        self._factory = factory
        self._contracts = contracts
        self._output_contracts = output_contracts
        self._source = source
        self._facts_in_session = facts_in_session
        self._lease_lifetime = lease_lifetime

    @property
    def purposes(self) -> frozenset[WorkerStartPurpose]:
        return self._purposes

    async def _load_facts(self, first: AuthorizedWorkerFirstInput) -> WorkerStartFacts:
        if first.credential_expires_at <= utc_now():
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        try:
            facts = await self._source(first)
        except ProblemError:
            raise
        except Exception:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker readiness evidence unavailable.") from None
        if facts is None or not first.matches_gate(facts.snapshot):
            raise _denied()
        return facts

    async def prepare(self, first: AuthorizedWorkerFirstInput) -> PreparedWorkerStart:
        facts = await self._load_facts(first)
        dispatch = first.dispatch
        try:
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(first.organization_id, first.project_id)
                if self._facts_in_session is not None:
                    current = await self._facts_in_session(uow.session, first)
                    if current is None or not first.matches_gate(current.snapshot):
                        raise _denied()
                    facts = current
                purpose = await _lock_parent(uow.session, first)
                if purpose not in self.purposes:
                    raise _denied()
                coordinated_purpose = facts.snapshot.coordination_run_purpose
                if coordinated_purpose is not None and purpose != coordinated_purpose:
                    raise _denied()
                _, coordination_expires = await revalidate_worker_start_lease(
                    uow.session, first.lease, snapshot=facts.snapshot, checks=facts.checks,
                    manager=facts.manager, output_contracts=self._output_contracts, lifetime=self._lease_lifetime,
                    authority_expires_at=facts.authority_expires_at, runtime_managed_versions=facts.runtime_managed_versions,
                    has_native_input=True, coordinated_input=coordinated_purpose is not None,
                )
                if purpose is WorkerStartPurpose.INDEPENDENT_QA:
                    projected = await build_blind_first_qa_envelope(uow.session, dispatch, facts.snapshot, self._contracts)
                elif coordinated_purpose is not None:
                    coordination_request = CoordinationWorkerInputForAdmission(dispatch, self._contracts, coordinated_purpose)
                    projected = await build_coordination_worker_envelope(uow.session, coordination_request, facts.snapshot)
                else:
                    request = PrimaryWorkerInputForAdmission(dispatch, self._contracts)
                    projected = await build_primary_worker_envelope(uow.session, request, facts.snapshot)
                _, envelope = self._contracts.check_snapshot("envelope", projected, ValidationPoint.PRE_EXECUTION)
                grant_row = (await uow.session.execute(text("""
                    SELECT g.scope_snapshot->>'modelProfileId',g.scope_snapshot->>'classification',
                           g.scope_snapshot->>'egressPolicy',g.scope_snapshot->>'budgetProfileVersion',
                           least(g.expires_at,w.deadline_at,CAST(:coordination_expires AS timestamptz))
                    FROM execution.worker_run_grants g JOIN agents.worker_runs w
                      ON (w.id,w.organization_id,w.project_id)=(g.worker_run_id,g.organization_id,g.project_id)
                    WHERE (g.id,g.worker_run_id)=(:grant,:run) AND encode(g.scope_hash,'hex')=:scope_hash
                      AND g.revoked_at IS NULL AND :expires>clock_timestamp()
                """), {"grant": dispatch.run_grant_id, "run": dispatch.worker_run_id,
                       "scope_hash": first.grant_scope_hash, "expires": first.credential_expires_at,
                       "coordination_expires": None if purpose is WorkerStartPurpose.HANDOFF else coordination_expires})).one_or_none()
                if grant_row is None:
                    raise _denied()
                grant = WorkerInputGrant(*grant_row)
        except ContractViolation:
            raise _denied() from None
        except SQLAlchemyError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker start unavailable.") from None
        return PreparedWorkerStart(first, purpose, AdmittedModelEnvelope(envelope, None, grant))

    async def confirm(
        self, prepared: PreparedWorkerStart, model: WorkerInputModelBinding, *, admission_expires_at: datetime,
    ) -> None:
        first, admitted = prepared.authorized, prepared.input
        # Model admission may outlast the earlier readiness observation. Refresh before taking domain locks.
        facts = await self._load_facts(first)
        dispatch, grant = first.dispatch, admitted.grant
        try:
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(first.organization_id, first.project_id)
                if self._facts_in_session is not None:
                    current = await self._facts_in_session(uow.session, first)
                    if current is None or not first.matches_gate(current.snapshot):
                        raise _denied()
                    facts = current
                elif facts.snapshot.runtime_readiness_hash is not None:
                    # New configured Gates require a fresh DB-only source inside
                    # this final transaction; an earlier PASS is insufficient.
                    raise _denied()
                await lock_profile_lifecycle(uow.session, model.profile_id, shared=True)
                purpose = await _lock_parent(uow.session, first)
                if purpose != prepared.purpose or purpose not in self.purposes:
                    raise _denied()
                qa = purpose is WorkerStartPurpose.INDEPENDENT_QA
                input_request: WorkerInputForAdmission | PrimaryWorkerInputForAdmission | CoordinationWorkerInputForAdmission
                if qa:
                    input_request = WorkerInputForAdmission(dispatch, self._contracts)
                elif facts.snapshot.coordination_run_purpose is not None:
                    if purpose != facts.snapshot.coordination_run_purpose:
                        raise _denied()
                    input_request = CoordinationWorkerInputForAdmission(dispatch, self._contracts, facts.snapshot.coordination_run_purpose)
                else:
                    input_request = PrimaryWorkerInputForAdmission(dispatch, self._contracts)
                await start_worker_run(
                    uow.session, first.lease, snapshot=facts.snapshot, checks=facts.checks, manager=facts.manager,
                    output_contracts=self._output_contracts, lifetime=self._lease_lifetime, authority_expires_at=facts.authority_expires_at,
                    runtime_managed_versions=facts.runtime_managed_versions,
                    correlation_id=first.correlation_id, issuance=first.proof,
                    worker_input=input_request,
                )
                # The response can be released only if the actual committed envelope is what Policy admitted.
                # Read the current profile last, without taking locks out of model-before-Worker order.
                envelope = await uow.session.scalar(text("""
                    SELECT CASE WHEN :qa THEN s.qa_envelope ELSE s.worker_envelope END FROM execution.worker_result_input_scopes s
                    JOIN agents.worker_runs w ON (w.id,w.organization_id,w.project_id)=(s.worker_run_id,s.organization_id,s.project_id)
                    JOIN platform.model_profiles p ON (p.id,p.profile_version)=(:profile,:version)
                    LEFT JOIN agents.worker_coordination_executions b
                      ON (b.organization_id,b.project_id,b.child_worker_run_id,b.child_evaluation_id,b.child_grant_id)=
                         (w.organization_id,w.project_id,w.id,s.evaluation_id,:grant)
                    LEFT JOIN agents.worker_coordination_requests request
                      ON (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
                         (b.organization_id,b.project_id,b.parent_worker_run_id,b.coordination_request_id)
                    LEFT JOIN agents.worker_runs source ON source.id=b.parent_worker_run_id
                    LEFT JOIN execution.worker_run_grants source_grant ON source_grant.id=request.source_grant_id
                    WHERE (s.assignment_id,s.worker_run_id,s.evaluation_id)=(:assignment,:run,:evaluation)
                      AND p.id::text=:granted_profile AND p.status='APPROVED' AND p.approved_at<=clock_timestamp()
                      AND p.egress=:egress AND :classification=ANY(p.data_classifications) AND 'CHAT'=ANY(p.capabilities)
                      AND :output_limit BETWEEN 1 AND p.max_output_tokens AND :call_timeout>0 AND :call_timeout<=p.timeout_seconds
                      AND clock_timestamp()+make_interval(secs=>:call_timeout)
                          <=least(p.deprecated_at,w.deadline_at,:grant_until,:admitted_until,:credential_until,
                                  CASE WHEN b.run_purpose IN ('CONSULTATION','DELEGATED_SUBTASK')
                                    THEN least(b.policy_expires_at,source.deadline_at,source_grant.expires_at) END)
                """), {
                    "qa": qa, "assignment": dispatch.assignment_id, "run": dispatch.worker_run_id, "evaluation": dispatch.readiness_evaluation_id,
                    "grant": dispatch.run_grant_id,
                    "profile": model.profile_id, "version": model.profile_version, "granted_profile": grant.model_profile_ref,
                    "egress": grant.egress_policy, "classification": grant.classification, "output_limit": model.max_output_tokens,
                    "call_timeout": model.timeout_seconds, "grant_until": grant.valid_until, "admitted_until": admission_expires_at,
                    "credential_until": first.credential_expires_at,
                })
                if envelope is None or envelope != admitted.envelope:
                    raise _denied()
        except SQLAlchemyError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker start unavailable.") from None
