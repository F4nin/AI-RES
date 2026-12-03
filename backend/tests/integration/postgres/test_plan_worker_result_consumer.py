"""Synthetic native issuance and actual PG lifecycle; no paid/model acceptance claim."""

from asyncio import gather
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import text

from ai_res.application.plan_worker_result_consumer import PlanWorkerResultConsumer, WorkerResultConsumerGrant
from ai_res.application.readiness_dispatch import DispatchLease, WorkerStartProof, start_worker_run
from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_policy import WorkerInputPolicy
from ai_res.application.worker_result_input_scope import PrimaryWorkerInputForAdmission
from ai_res.application.worker_result_submission import WorkerResultSubmission
from ai_res.application.worker_verification import VerificationAssessment, record_worker_verification
from ai_res.db.cas import canonical_json
from ai_res.db.session import create_session_factory
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.events.contract import EventContract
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
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.modules.worker_verification.decision import RiskTier, VerificationMode
from ai_res.orchestration.contracts import OperationRef, workflow_id_for
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import WorkerOutputContracts

from .test_manager_worker_review_control import AssignedWorkerReviewCommand, ManagerWorkerReviewControl, Policy, decision, supply_qa
from .test_plan_worker_start_facts import _ready
from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, engine_for, spec, tenant_uow, world  # noqa: F401
from .test_worker_result_service import SCHEMA, valid_result

pytestmark = pytest.mark.postgres


class SyntheticPolicy:
    """Explicit test composition only; it does not prove production ACL Policy."""
    mode = "allow"
    on_authorize = None

    async def authorize(self, binding):
        if self.on_authorize is not None:
            await self.on_authorize(binding)
        if self.mode == "outage":
            raise ConnectionError("synthetic Policy outage")
        if self.mode == "deny":
            return None
        return WorkerResultConsumerGrant(binding, "result-consumer-test-v1", utc_now() + timedelta(seconds=30), binding.resources)

    async def revalidate(self, session, grant):
        return self.mode != "revoked"


def _consumer(engine, outputs, policy):
    return PlanWorkerResultConsumer(create_session_factory(engine), policy, WorkerContracts.from_file(SCHEMA), outputs,
                                    namespace="grant-policy-test", timeout_seconds=5, max_page_size=10)


async def _submitted(pg, make_engine, *, ready=None):
    engine, run, _, first, source = await _ready(pg, make_engine) if ready is None else ready
    api = create_session_factory(engine)
    worker = create_session_factory(make_engine("ai_res_worker_platform_api"))
    contracts, digest, dispatch = WorkerContracts.from_file(SCHEMA), b"r" * 32, first.dispatch
    facts = await source(first)
    with pg.connect() as connection:
        parent, workflow, correlation = connection.execute("SELECT id,workflow_run_id,correlation_id "
                                                           "FROM platform.operation_execution_assignments WHERE operation_id=%s",
                                                           (run.operation_id,)).fetchone()
        lease = DispatchLease(*connection.execute("SELECT id,worker_run_id,evaluation_id,expires_at "
                                                  "FROM execution.readiness_dispatch_leases WHERE evaluation_id=%s",
                                                  (dispatch.readiness_evaluation_id,)).fetchone())
        schema = connection.execute("SELECT output_schema_id,output_schema_version,acceptance_schema FROM agents.worker_definition_versions WHERE id=%s",
                                    (run.worker_definition_version_id,)).fetchone()
    outputs = WorkerOutputContracts({(schema[0], schema[1]): schema[2]})
    with pg.connect("ai_res_platform_api") as connection:
        assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,'grant-policy-test',%s,%s,20,1)", (
            dispatch.assignment_id, run.operation_id, workflow, run.id, dispatch.readiness_evaluation_id, dispatch.run_grant_id,
            f"worker-run-{run.id}", digest,
        )).fetchone() == (True,)
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await start_worker_run(uow.session, lease, snapshot=facts.snapshot, checks=facts.checks, manager=facts.manager,
            output_contracts=outputs, lifetime=timedelta(minutes=2), authority_expires_at=facts.authority_expires_at,
            correlation_id=correlation, issuance=WorkerStartProof(dispatch.assignment_id, digest),
            worker_input=PrimaryWorkerInputForAdmission(dispatch, contracts))
        current = await WorkerRunRepository(uow.session).get(run.id)
        evidence = await uow.session.scalar(text("SELECT evidence FROM execution.worker_result_input_scopes WHERE worker_run_id=:run"), {"run": run.id})
    key, ttl = Ed25519PrivateKey.generate(), timedelta(seconds=30)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 16384, 8192)
    authority = WorkerInputAuthority(worker, PlatformCredentialVerifier([], limits, worker_keys=[key.public_key()]),
                                     WorkerInputPolicy(api, policy_version="p1"), policy_timeout_seconds=2)
    payload = valid_result(current)
    payload["findings"][0]["evidenceRefs"] = evidence
    body = canonical_json({"assignmentId": str(dispatch.assignment_id), "operationId": str(run.operation_id),
        "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
        "idempotencyKey": "consumer-native-synthetic", "result": payload}).encode()
    request = WorkerPlatformRequest(WorkerPlatformAction.STORE_RESULT, run.id, body)
    token = WorkerPlatformCredentialIssuer(key, limits).issue_bound(request, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
    authorized = await authority.authorize_result(run.id, token, body, method="POST", path=request.path.encode(), query=b"")
    result = await WorkerResultSubmission(worker, authority, contracts, outputs, IdempotencyKeyRing("t1", {"t1": b"t" * 32})).execute(authorized, body)
    with pg.connect() as connection:
        event, = connection.execute("SELECT event_id FROM agents.worker_run_events "
                                    "WHERE worker_run_id=%s AND event_type='worker_run.result_submitted'", (run.id,)).fetchone()
    return engine, run, result, event, outputs, parent, workflow


async def test_native_submission_projects_once_without_claiming_acceptance(world, engine_for):  # noqa: F811
    engine, run, _, event, outputs, _, _ = await _submitted(world, engine_for)
    consumer = _consumer(engine, outputs, SyntheticPolicy())
    assert (await consumer.project_submission(event, organization_id=ORG_A, project_id=PRJ_A)).status == "REVIEW_PENDING"
    assert (await consumer.project_submission(event, organization_id=ORG_A, project_id=PRJ_A)).status == "REVIEW_PENDING"
    with world.connect() as connection:
        assert sorted(connection.execute("SELECT event_type,count(*) FROM agents.worker_run_events WHERE worker_run_id=%s "
                                         "AND event_type IN ('worker_run.validation_completed','worker_run.review_requested') "
                                         "GROUP BY event_type", (run.id,)).fetchall()) == [
            ("worker_run.review_requested", 1), ("worker_run.validation_completed", 1),
        ]


async def test_page_projects_real_submission_and_audit_failure_rolls_back_lifecycle(world, engine_for, monkeypatch):  # noqa: F811
    engine, run, _, event, outputs, _, _ = await _submitted(world, engine_for)
    consumer = _consumer(engine, outputs, SyntheticPolicy())
    write = SqlAuditWriter.write

    async def fail_projection(writer, record):
        if record.action == "PLAN_WORKER_RESULT_PROJECTED":
            raise RuntimeError("synthetic mandatory audit unavailable")
        await write(writer, record)

    with monkeypatch.context() as patch:
        patch.setattr(SqlAuditWriter, "write", fail_projection)
        with pytest.raises(RuntimeError):
            await consumer.project_submission(event, organization_id=ORG_A, project_id=PRJ_A)
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == ("RESULT_SUBMITTED",)
    assert await consumer.process_page(organization_id=ORG_A, project_id=PRJ_A, stage="SUBMISSION", after=None, page_size=2) is None
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == ("REVIEW_PENDING",)


@pytest.mark.parametrize("mode", ["deny", "revoked", "outage", "assignment", "context", "foreign", "output"])
async def test_submit_processing_revalidates_policy_acl_and_schema_before_transition(world, engine_for, mode):  # noqa: F811
    engine, run, _, event, outputs, assignment, _ = await _submitted(world, engine_for)
    policy = SyntheticPolicy()
    if mode in {"deny", "revoked", "outage"}:
        policy.mode = mode
    elif mode in {"assignment", "context"}:
        async def invalidate(binding):
            with world.connect() as connection:
                if mode == "assignment":
                    connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=%s", (assignment,))
                else:
                    connection.execute("UPDATE requirements.requirements SET status='ARCHIVED',row_version=row_version+1")
        policy.on_authorize = invalidate
    if mode == "output":
        with world.connect() as connection:
            schema = connection.execute("SELECT output_schema_id,output_schema_version FROM agents.worker_definition_versions WHERE id=%s",
                                        (run.worker_definition_version_id,)).fetchone()
        outputs = WorkerOutputContracts({tuple(schema): {"type": "array"}})
    consumer = _consumer(engine, outputs, policy)
    if mode == "foreign":
        assert await consumer.project_submission(event, organization_id=ORG_B, project_id=PRJ_B) is None
    else:
        with pytest.raises(ProblemError):
            await consumer.project_submission(event, organization_id=ORG_A, project_id=PRJ_A)
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == ("RESULT_SUBMITTED",)
        assert connection.execute("SELECT count(*) FROM agents.worker_run_events WHERE worker_run_id=%s AND event_type='worker_run.review_requested'",
                                  (run.id,)).fetchone() == (0,)


async def _opinion_ready(pg, make_engine, outcome="ACCEPT_FOR_ORCHESTRATION", *, with_qa=True, qa_outcome=None, finish_qa=False,
                         reason_codes=None, ready=None):
    engine, run, result, event, outputs, assignment, workflow = await _submitted(pg, make_engine, ready=ready)
    consumer = _consumer(engine, outputs, SyntheticPolicy())
    await consumer.project_submission(event, organization_id=ORG_A, project_id=PRJ_A)
    command = AssignedWorkerReviewCommand(run.operation_id, workflow_id_for(run.operation_id), workflow,
                                          PlatformAction.READ_WORKER_RESULT_REVIEW, run.id, result)
    if with_qa:
        qa, _ = await supply_qa(pg, engine, command, outcome=qa_outcome or ("FAIL" if outcome == "REQUIRE_REWORK" else "PASS"))
        if finish_qa:
            async with tenant_uow(engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                runs = WorkerRunRepository(uow.session)
                await runs.transition(await runs.get(qa), "COMPLETED", spec("worker_run.completed"))
    control = ManagerWorkerReviewControl(create_session_factory(engine), Policy(), timeout_seconds=2, max_projection_bytes=100_000)
    credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, assignment, uuid4(), utc_now() + timedelta(minutes=1))
    tenant = OperationRef(str(run.operation_id), str(ORG_A), str(PRJ_A))
    snapshot = await control.execute(credential, command, tenant)
    opinion = decision(snapshot, outcome=outcome, **({} if reason_codes is None else {"reasonCodes": reason_codes}))
    await control.execute(credential, replace(command, action=PlatformAction.RECORD_WORKER_RESULT_REVIEW, decision=opinion), tenant)
    return engine, run, result, consumer, opinion, snapshot, assignment


@pytest.mark.parametrize("case", ["complete", "late_qa", "missing_criterion_acceptance", "changed_task"])
async def test_task_completion_waits_for_reconciled_qa_and_is_idempotent(world, engine_for, case):  # noqa: F811
    reason_codes = ["EVIDENCE_UNAVAILABLE"] if case == "missing_criterion_acceptance" else None
    engine, run, _, consumer, opinion, _, _ = await _opinion_ready(
        world, engine_for, finish_qa=case != "late_qa", reason_codes=reason_codes,
    )
    if case == "changed_task":
        with world.connect() as connection:
            connection.execute("UPDATE work.tasks SET row_version=row_version+1 WHERE id=%s", (run.task_id,))
    consumed = await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A)
    assert consumed.status == "COMPLETED"
    if case == "late_qa":
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            assert await uow.session.scalar(text("SELECT status FROM work.tasks WHERE id=:task"), {"task": run.task_id}) == "READY"
            qa = await uow.session.scalar(text("""
                SELECT reviewer_worker_run_id FROM governance.worker_result_reviews WHERE source_worker_run_id=:run
            """), {"run": run.id})
            runs = WorkerRunRepository(uow.session)
            await runs.transition(await runs.get(qa), "COMPLETED", spec("worker_run.completed"))
        await consumer.process_page(organization_id=ORG_A, project_id=PRJ_A, stage="DECISION", after=None, page_size=2)
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM work.tasks WHERE id=%s", (run.task_id,)).fetchone() == ("COMPLETED",)
    assert await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A) == consumed
    completes = case in {"complete", "late_qa"}
    with world.connect() as connection:
        submission, = connection.execute("""
            SELECT event_id FROM agents.worker_run_events
            WHERE worker_run_id=%s AND event_type='worker_run.result_submitted'
        """, (run.id,)).fetchone()
        status, = connection.execute("SELECT status FROM work.tasks WHERE id=%s", (run.task_id,)).fetchone()
        assert (status == "COMPLETED") is completes
        history = connection.execute("""
            SELECT task.event_id,task.to_status,run.event_type
            FROM work.task_events task JOIN agents.worker_run_events run ON run.event_id=task.causation_id
            WHERE task.task_id=%s AND task.event_type='task.completed'
        """, (run.task_id,)).fetchall()
        assert len(history) == int(completes)
        if completes:
            event, to_status, cause = history[0]
            assert (to_status, cause) == ("COMPLETED", "worker_run.completed")
            assert connection.execute("""
                SELECT task.from_status,task.to_status,run.event_type
                FROM work.task_events task JOIN agents.worker_run_events run ON run.event_id=task.causation_id
                WHERE task.task_id=%s ORDER BY task.aggregate_sequence
            """, (run.task_id,)).fetchall() == [
                ("READY", "SCHEDULED", "worker_run.started"),
                ("SCHEDULED", "IN_PROGRESS", "worker_run.started"),
                ("IN_PROGRESS", "REVIEW_PENDING", "worker_run.review_requested"),
                ("REVIEW_PENDING", "COMPLETED", "worker_run.completed"),
            ]
            envelope, = connection.execute("SELECT envelope FROM audit.outbox_events WHERE event_id=%s", (event,)).fetchone()
            contract = Path(__file__).resolve().parents[4] / "contracts/asyncapi/AI_RES_Domain_Events_AsyncAPI_v1.7.yaml"
            EventContract.from_file(contract).check(envelope)
            assert connection.execute("SELECT count(*) FROM audit.outbox_events WHERE event_id=%s", (event,)).fetchone() == (1,)
        assert connection.execute("SELECT status FROM operations.operations WHERE id=%s", (run.operation_id,)).fetchone() == ("RUNNING",)
    assert await consumer.project_submission(submission, organization_id=ORG_A, project_id=PRJ_A) == consumed


@pytest.mark.parametrize("resolution,expected", [
    (None, "READY"), ("NEEDS_CLARIFICATION", "READY"), ("APPROVE", "READY"), ("REJECT", "COMPLETED"), ("DENY", "COMPLETED"),
    ("HANDOFF_DENY", "COMPLETED"), ("HANDOFF_HISTORICAL_DENY", "COMPLETED"),
    ("HANDOFF_HISTORICAL_INELIGIBLE", "READY"), ("HANDOFF_UNLINKED", "READY"),
    ("HANDOFF_SOURCE_RESULT", "COMPLETED"),
])
async def test_task_completion_distinguishes_denied_and_open_coordination(world, engine_for, resolution, expected):  # noqa: F811
    historical = resolution in {"HANDOFF_HISTORICAL_DENY", "HANDOFF_HISTORICAL_INELIGIBLE"}
    source_result_won = resolution == "HANDOFF_SOURCE_RESULT"
    handoff = historical or source_result_won or resolution in {"HANDOFF_DENY", "HANDOFF_UNLINKED"}
    ready = await _ready(world, engine_for, require_independent_qa=True) if handoff else None
    engine, run, _, consumer, opinion, _, assignment = await _opinion_ready(world, engine_for, finish_qa=True, ready=ready)
    # Seed the immutable coordination facts from before the source submitted its Result.
    request_id, decision_id = uuid4(), uuid4()
    child_id = None
    if handoff:
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            runs = WorkerRunRepository(uow.session)
            input_version, output_version = (await uow.session.execute(text("""
                SELECT input_contract_version,output_contract_version FROM agents.worker_runs WHERE id=:run
            """), {"run": run.id})).one()
            created, _ = await runs.create(NewWorkerRun(
                ORG_A, PRJ_A, run.operation_id, run.task_id, run.worker_definition_version_id, run.context_package_version_id,
                input_version, output_version, attempt_number=100,
            ), spec("worker_run.created"))
            await runs.transition(created, "PREPARING", spec("worker_run.preparation_started"))
            if resolution != "HANDOFF_HISTORICAL_INELIGIBLE":
                await runs.transition(await runs.get(created.id), "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_requested"))
            child_id = created.id
    deny = resolution == "DENY" or handoff and not source_result_won
    params = {"run": run.id, "request": request_id, "decision": decision_id, "manager": assignment,
              "key": str(request_id), "outcome": "APPROVE" if deny or handoff else resolution, "type": "HANDOFF" if handoff else "CONSULTATION"}
    with world.connect() as connection:
        if handoff:
            # Restore the initially granted v2 action after supply_qa switches the fixture through v1.
            connection.execute("""
                UPDATE platform.operation_execution_assignments SET allowed_actions=allowed_actions || ARRAY[%s]::text[] WHERE id=%s
            """, (PlatformAction.RECORD_QA_RESULT_REVIEW.value, assignment))
        assert connection.execute("""
            INSERT INTO agents.worker_coordination_requests(organization_id,project_id,source_worker_run_id,id,task_id,epic_id,
                source_grant_id,request_type,request_payload,request_hash,idempotency_key,requested_at,received_at,correlation_id)
            SELECT w.organization_id,w.project_id,w.id,%(request)s,w.task_id,t.epic_id,g.id,%(type)s::text,
                jsonb_build_object('targetCapability','SYSTEM_ANALYSIS','requestType',%(type)s::text,'projectId',w.project_id,
                    'epicId',t.epic_id,'taskId',w.task_id,'coordinationRequestId',%(request)s::uuid,'sourceWorkerRunId',w.id),
                sha256('coordination fixture'::bytea),%(key)s,
                now(),now(),gen_random_uuid()
            FROM agents.worker_runs w JOIN work.tasks t ON t.id=w.task_id
            JOIN execution.worker_run_grants g ON g.worker_run_id=w.id WHERE w.id=%(run)s
        """, params).rowcount == 1
        if resolution is not None:
            connection.execute("""
                INSERT INTO agents.worker_coordination_manager_decisions(organization_id,project_id,source_worker_run_id,request_id,
                    id,manager_id,outcome,rationale,approved_child_run_id,handoff_disposition_ref)
                VALUES (%s,%s,%s,%s,%s,%s,%s,'Fixture coordination decision',%s,%s)
            """, (ORG_A, PRJ_A, run.id, request_id, decision_id, assignment, params["outcome"], child_id, decision_id if handoff else None))
        if deny:
            cause, = connection.execute("""
                INSERT INTO agents.worker_coordination_policy_decisions(organization_id,project_id,source_worker_run_id,request_id,
                    id,manager_decision_id,manager_outcome,effect,policy_version,reason_code)
                VALUES (%s,%s,%s,%s,%s,%s,'APPROVE','DENY','p1','fixture-denial') RETURNING decision_event_id
            """, (ORG_A, PRJ_A, run.id, request_id, uuid4(), decision_id)).fetchone()
    if child_id is not None and not (historical or source_result_won):
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            runs = WorkerRunRepository(uow.session)
            await runs.transition(await runs.get(child_id), "CANCELLED", spec(
                "worker_run.cancelled", causation_id=cause if resolution == "HANDOFF_DENY" else uuid4(),
                from_status="WAITING_FOR_GATE", to_status="CANCELLED",
            ))
    for _ in range(2):
        consumed = await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A)
        assert consumed.status == "COMPLETED"
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM work.tasks WHERE id=%s", (run.task_id,)).fetchone() == (expected,)
        if handoff:
            expected_operation = "SUCCEEDED" if expected == "COMPLETED" else "RUNNING"
            assert connection.execute("SELECT status FROM operations.operations WHERE id=%s", (run.operation_id,)).fetchone() == (expected_operation,)
        if historical:
            eligible = resolution == "HANDOFF_HISTORICAL_DENY"
            assert connection.execute("""
                SELECT status,started_at FROM agents.worker_runs WHERE id=%s
            """, (child_id,)).fetchone() == ("CANCELLED" if eligible else "PREPARING", None)
            assert connection.execute("""
                SELECT count(*) FROM agents.worker_run_events
                WHERE worker_run_id=%s AND event_type='worker_run.cancelled' AND causation_id=%s
            """, (child_id, cause)).fetchone() == (int(eligible),)
            assert connection.execute("""
                SELECT count(*) FROM audit.audit_events
                WHERE action='WORKER_COORDINATION_DENIED_HANDOFF_RECONCILED' AND object_id=%s
            """, (child_id,)).fetchone() == (int(eligible),)
        if source_result_won:
            assert connection.execute("""
                SELECT child.status,child.started_at,accepted.worker_run_id
                FROM agents.worker_runs child JOIN agents.worker_run_events cancelled ON cancelled.worker_run_id=child.id
                JOIN agents.worker_run_events accepted ON accepted.event_id=cancelled.causation_id
                WHERE child.id=%s AND cancelled.event_type='worker_run.cancelled' AND accepted.event_type='worker_run.completed'
            """, (child_id,)).fetchall() == [("CANCELLED", None, run.id)]
            assert connection.execute("""
                SELECT count(*) FROM agents.worker_coordination_policy_decisions WHERE request_id=%s
            """, (request_id,)).fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM work.task_events WHERE task_id=%s AND event_type='task.completed'",
                                  (run.task_id,)).fetchone() == (int(expected == "COMPLETED"),)


@pytest.mark.parametrize("outcome", ["ACCEPT_FOR_ORCHESTRATION", "REQUIRE_REWORK", "ESCALATE"])
async def test_exact_manager_opinion_consumes_real_verification_and_keeps_rework_separate(world, engine_for, outcome):  # noqa: F811
    engine, run, result, consumer, opinion, _, assignment = await _opinion_ready(world, engine_for, outcome)
    consumed = await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A)
    assert consumed.status == {"ACCEPT_FOR_ORCHESTRATION": "COMPLETED", "REQUIRE_REWORK": "REWORK_REQUIRED", "ESCALATE": "UNVERIFIED"}[outcome]
    assert await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A) == consumed
    with world.connect() as connection:
        if outcome == "REQUIRE_REWORK":
            assert consumed.derived_run_id is not None
            assert connection.execute("SELECT status,derivation_reason,context_package_version_id FROM agents.worker_runs WHERE id=%s",
                                      (consumed.derived_run_id,)).fetchone() == ("CREATED", "REWORK", run.context_package_version_id)
        assert connection.execute("SELECT count(*) FROM agents.worker_results WHERE worker_run_id=%s", (run.id,)).fetchone() == (1,)

    if outcome == "REQUIRE_REWORK":
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM operations.operations WHERE id=%s", (run.operation_id,)).fetchone() == ("RUNNING",)
            workflow, = connection.execute("SELECT workflow_run_id FROM platform.operation_execution_assignments WHERE id=%s", (assignment,)).fetchone()
        control = ManagerWorkerReviewControl(create_session_factory(engine), Policy(), timeout_seconds=2, max_projection_bytes=100_000)
        credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, assignment, uuid4(), utc_now() + timedelta(minutes=1))
        command = AssignedWorkerReviewCommand(run.operation_id, workflow_id_for(run.operation_id), workflow,
            PlatformAction.READ_WORKER_RESULT_REVIEW, run.id, result, receipt_decision_id=opinion.decision_id)
        recovered = await control.execute(credential, command, OperationRef(str(run.operation_id), str(ORG_A), str(PRJ_A)))
        assert recovered == {"operationId": str(run.operation_id), "workerRunId": str(run.id),
                             "workerResultId": str(result), "decisionId": str(opinion.decision_id)}


async def test_rework_preparation_requires_fresh_readiness_and_separate_authority(world, engine_for):  # noqa: F811
    from uuid import UUID

    from ai_res.application.plan_primary_page import prepare_plan_primary_page
    from ai_res.application.worker_dispatch import WorkerGrantScope, worker_grant_policy_request
    from ai_res.platform.ports import Effect

    from .test_plan_primary_producer import _producer
    from .test_plan_worker_grant_policy import _policy
    from .test_repositories import _insert_plan_readiness_decision

    ready = await _ready(world, engine_for)
    binding, = ready[-1]._config.acceptance_policy.bindings
    engine, run, _, consumer, opinion, _, assignment = await _opinion_ready(world, engine_for, "REQUIRE_REWORK", ready=ready)
    consumed = await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A)
    child = consumed.derived_run_id
    assert child is not None
    with world.connect() as connection:
        old, workflow = connection.execute("""
            SELECT decision,workflow_run_id FROM governance.plan_worker_readiness_decisions
            WHERE operation_id=%s ORDER BY ordinal DESC LIMIT 1
        """, (run.operation_id,)).fetchone()
        prior_grant, model = connection.execute("""
            SELECT id,scope_snapshot->>'modelProfileId' FROM execution.worker_run_grants WHERE worker_run_id=%s
        """, (run.id,)).fetchone()
        namespace, = connection.execute("""
            UPDATE platform.operation_execution_assignments
            SET allowed_actions=allowed_actions || ARRAY['plan.record_worker_readiness','plan.materialize_tasks','plan.read_worker_dispatch']
            WHERE id=%s RETURNING namespace
        """, (assignment,)).fetchone()
    producer = _producer(engine, UUID(model))
    scope = dict(organization_id=ORG_A, project_id=PRJ_A, operation_id=run.operation_id, assignment_id=assignment, rework_run_id=child)
    with pytest.raises(ValueError):
        await producer.prepare(**scope, decision_id=old["decisionId"])
    scope["rework_binding"] = binding
    factory = create_session_factory(engine)
    assert await prepare_plan_primary_page(factory, producer, ORG_A, PRJ_A, namespace=namespace, page_size=1, rework_binding=binding) is None
    with pytest.raises(ProblemError) as denied:
        await producer.prepare(**scope, decision_id=old["decisionId"])
    assert denied.value.code == ErrorCode.RESOURCE_NOT_FOUND
    async def store_readiness(outcome="READY"):
        fresh = old | {"decisionId": str(uuid4()), "outcome": outcome}
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await _insert_plan_readiness_decision(uow.session, run.operation_id, assignment, workflow, UUID(old["planItemId"]), fresh)
        return fresh["decisionId"]

    first = await store_readiness()
    other_item = replace(binding, plan_item_id=uuid4())
    assert await prepare_plan_primary_page(
        factory, producer, ORG_A, PRJ_A, namespace=namespace, page_size=1, rework_binding=other_item,
    ) is None
    with pytest.raises(ProblemError) as wrong_scope:
        await producer.prepare(**(scope | {"rework_binding": other_item}), decision_id=first)
    assert wrong_scope.value.code == ErrorCode.RESOURCE_NOT_FOUND
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (child,)).fetchone() == ("CREATED",)
        assert connection.execute("SELECT count(*) FROM execution.worker_run_grants WHERE worker_run_id=%s", (child,)).fetchone() == (0,)
    page = await prepare_plan_primary_page(factory, producer, ORG_A, PRJ_A, namespace=namespace, page_size=1, rework_binding=binding)
    assert page is not None and page.operation_id == run.operation_id
    assert await prepare_plan_primary_page(factory, producer, ORG_A, PRJ_A, namespace=namespace, page_size=1, rework_binding=binding) is None
    prepared = await producer.prepare(**scope, decision_id=first)
    assert prepared.worker_run_id == child and prepared.grant_id != prior_grant
    with world.connect() as connection:
        grant_scope, = connection.execute("SELECT scope_snapshot FROM execution.worker_run_grants WHERE id=%s",
                                           (prepared.grant_id,)).fetchone()
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        child_run = await WorkerRunRepository(uow.session).get(child)
    request = worker_grant_policy_request(child_run, WorkerGrantScope.model_validate(grant_scope), prepared.expires_at)
    await store_readiness("NOT_READY")
    assert (await _policy(engine).decide(request)).effect is Effect.DENY
    with pytest.raises(ProblemError) as stale:
        await producer.prepare(**scope, decision_id=first)
    assert stale.value.code == ErrorCode.RESOURCE_NOT_FOUND
    refreshed = await store_readiness()
    assert (await _policy(engine).decide(request)).effect is Effect.ALLOW
    assert await producer.prepare(**scope, decision_id=refreshed) == prepared
    with world.connect() as connection:
        connection.execute("""
            UPDATE work.plans plan SET last_version=plan.last_version+1 FROM work.plan_versions version
            WHERE (plan.organization_id,plan.project_id,plan.id)=(version.organization_id,version.project_id,version.plan_id)
              AND version.id=%s
        """, (UUID(old["planVersionId"]),))
    assert (await _policy(engine).decide(request)).effect is Effect.DENY
    with pytest.raises(ProblemError) as superseded:
        await producer.prepare(**scope, decision_id=refreshed)
    assert superseded.value.code == ErrorCode.RESOURCE_NOT_FOUND
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (child,)).fetchone() == ("PREPARING",)
        assert connection.execute("SELECT grant_id FROM execution.worker_run_budgets WHERE worker_run_id=%s", (child,)).fetchone() == (
            prepared.grant_id,
        )
        assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", (child,)).fetchone() == (0,)


@pytest.mark.parametrize("outcome", ["ready", "technical_retry", "blocked_retry", "stale_assessment", "expired_lease", "expired_then_blocked"])
async def test_configured_rework_has_own_gate_and_protected_input(world, engine_for, monkeypatch, outcome):  # noqa: F811
    from uuid import UUID

    from ai_res.application import plan_primary_gate
    from ai_res.application.manager_readiness_control import ManagerReadinessControl, PlanWorkerDecisionGrant
    from ai_res.application.manager_readiness_input import ManagerReadinessInputConfig, ManagerReadinessInputControl, PlanReadinessInputGrant
    from ai_res.application.plan_primary_page import prepare_plan_primary_page
    from ai_res.application.plan_primary_producer import PlanPrimaryProducer
    from ai_res.application.worker_input_authority import AuthorizedWorkerFirstInput, WorkerInputModelBinding
    from ai_res.application.worker_input_start import WorkerInputStart
    from ai_res.modules.operations.execution_authority import PlatformExecution
    from ai_res.modules.rules.types import canonical_hash
    from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessDecision

    from .test_repositories import _insert_plan_readiness_decision
    from .test_worker_qa_input import _qa_input_request, _signed_worker_input

    ready = await _ready(world, engine_for)
    engine, _, _, _, source = ready
    binding, = source._config.acceptance_policy.bindings
    _, parent, source_result, consumer, opinion, _, assignment = await _opinion_ready(world, engine_for, "REQUIRE_REWORK", ready=ready)
    rework = await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A)
    child = rework.derived_run_id
    assert child is not None
    with world.connect() as connection:
        prior, workflow = connection.execute("""
            SELECT decision,workflow_run_id FROM governance.plan_worker_readiness_decisions
            WHERE operation_id=%s ORDER BY ordinal DESC LIMIT 1
        """, (parent.operation_id,)).fetchone()
        namespace, = connection.execute("""
            UPDATE platform.operation_execution_assignments
            SET allowed_actions=allowed_actions || ARRAY['plan.record_worker_readiness','plan.materialize_tasks','plan.read_worker_dispatch',
                                                         'plan.read_worker_readiness_input']
            WHERE id=%s RETURNING namespace
        """, (assignment,)).fetchone()
        row = connection.execute("""
            SELECT output_schema_id,output_schema_version,acceptance_schema FROM agents.worker_definition_versions WHERE id=%s
        """, (parent.worker_definition_version_id,)).fetchone()

    factory = create_session_factory(engine)
    fresh = prior | {"decisionId": str(uuid4())}
    if outcome == "ready":
        class InputPolicy:
            async def authorize(self, binding):
                return PlanReadinessInputGrant(binding, utc_now() + timedelta(seconds=10), "p1", True)

            async def revalidate(self, session, grant):
                return True

        config = ManagerReadinessInputConfig(
            binding, parent.worker_definition_version_id, parent.context_package_version_id, prior["semanticPolicyVersion"], 4096,
        )
        readiness_input = ManagerReadinessInputControl(factory, InputPolicy(), config, timeout_seconds=2)
        credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, assignment, uuid4(), utc_now() + timedelta(minutes=1))
        tenant = OperationRef(str(parent.operation_id), str(ORG_A), str(PRJ_A))
        execution = PlatformExecution(tenant, uuid4())
        attached = await readiness_input.read(credential, execution, workflow_id_for(parent.operation_id), workflow)
        assert attached["status"] == "AVAILABLE" and attached["reworkWorkerRunId"] == str(child)
        root_input = {key: value for key, value in attached.items() if key not in {"reworkWorkerRunId", "inputSha256"}}
        assert attached["inputSha256"] != canonical_hash(root_input)
        assert await readiness_input.read(credential, execution, workflow_id_for(parent.operation_id), workflow) == attached

        class DecisionPolicy:
            async def authorize(self, assigned):
                return PlanWorkerDecisionGrant(assigned, "p1", prior["semanticPolicyVersion"], utc_now() + timedelta(seconds=10))

            async def revalidate(self, session, grant):
                return True

        controller = ManagerReadinessControl(factory, DecisionPolicy(), timeout_seconds=2)

        async def record(decision, input_hash):
            return await controller.record(
                credential, execution, workflow_id_for(parent.operation_id), workflow,
                PlanWorkerReadinessDecision.model_validate(decision), input_control=readiness_input, input_hash=input_hash,
            )

        with pytest.raises(ProblemError) as stale:
            await record(fresh, canonical_hash(root_input))
        assert stale.value.code == ErrorCode.RESOURCE_NOT_FOUND
        with pytest.raises(ProblemError) as reused:
            await record(prior, attached["inputSha256"])
        assert reused.value.code == ErrorCode.AGGREGATE_VERSION_CONFLICT
        check_binding = readiness_input.ensure_matches_decision

        with monkeypatch.context() as faults:
            skewed_derivation_time = utc_now() + timedelta(minutes=1)

            async def future_derivation(*args, **kwargs):
                observed = await check_binding(*args, **kwargs)
                return replace(observed, decision_after=skewed_derivation_time)

            faults.setattr(readiness_input, "ensure_matches_decision", future_derivation)
            with pytest.raises(ProblemError) as timestamp:
                await record(fresh, attached["inputSha256"])
        assert timestamp.value.code == ErrorCode.DEPENDENCY_UNAVAILABLE
        recorded = await record(fresh, attached["inputSha256"])
        assert recorded.decision_id == UUID(fresh["decisionId"]) and await record(fresh, attached["inputSha256"]) == recorded
        assert await readiness_input.read(credential, execution, workflow_id_for(parent.operation_id), workflow) == {
            "operationId": str(parent.operation_id), "status": "WAITING",
        }
    else:
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await _insert_plan_readiness_decision(uow.session, parent.operation_id, assignment, workflow, UUID(prior["planItemId"]), fresh)
    producer = PlanPrimaryProducer(factory, source._policy, source._config, verification_mechanism=source._mechanism)
    async def scan(*, after=None):
        return await prepare_plan_primary_page(
            factory, producer, ORG_A, PRJ_A, namespace=namespace, page_size=1, after=after,
            error_retry_delay=timedelta(0), rework_binding=binding, candidate_timeout_seconds=2,
        )

    if outcome == "ready":
        async def fail_candidate(**kwargs):
            raise TimeoutError("test candidate timeout")

        with monkeypatch.context() as faults:
            faults.setattr(producer, "prepare", fail_candidate)
            deferred = await scan()
        assert deferred is not None and deferred.operation_id == parent.operation_id
        assert await scan(after=deferred) is None

    if outcome in {"expired_lease", "expired_then_blocked"}:
        prepared = await producer.prepare(
            organization_id=ORG_A, project_id=PRJ_A, operation_id=parent.operation_id, assignment_id=assignment,
            decision_id=fresh["decisionId"], rework_run_id=child, rework_binding=binding,
        )
        short_lease = PlanPrimaryProducer(
            factory, source._policy, replace(source._config, lease_lifetime=timedelta(seconds=2)),
            verification_mechanism=source._mechanism,
        )
        old = await short_lease.evaluate(prepared, assignment_id=assignment)
        assert old.dispatch is not None
        assert await scan() is None
        with world.connect() as connection:
            connection.execute("""
                SELECT pg_sleep(greatest(0, extract(epoch FROM expires_at-clock_timestamp())) + 0.05)
                FROM execution.readiness_dispatch_leases WHERE evaluation_id=%s
            """, (old.evaluation_id,))
        if outcome == "expired_lease":
            assert any(cursor is not None for cursor in await gather(scan(), scan()))
        else:
            from types import SimpleNamespace

            with monkeypatch.context() as faults:
                faults.setattr(plan_primary_gate, "evaluate_rules", lambda *args, **kwargs:
                               SimpleNamespace(status=plan_primary_gate.EvaluationStatus.BLOCKED))
                assert await scan() is not None
            with world.connect() as connection:
                status, blocked_evaluation = connection.execute("""
                    SELECT status,latest_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s
                """, (child,)).fetchone()
            assert status == "BLOCKED"
            assert (await producer.evaluate(prepared, assignment_id=assignment, previous_evaluation_id=blocked_evaluation)).dispatch is not None
        with world.connect() as connection:
            event, = connection.execute("""
                SELECT data FROM execution.readiness_evaluation_events
                WHERE evaluation_id=%s AND event_type='readiness_evaluation.stale'
            """, (old.evaluation_id,)).fetchone()
        with world.connect("ai_res_platform_api") as connection:
            assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,20,1)", (
                old.dispatch.assignment_id, parent.operation_id, workflow, child, old.evaluation_id, prepared.grant_id,
                namespace, f"worker-run-{child}", b"o" * 32,
            )).fetchone() == (False,)
        assert event["outcome"] == "STALE" and event["supersededBy"] != str(old.evaluation_id)
    elif outcome in {"ready", "stale_assessment"}:
        assert await scan() is not None
    else:
        with monkeypatch.context() as faults:
            if outcome == "technical_retry":
                def invalid_rules(*args, **kwargs):
                    raise ValueError("test rules evaluator failure")
                faults.setattr(plan_primary_gate, "evaluate_rules", invalid_rules)
            else:
                from types import SimpleNamespace

                faults.setattr(plan_primary_gate, "evaluate_rules", lambda *args, **kwargs:
                               SimpleNamespace(status=plan_primary_gate.EvaluationStatus.BLOCKED))
            prepared = await producer.prepare(
                organization_id=ORG_A, project_id=PRJ_A, operation_id=parent.operation_id, assignment_id=assignment,
                decision_id=fresh["decisionId"], rework_run_id=child, rework_binding=binding,
            )
            failed = await producer.evaluate(prepared, assignment_id=assignment)
            assert failed.dispatch is None
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM execution.readiness_dispatch_leases WHERE worker_run_id=%s", (child,)).fetchone() == (0,)
        if outcome == "technical_retry":
            assert await scan() is not None
        else:
            assert await scan() is None
            assert (await producer.evaluate(prepared, assignment_id=assignment, previous_evaluation_id=failed.evaluation_id)).dispatch is not None

    from ai_res.orchestration.worker_execution import WorkerDispatch

    with world.connect() as connection:
        current = connection.execute("""
            SELECT a.id,a.evaluation_id,a.grant_id,e.evaluation_number
            FROM platform.worker_dispatch_assignments a
            JOIN execution.readiness_evaluations e ON (e.worker_run_id,e.id)=(a.worker_run_id,a.evaluation_id)
            JOIN agents.worker_runs w ON (w.id,w.latest_readiness_evaluation_id)=(a.worker_run_id,a.evaluation_id)
            WHERE a.worker_run_id=%s AND e.gate_outcome='READY'
        """, (child,)).fetchall()
    assert len(current) == 1
    dispatch_id, evaluation_id, grant_id, evaluation_number = current[0]
    expected_number = {"technical_retry": 2, "blocked_retry": 2, "expired_lease": 2, "expired_then_blocked": 3}
    assert evaluation_number == expected_number.get(outcome, 1)
    if outcome in {"expired_lease", "expired_then_blocked"}:
        assert grant_id == prepared.grant_id
        assert event["supersededBy"] == str(evaluation_id if outcome == "expired_lease" else blocked_evaluation)
        with world.connect() as connection:
            assignments = connection.execute("""
                SELECT id,grant_id FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s
            """, (child,)).fetchall()
        assert set(assignments) == {(old.dispatch.assignment_id, grant_id), (dispatch_id, grant_id)}
    assert await scan() is None
    dispatch = WorkerDispatch(parent.operation_id, child, dispatch_id, evaluation_id, grant_id)
    digest = b"d" * 32
    with world.connect("ai_res_platform_api") as connection:
        assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,20,1)", (
            dispatch_id, parent.operation_id, workflow, child, evaluation_id, grant_id, namespace, f"worker-run-{child}", digest,
        )).fetchone() == (True,)
    authority, issuer, ttl = _signed_worker_input(engine, create_session_factory(engine_for("ai_res_worker_platform_api")))
    request = _qa_input_request(dispatch)
    token = issuer.issue_bound(request, assignment_id=dispatch_id, ttl=ttl, task_token_digest=digest)
    first = await authority.authorize(child, token, request.body, method="POST", path=request.path.encode(), query=b"")
    assert isinstance(first, AuthorizedWorkerFirstInput)
    start = WorkerInputStart(
        factory, WorkerContracts.from_file(SCHEMA), WorkerOutputContracts({(row[0], row[1]): row[2]}), source,
        lease_lifetime=timedelta(minutes=2), facts_in_session=source.load_in_session,
    )
    prepared_start = await start.prepare(first)
    model = WorkerInputModelBinding(source._config.model_profile_id, 1, 64, 1)
    if outcome == "stale_assessment":
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            newer = fresh | {"decisionId": str(uuid4()), "outcome": "NOT_READY"}
            await _insert_plan_readiness_decision(uow.session, parent.operation_id, assignment, workflow, UUID(prior["planItemId"]), newer)
        with pytest.raises(ProblemError):
            await start.confirm(prepared_start, model, admission_expires_at=utc_now() + ttl)
        with world.connect() as connection:
            assert connection.execute("SELECT status,started_with_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s",
                                      (child,)).fetchone() == ("WAITING_FOR_GATE", None)
            assert connection.execute("SELECT count(*) FROM execution.worker_result_input_scopes WHERE worker_run_id=%s",
                                      (child,)).fetchone() == (0,)
        return

    await start.confirm(prepared_start, model, admission_expires_at=utc_now() + ttl)
    with world.connect() as connection:
        assert connection.execute("SELECT status,started_with_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s",
                                  (child,)).fetchone() == ("RUNNING", evaluation_id)
        envelope, = connection.execute("SELECT worker_envelope FROM execution.worker_result_input_scopes WHERE worker_run_id=%s",
                                       (child,)).fetchone()
        assert envelope["runPurpose"] == "PRIMARY" and envelope["parentWorkerRunId"] == str(parent.id)
        assert "reviewId" not in envelope and "coordinationRequestId" not in envelope
        assert str(source_result) not in canonical_json(envelope)
    replay = await authority.resume_first(first)
    stored = await authority.read_authorized_primary_envelope(replay, contracts=WorkerContracts.from_file(SCHEMA), model=model)
    assert stored is not None and stored.envelope == envelope


@pytest.mark.parametrize("case", ["missing_qa", "unknown_disagreement"])
async def test_opinion_alone_or_unknown_disagreement_never_completes_or_materializes_rework(world, engine_for, case):  # noqa: F811
    _, run, _, consumer, opinion, _, _ = await _opinion_ready(
        world, engine_for, "REQUIRE_REWORK" if case == "unknown_disagreement" else "ACCEPT_FOR_ORCHESTRATION",
        with_qa=case != "missing_qa", qa_outcome="PASS",
    )
    consumed = await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A)
    assert consumed.status == "UNVERIFIED" and consumed.derived_run_id is None
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM agents.worker_runs WHERE derived_from_worker_run_id=%s AND derivation_reason='REWORK'",
                                  (run.id,)).fetchone() == (0,)


async def test_submission_resweep_does_not_stale_an_already_recorded_manager_opinion(world, engine_for):  # noqa: F811
    _, run, _, consumer, opinion, snapshot, _ = await _opinion_ready(world, engine_for)
    with world.connect() as connection:
        event, = connection.execute("SELECT event_id FROM agents.worker_run_events "
                                    "WHERE worker_run_id=%s AND event_type='worker_run.result_submitted'", (run.id,)).fetchone()
    projected = await consumer.project_submission(event, organization_id=ORG_A, project_id=PRJ_A)
    assert projected.status == "REVIEW_PENDING"
    with world.connect() as connection:
        assert connection.execute("SELECT row_version FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == (snapshot["workerRunVersion"],)
    assert (await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A)).status == "COMPLETED"


@pytest.mark.parametrize("case", ["verification", "run_version", "assignment", "policy"])
async def test_consumption_rejects_stale_verification_run_or_revoked_authority(world, engine_for, case):  # noqa: F811
    engine, run, result, consumer, opinion, snapshot, assignment = await _opinion_ready(world, engine_for)
    if case == "assignment":
        with world.connect() as connection:
            connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=%s", (assignment,))
        assert await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A) is None
        return
    if case == "policy":
        consumer._policy.mode = "revoked"
    else:
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            if case == "run_version":
                runs = WorkerRunRepository(uow.session)
                current = await runs.get(run.id)
                await runs.transition(current, "QA_PENDING", spec("worker_run.qa_requested", data={"reviewId": snapshot["qaReviewId"]}))
            else:
                from uuid import UUID
                await record_worker_verification(uow.session, VerificationAssessment(
                    id=uuid4(), source_result_id=result, mode=VerificationMode.ELEVATED, risk=RiskTier.UNKNOWN,
                    review_id=UUID(snapshot["qaReviewId"]), independent_qa_required=True,
                ), correlation_id=uuid4())
    with pytest.raises(ProblemError):
        await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A)
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone()[0] in {"REVIEW_PENDING", "QA_PENDING"}


async def test_missing_policy_is_not_a_working_consumer(world, engine_for):  # noqa: F811
    engine, _, _, _, source = await _ready(world, engine_for)
    from ai_res.worker_contracts.output import WorkerOutputContracts
    with pytest.raises(ValueError):
        _consumer(engine, WorkerOutputContracts({}), None)


async def test_unmatched_submission_and_decision_never_mutate_domain(world, engine_for):  # noqa: F811
    engine, run, _, _, source = await _ready(world, engine_for)
    from ai_res.worker_contracts.output import WorkerOutputContracts
    consumer = _consumer(engine, WorkerOutputContracts({}), SyntheticPolicy())
    for command in (consumer.project_submission, consumer.consume_decision):
        assert await command(uuid4(), organization_id=ORG_A, project_id=PRJ_A) is None
    assert await consumer.process_page(organization_id=ORG_A, project_id=PRJ_A, stage="SUBMISSION", after=None, page_size=2) is None
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (run.id,)).fetchone() == ("WAITING_FOR_GATE",)


@pytest.mark.parametrize("size", [0, -1, 11, True])
async def test_page_scope_has_explicit_bounds(world, engine_for, size):  # noqa: F811
    engine, _, _, _, _ = await _ready(world, engine_for)
    from ai_res.worker_contracts.output import WorkerOutputContracts
    consumer = _consumer(engine, WorkerOutputContracts({}), SyntheticPolicy())
    with pytest.raises(ValueError):
        await consumer.process_page(organization_id=ORG_A, project_id=PRJ_A, stage="SUBMISSION", after=None, page_size=size)
