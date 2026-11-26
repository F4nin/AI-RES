"""DOC-088 result authority uses the real Worker Backend role and native receipt store."""

import json
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import text

from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_policy import WorkerInputPolicy
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.modules.iam.platform_credentials import (
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
)
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.platform.ports import Effect, PolicyRequest
from ai_res.platform.problems import ErrorCode, ProblemError

from .test_repositories import ORG_A, PRJ_A, engine_for, spec, world  # noqa: F401
from .test_worker_checkpoint_authority import _assigned_worker

pytestmark = pytest.mark.postgres
_RESULT = WorkerPlatformAction.STORE_RESULT
_CHECKPOINT = WorkerPlatformAction.CHECKPOINT_READ


@pytest.mark.parametrize("granted", [True, False])
async def test_store_result_authority_is_exact_and_post_start(world, engine_for, granted):  # noqa: F811
    api = create_session_factory(engine_for("ai_res_api"))
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    dispatch, workflow_run, lease_id = await _assigned_worker(world, api, None if granted else _RESULT, additional_actions=(_RESULT,))
    policy = WorkerInputPolicy(api, policy_version="p1")
    observations: list[PolicyRequest] = []

    class RecordingPolicy:
        async def decide(self, request: PolicyRequest):
            observations.append(request)
            return await policy.decide(request)

    ttl = timedelta(seconds=30)
    key = Ed25519PrivateKey.generate()
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = WorkerPlatformCredentialIssuer(key, limits)
    authority = WorkerInputAuthority(
        worker, PlatformCredentialVerifier([], limits, worker_keys=[key.public_key()]), RecordingPolicy(), policy_timeout_seconds=1,
    )
    scope = {
        "assignmentId": str(dispatch.assignment_id), "operationId": str(dispatch.operation_id),
        "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
    }
    raw = json.dumps(scope | {"idempotencyKey": "result:fixture", "result": {"workerRunId": str(dispatch.worker_run_id)}}).encode()
    request = WorkerPlatformRequest(_RESULT, dispatch.worker_run_id, raw)
    result_path = request.path.encode()
    first, second = b"r" * 32, b"s" * 32

    def register(digest, attempt):
        with world.connect("ai_res_platform_api") as connection:
            assert connection.execute("""
                SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,'fixture',%s,%s,19,%s)
            """, (
                dispatch.assignment_id, dispatch.operation_id, workflow_run, dispatch.worker_run_id,
                dispatch.readiness_evaluation_id, dispatch.run_grant_id, f"worker-run-{dispatch.worker_run_id}", digest, attempt,
            )).fetchone() == (True,)

    def sign_result(digest):
        return issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=digest)

    async def authorize(token, *, body=raw):
        return await authority.authorize_result(dispatch.worker_run_id, token, body, method="POST", path=result_path, query=b"")

    register(first, 1)
    with pytest.raises(ProblemError) as before_start:
        await authorize(sign_result(first))
    assert before_start.value.code is ErrorCode.RESOURCE_NOT_FOUND and not observations

    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        runs = WorkerRunRepository(uow.session)
        waiting = await runs.get(dispatch.worker_run_id)
        assert waiting is not None
        await uow.session.execute(text("""
            SELECT set_config('app.revalidated_worker_dispatch_lease',:lease,true),
                   set_config('app.worker_start_assignment',:assignment,true),
                   set_config('app.worker_start_token_digest',:digest,true)
        """), {"lease": str(lease_id), "assignment": str(dispatch.assignment_id), "digest": first.hex()})
        await runs.start(waiting, dispatch.readiness_evaluation_id, spec("worker_run.started"))
        started = await runs.get(dispatch.worker_run_id)
        assert started is not None
        await runs.transition(started, "RUNNING", spec("worker_run.resumed"))

    unbound = issuer.issue(request, assignment_id=dispatch.assignment_id, ttl=ttl)
    with pytest.raises(ProblemError) as legacy:
        await authorize(unbound)
    assert legacy.value.code is ErrorCode.AUTHENTICATION_REQUIRED
    with pytest.raises(ProblemError) as changed_signed_body:
        await authorize(sign_result(first), body=raw + b" ")
    assert changed_signed_body.value.code is ErrorCode.AUTHENTICATION_REQUIRED
    for invalid_result in (
        {"idempotencyKey": "fixture", "result": []}, {"idempotencyKey": "", "result": {}}, {"result": {}},
        {"idempotencyKey": "fixture", "result": {"number": float("nan")}},
    ):
        malformed = replace(request, body=json.dumps(scope | invalid_result).encode())
        malformed_token = issuer.issue_bound(malformed, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=first)
        with pytest.raises(ProblemError) as shape:
            await authorize(malformed_token, body=malformed.body)
        assert shape.value.code is ErrorCode.VALIDATION_ERROR

    checkpoint = WorkerPlatformRequest(_CHECKPOINT, dispatch.worker_run_id, json.dumps(scope).encode())
    checkpoint_token = issuer.issue_bound(checkpoint, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=first)
    with pytest.raises(ProblemError) as wrong_action:
        await authorize(checkpoint_token)
    assert wrong_action.value.code is ErrorCode.AUTHENTICATION_REQUIRED

    if not granted:
        with pytest.raises(ProblemError) as no_result_grant:
            await authorize(sign_result(first))
        assert no_result_grant.value.code is ErrorCode.RESOURCE_NOT_FOUND and not observations
        checkpoint_auth = await authority.authorize_checkpoint(
            _CHECKPOINT, dispatch.worker_run_id, checkpoint_token, checkpoint.body, method="POST", path=checkpoint.path.encode(), query=b"",
        )
        assert (await policy.decide(replace(observations[-1], action=_RESULT))).effect is Effect.DENY
        forged = replace(checkpoint_auth, policy=replace(checkpoint_auth.policy, action=_RESULT, body_hash=sha256(raw).digest()))
        async with UnitOfWork(worker) as uow:
            with pytest.raises(ProblemError) as missing_under_lock:
                await authority.lock_resume(uow.session, forged, action=_RESULT, body=raw)
        assert missing_under_lock.value.code is ErrorCode.RESOURCE_NOT_FOUND
        return

    result_token = sign_result(first)
    authorized = await authorize(result_token)
    assert authorized.action is _RESULT and authorized.existing_result_id is None and observations[-1].action is _RESULT
    assert not {"digest", "body", "idempotencyKey", "result"} & observations[-1].attributes.keys()
    async with UnitOfWork(worker) as uow:
        assert await authority.lock_resume(uow.session, authorized, action=_RESULT, body=raw) == authorized
        for changed_body in (None, raw + b" "):
            with pytest.raises(ProblemError) as changed_effect:
                await authority.lock_resume(uow.session, authorized, action=_RESULT, body=changed_body)
            assert changed_effect.value.code is ErrorCode.RESOURCE_NOT_FOUND
        with pytest.raises(ProblemError) as wrong_locked_action:
            await authority.lock_resume(uow.session, authorized, action=_CHECKPOINT, body=raw)
        assert wrong_locked_action.value.code is ErrorCode.RESOURCE_NOT_FOUND
    with pytest.raises(ProblemError) as replayed_nonce:
        await authorize(result_token)
    assert replayed_nonce.value.code is ErrorCode.AUTHENTICATION_REQUIRED

    register(second, 2)
    async with UnitOfWork(worker) as uow:
        with pytest.raises(ProblemError) as stale_lock:
            await authority.lock_resume(uow.session, authorized, action=_RESULT, body=raw)
    assert stale_lock.value.code is ErrorCode.RESOURCE_NOT_FOUND
    with pytest.raises(ProblemError) as stale_receipt:
        await authorize(sign_result(first))
    assert stale_receipt.value.code is ErrorCode.RESOURCE_NOT_FOUND
    replacement = await authorize(sign_result(second))
    assert replacement.dispatch == dispatch and replacement.existing_result_id is None
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM agents.worker_results WHERE worker_run_id=%s", (dispatch.worker_run_id,)).fetchone() == (0,)
        signature = "platform.matches_worker_result_action(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)"
        assert connection.execute("""
            SELECT role FROM unnest(ARRAY['ai_res_api','ai_res_platform_api','ai_res_worker_platform_api']) role
            WHERE has_function_privilege(role,%s,'EXECUTE')
        """, (signature,)).fetchall() == [("ai_res_worker_platform_api",)]
    # The trusted API fixture supplies the durable result. Authorization alone
    # never creates one, and an approved attempt can only discover its own row.
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        runs = WorkerRunRepository(uow.session)
        running = await runs.get(dispatch.worker_run_id)
        assert running is not None
        result_id = await runs._store_validated_result(running, "1.1", {"summary": "already recorded"})
    async with UnitOfWork(worker) as uow:
        assert (await authority.lock_resume(uow.session, replacement, action=_RESULT, body=raw)).existing_result_id == result_id
    assert (await authorize(sign_result(second))).existing_result_id == result_id
    with world.connect() as connection:
        connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (dispatch.run_grant_id,))
    async with UnitOfWork(worker) as uow:
        with pytest.raises(ProblemError) as revoked_under_lock:
            await authority.lock_resume(uow.session, replacement, action=_RESULT, body=raw)
    assert revoked_under_lock.value.code is ErrorCode.RESOURCE_NOT_FOUND
