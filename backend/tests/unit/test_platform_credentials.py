"""ar2 binds the exact private request and stays separate from ar1."""
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ai_res.modules.iam.platform_credentials import (
    _DOMAIN,
    PlatformAction,
    PlatformCredentialIssuer,
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    PlatformRequest,
    VerifiedWorkerAttemptCredential,
    VerifiedWorkerReadInputCredential,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
    _encode,
)
from ai_res.modules.iam.service_tokens import ServiceTokenIssuer
from ai_res.platform.ports import ServiceName

TTL = timedelta(seconds=30)
NOW = datetime(2026, 11, 18, tzinfo=UTC)


@pytest.fixture
def credentials():
    key = Ed25519PrivateKey.generate()
    limits = PlatformCredentialLimits(TTL, timedelta(seconds=2), 256, 2048)
    clock = lambda: NOW  # noqa: E731 - fixed boundary for issuer and verifier
    request = PlatformRequest(PlatformAction.ACKNOWLEDGE_START, uuid4(), b'{"workflowId":"fixture"}')
    issuer = PlatformCredentialIssuer(key, limits, clock=clock)
    verifier = PlatformCredentialVerifier([key.public_key()], limits, clock=clock)
    return key, limits, issuer, verifier, request


def verify(verifier, token, request, *, method="POST", path=None, query=b""):
    return verifier.verify(token, request, received_method=method, received_path=path or request.path.encode(), received_query=query)


def test_worker_ar2_binds_exact_run_route_body_and_assignment(credentials):
    manager_key, limits, _, manager_verifier, manager_request = credentials
    key = Ed25519PrivateKey.generate()
    issuer = WorkerPlatformCredentialIssuer(key, limits, clock=lambda: NOW)
    verifier = PlatformCredentialVerifier([manager_key.public_key()], limits, worker_keys=[key.public_key()], clock=lambda: NOW)
    request = WorkerPlatformRequest(WorkerPlatformAction.CHECKPOINT_READ, uuid4(), b'{"checkpointId":"existing"}')
    assignment = uuid4()
    token = issuer.issue(request, assignment_id=assignment, ttl=TTL)

    def verify_worker(bound, gate=verifier):
        return gate.verify_worker(token, bound, received_method="POST", received_path=bound.path.encode(), received_query=b"")

    accepted = verify_worker(request)
    assert accepted is not None and accepted.issuer is ServiceName.WORKER_RUNTIME and accepted.assignment_id == assignment
    assert verify_worker(replace(request, worker_run_id=uuid4())) is None
    assert verify_worker(replace(request, action=WorkerPlatformAction.CHECKPOINT_WRITE)) is None
    assert verify_worker(replace(request, body=b"{}")) is None
    assert verify_worker(request, manager_verifier) is None
    assert verify(verifier, token, manager_request) is None
    with pytest.raises(ValueError, match="separate identity"):
        PlatformCredentialVerifier([manager_key.public_key()], limits, worker_keys=[manager_key.public_key()])


def test_worker_read_input_ar2_requires_attempt_proof(credentials):
    manager_key, limits, _, _, _ = credentials
    key = Ed25519PrivateKey.generate()
    issuer = WorkerPlatformCredentialIssuer(key, limits, clock=lambda: NOW)
    verifier = PlatformCredentialVerifier([manager_key.public_key()], limits, worker_keys=[key.public_key()], clock=lambda: NOW)
    request = WorkerPlatformRequest(WorkerPlatformAction.READ_INPUT, uuid4(), b"{}")
    assignment = uuid4()
    digest = bytes.fromhex("ab" * 32)
    with pytest.raises(ValueError, match="attempt proof"):
        issuer.issue(request, assignment_id=assignment, ttl=TTL)
    with pytest.raises(ValueError, match="attempt proof"):
        issuer.issue(request, assignment_id=assignment, ttl=TTL, task_token_digest=digest[:-1])
    with pytest.raises(ValueError, match="attempt proof"):
        issuer.issue(replace(request, action=WorkerPlatformAction.STORE_RESULT), assignment_id=assignment, ttl=TTL, task_token_digest=digest)

    def checked(token, bound=request):
        return verifier.verify_worker(token, bound, received_method="POST", received_path=bound.path.encode(), received_query=b"")

    token = issuer.issue(request, assignment_id=assignment, ttl=TTL, task_token_digest=digest)
    accepted = checked(token)
    assert isinstance(accepted, VerifiedWorkerReadInputCredential) and accepted.task_token_digest == digest
    assert checked(token, replace(request, body=b"[]")) is None
    for extra in ({}, {"taskTokenSha256": digest.hex().upper()}, {"taskTokenSha256": 12}):
        malformed = issuer._issue(request, TTL, ServiceName.WORKER_RUNTIME, "WORKER_PLATFORM_API", {"assignmentId": str(assignment), **extra})
        assert checked(malformed) is None


def test_worker_read_input_rejects_deeply_nested_signed_claims(credentials):
    key, limits, _, _, _ = credentials
    verifier = PlatformCredentialVerifier([], replace(limits, max_token_bytes=8192), worker_keys=[key.public_key()], clock=lambda: NOW)
    request = WorkerPlatformRequest(WorkerPlatformAction.READ_INPUT, uuid4(), b"{}")
    claims = b"[" * 1500 + b"null" + b"]" * 1500
    signed = ("ar2." + _encode(claims)).encode("ascii")
    token = signed.decode("ascii") + "." + _encode(key.sign(_DOMAIN + signed))
    credential = verifier.verify_worker(token, request, received_method="POST", received_path=request.path.encode(), received_query=b"")
    assert credential is None


@pytest.mark.parametrize("action", [action for action in WorkerPlatformAction if action is not WorkerPlatformAction.READ_INPUT])
def test_worker_effect_requires_the_bound_ar2_variant(credentials, action):
    key, limits, _, _, _ = credentials
    issuer = WorkerPlatformCredentialIssuer(key, limits, clock=lambda: NOW)
    verifier = PlatformCredentialVerifier([], limits, worker_keys=[key.public_key()], clock=lambda: NOW)
    request = WorkerPlatformRequest(action, uuid4(), b"{}")
    assignment, digest = uuid4(), b"x" * 32

    def checked(token, bound=request, *, require_attempt=True):
        return verifier.verify_worker(
            token, bound, received_method="POST", received_path=bound.path.encode(), received_query=b"", require_attempt=require_attempt,
        )

    legacy = issuer.issue(request, assignment_id=assignment, ttl=TTL)
    assert checked(legacy, require_attempt=False) is not None
    assert checked(legacy) is None
    with pytest.raises(ValueError, match="attempt proof"):
        issuer.issue_bound(request, assignment_id=assignment, ttl=TTL, task_token_digest=digest[:-1])
    token = issuer.issue_bound(request, assignment_id=assignment, ttl=TTL, task_token_digest=digest)
    accepted = checked(token)
    assert isinstance(accepted, VerifiedWorkerAttemptCredential) and accepted.task_token_digest == digest
    assert checked(token, replace(request, action=WorkerPlatformAction.READ_INPUT)) is None
    assert checked(token, replace(request, body=b"[]")) is None


def test_exact_bound_request_and_distinct_nonces_on_semantic_retry(credentials):
    _, _, issuer, verifier, request = credentials
    assignment = uuid4()
    first = verify(verifier, issuer.issue(request, assignment_id=assignment, ttl=TTL), request)
    second = verify(verifier, issuer.issue(request, assignment_id=assignment, ttl=TTL), request)
    assert first is not None and second is not None
    assert first.assignment_id == second.assignment_id == assignment
    assert first.nonce != second.nonce
    assert first.expires_at == NOW + TTL


def test_changed_request_or_transport_shape_denies(credentials):
    _, _, issuer, verifier, request = credentials
    token = issuer.issue(request, assignment_id=uuid4(), ttl=TTL)
    for change in (
        replace(request, body=request.body + b" "),
        replace(request, action=PlatformAction.RECORD_FAILURE),
        replace(request, operation_id=uuid4()),
    ):
        assert verify(verifier, token, change) is None
    assert verify(verifier, token, request, method="GET") is None
    assert verify(verifier, token, request, path=request.path.encode() + b"?unexpected=1") is None
    assert verify(verifier, token, request, query=b"unexpected=1") is None


def test_expiry_bad_signature_wrong_key_and_ar1_fail_closed(credentials):
    key, limits, issuer, verifier, request = credentials
    token = issuer.issue(request, assignment_id=uuid4(), ttl=TTL)
    expired = PlatformCredentialVerifier([key.public_key()], limits, clock=lambda: NOW + TTL)
    wrong_key = PlatformCredentialVerifier([Ed25519PrivateKey.generate().public_key()], limits, clock=lambda: NOW)
    for target in (expired, wrong_key):
        assert verify(target, token, request) is None
    assert verify(verifier, token + "=", request) is None
    ar1 = ServiceTokenIssuer(ServiceName.MANAGER_RUNTIME, key, max_ttl=TTL, clock=lambda: NOW)
    assert verify(verifier, ar1.issue(ServiceName.API, TTL), request) is None
