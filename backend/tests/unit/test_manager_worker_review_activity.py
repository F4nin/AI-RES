"""Assigned review Activity keeps text local and never pays while QA is pending."""

from dataclasses import replace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from temporalio.exceptions import ApplicationError

from ai_res.orchestration.manager_workflows import ManagerReviewCall
from ai_res.orchestration.platform_port import PlatformPermanentError
from ai_res.orchestration.worker_execution import WorkerExecutionReceipt
from ai_res.platform.manager_worker_review_contract import ManagerWorkerReviewDecision
from ai_res.runtime.manager_activities import ManagerActivities
from ai_res.runtime.platform_control_client import PlatformWorkerReviewPending

from .test_manager_worker_review_reasoning import opinion, snapshot
from .test_manager_worker_review_reasoning import reasoning_input as reasoning_input
from .test_manager_worker_review_reasoning import review as review


def _call(review, issued):
    return ManagerReviewCall(review[0], WorkerExecutionReceipt(issued.snapshot.worker_run_id, issued.snapshot.worker_result_id), issued.decision_id)


def _decision(issued):
    return ManagerWorkerReviewDecision.model_validate(opinion(issued) | {
        "decisionId": issued.decision_id, "inputHash": issued.snapshot.input_hash,
        "expectedWorkerRunVersion": issued.snapshot.worker_run_version, "workerRunId": issued.snapshot.worker_run_id,
        "workerResultId": issued.snapshot.worker_result_id, "contextPackageVersionId": issued.snapshot.context_package_version_id,
        "qaReviewId": issued.snapshot.qa_review_id,
    })


def _actions(issued):
    platform, reasoning, builder = AsyncMock(), AsyncMock(), AsyncMock()
    platform.read_worker_result_review.return_value = issued.snapshot
    platform.record_worker_result_review.return_value = issued.decision_id
    reasoning.review.return_value = _decision(issued)
    builder.return_value = issued
    actions = ManagerActivities(platform, None, review_reasoning=reasoning, build_review_input=builder, review_max_bytes=issued.max_snapshot_bytes)
    return actions, platform, reasoning, builder


async def test_bound_review_activity_records_only_exact_decision_receipt(review, reasoning_input):
    issued = reasoning_input
    actions, platform, reasoning, builder = _actions(issued)
    call = _call(review, issued)
    receipt = await actions.review_worker_result(call)
    assert receipt.status == "RECORDED" and receipt.decision_id == issued.decision_id
    assert receipt.worker_run_id == call.receipt.worker_run_id and receipt.worker_result_id == call.receipt.worker_result_id
    assert receipt.operation_id == call.reference.operation.operation_id
    platform.read_worker_result_review.assert_awaited_once_with(
        call.reference, call.receipt.worker_run_id, call.receipt.worker_result_id, max_bytes=issued.max_snapshot_bytes,
    )
    builder.assert_awaited_once_with(call, issued.snapshot)
    reasoning.review.assert_awaited_once_with(issued)
    platform.record_worker_result_review.assert_awaited_once_with(call.reference, reasoning.review.return_value)
    assert "rationale" not in receipt.__dataclass_fields__


@pytest.mark.parametrize("kind", ["pending_qa", "missing_plan", "unconfigured", "not_projected"])
async def test_review_waits_or_skips_without_model_or_builder(review, reasoning_input, kind):
    issued = reasoning_input
    raw = issued.snapshot.model_dump(mode="json", by_alias=True, exclude_unset=True)
    if kind == "pending_qa":
        raw["reviewInput"]["verificationPlan"].update(independentQaRequired=True, riskTier="UNKNOWN")
        raw["qaReviewId"] = str(uuid4())
    elif kind == "missing_plan":
        raw["reviewInput"]["verificationPlan"]["verificationPlanHash"] = None
    issued = snapshot(issued, raw)
    actions, platform, reasoning, builder = _actions(issued)
    if kind == "not_projected":
        platform.read_worker_result_review.side_effect = PlatformWorkerReviewPending("review is unavailable")
    if kind == "unconfigured":
        actions = ManagerActivities(platform, None)
    result = await actions.review_worker_result(_call(review, issued))
    assert result.status == ("SKIPPED" if kind == "missing_plan" else "WAITING") and result.decision_id is None
    reasoning.review.assert_not_awaited()
    builder.assert_not_awaited()
    platform.record_worker_result_review.assert_not_awaited()


@pytest.mark.parametrize("kind", ["builder_decision", "builder_snapshot", "foreign_snapshot", "foreign_record", "stale_record", "reasoner_failure"])
async def test_review_binding_failures_are_history_safe_without_paid_retry(review, reasoning_input, kind):
    issued = reasoning_input
    actions, platform, reasoning, builder = _actions(issued)
    if kind == "builder_decision":
        builder.return_value = replace(issued, decision_id=uuid4())
    elif kind == "builder_snapshot":
        builder.return_value = replace(issued, snapshot=issued.snapshot.model_copy(update={"worker_result_id": uuid4()}))
    elif kind == "foreign_snapshot":
        platform.read_worker_result_review.return_value = issued.snapshot.model_copy(update={"worker_run_id": uuid4()})
    elif kind == "foreign_record":
        platform.record_worker_result_review.return_value = uuid4()
    elif kind == "stale_record":
        platform.record_worker_result_review.side_effect = PlatformPermanentError("private stale projection")
    else:
        reasoning.review.side_effect = ValueError("private source text")
    with pytest.raises(ApplicationError) as caught:
        await actions.review_worker_result(_call(review, issued))
    assert caught.value.non_retryable and not caught.value.details
    assert "private" not in caught.value.message and "source text" not in caught.value.message
    assert reasoning.review.await_count <= 1
    if kind in {"builder_decision", "builder_snapshot", "foreign_snapshot"}:
        reasoning.review.assert_not_awaited()
        platform.record_worker_result_review.assert_not_awaited()


def test_review_composition_must_supply_all_authority_or_none(reasoning_input):
    with pytest.raises(ValueError):
        ManagerActivities(AsyncMock(), None, review_reasoning=AsyncMock(), review_max_bytes=1000)
