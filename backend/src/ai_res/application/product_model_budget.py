"""Shared PostgreSQL BudgetLedgerPort for the OD-21 product cost cap."""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.application.worker_budget import WorkerBudgetScope
from ai_res.db.session import UnitOfWork
from ai_res.llm.budget import BudgetLedgerPort, Reservation
from ai_res.llm.errors import BudgetExhausted, BudgetNotEstablished, BudgetUnenforceable
from ai_res.platform.ids import new_id

_MAX_BIGINT = 2**63 - 1
_ZERO = Decimal(0)


@dataclass(frozen=True, slots=True)
class ManagerModelBudgetScope:
    organization_id: UUID
    project_id: UUID
    operation_id: UUID
    assignment_id: UUID
    workflow_run_id: UUID

    @property
    def key(self) -> str:
        return f"manager-intake:{self.operation_id}:{self.assignment_id}"


@dataclass(frozen=True, slots=True)
class WorkerModelBudgetScope:
    organization_id: UUID
    project_id: UUID
    operation_id: UUID
    worker_run_id: UUID
    grant_id: UUID

    @classmethod
    def from_run_budget(cls, scope: WorkerBudgetScope) -> "WorkerModelBudgetScope":
        return cls(scope.organization_id, scope.project_id, scope.operation_id, scope.worker_run_id, scope.grant_id)

    @property
    def key(self) -> str:
        return f"worker-run:{self.worker_run_id}:{self.grant_id}"


def _validate_tokens(tokens: int) -> None:
    if type(tokens) is not int or not 0 <= tokens <= _MAX_BIGINT:
        raise BudgetUnenforceable("invalid product budget token amount")


def _validate_cost(cost: Decimal) -> None:
    if not isinstance(cost, Decimal) or not cost.is_finite() or cost < 0:
        raise BudgetUnenforceable("invalid product budget cost amount")


class PostgresProductModelBudgetLedger(BudgetLedgerPort):
    """One caller, charged to the same durable monthly cap as all other callers."""

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], scope: ManagerModelBudgetScope | WorkerModelBudgetScope,
    ) -> None:
        self._factory = factory
        self._scope = scope
        if isinstance(scope, ManagerModelBudgetScope):
            self._params: dict[str, UUID | None] = {
                "operation": scope.operation_id, "assignment": scope.assignment_id, "workflow_run": scope.workflow_run_id,
                "worker_run": None, "grant": None,
            }
        else:
            self._params = {"operation": scope.operation_id, "assignment": None, "workflow_run": None,
                            "worker_run": scope.worker_run_id, "grant": scope.grant_id}

    async def reserve(self, scope: str, *, tokens: int, cost: Decimal | None, currency: str | None) -> Reservation:
        if scope != self._scope.key:
            raise BudgetNotEstablished("product budget scope is unavailable")
        if cost is None or currency != "USD":
            raise BudgetUnenforceable("the product budget requires a cost estimate in USD")
        _validate_tokens(tokens)
        _validate_cost(cost)
        reservation_id = new_id()
        try:
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(self._scope.organization_id, self._scope.project_id)
                result = await self._reserve_in_uow(uow.session, reservation_id, tokens, cost)
                if result == "EXHAUSTED":
                    raise BudgetExhausted("product model budget exhausted")
                if result == "DENIED":
                    raise BudgetNotEstablished("product budget scope is unavailable")
                if result != "RESERVED":
                    raise BudgetUnenforceable("product budget requires a valid read committed transaction")
        except SQLAlchemyError:
            raise BudgetUnenforceable("product budget storage is unavailable") from None
        return Reservation(scope, reservation_id.int, tokens, cost)

    async def _reserve_in_uow(self, session: AsyncSession, reservation_id: UUID, tokens: int, cost: Decimal) -> str | None:
        result = await session.scalar(text("""
            SELECT execution.reserve_product_model_budget(
                :operation,:assignment,:workflow_run,:worker_run,:grant,:reservation,:tokens,:cost
            )
        """), self._params | {"reservation": reservation_id, "tokens": tokens, "cost": cost})
        return result if isinstance(result, str) else None

    async def settle(self, reservation: Reservation, *, tokens: int, cost: Decimal | None) -> None:
        await self._finish(reservation, released=False, tokens=tokens, cost=cost)

    async def release(self, reservation: Reservation) -> None:
        await self._finish(reservation, released=True, tokens=0, cost=_ZERO)

    async def _finish(self, reservation: Reservation, *, released: bool, tokens: int, cost: Decimal | None) -> None:
        if reservation.scope != self._scope.key or type(reservation.token) is not int or not 0 < reservation.token < 2**128:
            raise BudgetUnenforceable("product reservation does not match this scope")
        _validate_tokens(tokens)
        if cost is not None:
            _validate_cost(cost)
        try:
            async with UnitOfWork(self._factory) as uow:
                await uow.with_tenant(self._scope.organization_id, self._scope.project_id)
                done = await uow.session.scalar(text("""
                    SELECT execution.finish_product_model_budget(
                        :operation,:assignment,:workflow_run,:worker_run,:grant,:reservation,
                        :expected_tokens,:expected_cost,:released,:tokens,:cost
                    )
                """), self._params | {
                    "reservation": UUID(int=reservation.token), "expected_tokens": reservation.tokens,
                    "expected_cost": reservation.cost, "released": released, "tokens": tokens, "cost": cost,
                })
                if done is not True:
                    raise BudgetUnenforceable("product reservation does not match this scope or settlement")
        except SQLAlchemyError:
            raise BudgetUnenforceable("product budget storage is unavailable") from None
