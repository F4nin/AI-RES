"""Authorize an exact, sealed Worker context against its independently issued grant."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import context_resources_current
from ai_res.application.context import worker_context_resources as worker_context_resources
from ai_res.application.worker_dispatch import WorkerGrantScope
from ai_res.db.session import UnitOfWork
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.iam.platform_credentials import WORKER_CHECKPOINT_ACTIONS, WorkerPlatformAction
from ai_res.platform.ports import Effect, PolicyDecision, PolicyRequest, ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError


class _InputScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actor_type: Literal["WORKER_RUN"]
    service: Literal[ServiceName.WORKER_RUNTIME]
    operation_id: UUID
    assignment_id: UUID
    readiness_evaluation_id: UUID
    grant_id: UUID
    grant_scope_hash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    task_id: UUID
    definition_version_id: UUID
    context_package_version_id: UUID


_ALLOWED_ACTIONS = WORKER_CHECKPOINT_ACTIONS | {
    WorkerPlatformAction.READ_INPUT, WorkerPlatformAction.STORE_NOTICE, WorkerPlatformAction.STORE_RESULT,
    WorkerPlatformAction.READ_CONSULTATION_RESULT, WorkerPlatformAction.CALL_MODEL,
}


class WorkerInputPolicy:
    """A trusted Backend Policy provider for DOC-088 input, checkpoints and Worker submissions.

    The configured version is the current shared policy release, independent
    of any grant submitted in a request. The caller verifies native issuance and
    revalidates after locking. This service never reads or approves model input text.
    """

    def __init__(self, factory: async_sessionmaker[AsyncSession], *, policy_version: str) -> None:
        if not policy_version or policy_version != policy_version.strip() or len(policy_version) > 128:
            raise ValueError("A current Worker Policy version is required.")
        self._factory = factory
        self._version = policy_version

    async def decide(self, request: PolicyRequest) -> PolicyDecision:
        denied = PolicyDecision(effect=Effect.DENY, reason_code="worker_input_scope_denied", policy_version=self._version)
        if (request.action not in _ALLOWED_ACTIONS or request.resource_type != "WORKER_RUN"
                or request.actor_id != request.resource_id or request.organization_id is None or request.project_id is None):
            return denied
        try:
            organization_id, project_id, run_id = UUID(request.organization_id), UUID(request.project_id), UUID(request.actor_id)
            scope = _InputScope.model_validate(request.attributes)
        except ValueError:
            return denied

        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(organization_id, project_id)
            grant = (await uow.session.execute(text("""
                SELECT g.scope_snapshot
                FROM platform.worker_dispatch_assignments a
                JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
                JOIN agents.worker_runs w ON (w.id,w.operation_id,w.organization_id,w.project_id)=
                    (a.worker_run_id,p.operation_id,p.organization_id,p.project_id)
                JOIN execution.worker_run_grants g ON (g.id,g.worker_run_id,g.organization_id,g.project_id)=
                    (a.grant_id,w.id,w.organization_id,w.project_id)
                JOIN execution.readiness_evaluations e ON (e.id,e.worker_run_id)=(a.evaluation_id,w.id)
                WHERE (w.organization_id,w.project_id,w.operation_id,w.id)=(:org,:project,:operation,:run)
                  AND (a.id,a.evaluation_id,a.grant_id)=(:assignment,:evaluation,:grant)
                  AND (w.task_id,w.worker_definition_version_id,w.context_package_version_id)=(:task,:definition,:context)
                  AND w.latest_readiness_evaluation_id=e.id AND e.policy_engine_version=g.policy_version
                  AND e.grant_snapshot_ref->>'id'=g.id::text AND e.grant_snapshot_ref->>'scopeHash'=:scope_hash
                  AND g.policy_version=:policy AND encode(g.scope_hash,'hex')=:scope_hash
                  AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
                  AND g.scope_snapshot->'actions' ? :action
                  AND p.revoked_at IS NULL AND p.start_admitted
            """), {
                "org": organization_id, "project": project_id, "operation": scope.operation_id, "run": run_id,
                "assignment": scope.assignment_id, "grant": scope.grant_id, "evaluation": scope.readiness_evaluation_id,
                "task": scope.task_id, "definition": scope.definition_version_id, "context": scope.context_package_version_id,
                "policy": self._version, "scope_hash": scope.grant_scope_hash, "action": request.action,
            })).scalar_one_or_none()
            if grant is None:
                return denied
            try:
                approved = WorkerGrantScope.model_validate(grant)
                context = await ContextRepository(uow.session).load(organization_id, project_id, scope.context_package_version_id)
                resources = worker_context_resources(context)
                if len(approved.resources) != len(resources) or set(approved.resources) != set(resources):
                    return denied
                if not await context_resources_current(uow.session, context):
                    return denied
            except ValidationError:
                return denied
            except ProblemError as error:
                if error.code in {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.STATE_TRANSITION_NOT_ALLOWED}:
                    return denied
                raise
        return PolicyDecision(effect=Effect.ALLOW, reason_code="worker_exact_context_allowed", policy_version=self._version)
