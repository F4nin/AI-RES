"""Live bounded QA composition; source starts through a native-receipt fixture."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import text

from ai_res.application.manager_readiness_control import ManagerReadinessControl, PlanWorkerDecisionGrant
from ai_res.application.manager_readiness_input import ManagerReadinessInputConfig, ManagerReadinessInputControl, PlanReadinessInputGrant
from ai_res.application.manager_worker_review_control import AssignedWorkerReviewCommand, ManagerWorkerReviewControl
from ai_res.application.plan_acceptance_policy import PlanAcceptancePolicy
from ai_res.application.plan_primary_producer import PlanPrimaryProducer
from ai_res.application.plan_qa_execution import PlanQAExecution, PlanQAExecutionConfig
from ai_res.application.plan_qa_producer import PlanQAProducer
from ai_res.application.plan_worker_grant_policy import PlanWorkerGrantPolicy
from ai_res.application.plan_worker_start_facts import PlanWorkerStartFactsSource
from ai_res.application.readiness_dispatch import DispatchLease, WorkerStartProof, start_worker_run
from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_policy import WorkerInputPolicy
from ai_res.application.worker_qa_input_delivery import QAInputModelRoute
from ai_res.application.worker_result_input_scope import PrimaryWorkerInputForAdmission
from ai_res.application.worker_result_submission import WorkerResultSubmission
from ai_res.application.worker_review_consumer import process_worker_review_page
from ai_res.db.cas import canonical_json
from ai_res.db.session import create_session_factory
from ai_res.llm.registry import Egress
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION
from ai_res.modules.iam.platform_credentials import (
    PlatformAction,
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    VerifiedPlatformCredential,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
)
from ai_res.modules.idempotency.service import IdempotencyKeyRing
from ai_res.modules.model_registry.repository import load_model_registry
from ai_res.modules.operations.execution_authority import PlatformExecution
from ai_res.modules.tasks.repository import NewTask, TaskRepository
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.orchestration.contracts import OperationRef, workflow_id_for
from ai_res.platform.clock import utc_now
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision
from ai_res.platform.ports import ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

from .test_manager_worker_review_control import Policy, decision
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


async def _setup(pg, engines, *, poll=3600, priced=True, budget_version=None, namespace=None, model_call=False, **plan_options):
    definition, qa_definition = _definition(pg), _definition(pg, role="QUALITY_ASSURANCE")
    plan_options.setdefault("require_independent_qa", True)
    engine, run, context, acceptance, original = await _scenario(
        pg, engines, definition_version_id=definition, qa_definition_version_id=qa_definition,
        expected_output="An evidence-backed independent assessment",
        **({} if namespace is None else {"namespace": namespace}), **plan_options,
    )
    with pg.connect() as connection:
        model = add_profile(connection, key="qa-execution", retry_class="NONE", **({"egress": "LOCAL"} if model_call else {}), **(
            {"cost_currency": "USD", "cost_input_per_million": 1, "cost_output_per_million": 2} if priced else {}
        ))
        approve(connection, model)
    qa = replace(original, mechanism_version=PlanQAProducer.version, model_profile_id=model,
                 egress_policy="LOCAL" if model_call else original.egress_policy,
                 **({} if budget_version is None else {"budget_profile_version": budget_version}))
    primary = _config().with_model_profile(qa.model_profile_id)
    gate = replace(
        primary, classification=qa.classification, egress_policy=qa.egress_policy,
        budget_profile_version=qa.budget_profile_version, budget=qa.budget, lease_lifetime=timedelta(minutes=2),
        acceptance_policy=PlanAcceptancePolicy(acceptance.policy_version, (acceptance.binding,)), verification_plan=qa,
        actions=(*primary.actions, WorkerPlatformAction.CALL_MODEL.value) if model_call else primary.actions,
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
    if model_call:
        policy = PlanWorkerGrantPolicy(factory, policy_version="p1", model_call=True)

    async def registry():
        async with tenant_uow(engine) as uow:
            return await load_model_registry(uow.session)

    config = PlanQAExecutionConfig(
        ORG_A, PRJ_A, namespace or "grant-policy-test", gate, acceptance,
        QAInputModelRoute(
            qa.model_profile_id, 1, qa.classification, Egress(qa.egress_policy), qa.budget_profile_version, "QA_VERIFICATION", 128,
            1 if model_call else 2,
        ),
        qa_output, None, 5, 5, 16384, 10, 10, poll,
    )
    consumer_policy = SyntheticPolicy()
    execution = PlanQAExecution(factory, config, policy=policy, result_policy=consumer_policy, content_policy=_ContentPolicyForTest(),
                                 authority=authority, contracts=contracts, outputs=outputs, load_registry=registry)
    _insert_context_rule(pg)
    return SimpleNamespace(namespace=namespace or "grant-policy-test",
                           engine=engine, factory=factory, worker=worker, run=run, context=context, qa=qa, gate=gate, execution=execution, policy=policy,
                           authority=authority, contracts=contracts, outputs=outputs, issuer=WorkerPlatformCredentialIssuer(key, limits),
                           ttl=ttl, parent=parent, workflow=workflow, correlation=correlation, decision=decision, consumer_policy=consumer_policy)


async def _submit(pg, env, *, record_qa=True, rework_run=None, scheduled_event=20):
    producer = PlanPrimaryProducer(env.factory, env.policy, env.gate, verification_mechanism=env.execution)
    readiness = env.decision
    if rework_run is not None:
        readiness = readiness | {"decisionId": str(uuid4())}
        async with tenant_uow(env.engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await _insert_plan_readiness_decision(uow.session, env.run.operation_id, env.parent, env.workflow,
                                                  UUID(readiness["planItemId"]), readiness)
    prepared = await producer.prepare(
        organization_id=ORG_A, project_id=PRJ_A, operation_id=env.run.operation_id,
        assignment_id=env.parent, decision_id=UUID(readiness["decisionId"]), rework_run_id=rework_run,
        rework_binding=env.gate.acceptance_policy.bindings[0] if rework_run is not None else None,
    )
    evaluated = await producer.evaluate(prepared, assignment_id=env.parent)
    assert evaluated.dispatch is not None
    dispatch = evaluated.dispatch
    digest = dispatch.assignment_id.bytes * 2
    run_id = dispatch.worker_run_id
    with pg.connect() as connection:
        lease = DispatchLease(*connection.execute("SELECT id,worker_run_id,evaluation_id,expires_at "
                                                  "FROM execution.readiness_dispatch_leases WHERE evaluation_id=%s", (evaluated.evaluation_id,)).fetchone())
        scope_hash, = connection.execute("SELECT encode(scope_hash,'hex') FROM execution.worker_run_grants WHERE id=%s", (dispatch.run_grant_id,)).fetchone()
    with pg.connect("ai_res_platform_api") as connection:
        assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,'grant-policy-test',%s,%s,%s,1)", (
            dispatch.assignment_id, env.run.operation_id, env.workflow, run_id, dispatch.readiness_evaluation_id, dispatch.run_grant_id,
            f"worker-run-{run_id}", digest, scheduled_event,
        )).fetchone() == (True,)
    source = PlanWorkerStartFactsSource(env.factory, env.policy, env.gate, verification_mechanism=env.execution)
    facts = await source(SimpleNamespace(organization_id=ORG_A, project_id=PRJ_A, dispatch=dispatch, grant_scope_hash=scope_hash))
    async with tenant_uow(env.engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await start_worker_run(uow.session, lease, snapshot=facts.snapshot, checks=facts.checks, manager=facts.manager,
            output_contracts=env.outputs, lifetime=timedelta(minutes=2), authority_expires_at=facts.authority_expires_at,
            correlation_id=env.correlation, issuance=WorkerStartProof(dispatch.assignment_id, digest),
            worker_input=PrimaryWorkerInputForAdmission(dispatch, env.contracts))
        current = await WorkerRunRepository(uow.session).get(run_id)
        evidence = await uow.session.scalar(text("SELECT evidence FROM execution.worker_result_input_scopes WHERE worker_run_id=:run"), {"run": run_id})
    payload = valid_result(current)
    payload["findings"][0]["evidenceRefs"] = evidence
    body = canonical_json({"assignmentId": str(dispatch.assignment_id), "operationId": str(env.run.operation_id),
        "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
        "idempotencyKey": "qa-execution-source", "result": payload}).encode()
    request = WorkerPlatformRequest(WorkerPlatformAction.STORE_RESULT, run_id, body)
    token = env.issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=env.ttl, task_token_digest=digest)
    authorized = await env.authority.authorize_result(run_id, token, body, method="POST", path=request.path.encode(), query=b"")
    result = await WorkerResultSubmission(env.worker, env.authority, env.contracts, env.outputs,
                                         IdempotencyKeyRing("t1", {"t1": b"t" * 32})).execute(authorized, body)
    async with tenant_uow(env.engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        context = await ContextRepository(uow.session).load(ORG_A, PRJ_A, env.qa.qa_context_version_id)
        version = await uow.session.scalar(text("SELECT row_version FROM work.tasks WHERE id=:task"), {"task": env.run.task_id})
        decision = env.decision | {"decisionId": str(uuid4()), "taskVersion": version,
                                   "workerDefinitionVersionId": str(env.qa.qa_definition_version_id),
                                   "contextPackageVersionId": str(context.version_id), "contextManifestHash": context.content_hash}
        if record_qa:
            await _insert_plan_readiness_decision(uow.session, env.run.operation_id, env.parent, env.workflow, UUID(decision["planItemId"]), decision)
    with pg.connect() as connection:
        event, = connection.execute("SELECT event_id FROM agents.worker_run_events WHERE worker_run_id=%s AND event_type='worker_run.result_submitted'",
                                     (run_id,)).fetchone()
    return result, event


@pytest.mark.parametrize("task_status", ["READY", "SCHEDULED", "IN_PROGRESS"])
async def test_assigned_input_opens_independent_qa_after_author_submission(world, engine_for, task_status):  # noqa: F811
    env = await _setup(world, engine_for)
    with world.connect() as connection:
        connection.execute("""
            UPDATE platform.operation_execution_assignments
            SET allowed_actions=allowed_actions || ARRAY['plan.read_worker_readiness_input']
            WHERE id=%s
        """, (env.parent,))
    config = ManagerReadinessInputConfig(
        env.execution.config.acceptance.binding, env.run.worker_definition_version_id, env.run.context_package_version_id,
        env.decision["semanticPolicyVersion"], 4096,
    )

    class InputPolicy:
        async def authorize(self, assigned):
            return PlanReadinessInputGrant(assigned, utc_now() + timedelta(seconds=10), "p1", True)

        async def revalidate(self, session, grant):
            return True

    class DecisionPolicy:
        async def authorize(self, assigned):
            return PlanWorkerDecisionGrant(assigned, "p1", config.semantic_policy_version, utc_now() + timedelta(seconds=10))

        async def revalidate(self, session, grant):
            return True

    inputs = ManagerReadinessInputControl(env.factory, InputPolicy(), config, verification=env.qa, timeout_seconds=2)
    decisions = ManagerReadinessControl(env.factory, DecisionPolicy(), timeout_seconds=2)
    credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, env.parent, uuid4(), utc_now() + timedelta(minutes=2))
    execution = PlatformExecution(OperationRef(str(env.run.operation_id), str(ORG_A), str(PRJ_A)), env.correlation)
    workflow = workflow_id_for(env.run.operation_id)

    async def read():
        return await inputs.read(credential, execution, workflow, env.workflow)

    assert (await read())["status"] == "WAITING"
    async with tenant_uow(env.engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        original = await inputs._resolve(uow.session, credential, execution, workflow, env.workflow, include_assessed=True)
    assert original is not None
    from json import loads

    primary_hash = loads(original.serialized_snapshot)["inputSha256"]
    primary = PlanWorkerReadinessDecision.model_validate(env.decision)
    async with env.execution.running():
        _, event = await _submit(world, env, record_qa=False)
        if task_status != "READY":
            async with tenant_uow(env.engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                tasks = TaskRepository(uow.session)
                task = await tasks.get_task(env.run.task_id)
                await tasks.update_task(task.id, task.row_version, status=task_status)
        with pytest.raises(ProblemError):
            await env.execution.process_submission(event)
        mismatched = ManagerReadinessInputControl(
            env.factory, InputPolicy(), config, verification=replace(env.qa, budget_profile_version="different-budget"), timeout_seconds=2,
        )
        assert (await mismatched.read(credential, execution, workflow, env.workflow))["status"] == "WAITING"
        incoming = await read()
        assert incoming["status"] == "AVAILABLE"
        assert incoming["workerDefinitionVersionId"] == str(env.qa.qa_definition_version_id)
        assert incoming["contextPackageVersionId"] == str(env.qa.qa_context_version_id)
        assert not {"result", "sourceResultId", "sourceWorkerRunId", "findings"} & incoming.keys()
        if task_status == "READY":
            receipt = await decisions.record(credential, execution, workflow, env.workflow, primary, input_control=inputs, input_hash=primary_hash)
            assert receipt.decision_id == primary.decision_id
            with pytest.raises(ProblemError, match="AGGREGATE_VERSION_CONFLICT"):
                await decisions.record(credential, execution, workflow, env.workflow, primary.model_copy(update={"decision_id": uuid4()}),
                                       input_control=inputs, input_hash=primary_hash)
        fields = {field.alias for field in PlanWorkerReadinessDecision.model_fields.values()}
        opinion = PlanWorkerReadinessDecision.model_validate(
            {key: value for key, value in incoming.items() if key in fields}
            | {"decisionId": str(uuid4()), "outcome": "READY", "evidenceRefs": [ref["versionId"] for ref in incoming["evidence"]]}
        )
        with pytest.raises(ProblemError, match="RESOURCE_NOT_FOUND"):
            await decisions.record(credential, execution, workflow, env.workflow, opinion, input_control=inputs, input_hash="0" * 64)
        # Reproduce the WorkerResult replay lock order without writing another Result.
        async with tenant_uow(env.engine) as worker, tenant_uow(env.engine) as observer:
            await worker.with_tenant(ORG_A, PRJ_A)
            await observer.with_tenant(ORG_A, PRJ_A)
            await worker.session.execute(text("SELECT id FROM operations.operations WHERE id=:id FOR SHARE"), {"id": env.run.operation_id})
            await worker.session.execute(text("SELECT id FROM agents.worker_runs WHERE id=:id FOR NO KEY UPDATE"), {"id": env.run.id})
            holding = await worker.session.scalar(text("SELECT pg_backend_pid()"))
            recording = asyncio.create_task(decisions.record(
                credential, execution, workflow, env.workflow, opinion, input_control=inputs, input_hash=incoming["inputSha256"],
            ))
            try:
                async with asyncio.timeout(2):
                    while not await observer.session.scalar(text("""
                        SELECT EXISTS(SELECT 1 FROM pg_locks WHERE NOT granted AND :pid=ANY(pg_blocking_pids(pid)))
                    """), {"pid": holding}):
                        assert not recording.done()
                        await asyncio.sleep(0.01)
                await worker.session.execute(text("SELECT id FROM work.tasks WHERE id=:id FOR SHARE NOWAIT"), {"id": env.run.task_id})
            except BaseException:
                recording.cancel()
                await asyncio.gather(recording, return_exceptions=True)
                raise
        await recording
        assert (await read())["status"] == "WAITING"
        assert await env.execution.process_page(after=None, page_size=1) is None
        with world.connect() as connection:
            assert connection.execute("""
                SELECT count(*) FROM agents.worker_runs WHERE derived_from_worker_run_id=%s AND derivation_reason='INDEPENDENT_REVIEW'
            """, (env.run.id,)).fetchone() == (1,)
        prepared = await env.execution.process_submission(event)
        assert prepared.dispatch is not None and prepared.dispatch.worker_run_id != env.run.id


@pytest.mark.parametrize(("qa_outcome", "accept_report", "extra_task"), [
    ("PASS", True, False), ("FAIL", True, False), ("PASS", False, False), ("PASS", True, True),
])
async def test_live_execution_owns_actual_qa_grant_gate_and_signed_first_entry(world, engine_for, qa_outcome, accept_report, extra_task):  # noqa: F811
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
        await _start_signed_qa(world, env, dispatch)
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (dispatch.worker_run_id,)).fetchone() == ("RUNNING",)
            assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews WHERE source_result_id=%s", (result,)).fetchone() == (1,)
            assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s",
                                      (dispatch.worker_run_id,)).fetchone() == (1,)
            assert connection.execute("SELECT count(*) FROM execution.worker_run_grants WHERE worker_run_id=%s", (dispatch.worker_run_id,)).fetchone() == (1,)
        await _accept_signed_qa_result(world, env, dispatch, result, qa_outcome, accept_report, extra_task=extra_task)
    assert not env.execution.supports(env.qa)


async def _start_signed_qa(database, env, dispatch, *, scheduled_event=40, native_start=None):
    digest = dispatch.assignment_id.bytes * 2
    with database.connect("ai_res_platform_api") as connection, connection.transaction():
        if native_start is not None:
            connection.execute("SELECT set_config('app.worker_native_start_request_id',%s,true)", (str(native_start),))
            connection.execute("SELECT set_config('app.worker_native_start_stamp','0',true)")
        assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1)", (
            dispatch.assignment_id, env.run.operation_id, env.workflow, dispatch.worker_run_id, dispatch.readiness_evaluation_id, dispatch.run_grant_id,
            env.namespace, f"worker-run-{dispatch.worker_run_id}", digest, scheduled_event,
        )).fetchone() == (True,)
    request = _qa_input_request(dispatch)
    token = env.issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=env.ttl, task_token_digest=digest)
    issued = await env.execution.input_delivery.read(dispatch.worker_run_id, token, request.body,
                                                       method="POST", path=request.path.encode(), query=b"")
    assert issued.envelope["runPurpose"] == "INDEPENDENT_QA" and issued.source_excerpts


async def _submit_signed_qa_result(env, dispatch, qa_run, evidence, outcome):
    payload = valid_result(qa_run, workerRole="QUALITY_ASSURANCE", outcome=outcome)
    payload["findings"][0]["evidenceRefs"] = evidence
    body = canonical_json({"assignmentId": str(dispatch.assignment_id), "operationId": str(dispatch.operation_id),
        "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
        "idempotencyKey": "qa-execution-review", "result": payload}).encode()
    request = WorkerPlatformRequest(WorkerPlatformAction.STORE_RESULT, qa_run.id, body)
    digest = dispatch.assignment_id.bytes * 2
    token = env.issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=env.ttl, task_token_digest=digest)
    authorized = await env.authority.authorize_result(qa_run.id, token, body, method="POST", path=request.path.encode(), query=b"")
    return await WorkerResultSubmission(env.worker, env.authority, env.contracts, env.outputs,
                                        IdempotencyKeyRing("t1", {"t1": b"t" * 32})).execute(authorized, body)


@pytest.mark.parametrize("existing_request", [None, "exact", "other-submission"], ids=[
    "author-consumer-first", "recover-existing-review", "refuse-unbound-review",
])
async def test_protected_qa_submission_has_one_finding_and_review_request(world, engine_for, existing_request):  # noqa: F811
    env = await _setup(world, engine_for)
    async with env.execution.running():
        _, author_event = await _submit(world, env)
        dispatch = (await env.execution.process_submission(author_event)).dispatch
        assert dispatch is not None
        await _start_signed_qa(world, env, dispatch)
        async with tenant_uow(env.engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            qa_run = await WorkerRunRepository(uow.session).get(dispatch.worker_run_id)
            evidence = await uow.session.scalar(text("SELECT evidence FROM execution.worker_result_input_scopes WHERE worker_run_id=:run"),
                                                {"run": dispatch.worker_run_id})
        assert qa_run is not None
        result = await _submit_signed_qa_result(env, dispatch, qa_run, evidence, "PASS")
        with world.connect() as connection:
            event_id, correlation_id = connection.execute("""
                SELECT event_id,correlation_id FROM agents.worker_run_events
                WHERE worker_run_id=%s AND event_type='worker_run.result_submitted'
            """, (qa_run.id,)).fetchone()
        cause = author_event if existing_request == "other-submission" else event_id
        if existing_request is not None:
            # Recreate the two durable events previously written by the author consumer.
            async with tenant_uow(env.engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                runs = WorkerRunRepository(uow.session)
                current = await runs.get(qa_run.id)
                for status, event_type in (("VALIDATING", "worker_run.validation_completed"), ("REVIEW_PENDING", "worker_run.review_requested")):
                    assert current is not None
                    await runs.transition(current, status, EventSpec(
                        event_type, 1, "SYSTEM", correlation_id, (DOMAIN_DESTINATION,),
                        causation_id=cause, from_status=current.status, to_status=status,
                    ))
                    current = await runs.get(qa_run.id)
        else:
            assert await env.execution.process_submission(event_id) is None
            with world.connect() as connection:
                assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (qa_run.id,)).fetchone() == ("RESULT_SUBMITTED",)
        for _ in range(2):
            await process_worker_review_page(env.factory, ORG_A, PRJ_A, namespace=env.namespace, after=None, page_size=2, timeout_seconds=6)
        accepted = existing_request != "other-submission"
        with world.connect() as connection:
            assert connection.execute("""
                SELECT reviewer_result_id,readiness_evaluation_id FROM governance.worker_review_findings WHERE reviewer_worker_run_id=%s
            """, (qa_run.id,)).fetchall() == ([(result, dispatch.readiness_evaluation_id)] if accepted else [])
            assert connection.execute("""
                SELECT from_status,to_status,causation_id FROM agents.worker_run_events
                WHERE worker_run_id=%s AND event_type='worker_run.review_requested'
            """, (qa_run.id,)).fetchall() == [("VALIDATING", "REVIEW_PENDING", cause)]
            assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='WORKER_REVIEW_FINDINGS_RECORDED'").fetchone() == (int(accepted),)


async def _accept_signed_qa_result(
    database, env, dispatch, author_result, qa_outcome, accept_report, *, extra_task, stale_task=False, other_open_tasks=False,
    hold_task_open=False, qa_result_id=None,
):
    async with tenant_uow(env.engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        qa_run = await WorkerRunRepository(uow.session).get(dispatch.worker_run_id)
        evidence = await uow.session.scalar(text("SELECT evidence FROM execution.worker_result_input_scopes WHERE worker_run_id=:run"),
                                            {"run": dispatch.worker_run_id})
    if qa_result_id is not None:
        # The real Worker path already submitted this QA result.
        result = qa_result_id
    else:
        result = await _submit_signed_qa_result(env, dispatch, qa_run, evidence, qa_outcome)
    await process_worker_review_page(env.factory, ORG_A, PRJ_A, namespace=env.namespace, after=None, page_size=2, timeout_seconds=6)
    read, write = PlatformAction.READ_WORKER_RESULT_REVIEW, PlatformAction.RECORD_QA_RESULT_REVIEW
    control = ManagerWorkerReviewControl(env.factory, Policy(), timeout_seconds=2, max_projection_bytes=100_000)
    credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, env.parent, uuid4(), utc_now() + timedelta(minutes=1))
    tenant = OperationRef(str(dispatch.operation_id), str(ORG_A), str(PRJ_A))
    command = AssignedWorkerReviewCommand(dispatch.operation_id, workflow_id_for(dispatch.operation_id), env.workflow, read, qa_run.id, result)
    with database.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (qa_run.id,)).fetchone() == ("REVIEW_PENDING",)
        connection.execute("UPDATE platform.operation_execution_assignments SET allowed_actions=array_remove(allowed_actions,%s) WHERE id=%s",
                           (write.value, env.parent))
    with pytest.raises(ProblemError) as missing_action:
        await control.execute(credential, command, tenant)
    assert missing_action.value.code is ErrorCode.RESOURCE_NOT_FOUND
    author = replace(command, worker_run_id=env.run.id, worker_result_id=author_result)
    pending_author = await control.execute(credential, author, tenant)
    assert pending_author["reviewInput"]["qa"] is None
    for pending_outcome in ("ACCEPT_FOR_ORCHESTRATION", "REQUIRE_REWORK"):
        with pytest.raises(ProblemError) as pending:
            await control.execute(credential, replace(
                author, action=PlatformAction.RECORD_WORKER_RESULT_REVIEW, decision=decision(pending_author, outcome=pending_outcome),
            ), tenant)
        assert pending.value.code is ErrorCode.OPERATION_NOT_READY
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.manager_worker_result_decisions WHERE worker_run_id=%s",
                                  (env.run.id,)).fetchone() == (0,)
        connection.execute("UPDATE platform.operation_execution_assignments SET allowed_actions=array_append(allowed_actions,%s) WHERE id=%s",
                           (write.value, env.parent))
    view = await control.execute(credential, command, tenant)
    assert view["qaRunReviewId"] and view["qaReviewId"] is None
    assert (await control.execute(credential, author, tenant))["reviewInput"]["qa"] is None
    outcome = "ACCEPT_FOR_ORCHESTRATION" if accept_report else "REQUIRE_REWORK"
    opinion = decision(view, outcome=outcome, qaReviewId=view["qaRunReviewId"])
    with pytest.raises(ProblemError):
        await control.execute(credential, replace(command, action=write, decision=opinion.model_copy(update={"qa_review_id": uuid4()})), tenant)
    record = replace(command, action=write, decision=opinion)
    receipt = await control.execute(credential, record, tenant)
    assert await control.execute(credential, record, tenant) == receipt
    assert (await control.execute(credential, command, tenant))["qaRunDecisionId"] == str(opinion.decision_id)
    with database.connect() as connection:
        status, event = ("COMPLETED", "worker_run.completed") if accept_report else ("REJECTED", "worker_run.rejected")
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (qa_run.id,)).fetchone() == (status,)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (env.run.id,)).fetchone()[0] in {"REVIEW_PENDING", "QA_PENDING"}
        assert connection.execute("SELECT outcome FROM governance.worker_review_findings WHERE review_id=%s",
                                  (opinion.qa_review_id,)).fetchone() == (qa_outcome,)
        assert connection.execute("""
            SELECT actor_type,causation_id FROM agents.worker_run_events
            WHERE worker_run_id=%s AND event_type=%s
        """, (qa_run.id, event)).fetchall() == [("MANAGER", opinion.decision_id)]
    author_view = await control.execute(credential, author, tenant)
    if not accept_report:
        assert author_view["reviewInput"]["qa"] is None
        return
    assert author_view["reviewInput"]["qa"]["outcome"] == qa_outcome
    if qa_outcome == "FAIL":
        return control, credential, author, tenant, author_view
    if qa_outcome == "PASS":
        if extra_task:
            async with tenant_uow(env.engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                tasks = TaskRepository(uow.session)
                task = await tasks.get_task(env.run.task_id)
                await tasks.create_task(NewTask(ORG_A, PRJ_A, env.run.operation_id, task.epic_id, "ANALYSIS", "Unmapped work", "READY", "MANAGER"))
        author_opinion = decision(author_view)
        await control.execute(credential, replace(author, action=PlatformAction.RECORD_WORKER_RESULT_REVIEW,
                                                  decision=author_opinion), tenant)
        if stale_task:
            with database.connect() as connection:
                connection.execute("UPDATE work.tasks SET row_version=row_version+1 WHERE id=%s", (env.run.task_id,))
        await env.execution.process_decision_page(after=None, page_size=2)
        consumed = await env.execution._consumer.consume_decision(author_opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A)
        assert consumed.status == "COMPLETED"
        if hold_task_open:
            # The Run is COMPLETED but the guard must keep the Task READY; the caller retires the blocker and reconsumes.
            with database.connect() as connection:
                assert connection.execute("SELECT status FROM work.tasks WHERE id=%s", (env.run.task_id,)).fetchone() == ("READY",)
            return author_opinion.decision_id
        with database.connect() as connection:
            assert connection.execute("SELECT status FROM work.tasks WHERE id=%s", (env.run.task_id,)).fetchone() == (
                "READY" if stale_task else "COMPLETED",
            )
            assert connection.execute("SELECT status FROM operations.operations WHERE id=%s",
                                      (env.run.operation_id,)).fetchone() == (
                "RUNNING" if extra_task or stale_task or other_open_tasks else "SUCCEEDED",
            )
            events = connection.execute("""
                SELECT event.event_id,task.event_type,task.task_id
                FROM operations.operation_events event JOIN work.task_events task ON task.event_id=event.causation_id
                WHERE event.operation_id=%s AND event.event_type='operation.succeeded'
            """, (env.run.operation_id,)).fetchall()
            assert len(events) == int(not (extra_task or stale_task or other_open_tasks))
            if events:
                event_id, cause, task_id = events[0]
                assert (cause, task_id) == ("task.completed", env.run.task_id)
                assert connection.execute("SELECT count(*) FROM audit.outbox_events WHERE event_id=%s", (event_id,)).fetchone() == (1,)


async def test_primary_completion_is_not_relaxed_by_cancelled_unstarted_sibling(world, engine_for):  # noqa: F811
    """Only a HANDOFF successor may ignore a cancelled candidate that never started; PRIMARY keeps refusing."""
    env = await _setup(world, engine_for)
    async with env.execution.running():
        result, event = await _submit(world, env)
        dispatch = (await env.execution.process_submission(event)).dispatch
        await _start_signed_qa(world, env, dispatch)
        async with tenant_uow(env.engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            runs = WorkerRunRepository(uow.session)
            input_contract, output_contract = (await uow.session.execute(text(
                "SELECT input_contract_version,output_contract_version FROM agents.worker_runs WHERE id=:id"), {"id": env.run.id})).one()
            created, _ = await runs.create(NewWorkerRun(
                ORG_A, PRJ_A, env.run.operation_id, env.run.task_id, env.run.worker_definition_version_id,
                env.run.context_package_version_id, input_contract, output_contract, attempt_number=9,
            ), EventSpec("worker_run.created", 1, "SYSTEM", uuid4(), (DOMAIN_DESTINATION,)))
            await runs.transition(created, "CANCELLED", EventSpec(
                "worker_run.cancelled", 1, "SYSTEM", uuid4(), (DOMAIN_DESTINATION,),
                {"cancellationOutcome": "CANCELLED", "sideEffectRefs": []}, from_status="CREATED", to_status="CANCELLED",
            ))
        await _accept_signed_qa_result(world, env, dispatch, result, "PASS", True, extra_task=False, hold_task_open=True)
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM work.tasks WHERE id=%s", (env.run.task_id,)).fetchone() == ("READY",)
            assert connection.execute("SELECT count(*) FROM work.task_events WHERE task_id=%s AND event_type='task.completed'",
                                      (env.run.task_id,)).fetchone() == (0,)


@pytest.mark.parametrize(("rework_count", "stale_task"), [(1, False), (1, True), (2, False)])
async def test_rework_completion_preserves_failed_qa_and_closes_only_current_task(world, engine_for, rework_count, stale_task):  # noqa: F811
    env = await _setup(world, engine_for)
    async with env.execution.running():
        consumer = env.execution._consumer
        run_env, child = env, None
        original_receipts, expected_history = [], set()
        for attempt in range(rework_count + 1):
            result, submitted = await _submit(world, env, rework_run=child, scheduled_event=20 + 40 * attempt)
            prepared = await env.execution.process_submission(submitted)
            dispatch = prepared.dispatch
            await _start_signed_qa(world, env, dispatch, scheduled_event=40 + 40 * attempt)
            if child is not None:
                async with tenant_uow(env.engine) as uow:
                    await uow.with_tenant(ORG_A, PRJ_A)
                    child_run = await WorkerRunRepository(uow.session).get(child)
                run_env = SimpleNamespace(**(vars(env) | {"run": child_run}))
            outcome = "PASS" if attempt == rework_count else "FAIL"
            expected_history.add((dispatch.worker_run_id, "COMPLETED", outcome))
            receipt = await _accept_signed_qa_result(
                world, run_env, dispatch, result, outcome, True, extra_task=False, stale_task=stale_task and outcome == "PASS",
            )
            if outcome == "FAIL":
                control, credential, author, tenant, view = receipt
                rework = decision(view, outcome="REQUIRE_REWORK")
                await control.execute(credential, replace(author, action=PlatformAction.RECORD_WORKER_RESULT_REVIEW, decision=rework), tenant)
                original = await consumer.consume_decision(rework.decision_id, organization_id=ORG_A, project_id=PRJ_A)
                assert original.status == "REWORK_REQUIRED" and original.derived_run_id is not None
                original_receipts.append((rework.decision_id, original, submitted))
                expected_history.add((run_env.run.id, "REWORK_REQUIRED", None))
                child = original.derived_run_id
            else:
                expected_history.add((child, "COMPLETED", None))

        for decision_id, original, submitted in original_receipts:
            assert await consumer.consume_decision(decision_id, organization_id=ORG_A, project_id=PRJ_A) == original
            assert (await consumer.project_submission(submitted, organization_id=ORG_A, project_id=PRJ_A)).status == "REWORK_REQUIRED"
        with world.connect() as connection:
            history = connection.execute("""
                SELECT run.id,run.status,finding.outcome FROM agents.worker_runs run
                LEFT JOIN governance.worker_review_findings finding ON finding.reviewer_worker_run_id=run.id
                WHERE run.task_id=%s
            """, (env.run.task_id,)).fetchall()
            assert set(history) == expected_history
            causes = connection.execute("""
                SELECT cause.worker_run_id FROM work.task_events event
                JOIN agents.worker_run_events cause ON cause.event_id=event.causation_id
                WHERE event.task_id=%s AND event.event_type='task.completed'
            """, (env.run.task_id,)).fetchall()
            assert causes == ([] if stale_task else [(child,)])


async def test_qa_host_refuses_a_legacy_assignment_before_allocating_a_reviewer(world, engine_for):  # noqa: F811
    env = await _setup(world, engine_for, require_independent_qa=False)
    async with env.execution.running():
        _, event = await _submit(world, env)
        with pytest.raises(ProblemError) as missing_action:
            await env.execution.process_submission(event)
        assert missing_action.value.code is ErrorCode.OPERATION_NOT_READY
        assert missing_action.value.detail == "Independent QA requires the Manager QA review action."
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM agents.worker_runs WHERE derivation_reason='INDEPENDENT_REVIEW'").fetchone() == (0,)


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
