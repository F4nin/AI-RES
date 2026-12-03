"""Metadata authorization for the Temporal frontend. This service makes no Temporal RPC."""
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.platform_control import PlatformAuthFailure, PlatformOperationControl
from ai_res.db.session import UnitOfWork
from ai_res.modules.iam.platform_credentials import PlatformAction, VerifiedAuthControlCredential
from ai_res.modules.iam.platform_nonces import PlatformRequestNonceStore
from ai_res.modules.iam.task_issuance import IssuanceLookup, TaskExecutionRef, TaskIssuanceStore, TaskKind
from ai_res.modules.operations.execution_authority import OperationAssignments
from ai_res.orchestration.contracts import workflow_id_for
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import utc_now
from ai_res.platform.ids import new_id
from ai_res.platform.ports import ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError


@dataclass(frozen=True, slots=True)
class NativeStartIntent:
    assignment_id: UUID
    workflow_id: str
    workflow_type: str
    namespace: str
    queue: str
    major: int
    input_digest: bytes


@dataclass(frozen=True, slots=True)
class NativeReconciliationDescribe:
    operation_id: UUID
    workflow_run_id: UUID
    namespace: str
    active_status_only: bool = False


@dataclass(frozen=True, slots=True)
class NativeBoundCancellation:
    assignment_id: UUID
    operation_id: UUID
    workflow_run_id: UUID
    namespace: str


@dataclass(frozen=True, slots=True)
class NativeHandoffSourceStop:
    operation_id: UUID
    workflow_run_id: UUID
    namespace: str
    source_worker_run_id: UUID
    event_id: UUID | None = None
    source_dispatch_id: UUID | None = None
    scheduled_event_id: int | None = None
    attempt: int | None = None
    digest: bytes | None = None
    timeout_attempt: int | None = None
    timeout_start_request_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class NativePlanDispatchWake:
    event_id: UUID
    invalidated_assignment_id: UUID | None
    operation_id: UUID
    workflow_run_id: UUID
    namespace: str
    expected_dispatch_id: UUID | None = None
    source_worker_run_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class NativePlanCoordinationNotice:
    event_id: UUID
    operation_id: UUID
    workflow_run_id: UUID
    namespace: str


@dataclass(frozen=True, slots=True)
class NativeWorkerSchedule:
    dispatch: WorkerDispatch
    workflow_run_id: UUID
    namespace: str
    activity_id: str


@dataclass(frozen=True, slots=True)
class NativeWorkerStart:
    request_id: UUID
    stamp: int


@dataclass(frozen=True, slots=True)
class NativeWorkerIssuance:
    schedule: NativeWorkerSchedule
    digest: bytes
    scheduled_event_id: int
    attempt: int
    native_start: NativeWorkerStart | None = None


@dataclass(frozen=True, slots=True)
class NativeWorkerReply:
    operation_id: UUID
    workflow_run_id: UUID
    namespace: str
    activity_id: str
    digest: bytes
    scheduled_event_id: int
    attempt: int
    outcome: Literal["COMPLETED", "FAILED", "CANCELLED", "HEARTBEAT"]
    result_id: UUID | None


@dataclass(frozen=True, slots=True)
class NativeTaskAuthorization:
    issuance: IssuanceLookup
    execution: TaskExecutionRef
    register: bool
    workflow_context: bool = False


@dataclass(frozen=True, slots=True)
class NativeWorkflowTaskContext:
    assignment_id: UUID
    workflow_type: str
    workflow_contract_version: int
    input_digest: bytes
    operation_status: str


class _CredentialExpired(Exception):
    """Roll back any issuance before auditing the expired request."""


NativeCommand = (
    NativeStartIntent | NativeReconciliationDescribe | NativeBoundCancellation | NativeHandoffSourceStop | NativeTaskAuthorization
    | NativePlanDispatchWake | NativePlanCoordinationNotice | NativeWorkerSchedule | NativeWorkerIssuance | NativeWorkerReply
)


class NativeAuthControl:
    def __init__(self, factory: async_sessionmaker[AsyncSession], audit: PlatformOperationControl) -> None:
        self._factory = factory
        self._nonces = PlatformRequestNonceStore(factory)
        self._audit = audit

    async def authorize(
        self, credential: VerifiedAuthControlCredential,
        command: NativeCommand,
        correlation_id: UUID,
    ) -> NativeWorkflowTaskContext | None:
        try:
            if credential.issuer is not ServiceName.TEMPORAL_AUTH_CONTROL or not await self._nonces.consume(credential):
                await self._audit.record_auth_failure(PlatformAuthFailure.EXPIRED_OR_REPLAY, correlation_id)
                raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
            async with UnitOfWork(self._factory) as uow:
                context = None
                if isinstance(command, NativeStartIntent):
                    action = "AUTHORIZE_START"
                    accepted = await _start(uow.session, command)
                elif isinstance(command, NativeReconciliationDescribe):
                    action = "AUTHORIZE_BOUND_STATUS" if command.active_status_only else "AUTHORIZE_RECONCILIATION_DESCRIBE"
                    accepted = await _describe(uow.session, command)
                elif isinstance(command, NativeBoundCancellation):
                    action = "AUTHORIZE_BOUND_CANCEL"
                    accepted = await _authorize_cancellation(uow, command)
                elif isinstance(command, NativeHandoffSourceStop):
                    action = "AUTHORIZE_HANDOFF_SOURCE_STOP"
                    accepted = await _handoff_source_stop(uow.session, command)
                elif isinstance(command, NativePlanDispatchWake):
                    action = "AUTHORIZE_PLAN_DISPATCH_WAKE"
                    accepted = await _authorize_plan_wake(uow.session, command)
                elif isinstance(command, NativePlanCoordinationNotice):
                    action = "AUTHORIZE_PLAN_COORDINATION_NOTICE"
                    accepted = await _authorize_coordination_notice(uow.session, command)
                elif isinstance(command, NativeWorkerSchedule):
                    action = "AUTHORIZE_WORKER_SCHEDULE"
                    accepted = await _worker_activity(uow.session, command)
                elif isinstance(command, NativeWorkerIssuance):
                    action = "REGISTER_WORKER_ACTIVITY"
                    accepted = await _worker_activity(uow.session, command)
                elif isinstance(command, NativeWorkerReply):
                    action = "CHECK_WORKER_ACTIVITY_REPLY"
                    accepted = await _worker_reply(uow.session, command)
                elif command.workflow_context:
                    action = "CHECK_TASK"
                    context = await _workflow_context(uow.session, command)
                    accepted = context is not None
                else:
                    action = "REGISTER_TASK" if command.register else "CHECK_TASK"
                    accepted = await _task(uow.session, command, credential)
                if credential.expires_at <= utc_now():
                    raise _CredentialExpired
                if accepted:
                    await uow.session.execute(text("""
                        INSERT INTO platform.platform_auth_events(id,correlation_id,reason,action)
                        VALUES (:id,:correlation,'AUTHORIZED',:action)
                    """), {"id": new_id(), "correlation": correlation_id, "action": action})
                    return context
        except _CredentialExpired:
            await self._audit.record_auth_failure(PlatformAuthFailure.EXPIRED_OR_REPLAY, correlation_id)
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.") from None
        except SQLAlchemyError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Native authorization unavailable.") from None
        await self._audit.record_auth_failure(PlatformAuthFailure.ASSIGNMENT_DENIED, correlation_id)
        raise ProblemError(ErrorCode.ACCESS_DENIED, "Native authorization denied.")


async def _start(session: AsyncSession, command: NativeStartIntent) -> bool:
    decision = await session.execute(text("""
        SELECT platform.matches_operation_dispatch(:assignment,:workflow,:type,:namespace,:queue,:major,:digest)
    """), {"assignment": command.assignment_id, "workflow": command.workflow_id, "type": command.workflow_type,
           "namespace": command.namespace, "queue": command.queue, "major": command.major, "digest": command.input_digest})
    return bool(decision.scalar_one())


async def _authorize_plan_wake(session: AsyncSession, wake: NativePlanDispatchWake) -> bool:
    exact = wake.expected_dispatch_id is not None or wake.source_worker_run_id is not None
    if exact:
        if wake.expected_dispatch_id is None or wake.source_worker_run_id is None or wake.invalidated_assignment_id is not None:
            return False
        await session.execute(text("""
            SELECT set_config('app.plan_wake_expected_dispatch_id',:dispatch,true),
                   set_config('app.plan_wake_source_run_id',:source,true),
                   set_config('app.plan_wake_verified_dispatch_id','',true)
        """), {"dispatch": str(wake.expected_dispatch_id), "source": str(wake.source_worker_run_id)})
    result = await session.scalar(text("""
        SELECT platform.matches_plan_dispatch_wake(:event,:operation,:workflow_run,:namespace,:invalidated)
    """), {"event": wake.event_id, "operation": wake.operation_id, "workflow_run": wake.workflow_run_id,
           "namespace": wake.namespace, "invalidated": wake.invalidated_assignment_id})
    if result is not True:
        return False
    if exact:
        # A pre-0135 database can accept the legacy wake without inspecting the pair.
        witnessed = await session.scalar(text("SELECT current_setting('app.plan_wake_verified_dispatch_id',true)"))
        return isinstance(witnessed, str) and witnessed == str(wake.expected_dispatch_id)
    return True


async def _authorize_coordination_notice(session: AsyncSession, notice: NativePlanCoordinationNotice) -> bool:
    result = await session.scalar(text(
        "SELECT platform.matches_plan_coordination_notice(:event,:operation,:workflow_run,:namespace)",
    ), {"event": notice.event_id, "operation": notice.operation_id, "workflow_run": notice.workflow_run_id,
        "namespace": notice.namespace})
    return result is True


async def _worker_activity(session: AsyncSession, command: NativeWorkerSchedule | NativeWorkerIssuance) -> bool:
    schedule = command.schedule if isinstance(command, NativeWorkerIssuance) else command
    dispatch = schedule.dispatch
    values: dict[str, object] = {
        "assignment": dispatch.assignment_id, "operation": dispatch.operation_id, "workflow_run": schedule.workflow_run_id,
        "worker_run": dispatch.worker_run_id, "evaluation": dispatch.readiness_evaluation_id, "grant": dispatch.run_grant_id,
        "namespace": schedule.namespace, "activity": schedule.activity_id,
    }
    binding = ":assignment,:operation,:workflow_run,:worker_run,:evaluation,:grant,:namespace,:activity"
    if isinstance(command, NativeWorkerIssuance):
        binding += ",:digest,:event,:attempt"
        values.update(digest=command.digest, event=command.scheduled_event_id, attempt=command.attempt)
        statement = f"SELECT platform.register_worker_activity({binding})"
        if command.native_start is not None:
            await session.execute(text("""
                SELECT set_config('app.worker_native_start_request_id',:request,true),
                       set_config('app.worker_native_start_stamp',:stamp,true),
                       set_config('app.worker_native_start_verified','',true)
            """), {"request": str(command.native_start.request_id), "stamp": str(command.native_start.stamp)})
    else:
        statement = f"SELECT platform.matches_worker_dispatch({binding})"
    decision = await session.scalar(text(statement), values)
    if decision is not True:
        return False
    if isinstance(command, NativeWorkerIssuance) and command.native_start is not None:
        # A previous migration can register the digest without saving its native start.
        # Fail the request and roll back that registration if there is no database witness.
        witnessed = await session.scalar(text("SELECT current_setting('app.worker_native_start_verified',true)"))
        if witnessed != "true":
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Native Worker issuance unavailable.")
    return True


async def _handoff_source_stop(session: AsyncSession, command: NativeHandoffSourceStop) -> bool:
    if command.timeout_attempt is not None and (
        command.event_id is None or command.source_dispatch_id is None or command.scheduled_event_id is None
        or command.timeout_start_request_id is None or command.attempt is not None or command.digest is not None
    ):
        return False
    await session.execute(text("""
        SELECT set_config('app.handoff_timeout_attempt',:attempt,true),
               set_config('app.handoff_timeout_start_request_id',:start_request,true),
               set_config('app.handoff_timeout_verified','',true)
    """), {
        "attempt": str(command.timeout_attempt) if command.timeout_attempt is not None else "",
        "start_request": str(command.timeout_start_request_id) if command.timeout_start_request_id is not None else "",
    })
    allowed = await session.scalar(text("""
        SELECT platform.matches_handoff_source_stop(
            :operation,:workflow_run,:namespace,:cancel,:source,:dispatch,:scheduled,:attempt,:digest
        )
    """), {
        "operation": command.operation_id, "workflow_run": command.workflow_run_id, "namespace": command.namespace,
        "cancel": command.event_id, "source": command.source_worker_run_id, "dispatch": command.source_dispatch_id,
        "scheduled": command.scheduled_event_id, "attempt": command.attempt, "digest": command.digest,
    })
    if allowed is True and command.timeout_attempt is not None:
        witnessed = await session.scalar(text("SELECT current_setting('app.handoff_timeout_verified',true)"))
        return isinstance(witnessed, str) and witnessed == "true"
    return allowed is True


async def _worker_reply(session: AsyncSession, reply: NativeWorkerReply) -> bool:
    params: dict[str, object] = {
        "operation": reply.operation_id, "workflow_run": reply.workflow_run_id, "namespace": reply.namespace, "activity": reply.activity_id,
        "digest": reply.digest, "event": reply.scheduled_event_id, "attempt": reply.attempt,
    }
    if reply.outcome == "HEARTBEAT":
        statement = "SELECT platform.check_worker_activity_heartbeat(:operation,:workflow_run,:namespace,:activity,:digest,:event,:attempt)"
    else:
        statement = "SELECT platform.check_worker_activity_reply(:operation,:workflow_run,:namespace,:activity,:digest,:event,:attempt,:outcome,:result)"
        params.update(outcome=reply.outcome, result=reply.result_id)
    decision = await session.scalar(text(statement), params)
    return decision is True


async def _describe(session: AsyncSession, command: NativeReconciliationDescribe) -> bool:
    statement = (
        "SELECT platform.matches_bound_execution_status(:operation,:run,:namespace)" if command.active_status_only else
        "SELECT platform.matches_reconciliation_describe(:operation,:run,:namespace)"
    )
    decision = await session.execute(text(statement), {"operation": command.operation_id, "run": command.workflow_run_id,
                                                      "namespace": command.namespace})
    return bool(decision.scalar_one())


async def _authorize_cancellation(uow: UnitOfWork, command: NativeBoundCancellation) -> bool:
    # Resolve locks the exact assignment against revocation. Existing metadata
    # admission constrains its namespace, type, contract and queue.
    execution = await OperationAssignments(uow.session).resolve(
        command.assignment_id, command.operation_id, workflow_id_for(command.operation_id),
        command.workflow_run_id, PlatformAction.CONFIRM_CANCELLATION,
    )
    if execution is None or not await _describe(uow.session, NativeReconciliationDescribe(
        command.operation_id, command.workflow_run_id, command.namespace, active_status_only=True,
    )):
        return False
    operation = execution.operation
    await uow.with_tenant(UUID(operation.organization_id), UUID(operation.project_id))
    await uow.session.execute(text("SELECT set_config('app.platform_operation_id', :operation, true)"), {"operation": operation.operation_id})
    found = await uow.session.execute(text("""
        SELECT 1 FROM operations.operations WHERE id=:operation AND status='CANCEL_REQUESTED' FOR SHARE
    """), {"operation": command.operation_id})
    return found.scalar_one_or_none() is not None


async def _task(session: AsyncSession, command: NativeTaskAuthorization, credential: VerifiedAuthControlCredential) -> bool:
    key, ref = command.issuance, command.execution
    # Worker receipts require an admitted WorkerRun and are introduced with the Gate.
    if key.principal is not ServiceName.MANAGER_RUNTIME:
        return False
    decision = await session.execute(text("""
        SELECT platform.matches_bound_manager_task(:operation,:run,:namespace,:queue)
    """), {"operation": ref.operation_id, "run": ref.workflow_run_id, "namespace": key.namespace, "queue": key.queue})
    if credential.expires_at <= utc_now():
        raise _CredentialExpired
    if not decision.scalar_one():
        return False
    if command.register:
        return await TaskIssuanceStore.register_in(session, key, ref)
    return await TaskIssuanceStore.check_in(session, key) == ref


async def _workflow_context(session: AsyncSession, command: NativeTaskAuthorization) -> NativeWorkflowTaskContext | None:
    key, ref = command.issuance, command.execution
    if key.principal is not ServiceName.MANAGER_RUNTIME or key.task_kind is not TaskKind.WORKFLOW or command.register:
        return None
    result = (await session.execute(text("""
        SELECT assignment_id,workflow_type,workflow_contract_version,input_digest,operation_status
        FROM platform.bound_workflow_task_command_binding(:operation,:run,:namespace,:queue,:digest)
    """), {"operation": ref.operation_id, "run": ref.workflow_run_id, "namespace": key.namespace, "queue": key.queue,
           "digest": key.token_digest})).one_or_none()
    return None if result is None else NativeWorkflowTaskContext(*result)
