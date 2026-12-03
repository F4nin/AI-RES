"""Deliver an accepted consultation to an actually scheduled live Temporal Activity."""

import asyncio
import socket
import ssl
from base64 import b64encode
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
import uvicorn
from temporalio import activity
from temporalio.service import RPCError, RPCStatusCode

from ai_res.api.serve_worker_checkpoints import create_worker_checkpoint_listener
from ai_res.application.consultation_observer import TemporalConsultationObserver
from ai_res.application.worker_input_policy import WorkerInputPolicy
from ai_res.application.worker_terminal_observer import (
    NativeWorkerTerminalOutcome,
    NativeWorkerTerminalRequest,
    TemporalWorkerTerminalObserver,
)
from ai_res.db.session import create_session_factory
from ai_res.modules.events.outbox_repository import OutboxRow
from ai_res.orchestration.contracts import START_DESTINATION
from ai_res.orchestration.worker_execution import WorkerExecutionReceipt
from ai_res.orchestration.workers import worker_runtime_worker
from ai_res.platform.config import Settings
from ai_res.platform.worker_runtime_profile import ASSIGNED_WORKER_BUILD_ID
from ai_res.runtime.manager_activities import assigned_manager_worker
from ai_res.runtime.platform_control_client import ManagerHttpPlatform

from .conftest import seed_worker_definition_version
from .test_repositories import ORG_A, PRJ_A, WDV
from .test_worker_coordination import exercise_configured_consultation

_PRIVATE_FINDING = b"A bounded consultation finding."


async def exercise_native_consultation(
    w, manager, worker, delivery, control, history_for, observer_client, observer_key, terminal_key, host, ca, cert, key, monkeypatch,
):
    pg = w.iam.pg
    with pg.connect() as connection, connection.transaction():
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Consultation fixture')", (ORG_A,))
        connection.execute("""
            INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Consultation fixture','GREENFIELD')
        """, (PRJ_A, ORG_A))

        seed_worker_definition_version(connection, vid=WDV, acceptance_schema={"type": "object"})

    worker_policy = WorkerInputPolicy(create_session_factory(w.iam.engine("ai_res_api")), policy_version="p1")
    worker_public = cert.parent / "consultation-worker-public"
    observer = TemporalConsultationObserver(observer_client, observer_key, deadline=timedelta(seconds=2))
    host_ip = socket.gethostbyname(host)
    database = {"db_host": "postgres", "db_sslmode": "verify-full", "db_sslrootcert_file": pg.sslrootcert, "environment": "test"}
    worker_settings = Settings.model_validate(database | {
        "db_user": "ai_res_worker_platform_api", "db_password_file": Path("/run/secrets/worker_platform_api_db_password"),
        "platform_listener_bind_host": host_ip, "platform_tls_certificate_file": cert, "platform_tls_key_file": key,
        "service_public_keys_file": worker_public, "service_token_max_ttl_seconds": 25,
        "platform_request_max_bytes": 4096, "platform_credential_max_bytes": 2048, "platform_listener_max_connections": 16,
    })
    storage = Settings.model_validate(database | {
        "db_user": "ai_res_checkpointer", "db_password_file": Path("/run/secrets/checkpointer_db_password"),
    })

    @asynccontextmanager
    async def serve_worker_http():
        with socket.socket() as listener:
            listener.bind((host_ip, 0))
            port = listener.getsockname()[1]
            endpoint = f"https://{host}:{port}"
            config = create_worker_checkpoint_listener(
                worker_settings, storage, worker_policy, checkpoint_max_bytes=4096, checkpoint_max_page=4, port=port,
                enable_consultation=True, consultation_liveness=observer, consultation_window_seconds=2,
            )
            server = uvicorn.Server(config)
            running = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                async with asyncio.timeout(5):
                    while not server.started:
                        await asyncio.sleep(0.05)
                context = ssl.create_default_context(cafile=str(ca))
                async with httpx.AsyncClient(base_url=endpoint, verify=context, trust_env=False, timeout=4) as http:
                    yield http
            finally:
                server.should_exit = True
                await asyncio.wait_for(running, 5)

    class PreparedPlanPlatform(ManagerHttpPlatform):
        async def prepare_plan_tasks(self, reference):
            # The shared consultation fixture materializes work and records Gate evidence.
            return await self.acknowledge_manager_start(reference)

    class NativeSource:
        namespace = manager.namespace

        def __init__(self):
            self.issued = asyncio.Queue(maxsize=1)
            self.stop = asyncio.Event()
            self.run = None
            self.http = None
            self.assigned = {}

        async def start(self, operation):
            _, self.run = await self.start_child_plan(operation)
            return self.run

        async def start_child_plan(self, operation):
            row, = w.rows("""
                SELECT id,event_id,destination,aggregate_type,aggregate_id,aggregate_sequence,event_type,schema_version,
                       envelope,attempt_count,replay_count,dispatch_namespace FROM audit.outbox_events
                WHERE destination=%s AND aggregate_id=%s
            """, START_DESTINATION, operation)
            await delivery.publish(OutboxRow(*row))
            (assignment, run), = w.rows(
                "SELECT id,workflow_run_id FROM platform.operation_execution_assignments WHERE operation_id=%s", operation,
            )
            assert run is not None
            return assignment, run

        async def run_assigned(self, dispatch, execute, workflow_run):
            receipt = asyncio.get_running_loop().create_future()
            self.assigned[dispatch] = execute, receipt
            assert await delivery.wake_plan_dispatch(
                organization_id=ORG_A, project_id=PRJ_A, dispatch_id=dispatch.assignment_id, invalidate=False,
            )
            try:
                result = await asyncio.wait_for(receipt, 15)
            except TimeoutError:
                events = history_for(pg, workflow_run)
                scheduled = [event.activity_task_scheduled_event_attributes.activity_type.name for event in events
                             if event.HasField("activity_task_scheduled_event_attributes")]
                auth = w.rows("""
                    SELECT action,reason,count(*) FROM platform.platform_auth_events
                    GROUP BY action,reason ORDER BY action,reason
                """)
                raise AssertionError(f"Native coordination poll timed out. Scheduled Activity types: {scheduled}. Authorizations: {auth}.") from None
            async with asyncio.timeout(8):
                while True:
                    events = history_for(pg, workflow_run)
                    scheduled = {
                        event.event_id for event in events if event.HasField("activity_task_scheduled_event_attributes")
                        and event.activity_task_scheduled_event_attributes.activity_id == f"worker-run-{dispatch.worker_run_id}"
                    }
                    completed = [
                        event.activity_task_completed_event_attributes for event in events
                        if event.HasField("activity_task_completed_event_attributes")
                        and event.activity_task_completed_event_attributes.scheduled_event_id in scheduled
                    ]
                    if completed:
                        event, = completed
                        assert await worker.data_converter.decode(event.result.payloads) == [{
                            "worker_run_id": str(dispatch.worker_run_id), "worker_result_id": str(result),
                        }]
                        return result
                    await asyncio.sleep(0.05)

        async def admit(self, dispatch, workflow_run):
            assert workflow_run == self.run
            self.dispatch = dispatch
            await pollers.enter_async_context(worker_runtime_worker(worker, self, build_id=ASSIGNED_WORKER_BUILD_ID))
            await pollers.enter_async_context(assigned_manager_worker(
                manager, PreparedPlanPlatform(control, None), None, build_id="ai-res-manager-probe-1",
            ))
            digest = await asyncio.wait_for(self.issued.get(), 15)
            (start_id, stamp, scheduled), = w.rows("""
                SELECT native_start_request_id,native_start_stamp,scheduled_event_id FROM platform.worker_activity_receipts
                WHERE assignment_id=%s AND workflow_run_id=%s AND token_digest=%s AND attempt=1
            """, dispatch.assignment_id, workflow_run, digest)
            assert start_id is not None and stamp is not None
            self.scheduled = scheduled
            return digest

        def register_signer(self, public_key):
            worker_public.write_bytes(b"WORKER_RUNTIME " + b64encode(public_key.public_bytes_raw()) + b"\n")

        async def post(self, path, body, token):
            if self.http is None:
                self.http = await pollers.enter_async_context(serve_worker_http())
            return await self.http.post(path, content=body, headers={"Authorization": f"Bearer {token}"})

        async def execute(self, dispatch):
            digest = sha256(activity.info().task_token).digest()
            if dispatch != self.dispatch:
                execute, receipt = self.assigned.pop(dispatch)
                try:
                    result = await execute(digest)
                except Exception as error:
                    receipt.set_exception(error)
                    raise
                receipt.set_result(result)
                return WorkerExecutionReceipt(dispatch.worker_run_id, result)
            assert dispatch == self.dispatch
            await self.issued.put(digest)
            while not self.stop.is_set():
                activity.heartbeat()
                await asyncio.sleep(0.1)
            # Close only the actual Temporal attempt. The test deliberately
            # leaves the domain Run RUNNING to exercise the native fence.
            raise RuntimeError("Consultation fixture ended the source Activity")

        async def finish(self):
            self.stop.set()
            async with asyncio.timeout(10):
                while True:
                    events = history_for(pg, self.run)
                    if any(
                        event.HasField("activity_task_failed_event_attributes")
                        and event.activity_task_failed_event_attributes.scheduled_event_id == self.scheduled
                        for event in events
                    ):
                        break
                    await asyncio.sleep(0.05)
            (parent,), = w.rows("SELECT id FROM platform.operation_execution_assignments WHERE operation_id=%s", self.dispatch.operation_id)
            (start_id, attempt), = w.rows("""
                SELECT native_start_request_id,attempt FROM platform.worker_activity_receipts
                WHERE assignment_id=%s AND workflow_run_id=%s AND scheduled_event_id=%s ORDER BY attempt DESC LIMIT 1
            """, self.dispatch.assignment_id, self.run, self.scheduled)
            terminal = TemporalWorkerTerminalObserver(observer_client, terminal_key, deadline=timedelta(seconds=4))
            request = NativeWorkerTerminalRequest(parent, self.namespace, self.run, self.dispatch, self.scheduled, attempt, start_id)
            result = await terminal.observe(request)
            event, = [event for event in events if event.HasField("activity_task_failed_event_attributes")
                      and event.activity_task_failed_event_attributes.scheduled_event_id == self.scheduled]
            assert result is not None and result.outcome is NativeWorkerTerminalOutcome.FAILED
            assert (result.started_event_id, result.terminal_event_id) == (event.activity_task_failed_event_attributes.started_event_id, event.event_id)
            assert await terminal.observe(replace(request, start_request_id=uuid4())) is None
            unauthorized = TemporalWorkerTerminalObserver(worker, terminal_key, deadline=timedelta(seconds=4))
            with pytest.raises(RPCError) as denied:
                await unauthorized.observe(request)
            assert denied.value.status is RPCStatusCode.PERMISSION_DENIED
            assert all(_PRIVATE_FINDING not in event.SerializeToString() for event in events)

    async with AsyncExitStack() as pollers:
        await exercise_configured_consultation(pg, w.iam.engine, monkeypatch, True, native_source=NativeSource())
