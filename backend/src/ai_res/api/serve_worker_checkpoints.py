"""Private Worker Backend listener for the DOC-088 checkpoint commands."""

import ssl
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import FastAPI

from ai_res.api.worker_checkpoints import create_worker_checkpoint_app
from ai_res.application.worker_checkpoint_broker import WorkerCheckpointBroker
from ai_res.application.worker_consultation_delivery import (
    ConsultationActivityLiveness,
    ConsultationDisclosurePolicy,
    WorkerConsultationDelivery,
    validate_consultation_window,
)
from ai_res.application.worker_execution_host import PlanWorkerExecutionHost
from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_start import WorkerInputStart, WorkerStartPurpose
from ai_res.application.worker_model_call import WorkerModelCall, WorkerModelCallConfig
from ai_res.application.worker_notice_submission import WorkerNoticeSubmission
from ai_res.application.worker_qa_input_delivery import QAInputAdmission, WorkerInputDelivery
from ai_res.application.worker_result_submission import WorkerResultSubmission
from ai_res.db.engine import create_runtime_engine
from ai_res.db.session import create_session_factory
from ai_res.modules.iam.platform_credentials import PlatformCredentialLimits, PlatformCredentialVerifier
from ai_res.modules.iam.service_tokens import load_public_keys
from ai_res.modules.idempotency.service import load_keyring
from ai_res.modules.worker_coordination.admission import CoordinationLimits
from ai_res.platform.config import ConfigError, Settings
from ai_res.platform.export import install_telemetry
from ai_res.platform.ports import PolicyDecisionPort, ServiceName
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import WorkerOutputContracts


def create_worker_checkpoint_listener(
    worker: Settings, storage: Settings, policy: PolicyDecisionPort, *, checkpoint_max_bytes: int, checkpoint_max_page: int, port: int = 8443,
    output_contracts: WorkerOutputContracts | None = None, enable_notice_submission: bool = False,
    coordination_limits: CoordinationLimits | None = None, consultation_policy: ConsultationDisclosurePolicy | None = None,
    consultation_liveness: ConsultationActivityLiveness | None = None, consultation_window_seconds: float | None = None,
    enable_consultation: bool = False,
    qa_input_admission: QAInputAdmission | None = None,
    primary_input_admission: QAInputAdmission | None = None,
    first_start: WorkerInputStart | None = None, execution_services: PlanWorkerExecutionHost | None = None,
    model_calls: WorkerModelCallConfig | None = None,
) -> uvicorn.Config:
    """Use a dedicated Worker Backend role and a separate checkpoint pool."""
    if (worker.db_user, storage.db_user) != ("ai_res_worker_platform_api", "ai_res_checkpointer"):
        raise ConfigError("Worker checkpoint listener requires its dedicated PostgreSQL roles")
    for settings in (worker, storage):
        if settings.db_name != "ai_res_db" or settings.db_sslmode != "verify-full" or settings.db_sslrootcert_file is None:
            raise ConfigError("Worker checkpoint listener requires verified PostgreSQL TLS")
    if (worker.db_host, worker.db_port) != (storage.db_host, storage.db_port):
        raise ConfigError("Worker checkpoint roles must connect to the same PostgreSQL server")
    consultation_enabled = enable_consultation or consultation_policy is not None
    if (consultation_enabled != (consultation_liveness is not None)
            or consultation_enabled != (consultation_window_seconds is not None)):
        raise ConfigError("Worker consultation delivery requires stored ACL, native Activity liveness and an explicit observation window")
    if consultation_window_seconds is not None:
        try:
            validate_consultation_window(consultation_window_seconds)
        except ValueError as error:
            raise ConfigError(str(error)) from None
    if coordination_limits is not None and not enable_notice_submission:
        raise ConfigError("Worker coordination intake requires the enabled notice listener")
    if first_start is not None and (
        (WorkerStartPurpose.PRIMARY in first_start.purposes and primary_input_admission is None)
        or (WorkerStartPurpose.INDEPENDENT_QA in first_start.purposes and qa_input_admission is None)
    ):
        raise ConfigError("Each Worker first-entry purpose requires an explicit model admission policy")

    if execution_services is not None and (qa_input_admission is not None or primary_input_admission is not None or first_start is not None):
        raise ConfigError("Worker execution host supplies its own exact input admission and first start")
    if model_calls is not None and (worker.environment != "test" or execution_services is None):
        raise ConfigError("Worker model calls require the protected test execution host")
    if execution_services is not None:
        if output_contracts is not None and output_contracts is not execution_services.result_contracts:
            raise ConfigError("Worker execution host and result listener require the same output contracts")
        output_contracts = execution_services.result_contracts

    cert, key, registry_path = worker.platform_tls_certificate_file, worker.platform_tls_key_file, worker.service_public_keys_file
    if cert is None or key is None or registry_path is None:
        raise ConfigError("Worker checkpoint listener requires TLS and the Worker public key registry")
    body, credential, concurrency = worker.platform_request_max_bytes, worker.platform_credential_max_bytes, worker.platform_listener_max_connections
    if body is None or credential is None or concurrency is None or min(checkpoint_max_bytes, checkpoint_max_page) < 1:
        raise ConfigError("Worker checkpoint listener requires explicit ingress and storage limits")
    contract_schema = worker.worker_contract_schema_file
    with_submissions = enable_notice_submission or output_contracts is not None
    with_input = execution_services is not None or qa_input_admission is not None or primary_input_admission is not None
    with_worker_contracts = with_submissions or with_input
    if with_worker_contracts and contract_schema is None:
        raise ConfigError("Worker input and submissions require DOC-007")
    contracts = WorkerContracts.from_file(contract_schema) if with_worker_contracts and contract_schema is not None else None
    keyring = load_keyring(worker) if with_submissions else None
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    try:
        context.load_cert_chain(cert, key)
    except (ValueError, OSError):
        raise ConfigError("Invalid Worker checkpoint listener TLS configuration") from None

    registry = load_public_keys(registry_path)
    if set(registry) != {ServiceName.WORKER_RUNTIME}:
        raise ConfigError("Worker checkpoint listener requires a Worker-only key registry")
    limits = PlatformCredentialLimits(timedelta(seconds=worker.service_token_max_ttl_seconds), timedelta(0), body, credential)
    verifier = PlatformCredentialVerifier(
        [], limits, worker_keys=[Ed25519PublicKey.from_public_bytes(raw) for raw in registry[ServiceName.WORKER_RUNTIME]],
    )
    with_storage = create_runtime_engine(storage, telemetry_name="worker-checkpointer")
    with_authority = create_runtime_engine(worker, telemetry_name="worker-platform-api")
    factory = create_session_factory(with_authority)
    authority = WorkerInputAuthority(factory, verifier, policy, policy_timeout_seconds=worker.policy_timeout_seconds)
    broker = WorkerCheckpointBroker(factory, create_session_factory(with_storage), authority,
                                    max_bytes=checkpoint_max_bytes, max_page_size=checkpoint_max_page)
    submission = None
    notices = None
    input_delivery = None
    if contracts is not None and keyring is not None:
        if enable_notice_submission:
            notices = WorkerNoticeSubmission(factory, authority, contracts, keyring, coordination_limits=coordination_limits)
        if output_contracts is not None:
            submission = WorkerResultSubmission(factory, authority, contracts, output_contracts, keyring)
    if contracts is not None and execution_services is not None:
        input_delivery = execution_services.build_input_delivery(authority, contracts)
    elif contracts is not None and with_input:
        input_delivery = WorkerInputDelivery(
            authority, contracts, admission=qa_input_admission, primary_admission=primary_input_admission,
            first_start=first_start,
            timeout_seconds=worker.policy_timeout_seconds,
        )
    consultation_delivery = None
    if consultation_enabled and consultation_liveness is not None and consultation_window_seconds is not None:
        consultation_delivery = WorkerConsultationDelivery(
            factory, authority, consultation_policy, consultation_liveness,
            timeout_seconds=worker.policy_timeout_seconds, window_seconds=consultation_window_seconds, max_response_bytes=body,
        )
    telemetry = install_telemetry(worker, "ai-res-worker-platform-api")
    model_call = None
    if model_calls is not None and input_delivery is not None:
        model_call = WorkerModelCall(authority, input_delivery, model_calls, max_response_bytes=body)
    app = create_worker_checkpoint_app(
        broker, max_body_bytes=body, body_timeout_seconds=worker.platform_api_timeout_seconds, result_submission=submission,
        notice_submission=notices, qa_input_delivery=input_delivery, consultation_delivery=consultation_delivery, model_call=model_call,
        tracer=telemetry.tracer_provider.get_tracer("ai_res.worker_platform_api"),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            if execution_services is None:
                yield
            else:
                async with execution_services.running():
                    yield
        finally:
            await with_authority.dispose()
            await with_storage.dispose()

    app.router.lifespan_context = lifespan
    return uvicorn.Config(
        app, host=str(worker.platform_listener_bind_host), port=port, ssl_certfile=str(cert), ssl_keyfile=str(key), ssl_version=ssl.PROTOCOL_TLS_SERVER,
        limit_concurrency=concurrency, http="h11", ws="none", h11_max_incomplete_event_size=credential * 2,
        access_log=False, log_config=None, server_header=False, proxy_headers=False,
    )
