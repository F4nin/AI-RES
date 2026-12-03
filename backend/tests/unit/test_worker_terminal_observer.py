from base64 import urlsafe_b64decode
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from temporalio.api.common.v1 import Memo, Payload
from temporalio.api.workflow.v1 import WorkflowExecutionInfo
from temporalio.api.workflowservice.v1 import DescribeWorkflowExecutionResponse
from temporalio.service import TLSConfig

from ai_res.application.worker_terminal_observer import (
    NativeWorkerTerminalObservation,
    NativeWorkerTerminalOutcome,
    NativeWorkerTerminalRequest,
    TemporalWorkerTerminalObserver,
    WorkerTerminalObservationUnavailable,
)
from ai_res.db.cas import canonical_json
from ai_res.orchestration.contracts import workflow_id_for
from ai_res.orchestration.worker_execution import WorkerDispatch


def _response(data: bytes) -> DescribeWorkflowExecutionResponse:
    return DescribeWorkflowExecutionResponse(workflow_execution_info=WorkflowExecutionInfo(memo=Memo(fields={
        "ai-res-worker-terminal-v1": Payload(metadata={"encoding": b"json/plain"}, data=data),
    })))


def _transport(response: DescribeWorkflowExecutionResponse, *, metadata: dict[str, str] | None = None):
    dispatch = WorkerDispatch(uuid4(), uuid4(), uuid4(), uuid4(), uuid4())
    request = NativeWorkerTerminalRequest(uuid4(), "ai-res", uuid4(), dispatch, 7, 2, uuid4())
    rpc = AsyncMock(return_value=response)
    tls = TLSConfig(domain="frontend", server_root_ca_cert=b"ca", client_cert=b"client", client_private_key=b"key")
    client = SimpleNamespace(namespace=request.namespace, workflow_service=SimpleNamespace(describe_workflow_execution=rpc),
                             service_client=SimpleNamespace(config=SimpleNamespace(
                                 tls=tls, rpc_metadata=metadata or {}, api_key=None, http_connect_proxy_config=None)))
    return client, rpc, request


async def test_exact_worker_terminal_issuance_is_sent_over_one_signed_describe(monkeypatch):
    response = _response(b'{"activityDeadlineUnixMs":1796250000000,"occurredAtUnixMs":1796250000000,"outcome":"FAILED","startedEventId":8,"terminalEventId":9}')
    client, rpc, request = _transport(response)
    key = Ed25519PrivateKey.generate()
    deadline = timedelta(seconds=2)
    now = datetime(2026, 12, 3, tzinfo=UTC)
    monkeypatch.setattr("ai_res.application.worker_terminal_observer.utc_now", lambda: now)
    observer = TemporalWorkerTerminalObserver(client, key, deadline=deadline)
    assert await observer.observe(request) == NativeWorkerTerminalObservation(NativeWorkerTerminalOutcome.FAILED, 8, 9, 1796250000000, 1796250000000)
    rpc.assert_awaited_once()
    request_proto = rpc.await_args.args[0]
    assert request_proto.namespace == request.namespace
    assert request_proto.execution.workflow_id == workflow_id_for(request.dispatch.operation_id)
    assert request_proto.execution.run_id == str(request.workflow_run_id)
    options = rpc.await_args.kwargs
    assert options["timeout"] == deadline and options["retry"] is False
    body, signature = options["metadata"]["ai-res-worker-terminal"].split(".")
    key.public_key().verify(urlsafe_b64decode(signature + "=="), b"ai-res-worker-terminal-v1\x00" + body.encode())
    assert urlsafe_b64decode(body + "==") == canonical_json({
        "attempt": 2,
        "dispatch": {
            "assignment_id": str(request.dispatch.assignment_id), "operation_id": str(request.dispatch.operation_id),
            "readiness_evaluation_id": str(request.dispatch.readiness_evaluation_id),
            "run_grant_id": str(request.dispatch.run_grant_id), "worker_run_id": str(request.dispatch.worker_run_id),
        },
        "expiresAtMs": int((now + deadline).timestamp() * 1000),
        "managerAssignmentId": str(request.manager_assignment_id), "namespace": request.namespace, "scheduledEventId": 7,
        "startRequestId": str(request.start_request_id), "workflowRunId": str(request.workflow_run_id),
    }).encode()


async def test_worker_terminal_observer_distinguishes_unproved_from_terminal():
    client, rpc, request = _transport(_response(b'{"activityDeadlineUnixMs":0,"occurredAtUnixMs":0,"outcome":"","startedEventId":0,"terminalEventId":0}'))
    observer = TemporalWorkerTerminalObserver(client, Ed25519PrivateKey.generate(), deadline=timedelta(seconds=2))
    assert await observer.observe(request) is None
    rpc.return_value = _response(
        b'{"activityDeadlineUnixMs":1796250000000,"occurredAtUnixMs":1796250000000,'
        b'"outcome":"TIMED_OUT","startedEventId":8,"terminalEventId":9}',
    )
    assert await observer.observe(request) == NativeWorkerTerminalObservation(NativeWorkerTerminalOutcome.TIMED_OUT, 8, 9, 1796250000000, 1796250000000)


@pytest.mark.parametrize("response", [
    DescribeWorkflowExecutionResponse(),
    DescribeWorkflowExecutionResponse(workflow_execution_info=WorkflowExecutionInfo(history_length=9)),
    _response(b'{"activityDeadlineUnixMs":1796250000000,"occurredAtUnixMs":1796250000000,"outcome":"FAILED","startedEventId":7,"terminalEventId":9}'),
    _response(b'{"activityDeadlineUnixMs":1796250000000,"occurredAtUnixMs":1796250000000,"outcome":"FAILED","startedEventId":8,"terminalEventId":9,"extra":true}'),
    _response(b'{"activityDeadlineUnixMs":1796250000000,"occurredAtUnixMs":1796250000000,"outcome":"FAILED","startedEventId":false,"terminalEventId":9}'),
    _response(b'{"activityDeadlineUnixMs":1796250000000,"occurredAtUnixMs":1796250000000,"outcome":"CANCELED","startedEventId":8,"terminalEventId":9}'),
])
async def test_unknown_or_malformed_worker_terminal_receipts_fail_closed(response):
    client, _, request = _transport(response)
    observer = TemporalWorkerTerminalObserver(client, Ed25519PrivateKey.generate(), deadline=timedelta(seconds=2))
    with pytest.raises(WorkerTerminalObservationUnavailable):
        await observer.observe(request)


def test_worker_terminal_observer_rejects_preconfigured_proof():
    client, _, _ = _transport(DescribeWorkflowExecutionResponse(), metadata={"AI-RES-WORKER-TERMINAL": "invalid"})
    with pytest.raises(ValueError):
        TemporalWorkerTerminalObserver(client, Ed25519PrivateKey.generate(), deadline=timedelta(seconds=2))
