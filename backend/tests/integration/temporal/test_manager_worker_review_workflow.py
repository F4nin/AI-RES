"""Real Temporal records only bound review references and preserves pre-patch replay."""

import json
from asyncio import wait_for
from dataclasses import replace
from unittest.mock import AsyncMock
from uuid import uuid4

from temporalio import workflow
from temporalio.worker import Replayer, Worker

from ai_res.orchestration import manager_workflows as flow
from ai_res.orchestration.contracts import PLAN_WORKFLOW_CONTRACT_VERSION, AssignedWorkflowInput, OperationState, workflow_id_for
from ai_res.orchestration.platform_port import PlatformPermanentError
from ai_res.orchestration.worker_execution import WorkerDispatch, WorkerExecutionReceipt
from ai_res.orchestration.workers import worker_runtime_worker
from ai_res.runtime.manager_activities import assigned_manager_worker
from ai_res.runtime.manager_worker_review_reasoning import ManagerWorkerReviewReasoning
from tests.unit.test_manager_worker_review_reasoning import opinion, response
from tests.unit.test_manager_worker_review_reasoning import reasoning_input as reasoning_input
from tests.unit.test_manager_worker_review_reasoning import review as review


async def test_real_plan_reviews_actual_result_and_replays_refs_only(client, review, reasoning_input):
    issued = reasoning_input
    operation = review[0].operation
    dispatch = WorkerDispatch(issued.snapshot.operation_id, issued.snapshot.worker_run_id, uuid4(), uuid4(), uuid4())
    recorded = []
    gateway = AsyncMock()
    gateway.chat.return_value = response(issued, json.dumps(opinion(issued)))

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "SUCCEEDED" if recorded else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_worker_dispatch(self, _):
            return dispatch

        async def read_worker_result_review(self, reference, worker_run_id, result_id, *, max_bytes):
            assert reference.operation == operation and (worker_run_id, result_id) == (dispatch.worker_run_id, issued.snapshot.worker_result_id)
            assert max_bytes == issued.max_snapshot_bytes
            return issued.snapshot

        async def record_worker_result_review(self, reference, decision):
            assert decision.input_hash == issued.snapshot.input_hash
            recorded.append(decision)
            return decision.decision_id

    class Executor:
        async def execute(self, _):
            return WorkerExecutionReceipt(dispatch.worker_run_id, issued.snapshot.worker_result_id)

    async def build(call, snapshot):
        return replace(issued, snapshot=snapshot, decision_id=call.decision_id, request_id=str(call.decision_id))

    async with assigned_manager_worker(
        client, Platform(), None, review_reasoning=ManagerWorkerReviewReasoning(gateway),
        build_review_input=build, review_max_bytes=issued.max_snapshot_bytes,
    ), worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            flow.PlanExecutionWorkflow.run, AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, review[0].assignment_id),
            id=workflow_id_for(issued.snapshot.operation_id), task_queue="ai-res-manager",
        )
        assert (await wait_for(handle.result(), 45)).status == "SUCCEEDED"
        history = await handle.fetch_history()
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)
    assert gateway.chat.await_count == 1 and len(recorded) == 1
    markers = [event.marker_recorded_event_attributes for event in history.events if event.HasField("marker_recorded_event_attributes")]
    assert len(markers) == 1 and markers[0].marker_name == "core_patch"
    patch = markers[0].details["patch-data"].payloads[0]
    assert patch.metadata == {"encoding": b"json/plain"}
    assert patch.data == b'{"id":"g03-manager-worker-result-review-v1","deprecated":false}'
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
            flow.PLAN_PREPARE, reference, result_type=OperationState, task_queue="ai-res-manager",
            start_to_close_timeout=flow.ACTIVITY_TIMEOUT, schedule_to_close_timeout=flow.ACTIVITY_BUDGET, retry_policy=flow.ACTIVITY_RETRY,
        )
        return await flow.PlanExecutionWorkflow()._run_assigned_workers(reference)


async def test_new_plan_replays_actual_history_without_review_patch(client, review, reasoning_input):
    issued = reasoning_input
    operation = review[0].operation
    executed = []
    dispatch = WorkerDispatch(issued.snapshot.operation_id, issued.snapshot.worker_run_id, uuid4(), uuid4(), uuid4())

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "SUCCEEDED" if executed else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_worker_dispatch(self, _):
            return dispatch

    class Executor:
        async def execute(self, _):
            executed.append(dispatch)
            return WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())

    from ai_res.runtime.manager_activities import ManagerActivities

    actions = ManagerActivities(Platform(), None)
    async with Worker(client, task_queue="ai-res-manager", workflows=[_PreReviewPlanWorkflow],
                      activities=[actions.acknowledge_start, actions.prepare_plan, actions.read_plan_dispatch], max_cached_workflows=0), \
            worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            _PreReviewPlanWorkflow.run, AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, review[0].assignment_id),
            id=workflow_id_for(issued.snapshot.operation_id), task_queue="ai-res-manager",
        )
        assert (await wait_for(handle.result(), 25)).status == "SUCCEEDED"
        history = await handle.fetch_history()
    assert not any(event.HasField("marker_recorded_event_attributes") for event in history.events)
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)


async def test_plan_recovers_committed_result_after_failed_activity_without_worker_or_model_retry(client, review, reasoning_input):
    """Real Temporal/replay; the Backend receipt and saved Result are explicit test ports, not PostgreSQL evidence."""
    issued = reasoning_input
    operation = review[0].operation
    dispatch = WorkerDispatch(issued.snapshot.operation_id, issued.snapshot.worker_run_id, uuid4(), uuid4(), uuid4())
    committed, recovery_calls, recorded, worker_calls = [], [], [], []
    gateway = AsyncMock()
    gateway.chat.return_value = response(issued, json.dumps(opinion(issued)))

    class Platform:
        async def acknowledge_manager_start(self, _):
            return OperationState(operation.operation_id, "SUCCEEDED" if recorded else "RUNNING")

        async def prepare_plan_tasks(self, _):
            return OperationState(operation.operation_id, "RUNNING")

        async def read_worker_dispatch(self, _):
            return dispatch

        async def read_worker_result_receipt(self, reference, requested):
            assert reference.operation == operation and requested == dispatch
            recovery_calls.append(requested)
            return committed[0].worker_result_id

        async def read_worker_result_review(self, _reference, run, result, *, max_bytes):
            assert (run, result) == (dispatch.worker_run_id, committed[0].worker_result_id)
            return issued.snapshot

        async def record_worker_result_review(self, _reference, decision):
            recorded.append(decision)
            return decision.decision_id

    class Executor:
        async def execute(self, requested):
            worker_calls.append(requested)
            committed.append(WorkerExecutionReceipt(dispatch.worker_run_id, issued.snapshot.worker_result_id))
            raise PlatformPermanentError("Private source text from a lost completion")

    async def build(call, snapshot):
        return replace(issued, snapshot=snapshot, decision_id=call.decision_id, request_id=str(call.decision_id))

    async with assigned_manager_worker(
        client, Platform(), None, review_reasoning=ManagerWorkerReviewReasoning(gateway),
        build_review_input=build, review_max_bytes=issued.max_snapshot_bytes,
    ), worker_runtime_worker(client, Executor()):
        handle = await client.start_workflow(
            flow.PlanExecutionWorkflow.run, AssignedWorkflowInput(PLAN_WORKFLOW_CONTRACT_VERSION, operation, review[0].assignment_id),
            id=workflow_id_for(issued.snapshot.operation_id), task_queue="ai-res-manager",
        )
        assert (await wait_for(handle.result(), 75)).status == "SUCCEEDED"
        history = await handle.fetch_history()
    await Replayer(workflows=[flow.PlanExecutionWorkflow]).replay_workflow(history)
    assert worker_calls == [dispatch] and recovery_calls == [dispatch]
    assert gateway.chat.await_count == 1 and len(recorded) == 1
    scheduled = [event.activity_task_scheduled_event_attributes.activity_type.name for event in history.events
                 if event.HasField("activity_task_scheduled_event_attributes")]
    assert scheduled.count(flow.WORKER_RUN_ACTIVITY) == 1
    assert scheduled.count(flow.PLAN_RECOVER_RESULT) == 1 and scheduled.count(flow.PLAN_REVIEW_RESULT) == 1
    data = history.to_json()
    assert "Private source text" not in data and issued.snapshot.review_input.source_result.summary not in data
    assert recorded[0].rationale not in data and "inputHash" not in data and "reviewInput" not in data
