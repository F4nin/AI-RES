"""Exercise the governed PRIMARY call from a separate protected Worker container."""

import asyncio
import shutil
import socket
from base64 import b64encode
from datetime import timedelta
from pathlib import Path
from secrets import token_bytes
from uuid import UUID

import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ai_res.api.serve_worker_checkpoints import create_worker_checkpoint_listener
from ai_res.application.consultation_observer import TemporalConsultationObserver
from ai_res.application.worker_input_policy import WorkerInputPolicy
from ai_res.application.worker_model_call import WorkerModelCallConfig
from ai_res.llm.factory import build_worker_test_transport
from ai_res.llm.gateway import GatewayPolicy
from ai_res.modules.events.outbox_repository import OutboxRow
from ai_res.orchestration.contracts import START_DESTINATION
from ai_res.platform.config import Settings
from ai_res.runtime.manager_activities import assigned_manager_worker
from ai_res.runtime.platform_control_client import ManagerHttpPlatform

from .test_plan_qa_execution import _setup as qa_setup
from .test_repositories import ORG_A, PRJ_A
from .test_worker_execution_host import _host, _primary
from .test_worker_result_service import SCHEMA


async def exercise_native_worker_model(w, manager, delivery, control, history_for, observer, observer_key, clients, native_port, ca, cert, key):
    pg = w.iam.pg
    with pg.connect() as connection, connection.transaction():
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Worker model fixture')", (ORG_A,))
        connection.execute("""
            INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Worker model fixture','GREENFIELD')
        """, (PRJ_A, ORG_A))

    async def start_plan(operation):
        row, = w.rows("""
            SELECT id,event_id,destination,aggregate_type,aggregate_id,aggregate_sequence,event_type,schema_version,
                   envelope,attempt_count,replay_count,dispatch_namespace FROM audit.outbox_events
            WHERE destination=%s AND aggregate_id=%s
        """, START_DESTINATION, operation)
        await delivery.publish(OutboxRow(*row))
        (assignment, run), = w.rows("""
            SELECT id,workflow_run_id FROM platform.operation_execution_assignments WHERE operation_id=%s
        """, operation)
        assert isinstance(run, UUID)
        return assignment, run

    class PreparedPlanPlatform(ManagerHttpPlatform):
        async def prepare_plan_tasks(self, reference):
            return await self.acknowledge_manager_start(reference)

    env = await qa_setup(pg, w.iam.engine, start_plan=start_plan, namespace=manager.namespace, model_call=True)
    root = Path("/model-worker")
    signer = Ed25519PrivateKey.generate()
    public = cert.parent / "worker.signing.public"
    public.write_bytes(b"WORKER_RUNTIME " + b64encode(signer.public_key().public_bytes_raw()) + b"\n")
    keyring = cert.parent / "worker.idempotency"
    keyring.write_bytes(b"fixture " + b64encode(token_bytes(32)) + b"\n")
    keyring.chmod(0o600)
    private = root / "worker.signing"
    private.write_bytes(b64encode(signer.private_bytes_raw()) + b"\n")
    private.chmod(0o600)
    for source, target in (
        (clients / "ca.pem", "temporal-ca.pem"), (clients / "worker.pem", "worker.pem"),
        (clients / "worker.key", "worker.key"), (ca, "platform-ca.pem"),
    ):
        shutil.copyfile(source, root / target)
    (root / "worker.key").chmod(0o600)
    (root / "temporal-port").write_text(str(native_port))

    settings = Settings(
        environment="test", db_host="postgres", db_user="ai_res_worker_platform_api", db_sslmode="verify-full",
        db_sslrootcert_file=pg.sslrootcert, db_password_file=Path("/run/secrets/worker_platform_api_db_password"),
        platform_listener_bind_host=socket.gethostbyname("platform-api"), platform_tls_certificate_file=cert, platform_tls_key_file=key,
        service_public_keys_file=public, idempotency_keyring_file=keyring, worker_contract_schema_file=SCHEMA,
        platform_request_max_bytes=16384, platform_credential_max_bytes=4096, platform_listener_max_connections=16,
        service_token_max_ttl_seconds=30,
    )
    storage = settings.model_copy(update={
        "db_user": "ai_res_checkpointer", "db_password_file": Path("/run/secrets/checkpointer_db_password"),
    })
    liveness = TemporalConsultationObserver(observer, observer_key, deadline=timedelta(seconds=2))
    transport = build_worker_test_transport(settings)

    async def model_policy(attempt, profile, request):
        return (attempt.dispatch.worker_run_id == env.run.id and profile.id == env.qa.model_profile_id
                and request.data_classification == env.qa.classification and request.purpose == "PRIMARY_ANALYSIS")

    listener = create_worker_checkpoint_listener(
        settings, storage, WorkerInputPolicy(env.factory, policy_version="p1"), checkpoint_max_bytes=4096, checkpoint_max_page=4,
        port=9444, execution_services=_host(env),
        model_calls=WorkerModelCallConfig(env.factory, transport, model_policy, liveness, 4.0, 3.0, GatewayPolicy()),
    )
    listener.timeout_graceful_shutdown = 2
    server = uvicorn.Server(listener)
    serving = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(5):
            while not server.started:
                await asyncio.sleep(0.05)
        (root / "ready").touch(exist_ok=False)
        manager_worker = assigned_manager_worker(
            manager, PreparedPlanPlatform(control, None), None, build_id="ai-res-manager-probe-1",
        )
        async with manager_worker, asyncio.timeout(45):
            dispatch = await _primary(env)
            assert await delivery.wake_plan_dispatch(
                organization_id=ORG_A, project_id=PRJ_A, dispatch_id=dispatch.assignment_id, invalidate=False,
            )
            while True:
                events = history_for(pg, env.workflow)
                scheduled = {
                    event.event_id for event in events if event.HasField("activity_task_scheduled_event_attributes")
                    and event.activity_task_scheduled_event_attributes.activity_id == f"worker-run-{dispatch.worker_run_id}"
                }
                assert len(scheduled) <= 1
                results = [
                    event.activity_task_completed_event_attributes for event in events
                    if event.HasField("activity_task_completed_event_attributes")
                    and event.activity_task_completed_event_attributes.scheduled_event_id in scheduled
                ]
                if results:
                    completed, = results
                    break
                assert not any(
                    event.HasField("activity_task_failed_event_attributes")
                    and event.activity_task_failed_event_attributes.scheduled_event_id in scheduled
                    for event in events
                ), "The assigned PRIMARY Activity failed before recording its Result"
                await asyncio.sleep(0.1)
            (result,), = w.rows("SELECT id FROM agents.worker_results WHERE worker_run_id=%s", dispatch.worker_run_id)
            assert await manager.data_converter.decode(completed.result.payloads) == [{
                "worker_run_id": str(dispatch.worker_run_id), "worker_result_id": str(result),
            }]
            assert [call.request_id for call in transport.calls] == [str(dispatch.assignment_id)]
            assert w.rows("""
                SELECT worker.actual_tokens,product.actual_tokens
                FROM execution.product_model_budget_reservations hold
                JOIN execution.worker_budget_settlements worker ON worker.reservation_id=hold.worker_budget_reservation_id
                JOIN execution.product_model_budget_settlements product ON product.reservation_id=hold.id
                WHERE hold.worker_run_id=%s
            """, dispatch.worker_run_id) == [(8, 8)]
    finally:
        server.should_exit = True
        await asyncio.wait_for(serving, timeout=8)
