"""References-only Plan loop retries only unpaid waiting reads with stable decision IDs."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from temporalio.exceptions import ActivityError, ApplicationError, TimeoutType

from ai_res.orchestration import manager_workflows as flow
from ai_res.orchestration.contracts import OperationRef, OperationState, workflow_id_for
from ai_res.orchestration.worker_execution import WorkerDispatch, WorkerExecutionReceipt


@pytest.mark.parametrize("fail_paid", [False, True])
async def test_plan_defers_review_until_qa_and_keeps_decision_identity_without_retry(monkeypatch, fail_paid):
    operation = uuid4()
    reference = flow.BoundWorkflowCall(OperationRef(str(operation), str(uuid4()), str(uuid4())),
                                       str(uuid4()), workflow_id_for(operation), str(uuid4()))
    primary, qa = (WorkerDispatch(operation, uuid4(), uuid4(), uuid4(), uuid4()) for _ in range(2))
    results = {item.worker_run_id: WorkerExecutionReceipt(item.worker_run_id, uuid4()) for item in (primary, qa)}
    dispatches = iter((primary, qa))
    clock = [datetime(2026, 11, 27, tzinfo=UTC)]
    reviewed, executions, attempts, recorded = [], [], [], []

    async def acknowledge(_):
        return OperationState(str(operation), "SUCCEEDED" if recorded else "RUNNING")

    async def sleep(delay):
        clock[0] += delay

    async def execute(action, call, **options):
        if action == flow.PLAN_READ_DISPATCH:
            return flow.PlanDispatchLookup(str(operation), next(dispatches, None))
        if action == flow.WORKER_RUN_ACTIVITY:
            executions.append(call.worker_run_id)
            return results[call.worker_run_id]
        assert action == flow.PLAN_REVIEW_RESULT and options["retry_policy"].maximum_attempts == 1
        reviewed.append(call)
        attempts.append(options["activity_id"])
        if call.receipt.worker_run_id == qa.worker_run_id:
            status, decision = "SKIPPED", None
        elif qa.worker_run_id not in executions:
            status, decision = "WAITING", None
        elif fail_paid:
            raise RuntimeError("single paid Activity failed")
        else:
            status, decision = "RECORDED", call.decision_id
            recorded.append(decision)
        return flow.ManagerReviewReceipt(str(operation), call.receipt.worker_run_id, call.receipt.worker_result_id, status, decision)

    monkeypatch.setattr(flow, "_acknowledge", acknowledge)
    monkeypatch.setattr(flow.workflow, "execute_activity", execute)
    monkeypatch.setattr(flow.workflow, "start_activity", execute)
    monkeypatch.setattr(flow.workflow, "now", lambda: clock[0])
    monkeypatch.setattr(flow.workflow, "uuid4", uuid4)
    monkeypatch.setattr(flow.workflow, "sleep", sleep)
    monkeypatch.setattr(flow.workflow, "patched", lambda _: False)
    plan = flow.PlanExecutionWorkflow()
    if fail_paid:
        with pytest.raises(RuntimeError, match="single paid"):
            await plan._run_assigned_workers(reference, review_enabled=True)
    else:
        assert (await plan._run_assigned_workers(reference, review_enabled=True)).status == "SUCCEEDED"
    source_reviews = [call for call in reviewed if call.receipt.worker_run_id == primary.worker_run_id]
    assert len(source_reviews) == 2 and source_reviews[0].decision_id == source_reviews[1].decision_id
    assert len(set(attempts)) == len(attempts) and attempts[0].endswith("/1") and attempts[-1].endswith("/2")
    assert executions == [primary.worker_run_id, qa.worker_run_id]


async def test_pending_unpaid_review_outlives_dispatch_budget_and_observes_late_qa_without_wake(monkeypatch):
    operation = uuid4()
    reference = flow.BoundWorkflowCall(OperationRef(str(operation), str(uuid4()), str(uuid4())),
                                       str(uuid4()), workflow_id_for(operation), str(uuid4()))
    dispatch = WorkerDispatch(operation, uuid4(), uuid4(), uuid4(), uuid4())
    result = WorkerExecutionReceipt(dispatch.worker_run_id, uuid4())
    clock = [datetime(2026, 11, 27, tzinfo=UTC)]
    dispatched, reviews, recorded, sleeps = [], [], [], []

    async def acknowledge(_):
        return OperationState(str(operation), "SUCCEEDED" if recorded else "RUNNING")

    async def sleep(delay):
        sleeps.append(delay)
        clock[0] += delay

    async def wait_for_wake(_predicate):
        pytest.fail("Pending unpaid review must observe late QA without a new dispatch wake")

    async def execute(action, call, **options):
        if action == flow.PLAN_READ_DISPATCH:
            return flow.PlanDispatchLookup(str(operation), None if dispatched else dispatch)
        if action == flow.WORKER_RUN_ACTIVITY:
            dispatched.append(call.worker_run_id)
            return result
        assert action == flow.PLAN_REVIEW_RESULT and options["retry_policy"].maximum_attempts == 1
        reviews.append((call, options["activity_id"]))
        assert len(reviews) <= 3
        if len(reviews) == 1:
            clock[0] += flow.ACTIVITY_BUDGET
        ready = len(reviews) == 3
        if ready:
            recorded.append(call.decision_id)
        return flow.ManagerReviewReceipt(str(operation), result.worker_run_id, result.worker_result_id,
                                         "RECORDED" if ready else "WAITING", call.decision_id if ready else None)

    monkeypatch.setattr(flow, "_acknowledge", acknowledge)
    monkeypatch.setattr(flow.workflow, "execute_activity", execute)
    monkeypatch.setattr(flow.workflow, "start_activity", execute)
    monkeypatch.setattr(flow.workflow, "now", lambda: clock[0])
    monkeypatch.setattr(flow.workflow, "uuid4", uuid4)
    monkeypatch.setattr(flow.workflow, "sleep", sleep)
    monkeypatch.setattr(flow.workflow, "patched", lambda _: False)
    monkeypatch.setattr(flow.workflow, "wait_condition", wait_for_wake)
    plan = flow.PlanExecutionWorkflow()
    assert (await plan._run_assigned_workers(reference, review_enabled=True)).status == "SUCCEEDED"
    assert not plan._dispatch_wakes and dispatched == [dispatch.worker_run_id]
    assert len(reviews) == 3 and len({call.decision_id for call, _ in reviews}) == 1
    assert [activity.rsplit("/", 1)[1] for _, activity in reviews] == ["1", "2", "3"]
    assert sleeps and all(delay == flow._CANCELLATION_RECHECK for delay in sleeps)


@pytest.mark.parametrize("substitute", [None, "worker_run_id", "assignment_id", "readiness_evaluation_id", "run_grant_id"])
async def test_lost_worker_receipt_is_recovered_without_worker_reschedule_or_dispatch_wake(monkeypatch, substitute):
    operation = uuid4()
    reference = flow.BoundWorkflowCall(OperationRef(str(operation), str(uuid4()), str(uuid4())),
                                       str(uuid4()), workflow_id_for(operation), str(uuid4()))
    dispatch = WorkerDispatch(operation, uuid4(), uuid4(), uuid4(), uuid4())
    result_id = uuid4()
    clock = [datetime(2026, 11, 27, tzinfo=UTC)]
    executions, recoveries, reviewed = [], [], []

    async def acknowledge(_):
        return OperationState(str(operation), "SUCCEEDED" if reviewed else "RUNNING")

    async def sleep(delay):
        assert delay == flow._CANCELLATION_RECHECK
        clock[0] += delay

    async def wait_for_wake(_):
        pytest.fail("A committed result must be recovered without a new dispatch wake")

    async def execute(action, call, **options):
        if action == flow.PLAN_READ_DISPATCH:
            return flow.PlanDispatchLookup(str(operation), dispatch)
        if action == flow.WORKER_RUN_ACTIVITY:
            executions.append(call)
            clock[0] += flow.ACTIVITY_BUDGET
            raise ActivityError("Worker completion was lost", scheduled_event_id=1, started_event_id=2, identity="worker",
                                activity_type=action, activity_id=options["activity_id"], retry_state=None)
        if action == getattr(flow, "PLAN_RECOVER_RESULT", "missing-recovery-activity"):
            assert call.reference == reference and call.dispatch == dispatch
            recoveries.append(options["activity_id"])
            assert len(recoveries) <= 2
            result_type = options["result_type"]
            if substitute is not None:
                return result_type(str(operation), replace(dispatch, **{substitute: uuid4()}), "FOUND", result_id)
            return result_type(str(operation), dispatch, "FOUND" if len(recoveries) == 2 else "WAITING",
                                                   result_id if len(recoveries) == 2 else None)
        assert action == flow.PLAN_REVIEW_RESULT
        assert options["retry_policy"].maximum_attempts == 1
        assert call.receipt == WorkerExecutionReceipt(dispatch.worker_run_id, result_id)
        reviewed.append(call)
        return flow.ManagerReviewReceipt(str(operation), dispatch.worker_run_id, result_id, "RECORDED", call.decision_id)

    monkeypatch.setattr(flow, "_acknowledge", acknowledge)
    monkeypatch.setattr(flow.workflow, "execute_activity", execute)
    monkeypatch.setattr(flow.workflow, "start_activity", execute)
    monkeypatch.setattr(flow.workflow, "now", lambda: clock[0])
    monkeypatch.setattr(flow.workflow, "uuid4", uuid4)
    monkeypatch.setattr(flow.workflow, "sleep", sleep)
    monkeypatch.setattr(flow.workflow, "patched", lambda _: False)
    monkeypatch.setattr(flow.workflow, "wait_condition", wait_for_wake)
    plan = flow.PlanExecutionWorkflow()
    if substitute is not None:
        with pytest.raises(ValueError, match="another dispatch"):
            await plan._run_assigned_workers(reference, review_enabled=True)
        assert executions == [dispatch] and len(recoveries) == 1 and not reviewed
        return
    assert (await plan._run_assigned_workers(reference, review_enabled=True)).status == "SUCCEEDED"
    assert executions == [dispatch] and len(recoveries) == 2 and len(reviewed) == 1
    assert not plan._dispatch_wakes and len(set(recoveries)) == 2


@pytest.mark.parametrize("review_enabled", [False, True])
async def test_idle_plan_still_waits_for_dispatch_wake_after_budget(monkeypatch, review_enabled):
    operation = uuid4()
    reference = flow.BoundWorkflowCall(OperationRef(str(operation), str(uuid4()), str(uuid4())),
                                       str(uuid4()), workflow_id_for(operation), str(uuid4()))
    clock = [datetime(2026, 11, 27, tzinfo=UTC)]
    reads, waits = [], []

    class WakeRequired(Exception):
        pass

    async def acknowledge(_):
        return OperationState(str(operation), "RUNNING")

    async def execute(action, _call, **_options):
        assert action == flow.PLAN_READ_DISPATCH
        reads.append(action)
        clock[0] += flow.ACTIVITY_BUDGET
        return flow.PlanDispatchLookup(str(operation), None)

    async def sleep(delay):
        clock[0] += delay

    async def wait_for_wake(predicate):
        waits.append(predicate())
        raise WakeRequired

    monkeypatch.setattr(flow, "_acknowledge", acknowledge)
    monkeypatch.setattr(flow.workflow, "execute_activity", execute)
    monkeypatch.setattr(flow.workflow, "now", lambda: clock[0])
    monkeypatch.setattr(flow.workflow, "sleep", sleep)
    monkeypatch.setattr(flow.workflow, "wait_condition", wait_for_wake)
    monkeypatch.setattr(flow.workflow, "patched", lambda _: False)
    with pytest.raises(WakeRequired):
        await flow.PlanExecutionWorkflow()._run_assigned_workers(reference, review_enabled=review_enabled)
    assert len(reads) == 1 and waits == [False]


@pytest.mark.parametrize("completes", [True, False])
async def test_idle_plan_observes_late_backend_completion_in_bounded_window(monkeypatch, completes):
    operation = uuid4()
    reference = flow.BoundWorkflowCall(OperationRef(str(operation), str(uuid4()), str(uuid4())),
                                       str(uuid4()), workflow_id_for(operation), str(uuid4()))
    clock = [datetime(2026, 11, 27, tzinfo=UTC)]
    actions, sleeps = [], []
    reads = []

    class WakeRequired(Exception):
        pass

    async def acknowledge(_):
        status = "SUCCEEDED" if completes and len(sleeps) == 2 else "RUNNING"
        reads.append(status)
        return OperationState(str(operation), status)

    async def execute(action, _call, **_options):
        actions.append(action)
        clock[0] += flow.ACTIVITY_BUDGET
        return flow.PlanDispatchLookup(str(operation), None)

    async def sleep(delay):
        sleeps.append(delay)
        clock[0] += delay

    async def wait_for_wake(_predicate):
        raise WakeRequired

    monkeypatch.setattr(flow, "_acknowledge", acknowledge)
    monkeypatch.setattr(flow.workflow, "execute_activity", execute)
    monkeypatch.setattr(flow.workflow, "now", lambda: clock[0])
    monkeypatch.setattr(flow.workflow, "sleep", sleep)
    monkeypatch.setattr(flow.workflow, "wait_condition", wait_for_wake)
    monkeypatch.setattr(flow.workflow, "patched", lambda patch: patch == flow._PLAN_IDLE_STATUS_PATCH)
    plan = flow.PlanExecutionWorkflow()
    if completes:
        assert (await plan._run_assigned_workers(reference, review_enabled=True)).status == "SUCCEEDED"
        assert sleeps == [flow._CANCELLATION_RECHECK] * 2
    else:
        with pytest.raises(WakeRequired):
            await plan._run_assigned_workers(reference, review_enabled=True)
        assert reads[-1] == "RUNNING" and sum(sleeps, timedelta()) == flow.ACTIVITY_BUDGET
    assert actions == [flow.PLAN_READ_DISPATCH]


@pytest.mark.parametrize("status,decision", [("APPROVED", None), ("RECORDED", None), ("WAITING", uuid4())])
def test_compact_review_receipt_rejects_unapproved_states(status, decision):
    with pytest.raises(ValueError):
        flow.ManagerReviewReceipt(str(uuid4()), uuid4(), uuid4(), status, decision)


@pytest.mark.parametrize(
    ("kind", "source_done", "operation_cancelled", "patched", "expected_attempts"),
    [
        ("PlatformTransientError", False, False, True, 2),
        ("timeout", False, False, True, 2),
        ("PlatformTransientError", True, False, True, 1),
        ("PlatformTransientError", False, True, True, 1),
        ("PlatformTransientError", False, False, False, 1),
        ("PermanentPlatformError", False, False, True, 1),
        ("ManagerActivityFailed", False, False, True, 1),
    ],
)
async def test_active_handoff_retries_only_a_transient_error_for_the_live_source(
    monkeypatch, kind, source_done, operation_cancelled, patched, expected_attempts,
):
    operation_id = uuid4()
    reference = flow.BoundWorkflowCall(OperationRef(str(operation_id), str(uuid4()), str(uuid4())),
                                       str(uuid4()), workflow_id_for(operation_id), str(uuid4()))
    event, source = str(uuid4()), uuid4()
    scheduled = []

    async def execute(activity_name, call, **options):
        assert activity_name == flow.PLAN_READ_DISPATCH and call == reference
        scheduled.append(options["activity_id"])
        failure = ActivityError(
            "read failed", scheduled_event_id=1, started_event_id=2, identity="fixture",
            activity_type=activity_name, activity_id=scheduled[-1], retry_state=None,
        )
        cause = (
            flow.ActivityTimeoutError("fixture timeout", type=TimeoutType.SCHEDULE_TO_CLOSE, last_heartbeat_details=[])
            if kind == "timeout"
            else ApplicationError("fixture failure", type=kind)
        )
        raise failure from cause

    monkeypatch.setattr(flow.workflow, "execute_activity", execute)
    monkeypatch.setattr(flow.workflow, "patched", lambda patch: patched and patch == flow._ACTIVE_HANDOFF_RETRY_PATCH)
    plan = flow.PlanExecutionWorkflow()
    plan._cancellation = operation_cancelled
    monkeypatch.setattr(flow.workflow, "logger", SimpleNamespace(warning=lambda _: None))
    assert await plan._read_active_handoff(reference, SimpleNamespace(done=lambda: source_done), source, event) is None
    first = f"{flow.ACTIVE_HANDOFF_LOOKUP_PREFIX}{event}/{source}"
    assert scheduled == ([first, f"{first}/2"] if expected_attempts == 2 else [first])


@pytest.mark.parametrize("wake_at_expiry", [False, True])
async def test_active_coordination_timer_handles_wake_and_expiry_in_the_same_activation(monkeypatch, wake_at_expiry):
    operation_id = uuid4()
    reference = flow.BoundWorkflowCall(OperationRef(str(operation_id), str(uuid4()), str(uuid4())),
                                       str(uuid4()), workflow_id_for(operation_id), str(uuid4()))
    source, wake, notice = uuid4(), uuid4(), uuid4()
    successor = WorkerDispatch(operation_id, uuid4(), uuid4(), uuid4(), uuid4())
    plan = flow.PlanExecutionWorkflow()
    clock = 1
    source_done = False
    fire = asyncio.Event()
    actions = []

    async def timer(delay):
        assert delay == flow._CANCELLATION_RECHECK
        await fire.wait()

    async def wait_condition(predicate):
        nonlocal clock
        assert not predicate()
        if wake_at_expiry:
            plan._active_dispatch_wakes = {str(wake): None}
            assert not predicate()  # The timer-start activation has already used its action.
        fire.set()
        await asyncio.sleep(0)
        clock += 1
        assert predicate()

    async def read_handoff(_, __, source_id, event_id):
        assert (source_id, event_id) == (source, str(wake))
        actions.append("HANDOFF")
        return flow.PlanDispatchLookup(str(operation_id), successor)

    async def resolve_coordination(_):
        nonlocal source_done
        actions.append("coordination")
        source_done = True

    monkeypatch.setattr(flow.workflow, "time_ns", lambda: clock)
    monkeypatch.setattr(flow.workflow, "sleep", timer)
    monkeypatch.setattr(flow.workflow, "wait_condition", wait_condition)
    monkeypatch.setattr(flow.workflow, "patched", lambda _: True)
    monkeypatch.setattr(plan, "_coordination_retry_delay", lambda: flow._CANCELLATION_RECHECK)
    monkeypatch.setattr(plan, "_next_coordination_notice", lambda: notice if fire.is_set() else None)
    monkeypatch.setattr(plan, "_read_active_handoff", read_handoff)
    monkeypatch.setattr(plan, "_resolve_coordination_notice", resolve_coordination)

    result = await plan._resolve_while_worker_runs(reference, SimpleNamespace(done=lambda: source_done), source, 0, set(), set())
    assert result == (successor if wake_at_expiry else None)
    assert actions == (["HANDOFF"] if wake_at_expiry else ["coordination"])
