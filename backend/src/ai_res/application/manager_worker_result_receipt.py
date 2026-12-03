"""NCP31: recover one exact assigned immutable Result reference, without content.

WAITING attests only absence of a saved receipt, including before first start.
FOUND additionally requires the guarded submission function's persisted WORKER
fact, checksum and native admitted start/input binding. The private submission
receipt table remains inaccessible to the API pool. In opt-in mode TERMINAL
confirms a committed reconciliation of this exact Run and dispatch. This
control only reads and applies the existing Manager receipt Policy.
"""

import asyncio
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from opentelemetry import metrics
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import context_evidence_refs, context_resources_current, worker_context_resources
from ai_res.application.reconcile_worker_activity import WORKER_ACTIVITY_RECONCILED
from ai_res.db.session import UnitOfWork
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.iam.platform_credentials import PlatformAction, VerifiedPlatformCredential
from ai_res.modules.rules.types import canonical_hash
from ai_res.modules.tasks.plan_versions import PlanSnapshot
from ai_res.orchestration.contracts import OperationRef
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets

_ACTION = "manager.read_worker_result_receipt"
_READS = metrics.get_meter(__name__).create_counter("ai_res.manager.worker_result_receipt.read")


@dataclass(frozen=True, slots=True, repr=False)
class AssignedWorkerResultReceiptCommand:
    operation_id: UUID
    workflow_id: str
    workflow_run_id: UUID
    action: PlatformAction
    worker_run_id: UUID
    worker_dispatch_assignment_id: UUID
    readiness_evaluation_id: UUID
    include_terminal: bool = False


@dataclass(frozen=True, slots=True, repr=False)
class WorkerResultReceiptPolicyInput:
    assignment_id: UUID
    organization_id: UUID
    project_id: UUID
    command: AssignedWorkerResultReceiptCommand
    task_id: UUID
    context_version_id: UUID
    classification: str
    resources: frozenset[str]
    worker_result_id: UUID | None
    facts_hash: str
    terminal: bool = False


@dataclass(frozen=True, slots=True, repr=False)
class WorkerResultReceiptPolicyGrant:
    binding: WorkerResultReceiptPolicyInput
    policy_version: str
    expires_at: datetime
    allowed_resources: frozenset[str]


class WorkerResultReceiptPolicy(Protocol):
    async def authorize(self, binding: WorkerResultReceiptPolicyInput) -> WorkerResultReceiptPolicyGrant | None:
        """Authorize exact Manager/tenant/Task/Context/classification/object ACL outside UoW."""
        ...

    async def revalidate(self, session: AsyncSession, grant: WorkerResultReceiptPolicyGrant) -> bool:
        """DB-only fresh ACL/Policy check in the protected final tenant transaction."""
        ...


def _hidden() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Assigned Worker result receipt unavailable.")


class ManagerWorkerResultReceiptControl:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], policy: WorkerResultReceiptPolicy, *, timeout_seconds: float,
    ) -> None:
        if (not callable(getattr(policy, "authorize", None)) or not callable(getattr(policy, "revalidate", None))
                or isinstance(timeout_seconds, bool) or not math.isfinite(timeout_seconds) or timeout_seconds <= 0):
            raise ValueError("Worker receipt reads require explicit Policy and a positive bounded timeout.")
        self._factory, self._policy, self._timeout = factory, policy, timeout_seconds

    async def execute(
        self, credential: VerifiedPlatformCredential, command: AssignedWorkerResultReceiptCommand, tenant: OperationRef,
    ) -> dict[str, str]:
        if (credential.issuer is not ServiceName.MANAGER_RUNTIME or credential.expires_at <= utc_now()
                or command.action.value != _ACTION or tenant.operation_id != str(command.operation_id)):
            raise _hidden()
        org, project = UUID(tenant.organization_id), UUID(tenant.project_id)
        async with asyncio.timeout(self._timeout):
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(org, project)
                binding = await self._resolve(uow.session, credential, command, org, project)
            try:
                grant = await self._policy.authorize(binding)
            except Exception:
                raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Worker receipt Policy unavailable.") from None
            if (not isinstance(grant, WorkerResultReceiptPolicyGrant) or grant.binding != binding
                    or not grant.policy_version or len(grant.policy_version) > 128 or scan_secrets(grant.policy_version).found
                    or not isinstance(grant.expires_at, datetime) or grant.expires_at.utcoffset() is None
                    or not binding.resources <= grant.allowed_resources or min(grant.expires_at, credential.expires_at) <= utc_now()):
                raise _hidden()
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(org, project)
                current = await self._resolve(uow.session, credential, command, org, project)
                if current != binding:
                    raise _hidden()
                try:
                    allowed = await self._policy.revalidate(uow.session, grant)
                except Exception:
                    raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Worker receipt Policy unavailable.") from None
                if allowed is not True or min(grant.expires_at, credential.expires_at) <= utc_now():
                    raise _hidden()
                response = {"operationId": str(command.operation_id), "workerRunId": str(command.worker_run_id),
                            "status": "WAITING" if current.worker_result_id is None else "FOUND"}
                if current.worker_result_id is not None:
                    response["workerResultId"] = str(current.worker_result_id)
                elif current.terminal:
                    response["status"] = "TERMINAL"
                # All content and mutable authority stays inside this transaction.
                if min(grant.expires_at, credential.expires_at) <= utc_now():
                    raise _hidden()
            _READS.add(1, {"outcome": response["status"]})
            return response

    async def _resolve(
        self, session: AsyncSession, credential: VerifiedPlatformCredential, command: AssignedWorkerResultReceiptCommand,
        org: UUID, project: UUID,
    ) -> WorkerResultReceiptPolicyInput:
        if await session.scalar(text("SHOW transaction_isolation")) != "read committed":
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Worker receipt reads require read committed isolation.")
        params = {"org": org, "project": project, "operation": command.operation_id, "parent": credential.assignment_id,
                  "workflow": command.workflow_id, "workflow_run": command.workflow_run_id, "action": _ACTION,
                  "run": command.worker_run_id, "dispatch": command.worker_dispatch_assignment_id,
                  "gate": command.readiness_evaluation_id, "expires": credential.expires_at}
        correlation = await session.scalar(text("""
            SELECT correlation_id FROM platform.operation_execution_assignments
            WHERE (organization_id,project_id,operation_id,id,workflow_id,workflow_run_id)=
                (:org,:project,:operation,:parent,:workflow,:workflow_run)
              AND workflow_type='PlanExecutionWorkflow' AND workflow_contract_version=2 AND task_queue='ai-res-manager'
              AND start_admitted AND revoked_at IS NULL AND :action=ANY(allowed_actions) AND :expires>clock_timestamp()
            FOR SHARE
        """), params)
        if correlation is None or await session.scalar(text("""
            SELECT id FROM operations.operations WHERE (organization_id,project_id,id)=(:org,:project,:operation)
                AND operation_type='PLAN_EXECUTION' AND status IN ('RUNNING','WAITING_FOR_DEPENDENCY') FOR NO KEY UPDATE
        """), params) is None:
            raise _hidden()
        task = (await session.execute(text("""
            SELECT t.id,t.row_version,t.title,t.description,t.task_type,t.acceptance_criteria,item.item_id,v.snapshot,v.content_hash
            FROM agents.worker_runs w JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=
                (w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                (t.organization_id,t.project_id,t.operation_id,t.id)
            JOIN work.plan_executions execution ON (execution.organization_id,execution.project_id,execution.operation_id)=
                (t.organization_id,t.project_id,t.operation_id)
            JOIN work.plan_versions v ON (v.organization_id,v.project_id,v.id)=(execution.organization_id,execution.project_id,execution.plan_version_id)
            JOIN work.plans plan ON (plan.organization_id,plan.project_id,plan.id,plan.last_version)=
                (v.organization_id,v.project_id,v.plan_id,v.version_number)
            JOIN governance.plan_version_decisions approval ON
                (approval.organization_id,approval.project_id,approval.id,approval.plan_version_id,approval.content_hash)=
                (execution.organization_id,execution.project_id,execution.decision_id,v.id,v.content_hash)
            JOIN work.epics epic ON (epic.organization_id,epic.project_id,epic.id)=(t.organization_id,t.project_id,t.epic_id)
            JOIN project.projects project ON (project.organization_id,project.id)=(t.organization_id,t.project_id)
            WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:run)
              AND approval.decision='APPROVE' AND item.item_id=ANY(approval.approved_items)
              AND epic.status='ACTIVE' AND project.status='ACTIVE'
            FOR SHARE OF t,plan,epic,project
        """), params)).one_or_none()
        if task is None or canonical_hash(task.snapshot) != bytes(task.content_hash).hex():
            raise _hidden()
        items = [item for item in PlanSnapshot.model_validate(task.snapshot).items if item.id == task.item_id]
        if len(items) != 1 or (task.title, task.description, task.task_type, task.acceptance_criteria) != (
            items[0].title, items[0].description, items[0].task_type, list(items[0].acceptance_criteria),
        ):
            raise _hidden()
        run = (await session.execute(text("""
            SELECT w.row_version,w.last_event_sequence,w.context_package_version_id,w.workflow_id,w.workflow_run_id,
                w.started_with_readiness_evaluation_id,w.result_ref,w.status,w.output_contract_version,
                a.grant_id,e.grant_snapshot_ref,g.scope_snapshot,g.scope_hash,s.evidence,s.context_version_id,
                coalesce(s.worker_envelope,s.qa_envelope) AS envelope,s.worker_run_id AS input_run
            FROM agents.worker_runs w JOIN platform.worker_dispatch_assignments a ON
                (a.worker_run_id,a.evaluation_id,a.id,a.operation_assignment_id)=(w.id,:gate,:dispatch,:parent)
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,a.evaluation_id)
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=
                (w.organization_id,w.project_id,w.id,a.grant_id)
            LEFT JOIN execution.worker_result_input_scopes s ON (s.organization_id,s.project_id,s.worker_run_id,s.assignment_id,s.evaluation_id)=
                (w.organization_id,w.project_id,w.id,a.id,a.evaluation_id)
            WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:run)
              AND e.context_package_version_id=w.context_package_version_id
              AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY'
              AND e.grant_snapshot_ref->>'id'=g.id::text AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
            FOR NO KEY UPDATE OF w
        """), params)).one_or_none()
        if run is None:
            raise _hidden()
        context = await ContextRepository(session).load(org, project, run.context_package_version_id)
        if not await context_resources_current(session, context, lock=True):
            raise _hidden()
        resources = frozenset(worker_context_resources(context))
        if set(run.scope_snapshot.get("resources", ())) != resources or not run.scope_snapshot.get("classification"):
            raise _hidden()
        started = run.started_with_readiness_evaluation_id is not None
        if started and (run.started_with_readiness_evaluation_id != command.readiness_evaluation_id
                or (run.workflow_id, run.workflow_run_id) != (command.workflow_id, str(command.workflow_run_id))
                or run.input_run != command.worker_run_id or run.context_version_id != context.version_id or not isinstance(run.envelope, dict)):
            raise _hidden()
        if run.envelope is not None:
            envelope = run.envelope
            if (not isinstance(envelope, dict) or (envelope.get("workerRunId"), envelope.get("organizationId"), envelope.get("projectId"),
                    envelope.get("taskId"), envelope.get("contextPackageVersionId"), envelope.get("contextChecksum")) !=
                    (str(command.worker_run_id), str(org), str(project), str(task.id), str(context.version_id), context.content_hash)
                    or envelope.get("inputRefs", []) != run.evidence):
                raise _hidden()
            permitted = context_evidence_refs(context)
            for reference in run.evidence:
                if not any(all(reference.get(key) == ref[key] for key in ("objectType", "objectId", "versionId"))
                           and ("checksum" not in reference or reference["checksum"] == ref.get("checksum")) for ref in permitted):
                    raise _hidden()
        results = (await session.execute(text("""
            SELECT id,payload,payload_hash,contract_version FROM agents.worker_results
            WHERE (organization_id,project_id,worker_run_id)=(:org,:project,:run) ORDER BY id LIMIT 2
        """), params)).all()
        result_id = None
        native_hash = None
        if results:
            if (len(results) != 1 or not started or run.input_run is None or run.envelope is None
                    or run.result_ref != {"id": str(results[0].id)} or results[0].contract_version != run.output_contract_version
                    or canonical_hash(results[0].payload) != bytes(results[0].payload_hash).hex()):
                raise _hidden()
            result = results[0]
            submitted = (await session.execute(text("""
                SELECT event_id FROM agents.worker_run_events WHERE worker_run_id=:run
                  AND event_type='worker_run.result_submitted' AND schema_version=1 AND actor_type='WORKER' AND actor_id=:run
                  AND correlation_id=:correlation AND data->>'resultRef'=:result AND data->>'contentChecksum'=:checksum
                  AND data->>'outputContractVersion'=:contract AND aggregate_version<=:version AND aggregate_sequence<=:sequence
                ORDER BY event_id LIMIT 2
            """), params | {"correlation": correlation, "result": str(result.id), "checksum": bytes(result.payload_hash).hex(),
                           "contract": result.contract_version, "version": run.row_version, "sequence": run.last_event_sequence})).scalars().all()
            if len(submitted) != 1:
                raise _hidden()
            result_id = result.id
            native_hash = canonical_hash({"eventId": str(submitted[0]), "resultId": str(result.id), "checksum": bytes(result.payload_hash).hex()})
        elif run.result_ref is not None:
            raise _hidden()
        terminal = False
        if command.include_terminal and started and result_id is None and run.status in {"FAILED", "TIMED_OUT"}:
            terminal = await session.scalar(text("""
                SELECT EXISTS (
                    SELECT 1 FROM agents.worker_run_events
                    WHERE worker_run_id=:run AND actor_type='SYSTEM' AND correlation_id=:correlation
                      AND aggregate_sequence=:sequence AND aggregate_version=:version
                      AND reason_code=:reason AND data->>'workerDispatchAssignmentId'=CAST(:dispatch AS text)
                      AND (event_type,from_status,to_status)=(:event_type,'RUNNING',:status)
                )
            """), params | {"correlation": correlation, "sequence": run.last_event_sequence, "version": run.row_version,
                           "reason": WORKER_ACTIVITY_RECONCILED, "status": run.status,
                           "event_type": "worker_run.failed" if run.status == "FAILED" else "worker_run.timed_out"}) is True
        facts_hash = canonical_hash({
            "version": "manager-worker-result-receipt-v1", "rowVersion": run.row_version, "status": run.status,
            "taskVersion": task.row_version, "planHash": bytes(task.content_hash).hex(), "contextHash": context.content_hash,
            "grantScopeHash": bytes(run.scope_hash).hex(), "inputHash": None if run.envelope is None else canonical_hash(run.envelope),
            "nativeSubmissionHash": native_hash,
        })
        return WorkerResultReceiptPolicyInput(credential.assignment_id, org, project, command, task.id, context.version_id,
                                              run.scope_snapshot["classification"], resources, result_id, facts_hash, terminal)
