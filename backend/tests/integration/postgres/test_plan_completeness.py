"""Task-scoped completeness facts over current Unknown/Conflict records."""

import asyncio
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from sqlalchemy import text

from ai_res.platform.problems import ErrorCode, ProblemError

from .conftest import run_audit
from .test_model_admission_lifecycle import wait_blocked
from .test_plan_worker_grant_policy import _policy_fixture
from .test_repositories import ORG_A, ORG_B, PRJ_A, PRJ_B, engine_for, tenant_uow, world  # noqa: F401

pytestmark = pytest.mark.postgres


def _insert(connection, *, kind="unknown", organization_id=ORG_A, project_id=PRJ_A, task_id=None, refs=(), status=None):
    identifier = uuid4()
    if kind == "unknown":
        connection.execute("""
            INSERT INTO decisions.unknowns(id,organization_id,project_id,task_id,title,status,information_gap,affected_refs)
            VALUES (%s,%s,%s,%s,'Pending input',%s,'Missing evidence',%s)
        """, (identifier, organization_id, project_id, task_id, status or "OPEN", Jsonb(list(refs))))
    else:
        connection.execute("""
            INSERT INTO decisions.conflicts(id,organization_id,project_id,task_id,title,status,conflicting_refs)
            VALUES (%s,%s,%s,%s,'Conflicting input',%s,%s)
        """, (identifier, organization_id, project_id, task_id, status or "DETECTED", Jsonb(list(refs))))
    return identifier


async def _load(engine, task_id, context):
    from ai_res.application.plan_completeness import load_plan_completeness
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_A, PRJ_A)
        return await load_plan_completeness(uow.session, organization_id=ORG_A, project_id=PRJ_A, task_id=task_id, context=context)


async def test_completeness_tracks_only_dependent_registered_records(world, engine_for):  # noqa: F811
    engine, _, run, context, _, _, _ = await _policy_fixture(world, engine_for)
    empty = await _load(engine, run.task_id, context)
    assert empty.ready and empty.authority_available and empty.blockers == ()
    with world.connect() as connection:
        unrelated = _insert(connection, refs=({"objectType": "Task", "objectId": str(uuid4())},))
        foreign = _insert(connection, organization_id=ORG_B, project_id=PRJ_B)
    unchanged = await _load(engine, run.task_id, context)
    assert unchanged == empty
    with world.connect() as connection:
        blocking = _insert(connection, task_id=run.task_id)
    blocked = await _load(engine, run.task_id, context)
    assert not blocked.ready and blocked.authority_available
    assert [(ref.kind, ref.id) for ref in blocked.blockers] == [("UNKNOWN_ITEM", blocking)]
    assert blocked.snapshot_hash != empty.snapshot_hash
    assert str(unrelated) not in repr(blocked) and str(foreign) not in repr(blocked)


@pytest.mark.parametrize("kind,resolved", [("unknown", "RESOLVED"), ("unknown", "CLOSED"), ("conflict", "RESOLVED")])
async def test_completeness_uses_exact_context_input_and_preserves_resolution_history(world, engine_for, kind, resolved):  # noqa: F811
    from ai_res.application.context import context_evidence_refs
    engine, _, run, context, _, _, _ = await _policy_fixture(world, engine_for)
    refs = context_evidence_refs(context)
    if kind == "conflict":
        refs.append({"objectType": "Task", "objectId": str(uuid4())})
    with world.connect() as connection:
        identifier = _insert(connection, kind=kind, refs=refs)
    blocked = await _load(engine, run.task_id, context)
    assert not blocked.ready and blocked.authority_available and blocked.blockers[0].id == identifier
    table = "decisions.unknowns" if kind == "unknown" else "decisions.conflicts"
    with world.connect() as connection:
        connection.execute(f"UPDATE {table} SET status=%s,row_version=row_version+1 WHERE id=%s", (resolved, identifier))  # noqa: S608
    resolved_facts = await _load(engine, run.task_id, context)
    assert resolved_facts.ready and resolved_facts.snapshot_hash != blocked.snapshot_hash


@pytest.mark.parametrize("status", ["OPEN", "INVESTIGATING", "ACCEPTED_AS_LIMITATION", "UNRECOGNIZED"])
async def test_completeness_never_assumes_open_or_limited_input_is_ready(world, engine_for, status):  # noqa: F811
    engine, _, run, context, _, _, _ = await _policy_fixture(world, engine_for)
    with world.connect() as connection:
        _insert(connection, task_id=run.task_id, status=status)
    assert not (await _load(engine, run.task_id, context)).ready


@pytest.mark.parametrize("refs", [(), ({"id": 1},), ({"objectType": "Task", "objectId": "not-a-uuid"},)])
async def test_unscoped_ambiguous_refs_do_not_prove_completeness(world, engine_for, refs):  # noqa: F811
    engine, _, run, context, _, _, _ = await _policy_fixture(world, engine_for)
    with world.connect() as connection:
        _insert(connection, refs=refs)
    facts = await _load(engine, run.task_id, context)
    assert not facts.ready and not facts.authority_available


@pytest.mark.parametrize("mismatch", ["missing_version", "wrong_object"])
async def test_version_reference_must_preserve_its_real_tenant_object_binding(world, engine_for, mismatch):  # noqa: F811
    from ai_res.application.context import context_evidence_refs
    engine, _, run, context, _, _, _ = await _policy_fixture(world, engine_for)
    reference = context_evidence_refs(context)[0]
    reference["versionId" if mismatch == "missing_version" else "objectId"] = str(uuid4())
    with world.connect() as connection:
        _insert(connection, refs=(reference,))
    facts = await _load(engine, run.task_id, context)
    assert not facts.ready and not facts.authority_available


async def test_valid_unrelated_version_reference_stays_outside_the_task_basis(world, engine_for):  # noqa: F811
    from ai_res.application.context import context_evidence_refs
    engine, _, run, context, _, _, _ = await _policy_fixture(world, engine_for)
    _, _, _, unrelated, _, _, _ = await _policy_fixture(world, engine_for, fixture_number=2)
    prior = await _load(engine, run.task_id, context)
    with world.connect() as connection:
        _insert(connection, refs=context_evidence_refs(unrelated))
    assert await _load(engine, run.task_id, context) == prior


@pytest.mark.parametrize("kind", ["unknown", "conflict"])
async def test_completeness_fence_protects_empty_scan_from_phantom_insert(world, engine_for, kind):  # noqa: F811
    from ai_res.application.plan_completeness import load_plan_completeness
    engine, _, run, context, _, _, _ = await _policy_fixture(world, engine_for)
    action = None
    with world.connect() as writer:
        writer.execute("SET statement_timeout='10s'")
        try:
            async with tenant_uow(engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                facts = await load_plan_completeness(uow.session, organization_id=ORG_A, project_id=PRJ_A, task_id=run.task_id, context=context)
                assert facts.ready
                refs = ({"objectType": "Task", "objectId": str(run.task_id)}, {"objectType": "Task", "objectId": str(uuid4())})
                action = asyncio.create_task(asyncio.to_thread(_insert, writer, kind=kind, refs=refs))
                await wait_blocked(world, writer.info.backend_pid, action)
        finally:
            if action is not None:
                await action
    assert not (await _load(engine, run.task_id, context)).ready


@pytest.mark.parametrize("commit", [True, False])
async def test_completeness_refreshes_after_pending_insert_commits_or_rolls_back(world, engine_for, commit):  # noqa: F811
    from ai_res.application.plan_completeness import load_plan_completeness
    engine, _, run, context, _, _, _ = await _policy_fixture(world, engine_for)
    backend_pid, entered = [], asyncio.Event()

    async def read():
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            backend_pid.append(await uow.session.scalar(text("SELECT pg_backend_pid()")))
            entered.set()
            return await load_plan_completeness(uow.session, organization_id=ORG_A, project_id=PRJ_A, task_id=run.task_id, context=context)

    with world.connect(autocommit=False) as writer:
        _insert(writer, task_id=run.task_id)
        action = asyncio.create_task(read())
        try:
            await asyncio.wait_for(entered.wait(), 5)
            await wait_blocked(world, backend_pid[0], action)
        finally:
            writer.commit() if commit else writer.rollback()
            facts = await action
    assert facts.ready is not commit


@pytest.mark.parametrize("invalid", ["trigger", "isolation"])
async def test_completeness_requires_live_trigger_and_read_committed(world, engine_for, invalid):  # noqa: F811
    from ai_res.application.plan_completeness import load_plan_completeness
    engine, _, run, context, _, _, _ = await _policy_fixture(world, engine_for)
    if invalid == "trigger":
        with world.connect() as connection:
            connection.execute("ALTER TABLE decisions.unknowns DISABLE TRIGGER trg_unknowns_plan_completeness")
    async with tenant_uow(engine) as uow:
        if invalid == "isolation":
            await uow.session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
        await uow.with_tenant(ORG_A, PRJ_A)
        with pytest.raises(ProblemError) as error:
            await load_plan_completeness(uow.session, organization_id=ORG_A, project_id=PRJ_A, task_id=run.task_id, context=context)
    assert error.value.code is ErrorCode.DEPENDENCY_UNAVAILABLE


async def test_completeness_rejects_scope_without_matching_tenant_context(world, engine_for):  # noqa: F811
    from ai_res.application.plan_completeness import load_plan_completeness
    engine, _, run, context, _, _, _ = await _policy_fixture(world, engine_for)
    async with tenant_uow(engine) as uow:
        await uow.with_tenant(ORG_B, PRJ_B)
        with pytest.raises(ProblemError) as error:
            await load_plan_completeness(uow.session, organization_id=ORG_A, project_id=PRJ_A, task_id=run.task_id, context=context)
    assert error.value.code is ErrorCode.RESOURCE_NOT_FOUND


async def test_completeness_serializes_resolution_with_the_read_transaction(world, engine_for):  # noqa: F811
    from ai_res.application.plan_completeness import load_plan_completeness
    engine, _, run, context, _, _, _ = await _policy_fixture(world, engine_for)
    with world.connect() as connection:
        identifier = _insert(connection, task_id=run.task_id)
    action = None
    with world.connect() as writer:
        writer.execute("SET statement_timeout='10s'")
        try:
            async with tenant_uow(engine) as uow:
                await uow.with_tenant(ORG_A, PRJ_A)
                facts = await load_plan_completeness(uow.session, organization_id=ORG_A, project_id=PRJ_A, task_id=run.task_id, context=context)
                assert not facts.ready
                action = asyncio.create_task(asyncio.to_thread(writer.execute, """
                    UPDATE decisions.unknowns SET status='RESOLVED',row_version=row_version+1 WHERE id=%s
                """, (identifier,)))
                await wait_blocked(world, writer.info.backend_pid, action)
        finally:
            if action is not None:
                await action
    assert (await _load(engine, run.task_id, context)).ready


def test_completeness_fence_preserves_existing_runtime_writes_and_privileges(world):  # noqa: F811
    with world.connect("ai_res_api", autocommit=False) as api:
        api.execute("SELECT set_config('app.organization_id',%s,true),set_config('app.project_id',%s,true)", (str(ORG_A), str(PRJ_A)))
        identifier = _insert(api)
        api.execute("UPDATE decisions.unknowns SET status='RESOLVED',row_version=row_version+1 WHERE id=%s", (identifier,))
        api.commit()
    with world.connect() as connection:
        assert connection.execute("""
            SELECT pg_get_userbyid(proowner),prosecdef,proconfig FROM pg_proc
            WHERE oid='decisions.fence_plan_completeness()'::regprocedure
        """).fetchone() == ("ai_res_owner", False, ["search_path=pg_catalog"])
        assert connection.execute("SELECT status FROM decisions.unknowns WHERE id=%s", (identifier,)).fetchone() == ("RESOLVED",)
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_completeness_upgrade_preserves_registered_record(empty_db, upgrade):
    upgrade("28c7f3190119")
    organization, project = uuid4(), uuid4()
    with empty_db.connect() as connection:
        connection.execute("INSERT INTO organization.organizations(id,name) VALUES (%s,'Prior organization')", (organization,))
        connection.execute("""
            INSERT INTO project.projects(id,organization_id,name,project_type) VALUES (%s,%s,'Prior project','GREENFIELD')
        """, (project, organization))
        identifier = _insert(connection, organization_id=organization, project_id=project)
        before = connection.execute("SELECT to_jsonb(u) FROM decisions.unknowns u WHERE id=%s", (identifier,)).fetchone()
    upgrade()
    with empty_db.connect() as connection:
        assert connection.execute("SELECT to_jsonb(u) FROM decisions.unknowns u WHERE id=%s", (identifier,)).fetchone() == before
        assert run_audit(connection, "grants_audit.sql") == []
