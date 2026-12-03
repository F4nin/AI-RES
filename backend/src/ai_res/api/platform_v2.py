"""Private ar2 operation controller. Assembled on its own listener during ADR-129 cutover."""
import json
from asyncio import timeout
from math import isfinite
from typing import Any, Self
from uuid import UUID

from fastapi import FastAPI, Request, Response
from opentelemetry.sdk.trace import TracerProvider
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from pydantic.alias_generators import to_camel

from ai_res.application.manager_coordination_control import AssignedCoordinationCommand, CoordinationDecisionInput
from ai_res.application.manager_readiness_control import RecordedPlanWorkerDecision
from ai_res.application.manager_worker_result_receipt import AssignedWorkerResultReceiptCommand
from ai_res.application.manager_worker_review_control import AssignedWorkerReviewCommand, ManagerWorkerReviewDecision
from ai_res.application.platform_control import AssignedWorkerDispatch, PlatformAuthFailure, PlatformOperationCommand, PlatformOperationControl
from ai_res.application.platform_manager import AssignedManagerInput
from ai_res.application.worker_coordination import ManagerCoordinationDecision, ManagerCoordinationOutcome, ManagerCoordinationProposal
from ai_res.modules.audit.writer import correlation_uuid
from ai_res.modules.epics.manager_proposals import ProposalContent
from ai_res.modules.iam.platform_credentials import PlatformAction, PlatformCredentialVerifier, PlatformRequest
from ai_res.modules.iam.service_tokens import _unique
from ai_res.platform.boundary import ErrorBoundaryMiddleware, read_bounded_body
from ai_res.platform.correlation import CorrelationMiddleware, current_request_id
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision
from ai_res.platform.problems import ErrorCode, ProblemError, install_problem_handlers
from ai_res.platform.telemetry import TelemetryMiddleware
from ai_res.worker_contracts.coordination import HandoffSourceDisposition


class _ExecutionBody(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")
    workflow_id: str = Field(min_length=1)
    workflow_run_id: UUID


class _PlanDispatchBody(_ExecutionBody):
    workflow_id: str = Field(pattern=r"^operation-[0-9a-f-]{36}$")


class _WorkerDispatchBody(_PlanDispatchBody):
    wake_event_id: UUID | None = None
    source_worker_run_id: UUID | None = None

    @model_validator(mode="after")
    def exact_handoff_pair(self) -> Self:
        if self.model_fields_set & {"wake_event_id", "source_worker_run_id"} and (
            self.wake_event_id is None or self.source_worker_run_id is None
        ):
            raise ValueError("active HANDOFF requires both references")
        return self


class _ReadinessBody(_PlanDispatchBody):
    decision: PlanWorkerReadinessDecision
    input_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class _WorkerReceiptBody(_PlanDispatchBody):
    worker_run_id: UUID
    worker_dispatch_assignment_id: UUID
    readiness_evaluation_id: UUID
    include_terminal: bool = Field(default=False, strict=True)


class _WorkerReviewReadBody(_PlanDispatchBody):
    worker_run_id: UUID
    worker_result_id: UUID
    include_consultation: bool = Field(default=False, strict=True)
    receipt_decision_id: UUID | None = None

    @model_validator(mode="after")
    def exact_receipt_mode(self) -> Self:
        if "receipt_decision_id" in self.model_fields_set and (self.receipt_decision_id is None or self.include_consultation):
            raise ValueError("Receipt mode requires a decision ID without consultation context")
        return self


class _WorkerReviewDecisionBody(_PlanDispatchBody):
    decision: ManagerWorkerReviewDecision


class _CoordinationBody(_PlanDispatchBody):
    source_worker_run_id: UUID
    coordination_request_id: UUID


class _CoordinationEventBody(_PlanDispatchBody):
    event_id: UUID


class _CoordinationDecisionBody(_CoordinationBody):
    request_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    outcome: ManagerCoordinationOutcome
    rationale: str = Field(min_length=1, max_length=4000)
    source_run_disposition: HandoffSourceDisposition | None = None

    @field_validator("rationale")
    @classmethod
    def valid_rationale(cls, value: str) -> str:
        if "\x00" in value or not value.strip():
            raise ValueError("invalid rationale")
        return value


class _FailureBody(_ExecutionBody):
    code: str = Field(min_length=1, max_length=64, pattern=r"^[A-Z][A-Z0-9_]*$")


class _DraftBody(_ExecutionBody):
    goal: str | None = Field(max_length=20_000)
    scope: str | None = Field(max_length=20_000)
    primary_question: str | None = Field(max_length=20_000)

    @field_validator("goal", "scope", "primary_question")
    @classmethod
    def reject_nul(cls, value: str | None) -> str | None:
        if value is not None and "\x00" in value:
            raise ValueError("invalid text")
        return value


class _ContextDraftBody(_DraftBody):
    context_version_id: UUID


_BODY_MODELS: dict[PlatformAction, type[_ExecutionBody]] = {
    PlatformAction.RECORD_FAILURE: _FailureBody,
    PlatformAction.RECORD_MANAGER_DRAFT: _DraftBody,
    PlatformAction.READ_WORKER_DISPATCH: _WorkerDispatchBody,
    PlatformAction.RECORD_WORKER_READINESS: _ReadinessBody,
    PlatformAction.READ_WORKER_READINESS_INPUT: _PlanDispatchBody,
    PlatformAction.READ_COORDINATION_REQUEST: _CoordinationBody,
    PlatformAction.RECORD_COORDINATION_DECISION: _CoordinationDecisionBody,
    PlatformAction.READ_COORDINATION_EVENT: _CoordinationEventBody,
    PlatformAction.READ_WORKER_RESULT_RECEIPT: _WorkerReceiptBody,
    PlatformAction.READ_WORKER_RESULT_REVIEW: _WorkerReviewReadBody,
    PlatformAction.RECORD_WORKER_RESULT_REVIEW: _WorkerReviewDecisionBody,
    PlatformAction.RECORD_QA_RESULT_REVIEW: _WorkerReviewDecisionBody,
}


def create_platform_v2_app(
    control: PlatformOperationControl, verifier: PlatformCredentialVerifier, *,
    max_body_bytes: int, body_timeout_seconds: float, tracer_provider: TracerProvider | None = None,
) -> FastAPI:
    if max_body_bytes <= 0 or not isfinite(body_timeout_seconds) or body_timeout_seconds <= 0:
        raise ValueError("Platform API needs positive body size and duration limits")
    app = FastAPI(title="AI RES private Platform API", docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    install_problem_handlers(app)
    if tracer_provider is not None:
        app.add_middleware(TelemetryMiddleware, tracer=tracer_provider.get_tracer("ai_res.platform_api"))

    async def execute(
        request: Request, operation_id: UUID, action: PlatformAction, *, adaptive_input: bool = False, epic_context: bool = False,
    ) -> dict[str, Any]:
        request_id = correlation_uuid(current_request_id())
        headers = request.headers.getlist("authorization")
        authorization = headers[0] if len(headers) == 1 else ""
        scheme, _, token = authorization.partition(" ")
        raw_path = request.scope.get("raw_path")
        query = request.scope["query_string"]
        if (
            scheme.lower() != "bearer" or not isinstance(raw_path, bytes)
            or not verifier.matches_transport(token, PlatformRequest(action, operation_id, b"", adaptive_input, epic_context),
                                              received_method=request.method, received_path=raw_path, received_query=query)
        ):
            await control.record_auth_failure(PlatformAuthFailure.INVALID_CREDENTIAL, request_id)
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        try:
            async with timeout(body_timeout_seconds):
                raw_body = await read_bounded_body(request, max_body_bytes)
        except TimeoutError:
            await control.record_auth_failure(PlatformAuthFailure.INVALID_REQUEST, request_id)
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Request body was not received within its time limit.") from None
        except ProblemError:
            await control.record_auth_failure(PlatformAuthFailure.INVALID_REQUEST, request_id)
            raise
        credential = verifier.verify(
            token, PlatformRequest(action, operation_id, raw_body, adaptive_input, epic_context), received_method=request.method,
            received_path=raw_path, received_query=query,
        )
        if credential is None:
            await control.record_auth_failure(PlatformAuthFailure.INVALID_CREDENTIAL, request_id)
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        model = _ContextDraftBody if epic_context and action is PlatformAction.RECORD_MANAGER_DRAFT else _BODY_MODELS.get(action, _ExecutionBody)
        try:
            body = model.model_validate(json.loads(raw_body.decode("utf-8"), object_pairs_hook=_unique))
        except (ValueError, ValidationError):
            await control.record_auth_failure(PlatformAuthFailure.INVALID_REQUEST, request_id)
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid control request.") from None
        version = body.context_version_id if isinstance(body, _ContextDraftBody) else None
        proposal = ProposalContent(body.goal, body.scope, body.primary_question, version) if isinstance(body, _DraftBody) else None
        coordination = None
        worker_review = None
        worker_receipt = None
        if isinstance(body, _WorkerReceiptBody):
            worker_receipt = AssignedWorkerResultReceiptCommand(
                operation_id, body.workflow_id, body.workflow_run_id, action,
                body.worker_run_id, body.worker_dispatch_assignment_id, body.readiness_evaluation_id, body.include_terminal,
            )
        if isinstance(body, (_WorkerReviewReadBody, _WorkerReviewDecisionBody)):
            review_decision = body.decision if isinstance(body, _WorkerReviewDecisionBody) else None
            worker_review = AssignedWorkerReviewCommand(
                operation_id, body.workflow_id, body.workflow_run_id, action,
                body.worker_run_id if isinstance(body, _WorkerReviewReadBody) else body.decision.worker_run_id,
                body.worker_result_id if isinstance(body, _WorkerReviewReadBody) else body.decision.worker_result_id,
                review_decision, isinstance(body, _WorkerReviewReadBody) and body.include_consultation,
                body.receipt_decision_id if isinstance(body, _WorkerReviewReadBody) else None,
            )
        if isinstance(body, _CoordinationBody):
            decision = None
            if isinstance(body, _CoordinationDecisionBody):
                decision = CoordinationDecisionInput(
                    bytes.fromhex(body.request_sha256), body.outcome, body.rationale, body.source_run_disposition,
                )
            coordination = AssignedCoordinationCommand(
                operation_id, body.workflow_id, body.workflow_run_id, action, body.source_worker_run_id, body.coordination_request_id, decision,
            )
        command = PlatformOperationCommand(operation_id, body.workflow_id, body.workflow_run_id, action,
                                           body.code if isinstance(body, _FailureBody) else None, proposal, epic_context=epic_context,
                                           coordination=coordination,
                                           readiness=body.decision if isinstance(body, _ReadinessBody) else None,
                                           worker_review=worker_review, worker_receipt=worker_receipt,
                                           coordination_event_id=body.event_id if isinstance(body, _CoordinationEventBody) else None,
                                           readiness_input_hash=body.input_sha256 if isinstance(body, _ReadinessBody) else None,
                                           wake_event_id=body.wake_event_id if isinstance(body, _WorkerDispatchBody) else None,
                                           source_worker_run_id=body.source_worker_run_id if isinstance(body, _WorkerDispatchBody) else None)
        state = await control.execute(credential, command, request_id)
        if isinstance(state, dict):
            return state
        if isinstance(state, RecordedPlanWorkerDecision):
            return {"operationId": str(state.operation_id), "decisionId": str(state.decision_id)}
        if isinstance(state, ManagerCoordinationProposal):
            return {"operationId": str(operation_id), "requestSha256": state.request_sha256, "proposal": state.proposal}
        if isinstance(state, ManagerCoordinationDecision):
            return {"operationId": str(operation_id), "decisionId": str(state.id), "outcome": state.outcome.value}
        if isinstance(state, AssignedWorkerDispatch):
            dispatch = state.dispatch
            if dispatch is None:
                return {"operationId": str(state.operation_id), "status": "WAITING", "reason": "NO_READY_ASSIGNMENT"}
            return {
                "operationId": str(state.operation_id), "status": "READY", "workerRunId": str(dispatch.worker_run_id),
                "assignmentId": str(dispatch.assignment_id), "readinessEvaluationId": str(dispatch.readiness_evaluation_id),
                "runGrantId": str(dispatch.run_grant_id),
            }
        if isinstance(state, AssignedManagerInput):
            result = {"operationId": state.operation_id, "message": state.message}
            if epic_context:
                if state.context is None:
                    raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Assigned context unavailable.")
                return {**result, "contextVersionId": state.context.version_id, "epicState": state.context.state.model_dump(by_alias=True)}
            if adaptive_input:
                # A journal record alone does not establish current ACL or classification.
                return {**result, "recentQuestions": [], "historyTruncated": False}
            return result
        return {"operationId": state.operation_id, "status": state.status}

    @app.post("/internal/v2/operations/{operationId}/start-acknowledgement")
    async def acknowledge_start(request: Request, operationId: UUID) -> dict[str, Any]:
        return await execute(request, operationId, PlatformAction.ACKNOWLEDGE_START)

    @app.post("/internal/v2/operations/{operationId}/failure")
    async def record_failure(request: Request, operationId: UUID) -> dict[str, Any]:
        return await execute(request, operationId, PlatformAction.RECORD_FAILURE)

    @app.post("/internal/v2/operations/{operationId}/cancellation-confirmation")
    async def confirm_cancellation(request: Request, operationId: UUID) -> dict[str, Any]:
        return await execute(request, operationId, PlatformAction.CONFIRM_CANCELLATION)

    @app.post("/internal/v3/operations/{operationId}/manager-input")
    async def read_manager_input(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.READ_MANAGER_INPUT)

    @app.post("/internal/v4/operations/{operationId}/manager-input")
    async def read_adaptive_manager_input(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.READ_MANAGER_INPUT, adaptive_input=True)

    @app.post("/internal/v3/operations/{operationId}/manager-draft")
    async def record_manager_draft(request: Request, operationId: UUID) -> dict[str, Any]:
        return await execute(request, operationId, PlatformAction.RECORD_MANAGER_DRAFT)

    @app.post("/internal/v5/operations/{operationId}/manager-input")
    async def read_manager_context(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.READ_MANAGER_INPUT, epic_context=True)

    @app.post("/internal/v5/operations/{operationId}/manager-draft")
    async def record_context_draft(request: Request, operationId: UUID) -> dict[str, Any]:
        return await execute(request, operationId, PlatformAction.RECORD_MANAGER_DRAFT, epic_context=True)

    @app.post("/internal/v3/operations/{operationId}/plan-tasks")
    async def materialize_plan_tasks(request: Request, operationId: UUID) -> dict[str, Any]:
        return await execute(request, operationId, PlatformAction.MATERIALIZE_PLAN_TASKS)

    @app.post("/internal/v4/operations/{operationId}/worker-dispatch")
    async def read_worker_dispatch(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.READ_WORKER_DISPATCH)

    @app.post("/internal/v4/operations/{operationId}/worker-readiness-decision")
    async def record_worker_readiness(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.RECORD_WORKER_READINESS)

    @app.post("/internal/v4/operations/{operationId}/worker-readiness-input")
    async def worker_readiness_input(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.READ_WORKER_READINESS_INPUT)

    @app.post("/internal/v4/operations/{operationId}/worker-coordination-request")
    async def read_coordination_request(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.READ_COORDINATION_REQUEST)

    @app.post("/internal/v4/operations/{operationId}/worker-coordination-event")
    async def coordination_event(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.READ_COORDINATION_EVENT)

    @app.post("/internal/v4/operations/{operationId}/worker-coordination-decision")
    async def record_coordination_decision(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.RECORD_COORDINATION_DECISION)

    @app.post("/internal/v4/operations/{operationId}/worker-result-receipt")
    async def read_worker_result_receipt(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.READ_WORKER_RESULT_RECEIPT)

    @app.post("/internal/v4/operations/{operationId}/worker-result-review-input")
    async def read_worker_result_review(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.READ_WORKER_RESULT_REVIEW)

    @app.post("/internal/v4/operations/{operationId}/worker-result-review-decision")
    async def record_worker_result_review(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.RECORD_WORKER_RESULT_REVIEW)

    @app.post("/internal/v4/operations/{operationId}/qa-result-review-decision")
    async def record_qa_result_review(request: Request, response: Response, operationId: UUID) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        return await execute(request, operationId, PlatformAction.RECORD_QA_RESULT_REVIEW)

    app.add_middleware(ErrorBoundaryMiddleware)
    app.add_middleware(CorrelationMiddleware)
    return app
