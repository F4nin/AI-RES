"""NCP31 exact references, real signed submission and explicit synthetic ACL Policy."""

import json
from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ai_res.api.platform_v2 import create_platform_v2_app
from ai_res.api.worker_checkpoints import create_worker_checkpoint_app
from ai_res.application import worker_result_submission
from ai_res.application.manager_worker_result_receipt import (
    AssignedWorkerResultReceiptCommand,
    ManagerWorkerResultReceiptControl,
    WorkerResultReceiptPolicyGrant,
)
from ai_res.application.platform_control import PlatformOperationControl
from ai_res.application.worker_checkpoint_broker import WorkerCheckpointBroker
from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_policy import WorkerInputPolicy
from ai_res.application.worker_result_submission import WorkerResultSubmission
from ai_res.db.cas import canonical_json
from ai_res.db.session import create_session_factory
from ai_res.modules.iam.platform_credentials import (
    PlatformAction,
    PlatformCredentialIssuer,
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    PlatformRequest,
    VerifiedPlatformCredential,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
)
from ai_res.modules.idempotency.service import IdempotencyKeyRing
from ai_res.orchestration.contracts import OperationRef, workflow_id_for
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import WorkerOutputContracts

from .test_plan_worker_result_consumer import _submitted
from .test_plan_worker_start_facts import _ready
from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, engine_for, world  # noqa: F401
from .test_worker_result_service import SCHEMA

pytestmark = pytest.mark.postgres


class SyntheticReceiptPolicy:
    """Test-only Policy; no packaged production authorization is implied."""
    mode = "allow"
    on_authorize = None

    async def authorize(self, binding):
        if self.on_authorize is not None:
            await self.on_authorize(binding)
        if self.mode == "outage":
            raise ConnectionError("synthetic internal Policy failure")
        if self.mode == "deny":
            return None
        return WorkerResultReceiptPolicyGrant(binding, "receipt-policy-test-v1", utc_now() + timedelta(seconds=30), binding.resources)

    async def revalidate(self, session, grant):
        return self.mode != "revoked"


async def _scenario(pg, make_engine, *, submitted=True):
    if submitted:
        engine, run, result, _, _, _, _ = await _submitted(pg, make_engine)
    else:
        engine, run, _, _, _ = await _ready(pg, make_engine)
        result = None
    with pg.connect() as connection:
        parent, workflow, dispatch, gate = connection.execute("""
            SELECT p.id,p.workflow_run_id,a.id,a.evaluation_id FROM platform.operation_execution_assignments p
            JOIN platform.worker_dispatch_assignments a ON a.operation_assignment_id=p.id WHERE a.worker_run_id=%s
        """, (run.id,)).fetchone()
    command = AssignedWorkerResultReceiptCommand(run.operation_id, workflow_id_for(run.operation_id), workflow,
        PlatformAction.READ_WORKER_RESULT_RECEIPT, run.id, dispatch, gate)
    credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, parent, uuid4(), utc_now() + timedelta(seconds=60))
    tenant = OperationRef(str(run.operation_id), str(ORG_A), str(PRJ_A))
    policy = SyntheticReceiptPolicy()
    control = ManagerWorkerResultReceiptControl(create_session_factory(engine), policy, timeout_seconds=3)
    return engine, run, result, command, credential, tenant, policy, control


@pytest.mark.parametrize("submitted", [False, True])
async def test_receipt_is_exact_refs_only_waiting_or_found_and_replays(world, engine_for, submitted):  # noqa: F811
    _, run, result, command, credential, tenant, _, control = await _scenario(world, engine_for, submitted=submitted)
    expected = {"operationId": str(run.operation_id), "workerRunId": str(run.id), "status": "FOUND" if submitted else "WAITING"}
    if submitted:
        expected["workerResultId"] = str(result)
    assert await control.execute(credential, command, tenant) == expected
    assert await control.execute(credential, command, tenant) == expected
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.manager_worker_result_decisions").fetchone() == (0,)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == (
            "RESULT_SUBMITTED" if submitted else "WAITING_FOR_GATE",
        )


@pytest.mark.parametrize("field", ["worker_run_id", "worker_dispatch_assignment_id", "readiness_evaluation_id", "operation_id", "workflow_run_id"])
async def test_foreign_or_unknown_tuple_has_safe_not_found(world, engine_for, field):  # noqa: F811
    _, _, _, command, credential, tenant, _, control = await _scenario(world, engine_for)
    with pytest.raises(ProblemError) as denied:
        await control.execute(credential, replace(command, **{field: uuid4()}), tenant)
    assert denied.value.code is ErrorCode.RESOURCE_NOT_FOUND


@pytest.mark.parametrize("mode", ["deny", "revoked", "outage", "assignment", "context", "expiry", "tenant"])
async def test_receipt_revalidates_current_authority_without_exposing_a_result(world, engine_for, mode):  # noqa: F811
    _, _, _, command, credential, tenant, policy, control = await _scenario(world, engine_for)
    if mode in {"deny", "revoked", "outage"}:
        policy.mode = mode
    elif mode == "expiry":
        credential = replace(credential, expires_at=utc_now() - timedelta(seconds=1))
    elif mode == "tenant":
        tenant = OperationRef(tenant.operation_id, str(ORG_B), str(PRJ_B))
    else:
        async def invalidate(binding):
            with world.connect() as connection:
                if mode == "assignment":
                    connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=%s",
                                       (credential.assignment_id,))
                else:
                    connection.execute("UPDATE requirements.requirements SET status='ARCHIVED',row_version=row_version+1")
        policy.on_authorize = invalidate
    with pytest.raises(ProblemError) as denied:
        await control.execute(credential, command, tenant)
    assert denied.value.code is (ErrorCode.POLICY_ENGINE_UNAVAILABLE if mode == "outage" else ErrorCode.RESOURCE_NOT_FOUND)


async def test_expired_or_revoked_worker_grant_does_not_replace_current_manager_read_authority(world, engine_for):  # noqa: F811
    _, _, result, command, credential, tenant, _, control = await _scenario(world, engine_for)
    with world.connect() as connection:
        connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE worker_run_id=%s", (command.worker_run_id,))
    assert (await control.execute(credential, command, tenant))["workerResultId"] == str(result)


async def test_receipt_requires_explicit_policy_and_does_not_accept_other_action(world, engine_for):  # noqa: F811
    engine, _, _, command, credential, tenant, _, control = await _scenario(world, engine_for, submitted=False)
    with pytest.raises(ValueError):
        ManagerWorkerResultReceiptControl(create_session_factory(engine), None, timeout_seconds=3)
    with pytest.raises(ProblemError):
        await control.execute(credential, replace(command, action=PlatformAction.READ_WORKER_RESULT_REVIEW), tenant)


async def test_committed_native_result_with_noncanonical_checksum_is_not_a_found_receipt(world, engine_for, monkeypatch):  # noqa: F811
    encode = worker_result_submission.canonical_json

    def faulty_payload_serializer(value):
        # Explicit serialization fault injection before the real signed HTTP
        # command. PG guards, immutable rows, native receipt and event stay real;
        # no trigger or access check is disabled to manufacture corruption.
        if isinstance(value, dict) and "workerRunId" in value and "resultStatus" in value:
            return json.dumps(value, sort_keys=True, indent=1)
        return encode(value)

    with monkeypatch.context() as patch:
        patch.setattr(worker_result_submission, "canonical_json", faulty_payload_serializer)
        _, run, result, command, credential, tenant, _, control = await _scenario(world, engine_for)
    with world.connect() as connection:
        assert connection.execute("SELECT id FROM agents.worker_results WHERE worker_run_id=%s", (run.id,)).fetchone() == (result,)
        assert connection.execute("SELECT result_id FROM execution.worker_result_submission_receipts WHERE worker_run_id=%s", (run.id,)).fetchone() == (result,)
    with pytest.raises(ProblemError) as denied:
        await control.execute(credential, command, tenant)
    assert denied.value.code is ErrorCode.RESOURCE_NOT_FOUND


async def test_existing_assignment_without_new_receipt_action_has_no_implicit_permission(world, engine_for):  # noqa: F811
    _, _, _, command, credential, tenant, _, control = await _scenario(world, engine_for, submitted=False)
    with world.connect() as connection:
        connection.execute("UPDATE platform.operation_execution_assignments SET allowed_actions=array_remove(allowed_actions,%s) WHERE id=%s",
                           (PlatformAction.READ_WORKER_RESULT_RECEIPT.value, credential.assignment_id))
    with pytest.raises(ProblemError) as denied:
        await control.execute(credential, command, tenant)
    assert denied.value.code is ErrorCode.RESOURCE_NOT_FOUND


@pytest.mark.parametrize("submitted", [False, True])
async def test_actual_manager_ar2_route_nonce_resolver_and_backend_receipt_without_payload(world, engine_for, submitted):  # noqa: F811
    _, run, result, command, credential, _, _, receipt_control = await _scenario(world, engine_for, submitted=submitted)
    platform = PlatformOperationControl(create_session_factory(engine_for("ai_res_platform_api")), failure_codes=frozenset(),
                                        worker_receipt=receipt_control)
    key, ttl = Ed25519PrivateKey.generate(), timedelta(seconds=30)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 16384, 8192)
    issuer = PlatformCredentialIssuer(key, limits)
    app = create_platform_v2_app(platform, PlatformCredentialVerifier([key.public_key()], limits), max_body_bytes=16384, body_timeout_seconds=2)
    raw = canonical_json({"workflowId": command.workflow_id, "workflowRunId": str(command.workflow_run_id),
        "workerRunId": str(run.id), "workerDispatchAssignmentId": str(command.worker_dispatch_assignment_id),
        "readinessEvaluationId": str(command.readiness_evaluation_id)}).encode()

    def signed(body):
        request = PlatformRequest(PlatformAction.READ_WORKER_RESULT_RECEIPT, run.operation_id, body)
        return request.path, {"Authorization": "Bearer " + issuer.issue(request, assignment_id=credential.assignment_id, ttl=ttl),
                              "Content-Type": "application/json"}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
        path, headers = signed(raw)
        response = await client.post(path, content=raw, headers=headers)
        expected = {"operationId": str(run.operation_id), "workerRunId": str(run.id), "status": "FOUND" if submitted else "WAITING"}
        if submitted:
            expected["workerResultId"] = str(result)
        assert response.status_code == 200 and response.json() == expected and response.headers["Cache-Control"] == "no-store"
        assert (await client.post(path, content=raw, headers=headers)).status_code == 401
        path, headers = signed(raw)
        assert (await client.post(path, content=raw + b" ", headers=headers)).status_code == 401
        unknown = raw[:-1] + b',"workerResultId":"' + str(uuid4()).encode() + b'"}'
        path, headers = signed(unknown)
        assert (await client.post(path, content=unknown, headers=headers)).status_code == 422
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.manager_worker_result_decisions").fetchone() == (0,)


async def test_actual_worker_http_replay_recovers_same_receipt_without_another_result(world, engine_for):  # noqa: F811
    engine, run, result, command, credential, tenant, _, control = await _scenario(world, engine_for)
    with world.connect() as connection:
        payload, grant, schema_id, schema_version, acceptance = connection.execute("""
            SELECT r.payload,a.grant_id,d.output_schema_id,d.output_schema_version,d.acceptance_schema
            FROM agents.worker_results r JOIN agents.worker_runs w ON w.id=r.worker_run_id
            JOIN platform.worker_dispatch_assignments a ON a.id=%s
            JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id WHERE r.id=%s
        """, (command.worker_dispatch_assignment_id, result)).fetchone()
    api, worker = create_session_factory(engine), create_session_factory(engine_for("ai_res_worker_platform_api"))
    key, ttl = Ed25519PrivateKey.generate(), timedelta(seconds=30)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 16384, 8192)
    authority = WorkerInputAuthority(worker, PlatformCredentialVerifier([], limits, worker_keys=[key.public_key()]),
                                     WorkerInputPolicy(api, policy_version="p1"), policy_timeout_seconds=2)
    writer = WorkerResultSubmission(worker, authority, WorkerContracts.from_file(SCHEMA),
        WorkerOutputContracts({(schema_id, schema_version): acceptance}), IdempotencyKeyRing("t1", {"t1": b"t" * 32}))
    # Only the real result route is exercised; checkpoint endpoints are outside
    # this test and retain the restricted Worker API connection factory.
    broker = WorkerCheckpointBroker(worker, worker, authority, max_bytes=16384, max_page_size=10)
    app = create_worker_checkpoint_app(broker, result_submission=writer, max_body_bytes=16384, body_timeout_seconds=2)
    raw = canonical_json({"assignmentId": str(command.worker_dispatch_assignment_id), "operationId": str(run.operation_id),
        "readinessEvaluationId": str(command.readiness_evaluation_id), "runGrantId": str(grant),
        "idempotencyKey": "consumer-native-synthetic", "result": payload}).encode()
    request = WorkerPlatformRequest(WorkerPlatformAction.STORE_RESULT, run.id, raw)
    token = WorkerPlatformCredentialIssuer(key, limits).issue_bound(request, assignment_id=command.worker_dispatch_assignment_id,
                                                                  ttl=ttl, task_token_digest=b"r" * 32)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://worker.test") as client:
        response = await client.post(request.path, content=raw, headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        assert response.status_code == 200 and response.json() == {"id": str(result)}
    assert await control.execute(credential, command, tenant) == {
        "operationId": str(run.operation_id), "workerRunId": str(run.id), "status": "FOUND", "workerResultId": str(result),
    }
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM agents.worker_results WHERE worker_run_id=%s", (run.id,)).fetchone() == (1,)
