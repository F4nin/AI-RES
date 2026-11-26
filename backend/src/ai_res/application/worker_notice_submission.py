"""Record validated DOC-088 notices from the exact admitted Worker attempt."""

import hmac
import json
from datetime import datetime
from uuid import UUID

from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from sqlalchemy import text
from sqlalchemy.exc import DataError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.worker_input_authority import (
    AuthorizedWorkerResume,
    WorkerInputAuthority,
    _authority_params,
    _NoticeRequest,
    _reject_non_json_constant,
    submission_key_digests,
)
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.iam.platform_credentials import WorkerPlatformAction
from ai_res.modules.iam.service_tokens import _unique
from ai_res.modules.idempotency.service import IdempotencyKeyRing
from ai_res.modules.worker_coordination.admission import CoordinationLimits
from ai_res.modules.worker_coordination.contracts import request_from_notice
from ai_res.platform.ids import new_id
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import assert_no_sensitive_keys
from ai_res.worker_contracts import ContractViolation, ValidationPoint, WorkerContracts, WorkerNoticeModel

_STORE = text("""
    SELECT outcome,notice_id FROM platform.store_worker_notice_submission(
        :assignment,:operation,:run,:evaluation,:grant,:digest,:expires,CAST(:key_digests AS jsonb),:key_id,:payload,:audit_id
    )
""")
_STORE_COORDINATION = text("""
    SELECT outcome,notice_id FROM platform.store_worker_coordination_notice(
        :assignment,:operation,:run,:evaluation,:grant,:digest,:expires,CAST(:key_digests AS jsonb),:key_id,
        :payload,:proposal,:audit_id,:max_depth,:max_outstanding,:max_request_age,:traceparent,:received_at
    )
""")
_TRACE_CONTEXT = TraceContextTextMapPropagator()


class WorkerNoticeSubmission:
    def __init__(self, factory: async_sessionmaker[AsyncSession], authority: WorkerInputAuthority,
                 contracts: WorkerContracts, keyring: IdempotencyKeyRing, *, coordination_limits: CoordinationLimits | None = None) -> None:
        self._factory, self.authority = factory, authority
        self._contracts, self._keyring = contracts, keyring
        self._coordination_limits = coordination_limits

    async def execute(self, authorized: AuthorizedWorkerResume, body: bytes, *, received_at: datetime) -> UUID:
        dispatch = authorized.dispatch
        statement = _STORE
        params = _authority_params(dispatch, authorized.proof, authorized.credential_expires_at)
        try:
            command = _NoticeRequest.model_validate(json.loads(body.decode("utf-8"), object_pairs_hook=_unique,
                                                              parse_constant=_reject_non_json_constant))
            notice, snapshot = self._contracts.check_snapshot("notice", command.notice, ValidationPoint.RESULT_RECEIPT)
            assert_no_sensitive_keys(snapshot)
            if not isinstance(notice, WorkerNoticeModel) or notice.worker_run_id != dispatch.worker_run_id:
                raise ValueError("Notice subject differs from the admitted Run.")
            if notice.coordination_request is not None:
                proposal = request_from_notice(notice)
                limits = self._coordination_limits
                if limits is None:
                    raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker coordination submissions are unavailable.")
                normalized = proposal.model_dump(mode="json", by_alias=True, exclude_none=True)
                snapshot["coordinationRequest"] = normalized
                _, snapshot = self._contracts.check_snapshot("notice", snapshot, ValidationPoint.RESULT_RECEIPT)
                trace_headers: dict[str, str] = {}
                _TRACE_CONTEXT.inject(trace_headers)
                params.update({"proposal": canonical_json(normalized), "max_depth": limits.max_depth,
                               "max_outstanding": limits.max_outstanding, "max_request_age": limits.max_request_age,
                               "traceparent": trace_headers.get("traceparent"), "received_at": received_at})
                statement = _STORE_COORDINATION
            payload = canonical_json(snapshot)
        except ContractViolation as error:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, f"WorkerNotice rejected: {error.reason.value}") from None
        except (ValueError, RecursionError):
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid WorkerNotice submission.") from None

        key_digests = {
            key_id: {"keyHash": key_hash, "bodyHash": hmac.digest(self._keyring.keys[key_id], b"idem-fp|" + body, "sha256").hex()}
            for key_id, key_hash in submission_key_digests(authorized, self._keyring, command.idempotency_key).items()
        }
        try:
            async with UnitOfWork(self._factory) as uow:
                await self.authority.lock_resume(uow.session, authorized, action=WorkerPlatformAction.STORE_NOTICE, body=body)
                stored = (await uow.session.execute(statement, params | {
                    "key_digests": canonical_json(key_digests), "key_id": self._keyring.active_id,
                    "payload": payload, "audit_id": new_id(),
                })).one()
                if stored.outcome == "KEY_REUSED":
                    raise ProblemError(ErrorCode.IDEMPOTENCY_KEY_REUSED, "The WorkerNotice ID or key was already used.")
                if stored.outcome not in {"STORED", "REPLAYED"} or stored.notice_id != notice.notice_id:
                    raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker notice assignment not found.")
                return notice.notice_id
        except DataError:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "WorkerNotice has an unstorable value.") from None
        except SQLAlchemyError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "WorkerNotice storage is unavailable.") from None
