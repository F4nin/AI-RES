"""Blind-first QA input uses persisted assignment, Review and approved criteria."""

import asyncio
import base64
import json
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
import yaml
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jsonschema import Draft202012Validator, FormatChecker
from psycopg.errors import InsufficientPrivilege, IntegrityConstraintViolation
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from temporalio.service import ConnectConfig

from ai_res.api import serve_assigned_delivery
from ai_res.api.worker_checkpoints import create_worker_checkpoint_app
from ai_res.application.plan_execution import create_approved_task, prepare_plan_execution
from ai_res.application.qa_evidence_content import load_qa_requirement_content
from ai_res.application.qa_input_content_admission import QAContentPolicyGrant, RequirementQAContentAdmission
from ai_res.application.readiness import record_current_evaluation
from ai_res.application.readiness_dispatch import DispatchLease, WorkerStartProof, issue_dispatch_lease, start_worker_run
from ai_res.application.reconcile_scheduler import BoundStartSchedule, ReconciliationScope
from ai_res.application.worker_budget import PostgresWorkerBudgetLedger, WorkerBudgetScope
from ai_res.application.worker_checkpoint_broker import WorkerCheckpointBroker
from ai_res.application.worker_dispatch import AuthorizedWorkerGrant, WorkerGrantScope, prepare_worker_dispatch, record_worker_grant
from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_policy import WorkerInputPolicy, worker_context_resources
from ai_res.application.worker_input_start import WorkerInputStart, WorkerStartFacts, WorkerStartPurpose
from ai_res.application.worker_qa_input import build_blind_first_qa_envelope
from ai_res.application.worker_qa_input_delivery import (
    QAInputModelAdmission,
    QAInputModelRoute,
    RegisteredQAInputAdmission,
    WorkerQAInputDelivery,
)
from ai_res.application.worker_result_input_scope import WorkerInputForAdmission
from ai_res.application.worker_result_submission import WorkerResultSubmission
from ai_res.application.worker_review_consumer import process_worker_review_page, record_submitted_qa_review
from ai_res.application.worker_reviews import ScheduledWorkerReview, schedule_worker_review
from ai_res.db.cas import canonical_json
from ai_res.db.session import create_session_factory
from ai_res.llm.budget import Budget
from ai_res.llm.registry import Egress, ProfileStatus
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.iam.platform_credentials import (
    PlatformAction,
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
)
from ai_res.modules.idempotency.service import IdempotencyKeyRing
from ai_res.modules.model_registry.repository import load_model_registry
from ai_res.modules.operations.execution_authority import OperationAssignments
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.readiness.gate import CheckCode, CheckResult, Verdict
from ai_res.modules.readiness.repository import NewCheck, ReadinessRepository
from ai_res.modules.readiness.snapshot import GateSnapshot, ManagerAssessment, SemanticOutcome, TaskRevision
from ai_res.modules.tasks.plan_versions import PlanItemSpec, PlanSnapshot, PlanVersionRepository
from ai_res.modules.tasks.repository import NewEpic, TaskRepository
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.orchestration.contracts import PLAN_WORKFLOW_CONTRACT_VERSION, workflow_id_for
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import utc_now
from ai_res.platform.config import Settings
from ai_res.platform.ports import Effect, PolicyDecision, Principal
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.worker_runtime_contract import WorkerRuntimeInput
from ai_res.runtime.worker_platform_client import HttpWorkerRunPlatform, WorkerPlatformTransport
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.models import QAOutcome
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts
from tests.integration.test_candidate_control_tls import certificates
from tests.unit.test_llm_gateway import profile

from .conftest import seed_worker_definition_version
from .test_model_registry import add_profile, approve
from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, H, _insert_plan_readiness_decision, engine_for, evaluation, spec, tenant_uow, world  # noqa: F401
from .test_worker_result_service import SCHEMA, started_run, store_worker_result, valid_result
from .test_worker_result_submission import _EVENT_CONTRACT_FILE
from .test_worker_reviews import qa_context_for_test

pytestmark = pytest.mark.postgres

_AUTHOR_RESULT_MARKER = "Author result text reserved for a later review phase."
_PLAN_TEXT_MARKER = "Free text provided with the approved plan."
_TASK_TEXT_MARKER = "Unapproved text from the materialized task."
_CRITERIA = ("Trace the requirement to primary evidence.", "Check the documented acceptance threshold.")


class _ContentPolicyForTest:
    """Explicit synthetic content Policy; no production-composition claim."""

    async def authorize(self, binding):
        return QAContentPolicyGrant(binding, binding.resources, "synthetic-content-policy", binding.facts.credential_expires_at)

    async def revalidate(self, session, grant):
        return True


def _content_admission_for_test(api, policy=None):
    return RequirementQAContentAdmission(create_session_factory(api), policy or _ContentPolicyForTest(), byte_limit=16_000, timeout_seconds=2)


async def _qa_content_for_test(session, assigned, envelope):
    context = await ContextRepository(session).load(ORG_A, PRJ_A, assigned.snapshot.task.context_package_version_id)
    return await load_qa_requirement_content(
        session, organization_id=ORG_A, project_id=PRJ_A, context_version_id=context.version_id, context_manifest_hash=context.content_hash,
        expected_evidence_refs=tuple(envelope["inputRefs"]), allowed_resources=frozenset(worker_context_resources(context)), byte_limit=16_000,
    )


@dataclass(frozen=True)
class _AssignedQA:
    dispatch: WorkerDispatch
    snapshot: GateSnapshot
    review: ScheduledWorkerReview
    evidence: dict[str, str]
    lease: DispatchLease
    manager: ManagerAssessment
    outputs: WorkerOutputContracts
    checks: list[CheckResult]
    expiry: datetime
    workflow_run: UUID
    correlation: UUID
    model_profile_id: UUID


async def _assigned_qa(
    database, engine, contracts: WorkerContracts, *, visible_result_reason: str | None,
    model_id: UUID | None = None, historical_assignment: bool = False, result_submission: bool = False,
    evidence_statement: str = "Requirement reviewed independently",
):
    author = await started_run(engine)
    with database.connect() as connection:
        definition = seed_worker_definition_version(connection, role="QUALITY_ASSURANCE", output_schema_id="qa.output",
                                                    acceptance_schema={"type": "object"})
    outputs = WorkerOutputContracts({("qa.output", "1"): {
        "type": "object", "required": ["outcome"], "properties": {"outcome": {"enum": list(QAOutcome)}},
    }})
    output_hash = outputs.fingerprint(OutputContractRef(definition, "1.1", "qa.output", "1"))
    assert output_hash is not None
    correlation, item, workflow_run, model_profile_id = uuid4(), uuid4(), uuid4(), model_id or uuid4()
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        result_id = await store_worker_result(uow.session, contracts, author, valid_result(author, summary=_AUTHOR_RESULT_MARKER))
        context_id, evidence = await qa_context_for_test(database, uow.session, statement=evidence_statement)
        context = await ContextRepository(uow.session).load(ORG_A, PRJ_A, context_id)
        approver = await uow.session.scalar(text("SELECT created_by FROM context.context_packages WHERE id=:id"), {"id": context.package_id})
        assert isinstance(approver, UUID)
        tasks = TaskRepository(uow.session)
        epic = await tasks.create_epic(NewEpic(ORG_A, PRJ_A, "Independent review", "ACTIVE"))
        plans = PlanVersionRepository(uow.session)
        plan_version, plan_hash = await plans.propose(ORG_A, PRJ_A, epic, PlanSnapshot(
            goal=_PLAN_TEXT_MARKER, scope=_PLAN_TEXT_MARKER, rationale=_PLAN_TEXT_MARKER, entries=(item,), items=(
                PlanItemSpec(id=item, title=_PLAN_TEXT_MARKER, task_type="ANALYSIS", description=_PLAN_TEXT_MARKER,
                             rationale=_PLAN_TEXT_MARKER, expected_output=_PLAN_TEXT_MARKER, acceptance_criteria=_CRITERIA),
            ),
        ))
        decision = await plans.decide(
            ORG_A, PRJ_A, plan_version, plan_hash,
            Principal(user_id=str(approver), session_id=str(uuid4()), mfa_verified=True, expires_at=utc_now() + timedelta(minutes=2)),
            PolicyDecision(effect=Effect.ALLOW, reason_code="FIXTURE", policy_version="p1"),
            decision="APPROVE", approved=frozenset({item}), comment=None,
        )
        operation_id = await prepare_plan_execution(
            uow.session, ORG_A, PRJ_A, plan_version, decision, correlation,
            dispatch_namespace=None if historical_assignment else "fixture", workflow_contract_version=PLAN_WORKFLOW_CONTRACT_VERSION,
        )
        if historical_assignment:
            await OperationAssignments(uow.session).register(
                operation_id, namespace="fixture", contract_version=PLAN_WORKFLOW_CONTRACT_VERSION,
                actions=frozenset({
                    PlatformAction.ACKNOWLEDGE_START, PlatformAction.RECORD_FAILURE,
                    PlatformAction.CONFIRM_CANCELLATION, PlatformAction.MATERIALIZE_PLAN_TASKS,
                }),
            )
        assignment = await uow.session.scalar(text("""
            UPDATE platform.operation_execution_assignments SET start_admitted=true WHERE operation_id=:operation RETURNING id
        """), {"operation": operation_id})
        assert isinstance(assignment, UUID)
        assert await OperationAssignments(uow.session).bind_run(assignment, operation_id, workflow_run)
        operations = OperationRepository(uow.session)
        operation = await operations.get(operation_id)
        assert operation is not None
        await operations.transition(operation, "QUEUED", spec("operation.queued"), workflow_id=workflow_id_for(operation_id))
        operation = await operations.get(operation_id)
        assert operation is not None
        await operations.transition(operation, "RUNNING", spec("operation.started"), started_at=utc_now())
        task_id = await create_approved_task(uow.session, operation_id, item)
        task = await tasks.get_task(task_id)
        assert task is not None
        task_version = await tasks.update_task(task_id, task.row_version, status="READY", title=_TASK_TEXT_MARKER,
                                               description=_TASK_TEXT_MARKER, acceptance_criteria=[_TASK_TEXT_MARKER])
        runs = WorkerRunRepository(uow.session)
        reviewer, _ = await runs.create(NewWorkerRun(
            ORG_A, PRJ_A, operation_id, task_id, definition, context_id, "1.1", "1.1",
            derived_from_worker_run_id=author.id, derivation_reason="INDEPENDENT_REVIEW",
        ), spec("worker_run.created"))
        review = await schedule_worker_review(uow.session, source_result_id=result_id, reviewer_run_id=reviewer.id,
                                              correlation_id=correlation, visible_result_reason=visible_result_reason)
        await runs.transition(reviewer, "PREPARING", spec("worker_run.preparation_started"))
        preparing = await runs.get(reviewer.id)
        assert preparing is not None
        await runs.transition(preparing, "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_requested"))
        waiting = await runs.get(reviewer.id)
        assert waiting is not None
        actions = [WorkerPlatformAction.READ_INPUT]
        if result_submission:
            actions.append(WorkerPlatformAction.STORE_RESULT)
        scope = WorkerGrantScope.model_validate({
            "actions": actions, "resources": worker_context_resources(context), "tools": [],
            "modelProfileId": str(model_profile_id), "classification": "INTERNAL", "egressPolicy": "LOCAL", "budgetProfileVersion": "b1",
        })
        expiry = utc_now() + timedelta(minutes=2)
        grant = await record_worker_grant(uow.session, AuthorizedWorkerGrant(
            waiting, "p1", canonical_json(scope.model_dump(by_alias=True, mode="json")), expiry,
        ), correlation_id=correlation)

    ledger = PostgresWorkerBudgetLedger(create_session_factory(engine), WorkerBudgetScope(ORG_A, PRJ_A, operation_id, reviewer.id, grant.id, "b1"))
    await ledger.establish(Budget(max_total_tokens=5000))
    marker = H.hex()
    assessment_id = uuid4()
    snapshot = GateSnapshot(
        organization_id=ORG_A, project_id=PRJ_A, operation_id=operation_id, worker_run_id=reviewer.id,
        task=TaskRevision(task_id=task_id, task_version=task_version, plan_version_id=plan_version, plan_item_id=item,
                          plan_hash=plan_hash.hex(), context_package_version_id=context_id, context_manifest_hash=context.content_hash),
        definition_version_id=definition, policy_engine_version="p1", ruleset_hash=marker, grant_set_hash=grant.scope_hash,
        tool_registry_hash=marker, tool_allowlist_hash=marker, output_contract_hash=output_hash.hex(), budget_profile_hash=marker,
        dependency_hash=marker, runtime_profile_hash=marker, manager_assessment_id=assessment_id, semantic_policy_version="mvp-1",
        worker_grant=grant.reference(),
    )
    manager = ManagerAssessment(
        id=assessment_id, organization_id=ORG_A, project_id=PRJ_A, worker_run_id=reviewer.id,
        task=snapshot.task, policy_version=snapshot.semantic_policy_version, outcome=SemanticOutcome.READY,
        evidence_refs=(UUID(evidence["versionId"]),),
    )
    checks = [CheckResult(code, Verdict.PASS) for code in CheckCode if code is not CheckCode.SEMANTIC_ASSESSMENT]
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        if not historical_assignment:
            await _insert_plan_readiness_decision(uow.session, operation_id, assignment, workflow_run, item, {
                "decisionId": str(assessment_id), "taskId": str(task_id), "taskVersion": task_version,
                "planVersionId": str(plan_version), "planItemId": str(item), "planHash": plan_hash.hex(),
                "contextPackageVersionId": str(context_id), "contextManifestHash": context.content_hash,
                "workerDefinitionVersionId": str(definition), "semanticPolicyVersion": "mvp-1", "outcome": "READY",
                "evidenceRefs": [evidence["versionId"]],
            })
        requested = utc_now()
        evaluated = await record_current_evaluation(
            uow.session, replace(evaluation(reviewer.id), task_version=task_version, plan_version_id=plan_version,
                                 worker_definition_version_id=definition, context_package_version_id=context_id,
                                 output_contract_version="1.1", grant_snapshot_ref=grant.snapshot_ref()),
            [NewCheck(check.code.value, check.verdict.value, "INFO") for check in checks],
            snapshot=snapshot, manager=manager, correlation_id=correlation, requested_at=requested,
        )
        gate = await ReadinessRepository(uow.session).load_ready_gate(reviewer.id, evaluated)
        assert gate is not None and gate.snapshot == snapshot
        lease = await issue_dispatch_lease(uow.session, evaluated, snapshot=snapshot, checks=checks, manager=manager,
                                           output_contracts=outputs, lifetime=timedelta(minutes=2), authority_expires_at=expiry)
        dispatch = await prepare_worker_dispatch(uow.session, operation_assignment_id=assignment, operation_id=operation_id,
                                                 lease=lease, grant_id=grant.id)
    return _AssignedQA(dispatch, snapshot, review, evidence, lease, manager, outputs, checks, expiry, workflow_run, correlation, model_profile_id)


def _register_native_qa_attempt(database, assigned: _AssignedQA, digest: bytes, attempt: int) -> None:
    dispatch = assigned.dispatch
    with database.connect("ai_res_platform_api") as connection:
        assert connection.execute("""
            SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,'fixture',%s,%s,20,%s)
        """, (dispatch.assignment_id, dispatch.operation_id, assigned.workflow_run, dispatch.worker_run_id, dispatch.readiness_evaluation_id,
              dispatch.run_grant_id, f"worker-run-{dispatch.worker_run_id}", digest, attempt)).fetchone() == (True,)


async def _start_assigned_qa(session: AsyncSession, assigned: _AssignedQA, worker_input: WorkerInputForAdmission, digest: bytes):
    return await start_worker_run(
        session, assigned.lease, snapshot=assigned.snapshot, checks=assigned.checks, manager=assigned.manager,
        output_contracts=assigned.outputs, lifetime=timedelta(minutes=2), authority_expires_at=assigned.expiry,
        correlation_id=assigned.correlation, issuance=WorkerStartProof(assigned.dispatch.assignment_id, digest), worker_input=worker_input,
    )


def _signed_worker_input(api, worker_factory):
    ttl = timedelta(seconds=30)
    key = Ed25519PrivateKey.generate()
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = WorkerPlatformCredentialIssuer(key, limits)
    authority = WorkerInputAuthority(
        worker_factory, PlatformCredentialVerifier([], limits, worker_keys=[key.public_key()]),
        WorkerInputPolicy(create_session_factory(api), policy_version="p1"), policy_timeout_seconds=2,
    )
    return authority, issuer, ttl


def _qa_input_request(dispatch: WorkerDispatch) -> WorkerPlatformRequest:
    body = canonical_json({
        "assignmentId": str(dispatch.assignment_id), "operationId": str(dispatch.operation_id),
        "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
    }).encode()
    return WorkerPlatformRequest(WorkerPlatformAction.READ_INPUT, dispatch.worker_run_id, body)


async def _assert_signed_qa_resume(database, api, worker_engine, assigned: _AssignedQA, contracts: WorkerContracts, envelope, digest: bytes) -> None:
    dispatch = assigned.dispatch
    authority, issuer, ttl = _signed_worker_input(api, create_session_factory(worker_engine))
    request = _qa_input_request(dispatch)

    def issue(attempt_digest: bytes, command: WorkerPlatformRequest = request) -> str:
        return issuer.issue_bound(command, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=attempt_digest)

    async def read(token: str, command: WorkerPlatformRequest = request):
        return await authority.read_qa_envelope(
            command.worker_run_id, token, command.body, method="POST", path=command.path.encode(), query=b"", contracts=contracts,
        )

    def read_under_database_role(attempt_digest: bytes):
        with database.connect("ai_res_worker_platform_api") as connection:
            return connection.execute("""
                SELECT * FROM platform.read_admitted_worker_qa_input(%s,%s,%s,%s,%s,%s,clock_timestamp()+interval '30 seconds')
            """, [dispatch.assignment_id, dispatch.operation_id, dispatch.worker_run_id, dispatch.readiness_evaluation_id,
                  dispatch.run_grant_id, attempt_digest]).fetchall()

    first, second = issue(digest), issue(digest)
    assert first != second
    for token in (first, second):
        observed = await read(token)
        assert observed.envelope == envelope and observed.existing_result_id is None
    with pytest.raises(ProblemError) as replay:
        await read(first)
    assert replay.value.code is ErrorCode.AUTHENTICATION_REQUIRED

    wrong_action = WorkerPlatformRequest(WorkerPlatformAction.STORE_RESULT, dispatch.worker_run_id, request.body)
    with pytest.raises(ProblemError) as action_denied:
        await read(issue(digest, wrong_action))
    assert action_denied.value.code is ErrorCode.AUTHENTICATION_REQUIRED
    foreign = WorkerPlatformRequest(WorkerPlatformAction.READ_INPUT, uuid4(), request.body)
    with pytest.raises(ProblemError) as foreign_denied:
        await read(issue(digest, foreign), foreign)
    assert foreign_denied.value.code is ErrorCode.RESOURCE_NOT_FOUND

    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        reviewer = await WorkerRunRepository(uow.session).get(dispatch.worker_run_id)
        assert reviewer is not None
        result_id = await store_worker_result(uow.session, contracts, reviewer, valid_result(
            reviewer, workerRole="QUALITY_ASSURANCE", outcome="FAIL", findings=[{
                "findingId": "QA-1", "classification": "FACT", "statement": "The requirement has no threshold.", "evidenceRefs": [assigned.evidence],
            }],
        ), output_contracts=assigned.outputs)
    replacement_digest = b"r" * 32
    _register_native_qa_attempt(database, assigned, replacement_digest, 2)
    with pytest.raises(ProblemError) as stale:
        await read(issue(digest))
    assert stale.value.code is ErrorCode.RESOURCE_NOT_FOUND
    assert read_under_database_role(digest) == []
    resumed = await read(issue(replacement_digest))
    assert resumed.envelope == envelope and resumed.existing_result_id == result_id
    assert read_under_database_role(replacement_digest) == [(envelope, result_id)]

    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await uow.session.execute(text("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=:grant"),
                                  {"grant": dispatch.run_grant_id})
    with pytest.raises(ProblemError) as revoked:
        await read(issue(replacement_digest))
    assert revoked.value.code is ErrorCode.RESOURCE_NOT_FOUND
    assert read_under_database_role(replacement_digest) == []

    with database.connect("ai_res_worker_platform_api") as connection, pytest.raises(InsufficientPrivilege):
        connection.execute("SELECT qa_envelope FROM execution.worker_result_input_scopes WHERE worker_run_id=%s", [dispatch.worker_run_id])
    with database.connect() as connection, pytest.raises(IntegrityConstraintViolation):
        connection.execute("UPDATE execution.worker_result_input_scopes SET qa_envelope='{}' WHERE worker_run_id=%s", [dispatch.worker_run_id])
    with database.connect() as connection:
        assert connection.execute("SELECT qa_envelope FROM execution.worker_result_input_scopes WHERE worker_run_id=%s",
                                  [dispatch.worker_run_id]).fetchone() == (envelope,)


async def test_blind_first_qa_envelope_uses_only_approved_criteria_and_own_evidence(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    contracts = WorkerContracts.from_file(SCHEMA)
    assigned = await _assigned_qa(world, api, contracts, visible_result_reason=None)
    dispatch, snapshot, review, evidence = assigned.dispatch, assigned.snapshot, assigned.review, assigned.evidence
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        envelope = await build_blind_first_qa_envelope(uow.session, dispatch, snapshot, contracts)
        repeated = await build_blind_first_qa_envelope(uow.session, dispatch, snapshot, contracts)
        for task in (
            replace(snapshot.task, task_id=uuid4()), replace(snapshot.task, task_version=snapshot.task.task_version + 1),
            replace(snapshot.task, plan_item_id=uuid4()), replace(snapshot.task, plan_hash="f" * 64),
        ):
            with pytest.raises(ProblemError) as denied:
                await build_blind_first_qa_envelope(uow.session, dispatch, replace(snapshot, task=task), contracts)
            assert denied.value.code is ErrorCode.ACCESS_DENIED

    assert envelope["runPurpose"] == "INDEPENDENT_QA" and envelope["workerRole"] == "QUALITY_ASSURANCE"
    assert envelope["parentWorkerRunId"] == str(review.target.run_id) and envelope["reviewId"] == str(review.id)
    assert envelope["contextPackageVersionId"] == str(review.reviewer_context_version_id)
    assert envelope["scope"] == {}
    assert envelope["goal"] == "Independently evaluate the approved acceptance criteria against the assigned evidence."
    assert envelope["inputRefs"] == [evidence]
    assert envelope["expectedOutputSchema"] == {"schemaId": "qa.output", "schemaVersion": "1"}
    assert envelope["acceptanceCriteria"] == repeated["acceptanceCriteria"] == [
        {"criterionId": f"{snapshot.task.plan_item_id}:{index}", "description": criteria, "verificationMethod": "INDEPENDENT_QA"}
        for index, criteria in enumerate(_CRITERIA, 1)
    ]
    serialized = json.dumps(envelope)
    assert all(marker not in serialized for marker in (_AUTHOR_RESULT_MARKER, _PLAN_TEXT_MARKER, _TASK_TEXT_MARKER))
    assert not {"sourceExcerpts", "modelProfileId", "modelPurpose", "rationale", "authorResult"} & envelope.keys()

    digest = b"q" * 32
    _register_native_qa_attempt(world, assigned, digest, 1)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        forged_envelopes = (
            envelope | {"goal": _AUTHOR_RESULT_MARKER},
            envelope | {"acceptanceCriteria": [envelope["acceptanceCriteria"][0] | {"description": _AUTHOR_RESULT_MARKER}]},
            envelope | {"sourceExcerpts": [_AUTHOR_RESULT_MARKER]},
            envelope | {"inputRefs": [evidence | {"objectId": str(uuid4())}]},
        )
        for forged in forged_envelopes:
            with pytest.raises(IntegrityError, match="QA envelope must match"):
                async with uow.session.begin_nested():
                    await uow.session.execute(text("""
                        INSERT INTO execution.worker_result_input_scopes(organization_id,project_id,worker_run_id,assignment_id,
                            evaluation_id,context_version_id,evidence,qa_review_id,qa_envelope)
                        VALUES (:org,:project,:run,:assignment,:evaluation,:context,CAST(:evidence AS jsonb),:review,CAST(:qa AS jsonb))
                    """), {"org": ORG_A, "project": PRJ_A, "run": dispatch.worker_run_id, "assignment": dispatch.assignment_id,
                           "evaluation": dispatch.readiness_evaluation_id, "context": review.reviewer_context_version_id,
                           "evidence": json.dumps([evidence]), "review": review.id, "qa": json.dumps(forged)})

        async def start(worker_input, issuance_digest=digest):
            return await _start_assigned_qa(uow.session, assigned, worker_input, issuance_digest)

        with pytest.raises(ProblemError) as substituted:
            await start(WorkerInputForAdmission(dispatch, contracts, envelope | {"goal": _AUTHOR_RESULT_MARKER}))
        assert substituted.value.code is ErrorCode.ACCESS_DENIED
        with pytest.raises(ProblemError) as bad_receipt:
            await start(WorkerInputForAdmission(dispatch, contracts), b"z" * 32)
        assert bad_receipt.value.code is ErrorCode.ACCESS_DENIED
        assert await uow.session.scalar(text("""
            SELECT count(*) FROM execution.worker_result_input_scopes WHERE worker_run_id=:run
        """), {"run": dispatch.worker_run_id}) == 0
        assert await start(WorkerInputForAdmission(dispatch, contracts)) == envelope

    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        recorded = (await uow.session.execute(text("""
            SELECT scope.qa_review_id,scope.evidence,scope.qa_envelope,run.status,run.started_with_readiness_evaluation_id
            FROM execution.worker_result_input_scopes scope JOIN agents.worker_runs run ON run.id=scope.worker_run_id
            WHERE scope.worker_run_id=:run
        """), {"run": dispatch.worker_run_id})).one()
        assert recorded == (review.id, [evidence], envelope, "RUNNING", dispatch.readiness_evaluation_id)
    await _assert_signed_qa_resume(world, api, engine_for("ai_res_worker_platform_api"), assigned, contracts, envelope, digest)


@pytest.mark.parametrize(("visible_result_reason", "through_listener"), [
    (None, False), (None, True), ("Author output was visible during earlier review.", False),
], ids=["concurrent-consumers", "configured-listener", "visible-author-output"])
async def test_first_signed_qa_http_requires_blind_review_and_own_admission(
    world, engine_for, visible_result_reason, through_listener, tmp_path, monkeypatch,  # noqa: F811
):
    api = engine_for("ai_res_api")
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    contracts = WorkerContracts.from_file(SCHEMA)
    with world.connect() as connection:
        model_id = add_profile(connection, key="first-qa-input", egress="LOCAL")
        approve(connection, model_id)
    assigned = await _assigned_qa(world, api, contracts, visible_result_reason=visible_result_reason, model_id=model_id, result_submission=True)
    dispatch = assigned.dispatch
    previous, digest = b"v" * 32, b"w" * 32
    _register_native_qa_attempt(world, assigned, previous, 1)
    _register_native_qa_attempt(world, assigned, digest, 2)
    authority, issuer, ttl = _signed_worker_input(api, worker)
    request = _qa_input_request(dispatch)
    broker = WorkerCheckpointBroker(worker, worker, authority, max_bytes=4096, max_page_size=4)
    writer = WorkerResultSubmission(worker, authority, contracts, assigned.outputs, IdempotencyKeyRing("fixture", {"fixture": b"q" * 32}))
    mode = "deny"
    current_risk = Verdict.PASS
    concurrent = False
    arrivals = 0
    ready = asyncio.Event()

    async def source(first):
        nonlocal arrivals
        assert first.dispatch == dispatch
        if concurrent:
            arrivals += 1
            if arrivals == 2:
                ready.set()
            await ready.wait()
        checks = tuple(replace(check, verdict=current_risk) if check.code is CheckCode.RISK else check for check in assigned.checks)
        return WorkerStartFacts(assigned.snapshot, checks, assigned.manager, assigned.expiry)

    async def load_registry():
        async with tenant_uow(api) as uow:
            return await load_model_registry(uow.session)

    registered = RegisteredQAInputAdmission(QAInputModelRoute(
        model_id, 1, "INTERNAL", Egress.LOCAL, "b1", "QA_VERIFICATION", 128, 2.0,
    ), load_registry, load_content=_content_admission_for_test(api))

    async def admit(facts):
        nonlocal current_risk
        if mode == "deny":
            return None
        configured = await registered(facts)
        if mode == "stale":
            assert configured is not None
            return replace(configured, profile=replace(configured.profile, profile_version=2))
        if mode == "risk-changed":
            current_risk = Verdict.FAIL
        return configured

    async def reject_primary(_facts):
        pytest.fail("QA first entry must use the dedicated QA model admission.")

    def app(start):
        return create_worker_checkpoint_app(
            broker, max_body_bytes=4096, body_timeout_seconds=2,
            result_submission=writer,
            qa_input_delivery=WorkerQAInputDelivery(
                authority, contracts, admission=admit, primary_admission=reject_primary, first_start=start, timeout_seconds=5,
            ),
        )

    async def read(client, proof=digest):
        credential = issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=proof)
        return await client.post(request.path, content=request.body, headers={"Authorization": f"Bearer {credential}"})

    def state():
        with world.connect() as connection:
            return connection.execute("""
                SELECT w.status,s.qa_envelope,s.worker_envelope,
                       (SELECT count(*) FROM audit.outbox_events e WHERE e.aggregate_id=w.id AND e.event_type='worker_run.started')
                FROM agents.worker_runs w LEFT JOIN execution.worker_result_input_scopes s ON s.worker_run_id=w.id
                WHERE w.id=%s
            """, [dispatch.worker_run_id]).fetchone()

    primary_only = WorkerInputStart(create_session_factory(api), contracts, assigned.outputs, source, lease_lifetime=timedelta(minutes=2))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app(primary_only)), base_url="https://worker.test") as client:
        assert (await read(client)).status_code == 404
    qa_start = WorkerInputStart(
        create_session_factory(api), contracts, assigned.outputs, source, lease_lifetime=timedelta(minutes=2),
        purposes=frozenset({WorkerStartPurpose.INDEPENDENT_QA}),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app(qa_start)), base_url="https://worker.test") as client:
        assert (await read(client, previous)).status_code == 404
        for outcome in ("deny", "stale", "risk-changed"):
            mode = outcome
            assert (await read(client)).status_code == 404
            assert state() == ("WAITING_FOR_GATE", None, None, 0)
        current_risk = Verdict.PASS
        mode = "allow"
        if visible_result_reason is not None:
            assert (await read(client)).status_code == 404
            assert state() == ("WAITING_FOR_GATE", None, None, 0)
            return
        concurrent = True
        a, b = await asyncio.gather(read(client), read(client))
        assert (a.status_code, b.status_code) == (200, 200)
        assert a.headers["cache-control"] == b.headers["cache-control"] == "no-store"
        assert a.json() == b.json() == (await read(client)).json()
        envelope = a.json()["envelope"]
        assert envelope["runPurpose"] == "INDEPENDENT_QA" and envelope["reviewId"] == str(assigned.review.id)
        assert [criterion["description"] for criterion in envelope["acceptanceCriteria"]] == list(_CRITERIA)
        assert envelope["inputRefs"] == [assigned.evidence]
        assert all(marker not in a.text for marker in (_AUTHOR_RESULT_MARKER, _PLAN_TEXT_MARKER, _TASK_TEXT_MARKER))
        assert state() == ("RUNNING", envelope, None, 1)
        create_listener = _qa_review_listener_factory(tmp_path, monkeypatch, api) if through_listener else None
        await _assert_signed_review_processing(client, issuer, ttl, world, api, assigned, digest, create_listener)


def _qa_review_listener_factory(tmp_path, monkeypatch, api):
    ca, certificate, key = certificates(tmp_path / "delivery")
    _, cancel_certificate, cancel_key = certificates(tmp_path / "cancellation")
    registry = tmp_path / "delivery-keys"
    dispatcher = Ed25519PrivateKey.generate().public_key().public_bytes_raw()
    registry.write_bytes(b"OUTBOX_DISPATCHER " + base64.b64encode(dispatcher) + b"\n")
    config_file = tmp_path / "reconciliation.json"
    schedule = BoundStartSchedule(
        scopes=(ReconciliationScope(organization_id=ORG_A, project_id=PRJ_A),),
        admitted_operation_types=("PLAN_EXECUTION",),
        page_size=1, interval_seconds=0.05, page_timeout_seconds=8, rpc_timeout_seconds=1,
        server_name="temporal.test", ca_file=ca, certificate_file=certificate, private_key_file=key,
    )

    async def connect(target, *, namespace, tls, **_options):
        # This projection uses PostgreSQL only. Native Temporal transport is
        # outside this test, which still exercises startup identity validation.
        return SimpleNamespace(namespace=namespace, service_client=SimpleNamespace(config=ConnectConfig(target, tls=tls)))

    monkeypatch.setattr(serve_assigned_delivery.Client, "connect", connect)
    monkeypatch.setattr(serve_assigned_delivery, "create_runtime_engine", lambda *_args, **_options: api)
    # Do not reconfigure process-wide loggers in the shared pytest process.
    monkeypatch.setattr(serve_assigned_delivery, "configure_logging", lambda _level: None)
    settings = Settings(
        db_user="ai_res_api", db_sslrootcert_file=ca, temporal_address="temporal.test:7233", temporal_namespace="fixture",
        asyncapi_contract_file=_EVENT_CONTRACT_FILE, reconciliation_config_file=config_file,
        platform_tls_certificate_file=certificate, platform_tls_key_file=key,
        platform_request_max_bytes=4096, platform_credential_max_bytes=2048, platform_listener_max_connections=4,
        assigned_delivery_public_keys_file=registry, assigned_temporal_server_name="temporal.test", assigned_temporal_ca_file=ca,
        assigned_start_certificate_file=certificate, assigned_start_key_file=key,
        assigned_cancel_certificate_file=cancel_certificate, assigned_cancel_key_file=cancel_key,
    )

    def create_listener(*, enabled):
        manifest = schedule.model_dump(mode="json", exclude={"worker_review_findings"})
        if enabled:
            manifest["worker_review_findings"] = True
        config_file.write_text(json.dumps(manifest))
        return serve_assigned_delivery.create_listener(settings).app

    return create_listener


def _review_listener_tasks():
    return {task for task in asyncio.all_tasks() if task.get_name() == "worker-review-findings-consumer"}


async def _assert_signed_review_processing(client, issuer, ttl, database, api, assigned, digest, create_listener):
    dispatch = assigned.dispatch
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        run = await WorkerRunRepository(uow.session).get(dispatch.worker_run_id)
        assert run is not None
    result = valid_result(run, workerRole="QUALITY_ASSURANCE", outcome="FAIL", findings=[{
        "findingId": "QA-1", "classification": "FACT", "statement": "The criterion lacks supporting evidence.",
        "evidenceRefs": [assigned.evidence],
    }])
    command = WorkerPlatformRequest(WorkerPlatformAction.STORE_RESULT, run.id, canonical_json({
        "assignmentId": str(dispatch.assignment_id), "operationId": str(dispatch.operation_id),
        "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
        "idempotencyKey": "qa-submit-fixture", "result": result,
    }).encode())
    credential = issuer.issue_bound(command, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
    response = await client.post(command.path, content=command.body, headers={"Authorization": f"Bearer {credential}"})
    assert response.status_code == 200
    result_id = UUID(response.json()["id"])
    with database.connect() as connection:
        event_id, = connection.execute("""
            SELECT event_id FROM agents.worker_run_events
            WHERE worker_run_id=%s AND event_type='worker_run.result_submitted'
        """, [run.id]).fetchone()
        assert connection.execute("SELECT count(*) FROM governance.worker_review_findings").fetchone() == (0,)

    factory = create_session_factory(api)
    async def consume(namespace, org=ORG_A, project=PRJ_A):
        return await process_worker_review_page(
            factory, org, project, namespace=namespace, after=None, page_size=1, timeout_seconds=10,
        )

    await consume("foreign")
    await consume("fixture", ORG_B, PRJ_B)
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.worker_review_findings").fetchone() == (0,)
    if create_listener is None:
        assert await asyncio.gather(consume("fixture"), consume("fixture")) == [None, None]
    else:
        disabled = create_listener(enabled=False)
        async with disabled.router.lifespan_context(disabled):
            assert not _review_listener_tasks()
        listener = create_listener(enabled=True)
        async with listener.router.lifespan_context(listener), asyncio.timeout(8):
            task, = _review_listener_tasks()
            while True:
                async with tenant_uow(api) as uow:
                    await uow.with_tenant(ORG_A, PRJ_A)
                    finding = await uow.session.scalar(text("""
                        SELECT reviewer_result_id FROM governance.worker_review_findings WHERE review_id=:review
                    """), {"review": assigned.review.id})
                if finding is not None:
                    assert finding == result_id
                    break
                await asyncio.sleep(0.05)
        assert task.cancelled()
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        assert await record_submitted_qa_review(uow.session, uuid4(), organization_id=ORG_A, project_id=PRJ_A, namespace="fixture") is None
        recorded = await record_submitted_qa_review(uow.session, event_id, organization_id=ORG_A, project_id=PRJ_A, namespace="fixture")
        assert recorded is not None and recorded.qa_result_id == result_id
    with database.connect() as connection:
        assert connection.execute("""
            SELECT outcome,reviewer_result_id,readiness_evaluation_id FROM governance.worker_review_findings WHERE review_id=%s
        """, [assigned.review.id]).fetchall() == [("FAIL", result_id, dispatch.readiness_evaluation_id)]
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='WORKER_REVIEW_FINDINGS_RECORDED'").fetchone() == (1,)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", [run.id]).fetchone() == ("REVIEW_PENDING",)
        assert connection.execute("""
            SELECT event_type,from_status,to_status,causation_id
            FROM agents.worker_run_events WHERE worker_run_id=%s
              AND event_type IN ('worker_run.validation_completed','worker_run.review_requested')
            ORDER BY aggregate_sequence
        """, [run.id]).fetchall() == [
            ("worker_run.validation_completed", "RESULT_SUBMITTED", "VALIDATING", event_id),
            ("worker_run.review_requested", "VALIDATING", "REVIEW_PENDING", event_id),
        ]


async def test_worker_qa_input_http_requires_exact_model_admission(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    contracts = WorkerContracts.from_file(SCHEMA)
    with world.connect() as connection:
        model_id = add_profile(connection, key="qa-input-test", egress="LOCAL")
        approve(connection, model_id)
    assigned = await _assigned_qa(world, api, contracts, visible_result_reason=None, model_id=model_id)
    dispatch = assigned.dispatch
    digest = b"h" * 32
    _register_native_qa_attempt(world, assigned, digest, 1)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        envelope = await _start_assigned_qa(uow.session, assigned, WorkerInputForAdmission(dispatch, contracts), digest)
        content_snapshot = await _qa_content_for_test(uow.session, assigned, envelope)
    assert envelope is not None

    authority, issuer, ttl = _signed_worker_input(api, worker)
    request = _qa_input_request(dispatch)
    model = profile(id=assigned.model_profile_id, egress=Egress.LOCAL, approved_at=utc_now() - timedelta(days=1))
    expected = QAInputModelAdmission(
        grant_scope_hash=assigned.snapshot.grant_set_hash, envelope_sha256=sha256(canonical_json(envelope).encode()).hexdigest(),
        profile=model, purpose="QA_VERIFICATION", classification="INTERNAL", egress_policy="LOCAL", budget_profile_version="b1",
        max_output_tokens=128, timeout_seconds=2.0, expires_at=min(assigned.expiry, utc_now() + ttl),
        source_excerpts=content_snapshot.source_excerpts, content_snapshot_hash=content_snapshot.snapshot_hash,
    )
    admission: QAInputModelAdmission | None = expected
    revoke_during_resolution = False
    authorization_calls = []

    async def resolve(facts):
        assert facts.grant_scope_hash == assigned.snapshot.grant_set_hash
        assert facts.envelope_sha256 == expected.envelope_sha256
        authorization_calls.append(facts.grant_scope_hash)
        if revoke_during_resolution:
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                revoked = await uow.session.scalar(text("""
                    UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=:grant RETURNING id
                """), {"grant": dispatch.run_grant_id})
                assert revoked == dispatch.run_grant_id
        return admission

    broker = WorkerCheckpointBroker(worker, worker, authority, max_bytes=4096, max_page_size=4)
    async def reject_primary(_facts):
        pytest.fail("An independent QA envelope must never use the primary admission policy")

    app = create_worker_checkpoint_app(
        broker, max_body_bytes=4096, body_timeout_seconds=1,
        qa_input_delivery=WorkerQAInputDelivery(authority, contracts, admission=resolve, primary_admission=reject_primary, timeout_seconds=2),
    )
    disabled = create_worker_checkpoint_app(broker, max_body_bytes=4096, body_timeout_seconds=1)

    def authorization() -> dict[str, str]:
        credential = issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
        return {"Authorization": f"Bearer {credential}"}

    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=disabled)) as client:
        assert (await client.post(request.path, content=request.body, headers=authorization())).status_code == 404
    assert not authorization_calls

    async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app)) as client:
        missing_credential = await client.post(request.path, content=request.body)
        bad_binding = await client.post(request.path, content=request.body + b" ", headers=authorization())
        for response in (missing_credential, bad_binding):
            assert response.status_code == 401 and response.json()["code"] == ErrorCode.AUTHENTICATION_REQUIRED
        assert not authorization_calls

        response = await client.post(request.path, content=request.body, headers=authorization())
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        document = yaml.safe_load((SCHEMA.parents[2] / "internal/AI_RES_Worker_Runtime_Internal_API_v0.1.yaml").read_text(encoding="utf-8"))
        operation = document["paths"]["/internal/v1/worker-runs/{workerRunId}/input"]["post"]
        response_schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
        payload = response.json()
        Draft202012Validator(response_schema | {"components": document["components"]}, format_checker=FormatChecker()).validate(payload)
        parsed = WorkerRuntimeInput.model_validate(payload)
        assert parsed.envelope == envelope and parsed.model_profile_id == model.id and parsed.model_purpose == expected.purpose
        assert parsed.data_classification == expected.classification and parsed.existing_result_id is None
        assert parsed.source_excerpts == content_snapshot.source_excerpts
        budget = WorkerBudgetScope(ORG_A, PRJ_A, dispatch.operation_id, dispatch.worker_run_id, dispatch.run_grant_id, "b1")
        assert (parsed.budget_scope, parsed.max_output_tokens, parsed.timeout_seconds) == (budget.key, 128, 2.0)
        assert all(marker not in response.text for marker in (_AUTHOR_RESULT_MARKER, _PLAN_TEXT_MARKER, _TASK_TEXT_MARKER, model.provider_model_id))

        # Model admission has its own deadline. The Worker transport deadline covers the entire request.
        runtime = HttpWorkerRunPlatform(WorkerPlatformTransport(
            client, issuer, dispatch, task_token_digest=digest, ttl=ttl,
            timeout_seconds=Settings(environment="test").platform_api_timeout_seconds, max_response_bytes=32_000,
        ))
        worker_input = await runtime.input_for(dispatch)
        assert worker_input.envelope == envelope and worker_input.model_profile_id == model.id and worker_input.budget_scope == budget.key
        assert worker_input.source_excerpts == content_snapshot.source_excerpts and worker_input.existing_result_id is None

        above_limit = model.max_output_tokens + 1
        for case, invalid in (
            ("missing", None), ("grant fingerprint", replace(expected, grant_scope_hash="e" * 64)),
            ("envelope fingerprint", replace(expected, envelope_sha256="f" * 64)),
            ("model identity", replace(expected, profile=replace(model, id=uuid4()))),
            ("model approval", replace(expected, profile=replace(model, status=ProfileStatus.CANDIDATE))),
            ("classification", replace(expected, classification="RESTRICTED")),
            ("model's approved classification", replace(expected, profile=replace(model, data_classifications=frozenset({"RESTRICTED"})))),
            ("egress policy", replace(expected, egress_policy="EXTERNAL")),
            ("model egress", replace(expected, profile=replace(model, egress=Egress.EXTERNAL))),
            ("budget version", replace(expected, budget_profile_version="b2")),
            ("output limit", replace(expected, max_output_tokens=above_limit)),
            ("model timeout", replace(expected, timeout_seconds=model.timeout_seconds + 1.0)),
            ("non-finite timeout", replace(expected, timeout_seconds=float("inf"))),
            ("unsafe purpose", replace(expected, purpose="sk-" + "z" * 28)),
            ("expiry", replace(expected, expires_at=utc_now() - timedelta(seconds=1))),
        ):
            admission = invalid
            denied = await client.post(request.path, content=request.body, headers=authorization())
            assert denied.status_code == 404 and denied.json()["code"] == ErrorCode.RESOURCE_NOT_FOUND, case
            assert not {"envelope", "modelProfileId", "sourceExcerpts"} & denied.json().keys(), case
            assert all(marker not in denied.text for marker in (_AUTHOR_RESULT_MARKER, _CRITERIA[0], str(model.id))), case

        admission = expected
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            reviewer = await WorkerRunRepository(uow.session).get(dispatch.worker_run_id)
            assert reviewer is not None
            result_id = await store_worker_result(uow.session, contracts, reviewer, valid_result(
                reviewer, workerRole="QUALITY_ASSURANCE", outcome="FAIL", findings=[{
                    "findingId": "QA-1", "classification": "FACT", "statement": "The threshold is absent.", "evidenceRefs": [assigned.evidence],
                }],
            ), output_contracts=assigned.outputs)
        assert (await runtime.input_for(dispatch)).existing_result_id == result_id

        revoke_during_resolution = True
        calls_before_revocation = len(authorization_calls)
        denied = await client.post(request.path, content=request.body, headers=authorization())
        assert len(authorization_calls) == calls_before_revocation + 1
        assert denied.status_code == 404 and denied.json()["code"] == ErrorCode.RESOURCE_NOT_FOUND
        assert all(marker not in denied.text for marker in (_AUTHOR_RESULT_MARKER, _CRITERIA[0], str(model.id)))


async def test_worker_qa_http_resolves_only_the_configured_registry_route(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    contracts = WorkerContracts.from_file(SCHEMA)
    with world.connect() as connection:
        model_id = add_profile(connection, key="qa-input-registry", egress="LOCAL")
        approve(connection, model_id)
    assigned = await _assigned_qa(world, api, contracts, visible_result_reason=None, model_id=model_id)
    dispatch = assigned.dispatch
    digest = b"q" * 32
    _register_native_qa_attempt(world, assigned, digest, 1)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        envelope = await _start_assigned_qa(uow.session, assigned, WorkerInputForAdmission(dispatch, contracts), digest)
    assert envelope is not None
    authority, issuer, ttl = _signed_worker_input(api, worker)
    request = _qa_input_request(dispatch)
    broker = WorkerCheckpointBroker(worker, worker, authority, max_bytes=4096, max_page_size=4)
    route = QAInputModelRoute(model_id, 1, "INTERNAL", Egress.LOCAL, "b1", "QA_VERIFICATION", 128, 2.0)
    loads = 0
    unavailable = False
    deprecate_after_load = False

    async def load_registry():
        nonlocal loads
        loads += 1
        if unavailable:
            raise ConnectionError("Synthetic registry outage.")
        async with tenant_uow(api) as uow:
            registry = await load_model_registry(uow.session)
        if deprecate_after_load:
            with world.connect() as connection:
                connection.execute(
                    "UPDATE platform.model_profiles SET status='DEPRECATED', deprecated_at=clock_timestamp() WHERE id=%s", [model_id],
                )
        return registry

    async def deliver(selected: QAInputModelRoute) -> httpx.Response:
        delivery = WorkerQAInputDelivery(
            authority, contracts, admission=RegisteredQAInputAdmission(selected, load_registry, load_content=_content_admission_for_test(api)),
            timeout_seconds=2,
        )
        app = create_worker_checkpoint_app(broker, max_body_bytes=4096, body_timeout_seconds=1, qa_input_delivery=delivery)
        credential = issuer.issue_bound(request, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
        async with httpx.AsyncClient(base_url="https://worker.test", transport=httpx.ASGITransport(app=app)) as client:
            return await client.post(request.path, content=request.body, headers={"Authorization": f"Bearer {credential}"})

    for other_route in (replace(route, profile_id=uuid4()), replace(route, classification="RESTRICTED"),
                        replace(route, egress=Egress.EXTERNAL), replace(route, budget_profile_version="b2")):
        denied = await deliver(other_route)
        assert denied.status_code == 404 and denied.json()["code"] == ErrorCode.RESOURCE_NOT_FOUND
    assert loads == 0
    stale = await deliver(replace(route, profile_version=2))
    assert stale.status_code == 404 and loads == 1

    allowed = await deliver(route)
    assert allowed.status_code == 200 and allowed.headers["cache-control"] == "no-store"
    parsed = WorkerRuntimeInput.model_validate(allowed.json())
    assert parsed.envelope == envelope and parsed.model_profile_id == model_id
    assert (parsed.model_purpose, parsed.max_output_tokens, parsed.timeout_seconds) == ("QA_VERIFICATION", 128, 2.0)

    deprecate_after_load = True
    raced = await deliver(route)
    assert raced.status_code == 404 and raced.json()["code"] == ErrorCode.RESOURCE_NOT_FOUND
    deprecate_after_load = False
    unavailable = True
    outage = await deliver(route)
    assert outage.status_code == 503 and outage.json()["code"] == ErrorCode.DEPENDENCY_UNAVAILABLE
    unavailable = False
    retired = await deliver(route)
    assert retired.status_code == 404 and retired.json()["code"] == ErrorCode.RESOURCE_NOT_FOUND
    assert loads == 6
    for error in (stale, raced, outage, retired):
        assert not {"envelope", "modelProfileId", "sourceExcerpts"} & error.json().keys()
        assert str(model_id) not in error.text and _CRITERIA[0] not in error.text


async def test_blind_first_qa_envelope_refuses_review_with_author_visibility(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    contracts = WorkerContracts.from_file(SCHEMA)
    assigned = await _assigned_qa(world, api, contracts, visible_result_reason="A reviewer must compare the author output.")
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        with pytest.raises(ProblemError) as denied:
            await build_blind_first_qa_envelope(uow.session, assigned.dispatch, assigned.snapshot, contracts)
        assert denied.value.code is ErrorCode.ACCESS_DENIED
