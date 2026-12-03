# ruff: noqa: E501  -- long prose lines in the module docstring
"""GovernedLLMGateway: policy, budget, redaction and failure semantics around a `ProviderTransport` (DOC-076 §4-§6, ADR-109).

Order of every call (fail closed at each step, nothing reaches the provider before all pass):
 request validated on construction -> profile resolved (registered AND approved) -> capabilities / data classification / context window / output limit checked ->
 prompt guarded (block or redact) -> budget reserved (worst case) -> breaker consulted -> provider called under a deadline -> output validated -> usage settled.
Retry only for retryable errors, bounded, with jitter, honouring Retry-After; a budget or policy refusal is never retried. After the attempts on a profile are used up
by an availability failure, the next policy-approved fallback is tried (routing.fallback_candidates). Cancellation propagates; transports with potentially billed
unknown outcomes retain the full worst-case charge. Deterministic transports keep their existing no-spend failure semantics.
Telemetry carries codes, counts and ids only: never prompt or response content.
"""
import asyncio
import json
import logging
import math
import random
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, TypeVar

import jsonschema
from opentelemetry import metrics, trace

from ai_res.llm.admission import ObservedAdmissionCall, ObservedAdmissionPort, ObservedIdentityInvalid, try_close_observed_preparation
from ai_res.llm.budget import BudgetLedgerPort, DispatchCheckedBudgetLedgerPort, RequestBoundBudgetLedgerPort, Reservation, worst_case_cost
from ai_res.llm.errors import (
    BudgetNotEstablished,
    BudgetUnenforceable,
    CapabilityNotSupported,
    CircuitOpen,
    DataClassificationNotAllowed,
    GatewayUnconfigured,
    InputExceedsContextWindow,
    InvalidProviderOutput,
    InvalidRequest,
    LLMError,
    ModelProfileNotApproved,
    ModelProfileNotFound,
    ProviderTimeout,
    ProviderUnavailable,
)
from ai_res.llm.guard import guard_inputs, guard_messages
from ai_res.llm.observed_identity import IdentityObservation
from ai_res.llm.registry import ModelProfile, ModelRegistry, ProfileIdentityMode, RetryClass
from ai_res.llm.routing import fallback_candidates
from ai_res.llm.transport import ProviderTransport, TransportCall, TransportEmbeddingCall
from ai_res.llm.types import (
    Capability,
    ContractCatalogPort,
    EmbeddingRequest,
    EmbeddingResponse,
    EmptyCatalog,
    LLMRequest,
    LLMResponse,
    Message,
    ModelIdentity,
    StreamChunk,
    StreamEnd,
    Usage,
)
from ai_res.platform.config import Settings

R = TypeVar("R", LLMResponse, EmbeddingResponse)
_log = logging.getLogger("ai_res.llm")
_tracer = trace.get_tracer("ai_res.llm")
_meter = metrics.get_meter("ai_res.llm")
_REQUESTS = _meter.create_counter("ai_res.llm.requests", description="LLM gateway calls by provider and outcome code")
_TOKENS = _meter.create_counter("ai_res.llm.tokens", description="Provider-reported tokens by provider and direction")
_LATENCY = _meter.create_histogram("ai_res.llm.duration", unit="s", description="Gateway call duration by provider and outcome code")


class _PreDispatchCancelled(asyncio.CancelledError):
    """The observed admission stopped before entering the provider transport."""


def estimate_model_tokens(text: str, bytes_per_token: float) -> int:
    return math.ceil(len(text.encode("utf-8")) / bytes_per_token)


@dataclass(frozen=True, slots=True)
class GatewayPolicy:
    """WORKING technical defaults (ADR-109), not SLOs (OD-02). Supplied from configuration."""
    retry_max_attempts: int = 3
    retry_base_delay_seconds: float = 0.5
    retry_max_delay_seconds: float = 8.0
    circuit_failure_threshold: int = 5
    circuit_open_seconds: float = 30.0
    bytes_per_token_estimate: float = 3.0  # input size estimate only; the provider-reported usage is what is settled

    @classmethod
    def from_settings(cls, settings: Settings) -> "GatewayPolicy":
        return cls(settings.llm_retry_max_attempts, settings.llm_retry_base_delay_seconds, settings.llm_retry_max_delay_seconds,
                   settings.llm_circuit_failure_threshold, settings.llm_circuit_open_seconds, settings.llm_bytes_per_token_estimate)

    def __post_init__(self) -> None:
        if (self.retry_max_attempts < 1 or self.retry_base_delay_seconds < 0 or self.retry_max_delay_seconds < self.retry_base_delay_seconds
                or self.circuit_failure_threshold < 1 or self.circuit_open_seconds <= 0 or self.bytes_per_token_estimate <= 0):
            raise ValueError("invalid gateway policy")


class _Breaker:
    """Per-profile circuit breaker, process-local: opens after N consecutive availability failures, lets ONE probe through after the open period.
    A probe that ends without a verdict (cancelled, budget refusal, non-availability error) is handed back with `release_probe`; a probe also expires by itself
    after the open period, so no path can leave a profile closed for good."""

    def __init__(self, threshold: int, open_seconds: float, clock: Callable[[], float]) -> None:
        self._threshold, self._open, self._clock = threshold, open_seconds, clock
        self._failures: dict[object, int] = {}
        self._opened_at: dict[object, float] = {}
        self._probing: dict[object, float] = {}

    def allow(self, key: object) -> bool:
        opened = self._opened_at.get(key)
        if opened is None:
            return True
        now = self._clock()
        if now - opened < self._open:
            return False
        started = self._probing.get(key)
        if started is not None and now - started < self._open:
            return False
        self._probing[key] = now
        return True

    def release_probe(self, key: object) -> None:
        self._probing.pop(key, None)

    def success(self, key: object) -> None:
        self._failures.pop(key, None)
        self._opened_at.pop(key, None)
        self._probing.pop(key, None)

    def failure(self, key: object) -> None:
        self._probing.pop(key, None)
        n = self._failures.get(key, 0) + 1
        self._failures[key] = n
        if n >= self._threshold:
            self._opened_at[key] = self._clock()


@dataclass(frozen=True, slots=True)
class _Prepared:
    messages: tuple[Message, ...]
    redactions: int
    profiles: list[ModelProfile]
    schema: Mapping[str, Any] | None
    tools: Sequence[Mapping[str, Any]] | None
    tokens: int


def _identity(p: ModelProfile, observation: IdentityObservation | None = None) -> ModelIdentity:
    return ModelIdentity(p.id, p.profile_key, p.profile_version, p.provider, p.provider_model_id, p.pinned_model_version, observation=observation)


class GovernedLLMGateway:
    def __init__(self, *, registry: Callable[[], ModelRegistry], transport: ProviderTransport, ledger: BudgetLedgerPort,
                 catalog: ContractCatalogPort | None = None, policy: GatewayPolicy | None = None,
                 admission: ObservedAdmissionPort | None = None,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC), monotonic: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep, rng: random.Random | None = None) -> None:
        self._registry, self._transport, self._ledger = registry, transport, ledger
        self._admission = admission
        self._catalog = catalog or EmptyCatalog()
        self._policy = policy or GatewayPolicy()
        self._clock, self._monotonic, self._sleep = clock, monotonic, sleep
        self._rng = rng or random.Random()  # noqa: S311 - jitter, not security
        self._breaker = _Breaker(self._policy.circuit_failure_threshold, self._policy.circuit_open_seconds, monotonic)

    # ---- public port ----
    async def chat(self, request: LLMRequest) -> LLMResponse:
        if request.stream or request.response_schema_ref:
            raise InvalidRequest("chat() is for plain non-streaming calls; use structured() or stream_chat()")
        return await self._complete(request)

    async def structured(self, request: LLMRequest) -> LLMResponse:
        if request.stream or not request.response_schema_ref:
            raise InvalidRequest("structured() needs response_schema_ref and no streaming")
        return await self._complete(request)

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        now = self._clock()
        registry = self._registry()
        primary = registry.resolve(request.model_profile_id, now)
        need = frozenset({Capability.EMBEDDING})
        if sum(self._estimate(i) for i in request.inputs) > primary.context_window_tokens:
            raise InputExceedsContextWindow("input exceeds the context window of the profile")
        inputs, redactions = guard_inputs(request.inputs)
        tokens = sum(self._estimate(i) for i in inputs)
        self._require(primary, need, request.data_classification)
        profiles = [primary, *self._fallbacks(registry, primary, request.data_classification, need, tokens, now)]

        async def run(p: ModelProfile) -> tuple[EmbeddingResponse, Usage]:
            call = TransportEmbeddingCall(request_id=request.request_id, profile=p, inputs=inputs,
                                          timeout_seconds=min(request.timeout_seconds, p.timeout_seconds), traceparent=request.traceparent)
            r = await self._transport.embed(call)
            return EmbeddingResponse(identity=_identity(p), vectors=r.vectors, usage=r.usage, latency_ms=0, provider_request_ref=r.provider_request_ref,
                                     redactions=redactions), r.usage

        async def attempt(p: ModelProfile, _reservation: Reservation) -> tuple[EmbeddingResponse, Usage]:
            return await asyncio.wait_for(run(p), timeout=min(request.timeout_seconds, p.timeout_seconds))

        return await self._governed("embed", request.budget_scope, profiles, tokens, 0, attempt)

    def stream_chat(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
        if not request.stream or request.response_schema_ref:
            raise InvalidRequest("stream_chat() needs stream=true and no response_schema_ref (streamed output is not schema-validated)")
        return self._stream(request)

    # ---- internals ----
    def _estimate(self, text: str) -> int:
        return estimate_model_tokens(text, self._policy.bytes_per_token_estimate)

    def _require(self, p: ModelProfile, need: frozenset[Capability], classification: str) -> None:
        if not need <= p.capabilities:
            raise CapabilityNotSupported("the profile does not support a required capability")  # incompatibility is reported, not hidden (Contracts §11)
        if classification not in p.data_classifications:
            raise DataClassificationNotAllowed("the profile may not receive this data classification")

    def _fallbacks(self, registry: ModelRegistry, primary: ModelProfile, classification: str, need: frozenset[Capability], tokens: int,
                   now: datetime, max_out: int = 1) -> tuple[ModelProfile, ...]:
        return fallback_candidates(registry, primary, now=now, data_classification=classification, required=need, context_tokens=tokens, max_output_tokens=max_out)

    def _prepare(self, request: LLMRequest) -> _Prepared:
        now = self._clock()
        registry = self._registry()
        primary = registry.resolve(request.model_profile_id, now)
        if primary.identity_mode is ProfileIdentityMode.FLASH_OBSERVED and self._admission is None:
            raise GatewayUnconfigured("observed model admission is not configured")
        need = request.required_capabilities()
        self._require(primary, need, request.data_classification)
        if request.limits.max_output_tokens > primary.max_output_tokens:
            raise InvalidRequest("max_output_tokens exceeds the profile's maximum")
        schema = tools = None
        if request.response_schema_ref:
            schema = self._catalog.response_schema(request.response_schema_ref)
            if schema is None:
                raise InvalidRequest("response_schema_ref is not a known contract")
            try:
                jsonschema.Draft202012Validator.check_schema(schema)
            except jsonschema.SchemaError:
                raise InvalidRequest("response schema is not a valid JSON Schema") from None
        if request.tool_definitions_ref:
            tools = self._catalog.tool_definitions(request.tool_definitions_ref)
            if tools is None:
                raise InvalidRequest("tool_definitions_ref is not a known contract")
        raw = sum(self._estimate(m.content) for m in request.messages)
        if raw + request.limits.max_output_tokens > primary.context_window_tokens:  # before the scan: its cost is bounded by the context window
            raise InputExceedsContextWindow("input plus output limit exceeds the context window of the profile")
        messages, redactions = guard_messages(request.messages)
        tokens = sum(self._estimate(m.content) for m in messages) + sum(self._estimate(json.dumps(x, default=str)) for x in (schema, tools) if x is not None)
        if tokens + request.limits.max_output_tokens > primary.context_window_tokens:
            raise InputExceedsContextWindow("input plus output limit exceeds the context window of the profile")
        profiles = [primary]
        if not request.require_exact_profile:
            profiles.extend(self._fallbacks(registry, primary, request.data_classification, need, tokens, now, request.limits.max_output_tokens))
        return _Prepared(messages, redactions, profiles, schema, tools, tokens)

    def _revalidate_exact_profile(self, profile: ModelProfile, request: LLMRequest) -> None:
        if not request.require_exact_profile:
            return
        now = self._clock()
        try:
            current = self._registry().resolve(request.model_profile_id, now)
        except ModelProfileNotFound:
            raise ModelProfileNotFound("the assigned model profile is not registered") from None
        except Exception:
            raise ModelProfileNotApproved("the assigned model profile could not be revalidated") from None
        if current != profile or current.approved_at is None or current.approved_at.tzinfo is None or current.approved_at > now:
            raise ModelProfileNotApproved("the assigned model profile is no longer approved for this call")

    async def _begin_observed(self, profile: ModelProfile, request: LLMRequest) -> ObservedAdmissionCall | None:
        if profile.identity_mode is not ProfileIdentityMode.FLASH_OBSERVED:
            return None
        if self._admission is None:
            raise GatewayUnconfigured("observed model admission is not configured")
        try:
            call = await self._admission.begin(profile, request)
            if (call.managed_versions.profile_id != profile.id or call.managed_versions.profile_version != profile.profile_version):
                raise ModelProfileNotApproved("observed managed versions do not match the profile")
            return call
        except LLMError:
            raise
        except Exception:
            raise ModelProfileNotApproved("observed admission refused or is unavailable") from None

    async def _claim_exact_observed(self, profile: ModelProfile, request: LLMRequest, call: ObservedAdmissionCall) -> None:
        if not request.require_exact_profile:
            return
        if self._admission is None:
            raise GatewayUnconfigured("observed dispatch authority is not configured")
        try:
            self._revalidate_exact_profile(profile, request)
            await self._admission.claim_dispatch(call)
        except (Exception, asyncio.CancelledError) as error:
            await try_close_observed_preparation(self._admission.abort_before_dispatch(call))
            if isinstance(error, asyncio.CancelledError):
                raise
            raise ModelProfileNotApproved("observed dispatch was not authorized") from None
        # A registry change during claim may deny dispatch. The durable claim now requires reconciliation.
        self._revalidate_exact_profile(profile, request)

    async def _prepare_observed(self, profile: ModelProfile, request: LLMRequest) -> ObservedAdmissionCall | None:
        try:
            self._revalidate_exact_profile(profile, request)
            admitted = await self._begin_observed(profile, request)
            if admitted is not None:
                await self._claim_exact_observed(profile, request, admitted)
            return admitted
        except asyncio.CancelledError:
            if request.require_exact_profile:
                raise _PreDispatchCancelled() from None
            raise

    async def _finalize_observed(self, call: ObservedAdmissionCall, observation: IdentityObservation | None,
                                 request: LLMRequest) -> None:
        if self._admission is None:
            raise GatewayUnconfigured("observed model admission is not configured", possibly_billed=True)
        valid = (observation is not None and observation.managed_versions == call.managed_versions
                 and observation.request_ref == request.request_id)
        try:
            await self._admission.finalize(call, observation if valid and observation is not None else b"")
        except LLMError as error:
            error.possibly_billed = True
            raise
        except Exception:
            raise ModelProfileNotApproved("observed result admission refused or is unavailable", possibly_billed=True) from None
        if not valid:
            raise ObservedIdentityInvalid()

    async def _complete(self, request: LLMRequest) -> LLMResponse:
        prep = self._prepare(request)
        messages, redactions, profiles, schema, tools, tokens = prep.messages, prep.redactions, prep.profiles, prep.schema, prep.tools, prep.tokens

        async def attempt(p: ModelProfile, reservation: Reservation) -> tuple[LLMResponse, Usage]:
            started = self._monotonic()
            timeout = min(request.limits.timeout_seconds, p.timeout_seconds)
            admitted = await self._prepare_observed(p, request)
            await self._verify_model_dispatch(request, p, reservation)
            call = TransportCall(request_id=request.request_id, profile=p, messages=messages, max_output_tokens=request.limits.max_output_tokens,
                                 timeout_seconds=timeout, response_schema=schema, tool_definitions=tools, traceparent=request.traceparent,
                                 managed_versions=admitted.managed_versions if admitted is not None else None)
            try:
                r = await asyncio.wait_for(self._transport.complete(call), timeout=timeout)
            except InvalidProviderOutput as error:
                if admitted is not None:
                    await self._finalize_observed(admitted, getattr(error, "observation", None), request)
                raise
            if admitted is not None:
                if r.observation is not None and r.provider_request_ref != r.observation.provider_request_ref:
                    await self._finalize_observed(admitted, None, request)
                await self._finalize_observed(admitted, r.observation, request)
            elif r.observation is not None:
                raise InvalidProviderOutput("immutable transport returned observed-mode metadata", possibly_billed=True)
            resp = LLMResponse(identity=_identity(p, r.observation), output=r.output, finish_reason=r.finish_reason, usage=r.usage,
                               latency_ms=int((self._monotonic() - started) * 1000), tool_calls=r.tool_calls,
                               provider_request_ref=r.provider_request_ref, redactions=redactions)
            return resp, r.usage

        def validate(resp: LLMResponse) -> None:
            if schema is not None:
                self._validate_output(schema, resp.output)

        return await self._governed("chat", request.budget_scope, profiles, tokens, request.limits.max_output_tokens, attempt, validate, request=request)

    @staticmethod
    def _validate_output(schema: object, output: object) -> None:
        if not isinstance(output, dict):
            raise InvalidProviderOutput("structured output is not a JSON object")
        try:
            jsonschema.Draft202012Validator(schema).validate(output)  # type: ignore[arg-type]
        except jsonschema.ValidationError:
            raise InvalidProviderOutput("structured output does not match the response schema") from None  # never echo the provider's value

    async def _governed(self, kind: str, scope: str, profiles: list[ModelProfile], in_tokens: int, max_out: int,
                        attempt: Callable[[ModelProfile, Reservation], Awaitable[tuple[R, Usage]]], validate: Callable[[R], None] = lambda _: None,
                        *, request: LLMRequest | None = None) -> R:
        last: LLMError | None = None
        tried = profiles[0]
        with _tracer.start_as_current_span(f"llm.{kind}", record_exception=False, set_status_on_exception=False) as span:
            started = self._monotonic()
            attempts = 0
            try:
                for index, profile in enumerate(profiles):
                    max_attempts = (
                        self._policy.retry_max_attempts
                        if profile.retry_class is RetryClass.BOUNDED and (request is None or request.allow_transport_retry) else 1
                    )
                    for n in range(1, max_attempts + 1):
                        if not self._breaker.allow(profile.id):
                            last = last or CircuitOpen("circuit is open for this profile")  # a real earlier failure stays the reported cause
                            break
                        try:
                            reservation = await self._reserve(scope, profile, in_tokens, max_out, request=request)
                        except LLMError:
                            self._breaker.release_probe(profile.id)
                            if index > 0 and last is not None:
                                break  # this fallback cannot be afforded/priced: the primary's failure remains the cause
                            raise
                        except BaseException:
                            self._breaker.release_probe(profile.id)
                            raise
                        tried = profile
                        attempts += 1
                        error: LLMError
                        try:
                            response, usage = await attempt(profile, reservation)
                        except TimeoutError:
                            error = ProviderTimeout("provider call exceeded its deadline", possibly_billed=self._conservative_usage_on_error())
                        except LLMError as exc:
                            error = exc
                        except asyncio.CancelledError as cancelled:
                            await self._finish_unknown(reservation, not isinstance(cancelled, _PreDispatchCancelled)
                                                       and self._conservative_usage_on_error())
                            self._breaker.release_probe(profile.id)
                            raise
                        except Exception as exc:  # a transport that did not map its failure: never leak its text, treat as unavailability
                            _log.warning("unmapped transport failure", extra={"error_type": type(exc).__name__})
                            error = ProviderUnavailable("provider call failed", possibly_billed=self._conservative_usage_on_error())
                        except BaseException:
                            await self._finish_unknown(reservation, self._conservative_usage_on_error())
                            self._breaker.release_probe(profile.id)
                            raise
                        else:
                            self._breaker.success(profile.id)  # the provider answered: its availability is fine whatever the content
                            await self._settle_quietly(reservation, usage.total, self._cost(profile, usage))  # tokens WERE spent, valid or not
                            try:
                                validate(response)
                            except LLMError as invalid:
                                raise invalid from None
                            self._record(span, profile, "OK", usage, started, attempts)
                            return replace(response, attempts=attempts, fallback_used=index > 0)
                        if error.possibly_billed:
                            await self._finish_unknown(reservation, True)
                        elif isinstance(error, ProviderTimeout) and not self._conservative_usage_on_error():
                            # Legacy deterministic transports retain ADR-108 input-only timeout accounting.
                            # Real adapters opt into full worst-case accounting; their typed preflight failures may explicitly prove no dispatch.
                            rates = profile.cost_rates
                            await self._settle_quietly(reservation, in_tokens, rates.cost(in_tokens, 0) if rates else None)
                        else:
                            await self._release_quietly(reservation)  # no usage is known for any other failed attempt
                        last = error
                        if error.fallback_eligible:
                            self._breaker.failure(profile.id)
                        else:
                            self._breaker.release_probe(profile.id)
                        if not error.retryable or n == max_attempts:
                            break
                        await self._sleep(self._delay(n, error))
                    if last is not None and not last.fallback_eligible:
                        raise last  # a non-availability failure is not cured by another model
                if last is None:
                    raise CircuitOpen("no model profile is available")
                raise last
            except LLMError as exc:
                self._record(span, tried, exc.code.value, None, started, attempts)
                raise

    async def _reserve(self, scope: str, profile: ModelProfile, in_tokens: int, max_out: int, *, request: LLMRequest | None = None) -> Reservation:
        cost = worst_case_cost(profile.cost_rates, in_tokens, max_out)
        currency = profile.cost_rates.currency if profile.cost_rates else None
        if isinstance(self._ledger, RequestBoundBudgetLedgerPort):
            if not isinstance(self._ledger, DispatchCheckedBudgetLedgerPort):
                raise BudgetUnenforceable("this model budget requires dispatch verification")
            if request is None:
                raise BudgetNotEstablished("this model budget requires a bound completion request")
            return await self._ledger.reserve_model_request(request, profile, tokens=in_tokens + max_out, cost=cost, currency=currency)
        return await self._ledger.reserve(scope, tokens=in_tokens + max_out, cost=cost, currency=currency)

    async def _verify_model_dispatch(self, request: LLMRequest, profile: ModelProfile, reservation: Reservation) -> None:
        if isinstance(self._ledger, DispatchCheckedBudgetLedgerPort):
            try:
                await self._ledger.verify_model_dispatch(request, profile, reservation)
            except asyncio.CancelledError:
                raise _PreDispatchCancelled() from None
            except BudgetNotEstablished:
                raise BudgetNotEstablished("model dispatch was not authorized") from None
            except Exception:
                raise BudgetUnenforceable("model dispatch verification was unavailable") from None
            self._revalidate_exact_profile(profile, request)

    def _conservative_usage_on_error(self) -> bool:
        """Transport-only capability: a lost response/cancellation can conceal provider spend. Test doubles do not opt in."""
        return getattr(self._transport, "conservative_usage_on_error", False) is True

    async def _finish_unknown(self, reservation: Reservation, possibly_billed: bool) -> None:
        if possibly_billed:
            await self._settle_quietly(reservation, reservation.tokens, reservation.cost)
        else:
            await self._release_quietly(reservation)

    async def _release_quietly(self, reservation: Reservation) -> None:
        """Give the hold back without ever replacing the error being handled (a ledger fault is logged, the hold stays: the conservative side)."""
        try:
            await asyncio.shield(self._ledger.release(reservation))
        except Exception as exc:
            _log.error("budget release failed; the reservation stays held", extra={"error_type": type(exc).__name__, "budget_scope": reservation.scope})

    async def _settle_quietly(self, reservation: Reservation, tokens: int, cost: Decimal | None) -> None:
        """Charge actual usage. A ledger fault must not discard a response that was already paid for: it is logged and the (worst-case) hold stays."""
        try:
            await asyncio.shield(self._ledger.settle(reservation, tokens=tokens, cost=cost))
        except Exception as exc:
            _log.error("budget settle failed; the reservation stays held", extra={"error_type": type(exc).__name__, "budget_scope": reservation.scope})

    @staticmethod
    def _cost(profile: ModelProfile, usage: Usage) -> Decimal | None:
        return profile.cost_rates.cost(usage.input_tokens, usage.output_tokens) if profile.cost_rates else None

    def _delay(self, attempt_no: int, error: LLMError) -> float:
        p = self._policy
        backoff = min(p.retry_max_delay_seconds, p.retry_base_delay_seconds * 2 ** (attempt_no - 1))
        delay = self._rng.uniform(0, backoff)  # full jitter
        if error.retry_after_seconds is not None:
            delay = max(delay, min(error.retry_after_seconds, p.retry_max_delay_seconds))  # Retry-After honoured, capped
        return delay

    def _record(self, span: trace.Span, profile: ModelProfile, outcome: str, usage: Usage | None, started: float, attempts: int) -> None:
        labels = {"ai_res.llm.provider": profile.provider, "ai_res.llm.outcome": outcome}  # bounded: registry values and error codes
        _REQUESTS.add(1, labels)
        _LATENCY.record(self._monotonic() - started, labels)
        span.set_attribute("ai_res.llm.provider", profile.provider)
        span.set_attribute("ai_res.llm.model_profile_id", str(profile.id))
        span.set_attribute("ai_res.llm.outcome", outcome)
        span.set_attribute("ai_res.llm.attempts", attempts)
        if usage is not None:
            _TOKENS.add(usage.input_tokens, {"ai_res.llm.provider": profile.provider, "ai_res.llm.direction": "input"})
            _TOKENS.add(usage.output_tokens, {"ai_res.llm.provider": profile.provider, "ai_res.llm.direction": "output"})
            span.set_attribute("ai_res.llm.usage_total", usage.total)

    async def _stream(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
        """Governance runs before the first chunk. No re-routing mid-stream (the first chunk may already be with the caller). The deadline bounds PROVIDER
        time only (waiting for the next chunk), never the consumer's pauses. Tokens already generated are charged: a stream that ends without StreamEnd, fails
        or is abandoned after the first chunk settles the worst-case hold instead of releasing it. Real adapters with unknown billing outcomes do so even before
        the first chunk, unless a typed preflight error proves the call was never dispatched."""
        prep = self._prepare(request)
        profile = prep.profiles[0]
        if not self._breaker.allow(profile.id):
            raise CircuitOpen("circuit is open for this profile")
        started = self._monotonic()
        try:
            reservation = await self._reserve(request.budget_scope, profile, prep.tokens, request.limits.max_output_tokens, request=request)
        except BaseException:
            self._breaker.release_probe(profile.id)
            raise
        timeout = min(request.limits.timeout_seconds, profile.timeout_seconds)
        settled, received, ended, verdict = False, False, False, False
        provider_time = 0.0
        outcome = "OK"
        possibly_billed = not request.require_exact_profile and self._conservative_usage_on_error()
        iterator: AsyncIterator[StreamChunk] | None = None
        admitted: ObservedAdmissionCall | None = None
        buffered: list[StreamChunk] = []
        buffered_bytes = 0
        configured_limit = getattr(self._transport, "max_stream_bytes", None)
        buffer_limit = configured_limit if type(configured_limit) is int else 0
        finalizing = False
        observation: IdentityObservation | None = None
        try:
            if profile.identity_mode is ProfileIdentityMode.FLASH_OBSERVED and buffer_limit < 1:
                raise GatewayUnconfigured("observed streaming requires a bounded transport")
            admitted = await self._prepare_observed(profile, request)
            await self._verify_model_dispatch(request, profile, reservation)
            call = TransportCall(request_id=request.request_id, profile=profile, messages=prep.messages,
                                 max_output_tokens=request.limits.max_output_tokens, timeout_seconds=timeout,
                                 tool_definitions=prep.tools, traceparent=request.traceparent,
                                 managed_versions=admitted.managed_versions if admitted is not None else None)
            possibly_billed = self._conservative_usage_on_error()
            iterator = self._transport.stream(call).__aiter__()
            while True:
                remaining = timeout - provider_time
                waited = self._monotonic()
                try:
                    async with asyncio.timeout(max(remaining, 0)):
                        chunk = await anext(iterator)
                except StopAsyncIteration:
                    break
                except TimeoutError:
                    raise ProviderTimeout("provider stream exceeded its deadline", possibly_billed=self._conservative_usage_on_error()) from None
                provider_time += self._monotonic() - waited
                if ended:
                    raise InvalidProviderOutput("provider sent data after the end of the stream")
                received = True
                if isinstance(chunk, StreamEnd):
                    ended = True
                    if admitted is not None:
                        observation = chunk.identity.observation
                        if (observation is None or chunk.identity != _identity(profile, observation)
                                or chunk.provider_request_ref != observation.provider_request_ref):
                            raise ObservedIdentityInvalid()
                    else:
                        identity = _identity(profile)
                        if request.require_exact_profile and chunk.identity is not None and chunk.identity != identity:
                            raise InvalidProviderOutput("provider stream reported a different model profile", possibly_billed=True)
                        chunk = StreamEnd(identity, chunk.finish_reason, chunk.usage, chunk.provider_request_ref)
                    settled = True  # decided before the await: a cancellation inside it must not trigger a second settlement
                    await self._settle_quietly(reservation, chunk.usage.total, self._cost(profile, chunk.usage))
                    self._breaker.success(profile.id)
                    verdict = True
                    if admitted is None:
                        self._record_stream(profile, "OK", chunk.usage, started)
                if admitted is None:
                    yield chunk
                else:
                    # Count the retained representation against the existing native
                    # wire bound, including empty/metadata chunks; never an unbounded list.
                    buffered_bytes += max(1, len(repr(chunk).encode("utf-8")))
                    if buffered_bytes > buffer_limit:
                        raise InvalidProviderOutput("observed stream exceeds its transport buffer bound", possibly_billed=True)
                    buffered.append(chunk)
            if not ended:
                raise InvalidProviderOutput("provider stream ended without a final usage record",
                                            possibly_billed=self._conservative_usage_on_error())
            if admitted is not None:
                finalizing = True
                await self._finalize_observed(admitted, observation, request)
                terminal = buffered[-1]
                if not isinstance(terminal, StreamEnd):
                    raise ObservedIdentityInvalid()
                self._record_stream(profile, "OK", terminal.usage, started)
                for chunk in buffered:
                    yield chunk
        except LLMError as exc:
            outcome = exc.code.value
            if admitted is not None and isinstance(exc, InvalidProviderOutput) and not finalizing:
                finalizing = True
                await self._finalize_observed(admitted, getattr(exc, "observation", None), request)
            possibly_billed = exc.possibly_billed
            if not verdict:
                self._breaker.failure(profile.id) if exc.fallback_eligible else self._breaker.release_probe(profile.id)
                verdict = True
            raise
        except BaseException:
            outcome = "CANCELLED_OR_ABANDONED"
            raise
        finally:
            if not verdict:
                self._breaker.release_probe(profile.id)
            if not settled:
                await self._finish_unknown(reservation, received or possibly_billed)
            if outcome != "OK":
                self._record_stream(profile, outcome, None, started)
            aclose = getattr(iterator, "aclose", None)
            if aclose is not None:
                try:
                    await aclose()
                except Exception as exc:
                    _log.error("provider stream cleanup failed", extra={"error_type": type(exc).__name__})

    def _record_stream(self, profile: ModelProfile, outcome: str, usage: Usage | None, started: float) -> None:
        with _tracer.start_as_current_span("llm.stream", record_exception=False, set_status_on_exception=False) as span:
            self._record(span, profile, outcome, usage, started, 1)
