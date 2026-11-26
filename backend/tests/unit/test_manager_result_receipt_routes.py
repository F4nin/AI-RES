"""NCP-31 binds recovery to the signed assignment route and exact dispatch tuple."""

import json
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ai_res.api.platform_v2 import create_platform_v2_app
from ai_res.modules.iam.platform_credentials import (
    PlatformAction,
    PlatformCredentialIssuer,
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    PlatformRequest,
)
from ai_res.orchestration.contracts import workflow_id_for


@pytest.mark.parametrize("found", [False, True])
async def test_recovery_route_rejects_selectors_tampering_and_other_action(found):
    operation, run, dispatch, evaluation, assignment = (uuid4() for _ in range(5))
    key = Ed25519PrivateKey.generate()
    limits = PlatformCredentialLimits(timedelta(seconds=30), timedelta(0), 4096, 4096)
    issuer, verifier = PlatformCredentialIssuer(key, limits), PlatformCredentialVerifier([key.public_key()], limits)
    control = AsyncMock()
    expected = {"operationId": str(operation), "workerRunId": str(run), "status": "FOUND" if found else "WAITING"}
    if found:
        expected["workerResultId"] = str(uuid4())
    control.execute.return_value = expected
    app = create_platform_v2_app(control, verifier, max_body_bytes=4096, body_timeout_seconds=1)
    body = {
        "workflowId": workflow_id_for(operation), "workflowRunId": str(uuid4()), "workerRunId": str(run),
        "workerDispatchAssignmentId": str(dispatch), "readinessEvaluationId": str(evaluation),
    }

    async def send(payload, *, signed_body=None, action=PlatformAction.READ_WORKER_RESULT_RECEIPT):
        raw = json.dumps(payload).encode()
        request = PlatformRequest(action, operation, raw if signed_body is None else signed_body)
        token = issuer.issue(request, assignment_id=assignment, ttl=timedelta(seconds=30))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
            return await client.post(f"/internal/v4/operations/{operation}/worker-result-receipt", content=raw,
                                     headers={"Authorization": f"Bearer {token}"})

    response = await send(body)
    assert response.status_code == 200 and response.json() == expected and response.headers["Cache-Control"] == "no-store"
    command = control.execute.await_args.args[1]
    assert command.worker_receipt.action is PlatformAction.READ_WORKER_RESULT_RECEIPT
    assert (command.worker_receipt.worker_run_id, command.worker_receipt.worker_dispatch_assignment_id,
            command.worker_receipt.readiness_evaluation_id) == (run, dispatch, evaluation)
    control.execute.reset_mock()
    assert (await send(body | {"workerResultId": str(uuid4())})).status_code == 422
    assert (await send(body | {"userId": str(uuid4())})).status_code == 422
    assert (await send(body, signed_body=b"{}")).status_code == 401
    assert (await send(body, action=PlatformAction.READ_WORKER_RESULT_REVIEW)).status_code == 401
    control.execute.assert_not_awaited()
