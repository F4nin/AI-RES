"""G02 Activity composition. Sensitive input exists only in this process, outside history."""
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import UUID

from temporalio import activity
from temporalio.client import Client
from temporalio.exceptions import ApplicationError
from temporalio.worker import Worker

from ai_res.orchestration.activities import PERMANENT
from ai_res.orchestration.contracts import MANAGER_TASK_QUEUE, OperationState
from ai_res.orchestration.manager_workflows import (
    ACTIVE_HANDOFF_LOOKUP_PREFIX,
    ACTIVE_READINESS_LOOKUP_PREFIX,
    BOUND_ACK,
    BOUND_CANCEL,
    MANAGER_TURN,
    PLAN_ASSESS_READINESS,
    PLAN_PREPARE,
    PLAN_READ_DISPATCH,
    PLAN_RECOVER_QA_DECISION,
    PLAN_RECOVER_RESULT,
    PLAN_RESOLVE_COORDINATION,
    PLAN_REVIEW_COORDINATION,
    PLAN_REVIEW_RESULT,
    PLAN_TERMINAL_STATES,
    BoundWorkflowCall,
    ManagerIntakeWorkflow,
    ManagerReadinessCall,
    ManagerReadinessReceipt,
    ManagerReceiptLookupCall,
    ManagerReceiptLookupResult,
    ManagerReviewCall,
    ManagerReviewReceipt,
    PlanCoordinationCall,
    PlanCoordinationDecisionReceipt,
    PlanCoordinationReceipt,
    PlanDispatchLookup,
    PlanExecutionWorkflow,
    TerminalManagerReceiptLookupResult,
)
from ai_res.orchestration.platform_port import PlatformPermanentError, PlatformTransientError
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.manager_worker_review_contract import ManagerWorkerReviewDecision, ManagerWorkerReviewSnapshot
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision, PlanWorkerReadinessInput
from ai_res.runtime.manager_coordination_reasoning import ManagerCoordinationModelRoute, ManagerCoordinationReasoning
from ai_res.runtime.manager_readiness_reasoning import ManagerReadinessModelRoute, ManagerReadinessReasoning
from ai_res.runtime.manager_reasoning import ManagerDraft, ManagerReasoning, ManagerReasoningInput
from ai_res.runtime.manager_worker_review_reasoning import ManagerWorkerReviewReasoning, ManagerWorkerReviewReasoningInput
from ai_res.runtime.platform_control_client import (
    AssignedCoordinationEvent,
    ManagerCoordinationInput,
    PlatformCoordinationEventUnavailable,
    PlatformCoordinationProposalUnavailable,
    PlatformWorkerReadinessPending,
    PlatformWorkerResultPending,
    PlatformWorkerReviewPending,
)
from ai_res.worker_contracts.coordination import HandoffSourceDisposition, ManagerCoordinationProposalModel

type ManagerCoordinationRouteBuilder = Callable[[PlanCoordinationCall, ManagerCoordinationProposalModel], Awaitable[ManagerCoordinationModelRoute]]


@dataclass(frozen=True, slots=True)
class ManagerCoordinationConfig:
    reasoning: ManagerCoordinationReasoning
    build_route: ManagerCoordinationRouteBuilder
    max_input_bytes: int

    def __post_init__(self) -> None:
        if not callable(self.build_route) or type(self.max_input_bytes) is not int or self.max_input_bytes < 1:
            raise ValueError("Manager coordination requires governed model authority and an explicit byte limit")


type ManagerReviewInputBuilder = Callable[[ManagerReviewCall, ManagerWorkerReviewSnapshot], Awaitable[ManagerWorkerReviewReasoningInput]]

type ManagerReadinessRouteBuilder = Callable[[ManagerReadinessCall, PlanWorkerReadinessInput], Awaitable[ManagerReadinessModelRoute]]


@dataclass(frozen=True, slots=True)
class ManagerReadinessConfig:
    reasoning: ManagerReadinessReasoning
    build_route: ManagerReadinessRouteBuilder
    max_input_bytes: int

    def __post_init__(self) -> None:
        if not callable(self.build_route) or type(self.max_input_bytes) is not int or self.max_input_bytes < 1:
            raise ValueError("Manager readiness requires governed model authority and an explicit byte limit")


class G02PlatformPort(Protocol):
    async def acknowledge_manager_start(self, reference: BoundWorkflowCall) -> OperationState: ...
    async def manager_input(self, reference: BoundWorkflowCall) -> ManagerReasoningInput: ...
    async def record_manager_draft(
        self, reference: BoundWorkflowCall, draft: ManagerDraft, *, context_version_id: UUID | None = None,
    ) -> OperationState: ...
    async def prepare_plan_tasks(self, reference: BoundWorkflowCall) -> OperationState: ...
    async def read_worker_dispatch(
        self, reference: BoundWorkflowCall, *, wake_event_id: UUID | None = None, source_worker_run_id: UUID | None = None,
    ) -> WorkerDispatch | None: ...
    async def read_coordination_event(self, reference: BoundWorkflowCall, event_id: UUID) -> AssignedCoordinationEvent: ...
    async def read_coordination_request(
        self, reference: BoundWorkflowCall, source_run_id: UUID, request_id: UUID, *, max_bytes: int,
    ) -> ManagerCoordinationInput: ...
    async def record_coordination_decision(
        self, reference: BoundWorkflowCall, source_run_id: UUID, request_id: UUID, *,
        request_sha256: str, outcome: str, rationale: str, source_run_disposition: HandoffSourceDisposition | None = None,
    ) -> UUID: ...
    async def read_worker_readiness_input(self, reference: BoundWorkflowCall, *, max_bytes: int) -> PlanWorkerReadinessInput | None: ...
    async def record_worker_readiness(
        self, reference: BoundWorkflowCall, decision: PlanWorkerReadinessDecision, *, input_hash: str,
    ) -> UUID: ...
    async def read_worker_result_receipt(self, reference: BoundWorkflowCall, dispatch: WorkerDispatch) -> UUID | Literal["TERMINAL"] | None: ...
    async def read_worker_result_review(
        self, reference: BoundWorkflowCall, worker_run_id: UUID, result_id: UUID, *, max_bytes: int,
    ) -> ManagerWorkerReviewSnapshot: ...
    async def has_primary_review_receipt(
        self, reference: BoundWorkflowCall, worker_run_id: UUID, result_id: UUID, decision_id: UUID,
    ) -> bool: ...
    async def record_worker_result_review(self, reference: BoundWorkflowCall, decision: ManagerWorkerReviewDecision) -> UUID: ...
    async def record_qa_result_review(self, reference: BoundWorkflowCall, decision: ManagerWorkerReviewDecision) -> UUID: ...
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
        build_qa_review_input: ManagerReviewInputBuilder | None = None, readiness: ManagerReadinessConfig | None = None,
        coordination: ManagerCoordinationConfig | None = None,
    ) -> None:
        self._platform, self._reasoning = platform, reasoning
        if any(value is not None for value in (review_reasoning, build_review_input, review_max_bytes)) and (
            review_reasoning is None or not callable(build_review_input) or type(review_max_bytes) is not int or review_max_bytes <= 0
        ):
            raise ValueError("Manager result review requires explicit paired model authority and byte limits")
        self._review_reasoning, self._build_review_input, self._review_max_bytes = review_reasoning, build_review_input, review_max_bytes
        if build_qa_review_input is not None and (
            review_reasoning is None or not callable(build_qa_review_input) or build_qa_review_input is build_review_input
        ):
            raise ValueError("QA result review requires explicit governed model authority")
        self._build_qa_review_input, self._readiness = build_qa_review_input, readiness
        self._coordination = coordination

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
            activity_id = activity.info().activity_id if activity.in_activity() else ""
            if activity_id.startswith(ACTIVE_HANDOFF_LOOKUP_PREFIX):
                pair = activity_id.removeprefix(ACTIVE_HANDOFF_LOOKUP_PREFIX).removesuffix("/2")
                wake_ref, _, source_ref = pair.partition("/")
                wake, source = UUID(wake_ref), UUID(source_ref)
                if (str(wake), str(source)) != (wake_ref, source_ref):
                    raise ValueError("Active HANDOFF requires canonical references")
                dispatch = await self._platform.read_worker_dispatch(reference, wake_event_id=wake, source_worker_run_id=source)
                return PlanDispatchLookup(reference.operation.operation_id, dispatch)
            if activity_id.startswith(ACTIVE_READINESS_LOOKUP_PREFIX):
                snapshot = await self._read_readiness_input(reference, retry_transient=True)
                return PlanDispatchLookup(reference.operation.operation_id, None, None if snapshot is None else snapshot.input_sha256)
            dispatch = await self._platform.read_worker_dispatch(reference)
            snapshot = None if dispatch is not None else await self._read_readiness_input(reference)
            return PlanDispatchLookup(reference.operation.operation_id, dispatch, None if snapshot is None else snapshot.input_sha256)
        raise AssertionError("Activity produced no Plan lookup")

    async def _read_readiness_input(self, reference: BoundWorkflowCall, *, retry_transient: bool = False) -> PlanWorkerReadinessInput | None:
        if self._readiness is None:
            return None
        try:
            snapshot = await self._platform.read_worker_readiness_input(reference, max_bytes=self._readiness.max_input_bytes)
        except PlatformWorkerReadinessPending:
            return None
        except PlatformTransientError:
            if retry_transient:
                raise
            return None
        if snapshot is not None and str(snapshot.operation_id) != reference.operation.operation_id:
            raise PlatformPermanentError("Readiness input belongs to another Operation")
        return snapshot

    @activity.defn(name=PLAN_ASSESS_READINESS)
    async def assess_worker_readiness(self, call: ManagerReadinessCall) -> ManagerReadinessReceipt:
        async with _history_safe_failures():
            config = self._readiness
            if config is None:
                return ManagerReadinessReceipt(None)
            snapshot = await self._read_readiness_input(call.reference)
            if snapshot is None or snapshot.input_sha256 != call.input_hash:
                return ManagerReadinessReceipt(None)
            try:
                route = await config.build_route(call, snapshot)
            except PlatformTransientError:
                return ManagerReadinessReceipt(None)
            current = await self._read_readiness_input(call.reference)
            if current is None or current.input_sha256 != call.input_hash:
                return ManagerReadinessReceipt(None)
            decision = await config.reasoning.assess(current, call.decision_id, route, max_input_bytes=config.max_input_bytes)
            saved = await self._platform.record_worker_readiness(call.reference, decision, input_hash=call.input_hash)
            if saved != call.decision_id:
                raise PlatformPermanentError("Readiness receipt has another binding")
            return ManagerReadinessReceipt(saved)
        raise AssertionError("Activity produced no readiness receipt")

    @activity.defn(name=PLAN_RESOLVE_COORDINATION)
    async def resolve_coordination_notice(self, call: PlanCoordinationCall) -> PlanCoordinationReceipt:
        async with _history_safe_failures():
            try:
                event = await self._platform.read_coordination_event(call.reference, call.event_id)
            except PlatformCoordinationEventUnavailable:
                return PlanCoordinationReceipt(call.event_id, call.reference.operation.operation_id, "UNAVAILABLE")
            if event.event_id != call.event_id:
                raise PlatformPermanentError("Coordination event belongs to another signal")
            return PlanCoordinationReceipt(
                call.event_id, call.reference.operation.operation_id, "RESOLVED" if event.resolved else "PENDING",
                event.source_run_id, event.request_id,
            )
        raise AssertionError("Activity produced no coordination receipt")

    @activity.defn(name=PLAN_REVIEW_COORDINATION)
    async def review_coordination_request(self, call: PlanCoordinationCall) -> PlanCoordinationDecisionReceipt:
        async with _history_safe_failures():
            config, reference = self._coordination, call.reference
            skipped = PlanCoordinationDecisionReceipt(None, call.event_id, reference.operation.operation_id, "SKIPPED")
            if config is None:
                return skipped
            waiting = PlanCoordinationDecisionReceipt(None, call.event_id, reference.operation.operation_id, "PREFLIGHT_WAITING")
            try:
                event = await self._platform.read_coordination_event(reference, call.event_id)
                if event.event_id != call.event_id:
                    raise PlatformPermanentError("Coordination event belongs to another signal")
                if event.resolved:
                    return skipped

                snapshot = await self._platform.read_coordination_request(
                    reference, event.source_run_id, event.request_id, max_bytes=config.max_input_bytes,
                )
                proposal = ManagerCoordinationProposalModel.model_validate(snapshot.proposal)
                if (proposal.source_worker_run_id, proposal.coordination_request_id, str(proposal.project_id)) != (
                        event.source_run_id, event.request_id, reference.operation.project_id):
                    raise PlatformPermanentError("Coordination proposal belongs to another request")
                route = await config.build_route(call, proposal)
                current = await self._platform.read_coordination_event(reference, call.event_id)
                if current != event:
                    return waiting
                refreshed = await self._platform.read_coordination_request(
                    reference, event.source_run_id, event.request_id, max_bytes=config.max_input_bytes,
                )
                if refreshed != snapshot:
                    return waiting
            except (PlatformCoordinationEventUnavailable, PlatformCoordinationProposalUnavailable, PlatformTransientError):
                return waiting

            opinion = await config.reasoning.review(proposal, call.event_id, route, max_input_bytes=config.max_input_bytes)
            recorded = await self._platform.record_coordination_decision(
                reference, event.source_run_id, event.request_id,
                request_sha256=snapshot.request_sha256, outcome=opinion.outcome, rationale=opinion.rationale,
                source_run_disposition=opinion.source_run_disposition,
            )
            return PlanCoordinationDecisionReceipt(recorded, call.event_id, reference.operation.operation_id, "RECORDED")
        raise AssertionError("Activity produced no coordination decision receipt")

    @activity.defn(name=PLAN_RECOVER_RESULT)
    async def recover_worker_result(self, call: ManagerReceiptLookupCall) -> ManagerReceiptLookupResult:
        async with _history_safe_failures():
            try:
                result_id = await self._platform.read_worker_result_receipt(call.reference, call.dispatch)
            except PlatformWorkerResultPending:
                result_id = None
            if result_id == "TERMINAL":
                return TerminalManagerReceiptLookupResult(call.reference.operation.operation_id, call.dispatch, "WAITING", None, terminal=True)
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
            if snapshot.qa_run_review_id is not None and snapshot.qa_run_decision_id is not None:
                if snapshot.qa_run_decision_id != call.decision_id:
                    return ManagerReviewReceipt(result.operation_id, result.worker_run_id, result.worker_result_id, "SKIPPED", None)
                return ManagerReviewReceipt(result.operation_id, result.worker_run_id, result.worker_result_id, "RECORDED", call.decision_id)
            view, plan = snapshot.review_input, snapshot.review_input.verification_plan
            qa_run = snapshot.qa_run_review_id is not None
            builder = self._build_qa_review_input if qa_run else self._build_review_input
            if builder is None or (not qa_run and plan.verification_plan_hash is None):
                return ManagerReviewReceipt(result.operation_id, result.worker_run_id, result.worker_result_id, "SKIPPED", None)
            requires_qa = (plan.independent_qa_required or plan.verification_mode in {"ELEVATED", "CRITICAL"}
                           or plan.risk_tier in {"UNKNOWN", "HIGH", "CRITICAL"} or snapshot.qa_review_id is not None or view.qa is not None)
            if not qa_run and requires_qa and view.qa is None:
                return result
            inputs = await builder(call, snapshot)
            if inputs.decision_id != call.decision_id or inputs.snapshot is not snapshot:
                raise PlatformPermanentError("Manager review builder replaced its exact authorized input")
            decision = await self._review_reasoning.review(inputs)
            if (decision.decision_id != call.decision_id or decision.worker_run_id != receipt.worker_run_id
                    or decision.worker_result_id != receipt.worker_result_id or decision.input_hash != snapshot.input_hash
                    or decision.expected_worker_run_version != snapshot.worker_run_version
                    or decision.context_package_version_id != snapshot.context_package_version_id
                    or decision.qa_review_id != (snapshot.qa_run_review_id or snapshot.qa_review_id)):
                raise PlatformPermanentError("Manager review opinion has another binding")
            record = self._platform.record_qa_result_review if qa_run else self._platform.record_worker_result_review
            recorded = await record(reference, decision)
            if recorded != call.decision_id:
                raise PlatformPermanentError("Manager review receipt has another binding")
            return ManagerReviewReceipt(result.operation_id, result.worker_run_id, result.worker_result_id, "RECORDED", recorded)
        raise AssertionError("Activity produced no review receipt")

    @activity.defn(name=BOUND_CANCEL)
    async def confirm_cancellation(self, reference: BoundWorkflowCall) -> OperationState:
        async with _history_safe_failures():
            return await self._platform.confirm_cancellation(reference)
        raise AssertionError("Activity produced no Operation state")

    @activity.defn(name=PLAN_RECOVER_QA_DECISION)
    async def recover_qa_decision(self, call: ManagerReviewCall) -> ManagerReviewReceipt:
        async with _history_safe_failures():
            reference, receipt = call.reference, call.receipt
            waiting = ManagerReviewReceipt(reference.operation.operation_id, receipt.worker_run_id, receipt.worker_result_id, "WAITING", None)
            if self._review_max_bytes is None:
                raise PlatformPermanentError("Manager review recovery is unavailable")
            if await self._platform.has_primary_review_receipt(
                reference, receipt.worker_run_id, receipt.worker_result_id, call.decision_id,
            ) is True:
                return ManagerReviewReceipt(waiting.operation_id, waiting.worker_run_id, waiting.worker_result_id, "RECORDED", call.decision_id)
            try:
                snapshot = await self._platform.read_worker_result_review(
                    reference, receipt.worker_run_id, receipt.worker_result_id, max_bytes=self._review_max_bytes,
                )
            except PlatformWorkerReviewPending:
                snapshot = None
            if snapshot is not None:
                if (str(snapshot.operation_id), snapshot.worker_run_id, snapshot.worker_result_id) != (
                    reference.operation.operation_id, receipt.worker_run_id, receipt.worker_result_id,
                ):
                    raise PlatformPermanentError("QA decision recovery belongs to another result")
                if snapshot.qa_run_review_id is not None and snapshot.qa_run_decision_id == call.decision_id:
                    return ManagerReviewReceipt(waiting.operation_id, waiting.worker_run_id, waiting.worker_result_id, "RECORDED", call.decision_id)
            # The Backend consumer may still be applying the decision. Use the
            # existing Activity retry budget so exhaustion remains a failure of
            # the current Activity with a native Temporal history witness.
            current = await self._platform.acknowledge_manager_start(reference)
            if current.operation_id != reference.operation.operation_id:
                raise PlatformPermanentError("Review recovery belongs to another Operation")
            if current.status == "CANCEL_REQUESTED":
                current = await self._platform.confirm_cancellation(reference)
                if current.operation_id != reference.operation.operation_id:
                    raise PlatformPermanentError("Review recovery cancellation belongs to another Operation")
            if current.status not in PLAN_TERMINAL_STATES:
                raise PlatformTransientError("Assigned Operation has not reached a terminal state")
            return waiting
        raise AssertionError("Activity produced no QA decision receipt")


def assigned_manager_worker(
    client: Client, platform: G02PlatformPort, reasoning: ManagerReasoning, *, build_id: str | None = None,
    review_reasoning: ManagerWorkerReviewReasoning | None = None, build_review_input: ManagerReviewInputBuilder | None = None,
    review_max_bytes: int | None = None, build_qa_review_input: ManagerReviewInputBuilder | None = None,
    readiness: ManagerReadinessConfig | None = None, coordination: ManagerCoordinationConfig | None = None,
) -> Worker:
    """Host only assignment-bound Manager actions on the existing Manager queue."""
    actions = ManagerActivities(platform, reasoning, review_reasoning=review_reasoning, build_review_input=build_review_input,
                                review_max_bytes=review_max_bytes, build_qa_review_input=build_qa_review_input, readiness=readiness, coordination=coordination)
    return Worker(client, task_queue=MANAGER_TASK_QUEUE, workflows=[ManagerIntakeWorkflow, PlanExecutionWorkflow],
                  activities=[actions.acknowledge_start, actions.complete_intake, actions.prepare_plan,
                              actions.read_plan_dispatch, actions.assess_worker_readiness, actions.resolve_coordination_notice,
                              actions.review_coordination_request,
                              actions.recover_worker_result, actions.review_worker_result,
                              actions.recover_qa_decision, actions.confirm_cancellation],
                  max_cached_workflows=0, disable_eager_activity_execution=True, build_id=build_id)
