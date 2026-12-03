"""Checkpoint actions use an exact live Worker attempt and explicit grant."""

import json
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import text

from ai_res.application.readiness_dispatch import DispatchLease
from ai_res.application.reconcile_operations import prepare_assigned_start
from ai_res.application.worker_dispatch import AuthorizedWorkerGrant, WorkerGrantScope, prepare_worker_dispatch, record_worker_grant
from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_policy import WorkerInputPolicy, worker_context_resources
from ai_res.application.worker_reviews import schedule_worker_review
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.modules.context.manifest import ContextManifest
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.context.types import ContextItemKind, ContextRef, ResolvedRef
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.envelope import DOMAIN_DESTINATION, EventRef
from ai_res.modules.iam.platform_credentials import (
    PlatformAction,
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
)
from ai_res.modules.operations.execution_authority import OperationAssignments
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.readiness.repository import NewCheck
from ai_res.modules.requirements.version_metadata import RequirementVersionMetadataReader
from ai_res.modules.tasks.repository import NewEpic, NewTask, TaskRepository
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.orchestration.contracts import EXECUTION_ASSIGNMENT_REF, PLAN_WORKFLOW_CONTRACT_VERSION, START_DESTINATION, workflow_id_for
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import Effect, PolicyRequest
from ai_res.platform.problems import ErrorCode, ProblemError

from .test_repositories import ORG_A, PRJ_A, WDV, engine_for, evaluation, new_operation, seed_dispatch_evidence, spec, world  # noqa: F401

pytestmark = pytest.mark.postgres

_READ = WorkerPlatformAction.CHECKPOINT_READ
_LIST = WorkerPlatformAction.CHECKPOINT_LIST
_WRITE = WorkerPlatformAction.CHECKPOINT_WRITE
_PENDING = WorkerPlatformAction.CHECKPOINT_PENDING_WRITES


async def _assigned_worker(
    database, api, denied_action, *, additional_actions=(), output_hash=None, include_evidence=True,
    definition_version_id=WDV, qa_source: tuple[UUID, UUID] | None = None, forged_context_object=False,
    existing_epic_id: UUID | None = None, namespace: str = "fixture", native_source=None,
):
    item_id, version_id, author, workflow_run = uuid4(), uuid4(), uuid4(), uuid4()
    qa_source_run_id, qa_source_result_id = qa_source or (None, None)
    with database.connect() as connection, connection.transaction():
        connection.execute("""
            INSERT INTO iam.users(id,organization_id,email,email_normalized,display_name)
            VALUES (%s,%s,'checkpoints@example.test','checkpoints@example.test','Checkpoint fixture')
        """, (author, ORG_A))
        connection.execute("""
            INSERT INTO requirements.requirements(id,organization_id,project_id,display_number,last_version_number)
            VALUES (%s,%s,%s,2718,1)
        """, (item_id, ORG_A, PRJ_A))
        connection.execute("""
            INSERT INTO requirements.requirement_versions(
                id,organization_id,project_id,requirement_id,version_number,requirement_type,statement,author_type
            ) VALUES (%s,%s,%s,%s,1,'FR','Checkpoint fixture','USER')
        """, (version_id, ORG_A, PRJ_A, item_id))
    operation_spec = new_operation()
    parent_id = uuid4()
    accepted = spec()
    actions = {PlatformAction.MATERIALIZE_PLAN_TASKS}
    if native_source is not None:
        accepted = EventSpec(
            "operation.accepted", 1, "SYSTEM", operation_spec.correlation_id, (DOMAIN_DESTINATION, START_DESTINATION),
            refs=(EventRef(EXECUTION_ASSIGNMENT_REF, parent_id),), dispatch_namespace=namespace,
            data={"operationType": "PLAN_EXECUTION"},
        )
        actions.update({PlatformAction.ACKNOWLEDGE_START, PlatformAction.READ_WORKER_DISPATCH})
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        operation, _ = await OperationRepository(uow.session).create(operation_spec, accepted)
        parent = await OperationAssignments(uow.session).register(
            operation.id, assignment_id=parent_id, namespace=namespace, actions=frozenset(actions),
            contract_version=PLAN_WORKFLOW_CONTRACT_VERSION,
        )
    if native_source is None:
        assert await prepare_assigned_start(api, parent, operation_type="PLAN_EXECUTION", namespace=namespace)
    else:
        workflow_run = await native_source.start(operation.id)
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        if native_source is None:
            assert await OperationAssignments(uow.session).bind_run(parent_id, operation.id, workflow_run)
        operations = OperationRepository(uow.session)
        await operations.transition(operation, "QUEUED", spec("operation.queued"), workflow_id=workflow_id_for(operation.id))
        queued = await operations.get(operation.id)
        assert queued is not None
        await operations.transition(queued, "RUNNING", spec("operation.started"), started_at=utc_now())
        tasks = TaskRepository(uow.session)
        epic = existing_epic_id or await tasks.create_epic(NewEpic(ORG_A, PRJ_A, "Checkpoint fixture", "ACTIVE"))
        task = await tasks.create_task(NewTask(ORG_A, PRJ_A, operation.id, epic, "ANALYSIS", "Checkpoint", "READY", "MANAGER"))
        metadata = await RequirementVersionMetadataReader(uow.session).resolve(version_id, ORG_A, PRJ_A)
        context = await ContextRepository(uow.session).save(ContextManifest(ORG_A, PRJ_A, (
            ResolvedRef(ContextRef(ContextItemKind.REQUIREMENT_VERSION, version_id), uuid4() if forged_context_object else metadata.object_id,
                        metadata.version_number, metadata.content_digest),
        )), author, package_id=None, expected_version=None)
        runs = WorkerRunRepository(uow.session)
        run, _ = await runs.create(NewWorkerRun(
            ORG_A, PRJ_A, operation.id, task.id, definition_version_id, context.version_id, "1.1", "1.1",
            derived_from_worker_run_id=qa_source_run_id, derivation_reason="INDEPENDENT_REVIEW" if qa_source else None,
        ), spec("worker_run.created"))
        if qa_source_result_id is not None:
            await schedule_worker_review(uow.session, source_result_id=qa_source_result_id, reviewer_run_id=run.id, correlation_id=uuid4())
        await runs.transition(run, "PREPARING", spec("worker_run.preparation_started"))
        preparing = await runs.get(run.id)
        assert preparing is not None
        await runs.transition(preparing, "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_requested"))
        waiting = await runs.get(run.id)
        assert waiting is not None
        scope = WorkerGrantScope.model_validate({
            "actions": [WorkerPlatformAction.READ_INPUT.value,
                        *(action.value for action in (_READ, _LIST, _WRITE, _PENDING, *additional_actions) if action is not denied_action)],
            "resources": worker_context_resources(context) if include_evidence else worker_context_resources(context)[:1],
            "tools": [], "modelProfileId": str(uuid4()),
            "classification": "INTERNAL", "egressPolicy": "fixture", "budgetProfileVersion": "b1",
        })
        expires_at = utc_now() + timedelta(minutes=2)
        grant = await record_worker_grant(uow.session, AuthorizedWorkerGrant(
            waiting, "p1", canonical_json(scope.model_dump(by_alias=True, mode="json")), expires_at,
        ), correlation_id=uuid4())
        gate = await seed_dispatch_evidence(uow.session, replace(
            evaluation(run.id), output_contract_version="1.1", task_version=task.row_version,
            worker_definition_version_id=definition_version_id, context_package_version_id=context.version_id,
            grant_snapshot_ref=grant.snapshot_ref(),
        ), [NewCheck("TASK_ACTIVE", "PASS", "INFO")], expires_at=expires_at, **({"output_hash": output_hash} if output_hash is not None else {}))
        await runs.transition(waiting, "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_completed"), latest_readiness_evaluation_id=gate)
        lease_id = await uow.session.scalar(text("SELECT id FROM execution.readiness_dispatch_leases WHERE evaluation_id=:id"), {"id": gate})
        dispatch = await prepare_worker_dispatch(
            uow.session, operation_assignment_id=parent_id, operation_id=operation.id,
            lease=DispatchLease(lease_id, run.id, gate, expires_at), grant_id=grant.id,
        )
    return dispatch, workflow_run, lease_id


@pytest.mark.parametrize("denied_action", [_READ, _PENDING])
async def test_checkpoint_authority_binds_action_command_and_latest_attempt(world, engine_for, denied_action):  # noqa: F811
    api = create_session_factory(engine_for("ai_res_api"))
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    dispatch, workflow_run, lease_id = await _assigned_worker(world, api, denied_action)
    policy = WorkerInputPolicy(api, policy_version="p1")
    observed: list[PolicyRequest] = []

    class RecordingPolicy:
        async def decide(self, request: PolicyRequest):
            observed.append(request)
            return await policy.decide(request)

    ttl = timedelta(seconds=30)
    key = Ed25519PrivateKey.generate()
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = WorkerPlatformCredentialIssuer(key, limits)
    authority = WorkerInputAuthority(
        worker, PlatformCredentialVerifier([], limits, worker_keys=[key.public_key()]), RecordingPolicy(), policy_timeout_seconds=1,
    )
    raw = {
        "assignmentId": str(dispatch.assignment_id), "operationId": str(dispatch.operation_id),
        "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
    }
    command = {
        _READ: {"checkpointId": "first"},
        _LIST: {"limit": 1},
        _WRITE: {"checkpoint": {"state": {"id": "first"}, "metadata": {}}, "newVersions": {}, "idempotencyKey": "fixture"},
        _PENDING: {"checkpointId": "first", "taskId": "task", "writes": [{"channel": "result", "encoding": "json", "value": 1}],
                   "idempotencyKey": "fixture"},
    }

    def issue(action, digest, *, bound=True):
        request = WorkerPlatformRequest(action, dispatch.worker_run_id, json.dumps(raw | command[action]).encode())
        if bound:
            token = issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
        else:
            token = issuer.issue(request, assignment_id=dispatch.assignment_id, ttl=ttl)
        return request, token

    async def authorize(request, token):
        return await authority.authorize_checkpoint(
            request.action, request.worker_run_id, token, request.body, method="POST", path=request.path.encode(), query=b"",
        )

    def register(digest, attempt):
        with world.connect("ai_res_platform_api") as connection:
            assert connection.execute("""
                SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,'fixture',%s,%s,19,%s)
            """, (
                dispatch.assignment_id, dispatch.operation_id, workflow_run, dispatch.worker_run_id,
                dispatch.readiness_evaluation_id, dispatch.run_grant_id, f"worker-run-{dispatch.worker_run_id}", digest, attempt,
            )).fetchone() == (True,)

    first_digest, later_digest = b"a" * 32, b"b" * 32
    register(first_digest, 1)
    with pytest.raises(ProblemError) as not_started:
        await authorize(*issue(_WRITE, first_digest))
    assert not_started.value.code is ErrorCode.RESOURCE_NOT_FOUND and not observed
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        runs = WorkerRunRepository(uow.session)
        waiting = await runs.get(dispatch.worker_run_id)
        assert waiting is not None
        await uow.session.execute(text("""
            SELECT set_config('app.revalidated_worker_dispatch_lease',:lease,true),
                   set_config('app.worker_start_assignment',:assignment,true),
                   set_config('app.worker_start_token_digest',:digest,true)
        """), {"lease": str(lease_id), "assignment": str(dispatch.assignment_id), "digest": first_digest.hex()})
        await runs.start(waiting, dispatch.readiness_evaluation_id, spec("worker_run.started"))
        started = await runs.get(dispatch.worker_run_id)
        assert started is not None
        await runs.transition(started, "RUNNING", spec("worker_run.resumed"))

    with pytest.raises(ProblemError) as legacy:
        await authorize(*issue(_WRITE, first_digest, bound=False))
    assert legacy.value.code is ErrorCode.AUTHENTICATION_REQUIRED
    with pytest.raises(ProblemError) as ungranted:
        await authorize(*issue(denied_action, first_digest))
    assert ungranted.value.code is ErrorCode.RESOURCE_NOT_FOUND and not observed

    for action in (action for action in command if action is not denied_action):
        request, token = issue(action, first_digest)
        authorized = await authorize(request, token)
        assert authorized.action is action and authorized.dispatch == dispatch and authorized.policy_version == "p1"
        assert observed[-1].action is action and observed[-1].attributes["grant_id"] == str(dispatch.run_grant_id)
        assert not {"body", "digest", "task_token_digest", "checkpoint_id"} & observed[-1].attributes.keys()
        async with UnitOfWork(worker) as uow:
            assert await authority.lock_resume(uow.session, authorized, action=action, body=request.body) == authorized
            with pytest.raises(ProblemError) as wrong_body:
                await authority.lock_resume(uow.session, authorized, action=action, body=request.body + b" ")
            assert wrong_body.value.code is ErrorCode.RESOURCE_NOT_FOUND
            with pytest.raises(ProblemError) as wrong_action:
                await authority.lock_resume(uow.session, authorized, action=denied_action, body=request.body)
            assert wrong_action.value.code is ErrorCode.RESOURCE_NOT_FOUND
            forged_policy = replace(authorized, policy=replace(authorized.policy, action=denied_action))
            with pytest.raises(ProblemError) as ungranted_after_lock:
                await authority.lock_resume(uow.session, forged_policy, action=denied_action, body=request.body)
            assert ungranted_after_lock.value.code is ErrorCode.RESOURCE_NOT_FOUND
        with pytest.raises(ProblemError) as replay:
            await authorize(request, token)
        assert replay.value.code is ErrorCode.AUTHENTICATION_REQUIRED

    assert (await policy.decide(replace(observed[-1], action=denied_action))).effect is Effect.DENY
    register(later_digest, 2)
    async with UnitOfWork(worker) as uow:
        with pytest.raises(ProblemError) as replaced:
            await authority.lock_resume(uow.session, authorized, action=request.action, body=request.body)
        assert replaced.value.code is ErrorCode.RESOURCE_NOT_FOUND
    with pytest.raises(ProblemError) as obsolete:
        await authorize(*issue(_WRITE, first_digest))
    assert obsolete.value.code is ErrorCode.RESOURCE_NOT_FOUND
    replacement_request, replacement_token = issue(_WRITE, later_digest)
    replacement = await authorize(replacement_request, replacement_token)
    async with UnitOfWork(worker) as uow:
        assert await authority.lock_resume(uow.session, replacement, action=_WRITE, body=replacement_request.body) == replacement
    with world.connect() as connection:
        signature = "platform.matches_worker_checkpoint_action(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz,text)"
        assert connection.execute("""
            SELECT role FROM unnest(ARRAY['ai_res_api','ai_res_platform_api','ai_res_worker_platform_api']) role
            WHERE has_function_privilege(role,%s,'EXECUTE')
        """, (signature,)).fetchall() == [("ai_res_worker_platform_api",)]
