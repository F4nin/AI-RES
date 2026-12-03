"""Manager's ar2 client for the exact assigned execution, over private HTTPS."""
import json
import re
import ssl
from asyncio import timeout
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from pydantic import ValidationError

from ai_res.modules.iam.platform_credentials import PlatformAction, PlatformCredentialIssuer, PlatformCredentialLimits, PlatformRequest
from ai_res.orchestration.contracts import OperationState
from ai_res.orchestration.manager_context import IssuedManagerContext, ManagerEpicContext
from ai_res.orchestration.manager_workflows import BoundWorkflowCall
from ai_res.orchestration.platform_port import PlatformPermanentError, PlatformTransientError
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.config import ConfigError, Settings
from ai_res.platform.manager_worker_review_contract import ManagerWorkerReviewDecision, ManagerWorkerReviewReceipt, ManagerWorkerReviewSnapshot
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision, PlanWorkerReadinessInput
from ai_res.runtime.manager_reasoning import IntakeQuestionContext, ManagerDraft, ManagerReasoningInput, QuestionDisposition
from ai_res.worker_contracts.coordination import HandoffSourceDisposition, ManagerCoordinationProposalModel

_TRACE_CONTEXT = TraceContextTextMapPropagator()
_STATUS_RESPONSE_BYTES = 4096
_MESSAGE_RESPONSE_BYTES = 120_256  # The v3 producer emits non-ASCII Unicode directly.
_ADAPTIVE_RESPONSE_BYTES = 12 * 20_000 + 256 + 8 * (12 * (20_000 + 128) + 256)  # Also allows escaped surrogate pairs.
_CONTEXT_RESPONSE_BYTES = 12 * 20_000 + 4096
_STATUS = frozenset({
    "ACCEPTED", "QUEUED", "RUNNING", "WAITING_FOR_HUMAN", "WAITING_FOR_DEPENDENCY", "RETRYING",
    "CANCEL_REQUESTED", "SUCCEEDED", "PARTIALLY_SUCCEEDED", "FAILED", "CANCELLED",
})


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("duplicate response field")
        result[name] = value
    return result


_COORDINATION_OUTCOMES = frozenset({"APPROVE", "REJECT", "NEEDS_CLARIFICATION", "CONVERT_TO_TASK"})
_COORDINATION_ACTIONS = frozenset({
    PlatformAction.READ_COORDINATION_REQUEST, PlatformAction.RECORD_COORDINATION_DECISION, PlatformAction.READ_COORDINATION_EVENT,
})
_WORKER_REVIEW_ACTIONS = frozenset({PlatformAction.READ_WORKER_RESULT_REVIEW, PlatformAction.RECORD_WORKER_RESULT_REVIEW,
                                   PlatformAction.RECORD_QA_RESULT_REVIEW})
_REQUEST_DIGEST = re.compile(r"[0-9a-f]{64}")


def _canonical_uuid(value: object) -> bool:
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


async def _read_bounded_json(response: httpx.Response, max_bytes: int) -> Any:
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise PlatformPermanentError("Invalid Platform control response")
    payload = bytearray()
    async for chunk in response.aiter_bytes():
        if len(payload) + len(chunk) > max_bytes:
            raise PlatformPermanentError("Invalid Platform control response")
        payload.extend(chunk)
    return json.loads(payload, object_pairs_hook=_unique_fields)


@dataclass(frozen=True, slots=True, repr=False)
class ManagerCoordinationInput:
    request_sha256: str
    proposal: dict[str, Any]


@dataclass(frozen=True, slots=True)
class AssignedCoordinationEvent:
    event_id: UUID
    source_run_id: UUID
    request_id: UUID
    resolved: bool


@dataclass(frozen=True, slots=True, repr=False)
class AdaptiveManagerRead:
    message: str
    questions: tuple[IntakeQuestionContext, ...]
    history_truncated: bool


class PlatformCoordinationProposalUnavailable(PlatformPermanentError):
    """The proposal cannot be read under the current Manager assignment."""


class PlatformCoordinationEventUnavailable(PlatformPermanentError):
    """The stored event is unavailable for the assigned Manager."""


class PlatformWorkerReadinessPending(PlatformPermanentError):
    """An unconfigured, stale or unauthorized assigned input is unavailable."""


class PlatformWorkerReviewPending(PlatformPermanentError):
    """An unpaid exact review read is unavailable, without revealing whether it exists."""


class PlatformWorkerResultPending(PlatformPermanentError):
    """An unpaid exact receipt read is unavailable, without an existence disclosure."""


class PlatformControlClient:
    @classmethod
    def for_manager(
        cls, settings: Settings, *, ca_file: Path, signing_key: Ed25519PrivateKey, ttl: timedelta,
    ) -> "PlatformControlClient":
        url, max_body, max_token = settings.platform_api_url, settings.platform_request_max_bytes, settings.platform_credential_max_bytes
        if url is None or max_body is None or max_token is None:
            raise ConfigError("assigned Manager requires a Platform endpoint and request limits")
        limits = PlatformCredentialLimits(timedelta(seconds=settings.service_token_max_ttl_seconds), timedelta(0), max_body, max_token)
        if not timedelta(seconds=1) <= ttl <= limits.max_ttl:
            raise ConfigError("assigned Manager credential lifetime exceeds the configured limits")
        try:
            return cls(url, ca_file=ca_file, issuer=PlatformCredentialIssuer(signing_key, limits), ttl=ttl,
                       timeout_seconds=settings.platform_api_timeout_seconds)
        except ValueError:
            raise ConfigError("invalid assigned Manager Platform transport") from None

    def __init__(self, url: str, *, ca_file: Path, issuer: PlatformCredentialIssuer, ttl: timedelta, timeout_seconds: float) -> None:
        try:
            origin = httpx.URL(url)
            if (origin.scheme != "https" or not origin.host or origin.userinfo or origin.query or origin.fragment
                    or origin.path not in ("", "/") or not 0 < timeout_seconds <= 60):
                raise ValueError
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.load_verify_locations(cafile=ca_file)
            context.verify_flags |= ssl.VERIFY_X509_STRICT
        except (ValueError, OSError, httpx.InvalidURL):
            raise ValueError("Platform control requires a valid private HTTPS origin and CA") from None
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        self._client = httpx.AsyncClient(base_url=origin, verify=context, timeout=timeout_seconds, trust_env=False, follow_redirects=False)
        self._issuer, self._ttl, self._timeout = issuer, ttl, timeout_seconds

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _post(
        self, reference: BoundWorkflowCall, action: PlatformAction, extra: Mapping[str, object], max_bytes: int, *, adaptive_input: bool = False,
        epic_context: bool = False,
    ) -> dict[str, Any]:
        body = {"workflowId": reference.workflow_id, "workflowRunId": reference.workflow_run_id, **extra}
        request = PlatformRequest(
            action, UUID(reference.operation.operation_id), json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode(),
            adaptive_input=adaptive_input, epic_context=epic_context,
        )
        token = self._issuer.issue(request, assignment_id=UUID(reference.assignment_id), ttl=self._ttl)
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept-Encoding": "identity"}
        _TRACE_CONTEXT.inject(headers)
        try:
            async with timeout(self._timeout), self._client.stream("POST", request.path, content=request.body, headers=headers) as response:
                if response.status_code == 404 and action is PlatformAction.ACKNOWLEDGE_START:
                    # Start can deliver a polling task just ahead of trusted Run binding.
                    # Only the non-paid acknowledgement Activity retries this response.
                    raise PlatformTransientError("Assigned execution is not ready")
                if response.status_code == 404 and action is PlatformAction.READ_COORDINATION_REQUEST:
                    raise PlatformCoordinationProposalUnavailable("Assigned coordination proposal is unavailable")
                if response.status_code == 404 and action is PlatformAction.READ_COORDINATION_EVENT:
                    raise PlatformCoordinationEventUnavailable("Assigned coordination event is unavailable")
                if response.status_code == 404 and action is PlatformAction.READ_WORKER_READINESS_INPUT:
                    raise PlatformWorkerReadinessPending("Assigned readiness input is unavailable")
                if response.status_code == 404 and action is PlatformAction.READ_WORKER_RESULT_REVIEW:
                    raise PlatformWorkerReviewPending("Assigned Worker review is unavailable")
                if response.status_code == 404 and action is PlatformAction.READ_WORKER_RESULT_RECEIPT:
                    raise PlatformWorkerResultPending("Assigned Worker result receipt is unavailable")
                if response.status_code == 409 and action is PlatformAction.RECORD_WORKER_READINESS:
                    raise PlatformPermanentError("Readiness decision conflicts with an existing decision")
                if response.status_code == 409 and action in _WORKER_REVIEW_ACTIONS:
                    # A stale review requires a new authorized reasoning step, never an automatic paid retry.
                    raise PlatformPermanentError("Worker result review is stale or conflicts with an existing decision")
                if response.status_code == 409 and action in _COORDINATION_ACTIONS:
                    media_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    if media_type == "application/problem+json":
                        problem = await _read_bounded_json(response, _STATUS_RESPONSE_BYTES)
                        if isinstance(problem, dict) and problem.get("status") == 409 and problem.get("code") == "OPERATION_NOT_READY":
                            raise PlatformTransientError("Coordination operation is not ready")
                    raise PlatformPermanentError("Platform coordination rejected the request")
                if response.status_code in (408, 409, 425, 429) or response.status_code >= 500:
                    raise PlatformTransientError("Platform control temporarily unavailable")
                if response.status_code != 200:
                    raise PlatformPermanentError("Platform control rejected the request")
                private_response = (
                    adaptive_input or (epic_context and action is PlatformAction.READ_MANAGER_INPUT)
                    or action in {PlatformAction.READ_WORKER_DISPATCH, PlatformAction.RECORD_WORKER_READINESS,
                                  PlatformAction.READ_WORKER_READINESS_INPUT}
                    or action in _COORDINATION_ACTIONS
                    or action in _WORKER_REVIEW_ACTIONS
                    or action is PlatformAction.READ_WORKER_RESULT_RECEIPT
                )
                if private_response and response.headers.get("cache-control") != "no-store":
                    raise PlatformPermanentError("Invalid Platform control response")
                data = await _read_bounded_json(response, max_bytes)
        except (ValueError, KeyError, TypeError, RecursionError):
            raise PlatformPermanentError("Invalid Platform control response") from None
        except (TimeoutError, httpx.HTTPError):
            raise PlatformTransientError("Platform control temporarily unavailable") from None
        if not isinstance(data, dict) or data.get("operationId") != reference.operation.operation_id:
            raise PlatformPermanentError("Invalid Platform control response")
        return data

    async def read_worker_readiness_input(self, reference: BoundWorkflowCall, *, max_bytes: int) -> PlanWorkerReadinessInput | None:
        if type(max_bytes) is not int or max_bytes < 1:
            raise PlatformPermanentError("Invalid readiness input byte limit")
        data = await self._post(reference, PlatformAction.READ_WORKER_READINESS_INPUT, {}, max_bytes)
        if set(data) == {"operationId", "status"} and data["status"] == "WAITING":
            return None
        try:
            return PlanWorkerReadinessInput.model_validate(data)
        except ValidationError:
            raise PlatformPermanentError("Invalid assigned readiness input") from None

    async def read_worker_dispatch(
        self, reference: BoundWorkflowCall, *, wake_event_id: UUID | None = None, source_worker_run_id: UUID | None = None,
    ) -> WorkerDispatch | None:
        selectors = {}
        if wake_event_id is not None or source_worker_run_id is not None:
            if wake_event_id is None or source_worker_run_id is None:
                raise ValueError("active HANDOFF requires both references")
            selectors = {"wakeEventId": str(wake_event_id), "sourceWorkerRunId": str(source_worker_run_id)}
        data = await self._post(reference, PlatformAction.READ_WORKER_DISPATCH, selectors, _STATUS_RESPONSE_BYTES)
        if data.get("operationId") != reference.operation.operation_id:
            raise PlatformPermanentError("Invalid Platform control response")
        if data == {"operationId": reference.operation.operation_id, "status": "WAITING", "reason": "NO_READY_ASSIGNMENT"}:
            return None
        refs = ("operationId", "workerRunId", "assignmentId", "readinessEvaluationId", "runGrantId")
        if data.get("status") != "READY" or set(data) != {*refs, "status"}:
            raise PlatformPermanentError("Invalid Platform control response")
        try:
            values = tuple(UUID(data[ref]) for ref in refs)
            if any(str(value) != data[ref] for value, ref in zip(values, refs, strict=True)):
                raise ValueError("noncanonical reference")
            return WorkerDispatch(*values)
        except (AttributeError, ValueError, TypeError):
            raise PlatformPermanentError("Invalid Platform control response") from None

    async def record_worker_readiness(
        self, reference: BoundWorkflowCall, decision: PlanWorkerReadinessDecision, *, input_hash: str | None = None,
    ) -> UUID:
        payload: dict[str, object] = {"decision": decision.model_dump(by_alias=True, mode="json")}
        if input_hash is not None:
            if not _REQUEST_DIGEST.fullmatch(input_hash):
                raise PlatformPermanentError("Invalid readiness input reference")
            payload["inputSha256"] = input_hash
        data = await self._post(
            reference, PlatformAction.RECORD_WORKER_READINESS,
            payload, _STATUS_RESPONSE_BYTES,
        )
        if data != {"operationId": reference.operation.operation_id, "decisionId": str(decision.decision_id)}:
            raise PlatformPermanentError("Invalid readiness decision response")
        return decision.decision_id

    async def read_worker_result_receipt(
        self, reference: BoundWorkflowCall, dispatch: WorkerDispatch, *, include_terminal: bool = False,
    ) -> UUID | Literal["TERMINAL"] | None:
        if (not isinstance(dispatch, WorkerDispatch) or str(dispatch.operation_id) != reference.operation.operation_id
                or not all(isinstance(value, UUID) for value in (dispatch.operation_id, dispatch.worker_run_id, dispatch.assignment_id,
                                                               dispatch.readiness_evaluation_id, dispatch.run_grant_id))):
            raise PlatformPermanentError("Invalid Worker result receipt request")
        payload: dict[str, object] = {
            "workerRunId": str(dispatch.worker_run_id), "workerDispatchAssignmentId": str(dispatch.assignment_id),
            "readinessEvaluationId": str(dispatch.readiness_evaluation_id),
        }
        if include_terminal:
            payload["includeTerminal"] = True
        data = await self._post(reference, PlatformAction.READ_WORKER_RESULT_RECEIPT, payload, _STATUS_RESPONSE_BYTES)
        required = {"operationId", "workerRunId", "status"}
        if data.get("workerRunId") != str(dispatch.worker_run_id):
            raise PlatformPermanentError("Worker result receipt has another Run")
        if data.get("status") == "WAITING" and data.keys() == required:
            return None
        if include_terminal and data.get("status") == "TERMINAL" and data.keys() == required:
            return "TERMINAL"
        try:
            if data.get("status") != "FOUND" or data.keys() != required | {"workerResultId"}:
                raise ValueError
            value = data["workerResultId"]
            if not isinstance(value, str) or not _canonical_uuid(value):
                raise ValueError
            return UUID(value)
        except (ValueError, TypeError):
            raise PlatformPermanentError("Invalid Worker result receipt response") from None

    async def read_worker_result_review(
        self, reference: BoundWorkflowCall, worker_run_id: UUID, result_id: UUID, *, max_bytes: int,
        include_consultation: bool = False,
    ) -> ManagerWorkerReviewSnapshot:
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
            raise PlatformPermanentError("Worker result review requires an explicit positive byte budget")
        data = await self._post(
            reference, PlatformAction.READ_WORKER_RESULT_REVIEW,
            {"workerRunId": str(worker_run_id), "workerResultId": str(result_id),
             **({"includeConsultation": True} if include_consultation else {})}, max_bytes,
        )
        try:
            snapshot = ManagerWorkerReviewSnapshot.model_validate(data)
            if (snapshot.worker_run_id != worker_run_id or snapshot.worker_result_id != result_id
                    or snapshot.consultation_request_id is not None and not include_consultation
                    or snapshot.review_input.source_result.worker_run_id != worker_run_id
                    or snapshot.review_input.source_result.task_id != snapshot.review_input.task_id):
                raise ValueError
        except (ValueError, TypeError):
            raise PlatformPermanentError("Invalid Worker result review response") from None
        return snapshot

    async def has_primary_review_receipt(
        self, reference: BoundWorkflowCall, worker_run_id: UUID, result_id: UUID, decision_id: UUID,
    ) -> bool:
        refs = {"workerRunId": str(worker_run_id), "workerResultId": str(result_id)}
        try:
            data = await self._post(
                reference, PlatformAction.READ_WORKER_RESULT_REVIEW, refs | {"receiptDecisionId": str(decision_id)}, _STATUS_RESPONSE_BYTES,
            )
        except PlatformWorkerReviewPending:
            return False
        if data != refs | {"operationId": reference.operation.operation_id, "decisionId": str(decision_id)}:
            raise PlatformPermanentError("Primary review receipt has another binding")
        return True

    async def record_worker_result_review(
        self, reference: BoundWorkflowCall, decision: ManagerWorkerReviewDecision, *, qa_run: bool = False,
    ) -> UUID:
        try:
            if not isinstance(decision, ManagerWorkerReviewDecision):
                raise ValueError
            # model_copy updates are unvalidated even for a frozen Pydantic model.
            raw = {field.alias or name: getattr(decision, name) for name, field in ManagerWorkerReviewDecision.model_fields.items()}
            validated = ManagerWorkerReviewDecision.model_validate(raw)
        except (ValueError, TypeError):
            raise PlatformPermanentError("Invalid Worker result review decision") from None
        data = await self._post(
            reference, PlatformAction.RECORD_QA_RESULT_REVIEW if qa_run else PlatformAction.RECORD_WORKER_RESULT_REVIEW,
            {"decision": validated.model_dump(by_alias=True, mode="json")}, _STATUS_RESPONSE_BYTES,
        )
        try:
            receipt = ManagerWorkerReviewReceipt.model_validate(data)
            if receipt.decision_id != validated.decision_id or receipt.outcome != validated.outcome:
                raise ValueError
        except (ValueError, TypeError):
            raise PlatformPermanentError("Invalid Worker result review receipt") from None
        return receipt.decision_id

    async def read_coordination_event(self, reference: BoundWorkflowCall, event_id: UUID) -> AssignedCoordinationEvent:
        data = await self._post(reference, PlatformAction.READ_COORDINATION_EVENT, {"eventId": str(event_id)}, _STATUS_RESPONSE_BYTES)
        refs = ("sourceWorkerRunId", "coordinationRequestId")
        if (set(data) != {"operationId", "eventId", *refs, "status"} or data["eventId"] != str(event_id)
                or data["status"] not in ("PENDING", "RESOLVED") or not all(_canonical_uuid(data[field]) for field in refs)):
            raise PlatformPermanentError("Invalid Platform coordination event response")
        return AssignedCoordinationEvent(event_id, UUID(data[refs[0]]), UUID(data[refs[1]]), data["status"] == "RESOLVED")

    async def read_coordination_request(
        self, reference: BoundWorkflowCall, source_run_id: UUID, request_id: UUID, *, max_bytes: int = _ADAPTIVE_RESPONSE_BYTES,
    ) -> ManagerCoordinationInput:
        if type(max_bytes) is not int or max_bytes < 1:
            raise PlatformPermanentError("Invalid coordination proposal byte limit")
        data = await self._post(
            reference, PlatformAction.READ_COORDINATION_REQUEST,
            {"sourceWorkerRunId": str(source_run_id), "coordinationRequestId": str(request_id)}, max_bytes,
        )
        digest, proposal = data.get("requestSha256"), data.get("proposal")
        if (set(data) != {"operationId", "requestSha256", "proposal"} or not isinstance(digest, str) or not _REQUEST_DIGEST.fullmatch(digest)
                or not isinstance(proposal, dict) or proposal.get("projectId") != reference.operation.project_id
                or proposal.get("sourceWorkerRunId") != str(source_run_id) or proposal.get("coordinationRequestId") != str(request_id)):
            raise PlatformPermanentError("Invalid Platform coordination response")
        try:
            ManagerCoordinationProposalModel.model_validate(proposal)
        except ValidationError:
            raise PlatformPermanentError("Invalid Platform coordination response") from None
        if (not isinstance(proposal["requestedAt"], str)
                or not all(_canonical_uuid(proposal[key]) for key in ("taskId", "epicId", "correlationId") if key in proposal)
                or not all(_canonical_uuid(ref[key]) for ref in proposal["inputRefs"] for key in ("objectId", "versionId", "fragmentId") if key in ref)
                or any("checksum" in ref and not isinstance(ref["checksum"], str) for ref in proposal["inputRefs"])):
            raise PlatformPermanentError("Invalid Platform coordination response")
        return ManagerCoordinationInput(digest, proposal)

    async def record_coordination_decision(
        self, reference: BoundWorkflowCall, source_run_id: UUID, request_id: UUID, *,
        request_sha256: str, outcome: str, rationale: str, source_run_disposition: HandoffSourceDisposition | None = None,
    ) -> UUID:
        if (not _REQUEST_DIGEST.fullmatch(request_sha256) or outcome not in _COORDINATION_OUTCOMES
                or source_run_disposition is not None and (
                    outcome != "APPROVE" or source_run_disposition is not HandoffSourceDisposition.CANCEL_ON_SUCCESSOR_START
                )):
            raise PlatformPermanentError("Invalid coordination decision")
        data = await self._post(
            reference, PlatformAction.RECORD_COORDINATION_DECISION, {
                "sourceWorkerRunId": str(source_run_id), "coordinationRequestId": str(request_id),
                "requestSha256": request_sha256, "outcome": outcome, "rationale": rationale,
                **({"sourceRunDisposition": source_run_disposition.value} if source_run_disposition is not None else {}),
            }, _STATUS_RESPONSE_BYTES,
        )
        try:
            if set(data) != {"operationId", "decisionId", "outcome"} or data["outcome"] != outcome:
                raise ValueError
            decision = UUID(data["decisionId"])
            if str(decision) != data["decisionId"]:
                raise ValueError
        except (AttributeError, TypeError, ValueError):
            raise PlatformPermanentError("Invalid Platform coordination response") from None
        return decision

    async def call(self, reference: BoundWorkflowCall, action: PlatformAction, *, epic_context: bool = False, **fields: str | None) -> OperationState:
        data = await self._post(reference, action, fields, _STATUS_RESPONSE_BYTES, epic_context=epic_context)
        status = data.get("status")
        if set(data) != {"operationId", "status"} or not isinstance(status, str) or status not in _STATUS:
            raise PlatformPermanentError("Invalid Platform control response")
        return OperationState(reference.operation.operation_id, status)

    async def read_manager_message(self, reference: BoundWorkflowCall) -> str:
        data = await self._post(reference, PlatformAction.READ_MANAGER_INPUT, {}, _MESSAGE_RESPONSE_BYTES)
        message = data.get("message")
        if set(data) != {"operationId", "message"} or not isinstance(message, str) or not 1 <= len(message) <= 20_000:
            raise PlatformPermanentError("Invalid Platform control response")
        return message

    async def read_manager_context(self, reference: BoundWorkflowCall) -> tuple[str, IssuedManagerContext]:
        data = await self._post(reference, PlatformAction.READ_MANAGER_INPUT, {}, _CONTEXT_RESPONSE_BYTES, epic_context=True)
        message = data.get("message")
        if (set(data) != {"operationId", "message", "contextVersionId", "epicState"}
                or not isinstance(message, str) or not 1 <= len(message) <= 20_000 or "\x00" in message):
            raise PlatformPermanentError("Invalid Platform control response")
        try:
            version_id = UUID(data["contextVersionId"])
            if str(version_id) != data["contextVersionId"]:
                raise ValueError
            state = ManagerEpicContext.model_validate(data["epicState"])
        except (AttributeError, TypeError, ValueError):
            raise PlatformPermanentError("Invalid Platform control response") from None
        return message, IssuedManagerContext(version_id, state)

    async def read_adaptive_manager_input(self, reference: BoundWorkflowCall) -> AdaptiveManagerRead:
        data = await self._post(reference, PlatformAction.READ_MANAGER_INPUT, {}, _ADAPTIVE_RESPONSE_BYTES, adaptive_input=True)
        message, records, truncated = data.get("message"), data.get("recentQuestions"), data.get("historyTruncated")
        if (set(data) != {"operationId", "message", "recentQuestions", "historyTruncated"}
                or not isinstance(message, str) or not 1 <= len(message) <= 20_000 or "\x00" in message
                or not isinstance(records, list) or len(records) > 8 or not isinstance(truncated, bool)):
            raise PlatformPermanentError("Invalid Platform control response")
        questions: list[IntakeQuestionContext] = []
        try:
            for record in records:
                if (not isinstance(record, dict) or set(record) != {"questionId", "topic", "disposition", "answer"}
                        or not isinstance(record["questionId"], str)):
                    raise ValueError
                question = IntakeQuestionContext(
                    UUID(record["questionId"]), record["topic"], QuestionDisposition(record["disposition"]), record["answer"],
                )
                if str(question.question_id) != record["questionId"] or (questions and question.disposition is QuestionDisposition.OPEN):
                    raise ValueError
                questions.append(question)
            if len({question.question_id for question in questions}) != len(questions):
                raise ValueError
        except (TypeError, ValueError):
            raise PlatformPermanentError("Invalid Platform control response") from None
        return AdaptiveManagerRead(message, tuple(questions), truncated)


class ManagerHttpPlatform:
    """Combines private execution commands and a separately authorized model context."""

    def __init__(
        self, control: PlatformControlClient,
        build_input: Callable[[BoundWorkflowCall, str], Awaitable[ManagerReasoningInput]],
        *, adaptive_input: bool = False, epic_context: bool = False, consultation_review: bool = False, primary_review_receipts: bool = False,
        worker_terminal_receipts: bool = False,
    ) -> None:
        if adaptive_input and epic_context:
            raise ValueError("Manager intake needs one private contract version")
        self._control, self._build_input = control, build_input
        self._adaptive_input = adaptive_input
        self._epic_context = epic_context
        self._consultation_review = consultation_review
        self._primary_review_receipts = primary_review_receipts
        self._worker_terminal_receipts = worker_terminal_receipts

    async def acknowledge_manager_start(self, reference: BoundWorkflowCall) -> OperationState:
        return await self._control.call(reference, PlatformAction.ACKNOWLEDGE_START)

    async def manager_input(self, reference: BoundWorkflowCall) -> ManagerReasoningInput:
        if self._epic_context:
            message, context = await self._control.read_manager_context(reference)
            return replace(await self._build_input(reference, message), epic_context=context)
        if self._adaptive_input:
            adaptive = await self._control.read_adaptive_manager_input(reference)
            intake = await self._build_input(reference, adaptive.message)
            return replace(intake, recent_questions=adaptive.questions, history_truncated=adaptive.history_truncated)
        return await self._build_input(reference, await self._control.read_manager_message(reference))

    async def record_manager_draft(
        self, reference: BoundWorkflowCall, draft: ManagerDraft, *, context_version_id: UUID | None = None,
    ) -> OperationState:
        if self._epic_context != (context_version_id is not None):
            raise PlatformPermanentError("Manager draft version has no matching input")
        version = {} if context_version_id is None else {"contextVersionId": str(context_version_id)}
        return await self._control.call(reference, PlatformAction.RECORD_MANAGER_DRAFT,
                                        epic_context=self._epic_context, goal=draft.goal, scope=draft.scope,
                                        primaryQuestion=draft.primary_question, **version)

    async def prepare_plan_tasks(self, reference: BoundWorkflowCall) -> OperationState:
        state = await self._control.call(reference, PlatformAction.ACKNOWLEDGE_START)
        if state.status != "RUNNING":
            return state
        return await self._control.call(reference, PlatformAction.MATERIALIZE_PLAN_TASKS)

    async def read_coordination_event(self, reference: BoundWorkflowCall, event_id: UUID) -> AssignedCoordinationEvent:
        return await self._control.read_coordination_event(reference, event_id)

    async def read_coordination_request(
        self, reference: BoundWorkflowCall, source_run_id: UUID, request_id: UUID, *, max_bytes: int,
    ) -> ManagerCoordinationInput:
        return await self._control.read_coordination_request(reference, source_run_id, request_id, max_bytes=max_bytes)

    async def record_coordination_decision(
        self, reference: BoundWorkflowCall, source_run_id: UUID, request_id: UUID, *,
        request_sha256: str, outcome: str, rationale: str, source_run_disposition: HandoffSourceDisposition | None = None,
    ) -> UUID:
        return await self._control.record_coordination_decision(
            reference, source_run_id, request_id, request_sha256=request_sha256, outcome=outcome, rationale=rationale,
            source_run_disposition=source_run_disposition,
        )

    async def read_worker_readiness_input(self, reference: BoundWorkflowCall, *, max_bytes: int) -> PlanWorkerReadinessInput | None:
        return await self._control.read_worker_readiness_input(reference, max_bytes=max_bytes)

    async def record_worker_readiness(
        self, reference: BoundWorkflowCall, decision: PlanWorkerReadinessDecision, *, input_hash: str,
    ) -> UUID:
        return await self._control.record_worker_readiness(reference, decision, input_hash=input_hash)

    async def read_worker_dispatch(
        self, reference: BoundWorkflowCall, *, wake_event_id: UUID | None = None, source_worker_run_id: UUID | None = None,
    ) -> WorkerDispatch | None:
        return await self._control.read_worker_dispatch(
            reference, wake_event_id=wake_event_id, source_worker_run_id=source_worker_run_id,
        )

    async def read_worker_result_receipt(
        self, reference: BoundWorkflowCall, dispatch: WorkerDispatch,
    ) -> UUID | Literal["TERMINAL"] | None:
        return await self._control.read_worker_result_receipt(reference, dispatch, include_terminal=self._worker_terminal_receipts)

    async def read_worker_result_review(
        self, reference: BoundWorkflowCall, worker_run_id: UUID, result_id: UUID, *, max_bytes: int,
    ) -> ManagerWorkerReviewSnapshot:
        return await self._control.read_worker_result_review(
            reference, worker_run_id, result_id, max_bytes=max_bytes, include_consultation=self._consultation_review,
        )

    async def has_primary_review_receipt(
        self, reference: BoundWorkflowCall, worker_run_id: UUID, result_id: UUID, decision_id: UUID,
    ) -> bool:
        return self._primary_review_receipts and await self._control.has_primary_review_receipt(reference, worker_run_id, result_id, decision_id)

    async def record_worker_result_review(self, reference: BoundWorkflowCall, decision: ManagerWorkerReviewDecision) -> UUID:
        return await self._control.record_worker_result_review(reference, decision)

    async def record_qa_result_review(self, reference: BoundWorkflowCall, decision: ManagerWorkerReviewDecision) -> UUID:
        return await self._control.record_worker_result_review(reference, decision, qa_run=True)

    async def confirm_cancellation(self, reference: BoundWorkflowCall) -> OperationState:
        return await self._control.call(reference, PlatformAction.CONFIRM_CANCELLATION)
