"""Enforcement point helper (IAM v1.5 §7): asks the engine, audits the decision, and refuses fail-closed.

* ALLOW: the decision audit row is written in the CALLER's session, so it commits or rolls back with the protected action (audit failure aborts it).
  Read-only self-introspection actions may opt out (`auditAllow: false`, WORKING; ADR-017 says "every decision" and this is a recorded deviation).
* DENY / APPROVAL_REQUIRED: written in its OWN transaction (the caller's transaction is about to roll back) and then ACCESS_DENIED (403) is raised;
  `conceal=True` raises the same 404 as a genuinely missing object so a denial does not reveal that the object exists (IDOR, security.md).
* Engine outage/timeout/garbage: 503 POLICY_ENGINE_UNAVAILABLE, never an allow.
"""
import asyncio
import math
from dataclasses import replace
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.db.session import UnitOfWork
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.platform.ports import AuditOutcome, AuditRecord, Effect, PolicyDecision, PolicyDecisionPort, PolicyRequest, decide_or_fail
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.policy.config import PolicyConfig
from ai_res.policy.engine import REASON_RESOURCE_NOT_VISIBLE, PolicyEngine


class PolicyEnforcer:
    def __init__(self, engine: PolicyDecisionPort, factory: async_sessionmaker[AsyncSession], config: PolicyConfig | None, *, timeout_seconds: float) -> None:
        self._engine, self._factory, self._config, self._timeout = engine, factory, config, timeout_seconds

    @property
    def config(self) -> PolicyConfig | None:
        return self._config

    async def lock_subject_grants(self, session: AsyncSession, actor_id: UUID, organization_id: UUID, project_id: UUID | None) -> None:
        """Lock policy-owned subject/grant facts before the final local decision.

        FOR SHARE conflicts with revocation/role UPDATE until the protected UoW
        finishes. It does not authorize anything: callers must still authorize.
        """
        params = {"u": actor_id, "o": organization_id, "p": project_id}
        for sql in (
            "SELECT id FROM organization.memberships WHERE user_id=:u AND organization_id=:o FOR SHARE",
            "SELECT id FROM iam.users WHERE id=:u AND organization_id=:o FOR SHARE",
            "SELECT id FROM project.project_memberships WHERE user_id=:u AND organization_id=:o AND project_id=:p FOR SHARE",
        ):
            await session.execute(text(sql), params)

    def _audit_record(self, request: PolicyRequest, decision: PolicyDecision) -> AuditRecord:
        outcome = AuditOutcome.SUCCEEDED if decision.effect is Effect.ALLOW else AuditOutcome.DENIED
        return AuditRecord(
            action="POLICY_DECISION", outcome=outcome, resource_type=request.resource_type, resource_id=request.resource_id, actor_id=request.actor_id,
            organization_id=request.organization_id, project_id=request.project_id, reason_code=decision.reason_code, policy_version=decision.policy_version,
            details={"policyAction": request.action, "effect": decision.effect.value})

    async def authorize(self, request: PolicyRequest, *, session: AsyncSession, conceal: bool = False) -> PolicyDecision:
        """Decide and, on ALLOW, audit in the CALLER's session (atomic with the protected action). Holds the caller's connection while the engine and a
        denial audit take theirs: write paths accept that; read paths use `decide` + `record_allow` instead so no request ever holds two connections."""
        decision = await self.decide(request, conceal=conceal)
        await self.record_allow(request, decision, session=session)
        return decision

    async def record_allow(self, request: PolicyRequest, decision: PolicyDecision, *, session: AsyncSession) -> None:
        rule = None if self._config is None else self._config.actions.get(request.action)
        if rule is None or rule.audit_allow:
            await SqlAuditWriter(session).write(self._audit_record(request, decision))

    async def evaluate_in_session(self, request: PolicyRequest, *, session: AsyncSession) -> PolicyDecision:
        """Evaluate and audit both outcomes on the caller's connection.

        The caller must prohibit protected reads on refusal and finish the
        read transaction before reporting that refusal, so its audit commits.
        """
        engine = self._engine
        timeout = self._timeout
        if (not isinstance(engine, PolicyEngine) or not isinstance(timeout, (int, float))
                or isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0):
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Transaction-bound policy decision unavailable.")
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        try:
            async with asyncio.timeout_at(deadline):
                decision = await engine.decide_in_session(request, session=session)
            if loop.time() >= deadline or not isinstance(decision, PolicyDecision):
                raise ValueError("invalid or expired policy decision")
        except Exception:
            raise ProblemError(ErrorCode.POLICY_ENGINE_UNAVAILABLE, "Policy decision unavailable.") from None
        try:
            if decision.effect is Effect.ALLOW:
                await self.record_allow(request, decision, session=session)
            else:
                anchor = replace(request, project_id=None) if decision.reason_code == REASON_RESOURCE_NOT_VISIBLE else request
                record = self._denial_record(anchor, decision, request.project_id if anchor is not request else None)
                await SqlAuditWriter(session).write(record)
        except Exception:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Audit unavailable; action not performed.") from None
        return decision

    async def decide(self, request: PolicyRequest, *, conceal: bool = False) -> PolicyDecision:
        """Ask the engine; return the ALLOW decision or audit the refusal (own transaction) and raise. Needs no caller connection."""
        decision = await decide_or_fail(self._engine, request, timeout_seconds=self._timeout)
        if decision.effect is Effect.ALLOW:
            return decision
        # An unknown/foreign project cannot anchor an audit row (composite FK, RLS): record the refusal against the organization only, so the answer stays the
        # same controlled 404 instead of an audit-failure 503 that would tell a probing caller which ids exist (S08, ADR-075).
        anchor = replace(request, project_id=None) if decision.reason_code == REASON_RESOURCE_NOT_VISIBLE else request
        await self._audit_denial(anchor, decision, probed_project=request.project_id if anchor is not request else None)
        if conceal:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
        approval = decision.effect is Effect.APPROVAL_REQUIRED
        raise ProblemError(ErrorCode.ACCESS_DENIED, "Human approval required." if approval else "Access denied.",
                           errors=[{"field": "policy", "reason": "approval_required" if approval else "denied"}])

    async def _audit_denial(self, request: PolicyRequest, decision: PolicyDecision, probed_project: str | None = None) -> None:
        if request.organization_id is None:
            return  # no organization to attach the row to (RLS and the FK need one); the refusal itself still happens
        try:
            async with UnitOfWork(self._factory) as uow:
                org = UUID(request.organization_id)
                await uow.with_tenant(org, UUID(request.project_id) if request.project_id else None)
                await SqlAuditWriter(uow.session).write(self._denial_record(request, decision, probed_project))
        except Exception as exc:  # the request is denied either way; a failed denial row must not turn into an allow or hide the 403 behind a 500
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Audit unavailable; action not performed.") from exc

    def _denial_record(self, request: PolicyRequest, decision: PolicyDecision, probed_project: str | None) -> AuditRecord:
        record = self._audit_record(request, decision)
        if probed_project is not None:
            return replace(record, details={**(record.details or {}), "probedProjectId": probed_project})
        return record
