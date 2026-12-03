"""Fresh configured Gate reads; synthetic QA mechanism is not native runtime evidence."""

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from ai_res.application import plan_primary_gate
from ai_res.application.plan_acceptance_policy import PlanAcceptancePolicy
from ai_res.application.plan_primary_page import prepare_plan_primary_page
from ai_res.application.plan_primary_producer import PlanPrimaryProducer
from ai_res.application.plan_worker_start_facts import PlanWorkerStartFactsSource
from ai_res.application.readiness_dispatch import DispatchLease, issue_dispatch_lease
from ai_res.application.worker_input_authority import AuthorizedWorkerFirstInput, WorkerInputModelBinding
from ai_res.application.worker_input_start import WorkerInputStart
from ai_res.db.session import create_session_factory
from ai_res.modules.readiness.gate import CheckCode, Verdict
from ai_res.modules.tasks.plan_versions import PlanSnapshot, PlanVersionRepository
from ai_res.platform.clock import utc_now
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

from .test_model_registry import add_profile, approve
from .test_plan_primary_producer import _config, _insert_context_rule
from .test_plan_verification_plan import SyntheticReviewMechanism, _scenario
from .test_plan_worker_grant_policy import _policy
from .test_repositories import ORG_A, PRJ_A, engine_for, tenant_uow, world  # noqa: F401
from .test_worker_qa_input import _qa_input_request, _signed_worker_input
from .test_worker_result_service import SCHEMA
from .test_worker_runtime_readiness import _definition

pytestmark = pytest.mark.postgres


async def _ready(world, engine_for, *, distinct_qa_model=False, lease_lifetime=timedelta(minutes=2), priced_author=False, qa_env=None, **plan_options):  # noqa: F811
    # qa_env is the actual PlanQAExecution composition from test_plan_qa_execution._setup; it replaces the synthetic mechanism.
    if qa_env is not None:
        assert not (distinct_qa_model or priced_author or plan_options), "qa_env fixes the composition"
        engine, run, context, acceptance, qa = qa_env.engine, qa_env.run, qa_env.context, None, qa_env.qa
    else:
        definition = _definition(world)
        engine, run, context, acceptance, qa = await _scenario(
            world, engine_for, expected_output="A finding backed by exact evidence", definition_version_id=definition, **plan_options,
        )
    author_profile = qa.model_profile_id
    if priced_author:
        with world.connect() as connection:
            author_profile = add_profile(
                connection, key="priced-author-test", cost_currency="USD", cost_input_per_million=1, cost_output_per_million=2,
            )
            approve(connection, author_profile)
    if distinct_qa_model:
        with world.connect() as connection:
            model = add_profile(connection, key="separate-qa-test")
            approve(connection, model)
        qa = replace(qa, model_profile_id=model)
    if qa_env is not None:
        config, mechanism = qa_env.gate, qa_env.execution
    else:
        config = replace(
            _config().with_model_profile(author_profile), lease_lifetime=lease_lifetime,
            acceptance_policy=PlanAcceptancePolicy(acceptance.policy_version, (acceptance.binding,)), verification_plan=qa,
        )
        mechanism = SyntheticReviewMechanism()
    factory = create_session_factory(engine)
    policy = _policy(engine) if qa_env is None else qa_env.policy
    producer = PlanPrimaryProducer(factory, policy, config, verification_mechanism=mechanism)
    with world.connect() as connection:
        assignment, decision = connection.execute("""
            SELECT assignment_id,id FROM governance.plan_worker_readiness_decisions
            WHERE operation_id=%s ORDER BY ordinal DESC LIMIT 1
        """, (run.operation_id,)).fetchone()
    prepared = await producer.prepare(organization_id=ORG_A, project_id=PRJ_A, operation_id=run.operation_id,
                                      assignment_id=assignment, decision_id=decision)
    if qa_env is None:
        _insert_context_rule(world)
    evaluated = await producer.evaluate(prepared, assignment_id=assignment)
    assert evaluated.dispatch is not None
    with world.connect() as connection:
        scope_hash, = connection.execute("SELECT encode(scope_hash,'hex') FROM execution.worker_run_grants WHERE id=%s",
                                         (prepared.grant_id,)).fetchone()
    # This local object exercises the Backend source only. It supplies no native
    # Activity token and cannot satisfy WorkerInputStart's issuance confirmation.
    first = SimpleNamespace(organization_id=ORG_A, project_id=PRJ_A, dispatch=evaluated.dispatch, grant_scope_hash=scope_hash)
    source = PlanWorkerStartFactsSource(factory, policy, config, verification_mechanism=mechanism)
    return engine, run, context, first, source


async def test_configured_gate_reaches_ready_and_start_source_refreshes_without_writes(world, engine_for):  # noqa: F811
    engine, run, _, first, source = await _ready(world, engine_for)
    fresh = await source(first)
    assert fresh is not None and fresh.snapshot.runtime_readiness_hash
    assert all(check.verdict in {Verdict.PASS, Verdict.NOT_APPLICABLE} for check in fresh.checks)
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == ("WAITING_FOR_GATE",)
        assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", (run.id,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM platform.worker_activity_receipts").fetchone() == (0,)


async def test_root_expired_lease_evaluator_error_advances_cursor_and_preserves_grant(world, engine_for, monkeypatch):  # noqa: F811
    engine, run, _, first, source = await _ready(world, engine_for, lease_lifetime=timedelta(seconds=2))
    factory = create_session_factory(engine)
    producer = PlanPrimaryProducer(
        factory, source._policy, replace(source._config, lease_lifetime=timedelta(minutes=2)), verification_mechanism=source._mechanism,
    )
    with world.connect() as connection:
        namespace, = connection.execute("""
            SELECT namespace FROM platform.operation_execution_assignments WHERE operation_id=%s
        """, (run.operation_id,)).fetchone()
        connection.execute("""
            SELECT pg_sleep(greatest(0,extract(epoch FROM expires_at-clock_timestamp())) + 0.05)
            FROM execution.readiness_dispatch_leases WHERE evaluation_id=%s
        """, (first.dispatch.readiness_evaluation_id,))

    def failed_evaluator(*_args, **_kwargs):
        raise ValueError("test evaluator failure")

    with monkeypatch.context() as faults:
        faults.setattr(plan_primary_gate, "evaluate_rules", failed_evaluator)
        cursor = await prepare_plan_primary_page(factory, producer, ORG_A, PRJ_A, namespace=namespace, page_size=1)
        assert cursor is not None and cursor.operation_id == run.operation_id
        assert await prepare_plan_primary_page(factory, producer, ORG_A, PRJ_A, namespace=namespace, page_size=1, after=cursor) is None
    with world.connect() as connection:
        assert connection.execute("SELECT latest_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s",
                                  (run.id,)).fetchone() == (first.dispatch.readiness_evaluation_id,)
        assert connection.execute("""
            SELECT result,reason_code FROM audit.audit_events WHERE action='READINESS_RETRY_FAILED' AND object_id=%s
        """, (run.id,)).fetchone() == ("FAILED", "EVALUATOR_ERROR")
    assert await prepare_plan_primary_page(factory, producer, ORG_A, PRJ_A, namespace=namespace, page_size=1) is not None
    with world.connect() as connection:
        assert connection.execute("""
            SELECT e.evaluation_number,a.grant_id FROM agents.worker_runs w
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(w.id,w.latest_readiness_evaluation_id)
            JOIN platform.worker_dispatch_assignments a ON (a.worker_run_id,a.evaluation_id)=(w.id,e.id)
            WHERE w.id=%s
        """, (run.id,)).fetchone() == (2, first.dispatch.run_grant_id)


@pytest.mark.parametrize("change", ["retire_definition", "deprecate_model"])
async def test_current_runtime_change_is_seen_by_source_and_final_lease(world, engine_for, change):  # noqa: F811
    engine, run, _, first, source = await _ready(world, engine_for)
    prior = await source(first)
    assert prior is not None
    with world.connect() as connection:
        lease = DispatchLease(*connection.execute("""
            SELECT id,worker_run_id,evaluation_id,expires_at FROM execution.readiness_dispatch_leases WHERE evaluation_id=%s
        """, (first.dispatch.readiness_evaluation_id,)).fetchone())
        schema = connection.execute("""
            SELECT output_schema_id,output_schema_version,acceptance_schema,output_contract_version
            FROM agents.worker_definition_versions WHERE id=%s
        """, (run.worker_definition_version_id,)).fetchone()
        if change == "retire_definition":
            connection.execute("UPDATE agents.worker_definition_versions SET status='RETIRED' WHERE id=%s", (run.worker_definition_version_id,))
        else:
            connection.execute("UPDATE platform.model_profiles SET status='DEPRECATED',deprecated_at=clock_timestamp() WHERE id=%s",
                               (source._config.model_profile_id,))
    current = await source(first)
    assert current is not None
    assert next(check.verdict for check in current.checks if check.code is CheckCode.RUNTIME) is Verdict.FAIL
    assert current.snapshot.runtime_readiness_hash != prior.snapshot.runtime_readiness_hash
    outputs = WorkerOutputContracts({(schema[0], schema[1]): schema[2]})
    assert outputs.fingerprint(OutputContractRef(run.worker_definition_version_id, schema[3], schema[0], schema[1]))
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        with pytest.raises(ProblemError) as denied:
            await issue_dispatch_lease(uow.session, lease.evaluation_id, snapshot=prior.snapshot, checks=prior.checks,
                                       manager=prior.manager, output_contracts=outputs, lifetime=timedelta(minutes=2),
                                       authority_expires_at=prior.authority_expires_at)
        assert denied.value.code is ErrorCode.VERSION_CONFLICT


@pytest.mark.parametrize("change", ["none", "rule", "qa_definition", "qa_model", "plan_version", "missing_transaction_source"])
async def test_first_start_revalidates_current_facts_in_its_own_transaction(world, engine_for, change):  # noqa: F811
    engine, run, _, local, source = await _ready(world, engine_for, distinct_qa_model=True)
    dispatch = local.dispatch
    with world.connect() as connection:
        workflow_run, = connection.execute("SELECT workflow_run_id FROM platform.operation_execution_assignments WHERE operation_id=%s",
                                           (run.operation_id,)).fetchone()
        row = connection.execute("""
            SELECT output_schema_id,output_schema_version,acceptance_schema FROM agents.worker_definition_versions WHERE id=%s
        """, (run.worker_definition_version_id,)).fetchone()
    with world.connect("ai_res_platform_api") as connection:
        assert connection.execute("""
            SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,'grant-policy-test',%s,%s,20,1)
        """, (dispatch.assignment_id, dispatch.operation_id, workflow_run, dispatch.worker_run_id, dispatch.readiness_evaluation_id,
              dispatch.run_grant_id, f"worker-run-{dispatch.worker_run_id}", b"s" * 32)).fetchone() == (True,)
    authority, issuer, ttl = _signed_worker_input(engine, create_session_factory(engine_for("ai_res_worker_platform_api")))
    request = _qa_input_request(dispatch)
    token = issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=b"s" * 32)
    first = await authority.authorize(dispatch.worker_run_id, token, request.body, method="POST", path=request.path.encode(), query=b"")
    assert isinstance(first, AuthorizedWorkerFirstInput)
    mutate = False

    async def earlier_facts(value):
        facts = await source(value)
        if mutate and change == "plan_version":
            async with tenant_uow(engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                epic_id, snapshot = (await uow.session.execute(text("""
                    SELECT plan.epic_id,version.snapshot
                    FROM work.plan_executions execution JOIN work.plan_versions version ON version.id=execution.plan_version_id
                    JOIN work.plans plan ON plan.id=version.plan_id WHERE execution.operation_id=:operation
                """), {"operation": run.operation_id})).one()
                await PlanVersionRepository(uow.session).propose(ORG_A, PRJ_A, epic_id, PlanSnapshot.model_validate(snapshot))
        elif mutate:
            with world.connect() as connection:
                if change == "rule":
                    connection.execute("UPDATE governance.rule_versions SET status='DEPRECATED' WHERE status='APPROVED'")
                elif change == "qa_definition":
                    connection.execute("UPDATE agents.worker_definition_versions SET status='RETIRED' WHERE id=%s",
                                       (source._config.verification_plan.qa_definition_version_id,))
                elif change == "qa_model":
                    connection.execute("UPDATE platform.model_profiles SET status='DEPRECATED',deprecated_at=clock_timestamp() WHERE id=%s",
                                       (source._config.verification_plan.model_profile_id,))
        return facts

    contracts = WorkerContracts.from_file(SCHEMA)
    outputs = WorkerOutputContracts({(row[0], row[1]): row[2]})
    prior = await source(first) if change == "plan_version" else None
    start = WorkerInputStart(
        create_session_factory(engine), contracts, outputs, earlier_facts,
        lease_lifetime=timedelta(minutes=2), facts_in_session=None if change == "missing_transaction_source" else source.load_in_session,
    )
    prepared = await start.prepare(first)
    mutate = True
    model = WorkerInputModelBinding(source._config.model_profile_id, 1, 64, 1)
    if change == "none":
        await start.confirm(prepared, model, admission_expires_at=utc_now() + ttl)
    else:
        with pytest.raises(ProblemError) as denied:
            await start.confirm(prepared, model, admission_expires_at=utc_now() + ttl)
        if change == "plan_version":
            assert denied.value.code is ErrorCode.VERSION_CONFLICT and prior is not None
            async with tenant_uow(engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                latest, approved = (await uow.session.execute(text("""
                    SELECT plan.last_version,version.version_number
                    FROM work.plan_executions execution JOIN work.plan_versions version ON version.id=execution.plan_version_id
                    JOIN work.plans plan ON plan.id=version.plan_id WHERE execution.operation_id=:operation
                """), {"operation": run.operation_id})).one()
                assert latest == approved + 1
                with pytest.raises(ProblemError) as stale_gate:
                    await issue_dispatch_lease(uow.session, dispatch.readiness_evaluation_id, snapshot=prior.snapshot, checks=prior.checks,
                                               manager=prior.manager, output_contracts=outputs, lifetime=timedelta(minutes=2),
                                               authority_expires_at=prior.authority_expires_at)
                assert stale_gate.value.code is ErrorCode.VERSION_CONFLICT
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == (
            "RUNNING" if change == "none" else "WAITING_FOR_GATE",
        )
        assert connection.execute("SELECT count(*) FROM execution.worker_result_input_scopes WHERE worker_run_id=%s", (run.id,)).fetchone() == (
            1 if change == "none" else 0,
        )
