"""NCP-31 recovery is exact, unpaid and never returns source text."""

import json
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from temporalio.exceptions import ApplicationError

from ai_res.modules.iam.platform_credentials import PlatformAction, PlatformRequest
from ai_res.orchestration.manager_workflows import ManagerReceiptLookupCall
from ai_res.orchestration.platform_port import PlatformPermanentError
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.runtime.manager_activities import ManagerActivities
from ai_res.runtime.platform_control_client import PlatformWorkerResultPending

from .test_manager_worker_review_client import _control, credentials, review  # noqa: F401


def _dispatch(reference, run):
    return WorkerDispatch(UUID(reference.operation.operation_id), run, uuid4(), uuid4(), uuid4())


@pytest.mark.parametrize("found", [False, True])
async def test_exact_receipt_request_uses_ar2_and_binds_compact_response(review, credentials, found):  # noqa: F811
    reference, run, _, _, _ = review
    dispatch, result = _dispatch(reference, run), uuid4()
    issuer, verifier = credentials
    calls = []

    def respond(request):
        calls.append(request)
        assert request.url.path.endswith("/worker-result-receipt")
        proof = verifier.verify(request.headers["authorization"].split(" ")[1],
                                PlatformRequest(PlatformAction.READ_WORKER_RESULT_RECEIPT, dispatch.operation_id, request.content),
                                received_method="POST", received_path=request.url.raw_path, received_query=request.url.query)
        assert proof.assignment_id == UUID(reference.assignment_id)
        assert json.loads(request.content) == {"workflowId": reference.workflow_id, "workflowRunId": reference.workflow_run_id,
            "workerRunId": str(run), "workerDispatchAssignmentId": str(dispatch.assignment_id),
            "readinessEvaluationId": str(dispatch.readiness_evaluation_id)}
        payload = {"operationId": reference.operation.operation_id, "workerRunId": str(run), "status": "FOUND" if found else "WAITING"}
        if found:
            payload["workerResultId"] = str(result)
        return httpx.Response(200, headers={"cache-control": "no-store"}, json=payload)

    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(respond)) as client:
        assert await _control(client, issuer).read_worker_result_receipt(reference, dispatch) == (result if found else None)
    assert len(calls) == 1


@pytest.mark.parametrize("case", ["operation", "run", "unknown", "missing_result", "null_result", "bad_result", "waiting_with_result", "status", "cache"])
async def test_recovery_rejects_foreign_unbound_or_unbounded_http_fields(review, credentials, case):  # noqa: F811
    reference, run, _, _, _ = review
    dispatch = _dispatch(reference, run)
    payload = {"operationId": reference.operation.operation_id, "workerRunId": str(run), "status": "FOUND", "workerResultId": str(uuid4())}
    if case in {"operation", "run"}:
        payload["operationId" if case == "operation" else "workerRunId"] = str(uuid4())
    elif case == "unknown":
        payload["sourceText"] = "Source text must not cross recovery"
    elif case == "missing_result":
        del payload["workerResultId"]
    elif case in {"null_result", "bad_result"}:
        payload["workerResultId"] = None if case == "null_result" else "not-canonical"
    elif case in {"waiting_with_result", "status"}:
        payload["status"] = "WAITING" if case == "waiting_with_result" else "SKIPPED"
    headers = {} if case == "cache" else {"cache-control": "no-store"}
    transport = httpx.MockTransport(lambda _: httpx.Response(200, headers=headers, json=payload))
    async with httpx.AsyncClient(base_url="https://platform.test", transport=transport) as client:
        with pytest.raises(PlatformPermanentError):
            await _control(client, credentials[0]).read_worker_result_receipt(reference, dispatch)


@pytest.mark.parametrize("state", ["waiting", "found", "forbidden", "invalid", "terminal"])
async def test_recovery_activity_is_unpaid_and_returns_only_exact_references(review, state):  # noqa: F811
    reference, run, _, _, _ = review
    dispatch, result = _dispatch(reference, run), uuid4()
    platform, reasoning = AsyncMock(), AsyncMock()
    platform.read_worker_result_receipt.return_value = None if state == "waiting" else result
    if state == "terminal":
        platform.read_worker_result_receipt.return_value = "TERMINAL"
    if state == "forbidden":
        platform.read_worker_result_receipt.side_effect = PlatformWorkerResultPending("private refusal")
    elif state == "invalid":
        platform.read_worker_result_receipt.side_effect = PlatformPermanentError("private receipt data")
    actions = ManagerActivities(platform, reasoning)
    if state == "invalid":
        with pytest.raises(ApplicationError) as caught:
            await actions.recover_worker_result(ManagerReceiptLookupCall(dispatch, reference))
        assert caught.value.non_retryable and not caught.value.details and "private" not in str(caught.value)
    else:
        receipt = await actions.recover_worker_result(ManagerReceiptLookupCall(dispatch, reference))
        assert receipt.dispatch == dispatch and receipt.operation_id == reference.operation.operation_id
        assert receipt.status == ("FOUND" if state == "found" else "WAITING")
        assert receipt.worker_result_id == (result if state == "found" else None)
        assert getattr(receipt, "terminal", False) == (state == "terminal")
    reasoning.draft.assert_not_awaited()
    platform.record_worker_result_review.assert_not_awaited()


@pytest.mark.parametrize("enabled", [False, True])
async def test_terminal_response_requires_signed_opt_in(review, credentials, enabled):  # noqa: F811
    reference, run, _, _, _ = review
    dispatch = _dispatch(reference, run)
    issuer, verifier = credentials

    def respond(request):
        assert ("includeTerminal" in json.loads(request.content)) is enabled
        proof = verifier.verify(
            request.headers["authorization"].split(" ")[1],
            PlatformRequest(PlatformAction.READ_WORKER_RESULT_RECEIPT, dispatch.operation_id, request.content),
            received_method="POST", received_path=request.url.raw_path, received_query=request.url.query,
        )
        assert proof.assignment_id == UUID(reference.assignment_id)
        return httpx.Response(200, headers={"cache-control": "no-store"}, json={
            "operationId": reference.operation.operation_id, "workerRunId": str(run), "status": "TERMINAL",
        })

    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(respond)) as client:
        control = _control(client, issuer)
        if enabled:
            assert await control.read_worker_result_receipt(reference, dispatch, include_terminal=True) == "TERMINAL"
        else:
            with pytest.raises(PlatformPermanentError):
                await control.read_worker_result_receipt(reference, dispatch)
