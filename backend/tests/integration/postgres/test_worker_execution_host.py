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
from ai_res.application.worker_execution_host import PlanWorkerExecutionHost
from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_policy import WorkerInputPolicy
from ai_res.db.cas import canonical_json
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.iam.platform_credentials import PlatformCredentialLimits, WorkerPlatformAction, WorkerPlatformCredentialIssuer, WorkerPlatformRequest
from ai_res.modules.model_registry.repository import load_model_registry
from ai_res.platform.config import Settings
from ai_res.platform.worker_runtime_contract import WorkerRuntimeInput
from ai_res.worker_contracts.output import WorkerOutputContracts
from tests.integration.test_candidate_control_tls import certificates

from .test_plan_completeness import _insert as insert_unknown
from .test_plan_qa_execution import _setup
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


def _listener(env, host, pg, engines, tmp_path, monkeypatch):
    # Generic PG fixtures do not provision this infrastructure login. Preserve
    # its dedicated group; these input/result tests do not exercise checkpoints.
    password = token_urlsafe(24)
    with pg.connect() as connection:
        if not connection.execute("SELECT 1 FROM pg_roles WHERE rolname='ai_res_checkpointer'").fetchone():
            connection.execute("CREATE ROLE ai_res_checkpointer LOGIN")
        connection.execute(sql.SQL("ALTER ROLE ai_res_checkpointer LOGIN PASSWORD {}").format(sql.Literal(password)))
        connection.execute("GRANT ai_res_checkpointer_group TO ai_res_checkpointer")
        connection.execute("GRANT CONNECT ON DATABASE ai_res_db TO ai_res_checkpointer")
        assert connection.execute("SELECT has_table_privilege('ai_res_checkpointer','agents.worker_results','SELECT')").fetchone() == (False,)
    pg.passwords["ai_res_checkpointer"] = password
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
        checkpoint_max_bytes=8192, checkpoint_max_page=8, execution_services=host,
    )
    limits = PlatformCredentialLimits(timedelta(seconds=30), timedelta(0), 16384, 8192)
    return listener.app, WorkerPlatformCredentialIssuer(key, limits)


async def _primary(env):
    producer = PlanPrimaryProducer(env.factory, env.policy, env.gate, verification_mechanism=env.execution)
    prepared = await producer.prepare(organization_id=ORG_A, project_id=PRJ_A, operation_id=env.run.operation_id,
                                      assignment_id=env.parent, decision_id=UUID(env.decision["decisionId"]))
    evaluated = await producer.evaluate(prepared, assignment_id=env.parent)
    assert evaluated.dispatch is not None
    return evaluated.dispatch


def _issued(pg, env, dispatch, digest, scheduled):
    # Actual guarded DB issuance; this is not a real Temporal poll or model run.
    with pg.connect("ai_res_platform_api") as connection:
        assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,'grant-policy-test',%s,%s,%s,1)", (
            dispatch.assignment_id, env.run.operation_id, env.workflow, dispatch.worker_run_id, dispatch.readiness_evaluation_id, dispatch.run_grant_id,
            f"worker-run-{dispatch.worker_run_id}", digest, scheduled,
        )).fetchone() == (True,)


async def _read(client, issuer, dispatch, digest):
    request = _qa_input_request(dispatch)
    token = issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=timedelta(seconds=30), task_token_digest=digest)
    return await client.post(request.path, content=request.body, headers={"Authorization": f"Bearer {token}"})


async def test_listener_lifespan_owns_services_and_shared_primary_qa_http_authority(world, engine_for, tmp_path, monkeypatch):  # noqa: F811
    env = await _setup(world, engine_for, poll=0.05)
    host = _host(env)
    app, issuer = _listener(env, host, world, engine_for, tmp_path, monkeypatch)
    assert not env.execution.supports(env.qa)
    authenticated = []
    original = WorkerInputAuthority.authorize

    async def observed(authority, *args, **kwargs):
        authenticated.append(authority)
        return await original(authority, *args, **kwargs)

    monkeypatch.setattr(WorkerInputAuthority, "authorize", observed)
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
            while True:
                async with tenant_uow(env.engine) as uow:
                    await uow.with_tenant(ORG_A, PRJ_A)
                    event = await uow.session.scalar(text("SELECT event_id FROM agents.worker_run_events "
                                                          "WHERE worker_run_id=:run AND event_type='worker_run.result_submitted'"), {"run": env.run.id})
                    qa = await uow.session.scalar(text("SELECT reviewer_worker_run_id FROM governance.worker_result_reviews WHERE source_worker_run_id=:run"),
                                                   {"run": env.run.id})
                if qa:
                    prepared = await env.execution.process_submission(event)
                    if prepared and prepared.dispatch:
                        break
                await asyncio.sleep(0.05)
        _issued(world, env, prepared.dispatch, b"q" * 32, 40)
        reply = await _read(client, issuer, prepared.dispatch, b"q" * 32)
        assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
        independent = WorkerRuntimeInput.model_validate(reply.json())
        assert independent.envelope["runPurpose"] == "INDEPENDENT_QA" and independent.source_excerpts
        assert len(authenticated) == 2 and authenticated[0] is authenticated[1]
    assert not env.execution.supports(env.qa)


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
    app, issuer = _listener(env, host, world, engine_for, tmp_path, monkeypatch)
    async with app.router.lifespan_context(app), httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app)) as client:
        dispatch = await _primary(env)
        _issued(world, env, dispatch, b"p" * 32, 20)
        reply = await _read(client, issuer, dispatch, b"p" * 32)
        assert reply.status_code == 404 and len(calls) == 4
        assert "envelope" not in reply.json()
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (env.run.id,)).fetchone() == ("WAITING_FOR_GATE",)
            assert connection.execute("SELECT count(*) FROM execution.worker_result_input_scopes WHERE worker_run_id=%s", (env.run.id,)).fetchone() == (0,)
