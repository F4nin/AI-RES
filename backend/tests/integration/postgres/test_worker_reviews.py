import json
from asyncio import gather
from dataclasses import replace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from ai_res.application.context import worker_context_resources
from ai_res.application.qa_evidence_content import load_qa_requirement_content
from ai_res.application.worker_reviews import record_author_review_disclosure, record_independent_review, schedule_worker_review
from ai_res.llm import LLMLimits
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.context.manifest import ContextManifest
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.context.types import ContextItemKind, ContextRef, ResolvedRef
from ai_res.modules.readiness.repository import NewCheck
from ai_res.modules.requirements.version_metadata import RequirementVersionMetadataReader
from ai_res.modules.worker_runs.repository import NewWorkerRun, WorkerRunRepository
from ai_res.modules.worker_runs.results import WorkerResultScope
from ai_res.modules.worker_runs.results import store_worker_result as persist_worker_result
from ai_res.modules.worker_verification.decision import ManagerVerification, QAOutcome, RiskTier, VerificationMode, VerificationStatus, evaluate_verification
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.worker_runtime_profile import WORKER_RUNTIME_PROFILE_VERSION
from ai_res.runtime.worker_checkpointer import WorkerCheckpointSaver
from ai_res.runtime.worker_reasoning import WorkerReasoning, WorkerReasoningInput, WorkerRunPlatform
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts

from ...unit.test_llm_gateway import Rig, ok, profile
from ...unit.test_worker_checkpointer import _ScopedStore
from ...unit.test_worker_contracts import envelope
from .conftest import run_audit, seed_worker_definition_version
from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, engine_for, evaluation, seed_dispatch_evidence, spec, tenant_uow, world  # noqa: F401
from .test_worker_result_service import SCHEMA, started_run, store_worker_result, valid_result

pytestmark = pytest.mark.postgres


async def qa_context_for_test(pg, session, *, number=1, item_count=1, statement="Requirement reviewed independently"):
    user = uuid4()
    refs = [(uuid4(), uuid4()) for _ in range(item_count)]
    email = f"qa-context-{number}@example.com"
    with pg.connect() as connection, connection.transaction():
        connection.execute("""
            INSERT INTO iam.users(id,organization_id,email,email_normalized,display_name)
            VALUES(%s,%s,%s,%s,'Context Builder')
        """, (user, ORG_A, email, email))
        for display_number, (requirement, version) in enumerate(refs, number):
            connection.execute("""
                INSERT INTO requirements.requirements(id,organization_id,project_id,display_number,last_version_number)
                VALUES(%s,%s,%s,%s,1)
            """, (requirement, ORG_A, PRJ_A, display_number))
            connection.execute("""
                INSERT INTO requirements.requirement_versions(
                    id,organization_id,project_id,requirement_id,version_number,requirement_type,statement,author_type
                ) VALUES(%s,%s,%s,%s,1,'FR',%s,'USER')
            """, (version, ORG_A, PRJ_A, requirement, statement))
    reader = RequirementVersionMetadataReader(session)
    resolved = []
    for _, version in refs:
        meta = await reader.resolve(version, ORG_A, PRJ_A)
        resolved.append(ResolvedRef(ContextRef(ContextItemKind.REQUIREMENT_VERSION, version), meta.object_id, meta.version_number, meta.content_digest))
    context = await ContextRepository(session).save(ContextManifest(ORG_A, PRJ_A, tuple(resolved)), user, package_id=None, expected_version=None)
    first = resolved[0]
    return context.version_id, {
        "objectType": "RequirementVersion", "objectId": str(first.object_id),
        "versionId": str(first.ref.version_id), "checksum": first.content_digest,
    }


async def qa_review_for_rework(pg, session, source, source_result_id, *, with_findings, context_number=1):
    with pg.connect() as connection:
        definition = seed_worker_definition_version(connection, role="QUALITY_ASSURANCE", output_schema_id="qa.output", acceptance_schema={"type": "object"})
    context, evidence_ref = await qa_context_for_test(pg, session, number=context_number)
    runs = WorkerRunRepository(session)
    reviewer, _ = await runs.create(NewWorkerRun(
        source.organization_id, source.project_id, source.operation_id, source.task_id, definition, context, "1.1", "1.1",
        derived_from_worker_run_id=source.id, derivation_reason="INDEPENDENT_REVIEW", attempt_number=2,
    ), spec("worker_run.created"))
    correlation = uuid4()
    review = await schedule_worker_review(session, source_result_id=source_result_id, reviewer_run_id=reviewer.id, correlation_id=correlation)
    if with_findings:
        outputs = WorkerOutputContracts({("qa.output", "1"): {"type": "object", "required": ["outcome"]}})
        digest = outputs.fingerprint(OutputContractRef(definition, "1.1", "qa.output", "1"))
        assert digest is not None
        assessment = replace(evaluation(reviewer.id), output_contract_version="1.1", worker_definition_version_id=definition,
                             context_package_version_id=context)
        gate = await seed_dispatch_evidence(session, assessment, [NewCheck("TASK_ACTIVE", "PASS", "INFO")], output_hash=digest)
        await runs.start(reviewer, gate, spec("worker_run.started"))
        starting = await runs.get(reviewer.id)
        assert starting is not None
        await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))
        running = await runs.get(reviewer.id)
        assert running is not None
        payload = valid_result(running, workerRole="QUALITY_ASSURANCE", outcome="FAIL")
        payload["findings"][0]["evidenceRefs"] = [evidence_ref]
        result = await store_worker_result(session, WorkerContracts.from_file(SCHEMA), running, payload, output_contracts=outputs)
        await record_independent_review(session, review_id=review.id, reviewer_run_id=reviewer.id,
                                        reviewer_result_id=result, correlation_id=correlation)
    return review.id


async def test_qa_reasoning_result_records_independent_findings_with_exact_gate_and_evidence(world, engine_for):  # noqa: F811
    api = engine_for("ai_res_api")
    source = await started_run(api)
    contracts = WorkerContracts.from_file(SCHEMA)
    correlation = uuid4()
    with world.connect() as connection:
        definition = seed_worker_definition_version(connection, role="QUALITY_ASSURANCE", output_schema_id="qa.output", acceptance_schema={"type": "object"})
    outputs = WorkerOutputContracts({("qa.output", "1"): {"type": "object", "required": ["outcome"],
        "properties": {"outcome": {"enum": [outcome.value for outcome in QAOutcome]}},
    }})
    digest = outputs.fingerprint(OutputContractRef(definition, "1.1", "qa.output", "1"))
    assert digest is not None
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        author_result = await store_worker_result(uow.session, contracts, source, valid_result(source))
        context_id, evidence = await qa_context_for_test(world, uow.session)
        context = await ContextRepository(uow.session).load(ORG_A, PRJ_A, context_id)
        runs = WorkerRunRepository(uow.session)
        reviewer, _ = await runs.create(NewWorkerRun(
            ORG_A, PRJ_A, source.operation_id, source.task_id, definition, context_id, "1.1", "1.1",
            derived_from_worker_run_id=source.id, derivation_reason="INDEPENDENT_REVIEW", attempt_number=2,
        ), spec("worker_run.created"))
        review = await schedule_worker_review(uow.session, source_result_id=author_result, reviewer_run_id=reviewer.id, correlation_id=correlation)
        assessment = replace(evaluation(reviewer.id), output_contract_version="1.1", worker_definition_version_id=definition,
                             context_package_version_id=context_id)
        gate = await seed_dispatch_evidence(uow.session, assessment, [NewCheck("TASK_ACTIVE", "PASS", "INFO")], output_hash=digest)
        await runs.start(reviewer, gate, spec("worker_run.started"))
        starting = await runs.get(reviewer.id)
        assert starting is not None
        await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))
        running = await runs.get(reviewer.id)
        assert running is not None
        epic_id = await uow.session.scalar(text("SELECT epic_id FROM work.tasks WHERE id=:task"), {"task": reviewer.task_id})
        definition_id = await uow.session.scalar(text("""
            SELECT worker_definition_id FROM agents.worker_definition_versions WHERE id=:definition
        """), {"definition": definition})
        assert isinstance(epic_id, UUID) and isinstance(definition_id, UUID)
        content = await load_qa_requirement_content(
            uow.session, organization_id=ORG_A, project_id=PRJ_A, context_version_id=context_id,
            context_manifest_hash=context.content_hash, expected_evidence_refs=(evidence,),
            allowed_resources=frozenset(worker_context_resources(context)), byte_limit=16_000,
        )

    # Stub model transport, checkpoint storage and the Backend transport. The storage callback uses the real S14 writer.
    model = profile()
    rig = Rig(model)
    rig.gw.transport.script.append(ok(json.dumps({
        "outcome": "NEEDS_CLARIFICATION", "summary": "An acceptance criterion requires clarification.",
        "findings": [{"findingId": "QA-1", "classification": "FACT", "statement": "The criterion has no threshold.", "evidenceRefs": [evidence]}],
        "proposedChanges": [], "questions": ["Which threshold applies?"], "blockers": [], "limitations": ["Only the supplied version was reviewed."],
    })))
    dispatch = WorkerDispatch(reviewer.operation_id, reviewer.id, uuid4(), gate, uuid4())
    qa_input = envelope() | {
        "workerRunId": str(reviewer.id), "organizationId": str(ORG_A), "projectId": str(PRJ_A), "epicId": str(epic_id),
        "taskId": str(reviewer.task_id), "workerDefinitionId": str(definition_id), "workerRole": "QUALITY_ASSURANCE",
        "contextPackageVersionId": str(context_id), "contextChecksum": context.manifest.content_hash, "inputRefs": [evidence],
        "expectedOutputSchema": {"schemaId": "qa.output", "schemaVersion": "1"}, "correlationId": str(correlation), "attempt": 2,
        "runPurpose": "INDEPENDENT_QA", "parentWorkerRunId": str(source.id), "reviewId": str(review.id),
        "runtimeProfileVersion": WORKER_RUNTIME_PROFILE_VERSION,
    }
    platform = AsyncMock(spec=WorkerRunPlatform)
    platform.input_for.return_value = WorkerReasoningInput(
        qa_input, model.id, "TEST", "INTERNAL", "run-1", LLMLimits(100, 5), content.source_excerpts,
    )

    async def record_result(scope, payload, *, idempotency_key):
        assert scope == dispatch and idempotency_key == f"result:{reviewer.id}"
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await persist_worker_result(uow.session, contracts, running, payload, output_contracts=outputs,
                admitted_scope=WorkerResultScope(worker_run_id=reviewer.id, readiness_evaluation_id=gate, evidence=(evidence,)))

    platform.record_result.side_effect = record_result
    store = _ScopedStore()
    reasoning = WorkerReasoning(rig.gw, platform, contracts,
        lambda scope: WorkerCheckpointSaver(scope.worker_run_id, store, page_limit=8, write_wait_seconds=5))
    receipt = await reasoning.execute(dispatch)
    assert receipt.worker_run_id == reviewer.id and len(rig.calls) == 1

    platform.input_for.return_value = replace(platform.input_for.return_value, existing_result_id=receipt.worker_result_id)
    restarted = WorkerReasoning(rig.gw, platform, contracts, lambda _: pytest.fail("The Backend already stored this QA result"))
    assert await restarted.execute(dispatch) == receipt
    assert len(rig.gw.transport.calls) == 1
    platform.record_result.assert_awaited_once()

    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        finding = await record_independent_review(uow.session, review_id=review.id, reviewer_run_id=reviewer.id,
                                                  reviewer_result_id=receipt.worker_result_id, correlation_id=correlation)
    assert finding.assignment.readiness_evaluation_id == gate and finding.assignment.reviewer_context_version_id == context_id
    assert finding.evidence_refs == (UUID(evidence["versionId"]),)
    assert finding.outcome is QAOutcome.NEEDS_CLARIFICATION
    with world.connect() as connection:
        persisted = connection.execute("""
            SELECT result.payload->>'resultStatus',result.payload->'questions',result.payload->'limitations',finding.reviewer_result_id
            FROM governance.worker_review_findings finding JOIN agents.worker_results result ON result.id=finding.reviewer_result_id
            WHERE finding.review_id=%s
        """, [review.id]).fetchone()
    assert persisted == ("COMPLETED", ["Which threshold applies?"], ["Only the supplied version was reviewed."], receipt.worker_result_id)


@pytest.mark.parametrize(("reason", "result_status", "bad_evidence"), [
    (None, "COMPLETED", None), ("Conformance requires comparing the delivered artifact.", "COMPLETED", None), (None, "FAILED", None),
    (None, "COMPLETED", "objectId"), (None, "COMPLETED", "versionId"), (None, "COMPLETED", "objectType"), (None, "COMPLETED", "archived"),
    (None, "COMPLETED", "legacy_blockers"),
])
async def test_independent_review_persists_exact_findings_and_first_disclosure(world, engine_for, reason, result_status, bad_evidence):  # noqa: F811
    api = engine_for("ai_res_api")
    source = await started_run(api)
    registry = WorkerContracts.from_file(SCHEMA)
    correlation = uuid4()
    with world.connect() as connection:
        definition = seed_worker_definition_version(connection, role="QUALITY_ASSURANCE", output_schema_id="qa.output", acceptance_schema={"type": "object"})
    outputs = WorkerOutputContracts({("qa.output", "1"): {"type": "object", "required": ["outcome"],
        "properties": {"outcome": {"enum": [outcome.value for outcome in QAOutcome]}},
    }})
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        author_result = await store_worker_result(uow.session, registry, source, valid_result(source))
        qa_context, evidence_ref = await qa_context_for_test(world, uow.session)
        runs = WorkerRunRepository(uow.session)
        qa, _ = await runs.create(NewWorkerRun(
            ORG_A, PRJ_A, source.operation_id, source.task_id, definition, qa_context, "1.1", "1.1",
            derived_from_worker_run_id=source.id, derivation_reason="INDEPENDENT_REVIEW", attempt_number=2,
        ), spec("worker_run.created"))

    async def schedule(org=ORG_A, project=PRJ_A, reviewer=qa.id, fallback=reason):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(org, project)
            return await schedule_worker_review(uow.session, source_result_id=author_result, reviewer_run_id=reviewer,
                                                correlation_id=correlation, visible_result_reason=fallback)

    for denied_attempt in (schedule(ORG_B, PRJ_B), schedule(reviewer=source.id)):
        with pytest.raises(ProblemError) as denied:
            await denied_attempt
        assert denied.value.code is ErrorCode.RESOURCE_NOT_FOUND
    review, repeat = await gather(schedule(), schedule())
    assert review == repeat and review.target.result_id == author_result
    with pytest.raises(ProblemError) as changed_reason:
        await schedule(fallback="Changed explanation")
    assert changed_reason.value.code is ErrorCode.VERSION_CONFLICT

    async def disclose():
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await record_author_review_disclosure(uow.session, review_id=review.id, reviewer_run_id=qa.id, correlation_id=correlation)

    with pytest.raises(ProblemError) as not_started:
        await disclose()
    assert not_started.value.code is ErrorCode.RESOURCE_NOT_FOUND
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        with pytest.raises(IntegrityError, match="Review scope is unavailable"):
            async with uow.session.begin_nested():
                await uow.session.execute(text("""
                    INSERT INTO governance.worker_review_disclosures (review_id,organization_id,project_id,reviewer_worker_run_id)
                    VALUES (:review,:org,:project,:reviewer)
                """), {"review": review.id, "org": ORG_A, "project": PRJ_A, "reviewer": qa.id})
    digest = outputs.fingerprint(OutputContractRef(definition, "1.1", "qa.output", "1"))
    assert digest is not None
    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        assessment = replace(evaluation(qa.id), output_contract_version="1.1", worker_definition_version_id=definition,
                             context_package_version_id=qa.context_package_version_id)
        checks = [NewCheck("TASK_ACTIVE", "PASS", "INFO")]
        alternate_gate = await seed_dispatch_evidence(uow.session, assessment, checks, output_hash=digest)
        gate = await seed_dispatch_evidence(uow.session, replace(assessment, evaluation_number=2), checks, output_hash=digest)
        runs = WorkerRunRepository(uow.session)
        await runs.start(qa, gate, spec("worker_run.started"))
        starting = await runs.get(qa.id)
        assert starting is not None
        await runs.transition(starting, "RUNNING", spec("worker_run.resumed"))
        running = await runs.get(qa.id)
        assert running is not None
        with pytest.raises(IntegrityError, match="QA review must be bound before the reviewer starts"):
            async with uow.session.begin_nested():
                await uow.session.execute(text("""
                    INSERT INTO governance.worker_result_reviews (id,organization_id,project_id,source_worker_run_id,
                        source_result_id,reviewer_worker_run_id)
                    VALUES (:review,:org,:project,:source,:result,:reviewer)
                """), {"review": uuid4(), "org": ORG_A, "project": PRJ_A, "source": source.id, "result": author_result, "reviewer": qa.id})
        payload = valid_result(running, workerRole="QUALITY_ASSURANCE", outcome="PASS", resultStatus=result_status)
        supplied = evidence_ref.copy()
        if bad_evidence in {"objectId", "versionId"}:
            supplied[bad_evidence] = str(uuid4())
        elif bad_evidence == "objectType":
            supplied[bad_evidence] = "SourceVersion"
        payload["findings"][0]["evidenceRefs"] = [supplied]
        expected_evidence = UUID(evidence_ref["versionId"])
        if bad_evidence == "legacy_blockers":
            # Simulate a historical result recorded before semantic validation.
            payload["blockers"] = ["Evidence is unavailable."]
            qa_result = await runs._store_validated_result(running, "1.1", payload)
        else:
            qa_result = await store_worker_result(uow.session, registry, running, payload, output_contracts=outputs)
        wrong_gates = (alternate_gate, gate) if bad_evidence in {"objectId", "versionId", "objectType"} else (alternate_gate,)
        for inadmissible_gate in wrong_gates:
            with pytest.raises(IntegrityError, match="own started Gate"):
                async with uow.session.begin_nested():
                    await uow.session.execute(text("""
                        INSERT INTO governance.worker_review_findings (review_id,organization_id,project_id,reviewer_worker_run_id,
                            reviewer_result_id,readiness_evaluation_id,outcome,evidence_refs)
                        VALUES (:review,:org,:project,:reviewer,:result,:gate,'PASS',:evidence)
                    """), {"review": review.id, "org": ORG_A, "project": PRJ_A, "reviewer": qa.id, "result": qa_result,
                           "gate": inadmissible_gate, "evidence": [expected_evidence]})

    if reason is None:
        with pytest.raises(ProblemError) as blind:
            await disclose()
        assert blind.value.code is ErrorCode.RESOURCE_NOT_FOUND
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            with pytest.raises(IntegrityError, match="Independent findings"):
                async with uow.session.begin_nested():
                    await uow.session.execute(text("""
                        INSERT INTO governance.worker_review_disclosures (review_id,organization_id,project_id,reviewer_worker_run_id)
                        VALUES (:review,:org,:project,:reviewer)
                    """), {"review": review.id, "org": ORG_A, "project": PRJ_A, "reviewer": qa.id})
    else:
        assert await disclose() == author_result

    async def finish(result=qa_result):
        async with tenant_uow(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            return await record_independent_review(uow.session, review_id=review.id, reviewer_run_id=qa.id,
                                                   reviewer_result_id=result, correlation_id=correlation)

    with pytest.raises(ProblemError) as wrong_result:
        await finish(author_result)
    assert wrong_result.value.code is ErrorCode.RESOURCE_NOT_FOUND

    if result_status == "FAILED":
        with pytest.raises(ProblemError) as invalid_outcome:
            await finish()
        assert invalid_outcome.value.code is ErrorCode.RESOURCE_NOT_FOUND
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM governance.worker_review_findings WHERE review_id=%s", (review.id,)).fetchone() == (0,)
        return
    if bad_evidence == "legacy_blockers":
        with pytest.raises(ProblemError) as contradictory:
            await finish()
        assert contradictory.value.code is ErrorCode.VALIDATION_ERROR
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM governance.worker_review_findings WHERE review_id=%s", (review.id,)).fetchone() == (0,)
        return
    if bad_evidence is not None:
        if bad_evidence == "archived":
            with world.connect() as connection:
                connection.execute("UPDATE requirements.requirements SET status='ARCHIVED', row_version=row_version+1 WHERE id=%s",
                                   (UUID(evidence_ref["objectId"]),))
        with pytest.raises(ProblemError) as outside_context:
            await finish()
        assert outside_context.value.code is ErrorCode.ACCESS_DENIED
        with world.connect() as connection:
            assert connection.execute("SELECT count(*) FROM governance.worker_review_findings WHERE review_id=%s", (review.id,)).fetchone() == (0,)
        if bad_evidence == "archived":
            async with tenant_uow(api) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                await uow.session.execute(text("""
                    INSERT INTO governance.worker_review_findings (review_id,organization_id,project_id,reviewer_worker_run_id,
                        reviewer_result_id,readiness_evaluation_id,outcome,evidence_refs)
                    VALUES (:review,:org,:project,:reviewer,:result,:gate,'PASS',:evidence)
                """), {"review": review.id, "org": ORG_A, "project": PRJ_A, "reviewer": qa.id, "result": qa_result,
                       "gate": gate, "evidence": [expected_evidence]})
            with pytest.raises(ProblemError) as stale_blind_evidence:
                await disclose()
            assert stale_blind_evidence.value.code is ErrorCode.ACCESS_DENIED
            with world.connect() as connection:
                assert connection.execute("SELECT count(*) FROM governance.worker_review_disclosures WHERE review_id=%s",
                                          (review.id,)).fetchone() == (0,)
                assert connection.execute("""
                    SELECT count(*) FROM audit.audit_events WHERE object_id=%s AND action='WORKER_REVIEW_AUTHOR_DISCLOSED'
                """, (review.id,)).fetchone() == (0,)
        return

    independent, repeated = await gather(finish(), finish())
    assert independent == repeated
    assert independent.assignment.readiness_evaluation_id == gate and independent.evidence_refs == (expected_evidence,)
    assert await disclose() == await disclose() == author_result
    recorded = await finish()
    assert recorded.author_disclosed_at is not None
    assert (recorded.findings_recorded_at < recorded.author_disclosed_at) is (reason is None)
    verdict = evaluate_verification(review.target, VerificationMode.CRITICAL, RiskTier.HIGH,
        manager=ManagerVerification(review.target, True, (expected_evidence,)), assignment=recorded.assignment, qa=recorded)
    assert verdict.status is VerificationStatus.VERIFIED

    with world.connect() as connection:
        assert connection.execute("SELECT count(*) FROM governance.worker_review_findings WHERE review_id=%s", (review.id,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM governance.worker_review_disclosures WHERE review_id=%s", (review.id,)).fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM audit.audit_events WHERE object_id=%s AND correlation_id=%s",
                                  (review.id, correlation)).fetchone() == (3,)
        assert connection.execute("SELECT count(*) FROM agents.worker_results WHERE id=%s AND worker_run_id=%s",
                                  (author_result, source.id)).fetchone() == (1,)
        assert connection.execute("""
            SELECT has_table_privilege('ai_res_worker_platform_api','governance.worker_review_findings','SELECT,INSERT')
        """).fetchone() == (False,)


async def test_independent_review_is_not_persisted_if_atomic_audit_fails(world, engine_for, monkeypatch):  # noqa: F811
    api = engine_for("ai_res_api")
    source = await started_run(api)
    with world.connect() as connection:
        definition = seed_worker_definition_version(connection, role="QUALITY_ASSURANCE")

    async def unavailable(*args, **kwargs):
        raise RuntimeError("Audit unavailable")

    async with tenant_uow(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        result = await store_worker_result(uow.session, WorkerContracts.from_file(SCHEMA), source, valid_result(source))
        qa, _ = await WorkerRunRepository(uow.session).create(NewWorkerRun(
            ORG_A, PRJ_A, source.operation_id, source.task_id, definition, uuid4(), "1.1", "1.1",
            derived_from_worker_run_id=source.id, derivation_reason="INDEPENDENT_REVIEW", attempt_number=2,
        ), spec("worker_run.created"))
        monkeypatch.setattr(SqlAuditWriter, "write", unavailable)
        with pytest.raises(RuntimeError, match="Audit unavailable"):
            await schedule_worker_review(uow.session, source_result_id=result, reviewer_run_id=qa.id, correlation_id=uuid4())
        assert await uow.session.scalar(text("SELECT count(*) FROM governance.worker_result_reviews")) == 0


def test_worker_review_upgrade_preserves_existing_version_review(empty_db, upgrade):
    upgrade("8e134a0dc95f")
    org, project, requirement, version, review, reviewer = (uuid4() for _ in range(6))
    with empty_db.connect() as connection, connection.transaction():
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES(%s,'Legacy organization')", (org,))
        connection.execute("INSERT INTO project.projects(id,organization_id,name,project_type) VALUES(%s,%s,'Legacy project','GREENFIELD')",
                           (project, org))
        connection.execute("""
            INSERT INTO requirements.requirements(id,organization_id,project_id,display_number,last_version_number)
            VALUES(%s,%s,%s,1,1)
        """, (requirement, org, project))
        connection.execute("""
            INSERT INTO requirements.requirement_versions(id,organization_id,project_id,requirement_id,version_number,requirement_type,statement,author_type)
            VALUES(%s,%s,%s,%s,1,'FR','Existing reviewed requirement','USER')
        """, (version, org, project, requirement))
        connection.execute("""
            INSERT INTO governance.reviews(id,organization_id,project_id,requirement_version_id,reviewer_type,reviewer_id,outcome)
            VALUES(%s,%s,%s,%s,'USER',%s,'NO_FINDINGS')
        """, (review, org, project, version, reviewer))
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("SELECT id,requirement_version_id,reviewer_id,outcome FROM governance.reviews").fetchone() == (
            review, version, reviewer, "NO_FINDINGS",
        )
        assert connection.execute("SELECT count(*) FROM governance.worker_result_reviews").fetchone() == (0,)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []
