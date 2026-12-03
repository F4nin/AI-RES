"""Read one explicitly configured Plan item for an assigned Manager assessment."""

import json
import re
from asyncio import timeout
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from math import isfinite
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import context_resources_current
from ai_res.application.plan_acceptance_policy import PlanAcceptanceBinding
from ai_res.application.plan_execution import is_plan_materialization_wait
from ai_res.application.plan_verification_plan import PlanVerificationConfig, _author, _qa_available
from ai_res.application.worker_coordination_authority import CoordinationRunScope, HandoffGateReservation, lock_handoff_gate_reservation
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.context.types import ContextItemKind
from ai_res.modules.iam.platform_credentials import PlatformAction, VerifiedPlatformCredential
from ai_res.modules.operations.execution_authority import PlatformExecution
from ai_res.modules.rules.types import canonical_hash
from ai_res.modules.tasks.plan_versions import PlanSnapshot
from ai_res.orchestration.contracts import MANAGER_TASK_QUEUE, PLAN_EXECUTION_WORKFLOW, PLAN_WORKFLOW_CONTRACT_VERSION
from ai_res.platform.clock import utc_now
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision
from ai_res.platform.ports import AuditOutcome, AuditRecord, ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets


@dataclass(frozen=True, slots=True)
class ManagerReadinessInputConfig:
    plan: PlanAcceptanceBinding
    worker_definition_version_id: UUID
    context_package_version_id: UUID
    semantic_policy_version: str
    max_input_bytes: int

    def __post_init__(self) -> None:
        if (not isinstance(self.plan, PlanAcceptanceBinding)
                or not all(isinstance(ref, UUID) for ref in (self.worker_definition_version_id, self.context_package_version_id))):
            raise ValueError("Readiness input requires exact configured references.")
        if type(self.max_input_bytes) is not int or self.max_input_bytes < 1:
            raise ValueError("Readiness input requires an explicit byte limit.")
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}", self.semantic_policy_version)
                or scan_secrets(self.semantic_policy_version).found):
            raise ValueError("Readiness input requires an exact semantic Policy version.")


@dataclass(frozen=True, slots=True)
class HandoffReadinessInputConfig:
    worker_definition_version_id: UUID
    context_package_version_id: UUID
    max_request_age: timedelta

    def __post_init__(self) -> None:
        if (not all(isinstance(ref, UUID) for ref in (self.worker_definition_version_id, self.context_package_version_id))
                or not isinstance(self.max_request_age, timedelta) or self.max_request_age <= timedelta(0)):
            raise ValueError("HANDOFF readiness input requires exact configured references and request age.")


@dataclass(frozen=True, slots=True)
class _HandoffInputReservation:
    decision_id: UUID
    decided_at: datetime
    valid_until: datetime


@dataclass(frozen=True, slots=True, repr=False)
class PlanReadinessInput:
    assignment_id: UUID
    workflow_run_id: UUID
    organization_id: UUID
    project_id: UUID
    task_id: UUID
    serialized_snapshot: str
    decision_after: datetime | None
    replay_only: bool
    handoff_decision_id: UUID | None = None
    valid_until: datetime | None = None


@dataclass(frozen=True, slots=True, repr=False)
class PlanReadinessInputGrant:
    input: PlanReadinessInput
    expires_at: datetime
    policy_version: str
    allow_text: bool


class PlanReadinessInputPolicy(Protocol):
    async def authorize(self, assigned: PlanReadinessInput) -> PlanReadinessInputGrant | None:
        """Authorize the exact content, current classification, evidence ACL and egress boundary."""
        ...

    async def revalidate(self, session: AsyncSession, grant: PlanReadinessInputGrant) -> bool:
        """Lock and recheck current authority inside the tenant transaction."""
        ...


def _hidden() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Readiness input unavailable.")


class ManagerReadinessInputControl:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], policy: PlanReadinessInputPolicy,
        config: ManagerReadinessInputConfig, *, timeout_seconds: float, verification: PlanVerificationConfig | None = None,
        handoff: HandoffReadinessInputConfig | None = None,
    ) -> None:
        if not isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Readiness input requires a positive Policy timeout.")
        self._factory, self._policy, self._config, self._timeout = factory, policy, config, timeout_seconds
        if verification is not None and (verification.qa_definition_version_id == config.worker_definition_version_id
                                         or verification.qa_context_version_id == config.context_package_version_id):
            raise ValueError("Independent QA requires its own Definition and Context.")
        self._verification = verification
        if handoff is not None and (not isinstance(handoff, HandoffReadinessInputConfig)
                or handoff.context_package_version_id == config.context_package_version_id
                or (verification is not None and handoff.context_package_version_id == verification.qa_context_version_id)):
            raise ValueError("HANDOFF readiness requires a distinct configured Context.")
        self._handoff = handoff

    async def read(
        self, credential: VerifiedPlatformCredential, execution: PlatformExecution, workflow_id: str, workflow_run_id: UUID,
    ) -> dict[str, Any]:
        if credential.issuer is not ServiceName.MANAGER_RUNTIME or credential.expires_at <= utc_now():
            raise _hidden()
        org, project = UUID(execution.operation.organization_id), UUID(execution.operation.project_id)
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(org, project)
            assigned = await self._resolve(uow.session, credential, execution, workflow_id, workflow_run_id)
        if assigned is None:
            return {"operationId": execution.operation.operation_id, "status": "WAITING"}
        grant = await self.authorize(assigned)
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(org, project)
            if await self._resolve(uow.session, credential, execution, workflow_id, workflow_run_id) != assigned:
                raise _hidden()
            await self.revalidate(uow.session, grant)
            if credential.expires_at <= utc_now():
                raise _hidden()
            await SqlAuditWriter(uow.session).write(AuditRecord(
                action="MANAGER_WORKER_READINESS_INPUT_READ", outcome=AuditOutcome.SUCCEEDED,
                actor_type="MANAGER", actor_id=str(assigned.assignment_id), resource_type="TASK", resource_id=str(assigned.task_id),
                organization_id=str(assigned.organization_id), project_id=str(assigned.project_id),
                request_id=str(execution.correlation_id), policy_version=grant.policy_version,
                details=None if assigned.handoff_decision_id is None else {"handoffDecisionId": str(assigned.handoff_decision_id)},
            ))
            if (min(grant.expires_at, credential.expires_at) <= utc_now()
                    or (assigned.valid_until is not None and assigned.valid_until <= utc_now())):
                raise _hidden()
        return dict(json.loads(assigned.serialized_snapshot))

    async def authorize(self, assigned: PlanReadinessInput) -> PlanReadinessInputGrant:
        try:
            async with timeout(self._timeout):
                grant = await self._policy.authorize(assigned)
        except Exception:
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Readiness input Policy unavailable.") from None
        if (not isinstance(grant, PlanReadinessInputGrant) or grant.input != assigned or grant.allow_text is not True
                or not grant.policy_version or scan_secrets(grant.policy_version).found or grant.expires_at.utcoffset() is None
                or grant.expires_at <= utc_now()):
            raise _hidden()
        return grant

    async def revalidate(self, session: AsyncSession, grant: PlanReadinessInputGrant) -> None:
        try:
            async with timeout(self._timeout):
                allowed = await self._policy.revalidate(session, grant)
        except Exception:
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Readiness input Policy unavailable.") from None
        if (allowed is not True or grant.expires_at <= utc_now()
                or (grant.input.valid_until is not None and grant.input.valid_until <= utc_now())):
            raise _hidden()

    async def ensure_matches_decision(
        self, session: AsyncSession, credential: VerifiedPlatformCredential, execution: PlatformExecution, workflow_id: str, workflow_run_id: UUID,
        decision: PlanWorkerReadinessDecision, input_hash: str | None,
    ) -> PlanReadinessInput:
        assigned = await self._resolve(
            session, credential, execution, workflow_id, workflow_run_id, include_assessed=True,
            primary_receipt=decision.worker_definition_version_id == self._config.worker_definition_version_id,
            handoff_receipt=self._handoff is not None and (
                decision.worker_definition_version_id, decision.context_package_version_id,
            ) == (self._handoff.worker_definition_version_id, self._handoff.context_package_version_id),
        )
        if assigned is None:
            raise _hidden()
        payload = json.loads(assigned.serialized_snapshot)
        refs = decision.model_dump(mode="json", by_alias=True, exclude={"evidence_refs", "decision_id", "outcome"})
        if payload["inputSha256"] != input_hash or any(payload[key] != value for key, value in refs.items()) or not set(decision.evidence_refs) <= {
            UUID(item["versionId"]) for item in payload["evidence"]
        }:
            raise _hidden()
        return assigned

    async def _resolve(
        self, session: AsyncSession, credential: VerifiedPlatformCredential, execution: PlatformExecution, workflow_id: str, workflow_run_id: UUID,
        *, include_assessed: bool = False, primary_receipt: bool = False, handoff_receipt: bool | None = None,
    ) -> PlanReadinessInput | None:
        ref, config = execution.operation, self._config
        org, project, operation_id = UUID(ref.organization_id), UUID(ref.project_id), UUID(ref.operation_id)
        params = {
            "org": org, "project": project, "operation": operation_id, "assignment": credential.assignment_id,
            "workflow": workflow_id, "run": workflow_run_id, "workflow_type": PLAN_EXECUTION_WORKFLOW,
            "major": PLAN_WORKFLOW_CONTRACT_VERSION, "queue": MANAGER_TASK_QUEUE, "expires": credential.expires_at,
            "actions": [PlatformAction.READ_WORKER_READINESS_INPUT.value, PlatformAction.RECORD_WORKER_READINESS.value],
            "plan": config.plan.plan_version_id, "hash": bytes.fromhex(config.plan.plan_hash), "item": config.plan.plan_item_id,
            "context": config.context_package_version_id, "definition": config.worker_definition_version_id,
        }
        if await session.scalar(text("SHOW transaction_isolation")) != "read committed":
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Readiness input requires read committed isolation.")
        parent = await session.scalar(text("""
            SELECT id FROM platform.operation_execution_assignments
            WHERE (organization_id,project_id,operation_id,id,workflow_id,workflow_run_id)=
                (:org,:project,:operation,:assignment,:workflow,:run)
              AND (workflow_type,workflow_contract_version,task_queue)=(:workflow_type,:major,:queue)
              AND start_admitted AND revoked_at IS NULL AND CAST(:actions AS text[]) <@ allowed_actions AND :expires>clock_timestamp()
            FOR SHARE
        """), params)
        operation = await session.scalar(text("""
            SELECT status FROM operations.operations WHERE (organization_id,project_id,id)=(:org,:project,:operation)
              AND operation_type='PLAN_EXECUTION' AND status IN ('RUNNING','WAITING_FOR_DEPENDENCY')
            FOR NO KEY UPDATE
        """), params) if parent is not None else None
        if operation is None:
            raise _hidden()
        if operation == "WAITING_FOR_DEPENDENCY" and not await is_plan_materialization_wait(session, operation_id, execution.correlation_id):
            return None
        attempt = await _latest_attempt(session, params)
        reservation = None
        if self._handoff is not None and operation == "RUNNING" and handoff_receipt is not False:
            reservation = await self._handoff_reservation(session, org, project, operation_id, credential.assignment_id, attempt)
        if handoff_receipt is True and reservation is None:
            return None
        submitted = None if primary_receipt or reservation is not None else await self._qa_submission(session, params, attempt)
        if submitted is None and not primary_receipt and handoff_receipt is not True and reservation is None and self._handoff is not None:
            # The successor took over all remaining work of its stopped source, so its own result owes the same independent QA.
            successor = await self._handoff_successor(session, params, org, project, operation_id)
            if successor is not None:
                submitted = await self._qa_submission(
                    session, params, successor, author_definition=self._handoff.worker_definition_version_id,
                    author_context=self._handoff.context_package_version_id,
                )
                if submitted is not None:
                    attempt = successor
        if reservation is not None:
            assert self._handoff is not None
            config = replace(config, worker_definition_version_id=self._handoff.worker_definition_version_id,
                             context_package_version_id=self._handoff.context_package_version_id)
            params.update(definition=config.worker_definition_version_id, context=config.context_package_version_id)
        if submitted is not None:
            assert self._verification is not None
            config = replace(config, worker_definition_version_id=self._verification.qa_definition_version_id,
                             context_package_version_id=self._verification.qa_context_version_id)
            params.update(definition=config.worker_definition_version_id, context=config.context_package_version_id)
        await session.execute(text("""
            SELECT pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS text),0))
        """), params)
        row = (await session.execute(text("""
            SELECT t.id,t.row_version,t.title,t.description,t.task_type,t.acceptance_criteria,v.snapshot,d.approved_items
            FROM work.tasks t JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                (t.organization_id,t.project_id,t.operation_id,t.id)
            JOIN work.plan_executions e ON (e.organization_id,e.project_id,e.operation_id)=(t.organization_id,t.project_id,t.operation_id)
            JOIN work.plan_versions v ON (v.organization_id,v.project_id,v.id)=(e.organization_id,e.project_id,e.plan_version_id)
            JOIN work.plans p ON (p.organization_id,p.project_id,p.id,p.epic_id,p.last_version)=
                (v.organization_id,v.project_id,v.plan_id,t.epic_id,v.version_number)
            JOIN governance.plan_version_decisions d ON (d.organization_id,d.project_id,d.id,d.plan_version_id,d.content_hash)=
                (e.organization_id,e.project_id,e.decision_id,v.id,v.content_hash)
            JOIN work.epics epic ON (epic.organization_id,epic.project_id,epic.id)=(t.organization_id,t.project_id,t.epic_id)
            JOIN project.projects project ON (project.organization_id,project.id)=(t.organization_id,t.project_id)
            JOIN context.context_packages cp ON (cp.organization_id,cp.project_id,cp.current_version_id)=
                (t.organization_id,t.project_id,:context)
            WHERE (t.organization_id,t.project_id,t.operation_id)=(:org,:project,:operation)
              AND (v.id,v.content_hash,item.item_id)=(:plan,:hash,:item)
              AND (t.status='READY' OR ((:qa OR :handoff) AND t.status IN ('SCHEDULED','IN_PROGRESS')))
              AND project.status='ACTIVE' AND epic.status='ACTIVE'
              AND d.decision='APPROVE' AND item.item_id=ANY(d.approved_items)
              AND EXISTS (
                  SELECT 1 FROM work.plan_version_events approved WHERE approved.plan_version_id=v.id AND approved.actor_id=d.approver_id
                    AND (approved.event_type,approved.schema_version,approved.actor_type)=('plan.version.approved',1,'USER')
              )
              AND (cp.epic_id IS NULL OR cp.epic_id=t.epic_id) AND (cp.task_id IS NULL OR cp.task_id=t.id)
              AND EXISTS (SELECT 1 FROM agents.worker_definition_versions w
                  JOIN agents.worker_definitions d ON d.id=w.worker_definition_id
                  WHERE w.id=:definition AND w.status='ACTIVE' AND (NOT :qa OR d.worker_role='QUALITY_ASSURANCE'))
            FOR SHARE OF t,p,epic,project,cp
        """), params | {"qa": submitted is not None, "handoff": reservation is not None})).one_or_none()
        if row is None or canonical_hash(row.snapshot) != config.plan.plan_hash:
            return None
        try:
            snapshot = PlanSnapshot.model_validate(row.snapshot)
            snapshot.graph().validate_approval(frozenset(row.approved_items))
        except ValueError:
            return None
        item = next((item for item in snapshot.items if item.id == config.plan.plan_item_id), None)
        if (item is None or not item.expected_output or not item.expected_output.strip() or not item.acceptance_criteria
                or (item.title, item.description, item.task_type, list(item.acceptance_criteria))
                != (row.title, row.description, row.task_type, row.acceptance_criteria)
                or canonical_hash(list(item.acceptance_criteria)) != config.plan.criteria_hash):
            return None
        predecessors = (await session.execute(text("""
            SELECT mapped.item_id,parent.status
            FROM work.task_dependencies dependency
            JOIN work.tasks parent ON (parent.organization_id,parent.project_id,parent.id)=
                (dependency.organization_id,dependency.project_id,dependency.depends_on_task_id)
            LEFT JOIN work.plan_item_tasks mapped ON (mapped.organization_id,mapped.project_id,mapped.operation_id,mapped.task_id)=
                (parent.organization_id,parent.project_id,:operation,parent.id)
            WHERE (dependency.organization_id,dependency.project_id,dependency.task_id)=(:org,:project,:task)
            ORDER BY parent.id FOR SHARE OF parent
        """), params | {"task": row.id})).all()
        if {parent.item_id for parent in predecessors} != set(item.predecessors) or any(parent.status != "COMPLETED" for parent in predecessors):
            return None
        if submitted is not None:
            assert attempt is not None and self._verification is not None
            author = await _author(session, attempt.id)
            if author is None or not await _qa_available(session, author, self._verification):
                return None
        # WorkerResult submission takes an Operation share lock before
        # locking its Run and Task. The Operation lock stabilizes the phase.
        # Once the current author has started, only a verified QA obligation
        # can open a new input. Exact PRIMARY replays still validate their hash.
        replay_only = reservation is None and self._verification is not None and submitted is None and attempt is not None and attempt.started
        if replay_only and not include_assessed:
            return None
        return await self._input(session, credential, workflow_run_id, org, project, operation_id, row.id, row.row_version,
                                 item.acceptance_criteria, item.expected_output, config=config, attempt=attempt,
                                 submitted=submitted, include_assessed=include_assessed, replay_only=replay_only, reservation=reservation)

    async def _handoff_reservation(
        self, session: AsyncSession, org: UUID, project: UUID, operation: UUID, assignment: UUID, attempt: Row[Any] | None,
    ) -> _HandoffInputReservation | None:
        config = self._handoff
        if config is None or attempt is None or not attempt.started or attempt.status != "RUNNING":
            return None
        rows = (await session.execute(text("""
            SELECT decision.id,decision.decided_at,child.id AS child_id,budget.grant_id
            FROM agents.worker_coordination_manager_decisions decision
            JOIN agents.worker_coordination_requests request ON
                (request.organization_id,request.project_id,request.source_worker_run_id,request.id)=
                (decision.organization_id,decision.project_id,decision.source_worker_run_id,decision.request_id)
            JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.id)=
                (decision.organization_id,decision.project_id,decision.approved_child_run_id)
            JOIN execution.worker_run_budgets budget ON (budget.organization_id,budget.project_id,budget.worker_run_id)=
                (child.organization_id,child.project_id,child.id)
            WHERE (decision.organization_id,decision.project_id,decision.manager_id,decision.source_worker_run_id)=
                  (:org,:project,:assignment,:source)
              AND decision.id=decision.handoff_disposition_ref AND (request.request_type,decision.outcome)=('HANDOFF','APPROVE')
              AND (child.operation_id,child.context_package_version_id,child.worker_definition_version_id)=(:operation,:context,:definition)
            ORDER BY decision.decided_at DESC LIMIT 2
        """), {"org": org, "project": project, "assignment": assignment, "source": attempt.id,
               "operation": operation, "context": config.context_package_version_id, "definition": config.worker_definition_version_id})).all()
        if len(rows) != 1:
            return None
        row = rows[0]
        # DOC-089 already hashes the exact Context version. Reject its reuse by
        # another reservation in this Operation so old input digests cannot transfer.
        reused = await session.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM agents.worker_coordination_manager_decisions other
                JOIN agents.worker_runs child ON (child.organization_id,child.project_id,child.id)=
                    (other.organization_id,other.project_id,other.approved_child_run_id)
                WHERE (child.organization_id,child.project_id,child.operation_id,child.context_package_version_id)=
                      (:org,:project,:operation,:context)
                  AND other.id<>:decision
            )
        """), {"org": org, "project": project, "operation": operation, "context": config.context_package_version_id, "decision": row.id})
        if reused or not isinstance(row.decided_at, datetime):
            return None
        scope = CoordinationRunScope(org, project, operation, row.child_id, row.grant_id)
        try:
            source_expiry = await lock_handoff_gate_reservation(session, scope, assignment, HandoffGateReservation(row.id, config.max_request_age))
        except ProblemError as error:
            if error.code is not ErrorCode.ACCESS_DENIED:
                raise
            return None
        child_expiry = await session.scalar(text("""
            SELECT least(g.expires_at,w.deadline_at) FROM agents.worker_runs w JOIN execution.worker_run_grants g
              ON (g.organization_id,g.project_id,g.worker_run_id)=(w.organization_id,w.project_id,w.id)
            WHERE (w.organization_id,w.project_id,w.operation_id,w.id,g.id)=(:org,:project,:operation,:run,:grant)
              AND g.revoked_at IS NULL AND least(g.expires_at,w.deadline_at)>clock_timestamp()
            FOR NO KEY UPDATE OF w FOR SHARE OF g
        """), scope.params())
        if not isinstance(child_expiry, datetime):
            return None
        return _HandoffInputReservation(row.id, row.decided_at, min(source_expiry, child_expiry))

    async def _handoff_successor(
        self, session: AsyncSession, params: dict[str, Any], org: UUID, project: UUID, operation: UUID,
    ) -> Row[Any] | None:
        """Open QA only for one started successor of a single-hop HANDOFF."""
        handoff = self._handoff
        assert handoff is not None
        rows = (await session.execute(text("""
            SELECT w.id,w.status,true AS started,CAST(NULL AS timestamptz) AS occurred_at,
                   source.status='CANCELLED'
                   AND (w.worker_definition_version_id,w.context_package_version_id)=(:definition,:context)
                   AND NOT EXISTS (
                       SELECT 1 FROM agents.worker_runs later
                       WHERE (later.organization_id,later.project_id,later.operation_id,later.task_id)=
                             (w.organization_id,w.project_id,w.operation_id,w.task_id)
                         AND later.derivation_reason='REWORK' AND later.derived_from_worker_run_id=w.id
                   )
                   AND NOT EXISTS (
                       SELECT 1 FROM agents.worker_coordination_executions link
                       WHERE (link.organization_id,link.project_id)=(e.organization_id,e.project_id)
                         AND link.run_purpose='HANDOFF'
                         AND (link.child_worker_run_id=source.id OR link.parent_worker_run_id=w.id)
                   ) AS eligible
            FROM agents.worker_coordination_executions e
            JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.id,w.started_with_readiness_evaluation_id)=
                (e.organization_id,e.project_id,e.child_worker_run_id,e.child_evaluation_id)
            JOIN agents.worker_runs source ON (source.organization_id,source.project_id,source.id,source.operation_id,source.task_id)=
                (e.organization_id,e.project_id,e.parent_worker_run_id,w.operation_id,w.task_id)
            JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                (w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN agents.worker_coordination_manager_decisions decision ON
                (decision.organization_id,decision.project_id,decision.source_worker_run_id,decision.request_id,decision.id)=
                (e.organization_id,e.project_id,e.parent_worker_run_id,e.coordination_request_id,e.manager_decision_id)
            JOIN agents.worker_coordination_requests request ON
                (request.organization_id,request.project_id,request.source_worker_run_id,request.id,request.task_id)=
                (decision.organization_id,decision.project_id,decision.source_worker_run_id,decision.request_id,w.task_id)
            WHERE (e.organization_id,e.project_id,w.operation_id)=(:org,:project,:operation) AND e.run_purpose='HANDOFF'
              AND item.item_id=:item AND decision.manager_id=:assignment AND decision.id=decision.handoff_disposition_ref
              AND (request.request_type,decision.outcome)=('HANDOFF','APPROVE')
              AND w.id=decision.approved_child_run_id
            LIMIT 2
        """), {"org": org, "project": project, "operation": operation, "item": params["item"],
               "assignment": params["assignment"], "definition": handoff.worker_definition_version_id, "context": handoff.context_package_version_id})).all()
        # A configured Context must never hide a second started successor.
        return rows[0] if len(rows) == 1 and rows[0].eligible else None

    async def _qa_submission(
        self, session: AsyncSession, params: dict[str, Any], attempt: Row[Any] | None,
        *, author_definition: UUID | None = None, author_context: UUID | None = None,
    ) -> datetime | None:
        qa = self._verification
        if qa is None or attempt is None or not attempt.started or attempt.status not in {
            "RESULT_SUBMITTED", "VALIDATING", "REVIEW_PENDING", "QA_PENDING",
        }:
            return None
        submitted = await session.scalar(text("""
            SELECT submitted.occurred_at
            FROM agents.worker_runs w
            JOIN execution.readiness_evaluations gate ON (gate.worker_run_id,gate.id)=(w.id,w.started_with_readiness_evaluation_id)
            JOIN governance.worker_verification_plans plan ON
                (plan.organization_id,plan.project_id,plan.source_worker_run_id,plan.source_task_id,plan.source_context_version_id)=
                (w.organization_id,w.project_id,w.id,w.task_id,w.context_package_version_id)
            JOIN agents.worker_results result ON (result.organization_id,result.project_id,result.worker_run_id)=
                (w.organization_id,w.project_id,w.id) AND result.id::text=w.result_ref->>'id'
            JOIN agents.worker_run_events submitted ON submitted.worker_run_id=w.id
              AND (submitted.event_type,submitted.schema_version,submitted.actor_type,submitted.actor_id)=
                  ('worker_run.result_submitted',1,'WORKER',w.id)
              AND submitted.data->>'resultRef'=result.id::text
              AND submitted.data->>'contentChecksum'=encode(result.payload_hash,'hex')
            WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:source)
              AND (w.worker_definition_version_id,w.context_package_version_id)=(:author_definition,:author_context)
              AND (gate.evaluation_status,gate.gate_outcome)=('COMPLETED','READY')
              AND result.contract_version=w.output_contract_version AND result.payload->>'resultStatus'='COMPLETED'
              AND (plan.qa_definition_version_id,plan.qa_context_version_id,plan.model_profile_id,plan.criteria_hash)=
                  (:qa_definition,:qa_context,:model,:criteria)
              AND plan.independent_qa_required AND plan.configuration=CAST(:configuration AS jsonb)
        """), params | {"source": attempt.id, "author_definition": author_definition or self._config.worker_definition_version_id,
                        "author_context": author_context or self._config.context_package_version_id, "qa_definition": qa.qa_definition_version_id,
                        "qa_context": qa.qa_context_version_id, "model": qa.model_profile_id,
                        "criteria": bytes.fromhex(self._config.plan.criteria_hash), "configuration": canonical_json(qa.metadata())})
        return submitted if isinstance(submitted, datetime) else None

    async def _input(
        self, session: AsyncSession, credential: VerifiedPlatformCredential, workflow_run_id: UUID, org: UUID, project: UUID,
        operation: UUID, task: UUID, version: int, criteria: tuple[str, ...], expected_output: str,
        *, config: ManagerReadinessInputConfig, attempt: Row[Any] | None, submitted: datetime | None, include_assessed: bool, replay_only: bool,
        reservation: _HandoffInputReservation | None = None,
    ) -> PlanReadinessInput | None:
        try:
            context = await ContextRepository(session).load(org, project, config.context_package_version_id)
        except ProblemError as error:
            if error.code in {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.STATE_TRANSITION_NOT_ALLOWED}:
                return None
            raise
        if (any(item.ref.kind is not ContextItemKind.REQUIREMENT_VERSION for item in context.manifest.items)
                or not await context_resources_current(session, context, lock=True)):
            return None
        tuple_refs = {
            "taskId": str(task), "taskVersion": version, "planVersionId": str(config.plan.plan_version_id),
            "planItemId": str(config.plan.plan_item_id), "planHash": config.plan.plan_hash,
            "contextPackageVersionId": str(context.version_id), "contextManifestHash": context.content_hash,
            "workerDefinitionVersionId": str(config.worker_definition_version_id), "semanticPolicyVersion": config.semantic_policy_version,
        }
        derived_at = None if attempt is None else attempt.occurred_at
        decision_after = reservation.decided_at if reservation is not None else submitted if submitted is not None else derived_at
        assessed = await session.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM governance.plan_worker_readiness_decisions
                WHERE (organization_id,project_id,operation_id,assignment_id,workflow_run_id,plan_item_id)=
                    (:org,:project,:operation,:assignment,:run,:item) AND decision @> CAST(:tuple AS jsonb)
                  AND (CAST(:derived_at AS timestamptz) IS NULL OR recorded_at>:derived_at)
            )
        """), {"org": org, "project": project, "operation": operation, "assignment": credential.assignment_id,
               "run": workflow_run_id, "item": config.plan.plan_item_id, "tuple": canonical_json(tuple_refs), "derived_at": decision_after})
        if assessed and not include_assessed:
            return None
        body = tuple_refs | {
            "operationId": str(operation), "status": "AVAILABLE", "acceptanceCriteria": list(criteria), "expectedOutput": expected_output,
            "evidence": [{"requirementId": str(item.object_id), "versionId": str(item.ref.version_id), "checksum": item.content_digest}
                         for item in context.manifest.items],
        }
        if reservation is None and attempt is not None and derived_at is not None:
            body["reworkWorkerRunId"] = str(attempt.id)
        serialized = canonical_json(body | {"inputSha256": canonical_hash(body)})
        if len(serialized) > config.max_input_bytes or any(not criterion.strip() for criterion in criteria):
            return None
        for value in (*criteria, expected_output):
            try:
                value.encode("utf-8")
            except UnicodeError:
                return None
            if any(ord(character) < 32 and character not in "\n\r\t" for character in value) or scan_secrets(value).found:
                return None
        return PlanReadinessInput(
            credential.assignment_id, workflow_run_id, org, project, task, serialized, decision_after,
            replay_only or (reservation is not None and assessed is True),
            handoff_decision_id=None if reservation is None else reservation.decision_id,
            valid_until=None if reservation is None else reservation.valid_until,
        )


async def _latest_attempt(session: AsyncSession, params: dict[str, Any]) -> Row[Any] | None:
    return (await session.execute(text("""
        SELECT w.id,w.status,w.started_with_readiness_evaluation_id IS NOT NULL AS started,derived.occurred_at
        FROM work.plan_item_tasks item
        JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.operation_id,w.task_id)=
            (item.organization_id,item.project_id,item.operation_id,item.task_id)
        LEFT JOIN agents.worker_run_events derived ON (derived.worker_run_id,derived.aggregate_sequence)=(w.id,2)
          AND w.derivation_reason='REWORK' AND derived.event_type='worker_run.derived'
        WHERE (item.organization_id,item.project_id,item.operation_id,item.item_id)=(:org,:project,:operation,:item)
          AND (w.attempt_number=1 OR w.derivation_reason='REWORK')
        ORDER BY w.attempt_number DESC LIMIT 1
    """), params)).one_or_none()
