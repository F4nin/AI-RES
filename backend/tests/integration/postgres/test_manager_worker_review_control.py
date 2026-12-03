"""NCP-30 trusted tenant Backend with synthetic Manager credentials and real PostgreSQL."""

from asyncio import Event, gather, wait_for
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import yaml
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError
from sqlalchemy import text

from ai_res.application import manager_worker_review_control as review_module
from ai_res.application.context import context_evidence_refs
from ai_res.application.manager_worker_review_control import (
    AssignedWorkerReviewCommand,
    ManagerWorkerReviewControl,
    ManagerWorkerReviewDecision,
    WorkerReviewPolicyGrant,
)
from ai_res.application.plan_acceptance_policy import AcceptanceVerificationMethod, PlanAcceptanceBinding, PlanAcceptancePolicy
from ai_res.application.plan_verification_plan import PlanVerificationConfig, record_plan_verification_plan
from ai_res.application.worker_dispatch import WorkerGrantScope, authorize_worker_grant, record_worker_grant
from ai_res.application.worker_reviews import record_independent_review, schedule_worker_review
from ai_res.db.cas import canonical_json
from ai_res.db.session import create_session_factory
from ai_res.llm.budget import Budget
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.iam.platform_credentials import PlatformAction, VerifiedPlatformCredential
from ai_res.modules.readiness.repository import NewCheck
from ai_res.modules.rules.types import canonical_hash
from ai_res.modules.tasks.plan_versions import PlanSnapshot
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.orchestration.contracts import OperationRef, workflow_id_for
from ai_res.platform.clock import utc_now
from ai_res.platform.manager_worker_review_contract import (
    MANAGER_WORKER_REVIEW_REASON_CODES,
    ManagerWorkerReviewReceipt,
    ManagerWorkerReviewSnapshot,
)
from ai_res.platform.ports import Effect, PolicyDecision, ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

from .conftest import seed_worker_definition_version
from .test_plan_primary_producer import _assignment, _producer
from .test_plan_worker_grant_policy import _policy_fixture
from .test_repositories import ORG_A, PRJ_A, engine_for, evaluation, seed_dispatch_evidence, spec, tenant_uow, world  # noqa: F401
from .test_worker_result_service import _OUTPUT, _OUTPUT_REF, SCHEMA, store_worker_result, valid_result

pytestmark = pytest.mark.postgres
READ = "manager.read_worker_result_review"
RECORD = "manager.record_worker_result_review"


class Policy:
    def __init__(self):
        self.mode = "allow"
        self.on_authorize = None

    async def authorize(self, binding):
        if self.on_authorize is not None:
            await self.on_authorize(binding)
        if self.mode == "unavailable":
            raise ConnectionError("private Policy failure")
        if self.mode == "deny":
            return None
        return WorkerReviewPolicyGrant(
            binding=binding, policy_version="review-policy-v1", expires_at=utc_now() + timedelta(seconds=20),
            allowed_evidence_refs=frozenset(binding.evidence_version_ids), allowed_proposal_targets=frozenset(),
            allow_result_payloads=True,
        )

    async def revalidate(self, session, grant):
        return self.mode != "revoked"


async def scenario(world, engine_for, *, with_plan=False, omit_checksum=False, fixture_number=1):  # noqa: F811
    engine, operation, run, context, profile, manager, workflow_run = await _policy_fixture(world, engine_for, fixture_number=fixture_number)
    assignment = await _assignment(engine, operation)
    if with_plan:
        with world.connect() as connection:
            qa_definition = seed_worker_definition_version(connection, role="QUALITY_ASSURANCE", output_schema_id="qa.output",
                acceptance_schema={"type": "object", "required": ["outcome"]})
            actor, = connection.execute("SELECT id FROM iam.users ORDER BY id LIMIT 1").fetchone()
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            qa_context = await ContextRepository(uow.session).save(context.manifest, actor, package_id=None, expected_version=None)
            plan_data = await uow.session.scalar(text("SELECT snapshot FROM work.plan_versions WHERE id=:id"), {"id": UUID(manager["planVersionId"])})
            item = PlanSnapshot.model_validate(plan_data).items[0]
            binding = PlanAcceptanceBinding(UUID(manager["planVersionId"]), manager["planHash"], item.id,
                canonical_hash(list(item.acceptance_criteria)), (AcceptanceVerificationMethod.INDEPENDENT_QA,) * len(item.acceptance_criteria))
            acceptance = PlanAcceptancePolicy("review-acceptance-v1", (binding,)).resolve(
                plan_version_id=binding.plan_version_id, plan_hash=binding.plan_hash, item=item)
            assert acceptance is not None
            await record_plan_verification_plan(uow.session, worker_run_id=run.id, acceptance=acceptance,
                config=PlanVerificationConfig("review-verification-v1", qa_definition, qa_context.version_id, profile,
                    "INTERNAL", "EXTERNAL", "qa-budget-v1", Budget(5000, Decimal("0.5"), "USD"), "synthetic-post-result-review-v1"),
                correlation_id=uuid4())
    authority = await _producer(engine, profile).prepare(
        organization_id=ORG_A, project_id=PRJ_A, operation_id=operation, assignment_id=assignment,
        decision_id=manager["decisionId"],
    )
    with world.connect() as connection:
        # This fixture supplies an already executed legacy Worker, then assigns
        # Plan v2 review. Native first-entry transport is outside these tests.
        connection.execute("""
            UPDATE platform.operation_execution_assignments SET workflow_contract_version=1,
                allowed_actions=ARRAY['operation.acknowledge_start']::text[] WHERE id=%s
        """, (assignment,))
        grant_hash, = connection.execute("SELECT encode(scope_hash,'hex') FROM execution.worker_run_grants WHERE id=%s", (authority.grant_id,)).fetchone()
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        runs = WorkerRunRepository(uow.session)
        current = await runs.get(run.id)
        assert current is not None
        item = manager["planItemId"]
        gate = await seed_dispatch_evidence(uow.session, replace(
            evaluation(run.id), context_package_version_id=context.version_id, output_contract_version="1.1",
            plan_version_id=UUID(manager["planVersionId"]), grant_snapshot_ref={"id": str(authority.grant_id), "scopeHash": grant_hash},
        ), [NewCheck("OUTPUT", "PASS", "INFO", details={"verificationMethods": {f"{item}:1": "INDEPENDENT_QA"}})],
            output_hash=_OUTPUT.fingerprint(_OUTPUT_REF))
        await runs.start(current, gate, spec("worker_run.started"))
        current = await runs.get(run.id)
        await runs.transition(current, "RUNNING", spec("worker_run.resumed"))
        current = await runs.get(run.id)
        payload = valid_result(current)
        payload["findings"][0]["evidenceRefs"] = context_evidence_refs(context)
        if omit_checksum:
            for ref in payload["findings"][0]["evidenceRefs"]:
                ref.pop("checksum")
        result = await store_worker_result(uow.session, WorkerContracts.from_file(SCHEMA), current, payload)
        await runs.transition(current, "RESULT_SUBMITTED", spec("worker_run.result_submitted"), result_ref={"id": str(result)})
        for status, event in (("VALIDATING", "worker_run.validation_completed"), ("REVIEW_PENDING", "worker_run.review_requested")):
            current = await runs.get(run.id)
            await runs.transition(current, status, spec(event))
    with world.connect() as connection:
        connection.execute("""
            UPDATE platform.operation_execution_assignments SET workflow_contract_version=2,allowed_actions=%s::text[] WHERE id=%s
        """, ([READ, RECORD], assignment))
    policy = Policy()
    control = ManagerWorkerReviewControl(create_session_factory(engine), policy, timeout_seconds=2, max_projection_bytes=100_000)
    credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, assignment, uuid4(), utc_now() + timedelta(minutes=1))
    command = AssignedWorkerReviewCommand(operation, workflow_id_for(operation), workflow_run, PlatformAction(READ), run.id, result)
    tenant = OperationRef(str(operation), str(ORG_A), str(PRJ_A))
    return engine, control, policy, credential, command, tenant


def decision(snapshot, **overrides):
    return ManagerWorkerReviewDecision.model_validate({
        "decisionId": str(uuid4()), "inputHash": snapshot["inputHash"], "expectedWorkerRunVersion": snapshot["workerRunVersion"],
        "workerRunId": snapshot["workerRunId"], "workerResultId": snapshot["workerResultId"],
        "contextPackageVersionId": snapshot["contextPackageVersionId"], "qaReviewId": snapshot["qaReviewId"],
        "outcome": "ACCEPT_FOR_ORCHESTRATION", "evidenceRefs": [snapshot["reviewInput"]["evidenceRefs"][0]["versionId"]],
        "rationale": "The supplied criteria have supporting evidence.", "reasonCodes": ["ACCEPTANCE_CRITERIA_SATISFIED"],
    } | overrides)


def validate_wire(name, payload):
    path = Path(__file__).resolve().parents[4] / "docs/architecture/AI_RES_Manager_Worker_Result_Review_Internal_API_v1.0.yaml"
    document = yaml.safe_load(path.read_text())
    schema = {"$ref": f"#/components/schemas/{name}", "components": document["components"]}
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(payload)
    return document


async def test_assigned_review_preserves_unknown_qa_and_replays_atomically(world, engine_for):  # noqa: F811
    _, control, _, credential, command, tenant = await scenario(world, engine_for)
    snapshot = await control.execute(credential, command, tenant)
    canonical = validate_wire("ReviewSnapshot", snapshot)
    assert ManagerWorkerReviewSnapshot.model_validate(snapshot).worker_run_id == command.worker_run_id
    assert set(canonical["components"]["schemas"]["ReasonCode"]["enum"]) == MANAGER_WORKER_REVIEW_REASON_CODES
    assert snapshot["qaReviewId"] is None and snapshot["reviewInput"]["qa"] is None
    assert snapshot["reviewInput"]["verificationPlan"] == {
        "riskTier": "UNKNOWN", "verificationMode": "CRITICAL", "independentQaRequired": True, "verificationPlanHash": None,
    }
    assert "validation" not in snapshot["reviewInput"]["sourceResult"]
    proposal = decision(snapshot)
    validate_wire("Decision", proposal.model_dump(by_alias=True, mode="json"))
    record = replace(command, action=PlatformAction(RECORD), decision=proposal)
    first, replay = await gather(control.execute(credential, record, tenant), control.execute(credential, record, tenant))
    assert first == replay == {"operationId": tenant.operation_id, "decisionId": str(proposal.decision_id), "outcome": proposal.outcome}
    validate_wire("DecisionReceipt", first)
    assert ManagerWorkerReviewReceipt.model_validate(first).decision_id == proposal.decision_id
    with world.connect() as connection:
        assert connection.execute("SELECT verification_status,qa_outcome FROM governance.manager_worker_result_decisions").fetchall() == [("UNVERIFIED", None)]
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='MANAGER_WORKER_RESULT_REVIEW_RECORDED'").fetchone() == (1,)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (command.worker_run_id,)).fetchone() == ("REVIEW_PENDING",)
    with pytest.raises(ProblemError) as changed:
        await control.execute(credential, replace(record, decision=proposal.model_copy(update={"rationale": "Different conclusion"})), tenant)
    assert changed.value.code is ErrorCode.VERSION_CONFLICT


async def test_exact_receipt_replay_after_terminal_source_still_requires_current_authority(world, engine_for):  # noqa: F811
    _, control, policy, credential, command, tenant = await scenario(world, engine_for)
    snapshot = await control.execute(credential, command, tenant)
    proposal = decision(snapshot)
    record = replace(command, action=PlatformAction(RECORD), decision=proposal)
    receipt = await control.execute(credential, record, tenant)
    with world.connect() as connection:
        # Simulate the separate trusted consumer after the immutable opinion.
        connection.execute("""UPDATE agents.worker_runs SET status='UNVERIFIED',finished_at=clock_timestamp(),row_version=row_version+1
            WHERE id=%s""", (command.worker_run_id,))
    assert await control.execute(credential, record, tenant) == receipt
    recovery = replace(command, receipt_decision_id=proposal.decision_id)
    recovered = await control.execute(credential, recovery, tenant)
    assert recovered == {"operationId": tenant.operation_id, "workerRunId": str(command.worker_run_id),
                         "workerResultId": str(command.worker_result_id), "decisionId": str(proposal.decision_id)}
    for denied in (command, replace(recovery, receipt_decision_id=uuid4()), replace(recovery, worker_result_id=uuid4()),
                   replace(recovery, workflow_run_id=uuid4()), replace(record, decision=decision(snapshot)),
                   replace(record, decision=proposal.model_copy(update={"expected_worker_run_version": snapshot["workerRunVersion"] + 1})),
                   replace(record, decision=proposal.model_copy(update={"rationale": "Changed opinion"}))):
        with pytest.raises(ProblemError):
            await control.execute(credential, denied, tenant)
    with world.connect() as connection:
        connection.execute("UPDATE platform.operation_execution_assignments SET allowed_actions=ARRAY[%s]::text[] WHERE id=%s",
                           (READ, credential.assignment_id))
    with pytest.raises(ProblemError) as denied:
        await control.execute(credential, recovery, tenant)
    assert denied.value.code is ErrorCode.RESOURCE_NOT_FOUND
    with world.connect() as connection:
        connection.execute("UPDATE platform.operation_execution_assignments SET allowed_actions=ARRAY[%s,%s]::text[] WHERE id=%s",
                           (READ, RECORD, credential.assignment_id))
    policy.mode = "revoked"
    with pytest.raises(ProblemError) as denied:
        await control.execute(credential, recovery, tenant)
    assert denied.value.code is ErrorCode.RESOURCE_NOT_FOUND
    with pytest.raises(ProblemError) as denied:
        await control.execute(credential, record, tenant)
    assert denied.value.code is ErrorCode.RESOURCE_NOT_FOUND
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.manager_worker_result_decisions").fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='MANAGER_WORKER_RESULT_REVIEW_RECORDED'").fetchone() == (1,)


async def test_concurrent_decision_id_collision_on_different_operations_is_conflict(world, engine_for, monkeypatch):  # noqa: F811
    first = await scenario(world, engine_for)
    second = await scenario(world, engine_for, fixture_number=2)
    _, control_a, _, credential_a, command_a, tenant_a = first
    _, control_b, policy_b, credential_b, command_b, tenant_b = second
    snapshot_a = await control_a.execute(credential_a, command_a, tenant_a)
    snapshot_b = await control_b.execute(credential_b, command_b, tenant_b)
    proposal_a = decision(snapshot_a)
    proposal_b = decision(snapshot_b, decisionId=str(proposal_a.decision_id))
    entered, second_authorized, release = Event(), Event(), Event()
    original = review_module.record_worker_verification

    async def pause_first(session, assessment, **kwargs):
        if assessment.source_result_id == command_a.worker_result_id:
            entered.set()
            await release.wait()
        return await original(session, assessment, **kwargs)

    async def observe_second(_binding):
        second_authorized.set()

    monkeypatch.setattr(review_module, "record_worker_verification", pause_first)
    policy_b.on_authorize = observe_second

    async def run_first():
        return await control_a.execute(credential_a, replace(command_a, action=PlatformAction(RECORD), decision=proposal_a), tenant_a)

    async def run_second():
        await entered.wait()
        try:
            return await control_b.execute(credential_b, replace(command_b, action=PlatformAction(RECORD), decision=proposal_b), tenant_b)
        finally:
            release.set()

    async def release_serialized_request():
        # An unfenced request can pass its absent-row check and win the insert.
        # A fenced request waits before source locks, so permit the first commit.
        try:
            await wait_for(second_authorized.wait(), timeout=0.5)
            await wait_for(release.wait(), timeout=0.5)
        except TimeoutError:
            release.set()

    outcomes = await gather(run_first(), run_second(), release_serialized_request(), return_exceptions=True)
    assert isinstance(outcomes[0], dict)
    assert isinstance(outcomes[1], ProblemError) and outcomes[1].code is ErrorCode.VERSION_CONFLICT
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.manager_worker_result_decisions").fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM governance.worker_result_verifications").fetchone() == (1,)


@pytest.mark.parametrize("mode,code", [("deny", ErrorCode.RESOURCE_NOT_FOUND), ("revoked", ErrorCode.RESOURCE_NOT_FOUND),
                                      ("unavailable", ErrorCode.POLICY_ENGINE_UNAVAILABLE)])
async def test_review_policy_never_returns_payload_without_current_permission(world, engine_for, mode, code):  # noqa: F811
    _, control, policy, credential, command, tenant = await scenario(world, engine_for)
    policy.mode = mode
    with pytest.raises(ProblemError) as refused:
        await control.execute(credential, command, tenant)
    assert refused.value.code is code and "private Policy" not in str(refused.value)


async def test_review_denies_foreign_stale_and_revoked_assignment(world, engine_for):  # noqa: F811
    _, control, policy, credential, command, tenant = await scenario(world, engine_for)
    for override in ({"worker_result_id": uuid4()}, {"worker_run_id": uuid4()}, {"workflow_run_id": uuid4()}):
        with pytest.raises(ProblemError) as hidden:
            await control.execute(credential, replace(command, **override), tenant)
        assert hidden.value.code is ErrorCode.RESOURCE_NOT_FOUND
    snapshot = await control.execute(credential, command, tenant)
    for overrides in ({"inputHash": "f" * 64}, {"expectedWorkerRunVersion": snapshot["workerRunVersion"] + 1},
                      {"contextPackageVersionId": str(uuid4())}, {"qaReviewId": str(uuid4())}, {"evidenceRefs": [str(uuid4())]}):
        with pytest.raises(ProblemError):
            await control.execute(credential, replace(command, action=PlatformAction(RECORD), decision=decision(snapshot, **overrides)), tenant)

    async def revoke(_binding):
        with world.connect() as connection:
            connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=%s", (credential.assignment_id,))
    policy.on_authorize = revoke
    with pytest.raises(ProblemError) as hidden:
        await control.execute(credential, command, tenant)
    assert hidden.value.code is ErrorCode.RESOURCE_NOT_FOUND


async def test_review_audit_failure_rolls_back_opinion_and_verification(world, engine_for, monkeypatch):  # noqa: F811
    _, control, _, credential, command, tenant = await scenario(world, engine_for)
    snapshot = await control.execute(credential, command, tenant)
    original = SqlAuditWriter.write

    async def fail_review(writer, record):
        if record.action == "MANAGER_WORKER_RESULT_REVIEW_RECORDED":
            raise RuntimeError("synthetic review audit failure")
        return await original(writer, record)
    monkeypatch.setattr(SqlAuditWriter, "write", fail_review)
    with pytest.raises(RuntimeError, match="synthetic review"):
        await control.execute(credential, replace(command, action=PlatformAction(RECORD), decision=decision(snapshot)), tenant)
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.manager_worker_result_decisions").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM governance.worker_result_verifications").fetchone() == (0,)


async def supply_qa(world, engine, command, *, outcome, record_findings=True, bind_planned_definition=False):  # noqa: F811
    """Synthetic already-admitted QA fixture; no native start or real model claims."""
    with world.connect() as connection:
        connection.execute("""
            UPDATE platform.operation_execution_assignments SET workflow_contract_version=1,
                allowed_actions=ARRAY['operation.acknowledge_start']::text[] WHERE operation_id=%s
        """, (command.operation_id,))
        if bind_planned_definition:
            definition, model, schema_id, schema_version, acceptance_schema = connection.execute("""
                SELECT d.id,p.model_profile_id,d.output_schema_id,d.output_schema_version,d.acceptance_schema
                FROM governance.worker_verification_plans p
                JOIN agents.worker_definition_versions d ON d.id=p.qa_definition_version_id
                WHERE p.source_worker_run_id=%s
            """, (command.worker_run_id,)).fetchone()
        else:
            schema_id, schema_version, acceptance_schema = "qa.output", "1", {"type": "object", "required": ["outcome"]}
            definition = seed_worker_definition_version(connection, role="QUALITY_ASSURANCE", output_schema_id=schema_id,
                acceptance_schema=acceptance_schema)
            model, = connection.execute("SELECT id FROM platform.model_profiles WHERE status='APPROVED' LIMIT 1").fetchone()
        actor, = connection.execute("SELECT id FROM iam.users ORDER BY id LIMIT 1").fetchone()
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        runs = WorkerRunRepository(uow.session)
        source = await runs.get(command.worker_run_id)
        context = await ContextRepository(uow.session).load(ORG_A, PRJ_A, source.context_package_version_id)
        planned_context = await uow.session.scalar(text("""
            SELECT qa_context_version_id FROM governance.worker_verification_plans WHERE source_worker_run_id=:source
        """), {"source": source.id})
        if planned_context is None:
            qa_context = await ContextRepository(uow.session).save(context.manifest, actor, package_id=None, expected_version=None)
        else:
            qa_context = await ContextRepository(uow.session).load(ORG_A, PRJ_A, planned_context)
        qa, _ = await runs.create(NewWorkerRun(ORG_A, PRJ_A, source.operation_id, source.task_id, definition,
            qa_context.version_id, "1.1", "1.1", derived_from_worker_run_id=source.id, derivation_reason="INDEPENDENT_REVIEW", attempt_number=2),
            spec("worker_run.created"))
        review = await schedule_worker_review(uow.session, source_result_id=command.worker_result_id, reviewer_run_id=qa.id, correlation_id=uuid4())

        class AllowSyntheticGrant:
            async def decide(self, request):
                return PolicyDecision(effect=Effect.ALLOW, reason_code="synthetic-qa-fixture", policy_version="qa-test-v1")

        from ai_res.application.context import worker_context_resources
        scope = WorkerGrantScope.model_validate({"resources": worker_context_resources(qa_context), "actions": ["worker_run.read_input"],
            "tools": [], "modelProfileId": str(model), "classification": "INTERNAL", "egressPolicy": "EXTERNAL", "budgetProfileVersion": "qa-v1"})
        authorized = await authorize_worker_grant(AllowSyntheticGrant(), qa, scope, expires_at=utc_now() + timedelta(minutes=5), timeout_seconds=1)
        grant = await record_worker_grant(uow.session, authorized, correlation_id=uuid4())
        outputs = WorkerOutputContracts({(schema_id, schema_version): acceptance_schema})
        item = await uow.session.scalar(text("SELECT item_id FROM work.plan_item_tasks WHERE task_id=:task"), {"task": source.task_id})
        gate = await seed_dispatch_evidence(uow.session, replace(evaluation(qa.id), worker_definition_version_id=definition,
            context_package_version_id=qa_context.version_id, output_contract_version="1.1",
            grant_snapshot_ref={"id": str(grant.id), "scopeHash": grant.scope_hash}),
            [NewCheck("OUTPUT", "PASS", "INFO", details={"verificationMethods": {f"{item}:1": "INDEPENDENT_QA"}})],
            output_hash=outputs.fingerprint(OutputContractRef(definition, "1.1", schema_id, schema_version)))
        await runs.start(qa, gate, spec("worker_run.started"))
        qa = await runs.get(qa.id)
        await runs.transition(qa, "RUNNING", spec("worker_run.resumed"))
        qa = await runs.get(qa.id)
        payload = valid_result(qa, workerRole="QUALITY_ASSURANCE", outcome=outcome)
        payload["findings"][0]["evidenceRefs"] = context_evidence_refs(qa_context)
        result = await store_worker_result(uow.session, WorkerContracts.from_file(SCHEMA), qa, payload, output_contracts=outputs)
        if record_findings:
            await record_independent_review(uow.session, review_id=review.id, reviewer_run_id=qa.id, reviewer_result_id=result, correlation_id=uuid4())
        for status, event in (("RESULT_SUBMITTED", "worker_run.result_submitted"), ("VALIDATING", "worker_run.validation_completed"),
                              ("REVIEW_PENDING", "worker_run.review_requested")):
            qa = await runs.get(qa.id)
            await runs.transition(qa, status, spec(event), **({"result_ref": {"id": str(result)}} if status == "RESULT_SUBMITTED" else {}))
    with world.connect() as connection:
        connection.execute("""
            UPDATE platform.operation_execution_assignments SET workflow_contract_version=2,allowed_actions=%s::text[] WHERE operation_id=%s
        """, ([READ, RECORD], command.operation_id))
    return qa.id, result


@pytest.mark.parametrize("recorded", [True, False])
async def test_qa_receipt_can_be_classified_without_a_second_manager_opinion(world, engine_for, recorded):  # noqa: F811
    engine, control, _, credential, command, tenant = await scenario(world, engine_for, with_plan=True)
    qa, result = await supply_qa(world, engine, command, outcome="PASS", record_findings=recorded)
    request = replace(command, worker_run_id=qa, worker_result_id=result)
    if not recorded:
        with pytest.raises(ProblemError) as denied:
            await control.execute(credential, request, tenant)
        assert denied.value.code is ErrorCode.RESOURCE_NOT_FOUND
        return
    snapshot = await control.execute(credential, request, tenant)
    validate_wire("ReviewSnapshot", snapshot)
    assert snapshot["reviewInput"]["verificationPlan"]["verificationPlanHash"] is None
    assert snapshot["reviewInput"]["sourceResult"]["workerRunId"] == str(qa)
    assert snapshot["reviewInput"]["sourceResult"]["outcome"] == "PASS"
    with pytest.raises(ProblemError):
        await control.execute(credential, replace(request, action=PlatformAction(RECORD), decision=decision(snapshot)), tenant)
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.manager_worker_result_decisions WHERE worker_run_id=%s", (qa,)).fetchone() == (0,)


@pytest.mark.parametrize("planned,outcome,expected", [(False, "PASS", "UNVERIFIED"), (True, "PASS", "VERIFIED"), (True, "FAIL", "DISPUTED")])
async def test_signed_opinion_uses_saved_risk_and_qa_without_overriding_unknown_disagreement(world, engine_for, planned, outcome, expected):  # noqa: F811
    engine, control, _, credential, command, tenant = await scenario(world, engine_for, with_plan=planned)
    before = await control.execute(credential, command, tenant)
    await supply_qa(world, engine, command, outcome=outcome)
    after = await control.execute(credential, command, tenant)
    validate_wire("ReviewSnapshot", after)
    assert before["inputHash"] != after["inputHash"]
    assert after["reviewInput"]["qa"]["outcome"] == outcome
    assert after["reviewInput"]["qa"]["authorDisclosedAt"] is None
    with pytest.raises(ProblemError):
        await control.execute(credential, replace(command, action=PlatformAction(RECORD), decision=decision(before)), tenant)
    recorded = decision(after)
    await control.execute(credential, replace(command, action=PlatformAction(RECORD), decision=recorded), tenant)
    with world.connect() as connection:
        assert connection.execute("""
            SELECT verification_status,qa_outcome FROM governance.manager_worker_result_decisions WHERE id=%s
        """, (recorded.decision_id,)).fetchone() == (expected, outcome)
        assert connection.execute("SELECT count(*) FROM governance.worker_review_disclosures").fetchone() == (0,)


async def test_projection_limit_and_authorized_ref_scope_fail_closed(world, engine_for):  # noqa: F811
    engine, control, policy, credential, command, tenant = await scenario(world, engine_for)
    tiny = ManagerWorkerReviewControl(create_session_factory(engine), policy, timeout_seconds=1, max_projection_bytes=32)
    with pytest.raises(ProblemError) as bounded:
        await tiny.execute(credential, command, tenant)
    assert bounded.value.code is ErrorCode.OPERATION_NOT_READY

    original = policy.authorize

    async def insufficient(binding):
        grant = await original(binding)
        return replace(grant, allowed_evidence_refs=frozenset())
    policy.authorize = insufficient
    with pytest.raises(ProblemError) as hidden:
        await control.execute(credential, command, tenant)
    assert hidden.value.code is ErrorCode.RESOURCE_NOT_FOUND


@pytest.mark.parametrize("secret", ["ｓｋ-" + "a" * 24, "s\u200bk-" + "a" * 24])
async def test_unicode_sensitive_projection_is_refused_before_export_and_in_shared_dto(world, engine_for, monkeypatch, secret):  # noqa: F811
    _, control, _, credential, command, tenant = await scenario(world, engine_for)
    assert scan_secrets(secret).found
    snapshot = await control.execute(credential, command, tenant)
    snapshot["reviewInput"]["sourceResult"]["summary"] = secret
    snapshot["inputHash"] = sha256(canonical_json({key: value for key, value in snapshot.items() if key != "inputHash"}).encode()).hexdigest()
    with pytest.raises(ValidationError, match="integrity"):
        ManagerWorkerReviewSnapshot.model_validate(snapshot)

    original = review_module._result_projection

    def injected_projection(payload):
        return original(payload) | {"summary": secret}
    monkeypatch.setattr(review_module, "_result_projection", injected_projection)
    with pytest.raises(ProblemError) as hidden:
        await control.execute(credential, command, tenant)
    assert hidden.value.code is ErrorCode.OPERATION_NOT_READY
    assert secret not in str(hidden.value)


async def test_byte_limit_accounts_for_the_returned_input_hash(world, engine_for):  # noqa: F811
    engine, control, policy, credential, command, tenant = await scenario(world, engine_for)
    snapshot = await control.execute(credential, command, tenant)
    limited = ManagerWorkerReviewControl(create_session_factory(engine), policy, timeout_seconds=1,
        max_projection_bytes=len(canonical_json(snapshot).encode()) - 1)
    with pytest.raises(ProblemError) as bounded:
        await limited.execute(credential, command, tenant)
    assert bounded.value.code is ErrorCode.OPERATION_NOT_READY


async def test_exact_whole_version_without_optional_checksum_remains_authorizable(world, engine_for):  # noqa: F811
    _, control, _, credential, command, tenant = await scenario(world, engine_for, omit_checksum=True)
    snapshot = await control.execute(credential, command, tenant)
    validate_wire("ReviewSnapshot", snapshot)
    assert "checksum" not in snapshot["reviewInput"]["sourceResult"]["findings"][0]["evidenceRefs"][0]
