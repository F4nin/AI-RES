"""Application Service that stores a WorkerResult (S14). The only write path: a Worker never writes `agents.worker_results` itself (api-and-contracts.md).

Order: contract validation at RESULT_RECEIPT (fail-closed) -> the run is re-read from the database under the caller's tenant context (a run of another
tenant is invisible: 404, no existence leak) -> the result must belong to this run, task and the run's Worker role -> immutable insert of the VALIDATED
SNAPSHOT (never the caller's object, which may change between check and write). The role comes from the WorkerDefinition registry row the run points to
(ADR-102), never from the payload's own claim. A run that has not started or is terminal, and a second result for the run, are refused by the database
(triggers of 0004) and reported as STATE_TRANSITION_NOT_ALLOWED; rework is a NEW WorkerRun with its own result (ADR-016)."""
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.db.cas import canonical_json
from ai_res.modules.worker_runs.repository import WorkerRunRepository, WorkerRunRow
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import ContractViolation, ValidationPoint, WorkerContracts
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

_FOREIGN_KEY, _INTEGRITY_TRIGGER = "23503", "23000"  # PostgreSQL SQLSTATEs: foreign_key_violation; integrity_constraint_violation (raised by the 0004 guards)


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkerResultScope:
    """References selected by the Backend for the exact authenticated execution."""

    worker_run_id: UUID
    readiness_evaluation_id: UUID
    evidence: tuple[Mapping[str, Any], ...] = ()
    proposal_targets: frozenset[tuple[str, str, str | None]] = frozenset()
    payload_refs: frozenset[str] = frozenset()
    tool_execution_refs: frozenset[str] = frozenset()

    def permits(self, result: Mapping[str, Any]) -> bool:
        authorized = {canonical_json(dict(ref)) for ref in self.evidence}
        findings = (ref for finding in result["findings"] for ref in finding.get("evidenceRefs", ()))
        if any(canonical_json(ref) not in authorized for ref in (*findings, *result["artifactRefs"])):
            return False
        for proposal in result["proposedChanges"]:
            target = (proposal["targetObjectType"], proposal["targetObjectId"], proposal.get("expectedVersionId"))
            if target not in self.proposal_targets:
                return False
            payload_ref = proposal.get("payloadRef")
            if payload_ref is not None and payload_ref not in self.payload_refs:
                return False
        return all(ref in self.tool_execution_refs for ref in result.get("toolExecutionRefs", ()))


def _violation_problem(violation: ContractViolation) -> ProblemError:
    return ProblemError(ErrorCode.VALIDATION_ERROR, f"WorkerResult rejected: {violation.reason.value}",
                        errors=[{"field": e.split(":")[0], "code": violation.reason.value} for e in violation.errors] or None)


async def store_worker_result(session: AsyncSession, contracts: WorkerContracts, run: WorkerRunRow, payload: Mapping[str, Any], *,
                              created_by: UUID | None = None, output_contracts: WorkerOutputContracts | None = None,
                              admitted_scope: WorkerResultScope | None = None) -> UUID:
    """`run` only names the target: its identity is re-read from the database, and a different organization/project/task in `run` is refused."""
    try:
        model, snapshot = contracts.check_snapshot("result", payload, ValidationPoint.RESULT_RECEIPT)
    except ContractViolation as violation:
        raise _violation_problem(violation) from None
    found = (await session.execute(
        text("SELECT r.organization_id, r.project_id, r.task_id, d.worker_role, r.output_contract_version AS run_contract_version, "
             "e.output_contract_hash, v.id AS definition_version, v.output_contract_version, v.output_schema_id, v.output_schema_version, "
             "l.worker_run_id IS NOT NULL AS legacy_start, r.started_with_readiness_evaluation_id "
             "FROM agents.worker_runs r "
             "JOIN agents.worker_definition_versions v ON v.id = r.worker_definition_version_id "
             "JOIN agents.worker_definitions d ON d.id = v.worker_definition_id "
             "LEFT JOIN execution.readiness_evaluations e ON e.id = r.started_with_readiness_evaluation_id AND e.worker_run_id = r.id "
             "LEFT JOIN execution.legacy_worker_run_starts l ON l.worker_run_id=r.id AND l.evaluation_id=e.id "
             "WHERE r.id = :id"), {"id": run.id})).one_or_none()
    if found is None or (found.organization_id, found.project_id) != (run.organization_id, run.project_id):
        raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "WorkerRun not found")
    if model.worker_run_id != run.id or model.task_id != found.task_id or model.worker_role != found.worker_role:
        raise ProblemError(ErrorCode.VALIDATION_ERROR, "WorkerResult does not belong to this WorkerRun, task or Worker role")
    if not found.legacy_start:
        if found.output_contract_hash is None:
            raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The WorkerRun has no admitted result contract")
        binding = OutputContractRef(found.definition_version, found.output_contract_version, found.output_schema_id, found.output_schema_version)
        if (output_contracts is None or found.run_contract_version != found.output_contract_version
                or not output_contracts.accepts(binding, bytes(found.output_contract_hash), snapshot)):
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "WorkerResult does not satisfy the output contract bound by Readiness Gate")
        if (admitted_scope is None or admitted_scope.worker_run_id != run.id
                or admitted_scope.readiness_evaluation_id != found.started_with_readiness_evaluation_id or not admitted_scope.permits(snapshot)):
            raise ProblemError(ErrorCode.ACCESS_DENIED, "WorkerResult references are outside its admitted scope")
    try:
        async with session.begin_nested():  # the savepoint keeps the caller's transaction usable after a refused insert
            return await WorkerRunRepository(session)._store_validated_result(run, model.contract_version, snapshot, created_by)
    except DataError:
        raise ProblemError(ErrorCode.VALIDATION_ERROR, "WorkerResult rejected: not storable") from None  # the database refused a value; never echo it
    except IntegrityError as error:
        code = getattr(error.orig, "sqlstate", None)
        if code == _FOREIGN_KEY:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "WorkerRun not found") from None
        if code in {"23505", _INTEGRITY_TRIGGER}:
            raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED,
                               "a WorkerResult cannot be stored: the run has not started, is terminal or already has one (rework = a new WorkerRun)") from None
        raise
