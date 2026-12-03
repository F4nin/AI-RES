"""G02 workflows with references only. Legacy OperationWorkflow histories stay replayable."""

import asyncio
from contextvars import Context
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError, CancelledError
from temporalio.exceptions import TimeoutError as ActivityTimeoutError

with workflow.unsafe.imports_passed_through():
    from ai_res.orchestration.activities import WORKER_RUN_ACTIVITY
    from ai_res.orchestration.contracts import (
        CANCEL_SIGNAL,
        MANAGER_INTAKE_WORKFLOW,
        MANAGER_TASK_QUEUE,
        PLAN_COORDINATION_NOTICE_SIGNAL,
        PLAN_DISPATCH_WAKE_SIGNAL,
        PLAN_EXECUTION_WORKFLOW,
        PLAN_HANDOFF_CANCEL_SIGNAL,
        PLAN_WORKFLOW_CONTRACT_VERSION,
        WORKER_TASK_QUEUE,
        AssignedWorkflowInput,
        OperationRef,
        OperationState,
        PlanDispatchWake,
        PlanHandoffCancellation,
        workflow_id_for,
    )
    from ai_res.orchestration.worker_execution import WorkerDispatch, WorkerExecutionReceipt
    from ai_res.orchestration.workflows import ACTIVITY_BUDGET, ACTIVITY_RETRY, ACTIVITY_TIMEOUT

MANAGER_TURN = "complete_manager_intake"
PLAN_PREPARE = "prepare_plan_tasks"
PLAN_RESOLVE_COORDINATION = "resolve_plan_coordination_event"
PLAN_REVIEW_COORDINATION = "review_plan_coordination_request"
_COORDINATION_REVIEW_PATCH = "g03-plan-coordination-review-v1"
_COORDINATION_PATCH = "g03-plan-coordination-notice-v1"
_ACTIVE_COORDINATION_READINESS_PATCH = "g03-active-coordination-readiness-v1"
_ACTIVE_COORDINATION_TIMER_PATCH = "g03-active-coordination-timer-v1"
PLAN_READ_DISPATCH = "read_plan_worker_dispatch"
ACTIVE_READINESS_LOOKUP_PREFIX = "manager-active-readiness/"
ACTIVE_HANDOFF_LOOKUP_PREFIX = "manager-active-handoff/"
_ACTIVE_HANDOFF_PATCH = "g03-active-handoff-dispatch-v1"
_ACTIVE_HANDOFF_RETRY_PATCH = "g03-active-handoff-retry-v1"
_HANDOFF_SUCCESSOR_RECOVERY_PATCH = "g03-handoff-successor-recovery-v1"
_HANDOFF_CANCEL_PATCH = "g03-handoff-source-cancel-v1"
PLAN_ASSESS_READINESS = "assess_plan_worker_readiness"
_READINESS_PATCH = "g03-plan-assigned-readiness-v1"
PLAN_REVIEW_RESULT = "review_plan_worker_result"
PLAN_RECOVER_RESULT = "recover_plan_worker_result"
PLAN_RECOVER_QA_DECISION = "recover_plan_qa_decision"
_REVIEW_PATCH = "g03-manager-worker-result-review-v1"
_QA_DECISION_RECOVERY_PATCH = "g03-qa-decision-recovery-v1"
_WORKER_TERMINAL_RECEIPT_PATCH = "g03-worker-terminal-receipt-v1"
_REVIEW_TERMINAL_RECHECK_PATCH = "g03-review-terminal-recheck-v1"
_REPLACEMENT_DISPATCH_PATCH = "g03-replacement-worker-dispatch-v1"
_PLAN_IDLE_STATUS_PATCH = "g03-plan-idle-status-recheck-v1"
BOUND_CANCEL = "confirm_bound_cancellation"
BOUND_ACK = "acknowledge_bound_start"
PLAN_TERMINAL_STATES = frozenset({"CANCELLED", "FAILED", "SUCCEEDED", "PARTIALLY_SUCCEEDED"})
_CANCELLATION_RECHECK = timedelta(seconds=30)  # WORKING; uses the existing Activity timeout cadence.
_DISPATCH_WAKE_TIMER_PATCH = "g03-plan-dispatch-wake-timer-v1"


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
class _PendingCoordination:
    due: datetime
    deadline: datetime
    attempt: int = 1


@dataclass(frozen=True, slots=True)
class _CoordinationProgress:
    event_id: UUID
    readiness_source_run_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class PlanCoordinationCall:
    event_id: UUID
    reference: BoundWorkflowCall


@dataclass(frozen=True, slots=True)
class PlanCoordinationReceipt:
    event_id: UUID
    operation_id: str
    status: str
    source_worker_run_id: UUID | None = None
    coordination_request_id: UUID | None = None

    def __post_init__(self) -> None:
        refs = (self.source_worker_run_id, self.coordination_request_id)
        if (
            not isinstance(self.event_id, UUID)
            or str(UUID(self.operation_id)) != self.operation_id
            or self.status not in {"UNAVAILABLE", "PENDING", "RESOLVED"}
            or self.status == "UNAVAILABLE"
            and refs != (None, None)
            or self.status != "UNAVAILABLE"
            and not all(isinstance(ref, UUID) for ref in refs)
        ):
            raise ValueError("Invalid coordination receipt")


@dataclass(frozen=True, slots=True)
class PlanCoordinationDecisionReceipt:
    decision_id: UUID | None
    event_id: UUID
    operation_id: str
    status: str

    def __post_init__(self) -> None:
        if (
            str(UUID(self.operation_id)) != self.operation_id
            or not isinstance(self.event_id, UUID)
            or self.status not in {"SKIPPED", "PREFLIGHT_WAITING", "RECORDED"}
            or (self.status == "RECORDED") != isinstance(self.decision_id, UUID)
            or self.status != "RECORDED"
            and self.decision_id is not None
        ):
            raise ValueError("Invalid coordination decision receipt")


@dataclass(frozen=True, slots=True)
class PlanDispatchLookup:
    operation_id: str
    dispatch: WorkerDispatch | None
    readiness_input_hash: str | None = None

    def __post_init__(self) -> None:
        if self.dispatch is not None and str(self.dispatch.operation_id) != self.operation_id:
            raise ValueError("Worker dispatch belongs to another Operation")
        if self.readiness_input_hash is not None and (self.dispatch is not None or not _readiness_digest(self.readiness_input_hash)):
            raise ValueError("Plan lookup requires an exact readiness digest without dispatch")


def _readiness_digest(value: str) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(char in "0123456789abcdef" for char in value)


@dataclass(frozen=True, slots=True)
class ManagerReadinessCall:
    reference: BoundWorkflowCall
    input_hash: str
    decision_id: UUID

    def __post_init__(self) -> None:
        if not _readiness_digest(self.input_hash) or not isinstance(self.decision_id, UUID):
            raise ValueError("Readiness assessment requires an exact assigned digest and decision ID")


@dataclass(frozen=True, slots=True)
class ManagerReadinessReceipt:
    decision_id: UUID | None

    def __post_init__(self) -> None:
        if self.decision_id is not None and not isinstance(self.decision_id, UUID):
            raise ValueError("Invalid readiness decision receipt")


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
        if (
            str(UUID(self.operation_id)) != self.operation_id
            or self.status not in {"WAITING", "SKIPPED", "RECORDED"}
            or not all(isinstance(value, UUID) for value in (self.worker_run_id, self.worker_result_id))
            or (self.status == "RECORDED") != isinstance(self.decision_id, UUID)
            or self.status != "RECORDED"
            and self.decision_id is not None
        ):
            raise ValueError("Invalid compact Manager review receipt")


def _exact_recovery_dispatch(dispatch: WorkerDispatch, operation_id: str) -> bool:
    return (
        isinstance(dispatch, WorkerDispatch)
        and all(
            isinstance(value, UUID)
            for value in (
                dispatch.operation_id,
                dispatch.worker_run_id,
                dispatch.assignment_id,
                dispatch.readiness_evaluation_id,
                dispatch.run_grant_id,
            )
        )
        and str(dispatch.operation_id) == operation_id
    )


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
        if (
            not _exact_recovery_dispatch(self.dispatch, self.operation_id)
            or self.status not in {"WAITING", "FOUND"}
            or (self.status == "FOUND") != isinstance(self.worker_result_id, UUID)
            or self.status == "WAITING"
            and self.worker_result_id is not None
        ):
            raise ValueError("Invalid compact Worker result recovery receipt")


@dataclass(frozen=True, slots=True)
class TerminalManagerReceiptLookupResult(ManagerReceiptLookupResult):
    terminal: bool = False

    def __post_init__(self) -> None:
        ManagerReceiptLookupResult.__post_init__(self)
        if type(self.terminal) is not bool or self.terminal and self.status != "WAITING":
            raise ValueError("Invalid compact Worker terminal receipt")


def _bound(request: AssignedWorkflowInput) -> BoundWorkflowCall:
    info = workflow.info()
    return BoundWorkflowCall(request.operation, request.assignment_id, info.workflow_id, info.run_id)


async def _acknowledge(reference: BoundWorkflowCall) -> OperationState:
    state: OperationState = await workflow.execute_activity(
        BOUND_ACK,
        reference,
        result_type=OperationState,
        task_queue=MANAGER_TASK_QUEUE,
        start_to_close_timeout=ACTIVITY_TIMEOUT,
        schedule_to_close_timeout=ACTIVITY_BUDGET,
        retry_policy=ACTIVITY_RETRY,
    )
    return state


async def _confirm_cancellation(reference: BoundWorkflowCall) -> OperationState:
    state: OperationState = await workflow.execute_activity(
        BOUND_CANCEL,
        reference,
        result_type=OperationState,
        task_queue=MANAGER_TASK_QUEUE,
        start_to_close_timeout=ACTIVITY_TIMEOUT,
        schedule_to_close_timeout=ACTIVITY_BUDGET,
        retry_policy=ACTIVITY_RETRY,
    )
    while state.status == "CANCEL_REQUESTED":
        await workflow.sleep(_CANCELLATION_RECHECK)
        state = await workflow.execute_activity(
            BOUND_CANCEL,
            reference,
            result_type=OperationState,
            task_queue=MANAGER_TASK_QUEUE,
            start_to_close_timeout=ACTIVITY_TIMEOUT,
            schedule_to_close_timeout=ACTIVITY_BUDGET,
            retry_policy=ACTIVITY_RETRY,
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
            MANAGER_TURN,
            reference,
            result_type=OperationState,
            task_queue=MANAGER_TASK_QUEUE,
            start_to_close_timeout=ACTIVITY_TIMEOUT,
            schedule_to_close_timeout=ACTIVITY_BUDGET,
            retry_policy=RetryPolicy(maximum_attempts=1),
        )
        if result.status == "CANCEL_REQUESTED" or self._cancellation and result.status not in PLAN_TERMINAL_STATES:
            return await _confirm_cancellation(reference)
        return result


@workflow.defn(name=PLAN_EXECUTION_WORKFLOW)
class PlanExecutionWorkflow:
    def __init__(self) -> None:
        self._cancellation = False
        self._dispatch_wakes: set[str] = set()
        self._active_dispatch_wakes: dict[str, None] | None = None
        self._invalidated_assignments: set[str] = set()
        self._coordination_notices: dict[UUID, _PendingCoordination | None] = {}
        self._handoff_source: tuple[WorkerDispatch, workflow.ActivityHandle[WorkerExecutionReceipt]] | None = None
        self._handoff_cancel_requested = False
        self._legacy_coordination = False
        self._active_coordination_timer: asyncio.Task[None] | None = None

    @workflow.signal(name=PLAN_COORDINATION_NOTICE_SIGNAL)
    def notify_coordination(self, signal: dict[str, str]) -> None:
        if set(signal) != {"event_id"}:
            return
        try:
            event_id = UUID(signal["event_id"])
        except (ValueError, TypeError, AttributeError):
            return
        if str(event_id) == signal["event_id"]:
            now = workflow.now()
            self._coordination_notices.setdefault(event_id, _PendingCoordination(now, now + ACTIVITY_BUDGET))

    @workflow.signal(name=PLAN_DISPATCH_WAKE_SIGNAL)
    def refresh_dispatch(self, event: PlanDispatchWake) -> None:
        if event.event_id not in self._dispatch_wakes:
            self._dispatch_wakes.add(event.event_id)
            if event.invalidated_assignment_id:
                self._invalidated_assignments.add(event.invalidated_assignment_id)
            elif self._active_dispatch_wakes is not None:
                self._active_dispatch_wakes[event.event_id] = None

    @workflow.signal(name=PLAN_HANDOFF_CANCEL_SIGNAL)
    def cancel_handoff_source(self, cancellation: PlanHandoffCancellation) -> None:
        source = self._handoff_source
        if (
            source is not None
            and str(source[0].worker_run_id) == cancellation.source_worker_run_id
            and str(source[0].assignment_id) == cancellation.source_dispatch_id
            and not source[1].done() and not self._handoff_cancel_requested
            # The pinned frontend accepts this patch marker without the
            # newer SDK's implicit signal event-group metadata.
            and Context().run(workflow.patched, _HANDOFF_CANCEL_PATCH)
        ):
            self._handoff_cancel_requested = source[1].cancel()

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
            PLAN_PREPARE,
            reference,
            result_type=OperationState,
            task_queue=MANAGER_TASK_QUEUE,
            start_to_close_timeout=ACTIVITY_TIMEOUT,
            schedule_to_close_timeout=ACTIVITY_BUDGET,
            retry_policy=ACTIVITY_RETRY,
        )
        if prepared.status == "CANCEL_REQUESTED":
            prepared = await _confirm_cancellation(reference)
        if prepared.status not in {"RUNNING", "WAITING_FOR_DEPENDENCY"}:
            return prepared
        if request.contract_version == PLAN_WORKFLOW_CONTRACT_VERSION:
            return await self._run_assigned_workers(reference, review_enabled=workflow.patched(_REVIEW_PATCH), coordination_enabled=True)
        while True:
            await workflow.wait_condition(lambda: self._cancellation)
            self._cancellation = False
            state = await _confirm_cancellation(reference)
            if state.status in PLAN_TERMINAL_STATES:
                return state

    async def _run_assigned_workers(
        self,
        reference: BoundWorkflowCall,
        *,
        review_enabled: bool = False,
        coordination_enabled: bool = False,
    ) -> OperationState:
        attempted: set[UUID] = set()
        assessed_inputs: set[str] = set()
        failed_dispatches: dict[UUID, WorkerDispatch] = {}
        retried_invalidated: set[str] = set()
        observed_wakes = 0
        wait_until = workflow.now() + ACTIVITY_BUDGET
        pending_reviews: dict[UUID, tuple[WorkerExecutionReceipt, UUID, int]] = {}
        next_review: dict[UUID, datetime] = {}
        pending_recoveries: dict[UUID, tuple[WorkerDispatch, int]] = {}
        next_recovery: dict[UUID, datetime] = {}
        dispatch_timer: asyncio.Task[None] | None = None
        dispatch_wake_enabled = False
        idle_poll_started = False

        async def wait_for_dispatch_wake(last: int, *, coordination: bool = False) -> None:
            nonlocal dispatch_timer, dispatch_wake_enabled
            if not dispatch_wake_enabled:
                dispatch_wake_enabled = workflow.patched(_DISPATCH_WAKE_TIMER_PATCH)
            if not dispatch_wake_enabled:
                await workflow.sleep(_CANCELLATION_RECHECK)
                return
            if dispatch_timer is None or dispatch_timer.done():
                dispatch_timer = asyncio.create_task(workflow.sleep(_CANCELLATION_RECHECK))
            timer = dispatch_timer

            def dispatch_woken() -> bool:
                return (timer.done() or self._cancellation or len(self._dispatch_wakes) != last
                        or coordination and self._next_coordination_notice() is not None)

            await workflow.wait_condition(dispatch_woken)

        while True:
            state = await _acknowledge(reference)
            if state.status == "CANCEL_REQUESTED" or self._cancellation:
                self._cancellation = False
                state = await _confirm_cancellation(reference)
            if state.status in PLAN_TERMINAL_STATES:
                return state
            if coordination_enabled and state.status == "RUNNING" and await self._resolve_coordination_notice(reference):
                continue
            if workflow.now() >= wait_until and not pending_reviews and not pending_recoveries:
                # Dispatch wakes do not announce later QA findings or restored
                # read permission. Pending reviews retain the unpaid cadence
                # below; each paid review Activity still has only one attempt.
                coordination_running = coordination_enabled and state.status == "RUNNING"

                def wake_requested(last: int = observed_wakes, coordination: bool = coordination_running) -> bool:
                    return self._cancellation or len(self._dispatch_wakes) != last or coordination and self._next_coordination_notice() is not None

                if coordination_running and self._coordination_retry_delay() is not None and not wake_requested():
                    await workflow.sleep(_CANCELLATION_RECHECK)
                    continue
                if review_enabled and workflow.patched(_PLAN_IDLE_STATUS_PATCH) and workflow.now() < wait_until + ACTIVITY_BUDGET:
                    if not wake_requested():
                        # Backend can finish the last Task without a dispatch
                        # wake. Poll only the existing Operation read when idle.
                        if dispatch_wake_enabled or idle_poll_started:
                            await wait_for_dispatch_wake(observed_wakes, coordination=coordination_running)
                        else:
                            # Establish the idle polling patch in its own Workflow Task.
                            idle_poll_started = True
                            await workflow.sleep(_CANCELLATION_RECHECK)
                        continue
                else:
                    await workflow.wait_condition(wake_requested)
                    if not self._cancellation and len(self._dispatch_wakes) == observed_wakes:
                        if coordination_running and await self._resolve_coordination_notice(reference):
                            continue
                        # An old history can contain a signal that did not wake this loop.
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
                    recovered: TerminalManagerReceiptLookupResult = await workflow.execute_activity(
                        PLAN_RECOVER_RESULT,
                        ManagerReceiptLookupCall(failed_dispatch, reference),
                        result_type=TerminalManagerReceiptLookupResult,
                        task_queue=MANAGER_TASK_QUEUE,
                        activity_id=(
                            f"manager-receipt/{run_id}/{failed_dispatch.assignment_id}/"
                            f"{failed_dispatch.readiness_evaluation_id}/{failed_dispatch.run_grant_id}/{attempt}"
                        ),
                        start_to_close_timeout=ACTIVITY_TIMEOUT,
                        schedule_to_close_timeout=ACTIVITY_BUDGET,
                        retry_policy=ACTIVITY_RETRY,
                    )
                    if recovered.operation_id != reference.operation.operation_id or recovered.dispatch != failed_dispatch:
                        raise ValueError("Worker result recovery receipt belongs to another dispatch")
                    if recovered.terminal and workflow.patched(_WORKER_TERMINAL_RECEIPT_PATCH):
                        failed_dispatches.pop(run_id, None)
                        del pending_recoveries[run_id]
                        next_recovery.pop(run_id, None)
                    elif recovered.status == "WAITING":
                        pending_recoveries[run_id] = (failed_dispatch, attempt + 1)
                        next_recovery[run_id] = workflow.now() + _CANCELLATION_RECHECK
                    else:
                        if recovered.worker_result_id is None:
                            raise ValueError("Worker result recovery has no exact result")
                        pending_reviews[run_id] = (WorkerExecutionReceipt(run_id, recovered.worker_result_id), workflow.uuid4(), 1)
                        failed_dispatches.pop(run_id, None)
                        del pending_recoveries[run_id]
                        next_recovery.pop(run_id, None)
                for run_id, (receipt, decision_id, attempt) in tuple(pending_reviews.items()):
                    if run_id in next_review and workflow.now() < next_review[run_id]:
                        continue
                    call = ManagerReviewCall(reference, receipt, decision_id)
                    activity_suffix = f"{run_id}/{receipt.worker_result_id}/{decision_id}/{attempt}"
                    try:
                        reviewed: ManagerReviewReceipt = await workflow.execute_activity(
                            PLAN_REVIEW_RESULT,
                            call,
                            result_type=ManagerReviewReceipt,
                            task_queue=MANAGER_TASK_QUEUE,
                            activity_id=f"manager-review/{activity_suffix}",
                            start_to_close_timeout=ACTIVITY_TIMEOUT,
                            schedule_to_close_timeout=ACTIVITY_BUDGET,
                            retry_policy=RetryPolicy(maximum_attempts=1),
                        )
                    except ActivityError:
                        if not workflow.patched(_QA_DECISION_RECOVERY_PATCH):
                            raise
                        reviewed = await workflow.execute_activity(
                            PLAN_RECOVER_QA_DECISION,
                            call,
                            result_type=ManagerReviewReceipt,
                            task_queue=MANAGER_TASK_QUEUE,
                            activity_id=f"manager-qa-recovery/{activity_suffix}",
                            start_to_close_timeout=ACTIVITY_TIMEOUT,
                            schedule_to_close_timeout=ACTIVITY_BUDGET,
                            retry_policy=ACTIVITY_RETRY,
                        )
                        if reviewed.status != "RECORDED":
                            if (
                                reviewed.status == "WAITING"
                                and reviewed.operation_id == reference.operation.operation_id
                                and reviewed.worker_run_id == run_id
                                and reviewed.worker_result_id == receipt.worker_result_id
                                and workflow.patched(_REVIEW_TERMINAL_RECHECK_PATCH)
                            ):
                                current = await _acknowledge(reference)
                                if current.operation_id == reference.operation.operation_id and current.status in PLAN_TERMINAL_STATES:
                                    return current
                            raise
                    if (
                        reviewed.operation_id != reference.operation.operation_id
                        or reviewed.worker_run_id != run_id
                        or reviewed.worker_result_id != receipt.worker_result_id
                        or reviewed.status == "RECORDED"
                        and reviewed.decision_id != decision_id
                    ):
                        raise ValueError("Manager review receipt belongs to another result")
                    if reviewed.status == "WAITING":
                        pending_reviews[run_id] = (receipt, decision_id, attempt + 1)
                        next_review[run_id] = workflow.now() + _CANCELLATION_RECHECK
                    else:
                        del pending_reviews[run_id]
                        next_review.pop(run_id, None)
            try:
                lookup: PlanDispatchLookup = await workflow.execute_activity(
                    PLAN_READ_DISPATCH,
                    reference,
                    result_type=PlanDispatchLookup,
                    task_queue=MANAGER_TASK_QUEUE,
                    start_to_close_timeout=ACTIVITY_TIMEOUT,
                    schedule_to_close_timeout=ACTIVITY_BUDGET,
                    retry_policy=ACTIVITY_RETRY,
                )
            except ActivityError:
                if self._cancellation:
                    continue
                current = await _acknowledge(reference)
                if current.status == "CANCEL_REQUESTED" or current.status in PLAN_TERMINAL_STATES:
                    continue
                raise
            if self._cancellation:
                continue
            if lookup.operation_id != reference.operation.operation_id:
                raise ValueError("Plan lookup belongs to another Operation")
            input_hash = lookup.readiness_input_hash
            if input_hash is not None and input_hash not in assessed_inputs and workflow.patched(_READINESS_PATCH):
                if not await self._assess_readiness(reference, input_hash, assessed_inputs, budget=ACTIVITY_BUDGET):
                    await workflow.sleep(_CANCELLATION_RECHECK)
                wait_until = workflow.now() + ACTIVITY_BUDGET
                continue
            if coordination_enabled and state.status == "RUNNING" and await self._resolve_coordination_notice(reference):
                continue
            dispatch = lookup.dispatch
            if dispatch is not None and (assignment := str(dispatch.assignment_id)) in self._invalidated_assignments:
                if assignment not in retried_invalidated:
                    retried_invalidated.add(assignment)
                    continue
                dispatch = None
            failed = None if dispatch is None else failed_dispatches.get(dispatch.worker_run_id)
            replacement = (
                dispatch is not None
                and failed is not None
                and dispatch.run_grant_id == failed.run_grant_id
                and dispatch.assignment_id != failed.assignment_id
                and dispatch.readiness_evaluation_id != failed.readiness_evaluation_id
                and workflow.patched(_REPLACEMENT_DISPATCH_PATCH)
            )
            if dispatch is None or (dispatch.worker_run_id in attempted and not replacement):
                if len(self._dispatch_wakes) == observed_wakes:
                    await wait_for_dispatch_wake(observed_wakes)
                continue
            attempted.add(dispatch.worker_run_id)
            # The Backend only returns the latest live dispatch for an unstarted Run.
            # A replacement therefore retires any receipt lookup for the failed assignment.
            failed_dispatches.pop(dispatch.worker_run_id, None)
            pending_recoveries.pop(dispatch.worker_run_id, None)
            next_recovery.pop(dispatch.worker_run_id, None)
            wait_until = workflow.now() + ACTIVITY_BUDGET
            source_handle = self._start_worker(dispatch, wait_for_cancellation=coordination_enabled)
            executions = [(dispatch, source_handle)]
            try:
                if coordination_enabled:
                    self._active_dispatch_wakes = {}
                    try:
                        await self._schedule_handoff_successors(reference, executions, assessed_inputs, attempted)
                    finally:
                        self._active_dispatch_wakes = None
            except ActivityError:
                failed_dispatches[dispatch.worker_run_id] = dispatch
                if review_enabled:
                    pending_recoveries[dispatch.worker_run_id] = (dispatch, 1)
                continue
            for worker_dispatch, handle in executions:
                try:
                    result = await handle
                except ActivityError as error:
                    if handle is source_handle and self._handoff_cancel_requested and isinstance(error.cause, CancelledError):
                        continue
                    failed_dispatches[worker_dispatch.worker_run_id] = worker_dispatch
                    # A Result can commit before the Activity receipt is lost.
                    if review_enabled:
                        pending_recoveries[worker_dispatch.worker_run_id] = (worker_dispatch, 1)
                    continue
                if result.worker_run_id != worker_dispatch.worker_run_id:
                    raise ValueError("Worker result belongs to another Run")
                if review_enabled:
                    pending_reviews[result.worker_run_id] = (result, workflow.uuid4(), 1)

            self._handoff_source = None
            self._handoff_cancel_requested = False

    async def _schedule_handoff_successors(
        self,
        reference: BoundWorkflowCall,
        executions: list[tuple[WorkerDispatch, workflow.ActivityHandle[WorkerExecutionReceipt]]],
        assessed_inputs: set[str],
        attempted: set[UUID],
    ) -> None:
        source, source_handle = executions[0]
        scheduled_at = workflow.time_ns()
        while not self._stop_active_coordination(source_handle):
            successor = await self._resolve_while_worker_runs(
                reference, source_handle, source.worker_run_id, scheduled_at, assessed_inputs, attempted,
            )
            if successor is None:
                return
            monitor = workflow.patched(_HANDOFF_SUCCESSOR_RECOVERY_PATCH)
            attempted.add(successor.worker_run_id)
            scheduled_at = workflow.time_ns()
            successor_handle = self._start_worker(successor, wait_for_cancellation=True)
            executions.append((successor, successor_handle))
            self._handoff_source = (source, source_handle)
            if not monitor:
                return

            def attempt_finished(current: workflow.ActivityHandle[WorkerExecutionReceipt] = successor_handle) -> bool:
                return self._stop_active_coordination(source_handle) or current.done()

            await workflow.wait_condition(attempt_finished)
            if self._stop_active_coordination(source_handle) or successor_handle.cancelled():
                return
            failure = successor_handle.exception()
            if not isinstance(failure, ActivityError) or isinstance(failure.cause, CancelledError):
                return
            # A failed Activity does not prove that transfer failed. Any later
            # wake still requires the Backend to authorize the same live source.

    def _stop_active_coordination(self, handle: workflow.ActivityHandle[WorkerExecutionReceipt]) -> bool:
        return handle.done() or self._cancellation or self._handoff_cancel_requested

    @staticmethod
    def _start_worker(dispatch: WorkerDispatch, *, wait_for_cancellation: bool) -> workflow.ActivityHandle[WorkerExecutionReceipt]:
        return workflow.start_activity(
            WORKER_RUN_ACTIVITY,
            dispatch,
            result_type=WorkerExecutionReceipt,
            task_queue=WORKER_TASK_QUEUE,
            activity_id=f"worker-run-{dispatch.worker_run_id}",
            start_to_close_timeout=ACTIVITY_TIMEOUT,
            schedule_to_close_timeout=timedelta(minutes=1),
            heartbeat_timeout=timedelta(seconds=10),
            cancellation_type=(
                workflow.ActivityCancellationType.WAIT_CANCELLATION_COMPLETED if wait_for_cancellation
                else workflow.ActivityCancellationType.TRY_CANCEL
            ),
            retry_policy=RetryPolicy(maximum_attempts=2, maximum_interval=timedelta(seconds=2)),
        )

    async def _assess_readiness(
        self,
        reference: BoundWorkflowCall,
        input_hash: str,
        assessed_inputs: set[str],
        *,
        budget: timedelta,
    ) -> bool:
        assessed_inputs.add(input_hash)
        decision_id = workflow.uuid4()
        try:
            saved: ManagerReadinessReceipt = await workflow.execute_activity(
                PLAN_ASSESS_READINESS,
                ManagerReadinessCall(reference, input_hash, decision_id),
                result_type=ManagerReadinessReceipt,
                task_queue=MANAGER_TASK_QUEUE,
                activity_id=f"manager-readiness/{decision_id}",
                start_to_close_timeout=ACTIVITY_TIMEOUT,
                schedule_to_close_timeout=budget,
                retry_policy=RetryPolicy(maximum_attempts=1),
            )
        except ActivityError:
            # The write may have committed. Keep the digest spent after an ambiguous response.
            workflow.logger.warning("Assigned readiness assessment did not confirm its receipt")
            return True
        if saved.decision_id is None:
            # The Activity can definitively decline before invoking the model.
            assessed_inputs.remove(input_hash)
            return False
        if saved.decision_id != decision_id:
            raise ValueError("Readiness decision receipt has another binding")
        return True

    async def _resolve_while_worker_runs(
        self,
        reference: BoundWorkflowCall,
        handle: workflow.ActivityHandle[WorkerExecutionReceipt],
        source_run_id: UUID,
        scheduled_at: int,
        assessed_inputs: set[str],
        attempted: set[UUID],
    ) -> WorkerDispatch | None:
        last_action_at = scheduled_at

        def timer_pending() -> bool:
            timer = self._active_coordination_timer
            return timer is not None and not timer.done()

        def can_resolve() -> bool:
            # A Workflow Task that starts the Worker or the timer already has its action.
            return workflow.time_ns() > last_action_at and (
                bool(self._active_dispatch_wakes) or not timer_pending() and self._next_coordination_notice() is not None
            )

        while not self._stop_active_coordination(handle):
            if workflow.time_ns() > last_action_at and not can_resolve() and not timer_pending():
                retry_delay = self._coordination_retry_delay()
                if retry_delay is not None:
                    if workflow.patched(_ACTIVE_COORDINATION_TIMER_PATCH):
                        last_action_at = workflow.time_ns()
                        # Native accepts the existing 30-second timer. It can fire
                        # while HANDOFF is in progress without a CancelTimer command.
                        self._active_coordination_timer = asyncio.create_task(workflow.sleep(_CANCELLATION_RECHECK))
                    elif workflow.patched(_COORDINATION_REVIEW_PATCH):
                        await workflow.sleep(retry_delay)
                        continue
            await workflow.wait_condition(lambda: self._stop_active_coordination(handle) or can_resolve())
            if self._stop_active_coordination(handle):
                break
            timer = self._active_coordination_timer
            wake_during_timer = timer is not None and bool(self._active_dispatch_wakes)
            if timer is not None and timer.done():
                self._active_coordination_timer = None
            if not wake_during_timer and not timer_pending() and self._next_coordination_notice() is not None:
                progress = await self._resolve_coordination_notice(reference)
                if (
                    progress is not None
                    and progress.readiness_source_run_id == source_run_id
                    and not self._stop_active_coordination(handle)
                    and workflow.patched(_ACTIVE_COORDINATION_READINESS_PATCH)
                ):
                    await self._assess_active_coordination(reference, handle, progress.event_id, assessed_inputs)
                continue
            wakes = self._active_dispatch_wakes
            assert wakes
            event_id = next(iter(wakes))
            del wakes[event_id]
            if not workflow.patched(_ACTIVE_HANDOFF_PATCH):
                continue
            lookup = await self._read_active_handoff(reference, handle, source_run_id, event_id)
            if lookup is None:
                continue
            if lookup.operation_id != reference.operation.operation_id or lookup.readiness_input_hash is not None:
                raise ValueError("Active HANDOFF lookup has another binding")
            dispatch = lookup.dispatch
            if (
                dispatch is not None
                and not self._stop_active_coordination(handle)
                and dispatch.worker_run_id not in attempted
                and str(dispatch.assignment_id) not in self._invalidated_assignments
            ):
                return dispatch
        return None

    async def _read_active_handoff(
        self,
        reference: BoundWorkflowCall,
        handle: workflow.ActivityHandle[WorkerExecutionReceipt],
        source_run_id: UUID,
        event_id: str,
    ) -> PlanDispatchLookup | None:
        activity_id = f"{ACTIVE_HANDOFF_LOOKUP_PREFIX}{event_id}/{source_run_id}"
        for suffix in ("", "/2"):
            try:
                lookup: PlanDispatchLookup = await workflow.execute_activity(
                    PLAN_READ_DISPATCH,
                    reference,
                    result_type=PlanDispatchLookup,
                    task_queue=MANAGER_TASK_QUEUE,
                    activity_id=activity_id + suffix,
                    start_to_close_timeout=ACTIVITY_TIMEOUT,
                    schedule_to_close_timeout=ACTIVITY_TIMEOUT,
                    retry_policy=ACTIVITY_RETRY,
                )
                return lookup
            except ActivityError as error:
                cause = error.cause
                transient = isinstance(cause, ActivityTimeoutError) or (
                    isinstance(cause, ApplicationError) and cause.type == "PlatformTransientError"
                )
                if suffix or not transient or self._stop_active_coordination(handle) or not workflow.patched(_ACTIVE_HANDOFF_RETRY_PATCH):
                    workflow.logger.warning("Assigned active HANDOFF lookup was unavailable")
                    return None
        return None

    async def _assess_active_coordination(
        self,
        reference: BoundWorkflowCall,
        handle: workflow.ActivityHandle[WorkerExecutionReceipt],
        event_id: UUID,
        assessed_inputs: set[str],
    ) -> None:
        for attempt in (1, 2):
            if self._stop_active_coordination(handle):
                return
            try:
                lookup: PlanDispatchLookup = await workflow.execute_activity(
                    PLAN_READ_DISPATCH,
                    reference,
                    result_type=PlanDispatchLookup,
                    task_queue=MANAGER_TASK_QUEUE,
                    activity_id=f"{ACTIVE_READINESS_LOOKUP_PREFIX}{event_id}/{attempt}",
                    start_to_close_timeout=ACTIVITY_TIMEOUT,
                    schedule_to_close_timeout=ACTIVITY_TIMEOUT,
                    retry_policy=ACTIVITY_RETRY,
                )
            except ActivityError:
                workflow.logger.warning("Assigned coordination readiness input was unavailable")
                continue
            if lookup.operation_id != reference.operation.operation_id or lookup.dispatch is not None:
                raise ValueError("Active coordination readiness lookup has another binding")
            input_hash = lookup.readiness_input_hash
            if input_hash is None:
                continue
            if input_hash in assessed_inputs or self._stop_active_coordination(handle) or not workflow.patched(_READINESS_PATCH):
                return
            if await self._assess_readiness(reference, input_hash, assessed_inputs, budget=ACTIVITY_TIMEOUT):
                return

    def _next_coordination_notice(self) -> UUID | None:
        if self._legacy_coordination:
            return None
        now = workflow.now()
        return next((event_id for event_id, notice in self._coordination_notices.items() if notice is not None and notice.due <= now < notice.deadline), None)

    def _coordination_retry_delay(self) -> timedelta | None:
        if self._legacy_coordination:
            return None
        now = workflow.now()
        return min(
            (notice.due - now for notice in self._coordination_notices.values() if notice is not None and now < notice.due < notice.deadline), default=None
        )

    async def _resolve_coordination_notice(self, reference: BoundWorkflowCall) -> _CoordinationProgress | None:
        event_id = self._next_coordination_notice()
        if event_id is None:
            return None
        if not workflow.patched(_COORDINATION_PATCH):
            self._legacy_coordination = True
            return None
        notice = self._coordination_notices[event_id]
        assert notice is not None
        self._coordination_notices[event_id] = None
        preflight_waiting = False
        try:
            receipt: PlanCoordinationReceipt = await workflow.execute_activity(
                PLAN_RESOLVE_COORDINATION,
                PlanCoordinationCall(event_id, reference),
                result_type=PlanCoordinationReceipt,
                task_queue=MANAGER_TASK_QUEUE,
                activity_id=f"manager-coordination/{event_id}/{notice.attempt}",
                start_to_close_timeout=ACTIVITY_TIMEOUT,
                schedule_to_close_timeout=ACTIVITY_TIMEOUT,
                retry_policy=ACTIVITY_RETRY,
            )
        except ActivityError:
            workflow.logger.warning("Assigned coordination notice could not be resolved")
        else:
            if receipt.operation_id != reference.operation.operation_id or receipt.event_id != event_id:
                raise ValueError("Coordination receipt has another binding")
            retry_read = receipt.status == "UNAVAILABLE"
            readiness_source = receipt.source_worker_run_id if receipt.status == "RESOLVED" else None
            if (
                receipt.status == "PENDING"
                and not self._cancellation and not self._handoff_cancel_requested
                and workflow.patched(_COORDINATION_REVIEW_PATCH)
            ):
                try:
                    decision: PlanCoordinationDecisionReceipt = await workflow.execute_activity(
                        PLAN_REVIEW_COORDINATION,
                        PlanCoordinationCall(event_id, reference),
                        result_type=PlanCoordinationDecisionReceipt,
                        task_queue=MANAGER_TASK_QUEUE,
                        activity_id=f"manager-coordination-review/{event_id}/{notice.attempt}",
                        start_to_close_timeout=ACTIVITY_TIMEOUT,
                        schedule_to_close_timeout=ACTIVITY_TIMEOUT,
                        retry_policy=RetryPolicy(maximum_attempts=1),
                    )
                except ActivityError:
                    # The command may already be committed. This event never schedules a second model call.
                    workflow.logger.warning("Assigned coordination review did not confirm its decision")
                    readiness_source = receipt.source_worker_run_id
                else:
                    if decision.operation_id != reference.operation.operation_id or decision.event_id != event_id:
                        raise ValueError("Coordination decision receipt has another binding")
                    preflight_waiting = decision.status == "PREFLIGHT_WAITING"
                    if decision.status == "RECORDED":
                        readiness_source = receipt.source_worker_run_id
            if not retry_read and not preflight_waiting:
                return _CoordinationProgress(event_id, readiness_source)
        delay = ACTIVITY_RETRY.initial_interval if preflight_waiting and notice.attempt == 1 else _CANCELLATION_RECHECK
        retry_at = workflow.now() + delay
        if retry_at < notice.deadline:
            self._coordination_notices[event_id] = _PendingCoordination(retry_at, notice.deadline, notice.attempt + 1)
        return _CoordinationProgress(event_id)
