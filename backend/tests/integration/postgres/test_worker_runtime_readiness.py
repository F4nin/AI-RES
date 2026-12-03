"""Synthetic profiles prove configured compatibility, never provider/process liveness."""

import asyncio
from dataclasses import replace
from threading import Event
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb

from ai_res.application.worker_dispatch import WorkerGrantScope
from ai_res.application.worker_runtime_readiness import load_worker_runtime_readiness
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.platform.worker_runtime_profile import WORKER_RUNTIME_PROFILE_VERSION

from .conftest import run_audit
from .test_model_admission import counts, expected_for, guard, install_generation, seed
from .test_model_registry import add_profile, approve
from .test_repositories import engine_for, world  # noqa: F401

pytestmark = pytest.mark.postgres


def _definition(
    pg, *, runtime=WORKER_RUNTIME_PROFILE_VERSION, contract="1.1", schema='{"type":"object"}',
    role="REQUIREMENTS", schema_id="runtime-test.output",
):
    definition = uuid4()
    with pg.connect() as connection:
        connection.execute("""
            INSERT INTO agents.worker_definition_versions(id,worker_definition_id,version,input_contract_version,
                output_contract_version,output_schema_id,output_schema_version,acceptance_schema,runtime_profile_version)
            SELECT %s,id,%s,%s,'1.1',%s,'1',%s::jsonb,%s
            FROM agents.worker_definitions WHERE worker_role=%s
        """, (definition, str(definition), contract, schema_id, schema, runtime, role))
    return definition


def _scope(profile):
    return WorkerGrantScope.model_validate({
        "resources": [], "actions": ["worker_run.read_input"], "tools": [], "modelProfileId": str(profile),
        "classification": "INTERNAL", "egressPolicy": "EXTERNAL", "budgetProfileVersion": "runtime-test-v1",
    })


async def _read(engine, definition, scope, managed=None, *, purpose="PRIMARY"):
    async with UnitOfWork(create_session_factory(engine)) as uow:
        return await load_worker_runtime_readiness(uow.session, definition_version_id=definition, scope=scope,
                                                  run_purpose=purpose, managed_versions=managed)


async def test_immutable_approved_profile_and_exact_catalogue_are_ready_without_writes(world, engine_for):  # noqa: F811
    engine = engine_for("ai_res_api")
    definition = _definition(world)
    with world.connect() as connection:
        profile = add_profile(connection)
        approve(connection, profile)
    first = await _read(engine, definition, _scope(profile))
    assert first.ready and first.reason_code is None
    assert first.snapshot_hash == (await _read(engine, definition, _scope(profile))).snapshot_hash
    assert first.details()["configuredRuntimeOnly"] is True
    assert first.details()["runtimeBuildId"] == WORKER_RUNTIME_PROFILE_VERSION
    assert counts(world) == (0, 0)
    with world.connect() as connection:
        assert run_audit(connection, "grants_audit.sql") == []
        assert connection.execute("SELECT has_table_privilege('ai_res_worker_platform_api','platform.model_profiles','SELECT')").fetchone() == (False,)


@pytest.mark.parametrize("invalid", ["missing_definition", "null_runtime", "unknown_runtime", "retired", "contract", "schema",
                                         "tools", "classification", "egress", "missing_model", "candidate", "deprecated", "chat", "qa_role"])
async def test_incompatible_or_unavailable_configuration_fails_closed(world, engine_for, invalid):  # noqa: F811
    engine = engine_for("ai_res_api")
    definition = _definition(world, **({"runtime": None} if invalid == "null_runtime" else
                                     {"runtime": "unregistered"} if invalid == "unknown_runtime" else
                                     {"contract": "999.0"} if invalid == "contract" else
                                     {"schema": "{}"} if invalid == "schema" else {}))
    with world.connect() as connection:
        profile = add_profile(connection, **({"capabilities": ["STRUCTURED_OUTPUT"]} if invalid == "chat" else {}))
        if invalid != "candidate":
            approve(connection, profile)
        if invalid == "retired":
            connection.execute("UPDATE agents.worker_definition_versions SET status='RETIRED' WHERE id=%s", (definition,))
        if invalid == "deprecated":
            connection.execute("UPDATE platform.model_profiles SET status='DEPRECATED',deprecated_at=clock_timestamp() WHERE id=%s", (profile,))
    scope = _scope(profile)
    changes = {"tools": ("some.tool/1.0",)} if invalid == "tools" else {"classification": "RESTRICTED"} if invalid == "classification" else (
        {"egress_policy": "INTERNAL"} if invalid == "egress" else {"model_profile_id": uuid4()} if invalid == "missing_model" else {})
    result = await _read(engine, uuid4() if invalid == "missing_definition" else definition, scope.model_copy(update=changes),
                         purpose="INDEPENDENT_QA" if invalid == "qa_role" else "PRIMARY")
    assert not result.ready and result.reason_code
    assert counts(world) == (0, 0)


async def test_observed_profile_requires_current_matching_managed_configuration(world, engine_for):  # noqa: F811
    engine = engine_for("ai_res_api")
    definition = _definition(world)
    expected = seed(world)
    scope = _scope(expected.managed_versions.profile_id)
    assert not (await _read(engine, definition, scope)).ready
    ready = await _read(engine, definition, scope, expected.managed_versions)
    assert ready.ready and counts(world) == (0, 0)
    changed = replace(expected.managed_versions, config_sha256="f" * 64)
    assert not (await _read(engine, definition, scope, changed)).ready
    assert (await _read(engine, definition, scope, changed)).snapshot_hash != ready.snapshot_hash


@pytest.mark.parametrize("invalid", ["missing", "blocked", "obsolete", "invalid_hash", "inflight", "old_inflight"])
async def test_observed_admission_state_is_checked_without_reserving_a_call(world, engine_for, invalid):  # noqa: F811
    engine = engine_for("ai_res_api")
    definition = _definition(world)
    expected = seed(world, approved=invalid != "missing") if invalid != "missing" else None
    if expected is None:
        with world.connect() as connection:
            profile = add_profile(connection, identity_mode="FLASH_OBSERVED", pinned_model_version=None,
                                  provider="deepseek", provider_model_id="deepseek-flash")
            approve(connection, profile)
        expected = expected_for(profile)
    profile = expected.managed_versions.profile_id
    if invalid in {"inflight", "old_inflight"}:
        await guard(engine).begin(profile, expected.managed_versions, request_ref="runtime-test-pending")
        if invalid == "old_inflight":
            install_generation(world, replace(expected, admission_generation=2))
    elif invalid == "obsolete":
        install_generation(world, replace(expected, admission_generation=2,
                                          managed_versions=replace(expected.managed_versions, profile_version=2)))
    else:
        with world.connect() as connection:
            if invalid == "blocked":
                connection.execute("UPDATE platform.model_admission_controls SET blocked=true WHERE profile_id=%s", (profile,))
            elif invalid == "invalid_hash":
                with connection.transaction():
                    connection.execute("SET LOCAL ROLE ai_res_owner")
                    connection.execute("SELECT set_config('app.migration_mode','on',true)")
                    connection.execute("INSERT INTO platform.model_admission_versions"
                                       "(profile_id,generation,profile_version,expectation,expectation_sha256) VALUES(%s,2,1,%s,%s)",
                                       (profile, Jsonb(replace(expected, admission_generation=2).to_dict()), b"x" * 32))
                    connection.execute("UPDATE platform.model_admission_controls SET current_generation=2 WHERE profile_id=%s", (profile,))
    before = counts(world)
    result = await _read(engine, definition, _scope(profile), expected.managed_versions)
    assert not result.ready and counts(world) == before


@pytest.mark.parametrize("target", ["model", "definition"])
async def test_runtime_read_holds_lifecycle_fences_until_its_transaction_finishes(world, engine_for, target):  # noqa: F811
    engine = engine_for("ai_res_api")
    definition = _definition(world)
    with world.connect() as connection:
        profile = add_profile(connection)
        approve(connection, profile)
    attempted, finished = Event(), Event()

    def change():
        with world.connect() as connection:
            attempted.set()
            if target == "model":
                connection.execute("UPDATE platform.model_profiles SET status='DEPRECATED',deprecated_at=clock_timestamp() WHERE id=%s", (profile,))
            else:
                connection.execute("UPDATE agents.worker_definition_versions SET status='RETIRED' WHERE id=%s", (definition,))
            finished.set()

    async with UnitOfWork(create_session_factory(engine)) as uow:
        assert (await load_worker_runtime_readiness(uow.session, definition_version_id=definition, scope=_scope(profile), run_purpose="PRIMARY")).ready
        writer = asyncio.create_task(asyncio.to_thread(change))
        assert await asyncio.to_thread(attempted.wait, 2)
        await asyncio.sleep(0.1)
        assert not finished.is_set()
    await asyncio.wait_for(writer, 5)
    assert not (await _read(engine, definition, _scope(profile))).ready
