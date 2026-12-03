"""NCP-27 exercises the signed private route with real Backend PostgreSQL roles."""

from asyncio import gather
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import text

from ai_res.api.platform_v2 import create_platform_v2_app
from ai_res.application.context import worker_context_resources
from ai_res.application.manager_readiness_control import ManagerReadinessControl, PlanWorkerDecisionGrant
from ai_res.application.manager_readiness_input import ManagerReadinessInputConfig, ManagerReadinessInputControl, PlanReadinessInputGrant
from ai_res.application.plan_acceptance_policy import AcceptanceVerificationMethod, PlanAcceptanceBinding
from ai_res.application.plan_execution import PLAN_TASKS_MATERIALIZED, create_approved_task, prepare_plan_execution
from ai_res.application.plan_primary_preparation import begin_plan_primary_preparation, prepare_plan_primary_candidate
from ai_res.application.plan_task_preparation import prepare_plan_task_page
from ai_res.application.platform_control import PlatformOperationControl
from ai_res.application.readiness import record_current_evaluation
from ai_res.application.readiness_dispatch import load_primary_manager_assessment
from ai_res.application.worker_budget import PostgresWorkerBudgetLedger, WorkerBudgetScope
from ai_res.application.worker_dispatch import WorkerGrantScope, authorize_worker_grant, record_plan_worker_dispatch, record_worker_grant
from ai_res.db.cas import canonical_json
from ai_res.db.session import create_session_factory
from ai_res.llm.budget import Budget
from ai_res.llm.errors import BudgetNotEstablished, BudgetUnenforceable
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.events.contract import EventContract
from ai_res.modules.iam.platform_credentials import (
    PlatformAction,
    PlatformCredentialIssuer,
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    PlatformRequest,
)
from ai_res.modules.operations.execution_authority import OperationAssignments
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.readiness.gate import CheckCode, Verdict
from ai_res.modules.readiness.repository import NewCheck
from ai_res.modules.readiness.snapshot import GateSnapshot, TaskRevision
from ai_res.modules.rules.types import canonical_hash
from ai_res.modules.tasks.plan_versions import PlanItemSpec, PlanSnapshot, PlanVersionRepository
from ai_res.modules.tasks.repository import NewEpic, TaskRepository
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.orchestration.contracts import CONTRACT_VERSION, PLAN_WORKFLOW_CONTRACT_VERSION, OperationRef, workflow_id_for
from ai_res.orchestration.manager_workflows import BoundWorkflowCall
from ai_res.platform.clock import utc_now
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision, PlanWorkerReadinessInput
from ai_res.platform.ports import Effect, PolicyDecision, Principal
from ai_res.platform.problems import ProblemError
from ai_res.runtime.platform_control_client import PlatformControlClient
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts
from tests.integration.test_candidate_control_tls import certificates

from .test_repositories import CPV, ORG_A, ORG_B, PRJ_A, PRJ_B, WDV, H, engine_for, evaluation, spec, tenant_uow, world  # noqa: F401
from .test_worker_reviews import qa_context_for_test

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize(("major", "prepare_primary", "new_draft", "detached_preparation", "first_gate", "with_input"), [
    (CONTRACT_VERSION, False, False, False, None, False), (PLAN_WORKFLOW_CONTRACT_VERSION, False, False, False, None, False),
    (PLAN_WORKFLOW_CONTRACT_VERSION, True, False, False, "READY", False), (PLAN_WORKFLOW_CONTRACT_VERSION, True, True, False, "BLOCKED", False),
    (PLAN_WORKFLOW_CONTRACT_VERSION, True, False, False, "BLOCKED", False),
    (PLAN_WORKFLOW_CONTRACT_VERSION, True, False, False, "EVALUATOR_ERROR", False),
    (PLAN_WORKFLOW_CONTRACT_VERSION, True, False, True, None, False),
    (PLAN_WORKFLOW_CONTRACT_VERSION, True, False, False, "READY", True),
])
async def test_signed_manager_readiness_records_exact_decision_without_grant_or_run(
    world, engine_for, major, prepare_primary, new_draft, detached_preparation, first_gate, with_input, monkeypatch, tmp_path,  # noqa: F811
):
    engine = engine_for("ai_res_api")
    with world.connect() as connection:
        user, = connection.execute("""
            INSERT INTO iam.users(id,organization_id,email,email_normalized,display_name)
            VALUES (%s,%s,'mr@example.test','mr@example.test','Reviewer') RETURNING id
        """, (uuid4(), ORG_A)).fetchone()
    item, excluded, workflow_run = uuid4(), uuid4(), uuid4()
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        tasks = TaskRepository(uow.session)
        epic = await tasks.create_epic(NewEpic(ORG_A, PRJ_A, "Approved Plan", "ACTIVE"))
        plans = PlanVersionRepository(uow.session)
        plan, digest = await plans.propose(ORG_A, PRJ_A, epic, PlanSnapshot(
            goal="Confirm readiness", entries=(item,), items=(
                PlanItemSpec(id=item, title="Review", task_type="ANALYSIS", acceptance_criteria=("Evidence",), expected_output="Review memo"),
                PlanItemSpec(id=excluded, title="Separate work", task_type="ANALYSIS", predecessors=(item,)),
            ),
        ))
        approval = await plans.decide(
            ORG_A, PRJ_A, plan, digest,
            Principal(user_id=str(user), session_id=str(uuid4()), mfa_verified=True, expires_at=utc_now() + timedelta(minutes=1)),
            PolicyDecision(effect=Effect.ALLOW, reason_code="fixture", policy_version="approval-policy"),
            decision="APPROVE", approved=frozenset({item}), comment=None,
        )
        operation = await prepare_plan_execution(
            uow.session, ORG_A, PRJ_A, plan, approval, uuid4(), dispatch_namespace="readiness-test", workflow_contract_version=major,
            enable_manager_assigned_inputs=with_input,
        )
        assignment = await uow.session.scalar(text("""
            UPDATE platform.operation_execution_assignments SET start_admitted=true WHERE operation_id=:operation RETURNING id
        """), {"operation": operation})
        assert await OperationAssignments(uow.session).bind_run(assignment, operation, workflow_run)
        operations = OperationRepository(uow.session)
        for status, event in (("QUEUED", "operation.queued"), ("RUNNING", "operation.started")):
            current = await operations.get(operation)
            assert current is not None
            await operations.transition(current, status, spec(event))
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
        context_id, evidence = await qa_context_for_test(world, uow.session)
        context = await ContextRepository(uow.session).load(ORG_A, PRJ_A, context_id)
    if prepare_primary:
        await prepare_plan_task_page(create_session_factory(engine), ORG_A, PRJ_A, namespace="readiness-test", page_size=1)
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            task = await TaskRepository(uow.session).get_task(task.id)
            assert task is not None and task.status == "READY"

    mode, calls = "allow", []
    input_calls = []

    class Policy:
        async def authorize(self, binding):
            calls.append(binding)
            assert (binding.assignment_id, binding.workflow_run_id, binding.organization_id, binding.project_id) == (
                assignment, workflow_run, ORG_A, PRJ_A,
            )
            if mode == "denied":
                return None
            if mode == "unavailable":
                raise ConnectionError
            if mode == "revoked":
                with world.connect() as connection:
                    connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=%s", (assignment,))
            return PlanWorkerDecisionGrant(binding, "p1", "mvp-1", utc_now() + timedelta(seconds=10))

        async def revalidate(self, session, grant):
            return mode != "stale_acl"

    class InputPolicy:
        async def authorize(self, binding):
            input_calls.append(binding)
            return PlanReadinessInputGrant(binding, utc_now() + timedelta(seconds=10), "p1", mode != "deny_text")

        async def revalidate(self, session, grant):
            return mode != "stale_acl"

    config = ManagerReadinessInputConfig(
        PlanAcceptanceBinding(plan, digest.hex(), item, canonical_hash(["Evidence"]), (AcceptanceVerificationMethod.MANAGER_REVIEW,)),
        WDV, context_id, "mvp-1", 4096,
    )
    input_control = ManagerReadinessInputControl(create_session_factory(engine), InputPolicy(), config, timeout_seconds=2)
    key = Ed25519PrivateKey.generate()
    ttl = timedelta(seconds=30)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = PlatformCredentialIssuer(key, limits)
    control = PlatformOperationControl(
        create_session_factory(engine_for("ai_res_platform_api")), failure_codes=frozenset(),
        readiness=ManagerReadinessControl(create_session_factory(engine), Policy(), timeout_seconds=2),
        readiness_input=input_control,
    )
    app = create_platform_v2_app(control, PlatformCredentialVerifier([key.public_key()], limits), max_body_bytes=4096, body_timeout_seconds=2)
    decision = {
        "decisionId": str(uuid4()), "planItemId": str(item), "planVersionId": str(plan), "planHash": digest.hex(),
        "taskId": str(task.id), "taskVersion": task.row_version, "contextPackageVersionId": str(context_id),
        "contextManifestHash": context.content_hash, "workerDefinitionVersionId": str(WDV),
        "semanticPolicyVersion": "mvp-1", "outcome": "READY", "evidenceRefs": [evidence["versionId"]],
    }

    input_hash = None

    def signed(proposal, *, owner=assignment, run=workflow_run, op=operation):
        envelope = {"workflowId": workflow_id_for(op), "workflowRunId": str(run), "decision": proposal}
        if input_hash is not None:
            envelope["inputSha256"] = input_hash
        command = PlatformRequest(
            PlatformAction.RECORD_WORKER_READINESS, op,
            canonical_json(envelope).encode(),
        )
        token = issuer.issue(command, assignment_id=owner, ttl=ttl)
        return command, {"Authorization": f"Bearer {token}"}

    selected_decision = UUID(decision["decisionId"])

    async def prepare(*, org=ORG_A, project=PRJ_A, assignment_id=assignment, decision_id=selected_decision, policy="p1"):
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(org, project)
            return await prepare_plan_primary_candidate(
                uow.session, organization_id=org, project_id=project, operation_id=operation,
                assignment_id=assignment_id, decision_id=decision_id, policy_version=policy,
            )

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
        async def post(proposal=decision, **binding):
            command, headers = signed(proposal, **binding)
            return await client.post(command.path, content=command.body, headers=headers)

        async def read_input(**extra):
            command = PlatformRequest(
                PlatformAction.READ_WORKER_READINESS_INPUT, operation,
                canonical_json({"workflowId": workflow_id_for(operation), "workflowRunId": str(workflow_run), **extra}).encode(),
            )
            token = issuer.issue(command, assignment_id=assignment, ttl=ttl)
            return await client.post(command.path, content=command.body, headers={"Authorization": f"Bearer {token}"})

        if with_input:
            assert (await read_input(workflowRunId=str(uuid4()))).status_code == 404
            assert (await read_input(taskId=str(task.id))).status_code == 422
            assert not input_calls
            for policy_mode in ("deny_text", "stale_acl"):
                mode = policy_mode
                assert (await read_input()).status_code == 404
            mode = "allow"
            with monkeypatch.context() as patch:
                patch.setattr(input_control, "_config", replace(config, max_input_bytes=64))
                assert (await read_input()).json() == {"operationId": str(operation), "status": "WAITING"}
            response = await read_input()
            assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
            assert PlanWorkerReadinessInput.model_validate(response.json()).task_id == task.id
            content = response.json()
            assert (await post()).status_code == 404
            input_hash = content.pop("inputSha256")
            assert input_hash == canonical_hash(content)
            assert content["taskId"] == str(task.id) and content["planItemId"] == str(item) and content["status"] == "AVAILABLE"
            assert content["acceptanceCriteria"] == ["Evidence"] and content["expectedOutput"] == "Review memo"
            assert [item["versionId"] for item in content["evidence"]] == [evidence["versionId"]]
            assert (await post(decision | {"semanticPolicyVersion": "other"})).status_code == 404
            mode = "deny_text"
            assert (await post()).status_code == 404
            mode = "allow"
        else:
            assert (await read_input()).status_code == 404 and not input_calls

        if major == CONTRACT_VERSION:
            assert (await post()).status_code == 404
            assert not calls
            return
        for binding in ({"run": uuid4()}, {"owner": uuid4()}, {"op": uuid4()}):
            assert (await post(**binding)).status_code == 404
        for stale in ({"planItemId": str(excluded)}, {"taskVersion": task.row_version + 1},
                      {"contextManifestHash": "a" * 64}, {"workerDefinitionVersionId": str(uuid4())},
                      {"evidenceRefs": [str(uuid4())]}):
            assert (await post(decision | stale)).status_code == 404
        legacy = await post(decision | {"contextPackageVersionId": str(CPV)})
        missing = await post(decision | {"contextPackageVersionId": str(uuid4())})
        assert legacy.status_code == missing.status_code == 404
        assert legacy.json()["detail"] == missing.json()["detail"]
        assert not calls
        assert (await post(decision | {"evidenceRefs": []})).status_code == 422
        assert (await post(decision | {"taskVersion": 2**63})).status_code == 422
        for policy_mode, expected in (("denied", 404), ("unavailable", 503), ("stale_acl", 404)):
            mode = policy_mode
            assert (await post()).status_code == expected
        mode = "allow"
        command, headers = signed(decision)
        response, repeated = await gather(client.post(command.path, content=command.body, headers=headers), post())
        assert response.status_code == repeated.status_code == 200
        assert response.json() == repeated.json() == {"operationId": str(operation), "decisionId": decision["decisionId"]}
        assert response.headers["cache-control"] == "no-store"
        if with_input:
            checked = len(input_calls)
            assert (await read_input()).json() == {"operationId": str(operation), "status": "WAITING"}
            assert len(input_calls) == checked
            ca, _, _ = certificates(tmp_path / "manager-readiness-client", hostname="platform.test")
            reference = BoundWorkflowCall(
                OperationRef(str(operation), str(ORG_A), str(PRJ_A)), str(assignment), workflow_id_for(operation), str(workflow_run),
            )
            runtime = PlatformControlClient("https://platform.test", ca_file=ca, issuer=issuer, ttl=ttl, timeout_seconds=2)
            await runtime.aclose()
            runtime._client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test")
            try:
                assert await runtime.read_worker_readiness_input(reference, max_bytes=4096) is None
                receipt = await runtime.record_worker_readiness(
                    reference, PlanWorkerReadinessDecision.model_validate(decision), input_hash=input_hash,
                )
                assert receipt == selected_decision
            finally:
                await runtime.aclose()
        if new_draft:
            async with tenant_uow(engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                unrelated = uuid4()
                await PlanVersionRepository(uow.session).propose(
                    ORG_A, PRJ_A, epic, PlanSnapshot(
                        goal="Unrelated draft", entries=(unrelated,), items=(
                            PlanItemSpec(id=unrelated, title="Separate work", task_type="ANALYSIS"),
                        ),
                    ),
                )
        if prepare_primary:
            run = await _assert_prepared_primary(
                world, engine, prepare, operation, assignment, task.id, context_id, selected_decision, monkeypatch,
            )
            await _assert_started_preparation(
                world, engine, operation, assignment, decision, run, context, monkeypatch,
                detached=detached_preparation, first_gate=first_gate, stale_plan=new_draft,
            )
        if new_draft:
            return
        assert (await client.post(command.path, content=command.body, headers=headers)).status_code == 401
        changed = decision | {"outcome": "NOT_READY"}
        assert (await post(changed)).status_code == 409
        negative_id = uuid4()
        assert (await post(changed | {"decisionId": str(negative_id)})).status_code == 200
        if prepare_primary:
            with pytest.raises(ProblemError, match="RESOURCE_NOT_FOUND"):
                await prepare()
            with pytest.raises(ProblemError, match="RESOURCE_NOT_FOUND"):
                await prepare(decision_id=negative_id)
            async with tenant_uow(engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                with pytest.raises(ProblemError, match="RESOURCE_NOT_FOUND"):
                    await begin_plan_primary_preparation(
                        uow.session, organization_id=ORG_A, project_id=PRJ_A, operation_id=operation, assignment_id=assignment,
                        decision_id=selected_decision, policy_version="p1", worker_run_id=run,
                    )
        mode = "revoked"
        assert (await post()).status_code == 404

    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_B, PRJ_B)
        assert await uow.session.scalar(text("SELECT count(*) FROM governance.plan_worker_readiness_decisions")) == 0
    with world.connect() as connection:
        assert connection.execute("""
            SELECT decision->>'outcome',policy_version FROM governance.plan_worker_readiness_decisions ORDER BY ordinal
        """).fetchall() == [("READY", "p1"), ("NOT_READY", "p1")]
        assert connection.execute("""
            SELECT count(*) FROM audit.audit_events WHERE action='MANAGER_WORKER_READINESS_RECORDED' AND object_id=%s
        """, (task.id,)).fetchone() == (2,)
        assert connection.execute("SELECT count(*) FROM agents.worker_runs WHERE operation_id=%s", (operation,)).fetchone() == (int(prepare_primary),)
        assert connection.execute("""
            SELECT count(*) FROM execution.worker_run_grants WHERE organization_id=%s AND project_id=%s
        """, (ORG_A, PRJ_A)).fetchone() == (int(prepare_primary),)
        assert connection.execute("""
            SELECT has_table_privilege('ai_res_platform_api','governance.plan_worker_readiness_decisions','SELECT,INSERT'),
                   has_table_privilege('ai_res_worker_platform_api','governance.plan_worker_readiness_decisions','SELECT,INSERT'),
                   has_table_privilege('ai_res_api','governance.plan_worker_readiness_decisions','UPDATE,DELETE')
        """).fetchone() == (False, False, False)


async def _assert_prepared_primary(pg, engine, prepare, operation, assignment, task, context, decision, monkeypatch):
    with pg.connect() as connection:
        assert connection.execute("SELECT count(*) FROM agents.worker_runs WHERE operation_id=%s", (operation,)).fetchone() == (0,)

    for invalid in ({"org": ORG_B, "project": PRJ_B}, {"assignment_id": uuid4()}, {"decision_id": uuid4()}, {"policy": "stale"}):
        with pytest.raises(ProblemError, match="RESOURCE_NOT_FOUND"):
            await prepare(**invalid)
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        async with uow.session.begin_nested() as fixture:
            await WorkerRunRepository(uow.session).create(
                NewWorkerRun(ORG_A, PRJ_A, operation, task, WDV, context, "1.1", "1.1"), spec("worker_run.created"),
            )
            with pytest.raises(ProblemError, match="AGGREGATE_VERSION_CONFLICT"):
                await prepare_plan_primary_candidate(
                    uow.session, organization_id=ORG_A, project_id=PRJ_A, operation_id=operation,
                    assignment_id=assignment, decision_id=decision, policy_version="p1",
                )
            await fixture.rollback()

    async def audit_unavailable(writer, record):
        assert record.action == "PLAN_PRIMARY_CANDIDATE_PREPARED"
        raise RuntimeError("fixture candidate audit unavailable")

    with monkeypatch.context() as audit:
        audit.setattr(SqlAuditWriter, "write", audit_unavailable)
        with pytest.raises(RuntimeError, match="fixture candidate audit unavailable"):
            await prepare()
    run, repeated = await gather(prepare(), prepare())
    assert repeated == run
    with pg.connect() as connection:
        assert connection.execute("""
            SELECT id,status,task_id,context_package_version_id,worker_definition_version_id,attempt_number,
                   derived_from_worker_run_id,latest_readiness_evaluation_id
            FROM agents.worker_runs WHERE operation_id=%s
        """, (operation,)).fetchall() == [(run, "CREATED", task, context, WDV, 1, None, None)]
        [(event, cause, ready_event, envelope)] = connection.execute("""
            SELECT e.event_type,e.causation_id,t.event_id,o.envelope FROM agents.worker_run_events e
            JOIN audit.outbox_events o ON o.event_id=e.event_id
            JOIN work.task_events t ON t.task_id=%s AND t.event_type='task.ready'
            WHERE e.worker_run_id=%s
        """, (task, run)).fetchall()
        assert event == "worker_run.created" and cause == ready_event
        contract = Path(__file__).resolve().parents[4] / "contracts/asyncapi/AI_RES_Domain_Events_AsyncAPI_v1.7.yaml"
        EventContract.from_file(contract).check(envelope)
        assert connection.execute("""
            SELECT details->>'decisionId' FROM audit.audit_events WHERE action='PLAN_PRIMARY_CANDIDATE_PREPARED' AND object_id=%s
        """, (run,)).fetchall() == [(str(decision),)]
        assert connection.execute("""
            SELECT status FROM operations.operations WHERE id=%s
        """, (operation,)).fetchone() == ("WAITING_FOR_DEPENDENCY",)
        assert connection.execute("""
            SELECT EXISTS (SELECT 1 FROM execution.readiness_evaluations WHERE worker_run_id=%s),
                   EXISTS (SELECT 1 FROM execution.worker_run_budgets WHERE worker_run_id=%s),
                   EXISTS (SELECT 1 FROM execution.readiness_dispatch_leases WHERE worker_run_id=%s),
                   EXISTS (SELECT 1 FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s)
        """, (run, run, run, run)).fetchone() == (False, False, False, False)
    return run


async def _assert_started_preparation(pg, engine, operation, assignment, decision_body, run, context, monkeypatch, *, detached, first_gate, stale_plan):
    decision = UUID(decision_body["decisionId"])
    async def begin(*, worker_run_id=run, current_decision=decision):
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await begin_plan_primary_preparation(
                uow.session, organization_id=ORG_A, project_id=PRJ_A, operation_id=operation,
                assignment_id=assignment, decision_id=current_decision, policy_version="p1", worker_run_id=worker_run_id,
            )

    with pytest.raises(ProblemError, match="RESOURCE_NOT_FOUND"):
        await begin(worker_run_id=uuid4())
    with pytest.raises(ProblemError, match="RESOURCE_NOT_FOUND"):
        await begin(current_decision=uuid4())

    async def audit_unavailable(writer, record):
        assert record.action == "PLAN_PRIMARY_PREPARATION_STARTED"
        raise RuntimeError("fixture preparation audit unavailable")

    if detached:
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            runs = WorkerRunRepository(uow.session)
            worker = await runs.get(run)
            assert worker is not None
            await runs.transition(worker, "PREPARING", spec(
                "worker_run.preparation_started", from_status="CREATED", to_status="PREPARING",
                reason_code="PLAN_PRIMARY_PREPARATION_STARTED", causation_id=uuid4(),
                data={"contextPackageVersionId": str(context.version_id)},
            ))
        with pytest.raises(ProblemError, match="RESOURCE_NOT_FOUND"):
            await begin()
    else:
        with monkeypatch.context() as audit:
            audit.setattr(SqlAuditWriter, "write", audit_unavailable)
            with pytest.raises(RuntimeError, match="fixture preparation audit unavailable"):
                await begin()
        assert await gather(begin(), begin()) == [run, run]
        with pg.connect() as connection:
            [(source, cause, envelope)] = connection.execute("""
                SELECT created.event_id,preparation.causation_id,o.envelope FROM agents.worker_run_events preparation
                JOIN agents.worker_run_events created ON created.worker_run_id=preparation.worker_run_id AND created.event_type='worker_run.created'
                JOIN audit.outbox_events o ON o.event_id=preparation.event_id
                WHERE preparation.worker_run_id=%s AND preparation.event_type='worker_run.preparation_started'
            """, (run,)).fetchall()
            assert source == cause
            contract = Path(__file__).resolve().parents[4] / "contracts/asyncapi/AI_RES_Domain_Events_AsyncAPI_v1.7.yaml"
            EventContract.from_file(contract).check(envelope)
            assert envelope["data"]["details"] == {"contextPackageVersionId": str(context.version_id)}

    class GrantPolicy:
        async def decide(self, request):
            assert request.resource_id == str(run)
            return PolicyDecision(effect=Effect.ALLOW, reason_code="fixture", policy_version="p1")

    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        prepared = await WorkerRunRepository(uow.session).get(run)
    assert prepared is not None and prepared.status == "PREPARING"
    scope = WorkerGrantScope.model_validate({
        "resources": worker_context_resources(context), "actions": ["worker_run.read_input"], "tools": [], "modelProfileId": uuid4(),
        "classification": "INTERNAL", "egressPolicy": "LOCAL", "budgetProfileVersion": "b1",
    })
    authorized = await authorize_worker_grant(GrantPolicy(), prepared, scope, expires_at=utc_now() + timedelta(minutes=2), timeout_seconds=1)
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        grant = await record_worker_grant(uow.session, authorized, correlation_id=uuid4())
    budget_scope = WorkerBudgetScope(ORG_A, PRJ_A, operation, run, grant.id, "b1")
    ledger = PostgresWorkerBudgetLedger(create_session_factory(engine), budget_scope)
    cap = Budget(max_total_tokens=5000, max_cost=Decimal("1"), currency="USD")
    gate = _prepared_gate_command(engine, operation, assignment, run, decision_body, grant, first_gate)
    if first_gate == "READY":
        overscoped = await authorize_worker_grant(
            GrantPolicy(), prepared, scope.model_copy(update={"resources": (*scope.resources, f"v1:REQUIREMENT_VERSION:{uuid4()}")}),
            expires_at=grant.expires_at, timeout_seconds=1,
        )
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            async with uow.session.begin_nested() as fixture:
                wrong_grant = await record_worker_grant(uow.session, overscoped, correlation_id=uuid4())
                await uow.session.execute(text("""
                    INSERT INTO execution.worker_run_budgets(
                        worker_run_id,organization_id,project_id,grant_id,budget_profile_version,max_total_tokens
                    ) VALUES (:run,:org,:project,:grant,'b1',5000)
                """), {"run": run, "org": ORG_A, "project": PRJ_A, "grant": wrong_grant.id})
                direct_gate = _prepared_gate_command(engine, operation, assignment, run, decision_body, wrong_grant, first_gate)
                with pytest.raises(ProblemError, match="VERSION_CONFLICT") as denied:
                    await direct_gate(session=uow.session, direct=True)
                assert denied.value.detail == "The preparing WorkerRun requires its exact grant and budget."
                await fixture.rollback()
    with pytest.raises(ProblemError, match="VERSION_CONFLICT") as early_gate:
        await gate()
    if stale_plan:
        assert early_gate.value.detail == "The WorkerRun requires a new readiness evaluation."
    elif not detached:
        assert "budget" in early_gate.value.detail.lower()
    if detached:
        with pytest.raises(BudgetNotEstablished):
            await ledger.establish(cap, waiting_plan_assignment_id=assignment)
    else:
        await gather(*(ledger.establish(cap, waiting_plan_assignment_id=assignment) for _ in range(2)))
        with pytest.raises(BudgetUnenforceable):
            await ledger.establish(replace(cap, max_total_tokens=6000), waiting_plan_assignment_id=assignment)
    with pytest.raises(BudgetNotEstablished):
        await ledger.reserve(budget_scope.key, tokens=1, cost=Decimal("0.01"), currency="USD")
    with pg.connect() as connection:
        assert connection.execute("""
            SELECT w.status,w.latest_readiness_evaluation_id,b.grant_id
            FROM agents.worker_runs w JOIN execution.worker_run_budgets b ON b.worker_run_id=w.id WHERE w.id=%s
        """, (run,)).fetchall() == ([] if detached else [("PREPARING", None, grant.id)])
        assert connection.execute("""
            SELECT count(*) FROM audit.audit_events WHERE object_id=%s AND action='PLAN_PRIMARY_PREPARATION_STARTED'
        """, (run,)).fetchone() == (int(not detached),)
        assert connection.execute("""
            SELECT count(*) FROM agents.worker_run_events WHERE worker_run_id=%s AND event_type='worker_run.gate_evaluation_requested'
        """, (run,)).fetchone() == (0,)
    if stale_plan:
        with pytest.raises(ProblemError, match="VERSION_CONFLICT") as funded_but_stale:
            await gate()
        assert funded_but_stale.value.detail == "The WorkerRun requires a new readiness evaluation."
        with pg.connect() as connection:
            assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", (run,)).fetchone() == (0,)
    elif not detached:
        with pytest.raises(ProblemError, match="VERSION_CONFLICT") as too_early:
            await gate(requested_at=utc_now() - timedelta(minutes=1))
        assert too_early.value.detail == "The initial Plan Worker preparation changed."
        await _assert_first_gate(pg, gate, run, operation, first_gate)
    else:
        # Isolate the history fence from the independently tested absence of a ledger.
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            async with uow.session.begin_nested() as fixture:
                await uow.session.execute(text("""
                    INSERT INTO execution.worker_run_budgets(
                        worker_run_id,organization_id,project_id,grant_id,budget_profile_version,max_total_tokens
                    ) VALUES (:run,:org,:project,:grant,'b1',5000)
                """), {"run": run, "org": ORG_A, "project": PRJ_A, "grant": grant.id})
                with pytest.raises(ProblemError, match="VERSION_CONFLICT") as changed:
                    await gate(session=uow.session)
                assert changed.value.detail == "The initial Plan Worker preparation changed."
                await fixture.rollback()


def _prepared_gate_command(engine, operation, assignment, run, decision, grant, first_gate):
    outputs = WorkerOutputContracts({("test.output", "1"): {"type": "object"}})
    fingerprint = outputs.fingerprint(OutputContractRef(WDV, "1.1", "test.output", "1"))
    assert fingerprint is not None
    digest = H.hex()
    snapshot = GateSnapshot(
        organization_id=ORG_A, project_id=PRJ_A, operation_id=operation, worker_run_id=run, definition_version_id=WDV,
        task=TaskRevision(
            task_id=UUID(decision["taskId"]), task_version=decision["taskVersion"], plan_version_id=UUID(decision["planVersionId"]),
            plan_item_id=UUID(decision["planItemId"]), plan_hash=decision["planHash"],
            context_package_version_id=UUID(decision["contextPackageVersionId"]), context_manifest_hash=decision["contextManifestHash"],
        ),
        policy_engine_version="p1", ruleset_hash=digest, grant_set_hash=grant.scope_hash, tool_registry_hash=digest,
        tool_allowlist_hash=digest, output_contract_hash=fingerprint.hex(), budget_profile_hash=digest, dependency_hash=digest,
        runtime_profile_hash=digest, manager_assessment_id=UUID(decision["decisionId"]), semantic_policy_version="mvp-1", worker_grant=grant.reference(),
    )
    checks = [
        NewCheck(code, Verdict.FAIL if first_gate == "BLOCKED" and code is CheckCode.RULES else Verdict.PASS, "INFO")
        for code in CheckCode if code is not CheckCode.SEMANTIC_ASSESSMENT
    ]
    checks = [
        replace(check, details={"verificationMethods": {f"{decision['planItemId']}:1": "MANAGER_REVIEW"}})
        if check.check_code is CheckCode.OUTPUT else check for check in checks
    ]
    async def gate(*, contracts=outputs, requested_at=None, session=None, direct=False, previous_error_id=None, recover=False):
        requested = utc_now() if requested_at is None else requested_at
        errored = first_gate == "EVALUATOR_ERROR" and not recover
        ev = replace(
            evaluation(run, number=2 if previous_error_id is not None else 1),
            task_version=snapshot.task.task_version, plan_version_id=snapshot.task.plan_version_id,
            context_package_version_id=snapshot.task.context_package_version_id, output_contract_version="1.1",
            grant_snapshot_ref=grant.snapshot_ref(), evaluation_status="EVALUATOR_ERROR" if errored else "COMPLETED",
            gate_outcome=None if errored else "READY", evaluated_at=None if errored else utc_now(),
        )
        async def submit(session):
            if direct:
                manager = await load_primary_manager_assessment(session, snapshot, required=True, operation_assignment_id=assignment)
                return await record_current_evaluation(
                    session, ev, checks, snapshot=snapshot, manager=manager, correlation_id=uuid4(), requested_at=requested,
                    preparing_plan_assignment_id=assignment,
                )
            return await record_plan_worker_dispatch(
                session, operation_assignment_id=assignment, evaluation=ev, checks=[] if errored else checks,
                snapshot=snapshot, output_contracts=contracts, lifetime=timedelta(seconds=30), authority_expires_at=grant.expires_at,
                correlation_id=uuid4(), requested_at=requested, previous_prepared_error_evaluation_id=previous_error_id,
            )

        if session is not None:
            return await submit(session)
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await submit(uow.session)

    return gate


async def _assert_first_gate(pg, gate, run, operation, first_gate):
    ready = first_gate == "READY"
    if ready:
        with pytest.raises(ProblemError, match="VERSION_CONFLICT") as late:
            await gate(contracts=WorkerOutputContracts({("test.output", "1"): {"type": "string"}}))
        assert late.value.detail == "The Worker output contract changed."
        with pg.connect() as connection:
            assert connection.execute("""
                SELECT status,latest_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s
            """, (run,)).fetchone() == ("PREPARING", None)
            assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", (run,)).fetchone() == (0,)
    attempts = await gather(gate(), gate(), return_exceptions=True)
    [(evaluation_id, dispatch)] = [attempt for attempt in attempts if isinstance(attempt, tuple)]
    assert len([attempt for attempt in attempts if isinstance(attempt, ProblemError)]) == 1
    assert (dispatch is not None) is ready
    errored = first_gate == "EVALUATOR_ERROR"
    with pg.connect() as connection:
        assert connection.execute("""
            SELECT id,evaluation_number,evaluation_status,gate_outcome FROM execution.readiness_evaluations WHERE worker_run_id=%s
        """, (run,)).fetchall() == [(evaluation_id, 1, "EVALUATOR_ERROR" if errored else "COMPLETED", None if errored else first_gate)]
        events = connection.execute("""
            SELECT e.event_id,e.causation_id,e.event_type,o.envelope
            FROM agents.worker_run_events e JOIN audit.outbox_events o ON o.event_id=e.event_id
            WHERE e.worker_run_id=%s ORDER BY e.aggregate_sequence
        """, (run,)).fetchall()
        assert connection.execute("SELECT status FROM operations.operations WHERE id=%s", (operation,)).fetchone() == (
            "RUNNING" if ready else "WAITING_FOR_DEPENDENCY",
        )
        assert connection.execute("SELECT count(*) FROM execution.readiness_dispatch_leases WHERE worker_run_id=%s", (run,)).fetchone() == (int(ready),)
    [_, preparation, requested, finished] = events
    assert requested[1:3] == (preparation[0], "worker_run.gate_evaluation_requested")
    assert finished[1:3] == (requested[0], "worker_run.gate_evaluation_completed")
    contract = Path(__file__).resolve().parents[4] / "contracts/asyncapi/AI_RES_Domain_Events_AsyncAPI_v1.7.yaml"
    validator = EventContract.from_file(contract)
    for event in (requested, finished):
        validator.check(event[3])
        assert event[3]["data"]["details"]["readinessEvaluationId"] == str(evaluation_id)
    if errored:
        with pytest.raises(ProblemError, match="VERSION_CONFLICT"):
            await gate(previous_error_id=uuid4(), recover=True)
        retries = await gather(*(gate(previous_error_id=evaluation_id, recover=True) for _ in range(2)), return_exceptions=True)
        [(recovered, assignment)] = [result for result in retries if isinstance(result, tuple)]
        assert assignment is not None and assignment.readiness_evaluation_id == recovered
        assert len([result for result in retries if isinstance(result, ProblemError)]) == 1
        with pg.connect() as connection:
            assert connection.execute("""
                SELECT id,evaluation_number,evaluation_status,gate_outcome FROM execution.readiness_evaluations
                WHERE worker_run_id=%s ORDER BY evaluation_number
            """, (run,)).fetchall() == [(evaluation_id, 1, "EVALUATOR_ERROR", None), (recovered, 2, "COMPLETED", "READY")]
            [(retry_requested, retry_completed)] = connection.execute("""
                SELECT request.envelope,completion.envelope
                FROM agents.worker_run_events r
                JOIN agents.worker_run_events c ON c.worker_run_id=r.worker_run_id AND c.causation_id=r.event_id
                JOIN audit.outbox_events request ON request.event_id=r.event_id
                JOIN audit.outbox_events completion ON completion.event_id=c.event_id
                WHERE r.worker_run_id=%s AND r.causation_id=%s AND r.event_type='worker_run.gate_evaluation_requested'
            """, (run, finished[0])).fetchall()
        for envelope in (retry_requested, retry_completed):
            validator.check(envelope)
            assert envelope["data"]["details"]["readinessEvaluationId"] == str(recovered)
