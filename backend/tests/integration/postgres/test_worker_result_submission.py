import hmac
from asyncio import gather
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from psycopg.errors import InsufficientPrivilege, UniqueViolation
from psycopg.types.json import Jsonb
from sqlalchemy import text

from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_policy import WorkerInputPolicy
from ai_res.application.worker_result_input_scope import record_worker_result_input_scope
from ai_res.application.worker_result_submission import WorkerResultSubmission
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.modules.events.contract import EventContract
from ai_res.modules.iam.platform_credentials import (
    WORKER_CHECKPOINT_ACTIONS,
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
)
from ai_res.modules.idempotency.service import IdempotencyKeyRing
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.platform.clock import utc_now
from ai_res.platform.ids import new_id
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import WorkerOutputContracts

from .test_repositories import ORG_A, PRJ_A, engine_for, spec, world  # noqa: F401
from .test_worker_result_input_scope import _scenario
from .test_worker_result_service import _OUTPUT, _OUTPUT_REF, SCHEMA, valid_result

pytestmark = pytest.mark.postgres
_EVENT_CONTRACT_FILE = Path(__file__).resolve().parents[4] / "contracts" / "asyncapi" / "AI_RES_Domain_Events_AsyncAPI_v1.7.yaml"


async def test_worker_result_submission_enforces_signed_attempt_scope_and_atomic_replay(world, engine_for):  # noqa: F811
    api = create_session_factory(engine_for("ai_res_api"))
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    action = WorkerPlatformAction.STORE_RESULT
    dispatch, lease, digest, envelope = await _scenario(world, api, additional_actions=(action,), output_hash=_OUTPUT.fingerprint(_OUTPUT_REF))
    contracts = WorkerContracts.from_file(SCHEMA)
    ttl = timedelta(seconds=30)
    key = Ed25519PrivateKey.generate()
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = WorkerPlatformCredentialIssuer(key, limits)
    authority = WorkerInputAuthority(worker, PlatformCredentialVerifier([], limits, worker_keys=[key.public_key()]),
                                     WorkerInputPolicy(api, policy_version="p1"), policy_timeout_seconds=1)
    old_secret, new_secret = b"o" * 32, b"n" * 32
    keyring = IdempotencyKeyRing("k1", {"k1": old_secret})
    writer = WorkerResultSubmission(worker, authority, contracts, _OUTPUT, keyring)
    rotated = WorkerResultSubmission(worker, authority, contracts, _OUTPUT, IdempotencyKeyRing("k2", {"k1": old_secret, "k2": new_secret}))
    retired = WorkerResultSubmission(worker, authority, contracts, _OUTPUT, IdempotencyKeyRing("k2", {"k2": new_secret}))
    idempotency_key = "worker-result-fixture"

    def body(result, *, key=idempotency_key):
        return canonical_json({"assignmentId": str(dispatch.assignment_id), "operationId": str(dispatch.operation_id),
                               "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
                               "idempotencyKey": key, "result": result}).encode()

    def signed(raw_body, *, attempt=digest):
        request = WorkerPlatformRequest(action, dispatch.worker_run_id, raw_body)
        return request, issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=attempt)

    async def authorize(request, token):
        return await authority.authorize_result(request.worker_run_id, token, request.body, method="POST", path=request.path.encode(), query=b"")

    async def submit(raw_body, *, service=writer):
        return await service.execute(await authorize(*signed(raw_body)), raw_body)

    with pytest.raises(ProblemError) as before_start:
        await authorize(*signed(body({})))
    assert before_start.value.code is ErrorCode.RESOURCE_NOT_FOUND

    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await record_worker_result_input_scope(uow.session, dispatch, contracts, envelope)
        runs = WorkerRunRepository(uow.session)
        waiting = await runs.get(dispatch.worker_run_id)
        assert waiting is not None
        await uow.session.execute(text("""
            SELECT set_config('app.revalidated_worker_dispatch_lease',:lease,true),
                   set_config('app.worker_start_assignment',:assignment,true),
                   set_config('app.worker_start_token_digest',:digest,true)
        """), {"lease": str(lease), "assignment": str(dispatch.assignment_id), "digest": digest.hex()})
        await runs.start(waiting, dispatch.readiness_evaluation_id, spec("worker_run.started"))
        starting = await runs.get(dispatch.worker_run_id)
        assert starting is not None
    result = valid_result(starting, summary="Résumé")
    result["findings"][0]["evidenceRefs"] = envelope["inputRefs"]
    exact = body(result)
    with pytest.raises(ProblemError) as still_starting:
        await submit(exact)
    assert still_starting.value.code is ErrorCode.STATE_TRANSITION_NOT_ALLOWED
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        runs = WorkerRunRepository(uow.session)
        await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))
        run = await runs.get(dispatch.worker_run_id)
        assert run is not None
    substituted = valid_result(run)
    outside = body(substituted)
    wrong_output = WorkerOutputContracts({("test.output", "1"): {"type": "array"}})
    wrong_contract = WorkerResultSubmission(worker, authority, contracts, wrong_output, keyring)
    for submitted, service, error in (
        (outside, writer, ErrorCode.ACCESS_DENIED),
        (body(result | {"taskId": str(uuid4())}), writer, ErrorCode.VALIDATION_ERROR),
        (body(result | {"workerRole": "RESEARCH"}), writer, ErrorCode.VALIDATION_ERROR),
        (body(result | {"toolExecutionRefs": [str(uuid4())]}), writer, ErrorCode.ACCESS_DENIED),
        (exact, wrong_contract, ErrorCode.VALIDATION_ERROR),
    ):
        with pytest.raises(ProblemError) as rejected:
            await submit(submitted, service=service)
        assert rejected.value.code is error
    authorized = await authorize(*signed(exact))
    with pytest.raises(ProblemError) as wrong_body:
        await writer.execute(authorized, exact + b" ")
    assert wrong_body.value.code is ErrorCode.RESOURCE_NOT_FOUND

    direct = "SELECT * FROM platform.store_worker_result_submission(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
    params = (dispatch.assignment_id, dispatch.operation_id, dispatch.worker_run_id, dispatch.readiness_evaluation_id,
              dispatch.run_grant_id, digest, utc_now() + ttl)
    scope = {"org": str(ORG_A), "project": str(PRJ_A), "scopeType": "WORKER_RUN", "scopeId": str(run.id),
             "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "command": action.value, "key": idempotency_key}
    expected_key = hmac.digest(old_secret, b"idem-key|" + canonical_json(scope).encode(), "sha256")
    digests = {"k1": expected_key.hex()}
    exact_hash = sha256(exact).digest()

    with world.connect("ai_res_worker_platform_api") as connection:
        outside_args = params + (sha256(outside).digest(), Jsonb(digests), "k1", canonical_json(substituted), *[new_id() for _ in range(4)])
        assert connection.execute(direct, outside_args).fetchone() == ("DENIED", None)
        for wrong_digests, wrong_key in (([], "k1"), ({"k1": 1}, "k1"), ({"k1": "00"}, "k1"), (digests, "k2")):
            malformed = params + (exact_hash, Jsonb(wrong_digests), wrong_key, canonical_json(result), *[new_id() for _ in range(4)])
            assert connection.execute(direct, malformed).fetchone() == ("DENIED", None)
        with pytest.raises(InsufficientPrivilege):
            connection.execute("SELECT * FROM execution.worker_result_submission_receipts")

    with world.connect() as connection, connection.transaction(force_rollback=True):
        # Let the real resolver return eligible scope, then advance past the credential deadline before the insert branch.
        notices = []
        connection.add_notice_handler(lambda notice: notices.append(notice.message_primary))
        connection.execute("""
            ALTER FUNCTION platform.resolve_worker_result_submission(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)
                RENAME TO resolve_worker_result_submission_before_pause
        """)
        connection.execute("""
            CREATE FUNCTION platform.resolve_worker_result_submission(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)
            RETURNS TABLE (task_id uuid,worker_role text,definition_version_id uuid,output_contract_version text,
                output_schema_id text,output_schema_version text,output_contract_hash bytea,evidence jsonb)
            LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $body$
            BEGIN
                RETURN QUERY SELECT * FROM platform.resolve_worker_result_submission_before_pause($1,$2,$3,$4,$5,$6,$7);
                IF FOUND THEN
                    PERFORM pg_sleep_until($7 + interval '1 millisecond');
                    RAISE NOTICE 'test scope resolved before expiry';
                END IF;
            END $body$
        """)
        connection.execute("SET LOCAL ROLE ai_res_worker_platform_api")
        expires, = connection.execute("SELECT clock_timestamp()+interval '2 seconds'").fetchone()
        deadline_args = params[:6] + (expires, exact_hash, Jsonb(digests), "k1", canonical_json(result), *[new_id() for _ in range(4)])
        assert connection.execute(direct, deadline_args).fetchone() == ("DENIED", None)
        assert notices == ["test scope resolved before expiry"]

    with world.connect() as connection:
        for table in ("agents.worker_results", "execution.worker_result_submission_receipts", "audit.audit_events"):
            assert connection.execute("SELECT has_table_privilege('ai_res_worker_platform_api',%s,'SELECT,INSERT')", (table,)).fetchone() == (False,)
        audit_id, = connection.execute("SELECT id FROM audit.audit_events LIMIT 1").fetchone()
    with world.connect("ai_res_worker_platform_api") as connection, pytest.raises(UniqueViolation):
        connection.execute(direct, params + (exact_hash, Jsonb(digests), "k1", canonical_json(result), new_id(), audit_id, new_id(), new_id()))
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM agents.worker_results WHERE worker_run_id=%s", (run.id,)).fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM execution.worker_result_submission_receipts").fetchone() == (0,)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == ("RUNNING",)
        assert connection.execute("SELECT count(*) FROM agents.worker_run_events WHERE event_type='worker_run.result_submitted'").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM audit.outbox_events WHERE event_type='worker_run.result_submitted'").fetchone() == (0,)

    request, token = signed(exact)
    first, replay = await gather(writer.execute(await authorize(request, token), exact), submit(exact))
    assert first == replay
    assert await submit(exact, service=rotated) == first
    with pytest.raises(ProblemError) as nonce_reuse:
        await authorize(request, token)
    assert nonce_reuse.value.code is ErrorCode.AUTHENTICATION_REQUIRED
    with pytest.raises(ProblemError) as changed:
        await submit(exact + b" ", service=rotated)
    assert changed.value.code is ErrorCode.IDEMPOTENCY_KEY_REUSED
    with pytest.raises(ProblemError) as other_key:
        await submit(body(result, key="different-result-key"))
    assert other_key.value.code is ErrorCode.STATE_TRANSITION_NOT_ALLOWED
    with pytest.raises(ProblemError) as old_key_retired:
        await submit(exact, service=retired)
    assert old_key_retired.value.code is ErrorCode.STATE_TRANSITION_NOT_ALLOWED

    with world.connect() as connection:
        assert connection.execute("SELECT id,payload FROM agents.worker_results WHERE worker_run_id=%s", (run.id,)).fetchall() == [(first, result)]
        assert connection.execute("SELECT result_id,key_id,key_hash,body_hash FROM execution.worker_result_submission_receipts").fetchall() == [
            (first, "k1", expected_key, exact_hash),
        ]
        assert connection.execute("SELECT status,result_ref,last_event_sequence,row_version FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == (
            "RESULT_SUBMITTED", {"id": str(first)}, run.last_event_sequence + 1, run.row_version + 1,
        )
        (event_id, sequence, actor_type, actor_id, details), = connection.execute("""
            SELECT event_id,aggregate_sequence,actor_type,actor_id,data FROM agents.worker_run_events
            WHERE worker_run_id=%s AND event_type='worker_run.result_submitted'
        """, (run.id,)).fetchall()
        (outbox_id, outbox_event_id, outbox_sequence, event_envelope), = connection.execute("""
            SELECT id,event_id,aggregate_sequence,envelope FROM audit.outbox_events
            WHERE aggregate_id=%s AND event_type='worker_run.result_submitted'
        """, (run.id,)).fetchall()
        EventContract.from_file(_EVENT_CONTRACT_FILE).check(event_envelope)
        assert event_id == outbox_event_id and str(event_id) == event_envelope["id"]
        assert event_id != outbox_id and event_id.version == outbox_id.version == 7
        assert sequence == outbox_sequence == run.last_event_sequence + 1
        assert (actor_type, actor_id) == ("WORKER", run.id)
        assert event_envelope["data"]["actor"] == {"type": "WORKER", "id": str(run.id)}
        assert event_envelope["data"]["details"] == details == {
            "resultRef": str(first), "outputContractVersion": "1.1", "contentChecksum": sha256(canonical_json(result).encode()).hexdigest(),
        }
        assert connection.execute("""
            SELECT actor_id,object_id,details FROM audit.audit_events WHERE action='WORKER_RESULT_SUBMITTED'
        """).fetchall() == [(run.id, first, {"readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id)})]
        connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (dispatch.run_grant_id,))
    with pytest.raises(ProblemError) as revoked:
        await submit(exact)
    assert revoked.value.code is ErrorCode.RESOURCE_NOT_FOUND


async def test_checkpoint_finalize_uses_only_write_authority_after_projection(world, engine_for):  # noqa: F811
    api = create_session_factory(engine_for("ai_res_api"))
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    store_action = WorkerPlatformAction.STORE_RESULT
    dispatch, lease, digest, envelope = await _scenario(
        world, api, additional_actions=(store_action,), output_hash=_OUTPUT.fingerprint(_OUTPUT_REF),
    )
    contracts = WorkerContracts.from_file(SCHEMA)
    ttl = timedelta(seconds=30)
    key = Ed25519PrivateKey.generate()
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = WorkerPlatformCredentialIssuer(key, limits)
    authority = WorkerInputAuthority(worker, PlatformCredentialVerifier([], limits, worker_keys=[key.public_key()]),
                                     WorkerInputPolicy(api, policy_version="p1"), policy_timeout_seconds=1)
    writer = WorkerResultSubmission(worker, authority, contracts, _OUTPUT, IdempotencyKeyRing("k1", {"k1": b"t" * 32}))
    scope = {
        "assignmentId": str(dispatch.assignment_id), "operationId": str(dispatch.operation_id),
        "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
    }

    async def authorize(action, fields):
        request = WorkerPlatformRequest(action, dispatch.worker_run_id, canonical_json(fields).encode())
        token = issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
        transport = {"method": "POST", "path": request.path.encode(), "query": b""}
        if action in WORKER_CHECKPOINT_ACTIONS:
            authorized = await authority.authorize_checkpoint(action, dispatch.worker_run_id, token, request.body, **transport)
        elif action is store_action:
            authorized = await authority.authorize_result(dispatch.worker_run_id, token, request.body, **transport)
        else:
            authorized = await authority.authorize(dispatch.worker_run_id, token, request.body, **transport)
        return authorized, request.body

    async def project(status, event):
        async with UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            runs = WorkerRunRepository(uow.session)
            run = await runs.get(dispatch.worker_run_id)
            assert run is not None
            await runs.transition(run, status, spec(event))

    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await record_worker_result_input_scope(uow.session, dispatch, contracts, envelope)
        runs = WorkerRunRepository(uow.session)
        waiting = await runs.get(dispatch.worker_run_id)
        assert waiting is not None
        await uow.session.execute(text("""
            SELECT set_config('app.revalidated_worker_dispatch_lease',:lease,true),
                   set_config('app.worker_start_assignment',:assignment,true),
                   set_config('app.worker_start_token_digest',:digest,true)
        """), {"lease": str(lease), "assignment": str(dispatch.assignment_id), "digest": digest.hex()})
        await runs.start(waiting, dispatch.readiness_evaluation_id, spec("worker_run.started"))
        starting = await runs.get(dispatch.worker_run_id)
        assert starting is not None
        await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))

    result = valid_result(starting)
    result["findings"][0]["evidenceRefs"] = envelope["inputRefs"]
    submission = scope | {"idempotencyKey": "checkpoint-finalization", "result": result}
    result_id = await writer.execute(*(await authorize(store_action, submission)))
    write_actions = (WorkerPlatformAction.CHECKPOINT_WRITE, WorkerPlatformAction.CHECKPOINT_PENDING_WRITES)
    read_actions = (WorkerPlatformAction.CHECKPOINT_READ, WorkerPlatformAction.CHECKPOINT_LIST, WorkerPlatformAction.READ_INPUT)
    for status, event in (
        ("RESULT_SUBMITTED", None), ("VALIDATING", "worker_run.validation_completed"), ("REVIEW_PENDING", "worker_run.review_requested"),
    ):
        if event is not None:
            await project(status, event)
        for action in write_actions:
            proof, body = await authorize(action, scope)
            assert proof.existing_result_id == result_id
            async with UnitOfWork(worker) as uow:
                assert await authority.lock_resume(uow.session, proof, action=action, body=body) == proof
        if status == "RESULT_SUBMITTED":
            for action in read_actions:
                resume, _ = await authorize(action, scope)
                assert resume.existing_result_id == result_id
        else:
            for action in (*read_actions, store_action):
                with pytest.raises(ProblemError) as denied:
                    await authorize(action, submission if action is store_action else scope)
                assert denied.value.code is ErrorCode.RESOURCE_NOT_FOUND

    await project("QA_PENDING", "worker_run.qa_requested")
    for action in write_actions:
        with pytest.raises(ProblemError) as terminal_scope:
            await authorize(action, scope)
        assert terminal_scope.value.code is ErrorCode.RESOURCE_NOT_FOUND
    async with UnitOfWork(worker) as uow:
        with pytest.raises(ProblemError) as stale:
            await authority.lock_resume(uow.session, proof, action=proof.action, body=body)
        assert stale.value.code is ErrorCode.RESOURCE_NOT_FOUND
