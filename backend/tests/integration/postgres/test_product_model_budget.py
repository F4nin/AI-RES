"""OD-21 product Model Gateway cap across real Manager and Worker scopes."""

from asyncio import TaskGroup, gather, sleep, timeout
from dataclasses import replace
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from ai_res.application.product_model_budget import ManagerModelBudgetScope, PostgresProductModelBudgetLedger, WorkerModelBudgetScope
from ai_res.application.reconcile_operations import prepare_assigned_start
from ai_res.application.worker_budget import PostgresWorkerBudgetLedger
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.llm.budget import Budget, Reservation
from ai_res.llm.errors import BudgetExhausted, BudgetNotEstablished, BudgetUnenforceable
from ai_res.modules.iam.platform_credentials import PlatformAction
from ai_res.modules.operations.execution_authority import OperationAssignments
from ai_res.modules.operations.repository import OperationRepository
from ai_res.orchestration.contracts import workflow_id_for

from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, count, engine_for, new_operation, spec, world  # noqa: F401
from .test_worker_budget import _scope as worker_scope

pytestmark = pytest.mark.postgres


async def manager_scope(factory) -> ManagerModelBudgetScope:
    command = replace(new_operation(ORG_B, PRJ_B), operation_type="MANAGER_MESSAGE")
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(ORG_B, PRJ_B)
        operation, _ = await OperationRepository(uow.session).create(command, spec())
        assignment = await OperationAssignments(uow.session).register(
            operation.id, namespace="fixture", actions=frozenset({PlatformAction.ACKNOWLEDGE_START}),
        )
    assert await prepare_assigned_start(factory, assignment, operation_type="MANAGER_MESSAGE", namespace="fixture")
    assignment_id, workflow_run_id = UUID(assignment.assignment_id), uuid4()
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(ORG_B, PRJ_B)
        assert await OperationAssignments(uow.session).bind_run(assignment_id, operation.id, workflow_run_id)
        operations = OperationRepository(uow.session)
        await operations.transition(operation, "QUEUED", spec("operation.queued"), workflow_id=workflow_id_for(operation.id))
        queued = await operations.get(operation.id)
        assert queued is not None
        await operations.transition(queued, "RUNNING", spec("operation.started"))
    return ManagerModelBudgetScope(ORG_B, PRJ_B, operation.id, assignment_id, workflow_run_id)


async def test_manager_and_worker_compete_for_one_global_cap(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    factory = create_session_factory(api)
    manager = await manager_scope(factory)
    run_scope = await worker_scope(api)
    worker = WorkerModelBudgetScope.from_run_budget(run_scope)
    await PostgresWorkerBudgetLedger(factory, run_scope).establish(Budget(max_cost=Decimal(50), currency="USD"))
    managers = PostgresProductModelBudgetLedger(factory, manager)
    workers = PostgresProductModelBudgetLedger(factory, worker)

    async def compete():
        return await gather(managers.reserve(manager.key, tokens=1, cost=Decimal(30), currency="USD"),
                            workers.reserve(worker.key, tokens=1, cost=Decimal(30), currency="USD"), return_exceptions=True)

    async with timeout(10), TaskGroup() as concurrent:
        with world.connect(autocommit=False) as blocker, world.connect() as observer:
            blocker.execute("SELECT pg_advisory_xact_lock(hashtextextended('ai_res.product_model_budget',0))")
            pending = concurrent.create_task(compete())
            while observer.execute("""
                SELECT count(*) FROM pg_stat_activity
                WHERE datname=current_database() AND usename='ai_res_api' AND %s=ANY(pg_blocking_pids(pid))
            """, (blocker.info.backend_pid,)).fetchone() != (2,):
                await sleep(0.01)
    outcomes = pending.result()
    [held] = [value for value in outcomes if isinstance(value, Reservation)]
    assert sum(isinstance(value, BudgetExhausted) for value in outcomes) == 1
    admitted, rejected = (managers, workers) if outcomes[0] is held else (workers, managers)
    rejected_key = worker.key if outcomes[0] is held else manager.key
    with pytest.raises(BudgetUnenforceable):
        await rejected.release(held)
    await gather(admitted.settle(held, tokens=2, cost=Decimal(29)), admitted.settle(held, tokens=2, cost=Decimal(29)))
    with pytest.raises(BudgetUnenforceable):
        await admitted.release(held)
    unused = await rejected.reserve(rejected_key, tokens=1, cost=Decimal(21), currency="USD")
    await gather(rejected.release(unused), rejected.release(unused))
    replacement = await rejected.reserve(rejected_key, tokens=1, cost=Decimal(21), currency="USD")
    assert replacement.cost == Decimal(21) and replacement.token != unused.token


async def test_utc_rollover_charges_unresolved_and_late_settled_holds(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    factory = create_session_factory(api)
    manager = await manager_scope(factory)
    ledger = PostgresProductModelBudgetLedger(factory, manager)
    original, paid_before_rollover = uuid4(), uuid4()
    with world.connect() as connection:
        insert = """
            INSERT INTO execution.product_model_budget_reservations(
                id,organization_id,project_id,operation_id,manager_assignment_id,manager_workflow_run_id,
                reserved_tokens,reserved_cost,reserved_at
            )
            VALUES (%s,%s,%s,%s,%s,%s,2,%s,
                    (date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC') - interval '1 second')
        """
        scope = (ORG_B, PRJ_B, manager.operation_id, manager.assignment_id, manager.workflow_run_id)
        connection.execute(insert, (original, *scope, Decimal(40)))
        connection.execute(insert, (paid_before_rollover, *scope, Decimal(5)))
        connection.execute("""
            INSERT INTO execution.product_model_budget_settlements(reservation_id,released,actual_tokens,actual_cost,settled_at)
            SELECT id,false,reserved_tokens,reserved_cost,reserved_at
            FROM execution.product_model_budget_reservations WHERE id=%s
        """, (paid_before_rollover,))
    # A restart in the next UTC month cannot discard a still-unresolved hold.
    restarted = PostgresProductModelBudgetLedger(create_session_factory(engine_for("ai_res_api")), manager)
    with pytest.raises(BudgetExhausted):
        await restarted.reserve(manager.key, tokens=1, cost=Decimal(11), currency="USD")
    held = Reservation(manager.key, original.int, 2, Decimal(40))
    await restarted.settle(held, tokens=2, cost=Decimal(35))
    # Actual late usage stays charged in the active cap as well as its original period.
    with pytest.raises(BudgetExhausted):
        await ledger.reserve(manager.key, tokens=1, cost=Decimal(16), currency="USD")
    assert (await ledger.reserve(manager.key, tokens=1, cost=Decimal(15), currency="USD")).cost == Decimal(15)
    with world.connect() as connection:
        assert connection.execute("""
            SELECT r.month_start<s.month_start AND s.month_start=date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date
            FROM execution.product_model_budget_reservations r JOIN execution.product_model_budget_settlements s ON s.reservation_id=r.id
            WHERE r.id=%s
        """, (original,)).fetchone() == (True,)


async def test_product_cost_requires_usd_and_exact_live_authority(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    factory = create_session_factory(api)
    manager = await manager_scope(factory)
    run_scope = await worker_scope(api)
    scope = WorkerModelBudgetScope.from_run_budget(run_scope)
    await PostgresWorkerBudgetLedger(factory, run_scope).establish(Budget(max_cost=Decimal(50), currency="USD"))
    ledger = PostgresProductModelBudgetLedger(factory, scope)
    for amount, currency in ((None, "USD"), (Decimal(1), "EUR"), (Decimal("-1"), "USD"), (Decimal("NaN"), "USD")):
        with pytest.raises(BudgetUnenforceable):
            await ledger.reserve(scope.key, tokens=1, cost=amount, currency=currency)
    for bad_tokens in (-1, True, 2**63):
        with pytest.raises(BudgetUnenforceable):
            await ledger.reserve(scope.key, tokens=bad_tokens, cost=Decimal(1), currency="USD")
    with pytest.raises(BudgetNotEstablished):
        await ledger.reserve("alternate-scope", tokens=1, cost=Decimal(1), currency="USD")
    for wrong in (replace(manager, workflow_run_id=uuid4()), replace(manager, organization_id=ORG_A, project_id=PRJ_A),
                  replace(scope, grant_id=uuid4())):
        with pytest.raises(BudgetNotEstablished):
            await PostgresProductModelBudgetLedger(factory, wrong).reserve(wrong.key, tokens=1, cost=Decimal(1), currency="USD")
    read_old_snapshot = create_session_factory(api.execution_options(isolation_level="REPEATABLE READ"))
    with pytest.raises(BudgetUnenforceable, match="read committed"):
        await PostgresProductModelBudgetLedger(read_old_snapshot, scope).reserve(scope.key, tokens=1, cost=Decimal(1), currency="USD")
    with pytest.raises(BudgetUnenforceable):
        await PostgresProductModelBudgetLedger(create_session_factory(engine_for("ai_res_worker_platform_api")), scope).reserve(
            scope.key, tokens=1, cost=Decimal(1), currency="USD",
        )
    held = await ledger.reserve(scope.key, tokens=2, cost=Decimal(3), currency="USD")
    for forged in (replace(held, token=0), replace(held, cost=Decimal(2))):
        with pytest.raises(BudgetUnenforceable):
            await ledger.release(forged)
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await uow.session.execute(text("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=:id"), {"id": scope.grant_id})
    with pytest.raises(BudgetNotEstablished):
        await ledger.reserve(scope.key, tokens=1, cost=Decimal(1), currency="USD")
    await ledger.settle(held, tokens=2, cost=None)
    with world.connect() as connection:
        assert connection.execute("SELECT actual_cost FROM execution.product_model_budget_settlements").fetchall() == [(Decimal(3),)]
        assert connection.execute("""
            SELECT has_table_privilege('ai_res_api','execution.product_model_budget_reservations','SELECT,INSERT')
        """).fetchone() == (False,)


async def test_worker_reservation_crosses_either_cap_without_partial_writes(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    factory = create_session_factory(api)
    manager = await manager_scope(factory)
    run = await worker_scope(api)
    scope = WorkerModelBudgetScope.from_run_budget(run)
    managers = PostgresProductModelBudgetLedger(factory, manager)
    workers = PostgresProductModelBudgetLedger(factory, scope)
    runs = PostgresWorkerBudgetLedger(factory, run)

    with pytest.raises(BudgetNotEstablished):
        await workers.reserve(scope.key, tokens=1, cost=Decimal(1), currency="USD")
    await runs.establish(Budget(max_total_tokens=4, max_cost=Decimal(10), currency="USD"))
    manager_hold = await managers.reserve(manager.key, tokens=1, cost=Decimal(45), currency="USD")
    with pytest.raises(BudgetExhausted):
        await workers.reserve(scope.key, tokens=1, cost=Decimal(6), currency="USD")
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM execution.worker_budget_reservations").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM execution.product_model_budget_reservations").fetchone() == (1,)
    await managers.release(manager_hold)
    with pytest.raises(BudgetExhausted):
        await workers.reserve(scope.key, tokens=1, cost=Decimal(11), currency="USD")
    assert await count(world, "SELECT count(*) FROM execution.product_model_budget_reservations WHERE worker_run_id=%s", scope.worker_run_id) == 0

    held = await workers.reserve(scope.key, tokens=3, cost=Decimal(3), currency="USD")
    with pytest.raises(BudgetExhausted):
        await workers.reserve(scope.key, tokens=2, cost=Decimal(1), currency="USD")
    with pytest.raises(BudgetUnenforceable):
        await runs.release(held)
    assert await count(world, "SELECT count(*) FROM execution.worker_budget_settlements") == 0
    assert await count(world, "SELECT count(*) FROM execution.product_model_budget_settlements WHERE reservation_id=%s", UUID(int=held.token)) == 0
    await gather(workers.settle(held, tokens=1, cost=Decimal(2)), workers.settle(held, tokens=1, cost=Decimal(2)))
    with world.connect() as connection:
        assert connection.execute("""
            SELECT r.id,r.reserved_tokens,r.reserved_cost,rs.actual_tokens,rs.actual_cost,ps.actual_tokens,ps.actual_cost
            FROM execution.worker_budget_reservations r
            JOIN execution.product_model_budget_reservations p ON p.id=r.id
            JOIN execution.worker_budget_settlements rs ON rs.reservation_id=r.id
            JOIN execution.product_model_budget_settlements ps ON ps.reservation_id=p.id
        """).fetchall() == [(UUID(int=held.token), 3, Decimal(3), 1, Decimal(2), 1, Decimal(2))]
    exact = await workers.reserve(scope.key, tokens=3, cost=Decimal(8), currency="USD")
    await workers.release(exact)
    await workers.release(exact)
    with world.connect() as connection:
        assert connection.execute("""
            SELECT r.released AND p.released
            FROM execution.worker_budget_settlements r JOIN execution.product_model_budget_settlements p USING (reservation_id)
            WHERE r.reservation_id=%s
        """, (UUID(int=exact.token),)).fetchone() == (True,)


async def test_pre_combination_worker_hold_and_late_charge_still_limit_the_run(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    factory = create_session_factory(api)
    run = await worker_scope(api)
    scope = WorkerModelBudgetScope.from_run_budget(run)
    workers = PostgresProductModelBudgetLedger(factory, scope)
    await PostgresWorkerBudgetLedger(factory, run).establish(Budget(max_total_tokens=5, max_cost=Decimal(10), currency="USD"))
    legacy = uuid4()
    with world.connect() as connection:
        # Same row shape as a Worker reservation created under 0079.
        connection.execute("""
            INSERT INTO execution.product_model_budget_reservations(
                id,organization_id,project_id,operation_id,worker_run_id,worker_grant_id,reserved_tokens,reserved_cost,reserved_at
            ) VALUES (%s,%s,%s,%s,%s,%s,4,7,clock_timestamp())
        """, (legacy, ORG_A, PRJ_A, scope.operation_id, scope.worker_run_id, scope.grant_id))
    with pytest.raises(BudgetExhausted):
        await workers.reserve(scope.key, tokens=2, cost=Decimal(1), currency="USD")
    with pytest.raises(BudgetExhausted):
        await workers.reserve(scope.key, tokens=1, cost=Decimal(4), currency="USD")
    original = Reservation(scope.key, legacy.int, 4, Decimal(7))
    await workers.settle(original, tokens=2, cost=Decimal(6))
    await workers.settle(original, tokens=2, cost=Decimal(6))
    assert await count(world, "SELECT count(*) FROM execution.worker_budget_reservations WHERE id=%s", legacy) == 0
    with pytest.raises(BudgetExhausted):
        await workers.reserve(scope.key, tokens=3, cost=Decimal(5), currency="USD")
    assert (await workers.reserve(scope.key, tokens=3, cost=Decimal(4), currency="USD")).cost == Decimal(4)
