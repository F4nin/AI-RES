"""Persist a signed Manager opinion under the exact active, authorized Plan v2 assignment."""

from asyncio import timeout
from dataclasses import dataclass, replace
from datetime import datetime
from math import isfinite
from typing import Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import context_resources_current
from ai_res.application.manager_readiness_input import ManagerReadinessInputControl, PlanReadinessInput
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.iam.platform_credentials import PlatformAction, VerifiedPlatformCredential
from ai_res.modules.operations.execution_authority import PlatformExecution
from ai_res.orchestration.contracts import MANAGER_TASK_QUEUE, PLAN_EXECUTION_WORKFLOW, PLAN_WORKFLOW_CONTRACT_VERSION
from ai_res.platform.clock import utc_now
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision
from ai_res.platform.ports import AuditOutcome, AuditRecord, ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets


@dataclass(frozen=True, slots=True, repr=False)
class AssignedPlanWorkerDecision:
    assignment_id: UUID
    operation_id: UUID
    workflow_id: str
    workflow_run_id: UUID
    organization_id: UUID
    project_id: UUID
    decision: PlanWorkerReadinessDecision


@dataclass(frozen=True, slots=True, repr=False)
class PlanWorkerDecisionGrant:
    assigned: AssignedPlanWorkerDecision
    policy_version: str
    semantic_policy_version: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class RecordedPlanWorkerDecision:
    operation_id: UUID
    decision_id: UUID


class PlanWorkerDecisionPolicy(Protocol):
    async def authorize(self, assigned: AssignedPlanWorkerDecision) -> PlanWorkerDecisionGrant | None:
        """Authorize this action and the exact Worker selection and Context evidence for Manager."""
        ...

    async def revalidate(self, session: AsyncSession, grant: PlanWorkerDecisionGrant) -> bool:
        """Check current Policy and evidence ACL under the caller's tenant transaction."""
        ...


def _hidden() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Readiness decision unavailable.")


class ManagerReadinessControl:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], policy: PlanWorkerDecisionPolicy, *, timeout_seconds: float,
    ) -> None:
        if not isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Manager readiness requires a positive Policy timeout.")
        self._factory, self._policy, self._timeout = factory, policy, timeout_seconds

    async def record(
        self, credential: VerifiedPlatformCredential, execution: PlatformExecution, workflow_id: str,
        workflow_run_id: UUID, decision: PlanWorkerReadinessDecision, *, input_control: ManagerReadinessInputControl | None = None,
        input_hash: str | None = None,
    ) -> RecordedPlanWorkerDecision:
        if credential.issuer is not ServiceName.MANAGER_RUNTIME or credential.expires_at <= utc_now():
            raise _hidden()
        operation = execution.operation
        assigned = AssignedPlanWorkerDecision(
            credential.assignment_id, UUID(operation.operation_id), workflow_id, workflow_run_id,
            UUID(operation.organization_id), UUID(operation.project_id), decision,
        )
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(assigned.organization_id, assigned.project_id)
            snapshot = await self._check_binding(
                uow.session, assigned, credential, execution, input_control, input_hash, expires_at=credential.expires_at,
            )
            await self._check_context(uow.session, assigned)
        input_grant = None if input_control is None or snapshot is None else await input_control.authorize(snapshot)
        try:
            async with timeout(self._timeout):
                grant = await self._policy.authorize(assigned)
        except Exception:
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Readiness Policy unavailable.") from None
        if (not isinstance(grant, PlanWorkerDecisionGrant) or grant.assigned != assigned or not grant.policy_version
                or scan_secrets(grant.policy_version).found or grant.expires_at.utcoffset() is None
                or grant.semantic_policy_version != decision.semantic_policy_version):
            raise _hidden()

        expires_at = min(grant.expires_at, credential.expires_at)
        if input_grant is not None:
            expires_at = min(expires_at, input_grant.expires_at)
            if input_grant.input.valid_until is not None:
                expires_at = min(expires_at, input_grant.input.valid_until)
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(assigned.organization_id, assigned.project_id)
            session = uow.session
            current = await self._check_binding(session, assigned, credential, execution, input_control, input_hash, expires_at=expires_at)
            replay_after_commit = (
                snapshot is not None and snapshot.handoff_decision_id is not None and not snapshot.replay_only
                and current is not None and current.replay_only and replace(current, replay_only=False) == snapshot
            )
            if current != snapshot and not replay_after_commit:
                raise _hidden()
            if input_control is not None and input_grant is not None:
                await input_control.revalidate(session, input_grant)
            await self._check_context(session, assigned)
            try:
                async with timeout(self._timeout):
                    allowed = await self._policy.revalidate(session, grant)
            except Exception:
                raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Readiness Policy unavailable.") from None
            if allowed is not True:
                raise _hidden()
            await self._persist(
                session, assigned, grant, execution.correlation_id,
                decision_after=None if current is None else current.decision_after,
                replay_only=current is not None and current.replay_only,
                handoff_decision_id=None if current is None else current.handoff_decision_id,
            )
            if expires_at <= utc_now():
                raise _hidden()
        return RecordedPlanWorkerDecision(assigned.operation_id, decision.decision_id)

    async def _check_binding(
        self, session: AsyncSession, assigned: AssignedPlanWorkerDecision, credential: VerifiedPlatformCredential, execution: PlatformExecution,
        input_control: ManagerReadinessInputControl | None, input_hash: str | None, *, expires_at: datetime,
    ) -> PlanReadinessInput | None:
        has_input = await self._lock_binding(session, assigned, expires_at=expires_at)
        reservations = (await session.scalars(text("""
            SELECT m.id FROM agents.worker_coordination_manager_decisions m
            JOIN agents.worker_coordination_requests r
              ON (r.organization_id,r.project_id,r.source_worker_run_id,r.id)=(m.organization_id,m.project_id,m.source_worker_run_id,m.request_id)
            JOIN agents.worker_runs w ON (w.organization_id,w.project_id,w.id)=(m.organization_id,m.project_id,m.approved_child_run_id)
            WHERE (w.organization_id,w.project_id,w.operation_id,w.task_id,w.context_package_version_id)=
                  (:org,:project,:operation,:task,:context)
              AND m.id=m.handoff_disposition_ref AND (r.request_type,m.outcome)=('HANDOFF','APPROVE')
            LIMIT 2
        """), {"org": assigned.organization_id, "project": assigned.project_id, "operation": assigned.operation_id,
               "task": assigned.decision.task_id, "context": assigned.decision.context_package_version_id})).all()
        if len(reservations) > 1 or (reservations and not has_input):
            raise _hidden()
        if has_input:
            if input_control is None:
                raise _hidden()
            result = await input_control.ensure_matches_decision(
                session, credential, execution, assigned.workflow_id, assigned.workflow_run_id, assigned.decision, input_hash,
            )
            if result.handoff_decision_id != (reservations[0] if reservations else None):
                raise _hidden()
            return result
        if input_hash is not None:
            raise _hidden()
        return None

    async def _lock_binding(self, session: AsyncSession, assigned: AssignedPlanWorkerDecision, *, expires_at: datetime) -> bool:
        decision = assigned.decision
        params = {
            "org": assigned.organization_id, "project": assigned.project_id, "operation": assigned.operation_id,
            "assignment": assigned.assignment_id, "workflow": assigned.workflow_id, "run": assigned.workflow_run_id,
            "workflow_type": PLAN_EXECUTION_WORKFLOW, "major": PLAN_WORKFLOW_CONTRACT_VERSION, "queue": MANAGER_TASK_QUEUE,
            "action": PlatformAction.RECORD_WORKER_READINESS.value, "expires": expires_at, "task": decision.task_id,
            "task_version": decision.task_version, "plan": decision.plan_version_id, "item": decision.plan_item_id,
            "plan_hash": bytes.fromhex(decision.plan_hash), "context": decision.context_package_version_id,
            "definition": decision.worker_definition_version_id, "read_input": PlatformAction.READ_WORKER_READINESS_INPUT.value,
        }
        if await session.scalar(text("SHOW transaction_isolation")) != "read committed":
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Manager readiness requires read committed isolation.")
        # Cancellation and first Worker entry use the assignment before the Operation.
        parent = await session.scalar(text("""
            SELECT :read_input=ANY(allowed_actions) FROM platform.operation_execution_assignments
             WHERE (organization_id,project_id,operation_id,id,workflow_id,workflow_run_id)=
                   (:org,:project,:operation,:assignment,:workflow,:run)
               AND (workflow_type,workflow_contract_version,task_queue)=(:workflow_type,:major,:queue)
               AND start_admitted AND revoked_at IS NULL AND :action=ANY(allowed_actions) AND :expires>clock_timestamp()
             FOR SHARE
        """), params)
        if parent is None:
            raise _hidden()
        operation = await session.scalar(text("""
            SELECT id FROM operations.operations WHERE (organization_id,project_id,id)=(:org,:project,:operation)
              AND operation_type='PLAN_EXECUTION' AND status IN ('RUNNING','WAITING_FOR_DEPENDENCY')
            FOR NO KEY UPDATE
        """), params)
        if operation is None:
            raise _hidden()
        await session.execute(text("""
            SELECT pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS text),0))
        """), params)
        task = await session.scalar(text("""
            SELECT t.id FROM work.tasks t
            JOIN work.plan_item_tasks pi ON (pi.organization_id,pi.project_id,pi.operation_id,pi.task_id)=
                (t.organization_id,t.project_id,t.operation_id,t.id)
            JOIN work.plan_executions pe ON (pe.organization_id,pe.project_id,pe.operation_id)=
                (pi.organization_id,pi.project_id,pi.operation_id)
            JOIN work.plan_versions pv ON (pv.organization_id,pv.project_id,pv.id)=(pe.organization_id,pe.project_id,pe.plan_version_id)
            JOIN work.plans p ON (p.organization_id,p.project_id,p.id,p.epic_id)=(pv.organization_id,pv.project_id,pv.plan_id,t.epic_id)
            JOIN governance.plan_version_decisions d ON (d.organization_id,d.project_id,d.id,d.plan_version_id,d.content_hash)=
                (pv.organization_id,pv.project_id,pe.decision_id,pv.id,pv.content_hash)
            JOIN context.context_package_versions cv ON (cv.organization_id,cv.project_id,cv.id)=(t.organization_id,t.project_id,:context)
            JOIN context.context_packages cp ON (cp.organization_id,cp.project_id,cp.id)=(cv.organization_id,cv.project_id,cv.context_package_id)
            WHERE (t.organization_id,t.project_id,t.operation_id,t.id,t.row_version)=(:org,:project,:operation,:task,:task_version)
              AND t.status IN ('PROPOSED','READY','SCHEDULED','IN_PROGRESS')
              AND (pv.id,pv.content_hash,pi.item_id)=(:plan,:plan_hash,:item)
              AND pv.version_number=p.last_version AND d.decision='APPROVE' AND pi.item_id=ANY(d.approved_items)
              AND (cp.epic_id IS NULL OR cp.epic_id=t.epic_id) AND (cp.task_id IS NULL OR cp.task_id=t.id)
              AND EXISTS (SELECT 1 FROM agents.worker_definition_versions w WHERE w.id=:definition AND w.status='ACTIVE')
            FOR NO KEY UPDATE OF t FOR SHARE OF p
        """), params)
        if task is None:
            raise _hidden()
        return parent is True

    async def _check_context(self, session: AsyncSession, assigned: AssignedPlanWorkerDecision) -> None:
        decision = assigned.decision
        try:
            context = await ContextRepository(session).load(assigned.organization_id, assigned.project_id, decision.context_package_version_id)
        except ProblemError as error:
            if error.code is ErrorCode.STATE_TRANSITION_NOT_ALLOWED:
                raise _hidden() from None
            raise
        if (context.content_hash != decision.context_manifest_hash
                or not set(decision.evidence_refs) <= {item.ref.version_id for item in context.manifest.items}
                or not await context_resources_current(session, context, lock=True)):
            raise _hidden()

    async def _persist(
        self, session: AsyncSession, assigned: AssignedPlanWorkerDecision, grant: PlanWorkerDecisionGrant, correlation_id: UUID,
        *, decision_after: datetime | None, replay_only: bool, handoff_decision_id: UUID | None,
    ) -> None:
        decision = assigned.decision
        body = decision.model_dump(by_alias=True, mode="json")
        body["evidenceRefs"] = sorted(body["evidenceRefs"])
        params = {
            "org": assigned.organization_id, "project": assigned.project_id, "operation": assigned.operation_id, "id": decision.decision_id,
            "assignment": assigned.assignment_id, "run": assigned.workflow_run_id, "item": decision.plan_item_id,
            "body": canonical_json(body), "policy": grant.policy_version,
        }
        inserted = await session.scalar(text("""
            INSERT INTO governance.plan_worker_readiness_decisions(organization_id,project_id,operation_id,id,
                assignment_id,workflow_run_id,plan_item_id,decision,policy_version)
            SELECT :org,:project,:operation,:id,:assignment,:run,:item,CAST(:body AS jsonb),:policy
            WHERE NOT :replay_only
            ON CONFLICT (organization_id,project_id,id) DO NOTHING
            RETURNING recorded_at
        """), params | {"replay_only": replay_only})
        if inserted is None:
            same = await session.scalar(text("""
                SELECT id FROM governance.plan_worker_readiness_decisions WHERE (organization_id,project_id,id)=(:org,:project,:id)
                  AND (operation_id,assignment_id,workflow_run_id,plan_item_id,decision)=
                      (:operation,:assignment,:run,:item,CAST(:body AS jsonb))
                  AND (CAST(:derived_at AS timestamptz) IS NULL OR recorded_at>:derived_at)
            """), params | {"derived_at": decision_after})
            if same is None:
                raise ProblemError(ErrorCode.AGGREGATE_VERSION_CONFLICT, "A readiness decision ID is already bound.")
            return
        if decision_after is not None and inserted <= decision_after:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "The readiness decision timestamp could not be established.")
        details = {"decisionId": str(decision.decision_id), "outcome": decision.outcome}
        if handoff_decision_id is not None:
            details["handoffDecisionId"] = str(handoff_decision_id)
        await SqlAuditWriter(session).write(AuditRecord(
            action="MANAGER_WORKER_READINESS_RECORDED", outcome=AuditOutcome.SUCCEEDED,
            actor_type="MANAGER", actor_id=str(assigned.assignment_id), resource_type="TASK", resource_id=str(decision.task_id),
            organization_id=str(assigned.organization_id), project_id=str(assigned.project_id), request_id=str(correlation_id),
            policy_version=grant.policy_version, details=details,
        ))
