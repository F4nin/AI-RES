"""Observe an exact issued Worker attempt on the private Temporal Frontend."""

from base64 import urlsafe_b64encode
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from json import loads
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from temporalio.api.common.v1 import Memo, Payload, WorkflowExecution
from temporalio.api.workflow.v1 import WorkflowExecutionInfo
from temporalio.api.workflowservice.v1 import DescribeWorkflowExecutionRequest, DescribeWorkflowExecutionResponse
from temporalio.client import Client

from ai_res.db.cas import canonical_json
from ai_res.orchestration.client import require_direct_temporal_mtls
from ai_res.orchestration.contracts import workflow_id_for
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import utc_now

_HEADER = "ai-res-worker-terminal"
_RECEIPT = "ai-res-worker-terminal-v1"
_DOMAIN = b"ai-res-worker-terminal-v1\x00"
_MAX_DEADLINE = timedelta(seconds=5)
_ENCODING = {"encoding": b"json/plain"}


@dataclass(frozen=True, slots=True, repr=False)
class NativeWorkerTerminalRequest:
    """Exact current issuance, supplied by the trusted Backend."""

    manager_assignment_id: UUID
    namespace: str
    workflow_run_id: UUID
    dispatch: WorkerDispatch
    scheduled_event_id: int
    attempt: int
    start_request_id: UUID


class NativeWorkerTerminalOutcome(StrEnum):
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"


@dataclass(frozen=True, slots=True, repr=False)
class NativeWorkerTerminalObservation:
    outcome: NativeWorkerTerminalOutcome
    started_event_id: int
    terminal_event_id: int
    occurred_at_unix_ms: int
    activity_deadline_unix_ms: int


class WorkerTerminalObservationUnavailable(RuntimeError):
    """The Frontend did not return a usable exact proof."""


class TemporalWorkerTerminalObserver:
    """Read a History fact outside the database transaction using mTLS and a dedicated key."""

    def __init__(self, client: Client, key: Ed25519PrivateKey, *, deadline: timedelta) -> None:
        if not timedelta(milliseconds=1) <= deadline <= _MAX_DEADLINE:
            raise ValueError("Worker terminal observation requires a bounded deadline")
        require_direct_temporal_mtls(client)
        if not isinstance(key, Ed25519PrivateKey) or any(
            name.lower() == _HEADER for name in client.service_client.config.rpc_metadata
        ):
            raise ValueError("Worker terminal proof must be signed per observation")
        self._client, self._key, self._deadline = client, key, deadline

    async def observe(self, request: NativeWorkerTerminalRequest) -> NativeWorkerTerminalObservation | None:
        if (request.namespace != self._client.namespace or type(request.scheduled_event_id) is not int
                or type(request.attempt) is not int or not 0 < request.scheduled_event_id < 2**63
                or not 0 < request.attempt < 2**31):
            raise WorkerTerminalObservationUnavailable("Worker terminal observation unavailable")
        dispatch = request.dispatch
        expires_at = utc_now() + self._deadline
        wire = canonical_json({
            "attempt": request.attempt,
            "dispatch": {
                "assignment_id": str(dispatch.assignment_id),
                "operation_id": str(dispatch.operation_id),
                "readiness_evaluation_id": str(dispatch.readiness_evaluation_id),
                "run_grant_id": str(dispatch.run_grant_id),
                "worker_run_id": str(dispatch.worker_run_id),
            },
            "expiresAtMs": int(expires_at.timestamp() * 1000),
            "managerAssignmentId": str(request.manager_assignment_id),
            "namespace": request.namespace,
            "scheduledEventId": request.scheduled_event_id,
            "startRequestId": str(request.start_request_id),
            "workflowRunId": str(request.workflow_run_id),
        }).encode()
        body = urlsafe_b64encode(wire).rstrip(b"=")
        signature = urlsafe_b64encode(self._key.sign(_DOMAIN + body)).rstrip(b"=")
        response = await self._client.workflow_service.describe_workflow_execution(
            DescribeWorkflowExecutionRequest(namespace=request.namespace, execution=WorkflowExecution(
                workflow_id=workflow_id_for(dispatch.operation_id), run_id=str(request.workflow_run_id),
            )),
            retry=False, timeout=self._deadline, metadata={_HEADER: (body + b"." + signature).decode("ascii")},
        )
        if utc_now() >= expires_at:
            raise WorkerTerminalObservationUnavailable("Worker terminal observation unavailable")
        return _read_terminal_receipt(response, request.scheduled_event_id)


def _read_terminal_receipt(
    response: DescribeWorkflowExecutionResponse, scheduled_event_id: int,
) -> NativeWorkerTerminalObservation | None:
    fields = response.workflow_execution_info.memo.fields
    if _RECEIPT not in fields:
        raise WorkerTerminalObservationUnavailable("Worker terminal observation unavailable")
    data = fields[_RECEIPT].data
    expected = DescribeWorkflowExecutionResponse(workflow_execution_info=WorkflowExecutionInfo(
        memo=Memo(fields={_RECEIPT: Payload(metadata=_ENCODING, data=data)}),
    ))
    if response != expected or len(data) > 192:
        raise WorkerTerminalObservationUnavailable("Worker terminal observation unavailable")
    try:
        receipt = loads(data)
        if not isinstance(receipt, dict) or receipt.keys() != {"activityDeadlineUnixMs", "occurredAtUnixMs", "outcome", "startedEventId", "terminalEventId"}:
            raise ValueError
        if canonical_json(receipt).encode() != data:
            raise ValueError
        started, terminal = receipt["startedEventId"], receipt["terminalEventId"]
        occurred, deadline = receipt["occurredAtUnixMs"], receipt["activityDeadlineUnixMs"]
        if not all(type(value) is int for value in (started, terminal, occurred, deadline)):
            raise ValueError
        if receipt["outcome"] == "" and started == 0 and terminal == 0 and occurred == 0 and deadline == 0:
            return None
        if not scheduled_event_id < started < terminal < 2**63 or not 0 < occurred <= 253402300799999 or not 0 < deadline <= 253402300799999:
            raise ValueError
        return NativeWorkerTerminalObservation(NativeWorkerTerminalOutcome(receipt["outcome"]), started, terminal, occurred, deadline)
    except ValueError:
        raise WorkerTerminalObservationUnavailable("Worker terminal observation unavailable") from None
