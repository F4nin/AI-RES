"""Deliver committed Worker input with server-authorized model metadata."""

import re
from asyncio import timeout
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import datetime
from hashlib import sha256
from math import isfinite
from uuid import UUID

from pydantic import ValidationError

from ai_res.application.product_model_budget import WorkerModelBudgetScope
from ai_res.application.qa_evidence_content import QAEvidenceContentSnapshot
from ai_res.application.worker_input_authority import (
    AdmittedModelEnvelope,
    AuthorizedWorkerFirstInput,
    AuthorizedWorkerInputAttempt,
    WorkerInputAuthority,
    WorkerInputGrant,
    WorkerInputModelBinding,
)
from ai_res.application.worker_input_start import WorkerInputStart, WorkerStartPurpose
from ai_res.db.cas import canonical_json
from ai_res.llm.registry import Egress, ModelProfile, ModelRegistry
from ai_res.llm.types import Capability
from ai_res.platform.clock import utc_now
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets
from ai_res.platform.worker_runtime_contract import WorkerRuntimeInput
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.models import WorkerRunEnvelopeModel
from ai_res.worker_contracts.qa_prompt import qa_content_snapshot_hash, render_independent_qa_prompt

_PURPOSE = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}")
_START_CONFLICTS = {
    ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.ACCESS_DENIED, ErrorCode.STATE_TRANSITION_NOT_ALLOWED, ErrorCode.VERSION_CONFLICT,
}


@dataclass(frozen=True, slots=True, repr=False)
class QAInputModelAdmission:
    """Trusted permit for the actual envelope and grant. It does not authorize a model call."""

    grant_scope_hash: str
    envelope_sha256: str
    profile: ModelProfile
    purpose: str
    classification: str
    egress_policy: str
    budget_profile_version: str
    max_output_tokens: int
    timeout_seconds: float
    expires_at: datetime
    source_excerpts: tuple[str, ...] = ()
    content_snapshot_hash: str | None = None


@dataclass(frozen=True, slots=True, repr=False)
class QAInputAdmissionFacts:
    grant: WorkerInputGrant
    grant_scope_hash: str
    envelope_sha256: str
    credential_expires_at: datetime
    authorized: AuthorizedWorkerInputAttempt
    envelope_json: str


@dataclass(frozen=True, slots=True, repr=False)
class QAInputContentAdmission:
    snapshot: QAEvidenceContentSnapshot
    expires_at: datetime


QAInputAdmission = Callable[[QAInputAdmissionFacts], Awaitable[QAInputModelAdmission | None]]
QAInputContentLoader = Callable[[QAInputAdmissionFacts], Awaitable[QAInputContentAdmission]]


@dataclass(frozen=True, slots=True)
class QAInputModelRoute:
    """Exact QA route supplied by trusted Backend composition."""

    profile_id: UUID
    profile_version: int
    classification: str
    egress: Egress
    budget_profile_version: str
    purpose: str
    max_output_tokens: int
    timeout_seconds: float


class RegisteredQAInputAdmission:
    """Resolve one configured route against a fresh Backend Model Registry snapshot."""

    def __init__(
        self, route: QAInputModelRoute, load_registry: Callable[[], Awaitable[ModelRegistry]], *, load_content: QAInputContentLoader | None = None,
    ) -> None:
        self._route = route
        self._load_registry = load_registry
        self._load_content = load_content

    async def __call__(self, facts: QAInputAdmissionFacts) -> QAInputModelAdmission | None:
        route, grant = self._route, facts.grant
        if (grant.model_profile_ref, grant.classification, grant.egress_policy, grant.budget_profile_version) != (
            str(route.profile_id), route.classification, route.egress.value, route.budget_profile_version,
        ):
            return None

        registry = await self._load_registry()
        profile = registry.get(route.profile_id)
        if profile is None or profile.profile_version != route.profile_version or not profile.usable_at(utc_now()):
            return None

        expires_at = min(facts.credential_expires_at, grant.valid_until)
        if profile.deprecated_at is not None:
            expires_at = min(expires_at, profile.deprecated_at)
        snapshot = None
        if WorkerRunEnvelopeModel.model_validate_json(facts.envelope_json).run_purpose == "INDEPENDENT_QA":
            if self._load_content is None:
                return None
            content = await self._load_content(facts)
            snapshot = content.snapshot
            expires_at = min(expires_at, content.expires_at)
        return QAInputModelAdmission(
            grant_scope_hash=facts.grant_scope_hash, envelope_sha256=facts.envelope_sha256,
            profile=profile, purpose=route.purpose, classification=route.classification, egress_policy=route.egress.value,
            budget_profile_version=route.budget_profile_version, max_output_tokens=route.max_output_tokens,
            timeout_seconds=route.timeout_seconds, expires_at=expires_at,
            source_excerpts=() if snapshot is None else snapshot.source_excerpts,
            content_snapshot_hash=None if snapshot is None else snapshot.snapshot_hash,
        )


class WorkerInputDelivery:
    def __init__(
        self, authority: WorkerInputAuthority, contracts: WorkerContracts, *,
        admission: QAInputAdmission | None = None, primary_admission: QAInputAdmission | None = None,
        first_start: WorkerInputStart | None = None, timeout_seconds: float,
    ) -> None:
        if not isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("A positive Worker input admission timeout is required.")
        if admission is None and primary_admission is None:
            raise ValueError("A Worker input admission policy is required.")
        if first_start is not None and (
            (WorkerStartPurpose.PRIMARY in first_start.purposes and primary_admission is None)
            or (WorkerStartPurpose.INDEPENDENT_QA in first_start.purposes and admission is None)
        ):
            raise ValueError("Each first-entry purpose requires its own input admission policy.")
        self._authority = authority
        self._contracts = contracts
        self._admission = admission
        self._primary_admission = primary_admission
        self._first_start = first_start
        self._timeout = timeout_seconds

    async def read(self, worker_run_id: UUID, token: str, body: bytes, *, method: str, path: bytes, query: bytes) -> WorkerRuntimeInput:
        authorized = await self._authority.authorize(worker_run_id, token, body, method=method, path=path, query=query)
        denied = ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker input assignment not found.")
        first_read = isinstance(authorized, AuthorizedWorkerFirstInput)
        purpose_filter = self._first_start.purposes if first_read and self._first_start is not None else frozenset(WorkerStartPurpose)
        if isinstance(authorized, AuthorizedWorkerFirstInput):
            first_response = await self._read_first(authorized)
            if first_response is not None:
                return first_response
            # A competing first request can have committed while we prepared.
            authorized = await self._authority.resume_first(authorized)

        reader = self._authority.read_authorized_primary_envelope
        resolve = self._primary_admission if WorkerStartPurpose.PRIMARY in purpose_filter else None
        admitted = await reader(authorized, contracts=self._contracts) if resolve is not None else None
        if admitted is None:
            if WorkerStartPurpose.INDEPENDENT_QA not in purpose_filter:
                raise denied
            resolve = self._admission
            if resolve is None:
                raise denied
            reader = self._authority.read_authorized_qa_envelope
            admitted = await reader(authorized, contracts=self._contracts)
        if admitted is None or resolve is None:
            raise denied
        admission = await self._resolve_model(authorized, admitted, resolve)
        profile = admission.profile
        admitted = await reader(
            authorized, contracts=self._contracts,
            model=WorkerInputModelBinding(profile.id, profile.profile_version, admission.max_output_tokens, admission.timeout_seconds),
        )
        if admitted is None:
            raise denied
        if admitted.envelope.get("runPurpose") == "INDEPENDENT_QA":
            refreshed = await self._resolve_model(authorized, admitted, resolve)
            if replace(refreshed, expires_at=admission.expires_at) != admission:
                raise denied
            admission = replace(refreshed, expires_at=min(admission.expires_at, refreshed.expires_at))
            # Content Policy and Registry resolution are outside transactions.
            # Recheck the current model and signed resource binding after both.
            admitted = await reader(
                authorized, contracts=self._contracts,
                model=WorkerInputModelBinding(profile.id, profile.profile_version, admission.max_output_tokens, admission.timeout_seconds),
            )
            if admitted is None:
                raise denied
        return self._response(authorized, admitted, admission)

    async def _read_first(self, first: AuthorizedWorkerFirstInput) -> WorkerRuntimeInput | None:
        start = self._first_start
        if start is None:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker input assignment not found.")
        try:
            async with timeout(self._timeout):
                prepared = await start.prepare(first)
        except TimeoutError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker start unavailable.") from None
        except ProblemError as exc:
            if exc.code in _START_CONFLICTS:
                return None
            raise

        resolve = self._admission if prepared.purpose is WorkerStartPurpose.INDEPENDENT_QA else self._primary_admission
        if resolve is None:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker input assignment not found.")
        admission = await self._resolve_model(first, prepared.input, resolve)
        self._response(first, prepared.input, admission)
        profile = admission.profile
        try:
            async with timeout(self._timeout):
                await start.confirm(
                    prepared, WorkerInputModelBinding(profile.id, profile.profile_version, admission.max_output_tokens, admission.timeout_seconds),
                    admission_expires_at=admission.expires_at,
                )
        except TimeoutError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker start unavailable.") from None
        except ProblemError as exc:
            if exc.code in _START_CONFLICTS:
                return None
            raise
        # Read the committed input and current content again through the normal
        # resume path, including the signed-attempt and model/resource fences.
        return None

    async def _resolve_model(
        self, authorized: AuthorizedWorkerInputAttempt, admitted: AdmittedModelEnvelope, resolve: QAInputAdmission,
    ) -> QAInputModelAdmission:
        denied = ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker input assignment not found.")
        encoded = canonical_json(admitted.envelope)
        facts = QAInputAdmissionFacts(
            admitted.grant, authorized.grant_scope_hash, sha256(encoded.encode()).hexdigest(),
            authorized.credential_expires_at, authorized, encoded,
        )
        # Registry and Policy resolution run outside the Worker transaction.
        try:
            async with timeout(self._timeout):
                admission = await resolve(facts)
        except ProblemError as error:
            if error.code in {ErrorCode.ACCESS_DENIED, ErrorCode.RESOURCE_NOT_FOUND}:
                raise denied from None
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker model admission unavailable.") from None
        except Exception:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker model admission unavailable.") from None
        if admission is None or admission.grant_scope_hash != authorized.grant_scope_hash:
            raise denied

        profile = admission.profile
        now = utc_now()
        if (
            admission.expires_at.tzinfo is None or now >= admission.expires_at
            or profile.approved_at is None or profile.approved_at.tzinfo is None or profile.approved_at > now
            or not profile.usable_at(now) or Capability.CHAT not in profile.capabilities
            or profile.egress.value != admission.egress_policy or admission.classification not in profile.data_classifications
            or not 0 < profile.profile_version < 2**31
            or not _PURPOSE.fullmatch(admission.purpose)
            or scan_secrets(admission.purpose).found
            or type(admission.max_output_tokens) is not int or not 0 < admission.max_output_tokens <= profile.max_output_tokens
            or admission.max_output_tokens >= 2**31
            or not isfinite(admission.timeout_seconds) or not 0 < admission.timeout_seconds <= profile.timeout_seconds
        ):
            raise denied
        try:
            envelope = WorkerRunEnvelopeModel.model_validate(admitted.envelope)
            if envelope.run_purpose == "INDEPENDENT_QA":
                render_independent_qa_prompt(envelope, source_excerpts=admission.source_excerpts)
                if admission.content_snapshot_hash != qa_content_snapshot_hash(envelope, admission.source_excerpts):
                    raise ValueError
            elif admission.source_excerpts or admission.content_snapshot_hash is not None:
                raise ValueError
        except ValueError:
            raise denied from None
        return admission

    @staticmethod
    def _response(
        authorized: AuthorizedWorkerInputAttempt, admitted: AdmittedModelEnvelope, admission: QAInputModelAdmission,
    ) -> WorkerRuntimeInput:
        denied = ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker input assignment not found.")
        profile = admission.profile
        grant = admitted.grant
        if (
            (str(profile.id), admission.classification, admission.egress_policy, admission.budget_profile_version)
            != (grant.model_profile_ref, grant.classification, grant.egress_policy, grant.budget_profile_version)
            or sha256(canonical_json(admitted.envelope).encode()).hexdigest() != admission.envelope_sha256
        ):
            raise denied
        valid_until = min(admission.expires_at, grant.valid_until, authorized.credential_expires_at)
        dispatch = authorized.dispatch
        budget_scope = WorkerModelBudgetScope(
            authorized.organization_id, authorized.project_id, dispatch.operation_id, dispatch.worker_run_id, dispatch.run_grant_id,
        ).key
        try:
            response = WorkerRuntimeInput.model_validate({
                "envelope": admitted.envelope, "modelProfileId": profile.id, "modelPurpose": admission.purpose,
                "dataClassification": grant.classification, "budgetScope": budget_scope, "maxOutputTokens": admission.max_output_tokens,
                "timeoutSeconds": admission.timeout_seconds, "existingResultId": admitted.existing_result_id,
                "sourceExcerpts": admission.source_excerpts,
            })
        except ValidationError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker input unavailable.") from None
        now = utc_now()
        if authorized.credential_expires_at <= now:
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        if admission.timeout_seconds > (valid_until - now).total_seconds():
            raise denied
        return response


WorkerQAInputDelivery = WorkerInputDelivery
