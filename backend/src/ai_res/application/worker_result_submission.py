"""Receive DOC-088 results under the authority of one issued Worker attempt."""

import json
from hashlib import sha256
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.worker_input_authority import (
    AuthorizedWorkerResume,
    WorkerInputAuthority,
    _reject_non_json_constant,
    _ResultRequest,
    submission_key_digests,
)
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.iam.platform_credentials import WorkerPlatformAction
from ai_res.modules.iam.service_tokens import _unique
from ai_res.modules.idempotency.service import IdempotencyKeyRing
from ai_res.modules.worker_runs.results import WorkerResultScope
from ai_res.platform.ids import new_id
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import assert_no_sensitive_keys
from ai_res.worker_contracts import ContractViolation, ValidationPoint, WorkerContracts
from ai_res.worker_contracts.models import WorkerResultModel
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

_SCOPE = text("""
    SELECT task_id,worker_role,definition_version_id,output_contract_version,output_schema_id,output_schema_version,
           output_contract_hash,evidence
    FROM platform.resolve_worker_result_submission(:assignment,:operation,:run,:evaluation,:grant,:digest,:expires)
""")
_STORE = text("""
    SELECT outcome,result_id FROM platform.store_worker_result_submission(
        :assignment,:operation,:run,:evaluation,:grant,:digest,:expires,:body_hash,CAST(:key_digests AS jsonb),:key_id,:payload,
        :result_id,:audit_id,:event_id,:outbox_id
    )
""")


def _not_found() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker result assignment not found.")


class WorkerResultSubmission:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], authority: WorkerInputAuthority,
        contracts: WorkerContracts, output_contracts: WorkerOutputContracts, keyring: IdempotencyKeyRing,
    ) -> None:
        self._factory, self.authority = factory, authority
        self._contracts, self._output_contracts = contracts, output_contracts
        self._keyring = keyring

    async def execute(self, authorized: AuthorizedWorkerResume, raw_body: bytes) -> UUID:
        """Store a validated snapshot once, or replay an identical live authorized submission."""
        try:
            raw_text = raw_body.decode("utf-8")
            command = _ResultRequest.model_validate(json.loads(raw_text, object_pairs_hook=_unique, parse_constant=_reject_non_json_constant))
            model, snapshot = self._contracts.check_snapshot("result", command.result, ValidationPoint.RESULT_RECEIPT)
            assert_no_sensitive_keys(snapshot)
            payload = canonical_json(snapshot)
        except ContractViolation as error:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, f"WorkerResult rejected: {error.reason.value}") from None
        except (ValueError, RecursionError):
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "Invalid WorkerResult submission.") from None

        dispatch = authorized.dispatch
        if (command.assignment_id, command.operation_id, command.readiness_evaluation_id, command.run_grant_id) != (
            dispatch.assignment_id, dispatch.operation_id, dispatch.readiness_evaluation_id, dispatch.run_grant_id,
        ):
            raise _not_found()
        params = {"assignment": dispatch.assignment_id, "operation": dispatch.operation_id, "run": dispatch.worker_run_id,
                  "evaluation": dispatch.readiness_evaluation_id, "grant": dispatch.run_grant_id,
                  "digest": authorized.proof.token_digest, "expires": authorized.credential_expires_at}
        key_digests = submission_key_digests(authorized, self._keyring, command.idempotency_key)
        try:
            async with UnitOfWork(self._factory) as uow:
                await self.authority.lock_resume(uow.session, authorized, action=WorkerPlatformAction.STORE_RESULT, body=raw_body)
                facts = (await uow.session.execute(_SCOPE, params)).one_or_none()
                if facts is None:
                    raise _not_found()
                if not isinstance(model, WorkerResultModel) or (model.worker_run_id, model.task_id, model.worker_role, model.contract_version) != (
                    dispatch.worker_run_id, facts.task_id, facts.worker_role, facts.output_contract_version,
                ):
                    raise ProblemError(ErrorCode.VALIDATION_ERROR, "WorkerResult does not match the admitted Run, task, role and contract.")
                binding = OutputContractRef(facts.definition_version_id, facts.output_contract_version, facts.output_schema_id, facts.output_schema_version)
                if not self._output_contracts.accepts(binding, bytes(facts.output_contract_hash), snapshot):
                    raise ProblemError(ErrorCode.VALIDATION_ERROR, "WorkerResult does not satisfy its Gate-bound output contract.")
                scope = WorkerResultScope(worker_run_id=dispatch.worker_run_id, readiness_evaluation_id=dispatch.readiness_evaluation_id,
                                          evidence=tuple(facts.evidence))
                if not scope.permits(snapshot):
                    raise ProblemError(ErrorCode.ACCESS_DENIED, "WorkerResult references are outside its admitted scope.")
                stored = (await uow.session.execute(_STORE, params | {
                    "body_hash": sha256(raw_body).digest(), "key_digests": canonical_json(key_digests), "key_id": self._keyring.active_id,
                    "payload": payload, "result_id": new_id(), "audit_id": new_id(), "event_id": new_id(), "outbox_id": new_id(),
                })).one()
                if stored.outcome == "KEY_REUSED":
                    raise ProblemError(ErrorCode.IDEMPOTENCY_KEY_REUSED, "The WorkerResult key was reused with a different request.")
                if stored.outcome == "ALREADY_STORED":
                    raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "A WorkerResult is already stored for this Run.")
                if stored.outcome not in {"STORED", "REPLAYED"} or not isinstance(stored.result_id, UUID):
                    raise _not_found()
                return stored.result_id
        except DataError:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "WorkerResult has an unstorable value.") from None
        except SQLAlchemyError as error:
            if isinstance(error, IntegrityError) and getattr(getattr(error.orig, "diag", None), "constraint_name", None) == (
                "worker_result_submission_transition"
            ):
                raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The WorkerRun cannot submit its result in the current state.") from None
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "WorkerResult storage is unavailable.") from None
