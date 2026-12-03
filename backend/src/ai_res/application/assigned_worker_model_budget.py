"""Trusted Backend ledger bound to one authorized Worker Activity and model request."""

import json
from asyncio import timeout
from collections.abc import Awaitable, Callable, Mapping
from decimal import Decimal
from hashlib import sha256
from math import isfinite
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.product_model_budget import PostgresProductModelBudgetLedger, WorkerModelBudgetScope
from ai_res.application.worker_input_authority import AuthorizedWorkerResume
from ai_res.application.worker_qa_input_delivery import QAInputModelAdmission
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.llm.budget import Reservation
from ai_res.llm.errors import BudgetNotEstablished, BudgetUnenforceable
from ai_res.llm.gateway import GatewayPolicy, estimate_model_tokens
from ai_res.llm.guard import guard_messages
from ai_res.llm.registry import ModelProfile
from ai_res.llm.types import LLMRequest, Message, Role
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.platform.ports import AuditOutcome, AuditRecord
from ai_res.platform.worker_runtime_contract import WorkerPlatformAction
from ai_res.worker_contracts.models import WorkerRunEnvelopeModel
from ai_res.worker_contracts.qa_prompt import qa_content_snapshot_hash, render_independent_qa_prompt
from ai_res.worker_contracts.worker_prompt import render_worker_prompt

WorkerModelPolicy = Callable[[AuthorizedWorkerResume, ModelProfile, LLMRequest], Awaitable[bool]]
NativeDispatchValidity = Callable[[], bool]
ConfirmNativeDispatch = Callable[[], Awaitable[NativeDispatchValidity | None]]


class AssignedWorkerModelBudgetLedger(PostgresProductModelBudgetLedger):
    """Reserve both caps after separate model Policy and an exact PostgreSQL recheck."""

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], attempt: AuthorizedWorkerResume, admission: QAInputModelAdmission,
        request: LLMRequest, *, envelope: Mapping[str, Any], gateway_policy: GatewayPolicy,
        authorize: WorkerModelPolicy, policy_timeout_seconds: float, confirm_native_dispatch: ConfirmNativeDispatch | None = None,
    ) -> None:
        dispatch, profile = attempt.dispatch, admission.profile
        scope = WorkerModelBudgetScope(attempt.organization_id, attempt.project_id, dispatch.operation_id, dispatch.worker_run_id, dispatch.run_grant_id)
        try:
            envelope_json = canonical_json(dict(envelope))
        except (TypeError, ValueError, RecursionError):
            raise BudgetNotEstablished("assigned Worker model input is unavailable") from None
        if (attempt.action not in {WorkerPlatformAction.READ_INPUT, WorkerPlatformAction.CALL_MODEL} or attempt.existing_result_id is not None
                or (dispatch, attempt.proof) != (attempt.policy.dispatch, attempt.policy.proof)
                or attempt.credential_expires_at > attempt.policy.credential_expires_at
                or admission.grant_scope_hash != attempt.grant_scope_hash or admission.expires_at.tzinfo is None
                or sha256(envelope_json.encode()).hexdigest() != admission.envelope_sha256
                or not request.require_exact_profile or request.stream or request.tool_definitions_ref is not None or request.response_schema_ref is not None
                or (request.request_id, request.model_profile_id, request.purpose, request.data_classification, request.budget_scope)
                    != (str(dispatch.assignment_id), profile.id, admission.purpose, admission.classification, scope.key)
                or profile.egress.value != admission.egress_policy or not isfinite(request.limits.timeout_seconds)
                or not 0 < request.limits.timeout_seconds <= admission.timeout_seconds
                or not 0 < request.limits.max_output_tokens <= admission.max_output_tokens):
            raise BudgetNotEstablished("assigned Worker model budget is unavailable")
        if not isfinite(policy_timeout_seconds) or policy_timeout_seconds <= 0:
            raise ValueError("a positive model Policy timeout is required")
        if (attempt.action is WorkerPlatformAction.CALL_MODEL) != (confirm_native_dispatch is not None):
            raise BudgetNotEstablished("signed Worker model dispatch requires a native fence")
        if not isfinite(gateway_policy.bytes_per_token_estimate) or gateway_policy.bytes_per_token_estimate <= 0:
            raise ValueError("a finite positive model token estimate is required")
        try:
            snapshot = WorkerRunEnvelopeModel.model_validate_json(envelope_json)
            if snapshot.run_purpose in {"PRIMARY", "CONSULTATION", "DELEGATED_SUBTASK", "HANDOFF"} and not snapshot.allowed_tools:
                if admission.source_excerpts or admission.content_snapshot_hash is not None:
                    raise ValueError
                system, user, _ = render_worker_prompt(snapshot)
                purpose = snapshot.run_purpose
            elif snapshot.run_purpose == "INDEPENDENT_QA":
                system, user, _ = render_independent_qa_prompt(snapshot, source_excerpts=admission.source_excerpts)
                if admission.content_snapshot_hash != qa_content_snapshot_hash(snapshot, admission.source_excerpts):
                    raise ValueError
                purpose = "QA"
            else:
                raise ValueError
        except ValueError:
            raise BudgetNotEstablished("assigned Worker model input is unavailable") from None
        if ((snapshot.organization_id, snapshot.project_id, snapshot.worker_run_id, snapshot.correlation_id)
                != (scope.organization_id, scope.project_id, scope.worker_run_id, attempt.correlation_id)
                or request.traceparent not in (None, snapshot.traceparent)
                or request.messages != (Message(Role.SYSTEM, system), Message(Role.USER, user))):
            raise BudgetNotEstablished(f"assigned Worker model input does not match the saved {purpose} envelope")
        super().__init__(factory, scope)
        guarded, _ = guard_messages(request.messages)
        output_limit = request.limits.max_output_tokens
        self._quoted_tokens = output_limit + sum(
            estimate_model_tokens(message.content, gateway_policy.bytes_per_token_estimate) for message in guarded
        )
        self._attempt, self._profile, self._request = attempt, profile, request
        self._authorize_model, self._policy_timeout = authorize, policy_timeout_seconds
        self._confirm_native_dispatch = confirm_native_dispatch
        request_json = canonical_json({
            "purpose": request.purpose, "traceparent": request.traceparent,
            "messages": [(message.role.value, message.content) for message in request.messages],
        })
        self._assignment_params = {
            "assignment": dispatch.assignment_id, "operation": dispatch.operation_id, "run": dispatch.worker_run_id,
            "evaluation": dispatch.readiness_evaluation_id, "grant": dispatch.run_grant_id,
            "digest": attempt.proof.token_digest, "credential_expires": attempt.credential_expires_at,
            "quote": canonical_json({
                "profileId": str(profile.id), "profileVersion": profile.profile_version, "correlationId": str(attempt.correlation_id),
                "classification": admission.classification, "egress": admission.egress_policy, "budgetProfileVersion": admission.budget_profile_version,
                "policyVersion": attempt.policy_version, "grantScopeHash": attempt.grant_scope_hash, "expiresAt": admission.expires_at.isoformat(),
                "requestDigest": sha256(request_json.encode()).hexdigest(),
                "contentSnapshotHash": admission.content_snapshot_hash,
                "maxOutputTokens": request.limits.max_output_tokens, "timeoutSeconds": request.limits.timeout_seconds,
                "envelope": json.loads(envelope_json),
                "inputRate": str(profile.cost_rates.input_per_million) if profile.cost_rates is not None else None,
                "outputRate": str(profile.cost_rates.output_per_million) if profile.cost_rates is not None else None,
                **({"command": attempt.action.value} if attempt.action is WorkerPlatformAction.CALL_MODEL else {}),
            }),
        }

    async def reserve_model_request(
        self, request: LLMRequest, profile: ModelProfile, *, tokens: int, cost: Decimal | None, currency: str | None,
    ) -> Reservation:
        self._require_quote(request, profile, tokens, cost, currency)
        await self._require_model_policy(request)
        return await super().reserve(request.budget_scope, tokens=tokens, cost=cost, currency=currency)

    async def verify_model_dispatch(self, request: LLMRequest, profile: ModelProfile, reservation: Reservation) -> None:
        self._require_quote(request, profile, reservation.tokens, reservation.cost, "USD")
        if reservation.scope != self._scope.key or type(reservation.token) is not int or not 0 < reservation.token < 2**128:
            raise BudgetNotEstablished("assigned Worker model hold is unavailable")
        await self._require_model_policy(request)
        await self._verify_dispatch_budget(profile, reservation)
        if self._confirm_native_dispatch is None:
            return
        try:
            async with timeout(self._policy_timeout):
                native_valid = await self._confirm_native_dispatch()
        except Exception:
            raise BudgetNotEstablished("native Worker dispatch confirmation is unavailable") from None
        if native_valid is None or not native_valid():
            raise BudgetNotEstablished("native Worker dispatch confirmation was refused")
        # Native History can remain live after a domain grant or Context ACL is
        # revoked. Recheck storage, then keep the native window through dispatch.
        await self._verify_dispatch_budget(profile, reservation, native_valid=native_valid)
        if not native_valid():
            raise BudgetNotEstablished("native Worker dispatch confirmation expired")

    async def _verify_dispatch_budget(
        self, profile: ModelProfile, reservation: Reservation, *, native_valid: NativeDispatchValidity | None = None,
    ) -> None:
        try:
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(self._scope.organization_id, self._scope.project_id)
                allowed = await uow.session.scalar(text("""
                    SELECT execution.matches_assigned_worker_model_dispatch(
                        :assignment,:operation,:run,:evaluation,:grant,:digest,:credential_expires,
                        CAST(:quote AS jsonb),:reservation,:tokens,:cost
                    )
                """), self._assignment_params | {
                    "reservation": UUID(int=reservation.token), "tokens": reservation.tokens, "cost": reservation.cost,
                })
                if allowed is not True:
                    raise BudgetNotEstablished("assigned Worker model dispatch is unavailable")
                if native_valid is not None:
                    if not native_valid():
                        raise BudgetNotEstablished("native Worker dispatch confirmation expired")
                    await SqlAuditWriter(uow.session).write(AuditRecord(
                        actor_type="SERVICE", action="WORKER_MODEL_DISPATCH_DB_CHECKED", outcome=AuditOutcome.SUCCEEDED,
                        organization_id=str(self._attempt.organization_id), project_id=str(self._attempt.project_id),
                        resource_type="WORKER_RUN", resource_id=str(self._attempt.dispatch.worker_run_id),
                        request_id=str(self._attempt.correlation_id), policy_version=self._attempt.policy_version,
                        details={"dispatchId": str(self._attempt.dispatch.assignment_id), "modelProfileId": str(profile.id),
                                 "modelProfileVersion": profile.profile_version, "reservationId": str(UUID(int=reservation.token))},
                    ))
        except SQLAlchemyError:
            raise BudgetUnenforceable("assigned Worker model dispatch storage is unavailable") from None

    def _require_quote(
        self, request: LLMRequest, profile: ModelProfile, tokens: int, cost: Decimal | None, currency: str | None,
    ) -> None:
        if request != self._request or profile != self._profile:
            raise BudgetNotEstablished("assigned Worker model budget is unavailable")
        rates, output_tokens = self._profile.cost_rates, self._request.limits.max_output_tokens
        if (rates is None or rates.currency != "USD" or currency != "USD" or type(tokens) is not int or tokens != self._quoted_tokens
                or not isinstance(cost, Decimal) or not cost.is_finite() or cost != rates.cost(tokens - output_tokens, output_tokens)):
            raise BudgetUnenforceable("assigned Worker model budget quote is invalid")

    async def _require_model_policy(self, request: LLMRequest) -> None:
        # Activity authorization proves the assignment. Model Policy independently approves the actual request.
        try:
            async with timeout(self._policy_timeout):
                allowed = await self._authorize_model(self._attempt, self._profile, request)
        except Exception:
            raise BudgetNotEstablished("assigned Worker model policy is unavailable") from None
        if allowed is not True:
            raise BudgetNotEstablished("assigned Worker model policy refused the call")

    async def reserve(self, scope: str, *, tokens: int, cost: Decimal | None, currency: str | None) -> Reservation:
        raise BudgetNotEstablished("assigned Worker budget requires the actual request and selected profile")

    async def _reserve_in_uow(self, session: AsyncSession, reservation_id: UUID, tokens: int, cost: Decimal) -> str | None:
        result = await session.scalar(text("""
            SELECT execution.reserve_assigned_worker_model_budget(
                :assignment,:operation,:run,:evaluation,:grant,:digest,:credential_expires,CAST(:quote AS jsonb),:reservation,:tokens,:cost
            )
        """), self._assignment_params | {"reservation": reservation_id, "tokens": tokens, "cost": cost})
        return result if isinstance(result, str) else None
