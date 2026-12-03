"""Trusted Backend BudgetLedgerPort for one WorkerRun and its exact grant."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Row, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.plan_execution import is_plan_materialization_wait, lock_plan_worker_assignment
from ai_res.application.plan_primary_preparation import load_plan_primary_preparation_event
from ai_res.db.session import UnitOfWork
from ai_res.llm.budget import Budget, BudgetLedgerPort, Reservation
from ai_res.llm.errors import BudgetExhausted, BudgetNotEstablished, BudgetUnenforceable
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.platform.ids import new_id
from ai_res.platform.ports import AuditOutcome, AuditRecord

_ZERO = Decimal(0)
_MAX_BIGINT = 2**63 - 1


@dataclass(frozen=True, slots=True)
class WorkerBudgetScope:
    organization_id: UUID
    project_id: UUID
    operation_id: UUID
    worker_run_id: UUID
    grant_id: UUID
    budget_profile_version: str

    @property
    def key(self) -> str:
        return f"worker-run:{self.worker_run_id}:{self.grant_id}"


def _tokens(value: int) -> None:
    if type(value) is not int or not 0 <= value <= _MAX_BIGINT:
        raise BudgetUnenforceable("invalid Worker budget token amount")


def _money(value: Decimal) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise BudgetUnenforceable("invalid Worker budget cost amount")


class PostgresWorkerBudgetLedger(BudgetLedgerPort):
    """Each method commits before returning. Unsettled reservations keep their hold."""

    def __init__(self, factory: async_sessionmaker[AsyncSession], scope: WorkerBudgetScope) -> None:
        self._factory = factory
        self._scope = scope
        self._params = {"org": scope.organization_id, "project": scope.project_id, "operation": scope.operation_id,
                        "run": scope.worker_run_id, "grant": scope.grant_id, "profile": scope.budget_profile_version}

    async def _lock_authority(
        self, session: AsyncSession, *, reserve: bool, waiting_correlation: UUID | None = None,
    ) -> datetime:
        state = await session.scalar(text("""
            SELECT status FROM operations.operations
            WHERE (id,organization_id,project_id)=(:operation,:org,:project)
              AND (status='RUNNING' OR (:allow_wait AND operation_type='PLAN_EXECUTION' AND status='WAITING_FOR_DEPENDENCY'))
            FOR SHARE
        """), self._params | {"allow_wait": not reserve and waiting_correlation is not None})
        if state is None:
            raise BudgetNotEstablished("Worker budget authority is unavailable")
        waiting = state == "WAITING_FOR_DEPENDENCY"
        if waiting and (waiting_correlation is None or not await is_plan_materialization_wait(
            session, self._scope.operation_id, waiting_correlation,
        )):
            raise BudgetNotEstablished("Worker budget authority is unavailable")
        run = (await session.execute(text("""
            SELECT id,deadline_at FROM agents.worker_runs
            WHERE (id,operation_id,organization_id,project_id)=(:run,:operation,:org,:project)
              AND (CASE WHEN :reserve THEN status='RUNNING' AND started_with_readiness_evaluation_id IS NOT NULL
                   ELSE status IN ('CREATED','PREPARING','WAITING_FOR_GATE','STARTING','RUNNING') END)
            FOR SHARE
        """), self._params | {"reserve": reserve})).one_or_none()
        if run is None:
            raise BudgetNotEstablished("Worker budget authority is unavailable")
        if waiting:
            await self._require_waiting_primary(session)
        expires_at = await session.scalar(text("""
            SELECT g.expires_at
            FROM execution.worker_run_grants g
            WHERE (g.id,g.worker_run_id,g.organization_id,g.project_id)=(:grant,:run,:org,:project)
              AND g.revoked_at IS NULL AND g.scope_snapshot->>'budgetProfileVersion'=:profile
              AND (NOT :waiting OR g.scope_snapshot->'actions' ? 'worker_run.read_input')
              AND (NOT :reserve OR EXISTS (
                  SELECT 1 FROM agents.worker_runs w
                  JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.started_with_readiness_evaluation_id)
                  WHERE w.id=g.worker_run_id AND w.latest_readiness_evaluation_id=e.id
                    AND e.evaluation_status='COMPLETED' AND e.gate_outcome='READY'
                    AND e.budget_profile_version=:profile
                    AND e.policy_engine_version=g.policy_version
                    AND e.grant_snapshot_ref->>'id'=g.id::text
                    AND e.grant_snapshot_ref->>'scopeHash'=encode(g.scope_hash,'hex')
                    AND NOT EXISTS (
                        SELECT 1 FROM execution.readiness_evaluations newer
                        WHERE newer.worker_run_id=w.id AND newer.evaluation_number>e.evaluation_number
                    )
                    AND NOT EXISTS (
                        SELECT 1 FROM execution.readiness_evaluation_events invalidated
                        WHERE invalidated.evaluation_id=e.id AND invalidated.event_type='readiness_evaluation.stale'
                    )
              ))
            FOR SHARE OF g
        """), self._params | {"reserve": reserve, "waiting": waiting})
        if not isinstance(expires_at, datetime):
            raise BudgetNotEstablished("Worker budget authority is unavailable")
        deadline_at = run.deadline_at
        return min(expires_at, deadline_at) if isinstance(deadline_at, datetime) else expires_at

    async def _require_waiting_primary(self, session: AsyncSession) -> None:
        status = await session.scalar(text("""
            SELECT w.status FROM agents.worker_runs w
            JOIN work.tasks t ON (t.organization_id,t.project_id,t.operation_id,t.id)=
                (w.organization_id,w.project_id,w.operation_id,w.task_id)
            JOIN work.plan_item_tasks item ON (item.organization_id,item.project_id,item.operation_id,item.task_id)=
                (t.organization_id,t.project_id,t.operation_id,t.id)
            JOIN work.plan_executions e ON (e.organization_id,e.project_id,e.operation_id)=
                (item.organization_id,item.project_id,item.operation_id)
            JOIN work.plan_versions v ON (v.organization_id,v.project_id,v.id)=(e.organization_id,e.project_id,e.plan_version_id)
            JOIN work.plans p ON (p.organization_id,p.project_id,p.id,p.epic_id)=(v.organization_id,v.project_id,v.plan_id,t.epic_id)
            JOIN governance.plan_version_decisions d ON (d.organization_id,d.project_id,d.id,d.plan_version_id,d.content_hash)=
                (v.organization_id,v.project_id,e.decision_id,v.id,v.content_hash)
            WHERE (w.id,w.operation_id,w.organization_id,w.project_id)=(:run,:operation,:org,:project)
              AND w.started_with_readiness_evaluation_id IS NULL
              AND w.status IN ('WAITING_FOR_GATE','PREPARING')
              AND w.derivation_reason IS NULL AND w.derived_from_worker_run_id IS NULL
              AND NOT EXISTS (SELECT 1 FROM agents.worker_coordination_executions binding WHERE
                  (binding.organization_id,binding.project_id,binding.child_worker_run_id)=(w.organization_id,w.project_id,w.id))
              AND t.status='READY' AND jsonb_array_length(t.acceptance_criteria)>0
              AND d.decision='APPROVE' AND item.item_id=ANY(d.approved_items)
            FOR SHARE OF t
        """), self._params)
        if status is None or (status == "PREPARING" and await load_plan_primary_preparation_event(
            session, organization_id=self._scope.organization_id, project_id=self._scope.project_id,
            operation_id=self._scope.operation_id, worker_run_id=self._scope.worker_run_id,
        ) is None):
            raise BudgetNotEstablished("Worker budget authority is unavailable")

    async def _lock_ledger(self, session: AsyncSession) -> None:
        # A lock independent of account existence also serializes first establishment.
        # The three ledger tables only need read and append permissions.
        if await session.scalar(text("SELECT current_setting('transaction_isolation')")) != "read committed":
            raise BudgetUnenforceable("Worker budget storage requires read committed isolation")
        await session.execute(text("""
            SELECT pg_advisory_xact_lock(hashtextextended('ai_res.worker_budget:' || CAST(:run AS text), 0))
        """), self._params)

    async def _require_unexpired(self, session: AsyncSession, expires_at: datetime) -> None:
        # Recheck time after both the authority locks and the ledger lock.
        if await session.scalar(text("SELECT clock_timestamp() >= :expires"), {"expires": expires_at}):
            raise BudgetNotEstablished("Worker budget authority expired")

    async def _account(self, session: AsyncSession) -> Row[Any] | None:
        return (await session.execute(text("""
            SELECT max_total_tokens,max_cost,currency FROM execution.worker_run_budgets
            WHERE (worker_run_id,organization_id,project_id,grant_id,budget_profile_version)=(:run,:org,:project,:grant,:profile)
        """), self._params)).one_or_none()

    async def establish(
        self, budget: Budget, *, waiting_plan_assignment_id: UUID | None = None,
        authority_revalidate: Callable[[AsyncSession], Awaitable[None]] | None = None,
    ) -> None:
        """Record a trusted, configured limit. Replays cannot reset or change it."""
        if budget.max_total_tokens is not None:
            _tokens(budget.max_total_tokens)
        if budget.max_cost is not None:
            _money(budget.max_cost)
            if budget.currency is None or not budget.currency.strip():
                raise BudgetUnenforceable("the Worker cost budget needs an identifiable currency")
        limits = (budget.max_total_tokens, budget.max_cost, budget.currency if budget.max_cost is not None else None)
        try:
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(self._scope.organization_id, self._scope.project_id)
                session = uow.session
                if authority_revalidate is not None:
                    # Trusted DB-only callback shares the exact budget issuance transaction.
                    await authority_revalidate(session)
                correlation = None
                if waiting_plan_assignment_id is not None:
                    correlation = await lock_plan_worker_assignment(
                        session, assignment_id=waiting_plan_assignment_id, operation_id=self._scope.operation_id,
                        organization_id=self._scope.organization_id, project_id=self._scope.project_id,
                    )
                    if correlation is None:
                        raise BudgetNotEstablished("Worker budget authority is unavailable")
                expires_at = await self._lock_authority(session, reserve=False, waiting_correlation=correlation)
                await self._lock_ledger(session)
                await self._require_unexpired(session, expires_at)
                created = await session.scalar(text("""
                    INSERT INTO execution.worker_run_budgets(
                        worker_run_id,organization_id,project_id,grant_id,budget_profile_version,max_total_tokens,max_cost,currency
                    ) VALUES (:run,:org,:project,:grant,:profile,:tokens,:cost,:currency)
                    ON CONFLICT (worker_run_id) DO NOTHING
                    RETURNING worker_run_id
                """), self._params | {"tokens": limits[0], "cost": limits[1], "currency": limits[2]})
                account = await self._account(session)
                if account is None or tuple(account) != limits:
                    raise BudgetUnenforceable("the WorkerRun budget is already established with different authority or limits")
                if created is not None and correlation is not None:
                    await SqlAuditWriter(session).write(AuditRecord(
                        action="WORKER_RUN_BUDGET_ESTABLISHED", outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
                        resource_type="WORKER_RUN", resource_id=str(self._scope.worker_run_id),
                        organization_id=str(self._scope.organization_id), project_id=str(self._scope.project_id),
                        request_id=str(correlation), details={"grantId": str(self._scope.grant_id)},
                    ))
                    await self._require_unexpired(session, expires_at)
        except SQLAlchemyError:
            raise BudgetUnenforceable("Worker budget storage is unavailable") from None

    async def reserve(self, scope: str, *, tokens: int, cost: Decimal | None, currency: str | None) -> Reservation:
        if scope != self._scope.key:
            raise BudgetNotEstablished("Worker budget scope is unavailable")
        _tokens(tokens)
        if cost is not None:
            _money(cost)
        try:
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(self._scope.organization_id, self._scope.project_id)
                session = uow.session
                expires_at = await self._lock_authority(session, reserve=True)
                await self._lock_ledger(session)
                account = await self._account(session)
                if account is None:
                    raise BudgetNotEstablished("the WorkerRun budget is not established")
                hold = _ZERO
                if account.max_cost is not None:
                    if cost is None or currency != account.currency:
                        raise BudgetUnenforceable("a Worker cost budget requires rates in its currency")
                    hold = cost
                fits = await session.scalar(text("""
                    SELECT coalesce(coalesce(sum(coalesce(s.actual_tokens,r.reserved_tokens)),0) + CAST(:tokens AS bigint)
                                      <= CAST(:max_tokens AS bigint),true)
                       AND coalesce(coalesce(sum(coalesce(s.actual_cost,r.reserved_cost)),0) + CAST(:cost AS numeric)
                                      <= CAST(:max_cost AS numeric),true)
                    FROM execution.worker_budget_reservations r
                    LEFT JOIN execution.worker_budget_settlements s ON s.reservation_id=r.id
                    WHERE (r.worker_run_id,r.organization_id,r.project_id)=(:run,:org,:project)
                """), self._params | {"tokens": tokens, "cost": hold, "max_tokens": account.max_total_tokens, "max_cost": account.max_cost})
                if fits is not True:
                    raise BudgetExhausted("WorkerRun budget exhausted")
                await self._require_unexpired(session, expires_at)
                reservation_id = new_id()
                await session.execute(text("""
                    INSERT INTO execution.worker_budget_reservations(id,organization_id,project_id,worker_run_id,reserved_tokens,reserved_cost)
                    VALUES (:reservation,:org,:project,:run,:tokens,:cost)
                """), self._params | {"reservation": reservation_id, "tokens": tokens, "cost": hold})
            return Reservation(scope, reservation_id.int, tokens, hold)
        except SQLAlchemyError:
            raise BudgetUnenforceable("Worker budget storage is unavailable") from None

    async def settle(self, reservation: Reservation, *, tokens: int, cost: Decimal | None) -> None:
        await self._finish(reservation, released=False, tokens=tokens, cost=cost)

    async def release(self, reservation: Reservation) -> None:
        await self._finish(reservation, released=True, tokens=0, cost=_ZERO)

    async def _finish(self, reservation: Reservation, *, released: bool, tokens: int, cost: Decimal | None) -> None:
        _tokens(tokens)
        if cost is not None:
            _money(cost)
        if reservation.scope != self._scope.key or type(reservation.token) is not int or not 0 < reservation.token < 2**128:
            raise BudgetUnenforceable("Worker reservation does not match this scope")
        params = self._params | {"reservation": UUID(int=reservation.token)}
        try:
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(self._scope.organization_id, self._scope.project_id)
                session = uow.session
                await self._lock_ledger(session)
                held = (await session.execute(text("""
                    SELECT r.reserved_tokens,r.reserved_cost
                    FROM execution.worker_budget_reservations r
                    JOIN execution.worker_run_budgets b USING (organization_id,project_id,worker_run_id)
                    JOIN agents.worker_runs w ON (w.id,w.organization_id,w.project_id)=(b.worker_run_id,b.organization_id,b.project_id)
                    WHERE (r.id,r.organization_id,r.project_id,r.worker_run_id)=(:reservation,:org,:project,:run)
                      AND b.grant_id=:grant AND b.budget_profile_version=:profile AND w.operation_id=:operation
                """), params)).one_or_none()
                if held is None or tuple(held) != (reservation.tokens, reservation.cost):
                    raise BudgetUnenforceable("Worker reservation does not match this scope")
                # A missing actual cost cannot free the hold for a potentially billed call.
                charged = held.reserved_cost if cost is None else cost
                await session.execute(text("""
                    INSERT INTO execution.worker_budget_settlements(
                        reservation_id,organization_id,project_id,worker_run_id,released,actual_tokens,actual_cost
                    ) VALUES (:reservation,:org,:project,:run,:released,:tokens,:cost)
                    ON CONFLICT (reservation_id) DO NOTHING
                """), params | {"released": released, "tokens": tokens, "cost": charged})
                settled = (await session.execute(text("""
                    SELECT released,actual_tokens,actual_cost FROM execution.worker_budget_settlements
                    WHERE (reservation_id,organization_id,project_id,worker_run_id)=(:reservation,:org,:project,:run)
                """), params)).one()
                if tuple(settled) != (released, tokens, charged):
                    raise BudgetUnenforceable("Worker reservation already has a different settlement")
        except SQLAlchemyError:
            raise BudgetUnenforceable("Worker budget storage is unavailable") from None
