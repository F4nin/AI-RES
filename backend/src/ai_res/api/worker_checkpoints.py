"""Private DOC-088 endpoints on the Worker Backend listener."""

from asyncio import timeout
from math import isfinite
from uuid import UUID

from fastapi import FastAPI, Request
from opentelemetry.trace import Tracer
from starlette.responses import JSONResponse

from ai_res.application.worker_checkpoint_broker import WorkerCheckpointBroker
from ai_res.application.worker_consultation_delivery import WorkerConsultationDelivery
from ai_res.application.worker_model_call import WorkerModelCall
from ai_res.application.worker_notice_submission import WorkerNoticeSubmission
from ai_res.application.worker_qa_input_delivery import WorkerQAInputDelivery
from ai_res.application.worker_result_submission import WorkerResultSubmission
from ai_res.modules.iam.platform_credentials import WorkerPlatformAction
from ai_res.platform.boundary import ErrorBoundaryMiddleware, read_bounded_body
from ai_res.platform.clock import utc_now
from ai_res.platform.correlation import CorrelationMiddleware
from ai_res.platform.problems import ErrorCode, ProblemError, install_problem_handlers
from ai_res.platform.telemetry import TelemetryMiddleware

_ACTIONS = {
    "read": WorkerPlatformAction.CHECKPOINT_READ,
    "list": WorkerPlatformAction.CHECKPOINT_LIST,
    "write": WorkerPlatformAction.CHECKPOINT_WRITE,
    "pending-writes": WorkerPlatformAction.CHECKPOINT_PENDING_WRITES,
}


def create_worker_checkpoint_app(
    broker: WorkerCheckpointBroker, *, max_body_bytes: int, body_timeout_seconds: float,
    result_submission: WorkerResultSubmission | None = None, notice_submission: WorkerNoticeSubmission | None = None,
    qa_input_delivery: WorkerQAInputDelivery | None = None, consultation_delivery: WorkerConsultationDelivery | None = None,
    model_call: WorkerModelCall | None = None, tracer: Tracer | None = None,
) -> FastAPI:
    if max_body_bytes <= 0 or not isfinite(body_timeout_seconds) or body_timeout_seconds <= 0:
        raise ValueError("Worker checkpoint API needs positive body and timeout limits.")
    app = FastAPI(title="AI RES private Worker Platform", docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    install_problem_handlers(app)
    app.add_middleware(ErrorBoundaryMiddleware)
    if tracer is not None:
        app.add_middleware(TelemetryMiddleware, tracer=tracer)
    app.add_middleware(CorrelationMiddleware)

    async def signed_body(request: Request) -> tuple[str, bytes, bytes]:
        credentials = request.headers.getlist("authorization")
        authorization = credentials[0] if len(credentials) == 1 else ""
        scheme, _, credential = authorization.partition(" ")
        raw_path = request.scope.get("raw_path")
        query = request.scope["query_string"]
        if scheme.lower() != "bearer" or not credential or not isinstance(raw_path, bytes) or query:
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        try:
            async with timeout(body_timeout_seconds):
                body = await read_bounded_body(request, max_body_bytes)
        except TimeoutError:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Request body was not received within its time limit.") from None
        return credential, raw_path, body

    @app.post("/internal/v1/worker-runs/{workerRunId}/checkpoints/{command}")
    async def checkpoint(request: Request, workerRunId: UUID, command: str) -> JSONResponse:
        action = _ACTIONS.get(command)
        if action is None:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker checkpoint route not found.")
        credential, raw_path, body = await signed_body(request)
        authorized = await broker.authority.authorize_checkpoint(action, workerRunId, credential, body, method=request.method, path=raw_path, query=b"")
        result = await broker.execute(authorized, action, body)
        return JSONResponse(result.model_dump(mode="json", by_alias=True), headers={"Cache-Control": "no-store"})

    if qa_input_delivery is not None:
        @app.post("/internal/v1/worker-runs/{workerRunId}/input")
        async def read_input(request: Request, workerRunId: UUID) -> JSONResponse:
            credential, raw_path, body = await signed_body(request)
            result = await qa_input_delivery.read(workerRunId, credential, body, method=request.method, path=raw_path, query=b"")
            return JSONResponse(result.model_dump(mode="json", by_alias=True, exclude_none=True, exclude_defaults=True),
                                headers={"Cache-Control": "no-store"})

    if consultation_delivery is not None:
        @app.post("/internal/v1/worker-runs/{workerRunId}/consultation-result/read")
        async def read_consultation(request: Request, workerRunId: UUID) -> JSONResponse:
            credential, raw_path, body = await signed_body(request)
            result = await consultation_delivery.read(workerRunId, credential, body, method=request.method, path=raw_path)
            return JSONResponse(result.model_dump(mode="json", by_alias=True, exclude_unset=True), headers={"Cache-Control": "no-store"})

    if model_call is not None:
        @app.post("/internal/v1/worker-runs/{workerRunId}/model/call")
        async def call_model(request: Request, workerRunId: UUID) -> JSONResponse:
            credential, path, body = await signed_body(request)
            result = await model_call.execute(workerRunId, credential, body, method=request.method, path=path)
            return JSONResponse(result.model_dump(mode="json", by_alias=True), headers={"Cache-Control": "no-store"})

    if result_submission is not None:
        @app.post("/internal/v1/worker-runs/{workerRunId}/result")
        async def submit_result(request: Request, workerRunId: UUID) -> JSONResponse:
            credential, raw_path, body = await signed_body(request)
            authorized = await result_submission.authority.authorize_result(
                workerRunId, credential, body, method=request.method, path=raw_path, query=b"",
            )
            result_id = await result_submission.execute(authorized, body)
            return JSONResponse({"id": str(result_id)}, headers={"Cache-Control": "no-store"})

    if notice_submission is not None:
        @app.post("/internal/v1/worker-runs/{workerRunId}/notices")
        async def submit_notice(request: Request, workerRunId: UUID) -> JSONResponse:
            credential, raw_path, body = await signed_body(request)
            received_at = utc_now()
            authorized = await notice_submission.authority.authorize_notice(
                workerRunId, credential, body, method=request.method, path=raw_path, query=b"",
            )
            notice_id = await notice_submission.execute(authorized, body, received_at=received_at)
            return JSONResponse({"id": str(notice_id)}, headers={"Cache-Control": "no-store"})

    return app
