from asyncio import gather
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from ai_res.application.readiness import record_current_evaluation
from ai_res.application.worker_reviews import (
    apply_standard_manager_rework,
    record_independent_review,
    record_manager_rework_review,
    schedule_worker_review,
)
from ai_res.application.worker_rework import materialize_rework_run
from ai_res.application.worker_verification import VerificationAssessment, record_worker_verification
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.operations.repository import OperationRepository
from ai_res.modules.readiness.repository import NewCheck
from ai_res.modules.readiness.snapshot import GateSnapshot, TaskRevision
from ai_res.modules.tasks.repository import NewEpic, NewTask, TaskRepository
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.modules.worker_verification.decision import ManagerVerification, QAOutcome, RiskTier, VerificationMode, VerificationStatus, VerificationTarget
from ai_res.platform.clock import utc_now
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

from .conftest import seed_worker_definition_version
from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, WDV, engine_for, evaluation, new_operation, seed_dispatch_evidence, spec, tenant_uow, world  # noqa: F401
from .test_worker_result_service import _OUTPUT, _OUTPUT_REF, SCHEMA, started_run, store_worker_result, valid_result
from .test_worker_reviews import qa_context_for_test, qa_review_for_rework

pytestmark = pytest.mark.postgres


async def _assess(engine, assessment, correlation, *, org=ORG_A, project=PRJ_A):
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(org, project)
        return await record_worker_verification(uow.session, assessment, correlation_id=correlation)


async def _manager_review_source(database, api, *, divergent: bool):
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        context, evidence = await qa_context_for_test(database, uow.session)
        if divergent:
            # A legacy raw package can satisfy the row-count seal while its manifest names a different version.
            fake_version, fake_context, package = uuid4(), uuid4(), uuid4()
            await uow.session.execute(text("""
                INSERT INTO context.context_packages (id,organization_id,project_id,name,current_version_id,last_version_number,created_by)
                SELECT :package,organization_id,project_id,'Divergent context',:new_context,1,created_by
                FROM context.context_package_versions WHERE id=:original
            """), {"package": package, "new_context": fake_context, "original": context})
            await uow.session.execute(text("""
                INSERT INTO context.context_package_versions (id,organization_id,project_id,context_package_id,version_number,
                    item_count,content_digest,builder_manifest,created_by)
                SELECT :new_context,organization_id,project_id,:package,1,item_count,content_digest,
                    jsonb_set(builder_manifest,'{items,0,versionId}',to_jsonb(CAST(:version AS text))),created_by
                FROM context.context_package_versions WHERE id=:original
            """), {"package": package, "new_context": fake_context, "original": context, "version": str(fake_version)})
            await uow.session.execute(text("""
                INSERT INTO context.context_package_items (id,organization_id,project_id,context_package_version_id,item_kind,
                    requirement_version_id,inclusion_role)
                SELECT :id,organization_id,project_id,:new_context,item_kind,requirement_version_id,inclusion_role
                FROM context.context_package_items WHERE context_package_version_id=:original
            """), {"id": uuid4(), "new_context": fake_context, "original": context})
            context = fake_context
        operations, tasks, runs = OperationRepository(uow.session), TaskRepository(uow.session), WorkerRunRepository(uow.session)
        operation, _ = await operations.create(new_operation(), spec())
        epic = await tasks.create_epic(NewEpic(ORG_A, PRJ_A, "Review evidence", "ACTIVE"))
        task = await tasks.create_task(NewTask(ORG_A, PRJ_A, operation.id, epic, "ANALYSIS", "Review", "READY", "MANAGER"))
        run, _ = await runs.create(NewWorkerRun(ORG_A, PRJ_A, operation.id, task.id, WDV, context, "1.1", "1.1"), spec("worker_run.created"))
        digest = _OUTPUT.fingerprint(_OUTPUT_REF)
        assert digest is not None
        gate = await seed_dispatch_evidence(uow.session, replace(
            evaluation(run.id), context_package_version_id=context, output_contract_version="1.1",
        ), [NewCheck("TASK_ACTIVE", "PASS", "INFO")], output_hash=digest)
        await runs.start(run, gate, spec("worker_run.started"))
        starting = await runs.get(run.id)
        assert starting is not None
        await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))
        running = await runs.get(run.id)
        assert running is not None
        payload = valid_result(running)
        payload["findings"][0]["evidenceRefs"] = [evidence]
        result_id = await store_worker_result(uow.session, WorkerContracts.from_file(SCHEMA), running, payload)
        await runs.transition(running, "RESULT_SUBMITTED", spec("worker_run.result_submitted"), result_ref={"id": str(result_id)})
        for status, event_type in (("VALIDATING", "worker_run.validation_completed"), ("REVIEW_PENDING", "worker_run.review_requested")):
            current = await runs.get(run.id)
            assert current is not None
            await runs.transition(current, status, spec(event_type))
        review_pending = await runs.get(run.id)
        assert review_pending is not None
    return review_pending, result_id, fake_version if divergent else UUID(evidence["versionId"])


async def test_apply_standard_manager_rework_is_atomic_and_replayable(world, engine_for, monkeypatch):  # noqa: F811
    api = engine_for("ai_res_api")
    run, result_id, evidence = await _manager_review_source(world, api, divergent=False)
    target = VerificationTarget(run.id, result_id, run.context_package_version_id)
    correlation = uuid4()
    assessment = VerificationAssessment(
        id=uuid4(), source_result_id=result_id, mode=VerificationMode.STANDARD, risk=RiskTier.LOW,
        manager=ManagerVerification(target, False, (evidence,)),
    )
    await _assess(api, assessment, correlation)
    command = dict(review_id=uuid4(), verification_id=assessment.id, authenticated_manager_id=uuid4(),
                   reason_codes=("MISSING_ACCEPTANCE_EVIDENCE",), correlation_id=correlation)

    async def apply(*, org=ORG_A, project=PRJ_A, **overrides):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(org, project)
            return await apply_standard_manager_rework(uow.session, **(command | overrides))

    with pytest.raises(ProblemError) as wrong_tenant:
        await apply(org=ORG_B, project=PRJ_B)
    assert wrong_tenant.value.code is ErrorCode.RESOURCE_NOT_FOUND

    async def failed_transition(*_args, **_kwargs):
        raise RuntimeError("Induced rework transition failure")

    # Commit the caller's UoW after the command fails. Only the command's
    # savepoint should roll back the provisional Review and its audit.
    with monkeypatch.context() as patch:
        patch.setattr(WorkerRunRepository, "transition", failed_transition)
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            with pytest.raises(RuntimeError, match="Induced rework"):
                await apply_standard_manager_rework(uow.session, **command)
    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.worker_manager_rework_reviews").fetchone() == (0,)
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", [run.id]).fetchone() == ("REVIEW_PENDING",)
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='WORKER_MANAGER_REWORK_REVIEW_RECORDED'").fetchone() == (0,)

    retry_correlation = uuid4()
    event, replay = await gather(apply(), apply(correlation_id=retry_correlation))
    assert event == replay
    with pytest.raises(ProblemError) as changed:
        await apply(authenticated_manager_id=uuid4())
    assert changed.value.code is ErrorCode.VERSION_CONFLICT
    await _assess(api, replace(assessment, id=uuid4(), risk=RiskTier.HIGH), uuid4())
    assert await apply() == event
    candidate = NewWorkerRun(
        ORG_A, PRJ_A, run.operation_id, run.task_id, WDV, run.context_package_version_id, "1.1", "1.1",
        derived_from_worker_run_id=run.id, derivation_reason="REWORK", attempt_number=2,
    )

    async def materialize(new=candidate, *, decision_id=event.event_id, org=ORG_A, project=PRJ_A):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(org, project)
            return await materialize_rework_run(uow.session, decision_event_id=decision_id, candidate=new)

    for invalid in ({"decision_id": uuid4()}, {"org": ORG_B, "project": PRJ_B}):
        with pytest.raises(ProblemError) as missing:
            await materialize(**invalid)
        assert missing.value.code is ErrorCode.RESOURCE_NOT_FOUND
    async with tenant_uow(api) as uow:
        await uow.session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
        await uow.with_tenant(ORG_A, PRJ_A)
        with pytest.raises(ProblemError) as isolation:
            await materialize_rework_run(uow.session, decision_event_id=event.event_id, candidate=candidate)
        assert isolation.value.code is ErrorCode.INTERNAL_ERROR
    child_id, replay_child_id = await gather(materialize(), materialize())
    assert child_id == replay_child_id != run.id
    with pytest.raises(ProblemError) as changed_candidate:
        await materialize(replace(candidate, attempt_number=3))
    assert changed_candidate.value.code is ErrorCode.VERSION_CONFLICT
    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", [run.id]).fetchone() == ("REWORK_REQUIRED",)
        (stored_correlation,), = connection.execute("SELECT correlation_id FROM governance.worker_manager_rework_reviews").fetchall()
        assert stored_correlation in {correlation, retry_correlation}
        events = connection.execute("""
            SELECT event_id,correlation_id FROM agents.worker_run_events
            WHERE worker_run_id=%s AND event_type='worker_run.rework_required'
        """, [run.id]).fetchall()
        assert events == [(event.event_id, stored_correlation)]
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE action='WORKER_MANAGER_REWORK_REVIEW_RECORDED'").fetchone() == (1,)
        assert connection.execute("""
            SELECT correlation_id FROM audit.audit_events WHERE action='WORKER_RUN_REWORK_REQUIRED' AND object_id=%s
        """, [run.id]).fetchall() == [(stored_correlation,)]
        assert connection.execute("""
            SELECT event_id FROM audit.outbox_events WHERE aggregate_id=%s AND event_type='worker_run.rework_required'
        """, [run.id]).fetchall() == [(event.event_id,)]
        assert connection.execute("""
            SELECT id,status,started_with_readiness_evaluation_id,rework_source_event_id FROM agents.worker_runs
            WHERE derived_from_worker_run_id=%s
        """, [run.id]).fetchall() == [(child_id, "CREATED", None, event.event_id)]
        assert connection.execute("""
            SELECT event_type,correlation_id,causation_id FROM agents.worker_run_events
            WHERE worker_run_id=%s ORDER BY aggregate_sequence
        """, [child_id]).fetchall() == [
            ("worker_run.created", stored_correlation, event.event_id), ("worker_run.derived", stored_correlation, event.event_id),
        ]
        assert connection.execute("SELECT id FROM agents.worker_results WHERE worker_run_id=%s", [run.id]).fetchall() == [(result_id,)]

    requested_at = utc_now()
    ev = replace(evaluation(child_id), context_package_version_id=run.context_package_version_id, output_contract_version="1.1")
    digest = "0" * 64
    snapshot = GateSnapshot(
        organization_id=ORG_A, project_id=PRJ_A, operation_id=run.operation_id, worker_run_id=child_id,
        task=TaskRevision(task_id=run.task_id, task_version=ev.task_version, plan_version_id=None, plan_item_id=None, plan_hash=None,
                          context_package_version_id=run.context_package_version_id, context_manifest_hash=digest),
        definition_version_id=WDV, policy_engine_version=ev.policy_engine_version,
        ruleset_hash=digest, grant_set_hash=digest, tool_registry_hash=digest, tool_allowlist_hash=digest,
        output_contract_hash=digest, budget_profile_hash=digest, dependency_hash=digest, runtime_profile_hash=digest,
        manager_assessment_id=None, semantic_policy_version="p1",
    )
    checks = [NewCheck("GRANT", "FAIL", "HIGH", reason_code="POLICY_DENIED")]

    async def evaluate_rework(session, *, decision_id=event.event_id, assessment=ev, facts=snapshot):
        return await record_current_evaluation(
            session, assessment, checks, snapshot=facts, manager=None, correlation_id=correlation,
            requested_at=requested_at, rework_decision_event_id=decision_id,
        )

    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        with pytest.raises(ProblemError) as inactive:
            await evaluate_rework(uow.session)
        assert "Operation is unavailable" in (inactive.value.detail or "")
        operations = OperationRepository(uow.session)
        operation = await operations.get(run.operation_id)
        assert operation is not None
        for status, kind in (("QUEUED", "operation.queued"), ("RUNNING", "operation.started")):
            await operations.transition(operation, status, spec(kind))
            operation = await operations.get(run.operation_id)
            assert operation is not None
        with pytest.raises(ProblemError) as unbound:
            await evaluate_rework(uow.session, decision_id=uuid4())
        assert "initial rework evaluation" in (unbound.value.detail or "")
        with pytest.raises(ProblemError) as stale:
            await evaluate_rework(uow.session, assessment=replace(ev, task_version=100), facts=replace(
                snapshot, task=replace(snapshot.task, task_version=100),
            ))
        assert "assessment no longer matches" in (stale.value.detail or "")
        with pytest.raises(ProblemError) as future:
            await evaluate_rework(uow.session, assessment=replace(ev, evaluated_at=utc_now() + timedelta(minutes=1)))
        assert future.value.code is ErrorCode.VALIDATION_ERROR
        child = await WorkerRunRepository(uow.session).get(child_id)
        assert child is not None and child.status == "CREATED" and child.last_event_sequence == 2
    async def evaluate_in_tenant():
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await evaluate_rework(uow.session)

    outcomes = await gather(evaluate_in_tenant(), evaluate_in_tenant(), return_exceptions=True)
    evaluation_id, = (outcome for outcome in outcomes if isinstance(outcome, UUID))
    refused, = (outcome for outcome in outcomes if isinstance(outcome, ProblemError))
    assert refused.code is ErrorCode.STATE_TRANSITION_NOT_ALLOWED
    with world.connect() as connection:
        assert connection.execute("""
            SELECT status,latest_readiness_evaluation_id,started_with_readiness_evaluation_id FROM agents.worker_runs WHERE id=%s
        """, [child_id]).fetchone() == ("BLOCKED", evaluation_id, None)
        assert connection.execute("""
            SELECT id,gate_outcome FROM execution.readiness_evaluations WHERE worker_run_id=%s
        """, [child_id]).fetchall() == [(evaluation_id, "BLOCKED")]
        preparation, requested, completed = connection.execute("""
            SELECT event_type,event_id,causation_id,data,occurred_at FROM agents.worker_run_events
            WHERE worker_run_id=%s AND aggregate_sequence>2 ORDER BY aggregate_sequence
        """, [child_id]).fetchall()
        assert preparation[:1] == ("worker_run.preparation_started",) and preparation[2] == event.event_id
        assert requested[:1] == ("worker_run.gate_evaluation_requested",) and requested[2] == preparation[1]
        assert requested[3] == {"readinessEvaluationId": str(evaluation_id)}
        assert completed[:1] == ("worker_run.gate_evaluation_completed",) and completed[2] == requested[1]
        gate_requested, gate_finished = connection.execute("""
            SELECT occurred_at FROM execution.readiness_evaluation_events WHERE evaluation_id=%s ORDER BY aggregate_sequence
        """, [evaluation_id]).fetchall()
        assert preparation[4] == requested[4] == gate_requested[0] <= gate_finished[0] <= completed[4]
        assert connection.execute("SELECT count(*) FROM platform.worker_dispatch_assignments WHERE worker_run_id=%s", [child_id]).fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM execution.worker_run_grants WHERE worker_run_id=%s", [child_id]).fetchone() == (0,)


@pytest.mark.parametrize("case", [
    "valid", "medium", "mandatory_qa", "disagreement", "reserved", "wrong_evidence", "no_manager", "positive", "superseded", "qa_scheduled",
    "archived_at_recording", "archived_at_decision", "qa_id_collision", "divergent_manifest",
])
async def test_standard_manager_rework_requires_current_low_risk_evidence(world, engine_for, monkeypatch, case):  # noqa: F811
    api = engine_for("ai_res_api")
    source, result_id, evidence_id = await _manager_review_source(world, api, divergent=case == "divergent_manifest")
    correlation, manager_id, review_id = uuid4(), uuid4(), uuid4()
    target = VerificationTarget(source.id, result_id, source.context_package_version_id)
    assessment = VerificationAssessment(
        id=uuid4(), source_result_id=result_id, mode=VerificationMode.STANDARD, risk=RiskTier.MEDIUM if case == "medium" else RiskTier.LOW,
        manager=None if case == "no_manager" else ManagerVerification(target, case == "positive", (uuid4() if case == "wrong_evidence" else evidence_id,)),
        independent_qa_required=case == "mandatory_qa", material_disagreement=case == "disagreement", reserved_authority=case == "reserved",
    )
    await _assess(api, assessment, correlation)
    codes = ("MISSING_ACCEPTANCE_EVIDENCE",)

    async def record(*, reasons=codes, org=ORG_A, project=PRJ_A):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(org, project)
            return await record_manager_rework_review(uow.session, review_id=review_id, verification_id=assessment.id,
                                                       authenticated_manager_id=manager_id, reason_codes=reasons, correlation_id=correlation)

    def archive_evidence():
        with world.connect() as connection:
            connection.execute("""
                UPDATE requirements.requirements SET status='ARCHIVED',row_version=row_version+1
                WHERE id=(SELECT requirement_id FROM requirements.requirement_versions WHERE id=%s)
            """, [evidence_id])

    if case in {"archived_at_recording", "divergent_manifest"}:
        if case == "archived_at_recording":
            archive_evidence()
        with pytest.raises(ProblemError) as unavailable:
            await record()
        assert unavailable.value.code is (ErrorCode.ACCESS_DENIED if case == "archived_at_recording" else ErrorCode.STATE_TRANSITION_NOT_ALLOWED)
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            with pytest.raises(IntegrityError, match="Manager Review requires current LOW-risk STANDARD evidence"):
                async with uow.session.begin_nested():
                    await uow.session.execute(text("""
                        INSERT INTO governance.worker_manager_rework_reviews (
                            id,organization_id,project_id,source_worker_run_id,source_result_id,context_package_version_id,
                            verification_id,manager_id,reason_codes,correlation_id
                        ) VALUES (:id,:org,:project,:run,:result,:context,:verification,:manager,'["MISSING_ACCEPTANCE_EVIDENCE"]',:correlation)
                    """), {"id": review_id, "org": ORG_A, "project": PRJ_A, "run": source.id, "result": result_id,
                           "context": target.context_version_id, "verification": assessment.id, "manager": manager_id, "correlation": correlation})
        return
    if case not in {"valid", "superseded", "qa_scheduled", "archived_at_decision", "qa_id_collision"}:
        with pytest.raises(IntegrityError, match="Manager Review requires current LOW-risk STANDARD evidence"):
            await record()
        return
    persisted, replay = await gather(record(), record())
    assert persisted == replay and persisted.target == target
    with pytest.raises(ProblemError) as missing:
        await record(org=ORG_B, project=PRJ_B)
    assert missing.value.code is ErrorCode.RESOURCE_NOT_FOUND
    with pytest.raises(ProblemError) as changed:
        await record(reasons=("DIFFERENT_REASON",))
    assert changed.value.code is ErrorCode.VERSION_CONFLICT
    decision = spec("worker_run.rework_required", actor_type="MANAGER", actor_id=manager_id, data={
        "reviewId": str(review_id), "reworkReasonCodes": list(codes), "derivedRunRequired": True,
    })

    async def finish(event):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await WorkerRunRepository(uow.session).transition(source, "REWORK_REQUIRED", event)

    if case == "superseded":
        async with tenant_uow(api) as locking, tenant_uow(api) as concurrent:
            await locking.with_tenant(ORG_A, PRJ_A)
            await concurrent.with_tenant(ORG_A, PRJ_A)
            await locking.session.execute(text("SELECT id FROM agents.worker_runs WHERE id=:run FOR NO KEY UPDATE"), {"run": source.id})
            await concurrent.session.execute(text("SET LOCAL lock_timeout='250ms'"))
            with pytest.raises(DBAPIError) as blocked:
                async with concurrent.session.begin_nested():
                    await concurrent.session.execute(text("""
                        INSERT INTO governance.worker_result_verifications (
                            id,organization_id,project_id,source_worker_run_id,source_result_id,verification_mode,risk_tier,
                            verification_status,human_approval_required,escalation_required,input_hash,evidence_snapshot
                        ) SELECT :id,organization_id,project_id,source_worker_run_id,source_result_id,verification_mode,'HIGH',
                            verification_status,human_approval_required,escalation_required,input_hash,evidence_snapshot
                        FROM governance.worker_result_verifications WHERE id=:verification
                    """), {"id": uuid4(), "verification": assessment.id})
            assert blocked.value.orig.sqlstate == "55P03"
        await _assess(api, replace(assessment, id=uuid4(), risk=RiskTier.HIGH), correlation)
    if case == "qa_scheduled":
        with world.connect() as connection:
            definition = seed_worker_definition_version(
                connection, role="QUALITY_ASSURANCE", output_schema_id="qa.output", acceptance_schema={"type": "object"},
            )
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            reviewer, _ = await WorkerRunRepository(uow.session).create(NewWorkerRun(
                ORG_A, PRJ_A, source.operation_id, source.task_id, definition, uuid4(), "1.1", "1.1",
                derived_from_worker_run_id=source.id, derivation_reason="INDEPENDENT_REVIEW", attempt_number=2,
            ), spec("worker_run.created"))
            await schedule_worker_review(uow.session, source_result_id=result_id, reviewer_run_id=reviewer.id, correlation_id=correlation)
    if case == "archived_at_decision":
        archive_evidence()
    if case == "qa_id_collision":
        with monkeypatch.context() as patch:
            patch.setattr("ai_res.application.worker_reviews.new_id", lambda: review_id)
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                assert await qa_review_for_rework(world, uow.session, source, result_id, with_findings=True, context_number=2) == review_id
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            with pytest.raises(ProblemError) as collision:
                await apply_standard_manager_rework(
                    uow.session, review_id=review_id, verification_id=assessment.id, authenticated_manager_id=manager_id,
                    reason_codes=codes, correlation_id=correlation,
                )
            assert collision.value.code is ErrorCode.STATE_TRANSITION_NOT_ALLOWED
        await finish(replace(decision, occurred_at=spec("worker_run.rework_required").occurred_at))
        return
    if case != "valid":
        with pytest.raises(IntegrityError, match="rework decision requires"):
            await finish(replace(decision, occurred_at=persisted.recorded_at))
        return

    for forged in (replace(decision, actor_id=uuid4()), replace(decision, data=dict(decision.data) | {"reworkReasonCodes": ["DIFFERENT_REASON"]})):
        with pytest.raises(IntegrityError, match="rework decision requires"):
            await finish(forged)
    event = await finish(decision)
    assert await record() == persisted
    await _assess(api, replace(assessment, id=uuid4(), risk=RiskTier.HIGH), correlation)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        child, _ = await WorkerRunRepository(uow.session).create(NewWorkerRun(
            ORG_A, PRJ_A, source.operation_id, source.task_id, WDV, source.context_package_version_id, "1.1", "1.1",
            derived_from_worker_run_id=source.id, derivation_reason="REWORK", attempt_number=2,
        ), spec("worker_run.created"))
    with world.connect() as connection:
        assert connection.execute("SELECT rework_source_event_id FROM agents.worker_runs WHERE id=%s", [child.id]).fetchone() == (event.event_id,)
        assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews").fetchone() == (0,)
        assert connection.execute("""
            SELECT action,count(*) FROM audit.audit_events
            WHERE action IN ('WORKER_MANAGER_REWORK_REVIEW_RECORDED','WORKER_RUN_REWORK_REQUIRED') GROUP BY action ORDER BY action
        """).fetchall() == [("WORKER_MANAGER_REWORK_REVIEW_RECORDED", 1), ("WORKER_RUN_REWORK_REQUIRED", 1)]


@pytest.mark.parametrize(("outcome", "expected", "legacy_blockers"), [
    (QAOutcome.PASS, VerificationStatus.VERIFIED, False),
    (QAOutcome.FAIL, VerificationStatus.DISPUTED, False),
    (QAOutcome.PASS, VerificationStatus.UNVERIFIED, True),
])
async def test_worker_verification_pins_exact_review_and_has_independent_history(world, engine_for, outcome, expected, legacy_blockers):  # noqa: F811
    api = engine_for("ai_res_api")
    source = await started_run(api)
    contracts = WorkerContracts.from_file(SCHEMA)
    correlation = uuid4()
    with world.connect() as connection:
        definition = seed_worker_definition_version(connection, role="QUALITY_ASSURANCE", output_schema_id="qa.output", acceptance_schema={"type": "object"})
    output = WorkerOutputContracts({("qa.output", "1"): {"type": "object", "required": ["outcome"],
        "properties": {"outcome": {"enum": [value.value for value in QAOutcome]}},
    }})
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        result = await store_worker_result(uow.session, contracts, source, valid_result(source))
        qa_context, evidence_ref = await qa_context_for_test(world, uow.session)
        reviewer, _ = await WorkerRunRepository(uow.session).create(NewWorkerRun(
            ORG_A, PRJ_A, source.operation_id, source.task_id, definition, qa_context, "1.1", "1.1",
            derived_from_worker_run_id=source.id, derivation_reason="INDEPENDENT_REVIEW", attempt_number=2,
        ), spec("worker_run.created"))
        review = await schedule_worker_review(uow.session, source_result_id=result, reviewer_run_id=reviewer.id, correlation_id=correlation)

    target = VerificationTarget(source.id, result, source.context_package_version_id)
    manager = ManagerVerification(target, True, (uuid4(),))
    assessment = VerificationAssessment(id=uuid4(), source_result_id=result, mode=VerificationMode.STANDARD,
                                        risk=RiskTier.LOW, manager=manager, review_id=review.id)
    without_review = replace(assessment, id=uuid4(), review_id=None)
    with pytest.raises(ProblemError) as stale_isolation:
        await _assess(api.execution_options(isolation_level="REPEATABLE READ"), without_review, correlation)
    assert stale_isolation.value.code is ErrorCode.DEPENDENCY_UNAVAILABLE
    assert (await _assess(api, without_review, correlation)).decision.status is VerificationStatus.UNVERIFIED
    pending = await _assess(api, assessment, correlation)
    assert pending.decision.status is VerificationStatus.UNVERIFIED
    with pytest.raises(ProblemError) as not_visible:
        await _assess(api, assessment, correlation, org=ORG_B, project=PRJ_B)
    assert not_visible.value.code is ErrorCode.RESOURCE_NOT_FOUND
    with pytest.raises(ProblemError) as wrong_review:
        await _assess(api, replace(assessment, id=uuid4(), review_id=uuid4()), correlation)
    assert wrong_review.value.code is ErrorCode.RESOURCE_NOT_FOUND

    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        with pytest.raises(IntegrityError, match="recorded independent QA outcome"):
            async with uow.session.begin_nested():
                await uow.session.execute(text("""
                    INSERT INTO governance.worker_result_verifications (id,organization_id,project_id,source_worker_run_id,source_result_id,
                        review_id,verification_mode,risk_tier,verification_status,qa_outcome,human_approval_required,escalation_required,
                        input_hash,evidence_snapshot)
                    VALUES (:id,:org,:project,:run,:result,:review,'CRITICAL','HIGH','VERIFIED','PASS',false,false,:digest,'{}')
                """), {"id": uuid4(), "org": ORG_A, "project": PRJ_A, "run": source.id, "result": result, "review": review.id, "digest": bytes(32)})
        binding = output.fingerprint(OutputContractRef(definition, "1.1", "qa.output", "1"))
        assert binding is not None
        gate = await seed_dispatch_evidence(uow.session, replace(evaluation(reviewer.id), output_contract_version="1.1",
            worker_definition_version_id=definition, context_package_version_id=reviewer.context_package_version_id),
            [NewCheck("TASK_ACTIVE", "PASS", "INFO")], output_hash=binding)
        runs = WorkerRunRepository(uow.session)
        await runs.start(reviewer, gate, spec("worker_run.started"))
        starting = await runs.get(reviewer.id)
        assert starting is not None
        await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))
        qa = await runs.get(reviewer.id)
        assert qa is not None
        payload = valid_result(qa, workerRole="QUALITY_ASSURANCE", outcome=outcome.value)
        payload["findings"][0]["evidenceRefs"] = [evidence_ref]
        if legacy_blockers:
            # A previously stored finding stays in history, but current verification must reject its evidence.
            payload["blockers"] = ["Evidence is unavailable."]
            qa_result = await runs._store_validated_result(qa, "1.1", payload)
            await uow.session.execute(text("""
                INSERT INTO governance.worker_review_findings (review_id,organization_id,project_id,reviewer_worker_run_id,
                    reviewer_result_id,readiness_evaluation_id,outcome,evidence_refs)
                VALUES (:review,:org,:project,:reviewer,:result,:gate,'PASS',:evidence)
            """), {"review": review.id, "org": ORG_A, "project": PRJ_A, "reviewer": reviewer.id, "result": qa_result,
                   "gate": gate, "evidence": [UUID(evidence_ref["versionId"])]})
        else:
            qa_result = await store_worker_result(uow.session, contracts, qa, payload, output_contracts=output)
            await record_independent_review(uow.session, review_id=review.id, reviewer_run_id=reviewer.id, reviewer_result_id=qa_result,
                                            correlation_id=correlation)

    if legacy_blockers:
        current = await _assess(api, replace(assessment, id=uuid4()), correlation)
        assert current.decision.status is expected and current.decision.qa_outcome is None
        return

    assert await _assess(api, assessment, correlation) == pending
    omitted_after_finding = await _assess(api, replace(without_review, id=uuid4()), correlation)
    assert omitted_after_finding.decision.status is VerificationStatus.UNVERIFIED
    confirmed = replace(assessment, id=uuid4(), mode=VerificationMode.CRITICAL, risk=RiskTier.HIGH)
    recorded, repeated = await gather(_assess(api, confirmed, correlation), _assess(api, confirmed, correlation))
    assert recorded == repeated and recorded.decision.status is expected and recorded.decision.qa_outcome is outcome
    assert recorded.decision.escalation_required is (outcome is QAOutcome.FAIL)
    with pytest.raises(ProblemError) as altered_intent:
        await _assess(api, replace(confirmed, mode=VerificationMode.HUMAN), correlation)
    assert altered_intent.value.code is ErrorCode.VERSION_CONFLICT
    human = await _assess(api, replace(confirmed, id=uuid4(), mode=VerificationMode.HUMAN), correlation)
    assert human.decision.status is (VerificationStatus.UNVERIFIED if outcome is QAOutcome.PASS else VerificationStatus.DISPUTED)
    assert human.decision.human_approval_required
    disputed = await _assess(api, replace(confirmed, id=uuid4(), material_disagreement=True), correlation)
    assert disputed.decision.status is VerificationStatus.DISPUTED and disputed.decision.escalation_required

    other = await started_run(api)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        other_result = await store_worker_result(uow.session, contracts, other, valid_result(other))
    with pytest.raises(ProblemError) as cross_result_review:
        await _assess(api, replace(assessment, id=uuid4(), source_result_id=other_result, manager=None), correlation)
    assert cross_result_review.value.code is ErrorCode.RESOURCE_NOT_FOUND

    with world.connect() as connection:
        connection.execute("UPDATE requirements.requirements SET status='ARCHIVED', row_version=row_version+1 WHERE id=%s::uuid",
                           (evidence_ref["objectId"],))
    archived = await _assess(api, replace(confirmed, id=uuid4()), correlation)
    assert archived.decision.status is VerificationStatus.UNVERIFIED and archived.decision.qa_outcome is None
    assert (await _assess(api, confirmed, correlation)).decision.status is expected

    with world.connect() as connection:
        assert connection.execute("SELECT status FROM agents.worker_runs WHERE id=%s", (source.id,)).fetchone() == ("RUNNING",)
        assert connection.execute("SELECT count(*) FROM governance.approvals").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM governance.worker_result_verifications").fetchone() == (7,)
        assert connection.execute("""
            SELECT count(*) FROM audit.audit_events WHERE object_id=%s AND correlation_id=%s AND action='WORKER_RESULT_VERIFICATION_RECORDED'
        """, (confirmed.id, correlation)).fetchone() == (1,)
        assert connection.execute("""
            SELECT has_table_privilege('ai_res_worker_platform_api','governance.worker_result_verifications','SELECT,INSERT')
        """).fetchone() == (False,)


async def test_incomplete_source_and_failed_audit_do_not_promote_results(world, engine_for, monkeypatch):  # noqa: F811
    api = engine_for("ai_res_api")
    source = await started_run(api)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        result = await store_worker_result(uow.session, WorkerContracts.from_file(SCHEMA), source, valid_result(source, resultStatus="PARTIAL"))
    target = VerificationTarget(source.id, result, source.context_package_version_id)
    manager = ManagerVerification(target, True, (uuid4(),))
    assessment = VerificationAssessment(id=uuid4(), source_result_id=result, mode=VerificationMode.STANDARD, risk=RiskTier.LOW, manager=manager)
    assert (await _assess(api, assessment, uuid4())).decision.status is VerificationStatus.UNVERIFIED

    async def unavailable(*args, **kwargs):
        raise RuntimeError("Audit unavailable")

    monkeypatch.setattr(SqlAuditWriter, "write", unavailable)
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        with pytest.raises(RuntimeError, match="Audit unavailable"):
            await record_worker_verification(uow.session, replace(assessment, id=uuid4()), correlation_id=uuid4())
        assert await uow.session.scalar(text("SELECT count(*) FROM governance.worker_result_verifications")) == 1
