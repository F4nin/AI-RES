"""Production root PRIMARY preparation through grant and durable budget."""

import json
from asyncio import Barrier, gather, timeout
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

from ai_res.application import plan_primary_gate
from ai_res.application.plan_approval_consumer import PlanApprovalSchedule, PlanPrimaryBudget, PlanPrimarySchedule
from ai_res.application.plan_primary_page import prepare_plan_primary_page
from ai_res.application.plan_primary_producer import PlanPrimaryProducer, PlanPrimaryProducerConfig
from ai_res.application.reconcile_scheduler import ReconciliationScope
from ai_res.application.worker_budget import PostgresWorkerBudgetLedger
from ai_res.db.session import create_session_factory
from ai_res.llm.budget import Budget
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.orchestration.contracts import PLAN_WORKFLOW_CONTRACT_VERSION
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.worker_runtime_contract import WORKER_CHECKPOINT_ACTIONS, WorkerPlatformAction

from .conftest import seed_worker_definition_version
from .test_plan_worker_grant_policy import _policy, _policy_fixture
from .test_repositories import ORG_A, PRJ_A, engine_for, tenant_uow, world  # noqa: F401

pytestmark = pytest.mark.postgres


def _config():
    return PlanPrimaryProducerConfig(
        policy_version="p1", model_profile_id=None, classification="INTERNAL", egress_policy="EXTERNAL",
        budget_profile_version="b1", grant_lifetime=timedelta(minutes=5),
        budget=Budget(max_total_tokens=5000, max_cost=Decimal("1"), currency="USD"),
        actions=(
            WorkerPlatformAction.READ_INPUT.value, WorkerPlatformAction.STORE_NOTICE.value, WorkerPlatformAction.STORE_RESULT.value,
            *(action.value for action in WORKER_CHECKPOINT_ACTIONS),
        ),
        tools=(),
    )


def _producer(engine, profile):
    return PlanPrimaryProducer(create_session_factory(engine), _policy(engine), _config().with_model_profile(profile))


async def test_primary_producer_is_idempotent_and_stops_before_gate(world, engine_for):  # noqa: F811
    engine, operation, existing, context, profile, decision, workflow_run = await _policy_fixture(world, engine_for)
    assignment = await _assignment(engine, operation)
    producer = _producer(engine, profile)

    async def prepare():
        return await producer.prepare(
            organization_id=ORG_A, project_id=PRJ_A, operation_id=operation,
            assignment_id=assignment, decision_id=decision["decisionId"],
        )

    first, replay = await gather(prepare(), prepare())
    repeated = await prepare()
    assert first == replay == repeated
    assert first.worker_run_id == existing.id
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (existing.id,)).fetchone() == ("PREPARING",)
        assert connection.execute("SELECT count(*) FROM execution.worker_run_grants WHERE worker_run_id=%s", (existing.id,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM execution.worker_run_budgets WHERE worker_run_id=%s", (existing.id,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='WORKER_RUN_GRANT_ISSUED' AND object_id=%s",
                                  (existing.id,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='WORKER_RUN_BUDGET_ESTABLISHED' AND object_id=%s",
                                  (existing.id,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", (existing.id,)).fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM execution.readiness_dispatch_leases WHERE worker_run_id=%s", (existing.id,)).fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s", (existing.id,)).fetchone() == (0,)


async def test_primary_producer_reuses_committed_grant_after_budget_failure(world, engine_for, monkeypatch):  # noqa: F811
    engine, operation, existing, context, profile, decision, workflow_run = await _policy_fixture(world, engine_for)
    assignment = await _assignment(engine, operation)
    producer = _producer(engine, profile)

    async def prepare():
        return await producer.prepare(
            organization_id=ORG_A, project_id=PRJ_A, operation_id=operation,
            assignment_id=assignment, decision_id=decision["decisionId"],
        )

    async def fail_budget_audit(writer, record):
        if record.action == "WORKER_RUN_BUDGET_ESTABLISHED":
            raise RuntimeError("fixture budget audit failed")
        return await SqlAuditWriter.write_original(writer, record)

    monkeypatch.setattr(SqlAuditWriter, "write_original", SqlAuditWriter.write, raising=False)
    monkeypatch.setattr(SqlAuditWriter, "write", fail_budget_audit)
    with pytest.raises(RuntimeError, match="fixture budget audit failed"):
        await prepare()
    monkeypatch.undo()
    authority = await prepare()
    assert authority.grant_id is not None
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM execution.worker_run_grants WHERE worker_run_id=%s", (existing.id,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM execution.worker_run_budgets WHERE worker_run_id=%s", (existing.id,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='WORKER_RUN_GRANT_ISSUED' AND object_id=%s",
                                  (existing.id,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='WORKER_RUN_BUDGET_ESTABLISHED' AND object_id=%s",
                                  (existing.id,)).fetchone() == (1,)


async def test_primary_page_selects_only_candidates_missing_authority(world, engine_for):  # noqa: F811
    engine, operation, existing, context, profile, decision, workflow_run = await _policy_fixture(world, engine_for)
    producer = _producer(engine, profile)
    after = await prepare_plan_primary_page(
        create_session_factory(engine), producer, ORG_A, PRJ_A, namespace="grant-policy-test", page_size=1,
    )
    assert after is not None and after.operation_id == operation
    assert await prepare_plan_primary_page(
        create_session_factory(engine), producer, ORG_A, PRJ_A, namespace="grant-policy-test", page_size=1,
    ) is None


def test_primary_schedule_builds_explicit_producer_configuration():
    profile = uuid4()
    schedule = PlanApprovalSchedule(
        scopes=(ReconciliationScope(organization_id=ORG_A, project_id=PRJ_A),),
        interval_seconds=1, page_timeout_seconds=1, page_size=1,
        workflow_contract_version=PLAN_WORKFLOW_CONTRACT_VERSION,
        primary=PlanPrimarySchedule(
            policy_version="p1", model_profile_id=profile, classification="INTERNAL", egress_policy="EXTERNAL",
            budget_profile_version="b1", grant_lifetime_seconds=30,
            budget=PlanPrimaryBudget(max_total_tokens=100, max_cost=Decimal("0.25"), currency="USD"),
        ),
    )
    assert schedule.primary is not None
    config = schedule.primary.producer_config()
    assert config.model_profile_id == profile
    assert config.budget.max_total_tokens == 100
    assert set(config.actions) >= {WorkerPlatformAction.READ_INPUT.value, WorkerPlatformAction.STORE_RESULT.value}
    assert config.tools == ()


def _gate_producer(engine, profile, **overrides):
    config = replace(_config().with_model_profile(profile), lease_lifetime=timedelta(minutes=2), **overrides)
    return PlanPrimaryProducer(create_session_factory(engine), _policy(engine), config)


def _insert_context_rule(world, *, item_count=1, impact="I0_NO_IMPACT"):  # noqa: F811
    rule, version = uuid4(), uuid4()
    with world.connect() as connection:
        user, = connection.execute("SELECT id FROM iam.users LIMIT 1").fetchone()
        connection.execute(
            "INSERT INTO governance.rules(id,level,rule_key,title) VALUES (%s,'SYSTEM','gate.complete','Gate completeness')", (rule,),
        )
        connection.execute("""
            INSERT INTO governance.rule_versions(id,rule_id,level,version_number,condition,action,author_type,status,approver_user_id,approved_at,valid_from)
            VALUES (%s,%s,'SYSTEM',1,%s::jsonb,%s::jsonb,'USER','DRAFT',NULL,NULL,NULL)
        """, (
            version, rule,
            json.dumps({"op": "eq", "field": "context_item_count", "value": item_count}),
            json.dumps({"schemaVersion": "1.0", "effects": [{"kind": "MINIMUM_IMPACT", "impact": impact}]}),
        ))
        connection.execute("UPDATE governance.rule_versions SET status='PROPOSED' WHERE id=%s", (version,))
        connection.execute("""
            UPDATE governance.rule_versions SET status='APPROVED',approver_user_id=%s,approved_at=clock_timestamp(),valid_from=clock_timestamp()
            WHERE id=%s
        """, (user, version))


async def _prepare_for_gate(world, engine_for, **fixture_options):  # noqa: F811
    engine, operation, existing, context, profile, decision, workflow_run = await _policy_fixture(world, engine_for, **fixture_options)
    assignment = await _assignment(engine, operation)
    producer = _gate_producer(engine, profile)
    authority = await producer.prepare(
        organization_id=ORG_A, project_id=PRJ_A, operation_id=operation,
        assignment_id=assignment, decision_id=decision["decisionId"],
    )
    return engine, operation, existing, profile, decision, assignment, producer, authority


async def test_primary_gate_blocks_unproven_facts_without_leasing(world, engine_for):  # noqa: F811
    engine, operation, existing, profile, decision, assignment, producer, authority = await _prepare_for_gate(world, engine_for)
    _insert_context_rule(world)
    evaluated = await producer.evaluate(authority, assignment_id=assignment)
    assert evaluated.evaluation_id is not None and evaluated.dispatch is None
    with world.connect() as connection:
        assert connection.execute("SELECT gate_outcome FROM execution.readiness_evaluations WHERE id=%s", (evaluated.evaluation_id,)).fetchone() == ("BLOCKED",)
        assert connection.execute(
            "SELECT count(*) FROM execution.readiness_dispatch_leases WHERE evaluation_id=%s", (evaluated.evaluation_id,),
        ).fetchone() == (0,)
        assert connection.execute(
            "SELECT count(*) FROM platform.worker_dispatch_assignments WHERE evaluation_id=%s", (evaluated.evaluation_id,),
        ).fetchone() == (0,)
        results = dict(connection.execute(
            "SELECT check_code,result FROM execution.readiness_check_results WHERE readiness_evaluation_id=%s",
            (evaluated.evaluation_id,),
        ).fetchall())
        assert results["RULES"] == "PASS"
        assert results["COMPLETENESS"] == "PASS"
        assert results["RISK"] == results["RUNTIME"] == results["OUTPUT"] == "FAIL"


async def test_primary_gate_blocks_missing_mandatory_rule(world, engine_for):  # noqa: F811
    engine, operation, existing, profile, decision, assignment, producer, authority = await _prepare_for_gate(world, engine_for)
    evaluated = await producer.evaluate(authority, assignment_id=assignment)
    assert evaluated.dispatch is None
    with world.connect() as connection:
        assert connection.execute("SELECT gate_outcome FROM execution.readiness_evaluations WHERE id=%s", (evaluated.evaluation_id,)).fetchone() == ("BLOCKED",)
        assert connection.execute("SELECT result FROM execution.readiness_check_results WHERE readiness_evaluation_id=%s AND check_code='RULES'",
                                    (evaluated.evaluation_id,)).fetchone() == ("FAIL",)
        assert connection.execute(
            "SELECT count(*) FROM execution.readiness_dispatch_leases WHERE evaluation_id=%s", (evaluated.evaluation_id,),
        ).fetchone() == (0,)


async def test_primary_gate_rules_use_the_sealed_manifest_count(world, engine_for):  # noqa: F811
    _, _, _, _, _, assignment, producer, authority = await _prepare_for_gate(world, engine_for, context_item_count=2)
    _insert_context_rule(world, item_count=2)
    evaluated = await producer.evaluate(authority, assignment_id=assignment)
    assert evaluated.dispatch is None
    with world.connect() as connection:
        assert connection.execute("""
            SELECT result FROM execution.readiness_check_results
            WHERE readiness_evaluation_id=%s AND check_code='RULES'
        """, (evaluated.evaluation_id,)).fetchone() == ("PASS",)


async def test_primary_gate_does_not_treat_rule_obligations_as_pass(world, engine_for):  # noqa: F811
    _, _, _, _, _, assignment, producer, authority = await _prepare_for_gate(world, engine_for)
    _insert_context_rule(world, impact="I1_LOCAL")
    evaluated = await producer.evaluate(authority, assignment_id=assignment)
    assert evaluated.dispatch is None
    with world.connect() as connection:
        assert connection.execute("""
            SELECT result,details->>'status' FROM execution.readiness_check_results
            WHERE readiness_evaluation_id=%s AND check_code='RULES'
        """, (evaluated.evaluation_id,)).fetchone() == ("FAIL", "pass_with_obligations")


async def test_primary_gate_records_evaluator_error_and_retries_the_same_authority(world, engine_for, monkeypatch):  # noqa: F811
    _, _, run, _, _, assignment, producer, authority = await _prepare_for_gate(world, engine_for)
    _insert_context_rule(world)

    def invalid_evaluation(*args, **kwargs):
        raise ValueError("invalid rule evaluation")

    with monkeypatch.context() as patch:
        patch.setattr(plan_primary_gate, "evaluate_rules", invalid_evaluation)
        failed = await producer.evaluate(authority, assignment_id=assignment)
    assert failed.dispatch is None
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == ("WAITING_FOR_GATE",)
        assert connection.execute("""
            SELECT evaluation_status,gate_outcome FROM execution.readiness_evaluations WHERE id=%s
        """, (failed.evaluation_id,)).fetchone() == ("EVALUATOR_ERROR", None)

    retried = await producer.evaluate(authority, assignment_id=assignment, previous_evaluation_id=failed.evaluation_id)
    assert retried.dispatch is None
    with pytest.raises(ProblemError) as error:
        await producer.evaluate(authority, assignment_id=assignment, previous_evaluation_id=failed.evaluation_id)
    assert error.value.code is ErrorCode.VERSION_CONFLICT
    with world.connect() as connection:
        assert connection.execute("""
            SELECT id,evaluation_number,evaluation_status,gate_outcome,grant_snapshot_ref->>'id'
            FROM execution.readiness_evaluations WHERE worker_run_id=%s ORDER BY evaluation_number
        """, (run.id,)).fetchall() == [
            (failed.evaluation_id, 1, "EVALUATOR_ERROR", None, str(authority.grant_id)),
            (retried.evaluation_id, 2, "COMPLETED", "BLOCKED", str(authority.grant_id)),
        ]
        assert connection.execute(
            "SELECT grant_id FROM execution.worker_run_budgets WHERE worker_run_id=%s", (run.id,),
        ).fetchall() == [(authority.grant_id,)]
        assert connection.execute(
            "SELECT count(*) FROM execution.readiness_dispatch_leases WHERE worker_run_id=%s", (run.id,),
        ).fetchone() == (0,)
        assert connection.execute(
            "SELECT count(*) FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s", (run.id,),
        ).fetchone() == (0,)


async def test_primary_gate_explicitly_reassesses_the_current_blocked_run(world, engine_for):  # noqa: F811
    _, _, run, _, _, assignment, producer, authority = await _prepare_for_gate(world, engine_for)
    first = await producer.evaluate(authority, assignment_id=assignment)
    _insert_context_rule(world)
    second = await producer.evaluate(authority, assignment_id=assignment, previous_evaluation_id=first.evaluation_id)
    assert second.dispatch is None
    with world.connect() as connection:
        assert connection.execute("""
            SELECT evaluation_number,gate_outcome,grant_snapshot_ref->>'id'
            FROM execution.readiness_evaluations WHERE worker_run_id=%s ORDER BY evaluation_number
        """, (run.id,)).fetchall() == [(1, "BLOCKED", str(authority.grant_id)), (2, "BLOCKED", str(authority.grant_id))]
        assert dict(connection.execute("""
            SELECT check_code,result FROM execution.readiness_check_results
            WHERE readiness_evaluation_id=%s AND check_code IN ('RULES','GRANT','BUDGET')
        """, (second.evaluation_id,)).fetchall()) == {"RULES": "PASS", "GRANT": "PASS", "BUDGET": "PASS"}
    with pytest.raises(ProblemError) as error:
        await producer.evaluate(authority, assignment_id=assignment, previous_evaluation_id=first.evaluation_id)
    assert error.value.code is ErrorCode.VERSION_CONFLICT


async def test_primary_gate_audits_failed_blocked_reassessment_without_reopening(world, engine_for, monkeypatch):  # noqa: F811
    _, _, run, _, _, assignment, producer, authority = await _prepare_for_gate(world, engine_for)
    blocked = await producer.evaluate(authority, assignment_id=assignment)

    def invalid_evaluation(*args, **kwargs):
        raise ValueError("invalid rule evaluation")

    monkeypatch.setattr(plan_primary_gate, "evaluate_rules", invalid_evaluation)
    with pytest.raises(ProblemError) as error:
        await producer.evaluate(authority, assignment_id=assignment, previous_evaluation_id=blocked.evaluation_id)
    assert error.value.code is ErrorCode.DEPENDENCY_UNAVAILABLE
    with world.connect() as connection:
        assert connection.execute("""
            SELECT status,latest_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s
        """, (run.id,)).fetchone() == ("BLOCKED", blocked.evaluation_id)
        assert connection.execute("""
            SELECT result,reason_code FROM audit.audit_events WHERE action='READINESS_RETRY_FAILED' AND object_id=%s
        """, (run.id,)).fetchone() == ("FAILED", "EVALUATOR_ERROR")


async def test_primary_page_recovers_a_committed_evaluator_error(world, engine_for, monkeypatch):  # noqa: F811
    engine, operation, run, _, _, assignment, producer, authority = await _prepare_for_gate(world, engine_for)
    _insert_context_rule(world)
    factory = create_session_factory(engine)

    def invalid_evaluation(*args, **kwargs):
        raise ValueError("invalid rule evaluation")

    with monkeypatch.context() as patch:
        patch.setattr(plan_primary_gate, "evaluate_rules", invalid_evaluation)
        failed = await producer.evaluate(authority, assignment_id=assignment)
    assert await prepare_plan_primary_page(
        factory, producer, ORG_A, PRJ_A, namespace="grant-policy-test", page_size=1, error_retry_delay=timedelta(hours=1),
    ) is None
    recovered = await prepare_plan_primary_page(
        factory, producer, ORG_A, PRJ_A, namespace="grant-policy-test", page_size=1, error_retry_delay=timedelta(0),
    )
    assert recovered is not None and recovered.operation_id == operation
    with world.connect() as connection:
        rows = connection.execute("""
            SELECT id,evaluation_number,evaluation_status,gate_outcome,grant_snapshot_ref->>'id'
            FROM execution.readiness_evaluations WHERE worker_run_id=%s ORDER BY evaluation_number
        """, (run.id,)).fetchall()
        assert len(rows) == 2
        assert rows[0] == (failed.evaluation_id, 1, "EVALUATOR_ERROR", None, str(authority.grant_id))
        assert rows[1][1:] == (2, "COMPLETED", "BLOCKED", str(authority.grant_id))


async def test_primary_page_concurrent_scans_finish_with_one_evaluation(world, engine_for, monkeypatch):  # noqa: F811
    engine, operation, run, _, _, _, producer, _ = await _prepare_for_gate(world, engine_for)
    factory = create_session_factory(engine)
    barrier = Barrier(2)
    evaluate = producer.evaluate

    async def concurrent_evaluate(*args, **kwargs):
        await barrier.wait()
        return await evaluate(*args, **kwargs)

    monkeypatch.setattr(producer, "evaluate", concurrent_evaluate)
    async with timeout(10):
        results = await gather(*(prepare_plan_primary_page(
            factory, producer, ORG_A, PRJ_A, namespace="grant-policy-test", page_size=1,
        ) for _ in range(2)))
    assert [cursor.operation_id for cursor in results if cursor is not None] == [operation, operation]
    with world.connect() as connection:
        assert connection.execute("""
            SELECT gate_outcome FROM execution.readiness_evaluations WHERE worker_run_id=%s
        """, (run.id,)).fetchall() == [("BLOCKED",)]


async def test_primary_page_continues_when_selected_definition_is_retired(world, engine_for, monkeypatch):  # noqa: F811
    with world.connect() as connection:
        definition = seed_worker_definition_version(connection, version="retired-after-selection", acceptance_schema={"type": "object"})
    engine, first, first_run, _, _, _, _, _ = await _prepare_for_gate(world, engine_for, definition_version_id=definition)
    _, second, second_run, _, _, _, producer, _ = await _prepare_for_gate(world, engine_for, fixture_number=2)
    assert first < second
    prepare = producer.prepare

    async def retire_before_prepare(**kwargs):
        if kwargs["operation_id"] == first:
            with world.connect() as connection:
                connection.execute("UPDATE agents.worker_definition_versions SET status='RETIRED' WHERE id=%s", (definition,))
        return await prepare(**kwargs)

    monkeypatch.setattr(producer, "prepare", retire_before_prepare)
    cursor = await prepare_plan_primary_page(
        create_session_factory(engine), producer, ORG_A, PRJ_A, namespace="grant-policy-test", page_size=2,
    )
    assert cursor is not None and cursor.operation_id == second
    with world.connect() as connection:
        assert connection.execute("""
            SELECT worker_run_id,gate_outcome FROM execution.readiness_evaluations WHERE worker_run_id IN (%s,%s)
        """, (first_run.id, second_run.id)).fetchall() == [(second_run.id, "BLOCKED")]


async def test_primary_page_defers_grant_revoked_before_budget_commit(world, engine_for, monkeypatch):  # noqa: F811
    engine, operation, run, _, profile, _, _ = await _policy_fixture(world, engine_for)
    producer = _gate_producer(engine, profile)
    establish = PostgresWorkerBudgetLedger.establish

    async def revoke_before_budget(ledger, budget, **kwargs):
        with world.connect() as connection:
            connection.execute("""
                UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp()
                WHERE worker_run_id=%s AND revoked_at IS NULL
            """, (run.id,))
        await establish(ledger, budget, **kwargs)

    monkeypatch.setattr(PostgresWorkerBudgetLedger, "establish", revoke_before_budget)
    cursor = await prepare_plan_primary_page(
        create_session_factory(engine), producer, ORG_A, PRJ_A, namespace="grant-policy-test", page_size=1,
    )
    assert cursor is not None and cursor.operation_id == operation
    with world.connect() as connection:
        assert connection.execute(
            "SELECT count(*) FROM execution.worker_run_budgets WHERE worker_run_id=%s", (run.id,),
        ).fetchone() == (0,)
        assert connection.execute(
            "SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", (run.id,),
        ).fetchone() == (0,)


async def test_primary_producer_preserves_budget_binding_after_grant_revocation(world, engine_for):  # noqa: F811
    engine, operation, run, _, decision, assignment, producer, authority = await _prepare_for_gate(world, engine_for)
    with world.connect() as connection:
        connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (authority.grant_id,))
    with pytest.raises(ProblemError) as error:
        await producer.prepare(
            organization_id=ORG_A, project_id=PRJ_A, operation_id=operation, assignment_id=assignment, decision_id=decision["decisionId"],
        )
    assert error.value.code is ErrorCode.VERSION_CONFLICT
    assert await prepare_plan_primary_page(
        create_session_factory(engine), producer, ORG_A, PRJ_A, namespace="grant-policy-test", page_size=1,
    ) is None
    with world.connect() as connection:
        assert connection.execute(
            "SELECT id FROM execution.worker_run_grants WHERE worker_run_id=%s", (run.id,),
        ).fetchall() == [(authority.grant_id,)]
        assert connection.execute(
            "SELECT grant_id FROM execution.worker_run_budgets WHERE worker_run_id=%s", (run.id,),
        ).fetchall() == [(authority.grant_id,)]


async def test_primary_gate_rejects_budget_limits_different_from_stored_ledger(world, engine_for):  # noqa: F811
    engine, _, _, profile, _, assignment, _, authority = await _prepare_for_gate(world, engine_for)
    producer = _gate_producer(engine, profile, budget=Budget(max_total_tokens=6000, max_cost=Decimal("1"), currency="USD"))
    evaluated = await producer.evaluate(authority, assignment_id=assignment)
    assert evaluated.dispatch is None
    with world.connect() as connection:
        assert connection.execute("""
            SELECT result,reason_code FROM execution.readiness_check_results
            WHERE readiness_evaluation_id=%s AND check_code='BUDGET'
        """, (evaluated.evaluation_id,)).fetchone() == ("FAIL", "WORKER_BUDGET_BINDING_MISMATCH")


async def test_primary_gate_records_invalid_output_schema_as_blocked(world, engine_for):  # noqa: F811
    with world.connect() as connection:
        definition = seed_worker_definition_version(connection, version="invalid-output-schema", acceptance_schema={"type": "not-a-json-type"})
    _, _, _, _, _, assignment, producer, authority = await _prepare_for_gate(world, engine_for, definition_version_id=definition)
    evaluated = await producer.evaluate(authority, assignment_id=assignment)
    assert evaluated.dispatch is None
    with world.connect() as connection:
        assert connection.execute("""
            SELECT gate_outcome,output_contract_hash FROM execution.readiness_evaluations WHERE id=%s
        """, (evaluated.evaluation_id,)).fetchone() == ("BLOCKED", None)
        assert connection.execute("""
            SELECT result,reason_code FROM execution.readiness_check_results
            WHERE readiness_evaluation_id=%s AND check_code='OUTPUT'
        """, (evaluated.evaluation_id,)).fetchone() == ("FAIL", "WORKER_OUTPUT_SCHEMA_INVALID")


async def test_primary_gate_does_not_busy_retry_blocked_run(world, engine_for):  # noqa: F811
    engine, operation, existing, _, _, _, producer, _ = await _prepare_for_gate(world, engine_for)
    _insert_context_rule(world)
    cursor = await prepare_plan_primary_page(
        create_session_factory(engine), producer, ORG_A, PRJ_A, namespace="grant-policy-test", page_size=1,
    )
    assert cursor is not None and cursor.operation_id == operation
    after = await prepare_plan_primary_page(
        create_session_factory(engine), producer, ORG_A, PRJ_A, namespace="grant-policy-test", page_size=2,
    )
    assert after is None
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", (existing.id,)).fetchone() == (1,)


async def test_primary_gate_requires_explicit_lease_lifetime(world, engine_for):  # noqa: F811
    engine, operation, existing, context, profile, decision, workflow_run = await _policy_fixture(world, engine_for)
    assignment = await _assignment(engine, operation)
    producer = _producer(engine, profile)
    authority = await producer.prepare(
        organization_id=ORG_A, project_id=PRJ_A, operation_id=operation,
        assignment_id=assignment, decision_id=decision["decisionId"],
    )
    with pytest.raises(ValueError, match="lease lifetime"):
        await producer.evaluate(authority, assignment_id=assignment)


async def _assignment(engine, operation):
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        assignment = await uow.session.scalar(text("""
            SELECT id FROM platform.operation_execution_assignments WHERE operation_id=:operation
        """), {"operation": operation})
        assert assignment is not None
        return assignment
