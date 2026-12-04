"""Trusted Plan-v2 result progression and consumption of persisted verification.

Native provenance is attested by the existing guarded submission function's
persisted WORKER fact and admitted native input/dispatch binding. Its private
submission receipt is deliberately not read or granted to the API pool here.
Policy is mandatory. No model call, grant, human approval or new Result is made.
"""

import asyncio
import logging
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol
from uuid import UUID

from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import context_resources_current, worker_context_resources
from ai_res.application.manager_worker_review_control import _decision_fingerprint
from ai_res.application.plan_completion import (
    complete_plan_operation,
    reconciled_handoff_reservations,
    reconciled_rework_lineage,
    retire_unstarted_handoff_reservations,
)
from ai_res.application.plan_execution import PLAN_TASK_AGGREGATE
from ai_res.application.worker_rework import materialize_rework_run
from ai_res.application.worker_verification import _independent_evidence
from ai_res.db.session import UnitOfWork
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.events.aggregate_events import EventSpec, append_event
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.rules.types import canonical_hash
from ai_res.modules.tasks.plan_versions import PlanItemSpec, PlanSnapshot
from ai_res.modules.worker_runs.repository import TERMINAL, NewWorkerRun, WorkerRunRepository, WorkerRunRow
from ai_res.modules.worker_runs.results import WorkerResultScope
from ai_res.modules.worker_verification.decision import VerificationTarget
from ai_res.platform.clock import utc_now
from ai_res.platform.manager_worker_review_contract import ManagerWorkerReviewDecision
from ai_res.platform.ports import AuditOutcome, AuditRecord
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets
from ai_res.worker_contracts import ContractViolation, ValidationPoint, WorkerContracts
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

Stage = Literal["SUBMISSION", "DECISION"]
log = logging.getLogger(__name__)
_OUTCOMES = metrics.get_meter(__name__).create_counter("ai_res.plan.worker_result.consume")
_DEFER = {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.ACCESS_DENIED, ErrorCode.VERSION_CONFLICT,
          ErrorCode.STATE_TRANSITION_NOT_ALLOWED, ErrorCode.VALIDATION_ERROR, ErrorCode.POLICY_ENGINE_UNAVAILABLE}

# Both bounded sweeps use aliases c (opinion) and w (PRIMARY).
PENDING_DECISION_SQL = """(
    w.status IN ('REVIEW_PENDING','QA_PENDING')
    OR (w.status='COMPLETED' AND c.qa_outcome='PASS' AND c.verification_status='VERIFIED'
        AND (w.derived_from_worker_run_id IS NULL OR w.derivation_reason='REWORK')
        AND c.decision->'reasonCodes'='["ACCEPTANCE_CRITERIA_SATISFIED"]'::jsonb
        AND EXISTS (
            SELECT 1 FROM agents.worker_run_events completed
            JOIN operations.operations op ON (op.organization_id,op.project_id,op.id,op.status)=
                (w.organization_id,w.project_id,w.operation_id,'RUNNING')
            JOIN work.tasks task ON (task.organization_id,task.project_id,task.operation_id,task.id)=
                (w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN execution.readiness_evaluations gate ON (gate.worker_run_id,gate.id)=(w.id,w.started_with_readiness_evaluation_id)
            JOIN governance.worker_result_reviews review ON (review.organization_id,review.project_id,review.id,
                review.source_worker_run_id,review.source_result_id)=(w.organization_id,w.project_id,c.qa_review_id,w.id,c.worker_result_id)
            JOIN agents.worker_runs qa ON (qa.organization_id,qa.project_id,qa.operation_id,qa.task_id,qa.id)=
                (w.organization_id,w.project_id,w.operation_id,w.task_id,review.reviewer_worker_run_id)
            WHERE completed.worker_run_id=w.id AND completed.aggregate_sequence=w.last_event_sequence
              AND completed.event_type='worker_run.completed' AND completed.causation_id=c.id
              AND task.status='READY' AND task.row_version=gate.task_version
              AND qa.status='COMPLETED'
        ))
)"""

_TASK_EXECUTION_TRANSITIONS = (
    # Plan v2 records its validated dispatch and first entry without a separate
    # queued Run event. The admitted start attests both scheduling and entry.
    ("READY", "SCHEDULED", "task.state.changed", "worker_run.started"),
    ("SCHEDULED", "IN_PROGRESS", "task.started", "worker_run.started"),
    ("IN_PROGRESS", "REVIEW_PENDING", "task.state.changed", "worker_run.review_requested"),
)

@dataclass(frozen=True, slots=True, repr=False)
class WorkerResultConsumerBinding:
    stage: Stage
    command_id: UUID
    organization_id: UUID
    project_id: UUID
    operation_id: UUID
    assignment_id: UUID
    workflow_run_id: UUID
    worker_run_id: UUID
    worker_result_id: UUID
    row_version: int
    task_version: int
    classification: str
    qa_classification: str | None
    resources: frozenset[str]
    facts_hash: str


@dataclass(frozen=True, slots=True, repr=False)
class WorkerResultConsumerGrant:
    binding: WorkerResultConsumerBinding
    policy_version: str
    expires_at: datetime
    allowed_resources: frozenset[str]


class WorkerResultConsumerPolicy(Protocol):
    async def authorize(self, binding: WorkerResultConsumerBinding) -> WorkerResultConsumerGrant | None:
        """Authorize the exact current transition/classification/evidence outside UoW."""
        ...

    async def revalidate(self, session: AsyncSession, grant: WorkerResultConsumerGrant) -> bool:
        """Recheck current tenant/object ACL and transition authority using DB only."""
        ...


@dataclass(frozen=True, slots=True)
class ConsumedPlanWorkerResult:
    worker_run_id: UUID
    status: str
    derived_run_id: UUID | None = None


@dataclass(frozen=True, slots=True, repr=False)
class _Loaded:
    binding: WorkerResultConsumerBinding
    run: WorkerRunRow
    source: Any
    opinion: Any
    verification: Any
    qa: Any
    plan: Any
    task_status: str
    task_epic_id: UUID
    item: PlanItemSpec
    terminal_event_id: UUID | None


def _denied() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "The exact Plan Worker result scope is unavailable.")


class PlanWorkerResultConsumer:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], policy: WorkerResultConsumerPolicy,
        contracts: WorkerContracts, output_contracts: WorkerOutputContracts, *, namespace: str,
        timeout_seconds: float, max_page_size: int,
    ) -> None:
        if (not callable(getattr(policy, "authorize", None)) or not callable(getattr(policy, "revalidate", None))
                or not namespace or len(namespace) > 255 or scan_secrets(namespace).found
                or isinstance(timeout_seconds, bool) or not math.isfinite(timeout_seconds) or timeout_seconds <= 0
                or type(max_page_size) is not int or max_page_size < 1):
            raise ValueError("The result consumer requires explicit Policy, namespace and bounded execution configuration.")
        self._factory, self._policy, self._contracts, self._outputs = factory, policy, contracts, output_contracts
        self._namespace, self._timeout, self._page_limit = namespace, timeout_seconds, max_page_size

    async def project_submission(self, event_id: UUID, *, organization_id: UUID, project_id: UUID) -> ConsumedPlanWorkerResult | None:
        return await self._execute("SUBMISSION", event_id, organization_id, project_id)

    async def consume_decision(self, decision_id: UUID, *, organization_id: UUID, project_id: UUID) -> ConsumedPlanWorkerResult | None:
        return await self._execute("DECISION", decision_id, organization_id, project_id)

    async def _execute(self, stage: Stage, command_id: UUID, org: UUID, project: UUID) -> ConsumedPlanWorkerResult | None:
        async with asyncio.timeout(self._timeout):
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(org, project)
                loaded = await self._load(uow.session, stage, command_id, org, project)
            if loaded is None:
                return None
            try:
                grant = await self._policy.authorize(loaded.binding)
            except Exception:
                raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Result processing Policy unavailable.") from None
            if (not isinstance(grant, WorkerResultConsumerGrant) or grant.binding != loaded.binding
                    or not grant.policy_version or len(grant.policy_version) > 128 or scan_secrets(grant.policy_version).found
                    or not isinstance(grant.expires_at, datetime) or grant.expires_at.utcoffset() is None
                    or grant.expires_at <= utc_now() or not loaded.binding.resources <= grant.allowed_resources):
                raise _denied()
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(org, project)
                current = await self._load(uow.session, stage, command_id, org, project)
                if current is None or current.binding != loaded.binding:
                    raise _denied()
                try:
                    allowed = await self._policy.revalidate(uow.session, grant)
                except Exception:
                    raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Result processing Policy unavailable.") from None
                if allowed is not True or grant.expires_at <= utc_now():
                    raise _denied()
                result = await self._apply(uow.session, current, grant)
                if grant.expires_at <= utc_now():
                    raise _denied()
            _OUTCOMES.add(1, {"stage": stage, "outcome": "processed"})
            return result

    async def _load(self, session: AsyncSession, stage: Stage, command: UUID, org: UUID, project: UUID) -> _Loaded | None:
        if await session.scalar(text("SHOW transaction_isolation")) != "read committed":
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Result processing requires read committed isolation.")
        params = {"org": org, "project": project, "command": command, "namespace": self._namespace}
        if stage == "SUBMISSION":
            run_id = await session.scalar(text("SELECT worker_run_id FROM agents.worker_run_events WHERE event_id=:command"), params)
        else:
            run_id = await session.scalar(text("SELECT worker_run_id FROM governance.manager_worker_result_decisions WHERE id=:command"), params)
        if run_id is None:
            return None
        params["run"] = run_id
        parent = (await session.execute(text("""
            SELECT p.id,p.workflow_run_id,p.correlation_id,w.operation_id,w.task_id,w.derivation_reason
            FROM agents.worker_runs w
            JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=(w.id,w.started_with_readiness_evaluation_id)
            JOIN platform.operation_execution_assignments p ON (p.organization_id,p.project_id,p.operation_id,p.id)=
                (w.organization_id,w.project_id,w.operation_id,a.operation_assignment_id)
            WHERE (w.organization_id,w.project_id,w.id)=(:org,:project,:run)
              AND p.namespace=:namespace AND p.workflow_type='PlanExecutionWorkflow' AND p.workflow_contract_version=2
              AND p.start_admitted AND p.revoked_at IS NULL AND p.workflow_run_id IS NOT NULL
              AND (w.workflow_id,w.workflow_run_id)=(p.workflow_id,p.workflow_run_id::text)
            FOR SHARE OF p
        """), params)).one_or_none()
        # The independent QA consumer records the finding with the review transition.
        if parent is None or stage == "SUBMISSION" and parent.derivation_reason == "INDEPENDENT_REVIEW":
            return None
        params.update(operation=parent.operation_id, task=parent.task_id)
        operation_status = await session.scalar(text("""
            SELECT status FROM operations.operations
            WHERE (organization_id,project_id,id)=(:org,:project,:operation) AND status IN ('RUNNING','SUCCEEDED')
            FOR UPDATE
        """), params)
        if operation_status is None:
            return None
        task = (await session.execute(text("""
            SELECT t.row_version,t.status,t.epic_id,t.acceptance_criteria,t.title,t.description,t.task_type,
                   item.item_id,version.snapshot,version.content_hash
            FROM work.tasks t JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                (t.organization_id,t.project_id,t.operation_id,t.id)
            JOIN work.plan_executions e ON (e.organization_id,e.project_id,e.operation_id)=(t.organization_id,t.project_id,t.operation_id)
            JOIN work.plan_versions version ON (version.organization_id,version.project_id,version.id)=(e.organization_id,e.project_id,e.plan_version_id)
            JOIN governance.plan_version_decisions approval ON
                (approval.organization_id,approval.project_id,approval.id,approval.plan_version_id,approval.content_hash)=
                (e.organization_id,e.project_id,e.decision_id,version.id,version.content_hash)
            JOIN work.plans plan ON (plan.organization_id,plan.project_id,plan.id,plan.last_version)=
                (version.organization_id,version.project_id,version.plan_id,version.version_number)
            JOIN work.epics epic ON (epic.organization_id,epic.project_id,epic.id)=(t.organization_id,t.project_id,t.epic_id)
            JOIN project.projects project ON (project.organization_id,project.id)=(t.organization_id,t.project_id)
            WHERE (t.organization_id,t.project_id,t.operation_id,t.id)=(:org,:project,:operation,:task)
              AND t.status IN ('READY','SCHEDULED','IN_PROGRESS','COMPLETED')
              AND approval.decision='APPROVE' AND item.item_id=ANY(approval.approved_items)
              AND epic.status='ACTIVE' AND project.status='ACTIVE'
            FOR NO KEY UPDATE OF t FOR SHARE OF plan,epic,project
        """), params)).one_or_none()
        if task is None or canonical_hash(task.snapshot) != bytes(task.content_hash).hex():
            raise _denied()
        items = [item for item in PlanSnapshot.model_validate(task.snapshot).items if item.id == task.item_id]
        if len(items) != 1 or (task.title, task.description, task.task_type, task.acceptance_criteria) != (
            items[0].title, items[0].description, items[0].task_type, list(items[0].acceptance_criteria),
        ):
            raise _denied()
        source = (await session.execute(text("""
            SELECT r.id AS result_id,r.payload,r.payload_hash,r.contract_version,s.evidence,s.context_version_id,
                coalesce(s.worker_envelope,s.qa_envelope) AS envelope,s.evaluation_id,
                d.id AS definition_id,d.input_contract_version,d.output_contract_version,d.output_schema_id,d.output_schema_version,
                role.worker_role,e.output_contract_hash,e.task_version AS gate_task_version,g.scope_snapshot,g.scope_hash,
                submitted.event_id,submitted.data,submitted.correlation_id,w.derived_from_worker_run_id,w.derivation_reason,w.attempt_number
            FROM agents.worker_runs w JOIN agents.worker_results r ON (r.organization_id,r.project_id,r.worker_run_id)=
                (w.organization_id,w.project_id,w.id)
            JOIN execution.worker_result_input_scopes s ON (s.organization_id,s.project_id,s.worker_run_id,s.context_version_id,s.evaluation_id)=
                (w.organization_id,w.project_id,w.id,w.context_package_version_id,w.started_with_readiness_evaluation_id)
            JOIN platform.worker_dispatch_assignments a ON (a.id,a.worker_run_id,a.evaluation_id)=(s.assignment_id,w.id,s.evaluation_id)
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=(w.organization_id,w.project_id,w.id,a.grant_id)
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,s.evaluation_id)
            JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id
            JOIN agents.worker_definitions role ON role.id=d.worker_definition_id
            JOIN agents.worker_run_events submitted ON submitted.worker_run_id=w.id
            WHERE (w.organization_id,w.project_id,w.id)=(:org,:project,:run)
              AND w.result_ref->>'id'=r.id::text AND r.contract_version=w.output_contract_version
              AND submitted.event_type='worker_run.result_submitted' AND submitted.schema_version=1
              AND submitted.actor_type='WORKER' AND submitted.actor_id=w.id AND submitted.correlation_id=:correlation
              AND submitted.data->>'resultRef'=r.id::text AND submitted.data->>'contentChecksum'=encode(r.payload_hash,'hex')
              AND submitted.data->>'outputContractVersion'=r.contract_version
              AND e.grant_snapshot_ref->>'id'=g.id::text AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
              AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY'
            FOR NO KEY UPDATE OF w
        """), params | {"correlation": parent.correlation_id})).one_or_none()
        if source is None or stage == "SUBMISSION" and source.event_id != command:
            return None
        run = await WorkerRunRepository(session).get(run_id)
        if run is None:
            return None
        if (task.status == "COMPLETED" and run.status not in TERMINAL
                or operation_status == "SUCCEEDED" and (task.status != "COMPLETED" or run.status not in {"COMPLETED", "REWORK_REQUIRED"})):
            raise _denied()
        if operation_status == "SUCCEEDED" and run.status == "REWORK_REQUIRED":
            leaf = (await session.execute(text("""
                SELECT completed.worker_run_id,opinion.qa_review_id
                FROM work.task_events done
                JOIN agents.worker_run_events completed ON completed.event_id=done.causation_id
                JOIN governance.manager_worker_result_decisions opinion ON (opinion.organization_id,opinion.project_id,
                    opinion.operation_id,opinion.assignment_id,opinion.workflow_run_id,opinion.worker_run_id,opinion.id)=
                    (:org,:project,:operation,:assignment,:workflow,completed.worker_run_id,completed.causation_id)
                WHERE done.task_id=:task AND done.aggregate_version=:task_version
                  AND (done.event_type,done.schema_version,done.to_status)=('task.completed',1,'COMPLETED')
                  AND (completed.event_type,completed.schema_version,completed.actor_type,completed.actor_id,completed.to_status)=
                      ('worker_run.completed',1,'MANAGER',:assignment,'COMPLETED')
                  AND opinion.decision->>'outcome'='ACCEPT_FOR_ORCHESTRATION'
            """), params | {"assignment": parent.id, "workflow": parent.workflow_run_id, "task_version": task.row_version})).one_or_none()
            if leaf is None or leaf.qa_review_id is None:
                raise _denied()
            lineage = await reconciled_rework_lineage(
                session, organization_id=org, project_id=project, operation_id=run.operation_id, task_id=run.task_id,
                run_id=leaf.worker_run_id, assignment_id=parent.id, workflow_run_id=parent.workflow_run_id, qa_review_id=leaf.qa_review_id,
            )
            if lineage is None or run.id not in lineage[0]:
                raise _denied()
        if canonical_hash(source.payload) != bytes(source.payload_hash).hex() or source.envelope is None:
            raise _denied()
        try:
            model, payload = self._contracts.check_snapshot("result", source.payload, ValidationPoint.RESULT_RECEIPT)
            envelope, _ = self._contracts.check_snapshot("envelope", source.envelope, ValidationPoint.PRE_EXECUTION)
        except ContractViolation:
            raise _denied() from None
        binding = OutputContractRef(source.definition_id, source.output_contract_version, source.output_schema_id, source.output_schema_version)
        if ((model.worker_run_id, model.task_id, model.worker_role, model.contract_version) !=
                (run.id, run.task_id, source.worker_role, source.contract_version)
                or (envelope.organization_id, envelope.project_id, envelope.worker_run_id, envelope.task_id,
                    envelope.context_package_version_id, envelope.contract_version, envelope.worker_role, envelope.expected_output_schema) !=
                (org, project, run.id, run.task_id, run.context_package_version_id, source.input_contract_version, source.worker_role,
                 {"schemaId": source.output_schema_id, "schemaVersion": source.output_schema_version})
                or source.envelope.get("inputRefs", []) != source.evidence
                or source.output_contract_hash is None or not self._outputs.accepts(binding, bytes(source.output_contract_hash), payload)
                or not WorkerResultScope(worker_run_id=run.id, readiness_evaluation_id=source.evaluation_id,
                                         evidence=tuple(source.evidence)).permits(payload)):
            raise _denied()
        context = await ContextRepository(session).load(org, project, run.context_package_version_id)
        if envelope.context_checksum != context.content_hash or not await context_resources_current(session, context, lock=True):
            raise _denied()
        resources = frozenset(worker_context_resources(context))
        if set(source.scope_snapshot.get("resources", ())) != resources or not source.scope_snapshot.get("classification"):
            raise _denied()
        opinion = verification = qa = obligation = qa_classification = None
        terminal_event_id = None
        hashes: dict[str, Any] = {"payload": bytes(source.payload_hash).hex(), "envelope": canonical_hash(source.envelope),
                                  "grant": bytes(source.scope_hash).hex(), "context": context.content_hash, "plan": bytes(task.content_hash).hex()}
        if stage == "DECISION":
            opinion = (await session.execute(text("""
                SELECT * FROM governance.manager_worker_result_decisions WHERE (organization_id,project_id,worker_run_id)=(:org,:project,:run)
                ORDER BY recorded_at DESC,id DESC LIMIT 1
            """), params)).one_or_none()
            if opinion is None or (
                opinion.id, opinion.assignment_id, opinion.workflow_run_id, opinion.worker_result_id, opinion.context_package_version_id,
            ) != (
                command, parent.id, parent.workflow_run_id, source.result_id, run.context_package_version_id,
            ):
                raise _denied()
            verification = (await session.execute(text("""
                SELECT * FROM governance.worker_result_verifications
                WHERE (organization_id,project_id,source_worker_run_id,source_result_id)=(:org,:project,:run,:result)
                ORDER BY recorded_at DESC,id DESC LIMIT 1
            """), params | {"result": source.result_id})).one_or_none()
            if verification is None or (verification.id, verification.review_id, verification.verification_status, verification.qa_outcome,
                    verification.human_approval_required, verification.escalation_required) != (
                    opinion.verification_id, opinion.qa_review_id, opinion.verification_status, opinion.qa_outcome,
                    opinion.human_approval_required, opinion.escalation_required):
                raise _denied()
            parsed = ManagerWorkerReviewDecision.model_validate(opinion.decision)
            if (_decision_fingerprint(parsed) != bytes(opinion.command_hash)
                    or (parsed.worker_run_id, parsed.worker_result_id, parsed.context_package_version_id, parsed.qa_review_id,
                        parsed.expected_worker_run_version, parsed.input_hash) !=
                    (run.id, source.result_id, run.context_package_version_id, opinion.qa_review_id,
                     opinion.expected_worker_run_version, bytes(opinion.input_hash).hex())
                    or canonical_hash(verification.evidence_snapshot.get("intent")) != bytes(verification.input_hash).hex()):
                raise _denied()
            obligation = (await session.execute(text("""
                SELECT plan_hash,risk_tier,verification_mode,independent_qa_required,
                    qa_definition_version_id,qa_context_version_id,model_profile_id
                FROM governance.worker_verification_plans
                WHERE (organization_id,project_id,source_worker_run_id,source_task_id,source_context_version_id)=
                    (:org,:project,:run,:task,:context)
            """), params | {"context": run.context_package_version_id})).one_or_none()
            if obligation is not None and (verification.risk_tier, verification.verification_mode) != (
                obligation.risk_tier, obligation.verification_mode,
            ):
                raise _denied()
            if run.status in TERMINAL:
                terminal_event_id = await session.scalar(text("""
                    SELECT event_id FROM agents.worker_run_events
                    WHERE worker_run_id=:run AND aggregate_sequence=:sequence AND causation_id=:command
                """), params | {"sequence": run.last_event_sequence})
                if terminal_event_id is None:
                    raise _denied()
            elif run.status not in {"REVIEW_PENDING", "QA_PENDING"} or run.row_version != opinion.expected_worker_run_version:
                raise _denied()
            if opinion.qa_review_id is not None:
                qa = await _independent_evidence(session, VerificationTarget(run.id, source.result_id, run.context_package_version_id), opinion.qa_review_id)
                if qa is not None:
                    qa_context = await ContextRepository(session).load(org, project, qa.assignment.reviewer_context_version_id)
                    if not await context_resources_current(session, qa_context, lock=True):
                        raise _denied()
                    resources |= frozenset(worker_context_resources(qa_context))
                    qa_classification = await session.scalar(text("""
                        SELECT g.scope_snapshot->>'classification' FROM execution.readiness_evaluations e
                        JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(e.worker_run_id,(e.grant_snapshot_ref->>'id')::uuid)
                        WHERE (g.organization_id,g.project_id,e.worker_run_id,e.id)=(:org,:project,:reviewer,:gate)
                    """), params | {"reviewer": qa.assignment.reviewer_run_id, "gate": qa.assignment.readiness_evaluation_id})
                    if not qa_classification:
                        raise _denied()
                if qa is not None and obligation is not None and await session.scalar(text("""
                    SELECT EXISTS(SELECT 1 FROM agents.worker_runs qa
                        JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(qa.id,qa.started_with_readiness_evaluation_id)
                        JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(qa.id,(e.grant_snapshot_ref->>'id')::uuid)
                        WHERE (qa.organization_id,qa.project_id,qa.id,qa.worker_definition_version_id,qa.context_package_version_id)=
                            (:org,:project,:reviewer,:definition,:context) AND g.scope_snapshot->>'modelProfileId'=:profile)
                """), params | {"reviewer": qa.assignment.reviewer_run_id, "definition": obligation.qa_definition_version_id,
                               "context": obligation.qa_context_version_id, "profile": str(obligation.model_profile_id)}) is not True:
                    raise _denied()
            hashes.update(opinion=bytes(opinion.command_hash).hex(), verification=bytes(verification.input_hash).hex(),
                          obligation=None if obligation is None else bytes(obligation.plan_hash).hex(),
                          qa=None if qa is None else {"outcome": qa.outcome.value, "result": str(qa.qa_result_id),
                                                       "recordedAt": qa.findings_recorded_at.isoformat()})
        return _Loaded(WorkerResultConsumerBinding(stage, command, org, project, run.operation_id, parent.id, parent.workflow_run_id,
            run.id, source.result_id, run.row_version, task.row_version, source.scope_snapshot["classification"], qa_classification, resources,
            canonical_hash(hashes)), run, source, opinion, verification, qa, obligation, task.status, task.epic_id, items[0], terminal_event_id)

    async def _apply(self, session: AsyncSession, loaded: _Loaded, grant: WorkerResultConsumerGrant) -> ConsumedPlanWorkerResult:
        run, source, bound = loaded.run, loaded.source, loaded.binding
        runs = WorkerRunRepository(session)

        async def move(status: str, event: str, *, details: dict[str, Any] | None = None, manager: bool = False) -> UUID:
            nonlocal run
            changed = await runs.transition(run, status, EventSpec(event, 1, "MANAGER" if manager else "SYSTEM",
                source.correlation_id, (DOMAIN_DESTINATION,), data={} if details is None else details,
                actor_id=bound.assignment_id if manager else None, causation_id=bound.command_id,
                from_status=run.status, to_status=status))
            updated = await runs.get(run.id)
            assert updated is not None
            run = updated
            return changed.event_id

        if bound.stage == "SUBMISSION":
            changed = False
            if run.status == "RESULT_SUBMITTED":
                await move("VALIDATING", "worker_run.validation_completed")
                changed = True
            if run.status == "VALIDATING":
                await move("REVIEW_PENDING", "worker_run.review_requested")
                changed = True
            if run.status == "REVIEW_PENDING":
                review = await session.scalar(text("""
                    SELECT review.id FROM governance.worker_result_reviews review JOIN agents.worker_runs qa ON
                        (qa.organization_id,qa.project_id,qa.id,qa.derived_from_worker_run_id,qa.derivation_reason)=
                        (review.organization_id,review.project_id,review.reviewer_worker_run_id,review.source_worker_run_id,'INDEPENDENT_REVIEW')
                    WHERE (review.organization_id,review.project_id,review.source_worker_run_id,review.source_result_id)=(:org,:project,:run,:result)
                      AND NOT EXISTS (SELECT 1 FROM governance.manager_worker_result_decisions opinion
                          WHERE (opinion.organization_id,opinion.project_id,opinion.worker_run_id,opinion.expected_worker_run_version)=
                              (:org,:project,:run,:version))
                """), {"org": bound.organization_id, "project": bound.project_id, "run": run.id,
                       "result": source.result_id, "version": run.row_version})
                if review is not None:
                    await move("QA_PENDING", "worker_run.qa_requested", details={"reviewId": str(review)})
                    changed = True
            if changed:
                await self._audit(session, loaded, grant, "PLAN_WORKER_RESULT_PROJECTED", run.status)
            return ConsumedPlanWorkerResult(run.id, run.status)
        opinion, verification = loaded.opinion, loaded.verification
        derived = None
        if run.status in TERMINAL:
            if run.status == "COMPLETED" and loaded.task_status != "COMPLETED" and loaded.terminal_event_id is not None:
                await self._complete_task(session, loaded, grant, loaded.terminal_event_id)
            if run.status == "REWORK_REQUIRED":
                derived = await session.scalar(text("""
                    SELECT child.id FROM agents.worker_runs child
                    WHERE (child.organization_id,child.project_id,child.derived_from_worker_run_id,child.derivation_reason)=
                        (:org,:project,:run,'REWORK') AND child.rework_source_event_id=:event
                """), {"org": bound.organization_id, "project": bound.project_id, "run": run.id, "event": loaded.terminal_event_id})
            return ConsumedPlanWorkerResult(run.id, run.status, derived)
        outcome = opinion.decision["outcome"]
        blocked = (loaded.plan is None or verification.human_approval_required or verification.escalation_required
                   or verification.verification_mode == "HUMAN")
        intent = verification.evidence_snapshot.get("intent", {})
        requires_qa = (loaded.plan is None or loaded.plan.independent_qa_required
                       or intent.get("independentQaRequired") is not False or opinion.qa_review_id is not None
                       or verification.verification_mode in {"ELEVATED", "CRITICAL"} or verification.risk_tier in {"UNKNOWN", "HIGH", "CRITICAL"})
        if (outcome == "ACCEPT_FOR_ORCHESTRATION" and not blocked and source.payload.get("resultStatus") == "COMPLETED"
                and verification.verification_status in {"VERIFIED", "VERIFIED_WITH_LIMITATIONS"}
                and (not requires_qa or loaded.qa is not None and loaded.qa.outcome.value == verification.qa_outcome == "PASS")):
            event = await move(
                "COMPLETED", "worker_run.completed", details={"resultRef": str(bound.worker_result_id)}, manager=True,
            )
            await self._complete_task(session, loaded, grant, event)
        elif outcome == "REQUIRE_REWORK" and not blocked and loaded.qa is not None and loaded.qa.outcome.value == "FAIL":
            event = await move("REWORK_REQUIRED", "worker_run.rework_required", manager=True, details={
                "reviewId": str(opinion.qa_review_id), "reworkReasonCodes": opinion.decision["reasonCodes"], "derivedRunRequired": True,
            })
            attempt = await session.scalar(text("SELECT attempt_number FROM agents.worker_runs WHERE task_id=:task ORDER BY attempt_number DESC LIMIT 1"),
                                           {"task": run.task_id})
            if type(attempt) is not int or attempt >= 2**31 - 1:
                raise _denied()
            derived = await materialize_rework_run(session, decision_event_id=event, candidate=NewWorkerRun(
                run.organization_id, run.project_id, run.operation_id, run.task_id, run.worker_definition_version_id,
                run.context_package_version_id, source.input_contract_version, source.output_contract_version,
                derived_from_worker_run_id=run.id, derivation_reason="REWORK", attempt_number=attempt + 1,
            ))
        else:
            await move("UNVERIFIED", "worker_run.unverified", manager=True)
        await self._audit(session, loaded, grant, "PLAN_WORKER_RESULT_DECISION_CONSUMED", run.status)
        return ConsumedPlanWorkerResult(run.id, run.status, derived)

    async def _complete_task(self, session: AsyncSession, loaded: _Loaded, grant: WorkerResultConsumerGrant, cause: UUID) -> None:
        """Project a fully verified PRIMARY outcome under the Operation and Task locks."""
        bound, run, source = loaded.binding, loaded.run, loaded.source
        criteria = loaded.item.acceptance_criteria
        if (loaded.task_status != "READY" or source.envelope.get("runPurpose") not in {"PRIMARY", "HANDOFF"}
                or source.gate_task_version != bound.task_version
                or not criteria or any(not criterion.strip() for criterion in criteria)
                or loaded.plan is None or loaded.verification.human_approval_required or loaded.verification.escalation_required
                or loaded.verification.verification_mode == "HUMAN"
                or ((loaded.plan.independent_qa_required or loaded.opinion.qa_review_id is not None)
                    and (loaded.qa is None or loaded.qa.outcome.value != "PASS" or loaded.verification.qa_outcome != "PASS"))
                or loaded.opinion.decision["outcome"] != "ACCEPT_FOR_ORCHESTRATION"
                or source.payload.get("resultStatus") != "COMPLETED"
                or loaded.verification.verification_status != "VERIFIED"
                or loaded.opinion.decision["reasonCodes"] != ["ACCEPTANCE_CRITERIA_SATISFIED"]
                or any(source.payload.get(field) for field in ("questions", "blockers", "limitations"))):
            return
        qa_run = None if loaded.qa is None else loaded.qa.assignment.reviewer_run_id
        methods = await session.scalar(text("""
            SELECT details->'verificationMethods' FROM execution.readiness_check_results
            WHERE (worker_run_id,readiness_evaluation_id,check_code,result)=(:run,:gate,'OUTPUT','PASS')
        """), {"run": run.id, "gate": source.evaluation_id})
        supported = {"MANAGER_REVIEW"} if qa_run is None else {"MANAGER_REVIEW", "INDEPENDENT_QA"}
        if (not isinstance(methods, dict) or methods.keys() != {f"{loaded.item.id}:{index}" for index in range(1, len(criteria) + 1)}
                or any(not isinstance(method, str) or method not in supported for method in methods.values())):
            return
        params = {"org": bound.organization_id, "project": bound.project_id, "operation": bound.operation_id,
                  "task": run.task_id, "run": run.id, "qa": qa_run}
        reconciled = [run.id] if qa_run is None else [run.id, qa_run]
        previous: list[UUID] = []
        handoff = None
        if source.envelope.get("runPurpose") == "HANDOFF":
            # A HANDOFF successor owns all remaining work (NCP-34). The Task may close only after the exact source
            # was stopped, its authority was revoked and its single request is the sole coordination on the Task.
            if source.derived_from_worker_run_id is not None or qa_run is None or loaded.opinion.qa_review_id is None:
                return
            handoff = (await session.execute(text("""
                SELECT e.parent_worker_run_id,e.coordination_request_id
                FROM agents.worker_coordination_executions e
                JOIN agents.worker_coordination_requests r ON (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=
                    (e.organization_id,e.project_id,e.parent_worker_run_id,e.coordination_request_id)
                JOIN agents.worker_runs src ON (src.organization_id,src.project_id,src.id)=(e.organization_id,e.project_id,e.parent_worker_run_id)
                JOIN execution.worker_run_grants g ON (g.worker_run_id,g.id)=(src.id,r.source_grant_id)
                WHERE (e.organization_id,e.project_id,e.child_worker_run_id)=(:org,:project,:run) AND e.run_purpose='HANDOFF'
                  AND r.request_type='HANDOFF' AND (r.task_id,src.task_id,src.operation_id)=(:task,:task,:operation)
                  AND src.status='CANCELLED' AND g.revoked_at IS NOT NULL
                  AND NOT EXISTS (SELECT 1 FROM execution.worker_run_grants live WHERE live.worker_run_id=src.id AND live.revoked_at IS NULL)
            """), params)).one_or_none()
            if handoff is None:
                return
            reconciled.append(handoff.parent_worker_run_id)
        if source.derived_from_worker_run_id is not None:
            if qa_run is None or loaded.opinion.qa_review_id is None:
                return
            lineage = await reconciled_rework_lineage(
                session, organization_id=bound.organization_id, project_id=bound.project_id, operation_id=bound.operation_id,
                task_id=run.task_id, run_id=run.id, assignment_id=bound.assignment_id, workflow_run_id=bound.workflow_run_id,
                qa_review_id=loaded.opinion.qa_review_id,
            )
            if lineage is None:
                return
            previous, reviewers = lineage
            reconciled.extend(previous)
            reconciled.extend(reviewers)
        await retire_unstarted_handoff_reservations(
            session, organization_id=bound.organization_id, project_id=bound.project_id, operation_id=bound.operation_id,
            source_id=run.id, rework_ancestors=previous, source_completion_event_id=cause,
            task_id=run.task_id, assignment_id=bound.assignment_id, policy_version=grant.policy_version,
        )
        retired_handoffs = await reconciled_handoff_reservations(
            session, organization_id=bound.organization_id, project_id=bound.project_id, operation_id=bound.operation_id,
            assignment_id=bound.assignment_id,
        )
        reconciled.extend(retired_handoffs.values())

        if await session.scalar(text("""
            SELECT EXISTS (SELECT 1 FROM agents.worker_coordination_requests request
                LEFT JOIN agents.worker_coordination_manager_decisions manager
                    ON (manager.organization_id,manager.project_id,manager.source_worker_run_id,manager.request_id)=
                       (request.organization_id,request.project_id,request.source_worker_run_id,request.id)
                LEFT JOIN agents.worker_coordination_policy_decisions policy
                    ON (policy.organization_id,policy.project_id,policy.source_worker_run_id,policy.request_id,policy.manager_decision_id)=
                       (request.organization_id,request.project_id,request.source_worker_run_id,request.id,manager.id)
                WHERE (request.organization_id,request.project_id,request.task_id)=(:org,:project,:task)
                  -- A final denial cannot authorize a child execution. Missing decisions still block completion.
                  AND manager.outcome IS DISTINCT FROM 'REJECT' AND policy.effect IS DISTINCT FROM 'DENY'
                  AND NOT EXISTS (
                      SELECT 1 FROM unnest(CAST(:retired_sources AS uuid[]),CAST(:retired_requests AS uuid[])) retired(source_id,request_id)
                      WHERE (request.source_worker_run_id,request.id)=(retired.source_id,retired.request_id))
                  AND (request.source_worker_run_id,request.id) IS DISTINCT FROM (CAST(:handoff_source AS uuid),CAST(:handoff_request AS uuid))
                  -- A sibling request of the stopped HANDOFF source that never produced an execution is inert: binding
                  -- (lock_coordination_source), dispatch admission and Manager decisions all require the source Run to be
                  -- RUNNING, and the transfer already moved it to CANCEL_REQUESTED.
                  AND (request.source_worker_run_id IS DISTINCT FROM CAST(:handoff_source AS uuid) OR EXISTS (
                      SELECT 1 FROM agents.worker_coordination_executions executed
                      WHERE (executed.organization_id,executed.project_id,executed.parent_worker_run_id,executed.coordination_request_id)=
                          (request.organization_id,request.project_id,request.source_worker_run_id,request.id))))
                OR EXISTS (SELECT 1 FROM agents.worker_runs
                    WHERE (organization_id,project_id,operation_id,task_id)=(:org,:project,:operation,:task)
                      AND ((id<>ALL(CAST(:reconciled AS uuid[]))
                            -- HANDOFF only: a cancelled candidate that never started holds no authority.
                            AND NOT (CAST(:handoff_source AS uuid) IS NOT NULL AND status='CANCELLED' AND started_at IS NULL))
                           OR (id IS NOT DISTINCT FROM CAST(:qa AS uuid) AND status<>'COMPLETED')))
        """), params | {"reconciled": reconciled,
                        "retired_sources": [source_id for source_id, _ in retired_handoffs],
                        "retired_requests": [request_id for _, request_id in retired_handoffs],
                        "handoff_source": None if handoff is None else handoff.parent_worker_run_id,
                        "handoff_request": None if handoff is None else handoff.coordination_request_id}):
            return
        predecessors = (await session.execute(text("""
            SELECT mapped.item_id,t.status
            FROM work.task_dependencies dependency
            JOIN work.tasks t ON (t.organization_id,t.project_id,t.id)=
                (dependency.organization_id,dependency.project_id,dependency.depends_on_task_id)
            LEFT JOIN work.plan_item_tasks mapped ON (mapped.organization_id,mapped.project_id,mapped.operation_id,mapped.task_id)=
                (t.organization_id,t.project_id,:operation,t.id)
            WHERE (dependency.organization_id,dependency.project_id,dependency.task_id)=(:org,:project,:task)
            ORDER BY t.id FOR SHARE OF t
        """), params)).all()
        if {row.item_id for row in predecessors} != set(loaded.item.predecessors) or any(row.status != "COMPLETED" for row in predecessors):
            return
        # Catch up the Task projection from durable Run facts. Commit the
        # canonical intermediate transitions before recording completion.
        facts = dict((await session.execute(text("""
            SELECT DISTINCT ON (event_type) event_type,event_id
            FROM agents.worker_run_events
            WHERE worker_run_id=:run AND event_type=ANY(:types)
            ORDER BY event_type,aggregate_sequence DESC
        """), {"run": run.id, "types": [step[3] for step in _TASK_EXECUTION_TRANSITIONS]})).tuples().all())
        if any(fact not in facts for _, _, _, fact in _TASK_EXECUTION_TRANSITIONS):
            return
        version = bound.task_version
        identifiers = {"taskId": str(run.task_id), "epicId": str(loaded.task_epic_id)}
        transitions = [(before, after, event, facts[fact]) for before, after, event, fact in _TASK_EXECUTION_TRANSITIONS]
        transitions.append(("REVIEW_PENDING", "COMPLETED", "task.completed", cause))
        for before, after, event_type, event_cause in transitions:
            details = identifiers | {"previousStatus": before, "currentStatus": after} if event_type == "task.state.changed" else identifiers
            appended = await append_event(
                session, PLAN_TASK_AGGREGATE, aggregate_id=run.task_id, organization_id=bound.organization_id, project_id=bound.project_id,
                operation_id=None, expected_version=version, changes={"status": after},
                spec=EventSpec(event_type, 1, "SYSTEM", source.correlation_id, (DOMAIN_DESTINATION,),
                    details, causation_id=event_cause, from_status=before, to_status=after),
            )
            version = appended.row_version
        await SqlAuditWriter(session).write(AuditRecord(
            action="PLAN_TASK_COMPLETED", outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
            organization_id=str(bound.organization_id), project_id=str(bound.project_id), resource_type="TASK", resource_id=str(run.task_id),
            request_id=str(source.correlation_id), policy_version=grant.policy_version,
            details={"workerRunId": str(run.id), "workerResultId": str(bound.worker_result_id), "decisionId": str(bound.command_id)},
        ))
        await complete_plan_operation(
            session, operation_id=run.operation_id, assignment_id=bound.assignment_id,
            task_event_id=appended.event_id, correlation_id=source.correlation_id, policy_version=grant.policy_version,
        )

    async def _audit(self, session: AsyncSession, loaded: _Loaded, grant: WorkerResultConsumerGrant, action: str, status: str) -> None:
        bound = loaded.binding
        await SqlAuditWriter(session).write(AuditRecord(action=action, outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
            organization_id=str(bound.organization_id), project_id=str(bound.project_id), resource_type="WORKER_RUN", resource_id=str(bound.worker_run_id),
            request_id=str(loaded.source.correlation_id), policy_version=grant.policy_version,
            details={"commandId": str(bound.command_id), "workerResultId": str(bound.worker_result_id), "status": status}))

    async def process_page(self, *, organization_id: UUID, project_id: UUID, stage: Stage, after: UUID | None, page_size: int) -> UUID | None:
        if stage not in {"SUBMISSION", "DECISION"} or type(page_size) is not int or not 1 <= page_size <= self._page_limit:
            raise ValueError("Result processing requires a configured stage and bounded page size.")
        # Only frozen SQL fragments vary by the trusted stage.
        table, identifier, predicate = (
            ("agents.worker_run_events", "event_id",
             "c.event_type='worker_run.result_submitted' AND w.status IN ('RESULT_SUBMITTED','VALIDATING','REVIEW_PENDING') "
             "AND w.derivation_reason IS DISTINCT FROM 'INDEPENDENT_REVIEW'")
            if stage == "SUBMISSION" else
            ("governance.manager_worker_result_decisions", "id", PENDING_DECISION_SQL)
        )
        async with asyncio.timeout(self._timeout), UnitOfWork(self._factory) as uow:
            await uow.with_tenant(organization_id, project_id)
            commands = list((await uow.session.scalars(text(f"""
                SELECT c.{identifier} FROM {table} c JOIN agents.worker_runs w ON w.id=c.worker_run_id
                JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=(w.id,w.started_with_readiness_evaluation_id)
                JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
                WHERE (w.organization_id,w.project_id)=(:org,:project) AND p.namespace=:namespace AND {predicate}
                  AND (CAST(:after AS uuid) IS NULL OR c.{identifier}>:after)
                ORDER BY c.{identifier} LIMIT :limit
            """), {"org": organization_id, "project": project_id, "namespace": self._namespace, "after": after, "limit": page_size + 1})).all())  # noqa: S608
        for command in commands[:page_size]:
            try:
                await self._execute(stage, command, organization_id, project_id)
            except ProblemError as error:
                if error.code not in _DEFER:
                    raise
                _OUTCOMES.add(1, {"stage": stage, "outcome": "deferred"})
            except (SQLAlchemyError, TimeoutError) as error:
                log.warning("Plan result processing deferred", extra={"error_class": type(error).__name__})
                _OUTCOMES.add(1, {"stage": stage, "outcome": "deferred"})
        return commands[page_size - 1] if len(commands) > page_size else None
