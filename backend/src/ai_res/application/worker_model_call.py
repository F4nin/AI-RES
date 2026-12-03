"""Rebuild and dispatch one governed chat from a signed Worker Activity."""

import json
from asyncio import get_running_loop
from dataclasses import dataclass
from math import isfinite
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.assigned_worker_model_budget import AssignedWorkerModelBudgetLedger, NativeDispatchValidity, WorkerModelPolicy
from ai_res.application.worker_consultation_delivery import (
    ConsultationActivityLiveness,
    ConsultationNativeReceipt,
    ConsultationObservation,
    validate_consultation_window,
)
from ai_res.application.worker_input_authority import AuthorizedWorkerResume, WorkerInputAuthority
from ai_res.application.worker_qa_input_delivery import WorkerInputDelivery
from ai_res.llm import LLMLimits, LLMRequest, Message, Role
from ai_res.llm.errors import BudgetExhausted, BudgetNotEstablished, LLMError
from ai_res.llm.factory import require_worker_test_transport
from ai_res.llm.gateway import GatewayPolicy, GovernedLLMGateway
from ai_res.llm.registry import Egress, ModelProfile, ModelRegistry
from ai_res.llm.transport import ProviderTransport
from ai_res.llm.types import FinishReason
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets
from ai_res.platform.worker_runtime_contract import WorkerModelReply
from ai_res.worker_contracts.models import WorkerRunEnvelopeModel
from ai_res.worker_contracts.qa_prompt import render_independent_qa_prompt
from ai_res.worker_contracts.worker_prompt import render_worker_prompt


def _denied() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker model call unavailable.")


@dataclass(frozen=True, slots=True, repr=False)
class WorkerModelCallConfig:
    factory: async_sessionmaker[AsyncSession]
    transport: ProviderTransport
    authorize: WorkerModelPolicy
    liveness: ConsultationActivityLiveness
    window_seconds: float
    policy_timeout_seconds: float
    gateway_policy: GatewayPolicy


class WorkerModelCall:
    def __init__(
        self, authority: WorkerInputAuthority, inputs: WorkerInputDelivery, config: WorkerModelCallConfig, *, max_response_bytes: int,
    ) -> None:
        validate_consultation_window(config.window_seconds)
        require_worker_test_transport(config.transport)
        if not isfinite(config.policy_timeout_seconds) or config.policy_timeout_seconds <= 0 or max_response_bytes <= 0:
            raise ValueError("Worker model calls require bounded Policy and response limits.")
        self._authority, self._inputs, self._config = authority, inputs, config
        self._max_response_bytes = max_response_bytes

    async def execute(self, worker_run_id: UUID, token: str, body: bytes, *, method: str, path: bytes) -> WorkerModelReply:
        attempt = await self._authority.authorize_model_call(worker_run_id, token, body, method=method, path=path)
        current, admission = await self._inputs.resolve_model_call(attempt, body)
        profile = admission.profile
        if (current.existing_result_id is not None or profile.egress is not Egress.LOCAL
                or profile.pinned_model_version is None or current.timeout_seconds > self._config.window_seconds):
            raise _denied()
        try:
            envelope = WorkerRunEnvelopeModel.model_validate(current.envelope)
            if envelope.allowed_tools:
                raise _denied()
            if envelope.run_purpose == "INDEPENDENT_QA":
                system, user, _ = render_independent_qa_prompt(envelope, source_excerpts=admission.source_excerpts)
            else:
                system, user, _ = render_worker_prompt(envelope)
            receipt = ConsultationNativeReceipt.model_validate_json(await self._authority.lock_model_call_receipt(attempt, body))
            request = LLMRequest(
                request_id=str(attempt.dispatch.assignment_id), model_profile_id=profile.id, purpose=admission.purpose,
                budget_scope=current.budget_scope, data_classification=current.data_classification,
                limits=LLMLimits(current.max_output_tokens, current.timeout_seconds),
                messages=(Message(Role.SYSTEM, system), Message(Role.USER, user)),
                require_exact_profile=True, allow_transport_retry=False,
            )
        except ValueError:
            raise _denied() from None

        binding = ConsultationObservation(attempt.dispatch, attempt.proof.token_digest, receipt)
        window_id = uuid4()
        clock = get_running_loop().time
        deadline = 0.0

        async def authorize(candidate: AuthorizedWorkerResume, selected: ModelProfile, call: LLMRequest) -> bool:
            nonlocal deadline
            if await self._config.authorize(candidate, selected, call) is not True:
                return False
            if deadline > 0:
                return clock() + call.limits.timeout_seconds < deadline
            current_receipt = await self._authority.lock_model_call_receipt(attempt, body)
            if ConsultationNativeReceipt.model_validate_json(current_receipt) != receipt:
                return False
            deadline = clock() + self._config.window_seconds
            return await self._config.liveness.observe(
                binding, window_id=window_id, minimum_remaining_seconds=self._config.window_seconds,
            ) is True and clock() + call.limits.timeout_seconds < deadline

        def native_valid() -> bool:
            return clock() + request.limits.timeout_seconds < deadline

        async def confirm_native_dispatch() -> NativeDispatchValidity | None:
            if not native_valid():
                return None
            active = await self._config.liveness.observe(binding, window_id=window_id, minimum_remaining_seconds=0.0)
            return native_valid if active is True and native_valid() else None

        try:
            ledger = AssignedWorkerModelBudgetLedger(
                self._config.factory, attempt, admission, request, envelope=current.envelope,
                gateway_policy=self._config.gateway_policy, authorize=authorize, policy_timeout_seconds=self._config.policy_timeout_seconds,
                confirm_native_dispatch=confirm_native_dispatch,
            )
            registry = ModelRegistry([profile])
            gateway = GovernedLLMGateway(
                registry=lambda: registry, transport=self._config.transport, ledger=ledger, policy=self._config.gateway_policy,
            )
            result = await gateway.chat(request)
        except (BudgetNotEstablished, BudgetExhausted):
            raise _denied() from None
        except LLMError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker model response unavailable.") from None
        if (result.identity.model_profile_id != profile.id or result.fallback_used or result.tool_calls
                or result.finish_reason is not FinishReason.STOP or not isinstance(result.output, str)
                or not result.output or scan_secrets(result.output).found):
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker model response unavailable.")
        reply = WorkerModelReply.model_validate({
            "modelProfileId": profile.id, "profileKey": profile.profile_key, "profileVersion": profile.profile_version,
            "provider": profile.provider, "providerModelId": profile.provider_model_id, "pinnedModelVersion": profile.pinned_model_version,
            "output": result.output, "inputTokens": result.usage.input_tokens, "outputTokens": result.usage.output_tokens,
            "latencyMs": result.latency_ms,
        })
        wire = json.dumps(reply.model_dump(mode="json", by_alias=True), ensure_ascii=False, separators=(",", ":"))
        if len(wire.encode()) > self._max_response_bytes:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker model response unavailable.")
        return reply
