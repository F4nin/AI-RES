"""Synthetic native issuance and actual PG lifecycle; no paid/model acceptance claim."""

from dataclasses import replace
from datetime import timedelta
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
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.modules.worker_verification.decision import RiskTier, VerificationMode
from ai_res.orchestration.contracts import OperationRef, workflow_id_for
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import ServiceName
from ai_res.platform.problems import ProblemError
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


async def _submitted(pg, make_engine):
    engine, run, _, first, source = await _ready(pg, make_engine)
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


async def _opinion_ready(pg, make_engine, outcome="ACCEPT_FOR_ORCHESTRATION", *, with_qa=True, qa_outcome=None):
    engine, run, result, event, outputs, assignment, workflow = await _submitted(pg, make_engine)
    consumer = _consumer(engine, outputs, SyntheticPolicy())
    await consumer.project_submission(event, organization_id=ORG_A, project_id=PRJ_A)
    command = AssignedWorkerReviewCommand(run.operation_id, workflow_id_for(run.operation_id), workflow,
                                          PlatformAction.READ_WORKER_RESULT_REVIEW, run.id, result)
    if with_qa:
        await supply_qa(pg, engine, command, outcome=qa_outcome or ("FAIL" if outcome == "REQUIRE_REWORK" else "PASS"))
    control = ManagerWorkerReviewControl(create_session_factory(engine), Policy(), timeout_seconds=2, max_projection_bytes=100_000)
    credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, assignment, uuid4(), utc_now() + timedelta(minutes=1))
    tenant = OperationRef(str(run.operation_id), str(ORG_A), str(PRJ_A))
    snapshot = await control.execute(credential, command, tenant)
    opinion = decision(snapshot, outcome=outcome)
    await control.execute(credential, replace(command, action=PlatformAction.RECORD_WORKER_RESULT_REVIEW, decision=opinion), tenant)
    return engine, run, result, consumer, opinion, snapshot, assignment


@pytest.mark.parametrize("outcome", ["ACCEPT_FOR_ORCHESTRATION", "REQUIRE_REWORK", "ESCALATE"])
async def test_exact_manager_opinion_consumes_real_verification_and_keeps_rework_separate(world, engine_for, outcome):  # noqa: F811
    engine, run, _, consumer, opinion, _, _ = await _opinion_ready(world, engine_for, outcome)
    consumed = await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A)
    assert consumed.status == {"ACCEPT_FOR_ORCHESTRATION": "COMPLETED", "REQUIRE_REWORK": "REWORK_REQUIRED", "ESCALATE": "UNVERIFIED"}[outcome]
    assert await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A) == consumed
    with world.connect() as connection:
        if outcome == "REQUIRE_REWORK":
            assert consumed.derived_run_id is not None
            assert connection.execute("SELECT status,derivation_reason,context_package_version_id FROM agents.worker_runs WHERE id=%s",
                                      (consumed.derived_run_id,)).fetchone() == ("CREATED", "REWORK", run.context_package_version_id)
        assert connection.execute("SELECT count(*) FROM agents.worker_results WHERE worker_run_id=%s", (run.id,)).fetchone() == (1,)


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
