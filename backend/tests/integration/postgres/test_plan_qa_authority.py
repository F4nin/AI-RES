"""Derived QA authority uses actual Policy, immutable obligation and separate budget."""

from asyncio import gather
from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from ai_res.application.plan_qa_authority import PlanQAAuthorityPreparer
from ai_res.application.plan_worker_grant_policy import PlanWorkerGrantPolicy
from ai_res.application.worker_budget import PostgresWorkerBudgetLedger
from ai_res.db.session import create_session_factory
from ai_res.llm.errors import BudgetNotEstablished
from ai_res.platform.problems import ProblemError
from ai_res.platform.worker_runtime_contract import WORKER_CHECKPOINT_ACTIONS, WorkerPlatformAction

from .test_plan_qa_producer import _scenario
from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, _insert_plan_readiness_decision, engine_for, tenant_uow, world  # noqa: F401

pytestmark = pytest.mark.postgres
_ACTIONS = (
    WorkerPlatformAction.READ_INPUT.value, WorkerPlatformAction.STORE_NOTICE.value, WorkerPlatformAction.STORE_RESULT.value,
    *(action.value for action in WORKER_CHECKPOINT_ACTIONS),
)


def _preparer(engine, config, producer, *, policy=None):
    factory = create_session_factory(engine)
    return PlanQAAuthorityPreparer(
        factory, PlanWorkerGrantPolicy(factory, policy_version="p1") if policy is None else policy, producer, config,
        policy_version="p1", grant_lifetime=timedelta(minutes=2), actions=_ACTIONS, authorization_timeout_seconds=5,
    )


async def _prepare(preparer, run, result, assignment, *, organization=ORG_A, project=PRJ_A):
    return await preparer.prepare(organization_id=organization, project_id=project, operation_id=run.operation_id,
                                  assignment_id=assignment, source_worker_run_id=run.id, source_result_id=result)


def _resume(pg, operation):
    # Parent Manager orchestration owns the canonical resume. This fixture starts
    # after that transition, and does not claim a native workflow execution.
    with pg.connect() as connection:
        connection.execute("UPDATE operations.operations SET status='RUNNING',row_version=row_version+1 WHERE id=%s", (operation,))


async def test_qa_authority_replays_one_review_grant_and_budget_without_gate(world, engine_for):  # noqa: F811
    engine, run, result, _, config, producer, assignment, _, _ = await _scenario(world, engine_for)
    _resume(world, run.operation_id)
    preparer = _preparer(engine, config, producer)
    first, replay = await gather(*(_prepare(preparer, run, result, assignment) for _ in range(2)))
    assert first == replay == await _prepare(preparer, run, result, assignment)
    assert first.worker_run_id != run.id
    with world.connect() as connection:
        assert connection.execute("SELECT derived_from_worker_run_id,status FROM agents.worker_runs WHERE id=%s",
                                  (first.worker_run_id,)).fetchone() == (run.id, "PREPARING")
        scope, = connection.execute("SELECT scope_snapshot FROM execution.worker_run_grants WHERE id=%s", (first.grant_id,)).fetchone()
        assert scope["modelProfileId"] == str(config.model_profile_id) and scope["tools"] == []
        assert (scope["classification"], scope["egressPolicy"], scope["budgetProfileVersion"]) == (
            config.classification, config.egress_policy, config.budget_profile_version,
        )
        assert connection.execute("SELECT grant_id,max_total_tokens,max_cost,currency FROM execution.worker_run_budgets WHERE worker_run_id=%s",
                                  (first.worker_run_id,)).fetchone() == (
            first.grant_id, config.budget.max_total_tokens, config.budget.max_cost, config.budget.currency,
        )
        assert connection.execute("SELECT count(*) FROM execution.worker_run_grants WHERE worker_run_id=%s", (first.worker_run_id,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews WHERE source_result_id=%s", (result,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='WORKER_RUN_BUDGET_ESTABLISHED' AND object_id=%s",
                                  (first.worker_run_id,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", (first.worker_run_id,)).fetchone() == (0,)


@pytest.mark.parametrize("invalid", ["waiting", "assignment", "source", "tenant", "policy"])
async def test_qa_authority_denies_unavailable_or_foreign_scope(world, engine_for, invalid):  # noqa: F811
    engine, run, result, _, config, producer, assignment, _, _ = await _scenario(world, engine_for)
    if invalid != "waiting":
        _resume(world, run.operation_id)
    if invalid == "assignment":
        with world.connect() as connection:
            connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=%s", (assignment,))
    policy = PlanWorkerGrantPolicy(create_session_factory(engine), policy_version="stale") if invalid == "policy" else None
    preparer = _preparer(engine, config, producer, policy=policy)
    with pytest.raises(ProblemError):
        await _prepare(preparer, run, uuid4() if invalid == "source" else result, assignment,
                       organization=ORG_B if invalid == "tenant" else ORG_A, project=PRJ_B if invalid == "tenant" else PRJ_A)
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM execution.worker_run_grants").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM execution.worker_run_budgets").fetchone() == (0,)


async def test_qa_authority_requires_actual_policy_object(world, engine_for):  # noqa: F811
    engine, _, _, _, config, producer, _, _, _ = await _scenario(world, engine_for)
    with pytest.raises(ValueError):
        PlanQAAuthorityPreparer(create_session_factory(engine), None, producer, config, policy_version="p1",
                                grant_lifetime=timedelta(minutes=2), actions=_ACTIONS, authorization_timeout_seconds=5)


async def test_manager_changed_between_policy_and_grant_prevents_issuance(world, engine_for, monkeypatch):  # noqa: F811
    engine, run, result, _, config, producer, assignment, workflow, decision = await _scenario(world, engine_for)
    _resume(world, run.operation_id)
    preparer = _preparer(engine, config, producer)
    policy = preparer._policy
    decide = policy.decide

    async def deny_after_authorization(request):
        allowed = await decide(request)
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await _insert_plan_readiness_decision(uow.session, run.operation_id, assignment, workflow, UUID(decision["planItemId"]),
                                                  decision | {"decisionId": str(uuid4()), "outcome": "NOT_READY"})
        return allowed

    monkeypatch.setattr(policy, "decide", deny_after_authorization)
    with pytest.raises(ProblemError):
        await _prepare(preparer, run, result, assignment)
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM execution.worker_run_grants").fetchone() == (0,)


@pytest.mark.parametrize("change", ["grant", "assignment", "manager"])
async def test_authority_is_rechecked_inside_budget_transaction(world, engine_for, monkeypatch, change):  # noqa: F811
    engine, run, result, _, config, producer, assignment, workflow, decision = await _scenario(world, engine_for)
    _resume(world, run.operation_id)
    establish = PostgresWorkerBudgetLedger.establish

    async def invalidate_before_budget(ledger, budget, **kwargs):
        if change == "manager":
            async with tenant_uow(engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                await _insert_plan_readiness_decision(uow.session, run.operation_id, assignment, workflow, UUID(decision["planItemId"]),
                                                      decision | {"decisionId": str(uuid4()), "outcome": "NOT_READY"})
        else:
            with world.connect() as connection:
                if change == "grant":
                    connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE revoked_at IS NULL")
                else:
                    connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=%s", (assignment,))
        return await establish(ledger, budget, **kwargs)

    monkeypatch.setattr(PostgresWorkerBudgetLedger, "establish", invalidate_before_budget)
    with pytest.raises((ProblemError, BudgetNotEstablished)):
        await _prepare(_preparer(engine, config, producer), run, result, assignment)
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM execution.worker_run_budgets").fetchone() == (0,)


async def test_revoked_grant_never_rebinds_existing_qa_budget(world, engine_for):  # noqa: F811
    engine, run, result, _, config, producer, assignment, _, _ = await _scenario(world, engine_for)
    _resume(world, run.operation_id)
    preparer = _preparer(engine, config, producer)
    first = await _prepare(preparer, run, result, assignment)
    with world.connect() as connection:
        connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (first.grant_id,))
    with pytest.raises(ProblemError):
        await _prepare(preparer, run, result, assignment)
    with world.connect() as connection:
        assert connection.execute("SELECT id FROM execution.worker_run_grants WHERE worker_run_id=%s", (first.worker_run_id,)).fetchall() == [(first.grant_id,)]
        assert connection.execute("SELECT grant_id FROM execution.worker_run_budgets WHERE worker_run_id=%s",
                                  (first.worker_run_id,)).fetchone() == (first.grant_id,)
