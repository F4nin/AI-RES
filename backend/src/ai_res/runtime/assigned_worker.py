"""Private Worker Runtime composition with an explicitly supplied governed model gateway."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import timedelta
from hashlib import sha256
from math import isfinite
from pathlib import Path
from ssl import PROTOCOL_TLS_CLIENT, SSLContext, TLSVersion

import httpx
from temporalio import activity
from temporalio.client import Client
from temporalio.service import TLSConfig
from temporalio.worker import Worker

from ai_res.llm import LLMGatewayPort, UnconfiguredLLMGateway
from ai_res.orchestration.activities import WORKER_RUN_ACTIVITY
from ai_res.orchestration.client import temporal_runtime
from ai_res.orchestration.contracts import WORKER_TASK_QUEUE, workflow_id_for
from ai_res.orchestration.platform_port import PlatformPermanentError
from ai_res.orchestration.worker_execution import WorkerDispatch, WorkerExecutionReceipt
from ai_res.orchestration.workers import worker_runtime_worker
from ai_res.platform.config import ConfigError, Settings
from ai_res.platform.worker_runtime_profile import ASSIGNED_WORKER_BUILD_ID
from ai_res.runtime.worker_checkpoint_client import HttpWorkerCheckpointPort
from ai_res.runtime.worker_checkpointer import WorkerCheckpointSaver
from ai_res.runtime.worker_platform_client import HttpWorkerRunPlatform, WorkerPlatformModelGateway, worker_platform_transport_factory
from ai_res.runtime.worker_reasoning import WorkerReasoning
from ai_res.worker_contracts import WorkerContracts

# The native frontend authorizes this exact Activity poller identity and build.
_IDENTITY = "ai-res-worker-runtime"
_BUILD_ID = ASSIGNED_WORKER_BUILD_ID
MODEL_HEARTBEAT_INTERVAL = timedelta(seconds=2)


async def _heartbeat(interval: float) -> None:
    while True:
        activity.heartbeat()
        await asyncio.sleep(interval)


@asynccontextmanager
async def compose_assigned_worker(
    settings: Settings, *, temporal_tls: TLSConfig, platform_ca_file: Path, gateway: LLMGatewayPort | None,
    credential_ttl: timedelta, max_response_bytes: int, checkpoint_page_size: int, checkpoint_write_wait_seconds: float,
    enable_model_call: bool = False,
) -> AsyncIterator[Worker]:
    """A trusted host must supply approved model authority and the private TLS endpoints."""
    if settings.db_host is not None or settings.db_user is not None or settings.db_password_file is not None:
        raise ConfigError("Assigned Worker Runtime cannot have database credentials")
    address, origin, schema = settings.temporal_address, settings.platform_api_url, settings.worker_contract_schema_file
    if not address or not origin or schema is None or settings.service_signing_key_file is None:
        raise ConfigError("Assigned Worker Runtime requires Temporal, Worker Platform and DOC-007 configuration")
    if (not isinstance(temporal_tls, TLSConfig) or not temporal_tls.domain or not temporal_tls.server_root_ca_cert
            or not temporal_tls.client_cert or not temporal_tls.client_private_key):
        raise ConfigError("Assigned Worker Runtime requires direct Temporal mTLS")
    if enable_model_call and (settings.environment != "test" or gateway is not None):
        raise ConfigError("The Worker model command requires a protected test Runtime")
    if not enable_model_call and (gateway is None or isinstance(gateway, UnconfiguredLLMGateway)):
        raise ConfigError("Assigned Worker Runtime requires a governed gateway")
    if (type(checkpoint_page_size) is not int or checkpoint_page_size <= 0
            or not isfinite(checkpoint_write_wait_seconds) or checkpoint_write_wait_seconds <= 0):
        raise ConfigError("Assigned Worker Runtime requires positive checkpoint limits")
    contracts = WorkerContracts.from_file(schema)
    context = SSLContext(PROTOCOL_TLS_CLIENT)
    context.minimum_version = TLSVersion.TLSv1_2
    context.load_verify_locations(cafile=str(platform_ca_file))
    async with httpx.AsyncClient(base_url=origin, verify=context, trust_env=False, follow_redirects=False) as client:
        transport_for = worker_platform_transport_factory(settings, client, credential_ttl, max_response_bytes)

        class AssignedExecutor:
            async def execute(self, dispatch: WorkerDispatch) -> WorkerExecutionReceipt:
                info = activity.info()
                expected_id = f"worker-run-{dispatch.worker_run_id}"
                heartbeat_timeout = info.heartbeat_timeout
                if (info.activity_id != expected_id or info.activity_type != WORKER_RUN_ACTIVITY or info.task_queue != WORKER_TASK_QUEUE
                        or info.workflow_id != workflow_id_for(dispatch.operation_id) or not info.task_token
                        or heartbeat_timeout is None or heartbeat_timeout <= timedelta(0)):
                    raise PlatformPermanentError("Worker Activity does not match its assignment")
                transport = transport_for(dispatch, sha256(info.task_token).digest())
                port = HttpWorkerCheckpointPort(transport)

                def saver(request: WorkerDispatch) -> WorkerCheckpointSaver:
                    return WorkerCheckpointSaver(request.worker_run_id, port, page_limit=checkpoint_page_size,
                                                 write_wait_seconds=checkpoint_write_wait_seconds)

                interval = heartbeat_timeout / 2
                if enable_model_call:
                    interval = min(interval, MODEL_HEARTBEAT_INTERVAL)
                input_ready = asyncio.Event()
                if not enable_model_call:
                    input_ready.set()

                async def keep_liveness() -> None:
                    # The native heartbeat fence requires a committed first entry.
                    await input_ready.wait()
                    await _heartbeat(interval.total_seconds())

                heartbeat = asyncio.create_task(keep_liveness())
                try:
                    model_gateway = gateway if gateway is not None else WorkerPlatformModelGateway(transport)
                    return await WorkerReasoning(
                        model_gateway, HttpWorkerRunPlatform(transport, on_input=input_ready.set), contracts, saver,
                    ).execute(dispatch)
                finally:
                    heartbeat.cancel()
                    with suppress(asyncio.CancelledError):
                        await heartbeat

        temporal = await Client.connect(address, namespace=settings.temporal_namespace, tls=temporal_tls,
                                        identity=_IDENTITY, runtime=temporal_runtime(settings))
        if enable_model_call:
            yield worker_runtime_worker(
                temporal, AssignedExecutor(), build_id=_BUILD_ID, max_heartbeat_throttle_interval=MODEL_HEARTBEAT_INTERVAL,
            )
        else:
            yield worker_runtime_worker(temporal, AssignedExecutor(), build_id=_BUILD_ID)
