"""DOC-091 bounded transport, using real ar2 credentials over MockTransport."""

import json
from datetime import timedelta
from hashlib import sha256
from uuid import UUID, uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ai_res.modules.iam.platform_credentials import (
    PlatformAction,
    PlatformCredentialIssuer,
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    PlatformRequest,
)
from ai_res.orchestration.contracts import OperationRef, workflow_id_for
from ai_res.orchestration.manager_workflows import BoundWorkflowCall
from ai_res.orchestration.platform_port import PlatformPermanentError, PlatformTransientError
from ai_res.platform.manager_worker_review_contract import ManagerWorkerReviewDecision, ManagerWorkerReviewSnapshot
from ai_res.runtime.platform_control_client import ManagerHttpPlatform, PlatformControlClient, PlatformWorkerReviewPending


@pytest.fixture
def review():
    operation = uuid4()
    reference = BoundWorkflowCall(
        OperationRef(str(operation), str(uuid4()), str(uuid4())), str(uuid4()), workflow_id_for(operation), str(uuid4()),
    )
    run, result, context, task = (str(uuid4()) for _ in range(4))
    snapshot = {
        "operationId": str(operation), "workerRunVersion": 3, "workerRunId": run, "workerResultId": result,
        "contextPackageVersionId": context, "qaReviewId": None,
        "reviewInput": {
            "taskId": task, "planVersionId": str(uuid4()), "planItemId": str(uuid4()),
            "contextManifestHash": "a" * 64, "sourceResultChecksum": "b" * 64,
            "sourceResult": {
                "contractVersion": "1.1", "workerRunId": run, "taskId": task, "workerRole": "REQUIREMENTS",
                "resultStatus": "COMPLETED", "summary": "Точное заключение по требованиям.", "outcome": None,
                "findings": [], "proposedChanges": [], "artifactRefs": [], "questions": [], "blockers": [],
                "risks": [], "limitations": [], "completedAt": "2026-11-27T00:00:00Z",
            },
            "acceptanceCriteria": [{"criterionId": "AC1", "description": "Evidence exists.", "verificationMethod": "MANAGER_REVIEW"}],
            "evidenceRefs": [], "verificationPlan": {
                "riskTier": "UNKNOWN", "verificationMode": "ELEVATED", "independentQaRequired": True,
                "verificationPlanHash": "c" * 64,
            }, "qa": None,
        },
    }
    _rehash(snapshot)
    decision = ManagerWorkerReviewDecision.model_validate({
        "decisionId": str(uuid4()), "inputHash": snapshot["inputHash"], "expectedWorkerRunVersion": 3,
        "workerRunId": run, "workerResultId": result, "contextPackageVersionId": context, "qaReviewId": None,
        "outcome": "ESCALATE", "evidenceRefs": [str(uuid4())], "rationale": "Mandatory independent QA is unavailable.",
        "reasonCodes": ["MANDATORY_QA_UNAVAILABLE"],
    })
    return reference, UUID(run), UUID(result), snapshot, decision


def _rehash(snapshot):
    body = {key: value for key, value in snapshot.items() if key != "inputHash"}
    snapshot["inputHash"] = sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


@pytest.fixture
def credentials():
    key = Ed25519PrivateKey.generate()
    limits = PlatformCredentialLimits(timedelta(seconds=30), timedelta(0), 16384, 8192)
    return PlatformCredentialIssuer(key, limits), PlatformCredentialVerifier([key.public_key()], limits)


def _control(client, issuer):
    # Constructor/TLS validation has its own TLS tests. Here only HTTP transport is replaced.
    control = object.__new__(PlatformControlClient)
    control._client, control._issuer = client, issuer
    control._ttl, control._timeout = timedelta(seconds=30), 1
    return control


async def _invoke(control, review, record, *, max_bytes=16384):
    reference, run, result, _, decision = review
    if record:
        return await control.record_worker_result_review(reference, decision)
    return await control.read_worker_result_review(reference, run, result, max_bytes=max_bytes)


@pytest.mark.parametrize("disclose", [False, True])
async def test_review_read_and_decision_bind_real_ar2_exact_body_and_fresh_nonce(review, credentials, disclose):
    reference, run, result, snapshot, decision = review
    decision_body = decision.model_dump(by_alias=True, mode="json")
    assert "consultationDisclosure" not in decision_body
    if disclose:
        snapshot["consultationRequestId"] = str(uuid4())
        _rehash(snapshot)
        decision_body |= {
            "inputHash": snapshot["inputHash"],
            "outcome": "ACCEPT_FOR_ORCHESTRATION",
            "consultationDisclosure": {"coordinationRequestId": str(uuid4()), "findingIds": ["F-1"], "limitationIndexes": [],
                                       "projectionSha256": "d" * 64},
        }
        decision = ManagerWorkerReviewDecision.model_validate(decision_body)
        review = reference, run, result, snapshot, decision
    issuer, verifier = credentials
    nonces, bodies = set(), []

    def respond(request):
        record = request.url.path.endswith("worker-result-review-decision")
        action = PlatformAction.RECORD_WORKER_RESULT_REVIEW if record else PlatformAction.READ_WORKER_RESULT_REVIEW
        proof = verifier.verify(
            request.headers["authorization"].split(" ")[1], PlatformRequest(action, UUID(reference.operation.operation_id), request.content),
            received_method=request.method, received_path=request.url.raw_path, received_query=request.url.query,
        )
        assert proof is not None and proof.assignment_id == UUID(reference.assignment_id)
        assert proof.nonce not in nonces
        nonces.add(proof.nonce)
        body = json.loads(request.content)
        assert body == {
            "workflowId": reference.workflow_id, "workflowRunId": reference.workflow_run_id,
            **({"decision": decision_body} if record
               else {"workerRunId": str(run), "workerResultId": str(result),
                     **({"includeConsultation": True} if disclose else {})}),
        }
        bodies.append(request.content)
        data = {"operationId": reference.operation.operation_id, "decisionId": str(decision.decision_id), "outcome": decision.outcome} if record else snapshot
        return httpx.Response(200, headers={"Cache-Control": "no-store"}, json=data)

    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(respond)) as client:
        control = _control(client, issuer)
        platform = ManagerHttpPlatform(control, None, **({"consultation_review": True} if disclose else {}))
        actual = await platform.read_worker_result_review(reference, run, result, max_bytes=16384)
        assert isinstance(actual, ManagerWorkerReviewSnapshot)
        assert actual.consultation_request_id == (UUID(snapshot["consultationRequestId"]) if disclose else None)
        assert actual.worker_run_id == run and actual.worker_result_id == result and actual.input_hash == snapshot["inputHash"]
        for _ in range(2):
            assert await _invoke(control, review, True) == decision.decision_id
    assert len(nonces) == 3 and bodies[1] == bodies[2]


@pytest.mark.parametrize("limit", [0, -1, True, 1.5, None])
async def test_review_read_requires_explicit_positive_integer_budget_before_io(review, credentials, limit):
    calls = []
    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(lambda request: calls.append(request))) as client:
        with pytest.raises(PlatformPermanentError):
            await _invoke(_control(client, credentials[0]), review, False, max_bytes=limit)
    assert calls == []


async def test_review_read_budget_is_required(review, credentials):
    reference, run, result, _, _ = review
    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(lambda _: None)) as client:
        with pytest.raises(TypeError):
            await _control(client, credentials[0]).read_worker_result_review(reference, run, result)


@pytest.mark.parametrize("record", [False, True])
@pytest.mark.parametrize(("status", "headers", "content", "failure"), [
    (409, {}, b'{"code":"STALE_VERSION"}', PlatformPermanentError),
    (409, {}, b'{"code":"OPERATION_NOT_READY"}', PlatformPermanentError),
    (503, {}, b"{}", PlatformTransientError),
    (302, {"Location": "https://other.test"}, b"", PlatformPermanentError),
    (200, {}, b"{}", PlatformPermanentError),
    (200, {"Cache-Control": "public"}, b"{}", PlatformPermanentError),
    (200, {"Cache-Control": "no-store", "Content-Encoding": "gzip"}, b"{}", PlatformPermanentError),
    (200, {"Cache-Control": "no-store"}, b'{"operationId":"first","operationId":"second"}', PlatformPermanentError),
    (200, {"Cache-Control": "no-store"}, b"[]", PlatformPermanentError),
])
async def test_review_transport_rejects_unsafe_or_conflicting_responses(review, credentials, record, status, headers, content, failure):
    calls = []

    def respond(request):
        calls.append(request.url.host)
        return httpx.Response(status, headers=headers, stream=httpx.ByteStream(content))

    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(failure):
            await _invoke(_control(client, credentials[0]), review, record)
    assert calls == ["platform.test"]


@pytest.mark.parametrize("mutation", ["hash", "operation", "run", "result", "source_run", "source_task", "unknown", "nested_unknown"])
async def test_review_read_rejects_tampered_foreign_and_unknown_fields(review, credentials, mutation):
    snapshot = review[3]
    if mutation == "hash":
        snapshot["reviewInput"]["sourceResult"]["summary"] = "Changed after hashing"
    else:
        if mutation in {"operation", "run", "result"}:
            snapshot[{"operation": "operationId", "run": "workerRunId", "result": "workerResultId"}[mutation]] = str(uuid4())
        elif mutation in {"source_run", "source_task"}:
            snapshot["reviewInput"]["sourceResult"]["workerRunId" if mutation == "source_run" else "taskId"] = str(uuid4())
        elif mutation == "unknown":
            snapshot["unapprovedText"] = "Not part of the projection"
        else:
            snapshot["reviewInput"]["sourceResult"]["unapprovedText"] = "Not part of the projection"
        _rehash(snapshot)
    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(
        lambda _: httpx.Response(200, headers={"Cache-Control": "no-store"}, json=snapshot),
    )) as client:
        with pytest.raises(PlatformPermanentError):
            await _invoke(_control(client, credentials[0]), review, False)


async def test_review_read_enforces_exact_wire_byte_budget(review, credentials):
    encoded = json.dumps(review[3], ensure_ascii=False).encode()
    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(
        lambda _: httpx.Response(200, headers={"Cache-Control": "no-store"}, content=encoded),
    )) as client:
        control = _control(client, credentials[0])
        assert (await _invoke(control, review, False, max_bytes=len(encoded))).input_hash == review[3]["inputHash"]
        with pytest.raises(PlatformPermanentError):
            await _invoke(control, review, False, max_bytes=len(encoded) - 1)


@pytest.mark.parametrize("mutation", ["operationId", "decisionId", "outcome", "unknown"])
async def test_review_decision_receipt_binds_operation_id_and_outcome(review, credentials, mutation):
    reference, _, _, _, decision = review
    receipt = {"operationId": reference.operation.operation_id, "decisionId": str(decision.decision_id), "outcome": decision.outcome}
    receipt[mutation] = "REQUIRE_REWORK" if mutation == "outcome" else str(uuid4())
    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(
        lambda _: httpx.Response(200, headers={"Cache-Control": "no-store"}, json=receipt),
    )) as client:
        with pytest.raises(PlatformPermanentError):
            await _invoke(_control(client, credentials[0]), review, True)


@pytest.mark.parametrize(("field", "value"), [
    ("outcome", "HUMAN_APPROVED"), ("expected_worker_run_version", True), ("input_hash", "not-a-hash"),
    ("reason_codes", ("UNKNOWN_CODE",)), ("rationale", " "),
])
async def test_review_decision_model_copy_is_revalidated_before_io(review, credentials, field, value):
    reference, _, _, _, decision = review
    calls = []
    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(lambda request: calls.append(request))) as client:
        with pytest.raises(PlatformPermanentError):
            await _control(client, credentials[0]).record_worker_result_review(reference, decision.model_copy(update={field: value}))
    assert calls == []


@pytest.mark.parametrize("coordination", [False, True])
async def test_existing_non_review_conflict_retries_are_preserved(review, credentials, coordination):
    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(
        lambda _: httpx.Response(409, headers={"Content-Type": "application/problem+json"},
                                 json={"status": 409, "code": "OPERATION_NOT_READY"}),
    )) as client:
        control = _control(client, credentials[0])
        with pytest.raises(PlatformTransientError):
            if coordination:
                await control.read_coordination_request(review[0], uuid4(), uuid4())
            else:
                await control.call(review[0], PlatformAction.ACKNOWLEDGE_START)


async def test_existing_acknowledgement_response_does_not_gain_new_cache_contract(review, credentials):
    reference = review[0]
    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(
        lambda _: httpx.Response(200, json={"operationId": reference.operation.operation_id, "status": "RUNNING"}),
    )) as client:
        assert (await _control(client, credentials[0]).call(reference, PlatformAction.ACKNOWLEDGE_START)).status == "RUNNING"


@pytest.mark.parametrize("record", [False, True])
async def test_only_unpaid_review_read_404_is_typed_pending(review, credentials, record):
    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(
        lambda _: httpx.Response(404, content=b"not authorized or not projected"),
    )) as client:
        with pytest.raises(PlatformPermanentError) as caught:
            await _invoke(_control(client, credentials[0]), review, record)
    assert isinstance(caught.value, PlatformWorkerReviewPending) is not record


@pytest.mark.parametrize("mode", ["legacy", "found", "hidden", "changed", "extra"])
async def test_primary_review_receipt_is_opt_in_and_exact(review, credentials, mode):
    reference, run, result, _, decision = review
    issuer, verifier = credentials
    calls = []
    refs = {"workerRunId": str(run), "workerResultId": str(result)}

    def respond(request):
        calls.append(request)
        proof = verifier.verify(request.headers["authorization"].split(" ")[1],
            PlatformRequest(PlatformAction.READ_WORKER_RESULT_REVIEW, UUID(reference.operation.operation_id), request.content),
            received_method=request.method, received_path=request.url.raw_path, received_query=request.url.query)
        assert proof is not None and str(proof.assignment_id) == reference.assignment_id
        assert json.loads(request.content) == refs | {"workflowId": reference.workflow_id, "workflowRunId": reference.workflow_run_id,
                                                     "receiptDecisionId": str(decision.decision_id)}
        if mode == "hidden":
            return httpx.Response(404, json={"code": "RESOURCE_NOT_FOUND"})
        data = refs | {"operationId": reference.operation.operation_id, "decisionId": str(decision.decision_id)}
        if mode == "changed":
            data["decisionId"] = str(uuid4())
        if mode == "extra":
            data["outcome"] = "REQUIRE_REWORK"
        return httpx.Response(200, headers={"Cache-Control": "no-store"}, json=data)

    async with httpx.AsyncClient(base_url="https://platform.test", transport=httpx.MockTransport(respond)) as http:
        platform = ManagerHttpPlatform(_control(http, issuer), None, primary_review_receipts=mode != "legacy")
        if mode in {"changed", "extra"}:
            with pytest.raises(PlatformPermanentError):
                await platform.has_primary_review_receipt(reference, run, result, decision.decision_id)
        else:
            assert await platform.has_primary_review_receipt(reference, run, result, decision.decision_id) is (mode == "found")
    assert len(calls) == int(mode != "legacy")
