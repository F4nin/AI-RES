"""Live bounded QA composition; source starts through a native-receipt fixture."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import text

from ai_res.application.plan_acceptance_policy import PlanAcceptancePolicy
from ai_res.application.plan_primary_producer import PlanPrimaryProducer
from ai_res.application.plan_qa_execution import PlanQAExecution, PlanQAExecutionConfig
from ai_res.application.plan_qa_producer import PlanQAProducer
from ai_res.application.plan_worker_start_facts import PlanWorkerStartFactsSource
from ai_res.application.readiness_dispatch import DispatchLease, WorkerStartProof, start_worker_run
from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_policy import WorkerInputPolicy
from ai_res.application.worker_qa_input_delivery import QAInputModelRoute
from ai_res.application.worker_result_input_scope import PrimaryWorkerInputForAdmission
from ai_res.application.worker_result_submission import WorkerResultSubmission
from ai_res.db.cas import canonical_json
from ai_res.db.session import create_session_factory
from ai_res.llm.registry import Egress
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.iam.platform_credentials import (
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
)
from ai_res.modules.idempotency.service import IdempotencyKeyRing
from ai_res.modules.model_registry.repository import load_model_registry
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.platform.problems import ProblemError
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

from .test_model_registry import add_profile, approve
from .test_plan_completeness import _insert as insert_unknown
from .test_plan_primary_producer import _config, _insert_context_rule
from .test_plan_verification_plan import _scenario
from .test_plan_worker_grant_policy import _policy
from .test_plan_worker_result_consumer import SyntheticPolicy
from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, _insert_plan_readiness_decision, engine_for, tenant_uow, world  # noqa: F401
from .test_worker_qa_input import _ContentPolicyForTest, _qa_input_request
from .test_worker_result_service import SCHEMA, valid_result
from .test_worker_runtime_readiness import _definition

pytestmark = pytest.mark.postgres


async def _setup(pg, engines, *, poll=3600, priced=True):
    definition, qa_definition = _definition(pg), _definition(pg, role="QUALITY_ASSURANCE")
    engine, run, _, acceptance, original = await _scenario(
        pg, engines, definition_version_id=definition, qa_definition_version_id=qa_definition,
        expected_output="An evidence-backed independent assessment",
    )
    with pg.connect() as connection:
        model = add_profile(connection, key="qa-execution", retry_class="NONE", **(
            {"cost_currency": "USD", "cost_input_per_million": 1, "cost_output_per_million": 2} if priced else {}
        ))
        approve(connection, model)
    qa = replace(original, mechanism_version=PlanQAProducer.version, model_profile_id=model)
    gate = replace(
        _config().with_model_profile(qa.model_profile_id), classification=qa.classification, egress_policy=qa.egress_policy,
        budget_profile_version=qa.budget_profile_version, budget=qa.budget, lease_lifetime=timedelta(minutes=2),
        acceptance_policy=PlanAcceptancePolicy(acceptance.policy_version, (acceptance.binding,)), verification_plan=qa,
    )
    factory, worker = create_session_factory(engine), create_session_factory(engines("ai_res_worker_platform_api"))
    key, ttl = Ed25519PrivateKey.generate(), timedelta(seconds=30)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 16384, 8192)
    authority = WorkerInputAuthority(worker, PlatformCredentialVerifier([], limits, worker_keys=[key.public_key()]),
                                     WorkerInputPolicy(factory, policy_version="p1"), policy_timeout_seconds=2)
    with pg.connect() as connection:
        schemas = connection.execute("SELECT id,output_contract_version,output_schema_id,output_schema_version,acceptance_schema "
                                     "FROM agents.worker_definition_versions WHERE id=ANY(%s)", ([definition, qa_definition],)).fetchall()
        parent, workflow, correlation = connection.execute(
            "SELECT id,workflow_run_id,correlation_id FROM platform.operation_execution_assignments WHERE operation_id=%s", (run.operation_id,),
        ).fetchone()
        decision, = connection.execute("SELECT decision FROM governance.plan_worker_readiness_decisions ORDER BY ordinal DESC LIMIT 1").fetchone()
    outputs = WorkerOutputContracts({(row[2], row[3]): row[4] for row in schemas})
    qa_output = next(OutputContractRef(*row[:4]) for row in schemas if row[0] == qa_definition)
    contracts, policy = WorkerContracts.from_file(SCHEMA), _policy(engine)

    async def registry():
        async with tenant_uow(engine) as uow:
            return await load_model_registry(uow.session)

    config = PlanQAExecutionConfig(
        ORG_A, PRJ_A, "grant-policy-test", gate, acceptance,
        QAInputModelRoute(qa.model_profile_id, 1, qa.classification, Egress(qa.egress_policy), qa.budget_profile_version, "QA_VERIFICATION", 128, 2),
        qa_output, None, 5, 5, 16384, 10, 10, poll,
    )
    consumer_policy = SyntheticPolicy()
    execution = PlanQAExecution(factory, config, policy=policy, result_policy=consumer_policy, content_policy=_ContentPolicyForTest(),
                                 authority=authority, contracts=contracts, outputs=outputs, load_registry=registry)
    _insert_context_rule(pg)
    return SimpleNamespace(engine=engine, factory=factory, worker=worker, run=run, qa=qa, gate=gate, execution=execution, policy=policy,
                           authority=authority, contracts=contracts, outputs=outputs, issuer=WorkerPlatformCredentialIssuer(key, limits),
                           ttl=ttl, parent=parent, workflow=workflow, correlation=correlation, decision=decision, consumer_policy=consumer_policy)


async def _submit(pg, env):
    producer = PlanPrimaryProducer(env.factory, env.policy, env.gate, verification_mechanism=env.execution)
    prepared = await producer.prepare(organization_id=ORG_A, project_id=PRJ_A, operation_id=env.run.operation_id,
                                      assignment_id=env.parent, decision_id=UUID(env.decision["decisionId"]))
    evaluated = await producer.evaluate(prepared, assignment_id=env.parent)
    assert evaluated.dispatch is not None
    dispatch, digest = evaluated.dispatch, b"e" * 32
    with pg.connect() as connection:
        lease = DispatchLease(*connection.execute("SELECT id,worker_run_id,evaluation_id,expires_at "
                                                  "FROM execution.readiness_dispatch_leases WHERE evaluation_id=%s", (evaluated.evaluation_id,)).fetchone())
        scope_hash, = connection.execute("SELECT encode(scope_hash,'hex') FROM execution.worker_run_grants WHERE id=%s", (dispatch.run_grant_id,)).fetchone()
    with pg.connect("ai_res_platform_api") as connection:
        assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,'grant-policy-test',%s,%s,20,1)", (
            dispatch.assignment_id, env.run.operation_id, env.workflow, env.run.id, dispatch.readiness_evaluation_id, dispatch.run_grant_id,
            f"worker-run-{env.run.id}", digest,
        )).fetchone() == (True,)
    source = PlanWorkerStartFactsSource(env.factory, env.policy, env.gate, verification_mechanism=env.execution)
    facts = await source(SimpleNamespace(organization_id=ORG_A, project_id=PRJ_A, dispatch=dispatch, grant_scope_hash=scope_hash))
    async with tenant_uow(env.engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await start_worker_run(uow.session, lease, snapshot=facts.snapshot, checks=facts.checks, manager=facts.manager,
            output_contracts=env.outputs, lifetime=timedelta(minutes=2), authority_expires_at=facts.authority_expires_at,
            correlation_id=env.correlation, issuance=WorkerStartProof(dispatch.assignment_id, digest),
            worker_input=PrimaryWorkerInputForAdmission(dispatch, env.contracts))
        current = await WorkerRunRepository(uow.session).get(env.run.id)
        evidence = await uow.session.scalar(text("SELECT evidence FROM execution.worker_result_input_scopes WHERE worker_run_id=:run"), {"run": env.run.id})
    payload = valid_result(current)
    payload["findings"][0]["evidenceRefs"] = evidence
    body = canonical_json({"assignmentId": str(dispatch.assignment_id), "operationId": str(env.run.operation_id),
        "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
        "idempotencyKey": "qa-execution-source", "result": payload}).encode()
    request = WorkerPlatformRequest(WorkerPlatformAction.STORE_RESULT, env.run.id, body)
    token = env.issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=env.ttl, task_token_digest=digest)
    authorized = await env.authority.authorize_result(env.run.id, token, body, method="POST", path=request.path.encode(), query=b"")
    result = await WorkerResultSubmission(env.worker, env.authority, env.contracts, env.outputs,
                                         IdempotencyKeyRing("t1", {"t1": b"t" * 32})).execute(authorized, body)
    async with tenant_uow(env.engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        context = await ContextRepository(uow.session).load(ORG_A, PRJ_A, env.qa.qa_context_version_id)
        version = await uow.session.scalar(text("SELECT row_version FROM work.tasks WHERE id=:task"), {"task": env.run.task_id})
        decision = env.decision | {"decisionId": str(uuid4()), "taskVersion": version,
                                   "workerDefinitionVersionId": str(env.qa.qa_definition_version_id),
                                   "contextPackageVersionId": str(context.version_id), "contextManifestHash": context.content_hash}
        await _insert_plan_readiness_decision(uow.session, env.run.operation_id, env.parent, env.workflow, UUID(decision["planItemId"]), decision)
    with pg.connect() as connection:
        event, = connection.execute("SELECT event_id FROM agents.worker_run_events WHERE worker_run_id=%s AND event_type='worker_run.result_submitted'",
                                     (env.run.id,)).fetchone()
    return result, event


async def test_live_execution_owns_actual_qa_grant_gate_and_signed_first_entry(world, engine_for):  # noqa: F811
    env = await _setup(world, engine_for)
    assert not env.execution.supports(env.qa)
    async with env.execution.running():
        assert env.execution.supports(env.qa)
        result, event = await _submit(world, env)
        concurrent = await asyncio.gather(env.execution.process_submission(event), env.execution.process_submission(event), return_exceptions=True)
        successes = [value for value in concurrent if not isinstance(value, Exception)]
        assert successes and all(value.dispatch is not None for value in successes)
        assert all(isinstance(value, ProblemError) for value in concurrent if isinstance(value, Exception))
        first = successes[0]
        assert first == await env.execution.process_submission(event)
        dispatch = first.dispatch
        with world.connect("ai_res_platform_api") as connection:
            assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,'grant-policy-test',%s,%s,40,1)", (
                dispatch.assignment_id, env.run.operation_id, env.workflow, dispatch.worker_run_id, dispatch.readiness_evaluation_id, dispatch.run_grant_id,
                f"worker-run-{dispatch.worker_run_id}", b"q" * 32,
            )).fetchone() == (True,)
        request = _qa_input_request(dispatch)
        token = env.issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=env.ttl, task_token_digest=b"q" * 32)
        issued = await env.execution.input_delivery.read(dispatch.worker_run_id, token, request.body,
                                                           method="POST", path=request.path.encode(), query=b"")
        assert issued.envelope["runPurpose"] == "INDEPENDENT_QA" and issued.source_excerpts
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (dispatch.worker_run_id,)).fetchone() == ("RUNNING",)
            assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews WHERE source_result_id=%s", (result,)).fetchone() == (1,)
            assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s",
                                      (dispatch.worker_run_id,)).fetchone() == (1,)
            assert connection.execute("SELECT count(*) FROM execution.worker_run_grants WHERE worker_run_id=%s", (dispatch.worker_run_id,)).fetchone() == (1,)
    assert not env.execution.supports(env.qa)


async def test_actual_owned_scan_processes_a_guarded_result_without_manual_trigger(world, engine_for):  # noqa: F811
    env = await _setup(world, engine_for, poll=0.05)
    async with env.execution.running():
        _, event = await _submit(world, env)
        async with asyncio.timeout(10):
            while True:
                async with tenant_uow(env.engine) as uow:
                    await uow.with_tenant(ORG_A, PRJ_A)
                    count = await uow.session.scalar(text("SELECT count(*) FROM platform.worker_dispatch_assignments WHERE worker_run_id<>:source"),
                                                     {"source": env.run.id})
                if count:
                    break
                await asyncio.sleep(0.05)
        assert (await env.execution.process_submission(event)).dispatch is not None


@pytest.mark.parametrize("invalid", ["policy", "assignment", "foreign_event"])
async def test_unavailable_source_never_creates_qa_authority(world, engine_for, invalid):  # noqa: F811
    env = await _setup(world, engine_for)
    async with env.execution.running():
        _, event = await _submit(world, env)
        if invalid == "policy":
            env.consumer_policy.mode = "deny"
        elif invalid == "assignment":
            with world.connect() as connection:
                connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=%s", (env.parent,))
        else:
            event = uuid4()
        if invalid == "policy":
            with pytest.raises(ProblemError):
                await env.execution.process_submission(event)
        else:
            assert await env.execution.process_submission(event) is None
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews").fetchone() == (0,)


async def test_inactive_or_nonmatching_composition_does_not_prove_verification(world, engine_for):  # noqa: F811
    env = await _setup(world, engine_for)
    assert not env.execution.supports(env.qa)
    with pytest.raises(ProblemError):
        await env.execution.process_submission(uuid4())
    with pytest.raises(ProblemError):
        await env.execution.process_decision_page(after=None, page_size=1)
    async with env.execution.running():
        assert env.execution.config.gate == env.gate and env.execution.input_admission is not None
        with pytest.raises(AttributeError):
            env.execution.input_admission = None
        assert await env.execution.process_decision_page(after=None, page_size=1) is None
        assert not env.execution.supports(replace(env.qa, qa_context_version_id=uuid4()))
        for size in (0, 11, True):
            with pytest.raises(ValueError):
                await env.execution.process_page(after=None, page_size=size)
            with pytest.raises(ValueError):
                await env.execution.process_decision_page(after=None, page_size=size)


async def test_unpriced_model_is_not_a_working_qa_consumer(world, engine_for):  # noqa: F811
    env = await _setup(world, engine_for, priced=False)
    with pytest.raises(ProblemError):
        async with env.execution.running():
            pytest.fail("An unenforceable QA budget must not activate the consumer")
    assert not env.execution.supports(env.qa)


@pytest.mark.parametrize("tamper", ["missing", "wrong"])
async def test_actual_first_entry_sql_guard_rejects_substituted_runtime_profile(world, engine_for, monkeypatch, tamper):  # noqa: F811
    from ai_res.application import readiness_dispatch

    env = await _setup(world, engine_for)
    async with env.execution.running():
        _, event = await _submit(world, env)
        dispatched = await env.execution.process_submission(event)
        dispatch = dispatched.dispatch
        assert dispatch is not None
        with world.connect("ai_res_platform_api") as connection:
            assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,'grant-policy-test',%s,%s,40,1)", (
                dispatch.assignment_id, env.run.operation_id, env.workflow, dispatch.worker_run_id, dispatch.readiness_evaluation_id, dispatch.run_grant_id,
                f"worker-run-{dispatch.worker_run_id}", b"q" * 32,
            )).fetchone() == (True,)
        original = readiness_dispatch.build_blind_first_qa_envelope

        async def substitute(*args, **kwargs):
            envelope = await original(*args, **kwargs)
            if tamper == "missing":
                envelope.pop("runtimeProfileVersion")
            else:
                envelope["runtimeProfileVersion"] = "worker-runtime-v999"
            return envelope

        monkeypatch.setattr(readiness_dispatch, "build_blind_first_qa_envelope", substitute)
        request = _qa_input_request(dispatch)
        token = env.issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=env.ttl, task_token_digest=b"q" * 32)
        with pytest.raises(ProblemError) as denied:
            await env.execution.input_delivery.read(dispatch.worker_run_id, token, request.body, method="POST", path=request.path.encode(), query=b"")
        assert "QA envelope must match the approved blind-first input" in str(denied.value.__context__)
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (dispatch.worker_run_id,)).fetchone() == ("WAITING_FOR_GATE",)
            assert connection.execute("SELECT count(*) FROM execution.worker_result_input_scopes WHERE worker_run_id=%s",
                                      (dispatch.worker_run_id,)).fetchone() == (0,)


async def test_foreign_tenant_configuration_cannot_activate_known_context(world, engine_for):  # noqa: F811
    env = await _setup(world, engine_for)
    env.execution._config = replace(env.execution._config, organization_id=ORG_B, project_id=PRJ_B)
    with pytest.raises(ProblemError):
        async with env.execution.running():
            pytest.fail("A foreign QA context must not activate the consumer")
    assert not env.execution.supports(env.qa)


async def test_blocked_retry_requires_exact_id_and_reuses_qa_review_grant_budget(world, engine_for):  # noqa: F811
    env = await _setup(world, engine_for)
    async with env.execution.running():
        _, event = await _submit(world, env)
        with world.connect() as connection:
            unknown = insert_unknown(connection, task_id=env.run.task_id)
        blocked = await env.execution.process_submission(event)
        assert blocked.dispatch is None
        assert (await env.execution.process_submission(event)).evaluation_id == blocked.evaluation_id
        with world.connect() as connection:
            old_grant, = connection.execute("SELECT id FROM execution.worker_run_grants WHERE worker_run_id=%s", (blocked.reviewer_run_id,)).fetchone()
            connection.execute("UPDATE decisions.unknowns SET status='RESOLVED',row_version=row_version+1 WHERE id=%s", (unknown,))
        # Resolving data alone does not silently reopen the denied Run.
        assert (await env.execution.process_submission(event)).evaluation_id == blocked.evaluation_id
        recovered = await env.execution.retry_blocked(event, previous_evaluation_id=blocked.evaluation_id)
        assert recovered.dispatch is not None and recovered.reviewer_run_id == blocked.reviewer_run_id
        assert recovered.dispatch.run_grant_id == old_grant
        with pytest.raises(ProblemError):
            await env.execution.retry_blocked(event, previous_evaluation_id=blocked.evaluation_id)
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews WHERE source_worker_run_id=%s", (env.run.id,)).fetchone() == (1,)
            assert connection.execute("SELECT count(*) FROM execution.worker_run_grants WHERE worker_run_id=%s", (blocked.reviewer_run_id,)).fetchone() == (1,)
            assert connection.execute("SELECT count(*) FROM execution.worker_run_budgets WHERE worker_run_id=%s", (blocked.reviewer_run_id,)).fetchone() == (1,)
            assert connection.execute("SELECT evaluation_number,gate_outcome FROM execution.readiness_evaluations "
                                      "WHERE worker_run_id=%s ORDER BY evaluation_number",
                                      (blocked.reviewer_run_id,)).fetchall() == [(1, "BLOCKED"), (2, "READY")]


async def test_technical_evaluator_error_retries_same_qa_authority(world, engine_for, monkeypatch):  # noqa: F811
    from ai_res.application import plan_primary_gate

    env = await _setup(world, engine_for)
    async with env.execution.running():
        _, event = await _submit(world, env)

        def broken_evaluator(*args, **kwargs):
            raise ValueError("synthetic technical evaluator failure")

        with monkeypatch.context() as patch:
            patch.setattr(plan_primary_gate, "evaluate_rules", broken_evaluator)
            failed = await env.execution.process_submission(event)
        assert failed.dispatch is None
        recovered = await env.execution.process_submission(event)
        assert recovered.dispatch is not None and recovered.reviewer_run_id == failed.reviewer_run_id
        with world.connect() as connection:
            rows = connection.execute(
                "SELECT evaluation_number,evaluation_status,gate_outcome,grant_snapshot_ref->>'id' "
                "FROM execution.readiness_evaluations WHERE worker_run_id=%s ORDER BY evaluation_number", (failed.reviewer_run_id,),
            ).fetchall()
            assert [row[:3] for row in rows] == [(1, "EVALUATOR_ERROR", None), (2, "COMPLETED", "READY")]
            assert rows[0][3] == rows[1][3]
