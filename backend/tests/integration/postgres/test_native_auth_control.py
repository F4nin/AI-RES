"""Metadata-only native authorization with the actual Platform database role."""
import hashlib
import json
from asyncio import TaskGroup, gather, get_running_loop, sleep, timeout
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from ai_res.api.platform_auth_control import register_native_auth_control
from ai_res.api.platform_v2 import create_platform_v2_app
from ai_res.application import native_auth_control, worker_input_authority
from ai_res.application.manager_intake import AuthorizedIntake, persist_manager_intake
from ai_res.application.native_auth_control import NativeAuthControl
from ai_res.application.plan_execution import prepare_plan_execution
from ai_res.application.platform_control import PlatformOperationControl
from ai_res.application.readiness_dispatch import DispatchLease
from ai_res.application.reconcile_operations import prepare_assigned_start
from ai_res.application.worker_dispatch import WorkerGrantScope, authorize_worker_grant, prepare_worker_dispatch, record_worker_grant
from ai_res.application.worker_input_authority import AuthorizedWorkerFirstInput, AuthorizedWorkerResume, WorkerInputAuthority
from ai_res.application.worker_input_policy import worker_context_resources
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.modules.context.manifest import ContextManifest
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.context.types import ContextItemKind, ContextRef, ResolvedRef
from ai_res.modules.epics.manager_interactions import ManagerMessage
from ai_res.modules.iam.platform_credentials import (
    AuthControlAction,
    AuthControlCredentialIssuer,
    AuthControlRequest,
    PlatformAction,
    PlatformCredentialIssuer,
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    PlatformRequest,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
)
from ai_res.modules.idempotency.service import IdempotencyKeyRing, IdempotencyService
from ai_res.modules.operations.cancellation import request_cancellation
from ai_res.modules.operations.execution_authority import OperationAssignments
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.readiness.repository import NewCheck
from ai_res.modules.requirements.version_metadata import RequirementVersionMetadataReader
from ai_res.modules.tasks.plan_versions import PlanItemSpec, PlanSnapshot, PlanVersionRepository
from ai_res.modules.tasks.repository import NewEpic, NewTask, TaskRepository
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.modules.worker_runs.results import WorkerResultScope, store_worker_result
from ai_res.orchestration.contracts import (
    CONTRACT_VERSION,
    MANAGER_INTAKE_WORKFLOW,
    MANAGER_TASK_QUEUE,
    PLAN_WORKFLOW_CONTRACT_VERSION,
    AssignedWorkflowInput,
    OperationRef,
    workflow_id_for,
)
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import Effect, PolicyDecision, PolicyRequest, Principal, ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import WorkerContracts

from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, WDV, engine_for, evaluation, new_operation, seed_dispatch_evidence, spec, world  # noqa: F401
from .test_worker_result_service import _OUTPUT, _OUTPUT_REF, SCHEMA, valid_result

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize(("major", "invalidation"), [
    (CONTRACT_VERSION, None),
    (PLAN_WORKFLOW_CONTRACT_VERSION, "grant"),
    (PLAN_WORKFLOW_CONTRACT_VERSION, "task"),
    (PLAN_WORKFLOW_CONTRACT_VERSION, "cancel"),
])
async def test_native_worker_schedule_checks_exact_live_authority(world, engine_for, major, invalidation, monkeypatch):  # noqa: F811
    api = create_session_factory(engine_for("ai_res_api"))
    platform = create_session_factory(engine_for("ai_res_platform_api"))
    workflow_run, correlation = uuid4(), uuid4()
    found, version, author = uuid4(), uuid4(), uuid4()
    with world.connect() as connection, connection.transaction():
        connection.execute("""
            INSERT INTO iam.users(id,organization_id,email,email_normalized,display_name)
            VALUES (%s,%s,'worker-context@example.test','worker-context@example.test','Context builder')
        """, (author, ORG_A))
        connection.execute("""
            INSERT INTO requirements.requirements(id,organization_id,project_id,display_number,last_version_number)
            VALUES (%s,%s,%s,314159,1)
        """, (found, ORG_A, PRJ_A))
        connection.execute("""
            INSERT INTO requirements.requirement_versions(id,organization_id,project_id,requirement_id,version_number,
                requirement_type,statement,author_type)
            VALUES (%s,%s,%s,%s,1,'FR','Synthetic Worker evidence.','USER')
        """, (version, ORG_A, PRJ_A, found))
    operation_input = new_operation()
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        operation, _ = await OperationRepository(uow.session).create(operation_input, spec())
        parent = await OperationAssignments(uow.session).register(
            operation.id, namespace="fixture", actions=frozenset({PlatformAction.MATERIALIZE_PLAN_TASKS}),
            contract_version=major,
        )
    assert await prepare_assigned_start(api, parent, operation_type="PLAN_EXECUTION", namespace="fixture")
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        ops = OperationRepository(uow.session)
        assert await OperationAssignments(uow.session).bind_run(UUID(parent.assignment_id), operation.id, workflow_run)
        admitted = await ops.get(operation.id)
        assert admitted is not None and admitted.status == "ACCEPTED"
        await ops.transition(admitted, "QUEUED", spec("operation.queued"), workflow_id=workflow_id_for(operation.id))
        queued = await ops.get(operation.id)
        assert queued is not None and queued.status == "QUEUED"
        await ops.transition(queued, "RUNNING", spec("operation.started"), started_at=utc_now())
        tasks = TaskRepository(uow.session)
        epic = await tasks.create_epic(NewEpic(ORG_A, PRJ_A, "Schedule fixture", "ACTIVE"))
        task = await tasks.create_task(NewTask(ORG_A, PRJ_A, operation.id, epic, "ANALYSIS", "Check", "READY", "MANAGER"))
        resource = await RequirementVersionMetadataReader(uow.session).resolve(version, ORG_A, PRJ_A)
        context = await ContextRepository(uow.session).save(ContextManifest(ORG_A, PRJ_A, (
            ResolvedRef(ContextRef(ContextItemKind.REQUIREMENT_VERSION, version), resource.object_id,
                        resource.version_number, resource.content_digest),
        )), author, package_id=None, expected_version=None)
        runs = WorkerRunRepository(uow.session)
        run, _ = await runs.create(
            NewWorkerRun(ORG_A, PRJ_A, operation.id, task.id, WDV, context.version_id, "1.1", "1.1"), spec("worker_run.created"),
        )
        await runs.transition(run, "PREPARING", spec("worker_run.preparation_started"))
        run = await runs.get(run.id)
        assert run is not None
        await runs.transition(run, "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_requested"))
        run = await runs.get(run.id)
        assert run is not None
    scope = WorkerGrantScope.model_validate({
        "actions": ["worker_run.read_input"], "resources": worker_context_resources(context), "tools": [], "modelProfileId": str(uuid4()),
        "classification": "INTERNAL", "egressPolicy": "fixture", "budgetProfileVersion": "b1",
    })
    expires_at = utc_now() + timedelta(minutes=2)

    class FixturePolicy:
        def __init__(self, effect):
            self.effect = effect

        async def decide(self, request):
            assert request.action == "worker_run.issue_grant" and request.resource_id == str(run.id)
            assert request.organization_id == str(ORG_A) and request.project_id == str(PRJ_A)
            assert request.attributes["scope"] == scope.model_dump(by_alias=True, mode="json")
            assert request.attributes["expires_at"] == expires_at.isoformat()
            return PolicyDecision(effect=self.effect, reason_code="fixture", policy_version="p1")

    with pytest.raises(ProblemError) as denied:
        await authorize_worker_grant(FixturePolicy(Effect.DENY), run, scope, expires_at=expires_at, timeout_seconds=1)
    assert denied.value.code is ErrorCode.ACCESS_DENIED
    authorized = await authorize_worker_grant(FixturePolicy(Effect.ALLOW), run, scope, expires_at=expires_at, timeout_seconds=1)
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        runs = WorkerRunRepository(uow.session)
        grant = await record_worker_grant(uow.session, authorized, correlation_id=correlation)
        assessment = replace(evaluation(run.id), output_contract_version="1.1", task_version=task.row_version,
                             context_package_version_id=context.version_id, grant_snapshot_ref=grant.snapshot_ref())
        # The native seam consumes proven readiness. Gate production is exercised in the readiness integration suite.
        evaluation_id = await seed_dispatch_evidence(
            uow.session, assessment, [NewCheck("TASK_ACTIVE", "PASS", "INFO")], output_hash=_OUTPUT.fingerprint(_OUTPUT_REF),
            expires_at=utc_now() + timedelta(seconds=12) if invalidation == "grant" else grant.expires_at,
        )
        await runs.transition(run, "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_completed"),
                              latest_readiness_evaluation_id=evaluation_id)
        lease_row = (await uow.session.execute(text("""
            SELECT id,expires_at FROM execution.readiness_dispatch_leases WHERE evaluation_id=:evaluation
        """), {"evaluation": evaluation_id})).one()
        lease = DispatchLease(lease_row.id, run.id, evaluation_id, lease_row.expires_at)
        prepare = dict(operation_assignment_id=UUID(parent.assignment_id), operation_id=operation.id, lease=lease, grant_id=grant.id)
        if major == CONTRACT_VERSION:
            with pytest.raises(ProblemError) as legacy:
                await prepare_worker_dispatch(uow.session, **prepare)
            assert legacy.value.code is ErrorCode.VERSION_CONFLICT
            # Model a previously persisted v1 candidate to check the native SQL fence independently.
            dispatch = WorkerDispatch(operation.id, run.id, uuid4(), evaluation_id, grant.id)
            await uow.session.execute(text("""
                INSERT INTO platform.worker_dispatch_assignments(id,operation_assignment_id,worker_run_id,evaluation_id,grant_id)
                VALUES (:id,:parent,:run,:evaluation,:grant)
            """), {"id": dispatch.assignment_id, "parent": UUID(parent.assignment_id), "run": run.id,
                   "evaluation": evaluation_id, "grant": grant.id})
        else:
            dispatch = await prepare_worker_dispatch(uow.session, **prepare)
            assert await prepare_worker_dispatch(uow.session, **prepare) == dispatch
            pause = await uow.session.begin_nested()
            ops = OperationRepository(uow.session)
            active_operation = await ops.get(operation.id)
            assert active_operation is not None
            await ops.transition(active_operation, "WAITING_FOR_DEPENDENCY", spec("operation.waiting_for_dependency"))
            with pytest.raises(ProblemError) as stale:
                await prepare_worker_dispatch(uow.session, **prepare)
            assert stale.value.code is ErrorCode.VERSION_CONFLICT
            await pause.rollback()
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_B, PRJ_B)
        assert await uow.session.scalar(text("SELECT count(*) FROM execution.worker_run_grants WHERE id=:id"), {"id": grant.id}) == 0
        assert await uow.session.scalar(
            text("SELECT count(*) FROM platform.worker_dispatch_assignments WHERE id=:id"), {"id": dispatch.assignment_id},
        ) == 0

    ttl = timedelta(seconds=20)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    native_key, manager_key = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    worker_key = Ed25519PrivateKey.generate()
    signer = AuthControlCredentialIssuer(native_key, limits)
    worker_signer = WorkerPlatformCredentialIssuer(worker_key, limits)
    verifier = PlatformCredentialVerifier([manager_key.public_key()], limits, auth_control_keys=[native_key.public_key()],
                                          worker_keys=[worker_key.public_key()])
    worker_factory = create_session_factory(engine_for("ai_res_worker_platform_api"))

    class InputPolicy:
        reply = PolicyDecision(effect=Effect.ALLOW, reason_code="fixture", policy_version="p1")
        failure: Exception | None = None
        stalled = False

        async def decide(self, request: PolicyRequest) -> PolicyDecision:
            assert request == PolicyRequest(
                actor_id=str(run.id), resource_id=str(run.id), action=WorkerPlatformAction.READ_INPUT, resource_type="WORKER_RUN",
                organization_id=str(ORG_A), project_id=str(PRJ_A),
                attributes={
                    "actor_type": "WORKER_RUN", "service": ServiceName.WORKER_RUNTIME, "operation_id": str(operation.id),
                    "assignment_id": str(dispatch.assignment_id), "readiness_evaluation_id": str(evaluation_id),
                    "grant_id": str(grant.id), "grant_scope_hash": grant.scope_hash, "task_id": str(task.id),
                    "definition_version_id": str(run.worker_definition_version_id), "context_package_version_id": str(run.context_package_version_id),
                },
            )
            with world.connect() as observer:
                assert observer.execute("""
                    SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()
                      AND usename='ai_res_worker_platform_api' AND xact_start IS NOT NULL
                """).fetchone() == (0,)
            if self.stalled:
                await sleep(10)
            if self.failure is not None:
                raise self.failure
            return self.reply

    policy = InputPolicy()
    authority = WorkerInputAuthority(worker_factory, verifier, policy, policy_timeout_seconds=1)
    audit = PlatformOperationControl(platform, failure_codes=frozenset())
    app = create_platform_v2_app(audit, verifier, max_body_bytes=4096, body_timeout_seconds=2)
    register_native_auth_control(app, NativeAuthControl(platform, audit), audit, verifier, max_bytes=4096, timeout_seconds=2)
    body = {
        "operationId": str(operation.id), "workerRunId": str(dispatch.worker_run_id), "assignmentId": str(dispatch.assignment_id),
        "readinessEvaluationId": str(evaluation_id), "runGrantId": str(grant.id), "workflowRunId": str(workflow_run),
        "namespace": "fixture", "activityId": f"worker-run-{dispatch.worker_run_id}", "activityType": "execute_worker_run", "taskQueue": "ai-res-workers",
    }
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
        async def check(payload, token=None, *, action=AuthControlAction.AUTHORIZE_WORKER_SCHEDULE):
            command = AuthControlRequest(action, json.dumps(payload).encode())
            token = token or signer.issue(command, ttl=ttl)
            return await client.post(command.path, content=command.body, headers={"Authorization": f"Bearer {token}"}), token

        reply, credential = await check(body)
        if major == CONTRACT_VERSION:
            assert reply.status_code == 403
            return
        assert reply.status_code == 204 and reply.headers["Cache-Control"] == "no-store", reply.text
        assert (await check(body, credential))[0].status_code == 401
        for key in ("operationId", "workerRunId", "assignmentId", "readinessEvaluationId", "runGrantId", "workflowRunId"):
            assert (await check(body | {key: str(uuid4())}))[0].status_code == 403
        assert (await check(body | {"namespace": "other"}))[0].status_code == 403
        assert (await check(body | {"activityId": f"worker-run-{uuid4()}"}))[0].status_code == 403
        assert (await check(body | {"taskQueue": "ai-res-manager"}))[0].status_code == 422
        assert (await check(body | {"activityType": "complete_manager_intake"}))[0].status_code == 422
        register = AuthControlAction.REGISTER_WORKER_ACTIVITY
        check_reply = AuthControlAction.CHECK_WORKER_ACTIVITY_REPLY
        assignment_refs = {"assignmentId", "workerRunId", "readinessEvaluationId", "runGrantId"}

        def reply_facts(issuance):
            return {key: value for key, value in issuance.items() if key not in assignment_refs}

        issued = body | {"principal": "WORKER_RUNTIME", "identity": "ai-res-worker-runtime", "scheduledEventId": 19,
                         "attempt": 1, "tokenSha256": "11" * 32}
        input_body = {key: body[key] for key in ("assignmentId", "operationId", "readinessEvaluationId", "runGrantId")}

        async def authorize_input(digest_hex, *, token=None, request_body=None, run_id=run.id, signed_assignment=dispatch.assignment_id):
            wire = json.dumps(input_body if request_body is None else request_body).encode()
            req = WorkerPlatformRequest(WorkerPlatformAction.READ_INPUT, run_id, wire)
            token = token or worker_signer.issue(req, assignment_id=signed_assignment, ttl=ttl, task_token_digest=bytes.fromhex(digest_hex))
            attempt = await authority.authorize(run_id, token, wire, method="POST", path=req.path.encode(), query=b"")
            return attempt, token

        async def denied_input(digest_hex, *, code=ErrorCode.RESOURCE_NOT_FOUND, **changes):
            with pytest.raises(ProblemError) as error:
                await authorize_input(digest_hex, **changes)
            assert error.value.code is code
            if code is ErrorCode.RESOURCE_NOT_FOUND:
                assert error.value.detail == "Worker input assignment not found."

        async def check_policy_refusals(digest_hex):
            with monkeypatch.context() as patch:
                for decision in (
                    replace(policy.reply, effect=Effect.DENY), replace(policy.reply, effect=Effect.APPROVAL_REQUIRED),
                    replace(policy.reply, policy_version="stale"),
                ):
                    patch.setattr(policy, "reply", decision)
                    await denied_input(digest_hex)
                patch.setattr(policy, "failure", ProblemError(ErrorCode.ACCESS_DENIED, "Fixture details"))
                await denied_input(digest_hex)
                patch.setattr(policy, "failure", RuntimeError("fixture outage"))
                await denied_input(digest_hex, code=ErrorCode.POLICY_ENGINE_UNAVAILABLE)
                patch.setattr(policy, "stalled", True)
                patch.setattr(authority, "_policy_timeout", 0.02)
                await denied_input(digest_hex, code=ErrorCode.POLICY_ENGINE_UNAVAILABLE)

        await denied_input(issued["tokenSha256"])
        failed = reply_facts(issued) | {"outcome": "FAILED"}
        heartbeat = reply_facts(issued) | {"outcome": "HEARTBEAT"}
        assert (await check(failed, action=check_reply))[0].status_code == 403
        assert (await check(heartbeat, action=check_reply))[0].status_code == 403
        assert (await check(issued | {"identity": "ai-res-manager-runtime"}, action=register))[0].status_code == 422
        native_start = {"requestId": str(uuid4()), "stamp": 0}
        exact_issuance = issued | {"nativeStart": native_start}
        invalid_stamp = exact_issuance | {"nativeStart": native_start | {"stamp": -1}}
        assert (await check(invalid_stamp, action=register))[0].status_code == 422
        duplicate, identical = await gather(check(exact_issuance, action=register), check(exact_issuance, action=register))
        assert duplicate[0].status_code == identical[0].status_code == 204
        for mismatch in ({"requestId": str(uuid4())}, {"stamp": 1}):
            changed = exact_issuance | {"nativeStart": native_start | mismatch}
            assert (await check(changed, action=register))[0].status_code == 403
        assert (await check(issued, action=register))[0].status_code == 204
        with world.connect() as connection:
            assert connection.execute("""
                SELECT native_start_request_id,native_start_stamp FROM platform.worker_activity_receipts WHERE token_digest=%s
            """, (bytes.fromhex(issued["tokenSha256"]),)).fetchone() == (UUID(native_start["requestId"]), 0)
        await check_policy_refusals(issued["tokenSha256"])
        attempt, used = await authorize_input(issued["tokenSha256"])
        assert isinstance(attempt, AuthorizedWorkerFirstInput)
        assert attempt.dispatch == dispatch and attempt.lease == lease
        assert (attempt.organization_id, attempt.project_id, attempt.correlation_id) == (ORG_A, PRJ_A, operation_input.correlation_id)
        assert attempt.credential_expires_at > utc_now()
        async with UnitOfWork(worker_factory) as uow:
            with pytest.raises(ProblemError) as extended:
                await authority.lock_first(uow.session, replace(attempt, credential_expires_at=attempt.credential_expires_at + ttl))
            assert extended.value.code is ErrorCode.AUTHENTICATION_REQUIRED
        with monkeypatch.context() as patch:
            patch.setattr(worker_input_authority, "utc_now", lambda: attempt.credential_expires_at + ttl)
            await denied_input(issued["tokenSha256"], code=ErrorCode.AUTHENTICATION_REQUIRED)
        await denied_input(issued["tokenSha256"], token=used, code=ErrorCode.AUTHENTICATION_REQUIRED)
        await denied_input(issued["tokenSha256"], signed_assignment=uuid4())
        await denied_input(issued["tokenSha256"], run_id=uuid4())
        for key in ("operationId", "readinessEvaluationId", "runGrantId"):
            await denied_input(issued["tokenSha256"], request_body=input_body | {key: str(uuid4())})
        await denied_input(issued["tokenSha256"], request_body=input_body | {"projectId": str(PRJ_B)}, code=ErrorCode.VALIDATION_ERROR)
        assert (await check(failed, action=check_reply))[0].status_code == 204
        assert (await check(heartbeat, action=check_reply))[0].status_code == 204
        assert (await check(failed | {"workflowRunId": str(uuid4())}, action=check_reply))[0].status_code == 403
        assert (await check(failed | {"assignmentId": str(dispatch.assignment_id)}, action=check_reply))[0].status_code == 422
        assert (await check(failed | {"workerResultId": str(uuid4())}, action=check_reply))[0].status_code == 422

        async def start_blocked_input(concurrent, writer, candidate, *, expected_error=None):
            reader_pid = get_running_loop().create_future()
            lock_input = authority.lock_first if isinstance(candidate, AuthorizedWorkerFirstInput) else authority.lock_resume

            async def lock_and_read_input():
                async with UnitOfWork(worker_factory) as uow:
                    if expected_error is ErrorCode.AUTHENTICATION_REQUIRED:
                        await uow.session.execute(text("SET LOCAL lock_timeout = '5s'"))
                    reader_pid.set_result(await uow.session.scalar(text("SELECT pg_backend_pid()")))
                    if expected_error is None:
                        return await lock_input(uow.session, candidate)
                    with pytest.raises(ProblemError) as error:
                        await lock_input(uow.session, candidate)
                    assert error.value.code is expected_error
                    return None

            writer_pid = await writer.scalar(text("SELECT pg_backend_pid()"))
            reader = concurrent.create_task(lock_and_read_input())
            waiting_pid = await reader_pid
            with world.connect() as observer:
                while not observer.execute(
                    "SELECT %s=ANY(pg_blocking_pids(%s))", (writer_pid, waiting_pid),
                ).fetchone()[0]:
                    await sleep(0.01)
            return reader

        async with UnitOfWork(worker_factory) as uow:
            assert await authority.lock_first(uow.session, attempt) == attempt
            assert await uow.session.scalar(text("SELECT NULLIF(current_setting('app.revalidated_worker_dispatch_lease', true), '')")) is None
        for mismatch in (replace(lease, id=uuid4()), replace(lease, evaluation_id=uuid4())):
            async with UnitOfWork(worker_factory) as uow:
                with pytest.raises(ProblemError) as wrong_lease:
                    await authority.lock_first(uow.session, replace(attempt, lease=mismatch))
                assert wrong_lease.value.code is ErrorCode.RESOURCE_NOT_FOUND
        with pytest.raises(ProblemError) as first_snapshot:
            async with UnitOfWork(worker_factory) as uow:
                await uow.session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
                await authority.lock_first(uow.session, attempt)
        assert first_snapshot.value.code is ErrorCode.DEPENDENCY_UNAVAILABLE
        if invalidation == "task":
            async with timeout(10), TaskGroup() as concurrent, UnitOfWork(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                await uow.session.execute(text("UPDATE requirements.requirements SET status='ARCHIVED',row_version=row_version+1 WHERE id=:resource"),
                                          {"resource": found})
                await start_blocked_input(concurrent, uow.session, attempt, expected_error=ErrorCode.RESOURCE_NOT_FOUND)
            with world.connect() as connection:
                connection.execute("UPDATE requirements.requirements SET status='ACTIVE',row_version=row_version+1 WHERE id=%s", (found,))
            async with timeout(10), TaskGroup() as concurrent, UnitOfWork(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                await uow.session.execute(text("SELECT id FROM agents.worker_runs WHERE id=:run FOR NO KEY UPDATE"), {"run": run.id})
                short = replace(attempt, credential_expires_at=utc_now() + timedelta(seconds=3))
                await start_blocked_input(concurrent, uow.session, short, expected_error=ErrorCode.AUTHENTICATION_REQUIRED)
                await sleep(max((short.credential_expires_at - utc_now()).total_seconds(), 0) + 0.02)

        retry = issued | {"attempt": 2, "tokenSha256": "22" * 32}
        assert (await check(retry | {"scheduledEventId": 20}, action=register))[0].status_code == 403
        async with timeout(10), TaskGroup() as concurrent, UnitOfWork(platform) as uow:
            assert await uow.session.scalar(text("""
                SELECT platform.register_worker_activity(
                    :assignment,:operation,:workflow_run,:run,:evaluation,:grant,'fixture',:activity,:digest,19,2
                )
            """), {
                "assignment": dispatch.assignment_id, "operation": operation.id, "workflow_run": workflow_run,
                "run": run.id, "evaluation": evaluation_id, "grant": grant.id, "activity": retry["activityId"],
                "digest": bytes.fromhex(retry["tokenSha256"]),
            }) is True
            await start_blocked_input(concurrent, uow.session, attempt, expected_error=ErrorCode.RESOURCE_NOT_FOUND)
        # A legacy receipt remains valid for ordinary retries, but a
        # subsequent request cannot attach native start metadata to it.
        assert (await check(retry | {"nativeStart": {"requestId": str(uuid4()), "stamp": 0}}, action=register))[0].status_code == 403
        conflicting = retry | {"tokenSha256": "33" * 32}
        retries = await gather(check(retry, action=register), check(conflicting, action=register))
        assert [reply.status_code for reply, _ in retries] == [204, 403]
        await denied_input(issued["tokenSha256"])
        attempt, _ = await authorize_input(retry["tokenSha256"])
        assert attempt.proof.token_digest == bytes.fromhex(retry["tokenSha256"])
        assert (await check(failed, action=check_reply))[0].status_code == 403
        assert (await check(heartbeat, action=check_reply))[0].status_code == 403
        completed = reply_facts(retry) | {"outcome": "COMPLETED", "workerResultId": str(uuid4())}
        assert (await check(completed, action=check_reply))[0].status_code == 403
        async with UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            runs = WorkerRunRepository(uow.session)
            waiting = await runs.get(run.id)
            assert waiting is not None
            await uow.session.execute(text("SELECT set_config('app.revalidated_worker_dispatch_lease', :lease, true)"),
                                      {"lease": str(lease.id)})
            with pytest.raises(DBAPIError, match="current Worker Activity issuance"):
                async with uow.session.begin_nested():
                    await runs.start(waiting, evaluation_id, spec("worker_run.started"))
            bind_attempt = text("""
                SELECT set_config('app.worker_start_assignment', :assignment, true),
                       set_config('app.worker_start_token_digest', :digest, true)
            """)
            await uow.session.execute(bind_attempt, {"assignment": str(dispatch.assignment_id), "digest": issued["tokenSha256"]})
            with pytest.raises(DBAPIError, match="current Worker Activity issuance"):
                async with uow.session.begin_nested():
                    await runs.start(waiting, evaluation_id, spec("worker_run.started"))
            await uow.session.execute(bind_attempt, {"assignment": str(dispatch.assignment_id), "digest": retry["tokenSha256"]})
            with pytest.raises(DBAPIError, match="current Worker Activity issuance"):
                async with uow.session.begin_nested():
                    await uow.session.execute(text("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=:id"),
                                              {"id": grant.id})
                    await runs.start(waiting, evaluation_id, spec("worker_run.started"))
            await runs.start(waiting, evaluation_id, spec("worker_run.started"))
            started = await runs.get(run.id)
            assert started is not None
            await runs.transition(started, "RUNNING", spec("worker_run.resumed"))
        resumed, _ = await authorize_input(retry["tokenSha256"])
        assert isinstance(resumed, AuthorizedWorkerResume)
        assert resumed.dispatch == dispatch and resumed.existing_result_id is None
        await check_policy_refusals(retry["tokenSha256"])
        async with UnitOfWork(worker_factory) as uow:
            with pytest.raises(ProblemError) as already_started:
                await authority.lock_first(uow.session, attempt)
            assert already_started.value.code is ErrorCode.RESOURCE_NOT_FOUND
        async with UnitOfWork(worker_factory) as uow:
            stale_policy = replace(resumed.policy, facts=replace(resumed.policy.facts, policy_version="stale"))
            with pytest.raises(ProblemError) as wrong_policy:
                await authority.lock_resume(uow.session, replace(resumed, policy=stale_policy))
            assert wrong_policy.value.code is ErrorCode.RESOURCE_NOT_FOUND
        async with UnitOfWork(worker_factory) as uow:
            with pytest.raises(ProblemError) as extended:
                await authority.lock_resume(uow.session, replace(resumed, credential_expires_at=resumed.credential_expires_at + ttl))
            assert extended.value.code is ErrorCode.AUTHENTICATION_REQUIRED
        await denied_input(issued["tokenSha256"])

        async with timeout(10), TaskGroup() as concurrent, UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            runs = WorkerRunRepository(uow.session)
            running = await runs.get(run.id)
            assert running is not None
            result = await store_worker_result(
                uow.session, WorkerContracts.from_file(SCHEMA), running, valid_result(running, findings=[]), output_contracts=_OUTPUT,
                admitted_scope=WorkerResultScope(worker_run_id=run.id, readiness_evaluation_id=evaluation_id),
            )
            reader = await start_blocked_input(concurrent, uow.session, resumed)
        # The writer commits on UoW exit before TaskGroup waits for the reader.
        final = reader.result()
        assert final.existing_result_id == result
        assert (await check(retry, action=register))[0].status_code == 204
        redelivered = retry | {"attempt": 3, "tokenSha256": "44" * 32}
        async with timeout(10), TaskGroup() as concurrent, UnitOfWork(platform) as uow:
            assert await uow.session.scalar(text("""
                SELECT platform.register_worker_activity(
                    :assignment,:operation,:workflow_run,:run,:evaluation,:grant,'fixture',:activity,:digest,19,3
                )
            """), {
                "assignment": dispatch.assignment_id, "operation": operation.id, "workflow_run": workflow_run,
                "run": run.id, "evaluation": evaluation_id, "grant": grant.id, "activity": redelivered["activityId"],
                "digest": bytes.fromhex(redelivered["tokenSha256"]),
            }) is True
            await start_blocked_input(concurrent, uow.session, resumed, expected_error=ErrorCode.RESOURCE_NOT_FOUND)
        assert (await check(redelivered, action=register))[0].status_code == 204
        await denied_input(retry["tokenSha256"])
        recovered, _ = await authorize_input(redelivered["tokenSha256"])
        assert isinstance(recovered, AuthorizedWorkerResume)
        assert recovered.existing_result_id == result
        async with UnitOfWork(worker_factory) as uow:
            with pytest.raises(ProblemError) as superseded:
                await authority.lock_resume(uow.session, resumed)
            assert superseded.value.code is ErrorCode.RESOURCE_NOT_FOUND
        async with UnitOfWork(worker_factory) as uow:
            with pytest.raises(ProblemError) as expired:
                await authority.lock_resume(uow.session, replace(recovered, credential_expires_at=utc_now() - ttl))
            assert expired.value.code is ErrorCode.AUTHENTICATION_REQUIRED
        with pytest.raises(ProblemError) as snapshot_isolation:
            async with UnitOfWork(worker_factory) as uow:
                await uow.session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
                await authority.lock_resume(uow.session, recovered)
        assert snapshot_isolation.value.code is ErrorCode.DEPENDENCY_UNAVAILABLE
        if invalidation == "task":
            async with timeout(10), TaskGroup() as concurrent, UnitOfWork(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                await uow.session.execute(text("SELECT id FROM agents.worker_runs WHERE id=:run FOR NO KEY UPDATE"), {"run": run.id})
                short = replace(recovered, credential_expires_at=utc_now() + timedelta(seconds=3))
                await start_blocked_input(concurrent, uow.session, short, expected_error=ErrorCode.AUTHENTICATION_REQUIRED)
                await sleep(max((short.credential_expires_at - utc_now()).total_seconds(), 0) + 0.02)
        assert (await check(completed | {"workerResultId": str(result)}, action=check_reply))[0].status_code == 403
        completed = reply_facts(redelivered) | {"outcome": "COMPLETED", "workerResultId": str(uuid4())}
        assert (await check(completed, action=check_reply))[0].status_code == 403
        completed["workerResultId"] = str(result)
        assert (await check(completed, action=check_reply))[0].status_code == 204
        active_heartbeat = reply_facts(redelivered) | {"outcome": "HEARTBEAT"}
        assert (await check(active_heartbeat, action=check_reply))[0].status_code == 204
        if invalidation in {"task", "cancel"}:
            async with UnitOfWork(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                if invalidation == "task":
                    await TaskRepository(uow.session).update_task(task.id, task.row_version, status="IN_PROGRESS")
                else:
                    operations = OperationRepository(uow.session)
                    active = await operations.get(operation.id)
                    assert active is not None
                    await operations.transition(active, "CANCEL_REQUESTED", spec("operation.cancel_requested"), cancel_requested_at=utc_now())
            await denied_input(redelivered["tokenSha256"])
            async with UnitOfWork(worker_factory) as uow:
                with pytest.raises(ProblemError) as invalidated:
                    await authority.lock_resume(uow.session, recovered)
                assert invalidated.value.code is ErrorCode.RESOURCE_NOT_FOUND
            return
        with world.connect() as connection:
            remaining = connection.execute("SELECT extract(epoch FROM %s::timestamptz - clock_timestamp())", (lease.expires_at,)).fetchone()[0]
        await sleep(max(float(remaining), 0) + 0.05)
        with world.connect() as connection:
            assert connection.execute("SELECT clock_timestamp()>=%s", (lease.expires_at,)).fetchone() == (True,)
        expired_lease_retry, _ = await authorize_input(redelivered["tokenSha256"])
        assert isinstance(expired_lease_retry, AuthorizedWorkerResume) and expired_lease_retry.existing_result_id == result
        async with timeout(10), TaskGroup() as concurrent, UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await uow.session.execute(text("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=:id"), {"id": grant.id})
            await start_blocked_input(concurrent, uow.session, expired_lease_retry, expected_error=ErrorCode.RESOURCE_NOT_FOUND)
        async with UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            with pytest.raises(ProblemError) as stale:
                await prepare_worker_dispatch(
                    uow.session, operation_assignment_id=UUID(parent.assignment_id), operation_id=operation.id, lease=lease, grant_id=grant.id,
                )
            assert stale.value.code is ErrorCode.VERSION_CONFLICT
        assert (await check(body))[0].status_code == 403
        assert (await check(redelivered | {"attempt": 4, "tokenSha256": "55" * 32}, action=register))[0].status_code == 403
        assert (await check(completed, action=check_reply))[0].status_code == 204
        assert (await check(active_heartbeat, action=check_reply))[0].status_code == 403
        await denied_input(redelivered["tokenSha256"])
        async with UnitOfWork(worker_factory) as uow:
            with pytest.raises(ProblemError) as revoked:
                await authority.lock_resume(uow.session, recovered)
            assert revoked.value.code is ErrorCode.RESOURCE_NOT_FOUND
        assert (await check(reply_facts(redelivered) | {"outcome": "CANCELLED"}, action=check_reply))[0].status_code == 204


async def test_native_authorization_checks_intent_and_issues_only_exact_bound_receipts(world, engine_for, monkeypatch):  # noqa: F811
    actor = uuid4()
    with world.connect() as connection:
        connection.execute(
            "INSERT INTO iam.users(id,organization_id,email,email_normalized,display_name) VALUES (%s,%s,'a@example.test','a@example.test','Analyst')",
            [actor, ORG_A],
        )
    api = create_session_factory(engine_for("ai_res_api"))
    platform = create_session_factory(engine_for("ai_res_platform_api"))
    ttl = timedelta(seconds=20)
    idem = IdempotencyService(IdempotencyKeyRing("fixture", {"fixture": b"e" * 32}), timedelta(minutes=5))
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        epic = await TaskRepository(uow.session).create_epic(NewEpic(ORG_A, PRJ_A, "Native auth fixture", "ACTIVE"))
        scope = AuthorizedIntake(ORG_A, PRJ_A, epic, actor, uuid4())
        operation = await persist_manager_intake(
            uow.session, idem, scope, ManagerMessage("Synthetic request"),
            idempotency_key="native-auth-fixture", dispatch_namespace="fixture",
        )
        assignment, input_digest = (await uow.session.execute(text(
            "SELECT id,input_digest FROM platform.operation_execution_assignments WHERE operation_id=:operation",
        ), {"operation": operation})).one()

    run = uuid4()
    limits = PlatformCredentialLimits(ttl, timedelta(seconds=1), 4096, 2048)
    native_key, manager_key = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    signing = AuthControlCredentialIssuer(native_key, limits)
    manager = PlatformCredentialIssuer(manager_key, limits)
    verifier = PlatformCredentialVerifier([manager_key.public_key()], limits, auth_control_keys=[native_key.public_key()])
    audit = PlatformOperationControl(platform, failure_codes=frozenset())
    app = create_platform_v2_app(audit, verifier, max_body_bytes=4096, body_timeout_seconds=2)
    register_native_auth_control(app, NativeAuthControl(platform, audit), audit, verifier, max_bytes=4096, timeout_seconds=2)
    start = {
        "caller": "OUTBOX_DISPATCHER", "assignmentId": str(assignment), "workflowId": workflow_id_for(operation),
        "workflowType": MANAGER_INTAKE_WORKFLOW, "namespace": "fixture", "taskQueue": MANAGER_TASK_QUEUE,
        "workflowContractVersion": 1, "inputSha256": bytes(input_digest).hex(),
    }
    task = {
        "tokenSha256": hashlib.sha256(b"synthetic task").hexdigest(), "principal": "MANAGER_RUNTIME", "namespace": "fixture",
        "queue": MANAGER_TASK_QUEUE, "taskKind": "WORKFLOW", "operationId": str(operation), "workflowRunId": str(run),
    }
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
        async def post(action, value, *, credential=None):
            body = json.dumps(value).encode()
            request = AuthControlRequest(action, body)
            minted = credential or signing.issue(request, ttl=ttl)
            response = await client.post(request.path, content=body, headers={"Authorization": f"Bearer {minted}"})
            return response, minted

        authorize = AuthControlAction.AUTHORIZE_START
        assert (await post(authorize, start))[0].status_code == 403
        dispatch = AssignedWorkflowInput(CONTRACT_VERSION, OperationRef(str(operation), str(ORG_A), str(PRJ_A)), str(assignment))
        assert await prepare_assigned_start(api, dispatch, operation_type="MANAGER_MESSAGE", namespace="fixture")
        authorize_reply, token = await post(authorize, start)
        assert authorize_reply.status_code == 204 and authorize_reply.content == b"", authorize_reply.text
        assert (await post(authorize, start, credential=token))[0].status_code == 401
        assert (await post(authorize, start | {"inputSha256": "00" * 32}))[0].status_code == 403
        assert (await post(authorize, start | {"workflowType": "PlanExecutionWorkflow"}))[0].status_code == 403

        manager_request = PlatformRequest(PlatformAction.ACKNOWLEDGE_START, operation, b"{}")
        manager_credential = manager.issue(manager_request, assignment_id=UUID(str(assignment)), ttl=ttl)
        assert (await post(authorize, start, credential=manager_credential))[0].status_code == 401

        describe = AuthControlAction.AUTHORIZE_RECONCILIATION_DESCRIBE
        status_only = AuthControlAction("authorize-bound-status")
        observed = {"operationId": str(operation), "workflowRunId": str(run), "namespace": "fixture"}
        assert (await post(describe, observed))[0].status_code == 403
        assert (await post(status_only, observed))[0].status_code == 403
        assert (await post(describe, observed, credential=manager_credential))[0].status_code == 401
        register, check = AuthControlAction.REGISTER_TASK, AuthControlAction.CHECK_TASK
        assert (await post(register, task))[0].status_code == 403
        async with UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            assert await OperationAssignments(uow.session).bind_run(UUID(str(assignment)), operation, run)
        replied, describe_token = await post(describe, observed)
        assert replied.status_code == 204 and replied.content == b""
        assert replied.headers["Cache-Control"] == "no-store"
        assert (await post(describe, observed, credential=describe_token))[0].status_code == 401
        assert (await post(status_only, observed, credential=describe_token))[0].status_code == 401
        for changed in ({"operationId": str(uuid4())}, {"workflowRunId": str(uuid4())}, {"namespace": "elsewhere"}):
            assert (await post(describe, observed | changed))[0].status_code == 403
        revoked_run = uuid4()
        async with UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            revoked_operation = await persist_manager_intake(
                uow.session, idem, scope, ManagerMessage("Synthetic revoked request"),
                idempotency_key="native-auth-revoked-fixture", dispatch_namespace="fixture",
            )
            revoked_assignment = (await uow.session.execute(text(
                "SELECT id FROM platform.operation_execution_assignments WHERE operation_id=:operation",
            ), {"operation": revoked_operation})).scalar_one()
            assert await OperationAssignments(uow.session).bind_run(revoked_assignment, revoked_operation, revoked_run)
        revoked_observation = observed | {"operationId": str(revoked_operation), "workflowRunId": str(revoked_run)}
        assert (await post(describe, revoked_observation))[0].status_code == 204
        async with UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await uow.session.execute(text("""
                UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=:assignment
            """), {"assignment": revoked_assignment})
        assert (await post(describe, revoked_observation))[0].status_code == 403
        assert (await post(status_only, revoked_observation))[0].status_code == 403
        assert (await post(authorize, start))[0].status_code == 403
        assert (await post(check, task))[0].status_code == 403
        registered, _ = await post(register, task)
        assert registered.status_code == 204, registered.text
        fresh_receipt = task | {"tokenSha256": "7f" * 32}
        expiry_clock = iter((utc_now(), utc_now() + 2 * ttl))
        with monkeypatch.context() as clock:
            clock.setattr(native_auth_control, "utc_now", lambda: next(expiry_clock))
            assert (await post(register, fresh_receipt))[0].status_code == 401
        assert (await post(check, fresh_receipt))[0].status_code == 403
        assert (await post(register, task))[0].status_code == 204
        assert (await post(check, task))[0].status_code == 204
        scoped, _ = await post(AuthControlAction.WORKFLOW_TASK_CONTEXT, task)
        assert scoped.status_code == 200
        assert scoped.json() == {
            "assignmentId": str(assignment), "workflowType": MANAGER_INTAKE_WORKFLOW, "workflowContractVersion": 1,
            "inputSha256": bytes(input_digest).hex(), "operationStatus": "ACCEPTED",
        }
        assert (await post(AuthControlAction.WORKFLOW_TASK_CONTEXT, task | {"tokenSha256": "00" * 32}))[0].status_code == 403
        assert (await post(check, task | {"taskKind": "ACTIVITY"}))[0].status_code == 403
        assert (await post(check, task | {"workflowRunId": str(uuid4())}))[0].status_code == 403
        ack = PlatformRequest(PlatformAction.ACKNOWLEDGE_START, operation, json.dumps({
            "workflowId": workflow_id_for(operation), "workflowRunId": str(run),
        }).encode())
        credential = manager.issue(ack, assignment_id=UUID(str(assignment)), ttl=ttl)
        assert (await client.post(ack.path, content=ack.body, headers={"Authorization": f"Bearer {credential}"})).status_code == 200
        assert (await post(describe, observed))[0].status_code == 403
        status_reply, status_token = await post(status_only, observed)
        assert status_reply.status_code == 204 and status_reply.content == b""
        assert status_reply.headers["Cache-Control"] == "no-store"
        assert (await post(status_only, observed, credential=status_token))[0].status_code == 401
        with world.connect() as connection:
            query = "SELECT count(*) FROM platform.platform_auth_events WHERE reason='EXPIRED_OR_REPLAY' AND action IS NULL"
            before_expiry = connection.execute(query).fetchone()[0]
        with monkeypatch.context() as clock:
            clock.setattr(native_auth_control, "utc_now", lambda: utc_now() + ttl)
            assert (await post(status_only, observed))[0].status_code == 401
        with world.connect() as connection:
            assert connection.execute(query).fetchone()[0] == before_expiry + 1
        for changed in ({"operationId": str(uuid4())}, {"workflowRunId": str(uuid4())}, {"namespace": "elsewhere"}):
            assert (await post(status_only, observed | changed))[0].status_code == 403
        plan_run = uuid4()
        item = PlanItemSpec(id=uuid4(), title="Fixture", task_type="ANALYSIS")
        async with UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            plans = PlanVersionRepository(uow.session)
            plan_version, digest = await plans.propose(
                ORG_A, PRJ_A, epic, PlanSnapshot(goal="Fixture", items=(item,), entries=(item.id,)),
            )
            approver = Principal(user_id=str(actor), session_id=str(uuid4()), mfa_verified=True, expires_at=utc_now() + ttl)
            policy = PolicyDecision(effect=Effect.ALLOW, reason_code="fixture", policy_version="fixture")
            decision = await plans.decide(ORG_A, PRJ_A, plan_version, digest, approver, policy, decision="APPROVE",
                                          approved=frozenset({item.id}), comment=None)
            plan = await prepare_plan_execution(uow.session, ORG_A, PRJ_A, plan_version, decision, uuid4(), dispatch_namespace="fixture")
            plan_assignment = (await uow.session.execute(text(
                "SELECT id FROM platform.operation_execution_assignments WHERE operation_id=:operation",
            ), {"operation": plan})).scalar_one()
            assert await OperationAssignments(uow.session).bind_run(plan_assignment, plan, plan_run)
        plan_observed = observed | {"operationId": str(plan), "workflowRunId": str(plan_run)}
        assert (await post(describe, plan_observed))[0].status_code == 403
        assert (await post(status_only, plan_observed))[0].status_code == 204
        assert (await post(status_only, plan_observed | {"workflowRunId": str(run)}))[0].status_code == 403
        plan_ack = PlatformRequest(PlatformAction.ACKNOWLEDGE_START, plan, json.dumps({
            "workflowId": workflow_id_for(plan), "workflowRunId": str(plan_run),
        }).encode())
        plan_token = manager.issue(plan_ack, assignment_id=plan_assignment, ttl=ttl)
        assert (await client.post(plan_ack.path, content=plan_ack.body, headers={"Authorization": f"Bearer {plan_token}"})).status_code == 200
        assert (await post(status_only, plan_observed))[0].status_code == 204
        cancel = AuthControlAction.AUTHORIZE_BOUND_CANCEL
        intent = plan_observed | {"assignmentId": str(plan_assignment)}
        assert (await post(cancel, intent))[0].status_code == 403
        async with UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await request_cancellation(uow.session, plan, actor_id=actor, correlation_id=uuid4())
        replied, cancel_token = await post(cancel, intent)
        assert replied.status_code == 204 and replied.content == b""
        assert replied.headers["Cache-Control"] == "no-store"
        assert (await post(cancel, intent, credential=cancel_token))[0].status_code == 401
        assert (await post(cancel, intent, credential=manager_credential))[0].status_code == 401
        for changed in ({"assignmentId": str(assignment)}, {"operationId": str(operation)},
                        {"workflowRunId": str(run)}, {"namespace": "elsewhere"}):
            assert (await post(cancel, intent | changed))[0].status_code == 403
        async with UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await uow.session.execute(text("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=:id"),
                                      {"id": plan_assignment})
        assert (await post(cancel, intent))[0].status_code == 403
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM platform.task_issuance_receipts").fetchone() == (1,)
        assert connection.execute(
            "SELECT action, COUNT(DISTINCT correlation_id) FROM platform.platform_auth_events WHERE reason='AUTHORIZED' GROUP BY action ORDER BY action",
        ).fetchall() == [
            ("AUTHORIZE_BOUND_CANCEL", 1), ("AUTHORIZE_BOUND_STATUS", 3), ("AUTHORIZE_RECONCILIATION_DESCRIBE", 2), ("AUTHORIZE_START", 1),
            ("CHECK_TASK", 2), ("REGISTER_TASK", 2),
        ]
        assert connection.execute("SELECT status FROM operations.operations WHERE id=%s", [operation]).fetchone() == ("RUNNING",)
