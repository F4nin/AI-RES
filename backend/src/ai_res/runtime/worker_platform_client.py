"""Worker Runtime client for the fixed, private DOC-088 commands."""

import json
from asyncio import timeout
from collections.abc import Callable, Mapping
from datetime import timedelta
from math import isfinite
from typing import Any, TypeVar
from uuid import UUID

import httpx
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from ai_res.llm import LLMLimits, LLMRequest, UnconfiguredLLMGateway
from ai_res.llm.types import FinishReason, LLMResponse, ModelIdentity, Usage
from ai_res.modules.iam.platform_credentials import PlatformCredentialLimits, WorkerPlatformCredentialIssuer
from ai_res.modules.iam.service_tokens import _unique, load_private_key
from ai_res.orchestration.platform_port import PlatformPermanentError, PlatformTransientError
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.checkpoint_contract import WireModel
from ai_res.platform.config import ConfigError, Settings
from ai_res.platform.worker_runtime_contract import WorkerConsultationResult, WorkerModelReply, WorkerPlatformAction, WorkerPlatformRequest
from ai_res.platform.worker_runtime_contract import WorkerRuntimeInput as WorkerRuntimeInput
from ai_res.runtime.worker_reasoning import WorkerReasoningInput

_Response = TypeVar("_Response", bound=WireModel)
_TRACE = TraceContextTextMapPropagator()


class WorkerReceipt(WireModel):
    id: UUID


class WorkerPlatformTransport:
    """One private origin and one attempt. Every HTTP call gets a fresh nonce."""

    def __init__(
        self, client: httpx.AsyncClient, issuer: WorkerPlatformCredentialIssuer, dispatch: WorkerDispatch, *,
        task_token_digest: bytes, ttl: timedelta, timeout_seconds: float, max_response_bytes: int,
    ) -> None:
        origin = client.base_url
        if (origin.scheme != "https" or not origin.host or origin.userinfo or origin.query or origin.fragment or origin.path not in ("", "/")
                or not isfinite(timeout_seconds) or timeout_seconds <= 0 or max_response_bytes <= 0 or len(task_token_digest) != 32):
            raise ValueError("Worker Platform transport requires a private HTTPS origin and positive limits.")
        self.dispatch = dispatch
        self._client, self._issuer = client, issuer
        self._digest, self._ttl, self._timeout, self._max_response = task_token_digest, ttl, timeout_seconds, max_response_bytes

    async def call(self, action: WorkerPlatformAction, fields: Mapping[str, Any], model: type[_Response]) -> _Response:
        dispatch = self.dispatch
        scope = {
            "operationId": str(dispatch.operation_id), "assignmentId": str(dispatch.assignment_id),
            "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
        }
        try:
            body = json.dumps(dict(fields) | scope, separators=(",", ":"), allow_nan=False).encode()
            request = WorkerPlatformRequest(action, dispatch.worker_run_id, body)
            credential = self._issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=self._ttl, task_token_digest=self._digest)
            headers = {"Authorization": f"Bearer {credential}", "Content-Type": "application/json", "Accept-Encoding": "identity"}
            _TRACE.inject(headers)
            async with timeout(self._timeout), self._client.stream(
                "POST", request.path, content=request.body, headers=headers, follow_redirects=False,
            ) as response:
                if response.status_code in (408, 425, 429) or response.status_code >= 500:
                    raise PlatformTransientError("Worker Platform temporarily unavailable")
                if (response.status_code != 200 or response.headers.get("cache-control") != "no-store"
                        or response.headers.get("content-encoding", "identity").lower() != "identity"):
                    raise PlatformPermanentError("Worker Platform rejected the request")
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(raw) + len(chunk) > self._max_response:
                        raise PlatformPermanentError("Worker Platform response exceeds its limit")
                    raw.extend(chunk)
            return model.model_validate(json.loads(raw, object_pairs_hook=_unique))
        except (ValueError, TypeError, RecursionError):
            raise PlatformPermanentError("Invalid Worker Platform exchange") from None
        except (TimeoutError, httpx.HTTPError):
            raise PlatformTransientError("Worker Platform temporarily unavailable") from None


def worker_platform_transport_factory(
    settings: Settings, client: httpx.AsyncClient, ttl: timedelta, max_response_bytes: int,
) -> Callable[[WorkerDispatch, bytes], WorkerPlatformTransport]:
    key_file, max_body, max_token = settings.service_signing_key_file, settings.platform_request_max_bytes, settings.platform_credential_max_bytes
    max_ttl = timedelta(seconds=settings.service_token_max_ttl_seconds)
    if key_file is None or max_body is None or max_token is None or not timedelta(seconds=1) <= ttl <= max_ttl or max_response_bytes <= 0:
        raise ConfigError("Worker Platform requires signed request and response limits")
    issuer = WorkerPlatformCredentialIssuer(load_private_key(key_file), PlatformCredentialLimits(max_ttl, timedelta(0), max_body, max_token))

    def bind(dispatch: WorkerDispatch, digest: bytes) -> WorkerPlatformTransport:
        return WorkerPlatformTransport(client, issuer, dispatch, task_token_digest=digest, ttl=ttl,
                                       timeout_seconds=settings.platform_api_timeout_seconds, max_response_bytes=max_response_bytes)

    return bind


class WorkerPlatformModelGateway(UnconfiguredLLMGateway):
    """Request only the model call assigned to the current Worker Activity."""

    def __init__(self, transport: WorkerPlatformTransport) -> None:
        self._transport = transport

    async def chat(self, request: LLMRequest) -> LLMResponse:
        if (request.request_id != str(self._transport.dispatch.assignment_id) or not request.require_exact_profile
                or request.stream or request.response_schema_ref is not None or request.tool_definitions_ref is not None):
            raise PlatformPermanentError("Worker model call does not match the Activity")
        # The Backend derives the model input and limits from its admitted
        # envelope. Only the authenticated assignment tuple crosses the wire.
        reply = await self._transport.call(WorkerPlatformAction.CALL_MODEL, {}, WorkerModelReply)
        if reply.model_profile_id != request.model_profile_id:
            raise PlatformPermanentError("Worker model call has a different assigned profile")
        return LLMResponse(
            identity=ModelIdentity(
                reply.model_profile_id, reply.profile_key, reply.profile_version, reply.provider, reply.provider_model_id,
                reply.pinned_model_version,
            ),
            output=reply.output, usage=Usage(reply.input_tokens, reply.output_tokens), finish_reason=FinishReason.STOP,
            latency_ms=reply.latency_ms,
        )


class HttpWorkerRunPlatform:
    def __init__(self, transport: WorkerPlatformTransport, *, on_input: Callable[[], None] | None = None) -> None:
        self._transport = transport
        self._on_input = on_input

    def _require_dispatch(self, dispatch: WorkerDispatch) -> None:
        if dispatch != self._transport.dispatch:
            raise PlatformPermanentError("Worker Platform input has a different assignment")

    async def input_for(self, dispatch: WorkerDispatch) -> WorkerReasoningInput:
        self._require_dispatch(dispatch)
        data = await self._transport.call(WorkerPlatformAction.READ_INPUT, {}, WorkerRuntimeInput)
        if self._on_input is not None:
            self._on_input()
        return WorkerReasoningInput(
            data.envelope, data.model_profile_id, data.model_purpose, data.data_classification, data.budget_scope,
            LLMLimits(data.max_output_tokens, data.timeout_seconds), data.source_excerpts, data.existing_result_id,
        )

    async def read_consultation_result(self, dispatch: WorkerDispatch, request_id: UUID) -> WorkerConsultationResult:
        self._require_dispatch(dispatch)
        if not isinstance(request_id, UUID):
            raise PlatformPermanentError("Worker consultation requires an exact request ID")
        result = await self._transport.call(
            WorkerPlatformAction.READ_CONSULTATION_RESULT, {"coordinationRequestId": str(request_id)}, WorkerConsultationResult,
        )
        if result.coordination_request_id != request_id:
            raise PlatformPermanentError("Worker consultation result belongs to another request")
        return result

    async def record_result(self, dispatch: WorkerDispatch, result: Mapping[str, Any], *, idempotency_key: str) -> UUID:
        self._require_dispatch(dispatch)
        if not 1 <= len(idempotency_key) <= 128:
            raise PlatformPermanentError("Worker result requires an idempotency key")
        receipt = await self._transport.call(
            WorkerPlatformAction.STORE_RESULT, {"result": dict(result), "idempotencyKey": idempotency_key}, WorkerReceipt,
        )
        return receipt.id

    async def record_notice(self, dispatch: WorkerDispatch, notice: Mapping[str, Any], *, idempotency_key: str) -> UUID:
        self._require_dispatch(dispatch)
        if not 1 <= len(idempotency_key) <= 128:
            raise PlatformPermanentError("Worker notice requires an idempotency key")
        receipt = await self._transport.call(
            WorkerPlatformAction.STORE_NOTICE, {"notice": dict(notice), "idempotencyKey": idempotency_key}, WorkerReceipt,
        )
        return receipt.id
