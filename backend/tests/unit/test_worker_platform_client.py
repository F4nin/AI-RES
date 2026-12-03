import json
from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ai_res.modules.iam.platform_credentials import (
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    VerifiedWorkerAttemptCredential,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
)
from ai_res.orchestration.platform_port import PlatformPermanentError, PlatformTransientError
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.runtime.worker_platform_client import HttpWorkerRunPlatform, WorkerPlatformTransport

TTL = timedelta(seconds=30)
DIGEST = b"w" * 32


@pytest.fixture
def worker_platform():
    key = Ed25519PrivateKey.generate()
    limits = PlatformCredentialLimits(TTL, timedelta(seconds=1), 2048, 4096)
    return WorkerPlatformCredentialIssuer(key, limits), PlatformCredentialVerifier([], limits, worker_keys=[key.public_key()])


def _platform(client, issuer, dispatch, *, response_bytes=4096):
    return HttpWorkerRunPlatform(WorkerPlatformTransport(
        client, issuer, dispatch, task_token_digest=DIGEST, ttl=TTL, timeout_seconds=1, max_response_bytes=response_bytes,
    ))


@pytest.mark.asyncio
async def test_worker_input_and_result_use_exact_attempt_and_fresh_nonces(worker_platform):
    issuer, verifier = worker_platform
    dispatch = WorkerDispatch(uuid4(), uuid4(), uuid4(), uuid4(), uuid4())
    result_id, model_profile = uuid4(), uuid4()
    nonces = set()

    def respond(request: httpx.Request) -> httpx.Response:
        action = WorkerPlatformAction.READ_INPUT if request.url.path.endswith("/input") else WorkerPlatformAction.STORE_RESULT
        proof = verifier.verify_worker(
            request.headers["authorization"].split(" ")[1], WorkerPlatformRequest(action, dispatch.worker_run_id, request.content),
            received_method=request.method, received_path=request.url.raw_path, received_query=request.url.query, require_attempt=True,
        )
        assert isinstance(proof, VerifiedWorkerAttemptCredential)
        assert proof.task_token_digest == DIGEST and proof.assignment_id == dispatch.assignment_id
        assert proof.nonce not in nonces
        nonces.add(proof.nonce)
        body = json.loads(request.content)
        assert body == {
            "operationId": str(dispatch.operation_id), "assignmentId": str(dispatch.assignment_id),
            "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
            **({} if action is WorkerPlatformAction.READ_INPUT else {"result": {"summary": "fixture"}, "idempotencyKey": "same-key"}),
        }
        data = {
            "envelope": {"workerRunId": str(dispatch.worker_run_id)}, "modelProfileId": str(model_profile),
            "modelPurpose": "worker", "dataClassification": "INTERNAL", "budgetScope": "issued-scope",
            "maxOutputTokens": 14, "timeoutSeconds": 1.5, "existingResultId": str(result_id),
        } if action is WorkerPlatformAction.READ_INPUT else {"id": str(result_id)}
        return httpx.Response(200, headers={"Cache-Control": "no-store"}, json=data)

    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.MockTransport(respond)) as client:
        platform = _platform(client, issuer, dispatch)
        inputs = await platform.input_for(dispatch)
        assert inputs.existing_result_id == result_id and inputs.model_profile_id == model_profile
        assert inputs.limits.max_output_tokens == 14 and inputs.source_excerpts == ()
        for _ in range(2):
            assert await platform.record_result(dispatch, {"summary": "fixture"}, idempotency_key="same-key") == result_id
        with pytest.raises(PlatformPermanentError, match="different assignment"):
            await platform.input_for(replace(dispatch, assignment_id=uuid4()))
    assert len(nonces) == 3


@pytest.mark.asyncio
async def test_worker_notice_retry_keeps_body_and_signs_a_fresh_nonce(worker_platform):
    issuer, verifier = worker_platform
    dispatch = WorkerDispatch(uuid4(), uuid4(), uuid4(), uuid4(), uuid4())
    notice_id = uuid4()
    notice = {"noticeId": str(notice_id), "message": "An input is missing"}
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        proof = verifier.verify_worker(
            request.headers["authorization"].split(" ")[1], WorkerPlatformRequest(WorkerPlatformAction.STORE_NOTICE, dispatch.worker_run_id, request.content),
            received_method=request.method, received_path=request.url.raw_path, received_query=request.url.query, require_attempt=True,
        )
        assert isinstance(proof, VerifiedWorkerAttemptCredential)
        assert proof.task_token_digest == DIGEST and proof.assignment_id == dispatch.assignment_id
        assert json.loads(request.content) == {
            "notice": notice, "idempotencyKey": "same-key", "operationId": str(dispatch.operation_id),
            "assignmentId": str(dispatch.assignment_id), "readinessEvaluationId": str(dispatch.readiness_evaluation_id),
            "runGrantId": str(dispatch.run_grant_id),
        }
        requests.append((proof.nonce, request.content))
        return httpx.Response(200, headers={"Cache-Control": "no-store"}, json={"id": str(notice_id)})

    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.MockTransport(respond)) as client:
        platform = _platform(client, issuer, dispatch)
        for _ in range(2):
            assert await platform.record_notice(dispatch, notice, idempotency_key="same-key") == notice_id
        with pytest.raises(PlatformPermanentError, match="different assignment"):
            await platform.record_notice(replace(dispatch, assignment_id=uuid4()), notice, idempotency_key="same-key")
    assert len(requests) == 2 and requests[0][0] != requests[1][0] and requests[0][1] == requests[1][1]


@pytest.mark.parametrize(("status", "headers", "content", "failure"), [
    (302, {"Location": "https://untrusted.test/"}, b"", PlatformPermanentError),
    (503, {}, b"", PlatformTransientError),
    (200, {"Cache-Control": "public"}, b"{}", PlatformPermanentError),
    (200, {"Cache-Control": "no-store"}, b" " * 150, PlatformPermanentError),
    (200, {"Cache-Control": "no-store"}, b'{"id":"first","id":"second"}', PlatformPermanentError),
])
@pytest.mark.asyncio
async def test_worker_platform_does_not_accept_redirects_or_invalid_responses(worker_platform, status, headers, content, failure):
    issuer, _ = worker_platform
    dispatch = WorkerDispatch(uuid4(), uuid4(), uuid4(), uuid4(), uuid4())
    calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        return httpx.Response(status, headers=headers, content=content)

    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.MockTransport(respond), follow_redirects=True) as client:
        with pytest.raises(failure):
            await _platform(client, issuer, dispatch, response_bytes=128).input_for(dispatch)
    assert calls == ["worker.test"]


@pytest.mark.parametrize("case", ["ok", "other_request", "quote", "null_checksum", "other_assignment"])
async def test_consultation_read_binds_source_attempt_and_one_request(worker_platform, case):
    issuer, verifier = worker_platform
    dispatch = WorkerDispatch(uuid4(), uuid4(), uuid4(), uuid4(), uuid4())
    request_id, result_id = uuid4(), uuid4()
    nonces = set()

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/internal/v1/worker-runs/{dispatch.worker_run_id}/consultation-result/read"
        proof = verifier.verify_worker(
            request.headers["authorization"].split(" ")[1],
            WorkerPlatformRequest(WorkerPlatformAction.READ_CONSULTATION_RESULT, dispatch.worker_run_id, request.content),
            received_method=request.method, received_path=request.url.raw_path, received_query=request.url.query, require_attempt=True,
        )
        assert isinstance(proof, VerifiedWorkerAttemptCredential)
        assert proof.task_token_digest == DIGEST and proof.assignment_id == dispatch.assignment_id and proof.nonce not in nonces
        nonces.add(proof.nonce)
        assert json.loads(request.content) == {
            "coordinationRequestId": str(request_id), "operationId": str(dispatch.operation_id), "assignmentId": str(dispatch.assignment_id),
            "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
        }
        evidence = {"objectType": "SourceVersion", "objectId": str(uuid4()), "versionId": str(uuid4())}
        if case == "quote":
            evidence["quote"] = "Unapproved source text."
        if case == "null_checksum":
            evidence["checksum"] = None
        return httpx.Response(200, headers={"Cache-Control": "no-store"}, json={
            "coordinationRequestId": str(uuid4() if case == "other_request" else request_id), "workerResultId": str(result_id),
            "findings": [{"findingId": "F-1", "classification": "FACT", "statement": "Approved finding.", "evidenceRefs": [evidence]}],
            "limitations": ["Limited scope."],
        })

    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.MockTransport(respond)) as client:
        platform = _platform(client, issuer, dispatch)
        if case == "ok":
            for _ in range(2):
                result = await platform.read_consultation_result(dispatch, request_id)
                assert result.worker_result_id == result_id and result.findings[0].finding_id == "F-1"
        else:
            candidate = replace(dispatch, assignment_id=uuid4()) if case == "other_assignment" else dispatch
            with pytest.raises(PlatformPermanentError):
                await platform.read_consultation_result(candidate, request_id)
    assert len(nonces) == {"ok": 2, "other_request": 1, "quote": 1, "null_checksum": 1, "other_assignment": 0}[case]
