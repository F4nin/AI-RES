"""Actual PG/Worker ar2 HTTP; native receipts and model output are synthetic fixtures."""

import asyncio
import base64
from dataclasses import replace
from datetime import timedelta
from secrets import token_urlsafe
from uuid import UUID, uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from psycopg import sql
from sqlalchemy import text

from ai_res.api import serve_worker_checkpoints
from ai_res.application.plan_primary_producer import PlanPrimaryProducer
from ai_res.application.plan_qa_execution import PlanQAExecutionResult
from ai_res.application.worker_execution_host import PlanWorkerExecutionHost
from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_policy import WorkerInputPolicy
from ai_res.application.worker_model_call import WorkerModelCallConfig
from ai_res.db.cas import canonical_json
from ai_res.llm.factory import build_worker_test_transport
from ai_res.llm.gateway import GatewayPolicy
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.iam.platform_credentials import (
    PlatformAction,
    PlatformCredentialLimits,
    VerifiedPlatformCredential,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
)
from ai_res.modules.model_registry.repository import load_model_registry
from ai_res.orchestration.contracts import OperationRef, workflow_id_for
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import utc_now
from ai_res.platform.config import Settings
from ai_res.platform.ports import ServiceName
from ai_res.platform.worker_runtime_contract import WorkerRuntimeInput
from ai_res.worker_contracts.output import WorkerOutputContracts
from tests.integration.test_candidate_control_tls import certificates

from .test_manager_worker_review_control import AssignedWorkerReviewCommand, ManagerWorkerReviewControl, Policy, decision
from .test_plan_completeness import _insert as insert_unknown
from .test_plan_qa_execution import _accept_signed_qa_result, _setup, _start_signed_qa, _submit
from .test_repositories import ORG_A, PRJ_A, _insert_plan_readiness_decision, engine_for, tenant_uow, world  # noqa: F401
from .test_worker_qa_input import _qa_input_request
from .test_worker_result_service import SCHEMA, valid_result

pytestmark = pytest.mark.postgres


def _host(env, *, outputs=None):
    async def registry():
        async with tenant_uow(env.engine) as uow:
            return await load_model_registry(uow.session)

    return PlanWorkerExecutionHost(
        env.factory, env.policy, env.gate, replace(env.execution.config.model_route, purpose="PRIMARY_ANALYSIS"), env.execution,
        output_contracts=env.outputs if outputs is None else outputs, load_registry=registry,
    )


async def test_host_rejects_catalog_disconnected_from_its_qa_consumer(world, engine_for):  # noqa: F811
    env = await _setup(world, engine_for)
    with pytest.raises(ValueError, match="contract|catalog|configuration"):
        _host(env, outputs=WorkerOutputContracts({}))


@pytest.fixture
def checkpointer_login(world):  # noqa: F811
    # Generic PG fixtures do not provision this infrastructure login. Preserve
    # its dedicated group; these input/result tests do not exercise checkpoints.
    password = token_urlsafe(24)
    with world.connect() as connection:
        connection.execute(sql.SQL("CREATE ROLE ai_res_checkpointer LOGIN PASSWORD {}").format(sql.Literal(password)))
        connection.execute("GRANT ai_res_checkpointer_group TO ai_res_checkpointer")
        connection.execute("GRANT CONNECT ON DATABASE ai_res_db TO ai_res_checkpointer")
        assert connection.execute("SELECT has_table_privilege('ai_res_checkpointer','agents.worker_results','SELECT')").fetchone() == (False,)
    world.passwords["ai_res_checkpointer"] = password
    try:
        yield
    finally:
        with world.connect() as connection:
            connection.execute("REVOKE CONNECT ON DATABASE ai_res_db FROM ai_res_checkpointer")
            connection.execute("DROP ROLE ai_res_checkpointer")
        world.passwords.pop("ai_res_checkpointer")


def _listener(env, host, engines, tmp_path, monkeypatch, *, model_calls=None):
    ca, cert, key_file = certificates(tmp_path / "worker-host", hostname="worker.test")
    key = Ed25519PrivateKey.generate()
    registry, keyring = tmp_path / "worker-public", tmp_path / "idempotency-test"
    registry.write_bytes(b"WORKER_RUNTIME " + base64.b64encode(key.public_key().public_bytes_raw()) + b"\n")
    keyring.write_bytes(b"t1 " + base64.b64encode(b"t" * 32) + b"\n")
    keyring.chmod(0o600)
    settings = Settings(
        environment="test", db_host="localhost", db_user="ai_res_worker_platform_api", db_name="ai_res_db",
        db_sslmode="verify-full", db_sslrootcert_file=ca,
        platform_tls_certificate_file=cert, platform_tls_key_file=key_file, service_public_keys_file=registry,
        idempotency_keyring_file=keyring, worker_contract_schema_file=SCHEMA, service_token_max_ttl_seconds=30,
        platform_request_max_bytes=16384, platform_credential_max_bytes=8192, platform_listener_max_connections=16,
    )
    # Only connection construction is adapted to the actual Testcontainers role
    # engines. ASGI transport proves HTTP/ar2 behavior, not network TLS.
    monkeypatch.setattr(serve_worker_checkpoints, "create_runtime_engine", lambda value, **_: engines(value.db_user))
    listener = serve_worker_checkpoints.create_worker_checkpoint_listener(
        settings, settings.model_copy(update={"db_user": "ai_res_checkpointer"}), WorkerInputPolicy(env.factory, policy_version="p1"),
        checkpoint_max_bytes=8192, checkpoint_max_page=8, execution_services=host, model_calls=model_calls,
    )
    limits = PlatformCredentialLimits(timedelta(seconds=30), timedelta(0), 16384, 8192)
    return listener.app, WorkerPlatformCredentialIssuer(key, limits)


async def _primary(env):
    producer = PlanPrimaryProducer(env.factory, env.policy, env.gate, verification_mechanism=env.execution)
    prepared = await producer.prepare(organization_id=ORG_A, project_id=PRJ_A, operation_id=env.run.operation_id,
                                      assignment_id=env.parent, decision_id=UUID(env.decision["decisionId"]))
    evaluated = await producer.evaluate(prepared, assignment_id=env.parent)
    if evaluated.dispatch is None:
        async with tenant_uow(env.engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            checks = (await uow.session.execute(text("""
                SELECT check_code,result,reason_code FROM execution.readiness_check_results
                WHERE readiness_evaluation_id=:id ORDER BY check_code
            """), {"id": evaluated.evaluation_id})).all()
        pytest.fail(f"PRIMARY Gate did not produce a dispatch: {checks}")
    return evaluated.dispatch


def _issued(pg, env, dispatch, digest, scheduled, *, native_start=None):
    # Actual guarded DB issuance with synthetic native inputs.
    with pg.connect("ai_res_platform_api") as connection, connection.transaction():
        if native_start is not None:
            connection.execute("""
                SELECT set_config('app.worker_native_start_request_id',%s,true),
                       set_config('app.worker_native_start_stamp','0',true)
            """, (str(native_start),))
        assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,'grant-policy-test',%s,%s,%s,1)", (
            dispatch.assignment_id, env.run.operation_id, env.workflow, dispatch.worker_run_id, dispatch.readiness_evaluation_id, dispatch.run_grant_id,
            f"worker-run-{dispatch.worker_run_id}", digest, scheduled,
        )).fetchone() == (True,)


async def _read(client, issuer, dispatch, digest):
    request = _qa_input_request(dispatch)
    token = issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=timedelta(seconds=30), task_token_digest=digest)
    return await client.post(request.path, content=request.body, headers={"Authorization": f"Bearer {token}"})


@pytest.mark.usefixtures("checkpointer_login")
@pytest.mark.parametrize("revoke_during_confirmation", [False, True])
async def test_model_call_uses_exact_signed_attempt_and_reserves_both_caps(
    world, engine_for, tmp_path, monkeypatch, revoke_during_confirmation,  # noqa: F811
):
    env = await _setup(world, engine_for, model_call=True)
    digest, start = b"h" * 32, uuid4()
    transport = build_worker_test_transport(Settings(environment="test"))
    decisions = []
    windows = []

    async def authorize(attempt, profile, request):
        assert attempt.dispatch == dispatch and attempt.proof.token_digest == digest
        assert profile.id == env.qa.model_profile_id and request.data_classification == env.qa.classification
        assert request.budget_scope == f"worker-run:{dispatch.worker_run_id}:{dispatch.run_grant_id}"
        decisions.append(request)
        return True

    class Liveness:
        active = False

        async def observe(self, binding, *, window_id, minimum_remaining_seconds):
            assert binding.dispatch == dispatch and binding.token_digest == digest
            assert binding.receipt.start_request_id == start and binding.receipt.scheduled_event_id == 22
            windows.append((window_id, minimum_remaining_seconds))
            if revoke_during_confirmation and minimum_remaining_seconds == 0:
                with world.connect() as connection:
                    connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (dispatch.run_grant_id,))
            return self.active

    liveness = Liveness()
    app, issuer = _listener(
        env, _host(env), engine_for, tmp_path, monkeypatch,
        model_calls=WorkerModelCallConfig(env.factory, transport, authorize, liveness, 5.0, 3.0, GatewayPolicy()),
    )
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://worker.test") as client:
        dispatch = await _primary(env)
        assert dispatch.worker_run_id == env.run.id
        _issued(world, env, dispatch, digest, 22, native_start=start)
        command = WorkerPlatformRequest(WorkerPlatformAction.CALL_MODEL, dispatch.worker_run_id, _qa_input_request(dispatch).body)

        async def send(proof=digest, *, request=command):
            token = issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=env.ttl, task_token_digest=proof)
            return await client.post(request.path, content=request.body, headers={"Authorization": f"Bearer {token}"})

        assert (await send()).status_code == 404
        started = await _read(client, issuer, dispatch, digest)
        assert started.status_code == 200, started.text
        assert (await send(b"x" * 32)).status_code == 404
        substitute = command.body.decode().rstrip("}") + ',"dataClassification":"PUBLIC"}'
        assert (await send(request=replace(command, body=substitute.encode()))).status_code == 422
        assert (await send()).status_code == 404
        assert transport.calls == []
        liveness.active = True
        if revoke_during_confirmation:
            assert (await send()).status_code == 404
            assert transport.calls == []
            with world.connect() as connection:
                assert connection.execute("""
                    SELECT product.released,worker.released
                    FROM execution.product_model_budget_reservations hold
                    JOIN execution.product_model_budget_settlements product ON product.reservation_id=hold.id
                    JOIN execution.worker_budget_settlements worker ON worker.reservation_id=hold.worker_budget_reservation_id
                    WHERE hold.worker_run_id=%s
                """, (dispatch.worker_run_id,)).fetchall() == [(True, True)]
                assert connection.execute("""
                    SELECT count(*) FROM audit.audit_events WHERE object_id=%s AND action='WORKER_MODEL_DISPATCH_DB_CHECKED'
                """, (dispatch.worker_run_id,)).fetchone() == (0,)
            return
        one, two = await asyncio.gather(send(), send())
        assert {one.status_code, two.status_code} == {200, 404}, (one.text, two.text, [remaining for _, remaining in windows])
        reply = one if one.status_code == 200 else two
        assert reply.headers["cache-control"] == "no-store"
        assert '"summary": "Synthetic governed result"' in reply.json()["output"]
        assert (await send()).status_code == 404

    assert len(transport.calls) == 1 and len(decisions) >= 3
    assert [remaining for _, remaining in windows].count(0.0) == 1
    assert any((window_id, 5.0) in windows for window_id, remaining in windows if remaining == 0.0)
    with world.connect() as connection:
        assert connection.execute("""
            SELECT s.actual_tokens,w.actual_tokens
            FROM execution.product_model_budget_reservations r
            JOIN execution.product_model_budget_settlements s ON s.reservation_id=r.id
            JOIN execution.worker_budget_settlements w ON w.reservation_id=r.worker_budget_reservation_id
            WHERE r.worker_run_id=%s
        """, (dispatch.worker_run_id,)).fetchall() == [(8, 8)]
        assert connection.execute("""
            SELECT count(*) FROM audit.audit_events WHERE object_id=%s AND action='WORKER_MODEL_DISPATCH_DB_CHECKED'
        """, (dispatch.worker_run_id,)).fetchone() == (1,)


@pytest.mark.usefixtures("checkpointer_login")
@pytest.mark.parametrize("model_call", [False, True])
async def test_listener_lifespan_owns_services_and_shared_primary_qa_http_authority(world, engine_for, tmp_path, monkeypatch, model_call):  # noqa: F811
    env = await _setup(world, engine_for, poll=0.05, model_call=model_call)
    host = _host(env)
    model_calls = None
    if model_call:
        class Liveness:
            async def observe(self, binding, *, window_id, minimum_remaining_seconds):
                return binding.receipt.scheduled_event_id == 40

        async def authorize(attempt, profile, request):
            return (attempt.dispatch != primary and profile.id == env.qa.model_profile_id and request.purpose == "QA_VERIFICATION")

        transport = build_worker_test_transport(Settings(environment="test"))
        model_calls = WorkerModelCallConfig(env.factory, transport, authorize, Liveness(), 5.0, 3.0, GatewayPolicy())
    app, issuer = _listener(env, host, engine_for, tmp_path, monkeypatch, model_calls=model_calls)
    assert not env.execution.supports(env.qa)
    authenticated = []
    original = WorkerInputAuthority.authorize

    async def observed(authority, *args, **kwargs):
        authenticated.append(authority)
        return await original(authority, *args, **kwargs)

    monkeypatch.setattr(WorkerInputAuthority, "authorize", observed)
    dispatched: asyncio.Future[PlanQAExecutionResult] = asyncio.get_running_loop().create_future()
    process_submission = env.execution.process_submission

    async def observe_scanner(event_id: UUID) -> PlanQAExecutionResult | None:
        result = await process_submission(event_id)
        if result is not None and result.dispatch is not None and not dispatched.done():
            dispatched.set_result(result)
        return result

    monkeypatch.setattr(env.execution, "process_submission", observe_scanner)
    async with app.router.lifespan_context(app), httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app)) as client:
        assert env.execution.supports(env.qa)
        primary = await _primary(env)
        _issued(world, env, primary, b"p" * 32, 20)
        reply = await _read(client, issuer, primary, b"p" * 32)
        assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
        first = WorkerRuntimeInput.model_validate(reply.json())
        assert first.envelope["runPurpose"] == "PRIMARY" and not first.source_excerpts
        assert len(authenticated) == 1
        async with tenant_uow(env.engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            evidence = await uow.session.scalar(text("SELECT evidence FROM execution.worker_result_input_scopes WHERE worker_run_id=:run"), {"run": env.run.id})
        payload = valid_result(env.run)
        payload["findings"][0]["evidenceRefs"] = evidence
        body = canonical_json({"assignmentId": str(primary.assignment_id), "operationId": str(primary.operation_id),
            "readinessEvaluationId": str(primary.readiness_evaluation_id), "runGrantId": str(primary.run_grant_id),
            "idempotencyKey": "host-synthetic-source-result", "result": payload}).encode()
        request = WorkerPlatformRequest(WorkerPlatformAction.STORE_RESULT, env.run.id, body)
        token = issuer.issue_bound(request, assignment_id=primary.assignment_id, ttl=timedelta(seconds=30), task_token_digest=b"p" * 32)
        submitted = await client.post(request.path, content=body, headers={"Authorization": f"Bearer {token}"})
        assert submitted.status_code == 200
        async with tenant_uow(env.engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            context = await ContextRepository(uow.session).load(ORG_A, PRJ_A, env.qa.qa_context_version_id)
            version = await uow.session.scalar(text("SELECT row_version FROM work.tasks WHERE id=:task"), {"task": env.run.task_id})
            decision = env.decision | {"decisionId": str(uuid4()), "taskVersion": version,
                                       "workerDefinitionVersionId": str(env.qa.qa_definition_version_id),
                                       "contextPackageVersionId": str(context.version_id), "contextManifestHash": context.content_hash}
            await _insert_plan_readiness_decision(uow.session, env.run.operation_id, env.parent, env.workflow, UUID(decision["planItemId"]), decision)
        async with asyncio.timeout(10):
            prepared = await dispatched
        assert prepared.source_worker_run_id == env.run.id and prepared.dispatch is not None
        _issued(world, env, prepared.dispatch, b"q" * 32, 40, native_start=uuid4() if model_call else None)
        reply = await _read(client, issuer, prepared.dispatch, b"q" * 32)
        assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
        independent = WorkerRuntimeInput.model_validate(reply.json())
        assert independent.envelope["runPurpose"] == "INDEPENDENT_QA" and independent.source_excerpts
        assert len(authenticated) == 2 and authenticated[0] is authenticated[1]
        if model_call:
            command = WorkerPlatformRequest(
                WorkerPlatformAction.CALL_MODEL, prepared.dispatch.worker_run_id, _qa_input_request(prepared.dispatch).body,
            )
            credential = issuer.issue_bound(command, assignment_id=prepared.dispatch.assignment_id, ttl=env.ttl, task_token_digest=b"q" * 32)
            response = await client.post(command.path, content=command.body, headers={"Authorization": f"Bearer {credential}"})
            assert response.status_code == 200, response.text
            assert '"outcome": "PASS"' in response.json()["output"]
    assert not env.execution.supports(env.qa)


@pytest.mark.usefixtures("checkpointer_login")
async def test_listener_final_transaction_router_observes_new_unknown_before_first_start(world, engine_for, tmp_path, monkeypatch):  # noqa: F811
    env = await _setup(world, engine_for)
    host = _host(env)
    original, calls = host._source_in_session, []

    async def changed_in_final_transaction(session, first):
        calls.append(session)
        if len(calls) == 4:
            with world.connect() as connection:
                insert_unknown(connection, task_id=env.run.task_id)
        return await original(session, first)

    monkeypatch.setattr(host, "_source_in_session", changed_in_final_transaction)
    app, issuer = _listener(env, host, engine_for, tmp_path, monkeypatch)
    async with app.router.lifespan_context(app), httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app)) as client:
        dispatch = await _primary(env)
        _issued(world, env, dispatch, b"p" * 32, 20)
        reply = await _read(client, issuer, dispatch, b"p" * 32)
        assert reply.status_code == 404 and len(calls) == 4
        assert "envelope" not in reply.json()
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (env.run.id,)).fetchone() == ("WAITING_FOR_GATE",)
            assert connection.execute("SELECT count(*) FROM execution.worker_result_input_scopes WHERE worker_run_id=%s", (env.run.id,)).fetchone() == (0,)


@pytest.mark.usefixtures("checkpointer_login")
async def test_listener_owns_rework_gate_and_signed_primary_http_input(world, engine_for, tmp_path, monkeypatch):  # noqa: F811
    env = await _setup(world, engine_for)
    host = _host(env)
    app, issuer = _listener(env, host, engine_for, tmp_path, monkeypatch)
    async with env.execution.running():
        author_result, event = await _submit(world, env)
        qa = await env.execution.process_submission(event)
        assert qa.dispatch is not None
        await _start_signed_qa(world, env, qa.dispatch)
        await _accept_signed_qa_result(world, env, qa.dispatch, author_result, "FAIL", True, extra_task=False)
        control = ManagerWorkerReviewControl(env.factory, Policy(), timeout_seconds=2, max_projection_bytes=100_000)
        credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, env.parent, uuid4(), utc_now() + timedelta(minutes=1))
        tenant = OperationRef(str(env.run.operation_id), str(ORG_A), str(PRJ_A))
        command = AssignedWorkerReviewCommand(env.run.operation_id, workflow_id_for(env.run.operation_id), env.workflow,
                                              PlatformAction.READ_WORKER_RESULT_REVIEW, env.run.id, author_result)
        snapshot = await control.execute(credential, command, tenant)
        opinion = decision(snapshot, outcome="REQUIRE_REWORK")
        await control.execute(credential, replace(command, action=PlatformAction.RECORD_WORKER_RESULT_REVIEW, decision=opinion), tenant)
        result = await env.execution._consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A)
        child = result.derived_run_id
        assert child is not None
    with world.connect() as connection:
        root_evaluation, root_grant = connection.execute("""
            SELECT evaluation_id,grant_id FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s
        """, (env.run.id,)).fetchone()
    fresh = env.decision | {"decisionId": str(uuid4())}
    async with tenant_uow(env.engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await _insert_plan_readiness_decision(uow.session, env.run.operation_id, env.parent, env.workflow, UUID(fresh["planItemId"]), fresh)

    async with app.router.lifespan_context(app), httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app)) as client:
        async with asyncio.timeout(10):
            async with tenant_uow(env.engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                while (row := (await uow.session.execute(text("""
                    SELECT id,evaluation_id,grant_id FROM platform.worker_dispatch_assignments WHERE worker_run_id=:run
                """), {"run": child})).one_or_none()) is None:
                    await asyncio.sleep(0.05)
        dispatch = WorkerDispatch(env.run.operation_id, child, *row)
        assert dispatch.run_grant_id != root_grant and dispatch.readiness_evaluation_id != root_evaluation
        _issued(world, env, dispatch, b"r" * 32, 50)
        reply = await _read(client, issuer, dispatch, b"r" * 32)
        assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
        admitted = WorkerRuntimeInput.model_validate(reply.json())
        assert admitted.envelope["runPurpose"] == "PRIMARY" and admitted.envelope["parentWorkerRunId"] == str(env.run.id)
