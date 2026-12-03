"""Use a verified private request and resolve its server-owned Operation assignment."""
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.manager_coordination_control import AssignedCoordinationCommand, AssignedCoordinationEventCommand, ManagerCoordinationControl
from ai_res.application.manager_readiness_control import ManagerReadinessControl, RecordedPlanWorkerDecision
from ai_res.application.manager_readiness_input import ManagerReadinessInputControl
from ai_res.application.manager_worker_result_receipt import AssignedWorkerResultReceiptCommand, ManagerWorkerResultReceiptControl
from ai_res.application.manager_worker_review_control import AssignedWorkerReviewCommand, ManagerWorkerReviewControl
from ai_res.application.platform_manager import AssignedManagerInput, ManagerCredentialExpired, execute_manager_command
from ai_res.application.worker_coordination import ManagerCoordinationDecision, ManagerCoordinationProposal
from ai_res.db.session import UnitOfWork
from ai_res.modules.epics.manager_proposals import ProposalContent
from ai_res.modules.iam.platform_credentials import PlatformAction, VerifiedPlatformCredential
from ai_res.modules.iam.platform_nonces import PlatformRequestNonceStore
from ai_res.modules.operations.execution_authority import OperationAssignments
from ai_res.modules.operations.orchestration_service import OperationOrchestrationService
from ai_res.orchestration.contracts import OperationFailure, OperationState
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import utc_now
from ai_res.platform.ids import new_id
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision
from ai_res.platform.problems import ErrorCode, ProblemError


class PlatformAuthFailure(StrEnum):
    INVALID_CREDENTIAL = "INVALID_CREDENTIAL"
    EXPIRED_OR_REPLAY = "EXPIRED_OR_REPLAY"
    ASSIGNMENT_DENIED = "ASSIGNMENT_DENIED"
    INVALID_REQUEST = "INVALID_REQUEST"


@dataclass(frozen=True, slots=True)
class PlatformOperationCommand:
    operation_id: UUID
    workflow_id: str
    workflow_run_id: UUID
    action: PlatformAction
    failure_code: str | None = None
    draft: ProposalContent | None = None
    epic_context: bool = False
    coordination: AssignedCoordinationCommand | None = None
    readiness: PlanWorkerReadinessDecision | None = None
    worker_review: AssignedWorkerReviewCommand | None = None
    worker_receipt: AssignedWorkerResultReceiptCommand | None = None
    coordination_event_id: UUID | None = None
    readiness_input_hash: str | None = None
    wake_event_id: UUID | None = None
    source_worker_run_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class AssignedWorkerDispatch:
    operation_id: UUID
    dispatch: WorkerDispatch | None


class PlatformOperationControl:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], *, failure_codes: frozenset[str],
        coordination: ManagerCoordinationControl | None = None, readiness: ManagerReadinessControl | None = None,
        worker_review: ManagerWorkerReviewControl | None = None, worker_receipt: ManagerWorkerResultReceiptControl | None = None,
        readiness_input: ManagerReadinessInputControl | None = None,
    ) -> None:
        self._factory = factory
        self._nonces = PlatformRequestNonceStore(factory)
        self._failure_codes = failure_codes
        self._coordination = coordination
        self._readiness = readiness
        self._readiness_input = readiness_input
        self._worker_review = worker_review
        self._worker_receipt = worker_receipt

    async def record_auth_failure(self, reason: PlatformAuthFailure, correlation_id: UUID) -> None:
        try:
            async with UnitOfWork(self._factory) as uow:
                await uow.session.execute(text("""
                    INSERT INTO platform.platform_auth_events(id,correlation_id,reason)
                    VALUES (:id,:correlation,:reason)
                """), {"id": new_id(), "correlation": correlation_id, "reason": reason.value})
        except SQLAlchemyError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Security audit unavailable.") from None

    async def execute(
        self, credential: VerifiedPlatformCredential, command: PlatformOperationCommand, correlation_id: UUID,
    ) -> (
        OperationState | AssignedManagerInput | AssignedWorkerDispatch | ManagerCoordinationProposal |
        ManagerCoordinationDecision | RecordedPlanWorkerDecision | dict[str, object]
    ):
        try:
            if not await self._nonces.consume(credential):
                await self.record_auth_failure(PlatformAuthFailure.EXPIRED_OR_REPLAY, correlation_id)
                raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
            if command.action is PlatformAction.RECORD_FAILURE and command.failure_code not in self._failure_codes:
                await self.record_auth_failure(PlatformAuthFailure.INVALID_REQUEST, correlation_id)
                raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid operation failure code.")
            if command.action is PlatformAction.READ_WORKER_DISPATCH:
                return await self._read_worker_dispatch(credential, command, correlation_id)
            if command.action is PlatformAction.RECORD_WORKER_READINESS:
                return await self._record_worker_readiness(credential, command, correlation_id)
            if command.action is PlatformAction.READ_WORKER_READINESS_INPUT:
                return await self._read_worker_readiness_input(credential, command, correlation_id)
            if command.action is PlatformAction.READ_COORDINATION_EVENT:
                return await self._read_coordination_event(credential, command, correlation_id)
            if command.action is PlatformAction.READ_WORKER_RESULT_RECEIPT:
                return await self._execute_worker_receipt(credential, command, correlation_id)
            if command.action in {PlatformAction.READ_WORKER_RESULT_REVIEW, PlatformAction.RECORD_WORKER_RESULT_REVIEW,
                                  PlatformAction.RECORD_QA_RESULT_REVIEW}:
                return await self._execute_worker_review(credential, command, correlation_id)
            if command.coordination is not None:
                return await self._execute_coordination(credential, command, correlation_id)
            async with UnitOfWork(self._factory) as uow:
                execution = await OperationAssignments(uow.session).resolve(
                    credential.assignment_id, command.operation_id, command.workflow_id, command.workflow_run_id, command.action,
                )
                if execution is not None and credential.expires_at > utc_now():
                    await uow.session.execute(text(
                        "SELECT set_config('app.platform_operation_id', :operation, true), set_config('app.platform_action', :action, true), "
                        "set_config('app.platform_assignment_id', :assignment, true), set_config('app.platform_workflow_run_id', :run, true)"
                    ), {"operation": str(command.operation_id), "action": command.action.value,
                        "assignment": str(credential.assignment_id), "run": str(command.workflow_run_id)})
                    service = OperationOrchestrationService
                    if command.action is PlatformAction.ACKNOWLEDGE_START:
                        return await service.acknowledge_start_in(uow, execution.operation, execution.correlation_id)
                    if command.action is PlatformAction.CONFIRM_CANCELLATION:
                        return await service.confirm_cancellation_in(uow, execution.operation, execution.correlation_id)
                    if command.action is PlatformAction.RECORD_FAILURE and command.failure_code is not None:
                        return await service.record_failure_in(
                            uow, OperationFailure(execution.operation, command.failure_code), execution.correlation_id,
                        )
                    if command.action in {PlatformAction.READ_MANAGER_INPUT, PlatformAction.RECORD_MANAGER_DRAFT, PlatformAction.MATERIALIZE_PLAN_TASKS}:
                        return await execute_manager_command(
                            uow, execution, command.action, command.draft, expires_at=credential.expires_at,
                            bound_assignment=(credential.assignment_id, command.workflow_run_id), epic_context=command.epic_context,
                        )
        except ManagerCredentialExpired:
            await self.record_auth_failure(PlatformAuthFailure.EXPIRED_OR_REPLAY, correlation_id)
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.") from None
        except SQLAlchemyError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Platform control unavailable.") from None
        await self.record_auth_failure(PlatformAuthFailure.ASSIGNMENT_DENIED, correlation_id)
        raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Operation not found.")

    async def _execute_worker_receipt(
        self, credential: VerifiedPlatformCredential, command: PlatformOperationCommand, correlation_id: UUID,
    ) -> dict[str, object]:
        receipt = command.worker_receipt
        if self._worker_receipt is not None and receipt is not None and (
            receipt.operation_id, receipt.workflow_id, receipt.workflow_run_id, receipt.action,
        ) == (command.operation_id, command.workflow_id, command.workflow_run_id, command.action):
            async with UnitOfWork(self._factory) as uow:
                bound = await OperationAssignments(uow.session).resolve(
                    credential.assignment_id, command.operation_id, command.workflow_id, command.workflow_run_id, command.action,
                )
            if bound is not None:
                return dict(await self._worker_receipt.execute(credential, receipt, bound.operation))
        await self.record_auth_failure(PlatformAuthFailure.ASSIGNMENT_DENIED, correlation_id)
        raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker result receipt unavailable.")

    async def _execute_worker_review(
        self, credential: VerifiedPlatformCredential, command: PlatformOperationCommand, correlation_id: UUID,
    ) -> dict[str, object]:
        review = command.worker_review
        if self._worker_review is not None and review is not None and (
            review.operation_id, review.workflow_id, review.workflow_run_id, review.action,
        ) == (command.operation_id, command.workflow_id, command.workflow_run_id, command.action):
            async with UnitOfWork(self._factory) as uow:
                bound = await OperationAssignments(uow.session).resolve(
                    credential.assignment_id, command.operation_id, command.workflow_id, command.workflow_run_id, command.action,
                )
            if bound is not None:
                return await self._worker_review.execute(credential, review, bound.operation)
        await self.record_auth_failure(PlatformAuthFailure.ASSIGNMENT_DENIED, correlation_id)
        raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker result review unavailable.")

    async def _record_worker_readiness(
        self, credential: VerifiedPlatformCredential, command: PlatformOperationCommand, correlation_id: UUID,
    ) -> RecordedPlanWorkerDecision:
        if self._readiness is not None and command.readiness is not None:
            async with UnitOfWork(self._factory) as uow:
                execution = await OperationAssignments(uow.session).resolve(
                    credential.assignment_id, command.operation_id, command.workflow_id, command.workflow_run_id, command.action,
                )
            if execution is not None:
                try:
                    return await self._readiness.record(
                        credential, execution, command.workflow_id, command.workflow_run_id, command.readiness,
                        input_control=self._readiness_input, input_hash=command.readiness_input_hash,
                    )
                except ProblemError as error:
                    if error.code not in {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.ACCESS_DENIED}:
                        raise
        await self.record_auth_failure(PlatformAuthFailure.ASSIGNMENT_DENIED, correlation_id)
        raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Readiness decision unavailable.")

    async def _read_worker_readiness_input(
        self, credential: VerifiedPlatformCredential, command: PlatformOperationCommand, correlation_id: UUID,
    ) -> dict[str, object]:
        if self._readiness_input is not None and self._readiness is not None:
            async with UnitOfWork(self._factory) as uow:
                bound = await OperationAssignments(uow.session).resolve(
                    credential.assignment_id, command.operation_id, command.workflow_id, command.workflow_run_id, command.action,
                )
            if bound is not None:
                try:
                    return await self._readiness_input.read(credential, bound, command.workflow_id, command.workflow_run_id)
                except ProblemError as error:
                    if error.code not in {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.ACCESS_DENIED}:
                        raise
        await self.record_auth_failure(PlatformAuthFailure.ASSIGNMENT_DENIED, correlation_id)
        raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Readiness input unavailable.")

    async def _read_coordination_event(
        self, credential: VerifiedPlatformCredential, command: PlatformOperationCommand, correlation_id: UUID,
    ) -> dict[str, object]:
        if self._coordination is not None and command.coordination_event_id is not None:
            async with UnitOfWork(self._factory) as uow:
                bound = await OperationAssignments(uow.session).resolve(
                    credential.assignment_id, command.operation_id, command.workflow_id, command.workflow_run_id, command.action,
                )
            if bound is not None:
                event = AssignedCoordinationEventCommand(command.operation_id, command.workflow_id, command.workflow_run_id,
                                                         command.coordination_event_id)
                try:
                    return await self._coordination.read_event(credential, event, bound.operation)
                except ProblemError as error:
                    if error.code not in {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.ACCESS_DENIED}:
                        raise
        await self.record_auth_failure(PlatformAuthFailure.ASSIGNMENT_DENIED, correlation_id)
        raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Coordination event not found.")

    async def _execute_coordination(
        self, credential: VerifiedPlatformCredential, command: PlatformOperationCommand, correlation_id: UUID,
    ) -> ManagerCoordinationProposal | ManagerCoordinationDecision:
        coordination = command.coordination
        if self._coordination is not None and coordination is not None and (
            coordination.operation_id, coordination.workflow_id, coordination.workflow_run_id, coordination.action,
        ) == (command.operation_id, command.workflow_id, command.workflow_run_id, command.action):
            async with UnitOfWork(self._factory) as uow:
                bound = await OperationAssignments(uow.session).resolve(
                    credential.assignment_id, command.operation_id, command.workflow_id, command.workflow_run_id, command.action,
                )
            if bound is not None:
                try:
                    return await self._coordination.execute(credential, coordination, bound.operation)
                except ProblemError as error:
                    if error.code is not ErrorCode.RESOURCE_NOT_FOUND:
                        raise
        await self.record_auth_failure(PlatformAuthFailure.ASSIGNMENT_DENIED, correlation_id)
        raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Coordination request not found.")

    async def _read_worker_dispatch(
        self, credential: VerifiedPlatformCredential, command: PlatformOperationCommand, correlation_id: UUID,
    ) -> AssignedWorkerDispatch:
        async with UnitOfWork(self._factory) as uow:
            # Transaction-local routing inputs do not authorize access. The
            # existing SQL entry point validates the assignment and wake.
            if command.wake_event_id is not None or command.source_worker_run_id is not None:
                if command.wake_event_id is None or command.source_worker_run_id is None:
                    raise ProblemError(ErrorCode.VALIDATION_ERROR, "Active HANDOFF requires both references.")
                await uow.session.execute(text("""
                    SELECT set_config('app.plan_dispatch_wake_id',:wake,true),
                           set_config('app.plan_dispatch_source_run_id',:source,true)
                """), {"wake": str(command.wake_event_id), "source": str(command.source_worker_run_id)})
            ready = (await uow.session.execute(text("""
                SELECT dispatch_id,worker_run_id,evaluation_id,grant_id
                FROM platform.read_assigned_plan_worker_dispatch(:assignment,:operation,:workflow,:run)
            """), {"assignment": credential.assignment_id, "operation": command.operation_id,
                   "workflow": command.workflow_id, "run": command.workflow_run_id})).one_or_none()
        if credential.expires_at <= utc_now():
            raise ManagerCredentialExpired()
        if ready is None:
            await self.record_auth_failure(PlatformAuthFailure.ASSIGNMENT_DENIED, correlation_id)
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Operation not found.")
        dispatch = None if ready.dispatch_id is None else WorkerDispatch(
            command.operation_id, ready.worker_run_id, ready.dispatch_id, ready.evaluation_id, ready.grant_id,
        )
        return AssignedWorkerDispatch(command.operation_id, dispatch)
