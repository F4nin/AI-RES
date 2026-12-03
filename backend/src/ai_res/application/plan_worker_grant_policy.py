"""Authorize Plan Worker grants from current Manager, ACL and runtime facts."""

from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import context_resources_current, worker_context_resources
from ai_res.application.plan_primary_preparation import load_plan_rework_preparation_event
from ai_res.application.worker_dispatch import WorkerGrantScope
from ai_res.db.session import UnitOfWork
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.model_registry.admission import lock_profile_lifecycle
from ai_res.modules.tools.contracts import ToolRef
from ai_res.modules.tools.registry import ToolRegistry
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision
from ai_res.platform.ports import Effect, PolicyDecision, PolicyRequest, ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets
from ai_res.platform.worker_runtime_contract import WORKER_CHECKPOINT_ACTIONS, WorkerPlatformAction

_GRANT_ACTION = "worker_run.issue_grant"
_ALLOWED_WORKER_ACTIONS = frozenset({
    WorkerPlatformAction.READ_INPUT.value,
    WorkerPlatformAction.STORE_NOTICE.value,
    WorkerPlatformAction.STORE_RESULT.value,
    *(action.value for action in WORKER_CHECKPOINT_ACTIONS),
})


class PlanWorkerGrantPolicy:
    """Resolve grant admission without trusting the proposed scope or actor IDs.

    The latest signed Manager decision, sealed Context ACL, active WorkerDefinition,
    configured tool catalogue and approved model profile are authoritative. Any
    missing or ambiguous fact denies the grant; storage failures propagate to the
    caller's fail-closed Policy boundary.
    """

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], *, policy_version: str, tools: ToolRegistry | None = None, consultation_read: bool = False,
        model_call: bool = False,
    ) -> None:
        if (not policy_version or policy_version != policy_version.strip() or len(policy_version) > 128
                or scan_secrets(policy_version).found):
            raise ValueError("A current Plan Worker Policy version is required.")
        self._factory, self._version, self._tools = factory, policy_version, tools
        self._allowed_actions = _ALLOWED_WORKER_ACTIONS | (
            {WorkerPlatformAction.READ_CONSULTATION_RESULT.value} if consultation_read else set()
        ) | (
            {WorkerPlatformAction.CALL_MODEL.value} if model_call else set()
        )

    def _deny(self) -> PolicyDecision:
        return PolicyDecision(effect=Effect.DENY, reason_code="plan_worker_grant_denied", policy_version=self._version)

    async def decide(self, request: PolicyRequest) -> PolicyDecision:
        try:
            organization_id, project_id, run_id, scope, attributes = self._request_facts(request)
        except (ValueError, TypeError, ValidationError):
            return self._deny()
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(organization_id, project_id)
            return await self._decide_in_session(uow.session, organization_id, project_id, run_id, scope, attributes)

    async def revalidate(self, session: AsyncSession, request: PolicyRequest) -> PolicyDecision:
        """Recheck the same authoritative facts inside the producer's final tenant UoW."""
        return await self._revalidate(session, request, allow_blocked=False)

    async def revalidate_for_gate(self, session: AsyncSession, request: PolicyRequest) -> PolicyDecision:
        """Check an existing grant during Gate evaluation, including a blocked retry."""
        return await self._revalidate(session, request, allow_blocked=True)

    async def _revalidate(self, session: AsyncSession, request: PolicyRequest, *, allow_blocked: bool) -> PolicyDecision:
        try:
            organization_id, project_id, run_id, scope, attributes = self._request_facts(request)
        except (ValueError, TypeError, ValidationError):
            return self._deny()
        return await self._decide_in_session(session, organization_id, project_id, run_id, scope, attributes, allow_blocked=allow_blocked)

    def _request_facts(self, request: PolicyRequest) -> tuple[UUID, UUID, UUID, WorkerGrantScope, dict[str, Any]]:
        if (request.action != _GRANT_ACTION or request.resource_type != "WORKER_RUN" or request.resource_id is None
                or request.organization_id is None or request.project_id is None):
            raise ValueError("invalid grant request")
        organization_id, project_id, run_id = UUID(request.organization_id), UUID(request.project_id), UUID(request.resource_id)
        attributes: dict[str, Any] = dict(request.attributes)
        if attributes.get("actor_type") != "MANAGER" or attributes.get("worker_service") != ServiceName.WORKER_RUNTIME:
            raise ValueError("invalid grant actor")
        scope = WorkerGrantScope.model_validate(attributes.get("scope"))
        return organization_id, project_id, run_id, scope, attributes

    async def _decide_in_session(
        self, session: AsyncSession, organization_id: UUID, project_id: UUID, run_id: UUID,
        scope: WorkerGrantScope, attributes: dict[str, Any], *, allow_blocked: bool = False,
    ) -> PolicyDecision:
        await session.execute(text("""
            SELECT pg_advisory_xact_lock_shared(hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS text),0))
        """), {"definition": attributes.get("definition_version_id")})
        current = (await session.execute(text("""
            SELECT evidence.id,evidence.decision,evidence.policy_version,role_definition.worker_role,run.derivation_reason
            FROM governance.plan_worker_readiness_decisions evidence
            JOIN platform.operation_execution_assignments assignment
              ON (assignment.organization_id,assignment.project_id,assignment.id,assignment.operation_id,assignment.workflow_run_id)=
                 (evidence.organization_id,evidence.project_id,evidence.assignment_id,evidence.operation_id,evidence.workflow_run_id)
            JOIN operations.operations operation ON (operation.organization_id,operation.project_id,operation.id)=
                 (evidence.organization_id,evidence.project_id,evidence.operation_id)
            JOIN agents.worker_runs run ON (run.organization_id,run.project_id,run.operation_id,run.id)=
                 (evidence.organization_id,evidence.project_id,evidence.operation_id,:run)
            JOIN agents.worker_definition_versions definition ON definition.id=run.worker_definition_version_id
            JOIN agents.worker_definitions role_definition ON role_definition.id=definition.worker_definition_id
            WHERE evidence.operation_id=run.operation_id
              AND (evidence.organization_id,evidence.project_id)=(:org,:project)
              AND evidence.decision->>'taskId'=CAST(:task AS text)
              AND assignment.start_admitted AND assignment.revoked_at IS NULL
              AND operation.status IN ('RUNNING','WAITING_FOR_DEPENDENCY')
              AND (run.derivation_reason IS DISTINCT FROM 'REWORK' OR operation.status='RUNNING')
              AND (run.status IN ('CREATED','PREPARING','WAITING_FOR_GATE') OR (:allow_blocked AND run.status='BLOCKED'))
              AND run.started_with_readiness_evaluation_id IS NULL
              AND definition.status='ACTIVE' AND definition.acceptance_schema <> '{}'::jsonb
            ORDER BY evidence.ordinal DESC LIMIT 1
            FOR SHARE OF assignment,run
        """), {
            "org": organization_id, "project": project_id, "run": run_id, "task": attributes.get("task_id"),
            "allow_blocked": allow_blocked,
        })).one_or_none()
        if current is None or current.policy_version != self._version:
            return self._deny()
        try:
            decision = PlanWorkerReadinessDecision.model_validate(current.decision)
            if current.derivation_reason == "REWORK" and await load_plan_rework_preparation_event(
                session, organization_id=organization_id, project_id=project_id, worker_run_id=run_id, decision_id=current.id,
            ) is None:
                return self._deny()
            if (decision.outcome != "READY" or str(decision.task_id) != attributes.get("task_id")
                    or str(decision.worker_definition_version_id) != attributes.get("definition_version_id")
                    or str(decision.context_package_version_id) != attributes.get("context_package_version_id")):
                return self._deny()
            context = await ContextRepository(session).load(organization_id, project_id, decision.context_package_version_id)
            if context.content_hash != decision.context_manifest_hash or not await context_resources_current(session, context, lock=True):
                return self._deny()
            if not self._scope_allowed(scope, context, current.worker_role):
                return self._deny()
        except ValidationError:
            return self._deny()
        except ProblemError as error:
            if error.code in {ErrorCode.RESOURCE_NOT_FOUND, ErrorCode.STATE_TRANSITION_NOT_ALLOWED}:
                return self._deny()
            raise
        if not await self._model_allowed(session, scope):
            return self._deny()
        return PolicyDecision(effect=Effect.ALLOW, reason_code="plan_worker_grant_allowed", policy_version=self._version)

    def _scope_allowed(self, scope: WorkerGrantScope, context: Any, worker_role: str) -> bool:
        resources = worker_context_resources(context)
        if (len(scope.resources) != len(resources) or set(scope.resources) != set(resources)
                or not scope.actions or not set(scope.actions) <= self._allowed_actions
                or len(set(scope.actions)) != len(scope.actions) or len(set(scope.tools)) != len(scope.tools)):
            return False
        if WorkerPlatformAction.READ_CONSULTATION_RESULT.value in scope.actions and (
            WorkerPlatformAction.STORE_NOTICE.value not in scope.actions or worker_role == "QUALITY_ASSURANCE"
        ):
            return False
        if WorkerPlatformAction.CALL_MODEL.value in scope.actions and (scope.egress_policy != "LOCAL" or scope.tools):
            return False
        for value in scope.tools:
            try:
                tool_id, version = value.rsplit("/", 1)
                tool = None if self._tools is None else self._tools.active(ToolRef(tool_id, version))
            except ValueError:
                return False
            if tool is None or worker_role not in tool.definition.worker_types or scope.classification not in tool.definition.classifications:
                return False
        return True

    async def _model_allowed(self, session: AsyncSession, scope: WorkerGrantScope) -> bool:
        # Observed-profile writers acquire the advisory fence in their row
        # trigger; locking that row after the fence would invert their order.
        # Immutable-profile writers do not take the fence, so protect those
        # rows separately. Read authority in a fresh statement after both waits.
        await lock_profile_lifecycle(session, scope.model_profile_id, shared=True)
        return await session.scalar(text("""
            SELECT EXISTS(
                SELECT 1 FROM platform.model_profiles
                WHERE id=:profile AND status='APPROVED' AND approved_at<=clock_timestamp()
                  AND (deprecated_at IS NULL OR deprecated_at>clock_timestamp())
                  AND egress=:egress AND :classification=ANY(data_classifications) AND 'CHAT'=ANY(capabilities)
            )
        """), {
            "profile": scope.model_profile_id, "egress": scope.egress_policy, "classification": scope.classification,
        }) is True
