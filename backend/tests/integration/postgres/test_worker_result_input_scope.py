"""A Result may cite only exact references bound to the first Worker input."""

import json
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.worker_result_input_scope import record_worker_result_input_scope
from ai_res.db.engine import create_runtime_engine
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.worker_runs.repository import WorkerRunRepository
from ai_res.orchestration.worker_execution import WorkerDispatch
from ai_res.platform.clock import utc_now
from ai_res.platform.config import load_settings
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.worker_contracts import WorkerContracts
from ai_res.worker_contracts.models import QAOutcome
from ai_res.worker_contracts.output import OutputContractRef, WorkerOutputContracts
from tests.unit.test_worker_contracts import SCHEMA, envelope

from .conftest import seed_worker_definition_version
from .test_repositories import ORG_A, PRJ_A, WDV, engine_for, spec, world  # noqa: F401
from .test_worker_checkpoint_authority import _assigned_worker
from .test_worker_result_service import started_run, store_worker_result, valid_result

pytestmark = pytest.mark.postgres


async def _scenario(
    database, api, *, additional_actions=(), output_hash=None, include_evidence=True,
    definition_version_id=WDV, qa_source: tuple[UUID, UUID] | None = None, forged_context_object=False,
    existing_epic_id: UUID | None = None, namespace: str = "fixture", native_start_request: UUID | None = None, native_source=None,
):
    dispatch, workflow_run, lease = await _assigned_worker(
        database, api, None, additional_actions=additional_actions, output_hash=output_hash, include_evidence=include_evidence,
        definition_version_id=definition_version_id, qa_source=qa_source, forged_context_object=forged_context_object,
        existing_epic_id=existing_epic_id, namespace=namespace, native_source=native_source,
    )
    if native_source is not None:
        assert native_start_request is None
        digest = await native_source.admit(dispatch, workflow_run)
    else:
        digest = b"e" * 32
        with database.connect("ai_res_platform_api") as connection, connection.transaction():
            if native_start_request is not None:
                connection.execute("""
                    SELECT set_config('app.worker_native_start_request_id',%s,true),
                           set_config('app.worker_native_start_stamp','7',true)
                """, (str(native_start_request),))
            assert connection.execute("""
                SELECT platform.register_worker_activity(%s,%s,%s,%s,%s,%s,%s,%s,%s,20,1)
            """, (dispatch.assignment_id, dispatch.operation_id, workflow_run, dispatch.worker_run_id, dispatch.readiness_evaluation_id,
                  dispatch.run_grant_id, namespace, f"worker-run-{dispatch.worker_run_id}", digest)).fetchone() == (True,)
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        found = (await uow.session.execute(text("""
            SELECT w.task_id,w.context_package_version_id,d.worker_definition_id,def.worker_role,t.epic_id,
                d.output_schema_id,d.output_schema_version,p.correlation_id,e.plan_version_id,review.id AS review_id
            FROM agents.worker_runs w
            JOIN work.tasks t ON t.id=w.task_id
            JOIN agents.worker_definition_versions d ON d.id=w.worker_definition_version_id
            JOIN agents.worker_definitions def ON def.id=d.worker_definition_id
            JOIN execution.readiness_evaluations e ON e.id=w.latest_readiness_evaluation_id
            JOIN platform.worker_dispatch_assignments a ON a.id=:assignment
            JOIN platform.operation_execution_assignments p ON p.id=a.operation_assignment_id
            LEFT JOIN governance.worker_result_reviews review ON review.reviewer_worker_run_id=w.id
            WHERE w.id=:run
        """), {"run": dispatch.worker_run_id, "assignment": dispatch.assignment_id})).one()
        context = await ContextRepository(uow.session).load(ORG_A, PRJ_A, found.context_package_version_id)
        item, = context.manifest.items
    reference = {"objectType": "RequirementVersion", "objectId": str(item.object_id), "versionId": str(item.ref.version_id),
                 "checksum": item.content_digest}
    payload = envelope() | {
        "workerRunId": str(dispatch.worker_run_id), "organizationId": str(ORG_A), "projectId": str(PRJ_A), "taskId": str(found.task_id),
        "contextPackageVersionId": str(context.version_id), "contextChecksum": context.content_hash, "workerRole": found.worker_role,
        "workerDefinitionId": str(found.worker_definition_id), "epicId": str(found.epic_id), "correlationId": str(found.correlation_id),
        "planVersionId": str(found.plan_version_id) if found.plan_version_id else None, "inputRefs": [reference],
        "expectedOutputSchema": {"schemaId": found.output_schema_id, "schemaVersion": found.output_schema_version},
    }
    if qa_source is not None:
        assert isinstance(found.review_id, UUID)
        payload.update(runPurpose="INDEPENDENT_QA", parentWorkerRunId=str(qa_source[0]), reviewId=str(found.review_id))
    return dispatch, lease, digest, payload


async def _start_from_native_receipt(session: AsyncSession, dispatch: WorkerDispatch, lease: UUID, digest: bytes) -> None:
    runs = WorkerRunRepository(session)
    waiting = await runs.get(dispatch.worker_run_id)
    assert waiting is not None
    await session.execute(text("""
        SELECT set_config('app.revalidated_worker_dispatch_lease',:lease,true),
               set_config('app.worker_start_assignment',:assignment,true),
               set_config('app.worker_start_token_digest',:digest,true)
    """), {"lease": str(lease), "assignment": str(dispatch.assignment_id), "digest": digest.hex()})
    await runs.start(waiting, dispatch.readiness_evaluation_id, spec("worker_run.started"))


def _resume_from_native_receipt(database, dispatch: WorkerDispatch, digest: bytes):
    with database.connect("ai_res_worker_platform_api") as connection:
        return connection.execute("""
            SELECT organization_id,project_id,correlation_id,result_id FROM platform.lock_worker_input_resume(%s,%s,%s,%s,%s,%s,%s)
        """, (dispatch.assignment_id, dispatch.operation_id, dispatch.worker_run_id, dispatch.readiness_evaluation_id,
              dispatch.run_grant_id, digest, utc_now() + timedelta(seconds=30))).fetchall()


async def _insert_qa_admission_scope(session: AsyncSession, dispatch: WorkerDispatch, context_id: UUID, evidence, review_id: UUID | None):
    await session.execute(text("""
        INSERT INTO execution.worker_result_input_scopes(
            worker_run_id,organization_id,project_id,assignment_id,evaluation_id,context_version_id,evidence,qa_review_id
        ) VALUES (:run,:org,:project,:assignment,:evaluation,:context,CAST(:evidence AS jsonb),:review)
    """), {
        "run": dispatch.worker_run_id, "org": ORG_A, "project": PRJ_A, "assignment": dispatch.assignment_id,
        "evaluation": dispatch.readiness_evaluation_id, "context": context_id, "evidence": json.dumps(evidence), "review": review_id,
    })


async def test_result_input_scope_requires_exact_envelope_and_first_start_transaction(world, engine_for):  # noqa: F811
    api = create_session_factory(engine_for("ai_res_api"))
    worker = create_session_factory(engine_for("ai_res_worker_platform_api"))
    dispatch, lease, digest, payload = await _scenario(world, api)
    contracts = WorkerContracts.from_file(SCHEMA)

    with pytest.raises(IntegrityError, match="first WorkerRun start"):
        async with UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await record_worker_result_input_scope(uow.session, dispatch, contracts, payload)
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        bad_ref = payload["inputRefs"][0] | {"objectId": str(uuid4())}
        with pytest.raises(ProblemError) as foreign:
            await record_worker_result_input_scope(uow.session, dispatch, contracts, payload | {"inputRefs": [bad_ref]})
        assert foreign.value.code is ErrorCode.ACCESS_DENIED
        with pytest.raises(ProblemError) as identity:
            await record_worker_result_input_scope(uow.session, dispatch, contracts, payload | {"taskId": str(uuid4())})
        assert identity.value.code is ErrorCode.ACCESS_DENIED
        with pytest.raises(ProblemError) as unexpected_review:
            await record_worker_result_input_scope(uow.session, dispatch, contracts, payload | {"reviewId": str(uuid4())})
        assert unexpected_review.value.code is ErrorCode.ACCESS_DENIED
        await record_worker_result_input_scope(uow.session, dispatch, contracts, payload)
        await _start_from_native_receipt(uow.session, dispatch, lease, digest)

    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        scope = (await uow.session.execute(text("""
            SELECT evidence,qa_review_id FROM execution.worker_result_input_scopes WHERE worker_run_id=:run
        """), {"run": dispatch.worker_run_id})).one()
        assert scope == (payload["inputRefs"], None)
        with pytest.raises(ProblemError) as late:
            await record_worker_result_input_scope(uow.session, dispatch, contracts, payload)
        assert late.value.code is ErrorCode.ACCESS_DENIED
    with pytest.raises(ProgrammingError):
        async with UnitOfWork(worker) as uow:
            await uow.session.execute(text("SELECT * FROM execution.worker_result_input_scopes"))


async def _qa_scenario(database, api_engine, api, contracts, *, forged_context_object=False):
    author = await started_run(api_engine)
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        author_result_id = await store_worker_result(uow.session, contracts, author, valid_result(author))
        result_hash = await uow.session.scalar(text("SELECT encode(payload_hash,'hex') FROM agents.worker_results WHERE id=:result"),
                                               {"result": author_result_id})
        await WorkerRunRepository(uow.session).transition(author, "RESULT_SUBMITTED", spec("worker_run.result_submitted", data={
            "resultRef": str(author_result_id), "outputContractVersion": "1.1", "contentChecksum": result_hash,
        }), result_ref={"id": str(author_result_id)})
    with database.connect() as connection:
        definition = seed_worker_definition_version(connection, role="QUALITY_ASSURANCE", output_schema_id="qa.output")
    outputs = WorkerOutputContracts({("qa.output", "1"): {
        "type": "object", "required": ["outcome"], "properties": {"outcome": {"enum": list(QAOutcome)}},
    }})
    output_hash = outputs.fingerprint(OutputContractRef(definition, "1.1", "qa.output", "1"))
    assert output_hash is not None
    attempt = await _scenario(
        database, api, definition_version_id=definition, qa_source=(author.id, author_result_id), output_hash=output_hash,
        forged_context_object=forged_context_object,
    )
    return author.id, author_result_id, attempt


async def test_native_qa_first_start_requires_exact_review_lineage_and_admitted_evidence(world, engine_for):  # noqa: F811
    api_engine = engine_for("ai_res_api")
    api = create_session_factory(api_engine)
    contracts = WorkerContracts.from_file(SCHEMA)
    author_id, author_result_id, (dispatch, lease, digest, payload) = await _qa_scenario(world, api_engine, api, contracts)
    disguised = dict(payload, runPurpose="PRIMARY")
    del disguised["parentWorkerRunId"], disguised["reviewId"]
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        for invalid in (
            payload | {"parentWorkerRunId": str(uuid4())}, payload | {"reviewId": str(uuid4())},
            payload | {"inputRefs": []}, disguised,
        ):
            with pytest.raises(ProblemError) as denied:
                await record_worker_result_input_scope(uow.session, dispatch, contracts, invalid)
            assert denied.value.code is ErrorCode.ACCESS_DENIED
        for sql_review, evidence in ((None, payload["inputRefs"]), (uuid4(), payload["inputRefs"]), (UUID(payload["reviewId"]), [])):
            with pytest.raises(IntegrityError, match="Independent QA"):
                async with uow.session.begin_nested():
                    await _insert_qa_admission_scope(uow.session, dispatch, UUID(payload["contextPackageVersionId"]), evidence, sql_review)
        with pytest.raises(IntegrityError, match="Independent QA"):
            async with uow.session.begin_nested():
                await _start_from_native_receipt(uow.session, dispatch, lease, digest)
                await uow.session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        await record_worker_result_input_scope(uow.session, dispatch, contracts, payload)
        await _start_from_native_receipt(uow.session, dispatch, lease, digest)

    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        bound = (await uow.session.execute(text("""
            SELECT scope.evidence,scope.qa_review_id,review.source_worker_run_id,review.source_result_id,
                   reviewer.status, reviewer.started_with_readiness_evaluation_id
            FROM execution.worker_result_input_scopes scope
            JOIN governance.worker_result_reviews review ON review.id=scope.qa_review_id
            JOIN agents.worker_runs reviewer ON reviewer.id=scope.worker_run_id
            WHERE scope.worker_run_id=:run
        """), {"run": dispatch.worker_run_id})).one()
        assert bound == (payload["inputRefs"], UUID(payload["reviewId"]), author_id, author_result_id, "STARTING", dispatch.readiness_evaluation_id)
    assert _resume_from_native_receipt(world, dispatch, digest) == [(ORG_A, PRJ_A, UUID(payload["correlationId"]), None)]


async def test_native_qa_raw_scope_rejects_a_manifest_object_mismatch(world, engine_for):  # noqa: F811
    api_engine = engine_for("ai_res_api")
    api = create_session_factory(api_engine)
    contracts = WorkerContracts.from_file(SCHEMA)
    _, _, (dispatch, _, _, payload) = await _qa_scenario(world, api_engine, api, contracts, forged_context_object=True)
    reference, = payload["inputRefs"]
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        actual = (await uow.session.execute(text("""
            SELECT version.requirement_id,root.status FROM requirements.requirement_versions version
            JOIN requirements.requirements root ON root.id=version.requirement_id
            WHERE version.id=:version
        """), {"version": UUID(reference["versionId"])})).one()
        assert actual.status == "ACTIVE" and str(actual.requirement_id) != reference["objectId"]
        with pytest.raises(IntegrityError, match="Independent QA evidence does not match the admitted Context versions"):
            async with uow.session.begin_nested():
                await _insert_qa_admission_scope(
                    uow.session, dispatch, UUID(payload["contextPackageVersionId"]), payload["inputRefs"], UUID(payload["reviewId"]),
                )


@pytest.mark.parametrize("independent_qa", [False, True])
async def test_qa_scope_upgrade_preserves_old_input_and_closes_only_unbound_qa_resume(empty_db, upgrade, tmp_path, independent_qa):
    upgrade("739ec0da0095")
    signature = "platform.resolve_worker_input_resume(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)"
    configuration = "SELECT oid,proowner,proacl,prosecdef,proconfig,provolatile FROM pg_proc WHERE oid=%s::regprocedure"
    scope_query = """SELECT organization_id,project_id,worker_run_id,assignment_id,evaluation_id,context_version_id,evidence
        FROM execution.worker_result_input_scopes WHERE worker_run_id=%s"""
    with empty_db.connect() as connection:
        previous_configuration = connection.execute(configuration, [signature]).fetchone()
        assert previous_configuration is not None
        connection.execute("INSERT INTO organization.organizations (id,name) VALUES (%s,'Prior organization')", [ORG_A])
        connection.execute("INSERT INTO project.projects (id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')",
                           [PRJ_A, ORG_A])
        seed_worker_definition_version(connection, vid=WDV, acceptance_schema={"type": "object"})

    password_file = tmp_path / "api_pw"
    password_file.write_text(empty_db.passwords["ai_res_api"])
    api_engine = create_runtime_engine(load_settings({
        "AI_RES_ENVIRONMENT": "test", "AI_RES_DB_HOST": empty_db.host, "AI_RES_DB_PORT": str(empty_db.port),
        "AI_RES_DB_USER": "ai_res_api", "AI_RES_DB_PASSWORD_FILE": str(password_file), "AI_RES_DB_SSLMODE": "disable",
    }))
    api = create_session_factory(api_engine)
    try:
        if independent_qa:
            _, _, (dispatch, lease, digest, payload) = await _qa_scenario(empty_db, api_engine, api, WorkerContracts.from_file(SCHEMA))
        else:
            dispatch, lease, digest, payload = await _scenario(empty_db, api)
        async with UnitOfWork(api) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            await uow.session.execute(text("""
                INSERT INTO execution.worker_result_input_scopes(
                    worker_run_id,organization_id,project_id,assignment_id,evaluation_id,context_version_id,evidence
                ) VALUES (:run,:org,:project,:assignment,:evaluation,:context,CAST(:evidence AS jsonb))
            """), {"run": dispatch.worker_run_id, "org": ORG_A, "project": PRJ_A, "assignment": dispatch.assignment_id,
                   "evaluation": dispatch.readiness_evaluation_id, "context": payload["contextPackageVersionId"],
                   "evidence": json.dumps(payload["inputRefs"])})
            await _start_from_native_receipt(uow.session, dispatch, lease, digest)
        with empty_db.connect() as connection:
            previous_scope = connection.execute(scope_query, [dispatch.worker_run_id]).fetchone()
            assert previous_scope is not None
        admitted = [(ORG_A, PRJ_A, UUID(payload["correlationId"]), None)]
        assert _resume_from_native_receipt(empty_db, dispatch, digest) == admitted
    finally:
        await api_engine.dispose()

    upgrade("6ab2f09c0096")
    with empty_db.connect() as connection:
        assert connection.execute(configuration, [signature]).fetchone() == previous_configuration
        assert connection.execute(scope_query.replace("context_version_id,evidence", "context_version_id,evidence,qa_review_id"),
                                  [dispatch.worker_run_id]).fetchone() == (*previous_scope, None)
        assert connection.execute("""
            SELECT has_function_privilege('ai_res_worker_platform_api',%s,'EXECUTE'),
                   has_function_privilege('ai_res_api',%s,'EXECUTE'),
                   has_table_privilege('ai_res_worker_platform_api','execution.worker_result_input_scopes','SELECT')
        """, [signature, signature]).fetchone() == (True, False, False)
    assert _resume_from_native_receipt(empty_db, dispatch, digest) == ([] if independent_qa else admitted)

    upgrade("c9a3277b0097")
    with empty_db.connect() as connection:
        reader = "platform.read_worker_qa_delivery(uuid,uuid,uuid,uuid,uuid,bytea,timestamptz)"
        assert connection.execute("SELECT to_regprocedure(%s)", [reader]).fetchone() == (None,)
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute(configuration, [signature]).fetchone() == previous_configuration
        assert connection.execute(scope_query.replace("context_version_id,evidence", "context_version_id,evidence,qa_review_id,qa_envelope"),
                                  [dispatch.worker_run_id]).fetchone() == (*previous_scope, None, None)
    with empty_db.connect("ai_res_worker_platform_api") as connection:
        assert connection.execute("""
            SELECT * FROM platform.read_admitted_worker_qa_input(%s,%s,%s,%s,%s,%s,clock_timestamp()+interval '30 seconds')
        """, [dispatch.assignment_id, dispatch.operation_id, dispatch.worker_run_id, dispatch.readiness_evaluation_id,
              dispatch.run_grant_id, digest]).fetchall() == []
        assert connection.execute("""
            SELECT * FROM platform.read_worker_qa_delivery(%s,%s,%s,%s,%s,%s,clock_timestamp()+interval '30 seconds')
        """, [dispatch.assignment_id, dispatch.operation_id, dispatch.worker_run_id, dispatch.readiness_evaluation_id,
              dispatch.run_grant_id, digest]).fetchall() == []
    assert _resume_from_native_receipt(empty_db, dispatch, digest) == ([] if independent_qa else admitted)


@pytest.mark.parametrize("archived", [False, True])
async def test_unavailable_evidence_cannot_be_bound_by_application_or_sql(world, engine_for, archived):  # noqa: F811
    api = create_session_factory(engine_for("ai_res_api"))
    dispatch, _, _, payload = await _scenario(world, api, include_evidence=archived)
    if archived:
        with world.connect() as connection:
            connection.execute(
                "UPDATE requirements.requirements SET status='ARCHIVED',row_version=row_version+1 WHERE id=%s",
                (payload["inputRefs"][0]["objectId"],),
            )
    async with UnitOfWork(api) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        with pytest.raises(ProblemError) as denied:
            await record_worker_result_input_scope(uow.session, dispatch, WorkerContracts.from_file(SCHEMA), payload)
        assert denied.value.code is ErrorCode.ACCESS_DENIED
        guard_error = "unavailable Context resource" if archived else "does not match sealed Worker input"
        with pytest.raises(IntegrityError, match=guard_error):
            async with uow.session.begin_nested():
                await uow.session.execute(text("""
                    INSERT INTO execution.worker_result_input_scopes(
                        worker_run_id,organization_id,project_id,assignment_id,evaluation_id,context_version_id,evidence
                    ) VALUES (:run,:org,:project,:assignment,:evaluation,:context,CAST(:evidence AS jsonb))
                """), {
                    "run": dispatch.worker_run_id, "org": ORG_A, "project": PRJ_A, "assignment": dispatch.assignment_id,
                    "evaluation": dispatch.readiness_evaluation_id, "context": payload["contextPackageVersionId"],
                    "evidence": json.dumps(payload["inputRefs"]),
                })
