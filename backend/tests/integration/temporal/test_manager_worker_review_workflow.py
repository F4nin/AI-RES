"""Real Temporal records only bound review references and preserves pre-patch replay."""

import json
from asyncio import Event, sleep, timeout, wait_for
from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from temporalio import activity, workflow
from temporalio.worker import Replayer, Worker

from ai_res.orchestration import manager_workflows as flow
from ai_res.orchestration.contracts import (
    PLAN_COORDINATION_NOTICE_SIGNAL,
    PLAN_DISPATCH_WAKE_SIGNAL,
    PLAN_HANDOFF_CANCEL_SIGNAL,
    PLAN_WORKFLOW_CONTRACT_VERSION,
    AssignedWorkflowInput,
    OperationState,
    PlanDispatchWake,
    PlanHandoffCancellation,
    workflow_id_for,
)
from ai_res.orchestration.platform_port import PlatformPermanentError, PlatformTransientError
from ai_res.orchestration.worker_execution import WorkerDispatch, WorkerExecutionReceipt
from ai_res.orchestration.workers import worker_runtime_worker
from ai_res.platform.manager_worker_review_contract import ManagerWorkerReviewSnapshot
from ai_res.runtime.manager_activities import ManagerActivities, ManagerCoordinationConfig, ManagerReadinessConfig, assigned_manager_worker
from ai_res.runtime.manager_coordination_reasoning import ManagerCoordinationModelRoute, ManagerCoordinationReasoning
from ai_res.runtime.manager_readiness_reasoning import ManagerReadinessModelRoute, ManagerReadinessReasoning
from ai_res.runtime.manager_worker_review_reasoning import ManagerWorkerReviewReasoning
from ai_res.runtime.platform_control_client import (
    AssignedCoordinationEvent,
    ManagerCoordinationInput,
    PlatformCoordinationEventUnavailable,
    PlatformWorkerReviewPending,
)
from ai_res.worker_contracts.coordination import HandoffSourceDisposition
from tests.unit.test_manager_readiness_reasoning import readiness_input
from tests.unit.test_manager_worker_review_client import _rehash
from tests.unit.test_manager_worker_review_reasoning import opinion, response, with_qa
from tests.unit.test_manager_worker_review_reasoning import reasoning_input as reasoning_input
from tests.unit.test_manager_worker_review_reasoning import review as review


@pytest.mark.parametrize("lost_receipt", [None, "qa", "primary", "primary_delayed", "primary_receipt"])
async def test_real_plan_reviews_actual_result_and_replays_refs_only(client, review, reasoning_input, lost_receipt):
    issued = reasoning_input
    recover_qa = lost_receipt == "qa"
    recover_primary = lost_receipt in {"primary", "primary_delayed", "primary_receipt"}
    if recover_qa:
        wire = issued.snapshot.model_dump(by_alias=True, mode="json", exclude_unset=True)
        wire["qaRunReviewId"] = str(uuid4())
        wire["reviewInput"]["sourceResult"].update(workerRole="QUALITY_ASSURANCE", outcome="FAIL")
        wire["reviewInput"]["verificationPlan"]["verificationPlanHash"] = None
        wire["reviewInput"]["qa"] = None
        wire["qaReviewId"] = None
        _rehash(wire)
        issued = replace(issued, snapshot=ManagerWorkerReviewSnapshot.model_validate(wire))
    if lost_receipt == "primary_receipt":
        issued = with_qa(issued, outcome="FAIL")
    operation = review[0].operation
    dispatch = WorkerDispatch(issued.snapshot.operation_id, issued.snapshot.worker_run_id, uuid4(), uuid4(), uuid4())
    recorded = []
    recovery_reads = 0
    primary_recovered = False
    status_reads_after_commit = 0
    gateway = AsyncMock()
    outcome = "REQUIRE_REWORK" if lost_receipt == "primary_receipt" else "ACCEPT_FOR_ORCHESTRATION"
    gateway.chat.return_value = response(issued, json.dumps(opinion(issued, outcome=outcome)))

    class Platform:
        async def acknowledge_manager_start(self, _):
            nonlocal status_reads_after_commit
            if recorded:
                status_reads_after_commit += 1
            terminal = recorded and (lost_receipt not in {"primary_delayed", "qa", "primary_receipt"} or status_reads_after_commit > 1 or primary_recovered)
            return OperationState(operation.operation_id, "SUCCEEDED" if terminal else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_worker_dispatch(self, _):
            return dispatch

        async def read_worker_result_review(self, reference, worker_run_id, result_id, *, max_bytes):
            nonlocal recovery_reads
            assert reference.operation == operation and (worker_run_id, result_id) == (dispatch.worker_run_id, issued.snapshot.worker_result_id)
            assert max_bytes == issued.max_snapshot_bytes
            if recover_qa and recorded:
                recovery_reads += 1
                if recovery_reads == 1:
                    return issued.snapshot
                recovered = issued.snapshot.model_dump(by_alias=True, mode="json", exclude_unset=True)
                recovered["qaRunDecisionId"] = str(recorded[0].decision_id)
                _rehash(recovered)
                return ManagerWorkerReviewSnapshot.model_validate(recovered)
            if recover_primary and recorded:
                recovery_reads += 1
                raise PlatformWorkerReviewPending("Operation already completed")
            return issued.snapshot

        async def has_primary_review_receipt(self, reference, worker_run_id, result_id, decision_id):
            assert reference.operation == operation and (worker_run_id, result_id) == (dispatch.worker_run_id, issued.snapshot.worker_result_id)
            nonlocal primary_recovered
            if lost_receipt != "primary_receipt":
                return False
            assert status_reads_after_commit == 0 and len(recorded) == 1 and recorded[0].decision_id == decision_id
            primary_recovered = True
            return True

        async def record_worker_result_review(self, reference, decision):
            assert decision.input_hash == issued.snapshot.input_hash
            recorded.append(decision)
            if recover_primary:
                raise PlatformPermanentError("Decision committed, response lost")
            return decision.decision_id

        async def record_qa_result_review(self, reference, decision):
            assert recover_qa and decision.qa_review_id == issued.snapshot.qa_run_review_id
            recorded.append(decision)
            raise PlatformPermanentError("Decision committed, response lost")

    class Executor:
        async def execute(self, _):
            return WorkerExecutionReceipt(dispatch.worker_run_id, issued.snapshot.worker_result_id)

    async def build(call, snapshot):
        return replace(issued, snapshot=snapshot, decision_id=call.decision_id, request_id=str(call.decision_id))

    async def build_qa(call, snapshot):
        return await build(call, snapshot)

    async with (
        assigned_manager_worker(
            client,
            Platform(),
            None,
            review_reasoning=ManagerWorkerReviewReasoning(gateway),
            build_review_input=build,
            review_max_bytes=issued.max_snapshot_bytes,
            build_qa_review_input=build_qa if recover_qa else None,
        ),
        worker_runtime_worker(client, Executor()),
    ):
        handle = await client.start_workflow(
            flow.PlanExecutionWorkflow.run,
            AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, review[0].assignment_id),
            id=workflow_id_for(issued.snapshot.operation_id),
            task_queue="ai-res-manager",
        )
        assert (await wait_for(handle.result(), 60)).status == "SUCCEEDED"
        history = await handle.fetch_history()
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)
    assert gateway.chat.await_count == 1 and len(recorded) == 1
    markers = [event.marker_recorded_event_attributes for event in history.events if event.HasField("marker_recorded_event_attributes")]
    assert all(marker.marker_name == "core_patch" for marker in markers)
    assert len({marker.workflow_task_completed_event_id for marker in markers}) == len(markers)
    wake_patch = b'{"id":"g03-plan-dispatch-wake-timer-v1","deprecated":false}'
    review_markers = [marker for marker in markers if marker.details["patch-data"].payloads[0].data != wake_patch]
    expected_markers = {None: 1, "qa": 2, "primary": 3, "primary_delayed": 3, "primary_receipt": 2}
    assert len(review_markers) == expected_markers[lost_receipt]
    assert len(markers) - len(review_markers) <= 1
    markers = review_markers
    patch = markers[0].details["patch-data"].payloads[0]
    assert patch.metadata == {"encoding": b"json/plain"}
    assert patch.data == b'{"id":"g03-manager-worker-result-review-v1","deprecated":false}'
    if recover_qa:
        assert markers[1].details["patch-data"].payloads[0].data == b'{"id":"g03-qa-decision-recovery-v1","deprecated":false}'
        assert gateway.chat.await_args.args[0].purpose == "MANAGER_QA_RESULT_REVIEW"
        assert recovery_reads == 2
    if lost_receipt == "primary_receipt":
        assert primary_recovered and recovery_reads == 0 and status_reads_after_commit == 1
        assert recorded[0].outcome == "REQUIRE_REWORK"
    elif recover_primary:
        assert markers[2].details["patch-data"].payloads[0].data == b'{"id":"g03-review-terminal-recheck-v1","deprecated":false}'
        assert recovery_reads == (2 if lost_receipt == "primary_delayed" else 1)
        assert status_reads_after_commit == recovery_reads + 1
    data = history.to_json()
    assert issued.snapshot.review_input.source_result.summary not in data
    assert recorded[0].rationale not in data and "reviewInput" not in data and "inputHash" not in data


@workflow.defn(name="PlanExecutionWorkflow", sandboxed=False)
class _PreReviewPlanWorkflow:
    @workflow.run
    async def run(self, request: AssignedWorkflowInput) -> OperationState:
        reference = flow._bound(request)
        await flow._acknowledge(reference)
        await workflow.execute_activity(
            flow.PLAN_PREPARE,
            reference,
            result_type=OperationState,
            task_queue="ai-res-manager",
            start_to_close_timeout=flow.ACTIVITY_TIMEOUT,
            schedule_to_close_timeout=flow.ACTIVITY_BUDGET,
            retry_policy=flow.ACTIVITY_RETRY,
        )
        return await flow.PlanExecutionWorkflow()._run_assigned_workers(reference)


@pytest.mark.parametrize("legacy_coordination_signal", [False, True])
async def test_new_plan_replays_actual_history_without_review_patch(client, review, reasoning_input, legacy_coordination_signal):
    issued = reasoning_input
    operation = review[0].operation
    executed = []
    dispatch_entered, release_dispatch = Event(), Event()
    dispatch = WorkerDispatch(issued.snapshot.operation_id, issued.snapshot.worker_run_id, uuid4(), uuid4(), uuid4())

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "SUCCEEDED" if executed else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_worker_dispatch(self, _):
            if legacy_coordination_signal:
                dispatch_entered.set()
                await release_dispatch.wait()
            return dispatch

    class Executor:
        async def execute(self, _):
            executed.append(dispatch)
            return WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())

    actions = ManagerActivities(Platform(), None)
    async with (
        Worker(
            client,
            task_queue="ai-res-manager",
            workflows=[_PreReviewPlanWorkflow],
            activities=[actions.acknowledge_start, actions.prepare_plan, actions.read_plan_dispatch],
            max_cached_workflows=0,
        ),
        worker_runtime_worker(client, Executor()),
    ):
        handle = await client.start_workflow(
            _PreReviewPlanWorkflow.run,
            AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, review[0].assignment_id),
            id=workflow_id_for(issued.snapshot.operation_id),
            task_queue="ai-res-manager",
        )
        if legacy_coordination_signal:
            await wait_for(dispatch_entered.wait(), 10)
            await handle.signal(PLAN_COORDINATION_NOTICE_SIGNAL, {"event_id": str(uuid4())})
            release_dispatch.set()
        assert (await wait_for(handle.result(), 25)).status == "SUCCEEDED"
        history = await handle.fetch_history()
    assert not any(event.HasField("marker_recorded_event_attributes") for event in history.events)
    assert any(event.HasField("workflow_execution_signaled_event_attributes") for event in history.events) == legacy_coordination_signal
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)


@workflow.defn(name="PlanExecutionWorkflow", sandboxed=False)
class _IdlePlanTestWorkflow:
    def __init__(self) -> None:
        self.plan = flow.PlanExecutionWorkflow()

    @workflow.signal(name=PLAN_DISPATCH_WAKE_SIGNAL)
    def refresh_dispatch(self, event: PlanDispatchWake) -> None:
        self.plan.refresh_dispatch(event)

    @workflow.run
    async def run(self, request: AssignedWorkflowInput) -> OperationState:
        return await self.plan._run_assigned_workers(flow._bound(request), review_enabled=True)


@pytest.mark.parametrize("mode", ["poll", "wake", "upgrade"])
async def test_real_idle_plan_observes_late_backend_completion_and_replays(client, review, monkeypatch, mode):
    reference = review[0]
    operation = reference.operation
    wake = mode != "poll"
    monkeypatch.setattr(flow, "ACTIVITY_BUDGET", timedelta(seconds=2))
    monkeypatch.setattr(flow, "_CANCELLATION_RECHECK", timedelta(milliseconds=700 if wake else 150))
    completed = False
    dispatch_reads = 0

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "SUCCEEDED" if completed else "RUNNING")

        async def read_worker_dispatch(self, _):
            nonlocal dispatch_reads
            dispatch_reads += 1
            return None

    actions = ManagerActivities(Platform(), None)
    idle_patch = b"g03-plan-idle-status-recheck-v1"
    wake_patch = b"g03-plan-dispatch-wake-timer-v1"

    def patch_tasks(history):
        return {
            key: event.marker_recorded_event_attributes.workflow_task_completed_event_id
            for event in history.events if event.HasField("marker_recorded_event_attributes")
            for key in (idle_patch, wake_patch)
            if key in event.marker_recorded_event_attributes.details["patch-data"].payloads[0].data
        }

    original_patch = workflow.patched

    def upgrade_after_dispatch_wait(patch_id):
        if patch_id == wake_patch.decode() and workflow.now() < workflow.info().start_time + flow.ACTIVITY_BUDGET:
            return False
        return original_patch(patch_id)

    if mode == "upgrade":
        monkeypatch.setattr(workflow, "patched", upgrade_after_dispatch_wait)
    async with Worker(
        client,
        task_queue=flow.MANAGER_TASK_QUEUE,
        workflows=[_IdlePlanTestWorkflow],
        activities=[actions.acknowledge_start, actions.read_plan_dispatch],
        max_cached_workflows=0,
    ):
        handle = await client.start_workflow(
            _IdlePlanTestWorkflow.run,
            AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, reference.assignment_id),
            id=reference.workflow_id,
            task_queue=flow.MANAGER_TASK_QUEUE,
        )
        expected = {idle_patch, wake_patch} if mode == "upgrade" else {idle_patch}
        async with timeout(10):
            while not expected <= patch_tasks(await handle.fetch_history()).keys():
                await sleep(0.05)
        before = dispatch_reads
        completed = True
        if wake:
            await handle.signal(PLAN_DISPATCH_WAKE_SIGNAL, PlanDispatchWake(str(uuid4())))
        assert (await wait_for(handle.result(), 10)).status == "SUCCEEDED"
        assert dispatch_reads == before
        history = await handle.fetch_history()
    if mode == "upgrade":
        tasks = patch_tasks(history)
        assert tasks[idle_patch] < tasks[wake_patch]
    if wake:
        signal_index = next(i for i, event in enumerate(history.events) if event.HasField("workflow_execution_signaled_event_attributes"))
        assert not any(event.HasField("timer_fired_event_attributes") for event in history.events[signal_index + 1:])
    await Replayer(workflows=[_IdlePlanTestWorkflow]).replay_workflow(history)


@pytest.mark.parametrize("terminal", [False, True])
async def test_plan_recovers_committed_result_after_failed_activity_without_worker_or_model_retry(client, review, reasoning_input, terminal):
    """Real Temporal/replay; the Backend receipt and saved Result are explicit test ports, not PostgreSQL evidence."""
    issued = reasoning_input
    operation = review[0].operation
    dispatch = WorkerDispatch(issued.snapshot.operation_id, issued.snapshot.worker_run_id, uuid4(), uuid4(), uuid4())
    committed, recovery_calls, recorded, worker_calls = [], [], [], []
    terminal_seen = False
    gateway = AsyncMock()
    gateway.chat.return_value = response(issued, json.dumps(opinion(issued)))

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "FAILED" if terminal_seen else "SUCCEEDED" if recorded else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_worker_dispatch(self, _):
            nonlocal terminal_seen
            if terminal and recovery_calls:
                terminal_seen = True
                return replace(dispatch, assignment_id=uuid4(), readiness_evaluation_id=uuid4())
            return dispatch

        async def read_worker_result_receipt(self, reference, requested):
            assert reference.operation == operation and requested == dispatch
            recovery_calls.append(requested)
            return "TERMINAL" if terminal else committed[0].worker_result_id

        async def read_worker_result_review(self, _reference, run, result, *, max_bytes):
            assert (run, result) == (dispatch.worker_run_id, committed[0].worker_result_id)
            return issued.snapshot

        async def record_worker_result_review(self, _reference, decision):
            recorded.append(decision)
            return decision.decision_id

    class Executor:
        async def execute(self, requested):
            worker_calls.append(requested)
            if not terminal:
                committed.append(WorkerExecutionReceipt(dispatch.worker_run_id, issued.snapshot.worker_result_id))
            raise PlatformPermanentError("Private source text from a lost completion")

    async def build(call, snapshot):
        return replace(issued, snapshot=snapshot, decision_id=call.decision_id, request_id=str(call.decision_id))

    async with (
        assigned_manager_worker(
            client,
            Platform(),
            None,
            review_reasoning=ManagerWorkerReviewReasoning(gateway),
            build_review_input=build,
            review_max_bytes=issued.max_snapshot_bytes,
        ),
        worker_runtime_worker(client, Executor()),
    ):
        handle = await client.start_workflow(
            flow.PlanExecutionWorkflow.run,
            AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, review[0].assignment_id),
            id=workflow_id_for(issued.snapshot.operation_id),
            task_queue="ai-res-manager",
        )
        assert (await wait_for(handle.result(), 75)).status == ("FAILED" if terminal else "SUCCEEDED")
        history = await handle.fetch_history()
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)
    assert worker_calls == [dispatch] and recovery_calls == [dispatch]
    assert gateway.chat.await_count == len(recorded) == int(not terminal)
    scheduled = [
        event.activity_task_scheduled_event_attributes.activity_type.name
        for event in history.events
        if event.HasField("activity_task_scheduled_event_attributes")
    ]
    assert scheduled.count(flow.WORKER_RUN_ACTIVITY) == 1
    assert scheduled.count(flow.PLAN_RECOVER_RESULT) == 1 and scheduled.count(flow.PLAN_REVIEW_RESULT) == int(not terminal)
    data = history.to_json()
    assert "Private source text" not in data and issued.snapshot.review_input.source_result.summary not in data
    assert "inputHash" not in data and "reviewInput" not in data
    if terminal:
        assert flow._WORKER_TERMINAL_RECEIPT_PATCH.encode() in b"".join(event.SerializeToString() for event in history.events)
    else:
        assert recorded[0].rationale not in data


@pytest.mark.parametrize("case", ["ready", "lost_receipt", "changed_input"])
async def test_real_plan_assesses_assigned_input_once_and_replays_only_refs(client, review, reasoning_input, case):
    operation = review[0].operation
    snapshot = readiness_input(reasoning_input.snapshot.operation_id)
    newer = readiness_input(snapshot.operation_id, version=2)
    reads, writes = [], []
    dispatched = False
    dispatch = WorkerDispatch(snapshot.operation_id, uuid4(), uuid4(), uuid4(), uuid4())
    gateway = AsyncMock()
    gateway.chat.return_value = response(reasoning_input, json.dumps({"outcome": "READY", "evidenceRefs": [str(snapshot.evidence[0].version_id)]}))

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "SUCCEEDED" if dispatched else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_worker_dispatch(self, _):
            # Keep the same digest visible for one more poll after the ambiguous write.
            return dispatch if len(reads) >= {"ready": 3, "lost_receipt": 4, "changed_input": 6}[case] else None

        async def read_worker_readiness_input(self, _, *, max_bytes):
            assert max_bytes == 4096
            selected = newer if case == "changed_input" and len(reads) == 2 else snapshot
            reads.append(selected.input_sha256)
            return selected

        async def record_worker_readiness(self, _, decision, *, input_hash):
            assert input_hash == snapshot.input_sha256
            writes.append(decision)
            if case == "lost_receipt":
                raise PlatformTransientError("Synthetic response lost after acceptance")
            return decision.decision_id

    class Executor:
        async def execute(self, current):
            nonlocal dispatched
            assert current == dispatch
            dispatched = True
            return WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())

    async def route(call, current):
        assert current.input_sha256 == call.input_hash
        return ManagerReadinessModelRoute(reasoning_input.model_profile_id, "test-route", "INTERNAL", reasoning_input.limits, 1024)

    readiness = ManagerReadinessConfig(ManagerReadinessReasoning(gateway), route, 4096)
    async with assigned_manager_worker(client, Platform(), None, readiness=readiness), worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            flow.PlanExecutionWorkflow.run,
            AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, review[0].assignment_id),
            id=workflow_id_for(snapshot.operation_id),
            task_queue="ai-res-manager",
        )
        assert (await wait_for(handle.result(), 55)).status == "SUCCEEDED"
        history = await handle.fetch_history()
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)
    assert gateway.chat.await_count == len(writes) == 1
    raw_history = b"".join(event.SerializeToString() for event in history.events)
    assert snapshot.expected_output.encode() not in raw_history and snapshot.acceptance_criteria[0].encode() not in raw_history
    assert b"g03-plan-assigned-readiness-v1" in raw_history
    scheduled = [event.activity_task_scheduled_event_attributes for event in history.events if event.HasField("activity_task_scheduled_event_attributes")]
    runs = [entry for entry in scheduled if entry.activity_type.name == flow.PLAN_ASSESS_READINESS]
    assert len(runs) == (2 if case == "changed_input" else 1)
    assert all(run.retry_policy.maximum_attempts == 1 for run in runs)


@pytest.mark.parametrize(
    ("status", "legacy"),
    [
        ("PENDING", False),
        ("RESOLVED", False),
        ("UNAVAILABLE", False),
        ("PENDING", True),
    ],
)
async def test_plan_resolves_duplicate_coordination_signal_while_worker_runs_and_replays(client, review, status, legacy):
    operation = review[0].operation
    dispatch = WorkerDispatch(UUID(operation.operation_id), uuid4(), uuid4(), uuid4(), uuid4())
    event, request = uuid4(), uuid4()
    entered, received, release = Event(), Event(), Event()
    resolved = []

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "SUCCEEDED" if release.is_set() else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_worker_dispatch(self, _):
            return dispatch

        async def read_coordination_event(self, reference, requested):
            assert entered.is_set() and not release.is_set()
            assert reference.operation == operation and requested == event
            resolved.append(requested)
            received.set()
            if status == "UNAVAILABLE":
                raise PlatformCoordinationEventUnavailable("Synthetic resource hidden")
            return AssignedCoordinationEvent(event, dispatch.worker_run_id, request, status == "RESOLVED")

    class Executor:
        async def execute(self, _):
            entered.set()
            await release.wait()
            return WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())

    platform = Platform()
    if legacy:
        actions = ManagerActivities(platform, None)
        manager = Worker(
            client,
            task_queue=flow.MANAGER_TASK_QUEUE,
            workflows=[flow.PlanExecutionWorkflow],
            activities=[actions.acknowledge_start, actions.prepare_plan, actions.read_plan_dispatch, actions.resolve_coordination_notice],
            patch_activation_callback=lambda activation: activation.patch_id != flow._COORDINATION_REVIEW_PATCH,
        )
    else:
        manager = assigned_manager_worker(client, platform, None)
    async with manager, worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            flow.PlanExecutionWorkflow.run,
            AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, review[0].assignment_id),
            id=workflow_id_for(dispatch.operation_id),
            task_queue="ai-res-manager",
        )
        await wait_for(entered.wait(), 10)
        await handle.signal(PLAN_COORDINATION_NOTICE_SIGNAL, {"event_id": str(uuid4()), "extra": "ignored"})
        await handle.signal(PLAN_COORDINATION_NOTICE_SIGNAL, {"event_id": str(event)})
        await handle.signal(PLAN_COORDINATION_NOTICE_SIGNAL, {"event_id": str(event)})
        await wait_for(received.wait(), 10)
        release.set()
        assert (await wait_for(handle.result(), 15)).status == "SUCCEEDED"
        history = await handle.fetch_history()
    assert resolved == [event]
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)
    scheduled = [item.activity_task_scheduled_event_attributes for item in history.events if item.HasField("activity_task_scheduled_event_attributes")]
    (worker,) = (entry for entry in scheduled if entry.activity_type.name == flow.WORKER_RUN_ACTIVITY)
    (resolver,) = (entry for entry in scheduled if entry.activity_type.name == flow.PLAN_RESOLVE_COORDINATION)
    assert worker.workflow_task_completed_event_id != resolver.workflow_task_completed_event_id
    if legacy:
        assert all(entry.activity_type.name != flow.PLAN_REVIEW_COORDINATION for entry in scheduled)
        assert flow._COORDINATION_REVIEW_PATCH.encode() not in b"".join(item.SerializeToString() for item in history.events)
    results = [
        payload.data
        for item in history.events
        if item.HasField("activity_task_completed_event_attributes")
        for payload in item.activity_task_completed_event_attributes.result.payloads
    ]
    (receipt,) = (json.loads(raw) for raw in results if b'"event_id"' in raw and b'"source_worker_run_id"' in raw)
    assert receipt == {
        "event_id": str(event),
        "operation_id": operation.operation_id,
        "status": status,
        "source_worker_run_id": None if status == "UNAVAILABLE" else str(dispatch.worker_run_id),
        "coordination_request_id": None if status == "UNAVAILABLE" else str(request),
    }


async def test_plan_resolves_late_coordination_after_unavailable_receipt_without_another_worker(client, review):
    operation = review[0].operation
    dispatch = WorkerDispatch(UUID(operation.operation_id), uuid4(), uuid4(), uuid4(), uuid4())
    event, request = uuid4(), uuid4()
    after_worker, first_read, second_read = Event(), Event(), Event()
    execution_count = 0

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "SUCCEEDED" if second_read.is_set() else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_worker_dispatch(self, _):
            if execution_count == 0:
                return dispatch
            after_worker.set()
            return None

        async def read_coordination_event(self, reference, requested):
            assert after_worker.is_set() and requested == event and reference.operation == operation
            if not first_read.is_set():
                first_read.set()
                raise PlatformCoordinationEventUnavailable("Synthetic temporary scope denial")
            second_read.set()
            return AssignedCoordinationEvent(event, dispatch.worker_run_id, request, False)

    class Executor:
        async def execute(self, _):
            nonlocal execution_count
            execution_count += 1
            return WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())

    async with assigned_manager_worker(client, Platform(), None), worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            flow.PlanExecutionWorkflow.run,
            AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, review[0].assignment_id),
            id=workflow_id_for(dispatch.operation_id),
            task_queue="ai-res-manager",
        )
        await wait_for(after_worker.wait(), 10)
        await handle.signal(PLAN_COORDINATION_NOTICE_SIGNAL, {"event_id": str(event)})
        assert (await wait_for(handle.result(), 85)).status == "SUCCEEDED"
        history = await handle.fetch_history()
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)
    scheduled = [
        action.activity_id
        for item in history.events
        if item.HasField("activity_task_scheduled_event_attributes")
        if (action := item.activity_task_scheduled_event_attributes).activity_type.name == flow.PLAN_RESOLVE_COORDINATION
    ]
    assert scheduled == [f"manager-coordination/{event}/1", f"manager-coordination/{event}/2"]
    assert execution_count == 1


@pytest.mark.parametrize(
    "case",
    [
        "recorded",
        "lost_receipt",
        "changed",
        "invalid",
        "wrong_kind",
        "retry_preflight",
        "handoff",
        "handoff_missing",
        "handoff_disabled",
        "handoff_bad_disposition",
        "handoff_rejected",
        "handoff_rejection_with_disposition",
        "disposition_on_consultation",
    ],
)
async def test_plan_reviews_pending_coordination_once_without_proposal_in_history(client, review, reasoning_input, case):
    operation = review[0].operation
    dispatch = WorkerDispatch(UUID(operation.operation_id), uuid4(), uuid4(), uuid4(), uuid4())
    event, request, decision_id = uuid4(), uuid4(), uuid4()
    entered, release = Event(), Event()
    proposal_canary, rationale_canary = "Synthetic coordination proposal canary", "Synthetic coordination rationale canary"
    handoff = case.startswith("handoff")
    disposition = HandoffSourceDisposition.CANCEL_ON_SUCCESSOR_START
    proposal = {
        "contractVersion": "1.1",
        "coordinationRequestId": str(request),
        "sourceWorkerRunId": str(dispatch.worker_run_id),
        "projectId": operation.project_id,
        "taskId": str(uuid4()),
        "epicId": str(uuid4()),
        "requestType": "HANDOFF" if handoff else "DELEGATED_SUBTASK" if case == "wrong_kind" else "CONSULTATION",
        "purpose": proposal_canary,
        "rationale": "A short request",
        "targetCapability": "API_INTEGRATION",
        "inputRefs": [],
        "expectedOutputSchema": {"schemaId": "fixture", "schemaVersion": "1"},
        "acceptanceCriteria": [{"criterionId": "review", "description": "Review scope", "verificationMethod": "MANAGER_REVIEW"}],
        "requestedAt": "2026-11-28T10:00:00Z",
    }
    record_calls, reads = [], []
    gateway = AsyncMock()
    approvals = {"handoff", "handoff_missing", "handoff_disabled", "handoff_bad_disposition", "wrong_kind", "disposition_on_consultation"}
    outcome = "APPROVE" if case in approvals else "REJECT"
    opinion_fields = {"outcome": "REQUIRE_REWORK" if case == "invalid" else outcome, "rationale": rationale_canary}
    if case in {"handoff", "handoff_disabled", "handoff_rejection_with_disposition", "disposition_on_consultation"}:
        opinion_fields["sourceRunDisposition"] = disposition.value
    if case == "handoff_bad_disposition":
        opinion_fields["sourceRunDisposition"] = "KEEP_RUNNING"
    gateway.chat.return_value = response(reasoning_input, json.dumps(opinion_fields))

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "SUCCEEDED" if release.is_set() else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_worker_dispatch(self, _):
            return dispatch

        async def read_coordination_event(self, _, requested):
            assert requested == event and entered.is_set() and not release.is_set()
            return AssignedCoordinationEvent(event, dispatch.worker_run_id, request, False)

        async def read_coordination_request(self, _, source, request_id, *, max_bytes):
            assert (source, request_id, max_bytes) == (dispatch.worker_run_id, request, 4096)
            reads.append(request_id)
            if case == "retry_preflight" and len(reads) == 1:
                raise PlatformTransientError("Synthetic preflight outage")
            digest = "2" * 64 if case == "changed" and len(reads) > 1 else "1" * 64
            return ManagerCoordinationInput(digest, proposal)

        async def record_coordination_decision(self, _, source, request_id, **data):
            assert not release.is_set()
            assert (source, request_id) == (dispatch.worker_run_id, request)
            expected = {"request_sha256": "1" * 64, "outcome": outcome, "rationale": rationale_canary}
            assert data.pop("source_run_disposition") is (disposition if case == "handoff" else None)
            assert data == expected
            record_calls.append(data)
            if case == "lost_receipt":
                raise PlatformTransientError("Synthetic lost decision response")
            return decision_id

    class Executor:
        async def execute(self, _):
            entered.set()
            # The Manager's preflight retry can outlast the Activity heartbeat deadline.
            while not release.is_set():
                activity.heartbeat()
                await sleep(0.05)
            return WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())

    async def route(call, current):
        assert call.event_id == event and current.purpose == proposal_canary
        model_route = ManagerCoordinationModelRoute(reasoning_input.model_profile_id, "coordination-fixture", "INTERNAL", reasoning_input.limits, 512)
        if (handoff and case != "handoff_disabled") or case == "disposition_on_consultation":
            return replace(model_route, allow_handoff_approval=True)
        return model_route

    config = ManagerCoordinationConfig(ManagerCoordinationReasoning(gateway), route, 4096)
    async with assigned_manager_worker(client, Platform(), None, coordination=config), worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            flow.PlanExecutionWorkflow.run,
            AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, review[0].assignment_id),
            id=workflow_id_for(dispatch.operation_id),
            task_queue="ai-res-manager",
        )
        await wait_for(entered.wait(), 10)
        await handle.signal(PLAN_COORDINATION_NOTICE_SIGNAL, {"event_id": str(event)})
        await handle.signal(PLAN_COORDINATION_NOTICE_SIGNAL, {"event_id": str(event)})
        expected_attempts = 2 if case == "retry_preflight" else 1
        async with timeout(45):
            while True:
                history = await handle.fetch_history()
                scheduled = [
                    item
                    for item in history.events
                    if item.HasField("activity_task_scheduled_event_attributes")
                    and item.activity_task_scheduled_event_attributes.activity_type.name == flow.PLAN_REVIEW_COORDINATION
                ]
                if len(scheduled) == expected_attempts and any(
                    getattr(item, kind).scheduled_event_id == scheduled[-1].event_id
                    for item in history.events
                    for kind in ("activity_task_completed_event_attributes", "activity_task_failed_event_attributes")
                    if item.HasField(kind)
                ):
                    break
                await sleep(0.05)
        release.set()
        assert (await wait_for(handle.result(), 15)).status == "SUCCEEDED"
        history = await handle.fetch_history()
    assert len(reads) == (3 if case == "retry_preflight" else 2) and gateway.chat.await_count == int(case != "changed")
    assert len(record_calls) == int(case in {"recorded", "lost_receipt", "retry_preflight", "handoff", "handoff_rejected"})
    assert len(scheduled) == expected_attempts
    assert all(item.activity_task_scheduled_event_attributes.retry_policy.maximum_attempts == 1 for item in scheduled)
    if case != "changed":
        bound = gateway.chat.await_args.args[0]
        assert bound.request_id == str(event) and bound.purpose == "MANAGER_WORKER_COORDINATION"
        assert bound.require_exact_profile and not bound.allow_transport_retry
        assert (disposition.value in bound.messages[0].content) == (handoff and case != "handoff_disabled")
    history_bytes = b"".join(item.SerializeToString() for item in history.events)
    assert proposal_canary.encode() not in history_bytes and rationale_canary.encode() not in history_bytes
    assert disposition.value.encode() not in history_bytes
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)


@pytest.mark.parametrize(
    "case",
    [
        "recorded",
        "lost_reservation_receipt",
        "lost_assessment_receipt",
        "other_source",
        "waiting_then_ready",
        "transient_read",
        "pre_model_decline",
        "competing_dispatch",
    ],
)
async def test_handoff_readiness_runs_once_during_source_activity(client, review, reasoning_input, case):
    reference = review[0]
    operation = reference.operation
    dispatch = WorkerDispatch(UUID(operation.operation_id), uuid4(), uuid4(), uuid4(), uuid4())
    event_id, request_id, reservation_id, followup_event = uuid4(), uuid4(), uuid4(), uuid4()
    source_id = uuid4() if case == "other_source" else dispatch.worker_run_id
    snapshot = readiness_input(dispatch.operation_id)
    started, assessed, release, repeated_lookup = Event(), Event(), Event(), Event()
    reserved = []
    decisions = []
    reads_after_reservation = []
    routes = []
    expected_reads = {"other_source": 0, "waiting_then_ready": 5, "transient_read": 5, "pre_model_decline": 6}.get(case, 4)
    proposal = {
        "contractVersion": "1.1",
        "coordinationRequestId": str(request_id),
        "sourceWorkerRunId": str(source_id),
        "projectId": operation.project_id,
        "taskId": str(snapshot.task_id),
        "epicId": str(uuid4()),
        "requestType": "HANDOFF",
        "purpose": "Transfer the remaining work",
        "rationale": "A separate route is needed",
        "targetCapability": "API_INTEGRATION",
        "inputRefs": [],
        "expectedOutputSchema": {"schemaId": "fixture", "schemaVersion": "1"},
        "acceptanceCriteria": [{"criterionId": "review", "description": "Review scope", "verificationMethod": "MANAGER_REVIEW"}],
        "requestedAt": "2026-11-28T10:00:00Z",
    }
    coordination_gateway, readiness_gateway = AsyncMock(), AsyncMock()
    coordination_gateway.chat.return_value = response(
        reasoning_input,
        json.dumps(
            {
                "outcome": "APPROVE",
                "rationale": "Synthetic rationale for the transfer",
                "sourceRunDisposition": HandoffSourceDisposition.CANCEL_ON_SUCCESSOR_START.value,
            }
        ),
    )
    readiness_gateway.chat.return_value = response(
        reasoning_input,
        json.dumps(
            {
                "outcome": "READY",
                "evidenceRefs": [str(snapshot.evidence[0].version_id)],
            }
        ),
    )

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "SUCCEEDED" if release.is_set() else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_worker_dispatch(self, _):
            if started.is_set() and case == "competing_dispatch":
                return WorkerDispatch(dispatch.operation_id, uuid4(), uuid4(), uuid4(), uuid4())
            return None if started.is_set() else dispatch

        async def read_coordination_event(self, _, event):
            assert event == event_id or (event == followup_event and reserved)
            return AssignedCoordinationEvent(event, source_id, request_id, bool(reserved))

        async def read_coordination_request(self, _, source, request, *, max_bytes):
            assert (source, request) == (source_id, request_id)
            return ManagerCoordinationInput("1" * 64, proposal)

        async def record_coordination_decision(self, _, source, request, **decision):
            assert (source, request, decision["source_run_disposition"]) == (
                source_id,
                request_id,
                HandoffSourceDisposition.CANCEL_ON_SUCCESSOR_START,
            )
            reserved.append(reservation_id)
            if case == "lost_reservation_receipt":
                raise PlatformTransientError("Synthetic lost reservation receipt")
            return reservation_id

        async def read_worker_readiness_input(self, _, *, max_bytes):
            assert reserved and not release.is_set()
            reads_after_reservation.append(snapshot.input_sha256)
            if len(reads_after_reservation) == 1:
                if case == "waiting_then_ready":
                    return None
                if case == "transient_read":
                    raise PlatformTransientError("Synthetic readiness read outage")
            if len(reads_after_reservation) == expected_reads:
                repeated_lookup.set()
            return snapshot

        async def record_worker_readiness(self, _, decision, *, input_hash):
            assert input_hash == snapshot.input_sha256 and not release.is_set()
            decisions.append(decision.decision_id)
            assessed.set()
            if case == "lost_assessment_receipt":
                raise PlatformTransientError("Synthetic lost assessment receipt")
            return decision.decision_id

    class Executor:
        async def execute(self, current):
            assert current == dispatch
            started.set()
            await release.wait()
            return WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())

    async def coordination_route(call, current):
        return ManagerCoordinationModelRoute(
            reasoning_input.model_profile_id,
            "handoff-fixture",
            "INTERNAL",
            reasoning_input.limits,
            512,
            allow_handoff_approval=True,
        )

    async def readiness_route(call, current):
        assert current.input_sha256 == call.input_hash
        routes.append(call.decision_id)
        if case == "pre_model_decline" and len(routes) == 1:
            raise PlatformTransientError("Synthetic model preflight unavailable")
        return ManagerReadinessModelRoute(reasoning_input.model_profile_id, "readiness-fixture", "INTERNAL", reasoning_input.limits, 1024)

    async with (
        assigned_manager_worker(
            client,
            Platform(),
            None,
            coordination=ManagerCoordinationConfig(ManagerCoordinationReasoning(coordination_gateway), coordination_route, 4096),
            readiness=ManagerReadinessConfig(ManagerReadinessReasoning(readiness_gateway), readiness_route, 4096),
        ),
        worker_runtime_worker(client, Executor()),
    ):
        handle = await client.start_workflow(
            flow.PlanExecutionWorkflow.run,
            AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, reference.assignment_id),
            id=reference.workflow_id,
            task_queue="ai-res-manager",
        )
        try:
            await wait_for(started.wait(), 10)
            await handle.signal(PLAN_COORDINATION_NOTICE_SIGNAL, {"event_id": str(event_id)})
            await handle.signal(PLAN_COORDINATION_NOTICE_SIGNAL, {"event_id": str(event_id)})
            if case == "other_source":
                async with timeout(10):
                    while not reserved:
                        await sleep(0.05)
            else:
                await wait_for(assessed.wait(), 10)
                # A distinct verified notice arrives while the same digest is still visible.
                await handle.signal(PLAN_COORDINATION_NOTICE_SIGNAL, {"event_id": str(followup_event)})
                await wait_for(repeated_lookup.wait(), 10)
        finally:
            release.set()
        assert (await wait_for(handle.result(), 15)).status == "SUCCEEDED"
        history = await handle.fetch_history()
    scheduled = [event.activity_task_scheduled_event_attributes for event in history.events if event.HasField("activity_task_scheduled_event_attributes")]
    assessment = [item for item in scheduled if item.activity_type.name == flow.PLAN_ASSESS_READINESS]
    assert coordination_gateway.chat.await_count == len(reserved) == 1
    assert readiness_gateway.chat.await_count == len(decisions) == int(case != "other_source")
    assert len(assessment) == int(case != "other_source") + int(case == "pre_model_decline")
    assert all(item.retry_policy.maximum_attempts == 1 for item in assessment)
    assert len(reads_after_reservation) == expected_reads
    assert sum(item.activity_type.name == flow.WORKER_RUN_ACTIVITY for item in scheduled) == 1
    raw_history = b"".join(event.SerializeToString() for event in history.events)
    assert snapshot.expected_output.encode() not in raw_history and proposal["rationale"].encode() not in raw_history
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)


@pytest.mark.parametrize(
    ("ready", "cancel_source", "recover", "legacy", "timer_case"),
    [(True, False, False, False, None), (False, False, False, False, None), (True, True, False, False, None),
     (True, False, True, False, None), (False, False, True, True, None),
     (True, False, False, False, "interrupt"), (True, False, False, False, "legacy")],
    ids=["ready", "waiting", "cancel", "recover-after-timeout", "replay-before-recovery-patch",
         "interrupt-coordination-timer", "replay-before-timer-patch"],
)
async def test_active_handoff_wake_reads_exact_successor_and_replays(client, ready, cancel_source, recover, legacy, timer_case):
    operation_id = uuid4()
    operation = flow.OperationRef(str(operation_id), str(uuid4()), str(uuid4()))
    source = WorkerDispatch(operation_id, uuid4(), uuid4(), uuid4(), uuid4())
    successor = WorkerDispatch(operation_id, uuid4(), uuid4(), uuid4(), uuid4())
    wake, notice = uuid4(), uuid4()
    source_started, successor_started, looked_up, release = Event(), Event(), Event(), Event()
    source_stopped = Event()
    lookups = []

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "SUCCEEDED" if release.is_set() else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_coordination_event(self, _, requested):
            assert requested == notice and source_started.is_set()
            raise PlatformCoordinationEventUnavailable("Synthetic unrelated coordination retry")

        async def read_worker_dispatch(self, _, *, wake_event_id=None, source_worker_run_id=None):
            if not source_started.is_set():
                assert (wake_event_id, source_worker_run_id) == (None, None)
                return source
            assert (wake_event_id, source_worker_run_id) == (wake, source.worker_run_id)
            lookups.append((wake_event_id, source_worker_run_id))
            if recover and not activity.info().activity_id.endswith("/2"):
                raise PlatformTransientError("Fixture outage throughout the first Activity window")
            looked_up.set()
            return successor if ready else None

    class Executor:
        async def execute(self, dispatch):
            if dispatch == source:
                source_started.set()
                try:
                    while not release.is_set():
                        if cancel_source or recover or timer_case:
                            activity.heartbeat()
                        await sleep(0.05)
                finally:
                    source_stopped.set()
            else:
                assert dispatch == successor and not release.is_set()
                successor_started.set()
                if cancel_source:
                    await release.wait()
            return WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())

    platform = Platform()
    if legacy or timer_case == "legacy":
        disabled_patch = flow._ACTIVE_HANDOFF_RETRY_PATCH if legacy else flow._ACTIVE_COORDINATION_TIMER_PATCH
        actions = ManagerActivities(platform, None)
        manager = Worker(
            client,
            task_queue=flow.MANAGER_TASK_QUEUE,
            workflows=[flow.PlanExecutionWorkflow],
            activities=[actions.acknowledge_start, actions.prepare_plan, actions.read_plan_dispatch, actions.resolve_coordination_notice],
            patch_activation_callback=lambda activation: activation.patch_id != disabled_patch,
        )
    else:
        manager = assigned_manager_worker(client, platform, None)
    async with manager, worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            flow.PlanExecutionWorkflow.run,
            AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, str(uuid4())),
            id=workflow_id_for(operation_id),
            task_queue="ai-res-manager",
        )
        try:
            await wait_for(source_started.wait(), 10)
            if timer_case:
                await handle.signal(PLAN_COORDINATION_NOTICE_SIGNAL, {"event_id": str(notice)})
                async with timeout(10):
                    while not any(event.HasField("timer_started_event_attributes") for event in (await handle.fetch_history()).events):
                        await sleep(0.05)
            await handle.signal(PLAN_DISPATCH_WAKE_SIGNAL, PlanDispatchWake(str(wake)))
            await handle.signal(PLAN_DISPATCH_WAKE_SIGNAL, PlanDispatchWake(str(wake)))
            if legacy:
                async def wait_for_failed_read():
                    while True:
                        events = (await handle.fetch_history()).events
                        read_ids = {
                            event.event_id for event in events
                            if event.activity_task_scheduled_event_attributes.activity_id.startswith(flow.ACTIVE_HANDOFF_LOOKUP_PREFIX)
                        }
                        if any(
                            event.activity_task_timed_out_event_attributes.scheduled_event_id in read_ids
                            or event.activity_task_failed_event_attributes.scheduled_event_id in read_ids
                            for event in events
                        ):
                            return
                        await sleep(0.1)

                await wait_for(wait_for_failed_read(), 45)
            else:
                await wait_for(looked_up.wait(), 45 if recover or timer_case == "legacy" else 10)
            if ready:
                await wait_for(successor_started.wait(), 10)
            if cancel_source:
                cancellation = PlanHandoffCancellation(str(uuid4()), str(source.assignment_id), str(source.worker_run_id))
                await handle.signal(PLAN_HANDOFF_CANCEL_SIGNAL, replace(cancellation, source_worker_run_id=str(successor.worker_run_id)))
                await handle.signal(PLAN_HANDOFF_CANCEL_SIGNAL, replace(cancellation, source_dispatch_id=str(successor.assignment_id)))
                await handle.signal(PLAN_HANDOFF_CANCEL_SIGNAL, cancellation)
                await handle.signal(PLAN_HANDOFF_CANCEL_SIGNAL, cancellation)
                await wait_for(source_stopped.wait(), 15)
        finally:
            release.set()
        assert (await wait_for(handle.result(), 15)).status == "SUCCEEDED"
        history = await handle.fetch_history()
    assert lookups and set(lookups) == {(wake, source.worker_run_id)}
    assert len(lookups) > 1 if recover else len(lookups) == 1
    scheduled = [event.activity_task_scheduled_event_attributes for event in history.events if event.HasField("activity_task_scheduled_event_attributes")]
    lookup = f"{flow.ACTIVE_HANDOFF_LOOKUP_PREFIX}{wake}/{source.worker_run_id}"
    assert [item.activity_id for item in scheduled if item.activity_id.startswith(flow.ACTIVE_HANDOFF_LOOKUP_PREFIX)] == (
        [lookup, lookup + "/2"] if recover and not legacy else [lookup]
    )
    assert [item.activity_id for item in scheduled if item.activity_type.name == flow.WORKER_RUN_ACTIVITY] == (
        [f"worker-run-{source.worker_run_id}", f"worker-run-{successor.worker_run_id}"] if ready else [f"worker-run-{source.worker_run_id}"]
    )
    if timer_case:
        events = history.events
        scheduled_lookup = next(
            event.event_id for event in events
            if event.activity_task_scheduled_event_attributes.activity_id == lookup
        )
        (timer,) = (event for event in events if event.HasField("timer_started_event_attributes"))
        assert timer.event_id < scheduled_lookup
        assert not any(event.HasField("timer_canceled_event_attributes") for event in events)
        firing = [event.event_id for event in events if event.timer_fired_event_attributes.started_event_id == timer.event_id]
        assert timer.timer_started_event_attributes.start_to_fire_timeout.ToTimedelta() == flow._CANCELLATION_RECHECK
        if timer_case == "legacy":
            assert firing and firing[0] < scheduled_lookup
        else:
            assert not firing or scheduled_lookup < firing[0]
        actions = [item.workflow_task_completed_event_id for item in scheduled] + [timer.timer_started_event_attributes.workflow_task_completed_event_id]
        assert len(set(actions)) == len(actions)
        markers = [
            event.marker_recorded_event_attributes.workflow_task_completed_event_id
            for event in events if event.HasField("marker_recorded_event_attributes")
        ]
        assert len(set(markers)) == len(markers)
    scheduled_source = next(event.event_id for event in history.events
                            if event.activity_task_scheduled_event_attributes.activity_id == f"worker-run-{source.worker_run_id}")
    requested = [event for event in history.events if event.HasField("activity_task_cancel_requested_event_attributes")]
    cancelled = [event for event in history.events if event.HasField("activity_task_canceled_event_attributes")]
    if cancel_source:
        request, = requested
        outcome, = cancelled
        observed = outcome.activity_task_canceled_event_attributes
        assert request.activity_task_cancel_requested_event_attributes.scheduled_event_id == scheduled_source
        assert observed.scheduled_event_id == scheduled_source and observed.started_event_id > scheduled_source
        assert observed.latest_cancel_requested_event_id == request.event_id
    else:
        assert requested == cancelled == []
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)


@pytest.mark.parametrize("wake_order", ["before-failure", "after-failure", "legacy", "source-stop", "coordination-stop"])
async def test_active_handoff_reopens_after_successor_failure_and_replays(client, wake_order):
    operation_id = uuid4()
    operation = flow.OperationRef(str(operation_id), str(uuid4()), str(uuid4()))
    source, rejected, replacement = (WorkerDispatch(operation_id, uuid4(), uuid4(), uuid4(), uuid4()) for _ in range(3))
    first_wake, second_wake, notice, request = (uuid4() for _ in range(4))
    source_started, first_started, finish_first, replacement_started, release = (Event() for _ in range(5))
    second_lookup, finish_lookup, source_stopped = Event(), Event(), Event()

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "SUCCEEDED" if release.is_set() else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_coordination_event(self, _, event_id):
            assert wake_order == "coordination-stop" and event_id == notice
            second_lookup.set()
            await finish_lookup.wait()
            return AssignedCoordinationEvent(event_id, source.worker_run_id, request, False)

        async def read_worker_dispatch(self, _, *, wake_event_id=None, source_worker_run_id=None):
            if not source_started.is_set():
                assert (wake_event_id, source_worker_run_id) == (None, None)
                return source
            assert source_worker_run_id == source.worker_run_id
            if wake_order == "source-stop" and wake_event_id == second_wake:
                second_lookup.set()
                await finish_lookup.wait()
            return {first_wake: rejected, second_wake: replacement}[wake_event_id]

    class Executor:
        async def execute(self, dispatch):
            assert not release.is_set()
            if dispatch == source:
                source_started.set()
                try:
                    while not release.is_set():
                        activity.heartbeat()
                        await sleep(0.05)
                finally:
                    source_stopped.set()
            elif dispatch == rejected:
                first_started.set()
                await finish_first.wait()
                raise PlatformPermanentError("Fixture refused the assigned start")
            else:
                assert dispatch == replacement and finish_first.is_set()
                replacement_started.set()
            return WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())

    platform = Platform()
    if wake_order == "legacy":
        actions = ManagerActivities(platform, None)
        manager = Worker(
            client,
            task_queue=flow.MANAGER_TASK_QUEUE,
            workflows=[flow.PlanExecutionWorkflow],
            activities=[actions.acknowledge_start, actions.prepare_plan, actions.read_plan_dispatch],
            patch_activation_callback=lambda activation: activation.patch_id != flow._HANDOFF_SUCCESSOR_RECOVERY_PATCH,
        )
    else:
        manager = assigned_manager_worker(client, platform, None)

    rejected_activity_id = f"worker-run-{rejected.worker_run_id}"
    async with manager, worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            flow.PlanExecutionWorkflow.run,
            AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, str(uuid4())),
            id=workflow_id_for(operation_id),
            task_queue=flow.MANAGER_TASK_QUEUE,
        )
        try:
            await wait_for(source_started.wait(), 10)
            await handle.signal(PLAN_DISPATCH_WAKE_SIGNAL, PlanDispatchWake(str(first_wake)))
            await wait_for(first_started.wait(), 10)
            if wake_order == "before-failure":
                await handle.signal(PLAN_DISPATCH_WAKE_SIGNAL, PlanDispatchWake(str(second_wake)))
                await handle.signal(PLAN_DISPATCH_WAKE_SIGNAL, PlanDispatchWake(str(second_wake)))
            finish_first.set()
            async with timeout(10):
                while True:
                    events = (await handle.fetch_history()).events
                    rejected_ids = {
                        event.event_id for event in events
                        if event.activity_task_scheduled_event_attributes.activity_id == rejected_activity_id
                    }
                    if any(event.activity_task_failed_event_attributes.scheduled_event_id in rejected_ids for event in events):
                        break
                    await sleep(0.05)
            if wake_order == "coordination-stop":
                await handle.signal(PLAN_COORDINATION_NOTICE_SIGNAL, {"event_id": str(notice)})
            elif wake_order != "before-failure":
                await handle.signal(PLAN_DISPATCH_WAKE_SIGNAL, PlanDispatchWake(str(second_wake)))
            if wake_order in {"source-stop", "coordination-stop"}:
                await wait_for(second_lookup.wait(), 10)
                cancellation = PlanHandoffCancellation(str(uuid4()), str(source.assignment_id), str(source.worker_run_id))
                await handle.signal(PLAN_HANDOFF_CANCEL_SIGNAL, cancellation)
                await wait_for(source_stopped.wait(), 15)
            elif wake_order != "legacy":
                await wait_for(replacement_started.wait(), 10)
        finally:
            finish_first.set()
            release.set()
            finish_lookup.set()
        assert (await wait_for(handle.result(), 15)).status == "SUCCEEDED"
        history = await handle.fetch_history()

    events = history.events
    scheduled = [item for item in events if item.HasField("activity_task_scheduled_event_attributes")]
    by_activity_id = {item.activity_task_scheduled_event_attributes.activity_id: item for item in scheduled}
    failed = next(item for item in events if item.activity_task_failed_event_attributes.scheduled_event_id == by_activity_id[rejected_activity_id].event_id)
    lookups = [
        item for item in scheduled
        if item.activity_task_scheduled_event_attributes.activity_id.startswith(flow.ACTIVE_HANDOFF_LOOKUP_PREFIX)
    ]
    expected_wakes = [first_wake] if wake_order in {"legacy", "coordination-stop"} else [first_wake, second_wake]
    assert [item.activity_task_scheduled_event_attributes.activity_id for item in lookups] == [
        f"{flow.ACTIVE_HANDOFF_LOOKUP_PREFIX}{wake}/{source.worker_run_id}" for wake in expected_wakes
    ]
    if wake_order in {"legacy", "source-stop", "coordination-stop"}:
        assert f"worker-run-{replacement.worker_run_id}" not in by_activity_id
    else:
        assert failed.event_id < lookups[-1].event_id < by_activity_id[f"worker-run-{replacement.worker_run_id}"].event_id
    cancelled = [
        item.activity_task_cancel_requested_event_attributes
        for item in events if item.HasField("activity_task_cancel_requested_event_attributes")
    ]
    if wake_order == "coordination-stop":
        assert f"manager-coordination/{notice}/1" in by_activity_id
        assert all(item.activity_task_scheduled_event_attributes.activity_type.name != flow.PLAN_REVIEW_COORDINATION for item in scheduled)
    if wake_order in {"source-stop", "coordination-stop"}:
        (cancel,) = cancelled
        assert cancel.scheduled_event_id == by_activity_id[f"worker-run-{source.worker_run_id}"].event_id
    else:
        assert cancelled == []
    action_tasks = [item.activity_task_scheduled_event_attributes.workflow_task_completed_event_id for item in scheduled]
    action_tasks.extend(cancel.workflow_task_completed_event_id for cancel in cancelled)
    marker_tasks = [
        item.marker_recorded_event_attributes.workflow_task_completed_event_id
        for item in events if item.HasField("marker_recorded_event_attributes")
    ]
    assert len(set(action_tasks)) == len(action_tasks)
    assert len(set(marker_tasks)) == len(marker_tasks)
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)
