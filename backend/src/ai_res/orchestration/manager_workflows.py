"""G02 workflows with references only. Legacy OperationWorkflow histories stay replayable."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from ai_res.orchestration.activities import WORKER_RUN_ACTIVITY
    from ai_res.orchestration.contracts import (
        CANCEL_SIGNAL,
        MANAGER_INTAKE_WORKFLOW,
        MANAGER_TASK_QUEUE,
        PLAN_DISPATCH_WAKE_SIGNAL,
        PLAN_EXECUTION_WORKFLOW,
        PLAN_WORKFLOW_CONTRACT_VERSION,
        WORKER_TASK_QUEUE,
        AssignedWorkflowInput,
        OperationRef,
        OperationState,
        PlanDispatchWake,
        workflow_id_for,
    )
    from ai_res.orchestration.worker_execution import WorkerDispatch, WorkerExecutionReceipt
    from ai_res.orchestration.workflows import ACTIVITY_BUDGET, ACTIVITY_RETRY, ACTIVITY_TIMEOUT

MANAGER_TURN = "complete_manager_intake"
PLAN_PREPARE = "prepare_plan_tasks"
PLAN_READ_DISPATCH = "read_plan_worker_dispatch"
PLAN_REVIEW_RESULT = "review_plan_worker_result"
PLAN_RECOVER_RESULT = "recover_plan_worker_result"
_REVIEW_PATCH = "g03-manager-worker-result-review-v1"
BOUND_CANCEL = "confirm_bound_cancellation"
BOUND_ACK = "acknowledge_bound_start"
_TERMINAL = frozenset({"CANCELLED", "FAILED", "SUCCEEDED", "PARTIALLY_SUCCEEDED"})
_CANCELLATION_RECHECK = timedelta(seconds=30)  # WORKING; uses the existing Activity timeout cadence.


@dataclass(frozen=True, slots=True)
class BoundWorkflowCall:
    operation: OperationRef
    assignment_id: str
    workflow_id: str
    workflow_run_id: str

    def __post_init__(self) -> None:
        if self.workflow_id != workflow_id_for(UUID(self.operation.operation_id)):
            raise ValueError("workflow does not match the Operation reference")
        if str(UUID(self.workflow_run_id)) != self.workflow_run_id or str(UUID(self.assignment_id)) != self.assignment_id:
            raise ValueError("workflow needs canonical execution references")


@dataclass(frozen=True, slots=True)
class PlanDispatchLookup:
    operation_id: str
    dispatch: WorkerDispatch | None

    def __post_init__(self) -> None:
        if self.dispatch is not None and str(self.dispatch.operation_id) != self.operation_id:
            raise ValueError("Worker dispatch belongs to another Operation")


@dataclass(frozen=True, slots=True)
class ManagerReviewCall:
    reference: BoundWorkflowCall
    receipt: WorkerExecutionReceipt
    decision_id: UUID

    def __post_init__(self) -> None:
        if not all(isinstance(value, UUID) for value in (self.receipt.worker_run_id, self.receipt.worker_result_id, self.decision_id)):
            raise ValueError("Manager review requires exact UUID references")


@dataclass(frozen=True, slots=True)
class ManagerReviewReceipt:
    operation_id: str
    worker_run_id: UUID
    worker_result_id: UUID
    status: str
    decision_id: UUID | None

    def __post_init__(self) -> None:
        if (str(UUID(self.operation_id)) != self.operation_id or self.status not in {"WAITING", "SKIPPED", "RECORDED"}
                or not all(isinstance(value, UUID) for value in (self.worker_run_id, self.worker_result_id))
                or (self.status == "RECORDED") != isinstance(self.decision_id, UUID)
                or self.status != "RECORDED" and self.decision_id is not None):
            raise ValueError("Invalid compact Manager review receipt")


def _exact_recovery_dispatch(dispatch: WorkerDispatch, operation_id: str) -> bool:
    return isinstance(dispatch, WorkerDispatch) and all(isinstance(value, UUID) for value in (
        dispatch.operation_id, dispatch.worker_run_id, dispatch.assignment_id, dispatch.readiness_evaluation_id, dispatch.run_grant_id,
    )) and str(dispatch.operation_id) == operation_id


@dataclass(frozen=True, slots=True)
class ManagerReceiptLookupCall:
    dispatch: WorkerDispatch
    reference: BoundWorkflowCall

    def __post_init__(self) -> None:
        if not isinstance(self.reference, BoundWorkflowCall) or not _exact_recovery_dispatch(self.dispatch, self.reference.operation.operation_id):
            raise ValueError("Result recovery requires exact assigned execution references")


@dataclass(frozen=True, slots=True)
class ManagerReceiptLookupResult:
    operation_id: str
    dispatch: WorkerDispatch
    status: str
    worker_result_id: UUID | None

    def __post_init__(self) -> None:
        if (not _exact_recovery_dispatch(self.dispatch, self.operation_id) or self.status not in {"WAITING", "FOUND"}
                or (self.status == "FOUND") != isinstance(self.worker_result_id, UUID)
                or self.status == "WAITING" and self.worker_result_id is not None):
            raise ValueError("Invalid compact Worker result recovery receipt")


def _bound(request: AssignedWorkflowInput) -> BoundWorkflowCall:
    info = workflow.info()
    return BoundWorkflowCall(request.operation, request.assignment_id, info.workflow_id, info.run_id)


async def _acknowledge(reference: BoundWorkflowCall) -> OperationState:
    state: OperationState = await workflow.execute_activity(
        BOUND_ACK, reference, result_type=OperationState, task_queue=MANAGER_TASK_QUEUE,
        start_to_close_timeout=ACTIVITY_TIMEOUT, schedule_to_close_timeout=ACTIVITY_BUDGET, retry_policy=ACTIVITY_RETRY,
    )
    return state


async def _confirm_cancellation(reference: BoundWorkflowCall) -> OperationState:
    state: OperationState = await workflow.execute_activity(
        BOUND_CANCEL, reference, result_type=OperationState, task_queue=MANAGER_TASK_QUEUE,
        start_to_close_timeout=ACTIVITY_TIMEOUT, schedule_to_close_timeout=ACTIVITY_BUDGET, retry_policy=ACTIVITY_RETRY,
    )
    while state.status == "CANCEL_REQUESTED":
        await workflow.sleep(_CANCELLATION_RECHECK)
        state = await workflow.execute_activity(
            BOUND_CANCEL, reference, result_type=OperationState, task_queue=MANAGER_TASK_QUEUE,
            start_to_close_timeout=ACTIVITY_TIMEOUT, schedule_to_close_timeout=ACTIVITY_BUDGET, retry_policy=ACTIVITY_RETRY,
        )
    return state


@workflow.defn(name=MANAGER_INTAKE_WORKFLOW)
class ManagerIntakeWorkflow:
    def __init__(self) -> None:
        self._cancellation = False

    @workflow.signal(name=CANCEL_SIGNAL)
    def request_cancel(self) -> None:
        self._cancellation = True

    @workflow.run
    async def run(self, request: AssignedWorkflowInput) -> OperationState:
        reference = _bound(request)
        state = await _acknowledge(reference)
        if state.status == "CANCEL_REQUESTED" or self._cancellation:
            state = await _confirm_cancellation(reference)
        if state.status != "RUNNING":
            return state
        # The single paid Activity attempt communicates only its resulting Operation status.
        # G-107 reconciles interrupted attempts against database state.
        result: OperationState = await workflow.execute_activity(
            MANAGER_TURN, reference, result_type=OperationState, task_queue=MANAGER_TASK_QUEUE,
            start_to_close_timeout=ACTIVITY_TIMEOUT, schedule_to_close_timeout=ACTIVITY_BUDGET,
            retry_policy=RetryPolicy(maximum_attempts=1),
        )
        if result.status == "CANCEL_REQUESTED" or self._cancellation and result.status not in _TERMINAL:
            return await _confirm_cancellation(reference)
        return result


@workflow.defn(name=PLAN_EXECUTION_WORKFLOW)
class PlanExecutionWorkflow:
    def __init__(self) -> None:
        self._cancellation = False
        self._dispatch_wakes: set[str] = set()
        self._invalidated_assignments: set[str] = set()

    @workflow.signal(name=PLAN_DISPATCH_WAKE_SIGNAL)
    def refresh_dispatch(self, event: PlanDispatchWake) -> None:
        if event.event_id not in self._dispatch_wakes:
            self._dispatch_wakes.add(event.event_id)
            if event.invalidated_assignment_id:
                self._invalidated_assignments.add(event.invalidated_assignment_id)

    @workflow.signal(name=CANCEL_SIGNAL)
    def request_cancel(self) -> None:
        self._cancellation = True

    @workflow.run
    async def run(self, request: AssignedWorkflowInput) -> OperationState:
        reference = _bound(request)
        state = await _acknowledge(reference)
        if state.status == "CANCEL_REQUESTED" or self._cancellation:
            state = await _confirm_cancellation(reference)
        if state.status not in {"RUNNING", "WAITING_FOR_DEPENDENCY"}:
            return state
        prepared: OperationState = await workflow.execute_activity(
            PLAN_PREPARE, reference, result_type=OperationState, task_queue=MANAGER_TASK_QUEUE,
            start_to_close_timeout=ACTIVITY_TIMEOUT, schedule_to_close_timeout=ACTIVITY_BUDGET, retry_policy=ACTIVITY_RETRY,
        )
        if prepared.status == "CANCEL_REQUESTED":
            prepared = await _confirm_cancellation(reference)
        if prepared.status not in {"RUNNING", "WAITING_FOR_DEPENDENCY"}:
            return prepared
        if request.contract_version == PLAN_WORKFLOW_CONTRACT_VERSION:
            return await self._run_assigned_workers(reference, review_enabled=workflow.patched(_REVIEW_PATCH))
        while True:
            await workflow.wait_condition(lambda: self._cancellation)
            self._cancellation = False
            state = await _confirm_cancellation(reference)
            if state.status in _TERMINAL:
                return state

    async def _run_assigned_workers(self, reference: BoundWorkflowCall, *, review_enabled: bool = False) -> OperationState:
        attempted: set[UUID] = set()
        retried_invalidated: set[str] = set()
        observed_wakes = 0
        wait_until = workflow.now() + ACTIVITY_BUDGET
        pending_reviews: dict[UUID, tuple[WorkerExecutionReceipt, UUID, int]] = {}
        next_review: dict[UUID, datetime] = {}
        pending_recoveries: dict[UUID, tuple[WorkerDispatch, int]] = {}
        next_recovery: dict[UUID, datetime] = {}
        while True:
            state = await _acknowledge(reference)
            if state.status == "CANCEL_REQUESTED" or self._cancellation:
                self._cancellation = False
                state = await _confirm_cancellation(reference)
            if state.status in _TERMINAL:
                return state
            if workflow.now() >= wait_until and not pending_reviews and not pending_recoveries:
                # Dispatch wakes do not announce later QA findings or restored
                # read permission. Pending reviews retain the unpaid cadence
                # below; each paid review Activity still has only one attempt.
                def wake_requested(last: int = observed_wakes) -> bool:
                    return self._cancellation or len(self._dispatch_wakes) != last

                await workflow.wait_condition(wake_requested)
                wait_until = workflow.now() + ACTIVITY_BUDGET
                if self._cancellation:
                    continue
            observed_wakes = len(self._dispatch_wakes)
            if state.status not in {"RUNNING", "WAITING_FOR_DEPENDENCY"}:
                await workflow.sleep(_CANCELLATION_RECHECK)
                continue
            if review_enabled:
                for run_id, (failed_dispatch, attempt) in tuple(pending_recoveries.items()):
                    if run_id in next_recovery and workflow.now() < next_recovery[run_id]:
                        continue
                    recovered: ManagerReceiptLookupResult = await workflow.execute_activity(
                        PLAN_RECOVER_RESULT, ManagerReceiptLookupCall(failed_dispatch, reference), result_type=ManagerReceiptLookupResult,
                        task_queue=MANAGER_TASK_QUEUE,
                        activity_id=(f"manager-receipt/{run_id}/{failed_dispatch.assignment_id}/"
                                     f"{failed_dispatch.readiness_evaluation_id}/{failed_dispatch.run_grant_id}/{attempt}"),
                        start_to_close_timeout=ACTIVITY_TIMEOUT, schedule_to_close_timeout=ACTIVITY_BUDGET, retry_policy=ACTIVITY_RETRY,
                    )
                    if recovered.operation_id != reference.operation.operation_id or recovered.dispatch != failed_dispatch:
                        raise ValueError("Worker result recovery receipt belongs to another dispatch")
                    if recovered.status == "WAITING":
                        pending_recoveries[run_id] = (failed_dispatch, attempt + 1)
                        next_recovery[run_id] = workflow.now() + _CANCELLATION_RECHECK
                    else:
                        if recovered.worker_result_id is None:
                            raise ValueError("Worker result recovery has no exact result")
                        pending_reviews[run_id] = (WorkerExecutionReceipt(run_id, recovered.worker_result_id), workflow.uuid4(), 1)
                        del pending_recoveries[run_id]
                        next_recovery.pop(run_id, None)
                for run_id, (receipt, decision_id, attempt) in tuple(pending_reviews.items()):
                    if run_id in next_review and workflow.now() < next_review[run_id]:
                        continue
                    call = ManagerReviewCall(reference, receipt, decision_id)
                    reviewed: ManagerReviewReceipt = await workflow.execute_activity(
                        PLAN_REVIEW_RESULT, call, result_type=ManagerReviewReceipt, task_queue=MANAGER_TASK_QUEUE,
                        activity_id=f"manager-review/{run_id}/{receipt.worker_result_id}/{decision_id}/{attempt}",
                        start_to_close_timeout=ACTIVITY_TIMEOUT, schedule_to_close_timeout=ACTIVITY_BUDGET,
                        retry_policy=RetryPolicy(maximum_attempts=1),
                    )
                    if (reviewed.operation_id != reference.operation.operation_id or reviewed.worker_run_id != run_id
                            or reviewed.worker_result_id != receipt.worker_result_id
                            or reviewed.status == "RECORDED" and reviewed.decision_id != decision_id):
                        raise ValueError("Manager review receipt belongs to another result")
                    if reviewed.status == "WAITING":
                        pending_reviews[run_id] = (receipt, decision_id, attempt + 1)
                        next_review[run_id] = workflow.now() + _CANCELLATION_RECHECK
                    else:
                        del pending_reviews[run_id]
                        next_review.pop(run_id, None)
            try:
                lookup: PlanDispatchLookup = await workflow.execute_activity(
                    PLAN_READ_DISPATCH, reference, result_type=PlanDispatchLookup, task_queue=MANAGER_TASK_QUEUE,
                    start_to_close_timeout=ACTIVITY_TIMEOUT, schedule_to_close_timeout=ACTIVITY_BUDGET, retry_policy=ACTIVITY_RETRY,
                )
            except ActivityError:
                if self._cancellation:
                    continue
                current = await _acknowledge(reference)
                if current.status == "CANCEL_REQUESTED" or current.status in _TERMINAL:
                    continue
                raise
            if self._cancellation:
                continue
            if lookup.operation_id != reference.operation.operation_id:
                raise ValueError("Plan lookup belongs to another Operation")
            dispatch = lookup.dispatch
            if dispatch is not None and (assignment := str(dispatch.assignment_id)) in self._invalidated_assignments:
                if assignment not in retried_invalidated:
                    retried_invalidated.add(assignment)
                    continue
                dispatch = None
            if dispatch is None or dispatch.worker_run_id in attempted:
                if len(self._dispatch_wakes) == observed_wakes:
                    await workflow.sleep(_CANCELLATION_RECHECK)
                continue
            attempted.add(dispatch.worker_run_id)
            wait_until = workflow.now() + ACTIVITY_BUDGET
            try:
                result: WorkerExecutionReceipt = await workflow.execute_activity(
                    WORKER_RUN_ACTIVITY, dispatch, result_type=WorkerExecutionReceipt, task_queue=WORKER_TASK_QUEUE,
                    activity_id=f"worker-run-{dispatch.worker_run_id}", start_to_close_timeout=ACTIVITY_TIMEOUT,
                    schedule_to_close_timeout=timedelta(minutes=1), heartbeat_timeout=timedelta(seconds=10),
                    retry_policy=RetryPolicy(maximum_attempts=2, maximum_interval=timedelta(seconds=2)),
                )
                if result.worker_run_id != dispatch.worker_run_id:
                    raise ValueError("Worker result belongs to another Run")
                if review_enabled:
                    pending_reviews[result.worker_run_id] = (result, workflow.uuid4(), 1)
            except ActivityError:
                # The immutable Backend Result may have committed before the
                # Activity receipt was lost. Recover only its exact reference.
                if review_enabled:
                    pending_recoveries[dispatch.worker_run_id] = (dispatch, 1)
                continue
