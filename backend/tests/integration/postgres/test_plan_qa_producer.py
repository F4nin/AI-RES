"""Concrete post-result QA preparation; fixtures begin after source admission."""

from asyncio import gather
from dataclasses import replace
from uuid import UUID, uuid4

import pytest

from ai_res.application.context import context_evidence_refs
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.operations.execution_authority import assigned_input_digest
from ai_res.modules.readiness.repository import NewCheck
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.orchestration.contracts import AssignedWorkflowInput, OperationRef
from ai_res.platform.problems import ProblemError
from ai_res.worker_contracts import WorkerContracts

from .test_plan_verification_plan import _record
from .test_plan_verification_plan import _scenario as verification_scenario
from .test_repositories import ORG_A, PRJ_A, _insert_plan_readiness_decision, engine_for, evaluation, seed_dispatch_evidence, spec, tenant_uow, world  # noqa: F401
from .test_worker_result_service import _OUTPUT, _OUTPUT_REF, SCHEMA, store_worker_result, valid_result

pytestmark = pytest.mark.postgres


async def _scenario(world, engine_for, *, with_result=True, expected_output=None, qa_definition_version_id=None):  # noqa: F811
    from ai_res.application.plan_qa_producer import PlanQAProducer
    engine, run, context, acceptance, original = await verification_scenario(
        world, engine_for, expected_output=expected_output, qa_definition_version_id=qa_definition_version_id,
    )
    config = replace(original, mechanism_version=PlanQAProducer.version)
    plan = await _record(engine, run, acceptance, config)
    producer = PlanQAProducer(config, acceptance=acceptance, policy_version="p1")
    with world.connect() as connection:
        assignment, workflow_run, actions, original_digest = connection.execute(
            "SELECT id,workflow_run_id,allowed_actions,input_digest FROM platform.operation_execution_assignments WHERE operation_id=%s", (run.operation_id,),
        ).fetchone()
        original_decision, = connection.execute("SELECT decision FROM governance.plan_worker_readiness_decisions ORDER BY ordinal DESC LIMIT 1").fetchone()
        # This is a historical post-admission source fixture, not evidence for
        # native Plan-v2 first entry. Give this synthetic assignment the valid
        # legacy shape during setup and restore its v2 identity before use.
        legacy = AssignedWorkflowInput(1, OperationRef(str(run.operation_id), str(ORG_A), str(PRJ_A)), str(assignment))
        connection.execute("""
            UPDATE platform.operation_execution_assignments SET workflow_contract_version=1,input_digest=%s,
                allowed_actions=ARRAY['plan.materialize_tasks'] WHERE id=%s
        """, (assigned_input_digest(legacy), assignment))
    result = uuid4()
    if with_result:
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            runs = WorkerRunRepository(uow.session)
            gate = await seed_dispatch_evidence(uow.session, replace(
                evaluation(run.id), context_package_version_id=context.version_id, output_contract_version="1.1",
            ), [NewCheck("OUTPUT", "PASS", "INFO")], output_hash=_OUTPUT.fingerprint(_OUTPUT_REF))
            current = await runs.get(run.id)
            await runs.start(current, gate, spec("worker_run.started"))
            current = await runs.get(run.id)
            await runs.transition(current, "RUNNING", spec("worker_run.resumed"))
            current = await runs.get(run.id)
            payload = valid_result(current)
            payload["findings"][0]["evidenceRefs"] = context_evidence_refs(context)
            result = await store_worker_result(uow.session, WorkerContracts.from_file(SCHEMA), current, payload)
            await runs.transition(current, "RESULT_SUBMITTED", spec("worker_run.result_submitted"), result_ref={"id": str(result)})
    with world.connect() as connection:
        connection.execute("""
            UPDATE platform.operation_execution_assignments SET workflow_contract_version=2,input_digest=%s,allowed_actions=%s::text[] WHERE id=%s
        """, (original_digest, actions, assignment))
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        reviewer_context = await ContextRepository(uow.session).load(ORG_A, PRJ_A, config.qa_context_version_id)
        decision = original_decision | {
            "decisionId": str(uuid4()), "workerDefinitionVersionId": str(config.qa_definition_version_id),
            "contextPackageVersionId": str(config.qa_context_version_id), "contextManifestHash": reviewer_context.content_hash,
        }
        await _insert_plan_readiness_decision(uow.session, run.operation_id, assignment, workflow_run, UUID(decision["planItemId"]), decision)
    return engine, run, result, plan, config, producer, assignment, workflow_run, decision


async def _prepare(engine, run, result, producer, assignment):
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        return await producer.prepare(
            uow.session, organization_id=ORG_A, project_id=PRJ_A, operation_id=run.operation_id,
            assignment_id=assignment, source_worker_run_id=run.id, source_result_id=result,
        )


async def test_qa_producer_prepares_one_exact_review_before_any_execution(world, engine_for):  # noqa: F811
    engine, run, result, plan, config, producer, assignment, _, _ = await _scenario(world, engine_for)
    with world.connect() as connection:
        original = connection.execute("SELECT payload,payload_hash FROM agents.worker_results WHERE id=%s", (result,)).fetchone()
    assert producer.supports(config) and not producer.supports(replace(config, budget_profile_version="different"))
    first, replay = await gather(_prepare(engine, run, result, producer, assignment), _prepare(engine, run, result, producer, assignment))
    assert first == replay and first.source_result_id == result and first.verification_plan_id == plan.id
    with world.connect() as connection:
        assert connection.execute("SELECT payload,payload_hash FROM agents.worker_results WHERE id=%s", (result,)).fetchone() == original
        assert connection.execute("""
            SELECT status,derivation_reason,derived_from_worker_run_id,context_package_version_id,attempt_number
            FROM agents.worker_runs WHERE id=%s
        """, (first.reviewer_run_id,)).fetchone() == ("PREPARING", "INDEPENDENT_REVIEW", run.id, config.qa_context_version_id, 2)
        assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews WHERE source_result_id=%s", (result,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM execution.worker_run_grants WHERE worker_run_id=%s", (first.reviewer_run_id,)).fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", (first.reviewer_run_id,)).fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM agents.worker_results WHERE worker_run_id=%s", (first.reviewer_run_id,)).fetchone() == (0,)


@pytest.mark.parametrize("invalid", ["missing_result", "foreign_result", "revoked_assignment", "definition", "context", "manager_not_ready"])
async def test_qa_producer_refuses_missing_or_changed_authority(world, engine_for, invalid):  # noqa: F811
    engine, run, result, _, config, producer, assignment, workflow_run, decision = await _scenario(world, engine_for, with_result=invalid != "missing_result")
    if invalid == "foreign_result":
        result = uuid4()
    elif invalid in {"revoked_assignment", "definition", "context"}:
        with world.connect() as connection:
            if invalid == "revoked_assignment":
                connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=%s", (assignment,))
            elif invalid == "definition":
                connection.execute("UPDATE agents.worker_definition_versions SET status='RETIRED' WHERE id=%s", (config.qa_definition_version_id,))
            else:
                connection.execute("UPDATE requirements.requirements SET status='ARCHIVED',row_version=row_version+1")
    elif invalid == "manager_not_ready":
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await _insert_plan_readiness_decision(uow.session, run.operation_id, assignment, workflow_run, UUID(decision["planItemId"]),
                                                  decision | {"decisionId": str(uuid4()), "outcome": "NOT_READY"})
    with pytest.raises(ProblemError):
        await _prepare(engine, run, result, producer, assignment)
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews").fetchone() == (0,)


async def test_qa_preparation_rolls_back_child_and_review_when_audit_fails(world, engine_for, monkeypatch):  # noqa: F811
    engine, run, result, _, _, producer, assignment, _, _ = await _scenario(world, engine_for)
    original = SqlAuditWriter.write

    async def fail_review_audit(writer, record):
        if record.action == "WORKER_REVIEW_REQUESTED":
            raise RuntimeError("synthetic review audit unavailable")
        return await original(writer, record)

    monkeypatch.setattr(SqlAuditWriter, "write", fail_review_audit)
    with pytest.raises(RuntimeError, match="synthetic review audit unavailable"):
        await _prepare(engine, run, result, producer, assignment)
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM agents.worker_runs").fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM agents.worker_results WHERE id=%s", (result,)).fetchone() == (1,)
