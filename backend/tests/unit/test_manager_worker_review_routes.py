"""Signed DOC-091 transport validates its exact route and bounded typed body."""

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


@pytest.mark.parametrize("action", [PlatformAction.READ_WORKER_RESULT_REVIEW, PlatformAction.RECORD_WORKER_RESULT_REVIEW,
                                    PlatformAction.RECORD_QA_RESULT_REVIEW])
async def test_manager_review_route_validates_signed_body_and_preserves_receipt(action):
    operation, run, result, assignment = uuid4(), uuid4(), uuid4(), uuid4()
    key = Ed25519PrivateKey.generate()
    limits = PlatformCredentialLimits(timedelta(seconds=30), timedelta(0), 8192, 8192)
    issuer = PlatformCredentialIssuer(key, limits)
    verifier = PlatformCredentialVerifier([key.public_key()], limits)
    body = {"workflowId": workflow_id_for(operation), "workflowRunId": str(uuid4())}
    if action is not PlatformAction.READ_WORKER_RESULT_REVIEW:
        body["decision"] = {
            "decisionId": str(uuid4()), "workerRunId": str(run), "workerResultId": str(result),
            "contextPackageVersionId": str(uuid4()), "qaReviewId": None,
            "inputHash": "a" * 64, "expectedWorkerRunVersion": 3, "outcome": "ESCALATE",
            "evidenceRefs": [str(uuid4())], "rationale": "Independent QA is required.", "reasonCodes": ["MANDATORY_QA_UNAVAILABLE"],
        }
    else:
        body.update(workerRunId=str(run), workerResultId=str(result))
    control = AsyncMock()
    expected = {"operationId": str(operation), "fixture": "bounded backend projection"}
    control.execute.return_value = expected
    app = create_platform_v2_app(control, verifier, max_body_bytes=8192, body_timeout_seconds=1)

    async def send(payload, *, signed=None):
        raw = json.dumps(payload).encode()
        request = PlatformRequest(action, operation, raw if signed is None else signed)
        token = issuer.issue(request, assignment_id=assignment, ttl=timedelta(seconds=30))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
            return await client.post(request.path, content=raw, headers={"Authorization": f"Bearer {token}"})

    response = await send(body)
    assert response.status_code == 200 and response.json() == expected
    assert response.headers["Cache-Control"] == "no-store"
    command = control.execute.await_args.args[1]
    assert command.worker_review.action is action
    assert (command.worker_review.worker_run_id, command.worker_review.worker_result_id) == (run, result)
    control.execute.reset_mock()
    assert (await send(body | {"userId": str(uuid4())})).status_code == 422
    assert (await send(body, signed=b"{}")).status_code == 401
    control.execute.assert_not_awaited()
    if action is PlatformAction.READ_WORKER_RESULT_REVIEW:
        receipt = body | {"receiptDecisionId": str(uuid4())}
        assert (await send(receipt | {"includeConsultation": True})).status_code == 422
        assert (await send(receipt | {"receiptDecisionId": None})).status_code == 422
        assert (await send(receipt, signed=json.dumps(body).encode())).status_code == 401
        control.execute.assert_not_awaited()
        assert (await send(receipt)).status_code == 200
        assert str(control.execute.await_args.args[1].worker_review.receipt_decision_id) == receipt["receiptDecisionId"]
