"""Durable WorkerRun reservations against real PostgreSQL and runtime roles."""

from asyncio import TaskGroup, gather, sleep, timeout
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

from ai_res.application.worker_budget import PostgresWorkerBudgetLedger, WorkerBudgetScope
from ai_res.application.worker_dispatch import AuthorizedWorkerGrant, WorkerGrantScope, record_worker_grant
from ai_res.db.cas import canonical_json
from ai_res.db.session import create_session_factory
from ai_res.llm.budget import Budget, Reservation
from ai_res.llm.errors import BudgetExhausted, BudgetNotEstablished, BudgetUnenforceable
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.readiness.repository import NewCheck
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.platform.clock import utc_now

from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, engine_for, evaluation, seed_dispatch_evidence, spec, tenant_uow, world  # noqa: F401
from .test_worker_result_service import created_run

pytestmark = pytest.mark.postgres


async def _scope(api) -> WorkerBudgetScope:
    run = await created_run(api, start=False)
    scope = WorkerGrantScope.model_validate({
        "resources": (), "actions": ("worker_run.read_input",), "tools": (), "modelProfileId": uuid4(),
        "classification": "INTERNAL", "egressPolicy": "fixture", "budgetProfileVersion": "test-budget-v1",
    })
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        operations = OperationRepository(uow.session)
        operation = await operations.get(run.operation_id)
        assert operation is not None
        await operations.transition(operation, "QUEUED", spec("operation.queued"))
        operation = await operations.get(run.operation_id)
        assert operation is not None
        await operations.transition(operation, "RUNNING", spec("operation.started"))
        runs = WorkerRunRepository(uow.session)
        await runs.transition(run, "PREPARING", spec("worker_run.preparation_started"))
        preparing = await runs.get(run.id)
        assert preparing is not None
        await runs.transition(preparing, "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_requested"))
        waiting = await runs.get(run.id)
        assert waiting is not None
        grant = await record_worker_grant(
            uow.session,
            AuthorizedWorkerGrant(waiting, "p1", canonical_json(scope.model_dump(by_alias=True, mode="json")),
                                  utc_now() + timedelta(minutes=5)),
            correlation_id=uuid4(),
        )
        assessed = replace(evaluation(run.id, "READY", 1), output_contract_version="1.1",
                           grant_snapshot_ref=grant.snapshot_ref(), budget_profile_version=scope.budget_profile_version)
        ev = await seed_dispatch_evidence(uow.session, assessed, [NewCheck("TASK_ACTIVE", "PASS", "INFO")])
        waiting = await runs.get(run.id)
        assert waiting is not None
        await runs.start(waiting, ev, spec("worker_run.started"))
        starting = await runs.get(run.id)
        assert starting is not None
        await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))
    return WorkerBudgetScope(ORG_A, PRJ_A, run.operation_id, run.id, grant.id, scope.budget_profile_version)


async def test_hold_survives_a_new_ledger_and_settlement_is_idempotent(engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    scope = await _scope(api)
    ledger = PostgresWorkerBudgetLedger(create_session_factory(api), scope)
    with pytest.raises(BudgetNotEstablished):
        await ledger.reserve(scope.key, tokens=1, cost=None, currency=None)
    await ledger.establish(Budget(max_total_tokens=10, max_cost=Decimal("1.00"), currency="USD"))
    with pytest.raises(BudgetUnenforceable):
        await ledger.establish(Budget(max_total_tokens=20))
    assert await ledger.establish(Budget(max_total_tokens=10, max_cost=Decimal("1.00"), currency="USD")) is None
    with pytest.raises(BudgetUnenforceable):
        await ledger.reserve(scope.key, tokens=1, cost=Decimal("0.01"), currency="EUR")
    with pytest.raises(BudgetUnenforceable):
        await ledger.reserve(scope.key, tokens=1, cost=None, currency="USD")
    with pytest.raises(BudgetUnenforceable):
        await ledger.establish(Budget(max_cost=Decimal("1"), currency=" "))
    held = await ledger.reserve(scope.key, tokens=10, cost=Decimal("0.90"), currency="USD")
    restarted = PostgresWorkerBudgetLedger(create_session_factory(engine_for("ai_res_api")), scope)
    with pytest.raises(BudgetExhausted):
        await restarted.reserve(scope.key, tokens=1, cost=Decimal("0.01"), currency="USD")
    await gather(*(restarted.settle(held, tokens=3, cost=Decimal("0.20")) for _ in range(2)))
    with pytest.raises(BudgetUnenforceable):
        await restarted.settle(held, tokens=4, cost=Decimal("0.20"))
    with pytest.raises(BudgetUnenforceable):
        await restarted.release(held)
    next_hold = await restarted.reserve(scope.key, tokens=7, cost=Decimal("0.80"), currency="USD")
    await gather(*(restarted.release(next_hold) for _ in range(2)))
    assert (await restarted.reserve(scope.key, tokens=7, cost=Decimal("0.80"), currency="USD")).token != next_hold.token


async def test_reservations_serialize_and_revocation_preserves_settlement(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    scope = await _scope(api)
    ledger = PostgresWorkerBudgetLedger(create_session_factory(api), scope)
    await ledger.establish(Budget(max_cost=Decimal("1"), currency="USD"))
    async with timeout(10), TaskGroup() as concurrent:
        with world.connect(autocommit=False) as blocker, world.connect() as observer:
            blocker.execute("SELECT pg_advisory_xact_lock(hashtextextended('ai_res.worker_budget:' || %s,0))",
                            (str(scope.worker_run_id),))
            async def compete():
                return await gather(*(ledger.reserve(scope.key, tokens=3, cost=Decimal("0.60"), currency="USD") for _ in range(2)),
                                    return_exceptions=True)

            reserving = concurrent.create_task(compete())
            while observer.execute("""
                SELECT count(*) FROM pg_stat_activity
                WHERE datname=current_database() AND usename='ai_res_api' AND %s=ANY(pg_blocking_pids(pid))
            """, (blocker.info.backend_pid,)).fetchone() != (2,):
                await sleep(0.01)
    outcomes = reserving.result()
    [held] = [value for value in outcomes if isinstance(value, Reservation)]
    assert sum(isinstance(value, BudgetExhausted) for value in outcomes) == 1
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await uow.session.execute(text("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=:id"),
                                  {"id": scope.grant_id})
    with pytest.raises(BudgetNotEstablished):
        await ledger.reserve(scope.key, tokens=1, cost=Decimal("0.01"), currency="USD")
    await ledger.settle(held, tokens=12, cost=None)
    with world.connect() as connection:
        assert connection.execute("SELECT actual_tokens,actual_cost FROM execution.worker_budget_settlements").fetchone() == (12, Decimal("0.60"))


async def test_exact_run_grant_tenant_and_reservation_identity(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    scope = await _scope(api)
    factory = create_session_factory(api)
    ledger = PostgresWorkerBudgetLedger(factory, scope)
    await ledger.establish(Budget(max_total_tokens=5))
    held = await ledger.reserve(scope.key, tokens=3, cost=None, currency=None)
    for wrong in (replace(scope, grant_id=uuid4()), replace(scope, worker_run_id=uuid4()),
                  replace(scope, operation_id=uuid4()), replace(scope, organization_id=ORG_B, project_id=PRJ_B),
                  replace(scope, budget_profile_version="another-budget")):
        wrong_ledger = PostgresWorkerBudgetLedger(factory, wrong)
        with pytest.raises(BudgetNotEstablished):
            await wrong_ledger.reserve(wrong.key, tokens=1, cost=None, currency=None)
        with pytest.raises(BudgetUnenforceable):
            await wrong_ledger.release(held)
    with pytest.raises(BudgetUnenforceable):
        await ledger.release(replace(held, tokens=1))
    with pytest.raises(BudgetUnenforceable):
        await ledger.release(replace(held, token=0))
    with pytest.raises(BudgetNotEstablished):
        await ledger.reserve("unassigned", tokens=1, cost=None, currency=None)
    worker_ledger = PostgresWorkerBudgetLedger(create_session_factory(engine_for("ai_res_worker_platform_api")), scope)
    with pytest.raises(BudgetUnenforceable):
        await worker_ledger.establish(Budget(max_total_tokens=5))
    with pytest.raises(BudgetUnenforceable):
        await worker_ledger.reserve(scope.key, tokens=1, cost=None, currency=None)
    with pytest.raises(BudgetUnenforceable):
        await worker_ledger.release(held)
    snapshot_ledger = PostgresWorkerBudgetLedger(create_session_factory(api.execution_options(isolation_level="REPEATABLE READ")), scope)
    with pytest.raises(BudgetUnenforceable, match="read committed"):
        await snapshot_ledger.reserve(scope.key, tokens=1, cost=None, currency=None)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_B, PRJ_B)
        assert await uow.session.scalar(text("SELECT count(*) FROM execution.worker_budget_reservations")) == 0
    with world.connect() as connection:
        assert not connection.execute(
            "SELECT has_table_privilege('ai_res_worker_platform_api','execution.worker_budget_reservations','SELECT,INSERT')",
        ).fetchone()[0]


async def test_conflicting_terminal_operations_have_one_winner_and_exact_cost(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    scope = await _scope(api)
    ledger = PostgresWorkerBudgetLedger(create_session_factory(api), scope)
    await ledger.establish(Budget(max_cost=Decimal("1"), currency="USD"))
    held = await ledger.reserve(scope.key, tokens=1, cost=Decimal("1"), currency="USD")
    with pytest.raises(BudgetExhausted):
        await ledger.reserve(scope.key, tokens=1, cost=Decimal("1e-40"), currency="USD")
    outcomes = await gather(ledger.settle(held, tokens=1, cost=Decimal("0.75")), ledger.release(held), return_exceptions=True)
    assert outcomes.count(None) == 1
    assert sum(isinstance(value, BudgetUnenforceable) for value in outcomes) == 1
    expected = (False, 1, Decimal("0.75")) if outcomes[0] is None else (True, 0, Decimal(0))
    with world.connect() as connection:
        assert connection.execute(
            "SELECT released,actual_tokens,actual_cost FROM execution.worker_budget_settlements",
        ).fetchall() == [expected]


async def test_invalid_economics_and_expired_deadline_fail_closed(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    scope = await _scope(api)
    ledger = PostgresWorkerBudgetLedger(create_session_factory(api), scope)
    await ledger.establish(Budget(max_total_tokens=10))
    for invalid_tokens in (-1, True, 2**63):
        with pytest.raises(BudgetUnenforceable, match="token amount"):
            await ledger.reserve(scope.key, tokens=invalid_tokens, cost=None, currency=None)
    for invalid_cost in (Decimal("-1"), Decimal("Infinity"), Decimal("NaN")):
        with pytest.raises(BudgetUnenforceable, match="cost amount"):
            await ledger.reserve(scope.key, tokens=1, cost=invalid_cost, currency="USD")
    pending = await ledger.reserve(scope.key, tokens=3, cost=None, currency=None)
    with world.connect() as connection:
        connection.execute(
            "UPDATE agents.worker_runs SET deadline_at=clock_timestamp(),row_version=row_version+1 WHERE id=%s", (scope.worker_run_id,),
        )
    with pytest.raises(BudgetNotEstablished, match="authority expired"):
        await ledger.reserve(scope.key, tokens=1, cost=None, currency=None)
    await ledger.settle(pending, tokens=1, cost=None)
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM execution.worker_budget_reservations").fetchone() == (1,)


async def test_grant_issuance_replays_exact_authority_without_duplicate_audit(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    run = await created_run(api, start=False)
    scope = WorkerGrantScope.model_validate({
        "resources": (), "actions": ("worker_run.read_input",), "tools": (), "modelProfileId": uuid4(),
        "classification": "INTERNAL", "egressPolicy": "fixture", "budgetProfileVersion": "test-budget-v1",
    })
    authorized = AuthorizedWorkerGrant(
        run, "p1", canonical_json(scope.model_dump(by_alias=True, mode="json")), utc_now() + timedelta(minutes=5),
    )

    async def issue(intent=authorized):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await record_worker_grant(uow.session, intent, correlation_id=uuid4())

    first, replay = await gather(issue(), issue())
    repeated = await issue()
    assert first == replay == repeated
    later_expiry = replace(authorized, expires_at=authorized.expires_at + timedelta(seconds=1))
    assert await issue(later_expiry) == first
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM execution.worker_run_grants WHERE worker_run_id=%s", (run.id,)).fetchone() == (1,)
        assert connection.execute(
            "SELECT count(*) FROM audit.audit_events WHERE action='WORKER_RUN_GRANT_ISSUED' AND object_id=%s", (run.id,),
        ).fetchone() == (1,)
