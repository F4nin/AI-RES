"""Fixed private metadata routes for the native Temporal frontend."""
import json
from asyncio import timeout
from typing import Literal
from uuid import UUID

from fastapi import FastAPI, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from pydantic.alias_generators import to_camel
from starlette.responses import JSONResponse

from ai_res.application.native_auth_control import (
    NativeAuthControl,
    NativeBoundCancellation,
    NativeCommand,
    NativeHandoffSourceStop,
    NativePlanCoordinationNotice,
    NativePlanDispatchWake,
    NativeReconciliationDescribe,
    NativeStartIntent,
    NativeTaskAuthorization,
    NativeWorkerIssuance,
    NativeWorkerReply,
    NativeWorkerSchedule,
    NativeWorkerStart,
)
from ai_res.application.platform_control import PlatformAuthFailure, PlatformOperationControl
from ai_res.modules.audit.writer import correlation_uuid
from ai_res.modules.iam.platform_credentials import AuthControlAction, AuthControlRequest, PlatformCredentialVerifier
from ai_res.modules.iam.service_tokens import _unique
from ai_res.modules.iam.task_issuance import IssuanceLookup, TaskExecutionRef, TaskKind
from ai_res.orchestration.contracts import supports_assigned_workflow_major
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.boundary import read_bounded_body
from ai_res.platform.correlation import current_request_id
from ai_res.platform.ports import ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError


class _Body(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")


class _StartBody(_Body):
    caller: Literal["OUTBOX_DISPATCHER"]
    assignment_id: UUID
    workflow_id: str = Field(pattern=r"^operation-[0-9a-f-]{36}$")
    workflow_type: Literal["ManagerIntakeWorkflow", "PlanExecutionWorkflow"]
    namespace: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")
    task_queue: Literal["ai-res-manager"]
    workflow_contract_version: int = Field(strict=True)
    input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def exact_workflow_major(self) -> "_StartBody":
        if not supports_assigned_workflow_major(self.workflow_type, self.workflow_contract_version):
            raise ValueError("Unsupported workflow type and major")
        return self


class _TaskBody(_Body):
    token_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    principal: ServiceName
    namespace: str
    queue: str
    task_kind: TaskKind
    operation_id: UUID
    workflow_run_id: UUID


class _ReconciliationDescribeBody(_Body):
    operation_id: UUID
    workflow_run_id: UUID
    namespace: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")


class _BoundCancellationBody(_ReconciliationDescribeBody):
    assignment_id: UUID


class _HandoffSourceStopBody(_ReconciliationDescribeBody):
    event_id: UUID
    source_worker_run_id: UUID
    source_dispatch_id: UUID
    scheduled_event_id: int | None = Field(default=None, strict=True, ge=1, le=2**63 - 1)
    timeout_attempt: int | None = Field(default=None, strict=True, ge=1, le=2**31 - 1)
    timeout_start_request_id: UUID | None = None

    @model_validator(mode="after")
    def exact_scheduled_event(self) -> "_HandoffSourceStopBody":
        if "scheduled_event_id" in self.model_fields_set and self.scheduled_event_id is None:
            raise ValueError("An explicit scheduled event must be a positive event ID")
        if self.model_fields_set & {"timeout_attempt", "timeout_start_request_id"} and (
            self.scheduled_event_id is None or self.timeout_attempt is None or self.timeout_start_request_id is None
        ):
            raise ValueError("A terminal timeout requires the exact scheduled event and native start")
        return self


class _PlanDispatchWakeBody(_ReconciliationDescribeBody):
    event_id: UUID
    invalidated_assignment_id: UUID | Literal[""]
    expected_dispatch_id: UUID | None = None
    source_worker_run_id: UUID | None = None

    @model_validator(mode="after")
    def exact_handoff_pair(self) -> "_PlanDispatchWakeBody":
        if self.model_fields_set & {"expected_dispatch_id", "source_worker_run_id"} and (
            self.expected_dispatch_id is None or self.source_worker_run_id is None or self.invalidated_assignment_id != ""
        ):
            raise ValueError("An active HANDOFF requires two exact references and a positive wake")
        return self


class _PlanCoordinationNoticeBody(_ReconciliationDescribeBody):
    event_id: UUID


class _WorkerActivityBinding(_ReconciliationDescribeBody):
    activity_id: str = Field(pattern=r"^worker-run-[0-9a-f-]{36}$")
    activity_type: Literal["execute_worker_run"]
    task_queue: Literal["ai-res-workers"]


class _WorkerScheduleBody(_WorkerActivityBinding):
    assignment_id: UUID
    worker_run_id: UUID
    readiness_evaluation_id: UUID
    run_grant_id: UUID

    def schedule(self) -> NativeWorkerSchedule:
        dispatch = WorkerDispatch(self.operation_id, self.worker_run_id, self.assignment_id, self.readiness_evaluation_id, self.run_grant_id)
        return NativeWorkerSchedule(dispatch, self.workflow_run_id, self.namespace, self.activity_id)


class _WorkerTaskToken(_WorkerActivityBinding):
    principal: Literal["WORKER_RUNTIME"]
    identity: Literal["ai-res-worker-runtime"]
    token_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    scheduled_event_id: int = Field(strict=True, ge=1, le=2**63 - 1)
    attempt: int = Field(strict=True, ge=1, le=2**31 - 1)


class _WorkerNativeStart(_Body):
    request_id: UUID
    stamp: int = Field(strict=True, ge=0, le=2**31 - 1)


class _WorkerIssuanceBody(_WorkerScheduleBody, _WorkerTaskToken):
    native_start: _WorkerNativeStart | None = None

    @model_validator(mode="after")
    def exact_native_start(self) -> "_WorkerIssuanceBody":
        if self.native_start is None and "native_start" in self.model_fields_set:
            raise ValueError("Omit nativeStart for a legacy issuance")
        return self

    def issuance(self) -> NativeWorkerIssuance:
        start = self.native_start
        return NativeWorkerIssuance(
            self.schedule(), bytes.fromhex(self.token_sha256), self.scheduled_event_id, self.attempt,
            None if start is None else NativeWorkerStart(start.request_id, start.stamp),
        )


class _WorkerReplyBody(_WorkerTaskToken):
    outcome: Literal["COMPLETED", "FAILED", "CANCELLED", "HEARTBEAT"]
    worker_result_id: UUID | None = None

    @model_validator(mode="after")
    def exact_result(self) -> "_WorkerReplyBody":
        if (self.worker_result_id is not None) != (self.outcome == "COMPLETED"):
            raise ValueError("Worker result reference required only for completion")
        return self


def register_native_auth_control(
    app: FastAPI, control: NativeAuthControl, audit: PlatformOperationControl, verifier: PlatformCredentialVerifier,
    *, max_bytes: int, timeout_seconds: float,
) -> None:
    async def decide(request: Request, action: AuthControlAction) -> Response:
        correlation = correlation_uuid(current_request_id())
        credentials = request.headers.getlist("authorization")
        authorization = credentials[0] if len(credentials) == 1 else ""
        scheme, _, credential_text = authorization.partition(" ")
        raw_path = request.scope.get("raw_path")
        query = request.scope["query_string"]
        if (scheme.lower() != "bearer" or not isinstance(raw_path, bytes) or not verifier.matches_transport(
            credential_text, AuthControlRequest(action, b""), received_method=request.method, received_path=raw_path, received_query=query,
        )):
            await audit.record_auth_failure(PlatformAuthFailure.INVALID_CREDENTIAL, correlation)
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        try:
            async with timeout(timeout_seconds):
                raw = await read_bounded_body(request, max_bytes)
        except (TimeoutError, ProblemError):
            await audit.record_auth_failure(PlatformAuthFailure.INVALID_REQUEST, correlation)
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid native authorization request.") from None
        credential = verifier.verify_auth_control(credential_text, AuthControlRequest(action, raw), received_method=request.method,
                                                 received_path=raw_path, received_query=query)
        if credential is None:
            await audit.record_auth_failure(PlatformAuthFailure.INVALID_CREDENTIAL, correlation)
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        try:
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
            command: NativeCommand
            if action is AuthControlAction.AUTHORIZE_START:
                start = _StartBody.model_validate(data)
                command = NativeStartIntent(start.assignment_id, start.workflow_id, start.workflow_type, start.namespace, start.task_queue,
                                            start.workflow_contract_version, bytes.fromhex(start.input_sha256))
            elif action in {AuthControlAction.AUTHORIZE_RECONCILIATION_DESCRIBE, AuthControlAction.AUTHORIZE_BOUND_STATUS}:
                describe = _ReconciliationDescribeBody.model_validate(data)
                command = NativeReconciliationDescribe(describe.operation_id, describe.workflow_run_id, describe.namespace,
                                                       active_status_only=action is AuthControlAction.AUTHORIZE_BOUND_STATUS)
            elif action is AuthControlAction.AUTHORIZE_BOUND_CANCEL:
                cancellation = _BoundCancellationBody.model_validate(data)
                command = NativeBoundCancellation(cancellation.assignment_id, cancellation.operation_id, cancellation.workflow_run_id, cancellation.namespace)
            elif action is AuthControlAction.AUTHORIZE_HANDOFF_SOURCE_STOP:
                if isinstance(data, dict) and "tokenSha256" in data:
                    heartbeat = _WorkerTaskToken.model_validate(data)
                    source = UUID(heartbeat.activity_id.removeprefix("worker-run-"))
                    if heartbeat.activity_id != f"worker-run-{source}":
                        raise ValueError("HANDOFF heartbeat requires the exact Activity ID")
                    command = NativeHandoffSourceStop(
                        heartbeat.operation_id, heartbeat.workflow_run_id, heartbeat.namespace, source,
                        scheduled_event_id=heartbeat.scheduled_event_id, attempt=heartbeat.attempt, digest=bytes.fromhex(heartbeat.token_sha256),
                    )
                else:
                    stop = _HandoffSourceStopBody.model_validate(data)
                    command = NativeHandoffSourceStop(
                        stop.operation_id, stop.workflow_run_id, stop.namespace, stop.source_worker_run_id,
                        stop.event_id, stop.source_dispatch_id, stop.scheduled_event_id,
                        timeout_attempt=stop.timeout_attempt, timeout_start_request_id=stop.timeout_start_request_id,
                    )
            elif action is AuthControlAction.AUTHORIZE_PLAN_DISPATCH_WAKE:
                wake = _PlanDispatchWakeBody.model_validate(data)
                command = NativePlanDispatchWake(
                    wake.event_id, wake.invalidated_assignment_id or None, wake.operation_id, wake.workflow_run_id, wake.namespace,
                    wake.expected_dispatch_id, wake.source_worker_run_id,
                )
            elif action is AuthControlAction.AUTHORIZE_PLAN_COORDINATION_NOTICE:
                notice = _PlanCoordinationNoticeBody.model_validate(data)
                command = NativePlanCoordinationNotice(notice.event_id, notice.operation_id, notice.workflow_run_id, notice.namespace)
            elif action is AuthControlAction.AUTHORIZE_WORKER_SCHEDULE:
                command = _WorkerScheduleBody.model_validate(data).schedule()
            elif action is AuthControlAction.REGISTER_WORKER_ACTIVITY:
                command = _WorkerIssuanceBody.model_validate(data).issuance()
            elif action is AuthControlAction.CHECK_WORKER_ACTIVITY_REPLY:
                reply = _WorkerReplyBody.model_validate(data)
                command = NativeWorkerReply(
                    reply.operation_id, reply.workflow_run_id, reply.namespace, reply.activity_id,
                    bytes.fromhex(reply.token_sha256), reply.scheduled_event_id, reply.attempt, reply.outcome, reply.worker_result_id,
                )
            else:
                task = _TaskBody.model_validate(data)
                key = IssuanceLookup(bytes.fromhex(task.token_sha256), task.principal, task.namespace, task.queue, task.task_kind)
                command = NativeTaskAuthorization(key, TaskExecutionRef(task.operation_id, task.workflow_run_id),
                                                  action is AuthControlAction.REGISTER_TASK, action is AuthControlAction.WORKFLOW_TASK_CONTEXT)
        except (ValueError, ValidationError):
            await audit.record_auth_failure(PlatformAuthFailure.INVALID_REQUEST, correlation)
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid native authorization request.") from None
        context = await control.authorize(credential, command, correlation)
        headers = {"Cache-Control": "no-store"}
        if context is not None:
            return JSONResponse({"assignmentId": str(context.assignment_id), "workflowType": context.workflow_type,
                                 "workflowContractVersion": context.workflow_contract_version, "inputSha256": context.input_digest.hex(),
                                 "operationStatus": context.operation_status}, headers=headers)
        return Response(status_code=204, headers=headers)

    @app.post("/internal/auth-control/v1/authorize-start", status_code=204)
    async def check_start(request: Request) -> Response:
        return await decide(request, AuthControlAction.AUTHORIZE_START)

    @app.post("/internal/auth-control/v1/authorize-worker-schedule", status_code=204)
    async def check_worker_schedule(request: Request) -> Response:
        return await decide(request, AuthControlAction.AUTHORIZE_WORKER_SCHEDULE)

    @app.post("/internal/auth-control/v1/register-worker-activity", status_code=204)
    async def register_worker_activity(request: Request) -> Response:
        return await decide(request, AuthControlAction.REGISTER_WORKER_ACTIVITY)

    @app.post("/internal/auth-control/v1/check-worker-activity-reply", status_code=204)
    async def check_worker_activity_reply(request: Request) -> Response:
        return await decide(request, AuthControlAction.CHECK_WORKER_ACTIVITY_REPLY)

    @app.post("/internal/auth-control/v1/authorize-reconciliation-describe", status_code=204)
    async def check_reconciliation_describe(request: Request) -> Response:
        return await decide(request, AuthControlAction.AUTHORIZE_RECONCILIATION_DESCRIBE)

    @app.post("/internal/auth-control/v1/authorize-bound-status", status_code=204)
    async def check_bound_status(request: Request) -> Response:
        return await decide(request, AuthControlAction.AUTHORIZE_BOUND_STATUS)

    @app.post("/internal/auth-control/v1/authorize-plan-dispatch-wake", status_code=204)
    async def check_plan_dispatch_wake(request: Request) -> Response:
        return await decide(request, AuthControlAction.AUTHORIZE_PLAN_DISPATCH_WAKE)

    @app.post("/internal/auth-control/v1/authorize-plan-coordination-notice", status_code=204)
    async def check_plan_coordination_notice(request: Request) -> Response:
        return await decide(request, AuthControlAction.AUTHORIZE_PLAN_COORDINATION_NOTICE)

    @app.post("/internal/auth-control/v1/authorize-handoff-source-stop", status_code=204)
    async def check_handoff_source_stop(request: Request) -> Response:
        return await decide(request, AuthControlAction.AUTHORIZE_HANDOFF_SOURCE_STOP)

    @app.post("/internal/auth-control/v1/authorize-bound-cancel", status_code=204)
    async def check_bound_cancel(request: Request) -> Response:
        return await decide(request, AuthControlAction.AUTHORIZE_BOUND_CANCEL)

    @app.post("/internal/auth-control/v1/register-task", status_code=204)
    async def register_task(request: Request) -> Response:
        return await decide(request, AuthControlAction.REGISTER_TASK)

    @app.post("/internal/auth-control/v1/check-task", status_code=204)
    async def check_task(request: Request) -> Response:
        return await decide(request, AuthControlAction.CHECK_TASK)

    @app.post("/internal/auth-control/v1/workflow-task-context")
    async def workflow_task_context(request: Request) -> Response:
        return await decide(request, AuthControlAction.WORKFLOW_TASK_CONTEXT)
