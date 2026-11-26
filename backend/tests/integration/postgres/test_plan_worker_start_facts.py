"""Fresh configured Gate reads; synthetic QA mechanism is not native runtime evidence."""

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from ai_res.application.plan_acceptance_policy import PlanAcceptancePolicy
from ai_res.application.plan_primary_producer import PlanPrimaryProducer
from ai_res.application.plan_worker_start_facts import PlanWorkerStartFactsSource
from ai_res.application.readiness_dispatch import DispatchLease, issue_dispatch_lease
from ai_res.application.worker_input_authority import AuthorizedWorkerFirstInput, WorkerInputModelBinding
from ai_res.application.worker_input_start import WorkerInputStart
from ai_res.db.session import create_session_factory
from ai_res.modules.readiness.gate import CheckCode, Verdict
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


async def _ready(world, engine_for, *, distinct_qa_model=False):  # noqa: F811
    definition = _definition(world)
    engine, run, context, acceptance, qa = await _scenario(
        world, engine_for, expected_output="A finding backed by exact evidence", definition_version_id=definition,
    )
    author_profile = qa.model_profile_id
    if distinct_qa_model:
        with world.connect() as connection:
            model = add_profile(connection, key="separate-qa-test")
            approve(connection, model)
        qa = replace(qa, model_profile_id=model)
    config = replace(
        _config().with_model_profile(author_profile), lease_lifetime=timedelta(minutes=2),
        acceptance_policy=PlanAcceptancePolicy(acceptance.policy_version, (acceptance.binding,)), verification_plan=qa,
    )
    factory, mechanism = create_session_factory(engine), SyntheticReviewMechanism()
    producer = PlanPrimaryProducer(factory, _policy(engine), config, verification_mechanism=mechanism)
    with world.connect() as connection:
        assignment, decision = connection.execute("""
            SELECT assignment_id,id FROM governance.plan_worker_readiness_decisions
            WHERE operation_id=%s ORDER BY ordinal DESC LIMIT 1
        """, (run.operation_id,)).fetchone()
    prepared = await producer.prepare(organization_id=ORG_A, project_id=PRJ_A, operation_id=run.operation_id,
                                      assignment_id=assignment, decision_id=decision)
    _insert_context_rule(world)
    evaluated = await producer.evaluate(prepared, assignment_id=assignment)
    assert evaluated.dispatch is not None
    with world.connect() as connection:
        scope_hash, = connection.execute("SELECT encode(scope_hash,'hex') FROM execution.worker_run_grants WHERE id=%s",
                                         (prepared.grant_id,)).fetchone()
    # This local object exercises the Backend source only. It supplies no native
    # Activity token and cannot satisfy WorkerInputStart's issuance confirmation.
    first = SimpleNamespace(organization_id=ORG_A, project_id=PRJ_A, dispatch=evaluated.dispatch, grant_scope_hash=scope_hash)
    source = PlanWorkerStartFactsSource(factory, _policy(engine), config, verification_mechanism=mechanism)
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


@pytest.mark.parametrize("change", ["none", "rule", "qa_definition", "qa_model", "missing_transaction_source"])
async def test_first_start_revalidates_rules_and_qa_in_its_own_transaction(world, engine_for, change):  # noqa: F811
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
        if mutate:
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
    start = WorkerInputStart(
        create_session_factory(engine), contracts, WorkerOutputContracts({(row[0], row[1]): row[2]}), earlier_facts,
        lease_lifetime=timedelta(minutes=2), facts_in_session=None if change == "missing_transaction_source" else source.load_in_session,
    )
    prepared = await start.prepare(first)
    mutate = True
    model = WorkerInputModelBinding(source._config.model_profile_id, 1, 64, 1)
    if change == "none":
        await start.confirm(prepared, model, admission_expires_at=utc_now() + ttl)
    else:
        with pytest.raises(ProblemError):
            await start.confirm(prepared, model, admission_expires_at=utc_now() + ttl)
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == (
            "RUNNING" if change == "none" else "WAITING_FOR_GATE",
        )
        assert connection.execute("SELECT count(*) FROM execution.worker_result_input_scopes WHERE worker_run_id=%s", (run.id,)).fetchone() == (
            1 if change == "none" else 0,
        )
