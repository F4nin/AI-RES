"""Authoritative Policy and ACL for the first root PRIMARY grant."""

from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from ai_res.application.context import worker_context_resources
from ai_res.application.plan_execution import PLAN_TASKS_MATERIALIZED, create_approved_task, prepare_plan_execution
from ai_res.application.plan_primary_preparation import prepare_plan_primary_candidate
from ai_res.application.plan_task_preparation import prepare_plan_task_page
from ai_res.application.plan_worker_grant_policy import PlanWorkerGrantPolicy
from ai_res.application.platform_control import PlatformOperationCommand, PlatformOperationControl
from ai_res.application.tools import project_tool_registry
from ai_res.db.session import create_session_factory
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.iam.platform_credentials import PlatformAction, VerifiedPlatformCredential
from ai_res.modules.operations.execution_authority import OperationAssignments
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.tasks.plan_versions import PlanItemSpec, PlanSnapshot, PlanVersionRepository
from ai_res.modules.tasks.repository import NewEpic, TaskRepository
from ai_res.modules.tools.contracts import ToolLimits
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.orchestration.contracts import PLAN_WORKFLOW_CONTRACT_VERSION, workflow_id_for
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import Effect, PolicyDecision, PolicyRequest, Principal, ServiceName

from .test_model_registry import add_profile, approve
from .test_repositories import (
    ORG_A,
    PRJ_A,
    WDV,
    _insert_plan_readiness_decision,
    engine_for,  # noqa: F401 - pytest fixture
    spec,
    tenant_uow,
    world,  # noqa: F401
)
from .test_worker_reviews import qa_context_for_test

pytestmark = pytest.mark.postgres


async def _policy_fixture(world, engine_for, *, context_item_count=1, definition_version_id=WDV, fixture_number=1,  # noqa: F811
                          expected_output=None, start_plan=None, namespace="grant-policy-test", require_independent_qa=False,
                          delegated_item=None):
    engine = engine_for("ai_res_api")
    email = f"grant-policy-{fixture_number}@example.test"
    with world.connect() as connection:
        user, = connection.execute("""
            INSERT INTO iam.users(id,organization_id,email,email_normalized,display_name)
            VALUES (%s,%s,%s,%s,'Reviewer') RETURNING id
        """, (uuid4(), ORG_A, email, email)).fetchone()
        profile = add_profile(connection, key=f"grant-policy-{fixture_number}")
        approve(connection, profile)
    item, workflow_run = uuid4(), uuid4()
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        tasks = TaskRepository(uow.session)
        epic = delegated_item[0] if delegated_item else await tasks.create_epic(NewEpic(ORG_A, PRJ_A, "Grant Plan", "ACTIVE"))
        plans = PlanVersionRepository(uow.session)
        plan, digest = await plans.propose(ORG_A, PRJ_A, epic, PlanSnapshot(
            goal="Authorize a primary grant", entries=(item,), items=(
                PlanItemSpec(id=item, title="Review", task_type="ANALYSIS", expected_output=expected_output, acceptance_criteria=("Evidence",),
                             delegated_coordination=None if delegated_item is None else delegated_item[1]),
            ),
        ))
        approval = await plans.decide(
            ORG_A, PRJ_A, plan, digest,
            Principal(user_id=str(user), session_id=str(uuid4()), mfa_verified=True, expires_at=utc_now() + timedelta(minutes=1)),
            PolicyDecisionFactory.allow("approval-policy"), decision="APPROVE", approved=frozenset({item}), comment=None,
        )
        operation = await prepare_plan_execution(
            uow.session, ORG_A, PRJ_A, plan, approval, uuid4(), dispatch_namespace=namespace,
            workflow_contract_version=PLAN_WORKFLOW_CONTRACT_VERSION, require_independent_qa=require_independent_qa,
        )
        if start_plan is None:
            assignment = await uow.session.scalar(text("""
                UPDATE platform.operation_execution_assignments SET start_admitted=true WHERE operation_id=:operation RETURNING id
            """), {"operation": operation})
            assert await OperationAssignments(uow.session).bind_run(assignment, operation, workflow_run)
    if start_plan is not None:
        assignment, workflow_run = await start_plan(operation)
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        tasks = TaskRepository(uow.session)
        operations = OperationRepository(uow.session)
        for status, event in (("QUEUED", "operation.queued"), ("RUNNING", "operation.started")):
            current = await operations.get(operation)
            assert current is not None
            await operations.transition(current, status, spec(event))
        if delegated_item is None:
            task = await tasks.get_task(await create_approved_task(uow.session, operation, item))
            assert task is not None
            current = await operations.get(operation)
            assert current is not None
            correlation = await uow.session.scalar(text("""
                SELECT correlation_id FROM platform.operation_execution_assignments WHERE id=:id
            """), {"id": assignment})
            await operations.transition(current, "WAITING_FOR_DEPENDENCY", replace(spec(
                "operation.waiting_for_dependency", actor_type="MANAGER", reason_code=PLAN_TASKS_MATERIALIZED,
                from_status="RUNNING", to_status="WAITING_FOR_DEPENDENCY",
            ), correlation_id=correlation))
        context_id, evidence = await qa_context_for_test(world, uow.session, number=fixture_number, item_count=context_item_count)
        context = await ContextRepository(uow.session).load(ORG_A, PRJ_A, context_id)
    if delegated_item is not None:
        control = PlatformOperationControl(create_session_factory(engine_for("ai_res_platform_api")), failure_codes=frozenset())
        command = PlatformOperationCommand(operation, workflow_id_for(operation), workflow_run, PlatformAction.MATERIALIZE_PLAN_TASKS)
        state = await control.execute(
            VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, assignment, uuid4(), utc_now() + timedelta(seconds=20)),
            command, uuid4(),
        )
        assert state.status == "WAITING_FOR_DEPENDENCY"
        with world.connect() as connection:
            task_id, = connection.execute(
                "SELECT task_id FROM work.plan_item_tasks WHERE (operation_id,item_id)=(%s,%s)", (operation, item),
            ).fetchone()
    else:
        task_id = task.id
    await prepare_plan_task_page(create_session_factory(engine), ORG_A, PRJ_A, namespace=namespace, page_size=1)
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        task = await TaskRepository(uow.session).get_task(task_id)
        assert task is not None and task.status == "READY"
    decision = {
        "decisionId": str(uuid4()), "planItemId": str(item), "planVersionId": str(plan), "planHash": digest.hex(),
        "taskId": str(task.id), "taskVersion": task.row_version, "contextPackageVersionId": str(context_id),
        "contextManifestHash": context.content_hash, "workerDefinitionVersionId": str(definition_version_id),
        "semanticPolicyVersion": "mvp-1", "outcome": "READY", "evidenceRefs": [evidence["versionId"]],
    }
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await _insert_plan_readiness_decision(uow.session, operation, assignment, workflow_run, item, decision)
        run_id = await prepare_plan_primary_candidate(
            uow.session, organization_id=ORG_A, project_id=PRJ_A, operation_id=operation,
            assignment_id=assignment, decision_id=UUID(decision["decisionId"]), policy_version="p1",
        )
        run = await WorkerRunRepository(uow.session).get(run_id)
        assert run is not None
    return engine, operation, run, context, profile, decision, workflow_run


class PolicyDecisionFactory:
    @staticmethod
    def allow(version: str):
        return PolicyDecision(effect=Effect.ALLOW, reason_code="fixture", policy_version=version)


def _request(run, context, profile, scope, *, action="worker_run.issue_grant"):
    return PolicyRequest(
        actor_id=ServiceName.MANAGER_RUNTIME, action=action, resource_type="WORKER_RUN",
        resource_id=str(run.id), organization_id=str(run.organization_id), project_id=str(run.project_id),
        attributes={
            "actor_type": "MANAGER", "worker_service": ServiceName.WORKER_RUNTIME,
            "scope": scope.model_dump(by_alias=True, mode="json"), "task_id": str(run.task_id),
            "definition_version_id": str(run.worker_definition_version_id),
            "context_package_version_id": str(run.context_package_version_id),
            "expires_at": (utc_now() + timedelta(minutes=2)).isoformat(),
        },
    )


def _scope(context, profile):
    from ai_res.application.worker_dispatch import WorkerGrantScope
    return WorkerGrantScope.model_validate({
        "resources": worker_context_resources(context),
        "actions": ["worker_run.read_input", "worker_run.store_notice", "worker_run.store_result"],
        "tools": ["project.metadata.read/1.0"], "modelProfileId": str(profile),
        "classification": "INTERNAL", "egressPolicy": "EXTERNAL", "budgetProfileVersion": "b1",
    })


def _policy(engine):
    limits = ToolLimits(timeout_seconds=1, input_bytes=100, output_bytes=100, calls_per_minute=10)
    return PlanWorkerGrantPolicy(
        create_session_factory(engine), policy_version="p1", tools=project_tool_registry(limits, environment="test"),
    )


async def test_policy_resolves_exact_manager_acl_and_runtime_facts(world, engine_for):  # noqa: F811
    engine, operation, run, context, profile, decision, workflow_run = await _policy_fixture(world, engine_for)
    scope = _scope(context, profile)
    allowed = await _policy(engine).decide(_request(run, context, profile, scope))
    assert (allowed.effect, allowed.policy_version) == (Effect.ALLOW, "p1")

    for invalid in (
        _request(run, context, profile, scope, action="worker_run.read_input"),
        _request(run, context, profile, scope.model_copy(update={"resources": (*scope.resources, f"v1:REQUIREMENT_VERSION:{uuid4()}")})),
        _request(run, context, profile, scope.model_copy(update={"actions": (*scope.actions, "worker_run.self_grant")})),
        _request(run, context, profile, scope.model_copy(update={"tools": ("project.metadata.read/999.0",)})),
    ):
        assert (await _policy(engine).decide(invalid)).effect is Effect.DENY
    assert (await PlanWorkerGrantPolicy(create_session_factory(engine), policy_version="stale").decide(
        _request(run, context, profile, scope),
    )).effect is Effect.DENY

    newer = decision | {"decisionId": str(uuid4()), "outcome": "NOT_READY"}
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        assignment = await uow.session.scalar(text("""
            SELECT id FROM platform.operation_execution_assignments WHERE operation_id=:operation
        """), {"operation": operation})
        item = await uow.session.scalar(text("SELECT item_id FROM work.plan_item_tasks WHERE operation_id=:operation"),
                                        {"operation": operation})
        await _insert_plan_readiness_decision(uow.session, operation, assignment, workflow_run, item, newer)
    assert (await _policy(engine).decide(_request(run, context, profile, scope))).effect is Effect.DENY


async def test_policy_revalidate_uses_the_final_tenant_transaction(world, engine_for):  # noqa: F811
    engine, operation, run, context, profile, decision, workflow_run = await _policy_fixture(world, engine_for)
    scope = _scope(context, profile)
    request = _request(run, context, profile, scope)
    policy = _policy(engine)
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        assert (await policy.revalidate(uow.session, request)).effect is Effect.ALLOW
    with world.connect() as connection:
        connection.execute("UPDATE platform.model_profiles SET status='DEPRECATED',deprecated_at=clock_timestamp() WHERE id=%s", (profile,))
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        assert (await policy.revalidate(uow.session, request)).effect is Effect.DENY
