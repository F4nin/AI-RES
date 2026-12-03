import hmac
from asyncio import Event, create_task, gather, sleep, timeout
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from psycopg.errors import InsufficientPrivilege
from psycopg.types.json import Jsonb
from sqlalchemy import text

from ai_res.api.worker_checkpoints import create_worker_checkpoint_app
from ai_res.application.worker_checkpoint_broker import WorkerCheckpointBroker
from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_policy import WorkerInputPolicy
from ai_res.application.worker_notice_submission import WorkerNoticeSubmission
from ai_res.application.worker_result_input_scope import record_worker_result_input_scope
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.modules.events.contract import EventContract
from ai_res.modules.iam.platform_credentials import (
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
)
from ai_res.modules.idempotency.service import IdempotencyKeyRing
from ai_res.modules.worker_coordination.admission import CoordinationBudget, CoordinationLimits
from ai_res.modules.worker_coordination.contracts import WorkerCoordinationRequest
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import Effect
from ai_res.worker_contracts import WorkerContracts
from tests.unit.test_worker_contracts import SCHEMA

from .test_repositories import ORG_A, PRJ_A, engine_for, spec, world  # noqa: F401
from .test_worker_result_input_scope import _scenario

pytestmark = pytest.mark.postgres
_ACTION = WorkerPlatformAction.STORE_NOTICE


async def _admit_notice_run(api, dispatch, lease, digest, contracts, envelope, *, workflow=None):
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await record_worker_result_input_scope(uow.session, dispatch, contracts, envelope, persist_worker_envelope=workflow is not None)
        runs = WorkerRunRepository(uow.session)
        waiting = await runs.get(dispatch.worker_run_id)
        assert waiting is not None
        await uow.session.execute(text("""
            SELECT set_config('app.revalidated_worker_dispatch_lease',:lease,true),
                   set_config('app.worker_start_assignment',:assignment,true),
                   set_config('app.worker_start_token_digest',:digest,true)
        """), {"lease": str(lease), "assignment": str(dispatch.assignment_id), "digest": digest.hex()})
        if workflow is None:
            await runs.start(waiting, dispatch.readiness_evaluation_id, spec("worker_run.started"))
        else:
            workflow_id, workflow_run = workflow
            await runs.confirm_first_execution(
                waiting, dispatch.readiness_evaluation_id, spec(
                    "worker_run.started", from_status="WAITING_FOR_GATE", to_status="RUNNING", data={
                        "startedWithReadinessEvaluationId": str(dispatch.readiness_evaluation_id),
                        "workflowId": workflow_id, "workflowRunId": str(workflow_run),
                        "workerDefinitionVersionId": str(waiting.worker_definition_version_id),
                    },
                ), workflow_id=workflow_id, workflow_run_id=workflow_run,
            )


def _coordination_proposal(envelope):
    return {
        "contractVersion": "1.1", "coordinationRequestId": str(uuid4()), "sourceWorkerRunId": envelope["workerRunId"],
        "taskId": envelope["taskId"], "projectId": envelope["projectId"], "epicId": envelope["epicId"], "requestType": "CONSULTATION",
        "purpose": "Clarify a requirement", "rationale": "The interface needs review", "targetCapability": "API_INTEGRATION",
        "inputRefs": envelope["inputRefs"], "expectedOutputSchema": {"schemaId": "test.output", "schemaVersion": "1"},
        "acceptanceCriteria": [{"criterionId": "scope", "description": "Enumerate inputs", "verificationMethod": "MANAGER_REVIEW"}],
        "requestedAt": utc_now().isoformat(), "idempotencyKey": str(uuid4()),
    }


@pytest.mark.parametrize("policy_case", ["allowed", "missing_grant_action", "stale_policy"])
async def test_worker_notice_http_binds_live_attempt_and_records_only_one_effect(world, engine_for, policy_case):  # noqa: F811
    api = create_session_factory(engine_for("ai_res_api"))
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    actions = () if policy_case == "missing_grant_action" else (_ACTION,)
    dispatch, lease, digest, envelope = await _scenario(world, api, additional_actions=actions)
    signing_key = Ed25519PrivateKey.generate()
    ttl = timedelta(seconds=20)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = WorkerPlatformCredentialIssuer(signing_key, limits)
    policy_version = "p2" if policy_case == "stale_policy" else "p1"
    authority = WorkerInputAuthority(worker, PlatformCredentialVerifier([], limits, worker_keys=[signing_key.public_key()]),
                                     WorkerInputPolicy(api, policy_version=policy_version), policy_timeout_seconds=1)
    contracts = WorkerContracts.from_file(SCHEMA)
    writer = WorkerNoticeSubmission(worker, authority, contracts, IdempotencyKeyRing("old", {"old": b"o" * 32}))
    rotated = WorkerNoticeSubmission(worker, authority, contracts, IdempotencyKeyRing("new", {"old": b"o" * 32, "new": b"n" * 32}))
    retired = WorkerNoticeSubmission(worker, authority, contracts, IdempotencyKeyRing("new", {"new": b"n" * 32}))
    # Notice requests never use checkpoint storage. The native TLS test supplies both real roles.
    broker = WorkerCheckpointBroker(worker, worker, authority, max_bytes=4096, max_page_size=4)

    def app(service):
        return create_worker_checkpoint_app(broker, max_body_bytes=4096, body_timeout_seconds=1, notice_submission=service)

    notice_id = uuid4()
    notice = {"contractVersion": "1.1", "workerRunId": str(dispatch.worker_run_id), "noticeId": str(notice_id),
              "noticeType": "MISSING_INFORMATION", "severity": "MEDIUM", "message": "Synthetic confidential notice text",
              "evidenceRefs": envelope["inputRefs"], "createdAt": utc_now().isoformat()}

    def body(payload, key="plain-notice-test-key"):
        return canonical_json({"assignmentId": str(dispatch.assignment_id), "operationId": str(dispatch.operation_id),
                               "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
                               "idempotencyKey": key, "notice": payload}).encode()

    def signed(payload, *, action=_ACTION, attempt=digest):
        request = WorkerPlatformRequest(action, dispatch.worker_run_id, payload)
        return issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=attempt)

    exact = body(notice)
    path = WorkerPlatformRequest(_ACTION, dispatch.worker_run_id, exact).path

    async def post(client, payload=exact, credential=None):
        return await client.post(path, content=payload, headers={"Authorization": f"Bearer {credential or signed(payload)}"})

    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app(None))) as client:
        assert (await post(client)).status_code == 404

    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app(writer))) as client:
        assert (await post(client)).status_code == 404
        await _admit_notice_run(api, dispatch, lease, digest, contracts, envelope)
        if policy_case != "allowed":
            assert (await post(client)).status_code == 404
            with world.connect() as connection:
                assert connection.execute("SELECT count(*) FROM agents.worker_notices").fetchone() == (0,)
            return

        wrong_evidence = notice["evidenceRefs"][0] | {"versionId": str(uuid4())}
        assert (await post(client, body(notice | {"evidenceRefs": [wrong_evidence]}))).status_code == 404
        assert (await post(client, body(notice | {"workerRunId": str(uuid4())}))).status_code == 422
        assert (await post(client, body(notice | {"contractVersion": "2.0"}))).status_code == 422
        assert (await post(client, body(notice | {"message": "sk-" + "a" * 24}))).status_code == 422
        consultation = notice | {"noticeType": "CONSULTATION_REQUEST", "coordinationRequest": _coordination_proposal(envelope)}
        assert (await post(client, body(consultation))).status_code == 503
        assert (await post(client, credential=signed(exact, action=WorkerPlatformAction.STORE_RESULT))).status_code == 401
        assert (await post(client, credential=signed(exact, attempt=b"x" * 32))).status_code == 404
        assert (await post(client, exact + b" ", credential=signed(exact))).status_code == 401

        with world.connect() as connection:
            connection.execute("ALTER TABLE audit.audit_events ADD CONSTRAINT fixture_no_notice CHECK (action<>'WORKER_NOTICE_RECORDED')")
        try:
            assert (await post(client)).status_code == 503
            with world.connect() as connection:
                assert connection.execute("SELECT count(*) FROM agents.worker_notices").fetchone() == (0,)
                assert connection.execute("SELECT count(*) FROM execution.worker_notice_submission_receipts").fetchone() == (0,)
        finally:
            with world.connect() as connection:
                connection.execute("ALTER TABLE audit.audit_events DROP CONSTRAINT fixture_no_notice")

        nonce = signed(exact)
        first, second = await gather(post(client, credential=nonce), post(client))
        assert [response.json() for response in (first, second)] == [{"id": str(notice_id)}] * 2
        assert all(response.status_code == 200 and response.headers["cache-control"] == "no-store" for response in (first, second))
        assert (await post(client, credential=nonce)).status_code == 401
        for changed in (body(notice | {"message": "Different"}), body(notice | {"noticeId": str(uuid4())}), body(notice, "different-key")):
            assert (await post(client, changed)).status_code == 409

    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app(rotated))) as client:
        assert (await post(client)).json() == {"id": str(notice_id)}
        second_id = uuid4()
        assert (await post(client, body(notice | {"noticeId": str(second_id)}, "another-notice-key"))).json() == {"id": str(second_id)}

    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app(retired))) as client:
        assert (await post(client, body(notice | {"noticeId": str(uuid4())}, "plain-notice-test-key"))).status_code == 404

    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", [dispatch.worker_run_id]).fetchone() == ("STARTING",)
        assert connection.execute("SELECT payload FROM agents.worker_notices WHERE id=%s", [notice_id]).fetchone() == (notice,)
        assert connection.execute("""
            SELECT key_id,octet_length(key_hash),body_hash FROM execution.worker_notice_submission_receipts WHERE notice_id=%s
        """, [notice_id]).fetchone() == ("old", 32, hmac.digest(b"o" * 32, b"idem-fp|" + exact, "sha256"))
        audit = connection.execute("""
            SELECT object_id,correlation_id,details FROM audit.audit_events WHERE action='WORKER_NOTICE_RECORDED' ORDER BY object_id
        """).fetchall()
        assert {row[0] for row in audit} == {notice_id, second_id} and len(audit) == 2
        for _, correlation, details in audit:
            assert str(correlation) == envelope["correlationId"]
            assert details == {"readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id)}
        assert connection.execute("SELECT count(*) FROM audit.outbox_events WHERE aggregate_id IN (%s,%s)", [notice_id, second_id]).fetchone() == (0,)
        connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", [dispatch.run_grant_id])

    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app(writer))) as client:
        assert (await post(client)).status_code == 404
    with world.connect("ai_res_worker_platform_api") as connection:
        with pytest.raises(InsufficientPrivilege):
            connection.execute("SELECT payload FROM agents.worker_notices")
        assert connection.execute("""
            SELECT * FROM platform.store_worker_notice_submission(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (dispatch.assignment_id, dispatch.operation_id, dispatch.worker_run_id, dispatch.readiness_evaluation_id, dispatch.run_grant_id,
              digest, utc_now() + ttl, Jsonb({"old": {"keyHash": "a" * 64, "bodyHash": "b" * 64}}),
              "old", canonical_json(notice), uuid4())).fetchone() == ("DENIED", None)


@pytest.mark.parametrize(("notice_type", "request_type"), [
    ("CONSULTATION_REQUEST", "CONSULTATION"),
    ("DELEGATED_SUBTASK_PROPOSAL", "DELEGATED_SUBTASK"),
    ("HANDOFF_PROPOSAL", "HANDOFF"),
])
async def test_coordination_notice_stores_linked_proposal_and_outbox_once(world, engine_for, notice_type, request_type):  # noqa: F811
    api = create_session_factory(engine_for("ai_res_api"))
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    dispatch, lease, digest, envelope = await _scenario(world, api, additional_actions=(_ACTION,))
    signing_key = Ed25519PrivateKey.generate()
    ttl = timedelta(seconds=20)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = WorkerPlatformCredentialIssuer(signing_key, limits)
    policy = WorkerInputPolicy(api, policy_version="p1")
    authority = WorkerInputAuthority(worker, PlatformCredentialVerifier([], limits, worker_keys=[signing_key.public_key()]),
                                     policy, policy_timeout_seconds=1)
    contracts = WorkerContracts.from_file(SCHEMA)
    coordination = CoordinationLimits(2, 2, timedelta(minutes=1), CoordinationBudget(timedelta(seconds=10), 100, Decimal("1.00"), "USD"))
    keyring = IdempotencyKeyRing("k1", {"k1": b"k" * 32})
    writer = WorkerNoticeSubmission(worker, authority, contracts, keyring, coordination_limits=coordination)
    broker = WorkerCheckpointBroker(worker, worker, authority, max_bytes=4096, max_page_size=4)
    app = create_worker_checkpoint_app(broker, max_body_bytes=4096, body_timeout_seconds=1, notice_submission=writer)
    proposal = _coordination_proposal(envelope) | {"requestType": request_type}
    notice_id = uuid4()
    notice = {"contractVersion": "1.1", "workerRunId": str(dispatch.worker_run_id), "noticeId": str(notice_id),
              "noticeType": notice_type, "severity": "LOW", "message": "Request a focused review",
              "evidenceRefs": envelope["inputRefs"], "createdAt": utc_now().isoformat(), "coordinationRequest": proposal}

    async def submit(client, changed=notice, key="coordination-notice-fixture"):
        payload = canonical_json({"assignmentId": str(dispatch.assignment_id), "operationId": str(dispatch.operation_id),
                                  "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
                                  "idempotencyKey": key, "notice": changed}).encode()
        signed = WorkerPlatformRequest(_ACTION, dispatch.worker_run_id, payload)
        token = issuer.issue_bound(signed, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
        return await client.post(signed.path, content=payload, headers={"Authorization": f"Bearer {token}"})

    await _admit_notice_run(api, dispatch, lease, digest, contracts, envelope)
    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app)) as client:
        assert (await submit(client)).status_code == 404
        async with UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            runs = WorkerRunRepository(uow.session)
            starting = await runs.get(dispatch.worker_run_id)
            assert starting is not None
            await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))

        class AgingPolicy:
            async def decide(self, request):
                decision = await policy.decide(request)
                assert decision.effect is Effect.ALLOW
                await sleep(0.3)
                return decision

        slow_authority = WorkerInputAuthority(worker, PlatformCredentialVerifier([], limits, worker_keys=[signing_key.public_key()]),
                                               AgingPolicy(), policy_timeout_seconds=2)
        short_age = replace(coordination, max_request_age=timedelta(milliseconds=150))
        slow_writer = WorkerNoticeSubmission(worker, slow_authority, contracts, keyring, coordination_limits=short_age)
        slow_app = create_worker_checkpoint_app(broker, max_body_bytes=4096, body_timeout_seconds=1, notice_submission=slow_writer)
        async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=slow_app)) as delayed:
            assert (await submit(delayed)).status_code == 404

        wrong_ref = proposal["inputRefs"][0] | {"versionId": str(uuid4())}
        for replacement in ({"inputRefs": [wrong_ref]}, {"taskId": str(uuid4())}, {"projectId": str(uuid4())},
                            {"requestedAt": (utc_now() + timedelta(minutes=1)).isoformat()}):
            rejected = await submit(client, notice | {"coordinationRequest": proposal | replacement})
            assert rejected.status_code == 404
        different_type = "HANDOFF_PROPOSAL" if notice_type == "CONSULTATION_REQUEST" else "CONSULTATION_REQUEST"
        assert (await submit(client, notice | {"noticeType": different_type})).status_code == 422

        with world.connect() as connection:
            connection.execute("ALTER TABLE audit.audit_events ADD CONSTRAINT fixture_no_notice CHECK (action<>'WORKER_NOTICE_RECORDED')")
        try:
            assert (await submit(client)).status_code == 503
            with world.connect() as connection:
                assert connection.execute("SELECT count(*) FROM agents.worker_coordination_requests").fetchone() == (0,)
                assert connection.execute("SELECT count(*) FROM agents.worker_notices").fetchone() == (0,)
                assert connection.execute("SELECT count(*) FROM audit.outbox_events WHERE aggregate_type='WORKER_COORDINATION_REQUEST'").fetchone() == (0,)
        finally:
            with world.connect() as connection:
                connection.execute("ALTER TABLE audit.audit_events DROP CONSTRAINT fixture_no_notice")

        responses = await gather(submit(client), submit(client))
        assert all(response.status_code == 200 and response.json() == {"id": str(notice_id)} for response in responses)
        conflict = await submit(client, notice | {"noticeId": str(uuid4())}, key="second-coordination-notice")
        assert conflict.status_code == 409
        repeated_proposal = proposal | {"coordinationRequestId": str(uuid4()), "idempotencyKey": str(uuid4()), "rationale": "Another wording"}
        repeated = notice | {"noticeId": str(uuid4()), "coordinationRequest": repeated_proposal}
        assert (await submit(client, repeated, key="semantically-repeated")).status_code == 404
        other = repeated | {"coordinationRequest": repeated_proposal | {"purpose": "Review another interface"}}
        assert (await submit(client, other, key="second-purpose")).status_code == 200
        capped = other | {"noticeId": str(uuid4()), "coordinationRequest": repeated_proposal | {
            "coordinationRequestId": str(uuid4()), "idempotencyKey": str(uuid4()), "purpose": "Third distinct interface",
        }}
        assert (await submit(client, capped, key="third-purpose")).status_code == 404

    normalized = WorkerCoordinationRequest.model_validate(proposal).model_dump(mode="json", by_alias=True, exclude_none=True)
    with world.connect() as connection:
        assert connection.execute("""
            SELECT request.status,request.request_hash,request.request_payload,notice.payload->'coordinationRequest'
            FROM agents.worker_notices notice JOIN agents.worker_coordination_requests request
                ON (notice.organization_id,notice.project_id,notice.worker_run_id,notice.coordination_request_id)=
                   (request.organization_id,request.project_id,request.source_worker_run_id,request.id)
            WHERE notice.id=%s
        """, [notice_id]).fetchone() == ("REQUESTED", sha256(canonical_json(normalized).encode()).digest(), normalized, normalized)
        outbox = connection.execute("""
            SELECT envelope FROM audit.outbox_events WHERE aggregate_type='WORKER_COORDINATION_REQUEST' ORDER BY created_at
        """).fetchall()
        assert len(outbox) == 2
        contract = EventContract.from_file(Path(__file__).resolve().parents[4] / "contracts/asyncapi/AI_RES_Domain_Events_AsyncAPI_v1.7.yaml")
        for event, in outbox:
            contract.check(event)
            assert "purpose" not in event["data"] and "inputRefs" not in event["data"]
        assert connection.execute("""
            SELECT action,count(*) FROM audit.audit_events WHERE action IN ('WORKER_NOTICE_RECORDED','WORKER_COORDINATION_REQUESTED')
            GROUP BY action ORDER BY action
        """).fetchall() == [("WORKER_COORDINATION_REQUESTED", 2), ("WORKER_NOTICE_RECORDED", 2)]
        assert connection.execute("SELECT count(*) FROM agents.worker_coordination_executions").fetchone() == (0,)

    policy_observed, reply = Event(), Event()

    class PausingPolicy:
        async def decide(self, request):
            decision = await policy.decide(request)
            assert decision.effect is Effect.ALLOW
            policy_observed.set()
            await reply.wait()
            return decision

    pausing_authority = WorkerInputAuthority(worker, PlatformCredentialVerifier([], limits, worker_keys=[signing_key.public_key()]),
                                              PausingPolicy(), policy_timeout_seconds=10)
    pausing_writer = WorkerNoticeSubmission(worker, pausing_authority, contracts, keyring, coordination_limits=coordination)
    pausing_app = create_worker_checkpoint_app(broker, max_body_bytes=4096, body_timeout_seconds=1, notice_submission=pausing_writer)
    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=pausing_app)) as client, timeout(10):
        pending = create_task(submit(client))
        try:
            await policy_observed.wait()
            with world.connect() as connection:
                assert connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s",
                                          [dispatch.run_grant_id]).rowcount == 1
        finally:
            reply.set()
        assert (await pending).status_code == 404
