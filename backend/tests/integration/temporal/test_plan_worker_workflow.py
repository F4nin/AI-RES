"""Replay the real Plan workflow and its references-only Worker Activity with test platform ports."""

from asyncio import Event, create_task, sleep, timeout, wait_for
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from temporalio.client import Client
from temporalio.exceptions import ApplicationError
from temporalio.worker import Replayer

from ai_res.orchestration import manager_workflows
from ai_res.orchestration.contracts import (
    CANCEL_SIGNAL,
    PLAN_DISPATCH_WAKE_SIGNAL,
    PLAN_WORKFLOW_CONTRACT_VERSION,
    AssignedWorkflowInput,
    OperationRef,
    OperationState,
    PlanDispatchWake,
    workflow_id_for,
)
from ai_res.orchestration.manager_workflows import PlanExecutionWorkflow
from ai_res.orchestration.worker_execution import WorkerDispatch, WorkerExecutionReceipt
from ai_res.orchestration.workers import worker_runtime_worker
from ai_res.runtime.manager_activities import assigned_manager_worker


@pytest.mark.parametrize("major", [1, PLAN_WORKFLOW_CONTRACT_VERSION])
async def test_real_plan_selects_prepared_worker_only_for_v2_and_replays(client: Client, major: int):
    operation_id = uuid4()
    request = AssignedWorkflowInput(major, OperationRef(str(operation_id), str(uuid4()), str(uuid4())), str(uuid4()))
    dispatch = WorkerDispatch(operation_id, uuid4(), uuid4(), uuid4(), uuid4())
    prepared = Event()
    reads = []
    executed = []

    class Platform:
        async def acknowledge_manager_start(self, reference):
            return OperationState(str(operation_id), "SUCCEEDED" if executed else "RUNNING")

        async def prepare_plan_tasks(self, reference):
            prepared.set()
            return OperationState(str(operation_id), "WAITING_FOR_DEPENDENCY")

        async def read_worker_dispatch(self, reference):
            reads.append(reference)
            return dispatch

        async def confirm_cancellation(self, reference):
            return OperationState(str(operation_id), "CANCELLED")

    class Executor:
        async def execute(self, request):
            executed.append(request)
            return WorkerExecutionReceipt(request.worker_run_id, uuid4())

    async with assigned_manager_worker(client, Platform(), None), worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            PlanExecutionWorkflow.run, request, id=workflow_id_for(operation_id), task_queue="ai-res-manager",
        )
        await wait_for(prepared.wait(), 10)
        if major == 1:
            await handle.signal(CANCEL_SIGNAL)
        result = await wait_for(handle.result(), 15)
        history = await handle.fetch_history()

    await Replayer(workflows=[PlanExecutionWorkflow]).replay_workflow(history)
    if major == 1:
        assert result.status == "CANCELLED" and not executed and not reads
    else:
        assert result.status == "SUCCEEDED" and executed == [dispatch]
        assert len(reads) == 1 and UUID(reads[0].workflow_run_id) == UUID(handle.first_execution_run_id)


async def test_plan_confirms_cancellation_if_operation_changes_during_dispatch_read(client: Client):
    from ai_res.orchestration.platform_port import PlatformPermanentError

    operation_id = uuid4()
    request = AssignedWorkflowInput(
        PLAN_WORKFLOW_CONTRACT_VERSION, OperationRef(str(operation_id), str(uuid4()), str(uuid4())), str(uuid4()),
    )
    cancellation_requested = False
    confirmations = []

    class Platform:
        async def acknowledge_manager_start(self, reference):
            return OperationState(str(operation_id), "CANCEL_REQUESTED" if cancellation_requested else "RUNNING")

        async def prepare_plan_tasks(self, reference):
            return OperationState(str(operation_id), "WAITING_FOR_DEPENDENCY")

        async def read_worker_dispatch(self, reference):
            nonlocal cancellation_requested
            cancellation_requested = True
            raise PlatformPermanentError("Platform control rejected the request")

        async def confirm_cancellation(self, reference):
            confirmations.append(reference)
            return OperationState(str(operation_id), "CANCELLED")

    async with assigned_manager_worker(client, Platform(), None):
        handle = await client.start_workflow(
            PlanExecutionWorkflow.run, request, id=workflow_id_for(operation_id), task_queue="ai-res-manager",
        )
        result = await wait_for(handle.result(), 15)
        history = await handle.fetch_history()

    assert result.status == "CANCELLED" and len(confirmations) == 1
    assert [e.activity_task_scheduled_event_attributes.activity_type.name for e in history.events
            if e.HasField("activity_task_scheduled_event_attributes")].count("execute_worker_run") == 0
    await Replayer(workflows=[PlanExecutionWorkflow]).replay_workflow(history)


async def test_dispatch_wake_invalidates_only_the_named_candidate_and_replays(client: Client):
    operation_id = uuid4()
    request = AssignedWorkflowInput(
        PLAN_WORKFLOW_CONTRACT_VERSION, OperationRef(str(operation_id), str(uuid4()), str(uuid4())), str(uuid4()),
    )
    stale = WorkerDispatch(operation_id, uuid4(), uuid4(), uuid4(), uuid4())
    fresh = WorkerDispatch(operation_id, uuid4(), uuid4(), uuid4(), uuid4())
    reading, release_stale = Event(), Event()
    reads = []
    executed = []

    class Platform:
        async def acknowledge_manager_start(self, reference):
            return OperationState(str(operation_id), "SUCCEEDED" if executed else "RUNNING")

        async def prepare_plan_tasks(self, reference):
            return OperationState(str(operation_id), "WAITING_FOR_DEPENDENCY")

        async def read_worker_dispatch(self, reference):
            reads.append(reference)
            if len(reads) == 1:
                reading.set()
                await release_stale.wait()
                return stale
            return fresh

    class Executor:
        async def execute(self, dispatch):
            executed.append(dispatch)
            return WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())

    async with assigned_manager_worker(client, Platform(), None), worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            PlanExecutionWorkflow.run, request, id=workflow_id_for(operation_id), task_queue="ai-res-manager",
        )
        await wait_for(reading.wait(), 10)
        wake = PlanDispatchWake(str(uuid4()), str(stale.assignment_id))
        await handle.signal(PLAN_DISPATCH_WAKE_SIGNAL, wake)
        await handle.signal(PLAN_DISPATCH_WAKE_SIGNAL, wake)
        release_stale.set()
        assert (await wait_for(handle.result(), 15)).status == "SUCCEEDED"
        history = await handle.fetch_history()

    assert len(reads) == 2 and executed == [fresh]
    await Replayer(workflows=[PlanExecutionWorkflow]).replay_workflow(history)


@pytest.mark.parametrize("cancel", [False, True])
async def test_idle_dispatch_timer_wakes_without_waiting_for_fire_and_replays(client: Client, cancel: bool):
    operation_id = uuid4()
    request = AssignedWorkflowInput(
        PLAN_WORKFLOW_CONTRACT_VERSION, OperationRef(str(operation_id), str(uuid4()), str(uuid4())), str(uuid4()),
    )
    dispatch = WorkerDispatch(operation_id, uuid4(), uuid4(), uuid4(), uuid4())
    published = False
    reads, executed = [], []

    class Platform:
        async def acknowledge_manager_start(self, reference):
            return OperationState(str(operation_id), "SUCCEEDED" if executed else "WAITING_FOR_DEPENDENCY")

        async def prepare_plan_tasks(self, reference):
            return OperationState(str(operation_id), "WAITING_FOR_DEPENDENCY")

        async def read_worker_dispatch(self, reference):
            reads.append(reference)
            return dispatch if published else None

        async def confirm_cancellation(self, reference):
            return OperationState(str(operation_id), "CANCELLED")

    class Executor:
        async def execute(self, assigned):
            executed.append(assigned)
            return WorkerExecutionReceipt(assigned.worker_run_id, uuid4())

    async with assigned_manager_worker(client, Platform(), None), worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            PlanExecutionWorkflow.run, request, id=workflow_id_for(operation_id), task_queue="ai-res-manager",
        )
        async with timeout(10):
            while not any(event.HasField("timer_started_event_attributes") for event in (await handle.fetch_history()).events):
                await sleep(0.05)
        if cancel:
            await handle.signal(CANCEL_SIGNAL)
        else:
            published = True
            await handle.signal(PLAN_DISPATCH_WAKE_SIGNAL, PlanDispatchWake(str(uuid4())))
        result = await wait_for(handle.result(), 10)
        history = await handle.fetch_history()

    assert result.status == ("CANCELLED" if cancel else "SUCCEEDED")
    assert len(reads) == (1 if cancel else 2) and executed == ([] if cancel else [dispatch])
    assert any(
        event.HasField("marker_recorded_event_attributes")
        and b"g03-plan-dispatch-wake-timer-v1" in event.marker_recorded_event_attributes.details["patch-data"].payloads[0].data
        for event in history.events
    )
    assert not any(event.HasField("timer_fired_event_attributes") or event.HasField("timer_canceled_event_attributes") for event in history.events)
    await Replayer(workflows=[PlanExecutionWorkflow]).replay_workflow(history)


async def test_failed_worker_activity_accepts_only_replacement_dispatch_and_replays(client: Client):
    operation_id, run_id, grant_id = uuid4(), uuid4(), uuid4()
    request = AssignedWorkflowInput(
        PLAN_WORKFLOW_CONTRACT_VERSION, OperationRef(str(operation_id), str(uuid4()), str(uuid4())), str(uuid4()),
    )
    expired = WorkerDispatch(operation_id, run_id, uuid4(), uuid4(), grant_id)
    refreshed = WorkerDispatch(operation_id, run_id, uuid4(), uuid4(), grant_id)
    wrong_grant = WorkerDispatch(operation_id, run_id, uuid4(), uuid4(), uuid4())
    rejected = (expired, wrong_grant)
    ready_to_return = {dispatch: Event() for dispatch in rejected}
    allow_return = {dispatch: Event() for dispatch in rejected}
    dispatches = iter(((expired, False), (expired, True), (wrong_grant, True), (refreshed, False)))
    executed = []

    class Platform:
        async def acknowledge_manager_start(self, reference):
            return OperationState(str(operation_id), "SUCCEEDED" if refreshed in executed else "RUNNING")

        async def prepare_plan_tasks(self, reference):
            return OperationState(str(operation_id), "WAITING_FOR_DEPENDENCY")

        async def read_worker_dispatch(self, reference):
            dispatch, wait_for_wake = next(dispatches)
            if wait_for_wake:
                ready_to_return[dispatch].set()
                await allow_return[dispatch].wait()
            return dispatch

        async def read_worker_result_receipt(self, reference, dispatch):
            assert dispatch == expired
            return None

    class Executor:
        async def execute(self, dispatch):
            executed.append(dispatch)
            if dispatch == expired:
                raise ApplicationError("Worker input unavailable", non_retryable=True)
            return WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())

    async with assigned_manager_worker(client, Platform(), None), worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            PlanExecutionWorkflow.run, request, id=workflow_id_for(operation_id), task_queue="ai-res-manager",
        )
        for dispatch in rejected:
            await wait_for(ready_to_return[dispatch].wait(), 10)
            await handle.signal(PLAN_DISPATCH_WAKE_SIGNAL, PlanDispatchWake(str(uuid4())))
            allow_return[dispatch].set()
        assert (await wait_for(handle.result(), 25)).status == "SUCCEEDED"
        history = await handle.fetch_history()

    assert executed == [expired, refreshed]
    await Replayer(workflows=[PlanExecutionWorkflow]).replay_workflow(history)


async def test_idle_plan_wakes_and_reads_without_an_extra_timer(monkeypatch):
    operation_id = uuid4()
    reference = manager_workflows.BoundWorkflowCall(
        OperationRef(str(operation_id), str(uuid4()), str(uuid4())), str(uuid4()), workflow_id_for(operation_id), str(uuid4()),
    )
    dispatch = WorkerDispatch(operation_id, uuid4(), uuid4(), uuid4(), uuid4())
    plan = PlanExecutionWorkflow()
    idle, signal = Event(), Event()
    actions = []
    first_timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    deadline = first_timestamp + manager_workflows.ACTIVITY_BUDGET
    observed_time = iter((first_timestamp, deadline, deadline, deadline))

    async def acknowledge(_reference):
        return OperationState(str(operation_id), "SUCCEEDED" if manager_workflows.WORKER_RUN_ACTIVITY in actions else "RUNNING")

    async def wait_for_wake(predicate):
        idle.set()
        assert not predicate()
        await signal.wait()
        assert predicate()

    async def activity(action, *_args, **_kwargs):
        actions.append(action)
        if action == manager_workflows.PLAN_READ_DISPATCH:
            return manager_workflows.PlanDispatchLookup(str(operation_id), dispatch)
        return WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())

    def start_activity(action, *args, **kwargs):
        return create_task(activity(action, *args, **kwargs))

    async def unexpected_timer(*_args, **_kwargs):
        pytest.fail("Waking an idle plan must read without a Timer command")

    monkeypatch.setattr(manager_workflows, "_acknowledge", acknowledge)
    monkeypatch.setattr(manager_workflows.workflow, "now", lambda: next(observed_time) + timedelta(microseconds=1))
    monkeypatch.setattr(manager_workflows.workflow, "wait_condition", wait_for_wake)
    monkeypatch.setattr(manager_workflows.workflow, "execute_activity", activity)
    monkeypatch.setattr(manager_workflows.workflow, "start_activity", start_activity)
    monkeypatch.setattr(manager_workflows.workflow, "sleep", unexpected_timer)
    task = create_task(plan._run_assigned_workers(reference))
    try:
        await wait_for(idle.wait(), 2)
        assert actions == []
        plan.refresh_dispatch(PlanDispatchWake(str(uuid4())))
        signal.set()
        assert (await wait_for(task, 2)).status == "SUCCEEDED"
    finally:
        if not task.done():
            task.cancel()
    assert actions == [manager_workflows.PLAN_READ_DISPATCH, manager_workflows.WORKER_RUN_ACTIVITY]
