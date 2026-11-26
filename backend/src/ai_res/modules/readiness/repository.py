# ruff: noqa: E501  -- SQL statements stay on one line per clause for review
"""Immutable ReadinessEvaluation + check results (ADR-052). Both are written in ONE call/transaction; the database refuses later additions and any update.
`GateResult` is only an API projection over this table (ADR-023): there is no second table."""
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.db.cas import canonical_json
from ai_res.modules.events.aggregate_events import AggregateKind, EventSpec, append_event
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.readiness.gate import CheckCode, CheckResult, Verdict, assess_readiness
from ai_res.modules.readiness.snapshot import (
    GateSnapshot,
    ManagerAssessment,
    SemanticOutcome,
    SnapshotEvaluation,
    evaluate_snapshot,
    read_ready_snapshot,
    ready_snapshot_document,
)
from ai_res.platform.clock import require_utc, utc_now
from ai_res.platform.ids import new_id
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import assert_no_sensitive_keys


@dataclass(frozen=True)
class NewCheck:
    check_code: str
    result: str
    severity: str
    reason_code: str | None = None
    evidence_refs: Sequence[Any] = ()
    details: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class NewEvaluation:
    worker_run_id: UUID
    evaluation_number: int
    evaluation_status: str
    gate_outcome: str | None
    snapshot_hash: bytes
    task_version: int
    worker_definition_version_id: UUID
    context_package_version_id: UUID
    ruleset_version: str
    policy_engine_version: str
    grant_snapshot_ref: Mapping[str, Any]
    tool_allowlist_snapshot: Sequence[Any]
    output_contract_version: str
    budget_profile_version: str
    dependency_snapshot: Mapping[str, Any]
    evaluator_version: str
    evaluated_at: datetime | None
    blockers: Sequence[Any] = ()
    limitations: Sequence[Any] = ()
    evidence_refs: Sequence[Any] = ()
    plan_version_id: UUID | None = None
    output_contract_hash: bytes | None = None


def _j(value: Any) -> str:
    assert_no_sensitive_keys(value, "readiness")  # snapshots, blockers and check details are immutable and readable by auditors: no secret-looking keys
    return canonical_json(value)


_EVENT_STREAM = AggregateKind(
    aggregate_type="READINESS_EVALUATION", table="execution.readiness_event_streams",
    events_table="execution.readiness_evaluation_events", fk_column="evaluation_id", mutable={},
)


@dataclass(frozen=True, slots=True, kw_only=True)
class GateEventScope:
    organization_id: UUID
    project_id: UUID
    operation_id: UUID
    task_id: UUID
    correlation_id: UUID


@dataclass(frozen=True, slots=True)
class RecordedReadyGate:
    snapshot: GateSnapshot
    manager: ManagerAssessment
    evaluation: SnapshotEvaluation


class ReadinessRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def record(self, ev: NewEvaluation, checks: Sequence[NewCheck], *, ready_snapshot: GateSnapshot | None = None) -> UUID:
        check_params = [(c, _j(c.evidence_refs), _j(c.details)) for c in checks]  # every guard runs before the first SQL: a rejected check leaves no half-written evaluation
        ready_document = None if ready_snapshot is None else _j(ready_snapshot_document(ready_snapshot))
        eid = new_id()
        await self._s.execute(text(
            "INSERT INTO execution.readiness_evaluations (id, worker_run_id, evaluation_number, evaluation_status, gate_outcome, snapshot_hash, task_version, plan_version_id, "
            "worker_definition_version_id, context_package_version_id, ruleset_version, policy_engine_version, grant_snapshot_ref, tool_allowlist_snapshot, output_contract_version, "
            "budget_profile_version, dependency_snapshot, evaluator_version, blockers, limitations, evidence_refs, evaluated_at, output_contract_hash, ready_snapshot) "
            "VALUES (:id, :run, :n, :st, :outcome, :hash, :tv, :plan, "
            ":wdv, :cpv, :rules, :pev, CAST(:grants AS jsonb), CAST(:tools AS jsonb), :ocv, :bpv, CAST(:deps AS jsonb), :evv, CAST(:blockers AS jsonb), CAST(:lims AS jsonb), "
            "CAST(:evid AS jsonb), :at, :out_hash, CAST(:ready_snapshot AS jsonb))"),
            {"id": eid, "run": ev.worker_run_id, "n": ev.evaluation_number, "st": ev.evaluation_status, "outcome": ev.gate_outcome, "hash": ev.snapshot_hash,
             "tv": ev.task_version, "plan": ev.plan_version_id, "wdv": ev.worker_definition_version_id, "cpv": ev.context_package_version_id, "rules": ev.ruleset_version,
             "pev": ev.policy_engine_version, "grants": _j(ev.grant_snapshot_ref), "tools": _j(ev.tool_allowlist_snapshot), "ocv": ev.output_contract_version,
             "bpv": ev.budget_profile_version, "deps": _j(ev.dependency_snapshot), "evv": ev.evaluator_version, "blockers": _j(ev.blockers), "lims": _j(ev.limitations),
             "evid": _j(ev.evidence_refs), "at": None if ev.evaluated_at is None else require_utc(ev.evaluated_at), "out_hash": ev.output_contract_hash,
             "ready_snapshot": ready_document})
        for c, evidence_json, details_json in check_params:
            await self._s.execute(text(
                "INSERT INTO execution.readiness_check_results (id, worker_run_id, readiness_evaluation_id, check_code, result, severity, reason_code, evidence_refs, details) "
                "VALUES (:id, :run, :ev, :code, :res, :sev, :reason, CAST(:evid AS jsonb), CAST(:det AS jsonb))"),
                {"id": new_id(), "run": ev.worker_run_id, "ev": eid, "code": c.check_code, "res": c.result, "sev": c.severity, "reason": c.reason_code,
                 "evid": evidence_json, "det": details_json})
        return eid

    async def load_ready_gate(self, worker_run_id: UUID, evaluation_id: UUID) -> RecordedReadyGate | None:
        """Recover stored evidence for comparison. The caller supplies fresh authoritative evidence separately."""
        ids = {"run": worker_run_id, "evaluation": evaluation_id}
        row = (await self._s.execute(text("""
            SELECT e.ready_snapshot,e.snapshot_hash,w.organization_id,w.project_id,w.operation_id,w.task_id
            FROM execution.readiness_evaluations e JOIN agents.worker_runs w ON w.id=e.worker_run_id
            WHERE (e.worker_run_id,e.id)=(:run,:evaluation) AND e.ready_snapshot IS NOT NULL
              AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY' AND w.status='WAITING_FOR_GATE'
              AND w.latest_readiness_evaluation_id=e.id AND w.started_with_readiness_evaluation_id IS NULL
              AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluations newer
                              WHERE newer.worker_run_id=e.worker_run_id AND newer.evaluation_number>e.evaluation_number)
              AND NOT EXISTS (SELECT 1 FROM execution.readiness_evaluation_events event
                              WHERE event.evaluation_id=e.id AND event.event_type='readiness_evaluation.stale')
        """), ids)).one_or_none()
        if row is None:
            return None
        checks = (await self._s.execute(text("""
            SELECT check_code,result,details,evidence_refs FROM execution.readiness_check_results
            WHERE (worker_run_id,readiness_evaluation_id)=(:run,:evaluation)
        """), ids)).all()
        try:
            snapshot = read_ready_snapshot(row.ready_snapshot)
            observed = {CheckCode(check.check_code): Verdict(check.result) for check in checks}
            if len(observed) != len(CheckCode) or len(checks) != len(observed) or (
                snapshot.organization_id, snapshot.project_id, snapshot.operation_id, snapshot.worker_run_id, snapshot.task.task_id,
            ) != (row.organization_id, row.project_id, row.operation_id, worker_run_id, row.task_id):
                return None
            semantic = next(check for check in checks if check.check_code == CheckCode.SEMANTIC_ASSESSMENT)
            if (
                semantic.result != Verdict.PASS or snapshot.manager_assessment_id is None
                or semantic.details != {"assessmentId": str(snapshot.manager_assessment_id), "policyVersion": snapshot.semantic_policy_version}
                or not isinstance(semantic.evidence_refs, list)
                or any(not isinstance(ref, dict) or ref.keys() != {"id"} for ref in semantic.evidence_refs)
            ):
                return None
            manager = ManagerAssessment(
                id=snapshot.manager_assessment_id, organization_id=snapshot.organization_id, project_id=snapshot.project_id,
                worker_run_id=snapshot.worker_run_id, task=snapshot.task, policy_version=snapshot.semantic_policy_version,
                outcome=SemanticOutcome.READY, evidence_refs=tuple(UUID(ref["id"]) for ref in semantic.evidence_refs),
            )
            evaluation = evaluate_snapshot(
                snapshot, (CheckResult(code, verdict) for code, verdict in observed.items() if code is not CheckCode.SEMANTIC_ASSESSMENT), manager,
            )
        except (ValueError, TypeError, AttributeError):
            return None
        if evaluation.assessment.outcome != "READY" or evaluation.snapshot_hash != bytes(row.snapshot_hash):
            return None
        return RecordedReadyGate(snapshot, manager, evaluation)

    async def record_with_events(
        self, ev: NewEvaluation, checks: Sequence[NewCheck], *, scope: GateEventScope, requested_at: datetime,
        stale_evaluation_id: UUID | None = None, ready_snapshot: GateSnapshot | None = None,
    ) -> UUID:
        """Persist the evaluation, check rows, event history and outbox in the caller's UoW."""
        requested_at = require_utc(requested_at)
        if ev.evaluation_status == "EVALUATOR_ERROR":
            if ev.gate_outcome is not None:
                raise ValueError("an evaluator error must have an absent outcome")
            terminal, fields = "evaluator_error", {"evaluationStatus": ev.evaluation_status, "reasonCode": "EVALUATOR_ERROR"}
        elif ev.evaluation_status == "COMPLETED" and ev.gate_outcome is not None and ev.gate_outcome in {"READY", "BLOCKED"}:
            assessment = assess_readiness(CheckResult(CheckCode(check.check_code), Verdict(check.result)) for check in checks)
            if len(checks) != len(CheckCode) or assessment.outcome is None or assessment.outcome != ev.gate_outcome:
                raise ValueError("the persisted checks must support the readiness outcome")
            terminal = "blocked" if ev.gate_outcome == "BLOCKED" else "completed"
            fields = {"evaluationStatus": ev.evaluation_status, "outcome": assessment.outcome, "snapshotHash": ev.snapshot_hash.hex()}
            if terminal == "blocked":
                fields["reasonCode"] = "CHECKS_BLOCKED"
        else:
            raise ValueError("unsupported initial readiness outcome")

        finished_at = utc_now() if ev.evaluated_at is None else require_utc(ev.evaluated_at)
        if requested_at > finished_at:
            raise ValueError("evaluation must follow its request")
        subject = (await self._s.execute(text(
            "SELECT w.id FROM agents.worker_runs w JOIN work.tasks t ON t.id = w.task_id "
            "WHERE w.id=:run AND w.organization_id=:org AND w.project_id=:project AND w.operation_id=:operation AND w.task_id=:task "
            "AND w.started_with_readiness_evaluation_id IS NULL AND w.worker_definition_version_id=:definition "
            "AND w.context_package_version_id=:context AND w.output_contract_version=:output "
            "AND t.row_version=:task_version FOR NO KEY UPDATE OF w FOR SHARE OF t"), {
                "run": ev.worker_run_id, "org": scope.organization_id, "project": scope.project_id,
                "operation": scope.operation_id, "task": scope.task_id, "definition": ev.worker_definition_version_id,
                "context": ev.context_package_version_id, "output": ev.output_contract_version, "task_version": ev.task_version,
            },
        )).scalar_one_or_none()
        if subject is None:
            raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The readiness assessment no longer matches the WorkerRun.")
        previous = (await self._s.execute(text(
            "SELECT evaluation_number FROM execution.readiness_evaluations WHERE worker_run_id=:run ORDER BY evaluation_number DESC LIMIT 1"),
            {"run": ev.worker_run_id},
        )).scalar_one_or_none()
        if ev.evaluation_number != (previous or 0) + 1:
            raise ProblemError(ErrorCode.AGGREGATE_VERSION_CONFLICT, "The readiness evaluation number changed.")
        prior = None
        if stale_evaluation_id is not None:
            prior = (await self._s.execute(text(
                "SELECT e.id, e.evaluation_number, e.snapshot_hash, h.row_version FROM execution.readiness_evaluations e "
                "JOIN execution.readiness_event_streams h ON h.id=e.id JOIN agents.worker_runs w ON w.id=e.worker_run_id "
                "WHERE e.id=:id AND e.worker_run_id=:run AND e.evaluation_number=:previous AND w.started_with_readiness_evaluation_id IS NULL "
                "AND e.evaluation_status='COMPLETED' AND e.gate_outcome IN ('READY','READY_WITH_LIMITATIONS')"),
                {"id": stale_evaluation_id, "run": ev.worker_run_id, "previous": ev.evaluation_number - 1},
            )).mappings().first()
            if prior is None:
                raise ProblemError(ErrorCode.STATE_TRANSITION_NOT_ALLOWED, "The previous readiness evaluation cannot be superseded.")
        evaluation_id = await self.record(ev, checks, ready_snapshot=ready_snapshot)
        await self._s.execute(text("INSERT INTO execution.readiness_event_streams (id) VALUES (:id)"), {"id": evaluation_id})
        common = {"workerRunId": str(ev.worker_run_id), "taskId": str(scope.task_id), "evaluationNumber": ev.evaluation_number}
        requested = await append_event(
            self._s, _EVENT_STREAM, aggregate_id=evaluation_id, organization_id=scope.organization_id,
            project_id=scope.project_id, operation_id=scope.operation_id, expected_version=1,
            spec=EventSpec("readiness_evaluation.requested", 1, "SYSTEM", scope.correlation_id, (DOMAIN_DESTINATION,), common,
                           occurred_at=requested_at),
        )
        await append_event(
            self._s, _EVENT_STREAM, aggregate_id=evaluation_id, organization_id=scope.organization_id,
            project_id=scope.project_id, operation_id=scope.operation_id, expected_version=requested.row_version,
            spec=EventSpec(f"readiness_evaluation.{terminal}", 1, "SYSTEM", scope.correlation_id, (DOMAIN_DESTINATION,), {**common, **fields},
                           causation_id=requested.event_id, occurred_at=finished_at),
        )
        if prior is not None:
            await append_event(
                self._s, _EVENT_STREAM, aggregate_id=prior["id"], organization_id=scope.organization_id,
                project_id=scope.project_id, operation_id=scope.operation_id, expected_version=prior["row_version"],
                spec=EventSpec("readiness_evaluation.stale", 1, "SYSTEM", scope.correlation_id, (DOMAIN_DESTINATION,), {
                    **common, "evaluationNumber": prior["evaluation_number"], "outcome": "STALE",
                    "snapshotHash": bytes(prior["snapshot_hash"]).hex(), "supersededBy": str(evaluation_id),
                }, occurred_at=finished_at),
            )
        return evaluation_id

    async def outcome(self, evaluation_id: UUID) -> tuple[str, str | None] | None:
        r = (await self._s.execute(text("SELECT evaluation_status, gate_outcome FROM execution.readiness_evaluations WHERE id = :id"), {"id": evaluation_id})).first()
        return None if r is None else (r[0], r[1])
