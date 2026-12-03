"""Private Frontend transport for the exact Worker start read from its receipt."""

from base64 import urlsafe_b64encode
from datetime import timedelta
from math import isfinite
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from temporalio.api.common.v1 import WorkflowExecution
from temporalio.api.enums.v1 import WorkflowExecutionStatus
from temporalio.api.workflow.v1 import WorkflowExecutionInfo
from temporalio.api.workflowservice.v1 import DescribeWorkflowExecutionRequest, DescribeWorkflowExecutionResponse
from temporalio.client import Client

from ai_res.application.worker_consultation_delivery import CONSULTATION_MAX_WINDOW_SECONDS, ConsultationObservation
from ai_res.db.cas import canonical_json
from ai_res.orchestration.client import require_direct_temporal_mtls
from ai_res.orchestration.contracts import workflow_id_for
from ai_res.platform.clock import utc_now

_METADATA = "ai-res-consultation"
_DOMAIN = b"ai-res-consultation-v1\x00"
# Only the status field is used as a binary marker for signed requests.
# The Python SDK bridge retains this known field across re-encoding.
_INACTIVE = DescribeWorkflowExecutionResponse(workflow_execution_info=WorkflowExecutionInfo(
    status=WorkflowExecutionStatus.WORKFLOW_EXECUTION_STATUS_COMPLETED,
)).SerializeToString()
_ACTIVE = DescribeWorkflowExecutionResponse(workflow_execution_info=WorkflowExecutionInfo(
    status=WorkflowExecutionStatus.WORKFLOW_EXECUTION_STATUS_RUNNING,
)).SerializeToString()


class TemporalConsultationObserver:
    """Requires an mTLS Frontend client and a dedicated consultation signing key."""

    def __init__(self, client: Client, key: Ed25519PrivateKey, *, deadline: timedelta) -> None:
        if not timedelta(0) < deadline <= timedelta(seconds=CONSULTATION_MAX_WINDOW_SECONDS):
            raise ValueError("Consultation observation requires a bounded deadline")
        require_direct_temporal_mtls(client)
        if any(name.lower() == _METADATA for name in client.service_client.config.rpc_metadata):
            raise ValueError("Consultation proof must be signed per observation")
        self._client, self._key, self._deadline = client, key, deadline

    async def observe(self, observation: ConsultationObservation, *, window_id: UUID, minimum_remaining_seconds: float) -> bool:
        receipt = observation.receipt
        dispatch = observation.dispatch
        if receipt.namespace != self._client.namespace:
            return False
        if not isfinite(minimum_remaining_seconds) or not 0 <= minimum_remaining_seconds <= CONSULTATION_MAX_WINDOW_SECONDS:
            raise ValueError("Invalid consultation observation interval")
        # Round upwards so the transport cannot shorten the requested proof window.
        numerator, denominator = minimum_remaining_seconds.as_integer_ratio()
        nanos = -(-numerator * 1_000_000_000 // denominator)
        wire = canonical_json({
            "assignmentId": str(dispatch.assignment_id), "attempt": receipt.attempt,
            "expiresAtMs": int((utc_now() + self._deadline).timestamp() * 1000),
            "minimumRemainingNanos": nanos, "namespace": receipt.namespace, "operationId": str(dispatch.operation_id),
            "scheduledEventId": receipt.scheduled_event_id, "stamp": receipt.stamp, "startRequestId": str(receipt.start_request_id),
            "tokenSha256": observation.token_digest.hex(), "windowId": str(window_id), "workerRunId": str(dispatch.worker_run_id),
            "workflowRunId": str(receipt.workflow_run_id),
        }).encode()
        signed = urlsafe_b64encode(wire).rstrip(b"=")
        signature = urlsafe_b64encode(self._key.sign(_DOMAIN + signed)).rstrip(b"=")
        response = await self._client.workflow_service.describe_workflow_execution(
            DescribeWorkflowExecutionRequest(namespace=receipt.namespace, execution=WorkflowExecution(
                workflow_id=workflow_id_for(dispatch.operation_id), run_id=str(receipt.workflow_run_id),
            )),
            retry=False, timeout=self._deadline, metadata={_METADATA: (signed + b"." + signature).decode("ascii")},
        )
        decision = response.SerializeToString()
        if decision == _ACTIVE:
            return True
        if decision == _INACTIVE:
            return False
        raise RuntimeError("Consultation Activity status unavailable")
