"""References-only Plan loop retries only unpaid waiting reads with stable decision IDs."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from temporalio.exceptions import ActivityError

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
    monkeypatch.setattr(flow.workflow, "now", lambda: clock[0])
    monkeypatch.setattr(flow.workflow, "uuid4", uuid4)
    monkeypatch.setattr(flow.workflow, "sleep", sleep)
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
    monkeypatch.setattr(flow.workflow, "now", lambda: clock[0])
    monkeypatch.setattr(flow.workflow, "uuid4", uuid4)
    monkeypatch.setattr(flow.workflow, "sleep", sleep)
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
            if substitute is not None:
                return flow.ManagerReceiptLookupResult(str(operation), replace(dispatch, **{substitute: uuid4()}), "FOUND", result_id)
            return flow.ManagerReceiptLookupResult(str(operation), dispatch, "FOUND" if len(recoveries) == 2 else "WAITING",
                                                   result_id if len(recoveries) == 2 else None)
        assert action == flow.PLAN_REVIEW_RESULT
        assert options["retry_policy"].maximum_attempts == 1
        assert call.receipt == WorkerExecutionReceipt(dispatch.worker_run_id, result_id)
        reviewed.append(call)
        return flow.ManagerReviewReceipt(str(operation), dispatch.worker_run_id, result_id, "RECORDED", call.decision_id)

    monkeypatch.setattr(flow, "_acknowledge", acknowledge)
    monkeypatch.setattr(flow.workflow, "execute_activity", execute)
    monkeypatch.setattr(flow.workflow, "now", lambda: clock[0])
    monkeypatch.setattr(flow.workflow, "uuid4", uuid4)
    monkeypatch.setattr(flow.workflow, "sleep", sleep)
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
    with pytest.raises(WakeRequired):
        await flow.PlanExecutionWorkflow()._run_assigned_workers(reference, review_enabled=review_enabled)
    assert len(reads) == 1 and waits == [False]


@pytest.mark.parametrize("status,decision", [("APPROVED", None), ("RECORDED", None), ("WAITING", uuid4())])
def test_compact_review_receipt_rejects_unapproved_states(status, decision):
    with pytest.raises(ValueError):
        flow.ManagerReviewReceipt(str(uuid4()), uuid4(), uuid4(), status, decision)
