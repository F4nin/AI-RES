"""G02 Activity composition. Sensitive input exists only in this process, outside history."""
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Protocol
from uuid import UUID

from temporalio import activity
from temporalio.client import Client
from temporalio.exceptions import ApplicationError
from temporalio.worker import Worker

from ai_res.orchestration.activities import PERMANENT
from ai_res.orchestration.contracts import MANAGER_TASK_QUEUE, OperationState
from ai_res.orchestration.manager_workflows import (
    BOUND_ACK,
    BOUND_CANCEL,
    MANAGER_TURN,
    PLAN_PREPARE,
    PLAN_READ_DISPATCH,
    PLAN_RECOVER_RESULT,
    PLAN_REVIEW_RESULT,
    BoundWorkflowCall,
    ManagerIntakeWorkflow,
    ManagerReceiptLookupCall,
    ManagerReceiptLookupResult,
    ManagerReviewCall,
    ManagerReviewReceipt,
    PlanDispatchLookup,
    PlanExecutionWorkflow,
)
from ai_res.orchestration.platform_port import PlatformPermanentError, PlatformTransientError
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.manager_worker_review_contract import ManagerWorkerReviewDecision, ManagerWorkerReviewSnapshot
from ai_res.runtime.manager_reasoning import ManagerDraft, ManagerReasoning, ManagerReasoningInput
from ai_res.runtime.manager_worker_review_reasoning import ManagerWorkerReviewReasoning, ManagerWorkerReviewReasoningInput
from ai_res.runtime.platform_control_client import PlatformWorkerResultPending, PlatformWorkerReviewPending

type ManagerReviewInputBuilder = Callable[[ManagerReviewCall, ManagerWorkerReviewSnapshot], Awaitable[ManagerWorkerReviewReasoningInput]]


class G02PlatformPort(Protocol):
    async def acknowledge_manager_start(self, reference: BoundWorkflowCall) -> OperationState: ...
    async def manager_input(self, reference: BoundWorkflowCall) -> ManagerReasoningInput: ...
    async def record_manager_draft(
        self, reference: BoundWorkflowCall, draft: ManagerDraft, *, context_version_id: UUID | None = None,
    ) -> OperationState: ...
    async def prepare_plan_tasks(self, reference: BoundWorkflowCall) -> OperationState: ...
    async def read_worker_dispatch(self, reference: BoundWorkflowCall) -> WorkerDispatch | None: ...
    async def read_worker_result_receipt(self, reference: BoundWorkflowCall, dispatch: WorkerDispatch) -> UUID | None: ...
    async def read_worker_result_review(
        self, reference: BoundWorkflowCall, worker_run_id: UUID, result_id: UUID, *, max_bytes: int,
    ) -> ManagerWorkerReviewSnapshot: ...
    async def record_worker_result_review(self, reference: BoundWorkflowCall, decision: ManagerWorkerReviewDecision) -> UUID: ...
    async def confirm_cancellation(self, reference: BoundWorkflowCall) -> OperationState: ...


@asynccontextmanager
async def _history_safe_failures() -> AsyncIterator[None]:
    try:
        yield
    except PlatformTransientError:
        failure = ApplicationError("platform temporarily unavailable", type="PlatformTransientError")
    except PlatformPermanentError:
        failure = ApplicationError("platform rejected the request", type=PERMANENT, non_retryable=True)
    except Exception:
        failure = ApplicationError("Manager Activity failed", type="ManagerActivityFailed", non_retryable=True)
    else:
        return
    raise failure from None


class ManagerActivities:
    def __init__(
        self, platform: G02PlatformPort, reasoning: ManagerReasoning, *, review_reasoning: ManagerWorkerReviewReasoning | None = None,
        build_review_input: ManagerReviewInputBuilder | None = None, review_max_bytes: int | None = None,
    ) -> None:
        self._platform, self._reasoning = platform, reasoning
        if any(value is not None for value in (review_reasoning, build_review_input, review_max_bytes)) and (
            review_reasoning is None or not callable(build_review_input) or type(review_max_bytes) is not int or review_max_bytes <= 0
        ):
            raise ValueError("Manager result review requires explicit paired model authority and byte limits")
        self._review_reasoning, self._build_review_input, self._review_max_bytes = review_reasoning, build_review_input, review_max_bytes

    @activity.defn(name=BOUND_ACK)
    async def acknowledge_start(self, reference: BoundWorkflowCall) -> OperationState:
        async with _history_safe_failures():
            return await self._platform.acknowledge_manager_start(reference)
        raise AssertionError("Activity produced no Operation state")

    @activity.defn(name=MANAGER_TURN)
    async def complete_intake(self, reference: BoundWorkflowCall) -> OperationState:
        async with _history_safe_failures():
            state = await self._platform.acknowledge_manager_start(reference)
            if state.status != "RUNNING":
                return state
            inputs = await self._platform.manager_input(reference)
            # The idempotent acknowledgement rechecks the exact assignment and current state after the protected read.
            state = await self._platform.acknowledge_manager_start(reference)
            if state.status != "RUNNING":
                return state
            draft = await self._reasoning.draft(inputs)
            context = inputs.epic_context
            if context is None:
                return await self._platform.record_manager_draft(reference, draft)
            if context.state.has_open_question and draft.primary_question is not None:
                draft = draft.model_copy(update={"primary_question": None})
            return await self._platform.record_manager_draft(reference, draft, context_version_id=context.version_id)
        raise AssertionError("Activity produced no Operation state")

    @activity.defn(name=PLAN_PREPARE)
    async def prepare_plan(self, reference: BoundWorkflowCall) -> OperationState:
        async with _history_safe_failures():
            return await self._platform.prepare_plan_tasks(reference)
        raise AssertionError("Activity produced no Operation state")

    @activity.defn(name=PLAN_READ_DISPATCH)
    async def read_plan_dispatch(self, reference: BoundWorkflowCall) -> PlanDispatchLookup:
        async with _history_safe_failures():
            dispatch = await self._platform.read_worker_dispatch(reference)
            return PlanDispatchLookup(reference.operation.operation_id, dispatch)
        raise AssertionError("Activity produced no Plan lookup")

    @activity.defn(name=PLAN_RECOVER_RESULT)
    async def recover_worker_result(self, call: ManagerReceiptLookupCall) -> ManagerReceiptLookupResult:
        async with _history_safe_failures():
            try:
                result_id = await self._platform.read_worker_result_receipt(call.reference, call.dispatch)
            except PlatformWorkerResultPending:
                result_id = None
            return ManagerReceiptLookupResult(call.reference.operation.operation_id, call.dispatch,
                                             "WAITING" if result_id is None else "FOUND", result_id)
        raise AssertionError("Activity produced no Worker receipt lookup")

    @activity.defn(name=PLAN_REVIEW_RESULT)
    async def review_worker_result(self, call: ManagerReviewCall) -> ManagerReviewReceipt:
        async with _history_safe_failures():
            reference, receipt = call.reference, call.receipt
            result = ManagerReviewReceipt(reference.operation.operation_id, receipt.worker_run_id, receipt.worker_result_id, "WAITING", None)
            if self._review_reasoning is None or self._build_review_input is None or self._review_max_bytes is None:
                return result
            try:
                snapshot = await self._platform.read_worker_result_review(
                    reference, receipt.worker_run_id, receipt.worker_result_id, max_bytes=self._review_max_bytes,
                )
            except PlatformWorkerReviewPending:
                # Projection and actual source receipts can race. A forbidden 404 behaves identically.
                return result
            if (str(snapshot.operation_id) != reference.operation.operation_id or snapshot.worker_run_id != receipt.worker_run_id
                    or snapshot.worker_result_id != receipt.worker_result_id):
                raise PlatformPermanentError("Manager review input belongs to another result")
            view, plan = snapshot.review_input, snapshot.review_input.verification_plan
            if plan.verification_plan_hash is None:
                return ManagerReviewReceipt(result.operation_id, result.worker_run_id, result.worker_result_id, "SKIPPED", None)
            requires_qa = (plan.independent_qa_required or plan.verification_mode in {"ELEVATED", "CRITICAL"}
                           or plan.risk_tier in {"UNKNOWN", "HIGH", "CRITICAL"} or snapshot.qa_review_id is not None or view.qa is not None)
            if requires_qa and view.qa is None:
                return result
            inputs = await self._build_review_input(call, snapshot)
            if inputs.decision_id != call.decision_id or inputs.snapshot is not snapshot:
                raise PlatformPermanentError("Manager review builder replaced its exact authorized input")
            decision = await self._review_reasoning.review(inputs)
            if (decision.decision_id != call.decision_id or decision.worker_run_id != receipt.worker_run_id
                    or decision.worker_result_id != receipt.worker_result_id or decision.input_hash != snapshot.input_hash
                    or decision.expected_worker_run_version != snapshot.worker_run_version
                    or decision.context_package_version_id != snapshot.context_package_version_id or decision.qa_review_id != snapshot.qa_review_id):
                raise PlatformPermanentError("Manager review opinion has another binding")
            recorded = await self._platform.record_worker_result_review(reference, decision)
            if recorded != call.decision_id:
                raise PlatformPermanentError("Manager review receipt has another binding")
            return ManagerReviewReceipt(result.operation_id, result.worker_run_id, result.worker_result_id, "RECORDED", recorded)
        raise AssertionError("Activity produced no review receipt")

    @activity.defn(name=BOUND_CANCEL)
    async def confirm_cancellation(self, reference: BoundWorkflowCall) -> OperationState:
        async with _history_safe_failures():
            return await self._platform.confirm_cancellation(reference)
        raise AssertionError("Activity produced no Operation state")


def assigned_manager_worker(
    client: Client, platform: G02PlatformPort, reasoning: ManagerReasoning, *, build_id: str | None = None,
    review_reasoning: ManagerWorkerReviewReasoning | None = None, build_review_input: ManagerReviewInputBuilder | None = None,
    review_max_bytes: int | None = None,
) -> Worker:
    """Host only assignment-bound Manager actions on the existing Manager queue."""
    actions = ManagerActivities(platform, reasoning, review_reasoning=review_reasoning, build_review_input=build_review_input,
                                review_max_bytes=review_max_bytes)
    return Worker(client, task_queue=MANAGER_TASK_QUEUE, workflows=[ManagerIntakeWorkflow, PlanExecutionWorkflow],
                  activities=[actions.acknowledge_start, actions.complete_intake, actions.prepare_plan,
                              actions.read_plan_dispatch, actions.recover_worker_result, actions.review_worker_result, actions.confirm_cancellation],
                  max_cached_workflows=0, disable_eager_activity_execution=True, build_id=build_id)
