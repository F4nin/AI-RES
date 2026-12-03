"""Trusted API-pool content reader; signed Runtime authentication stays in the listener.

The caller passes facts produced by WorkerInputDelivery, never a Runtime content
dictionary. This reader needs an explicit current content/egress Policy; ordinary
WorkerInputPolicy deliberately does not authorize exporting semantic text.
"""

from asyncio import timeout
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from math import isfinite
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.context import worker_context_resources
from ai_res.application.qa_evidence_content import load_qa_requirement_content
from ai_res.application.worker_dispatch import WorkerGrantScope
from ai_res.application.worker_input_authority import AuthorizedWorkerFirstInput, AuthorizedWorkerResume
from ai_res.application.worker_qa_input_delivery import QAInputAdmissionFacts, QAInputContentAdmission
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.context.repository import ContextRepository
from ai_res.platform.clock import utc_now
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets
from ai_res.platform.worker_runtime_contract import WorkerPlatformAction
from ai_res.worker_contracts.models import WorkerRunEnvelopeModel


def _denied() -> ProblemError:
    return ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Worker QA evidence content unavailable.")


@dataclass(frozen=True, slots=True, repr=False)
class QAContentPolicyInput:
    facts: QAInputAdmissionFacts
    resources: frozenset[str]


@dataclass(frozen=True, slots=True, repr=False)
class QAContentPolicyGrant:
    binding: QAContentPolicyInput
    allowed_resources: frozenset[str]
    policy_version: str
    expires_at: datetime


class QAContentPolicy(Protocol):
    async def authorize(self, binding: QAContentPolicyInput) -> QAContentPolicyGrant | None:
        """Authorize exact evidence text/classification/egress for the signed grant."""
        ...

    async def revalidate(self, session: AsyncSession, grant: QAContentPolicyGrant) -> bool:
        """Local current ACL/classification recheck; no network calls under locks."""
        ...


class RequirementQAContentAdmission:
    def __init__(self, factory: async_sessionmaker[AsyncSession], policy: QAContentPolicy, *, byte_limit: int, timeout_seconds: float) -> None:
        if type(byte_limit) is not int or byte_limit <= 0 or not isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("QA content requires explicit positive byte and Policy timeout limits.")
        self._factory, self._policy, self._bytes, self._timeout = factory, policy, byte_limit, timeout_seconds

    async def __call__(self, facts: QAInputAdmissionFacts) -> QAInputContentAdmission:
        async with UnitOfWork(self._factory) as uow:
            binding, _ = await self._lock(uow, facts)
        try:
            async with timeout(self._timeout):
                grant = await self._policy.authorize(binding)
        except Exception:
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "QA content Policy unavailable.") from None
        if (not isinstance(grant, QAContentPolicyGrant) or grant.binding != binding
                or not binding.resources <= grant.allowed_resources or not grant.policy_version or scan_secrets(grant.policy_version).found
                or not isinstance(grant.expires_at, datetime) or grant.expires_at.utcoffset() is None or grant.expires_at <= utc_now()):
            raise _denied()
        async with UnitOfWork(self._factory) as uow:
            current, envelope = await self._lock(uow, facts)
            if current != binding:
                raise _denied()
            try:
                async with timeout(self._timeout):
                    allowed = await self._policy.revalidate(uow.session, grant)
            except Exception:
                raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "QA content Policy unavailable.") from None
            if allowed is not True:
                raise _denied()
            snapshot = await load_qa_requirement_content(
                uow.session, organization_id=envelope.organization_id, project_id=envelope.project_id,
                context_version_id=envelope.context_package_version_id, context_manifest_hash=envelope.context_checksum,
                expected_evidence_refs=tuple(envelope.input_refs), allowed_resources=grant.allowed_resources, byte_limit=self._bytes,
            )
            expiry = min(grant.expires_at, facts.grant.valid_until, facts.credential_expires_at)
            if expiry <= utc_now():
                raise _denied()
        return QAInputContentAdmission(snapshot, expiry)

    async def _lock(self, uow: UnitOfWork, facts: QAInputAdmissionFacts) -> tuple[QAContentPolicyInput, WorkerRunEnvelopeModel]:
        authorized = facts.authorized
        envelope = WorkerRunEnvelopeModel.model_validate_json(facts.envelope_json)
        dispatch, proof, policy = authorized.dispatch, authorized.proof, authorized.policy
        if (sha256(facts.envelope_json.encode()).hexdigest() != facts.envelope_sha256
                or (dispatch, proof) != (policy.dispatch, policy.proof)
                or authorized.action not in {WorkerPlatformAction.READ_INPUT, WorkerPlatformAction.CALL_MODEL}
                or facts.grant_scope_hash != authorized.grant_scope_hash
                or facts.credential_expires_at != authorized.credential_expires_at
                or authorized.credential_expires_at > policy.credential_expires_at
                or authorized.credential_expires_at <= utc_now()
                or (envelope.organization_id, envelope.project_id, envelope.worker_run_id, envelope.task_id,
                    envelope.context_package_version_id, envelope.correlation_id) != (
                    authorized.organization_id, authorized.project_id, dispatch.worker_run_id, policy.facts.task_id,
                    policy.facts.context_version_id, authorized.correlation_id)
                or envelope.run_purpose != "INDEPENDENT_QA" or envelope.worker_role != "QUALITY_ASSURANCE"):
            raise _denied()
        await uow.with_tenant(authorized.organization_id, authorized.project_id)
        session = uow.session
        if await session.scalar(text("SHOW transaction_isolation")) != "read committed":
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "QA content requires read committed isolation.")
        params = {"org": authorized.organization_id, "project": authorized.project_id, "operation": dispatch.operation_id,
                  "assignment": dispatch.assignment_id, "run": dispatch.worker_run_id, "grant": dispatch.run_grant_id,
                  "evaluation": dispatch.readiness_evaluation_id, "task": envelope.task_id, "definition": policy.facts.definition_version_id,
                  "context": envelope.context_package_version_id, "policy": authorized.policy_version,
                  "scope_hash": facts.grant_scope_hash, "action": authorized.action.value}
        parent = await session.scalar(text("""
            SELECT p.id FROM platform.operation_execution_assignments p
            JOIN platform.worker_dispatch_assignments a ON a.operation_assignment_id=p.id
            WHERE (p.organization_id,p.project_id,p.operation_id,a.id,a.worker_run_id,a.evaluation_id,a.grant_id)=
                (:org,:project,:operation,:assignment,:run,:evaluation,:grant)
              AND p.start_admitted AND p.revoked_at IS NULL FOR SHARE OF p
        """), params)
        if parent is None or await session.scalar(text("""
            SELECT id FROM operations.operations WHERE (organization_id,project_id,id,status)=(:org,:project,:operation,'RUNNING') FOR SHARE
        """), params) is None:
            raise _denied()
        await session.execute(text("""SELECT pg_advisory_xact_lock_shared(
            hashtextextended('ai_res.worker_definition_lifecycle:' || CAST(:definition AS text),0))"""), params)
        first = isinstance(authorized, AuthorizedWorkerFirstInput)
        if not first and not isinstance(authorized, AuthorizedWorkerResume):
            raise _denied()
        row = (await session.execute(text("""
            SELECT w.status,w.started_with_readiness_evaluation_id,w.deadline_at,g.scope_snapshot,g.expires_at,
                input.qa_envelope FROM agents.worker_runs w
            JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=(w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id
            JOIN execution.worker_run_grants g ON (g.organization_id,g.project_id,g.worker_run_id,g.id)=(w.organization_id,w.project_id,w.id,:grant)
            LEFT JOIN execution.worker_result_input_scopes input ON
                (input.organization_id,input.project_id,input.worker_run_id,input.assignment_id,input.evaluation_id)=
                (w.organization_id,w.project_id,w.id,:assignment,:evaluation)
            WHERE (w.organization_id,w.project_id,w.operation_id,w.id,w.task_id,w.worker_definition_version_id,w.context_package_version_id)=
                (:org,:project,:operation,:run,:task,:definition,:context)
              AND w.latest_readiness_evaluation_id=:evaluation AND w.derivation_reason='INDEPENDENT_REVIEW'
              AND d.status='ACTIVE' AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
              AND g.policy_version=:policy AND encode(g.scope_hash,'hex')=:scope_hash
              AND g.scope_snapshot->'actions' ? :action
            FOR NO KEY UPDATE OF w FOR SHARE OF t,g
        """), params)).one_or_none()
        if row is None or (first and (row.status != "WAITING_FOR_GATE" or row.started_with_readiness_evaluation_id is not None)) or (
            not first and (row.status not in {"STARTING", "RUNNING"} or row.started_with_readiness_evaluation_id != dispatch.readiness_evaluation_id
                           or canonical_json(row.qa_envelope) != facts.envelope_json)
        ):
            raise _denied()
        scope = WorkerGrantScope.model_validate(row.scope_snapshot)
        valid_until = row.expires_at if row.deadline_at is None else min(row.expires_at, row.deadline_at)
        if (str(scope.model_profile_id), scope.classification, scope.egress_policy, scope.budget_profile_version, valid_until) != (
            facts.grant.model_profile_ref, facts.grant.classification, facts.grant.egress_policy, facts.grant.budget_profile_version, facts.grant.valid_until,
        ):
            raise _denied()
        context = await ContextRepository(session).load(authorized.organization_id, authorized.project_id, envelope.context_package_version_id)
        resources = frozenset(worker_context_resources(context))
        if context.content_hash != envelope.context_checksum or len(scope.resources) != len(resources) or set(scope.resources) != resources:
            raise _denied()
        return QAContentPolicyInput(facts, resources), envelope
