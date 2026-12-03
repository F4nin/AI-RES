"""Worker coordination storage under real tenant, Backend and Worker roles."""

import asyncio
import json
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags, use_span
from psycopg import sql
from psycopg.errors import CheckViolation, InsufficientPrivilege, IntegrityConstraintViolation
from psycopg.types.json import Jsonb
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from temporalio.converter import DataConverter
from temporalio.exceptions import ApplicationError
from temporalio.service import TLSConfig

from ai_res.api.assigned_delivery import create_assigned_delivery_app
from ai_res.api.platform_auth_control import register_native_auth_control
from ai_res.api.platform_v2 import create_platform_v2_app
from ai_res.api.worker_checkpoints import create_worker_checkpoint_app
from ai_res.application import plan_primary_gate
from ai_res.application.assigned_delivery_control import AssignedDeliveryControl
from ai_res.application.assigned_dispatch import AssignedDeliveryBackend
from ai_res.application.assigned_worker_model_budget import AssignedWorkerModelBudgetLedger
from ai_res.application.coordination_execution_admission import CoordinationAdmission, admit_coordination_execution_page, prepare_coordination_gate_page
from ai_res.application.handoff_cancellation import HandoffCancellationTarget, resolve_handoff_cancellation
from ai_res.application.manager_coordination_control import (
    AssignedCoordinationCommand,
    CoordinationDecisionInput,
    CoordinationPolicyGrant,
    ManagerCoordinationControl,
)
from ai_res.application.manager_readiness_control import ManagerReadinessControl, PlanWorkerDecisionGrant
from ai_res.application.manager_readiness_input import (
    HandoffReadinessInputConfig,
    ManagerReadinessInputConfig,
    ManagerReadinessInputControl,
    PlanReadinessInputGrant,
)
from ai_res.application.manager_worker_review_control import AssignedWorkerReviewCommand, ManagerWorkerReviewControl
from ai_res.application.native_auth_control import NativeAuthControl
from ai_res.application.plan_execution import create_approved_task, prepare_plan_execution
from ai_res.application.plan_primary_producer import PlanPrimaryProducer, PreparedPrimaryAuthority
from ai_res.application.plan_worker_start_facts import PlanWorkerStartFactsSource
from ai_res.application.platform_control import PlatformOperationControl
from ai_res.application.product_model_budget import WorkerModelBudgetScope
from ai_res.application.readiness import record_current_evaluation
from ai_res.application.readiness_dispatch import DispatchLease, WorkerStartProof, issue_dispatch_lease, start_worker_run
from ai_res.application.worker_budget import PostgresWorkerBudgetLedger, WorkerBudgetScope
from ai_res.application.worker_checkpoint_broker import WorkerCheckpointBroker
from ai_res.application.worker_consultation_delivery import ConsultationReadGrant, WorkerConsultationDelivery
from ai_res.application.worker_coordination import (
    CoordinationExecutionAssignment,
    CoordinationExecutionCandidate,
    CoordinationPolicyEnvelope,
    CoordinationPolicyObservation,
    CoordinationRequestRef,
    CoordinationRunScope,
    ManagerCoordinationDecision,
    ManagerCoordinationOutcome,
    bind_coordination_execution,
    read_pending_manager_coordination_proposal,
    record_manager_coordination_decision,
    record_policy_coordination_decision,
    store_coordination_request,
)
from ai_res.application.worker_coordination_authority import HandoffGateReservation, coordination_run_purpose
from ai_res.application.worker_dispatch import AuthorizedWorkerGrant, WorkerGrantScope, authorize_worker_grant, prepare_worker_dispatch, record_worker_grant
from ai_res.application.worker_execution_host import PlanWorkerExecutionHost
from ai_res.application.worker_handoff_transfer import (
    HANDOFF_CANCEL_REASON,
)
from ai_res.application.worker_input_authority import AuthorizedWorkerFirstInput, AuthorizedWorkerResume, WorkerInputAuthority, WorkerInputModelBinding
from ai_res.application.worker_input_policy import WorkerInputPolicy, worker_context_resources
from ai_res.application.worker_input_start import WorkerInputStart, WorkerStartFacts, WorkerStartPurpose
from ai_res.application.worker_notice_submission import WorkerNoticeSubmission
from ai_res.application.worker_qa_input_delivery import QAInputModelAdmission, QAInputModelRoute, RegisteredQAInputAdmission, WorkerInputDelivery
from ai_res.application.worker_result_input_scope import CoordinationWorkerInputForAdmission, PrimaryWorkerInputForAdmission, record_worker_result_input_scope
from ai_res.application.worker_result_submission import WorkerResultSubmission
from ai_res.application.worker_runtime_readiness import load_worker_runtime_readiness
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.llm import LLMLimits
from ai_res.llm.budget import Budget
from ai_res.llm.errors import BudgetNotEstablished
from ai_res.llm.gateway import GatewayPolicy, estimate_model_tokens
from ai_res.llm.guard import guard_messages
from ai_res.llm.registry import Egress
from ai_res.llm.types import LLMRequest, Message, Role
from ai_res.modules.context.manifest import ContextManifest
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.context.types import ContextItemKind, ContextRef, ResolvedRef
from ai_res.modules.events import aggregate_events, delivery
from ai_res.modules.events.aggregate_events import EventSpec
from ai_res.modules.events.contract import EventContract
from ai_res.modules.events.delivery_lease import DeliveryLease
from ai_res.modules.events.envelope import COORDINATION_REQUEST_KIND, DOMAIN_DESTINATION
from ai_res.modules.events.outbox_repository import OutboxRepository, OutboxRow
from ai_res.modules.iam.platform_credentials import (
    AssignedDeliveryCredentialIssuer,
    AssignedDeliveryRequest,
    AuthControlAction,
    AuthControlCredentialIssuer,
    AuthControlRequest,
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
from ai_res.modules.model_registry.repository import load_model_registry
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.readiness.gate import CheckCode, CheckResult, Verdict
from ai_res.modules.readiness.repository import NewCheck
from ai_res.modules.readiness.snapshot import GateSnapshot, ManagerAssessment, SemanticOutcome, TaskRevision
from ai_res.modules.requirements.version_metadata import RequirementVersionMetadataReader
from ai_res.modules.tasks.plan_versions import DelegatedCoordinationOrigin, PlanItemSpec, PlanSnapshot, PlanVersionRepository
from ai_res.modules.tasks.repository import NewEpic, NewTask, TaskRepository
from ai_res.modules.worker_coordination.admission import CoordinationBudget, CoordinationLimits
from ai_res.modules.worker_coordination.contracts import CoordinationType, EvidenceRef, OutputSchemaRef, WorkerCoordinationRequest
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.orchestration.contracts import HANDOFF_CANCEL_DESTINATION, OperationRef
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import utc_now
from ai_res.platform.manager_worker_review_contract import ManagerWorkerReviewDecision, ManagerWorkerReviewSnapshot
from ai_res.platform.plan_worker_readiness_contract import PlanWorkerReadinessInput
from ai_res.platform.ports import Effect, PolicyDecision, Principal, ServiceName
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.runtime.manager_worker_review_reasoning import ManagerWorkerReviewReasoning, ManagerWorkerReviewReasoningInput
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.coordination import HandoffSourceDisposition
from ai_res.worker_contracts.models import WorkerRunEnvelopeModel
from ai_res.worker_contracts.output import WorkerOutputContracts
from ai_res.worker_contracts.worker_prompt import render_worker_prompt
from tests.unit.test_manager_worker_review_reasoning import response

from .test_manager_worker_review_control import Policy as WorkerReviewPolicy
from .test_manager_worker_review_control import decision as worker_review_decision
from .test_manager_worker_review_control import supply_qa
from .test_model_registry import add_profile, approve
from .test_plan_qa_execution import _setup
from .test_plan_worker_start_facts import _ready
from .test_repositories import (
    ORG_A,
    ORG_B,
    PRJ_A,
    PRJ_B,
    WDV,
    engine_for,  # noqa: F401
    evaluation,
    new_operation,
    seed_dispatch_evidence,
    spec,
    tenant_uow,
    world,  # noqa: F401
)
from .test_worker_notice_submission import _admit_notice_run, _coordination_proposal
from .test_worker_qa_input import _qa_input_request, _signed_worker_input
from .test_worker_result_input_scope import _scenario
from .test_worker_result_service import _OUTPUT, _OUTPUT_REF, SCHEMA, store_worker_result, valid_result
from .test_worker_runtime_readiness import _definition

pytestmark = pytest.mark.postgres


@pytest.fixture
async def running_source(engine_for, world):  # noqa: F811
    return await _running_source(engine_for, world)


@pytest.mark.parametrize("retirement", ["revoked", "expired_deadline", "expired_policy", "policy_denied", "policy_result_won"])
async def test_handoff_reserves_only_same_task_successor_and_preserves_source(world, engine_for, retirement, monkeypatch):  # noqa: F811
    await exercise_handoff_reservation(world, engine_for, retirement, monkeypatch)


async def test_handoff_reservation_uses_actual_qa_gate_composition(world, engine_for, monkeypatch):  # noqa: F811
    from .test_plan_qa_execution import _setup as qa_setup
    # Gate/dispatch composition only: QA execution and Task completion are covered by native_handoff_scenario.
    env = await qa_setup(world, engine_for, budget_version="b1")
    async with env.execution.running():
        await exercise_handoff_reservation(world, engine_for, "expired_deadline", monkeypatch, qa_env=env)


async def exercise_handoff_reservation(world, engine_for, retirement, monkeypatch, *, native=None, qa_env=None, wrong_task_cases=True):  # noqa: F811
    plan_options = {} if native is None else {"start_plan": native.start_plan, "namespace": native.namespace}
    if qa_env is not None:
        engine, source, context, first, facts = await _ready(world, engine_for, qa_env=qa_env)
    else:
        engine, source, context, first, facts = await _ready(world, engine_for, priced_author=retirement == "expired_deadline", **plan_options)
    dispatch = first.dispatch
    scope = CoordinationRunScope(ORG_A, PRJ_A, source.operation_id, source.id, dispatch.run_grant_id)
    limits = CoordinationLimits(2, 3, timedelta(minutes=2), CoordinationBudget(timedelta(minutes=8), 6000, Decimal("1"), "USD"))
    correlation, digest = uuid4(), b"h" * 32
    with world.connect() as connection:
        assignment, workflow, workflow_run, namespace = connection.execute("""
            UPDATE platform.operation_execution_assignments
            SET allowed_actions=allowed_actions || ARRAY['manager.record_coordination_decision','plan.read_worker_readiness_input']
            WHERE operation_id=%s RETURNING id,workflow_id,workflow_run_id,namespace
        """, (source.operation_id,)).fetchone()
        lease = DispatchLease(*connection.execute("""
            SELECT id,worker_run_id,evaluation_id,expires_at FROM execution.readiness_dispatch_leases WHERE evaluation_id=%s
        """, (dispatch.readiness_evaluation_id,)).fetchone())
        task, epic, criteria, author = connection.execute("""
            SELECT t.id,t.epic_id,t.acceptance_criteria,c.created_by
            FROM work.tasks t JOIN context.context_package_versions c ON c.id=%s WHERE t.id=%s
        """, (context.version_id, source.task_id)).fetchone()
        grant_scope, = connection.execute("SELECT scope_snapshot FROM execution.worker_run_grants WHERE id=%s", (scope.grant_id,)).fetchone()
        schema_id, schema_version, schema, input_contract, output_contract, role = connection.execute("""
            SELECT v.output_schema_id,v.output_schema_version,v.acceptance_schema,v.input_contract_version,v.output_contract_version,d.worker_role
            FROM agents.worker_definition_versions v
            JOIN agents.worker_definitions d ON d.id=v.worker_definition_id WHERE v.id=%s
        """, (source.worker_definition_version_id,)).fetchone()
    if native is not None:
        digest = await native.source_digest(dispatch)
    else:
        with world.connect("ai_res_platform_api") as connection:
            assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,20,1)", (
                dispatch.assignment_id, source.operation_id, workflow_run, source.id, dispatch.readiness_evaluation_id,
                scope.grant_id, namespace, f"worker-run-{source.id}", digest,
            )).fetchone() == (True,)
    factory = create_session_factory(engine)
    fresh = await facts(first)
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        await start_worker_run(
            uow.session, lease, snapshot=fresh.snapshot, checks=fresh.checks, manager=fresh.manager,
            output_contracts=WorkerOutputContracts({(schema_id, schema_version): schema}), lifetime=timedelta(minutes=2),
            authority_expires_at=fresh.authority_expires_at, correlation_id=correlation, issuance=WorkerStartProof(dispatch.assignment_id, digest),
            worker_input=PrimaryWorkerInputForAdmission(dispatch, WorkerContracts.from_file(SCHEMA)),
        )

    acceptance = facts._config.acceptance_policy
    assert acceptance is not None
    methods = acceptance.bindings[0].methods
    proposal = WorkerCoordinationRequest.model_validate(_coordination_proposal({
        "workerRunId": str(source.id), "taskId": str(task), "projectId": str(PRJ_A), "epicId": str(epic), "inputRefs": [],
    }) | {
        "requestType": "HANDOFF", "purpose": "Transfer the remaining work.", "targetCapability": role,
        "expectedOutputSchema": {"schemaId": schema_id, "schemaVersion": schema_version},
        "acceptanceCriteria": [
            {"criterionId": f"criterion-{index}", "description": criterion, "verificationMethod": method.value}
            for index, (criterion, method) in enumerate(zip(criteria, methods, strict=True))
        ],
    })

    async def submit(request):
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await store_coordination_request(
                uow.session, scope, request, limits, received_at=utc_now(), allowed_input_refs=frozenset(), correlation=correlation,
            )

    reference = await submit(proposal)
    other = await submit(proposal.model_copy(update={
        "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()), "purpose": "Transfer unresolved work to another specialist.",
    }))

    class Policy:
        async def authorize(self, binding):
            return CoordinationPolicyGrant(binding, frozenset(), utc_now() + timedelta(seconds=20), True)

        async def revalidate(self, session, grant):
            return True

    control_settings = {"timeout_seconds": 3, "candidate_limits": limits, "candidate_acceptance": acceptance}

    async def decide(reference=reference, *, enabled=True, rationale="Transfer across approved scope."):
        control = ManagerCoordinationControl(factory, Policy(), **control_settings, allow_handoff_reservation=enabled)
        credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, assignment, uuid4(), utc_now() + timedelta(seconds=20))
        command = AssignedCoordinationCommand(
            source.operation_id, workflow, workflow_run, PlatformAction.RECORD_COORDINATION_DECISION,
            source.id, reference.request_id, CoordinationDecisionInput(
                reference.request_hash, ManagerCoordinationOutcome.APPROVE, rationale, HandoffSourceDisposition.CANCEL_ON_SUCCESSOR_START,
            ),
        )
        return await control.execute(credential, command, OperationRef(str(source.operation_id), str(ORG_A), str(PRJ_A)))

    async def prepare(attempt, *, separate_context, target_task=task, context_task=None, reuse_context=None):
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            contexts, runs = ContextRepository(uow.session), WorkerRunRepository(uow.session)
            if reuse_context is not None:
                candidate_context = await contexts.load(ORG_A, PRJ_A, reuse_context)
            elif context_task is not None:
                package, version = uuid4(), uuid4()
                fields = {"package": package, "version": version, "task": context_task, "source": context.version_id, "item": uuid4()}
                await uow.session.execute(text("""
                    INSERT INTO context.context_packages (id,organization_id,project_id,task_id,name,current_version_id,last_version_number,created_by)
                    SELECT :package,organization_id,project_id,:task,'Wrong Task scope',:version,1,created_by
                    FROM context.context_package_versions WHERE id=:source
                """), fields)
                await uow.session.execute(text("""
                    INSERT INTO context.context_package_versions (id,organization_id,project_id,context_package_id,version_number,item_count,
                        content_digest,builder_manifest,created_by)
                    SELECT :version,organization_id,project_id,:package,1,item_count,content_digest,builder_manifest,created_by
                    FROM context.context_package_versions WHERE id=:source
                """), fields)
                await uow.session.execute(text("""
                    INSERT INTO context.context_package_items (id,organization_id,project_id,context_package_version_id,item_kind,
                        requirement_version_id,inclusion_role)
                    SELECT :item,organization_id,project_id,:version,item_kind,requirement_version_id,inclusion_role
                    FROM context.context_package_items WHERE context_package_version_id=:source
                """), fields)
                candidate_context = await contexts.load(ORG_A, PRJ_A, version)
            else:
                candidate_context = await contexts.save(context.manifest, author, package_id=None, expected_version=None) if separate_context else context
            created, _ = await runs.create(NewWorkerRun(
                ORG_A, PRJ_A, source.operation_id, target_task, source.worker_definition_version_id, candidate_context.version_id,
                input_contract, output_contract, attempt_number=attempt,
            ), spec("worker_run.created"))
            await runs.transition(created, "PREPARING", spec("worker_run.preparation_started"), deadline_at=utc_now() + timedelta(minutes=3))
            preparing = await runs.get(created.id)
            assert preparing is not None
            scope_json = canonical_json(grant_scope | {"resources": list(worker_context_resources(candidate_context))})
            grant = await record_worker_grant(uow.session, AuthorizedWorkerGrant(
                preparing, "p1", scope_json, utc_now() + timedelta(minutes=2),
            ), correlation_id=correlation)
        await PostgresWorkerBudgetLedger(factory, WorkerBudgetScope(
            ORG_A, PRJ_A, source.operation_id, preparing.id, grant.id, "b1",
        )).establish(facts._config.budget)
        return preparing.id, grant.id

    if wrong_task_cases:
        # An unmapped Task would keep the Operation open forever, so completion scenarios skip these rejection cases.
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            wrong_task = await TaskRepository(uow.session).create_task(NewTask(
                ORG_A, PRJ_A, source.operation_id, epic, "ANALYSIS", "Wrong successor task", "READY", "MANAGER",
            ))
        await prepare(1, separate_context=True, target_task=wrong_task.id)
    await prepare(2, separate_context=False)
    if wrong_task_cases:
        await prepare(6, separate_context=True, context_task=wrong_task.id)
    with pytest.raises(ProblemError) as unavailable:
        await decide()
    assert unavailable.value.code is ErrorCode.OPERATION_NOT_READY
    child, child_grant = await prepare(3, separate_context=True)
    ambiguous, alternative_grant = await prepare(4, separate_context=True)
    with pytest.raises(ProblemError) as multiple:
        await decide()
    assert multiple.value.code is ErrorCode.OPERATION_NOT_READY
    with world.connect() as connection:
        connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (alternative_grant,))
    with pytest.raises(ProblemError) as disabled:
        await decide(enabled=False)
    assert disabled.value.code is ErrorCode.OPERATION_NOT_READY
    if retirement == "revoked":
        with world.connect() as connection:
            connection.execute("""
                ALTER TABLE audit.audit_events ADD CONSTRAINT fixture_deny_handoff_audit CHECK (action<>'WORKER_COORDINATION_MANAGER_DECIDED')
            """)
        try:
            with pytest.raises(IntegrityError, match="fixture_deny_handoff_audit"):
                await decide()
            with world.connect() as connection:
                assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (child,)).fetchone() == ("PREPARING",)
                assert connection.execute("SELECT count(*) FROM agents.worker_coordination_manager_decisions").fetchone() == (0,)
        finally:
            with world.connect() as connection:
                connection.execute("ALTER TABLE audit.audit_events DROP CONSTRAINT fixture_deny_handoff_audit")
    approval, replay = await asyncio.gather(decide(), decide())
    assert approval == replay and approval.approved_child_run_id == child and approval.handoff_disposition_ref == approval.id
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        with pytest.raises(ProblemError) as gate_denied:
            await coordination_run_purpose(uow.session, organization_id=ORG_A, project_id=PRJ_A, worker_run_id=child)
        assert gate_denied.value.code is ErrorCode.ACCESS_DENIED
    replacement, replacement_grant = await prepare(5, separate_context=True)
    with pytest.raises(ProblemError) as other_request:
        await decide(other)
    assert other_request.value.code is ErrorCode.OPERATION_NOT_READY
    with pytest.raises(ProblemError) as changed:
        await decide(rationale="Conflicting rationale.")
    assert changed.value.code is ErrorCode.STATE_TRANSITION_NOT_ALLOWED
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (source.id,)).fetchone() == ("RUNNING",)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (child,)).fetchone() == ("WAITING_FOR_GATE",)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (ambiguous,)).fetchone() == ("PREPARING",)
        assert connection.execute("SELECT revoked_at FROM execution.worker_run_grants WHERE id IN (%s,%s)",
                                  (scope.grant_id, child_grant)).fetchall() == [(None,), (None,)]
        assert connection.execute("SELECT count(*) FROM agents.worker_coordination_manager_decisions").fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s", (child,)).fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM agents.worker_coordination_executions").fetchone() == (0,)
        if retirement == "revoked":
            connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (child_grant,))
        else:
            connection.execute("""
                UPDATE agents.worker_runs SET deadline_at=clock_timestamp(),row_version=row_version+1 WHERE id=%s
            """, (child,))
        old_context, = connection.execute("SELECT context_package_version_id FROM agents.worker_runs WHERE id=%s", (child,)).fetchone()
    await prepare(7, separate_context=True, reuse_context=old_context)
    second = await decide(other)
    assert second.approved_child_run_id == replacement and second.handoff_disposition_ref == second.id
    assert await decide() == approval
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (source.id,)).fetchone() == ("RUNNING",)
        assert connection.execute("SELECT revoked_at FROM execution.worker_run_grants WHERE id IN (%s,%s)",
                                  (scope.grant_id, replacement_grant)).fetchall() == [(None,), (None,)]
        assert connection.execute("SELECT count(*) FROM agents.worker_coordination_manager_decisions").fetchone() == (2,)
    config = replace(facts._config, lease_lifetime=timedelta(seconds=3)) if retirement == "revoked" else facts._config
    producer = PlanPrimaryProducer(factory, facts._policy, config, verification_mechanism=facts._mechanism)

    for target_run, target_grant, decision_id in (
        (child, child_grant, approval.id),
        (replacement, replacement_grant, approval.id),
    ):
        authority = PreparedPrimaryAuthority(target_run, target_grant, ORG_A, PRJ_A, source.operation_id, utc_now() + timedelta(minutes=2))
        with pytest.raises(ProblemError) as bad_binding:
            await producer.evaluate(authority, assignment_id=assignment, handoff=HandoffGateReservation(decision_id, limits.max_request_age))
        assert bad_binding.value.code is ErrorCode.ACCESS_DENIED

    async def evaluate_handoff():
        await prepare_coordination_gate_page(
            factory, producer, ORG_A, PRJ_A, namespace=namespace, after=None, page_size=5, timeout_seconds=3,
            max_request_age=limits.max_request_age,
        )

    await evaluate_handoff()
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", (replacement,)).fetchone() == (0,)
        baseline, candidate_context = connection.execute("""
            SELECT assessment.decision,child.context_package_version_id
            FROM governance.plan_worker_readiness_decisions assessment
            JOIN agents.worker_runs child ON child.operation_id=assessment.operation_id
            WHERE child.id=%s ORDER BY assessment.ordinal DESC LIMIT 1
        """, (replacement,)).fetchone()
    decision = baseline | {"decisionId": str(uuid4()), "contextPackageVersionId": str(candidate_context)}
    concurrent_writes = asyncio.Barrier(2)

    class ReadinessPolicy:
        async def authorize(self, assigned):
            if policy_mode == "parallel":
                await concurrent_writes.wait()
            return PlanWorkerDecisionGrant(assigned, "p1", decision["semanticPolicyVersion"], utc_now() + timedelta(seconds=20))

        async def revalidate(self, session, grant):
            return True

    policy_mode = "deny"

    class InputPolicy:
        async def authorize(self, binding):
            assert binding.handoff_decision_id == second.id
            return PlanReadinessInputGrant(binding, utc_now() + timedelta(seconds=20), "p1", policy_mode != "deny")

        async def revalidate(self, session, grant):
            return policy_mode != "revoke"

    input_control = ManagerReadinessInputControl(
        factory, InputPolicy(), ManagerReadinessInputConfig(
            acceptance.bindings[0], source.worker_definition_version_id, context.version_id, baseline["semanticPolicyVersion"], 4096,
        ), timeout_seconds=2, verification=facts._config.verification_plan,
        handoff=HandoffReadinessInputConfig(source.worker_definition_version_id, candidate_context, limits.max_request_age),
    )
    http_control = PlatformOperationControl(
        create_session_factory(engine_for("ai_res_platform_api")), failure_codes=frozenset(),
        readiness=ManagerReadinessControl(factory, ReadinessPolicy(), timeout_seconds=2), readiness_input=input_control,
    )
    signing_key = Ed25519PrivateKey.generate()
    ttl = timedelta(seconds=20)
    credential_limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = PlatformCredentialIssuer(signing_key, credential_limits)
    app = create_platform_v2_app(
        http_control, PlatformCredentialVerifier([signing_key.public_key()], credential_limits), max_body_bytes=4096, body_timeout_seconds=2,
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
        async def call(action, extra=None, *, owner=assignment, run=workflow_run):
            body = {"workflowId": workflow, "workflowRunId": str(run)} | (extra or {})
            command = PlatformRequest(action, source.operation_id, canonical_json(body).encode())
            token = issuer.issue(command, assignment_id=owner, ttl=ttl)
            return await client.post(command.path, content=command.body, headers={"Authorization": f"Bearer {token}"})

        read, record = PlatformAction.READ_WORKER_READINESS_INPUT, PlatformAction.RECORD_WORKER_READINESS
        assert (await call(read, run=uuid4())).status_code == 404
        assert (await call(read, owner=uuid4())).status_code == 404
        assert (await call(read)).status_code == 404
        policy_mode = "revoke"
        assert (await call(read)).status_code == 404
        policy_mode = "allow"
        with monkeypatch.context() as patch:
            patch.setattr(input_control, "_handoff", None)
            assert (await call(read)).json()["status"] == "WAITING"
            patch.setattr(input_control, "_handoff", HandoffReadinessInputConfig(source.worker_definition_version_id, old_context, limits.max_request_age))
            assert (await call(read)).json()["status"] == "WAITING"
        response = await call(read)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        snapshot = PlanWorkerReadinessInput.model_validate(response.json())
        assert snapshot.context_package_version_id == candidate_context and snapshot.task_id == task
        assert "reworkWorkerRunId" not in response.json()
        assert (await call(record, {"decision": decision, "inputSha256": "a" * 64})).status_code == 404
        request_body = {"decision": decision, "inputSha256": snapshot.input_sha256}
        with world.connect() as connection:
            connection.execute("""
                UPDATE platform.operation_execution_assignments
                SET allowed_actions=array_remove(allowed_actions,'plan.read_worker_readiness_input') WHERE id=%s
            """, (assignment,))
        assert (await call(record, {"decision": decision})).status_code == 404
        with world.connect() as connection:
            connection.execute("""
                UPDATE platform.operation_execution_assignments SET allowed_actions=allowed_actions || ARRAY['plan.read_worker_readiness_input']
                WHERE id=%s
            """, (assignment,))
        policy_mode = "revoke"
        assert (await call(record, request_body)).status_code == 404
        policy_mode = "parallel"
        recorded, concurrent_replay = await asyncio.gather(call(record, request_body), call(record, request_body))
        policy_mode = "allow"
        assert recorded.status_code == 200 and recorded.json()["decisionId"] == decision["decisionId"]
        assert concurrent_replay.status_code == 200 and concurrent_replay.json() == recorded.json()
        assert (await call(read)).json()["status"] == "WAITING"
        assert (await call(record, request_body)).json() == recorded.json()
        assert (await call(record, request_body | {"decision": decision | {"decisionId": str(uuid4())}})).status_code == 409
    with world.connect() as connection:
        assert connection.execute("""
            SELECT count(*) FROM audit.audit_events WHERE action='MANAGER_WORKER_READINESS_RECORDED'
              AND details->>'decisionId'=%s AND details->>'handoffDecisionId'=%s
        """, (decision["decisionId"], str(second.id))).fetchone() == (1,)
    if retirement == "revoked":
        def evaluator_unavailable(*args, **kwargs):
            raise ValueError("Rule evaluator temporarily unavailable")
        with monkeypatch.context() as faults:
            faults.setattr(plan_primary_gate, "evaluate_rules", evaluator_unavailable)
            await evaluate_handoff()
        with world.connect() as connection:
            assert connection.execute("""
                SELECT evaluation_number,evaluation_status,gate_outcome FROM execution.readiness_evaluations WHERE worker_run_id=%s
            """, (replacement,)).fetchone() == (1, "EVALUATOR_ERROR", None)
    await evaluate_handoff()
    await evaluate_handoff()
    with world.connect() as connection:
        expected_evaluations = 2 if retirement == "revoked" else 1
        gate, = connection.execute("""
            SELECT id FROM execution.readiness_evaluations WHERE worker_run_id=%s AND gate_outcome='READY'
              AND ready_snapshot#>>'{snapshot,coordination_run_purpose}'='HANDOFF'
              AND ready_snapshot#>>'{snapshot,handoff_decision_id}'=%s
        """, (replacement, str(second.id))).fetchone()
        assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id IN (%s,%s)",
                                  (child, replacement)).fetchone() == (expected_evaluations,)
        assert connection.execute("""
            SELECT lease.expires_at<=least(request.received_at+%s,origin.expires_at,run.deadline_at,source.deadline_at)
            FROM execution.readiness_dispatch_leases lease JOIN agents.worker_runs run ON run.id=lease.worker_run_id
            JOIN agents.worker_coordination_requests request ON request.id=%s
            JOIN execution.worker_run_grants origin ON origin.id=request.source_grant_id
            JOIN agents.worker_runs source ON source.id=request.source_worker_run_id
            WHERE lease.evaluation_id=%s
        """, (limits.max_request_age, other.request_id, gate)).fetchone() == (True,)
        assert connection.execute("SELECT count(*) FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s", (replacement,)).fetchone() == (0,)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (replacement,)).fetchone() == ("WAITING_FOR_GATE",)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (source.id,)).fetchone() == ("RUNNING",)
        if retirement == "revoked":
            connection.execute("""
                SELECT pg_sleep(greatest(0,extract(epoch FROM expires_at-clock_timestamp())) + 0.05)
                FROM execution.readiness_dispatch_leases WHERE evaluation_id=%s
            """, (gate,))
    if retirement == "revoked":
        await evaluate_handoff()
        with world.connect() as connection:
            assert connection.execute("""
                SELECT evaluation_number,gate_outcome FROM execution.readiness_evaluations WHERE worker_run_id=%s ORDER BY evaluation_number DESC LIMIT 1
            """, (replacement,)).fetchone() == (3, "READY")
            assert connection.execute("""
                SELECT count(*) FROM execution.readiness_evaluation_events WHERE evaluation_id=%s AND event_type='readiness_evaluation.stale'
            """, (gate,)).fetchone() == (1,)
            assert connection.execute("SELECT count(*) FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s",
                                      (replacement,)).fetchone() == (0,)
    execution_policy = AsyncMock()
    assert await admit_coordination_execution_page(
        factory, CoordinationAdmission(execution_policy, limits), ORG_A, PRJ_A,
        namespace=namespace, after=None, page_size=5, timeout_seconds=3, publish_dispatch=True,
    ) is None
    execution_policy.decide_coordination.assert_not_awaited()

    with world.connect() as connection:
        gate, lease_id, scope_hash, lease_expires = connection.execute("""
            SELECT e.id,lease.id,g.scope_hash,lease.expires_at FROM execution.readiness_evaluations e
            JOIN execution.readiness_dispatch_leases lease ON (lease.worker_run_id,lease.evaluation_id)=(e.worker_run_id,e.id)
            JOIN execution.worker_run_grants g ON g.id=%s
            WHERE e.worker_run_id=%s ORDER BY e.evaluation_number DESC LIMIT 1
        """, (replacement_grant, replacement)).fetchone()

    bound = CoordinationExecutionCandidate(second, gate, replacement_grant, CoordinationExecutionAssignment(assignment, workflow_run, namespace))
    for invalid in (
        replace(bound, assignment=None),
        replace(bound, assignment=replace(bound.assignment, workflow_run_id=uuid4())),
        replace(bound, manager=replace(second, handoff_disposition_ref=approval.id)),
        replace(bound, child_grant_id=child_grant),
    ):
        with pytest.raises(ProblemError) as denied:
            await bind_coordination_execution(factory, execution_policy, invalid, limits, timeout_seconds=2)
        assert denied.value.code is ErrorCode.ACCESS_DENIED
    execution_policy.decide_coordination.assert_not_awaited()

    authority = uuid4()

    async def allow_binding(execution):
        assert execution.candidate == bound
        assert execution.derivative.purpose is CoordinationType.HANDOFF
        assert execution.derivative.authority.task_id == task
        assert execution.lease_id == lease_id and execution.grant_scope_hash == scope_hash
        policy_expires_at = execution.authority_expires_at
        if retirement in {"expired_deadline", "expired_policy"}:
            seconds = 10 if retirement == "expired_policy" else 30
            policy_expires_at = min(policy_expires_at, utc_now() + timedelta(seconds=seconds))
        return CoordinationPolicyEnvelope(
            execution, authority, PolicyDecision(effect=Effect.ALLOW, reason_code="FIXTURE", policy_version=execution.policy_version),
            policy_expires_at,
        )


    async def remove_readiness_authority(execution):
        approved = await allow_binding(execution)
        with world.connect() as connection:
            connection.execute("""
                UPDATE platform.operation_execution_assignments
                SET allowed_actions=array_remove(allowed_actions,'plan.read_worker_readiness_input') WHERE id=%s
            """, (assignment,))
        return approved

    execution_policy.decide_coordination.side_effect = remove_readiness_authority
    with pytest.raises(ProblemError) as no_longer_assigned:
        await bind_coordination_execution(factory, execution_policy, bound, limits, timeout_seconds=2)
    assert no_longer_assigned.value.code is ErrorCode.ACCESS_DENIED
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM agents.worker_coordination_executions").fetchone() == (0,)
        connection.execute("""
            UPDATE platform.operation_execution_assignments
            SET allowed_actions=allowed_actions || ARRAY['plan.read_worker_readiness_input'] WHERE id=%s
        """, (assignment,))

    execution_policy.reset_mock()
    if retirement == "policy_result_won":
        worker_factory = create_session_factory(engine_for("ai_res_worker_platform_api"))
        authority, issuer, ttl = _signed_worker_input(engine, worker_factory)
        writer = WorkerResultSubmission(
            worker_factory, authority, WorkerContracts.from_file(SCHEMA),
            WorkerOutputContracts({(schema_id, schema_version): schema}), IdempotencyKeyRing("test", {"test": b"s" * 32}),
        )
        command = WorkerPlatformRequest(WorkerPlatformAction.STORE_RESULT, source.id, canonical_json({
            "assignmentId": str(dispatch.assignment_id), "operationId": str(source.operation_id),
            "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
            "idempotencyKey": "result-won", "result": valid_result(source, findings=[], completedAt=utc_now().isoformat()),
        }).encode())

        async def submit_result_then_deny(execution):
            approved = await allow_binding(execution)
            token = issuer.issue_bound(command, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
            authorized = await authority.authorize_result(source.id, token, command.body, method="POST", path=command.path.encode(), query=b"")
            await writer.execute(authorized, command.body)
            return replace(approved, decision=PolicyDecision(effect=Effect.DENY, reason_code="FIXTURE", policy_version=execution.policy_version))

        execution_policy.decide_coordination.side_effect = submit_result_then_deny
        with pytest.raises(ProblemError) as changed:
            await bind_coordination_execution(factory, execution_policy, bound, limits, timeout_seconds=2)
        assert changed.value.code is ErrorCode.ACCESS_DENIED
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (source.id,)).fetchone() == ("RESULT_SUBMITTED",)
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (replacement,)).fetchone() == ("WAITING_FOR_GATE",)
            assert connection.execute("""
                SELECT count(*) FROM agents.worker_coordination_policy_decisions WHERE request_id=%s
            """, (other.request_id,)).fetchone() == (0,)
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_executions").fetchone() == (0,)
        return
    if retirement == "policy_denied":
        async def deny_binding(execution):
            approved = await allow_binding(execution)
            return replace(approved, decision=PolicyDecision(effect=Effect.DENY, reason_code="FIXTURE", policy_version=execution.policy_version))

        execution_policy.decide_coordination.side_effect = deny_binding
        from ai_res.application.worker_coordination import SqlAuditWriter

        async def reject_audit(_writer, _record):
            raise RuntimeError("fixture audit failure")

        with monkeypatch.context() as faults:
            faults.setattr(SqlAuditWriter, "write", reject_audit)
            with pytest.raises(RuntimeError, match="fixture audit failure"):
                await bind_coordination_execution(factory, execution_policy, bound, limits, timeout_seconds=2)
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (replacement,)).fetchone() == ("WAITING_FOR_GATE",)
            assert connection.execute("SELECT revoked_at FROM execution.worker_run_grants WHERE id=%s", (replacement_grant,)).fetchone() == (None,)
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_policy_decisions WHERE request_id=%s",
                                      (other.request_id,)).fetchone() == (0,)
        execution_policy.decide_coordination.reset_mock()
        for _ in range(2):
            with pytest.raises(ProblemError) as denied:
                await bind_coordination_execution(factory, execution_policy, bound, limits, timeout_seconds=2)
            assert denied.value.code is ErrorCode.ACCESS_DENIED
        execution_policy.decide_coordination.assert_awaited_once()
        with world.connect() as connection:
            assert connection.execute("""
                SELECT status,started_at FROM agents.worker_runs WHERE id=%s
            """, (replacement,)).fetchone() == ("CANCELLED", None)
            assert connection.execute("""
                SELECT count(*) FROM agents.worker_run_events e
                JOIN agents.worker_coordination_policy_decisions p ON p.decision_event_id=e.causation_id
                WHERE e.worker_run_id=%s AND e.event_type='worker_run.cancelled' AND p.effect='DENY' AND p.request_id=%s
            """, (replacement, other.request_id)).fetchone() == (1,)
            assert connection.execute("""
                SELECT revoked_at IS NOT NULL FROM execution.worker_run_grants WHERE id=%s
            """, (replacement_grant,)).fetchone() == (True,)
            assert connection.execute("""
                SELECT w.status,g.revoked_at FROM agents.worker_runs w
                JOIN execution.worker_run_grants g ON g.worker_run_id=w.id WHERE (w.id,g.id)=(%s,%s)
            """, (source.id, scope.grant_id)).fetchone() == ("RUNNING", None)
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (ambiguous,)).fetchone() == ("PREPARING",)
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_executions").fetchone() == (0,)
            assert connection.execute("SELECT count(*) FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s",
                                      (replacement,)).fetchone() == (0,)
            assert connection.execute("""
                SELECT count(*) FROM audit.audit_events audit JOIN agents.worker_run_events event
                  ON audit.details->>'candidateCancelledEventId'=event.event_id::text
                WHERE audit.action='WORKER_COORDINATION_EXECUTION_DENIED' AND event.worker_run_id=%s
            """, (replacement,)).fetchone() == (1,)
        return
    execution_policy.decide_coordination.side_effect = allow_binding
    if retirement == "revoked":
        await admit_coordination_execution_page(
            factory, CoordinationAdmission(execution_policy, limits), ORG_A, PRJ_A,
            namespace=namespace, after=None, page_size=5, timeout_seconds=3, publish_dispatch=True, publish_handoff=True,
        )
        execution_policy.decide_coordination.assert_awaited_once()
        with world.connect() as connection:
            assert connection.execute("""
                SELECT count(*) FROM agents.worker_coordination_executions b
                JOIN platform.worker_dispatch_assignments d ON (d.worker_run_id,d.evaluation_id,d.grant_id)=
                    (b.child_worker_run_id,b.child_evaluation_id,b.child_grant_id)
                WHERE b.manager_decision_id=%s AND d.operation_assignment_id=%s
            """, (second.id, assignment)).fetchone() == (1,)
    result = await bind_coordination_execution(factory, execution_policy, bound, limits, timeout_seconds=2)
    assert result.run_purpose is CoordinationType.HANDOFF
    assert await bind_coordination_execution(factory, execution_policy, bound, limits, timeout_seconds=2) == result
    execution_policy.decide_coordination.assert_awaited_once()
    with world.connect() as connection:
        assert connection.execute("""
            SELECT parent_worker_run_id,child_worker_run_id,child_evaluation_id,child_lease_id,child_grant_id,
                   run_purpose,manager_decision_id,handoff_disposition_ref,policy_authority_id
            FROM agents.worker_coordination_executions
        """).fetchall() == [(source.id, replacement, gate, lease_id, replacement_grant, "HANDOFF", second.id, second.id, authority)]
        assert connection.execute("""
            SELECT execution.matches_coordination_dispatch_scope(%s,%s,%s,%s,%s,%s,%s,%s)
        """, (ORG_A, PRJ_A, replacement, gate, lease_id, replacement_grant, scope_hash, namespace)).fetchone() == (True,)
        assert connection.execute("""
            SELECT action FROM audit.audit_events WHERE action='WORKER_COORDINATION_EXECUTION_BOUND' AND object_id=%s
        """, (other.request_id,)).fetchall() == [("WORKER_COORDINATION_EXECUTION_BOUND",)]
        assert connection.execute("""
            SELECT status, revoked_at FROM agents.worker_runs w JOIN execution.worker_run_grants g ON g.worker_run_id=w.id
            WHERE w.id=%s AND g.id=%s
        """, (source.id, scope.grant_id)).fetchone() == ("RUNNING", None)

    await admit_coordination_execution_page(
        factory, CoordinationAdmission(execution_policy, limits), ORG_A, PRJ_A,
        namespace=namespace, after=None, page_size=5, timeout_seconds=3, publish_dispatch=True, publish_handoff=True,
    )
    await admit_coordination_execution_page(
        factory, CoordinationAdmission(execution_policy, limits), ORG_A, PRJ_A,
        namespace=namespace, after=None, page_size=5, timeout_seconds=3, publish_dispatch=True, publish_handoff=True,
    )
    execution_policy.decide_coordination.assert_awaited_once()
    with world.connect() as connection:
        published, = connection.execute("""
            SELECT id FROM platform.worker_dispatch_assignments
            WHERE (operation_assignment_id,worker_run_id,evaluation_id,grant_id)=(%s,%s,%s,%s)
        """, (assignment, replacement, gate, replacement_grant)).fetchone()
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (source.id,)).fetchone() == ("RUNNING",)
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        pending = (await uow.session.execute(text("""
            SELECT dispatch_id,invalidate FROM platform.pending_plan_dispatch_wakes(NULL,10,:namespace)
        """), {"namespace": namespace})).all()
        assert (published, False) in pending
        staged = (await uow.session.execute(text("""
            SELECT event_id,operation_id,workflow_run_id,namespace,delivered
            FROM platform.stage_plan_dispatch_wake(:dispatch,FALSE)
        """), {"dispatch": published})).one()
        duplicate = (await uow.session.execute(text("""
            SELECT event_id,operation_id,workflow_run_id,namespace,delivered
            FROM platform.stage_plan_dispatch_wake(:dispatch,FALSE)
        """), {"dispatch": published})).one()
        assert staged == duplicate and tuple(staged)[1:] == (source.operation_id, workflow_run, namespace, False)
    with world.connect("ai_res_platform_api") as connection:
        assert connection.execute("""
            SELECT dispatch_id,worker_run_id,evaluation_id,grant_id
            FROM platform.read_assigned_plan_worker_dispatch(%s,%s,%s,%s)
        """, (assignment, source.operation_id, workflow, workflow_run)).fetchone() == (published, replacement, gate, replacement_grant)
        wake = "SELECT platform.matches_plan_dispatch_wake(%s,%s,%s,%s,NULL)"
        assert connection.execute(wake, (staged.event_id, source.operation_id, workflow_run, namespace)).fetchone() == (True,)
        assert connection.execute(wake, (staged.event_id, source.operation_id, uuid4(), namespace)).fetchone() == (False,)

    selector = "SELECT * FROM execution.resolve_active_handoff_dispatch(%s,%s,%s,%s,%s,%s)"
    identity = (assignment, source.operation_id, workflow, workflow_run, staged.event_id, source.id)
    with world.connect() as connection:
        assert connection.execute(selector, identity).fetchone() == (published, replacement, gate, replacement_grant)
        for position in (0, 1, 3, 4, 5):
            wrong = (*identity[:position], uuid4(), *identity[position + 1:])
            assert connection.execute(selector, wrong).fetchone() is None
        assert connection.execute(selector, (*identity[:2], workflow + "-other", *identity[3:])).fetchone() is None
    with world.connect("ai_res_platform_api") as connection, pytest.raises(InsufficientPrivilege):
        connection.execute(selector, identity)

    if retirement == "expired_policy":
        fresh_run, fresh_grant = await prepare(8, separate_context=True)
        new_request = await submit(proposal.model_copy(update={
            "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()), "purpose": "Transfer work after the prior authorization expired.",
        }))
        with pytest.raises(ProblemError) as still_live:
            await decide(new_request)
        assert still_live.value.code is ErrorCode.OPERATION_NOT_READY
        with world.connect() as connection:
            connection.execute("""
                SELECT pg_sleep(greatest(0,extract(epoch FROM policy_expires_at-clock_timestamp())) + 0.02)
                FROM agents.worker_coordination_executions WHERE child_worker_run_id=%s
            """, (replacement,))
            assert connection.execute(selector, identity).fetchone() is None
            assert connection.execute("""
                SELECT g.revoked_at IS NULL AND least(g.expires_at,l.expires_at)>clock_timestamp()
                FROM execution.worker_run_grants g
                JOIN execution.readiness_dispatch_leases l ON l.worker_run_id=g.worker_run_id
                WHERE (g.id,l.id)=(%s,%s)
            """, (replacement_grant, lease_id)).fetchone() == (True,)
        with world.connect("ai_res_platform_api") as connection:
            assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,21,1)", (
                published, source.operation_id, workflow_run, replacement, gate, replacement_grant, namespace,
                f"worker-run-{replacement}", b"x" * 32,
            )).fetchone() == (False,)
        with pytest.raises(ProblemError) as stale:
            await bind_coordination_execution(factory, execution_policy, bound, limits, timeout_seconds=2)
        assert stale.value.code is ErrorCode.ACCESS_DENIED
        renewed = await decide(new_request)
        assert renewed.approved_child_run_id == fresh_run and renewed.handoff_disposition_ref == renewed.id
        assert await decide(other) == second
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (source.id,)).fetchone() == ("RUNNING",)
            assert connection.execute("SELECT started_at FROM agents.worker_runs WHERE id=%s", (replacement,)).fetchone() == (None,)
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_executions").fetchone() == (1,)
            assert connection.execute("SELECT count(*) FROM platform.worker_dispatch_assignments WHERE grant_id=%s",
                                      (fresh_grant,)).fetchone() == (0,)

    if native is not None:
        await native.transfer(
            engine, facts, WorkerOutputContracts({(schema_id, schema_version): schema}), limits.max_request_age,
            WorkerDispatch(
                operation_id=source.operation_id, worker_run_id=replacement, assignment_id=published,
                readiness_evaluation_id=gate, run_grant_id=replacement_grant,
            ),
            staged.event_id,
        )
    elif retirement == "expired_deadline":
        with world.connect("ai_res_platform_api") as connection:
            wake_binding = (staged.event_id, source.operation_id, workflow_run, namespace)
            for candidate_dispatch, candidate_source, expected in (
                (published, source.id, True),
                (dispatch.assignment_id, source.id, False),
                (published, replacement, False),
                (published, None, False),
            ):
                with connection.transaction():
                    connection.execute("""
                        SELECT set_config('app.plan_wake_expected_dispatch_id',%s,true),
                               set_config('app.plan_wake_source_run_id',%s,true)
                    """, (str(candidate_dispatch), str(candidate_source) if candidate_source else ""))
                    assert connection.execute(wake, wake_binding).fetchone() == (expected,)
            assert connection.execute(wake, wake_binding).fetchone() == (True,)
        await _check_active_handoff_api(
            create_session_factory(engine_for("ai_res_platform_api")),
            identity, (published, replacement, gate, replacement_grant), namespace,
        )
        await _exercise_handoff_transfer(
            world, engine, source.id, dispatch.assignment_id, scope.grant_id, replacement, replacement_grant,
            DispatchLease(lease_id, replacement, gate, lease_expires), assignment, workflow, workflow_run, source.operation_id, correlation,
            worker_factory=create_session_factory(engine_for("ai_res_worker_platform_api")),
            outbox_factory=create_session_factory(engine_for("ai_res_outbox_dispatcher")),
            platform_factory=create_session_factory(engine_for("ai_res_platform_api")), facts=facts, request_age=limits.max_request_age,
            outputs=WorkerOutputContracts({(schema_id, schema_version): schema}), monkeypatch=monkeypatch, wake_event_id=staged.event_id,
        )


async def _check_active_handoff_api(factory, identity, dispatch, namespace):
    assignment, operation, workflow, workflow_run, wake, source = identity
    key = Ed25519PrivateKey.generate()
    ttl = timedelta(seconds=20)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = PlatformCredentialIssuer(key, limits)
    app = create_platform_v2_app(
        PlatformOperationControl(factory, failure_codes=frozenset()),
        PlatformCredentialVerifier([key.public_key()], limits), max_body_bytes=4096, body_timeout_seconds=2,
    )
    native_key = Ed25519PrivateKey.generate()
    native_issuer = AuthControlCredentialIssuer(native_key, limits)
    native_verifier = PlatformCredentialVerifier([], limits, auth_control_keys=[native_key.public_key()])
    audit = PlatformOperationControl(factory, failure_codes=frozenset())
    register_native_auth_control(app, NativeAuthControl(factory, audit), audit, native_verifier, max_bytes=4096, timeout_seconds=2)
    base = {"workflowId": workflow, "workflowRunId": str(workflow_run)}
    selection = {"wakeEventId": str(wake), "sourceWorkerRunId": str(source)}
    waiting = {"operationId": str(operation), "status": "WAITING", "reason": "NO_READY_ASSIGNMENT"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
        async def witness(**selectors):
            body = {
                "eventId": str(wake), "operationId": str(operation), "workflowRunId": str(workflow_run),
                "namespace": namespace, "invalidatedAssignmentId": "",
            } | selectors
            command = AuthControlRequest(AuthControlAction.AUTHORIZE_PLAN_DISPATCH_WAKE, canonical_json(body).encode())
            token = native_issuer.issue(command, ttl=ttl)
            return await client.post(command.path, content=command.body, headers={"Authorization": f"Bearer {token}"})

        assert (await witness()).status_code == 204
        assert (await witness(expectedDispatchId=str(dispatch[0]), sourceWorkerRunId=str(source))).status_code == 204
        assert (await witness(expectedDispatchId=str(uuid4()), sourceWorkerRunId=str(source))).status_code == 403
        assert (await witness(expectedDispatchId=str(dispatch[0]), sourceWorkerRunId=str(dispatch[1]))).status_code == 403
        assert (await witness(expectedDispatchId=str(dispatch[0]))).status_code >= 400

        async def read(body, *, owner=assignment):
            command = PlatformRequest(PlatformAction.READ_WORKER_DISPATCH, operation, canonical_json(body).encode())
            token = issuer.issue(command, assignment_id=owner, ttl=ttl)
            return await client.post(command.path, content=command.body, headers={"Authorization": f"Bearer {token}"})

        response = await read(base | selection)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert response.json() == {
            "operationId": str(operation), "status": "READY", "assignmentId": str(dispatch[0]), "workerRunId": str(dispatch[1]),
            "readinessEvaluationId": str(dispatch[2]), "runGrantId": str(dispatch[3]),
        }
        for key in selection:
            mismatch = await read(base | selection | {key: str(uuid4())})
            assert mismatch.status_code == 200 and mismatch.json() == waiting
            assert (await read(base | {key: selection[key]})).status_code == 422
            assert (await read(base | selection | {key: None})).status_code == 422
        assert (await read(base | selection, owner=uuid4())).status_code == 404
        assert (await read(base | selection | {"workflowRunId": str(uuid4())})).status_code == 404
        signed = PlatformRequest(PlatformAction.READ_WORKER_DISPATCH, operation, canonical_json(base | selection).encode())
        token = issuer.issue(signed, assignment_id=assignment, ttl=ttl)
        tampered = canonical_json(base | selection | {"sourceWorkerRunId": str(uuid4())}).encode()
        assert (await client.post(signed.path, content=tampered, headers={"Authorization": f"Bearer {token}"})).status_code == 401
        # A deliberately unmatched selector must not affect the next legacy read.
        assert (await read(base | selection | {"wakeEventId": str(uuid4())})).json() == waiting
        assert (await read(base)).json() == response.json()


async def _check_leased_handoff_delivery(
    factory, outbox_factory, platform_factory, contract, namespace, operation, workflow, workflow_run, event_id, source_id, source_dispatch_id,
):
    converter = DataConverter.default
    send = AsyncMock(side_effect=[TimeoutError, None])

    def temporal_client(target_namespace, identity):
        config = SimpleNamespace(
            tls=TLSConfig(server_root_ca_cert=b"fixture-ca", domain="temporal", client_cert=identity, client_private_key=identity),
            http_connect_proxy_config=None, api_key=None, rpc_metadata={}, target_host="temporal:7233",
        )
        return SimpleNamespace(
            namespace=target_namespace, service_client=SimpleNamespace(config=config), data_converter=converter,
            workflow_service=SimpleNamespace(signal_workflow_execution=send),
        )

    ttl = timedelta(seconds=15)
    key = Ed25519PrivateKey.generate()
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = AssignedDeliveryCredentialIssuer(key, limits)
    verifier = PlatformCredentialVerifier([], limits, delivery_keys=[key.public_key()])

    def listener(target_namespace):
        backend = AssignedDeliveryBackend(
            factory, start_client=temporal_client(target_namespace, b"fixture-start"),
            cancel_client=temporal_client(target_namespace, b"fixture-cancel"), cancel_deadline=ttl,
        )
        return create_assigned_delivery_app(AssignedDeliveryControl(factory, backend, contract), verifier, max_body_bytes=4096, timeout_seconds=2)

    async def deliver(app, row, *, attempt=None):
        lease = DeliveryLease(row_id=row.id, lease_owner="handoff", attempt=attempt or row.attempt_count, replay_count=row.replay_count)
        wire = AssignedDeliveryRequest(lease.model_dump_json(by_alias=True).encode())
        token = issuer.issue(wire, ttl=ttl)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.test") as client:
            return await client.post(wire.path, content=wire.body, headers={"Authorization": f"Bearer {token}"})

    async def claim():
        async with UnitOfWork(outbox_factory) as uow:
            row, = await OutboxRepository(uow.session).claim("handoff", 1, 30, 3, [HANDOFF_CANCEL_DESTINATION], assigned_namespace=namespace)
            assert (row.event_id, row.aggregate_id, row.dispatch_namespace) == (event_id, source_id, namespace)
            return row

    pending = await claim()
    app = listener(namespace)
    assert (await deliver(listener("wrong-namespace"), pending)).status_code == 409
    send.assert_not_awaited()
    assert (await deliver(app, pending)).status_code == 503
    async with UnitOfWork(outbox_factory) as uow:
        assert await OutboxRepository(uow.session).mark_failed(pending.id, "handoff", pending.attempt_count, "PUBLISH_FAILED", utc_now(), 3)
    retried = await claim()
    assert retried.id == pending.id and retried.attempt_count == pending.attempt_count + 1
    assert (await deliver(app, retried, attempt=pending.attempt_count)).status_code == 409
    assert (await deliver(app, retried)).status_code == 503
    async with UnitOfWork(factory) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        source = await WorkerRunRepository(uow.session).get(source_id)
        assert source is not None and source.status == "CANCEL_REQUESTED"
        await uow.session.execute(text("""
            UPDATE agents.worker_runs SET deadline_at=now()-interval '1 second',row_version=row_version+1 WHERE id=:id
        """), {"id": source_id})

    async with UnitOfWork(outbox_factory) as uow:
        outbox = OutboxRepository(uow.session)
        assert await outbox.mark_failed(retried.id, "handoff", retried.attempt_count, "PUBLISH_FAILED", None, 2)
        assert await outbox.claim("handoff", 1, 30, 3, [HANDOFF_CANCEL_DESTINATION], assigned_namespace=namespace) == []

    native_key = Ed25519PrivateKey.generate()
    native_issuer = AuthControlCredentialIssuer(native_key, limits)
    native_verifier = PlatformCredentialVerifier([], limits, auth_control_keys=[native_key.public_key()])
    audit = PlatformOperationControl(platform_factory, failure_codes=frozenset())
    native = create_platform_v2_app(audit, native_verifier, max_body_bytes=4096, body_timeout_seconds=2)
    register_native_auth_control(native, NativeAuthControl(platform_factory, audit), audit, native_verifier, max_bytes=4096, timeout_seconds=2)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=native), base_url="https://platform.test") as client:
        digest = sha256(f"ai-res/handoff-source-stopped/v1:{event_id}".encode()).hexdigest()
        witness = AuthControlRequest(AuthControlAction.REGISTER_TASK, canonical_json({
            "tokenSha256": digest, "principal": "MANAGER_RUNTIME", "namespace": namespace, "queue": "ai-res-manager",
            "taskKind": "WORKFLOW", "operationId": str(operation), "workflowRunId": str(workflow_run),
        }).encode())
        token = native_issuer.issue(witness, ttl=ttl)
        assert (await client.post(witness.path, content=witness.body, headers={"Authorization": f"Bearer {token}"})).status_code == 204

    confirmed = await claim()
    assert confirmed.id == retried.id and confirmed.replay_count == retried.replay_count + 1 and confirmed.attempt_count == 1
    assert (await deliver(app, retried)).status_code == 409
    assert (await deliver(app, confirmed)).status_code == 204
    # Simulate a lost final 204. With the same lease, read the settled outcome without another write or signal.
    assert (await deliver(app, confirmed)).status_code == 204
    async with UnitOfWork(outbox_factory) as uow:
        assert await OutboxRepository(uow.session).mark_published(confirmed.id, "handoff", confirmed.attempt_count, confirmed.replay_count)
    first, second = (call.args[0] for call in send.await_args_list)
    assert first == second and first.request_id == str(event_id)
    assert first.workflow_execution.workflow_id == workflow and first.workflow_execution.run_id == str(workflow_run)
    assert first.namespace == namespace and first.signal_name == "cancel_handoff_source_v1"
    assert await converter.decode(first.input.payloads) == [
        {"event_id": str(event_id), "source_dispatch_id": str(source_dispatch_id), "source_worker_run_id": str(source_id)},
    ]


async def _check_signed_handoff_stop(factory, namespace, operation, workflow_run, event_id, source_id, source_dispatch_id, digest, native_start):
    key = Ed25519PrivateKey.generate()
    ttl = timedelta(seconds=20)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = AuthControlCredentialIssuer(key, limits)
    verifier = PlatformCredentialVerifier([], limits, auth_control_keys=[key.public_key()])
    audit = PlatformOperationControl(factory, failure_codes=frozenset())
    app = create_platform_v2_app(audit, verifier, max_body_bytes=4096, body_timeout_seconds=2)
    register_native_auth_control(app, NativeAuthControl(factory, audit), audit, verifier, max_bytes=4096, timeout_seconds=2)
    base = {"namespace": namespace, "operationId": str(operation), "workflowRunId": str(workflow_run)}
    signal = base | {"eventId": str(event_id), "sourceWorkerRunId": str(source_id), "sourceDispatchId": str(source_dispatch_id)}
    heartbeat = base | {
        "activityId": f"worker-run-{source_id}", "activityType": "execute_worker_run", "taskQueue": "ai-res-workers",
        "principal": "WORKER_RUNTIME", "identity": "ai-res-worker-runtime", "tokenSha256": digest.hex(),
        "scheduledEventId": 20, "attempt": 2,
    }
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
        async def call(body):
            wire = AuthControlRequest(AuthControlAction.AUTHORIZE_HANDOFF_SOURCE_STOP, canonical_json(body).encode())
            token = issuer.issue(wire, ttl=ttl)
            return await client.post(wire.path, content=wire.body, headers={"Authorization": f"Bearer {token}"})

        response = await call(signal)
        assert response.status_code == 204 and response.content == b""
        assert (await call(signal | {"scheduledEventId": 20})).status_code == 204
        assert (await call(signal | {"scheduledEventId": 21})).status_code == 403
        assert (await call(heartbeat)).status_code == 204
        assert (await call(heartbeat | {"attempt": 1})).status_code == 403
        assert (await call(heartbeat | {"outcome": "COMPLETED"})).status_code == 422
        terminal = signal | {"scheduledEventId": 20, "timeoutAttempt": 2, "timeoutStartRequestId": str(native_start)}
        assert (await call(terminal)).status_code == 204
        assert (await call(terminal | {"timeoutAttempt": 1})).status_code == 403
        assert (await call(terminal | {"timeoutStartRequestId": str(uuid4())})).status_code == 403
        assert (await call(signal | {"timeoutAttempt": 2})).status_code == 422


async def _handoff_model_budget(engine, attempt, model_id, envelope, valid_until):
    async with tenant_uow(engine) as uow:
        profile = (await load_model_registry(uow.session)).resolve(model_id, utc_now())
    assert isinstance(attempt, AuthorizedWorkerResume)
    dispatch = attempt.dispatch
    scope = WorkerModelBudgetScope(ORG_A, PRJ_A, dispatch.operation_id, dispatch.worker_run_id, dispatch.run_grant_id)
    system, user, _ = render_worker_prompt(WorkerRunEnvelopeModel.model_validate(envelope))
    request = LLMRequest(
        request_id=str(dispatch.assignment_id), model_profile_id=profile.id, purpose="HANDOFF",
        budget_scope=scope.key, data_classification="INTERNAL", limits=LLMLimits(16, 2),
        messages=(Message(Role.SYSTEM, system), Message(Role.USER, user)), require_exact_profile=True,
    )
    admission = QAInputModelAdmission(
        attempt.grant_scope_hash, sha256(canonical_json(envelope).encode()).hexdigest(), profile, request.purpose,
        "INTERNAL", "EXTERNAL", "b1", 16, 2, min(valid_until, attempt.credential_expires_at),
    )

    async def authorize(current, selected, call):
        return (current, selected, call) == (attempt, profile, request)

    gateway_policy = GatewayPolicy()
    ledger = AssignedWorkerModelBudgetLedger(
        create_session_factory(engine), attempt, admission, request, envelope=envelope,
        gateway_policy=gateway_policy, authorize=authorize, policy_timeout_seconds=2,
    )
    guarded, _ = guard_messages(request.messages)
    input_tokens = sum(estimate_model_tokens(message.content, gateway_policy.bytes_per_token_estimate) for message in guarded)
    assert profile.cost_rates is not None
    quote = {"tokens": input_tokens + 16, "cost": profile.cost_rates.cost(input_tokens, 16), "currency": "USD"}
    return ledger, request, profile, quote


async def _exercise_handoff_transfer(
    database, engine, source_id, source_dispatch_id, source_grant_id, successor_id, successor_grant_id,
    successor_lease, assignment, workflow, workflow_run, operation, correlation, *,
    worker_factory, outbox_factory, platform_factory, facts, request_age, outputs, monkeypatch, wake_event_id,
):
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        successor_dispatch = await prepare_worker_dispatch(
            uow.session, operation_assignment_id=assignment, operation_id=operation,
            lease=successor_lease, grant_id=successor_grant_id,
        )

    digest = b"x" * 32
    with database.connect() as connection:
        namespace, = connection.execute(
            "SELECT namespace FROM platform.operation_execution_assignments WHERE id=%s", (assignment,),
        ).fetchone()
    with database.connect("ai_res_platform_api") as connection:
        register = "SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,21,1)"
        arguments = (
            successor_dispatch.assignment_id, operation, workflow_run, successor_id, successor_lease.evaluation_id,
            successor_grant_id, namespace, f"worker-run-{successor_id}", digest,
        )
        assert connection.execute(register, (*arguments[:2], uuid4(), *arguments[3:])).fetchone() == (False,)
        assert connection.execute(register, arguments).fetchone() == (True,)
    with database.connect() as connection:
        assert connection.execute("""
            SELECT * FROM execution.resolve_active_handoff_dispatch(%s,%s,%s,%s,%s,%s)
        """, (assignment, operation, workflow, workflow_run, wake_event_id, source_id)).fetchone() is None
    input_authority, issuer, ttl = _signed_worker_input(engine, worker_factory)
    request = _qa_input_request(successor_dispatch)
    credential = issuer.issue_bound(request, assignment_id=successor_dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
    authorized = await input_authority.authorize(successor_id, credential, request.body, method="POST", path=request.path.encode(), query=b"")
    assert isinstance(authorized, AuthorizedWorkerFirstInput)
    factory = create_session_factory(engine)
    source = PlanWorkerStartFactsSource(
        factory, facts._policy, facts._config, verification_mechanism=facts._mechanism,
        handoff_max_request_age=request_age,
    )
    contracts = WorkerContracts.from_file(SCHEMA)
    start = WorkerInputStart(
        factory, contracts, outputs, source, lease_lifetime=facts._config.lease_lifetime,
        purposes=frozenset({WorkerStartPurpose.HANDOFF}), facts_in_session=source.load_in_session,
    )
    prepared = await start.prepare(authorized)
    assert prepared.purpose is WorkerStartPurpose.HANDOFF and prepared.input.envelope["workerRunId"] == str(successor_id)
    model = WorkerInputModelBinding(facts._config.model_profile_id, 1, 64, 13)

    # Finish the real preliminary read before taking the parent lock. This
    # targets the final first-start transaction and its in-session facts.
    preliminary_read, resume_confirm = asyncio.Event(), asyncio.Event()

    async def pause_after_preliminary_read(first):
        current = await source(first)
        preliminary_read.set()
        await resume_confirm.wait()
        return current

    locked_start = WorkerInputStart(
        factory, contracts, outputs, pause_after_preliminary_read, lease_lifetime=facts._config.lease_lifetime,
        purposes=frozenset({WorkerStartPurpose.HANDOFF}), facts_in_session=source.load_in_session,
    )
    confirming = asyncio.create_task(locked_start.confirm(prepared, model, admission_expires_at=utc_now() + ttl))
    try:
        await asyncio.wait_for(preliminary_read.wait(), timeout=3)
        async with tenant_uow(engine) as cancellation, tenant_uow(engine) as observer:
            await cancellation.with_tenant(ORG_A, PRJ_A)
            await observer.with_tenant(ORG_A, PRJ_A)
            locked = await cancellation.session.scalar(text("""
                SELECT id FROM platform.operation_execution_assignments WHERE id=:assignment FOR UPDATE
            """), {"assignment": assignment})
            assert locked == assignment
            locker = await cancellation.session.scalar(text("SELECT pg_backend_pid()"))
            resume_confirm.set()
            try:
                async with asyncio.timeout(3):
                    while not await observer.session.scalar(text("""
                        SELECT EXISTS (
                            SELECT 1 FROM pg_locks waiter WHERE NOT waiter.granted AND :locker=ANY(pg_blocking_pids(waiter.pid))
                        )
                    """), {"locker": locker}):
                        assert not confirming.done(), "HANDOFF first entry returned before the parent lock probe."
                        await asyncio.sleep(0.01)
                assert await cancellation.session.scalar(text("""
                    SELECT id FROM operations.operations WHERE id=:operation FOR NO KEY UPDATE NOWAIT
                """), {"operation": operation}) == operation
            finally:
                confirming.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await confirming
    finally:
        if not confirming.done():
            confirming.cancel()
            await asyncio.gather(confirming, return_exceptions=True)

    # A real admitted input and issuance are insufficient to commit without the
    # transfer. This exercises the deferred DB constraint without stubbing it.
    with pytest.raises(IntegrityError) as missing_transfer:
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            repository = WorkerRunRepository(uow.session)
            successor = await repository.get(successor_id)
            await record_worker_result_input_scope(
                uow.session, successor_dispatch, contracts, prepared.input.envelope, persist_worker_envelope=True,
            )
            await uow.session.execute(text("""
                SELECT set_config('app.revalidated_worker_dispatch_lease',:lease,true),
                       set_config('app.worker_start_assignment',:assignment,true),
                       set_config('app.worker_start_token_digest',:digest,true)
            """), {"lease": str(successor_lease.id), "assignment": str(successor_dispatch.assignment_id), "digest": digest.hex()})
            await repository.confirm_first_execution(
                successor, successor_lease.evaluation_id, EventSpec(
                    "worker_run.started", 1, "SYSTEM", correlation, (DOMAIN_DESTINATION,),
                    {"startedWithReadinessEvaluationId": str(successor_lease.evaluation_id),
                     "workflowId": workflow, "workflowRunId": str(workflow_run)},
                    from_status="WAITING_FOR_GATE", to_status="RUNNING",
                ), workflow_id=workflow, workflow_run_id=workflow_run,
            )
    assert missing_transfer.value.orig.diag.constraint_name == "worker_handoff_atomic_transfer"

    build_envelope = aggregate_events.build_envelope

    def malformed_cancellation(**kwargs):
        envelope = build_envelope(**kwargs)
        if kwargs["event_type"] == "worker_run.cancel_requested":
            envelope["data"]["details"]["cancelReasonCode"] = "WRONG_REASON"
        return envelope

    with monkeypatch.context() as faults:
        faults.setattr(aggregate_events, "build_envelope", malformed_cancellation)
        with pytest.raises(ProblemError) as malformed:
            await start.confirm(prepared, model, admission_expires_at=utc_now() + ttl)
        assert malformed.value.code is ErrorCode.DEPENDENCY_UNAVAILABLE

    with database.connect() as connection:
        connection.execute("""
            ALTER TABLE audit.audit_events ADD CONSTRAINT fixture_reject_handoff_transfer
                CHECK (action<>'WORKER_RUN_HANDOFF_TRANSFERRED')
        """)
    try:
        with pytest.raises(ProblemError) as audit_failure:
            await start.confirm(prepared, model, admission_expires_at=utc_now() + ttl)
        assert audit_failure.value.code is ErrorCode.DEPENDENCY_UNAVAILABLE
        with database.connect() as connection:
            assert connection.execute("""
                SELECT w.status,g.revoked_at FROM agents.worker_runs w JOIN execution.worker_run_grants g ON w.id=g.worker_run_id
                WHERE w.id=%s AND g.id=%s
            """, (source_id, source_grant_id)).fetchone() == ("RUNNING", None)
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (successor_id,)).fetchone() == ("WAITING_FOR_GATE",)
            assert connection.execute("SELECT count(*) FROM audit.outbox_events WHERE destination=%s",
                                      (HANDOFF_CANCEL_DESTINATION,)).fetchone() == (0,)
            connection.execute("ALTER TABLE audit.audit_events DROP CONSTRAINT fixture_reject_handoff_transfer")

        with database.connect() as connection:
            proof = "SELECT execution.matches_handoff_transfer(%s,%s,%s,%s,%s,%s)"
            proof_args = (successor_dispatch.assignment_id, ORG_A, PRJ_A, successor_id, successor_lease.evaluation_id, successor_grant_id)
            assert connection.execute(proof, proof_args).fetchone() == (False,)
        with database.connect() as connection:
            source_evaluation, = connection.execute(
                "SELECT evaluation_id FROM platform.worker_dispatch_assignments WHERE id=%s", (source_dispatch_id,),
            ).fetchone()
        source_retry, native_start = b"i" * 32, uuid4()
        with database.connect("ai_res_platform_api") as connection, connection.transaction():
            connection.execute("""
                SELECT set_config('app.worker_native_start_request_id',%s,true),
                       set_config('app.worker_native_start_stamp','0',true)
            """, (str(native_start),))
            assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,20,2)", (
                source_dispatch_id, operation, workflow_run, source_id, source_evaluation,
                source_grant_id, namespace, f"worker-run-{source_id}", source_retry,
            )).fetchone() == (True,)
            assert connection.execute("SELECT platform.matches_handoff_source_stop(%s,%s,%s,NULL,%s,NULL,20,2,%s)", (
                operation, workflow_run, namespace, source_id, source_retry,
            )).fetchone() == (False,)

        await start.confirm(prepared, model, admission_expires_at=utc_now() + ttl)
        resumed = await input_authority.resume_first(authorized)
        assert resumed.dispatch == successor_dispatch
        with database.connect() as connection:
            assert connection.execute("""
                SELECT w.status,g.revoked_at IS NOT NULL,finished_at FROM agents.worker_runs w
                JOIN execution.worker_run_grants g ON w.id=g.worker_run_id WHERE w.id=%s AND g.id=%s
            """, (source_id, source_grant_id)).fetchone() == ("CANCEL_REQUESTED", True, None)
            assert connection.execute("""
                SELECT w.status,g.revoked_at,w.started_with_readiness_evaluation_id FROM agents.worker_runs w
                JOIN execution.worker_run_grants g ON w.id=g.worker_run_id WHERE w.id=%s AND g.id=%s
            """, (successor_id, successor_grant_id)).fetchone() == ("RUNNING", None, successor_lease.evaluation_id)
            event_id, envelope = connection.execute("""
                SELECT event_id,envelope FROM audit.outbox_events WHERE destination=%s AND aggregate_id=%s
            """, (HANDOFF_CANCEL_DESTINATION, source_id)).fetchone()
            contract = EventContract.from_file(Path(__file__).resolve().parents[4] / "contracts/asyncapi/AI_RES_Domain_Events_AsyncAPI_v1.7.yaml")
            contract.check(envelope)
            route = envelope["data"]
            start_event_id, = connection.execute("""
                SELECT event_id FROM agents.worker_run_events WHERE worker_run_id=%s AND event_type='worker_run.started'
            """, (successor_id,)).fetchone()
            assert route["causationId"] == str(start_event_id)
            assert route["transition"] == {"from": "RUNNING", "to": "CANCEL_REQUESTED"}
            assert route["details"]["cancelReasonCode"] == HANDOFF_CANCEL_REASON
            assert route["refs"] == [
                {"resourceType": "OPERATION_EXECUTION_ASSIGNMENT", "resourceId": str(assignment), "versionId": str(workflow_run)},
                {"resourceType": "WORKER_DISPATCH_ASSIGNMENT", "resourceId": str(source_dispatch_id)},
            ]
            assert connection.execute("""
                SELECT count(*) FROM audit.outbox_events WHERE event_id=%s AND aggregate_id=%s AND destination=%s
            """, (event_id, source_id, DOMAIN_DESTINATION)).fetchone() == (1,)
            assert connection.execute("""
                SELECT count(*) FROM audit.audit_events WHERE action='WORKER_RUN_HANDOFF_TRANSFERRED' AND object_id=%s
            """, (source_id,)).fetchone() == (1,)
            assert connection.execute("SELECT status FROM operations.operations WHERE id=%s", (operation,)).fetchone() == ("RUNNING",)

        async with UnitOfWork(outbox_factory) as uow:
            outbox = OutboxRepository(uow.session)
            assert await outbox.claim("plain-dispatcher", 10, 10, 3, destinations=[HANDOFF_CANCEL_DESTINATION]) == []
            assert await outbox.claim("assigned-dispatcher", 10, 10, 3, destinations=[HANDOFF_CANCEL_DESTINATION],
                                      assigned_namespace="wrong-namespace") == []
        with database.connect() as connection:
            assert connection.execute("""
                SELECT status,attempt_count FROM audit.outbox_events WHERE event_id=%s AND destination=%s
            """, (event_id, HANDOFF_CANCEL_DESTINATION)).fetchone() == ("PENDING", 0)

        target = HandoffCancellationTarget(source_id, source_dispatch_id, UUID(route["correlationId"]))
        selector = {"event_id": event_id, "operation_id": operation, "workflow_run_id": workflow_run, "namespace": namespace}
        async with tenant_uow(engine) as uow:
            assert await resolve_handoff_cancellation(uow.session, **selector) is None
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, uuid4())
            assert await resolve_handoff_cancellation(uow.session, **selector) is None
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            resolved = await resolve_handoff_cancellation(uow.session, **selector)
            assert resolved == target
            assert await resolve_handoff_cancellation(uow.session, **selector) == target
            for changed in (
                {"event_id": start_event_id}, {"event_id": uuid4()}, {"operation_id": uuid4()},
                {"workflow_run_id": uuid4()}, {"namespace": "another"},
            ):
                assert await resolve_handoff_cancellation(uow.session, **(selector | changed)) is None

        with database.connect("ai_res_platform_api") as connection:
            stop = "SELECT platform.matches_handoff_source_stop(%s,%s,%s,%s,%s,%s,%s,%s,%s)"
            authority = (operation, workflow_run, namespace, event_id, source_id, source_dispatch_id, 20, None, None)
            assert connection.execute(stop, authority).fetchone() == (True,)
            assert connection.execute(stop, (*authority[:6], None, None, None)).fetchone() == (True,)
            for index, invalid in enumerate((uuid4(), uuid4(), "foreign", start_event_id, successor_id, successor_dispatch.assignment_id, 21)):
                assert connection.execute(stop, (*authority[:index], invalid, *authority[index + 1:])).fetchone() == (False,)
            heartbeat = (operation, workflow_run, namespace, None, source_id, None, 20, 2, source_retry)
            assert connection.execute(stop, heartbeat).fetchone() == (True,)
            assert connection.execute(stop, (*heartbeat[:7], 1, b"h" * 32)).fetchone() == (False,)
            assert connection.execute(stop, (*heartbeat[:8], b"z" * 32)).fetchone() == (False,)
            assert connection.execute("SELECT platform.check_worker_activity_heartbeat(%s,%s,%s,%s,%s,20,2)", (
                operation, workflow_run, namespace, f"worker-run-{source_id}", source_retry,
            )).fetchone() == (False,)
        with database.connect() as connection, connection.transaction(force_rollback=True):
            connection.execute("""
                UPDATE audit.outbox_events SET status='QUARANTINED',last_error_code='PUBLISH_FAILED'
                WHERE event_id=%s AND destination=%s
            """, (event_id, HANDOFF_CANCEL_DESTINATION))
            connection.execute("SET LOCAL ROLE ai_res_platform_api")
            assert connection.execute(stop, authority).fetchone() == (True,)
            assert connection.execute(stop, (*authority[:6], None, None, None)).fetchone() == (False,)
            assert connection.execute(stop, heartbeat).fetchone() == (False,)
            connection.execute("""
                SELECT set_config('app.handoff_timeout_attempt','2',true),
                       set_config('app.handoff_timeout_start_request_id',%s,true)
            """, (str(native_start),))
            assert connection.execute(stop, authority).fetchone() == (True,)
        with database.connect() as connection, connection.transaction(force_rollback=True):
            connection.execute("""
                INSERT INTO execution.worker_budget_reservations
                    (id,organization_id,project_id,worker_run_id,reserved_tokens,reserved_cost)
                VALUES (%s,%s,%s,%s,1,0)
            """, (uuid4(), ORG_A, PRJ_A, source_id))
            connection.execute("SET LOCAL ROLE ai_res_platform_api")
            connection.execute("""
                SELECT set_config('app.handoff_timeout_attempt','2',true),
                       set_config('app.handoff_timeout_start_request_id',%s,true)
            """, (str(native_start),))
            assert connection.execute(stop, authority).fetchone() == (False,)
        await _check_signed_handoff_stop(
            platform_factory, namespace, operation, workflow_run, event_id, source_id, source_dispatch_id, source_retry, native_start,
        )

        await _check_leased_handoff_delivery(
            factory, outbox_factory, platform_factory, contract, namespace, operation, workflow, workflow_run, event_id, source_id, source_dispatch_id,
        )
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            assert await resolve_handoff_cancellation(uow.session, **selector) is None
        with database.connect() as connection:
            assert connection.execute("""
                SELECT event_type,causation_id FROM agents.worker_run_events
                WHERE worker_run_id=%s AND event_type='worker_run.cancelled'
            """, (source_id,)).fetchall() == [("worker_run.cancelled", event_id)]
            assert connection.execute("""
                SELECT count(*) FROM audit.audit_events WHERE action='WORKER_RUN_HANDOFF_SOURCE_CANCELLED' AND object_id=%s
            """, (source_id,)).fetchone() == (1,)
        with database.connect("ai_res_platform_api") as connection:
            assert connection.execute(stop, authority).fetchone() == (True,)
            assert connection.execute(stop, (*authority[:6], None, None, None)).fetchone() == (False,)
            assert connection.execute(stop, heartbeat).fetchone() == (False,)
        arguments = (successor_dispatch.assignment_id, operation, successor_id, successor_lease.evaluation_id,
                     successor_grant_id, digest, utc_now() + timedelta(seconds=20))
        with database.connect() as connection:
            connection.execute("""
                SELECT pg_sleep(greatest(0,extract(epoch FROM policy_expires_at-clock_timestamp()))+0.02)
                FROM agents.worker_coordination_executions WHERE child_worker_run_id=%s
            """, (successor_id,))
            assert connection.execute(proof, proof_args).fetchone() == (True,)
            for position in range(len(proof_args)):
                wrong = (*proof_args[:position], uuid4(), *proof_args[position + 1:])
                assert connection.execute(proof, wrong).fetchone() == (False,)
            model_input = """
                SELECT envelope,valid_until FROM execution.read_assigned_worker_budget_input(%s,%s,%s,%s,%s,%s,%s,%s)
            """
            envelope, budget_until = connection.execute(model_input, ("HANDOFF", *arguments)).fetchone()
            assert envelope["runPurpose"] == "HANDOFF"
            assert connection.execute(model_input, ("PRIMARY", *arguments)).fetchone() is None
            assert connection.execute(model_input, ("HANDOFF", *arguments[:4], source_grant_id, *arguments[5:])).fetchone() is None
        current_credential = issuer.issue_bound(request, assignment_id=successor_dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
        current = await input_authority.authorize(successor_id, current_credential, request.body, method="POST", path=request.path.encode(), query=b"")
        ledger, model_request, profile, quote = await _handoff_model_budget(engine, current, model.profile_id, envelope, budget_until)
        hold = await ledger.reserve_model_request(model_request, profile, **quote)
        await ledger.verify_model_dispatch(model_request, profile, hold)
        with database.connect() as connection:
            assert connection.execute("""
                SELECT product.operation_id,product.worker_run_id,product.worker_grant_id,run.worker_run_id,
                       product.reserved_tokens,run.reserved_tokens
                FROM execution.product_model_budget_reservations product
                JOIN execution.worker_budget_reservations run ON run.id=product.worker_budget_reservation_id
                WHERE product.id=%s
            """, (UUID(int=hold.token),)).fetchone() == (
                operation, successor_id, successor_grant_id, successor_id, quote["tokens"], quote["tokens"],
            )
        with database.connect("ai_res_worker_platform_api") as connection:
            query = """
                SELECT envelope->>'runPurpose',valid_until
                FROM platform.read_worker_primary_delivery(%s,%s,%s,%s,%s,%s,%s,NULL,NULL,NULL,NULL)
            """
            purpose, valid_until = connection.execute(query, arguments).fetchone()
            assert purpose == "HANDOFF" and valid_until > utc_now()
            assert connection.execute(query, (*arguments[:5], b"y" * 32, arguments[-1])).fetchone() is None
        next_digest = b"n" * 32
        with database.connect("ai_res_platform_api") as connection:
            assert connection.execute(
                "SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,21,2)",
                (successor_dispatch.assignment_id, operation, workflow_run, successor_id, successor_lease.evaluation_id,
                 successor_grant_id, namespace, f"worker-run-{successor_id}", next_digest),
            ).fetchone() == (True,)
        new_arguments = (*arguments[:5], next_digest, utc_now() + timedelta(seconds=20))
        with database.connect("ai_res_worker_platform_api") as connection:
            assert connection.execute(query, arguments).fetchone() is None
            assert connection.execute(query, new_arguments).fetchone()[0] == "HANDOFF"
        retry_credential = issuer.issue_bound(request, assignment_id=successor_dispatch.assignment_id, ttl=ttl, task_token_digest=next_digest)
        retry = await input_authority.authorize(successor_id, retry_credential, request.body, method="POST", path=request.path.encode(), query=b"")
        retry_ledger, retry_request, retry_profile, retry_quote = await _handoff_model_budget(
            engine, retry, model.profile_id, envelope, budget_until,
        )
        with pytest.raises(BudgetNotEstablished):
            await ledger.verify_model_dispatch(model_request, profile, hold)
        with pytest.raises(BudgetNotEstablished):
            await retry_ledger.verify_model_dispatch(retry_request, retry_profile, hold)
        await ledger.release(hold)
        retry_hold = await retry_ledger.reserve_model_request(retry_request, retry_profile, **retry_quote)
        await retry_ledger.verify_model_dispatch(retry_request, retry_profile, retry_hold)
        with database.connect() as connection:
            connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (successor_grant_id,))
        with database.connect("ai_res_worker_platform_api") as connection:
            assert connection.execute(query, new_arguments).fetchone() is None
        with pytest.raises(BudgetNotEstablished):
            await retry_ledger.verify_model_dispatch(retry_request, retry_profile, retry_hold)
        await retry_ledger.release(retry_hold)
    finally:
        with database.connect() as connection:
            connection.execute("""
                ALTER TABLE audit.audit_events DROP CONSTRAINT IF EXISTS fixture_reject_handoff_transfer
            """)


async def _running_source(engine_for, world):  # noqa: F811
    class GrantPolicyFixture:
        async def decide(self, request):
            assert request.action == "worker_run.issue_grant"
            return PolicyDecision(effect=Effect.ALLOW, reason_code="FIXTURE", policy_version="p1")

    api = engine_for("ai_res_api")
    author, requirement, version = uuid4(), uuid4(), uuid4()
    with world.connect() as connection, connection.transaction():
        connection.execute(
            "INSERT INTO iam.users(id,organization_id,email,email_normalized,display_name) VALUES (%s,%s,%s,%s,'Coordination')",
            (author, ORG_A, f"{author}@example.test", f"{author}@example.test"),
        )
        connection.execute(
            "INSERT INTO requirements.requirements(id,organization_id,project_id,display_number,last_version_number) VALUES (%s,%s,%s,1,1)",
            (requirement, ORG_A, PRJ_A),
        )
        connection.execute("""
            INSERT INTO requirements.requirement_versions(
                id,organization_id,project_id,requirement_id,version_number,requirement_type,statement,author_type
            ) VALUES (%s,%s,%s,%s,1,'FR','Coordination evidence','USER')
        """, (version, ORG_A, PRJ_A, requirement))
    contract_version = "1.1"
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        operators = OperationRepository(uow.session)
        operation, _ = await operators.create(new_operation(), spec())
        await operators.transition(operation, "QUEUED", spec("operation.queued"))
        queued = await operators.get(operation.id)
        assert queued is not None
        await operators.transition(queued, "RUNNING", spec("operation.started"))
        tasks = TaskRepository(uow.session)
        epic = await tasks.create_epic(NewEpic(ORG_A, PRJ_A, "Coordination fixture", "ACTIVE"))
        task = await tasks.create_task(NewTask(ORG_A, PRJ_A, operation.id, epic, "ANALYSIS", "Analyse", "READY", "MANAGER"))
        metadata = await RequirementVersionMetadataReader(uow.session).resolve(version, ORG_A, PRJ_A)
        manifest = ContextManifest(ORG_A, PRJ_A, (
            ResolvedRef(ContextRef(ContextItemKind.REQUIREMENT_VERSION, version), metadata.object_id, metadata.version_number, metadata.content_digest),
        ))
        context = await ContextRepository(uow.session).save(manifest, author, package_id=None, expected_version=None)
        runs = WorkerRunRepository(uow.session)
        run, _ = await runs.create(
            NewWorkerRun(ORG_A, PRJ_A, operation.id, task.id, WDV, context.version_id, contract_version, contract_version), spec("worker_run.created"),
        )
    grant_scope = WorkerGrantScope.model_validate({
        "actions": ["worker_run.store_notice"], "resources": worker_context_resources(context), "tools": [], "modelProfileId": str(uuid4()),
        "classification": "INTERNAL", "egressPolicy": "fixture", "budgetProfileVersion": "b1",
    })
    temporary = await authorize_worker_grant(
        GrantPolicyFixture(), run, grant_scope, expires_at=utc_now() + timedelta(minutes=2), timeout_seconds=1,
    )
    correlation = uuid4()
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        grant = await record_worker_grant(uow.session, temporary, correlation_id=correlation)
    await PostgresWorkerBudgetLedger(create_session_factory(api), WorkerBudgetScope(ORG_A, PRJ_A, operation.id, run.id, grant.id, "b1")).establish(
        Budget(max_total_tokens=90, max_cost=Decimal("0.90"), currency="USD"),
    )
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        gate = await seed_dispatch_evidence(
            uow.session, replace(evaluation(run.id), output_contract_version=contract_version, grant_snapshot_ref=grant.snapshot_ref(),
                                 context_package_version_id=context.version_id),
            [NewCheck("TASK_ACTIVE", "PASS", "INFO")],
        )
        runs = WorkerRunRepository(uow.session)
        await runs.start(run, gate, spec("worker_run.started"))
        starting = await runs.get(run.id)
        assert starting is not None
        await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))
    scope = CoordinationRunScope(ORG_A, PRJ_A, operation.id, run.id, grant.id)
    request = WorkerCoordinationRequest.model_validate({
        "contractVersion": "1.1", "coordinationRequestId": str(uuid4()), "sourceWorkerRunId": str(run.id),
        "taskId": str(task.id), "projectId": str(PRJ_A), "epicId": str(epic), "requestType": "CONSULTATION",
        "purpose": "Clarify a requirement", "rationale": "The interface needs review", "targetCapability": "API_INTEGRATION",
        "inputRefs": [], "expectedOutputSchema": {"schemaId": "test.output", "schemaVersion": "1"},
        "acceptanceCriteria": [{"criterionId": "scope", "description": "Enumerate inputs", "verificationMethod": "MANAGER_REVIEW"}],
        "requestedAt": utc_now().isoformat(), "idempotencyKey": str(uuid4()),
    })
    return api, scope, request, correlation


async def test_coordination_request_and_independent_decisions_are_exact_and_append_only(running_source, world, engine_for):  # noqa: F811
    api, scope, request, correlation = running_source
    limits = CoordinationLimits(2, 1, timedelta(minutes=1), CoordinationBudget(timedelta(seconds=10), 100, Decimal("1.00"), "USD"))
    whole = EvidenceRef.model_validate({"objectType": "RequirementVersion", "objectId": str(uuid4()), "versionId": str(uuid4())})
    fragment = whole.model_copy(update={"fragment_id": uuid4()})
    request = request.model_copy(update={"input_refs": (fragment,)})

    async def submit(proposal=request, tenant=(ORG_A, PRJ_A)):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(*tenant)
            return await store_coordination_request(
                uow.session, scope, proposal, limits, received_at=utc_now(), allowed_input_refs=frozenset({whole, fragment}), correlation=correlation,
            )

    with world.connect() as connection:
        connection.execute("ALTER TABLE audit.audit_events ADD CONSTRAINT fixture_no_coordination CHECK (action<>'WORKER_COORDINATION_REQUESTED')")
    try:
        with pytest.raises(IntegrityError, match="fixture_no_coordination"):
            await submit()
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_requests").fetchone() == (0,)
            assert connection.execute("SELECT count(*) FROM audit.outbox_events WHERE aggregate_type='WORKER_COORDINATION_REQUEST'").fetchone() == (0,)
    finally:
        with world.connect() as connection:
            connection.execute("ALTER TABLE audit.audit_events DROP CONSTRAINT fixture_no_coordination")

    span = NonRecordingSpan(SpanContext(trace_id=17, span_id=23, is_remote=False, trace_flags=TraceFlags(TraceFlags.SAMPLED)))
    with use_span(span):
        reference, replay = await asyncio.gather(submit(), submit())
    assert replay == reference
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        projection = await read_pending_manager_coordination_proposal(uow.session, reference, allowed_input_refs=frozenset({fragment}))
        assert projection.request_sha256 == reference.request_hash.hex()
        assert projection.proposal["inputRefs"] == [fragment.model_dump(mode="json", by_alias=True, exclude_none=True)]
        assert "idempotencyKey" not in projection.proposal
        for requested_ref, evidence in ((reference, whole), (replace(reference, request_hash=b"x" * 32), fragment)):
            with pytest.raises(ProblemError) as denied:
                await read_pending_manager_coordination_proposal(uow.session, requested_ref, allowed_input_refs=frozenset({evidence}))
            assert denied.value.code is ErrorCode.ACCESS_DENIED
    async with tenant_uow(engine_for("ai_res_outbox_dispatcher")) as uow:
        rows = await OutboxRepository(uow.session).claim("fixture", 20, 15, 3, destinations=(DOMAIN_DESTINATION,))
    event, = [row for row in rows if row.aggregate_type == COORDINATION_REQUEST_KIND]
    contract = EventContract.from_file(Path(__file__).resolve().parents[4] / "contracts/asyncapi/AI_RES_Domain_Events_AsyncAPI_v1.7.yaml")
    contract.check_row(event)
    assert event.event_id == event.aggregate_id and event.event_id != request.coordination_request_id
    assert event.envelope["correlationid"] == str(correlation)
    assert event.envelope["traceparent"] == f"00-{17:032x}-{23:016x}-01"
    assert event.envelope["data"] == {
        "projectId": str(PRJ_A), "epicId": str(request.epic_id), "taskId": str(request.task_id), "sourceWorkerRunId": str(scope.worker_run_id),
        "coordinationRequestId": str(reference.request_id), "requestType": "CONSULTATION", "targetCapability": request.target_capability,
        "aggregateVersion": 1,
    }
    with pytest.raises(delivery.PermanentDeliveryError) as wrong_subject:
        contract.check_row(replace(event, aggregate_id=uuid4()))
    assert wrong_subject.value.code == delivery.ENVELOPE_MISMATCH
    with (
        world.connect("ai_res_api") as connection,
        pytest.raises(IntegrityConstraintViolation, match="no matching request"),
        connection.transaction(),
    ):
        connection.execute("SELECT set_config('app.organization_id',%s,true),set_config('app.project_id',%s,true)", (str(ORG_B), str(PRJ_B)))
        connection.execute("""
            INSERT INTO audit.outbox_events (id,organization_id,project_id,event_id,destination,aggregate_type,aggregate_id,
                aggregate_sequence,event_type,schema_version,envelope) VALUES (%s,%s,%s,%s,%s,%s,%s,1,%s,1,%s)
        """, (uuid4(), ORG_B, PRJ_B, event.event_id, "fixture.foreign", event.aggregate_type, event.aggregate_id,
              event.event_type, Jsonb(event.envelope)))
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        different_task = await TaskRepository(uow.session).create_task(
            NewTask(ORG_A, PRJ_A, scope.operation_id, request.epic_id, "ANALYSIS", "Different source", "READY", "MANAGER"),
        )
        with pytest.raises(IntegrityError, match="outside its exact scope"):
            async with uow.session.begin_nested():
                await uow.session.execute(text("""
                    INSERT INTO agents.worker_coordination_requests (organization_id,project_id,source_worker_run_id,id,task_id,epic_id,
                        source_grant_id,request_type,request_payload,request_hash,idempotency_key,requested_at,received_at,correlation_id)
                    SELECT organization_id,project_id,source_worker_run_id,:different_id,:different_task,epic_id,source_grant_id,request_type,
                        request_payload || jsonb_build_object('taskId',CAST(:different_task AS uuid),'coordinationRequestId',CAST(:different_id AS uuid)),
                        request_hash,:different_key,requested_at,received_at,correlation_id
                    FROM agents.worker_coordination_requests WHERE id=:request
                """), {"different_id": uuid4(), "different_task": different_task.id, "different_key": str(uuid4()), "request": reference.request_id})
    with pytest.raises(ProblemError) as conflict:
        await submit(request.model_copy(update={"rationale": "Different purpose for the same key."}))
    assert conflict.value.code is ErrorCode.IDEMPOTENCY_KEY_REUSED
    with pytest.raises(ProblemError) as outstanding:
        await submit(request.model_copy(update={
            "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()), "purpose": "Different specialist work.",
        }))
    assert outstanding.value.code is ErrorCode.ACCESS_DENIED
    with pytest.raises(ProblemError) as foreign:
        await submit(tenant=(ORG_B, PRJ_B))
    assert foreign.value.code is ErrorCode.ACCESS_DENIED

    manager_id = uuid4()
    response = PolicyDecision(effect=Effect.DENY, reason_code="FIXTURE", policy_version="p1")
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        absent = ManagerCoordinationDecision(reference, uuid4(), ManagerCoordinationOutcome.APPROVE)
        with pytest.raises(ProblemError) as unauthorized:
            await record_policy_coordination_decision(uow.session, CoordinationPolicyObservation(absent, response))
        assert unauthorized.value.code is ErrorCode.ACCESS_DENIED
        with use_span(span):
            manager = await record_manager_coordination_decision(
                uow.session, reference, authenticated_manager_id=manager_id,
                outcome=ManagerCoordinationOutcome.APPROVE, rationale="A consultation is within the plan.",
            )
        assert manager == await record_manager_coordination_decision(
            uow.session, reference, authenticated_manager_id=manager_id,
            outcome=ManagerCoordinationOutcome.APPROVE, rationale="A consultation is within the plan.",
        )
        with pytest.raises(ProblemError) as already_decided:
            await read_pending_manager_coordination_proposal(uow.session, reference, allowed_input_refs=frozenset({fragment}))
        assert already_decided.value.code is ErrorCode.ACCESS_DENIED
        mismatched = replace(manager, request=replace(reference, request_hash=b"\0" * 32))
        with pytest.raises(ProblemError) as wrong_request:
            await record_policy_coordination_decision(uow.session, CoordinationPolicyObservation(mismatched, response))
        assert wrong_request.value.code is ErrorCode.ACCESS_DENIED
        with pytest.raises(ProblemError) as broad_allow:
            await record_policy_coordination_decision(
                uow.session, CoordinationPolicyObservation(manager, replace(response, effect=Effect.ALLOW)),
            )
        assert broad_allow.value.code is ErrorCode.ACCESS_DENIED
        with pytest.raises(IntegrityError, match="exact execution binding"):
            async with uow.session.begin_nested():
                await uow.session.execute(text("""
                    INSERT INTO agents.worker_coordination_policy_decisions(
                        organization_id,project_id,source_worker_run_id,request_id,id,manager_decision_id,manager_outcome,effect,policy_version,reason_code
                    ) VALUES (:org,:project,:run,:request,:decision,:manager,'APPROVE','ALLOW','p1','TEST')
                """), scope.params() | {"request": reference.request_id, "decision": uuid4(), "manager": manager.id})
                await uow.session.execute(text("SET CONSTRAINTS agents.trg_coordination_allow_requires_execution IMMEDIATE"))
        decision = await record_policy_coordination_decision(uow.session, CoordinationPolicyObservation(manager, response))
        assert decision != manager.id
        assert decision == await record_policy_coordination_decision(uow.session, CoordinationPolicyObservation(manager, response))
    repeated = request.model_copy(update={
        "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()), "requested_at": utc_now(),
        "purpose": f"\t{request.purpose} ", "rationale": "Repeated request with a different rationale.",
    })
    with pytest.raises(ProblemError) as same_evidence:
        await submit(repeated)
    assert same_evidence.value.code is ErrorCode.ACCESS_DENIED
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_B, PRJ_B)
        assert await uow.session.scalar(text("SELECT count(*) FROM agents.worker_coordination_requests")) == 0
    with world.connect("ai_res_worker_platform_api") as connection, pytest.raises(InsufficientPrivilege):
        connection.execute("SELECT id FROM agents.worker_coordination_requests")
    with world.connect("ai_res_api") as connection, pytest.raises(InsufficientPrivilege):
        connection.execute("DELETE FROM agents.worker_coordination_policy_decisions")
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_coordination_requests").fetchall() == [("REQUESTED",)]
        assert connection.execute("SELECT id,manager_decision_id FROM agents.worker_coordination_policy_decisions").fetchall() == [
            (decision, manager.id),
        ]
        published = connection.execute("""
            SELECT event_id,aggregate_sequence,event_type,envelope FROM audit.outbox_events
            WHERE aggregate_id=%s ORDER BY aggregate_sequence
        """, (event.aggregate_id,)).fetchall()
        assert [row[1:3] for row in published] == [
            (1, "worker.coordination.requested"),
            (2, "worker.coordination.decision_recorded"),
            (3, "worker.coordination.decision_recorded"),
        ]
        assert len({row[0] for row in published}) == 3
        for event_id, version, event_type, envelope in published[1:]:
            outbox = replace(event, event_id=event_id, aggregate_sequence=version, event_type=event_type, envelope=envelope)
            contract.check_row(outbox)
            assert envelope["correlationid"] == str(correlation)
            assert envelope.get("traceparent") == (event.envelope["traceparent"] if version == 2 else None)
            assert envelope["data"] == {
                "projectId": str(PRJ_A), "coordinationRequestId": str(reference.request_id),
                "managerDecision": "APPROVE", "policyDecision": {2: "PENDING", 3: "DENY"}[version], "aggregateVersion": version,
            }
            with pytest.raises(delivery.PermanentDeliveryError) as wrong_version:
                contract.check_row(replace(outbox, aggregate_sequence=1))
            assert wrong_version.value.code == delivery.ENVELOPE_MISMATCH
            with pytest.raises(delivery.PermanentDeliveryError) as unexpected_content:
                contract.check(envelope | {"data": envelope["data"] | {"rationale": "private"}})
            assert unexpected_content.value.code == delivery.SCHEMA_REJECTED
        with pytest.raises(IntegrityConstraintViolation):
            connection.execute("UPDATE agents.worker_coordination_policy_decisions SET effect='DENY'")
        audits = connection.execute(
            "SELECT action,actor_type FROM audit.audit_events WHERE object_id=%s ORDER BY occurred_at", (reference.request_id,),
        ).fetchall()
        assert audits == [
            ("WORKER_COORDINATION_REQUESTED", "WORKER_RUN"), ("WORKER_COORDINATION_MANAGER_DECIDED", "MANAGER"),
            ("WORKER_COORDINATION_POLICY_DECIDED", "SERVICE"),
        ]
    policy_event_id, sequence, decision_type, envelope = published[-1]
    for org, project, forged_id, event_type, error in (
        (ORG_B, PRJ_B, policy_event_id, decision_type, "no unique matching decision"),
        (ORG_A, PRJ_A, policy_event_id, decision_type, "does not match its decision"),
        (ORG_A, PRJ_A, uuid4(), "worker.coordination.unknown", "Unsupported coordination Outbox event type"),
    ):
        with world.connect("ai_res_api") as connection, pytest.raises(IntegrityConstraintViolation, match=error), connection.transaction():
            connection.execute("SELECT set_config('app.organization_id',%s,true),set_config('app.project_id',%s,true)", (str(org), str(project)))
            connection.execute("""
                INSERT INTO audit.outbox_events (id,organization_id,project_id,event_id,destination,aggregate_type,
                    aggregate_id,aggregate_sequence,event_type,schema_version,envelope)
                VALUES (%s,%s,%s,%s,'fixture.forged',%s,%s,%s,%s,1,%s)
            """, (uuid4(), org, project, forged_id, event.aggregate_type, event.aggregate_id, sequence, event_type, Jsonb(envelope)))
    async with tenant_uow(engine_for("ai_res_outbox_dispatcher")) as uow:
        repo = OutboxRepository(uow.session)
        assert not any(row.aggregate_id == event.aggregate_id for row in await repo.claim("fixture", 100, 15, 3, destinations=(DOMAIN_DESTINATION,)))
        assert await repo.mark_published(event.id, "fixture", event.attempt_count)
        for sequence in (2, 3):
            claims = await repo.claim("fixture", 100, 15, 3, destinations=(DOMAIN_DESTINATION,))
            ordered, = [row for row in claims if row.aggregate_id == event.aggregate_id]
            assert ordered.aggregate_sequence == sequence
            contract.check_row(ordered)
            assert await repo.mark_published(ordered.id, "fixture", ordered.attempt_count)
    changed = await submit(repeated.model_copy(update={"input_refs": (whole, fragment)}))
    assert changed.request_id == repeated.coordination_request_id
    with world.connect() as connection:
        connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (scope.grant_id,))
    with pytest.raises(ProblemError) as revoked:
        await submit()
    assert revoked.value.code is ErrorCode.ACCESS_DENIED


@pytest.mark.parametrize("outcome", [ManagerCoordinationOutcome.REJECT, ManagerCoordinationOutcome.NEEDS_CLARIFICATION])
async def test_manager_decision_outbox_requires_audit_and_records_manager_only_outcomes(running_source, world, outcome):  # noqa: F811
    api, scope, request, correlation = running_source
    limits = CoordinationLimits(2, 1, timedelta(minutes=1), CoordinationBudget(timedelta(seconds=10), 100, Decimal("1.00"), "USD"))
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        reference = await store_coordination_request(
            uow.session, scope, request, limits, received_at=utc_now(), allowed_input_refs=frozenset(), correlation=correlation,
        )
    manager_id = uuid4()

    async def decide():
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await record_manager_coordination_decision(
                uow.session, reference, authenticated_manager_id=manager_id, outcome=outcome, rationale="Fixture review finished.",
            )

    with world.connect() as connection:
        connection.execute("ALTER TABLE audit.audit_events ADD CONSTRAINT fixture_no_manager_audit CHECK (action<>'WORKER_COORDINATION_MANAGER_DECIDED')")
    try:
        with pytest.raises(IntegrityError, match="fixture_no_manager_audit"):
            await decide()
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_manager_decisions").fetchone() == (0,)
            assert connection.execute("""
                SELECT count(*) FROM audit.outbox_events WHERE event_type='worker.coordination.decision_recorded'
            """).fetchone() == (0,)
    finally:
        with world.connect() as connection:
            connection.execute("ALTER TABLE audit.audit_events DROP CONSTRAINT fixture_no_manager_audit")

    decision = await decide()
    assert decision == await decide()
    with world.connect() as connection:
        assert connection.execute("""
            SELECT aggregate_sequence,envelope#>>'{data,managerDecision}',envelope#>>'{data,policyDecision}'
            FROM audit.outbox_events WHERE event_type='worker.coordination.decision_recorded'
        """).fetchall() == [(2, outcome.value, "PENDING")]
        assert connection.execute("SELECT count(*) FROM agents.worker_coordination_policy_decisions").fetchone() == (0,)
        assert connection.execute("""
            SELECT actor_id,correlation_id,details->>'decision' FROM audit.audit_events WHERE action='WORKER_COORDINATION_MANAGER_DECIDED'
        """).fetchall() == [(manager_id, correlation, outcome.value)]


async def test_coordination_outstanding_limit_serializes_and_rejects_a_stale_task(running_source, world):  # noqa: F811
    api, scope, request, correlation = running_source
    limits = CoordinationLimits(2, 1, timedelta(minutes=1), CoordinationBudget(timedelta(seconds=10), 100, Decimal("1.00"), "USD"))
    alternate = request.model_copy(update={
        "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()), "purpose": "Independent specialist request.",
    })

    async def submit(proposal):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await store_coordination_request(
                uow.session, scope, proposal, limits, received_at=utc_now(), allowed_input_refs=frozenset(), correlation=correlation,
            )

    competing = await asyncio.gather(submit(request), submit(alternate), return_exceptions=True)
    refusals = [item for item in competing if isinstance(item, ProblemError)]
    assert len(refusals) == 1 and refusals[0].code is ErrorCode.ACCESS_DENIED
    with world.connect() as connection:
        stored = connection.execute("SELECT id FROM agents.worker_coordination_requests").fetchall()
        assert len(stored) == 1 and stored[0][0] in (request.coordination_request_id, alternate.coordination_request_id)
    counter = text("SELECT agents.count_outstanding_worker_coordination(:org,:project,:run,:excluded)")
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_B, PRJ_B)
        assert await uow.session.scalar(counter, scope.params() | {"excluded": None}) == 0
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        assert await uow.session.scalar(counter, scope.params() | {"excluded": None}) == 1
        assert await uow.session.scalar(counter, scope.params() | {"excluded": stored[0][0]}) == 0
        assert await uow.session.scalar(counter, scope.params() | {"run": uuid4(), "excluded": None}) == 0
    with world.connect() as connection:
        connection.execute("UPDATE work.tasks SET title='Changed after the started Gate',row_version=row_version+1 WHERE id=%s", (request.task_id,))
    with pytest.raises(ProblemError) as stale:
        await submit(request if stored[0][0] == request.coordination_request_id else alternate)
    assert stale.value.code is ErrorCode.ACCESS_DENIED


async def _signed_source(
    world, engine_for, coordination_limits, *, include_input_refs=False, existing_epic_id=None, namespace="fixture", consultation_read=False,  # noqa: F811
    native_start_request=None, native_source=None,
):
    api = engine_for("ai_res_api")
    factory = create_session_factory(api)
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    action = WorkerPlatformAction.STORE_NOTICE
    dispatch, lease, digest, envelope = await _scenario(
        world, factory, additional_actions=(action, WorkerPlatformAction.READ_CONSULTATION_RESULT) if consultation_read else (action,),
        existing_epic_id=existing_epic_id, namespace=namespace, native_start_request=native_start_request, native_source=native_source,
    )
    scope = CoordinationRunScope(ORG_A, PRJ_A, dispatch.operation_id, dispatch.worker_run_id, dispatch.run_grant_id)
    contracts = WorkerContracts.from_file(SCHEMA)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        workflow_id, workflow_run = (await uow.session.execute(text("""
            SELECT parent.workflow_id,parent.workflow_run_id
            FROM platform.worker_dispatch_assignments dispatch
            JOIN platform.operation_execution_assignments parent ON parent.id=dispatch.operation_assignment_id
            WHERE dispatch.id=:assignment
        """), {"assignment": dispatch.assignment_id})).one()
    await _admit_notice_run(
        factory, dispatch, lease, digest, contracts, envelope, workflow=(workflow_id, workflow_run) if native_source is not None else None,
    )
    if native_source is None:
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            runs = WorkerRunRepository(uow.session)
            starting = await runs.get(scope.worker_run_id)
            assert starting is not None
            await runs.transition(starting, "RUNNING", spec("worker_run.resumed"),
                                  workflow_id=workflow_id, workflow_run_id=str(workflow_run))
    await PostgresWorkerBudgetLedger(factory, WorkerBudgetScope(
        ORG_A, PRJ_A, scope.operation_id, scope.worker_run_id, scope.grant_id, "b1",
    )).establish(Budget(max_total_tokens=90, max_cost=Decimal("0.90"), currency="USD"))
    payload = _coordination_proposal(envelope)
    if not include_input_refs:
        payload["inputRefs"] = []
    request = WorkerCoordinationRequest.model_validate(payload)
    ttl = timedelta(seconds=25)
    key = Ed25519PrivateKey.generate()
    if native_source is not None:
        native_source.register_signer(key.public_key())
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = WorkerPlatformCredentialIssuer(key, limits)
    authority = WorkerInputAuthority(worker, PlatformCredentialVerifier([], limits, worker_keys=[key.public_key()]),
                                     WorkerInputPolicy(factory, policy_version="p1"), policy_timeout_seconds=1)
    writer = WorkerNoticeSubmission(worker, authority, contracts, IdempotencyKeyRing("active", {"active": b"k" * 32}),
                                    coordination_limits=coordination_limits)

    async def submit_signed(proposal):
        notice_id = uuid4()
        notice_type = {
            CoordinationType.CONSULTATION: "CONSULTATION_REQUEST",
            CoordinationType.DELEGATED_SUBTASK: "DELEGATED_SUBTASK_PROPOSAL",
            CoordinationType.HANDOFF: "HANDOFF_PROPOSAL",
        }[proposal.request_type]
        body = canonical_json({
            "assignmentId": str(dispatch.assignment_id), "operationId": str(dispatch.operation_id),
            "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
            "idempotencyKey": str(uuid4()), "notice": {
                "contractVersion": "1.1", "workerRunId": str(scope.worker_run_id), "noticeId": str(notice_id),
                "noticeType": notice_type, "severity": "LOW", "message": "Request a focused review",
                "evidenceRefs": [], "createdAt": utc_now().isoformat(),
                "coordinationRequest": proposal.model_dump(mode="json", by_alias=True, exclude_none=True),
            },
        }).encode()
        command = WorkerPlatformRequest(action, scope.worker_run_id, body)
        token = issuer.issue_bound(command, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
        authorized = await authority.authorize_notice(scope.worker_run_id, token, body, method="POST", path=command.path.encode(), query=b"")
        assert await writer.execute(authorized, body, received_at=utc_now()) == notice_id
        return proposal.coordination_request_id

    return api, scope, request, UUID(envelope["correlationId"]), submit_signed, (dispatch, digest, issuer, authority, worker)


async def test_delegated_subtask_stages_and_reserves_only_the_approved_request(world, engine_for):  # noqa: F811
    from ai_res.application.plan_primary_page import prepare_plan_primary_page

    namespace = "grant-policy-test"
    limits = CoordinationLimits(2, 4, timedelta(minutes=2), CoordinationBudget(timedelta(minutes=2), 6000, Decimal("1"), "USD"))
    _api, source, proposed, _correlation, submit, _attempt = await _signed_source(world, engine_for, limits, namespace=namespace)
    with world.connect() as connection:
        manager_id, workflow_id, workflow_run = connection.execute("""
            UPDATE platform.operation_execution_assignments
            SET allowed_actions=allowed_actions || ARRAY['manager.read_coordination_request','manager.record_coordination_decision'] WHERE operation_id=%s
            RETURNING id,workflow_id,workflow_run_id
        """, (source.operation_id,)).fetchone()
    delegation = proposed.model_copy(update={
        "request_type": CoordinationType.DELEGATED_SUBTASK,
        "purpose": "Review", "target_capability": "REQUIREMENTS",
        "expected_output_schema": OutputSchemaRef(schemaId="runtime-test.output", schemaVersion="1"),
        "acceptance_criteria": (proposed.acceptance_criteria[0].model_copy(update={
            "description": "Evidence", "verification_method": "INDEPENDENT_QA",
        }),),
    })
    request_id = await submit(delegation)

    async def competing(purpose):
        return await submit(delegation.model_copy(update={
            "request_type": purpose, "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()),
            "acceptance_criteria": (delegation.acceptance_criteria[0].model_copy(update={"criterion_id": "different"}),),
        }))

    wrong_request = await competing(CoordinationType.DELEGATED_SUBTASK)
    consultation = await competing(CoordinationType.CONSULTATION)
    origin = DelegatedCoordinationOrigin(source_worker_run_id=source.worker_run_id, coordination_request_id=request_id)
    env = await _setup(world, engine_for, budget_version="b1", delegated_item=(delegation.epic_id, origin))
    producer = PlanPrimaryProducer(env.factory, env.policy, env.gate, verification_mechanism=env.execution)
    class ManagerPolicy:
        async def authorize(self, binding):
            return CoordinationPolicyGrant(binding, frozenset(), utc_now() + timedelta(seconds=20), True)

        async def revalidate(self, session, grant):
            return True

    control = ManagerCoordinationControl(
        env.factory, ManagerPolicy(), timeout_seconds=2, candidate_limits=limits, candidate_acceptance=env.gate.acceptance_policy,
    )
    tenant = OperationRef(str(source.operation_id), str(ORG_A), str(PRJ_A))

    async def read_proposal():
        credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, manager_id, uuid4(), utc_now() + timedelta(seconds=20))
        return await control.execute(credential, AssignedCoordinationCommand(
            source.operation_id, workflow_id, workflow_run, PlatformAction.READ_COORDINATION_REQUEST, source.worker_run_id, request_id, None,
        ), tenant)

    with pytest.raises(ProblemError) as preflight:
        await read_proposal()
    assert preflight.value.code is ErrorCode.RESOURCE_NOT_FOUND
    staged = await prepare_plan_primary_page(env.factory, producer, ORG_A, PRJ_A, namespace=namespace, page_size=1)
    assert staged is not None and staged.operation_id == env.run.operation_id
    assert await prepare_plan_primary_page(env.factory, producer, ORG_A, PRJ_A, namespace=namespace, page_size=1) is None
    proposal_input = await read_proposal()
    assert proposal_input.proposal["coordinationRequestId"] == str(request_id)
    with world.connect() as connection:
        assert connection.execute("SELECT derived_from_task_id FROM work.tasks WHERE id=%s", (env.run.task_id,)).fetchone() == (delegation.task_id,)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (env.run.id,)).fetchone() == ("PREPARING",)
        assert connection.execute("SELECT count(*) FROM execution.readiness_evaluations WHERE worker_run_id=%s", (env.run.id,)).fetchone() == (0,)
        grant_id, expires_at = connection.execute("""
            SELECT g.id,g.expires_at FROM execution.worker_run_grants g JOIN execution.worker_run_budgets b ON b.grant_id=g.id
            WHERE g.worker_run_id=%s
        """, (env.run.id,)).fetchone()
    with pytest.raises(ProblemError) as no_reservation:
        await producer.evaluate(PreparedPrimaryAuthority(env.run.id, grant_id, ORG_A, PRJ_A, env.run.operation_id, expires_at), assignment_id=env.parent)
    assert no_reservation.value.code is ErrorCode.ACCESS_DENIED

    async def decide(target_id, outcome):
        with world.connect() as connection:
            request_hash, = connection.execute(
                "SELECT request_hash FROM agents.worker_coordination_requests WHERE source_worker_run_id=%s AND id=%s",
                (source.worker_run_id, target_id),
            ).fetchone()
        credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, manager_id, uuid4(), utc_now() + timedelta(seconds=20))
        return await control.execute(credential, AssignedCoordinationCommand(
            source.operation_id, workflow_id, workflow_run, PlatformAction.RECORD_COORDINATION_DECISION, source.worker_run_id,
            target_id, CoordinationDecisionInput(bytes(request_hash), outcome, "Coordinate the approved delegated work."),
        ), tenant)

    for target, outcome in ((wrong_request, ManagerCoordinationOutcome.CONVERT_TO_TASK),
                            (consultation, ManagerCoordinationOutcome.APPROVE)):
        with pytest.raises(ProblemError) as mismatched:
            await decide(target, outcome)
        assert mismatched.value.code is ErrorCode.OPERATION_NOT_READY

    decision = await decide(request_id, ManagerCoordinationOutcome.CONVERT_TO_TASK)
    assert decision.approved_child_run_id == env.run.id
    assert await decide(request_id, ManagerCoordinationOutcome.CONVERT_TO_TASK) == decision
    async with env.execution.running():
        await prepare_coordination_gate_page(
            env.factory, producer, ORG_A, PRJ_A, namespace=namespace, after=None, page_size=2, timeout_seconds=5,
            max_request_age=limits.max_request_age,
        )
    with world.connect() as connection:
        verdict, purpose = connection.execute("""
            SELECT gate_outcome,ready_snapshot#>>'{snapshot,coordination_run_purpose}'
            FROM execution.readiness_evaluations WHERE worker_run_id=%s
        """, (env.run.id,)).fetchone()
        failures = connection.execute("""
            SELECT check_code,result,reason_code FROM execution.readiness_check_results WHERE worker_run_id=%s AND result='FAIL'
        """, (env.run.id,)).fetchall()
        assert (verdict, purpose) == ("READY", "DELEGATED_SUBTASK"), failures
        assert connection.execute("SELECT status FROM operations.operations WHERE id=%s", (env.run.operation_id,)).fetchone() == ("RUNNING",)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (source.worker_run_id,)).fetchone() == ("RUNNING",)
        assert connection.execute("SELECT count(*) FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s", (env.run.id,)).fetchone() == (0,)

    class ExecutionPolicy:
        async def decide_coordination(self, candidate):
            return CoordinationPolicyEnvelope(
                candidate, uuid4(), PolicyDecision(effect=Effect.ALLOW, reason_code="FIXTURE", policy_version="p1"),
                utc_now() + timedelta(seconds=20),
            )

    admission = CoordinationAdmission(ExecutionPolicy(), limits)
    for _ in range(2):
        await admit_coordination_execution_page(
            env.factory, admission, ORG_A, PRJ_A, namespace=namespace, after=None, page_size=2, timeout_seconds=5, publish_dispatch=True,
        )
    with world.connect() as connection:
        assert connection.execute("""
            SELECT parent_worker_run_id,coordination_request_id,run_purpose
            FROM agents.worker_coordination_executions WHERE child_worker_run_id=%s
        """, (env.run.id,)).fetchall() == [(source.worker_run_id, request_id, "DELEGATED_SUBTASK")]
        assert connection.execute("""
            SELECT operation_assignment_id FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s
        """, (env.run.id,)).fetchall() == [(env.parent,)]


@pytest.mark.parametrize("with_native_start", [True, False], ids=["exact-receipt", "legacy-receipt"])
async def test_configured_target_plan_gate_and_signed_coordination_input(world, engine_for, monkeypatch, with_native_start):  # noqa: F811
    await exercise_configured_consultation(world, engine_for, monkeypatch, with_native_start)


async def exercise_configured_consultation(world, engine_for, monkeypatch, with_native_start, *, native_source=None):  # noqa: F811
    options = {} if native_source is None else {"namespace": native_source.namespace, "start_plan": native_source.start_child_plan}
    env = await _setup(world, engine_for, **options)
    config = env.execution.config
    limits = CoordinationLimits(2, 3, timedelta(minutes=2), CoordinationBudget(timedelta(minutes=10), 6000, Decimal("1"), "USD"))
    with world.connect() as connection:
        epic_id, schema_id, schema_version, goal, criteria = connection.execute("""
            SELECT t.epic_id,d.output_schema_id,d.output_schema_version,t.title,t.acceptance_criteria FROM work.tasks t
            JOIN agents.worker_runs w ON w.task_id=t.id
            JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id WHERE w.id=%s
        """, (env.run.id,)).fetchone()
    native_start = uuid4() if with_native_start and native_source is None else None
    api, source, proposal, correlation, submit_notice, source_attempt = await _signed_source(
        world, engine_for, limits, existing_epic_id=epic_id, namespace=config.namespace, consultation_read=True,
        native_start_request=native_start, native_source=native_source,
    )
    with world.connect() as connection:
        manager_id, source_workflow, source_workflow_run = connection.execute("""
            UPDATE platform.operation_execution_assignments
            SET allowed_actions=allowed_actions || ARRAY['manager.record_coordination_decision'] WHERE operation_id=%s
            RETURNING id,workflow_id,workflow_run_id
        """, (source.operation_id,)).fetchone()
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM operations.operations WHERE id=%s", (env.run.operation_id,)).fetchone() == (
            "WAITING_FOR_DEPENDENCY",
        )
    producer = PlanPrimaryProducer(env.factory, env.policy, env.gate, verification_mechanism=env.execution)
    prepared = await producer.prepare(
        organization_id=ORG_A, project_id=PRJ_A, operation_id=env.run.operation_id,
        assignment_id=env.parent, decision_id=env.decision["decisionId"],
    )
    request = proposal.model_copy(update={
        "expected_output_schema": OutputSchemaRef(schemaId=schema_id, schemaVersion=schema_version),
        "target_capability": "REQUIREMENTS", "purpose": goal,
        "acceptance_criteria": tuple(
            proposal.acceptance_criteria[0].model_copy(update={"description": criterion, "verification_method": "INDEPENDENT_QA"})
            for criterion in criteria
        ),
    })
    wrong_goal_request = request.model_copy(update={
        "purpose": "Independent work outside the target PlanItem", "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()),
    })
    wrong_goal_id = await submit_notice(wrong_goal_request)
    wrong_verification_id = await submit_notice(request.model_copy(update={
        "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()),
        "acceptance_criteria": tuple(criterion.model_copy(update={"verification_method": "HUMAN_REVIEW"}) for criterion in request.acceptance_criteria),
    }))
    request_id = await submit_notice(request)

    class ManagerPolicy:
        async def authorize(self, binding):
            return CoordinationPolicyGrant(binding, frozenset(), utc_now() + timedelta(seconds=20), True)

        async def revalidate(self, session, grant):
            return True

    async def decide_request(target_request_id, configured_limits):
        with world.connect() as connection:
            request_hash, = connection.execute("SELECT request_hash FROM agents.worker_coordination_requests WHERE id=%s",
                                               (target_request_id,)).fetchone()
        control = ManagerCoordinationControl(
            env.factory, ManagerPolicy(), timeout_seconds=2, candidate_limits=configured_limits, candidate_acceptance=env.gate.acceptance_policy,
        )
        manager_credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, manager_id, uuid4(), utc_now() + timedelta(seconds=20))
        return await control.execute(
            manager_credential,
            AssignedCoordinationCommand(
                source.operation_id, source_workflow, source_workflow_run, PlatformAction.RECORD_COORDINATION_DECISION, source.worker_run_id,
                target_request_id, CoordinationDecisionInput(
                    bytes(request_hash), ManagerCoordinationOutcome.APPROVE, "An assigned specialist consultation is needed.",
                ),
            ),
            OperationRef(str(source.operation_id), str(ORG_A), str(PRJ_A)),
        )

    # A matching definition/schema alone cannot reserve a different PlanItem.
    with pytest.raises(ProblemError) as wrong_goal:
        await decide_request(wrong_goal_id, limits)
    assert wrong_goal.value.code is ErrorCode.OPERATION_NOT_READY
    with pytest.raises(ProblemError) as wrong_verification:
        await decide_request(wrong_verification_id, limits)
    assert wrong_verification.value.code is ErrorCode.OPERATION_NOT_READY
    with pytest.raises(ProblemError) as expired_request:
        await decide_request(request_id, replace(limits, max_request_age=timedelta(microseconds=1)))
    assert expired_request.value.code is ErrorCode.OPERATION_NOT_READY
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (prepared.worker_run_id,)).fetchone() == ("PREPARING",)
        assert connection.execute("SELECT count(*) FROM agents.worker_coordination_manager_decisions").fetchone() == (0,)
    decision = await decide_request(request_id, limits)
    assert isinstance(decision, ManagerCoordinationDecision) and decision.approved_child_run_id == prepared.worker_run_id
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        child = await WorkerRunRepository(uow.session).get(prepared.worker_run_id)
        assert child is not None and child.status == "WAITING_FOR_GATE"

    class Policy:
        calls = 0

        async def decide_coordination(self, execution):
            self.calls += 1
            return CoordinationPolicyEnvelope(
                execution, uuid4(), PolicyDecision(effect=Effect.ALLOW, reason_code="FIXTURE", policy_version="p1"),
                utc_now() + timedelta(seconds=20),
            )

    policy = Policy()
    admission = CoordinationAdmission(policy, limits)
    async with env.execution.running():
        assert await prepare_coordination_gate_page(
            env.factory, producer, ORG_A, PRJ_A, namespace=config.namespace, after=None, page_size=1, timeout_seconds=5,
            max_request_age=limits.max_request_age,
        ) is None
        with world.connect() as connection:
            gate, purpose, gate_id = connection.execute("""
                SELECT gate_outcome,ready_snapshot#>>'{snapshot,coordination_run_purpose}',id
                FROM execution.readiness_evaluations WHERE worker_run_id=%s
            """, (child.id,)).fetchone()
            failures = connection.execute("""
                SELECT check_code,result,reason_code FROM execution.readiness_check_results WHERE worker_run_id=%s AND result<>'PASS'
            """, (child.id,)).fetchall()
            assert (gate, purpose) == ("READY", "CONSULTATION"), failures
            assert connection.execute("SELECT count(*) FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s", (child.id,)).fetchone() == (0,)
            assert connection.execute("""
                SELECT audit.details, resumed.data->>'resumeReason'
                FROM audit.audit_events audit JOIN operations.operation_events resumed
                    ON resumed.operation_id=audit.object_id AND resumed.correlation_id=audit.correlation_id
                WHERE audit.object_id=%s AND audit.action='PLAN_EXECUTION_RESUMED' AND resumed.event_type='operation.resumed'
            """, (child.operation_id,)).fetchall() == [({"readinessEvaluationId": str(gate_id)}, "WORKER_DISPATCH_READY")]
        assert await admit_coordination_execution_page(
            env.factory, admission, ORG_A, PRJ_A, namespace=config.namespace, after=None, page_size=1, timeout_seconds=5, publish_dispatch=True,
        ) is None
        assert policy.calls == 1
        with world.connect("ai_res_platform_api") as connection:
            assignment_id, run_id, evaluation_id, grant_id = connection.execute("""
                SELECT * FROM platform.read_assigned_plan_worker_dispatch(%s,%s,%s,%s)
            """, (env.parent, child.operation_id, f"operation-{child.operation_id}", env.workflow)).fetchone()
            assert run_id == child.id
            dispatch = WorkerDispatch(child.operation_id, run_id, assignment_id, evaluation_id, grant_id)
            if native_source is None:
                assert connection.execute("SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,25,1)", (
                    assignment_id, child.operation_id, env.workflow, run_id, evaluation_id, grant_id, config.namespace,
                    f"worker-run-{run_id}", b"z" * 32,
                )).fetchone() == (True,)

        async def registry():
            async with tenant_uow(api) as uow:
                return await load_model_registry(uow.session)

        route = replace(config.model_route, purpose="PRIMARY_ANALYSIS")

        def delivery_for(call_timeout):
            host = PlanWorkerExecutionHost(
                env.factory, env.policy, env.gate, route, env.execution, output_contracts=env.outputs,
                load_registry=registry, coordination=admission,
                coordination_route=replace(route, purpose="COORDINATION_ANALYSIS", timeout_seconds=call_timeout),
            )
            return host.build_input_delivery(env.authority, env.contracts)

        command = _qa_input_request(dispatch)

        async def read_input(delivery, attempt_digest):
            token = env.issuer.issue_bound(command, assignment_id=assignment_id, ttl=env.ttl, task_token_digest=attempt_digest)
            return await delivery.read(run_id, token, command.body, method="POST", path=command.path.encode(), query=b"")

        writer = WorkerResultSubmission(
            create_session_factory(engine_for("ai_res_worker_platform_api")), env.authority, env.contracts, env.outputs,
            IdempotencyKeyRing("active", {"active": b"r" * 32}),
        )
        evidence = []

        async def execute_consultation(digest):
            nonlocal evidence
            if native_source is None:
                # The TTL must cover configured inference through final commit.
                with pytest.raises(ProblemError) as short_policy:
                    await read_input(delivery_for(25), digest)
                assert short_policy.value.code is ErrorCode.RESOURCE_NOT_FOUND
                with world.connect() as connection:
                    assert connection.execute("""
                        SELECT status,started_with_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s
                    """, (run_id,)).fetchone() == ("WAITING_FOR_GATE", None)
            result = await read_input(delivery_for(2), digest)
            assert result.envelope["runPurpose"] == "CONSULTATION"
            assert result.envelope["parentWorkerRunId"] == str(source.worker_run_id)
            assert result.envelope["coordinationRequestId"] == str(request_id)
            assert result.envelope["goal"] == goal
            assert [item["description"] for item in result.envelope["acceptanceCriteria"]] == criteria
            assert all(item["verificationMethod"] == "INDEPENDENT_QA" for item in result.envelope["acceptanceCriteria"])
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                running = await WorkerRunRepository(uow.session).get(run_id)
                assert running is not None and running.status == "RUNNING"
            evidence = [result.envelope["inputRefs"][0]]
            result_command = WorkerPlatformRequest(WorkerPlatformAction.STORE_RESULT, run_id, canonical_json({
                "assignmentId": str(assignment_id), "operationId": str(child.operation_id),
                "readinessEvaluationId": str(evaluation_id), "runGrantId": str(grant_id),
                "idempotencyKey": str(uuid4()), "result": valid_result(
                    running, findings=[
                        {"findingId": "F-1", "classification": "CONCLUSION", "statement": "A bounded consultation finding.",
                         "evidenceRefs": evidence, "limitations": ["This finding applies to one context."]},
                        {"findingId": "F-2", "classification": "HYPOTHESIS", "statement": "Unshared finding.", "evidenceRefs": []},
                    ], limitations=["One approved limitation.", "Unshared limitation."], completedAt=utc_now().isoformat(),
                ),
            }).encode())

            async def submit_result(attempt_digest):
                token = env.issuer.issue_bound(result_command, assignment_id=assignment_id, ttl=env.ttl, task_token_digest=attempt_digest)
                authorized = await env.authority.authorize_result(
                    run_id, token, result_command.body, method="POST", path=result_command.path.encode(), query=b"",
                )
                return await writer.execute(authorized, result_command.body)

            with pytest.raises(ProblemError) as wrong_attempt:
                await submit_result(b"x" * 32)
            assert wrong_attempt.value.code is ErrorCode.RESOURCE_NOT_FOUND
            result_id = await submit_result(digest)
            assert await submit_result(digest) == result_id
            return result_id

        if native_source is None:
            result_id = await execute_consultation(b"z" * 32)
        else:
            result_id = await native_source.run_assigned(dispatch, execute_consultation, env.workflow)
        with world.connect() as connection:
            assert connection.execute("""
                SELECT status,result_ref->>'id' FROM agents.worker_runs WHERE id=%s
            """, (run_id,)).fetchone() == ("RESULT_SUBMITTED", str(result_id))
            assert connection.execute("""
                SELECT count(*) FROM audit.outbox_events WHERE aggregate_id=%s AND event_type='worker_run.result_submitted'
            """, (run_id,)).fetchone() == (1,)

            submitted_event, = connection.execute("""
                SELECT event_id FROM agents.worker_run_events
                WHERE worker_run_id=%s AND event_type='worker_run.result_submitted'
            """, (run_id,)).fetchone()

        consumer = env.execution._consumer
        assert (await consumer.project_submission(submitted_event, organization_id=ORG_A, project_id=PRJ_A)).status == "REVIEW_PENDING"
        review = AssignedWorkerReviewCommand(
            child.operation_id, f"operation-{child.operation_id}", env.workflow, PlatformAction.READ_WORKER_RESULT_REVIEW, run_id, result_id,
        )
        review_control = ManagerWorkerReviewControl(env.factory, WorkerReviewPolicy(), timeout_seconds=2, max_projection_bytes=100_000)
        credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, env.parent, uuid4(), utc_now() + timedelta(seconds=20))
        tenant = OperationRef(str(child.operation_id), str(ORG_A), str(PRJ_A))
        if native_source is None:
            await supply_qa(world, env.engine, review, outcome="PASS", bind_planned_definition=True)
        else:
            from ai_res.application.worker_review_consumer import process_worker_review_page

            from .test_repositories import _insert_plan_readiness_decision

            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                context = await ContextRepository(uow.session).load(ORG_A, PRJ_A, env.qa.qa_context_version_id)
                task_version = await uow.session.scalar(text("SELECT row_version FROM work.tasks WHERE id=:task"), {"task": child.task_id})
                qa_decision = env.decision | {
                    "decisionId": str(uuid4()), "taskVersion": task_version, "workerDefinitionVersionId": str(env.qa.qa_definition_version_id),
                    "contextPackageVersionId": str(context.version_id), "contextManifestHash": context.content_hash,
                }
                await _insert_plan_readiness_decision(
                    uow.session, child.operation_id, env.parent, env.workflow, UUID(qa_decision["planItemId"]), qa_decision,
                )
            qa = await env.execution.process_submission(submitted_event)
            assert qa is not None and qa.dispatch is not None and qa.dispatch.worker_run_id != run_id
            reviewer = qa.dispatch

            async def execute_qa(digest):
                command = _qa_input_request(reviewer)
                token = env.issuer.issue_bound(command, assignment_id=reviewer.assignment_id, ttl=env.ttl, task_token_digest=digest)
                issued = await env.execution.input_delivery.read(
                    reviewer.worker_run_id, token, command.body, method="POST", path=command.path.encode(), query=b"",
                )
                assert issued.envelope["runPurpose"] == "INDEPENDENT_QA" and issued.source_excerpts
                assert "A bounded consultation finding." not in canonical_json(issued.envelope)
                async with tenant_uow(api) as uow:
                    await uow.with_tenant(ORG_A, PRJ_A)
                    qa_run = await WorkerRunRepository(uow.session).get(reviewer.worker_run_id)
                    assert qa_run is not None and qa_run.status == "RUNNING"
                payload = valid_result(qa_run, workerRole="QUALITY_ASSURANCE", outcome="PASS", completedAt=utc_now().isoformat())
                payload["findings"][0]["evidenceRefs"] = issued.envelope["inputRefs"]
                result_command = WorkerPlatformRequest(
                    WorkerPlatformAction.STORE_RESULT, reviewer.worker_run_id,
                    canonical_json(json.loads(command.body) | {"idempotencyKey": "native-consultation-qa", "result": payload}).encode(),
                )
                token = env.issuer.issue_bound(result_command, assignment_id=reviewer.assignment_id, ttl=env.ttl, task_token_digest=digest)
                authorized = await env.authority.authorize_result(
                    reviewer.worker_run_id, token, result_command.body, method="POST", path=result_command.path.encode(), query=b"",
                )
                return await writer.execute(authorized, result_command.body)

            reviewer_result = await native_source.run_assigned(reviewer, execute_qa, env.workflow)
            await process_worker_review_page(env.factory, ORG_A, PRJ_A, namespace=env.namespace, after=None, page_size=4, timeout_seconds=5)
            qa_command = replace(review, worker_run_id=reviewer.worker_run_id, worker_result_id=reviewer_result)
            qa_snapshot = await review_control.execute(credential, qa_command, tenant)
            qa_opinion = worker_review_decision(
                qa_snapshot, outcome="ACCEPT_FOR_ORCHESTRATION", qaReviewId=qa_snapshot["qaRunReviewId"],
            )
            await review_control.execute(
                credential, replace(qa_command, action=PlatformAction.RECORD_QA_RESULT_REVIEW, decision=qa_opinion), tenant,
            )
            with world.connect() as connection:
                assert connection.execute("""
                    SELECT status FROM agents.worker_runs WHERE id=%s
                """, (reviewer.worker_run_id,)).fetchone() == ("COMPLETED",)
        legacy_snapshot = await review_control.execute(credential, review, tenant)
        snapshot = await review_control.execute(credential, replace(review, include_consultation=True), tenant)
        assert "consultationRequestId" not in legacy_snapshot
        assert snapshot["consultationRequestId"] == str(request_id)
        assert snapshot["inputHash"] != legacy_snapshot["inputHash"]
        opinion_body = worker_review_decision(snapshot).model_dump(by_alias=True, mode="json")
        projection = {
            "coordinationRequestId": str(request_id), "workerResultId": str(result_id),
            "findings": [{"findingId": "F-1", "classification": "CONCLUSION", "statement": "A bounded consultation finding.", "evidenceRefs": evidence}],
            "limitations": ["One approved limitation.", "This finding applies to one context."],
        }
        disclosure = {"coordinationRequestId": str(request_id), "findingIds": ["F-1"], "limitationIndexes": [0],
                      "projectionSha256": sha256(canonical_json(projection).encode()).hexdigest()}
        issued = ManagerWorkerReviewReasoningInput(
            request_id=str(uuid4()), model_profile_id=uuid4(), budget_scope="test-manager-review", data_classification="INTERNAL",
            limits=LLMLimits(500, 5), snapshot=ManagerWorkerReviewSnapshot.model_validate(snapshot),
            decision_id=UUID(opinion_body["decisionId"]), max_snapshot_bytes=100_000, max_output_bytes=8192,
        )
        gateway = AsyncMock()
        gateway.chat.return_value = response(issued, canonical_json({
            key: opinion_body[key] for key in ("outcome", "evidenceRefs", "rationale", "reasonCodes")
        } | {"consultationSelection": {"findingIds": ["F-1"], "limitationIndexes": [0]}}))
        opinion = await ManagerWorkerReviewReasoning(gateway).review(issued)
        assert opinion.model_dump(by_alias=True, mode="json") == opinion_body | {"consultationDisclosure": disclosure}
        record = replace(review, action=PlatformAction.RECORD_WORKER_RESULT_REVIEW, decision=opinion)
        for invalid in ({"coordinationRequestId": str(uuid4())}, {"projectionSha256": "0" * 64},
                        {"limitationIndexes": [2]}, {"findingIds": ["missing"]}):
            alternate = ManagerWorkerReviewDecision.model_validate(opinion_body | {"consultationDisclosure": disclosure | invalid})
            with pytest.raises(ProblemError) as rejected:
                await review_control.execute(credential, replace(record, decision=alternate), tenant)
            assert rejected.value.code is ErrorCode.RESOURCE_NOT_FOUND
        receipt = await review_control.execute(credential, record, tenant)
        assert await review_control.execute(credential, record, tenant) == receipt
        changed_projection = projection | {"limitations": ["Unshared limitation.", "This finding applies to one context."]}
        changed_disclosure = disclosure | {
            "limitationIndexes": [1], "projectionSha256": sha256(canonical_json(changed_projection).encode()).hexdigest(),
        }
        changed_opinion = ManagerWorkerReviewDecision.model_validate(opinion_body | {"consultationDisclosure": changed_disclosure})
        with pytest.raises(ProblemError) as conflicting:
            await review_control.execute(credential, replace(record, decision=changed_opinion), tenant)
        assert conflicting.value.code is ErrorCode.VERSION_CONFLICT
        legacy_opinion = worker_review_decision(legacy_snapshot)
        with pytest.raises(ProblemError) as duplicate:
            await review_control.execute(credential, replace(record, decision=legacy_opinion), tenant)
        assert duplicate.value.code is ErrorCode.VERSION_CONFLICT

        source_dispatch, source_digest, source_issuer, source_authority, source_factory = source_attempt

        class DisclosurePolicy:
            mode = "allow"
            expiry_checked = False
            authorizations = 0

            async def authorize(self, binding):
                self.authorizations += 1
                assert binding.attempt.dispatch == source_dispatch and not hasattr(binding, "observation")
                assert binding.decision_id == opinion.decision_id
                assert binding.projection_hash == disclosure["projectionSha256"]
                refs = frozenset(ref for finding in binding.result.findings for ref in finding.evidence_refs)
                return ConsultationReadGrant(
                    binding, frozenset() if self.mode == "reference_denied" else refs, self.mode != "text_denied",
                    utc_now() + timedelta(seconds=10),
                )

            async def revalidate(self, session, grant):
                assert await session.scalar(text("SELECT current_setting('app.worker_consultation_native_receipt',true)")) == ""
                if self.mode == "deadline_passed":
                    self.expiry_checked = True
                    clock.setattr(
                        "ai_res.application.worker_consultation_delivery.utc_now",
                        lambda: grant.binding.valid_until + timedelta(microseconds=1),
                    )
                if self.mode == "slow_revalidation":
                    try:
                        await asyncio.sleep(10)
                    except asyncio.CancelledError:
                        self.revalidation_cancelled = True
                        raise
                if self.mode in ("native_closed", "native_unavailable", "native_credential_expired", "native_window_elapsed"):
                    liveness.observation = self.mode.removeprefix("native_")
                    liveness.credential_expires_at = grant.binding.attempt.credential_expires_at
                return self.mode != "revoked"

        class Liveness:
            observation = "live"
            observations = 0

            def __init__(self):
                self.windows = []
                self.active_window = None

            async def observe(self, attempt, *, window_id, minimum_remaining_seconds):
                assert attempt.dispatch == source_dispatch and attempt.token_digest == source_digest
                assert attempt.receipt.model_dump() == {
                    "namespace": config.namespace, "workflow_run_id": source_workflow_run,
                    "scheduled_event_id": 20, "attempt": 1, "start_request_id": native_start, "stamp": 7,
                }
                self.observations += 1
                self.windows.append(minimum_remaining_seconds)
                if minimum_remaining_seconds:
                    assert window_id != self.active_window
                    self.active_window = window_id
                else:
                    assert window_id == self.active_window
                    self.active_window = None
                with world.connect() as connection, connection.transaction():
                    # Neither observation may run while the DOC-088 authority holds this row.
                    connection.execute("SELECT id FROM agents.worker_runs WHERE id=%s FOR NO KEY UPDATE NOWAIT", (source.worker_run_id,))
                    if self.observation == "revoke":
                        connection.execute("UPDATE execution.worker_run_grants SET revoked_at=clock_timestamp() WHERE id=%s", (source.grant_id,))
                if self.observation == "unavailable":
                    raise RuntimeError("synthetic native status unavailable")
                if self.observation == "slow":
                    await asyncio.sleep(10)
                if self.observation == "credential_expired":
                    clock.setattr(
                        "ai_res.application.worker_consultation_delivery.utc_now",
                        lambda: self.credential_expires_at + timedelta(microseconds=1),
                    )
                if self.observation == "window_elapsed":
                    clock.setattr("ai_res.application.worker_consultation_delivery.monotonic", lambda: 102.0)
                if not minimum_remaining_seconds:
                    if self.observation == "revoke_disclosure":
                        revoke_during_native_finish()
                    if self.observation == "revoke_additional_policy":
                        acl.mode = "revoked"
                return self.observation != "closed"

        acl, liveness = DisclosurePolicy(), Liveness()
        broker = WorkerCheckpointBroker(source_factory, source_factory, source_authority, max_bytes=4096, max_page_size=4)
        reader = WorkerConsultationDelivery(
            source_factory, source_authority, acl, liveness, timeout_seconds=30, window_seconds=2, max_response_bytes=4096,
        )
        app = create_worker_checkpoint_app(broker, max_body_bytes=4096, body_timeout_seconds=1, consultation_delivery=reader)
        stored_reader = WorkerConsultationDelivery(
            source_factory, source_authority, None, liveness, timeout_seconds=30, window_seconds=2, max_response_bytes=4096,
        )
        stored_app = create_worker_checkpoint_app(broker, max_body_bytes=4096, body_timeout_seconds=1, consultation_delivery=stored_reader)

        async def read_consultation(requested, credential=None, *, attempt_digest=source_digest, grant_id=source.grant_id, stored=False):
            body = canonical_json({
                "assignmentId": str(source_dispatch.assignment_id), "operationId": str(source_dispatch.operation_id),
                "readinessEvaluationId": str(source_dispatch.readiness_evaluation_id), "runGrantId": str(grant_id),
                "coordinationRequestId": str(requested),
            }).encode()
            command = WorkerPlatformRequest(WorkerPlatformAction.READ_CONSULTATION_RESULT, source.worker_run_id, body)
            token = credential if credential is not None else source_issuer.issue_bound(
                command, assignment_id=source_dispatch.assignment_id, ttl=timedelta(seconds=10), task_token_digest=attempt_digest,
            )
            if stored and native_source is not None:
                answer = await native_source.post(command.path, body, token)
            else:
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=stored_app if stored else app), base_url="https://worker.test",
                ) as client:
                    answer = await client.post(command.path, content=body, headers={"Authorization": f"Bearer {token}"})
            return answer, token

        assert (await read_consultation(request_id))[0].status_code == 404
        accepted = await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A)
        assert accepted.status == "COMPLETED"
        assert await consumer.consume_decision(opinion.decision_id, organization_id=ORG_A, project_id=PRJ_A) == accepted
        with world.connect() as connection:
            assert connection.execute("""
                SELECT decision->'consultationDisclosure' FROM governance.manager_worker_result_decisions WHERE id=%s
            """, (opinion.decision_id,)).fetchone() == (disclosure,)
            (completion_id, accepted_result), = connection.execute("""
                SELECT event_id,data->>'resultRef' FROM agents.worker_run_events
                WHERE worker_run_id=%s AND event_type='worker_run.completed'
            """, (run_id,)).fetchall()
            assert accepted_result == str(result_id)
            envelope, = connection.execute("""
                SELECT envelope FROM audit.outbox_events
                WHERE event_type='worker.coordination.completed' AND envelope->>'causationid'=%s
            """, (str(completion_id),)).fetchone()
            assert envelope["data"] == {
                "projectId": str(PRJ_A), "coordinationRequestId": str(request_id),
                "resultingWorkerRunId": str(run_id), "resultStatus": "COMPLETED", "aggregateVersion": 4,
            }
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (source.worker_run_id,)).fetchone() == ("RUNNING",)

        # The Worker Backend cannot issue approval or query the ACL table.
        assert (await read_consultation(request_id))[0].status_code == 404
        assert acl.authorizations == 0 and liveness.observations == 0
        with world.connect("ai_res_worker_platform_api") as connection, pytest.raises(InsufficientPrivilege):
            connection.execute("SELECT id FROM execution.consultation_disclosure_grants").fetchall()

        import secrets

        from ai_res.modules.iam.tokens import csrf_digest, csrf_token_for, new_session_token, session_digest

        token = new_session_token(ORG_A)
        operator_proof = csrf_token_for(token)
        operator_user, operator_session, denied_id, disclosure_id = (uuid4() for _ in range(4))
        login = "consultation_" + uuid4().hex
        world.passwords[login] = secrets.token_urlsafe(24)
        with world.connect() as connection:
            connection.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(login), sql.Literal(world.passwords[login])))
            connection.execute(sql.SQL("GRANT CONNECT ON DATABASE ai_res_db TO {}").format(sql.Identifier(login)))
            connection.execute(sql.SQL("GRANT ai_res_consultation_operator TO {} WITH ADMIN FALSE, INHERIT TRUE, SET FALSE").format(sql.Identifier(login)))
            connection.execute("""
                INSERT INTO iam.users(id,organization_id,email,email_normalized,display_name)
                VALUES (%s,%s,'consultation-owner@example.test','consultation-owner@example.test','Consultation Owner')
            """, (operator_user, ORG_A))
            connection.execute("""
                INSERT INTO organization.memberships(id,organization_id,user_id,role_code)
                VALUES (%s,%s,%s,'ORGANIZATION_OWNER')
            """, (uuid4(), ORG_A, operator_user))
            connection.execute("""
                INSERT INTO iam.mfa_factors(id,organization_id,user_id,factor_type,status,secret_ciphertext,confirmed_at)
                VALUES (%s,%s,%s,'TOTP','ACTIVE',decode(repeat('ab',40),'hex'),clock_timestamp())
            """, (uuid4(), ORG_A, operator_user))
            connection.execute("""
                INSERT INTO iam.sessions(id,organization_id,user_id,session_digest,csrf_digest,idle_expires_at,absolute_expires_at,mfa_verified_at)
                VALUES (%s,%s,%s,%s,%s,
                        clock_timestamp()+interval '10 minutes',clock_timestamp()+interval '15 minutes',clock_timestamp())
            """, (operator_session, ORG_A, operator_user, session_digest(token), csrf_digest(operator_proof)))
            expires_at, = connection.execute("""
                SELECT expires_at FROM execution.worker_run_grants WHERE id=%s
            """, (source.grant_id,)).fetchone()

        operator_digest = session_digest(token)

        def apply_disclosure(
            acl_id, refs, *, proof=operator_proof, digest=disclosure["projectionSha256"], role=login,
            expiry=expires_at, bearer_digest=operator_digest,
        ):
            with world.connect(role) as connection:
                return connection.execute("""
                    SELECT platform.set_consultation_disclosure(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """, (ORG_A, PRJ_A, operator_user, bearer_digest, proof, source.worker_run_id, source.grant_id, request_id,
                      opinion.decision_id, digest, None if refs is None else expiry, None if refs is None else Jsonb(refs), acl_id)).fetchone()

        with pytest.raises(InsufficientPrivilege):
            apply_disclosure(disclosure_id, evidence)
        with world.connect() as connection:
            connection.execute("""
                INSERT INTO platform.consultation_disclosure_operators(database_login,organization_id,project_id,user_id)
                VALUES (%s,%s,%s,%s)
            """, (login, ORG_A, PRJ_A, operator_user))
        for overrides in ({"proof": "x"*43}, {"bearer_digest": b"x"*32}, {"digest": "0"*64}, {"role": "ai_res_worker_platform_api"}):
            with pytest.raises(InsufficientPrivilege):
                apply_disclosure(disclosure_id, evidence, **overrides)

        for invalid_refs in ([evidence[0] | {"unexpected": True}], [evidence[0], evidence[0]],
                             [evidence[0] | {"checksum": int("1"*64)}]):
            with pytest.raises(CheckViolation):
                apply_disclosure(denied_id, invalid_refs)
        assert apply_disclosure(denied_id, [evidence[0] | {"checksum": "0"*64}]) == (denied_id,)
        assert (await read_consultation(request_id))[0].status_code == 404
        assert apply_disclosure(denied_id, None) == (denied_id,)
        if with_native_start:
            short_disclosure = uuid4()
            with pytest.raises(InsufficientPrivilege):
                apply_disclosure(short_disclosure, evidence, expiry=utc_now() - timedelta(seconds=1))
            assert apply_disclosure(short_disclosure, evidence, expiry=utc_now() + timedelta(seconds=1)) == (short_disclosure,)
            await asyncio.sleep(1.05)
            assert (await read_consultation(request_id, stored=True))[0].status_code == 404
            assert liveness.observations == 0
            assert apply_disclosure(short_disclosure, None) == (short_disclosure,)
        assert apply_disclosure(disclosure_id, evidence) == (disclosure_id,)
        assert apply_disclosure(disclosure_id, evidence) == (disclosure_id,)
        with world.connect(login) as connection, pytest.raises(InsufficientPrivilege):
            connection.execute("SELECT id FROM execution.consultation_disclosure_grants").fetchall()
        with world.connect() as connection:
            assert connection.execute("""
                SELECT action,count(*) FROM audit.audit_events WHERE object_id IN (%s,%s) GROUP BY action ORDER BY action
            """, (denied_id, disclosure_id)).fetchall() == [
                ("CONSULTATION_DISCLOSURE_GRANTED", 2), ("CONSULTATION_DISCLOSURE_REVOKED", 1),
            ]

        with world.connect("ai_res_worker_platform_api") as connection, connection.transaction():
            connection.execute("SELECT set_config('app.worker_consultation_native_receipt','stale',true)")
            assert connection.execute("""
                SELECT * FROM platform.read_worker_consultation_projection(
                    %s,%s,%s,%s,%s,%s,clock_timestamp()+interval '10 seconds',%s
                )
            """, (source_dispatch.assignment_id, source_dispatch.operation_id, source_dispatch.worker_run_id,
                  source_dispatch.readiness_evaluation_id, source_dispatch.run_grant_id, source_digest, uuid4())).fetchall() == []
            assert connection.execute("SELECT current_setting('app.worker_consultation_native_receipt',true)").fetchone() == ("",)

        if native_source is not None:
            reply, token = await read_consultation(request_id, stored=True)
            assert reply.status_code == 200 and reply.json() == projection, reply.text
            assert reply.headers["Cache-Control"] == "no-store"
            assert (await read_consultation(request_id, token, stored=True))[0].status_code == 401
            assert (await read_consultation(request_id, stored=True))[0].json() == projection
            assert (await read_consultation(request_id, attempt_digest=b"x" * 32, stored=True))[0].status_code == 404
            assert apply_disclosure(disclosure_id, None) == (disclosure_id,)
            assert (await read_consultation(request_id, stored=True))[0].status_code == 404
            replacement_id = uuid4()
            assert apply_disclosure(replacement_id, evidence) == (replacement_id,)
            assert (await read_consultation(request_id, stored=True))[0].json() == projection
            await native_source.finish()
            with world.connect() as connection:
                assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (source.worker_run_id,)).fetchone() == ("RUNNING",)
                assert connection.execute(
                    "SELECT count(*) FROM audit.outbox_events WHERE strpos(envelope::text,%s)>0",
                    ("A bounded consultation finding.",),
                ).fetchone() == (0,)
            # The accepted result is still eligible in PostgreSQL. History
            # alone closes this read after the exact Activity attempt ends.
            with world.connect("ai_res_worker_platform_api") as connection:
                assert connection.execute('''
                    SELECT decision_id FROM platform.read_worker_consultation_projection(
                        %s,%s,%s,%s,%s,%s,clock_timestamp()+interval '10 seconds',%s
                    )
                ''', (source_dispatch.assignment_id, source_dispatch.operation_id, source_dispatch.worker_run_id,
                      source_dispatch.readiness_evaluation_id, source_dispatch.run_grant_id, source_digest, request_id)).fetchall() == [
                    (opinion.decision_id,),
                ]
            assert (await read_consultation(request_id, stored=True))[0].status_code == 404
            return

        observed_before_delivery = liveness.observations
        delivered, token = await read_consultation(request_id)
        if not with_native_start:
            assert delivered.status_code == 404 and "findings" not in delivered.json()
            assert acl.authorizations == 0 and liveness.observations == 0
            return
        assert acl.authorizations == 1
        assert not {"startRequestId", "stamp", "namespace"} & delivered.json().keys()
        assert liveness.windows[observed_before_delivery:] == [2.0, 0]
        assert delivered.status_code == 200 and delivered.headers["Cache-Control"] == "no-store" and delivered.json() == projection
        assert (await read_consultation(request_id, token))[0].status_code == 401
        assert (await read_consultation(request_id))[0].json() == projection
        assert (await read_consultation(uuid4()))[0].status_code == 404
        assert (await read_consultation(request_id, attempt_digest=b"x" * 32))[0].status_code == 404
        assert (await read_consultation(request_id, grant_id=uuid4()))[0].status_code == 404
        assert (await read_consultation(request_id, stored=True))[0].json() == projection
        replacement_id = uuid4()

        def revoke_during_native_finish():
            assert apply_disclosure(disclosure_id, None) == (disclosure_id,)
            assert apply_disclosure(replacement_id, evidence) == (replacement_id,)

        liveness.observation = "revoke_disclosure"
        assert (await read_consultation(request_id, stored=True))[0].status_code == 404
        liveness.observation = "live"
        assert (await read_consultation(request_id, stored=True))[0].json() == projection
        liveness.observation = "revoke_additional_policy"
        denied, _ = await read_consultation(request_id)
        assert denied.status_code == 404 and "findings" not in denied.json()
        liveness.observation = "live"
        acl.mode = "allow"
        assert (await read_consultation(request_id))[0].json() == projection
        observed_before_acl_denials = liveness.observations
        for mode in ("reference_denied", "text_denied", "revoked"):
            acl.mode = mode
            denied, _ = await read_consultation(request_id)
            assert denied.status_code == 404 and "findings" not in denied.json()
        # A revalidation denial comes after observation, unlike denial of the initial grant.
        assert liveness.observations == observed_before_acl_denials + 1
        acl.mode = "slow_revalidation"
        acl.revalidation_cancelled = False
        started_observations = liveness.observations
        async with asyncio.timeout(5):
            expired, _ = await read_consultation(request_id)
        assert expired.status_code == 404 and "findings" not in expired.json()
        assert acl.revalidation_cancelled
        assert liveness.windows[started_observations:] == [2.0]
        with world.connect() as connection, connection.transaction():
            connection.execute("SELECT id FROM agents.worker_runs WHERE id=%s FOR NO KEY UPDATE NOWAIT", (source.worker_run_id,))
        acl.mode = "allow"
        liveness.observation = "slow"
        started_observations = liveness.observations
        async with asyncio.timeout(5):
            expired, _ = await read_consultation(request_id)
        assert expired.status_code == 404 and "findings" not in expired.json()
        assert liveness.windows[started_observations:] == [2.0]
        for observation, status_code, problem_code in (
            ("closed", 404, ErrorCode.RESOURCE_NOT_FOUND),
            ("unavailable", 503, ErrorCode.DEPENDENCY_UNAVAILABLE),
        ):
            liveness.observation = observation
            denied, _ = await read_consultation(request_id)
            assert denied.status_code == status_code and denied.json()["code"] == problem_code
            assert "findings" not in denied.json()
        for mode, status_code, problem_code in (
            ("native_closed", 404, ErrorCode.RESOURCE_NOT_FOUND),
            ("native_unavailable", 503, ErrorCode.DEPENDENCY_UNAVAILABLE),
            ("native_credential_expired", 401, ErrorCode.AUTHENTICATION_REQUIRED),
            ("native_window_elapsed", 404, ErrorCode.RESOURCE_NOT_FOUND),
        ):
            acl.mode = mode
            liveness.observation = "live"
            observed_before_race = liveness.observations
            with monkeypatch.context() as clock:
                clock.setattr("ai_res.application.worker_consultation_delivery.monotonic", lambda: 100.0)
                denied, _ = await read_consultation(request_id)
            assert liveness.windows[observed_before_race:] == [2.0, 0]
            assert denied.status_code == status_code and denied.json()["code"] == problem_code
            assert "findings" not in denied.json()
        liveness.observation = "live"
        with world.connect() as connection:
            connection.execute("""
                UPDATE agents.worker_runs SET deadline_at=clock_timestamp()+interval '4 seconds', row_version=row_version+1 WHERE id=%s
            """, (source.worker_run_id,))
        acl.mode = "deadline_passed"
        with monkeypatch.context() as clock:
            assert (await read_consultation(request_id))[0].status_code == 404
        assert acl.expiry_checked
        acl.mode = "allow"
        liveness.observation = "revoke"
        observed_before_revocation = liveness.observations
        assert (await read_consultation(request_id))[0].status_code == 404
        assert liveness.observations == observed_before_revocation + 1


@pytest.mark.parametrize("policy_case", [
    "allow", "allow_signed", "allow_signed_expired", "allow_signed_native_fence", "allow_signed_native_delegation", "allow_signed_published",
    "legacy_primary_before_reservation",
    "allow_bad_result_ref", "allow_partial_result", "archive_after_policy", "deny",
    "allow_before_concurrent_deny",
])
async def test_prepared_coordination_binds_exact_policy_scope_and_canonical_run_refs(world, engine_for, policy_case):  # noqa: F811
    limits = CoordinationLimits(2, 2, timedelta(minutes=1), CoordinationBudget(timedelta(minutes=3), 100, Decimal("1.00"), "USD"))
    legacy_primary = policy_case == "legacy_primary_before_reservation"
    native_fence = policy_case in {"allow_signed_native_fence", "allow_signed_native_delegation"}
    delegated = policy_case == "allow_signed_native_delegation"
    run_purpose = "DELEGATED_SUBTASK" if delegated else "CONSULTATION"
    other_purpose = "CONSULTATION" if delegated else "DELEGATED_SUBTASK"
    manager_outcome = ManagerCoordinationOutcome.CONVERT_TO_TASK if delegated else ManagerCoordinationOutcome.APPROVE
    published = policy_case == "allow_signed_published"
    signed = policy_case in {"allow_signed", "allow_signed_expired"} or legacy_primary or native_fence or published
    assignment = None
    if signed:
        api, scope, request, correlation, submit_signed, _ = await _signed_source(world, engine_for, limits)
        with world.connect() as connection:
            actor, workflow_run, namespace = connection.execute("""
                UPDATE platform.operation_execution_assignments
                SET allowed_actions=allowed_actions || ARRAY['manager.record_coordination_decision']
                WHERE operation_id=%s RETURNING id,workflow_run_id,namespace
            """, (scope.operation_id,)).fetchone()
        assignment = CoordinationExecutionAssignment(actor, workflow_run, namespace)
        request = request.model_copy(update={
            "request_type": CoordinationType(run_purpose),
            "acceptance_criteria": (request.acceptance_criteria[0].model_copy(update={"description": "Check the requested interface."}),),
        })
    else:
        api, scope, request, correlation = await _running_source(engine_for, world)
    factory = create_session_factory(api)
    deadline = utc_now() + timedelta(minutes=2)
    child_definition, model_profile_id = WDV, uuid4()
    if signed:
        child_definition = _definition(world, schema_id=_OUTPUT_REF.schema_id)
        with world.connect() as connection:
            model_profile_id = add_profile(connection)
            approve(connection, model_profile_id)

    def proposal(purpose):
        return request.model_copy(update={
            "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()), "purpose": purpose, "requested_at": utc_now(),
        })

    async def submit(next_request):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await store_coordination_request(
                uow.session, scope, next_request, limits, received_at=utc_now(), allowed_input_refs=frozenset(), correlation=correlation,
            )
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        reference = await store_coordination_request(
            uow.session, scope, request, limits, received_at=utc_now(), allowed_input_refs=frozenset(), correlation=correlation,
        )
        runs = WorkerRunRepository(uow.session)
        parent = await runs.get(scope.worker_run_id)
        assert parent is not None
        author = await uow.session.scalar(text("SELECT created_by FROM context.context_packages"))
        contexts = ContextRepository(uow.session)
        source_context = await contexts.load(ORG_A, PRJ_A, parent.context_package_version_id)
        child_context = await contexts.save(source_context.manifest, author, package_id=None, expected_version=None)
        child_operation_id, child_task_id = scope.operation_id, request.task_id
        if signed:
            # Exercise signed source intake and the existing trusted Backend path for the child.
            item = uuid4()
            plans = PlanVersionRepository(uow.session)
            child_plan, child_plan_hash = await plans.propose(
                ORG_A, PRJ_A, request.epic_id, PlanSnapshot(
                    goal="Resolve consultation", scope="Review the assigned interface.", entries=(item,),
                    items=(PlanItemSpec(id=item, title="Consultation fixture", task_type="ANALYSIS",
                                        acceptance_criteria=("Check the requested interface.",),
                                        delegated_coordination=DelegatedCoordinationOrigin(
                                            source_worker_run_id=scope.worker_run_id, coordination_request_id=reference.request_id,
                                        ) if delegated else None),),
                ),
            )
            approval = await plans.decide(
                ORG_A, PRJ_A, child_plan, child_plan_hash,
                Principal(user_id=str(author), session_id=str(uuid4()), mfa_verified=True, expires_at=utc_now() + timedelta(minutes=2)),
                PolicyDecision(effect=Effect.ALLOW, reason_code="FIXTURE", policy_version="p1"),
                decision="APPROVE", approved=frozenset({item}), comment=None,
            )
            child_operation_id = await prepare_plan_execution(uow.session, ORG_A, PRJ_A, child_plan, approval, correlation)
            operations = OperationRepository(uow.session)
            operation = await operations.get(child_operation_id)
            assert operation is not None
            await operations.transition(operation, "QUEUED", spec("operation.queued"))
            queued = await operations.get(operation.id)
            assert queued is not None
            await operations.transition(queued, "RUNNING", spec("operation.started"))
            tasks = TaskRepository(uow.session)
            child_task_id = await create_approved_task(uow.session, child_operation_id, item)
            task = await tasks.get_task(child_task_id)
            assert task is not None
            assert task.derived_from_task_id == (request.task_id if delegated else None)
            await tasks.update_task(task.id, task.row_version, status="READY")
            task = await tasks.get_task(child_task_id)
            assert task is not None
        child, _ = await runs.create(NewWorkerRun(
            ORG_A, PRJ_A, child_operation_id, child_task_id, child_definition, child_context.version_id, "1.1", "1.1", attempt_number=2,
        ), spec("worker_run.created"))
        await runs.transition(child, "PREPARING", spec("worker_run.preparation_started"), deadline_at=deadline)
        preparing = await runs.get(child.id)
        assert preparing is not None
        await runs.transition(preparing, "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_requested"))
        waiting = await runs.get(child.id)
        assert waiting is not None
        if not legacy_primary:
            manager = await record_manager_coordination_decision(
                uow.session, reference, authenticated_manager_id=author if assignment is None else assignment.id,
                outcome=manager_outcome, rationale="Examining the interface needs a distinct specialist.", approved_child_run_id=child.id,
            )

    class GrantPolicyFixture:
        async def decide(self, request):
            assert request.action == "worker_run.issue_grant" and request.resource_id == str(child.id)
            return PolicyDecision(effect=Effect.ALLOW, reason_code="FIXTURE", policy_version="p1")

    child_scope = WorkerGrantScope.model_validate({
        "actions": ["worker_run.read_input"], "resources": worker_context_resources(child_context), "tools": [],
        "modelProfileId": str(model_profile_id), "classification": "INTERNAL", "egressPolicy": "EXTERNAL", "budgetProfileVersion": "b1",
    })
    approved_grant = await authorize_worker_grant(
        GrantPolicyFixture(), waiting, child_scope, expires_at=utc_now() + timedelta(seconds=50), timeout_seconds=1,
    )
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        child_grant = await record_worker_grant(uow.session, approved_grant, correlation_id=correlation)
    await PostgresWorkerBudgetLedger(create_session_factory(api), WorkerBudgetScope(
        ORG_A, PRJ_A, child.operation_id, child.id, child_grant.id, "b1",
    )).establish(Budget(max_total_tokens=50, max_cost=Decimal("0.50"), currency="USD"))
    output_hash = _OUTPUT.fingerprint(replace(_OUTPUT_REF, definition_version_id=child_definition))
    assert output_hash is not None
    child_evaluation = replace(evaluation(child.id), output_contract_version="1.1", grant_snapshot_ref=child_grant.snapshot_ref(),
                               context_package_version_id=child_context.version_id, worker_definition_version_id=child_definition)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        if signed:
            revision = TaskRevision(
                task_id=task.id, task_version=task.row_version, plan_version_id=child_plan, plan_item_id=item, plan_hash=child_plan_hash.hex(),
                context_package_version_id=child_context.version_id,
                context_manifest_hash=child_context.content_hash,
            )
            manager_assessment = ManagerAssessment(
                id=uuid4(), organization_id=ORG_A, project_id=PRJ_A, worker_run_id=child.id, task=revision,
                policy_version="fixture-semantic", outcome=SemanticOutcome.READY,
                evidence_refs=tuple(item.ref.version_id for item in child_context.manifest.items),
            )
            checks = tuple(CheckResult(code, Verdict.PASS)
                           for code in CheckCode if code is not CheckCode.SEMANTIC_ASSESSMENT)
            coordinated_purpose = None if legacy_primary else run_purpose
            assert await coordination_run_purpose(
                uow.session, organization_id=ORG_A, project_id=PRJ_A, worker_run_id=child.id,
            ) == coordinated_purpose
            assert await coordination_run_purpose(
                uow.session, organization_id=ORG_A, project_id=PRJ_A, worker_run_id=scope.worker_run_id,
            ) is None
            runtime = await load_worker_runtime_readiness(
                uow.session, definition_version_id=child_definition, scope=child_scope, run_purpose=run_purpose,
            )
            primary_runtime = await load_worker_runtime_readiness(
                uow.session, definition_version_id=child_definition, scope=child_scope, run_purpose="PRIMARY",
            )
            assert runtime.ready and primary_runtime.ready and runtime.snapshot_hash != primary_runtime.snapshot_hash
            digest = child_context.content_hash
            snapshot = GateSnapshot(
                organization_id=ORG_A, project_id=PRJ_A, operation_id=child.operation_id, worker_run_id=child.id, task=revision,
                definition_version_id=child_definition, policy_engine_version="p1", ruleset_hash=digest, grant_set_hash=child_grant.scope_hash,
                tool_registry_hash=digest, tool_allowlist_hash=digest, output_contract_hash=output_hash.hex(), budget_profile_hash=digest,
                dependency_hash=digest, runtime_profile_hash=digest, manager_assessment_id=manager_assessment.id,
                semantic_policy_version="fixture-semantic", worker_grant=child_grant.reference(),
                runtime_readiness_hash=primary_runtime.snapshot_hash if legacy_primary else runtime.snapshot_hash,
                coordination_run_purpose=coordinated_purpose,
            )
            requested_at = utc_now()
            gate = await record_current_evaluation(
                uow.session, replace(child_evaluation, plan_version_id=child_plan, task_version=task.row_version, evaluated_at=utc_now()),
                [
                    NewCheck(check.code.value, check.verdict.value, "INFO", details={
                        "verificationMethods": {f"{item}:1": "MANAGER_REVIEW"},
                    } if check.code is CheckCode.OUTPUT else {})
                    for check in checks
                ],
                snapshot=snapshot, manager=manager_assessment, correlation_id=correlation, requested_at=requested_at,
            )
            if not legacy_primary:
                for other_runtime_hash in (None, primary_runtime.snapshot_hash):
                    with pytest.raises(ProblemError) as wrong_purpose:
                        await issue_dispatch_lease(
                            uow.session, gate, snapshot=replace(snapshot, runtime_readiness_hash=other_runtime_hash),
                            checks=checks, manager=manager_assessment, output_contracts=_OUTPUT,
                            lifetime=timedelta(seconds=50), authority_expires_at=child_grant.expires_at,
                        )
                    assert wrong_purpose.value.code is ErrorCode.VERSION_CONFLICT
            scheduled = await issue_dispatch_lease(
                uow.session, gate, snapshot=snapshot, checks=checks, manager=manager_assessment,
                output_contracts=_OUTPUT, lifetime=timedelta(seconds=50), authority_expires_at=child_grant.expires_at,
            )
            if legacy_primary:
                manager = await record_manager_coordination_decision(
                    uow.session, reference, authenticated_manager_id=assignment.id, outcome=ManagerCoordinationOutcome.APPROVE,
                    rationale="Reservation follows an existing PRIMARY Gate.", approved_child_run_id=child.id,
                )
        else:
            gate = await seed_dispatch_evidence(
                uow.session, child_evaluation, [NewCheck("TASK_ACTIVE", "PASS", "INFO")],
                expires_at=child_grant.expires_at, output_hash=output_hash,
            )
            await WorkerRunRepository(uow.session).transition(waiting, "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_completed"),
                                                              latest_readiness_evaluation_id=gate)
    candidate = CoordinationExecutionCandidate(manager, gate, child_grant.id, assignment)
    policy_ref, expires = uuid4(), utc_now() + timedelta(seconds=30)

    with world.connect() as connection:
        parent_lease, = connection.execute(
            "SELECT id FROM execution.readiness_dispatch_leases WHERE worker_run_id=%s", (scope.worker_run_id,),
        ).fetchone()
        child_lease, = connection.execute(
            "SELECT id FROM execution.readiness_dispatch_leases WHERE worker_run_id=%s", (child.id,),
        ).fetchone()

    async def raw_publish(**overrides):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            decision = uuid4()
            params = scope.params() | {
                "request": reference.request_id, "manager": manager.id, "decision": decision, "child": child.id,
                "evaluation": gate, "lease": child_lease, "grant_id": child_grant.id, "scope_hash": bytes.fromhex(child_grant.scope_hash),
                "authority": uuid4(), "actions": ["worker_run.read_input"], "resources": sorted(worker_context_resources(child_context)),
                "expires": expires, "version": "p1", "purpose": run_purpose, "outcome": manager_outcome.value,
            } | overrides
            await uow.session.execute(text("""
                INSERT INTO agents.worker_coordination_policy_decisions(
                    organization_id,project_id,source_worker_run_id,request_id,id,manager_decision_id,manager_outcome,effect,policy_version,reason_code
                ) VALUES (:org,:project,:run,:request,:decision,:manager,:outcome,'ALLOW',:version,'TEST')
            """), params)
            await uow.session.execute(text("""
                INSERT INTO agents.worker_coordination_executions (
                    organization_id,project_id,parent_worker_run_id,coordination_request_id,run_purpose,child_worker_run_id,child_evaluation_id,
                    child_lease_id,child_grant_id,child_grant_scope_hash,manager_decision_id,policy_decision_id,policy_authority_id,
                    authorized_actions,authorized_resources,policy_expires_at
                ) VALUES (:org,:project,:run,:request,:purpose,:child,:evaluation,:lease,:grant_id,:scope_hash,:manager,:decision,:authority,
                          :actions,:resources,:expires)
            """), params)

    for mismatch in (
        {"lease": parent_lease}, {"scope_hash": b"\0" * 32}, {"actions": ["worker_run.store_notice"]},
        {"resources": [f"v1:CONTEXT_PACKAGE_VERSION:{uuid4()}"]}, {"expires": child_grant.expires_at + timedelta(seconds=1)},
        {"version": "unbound-policy-version"},
    ):
        with pytest.raises(IntegrityError):
            await raw_publish(**mismatch)

    class CoordinationPolicyFixture:
        def __init__(self, mismatched_scope=False):
            self.mismatched_scope = mismatched_scope
            self.calls = 0

        async def decide_coordination(self, execution):
            self.calls += 1
            assert execution.candidate == candidate
            assert execution.allowed_resources == tuple(sorted(worker_context_resources(child_context)))
            assert execution.allowed_actions == ("worker_run.read_input",)
            if self.mismatched_scope:
                execution = replace(execution, allowed_actions=("worker_run.store_notice",))
            elif policy_case == "archive_after_policy":
                with world.connect() as connection:
                    connection.execute("""
                        UPDATE requirements.requirements SET status='ARCHIVED',row_version=row_version+1 WHERE id=%s
                    """, (child_context.manifest.items[0].object_id,))
            effect = Effect.DENY if policy_case == "deny" else Effect.ALLOW
            return CoordinationPolicyEnvelope(execution, policy_ref, PolicyDecision(effect=effect, reason_code="FIXTURE", policy_version="p1"), expires)

    if legacy_primary:
        policy = CoordinationPolicyFixture()
        assert await admit_coordination_execution_page(
            factory, CoordinationAdmission(policy, limits), ORG_A, PRJ_A,
            namespace=assignment.namespace, after=None, page_size=1, timeout_seconds=2,
        ) is None
        with pytest.raises(ProblemError) as stale_candidate:
            await bind_coordination_execution(factory, policy, candidate, limits, timeout_seconds=1)
        assert stale_candidate.value.code is ErrorCode.ACCESS_DENIED and policy.calls == 0
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_executions").fetchone() == (0,)
        return

    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        handoff = await store_coordination_request(
            uow.session, scope, request.model_copy(update={
                "request_type": CoordinationType.HANDOFF, "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()),
            }), limits, received_at=utc_now(), allowed_input_refs=frozenset(), correlation=correlation,
        )
        handoff_manager = await record_manager_coordination_decision(
            uow.session, handoff, authenticated_manager_id=author, outcome=ManagerCoordinationOutcome.APPROVE,
            rationale="Handoff requires independent scope.", approved_child_run_id=child.id, handoff_disposition_ref=uuid4(),
        )
    with pytest.raises(ProblemError) as handoff_without_disposition:
        await bind_coordination_execution(factory, CoordinationPolicyFixture(),
                                          CoordinationExecutionCandidate(handoff_manager, gate, child_grant.id), limits, timeout_seconds=1)
    assert handoff_without_disposition.value.code is ErrorCode.ACCESS_DENIED

    with pytest.raises(ProblemError) as mismatched:
        await bind_coordination_execution(factory, CoordinationPolicyFixture(True), candidate, limits, timeout_seconds=1)
    assert mismatched.value.code is ErrorCode.ACCESS_DENIED
    if policy_case == "archive_after_policy":
        with pytest.raises(ProblemError) as archived:
            await bind_coordination_execution(factory, CoordinationPolicyFixture(), candidate, limits, timeout_seconds=1)
        assert archived.value.code is ErrorCode.ACCESS_DENIED
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_executions").fetchone() == (0,)
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_policy_decisions").fetchone() == (0,)
        return
    if policy_case == "deny":
        policy = CoordinationPolicyFixture()
        for _ in range(2):
            with pytest.raises(ProblemError) as denied:
                await bind_coordination_execution(factory, policy, candidate, limits, timeout_seconds=1)
            assert denied.value.code is ErrorCode.ACCESS_DENIED
        assert policy.calls == 1
        with world.connect() as connection:
            assert connection.execute("SELECT effect FROM agents.worker_coordination_policy_decisions").fetchall() == [("DENY",)]
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_executions").fetchone() == (0,)
            assert connection.execute("""
                SELECT details->>'policyAuthorityId', details->>'grantId' FROM audit.audit_events
                WHERE action='WORKER_COORDINATION_EXECUTION_DENIED' AND result='DENIED'
            """).fetchall() == [(str(policy_ref), str(child_grant.id))]
        return
    if policy_case == "allow_before_concurrent_deny":
        deny_waiting = asyncio.Event()
        allow_finished = asyncio.Event()
        denied_authority = uuid4()

        class DelayedDenyPolicy:
            async def decide_coordination(self, execution):
                deny_waiting.set()
                await allow_finished.wait()
                return CoordinationPolicyEnvelope(
                    execution, denied_authority, PolicyDecision(effect=Effect.DENY, reason_code="RACE", policy_version="p1"), expires,
                )

        async def allow_first():
            await asyncio.wait_for(deny_waiting.wait(), timeout=5)
            try:
                return await bind_coordination_execution(factory, CoordinationPolicyFixture(), candidate, limits, timeout_seconds=5)
            finally:
                allow_finished.set()

        allowed, denied = await asyncio.gather(
            allow_first(),
            bind_coordination_execution(factory, DelayedDenyPolicy(), candidate, limits, timeout_seconds=10),
            return_exceptions=True,
        )
        assert allowed.child_worker_run_id == child.id
        assert isinstance(denied, ProblemError) and denied.code is ErrorCode.ACCESS_DENIED
        with world.connect() as connection:
            allow_id, effect = connection.execute("SELECT id,effect FROM agents.worker_coordination_policy_decisions").fetchone()
            assert effect == "ALLOW"
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_executions").fetchone() == (1,)
            assert connection.execute("""
                SELECT aggregate_sequence,envelope#>>'{data,policyDecision}' FROM audit.outbox_events
                WHERE event_type='worker.coordination.decision_recorded' AND envelope#>>'{data,coordinationRequestId}'=%s
                ORDER BY aggregate_sequence
            """, [str(reference.request_id)]).fetchall() == [(2, "PENDING"), (3, "ALLOW")]
            assert connection.execute("""
                SELECT details->>'policyAuthorityId', details->>'priorAllowDecisionId' FROM audit.audit_events
                WHERE action='WORKER_COORDINATION_EXECUTION_DENIED' AND result='DENIED'
            """).fetchall() == [(str(denied_authority), str(allow_id))]
        return
    if native_fence or published:
        child_parent, child_workflow = uuid4(), uuid4()
        child_actions = ["plan.read_worker_dispatch"]
        if published:
            child_actions.extend(["plan.materialize_tasks", "plan.record_worker_readiness"])
        with world.connect() as connection:
            connection.execute("""
                INSERT INTO platform.operation_execution_assignments(
                    id,organization_id,project_id,operation_id,workflow_id,workflow_type,namespace,task_queue,
                    workflow_contract_version,input_digest,correlation_id,allowed_actions,workflow_run_id,start_admitted
                ) VALUES (%s,%s,%s,%s,%s,'PlanExecutionWorkflow',%s,'ai-res-manager',2,%s,%s,
                          %s,%s,true)
            """, (child_parent, ORG_A, PRJ_A, child.operation_id, f"operation-{child.operation_id}", assignment.namespace,
                  bytes(32), correlation, child_actions, child_workflow))
    if published:
        policy = CoordinationPolicyFixture()
        for _ in range(2):
            assert await admit_coordination_execution_page(
                factory, CoordinationAdmission(policy, limits), ORG_A, PRJ_A, namespace=assignment.namespace,
                after=None, page_size=1, timeout_seconds=2, publish_dispatch=True,
            ) is None
        assert policy.calls == 1
        with world.connect("ai_res_platform_api") as connection:
            dispatched, = connection.execute("""
                SELECT dispatch_id FROM platform.read_assigned_plan_worker_dispatch(%s,%s,%s,%s)
                WHERE worker_run_id=%s AND evaluation_id=%s AND grant_id=%s
            """, (child_parent, child.operation_id, f"operation-{child.operation_id}", child_workflow, child.id, gate, child_grant.id)).fetchone()
            assert connection.execute("""
                SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,25,1)
            """, (dispatched, child.operation_id, child_workflow, child.id, gate, child_grant.id, assignment.namespace,
                  f"worker-run-{child.id}", b"a" * 32)).fetchone() == (True,)
        return

    if native_fence:
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            native_dispatch = await prepare_worker_dispatch(
                uow.session, operation_assignment_id=child_parent, operation_id=child.operation_id,
                lease=scheduled, grant_id=child_grant.id,
            )

        def native_issue(workflow_run, grant_id, namespace=assignment.namespace):
            with world.connect("ai_res_platform_api") as connection:
                return connection.execute("""
                    SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,25,1)
                """, (native_dispatch.assignment_id, child.operation_id, workflow_run, child.id, gate, grant_id, namespace,
                      f"worker-run-{child.id}", b"g" * 32)).fetchone()

        assert native_issue(child_workflow, child_grant.id) == (False,)

    async def try_child_start(checks_for_start, *, issuance=None):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await start_worker_run(
                uow.session, scheduled, snapshot=snapshot, checks=checks_for_start,
                manager=manager_assessment, output_contracts=_OUTPUT, lifetime=timedelta(seconds=50),
                authority_expires_at=child_grant.expires_at, correlation_id=correlation, issuance=issuance,
            )

    if assignment is not None:
        with pytest.raises(ProblemError) as unbound:
            await try_child_start(checks)
        assert unbound.value.code is ErrorCode.ACCESS_DENIED

        class RevokeDuringPolicy(CoordinationPolicyFixture):
            async def decide_coordination(self, execution):
                verdict = await super().decide_coordination(execution)
                with world.connect() as connection:
                    connection.execute("""
                        UPDATE platform.operation_execution_assignments
                        SET allowed_actions=array_remove(allowed_actions,'manager.record_coordination_decision')
                        WHERE id=%s
                    """, (assignment.id,))
                return verdict

        async def scan(policy, org=ORG_A, project=PRJ_A, namespace=assignment.namespace, after=None, configured_limits=limits):
            return await admit_coordination_execution_page(
                factory, CoordinationAdmission(policy, configured_limits), org, project,
                namespace=namespace, after=after, page_size=1, timeout_seconds=2,
            )

        policy = CoordinationPolicyFixture()
        assert await scan(policy, ORG_B, PRJ_B) is None
        assert await scan(policy, namespace="foreign") is None
        assert await scan(policy, after=manager.id) is None
        expired_limits = replace(limits, max_request_age=timedelta(microseconds=1))
        assert await scan(policy, configured_limits=expired_limits) is None
        with pytest.raises(ProblemError) as stale:
            await bind_coordination_execution(factory, policy, candidate, expired_limits, timeout_seconds=1)
        assert stale.value.code is ErrorCode.ACCESS_DENIED and policy.calls == 0
        race = RevokeDuringPolicy()
        assert await scan(race) is None and race.calls == 1
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_executions").fetchone() == (0,)
            assert connection.execute("SELECT count(*) FROM agents.worker_coordination_policy_decisions").fetchone() == (0,)
            connection.execute("""
                UPDATE platform.operation_execution_assignments
                SET allowed_actions=allowed_actions || ARRAY['manager.record_coordination_decision'] WHERE id=%s
            """, (assignment.id,))
        if policy_case == "allow_signed_expired":
            expires = utc_now() + timedelta(seconds=3)
        assert await scan(policy) is None and await scan(policy) is None
        assert policy.calls == 1

    binding = await bind_coordination_execution(factory, CoordinationPolicyFixture(), candidate, limits, timeout_seconds=1)
    assert binding.envelope_fields() == {
        "runPurpose": run_purpose, "parentWorkerRunId": str(scope.worker_run_id), "coordinationRequestId": str(reference.request_id),
    }
    assert binding.child_worker_run_id == child.id
    assert await bind_coordination_execution(factory, CoordinationPolicyFixture(True), candidate, limits, timeout_seconds=1) == binding
    with world.connect() as connection:
        assert connection.execute("""
            SELECT child_worker_run_id,child_grant_id,child_evaluation_id,authorized_actions,policy_authority_id
            FROM agents.worker_coordination_executions
        """).fetchall() == [(child.id, child_grant.id, gate, ["worker_run.read_input"], policy_ref)]

    if native_fence:
        assert native_issue(assignment.workflow_run_id, child_grant.id) == (False,)
        assert native_issue(child_workflow, scope.grant_id) == (False,)
        assert native_issue(child_workflow, child_grant.id, "another-namespace") == (False,)
        assert native_issue(child_workflow, child_grant.id) == (True,)
        with world.connect() as connection:
            connection.execute("""
                UPDATE platform.operation_execution_assignments
                SET allowed_actions=array_remove(allowed_actions,'manager.record_coordination_decision')
                WHERE id=%s
            """, (assignment.id,))
        assert native_issue(child_workflow, child_grant.id) == (False,)
        with world.connect() as connection:
            connection.execute("""
                UPDATE platform.operation_execution_assignments
                SET allowed_actions=allowed_actions || ARRAY['manager.record_coordination_decision'] WHERE id=%s
            """, (assignment.id,))
        contracts = WorkerContracts.from_file(SCHEMA)
        proof = WorkerStartProof(native_dispatch.assignment_id, b"g" * 32)
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            with pytest.raises(ProblemError) as wrong_bound_purpose:
                await start_worker_run(
                    uow.session, scheduled, snapshot=snapshot, checks=checks, manager=manager_assessment, output_contracts=_OUTPUT,
                    lifetime=timedelta(seconds=50), authority_expires_at=child_grant.expires_at, correlation_id=correlation,
                    issuance=proof, worker_input=CoordinationWorkerInputForAdmission(native_dispatch, contracts, other_purpose),
                )
            assert wrong_bound_purpose.value.code is ErrorCode.ACCESS_DENIED

        async def fresh_facts(first):
            assert first.dispatch == native_dispatch
            return WorkerStartFacts(snapshot, checks, manager_assessment, child_grant.expires_at)

        async def fresh_facts_in_session(session, first):
            return await fresh_facts(first)

        async def registry():
            async with tenant_uow(api) as uow:
                return await load_model_registry(uow.session)

        authority, issuer, ttl = _signed_worker_input(api, create_session_factory(engine_for("ai_res_worker_platform_api")))
        admission = RegisteredQAInputAdmission(
            QAInputModelRoute(model_profile_id, 1, "INTERNAL", Egress.EXTERNAL, "b1", "COORDINATION_ANALYSIS", 10, 1),
            registry,
        )
        first_start = WorkerInputStart(
            factory, contracts, _OUTPUT, fresh_facts, lease_lifetime=timedelta(seconds=50),
            purposes=frozenset({WorkerStartPurpose(run_purpose)}), facts_in_session=fresh_facts_in_session,
        )
        input_delivery = WorkerInputDelivery(authority, contracts, coordination_admission=admission, first_start=first_start, timeout_seconds=2)
        read_request = _qa_input_request(native_dispatch)

        async def read_child():
            token = issuer.issue_bound(read_request, assignment_id=native_dispatch.assignment_id, ttl=ttl, task_token_digest=b"g" * 32)
            return await input_delivery.read(child.id, token, read_request.body, method="POST", path=read_request.path.encode(), query=b"")

        response = await read_child()
        assert response.envelope["runPurpose"] == run_purpose
        repeated = await read_child()
        assert response.envelope == repeated.envelope
        with world.connect() as connection, connection.transaction():
            connection.execute("SELECT id FROM operations.operations WHERE id=%s FOR NO KEY UPDATE", (scope.operation_id,))
            with pytest.raises(ProblemError) as locked_source:
                await asyncio.wait_for(read_child(), timeout=3)
            assert locked_source.value.code is ErrorCode.RESOURCE_NOT_FOUND

        with world.connect() as connection:
            assert connection.execute("""
                SELECT status,workflow_run_id FROM agents.worker_runs WHERE id=%s
            """, (child.id,)).fetchone() == ("RUNNING", str(child_workflow))
            envelope, = connection.execute("""
                SELECT worker_envelope FROM execution.worker_result_input_scopes WHERE worker_run_id=%s
            """, (child.id,)).fetchone()
            assert {key: envelope[key] for key in binding.envelope_fields()} == binding.envelope_fields()
            assert envelope["taskId"] == str(child_task_id) and envelope["contextPackageVersionId"] == str(child_context.version_id)
            budget_input = """
                SELECT envelope->>'runPurpose',valid_until FROM execution.read_assigned_worker_budget_input(%s,%s,%s,%s,%s,%s,%s,%s)
            """
            budget_args = (native_dispatch.assignment_id, child.operation_id, child.id, gate, child_grant.id, b"g" * 32, utc_now() + ttl)
            assert connection.execute(budget_input, ("PRIMARY", *budget_args)).fetchone() is None
            assert connection.execute(budget_input, (other_purpose, *budget_args)).fetchone() is None
            assert connection.execute(budget_input, (run_purpose, *budget_args)).fetchone() == (run_purpose, expires)
            connection.execute("""
                UPDATE platform.operation_execution_assignments
                SET allowed_actions=array_remove(allowed_actions,'manager.record_coordination_decision')
                WHERE id=%s
            """, (assignment.id,))
        with pytest.raises(ProblemError) as revoked_read:
            await read_child()
        assert revoked_read.value.code is ErrorCode.RESOURCE_NOT_FOUND
        with world.connect() as connection:
            assert connection.execute(budget_input, (run_purpose, *budget_args)).fetchone() is None
            connection.execute("""
                UPDATE platform.operation_execution_assignments
                SET allowed_actions=allowed_actions || ARRAY['manager.record_coordination_decision'] WHERE id=%s
            """, (assignment.id,))

    if policy_case == "allow_signed_expired":
        await asyncio.sleep(max(0, (expires - utc_now()).total_seconds()) + 0.05)
        with pytest.raises(ProblemError) as expired_start:
            await try_child_start(checks)
        assert expired_start.value.code is ErrorCode.ACCESS_DENIED
        with world.connect() as connection:
            assert connection.execute("""
                SELECT status,started_with_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s
            """, (child.id,)).fetchone() == ("WAITING_FOR_GATE", None)
            assert connection.execute("""
                SELECT count(*) FROM audit.outbox_events WHERE aggregate_id=%s AND event_type='worker_run.started'
            """, (child.id,)).fetchone() == (0,)
        return

    if assignment is not None and not native_fence:
        with world.connect() as connection:
            connection.execute("""
                UPDATE platform.operation_execution_assignments
                SET allowed_actions=array_remove(allowed_actions,'manager.record_coordination_decision')
                WHERE id=%s
            """, (assignment.id,))
        with pytest.raises(ProblemError) as revoked_start:
            await try_child_start(checks)
        assert revoked_start.value.code is ErrorCode.ACCESS_DENIED
        with world.connect() as connection:
            assert connection.execute("""
                SELECT started_with_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s
            """, (child.id,)).fetchone() == (None,)
            assert connection.execute("""
                SELECT count(*) FROM audit.outbox_events
                WHERE aggregate_id=%s AND event_type='worker_run.started'
            """, (child.id,)).fetchone() == (0,)
            connection.execute("""
                UPDATE platform.operation_execution_assignments
                SET allowed_actions=allowed_actions || ARRAY['manager.record_coordination_decision'] WHERE id=%s
            """, (assignment.id,))
        with pytest.raises(ProblemError, match="ACCESS_DENIED") as native_start:
            await try_child_start(checks, issuance=WorkerStartProof(uuid4(), bytes(32)))
        assert native_start.value.detail == "Current coordination execution authority required."

        with world.connect() as connection, connection.transaction():
            connection.execute("SELECT id FROM operations.operations WHERE id=%s FOR NO KEY UPDATE", (scope.operation_id,))
            with pytest.raises(ProblemError) as busy:
                await asyncio.wait_for(try_child_start(checks), timeout=3)
            assert busy.value.code is ErrorCode.STATE_TRANSITION_NOT_ALLOWED

        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            async with uow.session.begin_nested() as pending_change:
                tasks = TaskRepository(uow.session)
                source_task = await tasks.get_task(request.task_id)
                assert source_task is not None
                await tasks.update_task(source_task.id, source_task.row_version, title="Changed after coordination admission")
                with pytest.raises(ProblemError) as stale_source:
                    await start_worker_run(
                        uow.session, scheduled, snapshot=snapshot, checks=checks, manager=manager_assessment, output_contracts=_OUTPUT,
                        lifetime=timedelta(seconds=50), authority_expires_at=child_grant.expires_at, correlation_id=correlation,
                    )
                assert stale_source.value.code is ErrorCode.ACCESS_DENIED
                await pending_change.rollback()

    if signed and not native_fence:
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            stale_checks = tuple(replace(check, verdict=Verdict.FAIL) if check.code is CheckCode.GRANT else check for check in checks)
            with pytest.raises(ProblemError) as blocked:
                await start_worker_run(
                    uow.session, scheduled, snapshot=snapshot, checks=stale_checks, manager=manager_assessment, output_contracts=_OUTPUT,
                    lifetime=timedelta(seconds=50), authority_expires_at=child_grant.expires_at, correlation_id=correlation,
                )
            unchanged = await WorkerRunRepository(uow.session).get(child.id)
            assert blocked.value.code is ErrorCode.STATE_TRANSITION_NOT_ALLOWED, blocked.value.detail
            assert unchanged is not None and unchanged.started_with_readiness_evaluation_id is None

    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        runs = WorkerRunRepository(uow.session)
        queued = await runs.get(child.id)
        assert queued is not None
        if native_fence:
            assert queued.status == "RUNNING"
        elif signed:
            await start_worker_run(
                uow.session, scheduled, snapshot=snapshot, checks=checks, manager=manager_assessment, output_contracts=_OUTPUT,
                lifetime=timedelta(seconds=50), authority_expires_at=child_grant.expires_at, correlation_id=correlation,
            )
        else:
            await uow.session.execute(text("SELECT set_config('app.revalidated_worker_dispatch_lease',:lease,true)"), {"lease": str(child_lease)})
            await runs.start(queued, gate, spec("worker_run.started"))
        if not native_fence:
            starting = await runs.get(child.id)
            assert starting is not None
            await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))
        running = await runs.get(child.id)
        assert running is not None
        payload = valid_result(running, findings=[], resultStatus="PARTIAL" if policy_case == "allow_partial_result" else "COMPLETED",
                               summary="Internal result details.")
        result_id = await store_worker_result(uow.session, WorkerContracts.from_file(SCHEMA), running, payload)
        result_hash = await uow.session.scalar(text("SELECT encode(payload_hash,'hex') FROM agents.worker_results WHERE id=:id"), {"id": result_id})
        await runs.transition(running, "RESULT_SUBMITTED", spec("worker_run.result_submitted", data={
            "resultRef": str(result_id), "outputContractVersion": "1.1", "contentChecksum": result_hash,
        }), result_ref={"id": str(result_id)})
        for status, event_type in (("VALIDATING", "worker_run.validation_completed"), ("REVIEW_PENDING", "worker_run.review_requested")):
            current = await runs.get(child.id)
            assert current is not None
            await runs.transition(current, status, spec(event_type))

    with world.connect() as connection:
        assert connection.execute("""
            SELECT count(*) FROM audit.outbox_events WHERE event_type='worker.coordination.completed'
        """).fetchone() == (0,)
    with pytest.raises(ProblemError) as full_while_reviewing:
        await submit(proposal("Other requirement while review is pending."))
    assert full_while_reviewing.value.code is ErrorCode.ACCESS_DENIED
    if signed:
        with pytest.raises(ProblemError) as signed_full:
            await submit_signed(proposal("Protected request while review is pending."))
        assert signed_full.value.code is ErrorCode.RESOURCE_NOT_FOUND

    async def finish():
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            runs = WorkerRunRepository(uow.session)
            reviewing = await runs.get(child.id)
            assert reviewing is not None
            accepted_ref = uuid4() if policy_case == "allow_bad_result_ref" else result_id
            return await runs.transition(reviewing, "COMPLETED", spec(
                "worker_run.completed", actor_type="MANAGER", actor_id=author, from_status="REVIEW_PENDING", to_status="COMPLETED",
                data={"resultRef": str(accepted_ref)},
            ))

    if policy_case in {"allow_bad_result_ref", "allow_partial_result"}:
        if policy_case == "allow_bad_result_ref":
            with pytest.raises(IntegrityError, match="no matching completed execution"):
                await finish()
        else:
            await finish()
        with world.connect() as connection:
            expected_status = "REVIEW_PENDING" if policy_case == "allow_bad_result_ref" else "COMPLETED"
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", [child.id]).fetchone() == (expected_status,)
            assert connection.execute("""
                SELECT count(*) FROM audit.outbox_events WHERE event_type='worker.coordination.completed'
            """).fetchone() == (0,)
            assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='WORKER_COORDINATION_COMPLETED'").fetchone() == (0,)
        with pytest.raises(ProblemError) as still_full:
            await submit(proposal("Another question after an incomplete result."))
        assert still_full.value.code is ErrorCode.ACCESS_DENIED
        return

    with world.connect() as connection:
        connection.execute("ALTER TABLE audit.audit_events ADD CONSTRAINT fixture_no_completion_audit CHECK (action<>'WORKER_COORDINATION_COMPLETED')")
    try:
        with pytest.raises(IntegrityError, match="fixture_no_completion_audit"):
            await finish()
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", [child.id]).fetchone() == ("REVIEW_PENDING",)
            assert connection.execute("""
                SELECT count(*) FROM agents.worker_run_events WHERE worker_run_id=%s AND event_type='worker_run.completed'
            """, [child.id]).fetchone() == (0,)
    finally:
        with world.connect() as connection:
            connection.execute("ALTER TABLE audit.audit_events DROP CONSTRAINT fixture_no_completion_audit")

    with pytest.raises(ProblemError) as full_after_rollback:
        await submit(proposal("Other question after a rolled-back completion."))
    assert full_after_rollback.value.code is ErrorCode.ACCESS_DENIED

    finished = await finish()
    with world.connect() as connection:
        row_id, event_id, stream_id, sequence, envelope = connection.execute("""
            SELECT id,event_id,aggregate_id,aggregate_sequence,envelope FROM audit.outbox_events WHERE event_type='worker.coordination.completed'
        """).fetchone()
        assert sequence == 4
        assert event_id not in (stream_id, result_id, finished.event_id)
        assert envelope["causationid"] == str(finished.event_id)
        assert envelope["correlationid"] == str(correlation)
        assert envelope["data"] == {
            "projectId": str(PRJ_A), "coordinationRequestId": str(reference.request_id), "resultingWorkerRunId": str(child.id),
            "resultStatus": "COMPLETED", "aggregateVersion": 4,
        }
        assert connection.execute("""
            SELECT actor_id,correlation_id,details FROM audit.audit_events WHERE action='WORKER_COORDINATION_COMPLETED'
        """).fetchall() == [(author, correlation, {"resultingWorkerRunId": str(child.id), "workerResultId": str(result_id)})]
        assert connection.execute("SELECT status FROM audit.outbox_events WHERE id=%s", [row_id]).fetchone() == ("PENDING",)

    with pytest.raises(ProblemError) as repeated:
        await submit(proposal(request.purpose))
    assert repeated.value.code is ErrorCode.ACCESS_DENIED
    fresh = proposal("Other question after successful completion.")
    if signed:
        assert await submit_signed(fresh) == fresh.coordination_request_id
    else:
        assert (await submit(fresh)).request_id == fresh.coordination_request_id
    with pytest.raises(ProblemError) as full_again:
        await submit(proposal("Another question after the slot was filled."))
    assert full_again.value.code is ErrorCode.ACCESS_DENIED
    if signed:
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await record_policy_coordination_decision(uow.session, CoordinationPolicyObservation(handoff_manager, PolicyDecision(
                effect=Effect.DENY, reason_code="FIXTURE", policy_version="p1",
            )))
        concurrent = await asyncio.gather(
            submit(proposal("Backend competes for the last slot.")),
            submit_signed(proposal("Signed Notice competes for the last slot.")),
            return_exceptions=True,
        )
        failures = [result for result in concurrent if isinstance(result, ProblemError)]
        assert len(failures) == 1 and failures[0].code in {ErrorCode.ACCESS_DENIED, ErrorCode.RESOURCE_NOT_FOUND}
        assert sum(isinstance(result, (CoordinationRequestRef, UUID)) for result in concurrent) == 1
    outbox = OutboxRow(row_id, event_id, DOMAIN_DESTINATION, COORDINATION_REQUEST_KIND, stream_id, sequence,
                       "worker.coordination.completed", 1, envelope, 0)
    contract = EventContract.from_file(Path(__file__).resolve().parents[4] / "contracts/asyncapi/AI_RES_Domain_Events_AsyncAPI_v1.7.yaml")
    contract.check_row(outbox)
    with pytest.raises(delivery.PermanentDeliveryError) as wrong_causation:
        contract.check(envelope | {"causationid": envelope["id"]})
    assert wrong_causation.value.code == delivery.SCHEMA_REJECTED
    for org, project, error in (
        (ORG_A, PRJ_A, "does not match its completed execution"),
        (ORG_B, PRJ_B, "no matching completed execution"),
    ):
        with world.connect("ai_res_api") as connection, pytest.raises(IntegrityConstraintViolation, match=error), connection.transaction():
            connection.execute("SELECT set_config('app.organization_id',%s,true),set_config('app.project_id',%s,true)", (str(org), str(project)))
            connection.execute("""
                INSERT INTO audit.outbox_events (id,organization_id,project_id,event_id,destination,aggregate_type,
                    aggregate_id,aggregate_sequence,event_type,schema_version,envelope)
                VALUES (%s,%s,%s,%s,'fixture.forged',%s,%s,%s,%s,1,%s)
            """, (uuid4(), org, project, event_id, COORDINATION_REQUEST_KIND, stream_id, sequence, outbox.event_type, Jsonb(envelope)))


async def test_signed_manager_coordination_commands_bind_version_policy_and_workflow(world, engine_for, monkeypatch, tmp_path):  # noqa: F811
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import httpx

    from ai_res.api.platform_v2 import create_platform_v2_app
    from ai_res.application.coordination_routing import resolve_coordination_notice
    from ai_res.application.manager_coordination_control import CoordinationPolicyGrant, ManagerCoordinationControl
    from ai_res.application.platform_control import PlatformOperationControl
    from ai_res.llm import LLMLimits
    from ai_res.modules.iam.platform_credentials import PlatformAction, PlatformCredentialIssuer, PlatformRequest
    from ai_res.orchestration.contracts import workflow_id_for
    from ai_res.orchestration.manager_workflows import PlanCoordinationCall
    from ai_res.runtime.manager_activities import ManagerActivities, ManagerCoordinationConfig
    from ai_res.runtime.manager_coordination_reasoning import ManagerCoordinationModelRoute, ManagerCoordinationReasoning
    from ai_res.runtime.platform_control_client import ManagerHttpPlatform, PlatformControlClient
    from tests.integration.test_candidate_control_tls import certificates
    from tests.unit.test_manager_worker_review_reasoning import response as model_response

    from .conftest import seed_worker_definition_version
    from .test_worker_reviews import qa_context_for_test

    coordination_limits = CoordinationLimits(2, 2, timedelta(minutes=1), CoordinationBudget(timedelta(seconds=10), 100, Decimal("1.00"), "USD"))
    api, scope, proposal, _, submit, _ = await _signed_source(world, engine_for, coordination_limits, include_input_refs=True)
    await submit(proposal)
    pending = proposal.model_copy(update={
        "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()), "purpose": "A separate follow-up", "requested_at": utc_now(),
        "input_refs": (),
    })
    await submit(pending)
    read = PlatformAction.READ_COORDINATION_REQUEST
    decide = PlatformAction.RECORD_COORDINATION_DECISION
    read_event = PlatformAction.READ_COORDINATION_EVENT
    with world.connect() as connection:
        event_id, = connection.execute("""
            SELECT requested_event_id FROM agents.worker_coordination_requests WHERE id=%s
        """, [proposal.coordination_request_id]).fetchone()
        namespace, = connection.execute("""
            SELECT namespace FROM platform.operation_execution_assignments WHERE operation_id=%s
        """, [scope.operation_id]).fetchone()
        pending_event_id, = connection.execute("""
            SELECT requested_event_id FROM agents.worker_coordination_requests WHERE id=%s
        """, [pending.coordination_request_id]).fetchone()

    async def route_for(stored_event=event_id, *, org=ORG_A, project=PRJ_A, target_namespace=namespace):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(org, project)
            return await resolve_coordination_notice(
                uow.session, organization_id=org, project_id=project, namespace=target_namespace, event_id=stored_event,
            )

    assert await route_for() is None
    with world.connect() as connection:
        assignment, workflow_run = connection.execute("""
            UPDATE platform.operation_execution_assignments SET allowed_actions=allowed_actions || %s::text[]
            WHERE operation_id=%s RETURNING id,workflow_run_id
        """, ([read.value, decide.value, read_event.value], scope.operation_id)).fetchone()
    route = await route_for()
    assert route is not None and await route_for() == route
    assert route.reference.operation.operation_id == str(scope.operation_id)
    assert route.reference.assignment_id == str(assignment) and route.reference.workflow_run_id == str(workflow_run)
    assert route.reference.workflow_id == workflow_id_for(scope.operation_id)
    assert route.source_worker_run_id == scope.worker_run_id and route.request_id == proposal.coordination_request_id
    assert await route_for(uuid4()) is None
    assert await route_for(org=ORG_B, project=PRJ_B) is None
    assert await route_for(target_namespace="foreign") is None

    mode = "allow"
    calls = []
    authorized_dispositions = []
    candidate_id = None

    async def candidate(session, binding):
        return candidate_id

    class Policy:
        async def authorize(self, binding):
            calls.append(binding.action)
            if binding.decision is not None:
                authorized_dispositions.append(binding.decision.source_run_disposition)
            assert binding.classification == "INTERNAL" and binding.assignment_id == assignment
            assert binding.reference.scope == scope and binding.reference.request_id == binding.request.coordination_request_id
            if mode == "unavailable":
                raise ConnectionError
            if mode == "deny":
                return None
            if mode == "revoke":
                with world.connect() as connection:
                    connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=%s", (assignment,))
            if mode == "archive":
                with world.connect() as connection:
                    connection.execute(
                        "UPDATE requirements.requirements SET status='ARCHIVED',row_version=row_version+1 WHERE id=%s",
                        (proposal.input_refs[0].object_id,),
                    )
            return CoordinationPolicyGrant(
                binding, frozenset() if mode == "ref_denied" else frozenset(proposal.input_refs), utc_now() + timedelta(seconds=10),
                allow_unmodified_proposal=mode != "redaction_required",
            )

        async def revalidate(self, session, grant):
            if mode == "source_expires":
                await session.execute(text("""
                    SELECT pg_sleep(greatest(0,extract(epoch FROM deadline_at-clock_timestamp())) + 0.05)
                    FROM agents.worker_runs WHERE id=:run
                """), {"run": scope.worker_run_id})
            return mode != "acl_stale"

    key = Ed25519PrivateKey.generate()
    ttl = timedelta(seconds=25)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = PlatformCredentialIssuer(key, limits)
    verifier = PlatformCredentialVerifier([key.public_key()], limits)
    manager_control = ManagerCoordinationControl(create_session_factory(api), Policy(), timeout_seconds=2, candidate=candidate)
    controller = PlatformOperationControl(
        create_session_factory(engine_for("ai_res_platform_api")), failure_codes=frozenset(),
        coordination=manager_control,
    )
    app = create_platform_v2_app(controller, verifier, max_body_bytes=4096, body_timeout_seconds=2)
    base = {"workflowId": route.reference.workflow_id, "workflowRunId": route.reference.workflow_run_id,
            "sourceWorkerRunId": str(route.source_worker_run_id), "coordinationRequestId": str(route.request_id)}
    event_body = {"workflowId": base["workflowId"], "workflowRunId": base["workflowRunId"], "eventId": str(event_id)}

    def signed(action, body=base):
        command = PlatformRequest(action, scope.operation_id, canonical_json(body).encode())
        token = issuer.issue(command, assignment_id=assignment, ttl=ttl)
        return command.path, {"Authorization": f"Bearer {token}"}, command.body

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
        async def post(signed_request):
            path, headers, body = signed_request
            return await client.post(path, headers=headers, content=body)

        async def runtime_review(current_event, expected, outcome, rationale, *, handoff=False):
            ca, _, _ = certificates(tmp_path / str(current_event), hostname="platform.test")
            runtime = PlatformControlClient("https://platform.test", ca_file=ca, issuer=issuer, ttl=ttl, timeout_seconds=2)
            await runtime.aclose()
            runtime._client = client
            model = SimpleNamespace(model_profile_id=uuid4())
            gateway = AsyncMock()
            opinion = {"outcome": outcome, "rationale": rationale}
            if handoff:
                opinion["sourceRunDisposition"] = HandoffSourceDisposition.CANCEL_ON_SUCCESSOR_START.value
            gateway.chat.return_value = model_response(model, canonical_json(opinion))

            async def build(call, current):
                assert call.event_id == current_event and current.coordination_request_id == expected.coordination_request_id
                return ManagerCoordinationModelRoute(
                    model.model_profile_id, "coordination-fixture", "INTERNAL", LLMLimits(96, 2), 512, allow_handoff_approval=handoff,
                )

            config = ManagerCoordinationConfig(ManagerCoordinationReasoning(gateway), build, 4096)
            activities = ManagerActivities(ManagerHttpPlatform(runtime, None), None, coordination=config)
            call = PlanCoordinationCall(current_event, route.reference)
            if handoff:
                with pytest.raises(ApplicationError, match="platform temporarily unavailable"):
                    await activities.review_coordination_request(call)
                gateway.chat.assert_awaited_once()
                return None
            result = await activities.review_coordination_request(call)
            assert result.decision_id is not None and result.event_id == current_event
            assert (await activities.review_coordination_request(call)).decision_id is None
            gateway.chat.assert_awaited_once()
            return str(result.decision_id)

        assert (await post(signed(read, base | {"workflowRunId": str(uuid4())}))).status_code == 404
        assert (await post(signed(read, base | {"sourceWorkerRunId": str(uuid4())}))).status_code == 404
        assert calls == []

        assert (await post(signed(read_event, event_body | {"eventId": str(uuid4())}))).status_code == 404
        assert (await post(signed(read_event, event_body | {"workflowRunId": str(uuid4())}))).status_code == 404
        assert (await post(signed(read_event, event_body | {"sourceWorkerRunId": base["sourceWorkerRunId"]}))).status_code == 422
        mode = "acl_stale"
        assert (await post(signed(read_event, event_body))).status_code == 404
        mode = "redaction_required"
        signed_event = signed(read_event, event_body)
        event_response = await post(signed_event)
        assert event_response.status_code == 200 and event_response.headers["cache-control"] == "no-store"
        event_metadata = {
            "operationId": str(scope.operation_id), "eventId": str(event_id), "status": "PENDING",
            "sourceWorkerRunId": base["sourceWorkerRunId"], "coordinationRequestId": base["coordinationRequestId"],
        }
        assert event_response.json() == event_metadata
        assert (await post(signed_event)).status_code == 401
        calls.clear()

        # Pause after Platform authorization and hold the parent exclusively.
        # A blocked Backend resolver must leave the Operation lock available.
        mode = "deny"
        reached_backend, resume_backend = asyncio.Event(), asyncio.Event()
        execute = manager_control.execute

        async def pause_after_platform_resolution(*args):
            reached_backend.set()
            await resume_backend.wait()
            return await execute(*args)

        with monkeypatch.context() as patch:
            patch.setattr(manager_control, "execute", pause_after_platform_resolution)
            pending_read_task = asyncio.create_task(post(signed(read)))
            try:
                await asyncio.wait_for(reached_backend.wait(), timeout=2)
                async with tenant_uow(api) as cancellation, tenant_uow(api) as observer:
                    await cancellation.with_tenant(ORG_A, PRJ_A)
                    await observer.with_tenant(ORG_A, PRJ_A)
                    locked = await cancellation.session.scalar(text("""
                        SELECT id FROM platform.operation_execution_assignments WHERE id=:assignment FOR UPDATE
                    """), {"assignment": assignment})
                    assert locked == assignment
                    locker = await cancellation.session.scalar(text("SELECT pg_backend_pid()"))
                    resume_backend.set()
                    async with asyncio.timeout(2):
                        while not await observer.session.scalar(text("""
                            SELECT EXISTS (
                                SELECT 1 FROM pg_locks waiting WHERE NOT waiting.granted AND :locker=ANY(pg_blocking_pids(waiting.pid))
                            )
                        """), {"locker": locker}):
                            assert not pending_read_task.done(), "Signed coordination returned before the Backend lock probe."
                            await asyncio.sleep(0.01)
                    locked_operation = await cancellation.session.scalar(text("""
                        SELECT id FROM operations.operations WHERE id=:operation FOR NO KEY UPDATE NOWAIT
                    """), {"operation": scope.operation_id})
                    assert locked_operation == scope.operation_id
            finally:
                resume_backend.set()
                pending_read_result = await pending_read_task
        assert pending_read_result.status_code == 404 and calls == [read]

        mode = "deny"
        assert (await post(signed(read))).status_code == 404
        assert await route_for() == route
        mode = "ref_denied"
        assert (await post(signed(read))).status_code == 404
        mode = "redaction_required"
        assert (await post(signed(read))).status_code == 404
        mode = "acl_stale"
        assert (await post(signed(read))).status_code == 404
        mode = "archive"
        assert (await post(signed(read))).status_code == 404
        with world.connect() as connection:
            connection.execute(
                        "UPDATE requirements.requirements SET status='ACTIVE',row_version=row_version+1 WHERE id=%s",
                        (proposal.input_refs[0].object_id,),
                    )
        mode = "unavailable"
        assert (await post(signed(read))).status_code == 503
        mode = "allow"
        command = signed(read)
        response = await post(command)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert response.json()["proposal"]["coordinationRequestId"] == str(proposal.coordination_request_id)
        assert "idempotencyKey" not in response.json()["proposal"]
        assert (await post(command)).status_code == 401
        body = base | {"requestSha256": response.json()["requestSha256"], "outcome": "REJECT", "rationale": "Handled by the active Plan."}
        assert (await post(signed(decide, body | {"requestSha256": "f" * 64}))).status_code == 404
        disposition = {"sourceRunDisposition": "CANCEL_ON_SUCCESSOR_START"}
        assert (await post(signed(decide, body | disposition))).status_code == 422
        assert (await post(signed(decide, body | disposition | {"outcome": "APPROVE"}))).status_code == 422
        needs_candidate = await post(signed(decide, body | {"outcome": "APPROVE"}))
        assert needs_candidate.json()["code"] == ErrorCode.OPERATION_NOT_READY
        rejected_id = await runtime_review(event_id, proposal, body["outcome"], body["rationale"])
        decision = await post(signed(decide, body))
        assert decision.status_code == 200 and decision.json()["decisionId"] == rejected_id and decision.json()["outcome"] == "REJECT"
        assert (await post(signed(read_event, event_body))).json() == event_metadata | {"status": "RESOLVED"}
        assert (await post(signed(decide, body))).json() == decision.json()
        assert (await post(signed(decide, body | {"rationale": "Different content"}))).status_code == 409
        changed_outcome = await post(signed(decide, body | {"outcome": "APPROVE"}))
        assert changed_outcome.status_code == 409 and changed_outcome.json()["code"] == ErrorCode.STATE_TRANSITION_NOT_ALLOWED
        assert (await post(signed(read))).status_code == 404
        assert await route_for() is None
        handoff = proposal.model_copy(update={
            "request_type": CoordinationType.HANDOFF, "coordination_request_id": uuid4(),
            "idempotency_key": str(uuid4()), "requested_at": utc_now(),
        })
        await submit(handoff)
        handoff_refs = base | {"coordinationRequestId": str(handoff.coordination_request_id)}
        handoff_snapshot = await post(signed(read, handoff_refs))
        assert handoff_snapshot.status_code == 200
        handoff_body = handoff_refs | {"requestSha256": handoff_snapshot.json()["requestSha256"],
                                       "outcome": "APPROVE", "rationale": "Transfer the remaining work."}
        mode = "deny"
        assert (await post(signed(decide, handoff_body))).status_code == 404
        mode = "allow"
        assert (await post(signed(decide, handoff_body))).status_code == 422
        assert (await post(signed(decide, handoff_body | {"sourceRunDisposition": "KEEP_RUNNING"}))).status_code == 422
        signed_path, signed_headers, _ = signed(decide, handoff_body)
        changed_body = await client.post(signed_path, headers=signed_headers, content=canonical_json(handoff_body | disposition).encode())
        assert changed_body.status_code == 401
        unavailable_handoff = await post(signed(decide, handoff_body | disposition))
        assert unavailable_handoff.status_code == 409 and unavailable_handoff.json()["code"] == ErrorCode.OPERATION_NOT_READY
        with world.connect() as connection:
            handoff_event_id, = connection.execute("""
                SELECT requested_event_id FROM agents.worker_coordination_requests WHERE id=%s
            """, (handoff.coordination_request_id,)).fetchone()
        before_runtime = len(authorized_dispositions)
        await runtime_review(handoff_event_id, handoff, "APPROVE", handoff_body["rationale"], handoff=True)
        assert authorized_dispositions[before_runtime:] == [HandoffSourceDisposition.CANCEL_ON_SUCCESSOR_START]
        assert await route_for(handoff_event_id) is not None
        with world.connect() as connection:
            assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (scope.worker_run_id,)).fetchone() == ("RUNNING",)
            assert connection.execute("SELECT revoked_at FROM execution.worker_run_grants WHERE id=%s", (scope.grant_id,)).fetchone() == (None,)
            assert connection.execute(
                "SELECT count(*) FROM agents.worker_coordination_manager_decisions WHERE request_id=%s", (handoff.coordination_request_id,),
            ).fetchone() == (0,)
        assert (await post(signed(decide, handoff_body | {"outcome": "REJECT"}))).status_code == 200

        positive = proposal.model_copy(update={
            "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()), "purpose": "A distinct consultation", "requested_at": utc_now(),
        })
        await submit(positive)
        with world.connect() as connection:
            candidate_definition = seed_worker_definition_version(connection, role=proposal.target_capability)
            wrong_schema_definition = seed_worker_definition_version(
                connection, version="different-coordination-output", role=proposal.target_capability, output_schema_version="2",
            )
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            task = await TaskRepository(uow.session).create_task(
                NewTask(ORG_A, PRJ_A, scope.operation_id, proposal.epic_id, "ANALYSIS", "Prepared consultation", "READY", "MANAGER"),
            )
            proposed_task = await TaskRepository(uow.session).create_task(
                NewTask(ORG_A, PRJ_A, scope.operation_id, proposal.epic_id, "ANALYSIS", "Proposed consultation", "PROPOSED", "MANAGER"),
            )
            other_operation, _ = await OperationRepository(uow.session).create(new_operation(), spec())
            other_task = await TaskRepository(uow.session).create_task(
                NewTask(ORG_A, PRJ_A, other_operation.id, proposal.epic_id, "ANALYSIS", "Other consultation", "READY", "MANAGER"),
            )
            runs = WorkerRunRepository(uow.session)
            source = await runs.get(scope.worker_run_id)
            assert source is not None
            contexts = ContextRepository(uow.session)
            source_context = await contexts.load(ORG_A, PRJ_A, source.context_package_version_id)
            author = await uow.session.scalar(text("SELECT created_by FROM context.context_packages WHERE id=:id"),
                                              {"id": source_context.package_id})
            candidate_context = await contexts.save(source_context.manifest, author, package_id=None, expected_version=None)
            unrelated_context_id, _ = await qa_context_for_test(world, uow.session, number=12)
            legacy_package_id, legacy_context_id = uuid4(), uuid4()
            legacy = {"package": legacy_package_id, "version": legacy_context_id, "source": candidate_context.version_id, "item": uuid4()}
            await uow.session.execute(text("""
                INSERT INTO context.context_packages (id,organization_id,project_id,name,current_version_id,last_version_number,created_by)
                SELECT :package,organization_id,project_id,'Legacy consultation context',:version,1,created_by
                FROM context.context_package_versions WHERE id=:source
            """), legacy)
            await uow.session.execute(text("""
                INSERT INTO context.context_package_versions (id,organization_id,project_id,context_package_id,version_number,
                    item_count,content_digest,created_by)
                SELECT :version,organization_id,project_id,:package,1,item_count,content_digest,created_by
                FROM context.context_package_versions WHERE id=:source
            """), legacy)
            await uow.session.execute(text("""
                INSERT INTO context.context_package_items (id,organization_id,project_id,context_package_version_id,item_kind,
                    requirement_version_id,inclusion_role)
                SELECT :item,organization_id,project_id,:version,item_kind,requirement_version_id,inclusion_role
                FROM context.context_package_items WHERE context_package_version_id=:source
            """), legacy)
            prepared_ids = []
            for candidate_operation, candidate_task, definition, context_id, attempt in (
                (scope.operation_id, task.id, candidate_definition, candidate_context.version_id, 1),
                (scope.operation_id, task.id, wrong_schema_definition, candidate_context.version_id, 2),
                (scope.operation_id, proposed_task.id, candidate_definition, candidate_context.version_id, 1),
                (other_operation.id, other_task.id, candidate_definition, candidate_context.version_id, 1),
                (scope.operation_id, task.id, candidate_definition, unrelated_context_id, 3),
                (scope.operation_id, task.id, candidate_definition, legacy_context_id, 4),
            ):
                child, _ = await runs.create(NewWorkerRun(
                    ORG_A, PRJ_A, candidate_operation, candidate_task, definition, context_id, "1.1", "1.1",
                    attempt_number=attempt,
                ), spec("worker_run.created"))
                await runs.transition(child, "PREPARING", spec("worker_run.preparation_started"))
                preparing = await runs.get(child.id)
                assert preparing is not None
                await runs.transition(preparing, "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_requested"))
                prepared_ids.append(child.id)
            good_id, wrong_schema_id, proposed_task_candidate_id, other_operation_candidate_id, unrelated_candidate_id, legacy_candidate_id = prepared_ids

        positive_base = base | {"coordinationRequestId": str(positive.coordination_request_id)}
        pending_positive = await post(signed(read, positive_base))
        assert pending_positive.status_code == 200
        approval = positive_base | {"requestSha256": pending_positive.json()["requestSha256"], "outcome": "APPROVE", "rationale": "Reviewed."}
        for invalid_candidate_id in (wrong_schema_id, proposed_task_candidate_id, other_operation_candidate_id, unrelated_candidate_id):
            candidate_id = invalid_candidate_id
            assert (await post(signed(decide, approval))).json()["code"] == ErrorCode.OPERATION_NOT_READY
        with world.connect() as connection:
            assert connection.execute("""
                SELECT count(*) FROM agents.worker_coordination_manager_decisions WHERE request_id=%s
            """, [positive.coordination_request_id]).fetchone() == (0,)
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            operations = OperationRepository(uow.session)
            queued = await operations.transition(other_operation, "QUEUED", spec("operation.queued"))
            current_operation = await operations.get(other_operation.id)
            assert current_operation is not None and current_operation.row_version == queued.row_version
            await operations.transition(current_operation, "RUNNING", spec("operation.started"))
        candidate_id = other_operation_candidate_id
        async with tenant_uow(api) as competing:
            await competing.with_tenant(ORG_A, PRJ_A)
            assert await OperationRepository(competing.session).get(other_operation.id, lock=True) is not None
            busy = await post(signed(decide, approval))
            assert busy.json()["code"] == ErrorCode.OPERATION_NOT_READY
        candidate_id = good_id
        with world.connect() as connection:
            positive_event_id, = connection.execute("""
                SELECT requested_event_id FROM agents.worker_coordination_requests WHERE id=%s
            """, [positive.coordination_request_id]).fetchone()
        approved_id = await runtime_review(positive_event_id, positive, approval["outcome"], approval["rationale"])
        approved = await post(signed(decide, approval))
        assert approved.status_code == 200 and approved.json()["decisionId"] == approved_id and approved.json()["outcome"] == "APPROVE"
        candidate_id = None
        assert (await post(signed(decide, approval))).json() == approved.json()

        pending_base = base | {"coordinationRequestId": str(pending.coordination_request_id)}
        pending_read = await post(signed(read, pending_base))
        assert pending_read.status_code == 200
        pending_route = await route_for(pending_event_id)
        assert pending_route is not None
        ca, _, _ = certificates(tmp_path / "manager-client", hostname="platform.test")
        runtime_client = PlatformControlClient("https://platform.test", ca_file=ca, issuer=issuer, ttl=ttl, timeout_seconds=2)
        await runtime_client.aclose()
        runtime_client._client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test")
        try:
            runtime_proposal = await runtime_client.read_coordination_request(
                pending_route.reference, pending_route.source_worker_run_id, pending_route.request_id,
            )
            runtime_event = await runtime_client.read_coordination_event(pending_route.reference, pending_event_id)
            assert (runtime_event.event_id, runtime_event.source_run_id, runtime_event.request_id, runtime_event.resolved) == (
                pending_event_id, pending_route.source_worker_run_id, pending_route.request_id, False,
            )
        finally:
            await runtime_client.aclose()
        assert runtime_proposal.proposal == pending_read.json()["proposal"]
        assert runtime_proposal.request_sha256 == pending_read.json()["requestSha256"]
        pending_decision = body | pending_base | {"requestSha256": pending_read.json()["requestSha256"]}
        candidate_id = legacy_candidate_id
        no_manifest = await post(signed(decide, pending_decision | {"outcome": "APPROVE"}))
        assert no_manifest.json()["code"] == ErrorCode.OPERATION_NOT_READY
        assert await route_for(pending_event_id) is not None

        # Simulate a historical or repaired row for which metadata and the
        # stored hash survived, but the immutable proposal body did not.
        inconsistent_id, inconsistent_key = uuid4(), str(uuid4())
        with world.connect() as connection:
            persisted_hash, = connection.execute("""
                INSERT INTO agents.worker_coordination_requests (
                    organization_id,project_id,source_worker_run_id,id,task_id,epic_id,source_grant_id,
                    request_type,request_payload,request_hash,idempotency_key,requested_at,received_at,correlation_id
                )
                SELECT organization_id,project_id,source_worker_run_id,%s,task_id,epic_id,source_grant_id,
                    request_type,request_payload || jsonb_build_object(
                        'coordinationRequestId',%s::text,'idempotencyKey',%s::text,'purpose','A different stored purpose'
                    ),request_hash,%s,requested_at,received_at,correlation_id
                FROM agents.worker_coordination_requests WHERE id=%s
                RETURNING request_hash
            """, (inconsistent_id, inconsistent_id, inconsistent_key, inconsistent_key, pending.coordination_request_id)).fetchone()
        inconsistent = pending_base | {"coordinationRequestId": str(inconsistent_id)}
        policy_calls = len(calls)
        assert (await post(signed(read, inconsistent))).status_code == 404
        refused = await post(signed(decide, pending_decision | inconsistent | {"requestSha256": bytes(persisted_hash).hex()}))
        assert refused.status_code == 404 and len(calls) == policy_calls

        with world.connect() as connection:
            original_deadline, = connection.execute("SELECT deadline_at FROM agents.worker_runs WHERE id=%s", (scope.worker_run_id,)).fetchone()
            connection.execute("""
                UPDATE agents.worker_runs SET deadline_at=clock_timestamp()+interval '1 second',row_version=row_version+1 WHERE id=%s
            """, (scope.worker_run_id,))
        mode = "source_expires"
        assert (await post(signed(read_event, event_body | {"eventId": str(pending_event_id)}))).status_code == 404
        assert calls[-1] == read_event
        with world.connect() as connection:
            connection.execute("UPDATE agents.worker_runs SET deadline_at=%s,row_version=row_version+1 WHERE id=%s",
                               (original_deadline, scope.worker_run_id))

        mode = "revoke"
        assert (await post(signed(decide, pending_decision))).status_code == 404
        assert await route_for(pending_event_id) is None
    with world.connect() as connection:
        assert set(connection.execute("SELECT request_id FROM agents.worker_coordination_manager_decisions").fetchall()) == {
            (proposal.coordination_request_id,), (handoff.coordination_request_id,), (positive.coordination_request_id,),
        }
        assert connection.execute("SELECT count(*) FROM agents.worker_coordination_policy_decisions").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM agents.worker_coordination_executions").fetchone() == (0,)


async def test_plan_coordination_notice_requires_exact_event_and_retries_ambiguous_reply(world, engine_for):  # noqa: F811
    from types import SimpleNamespace

    import httpx
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from temporalio.converter import DataConverter

    from ai_res.api.platform_auth_control import register_native_auth_control
    from ai_res.api.platform_v2 import create_platform_v2_app
    from ai_res.application.native_auth_control import NativeAuthControl
    from ai_res.application.plan_coordination_notice import deliver_coordination_notice_page, publish_plan_coordination_notice
    from ai_res.application.platform_control import PlatformOperationControl
    from ai_res.modules.iam.platform_credentials import (
        AuthControlAction,
        AuthControlCredentialIssuer,
        AuthControlRequest,
        PlatformCredentialLimits,
        PlatformCredentialVerifier,
    )
    from ai_res.orchestration.client import AssignedPlanCoordinationNotifier

    limits = CoordinationLimits(2, 2, timedelta(minutes=1), CoordinationBudget(timedelta(seconds=10), 100, Decimal("1.00"), "USD"))
    api, scope, proposal, _, submit, _ = await _signed_source(world, engine_for, limits)
    await submit(proposal)
    with world.connect() as connection:
        event, = connection.execute("""
            SELECT requested_event_id FROM agents.worker_coordination_requests WHERE id=%s
        """, (proposal.coordination_request_id,)).fetchone()
        assignment, run, namespace = connection.execute("""
            UPDATE platform.operation_execution_assignments SET allowed_actions=allowed_actions ||
                ARRAY['manager.read_coordination_request','manager.record_coordination_decision']::text[]
            WHERE operation_id=%s RETURNING id,workflow_run_id,namespace
        """, (scope.operation_id,)).fetchone()
    platform = create_session_factory(engine_for("ai_res_platform_api"))
    ttl = timedelta(seconds=20)
    credential_limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    key = Ed25519PrivateKey.generate()
    verifier = PlatformCredentialVerifier([], credential_limits, auth_control_keys=[key.public_key()])
    issuer = AuthControlCredentialIssuer(key, credential_limits)
    audit = PlatformOperationControl(platform, failure_codes=frozenset())
    app = create_platform_v2_app(audit, verifier, max_body_bytes=4096, body_timeout_seconds=2)
    register_native_auth_control(app, NativeAuthControl(platform, audit), audit, verifier, max_bytes=4096, timeout_seconds=2)
    data = {"eventId": str(event), "operationId": str(scope.operation_id), "workflowRunId": str(run), "namespace": namespace}
    sent = []

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
        def signed(payload):
            command = AuthControlRequest(AuthControlAction.AUTHORIZE_PLAN_COORDINATION_NOTICE, canonical_json(payload).encode())
            return command, {"Authorization": f"Bearer {issuer.issue(command, ttl=ttl)}"}

        async def post(request):
            command, headers = request
            return await client.post(command.path, content=command.body, headers=headers)

        class TemporalService:
            async def signal_workflow_execution(self, request, *, timeout):
                assert request.namespace == namespace and request.signal_name == "notify_worker_coordination_v1"
                assert request.workflow_execution.workflow_id == f"operation-{scope.operation_id}"
                assert request.workflow_execution.run_id == str(run)
                assert request.request_id == str(event) and timeout == timedelta(seconds=2)
                assert await DataConverter.default.decode(request.input.payloads) == [{"event_id": str(event)}]
                sent.append((scope.operation_id, run, event))
                assert (await post(signed(data))).status_code == 204
                if len(sent) == 1:
                    raise TimeoutError("Simulated response loss after native authorization")

        factory = create_session_factory(api)
        notifier = AssignedPlanCoordinationNotifier(
            SimpleNamespace(namespace=namespace, data_converter=DataConverter.default, workflow_service=TemporalService()),
            deadline=timedelta(seconds=2),
        )

        async def publish(*, organization=ORG_A, project=PRJ_A, notification=event):
            return await publish_plan_coordination_notice(factory, notifier, organization_id=organization, project_id=project, event_id=notification)

        for bad in ({"eventId": str(uuid4())}, {"operationId": str(uuid4())}, {"workflowRunId": str(uuid4())}, {"namespace": "other"}):
            assert (await post(signed(data | bad))).status_code == 403
        assert (await post(signed(data | {"proposal": {}}))).status_code == 422
        assert not await publish(organization=ORG_B, project=PRJ_B)
        assert not await publish(notification=uuid4())
        async def scan(org=ORG_A, project=PRJ_A, after=None):
            return await deliver_coordination_notice_page(factory, notifier, org, project, after=after, page_size=1)

        assert await scan() is None and sent == []
        with world.connect() as connection:
            connection.execute("""
                UPDATE platform.operation_execution_assignments SET allowed_actions=allowed_actions || ARRAY['manager.read_coordination_event']
                WHERE id=%s
            """, (assignment,))
        assert await scan(ORG_B, PRJ_B) is None and await scan(after=event) is None and sent == []
        assert await scan() is None
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM platform.plan_coordination_deliveries").fetchone() == (0,)
        assert await scan() is None and await scan() is None and await publish()
        assert sent == [(scope.operation_id, run, event)] * 2
        request = signed(data)
        assert (await post(request)).status_code == 204
        assert (await post(request)).status_code == 401
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            with pytest.raises(IntegrityError, match="exact source event and target Run"):
                async with uow.session.begin_nested():
                    await uow.session.execute(text("""
                        INSERT INTO platform.plan_coordination_deliveries(organization_id,project_id,event_id,assignment_id,workflow_run_id)
                        VALUES (:org,:project,:event,:assignment,:run)
                    """), {"org": ORG_A, "project": PRJ_A, "event": event, "assignment": assignment, "run": uuid4()})
        with world.connect() as connection:
            assert connection.execute("""
                SELECT event_id,assignment_id,workflow_run_id FROM platform.plan_coordination_deliveries
            """).fetchall() == [(event, assignment, run)]
            connection.execute("UPDATE platform.operation_execution_assignments SET revoked_at=clock_timestamp() WHERE id=%s", (assignment,))
        assert (await post(signed(data))).status_code == 403
        assert not await publish()
