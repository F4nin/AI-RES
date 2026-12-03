"""Private delivery of an accepted consultation to its original live attempt."""

import json
from asyncio import timeout
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from math import isfinite
from time import monotonic
from typing import Annotated, Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.worker_input_authority import (
    AuthorizedWorkerResume,
    ConsultationReadRequest,
    WorkerInputAuthority,
    _authority_params,
)
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import utc_now
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets
from ai_res.platform.worker_runtime_contract import (
    WorkerConsultationEvidence,
    WorkerConsultationResult,
    WorkerPlatformAction,
)

CONSULTATION_MAX_WINDOW_SECONDS = 5.0

_CLEAR_RECEIPTS = text("""SELECT set_config('app.worker_consultation_native_receipt','',true),
                                set_config('app.worker_consultation_disclosure_id','',true)""")

class ConsultationNativeReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    namespace: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")]
    workflow_run_id: UUID
    scheduled_event_id: int = Field(strict=True, ge=1, le=2**63 - 1)
    attempt: int = Field(strict=True, ge=1, le=2**31 - 1)
    start_request_id: UUID
    stamp: int = Field(strict=True, ge=0, le=2**31 - 1)


@dataclass(frozen=True, slots=True, repr=False)
class ConsultationObservation:
    dispatch: WorkerDispatch
    token_digest: bytes
    receipt: ConsultationNativeReceipt


@dataclass(frozen=True, slots=True, repr=False)
class ConsultationReadBinding:
    attempt: AuthorizedWorkerResume
    decision_id: UUID
    projection_hash: str
    result: WorkerConsultationResult
    valid_until: datetime


@dataclass(frozen=True, slots=True, repr=False)
class _ConsultationRead:
    binding: ConsultationReadBinding
    observation: ConsultationObservation
    disclosure_id: UUID


@dataclass(frozen=True, slots=True, repr=False)
class ConsultationReadGrant:
    binding: ConsultationReadBinding
    allowed_evidence_refs: frozenset[WorkerConsultationEvidence]
    allow_projection: bool
    expires_at: datetime


class ConsultationDisclosurePolicy(Protocol):
    async def authorize(self, request: ConsultationReadBinding) -> ConsultationReadGrant | None:
        """Check text disclosure and each exact evidence reference for the source Run."""
        ...

    async def revalidate(self, session: AsyncSession, grant: ConsultationReadGrant) -> bool:
        """Recheck current ACL using transaction-protected local facts without a network call."""
        ...


class ConsultationActivityLiveness(Protocol):
    async def observe(self, attempt: ConsultationObservation, *, window_id: UUID, minimum_remaining_seconds: float) -> bool:
        """Open a bounded window or confirm the same window with zero remaining.

        Native History binds both phases to the exact attempt and owner.
        A confirmed window cannot be reused or extended.
        """
        ...


def validate_consultation_window(seconds: float) -> None:
    if isinstance(seconds, bool) or not isfinite(seconds) or not 0 < seconds <= CONSULTATION_MAX_WINDOW_SECONDS:
        raise ValueError("Consultation delivery requires a window within the native observation limit")


def _hidden() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker consultation unavailable.")


class WorkerConsultationDelivery:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], authority: WorkerInputAuthority, policy: ConsultationDisclosurePolicy | None,
        liveness: ConsultationActivityLiveness, *, timeout_seconds: float, window_seconds: float, max_response_bytes: int,
    ) -> None:
        if (not isfinite(timeout_seconds) or timeout_seconds <= 0 or max_response_bytes <= 0
                or not callable(getattr(liveness, "observe", None))):
            raise ValueError("Consultation delivery requires explicit limits and an authoritative native attempt observer")
        validate_consultation_window(window_seconds)
        self._factory, self._authority, self._policy, self._liveness = factory, authority, policy, liveness
        self._timeout, self._window, self._max_response = timeout_seconds, window_seconds, max_response_bytes

    async def read(self, worker_run_id: UUID, token: str, body: bytes, *, method: str, path: bytes) -> WorkerConsultationResult:
        authorized = await self._authority.authorize_consultation(worker_run_id, token, body, method=method, path=path)
        # Authority has verified the exact bytes and rejected duplicate fields.
        request = ConsultationReadRequest.model_validate_json(body)
        try:
            async with UnitOfWork(self._factory) as uow:
                initial = await self._load(uow.session, authorized, request.coordination_request_id, body)
            grant = await self._additional_grant(initial.binding)
            expires_at = initial.binding.valid_until if grant is None else min(grant.expires_at, initial.binding.valid_until)
            # Require the first observation's timer window to cover the
            # whole local bracket. A late heartbeat could otherwise make a
            # delayed timeout appear active again before the final observation.
            window_id = uuid4()
            window_end = monotonic() + self._window
            try:
                async with timeout(self._window):
                    await self._require_active_attempt(initial.observation, window_id=window_id, minimum_remaining_seconds=self._window)
                    async with UnitOfWork(self._factory) as uow:
                        latest = await self._load(uow.session, authorized, request.coordination_request_id, body)
                        if latest != initial:
                            raise _hidden()
                        if grant is not None and not await self._revalidate(uow.session, grant):
                            raise _hidden()
                        if expires_at <= utc_now():
                            raise _hidden()
                    if monotonic() >= window_end:
                        raise _hidden()
                    await self._require_active_attempt(latest.observation, window_id=window_id, minimum_remaining_seconds=0)
                    if authorized.credential_expires_at <= utc_now():
                        raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
                    # The immutable stored ACL must bracket the final native observation.
                    # Revocation cannot be hidden by issuing another grant for the same digest.
                    async with UnitOfWork(self._factory) as uow:
                        confirmed = await self._load(uow.session, authorized, request.coordination_request_id, body)
                        if confirmed != initial:
                            raise _hidden()
                        if grant is not None and not await self._revalidate(uow.session, grant):
                            raise _hidden()
            except TimeoutError:
                raise _hidden() from None
        except SQLAlchemyError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Consultation authority unavailable.") from None
        if authorized.credential_expires_at <= utc_now():
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        if expires_at <= utc_now() or monotonic() >= window_end:
            raise _hidden()
        return confirmed.binding.result

    async def _additional_grant(self, binding: ConsultationReadBinding) -> ConsultationReadGrant | None:
        if self._policy is None:
            return None
        try:
            async with timeout(self._timeout):
                grant = await self._policy.authorize(binding)
        except Exception:
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Consultation Policy unavailable.") from None
        required_refs = frozenset(ref for finding in binding.result.findings for ref in finding.evidence_refs)
        if (not isinstance(grant, ConsultationReadGrant) or grant.binding != binding
                or grant.allow_projection is not True or not required_refs <= grant.allowed_evidence_refs
                or not isinstance(grant.expires_at, datetime) or grant.expires_at.utcoffset() is None or grant.expires_at <= utc_now()):
            raise _hidden()
        return grant

    async def _revalidate(self, session: AsyncSession, grant: ConsultationReadGrant) -> bool:
        assert self._policy is not None
        try:
            async with timeout(self._timeout):
                return await self._policy.revalidate(session, grant) is True
        except Exception:
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Consultation Policy unavailable.") from None

    async def _require_active_attempt(self, attempt: ConsultationObservation, *, window_id: UUID, minimum_remaining_seconds: float) -> None:
        try:
            active = await self._liveness.observe(attempt, window_id=window_id, minimum_remaining_seconds=minimum_remaining_seconds)
        except Exception:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Consultation Activity status unavailable.") from None
        if active is not True:
            raise _hidden()

    async def _load(
        self, session: AsyncSession, authorized: AuthorizedWorkerResume, request_id: UUID, body: bytes,
    ) -> _ConsultationRead:
        current = await self._authority.lock_resume(
            session, authorized, action=WorkerPlatformAction.READ_CONSULTATION_RESULT, body=body,
        )
        # No previous value can stand in for proof from this invocation, even
        # if the Backend is run against an older migration during rollout.
        await session.execute(_CLEAR_RECEIPTS)
        row = (await session.execute(text("""
            SELECT decision_id,projection_sha256,projection,valid_until FROM platform.read_worker_consultation_projection(
                :assignment,:operation,:run,:evaluation,:grant,:digest,:expires,:request
            )
        """), _authority_params(current.dispatch, current.proof, current.credential_expires_at) | {"request": request_id})).one_or_none()
        if (row is None or not isinstance(row.decision_id, UUID) or not isinstance(row.valid_until, datetime)
                or row.valid_until <= utc_now()):
            raise _hidden()
        proof, acl_id = (await session.execute(text("""
            SELECT NULLIF(current_setting('app.worker_consultation_native_receipt',true),''),
                   NULLIF(current_setting('app.worker_consultation_disclosure_id',true),'')
        """))).one()
        await session.execute(_CLEAR_RECEIPTS)
        if not isinstance(proof, str) or not isinstance(acl_id, str):
            raise _hidden()
        try:
            receipt = ConsultationNativeReceipt.model_validate_json(proof)
            disclosure_id = UUID(acl_id)
            digest = sha256(canonical_json(row.projection).encode()).hexdigest()
            wire = json.dumps(row.projection, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            if digest != row.projection_sha256 or len(wire.encode()) > self._max_response or scan_secrets(wire).found:
                raise ValueError
            result = WorkerConsultationResult.model_validate(row.projection)
        except (ValueError, TypeError, RecursionError):
            raise _hidden() from None
        if result.coordination_request_id != request_id:
            raise _hidden()
        observation = ConsultationObservation(current.dispatch, current.proof.token_digest, receipt)
        binding = ConsultationReadBinding(current, row.decision_id, digest, result, row.valid_until)
        return _ConsultationRead(binding, observation, disclosure_id)
