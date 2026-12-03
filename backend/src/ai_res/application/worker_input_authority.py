"""Resolve signed DOC-088 entry authority under the Worker Backend role."""

import hmac
import json
from dataclasses import dataclass, replace
from datetime import datetime
from hashlib import sha256
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError
from pydantic.alias_generators import to_camel
from sqlalchemy import Row, TextClause, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.readiness_dispatch import DispatchLease, WorkerStartProof
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.iam.platform_credentials import (
    WORKER_CHECKPOINT_ACTIONS,
    PlatformCredentialVerifier,
    VerifiedWorkerAttemptCredential,
    WorkerPlatformAction,
    WorkerPlatformRequest,
)
from ai_res.modules.iam.platform_nonces import PlatformRequestNonceStore
from ai_res.modules.iam.service_tokens import _unique
from ai_res.modules.idempotency.service import IdempotencyKeyRing
from ai_res.modules.readiness.snapshot import GateSnapshot
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import Effect, PolicyDecisionPort, PolicyRequest, decide_or_fail
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import ContractViolation, ValidationPoint, WorkerContracts


class _ScopedInput(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")

    assignment_id: UUID
    operation_id: UUID
    readiness_evaluation_id: UUID
    run_grant_id: UUID


class _CheckpointScope(_ScopedInput):
    # The broker validates the action-specific payload. Authority consumes only
    # these shared signed refs and binds the raw body to the later effect.
    model_config = ConfigDict(extra="ignore")


class _SubmissionRequest(_ScopedInput):
    idempotency_key: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=128)]


class _ResultRequest(_SubmissionRequest):
    # The submission service validates the canonical result against the
    # admitted Output Contract and evidence scope after verifying this body.
    result: dict[str, Any]


class _NoticeRequest(_SubmissionRequest):
    notice: dict[str, Any]


class ConsultationReadRequest(_ScopedInput):
    coordination_request_id: UUID


_SUBMISSION_MODELS: dict[WorkerPlatformAction, type[_ScopedInput]] = {
    WorkerPlatformAction.STORE_NOTICE: _NoticeRequest, WorkerPlatformAction.STORE_RESULT: _ResultRequest,
    WorkerPlatformAction.READ_CONSULTATION_RESULT: ConsultationReadRequest,
    WorkerPlatformAction.CALL_MODEL: _ScopedInput,
}
_POST_START_ACTIONS = WORKER_CHECKPOINT_ACTIONS | _SUBMISSION_MODELS.keys()
_SCOPED_RESUME_ACTIONS = WORKER_CHECKPOINT_ACTIONS | {WorkerPlatformAction.CALL_MODEL}


@dataclass(frozen=True, slots=True)
class _PolicyFacts:
    task_id: UUID
    definition_version_id: UUID
    context_version_id: UUID
    grant_scope_hash: str
    policy_version: str


@dataclass(frozen=True, slots=True, repr=False)
class _PolicyBinding:
    dispatch: WorkerDispatch
    proof: WorkerStartProof
    facts: _PolicyFacts
    credential_expires_at: datetime
    action: WorkerPlatformAction
    body_hash: bytes


@dataclass(frozen=True, slots=True, repr=False)
class AuthorizedWorkerInputAttempt:
    organization_id: UUID
    project_id: UUID
    correlation_id: UUID
    dispatch: WorkerDispatch
    proof: WorkerStartProof
    credential_expires_at: datetime
    policy: _PolicyBinding

    @property
    def action(self) -> WorkerPlatformAction:
        return self.policy.action

    @property
    def policy_version(self) -> str:
        return self.policy.facts.policy_version

    @property
    def grant_scope_hash(self) -> str:
        return self.policy.facts.grant_scope_hash


@dataclass(frozen=True, slots=True, repr=False)
class AuthorizedWorkerFirstInput(AuthorizedWorkerInputAttempt):
    lease: DispatchLease

    def matches_gate(self, snapshot: GateSnapshot) -> bool:
        grant = snapshot.worker_grant
        return (
            self.action is WorkerPlatformAction.READ_INPUT
            and (self.dispatch, self.proof) == (self.policy.dispatch, self.policy.proof)
            and self.credential_expires_at <= self.policy.credential_expires_at
            and grant is not None
            and (grant.id, grant.scope_hash) == (self.dispatch.run_grant_id, self.grant_scope_hash)
            and (snapshot.organization_id, snapshot.project_id, snapshot.operation_id, snapshot.worker_run_id)
            == (self.organization_id, self.project_id, self.dispatch.operation_id, self.dispatch.worker_run_id)
            and (snapshot.task.task_id, snapshot.definition_version_id, snapshot.task.context_package_version_id,
                 snapshot.policy_engine_version)
            == (self.policy.facts.task_id, self.policy.facts.definition_version_id, self.policy.facts.context_version_id,
                self.policy_version)
        )


@dataclass(frozen=True, slots=True, repr=False)
class AuthorizedWorkerResume(AuthorizedWorkerInputAttempt):
    existing_result_id: UUID | None


@dataclass(frozen=True, slots=True, repr=False)
class WorkerInputGrant:
    model_profile_ref: str
    classification: str
    egress_policy: str
    budget_profile_version: str
    valid_until: datetime


@dataclass(frozen=True, slots=True, repr=False)
class AdmittedWorkerEnvelope:
    envelope: dict[str, Any]
    existing_result_id: UUID | None


@dataclass(frozen=True, slots=True, repr=False)
class AdmittedModelEnvelope:
    envelope: dict[str, Any]
    existing_result_id: UUID | None
    grant: WorkerInputGrant


@dataclass(frozen=True, slots=True)
class WorkerInputModelBinding:
    profile_id: UUID
    profile_version: int
    max_output_tokens: int
    timeout_seconds: float


def _not_found() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker input assignment not found.")


def _reject_non_json_constant(_: str) -> None:
    raise ValueError("Non-JSON numeric literal.")


def _authority_params(dispatch: WorkerDispatch, proof: WorkerStartProof, expires_at: datetime) -> dict[str, Any]:
    return {"assignment": dispatch.assignment_id, "operation": dispatch.operation_id, "run": dispatch.worker_run_id,
            "evaluation": dispatch.readiness_evaluation_id, "grant": dispatch.run_grant_id,
            "digest": proof.token_digest, "expires": expires_at}


def submission_key_digests(authorized: AuthorizedWorkerResume, keyring: IdempotencyKeyRing, key: str) -> dict[str, str]:
    dispatch = authorized.dispatch
    scope = canonical_json({
        "org": str(authorized.organization_id), "project": str(authorized.project_id), "scopeType": "WORKER_RUN",
        "scopeId": str(dispatch.worker_run_id), "readinessEvaluationId": str(dispatch.readiness_evaluation_id),
        "command": authorized.action.value, "key": key,
    }).encode()
    return {key_id: hmac.digest(secret, b"idem-key|" + scope, "sha256").hex() for key_id, secret in keyring.keys.items()}


_POLICY_FACTS = text("""
        SELECT task_id,definition_version_id,context_version_id,grant_scope_hash,policy_version
        FROM platform.resolve_worker_input_policy_facts(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires,:first_input)
""")
_LOCKED_POLICY_FACTS = text("""
        SELECT task_id,definition_version_id,context_version_id,grant_scope_hash,policy_version
        FROM platform.lock_worker_input_resources(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires,:first_input)
""")


_CHECKPOINT_RESUME = text("""
    SELECT organization_id,project_id,correlation_id,result_id
    FROM platform.resolve_worker_input_resume(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires,:action)
""")
_LOCKED_CHECKPOINT_RESUME = text("""
    SELECT organization_id,project_id,correlation_id,result_id
    FROM platform.lock_worker_input_resume(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires,:action)
""")
_CHECKPOINT_POLICY_FACTS = text("""
    SELECT task_id,definition_version_id,context_version_id,grant_scope_hash,policy_version
    FROM platform.resolve_worker_input_policy_facts(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires,:first_input,:action)
""")
_LOCKED_CHECKPOINT_POLICY_FACTS = text("""
    SELECT task_id,definition_version_id,context_version_id,grant_scope_hash,policy_version
    FROM platform.lock_worker_input_resources(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires,:first_input,:action)
""")


async def _policy_facts(
    session: AsyncSession, params: dict[str, Any], *, first_input: bool, lock_resources: bool = False,
) -> _PolicyFacts | None:
    if "action" in params:
        query = _LOCKED_CHECKPOINT_POLICY_FACTS if lock_resources else _CHECKPOINT_POLICY_FACTS
    else:
        query = _LOCKED_POLICY_FACTS if lock_resources else _POLICY_FACTS
    row = (await session.execute(query, params | {"first_input": first_input})).one_or_none()
    return _PolicyFacts(*row) if row is not None else None


async def _post_start_action_allowed(session: AsyncSession, params: dict[str, Any], action: WorkerPlatformAction) -> bool:
    if action is WorkerPlatformAction.READ_CONSULTATION_RESULT:
        # The scoped projection function checks the current grant action under the resume lock.
        return True
    if action is WorkerPlatformAction.STORE_RESULT:
        return await session.scalar(text("""
            SELECT platform.matches_worker_result_action(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires)
        """), params) is True
    if action is WorkerPlatformAction.STORE_NOTICE:
        return await session.scalar(text("""
            SELECT platform.matches_worker_notice_action(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires)
        """), params) is True
    # The action-specific resume binding already checks its exact grant scope.
    return action in _SCOPED_RESUME_ACTIONS


class WorkerInputAuthority:
    def __init__(self, factory: async_sessionmaker[AsyncSession], verifier: PlatformCredentialVerifier,
                 policy: PolicyDecisionPort, *, policy_timeout_seconds: float) -> None:
        self._factory, self._verifier = factory, verifier
        self._nonces = PlatformRequestNonceStore(factory)
        self._policy, self._policy_timeout = policy, policy_timeout_seconds

    async def lock_first(self, session: AsyncSession, authorized: AuthorizedWorkerFirstInput) -> AuthorizedWorkerFirstInput:
        """Fence the scheduled attempt and lease in the UoW before final readiness checks."""
        if authorized.action is not WorkerPlatformAction.READ_INPUT:
            raise _not_found()
        binding = await self._lock_binding(session, authorized, text("""
            SELECT organization_id,project_id,correlation_id,lease_id,lease_expires_at
            FROM platform.lock_worker_input_first(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires)
        """))
        dispatch = authorized.dispatch
        lease = DispatchLease(binding.lease_id, dispatch.worker_run_id, dispatch.readiness_evaluation_id, binding.lease_expires_at)
        if lease != authorized.lease:
            raise _not_found()
        return authorized

    async def lock_resume(
        self, session: AsyncSession, authorized: AuthorizedWorkerResume, *,
        action: WorkerPlatformAction = WorkerPlatformAction.READ_INPUT, body: bytes | None = None,
    ) -> AuthorizedWorkerResume:
        """Refresh a resume under locks retained by the caller's short Worker Backend UoW."""
        if authorized.action is not action or action not in _POST_START_ACTIONS | {WorkerPlatformAction.READ_INPUT}:
            raise _not_found()
        if action in _POST_START_ACTIONS and (body is None or sha256(body).digest() != authorized.policy.body_hash):
            raise _not_found()
        query = _LOCKED_CHECKPOINT_RESUME if action in _SCOPED_RESUME_ACTIONS else text("""
            SELECT organization_id,project_id,correlation_id,result_id
            FROM platform.lock_worker_input_resume(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires)
        """)
        binding = await self._lock_binding(session, authorized, query)
        return replace(authorized, existing_result_id=binding.result_id)

    @staticmethod
    async def _lock_binding(session: AsyncSession, authorized: AuthorizedWorkerInputAttempt, query: TextClause) -> Row[Any]:
        dispatch = authorized.dispatch
        policy = authorized.policy
        if authorized.credential_expires_at > policy.credential_expires_at:
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        if (dispatch, authorized.proof) != (policy.dispatch, policy.proof):
            raise _not_found()
        params = _authority_params(dispatch, authorized.proof, authorized.credential_expires_at)
        if policy.action in _SCOPED_RESUME_ACTIONS:
            params["action"] = policy.action.value
        try:
            binding = (await session.execute(query, params)).one_or_none()
            facts = None if binding is None else await _policy_facts(
                session, params, first_input=isinstance(authorized, AuthorizedWorkerFirstInput), lock_resources=True,
            )
            if facts is not None and policy.action in _POST_START_ACTIONS and not await _post_start_action_allowed(session, params, policy.action):
                facts = None
        except SQLAlchemyError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker authorization unavailable.") from None
        if authorized.credential_expires_at <= utc_now():
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        if binding is None or (binding.organization_id, binding.project_id, binding.correlation_id) != (
            authorized.organization_id, authorized.project_id, authorized.correlation_id,
        ) or facts != policy.facts:
            raise _not_found()
        return binding

    async def authorize(
        self, worker_run_id: UUID, token: str, body: bytes, *, method: str, path: bytes, query: bytes,
    ) -> AuthorizedWorkerFirstInput | AuthorizedWorkerResume:
        """Resolve metadata before the Backend revalidates authority and reads input."""
        request = WorkerPlatformRequest(WorkerPlatformAction.READ_INPUT, worker_run_id, body)
        return await self._authorize(request, token, method=method, path=path, query=query)

    async def resume_first(self, first: AuthorizedWorkerFirstInput) -> AuthorizedWorkerResume:
        """Recheck the same signed attempt after a committed domain start."""
        resume = AuthorizedWorkerResume(
            first.organization_id, first.project_id, first.correlation_id, first.dispatch, first.proof,
            first.credential_expires_at, first.policy, None,
        )
        async with UnitOfWork(self._factory) as uow:
            return await self.lock_resume(uow.session, resume)

    async def read_authorized_worker_envelope(
        self, authorized: AuthorizedWorkerResume, *, contracts: WorkerContracts,
    ) -> AdmittedWorkerEnvelope:
        """Replay exact admitted ordinary input under the current signed Activity and grant."""
        try:
            async with UnitOfWork(self._factory) as uow:
                locked = await self.lock_resume(uow.session, authorized)
                params = _authority_params(locked.dispatch, locked.proof, locked.credential_expires_at)
                stored = (await uow.session.execute(text("""
                    SELECT envelope,result_id FROM platform.read_admitted_worker_input(
                        :assignment,:operation,:run,:evaluation,:grant,:digest,:expires
                    )
                """), params)).one_or_none()
                if stored is None or stored.result_id != locked.existing_result_id:
                    raise _not_found()
                _, envelope = contracts.check_snapshot("envelope", stored.envelope, ValidationPoint.PRE_EXECUTION)
        except (SQLAlchemyError, ContractViolation, ValidationError):
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker input unavailable.") from None
        if authorized.credential_expires_at <= utc_now():
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        return AdmittedWorkerEnvelope(envelope, stored.result_id)

    async def read_qa_envelope(
        self, worker_run_id: UUID, token: str, body: bytes, *, method: str, path: bytes, query: bytes,
        contracts: WorkerContracts,
    ) -> AdmittedModelEnvelope:
        """Read committed blind-first input after authorizing this exact Activity request."""
        authorized = await self.authorize(worker_run_id, token, body, method=method, path=path, query=query)
        if not isinstance(authorized, AuthorizedWorkerResume):
            raise _not_found()
        return await self.read_authorized_qa_envelope(authorized, contracts=contracts)

    async def read_authorized_qa_envelope(
        self, authorized: AuthorizedWorkerResume, *, contracts: WorkerContracts, model: WorkerInputModelBinding | None = None,
        model_call_body: bytes | None = None,
    ) -> AdmittedModelEnvelope:
        """Refresh the binding for the exact independent QA input."""
        admitted = await self._read_model_envelope(authorized, contracts=contracts, model=model, model_call_body=model_call_body)
        if admitted is None:
            raise _not_found()
        return admitted

    async def read_authorized_primary_envelope(
        self, authorized: AuthorizedWorkerResume, *, contracts: WorkerContracts, model: WorkerInputModelBinding | None = None,
        model_call_body: bytes | None = None,
    ) -> AdmittedModelEnvelope | None:
        """Read the exact committed primary input if one exists for this authorized attempt."""
        return await self._read_model_envelope(
            authorized, contracts=contracts, model=model, primary=True, model_call_body=model_call_body,
        )

    async def _read_model_envelope(
        self, authorized: AuthorizedWorkerResume, *, contracts: WorkerContracts, model: WorkerInputModelBinding | None, primary: bool = False,
        model_call_body: bytes | None = None,
    ) -> AdmittedModelEnvelope | None:
        try:
            async with UnitOfWork(self._factory) as uow:
                action = WorkerPlatformAction.READ_INPUT if model_call_body is None else WorkerPlatformAction.CALL_MODEL
                locked = await self.lock_resume(uow.session, authorized, action=action, body=model_call_body)
                params = _authority_params(locked.dispatch, locked.proof, locked.credential_expires_at)
                query = text("""
                    SELECT envelope,result_id,model_profile_ref,classification,egress_policy,budget_profile_version,grant_scope_hash,valid_until
                    FROM platform.read_worker_qa_delivery(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires)
                """)
                if primary:
                    query = text("""
                        SELECT envelope,result_id,model_profile_ref,classification,egress_policy,budget_profile_version,grant_scope_hash,valid_until
                        FROM platform.read_worker_primary_delivery(
                            :assignment,:operation,:run,:evaluation,:grant,:digest,:expires,:profile,:version,:output_limit,:timeout
                        )
                    """)
                    params.update(profile=None, version=None, output_limit=None, timeout=None)
                elif model is not None:
                    query = text("""
                        SELECT envelope,result_id,model_profile_ref,classification,egress_policy,budget_profile_version,grant_scope_hash,valid_until
                        FROM platform.read_worker_qa_model_delivery(
                            :assignment,:operation,:run,:evaluation,:grant,:digest,:expires,:profile,:version,:output_limit,:timeout
                        )
                    """)
                if model is not None:
                    params.update(profile=model.profile_id, version=model.profile_version,
                                  output_limit=model.max_output_tokens, timeout=model.timeout_seconds)
                stored = (await uow.session.execute(query, params)).one_or_none()
                if stored is None:
                    if authorized.credential_expires_at <= utc_now():
                        raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
                    return None
                if (stored.result_id, stored.grant_scope_hash) != (locked.existing_result_id, locked.grant_scope_hash):
                    raise _not_found()
                _, envelope = contracts.check_snapshot("envelope", stored.envelope, ValidationPoint.PRE_EXECUTION)
                grant = WorkerInputGrant(stored.model_profile_ref, stored.classification, stored.egress_policy,
                                         stored.budget_profile_version, stored.valid_until)
        except (SQLAlchemyError, ContractViolation, ValidationError):
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker input unavailable.") from None
        if authorized.credential_expires_at <= utc_now():
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        return AdmittedModelEnvelope(envelope, locked.existing_result_id, grant)

    async def authorize_checkpoint(
        self, action: WorkerPlatformAction, worker_run_id: UUID, token: str, body: bytes, *, method: str, path: bytes, query: bytes,
    ) -> AuthorizedWorkerResume:
        """Authorize one exact checkpoint command on an already-started Run."""
        if not isinstance(action, WorkerPlatformAction) or action not in WORKER_CHECKPOINT_ACTIONS:
            raise _not_found()
        request = WorkerPlatformRequest(action, worker_run_id, body)
        return await self._authorize_post_start(request, token, method=method, path=path, query=query)

    async def authorize_result(
        self, worker_run_id: UUID, token: str, body: bytes, *, method: str, path: bytes, query: bytes,
    ) -> AuthorizedWorkerResume:
        """Resolve an exact signed STORE_RESULT request for a started WorkerRun."""
        request = WorkerPlatformRequest(WorkerPlatformAction.STORE_RESULT, worker_run_id, body)
        return await self._authorize_post_start(request, token, method=method, path=path, query=query)

    async def authorize_model_call(
        self, worker_run_id: UUID, token: str, body: bytes, *, method: str, path: bytes,
    ) -> AuthorizedWorkerResume:
        request = WorkerPlatformRequest(WorkerPlatformAction.CALL_MODEL, worker_run_id, body)
        return await self._authorize_post_start(request, token, method=method, path=path, query=b"")

    async def lock_model_call_receipt(self, authorized: AuthorizedWorkerResume, body: bytes) -> str:
        """Return the native issuance metadata for this exact signed command."""
        try:
            async with UnitOfWork(self._factory) as uow:
                await uow.session.execute(text("SELECT set_config('app.worker_model_native_receipt','',true)"))
                current = await self.lock_resume(uow.session, authorized, action=WorkerPlatformAction.CALL_MODEL, body=body)
                receipt = await uow.session.scalar(text("SELECT NULLIF(current_setting('app.worker_model_native_receipt',true),'')"))
                await uow.session.execute(text("SELECT set_config('app.worker_model_native_receipt','',true)"))
                if current.existing_result_id is not None or not isinstance(receipt, str):
                    raise _not_found()
                return receipt
        except SQLAlchemyError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker authorization unavailable.") from None

    async def authorize_notice(
        self, worker_run_id: UUID, token: str, body: bytes, *, method: str, path: bytes, query: bytes,
    ) -> AuthorizedWorkerResume:
        """Resolve an exact signed STORE_NOTICE request for a started WorkerRun."""
        request = WorkerPlatformRequest(WorkerPlatformAction.STORE_NOTICE, worker_run_id, body)
        return await self._authorize_post_start(request, token, method=method, path=path, query=query)

    async def authorize_consultation(
        self, worker_run_id: UUID, token: str, body: bytes, *, method: str, path: bytes,
    ) -> AuthorizedWorkerResume:
        request = WorkerPlatformRequest(WorkerPlatformAction.READ_CONSULTATION_RESULT, worker_run_id, body)
        return await self._authorize_post_start(request, token, method=method, path=path, query=b"")

    async def _authorize_post_start(
        self, request: WorkerPlatformRequest, token: str, *, method: str, path: bytes, query: bytes,
    ) -> AuthorizedWorkerResume:
        authorized = await self._authorize(request, token, method=method, path=path, query=query)
        if not isinstance(authorized, AuthorizedWorkerResume):
            raise _not_found()
        return authorized

    async def _authorize(
        self, request: WorkerPlatformRequest, token: str, *, method: str, path: bytes, query: bytes,
    ) -> AuthorizedWorkerFirstInput | AuthorizedWorkerResume:
        post_start = request.action in _POST_START_ACTIONS
        worker_run_id = request.worker_run_id
        credential = self._verifier.verify_worker(
            token, request, received_method=method, received_path=path, received_query=query, require_attempt=post_start,
        )
        if not isinstance(credential, VerifiedWorkerAttemptCredential):
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        try:
            fallback = _CheckpointScope if post_start else _ScopedInput
            scope_model = _SUBMISSION_MODELS.get(request.action, fallback)
            scope = scope_model.model_validate(json.loads(
                request.body.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_reject_non_json_constant,
            ))
        except (ValueError, RecursionError):
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid Worker input request.") from None
        if scope.assignment_id != credential.assignment_id:
            raise _not_found()

        dispatch = WorkerDispatch(scope.operation_id, worker_run_id, credential.assignment_id, scope.readiness_evaluation_id, scope.run_grant_id)
        proof = WorkerStartProof(credential.assignment_id, credential.task_token_digest)
        params = _authority_params(dispatch, proof, credential.expires_at)
        if request.action in _SCOPED_RESUME_ACTIONS:
            params["action"] = request.action.value
        try:
            if not await self._nonces.consume(credential):
                raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
            async with UnitOfWork(self._factory) as uow:
                binding = (await uow.session.execute(text("""
                    SELECT organization_id,project_id,correlation_id,lease_id,lease_expires_at
                    FROM platform.resolve_worker_input_attempt(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires)
                """), params)).one_or_none() if not post_start else None
                resume_query = _CHECKPOINT_RESUME if request.action in _SCOPED_RESUME_ACTIONS else text("""
                    SELECT organization_id,project_id,correlation_id,result_id
                    FROM platform.resolve_worker_input_resume(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires)
                """)
                resumed = None if binding is not None else (await uow.session.execute(resume_query, params)).one_or_none()
                if post_start and resumed is not None and not await _post_start_action_allowed(uow.session, params, request.action):
                    resumed = None
                candidate = binding if binding is not None else resumed
                facts = None if candidate is None else await _policy_facts(uow.session, params, first_input=binding is not None)
        except SQLAlchemyError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker authorization unavailable.") from None
        if credential.expires_at <= utc_now():
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        if candidate is None or facts is None:
            raise _not_found()

        # Policy runs after the database transaction closes. The caller must
        # recheck this binding under the Worker UoW's locks before any effect.
        policy_request = PolicyRequest(
            actor_id=str(worker_run_id), action=request.action, resource_type="WORKER_RUN", resource_id=str(worker_run_id),
            organization_id=str(candidate.organization_id), project_id=str(candidate.project_id),
            attributes={
                "actor_type": "WORKER_RUN", "service": credential.issuer, "operation_id": str(dispatch.operation_id),
                "assignment_id": str(dispatch.assignment_id), "readiness_evaluation_id": str(dispatch.readiness_evaluation_id),
                "grant_id": str(dispatch.run_grant_id), "grant_scope_hash": facts.grant_scope_hash, "task_id": str(facts.task_id),
                "definition_version_id": str(facts.definition_version_id), "context_package_version_id": str(facts.context_version_id),
            },
        )
        try:
            decision = await decide_or_fail(self._policy, policy_request, timeout_seconds=self._policy_timeout)
        except ProblemError as error:
            if error.code in {ErrorCode.ACCESS_DENIED, ErrorCode.RESOURCE_NOT_FOUND}:
                raise _not_found() from None
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Policy decision unavailable.") from None
        if credential.expires_at <= utc_now():
            raise ProblemError(ErrorCode.AUTHENTICATION_REQUIRED, "Authentication required.")
        if decision.effect is not Effect.ALLOW or decision.policy_version != facts.policy_version:
            raise _not_found()
        policy = _PolicyBinding(dispatch, proof, facts, credential.expires_at, request.action, sha256(request.body).digest())
        if binding is not None:
            lease = DispatchLease(binding.lease_id, worker_run_id, scope.readiness_evaluation_id, binding.lease_expires_at)
            return AuthorizedWorkerFirstInput(
                binding.organization_id, binding.project_id, binding.correlation_id, dispatch, proof, credential.expires_at, policy, lease,
            )
        if resumed is not None:
            return AuthorizedWorkerResume(
                resumed.organization_id, resumed.project_id, resumed.correlation_id, dispatch, proof, credential.expires_at, policy, resumed.result_id,
            )
        raise _not_found()
