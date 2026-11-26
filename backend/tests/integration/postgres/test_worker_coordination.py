"""Worker coordination storage under real tenant, Backend and Worker roles."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags, use_span
from psycopg.errors import InsufficientPrivilege, IntegrityConstraintViolation
from psycopg.types.json import Jsonb
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from ai_res.application.worker_budget import PostgresWorkerBudgetLedger, WorkerBudgetScope
from ai_res.application.worker_coordination import (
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
from ai_res.application.worker_dispatch import WorkerGrantScope, authorize_worker_grant, record_worker_grant
from ai_res.application.worker_input_authority import WorkerInputAuthority
from ai_res.application.worker_input_policy import WorkerInputPolicy, worker_context_resources
from ai_res.application.worker_notice_submission import WorkerNoticeSubmission
from ai_res.db.cas import canonical_json
from ai_res.db.session import create_session_factory
from ai_res.llm.budget import Budget
from ai_res.modules.context.manifest import ContextManifest
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.context.types import ContextItemKind, ContextRef, ResolvedRef
from ai_res.modules.events import delivery
from ai_res.modules.events.contract import EventContract
from ai_res.modules.events.envelope import COORDINATION_REQUEST_KIND, DOMAIN_DESTINATION
from ai_res.modules.events.outbox_repository import OutboxRepository, OutboxRow
from ai_res.modules.iam.platform_credentials import (
    PlatformCredentialLimits,
    PlatformCredentialVerifier,
    WorkerPlatformAction,
    WorkerPlatformCredentialIssuer,
    WorkerPlatformRequest,
)
from ai_res.modules.idempotency.service import IdempotencyKeyRing
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.readiness.repository import NewCheck
from ai_res.modules.requirements.version_metadata import RequirementVersionMetadataReader
from ai_res.modules.tasks.repository import NewEpic, NewTask, TaskRepository
from ai_res.modules.worker_coordination.admission import CoordinationBudget, CoordinationLimits
from ai_res.modules.worker_coordination.contracts import CoordinationType, EvidenceRef, WorkerCoordinationRequest
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import Effect, PolicyDecision
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import WorkerContracts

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
from .test_worker_result_input_scope import _scenario
from .test_worker_result_service import _OUTPUT, _OUTPUT_REF, SCHEMA, store_worker_result, valid_result

pytestmark = pytest.mark.postgres


@pytest.fixture
async def running_source(engine_for, world):  # noqa: F811
    return await _running_source(engine_for, world)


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


async def _signed_source(world, engine_for, coordination_limits, *, include_input_refs=False):  # noqa: F811
    api = engine_for("ai_res_api")
    factory = create_session_factory(api)
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    action = WorkerPlatformAction.STORE_NOTICE
    dispatch, lease, digest, envelope = await _scenario(world, factory, additional_actions=(action,))
    scope = CoordinationRunScope(ORG_A, PRJ_A, dispatch.operation_id, dispatch.worker_run_id, dispatch.run_grant_id)
    contracts = WorkerContracts.from_file(SCHEMA)
    await _admit_notice_run(factory, dispatch, lease, digest, contracts, envelope)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        runs = WorkerRunRepository(uow.session)
        starting = await runs.get(scope.worker_run_id)
        assert starting is not None
        await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))
    await PostgresWorkerBudgetLedger(factory, WorkerBudgetScope(
        ORG_A, PRJ_A, scope.operation_id, scope.worker_run_id, scope.grant_id, "b1",
    )).establish(Budget(max_total_tokens=90, max_cost=Decimal("0.90"), currency="USD"))
    payload = _coordination_proposal(envelope)
    if not include_input_refs:
        payload["inputRefs"] = []
    request = WorkerCoordinationRequest.model_validate(payload)
    ttl = timedelta(seconds=25)
    key = Ed25519PrivateKey.generate()
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = WorkerPlatformCredentialIssuer(key, limits)
    authority = WorkerInputAuthority(worker, PlatformCredentialVerifier([], limits, worker_keys=[key.public_key()]),
                                     WorkerInputPolicy(factory, policy_version="p1"), policy_timeout_seconds=1)
    writer = WorkerNoticeSubmission(worker, authority, contracts, IdempotencyKeyRing("active", {"active": b"k" * 32}),
                                    coordination_limits=coordination_limits)

    async def submit_signed(proposal):
        notice_id = uuid4()
        body = canonical_json({
            "assignmentId": str(dispatch.assignment_id), "operationId": str(dispatch.operation_id),
            "readinessEvaluationId": str(dispatch.readiness_evaluation_id), "runGrantId": str(dispatch.run_grant_id),
            "idempotencyKey": str(uuid4()), "notice": {
                "contractVersion": "1.1", "workerRunId": str(scope.worker_run_id), "noticeId": str(notice_id),
                "noticeType": "CONSULTATION_REQUEST", "severity": "LOW", "message": "Request a focused review",
                "evidenceRefs": [], "createdAt": utc_now().isoformat(),
                "coordinationRequest": proposal.model_dump(mode="json", by_alias=True, exclude_none=True),
            },
        }).encode()
        command = WorkerPlatformRequest(action, scope.worker_run_id, body)
        token = issuer.issue_bound(command, assignment_id=dispatch.assignment_id, ttl=ttl, task_token_digest=digest)
        authorized = await authority.authorize_notice(scope.worker_run_id, token, body, method="POST", path=command.path.encode(), query=b"")
        assert await writer.execute(authorized, body, received_at=utc_now()) == notice_id
        return proposal.coordination_request_id

    return api, scope, request, UUID(envelope["correlationId"]), submit_signed


@pytest.mark.parametrize("policy_case", [
    "allow", "allow_signed", "allow_bad_result_ref", "allow_partial_result", "archive_after_policy", "deny", "allow_before_concurrent_deny",
])
async def test_prepared_coordination_binds_exact_policy_scope_and_canonical_run_refs(world, engine_for, policy_case):  # noqa: F811
    limits = CoordinationLimits(2, 2, timedelta(minutes=1), CoordinationBudget(timedelta(minutes=3), 100, Decimal("1.00"), "USD"))
    signed = policy_case == "allow_signed"
    if signed:
        api, scope, request, correlation, submit_signed = await _signed_source(world, engine_for, limits)
    else:
        api, scope, request, correlation = await _running_source(engine_for, world)
    factory = create_session_factory(api)
    deadline = utc_now() + timedelta(minutes=2)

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
            operations = OperationRepository(uow.session)
            operation, _ = await operations.create(new_operation(), spec())
            await operations.transition(operation, "QUEUED", spec("operation.queued"))
            queued = await operations.get(operation.id)
            assert queued is not None
            await operations.transition(queued, "RUNNING", spec("operation.started"))
            task = await TaskRepository(uow.session).create_task(
                NewTask(ORG_A, PRJ_A, operation.id, request.epic_id, "ANALYSIS", "Consultation fixture", "READY", "MANAGER"),
            )
            child_operation_id, child_task_id = operation.id, task.id
        child, _ = await runs.create(NewWorkerRun(
            ORG_A, PRJ_A, child_operation_id, child_task_id, WDV, child_context.version_id, "1.1", "1.1", attempt_number=2,
        ), spec("worker_run.created"))
        await runs.transition(child, "PREPARING", spec("worker_run.preparation_started"), deadline_at=deadline)
        preparing = await runs.get(child.id)
        assert preparing is not None
        await runs.transition(preparing, "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_requested"))
        waiting = await runs.get(child.id)
        assert waiting is not None
        manager = await record_manager_coordination_decision(
            uow.session, reference, authenticated_manager_id=author, outcome=ManagerCoordinationOutcome.APPROVE,
            rationale="Examining the interface needs a distinct consultation.", approved_child_run_id=child.id,
        )

    class GrantPolicyFixture:
        async def decide(self, request):
            assert request.action == "worker_run.issue_grant" and request.resource_id == str(child.id)
            return PolicyDecision(effect=Effect.ALLOW, reason_code="FIXTURE", policy_version="p1")

    approved_grant = await authorize_worker_grant(GrantPolicyFixture(), waiting, WorkerGrantScope.model_validate({
        "actions": ["worker_run.read_input"], "resources": worker_context_resources(child_context), "tools": [], "modelProfileId": str(uuid4()),
        "classification": "INTERNAL", "egressPolicy": "fixture", "budgetProfileVersion": "b1",
    }), expires_at=utc_now() + timedelta(seconds=50), timeout_seconds=1)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        child_grant = await record_worker_grant(uow.session, approved_grant, correlation_id=correlation)
    await PostgresWorkerBudgetLedger(create_session_factory(api), WorkerBudgetScope(
        ORG_A, PRJ_A, child.operation_id, child.id, child_grant.id, "b1",
    )).establish(Budget(max_total_tokens=50, max_cost=Decimal("0.50"), currency="USD"))
    output_hash = _OUTPUT.fingerprint(_OUTPUT_REF)
    assert output_hash is not None
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        gate = await seed_dispatch_evidence(
            uow.session, replace(evaluation(child.id), output_contract_version="1.1", grant_snapshot_ref=child_grant.snapshot_ref(),
                                 context_package_version_id=child_context.version_id),
            [NewCheck("TASK_ACTIVE", "PASS", "INFO")], expires_at=child_grant.expires_at, output_hash=output_hash,
        )
        await WorkerRunRepository(uow.session).transition(waiting, "WAITING_FOR_GATE", spec("worker_run.gate_evaluation_completed"),
                                                          latest_readiness_evaluation_id=gate)
    candidate = CoordinationExecutionCandidate(manager, gate, child_grant.id)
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
                "expires": expires, "version": "p1",
            } | overrides
            await uow.session.execute(text("""
                INSERT INTO agents.worker_coordination_policy_decisions(
                    organization_id,project_id,source_worker_run_id,request_id,id,manager_decision_id,manager_outcome,effect,policy_version,reason_code
                ) VALUES (:org,:project,:run,:request,:decision,:manager,'APPROVE','ALLOW',:version,'TEST')
            """), params)
            await uow.session.execute(text("""
                INSERT INTO agents.worker_coordination_executions (
                    organization_id,project_id,parent_worker_run_id,coordination_request_id,run_purpose,child_worker_run_id,child_evaluation_id,
                    child_lease_id,child_grant_id,child_grant_scope_hash,manager_decision_id,policy_decision_id,policy_authority_id,
                    authorized_actions,authorized_resources,policy_expires_at
                ) VALUES (:org,:project,:run,:request,'CONSULTATION',:child,:evaluation,:lease,:grant_id,:scope_hash,:manager,:decision,:authority,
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
    binding = await bind_coordination_execution(factory, CoordinationPolicyFixture(), candidate, limits, timeout_seconds=1)
    assert binding.envelope_fields() == {
        "runPurpose": "CONSULTATION", "parentWorkerRunId": str(scope.worker_run_id), "coordinationRequestId": str(reference.request_id),
    }
    assert binding.child_worker_run_id == child.id
    assert await bind_coordination_execution(factory, CoordinationPolicyFixture(True), candidate, limits, timeout_seconds=1) == binding
    with world.connect() as connection:
        assert connection.execute("""
            SELECT child_worker_run_id,child_grant_id,child_evaluation_id,authorized_actions,policy_authority_id
            FROM agents.worker_coordination_executions
        """).fetchall() == [(child.id, child_grant.id, gate, ["worker_run.read_input"], policy_ref)]

    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        runs = WorkerRunRepository(uow.session)
        queued = await runs.get(child.id)
        assert queued is not None
        await uow.session.execute(text("SELECT set_config('app.revalidated_worker_dispatch_lease',:lease,true)"), {"lease": str(child_lease)})
        await runs.start(queued, gate, spec("worker_run.started"))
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
    import httpx

    from ai_res.api.platform_v2 import create_platform_v2_app
    from ai_res.application.coordination_routing import resolve_coordination_notice
    from ai_res.application.manager_coordination_control import CoordinationPolicyGrant, ManagerCoordinationControl
    from ai_res.application.platform_control import PlatformOperationControl
    from ai_res.modules.iam.platform_credentials import PlatformAction, PlatformCredentialIssuer, PlatformRequest
    from ai_res.orchestration.contracts import workflow_id_for
    from ai_res.runtime.platform_control_client import PlatformControlClient
    from tests.integration.test_candidate_control_tls import certificates

    from .conftest import seed_worker_definition_version
    from .test_worker_reviews import qa_context_for_test

    coordination_limits = CoordinationLimits(2, 2, timedelta(minutes=1), CoordinationBudget(timedelta(seconds=10), 100, Decimal("1.00"), "USD"))
    api, scope, proposal, _, submit = await _signed_source(world, engine_for, coordination_limits, include_input_refs=True)
    await submit(proposal)
    pending = proposal.model_copy(update={
        "coordination_request_id": uuid4(), "idempotency_key": str(uuid4()), "purpose": "A separate follow-up", "requested_at": utc_now(),
        "input_refs": (),
    })
    await submit(pending)
    read = PlatformAction.READ_COORDINATION_REQUEST
    decide = PlatformAction.RECORD_COORDINATION_DECISION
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
        """, ([read.value, decide.value], scope.operation_id)).fetchone()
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
    candidate_id = None

    async def candidate(session, binding):
        return candidate_id

    class Policy:
        async def authorize(self, binding):
            calls.append(binding.action)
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
            return mode != "acl_stale"

    key = Ed25519PrivateKey.generate()
    ttl = timedelta(seconds=25)
    limits = PlatformCredentialLimits(ttl, timedelta(0), 4096, 2048)
    issuer = PlatformCredentialIssuer(key, limits)
    verifier = PlatformCredentialVerifier([key.public_key()], limits)
    manager_control = ManagerCoordinationControl(create_session_factory(api), Policy(), timeout_seconds=1, candidate=candidate)
    controller = PlatformOperationControl(
        create_session_factory(engine_for("ai_res_platform_api")), failure_codes=frozenset(),
        coordination=manager_control,
    )
    app = create_platform_v2_app(controller, verifier, max_body_bytes=4096, body_timeout_seconds=2)
    base = {"workflowId": route.reference.workflow_id, "workflowRunId": route.reference.workflow_run_id,
            "sourceWorkerRunId": str(route.source_worker_run_id), "coordinationRequestId": str(route.request_id)}

    def signed(action, body=base):
        command = PlatformRequest(action, scope.operation_id, canonical_json(body).encode())
        token = issuer.issue(command, assignment_id=assignment, ttl=ttl)
        return command.path, {"Authorization": f"Bearer {token}"}, command.body

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://platform.test") as client:
        async def post(signed_request):
            path, headers, body = signed_request
            return await client.post(path, headers=headers, content=body)

        assert (await post(signed(read, base | {"workflowRunId": str(uuid4())}))).status_code == 404
        assert (await post(signed(read, base | {"sourceWorkerRunId": str(uuid4())}))).status_code == 404
        assert calls == []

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
        needs_candidate = await post(signed(decide, body | {"outcome": "APPROVE"}))
        assert needs_candidate.json()["code"] == ErrorCode.OPERATION_NOT_READY
        decision = await post(signed(decide, body))
        assert decision.status_code == 200 and decision.json()["outcome"] == "REJECT"
        assert (await post(signed(decide, body))).json() == decision.json()
        assert (await post(signed(decide, body | {"rationale": "Different content"}))).status_code == 409
        changed_outcome = await post(signed(decide, body | {"outcome": "APPROVE"}))
        assert changed_outcome.status_code == 409 and changed_outcome.json()["code"] == ErrorCode.STATE_TRANSITION_NOT_ALLOWED
        assert (await post(signed(read))).status_code == 404
        assert await route_for() is None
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
        approved = await post(signed(decide, approval))
        assert approved.status_code == 200 and approved.json()["outcome"] == "APPROVE"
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

        mode = "revoke"
        assert (await post(signed(decide, pending_decision))).status_code == 404
        assert await route_for(pending_event_id) is None
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM agents.worker_coordination_manager_decisions").fetchone() == (2,)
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
    from ai_res.application.plan_coordination_notice import publish_plan_coordination_notice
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
    api, scope, proposal, _, submit = await _signed_source(world, engine_for, limits)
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
        with pytest.raises(TimeoutError):
            await publish()
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM platform.plan_coordination_deliveries").fetchone() == (0,)
        assert await publish() and await publish()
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
