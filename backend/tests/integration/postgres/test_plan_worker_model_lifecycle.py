"""PRIMARY Policy must serialize model lifecycle through its caller's commit.

Synthetic profiles only; no provider, production approval or shared dev stack.
"""

import asyncio
from uuid import uuid4

import pytest
from psycopg import errors
from sqlalchemy import text

from ai_res.modules.model_registry.admission import AdmissionDenied
from ai_res.platform.ports import Effect

from .conftest import run_audit
from .test_model_admission_lifecycle import REVOKE_SQL, wait_blocked
from .test_model_registry import add_profile, approve
from .test_plan_worker_grant_policy import _policy, _policy_fixture, _request, _scope
from .test_repositories import ORG_A, PRJ_A, engine_for, tenant_uow, world  # noqa: F401

pytestmark = pytest.mark.postgres


async def _fixture(world, engine_for, identity_mode):  # noqa: F811
    engine, _, run, context, profile, _, _ = await _policy_fixture(world, engine_for)
    if identity_mode == "FLASH_OBSERVED":
        with world.connect() as connection:
            profile = add_profile(
                connection, key="observed-primary-policy", identity_mode="FLASH_OBSERVED",
                provider="deepseek", provider_model_id="deepseek-flash", pinned_model_version=None,
            )
            approve(connection, profile)
    return engine, _policy(engine), _request(run, context, profile, _scope(context, profile)), profile


@pytest.mark.parametrize("identity_mode", ["IMMUTABLE", "FLASH_OBSERVED"])
@pytest.mark.parametrize("phase", ["grant", "gate"])
async def test_policy_holds_model_lifecycle_until_final_transaction_ends(world, engine_for, identity_mode, phase):  # noqa: F811
    engine, policy, request, profile = await _fixture(world, engine_for, identity_mode)
    read, release = asyncio.Event(), asyncio.Event()

    async def final_transaction():
        async with tenant_uow(engine) as uow:
            await uow.with_tenant(ORG_A, PRJ_A)
            validate = policy.revalidate if phase == "grant" else policy.revalidate_for_gate
            assert (await validate(uow.session, request)).effect is Effect.ALLOW
            read.set()
            await release.wait()

    action = asyncio.create_task(final_transaction())
    owner_action = None
    with world.connect("ai_res_migrator") as owner:
        owner.execute("SET ROLE ai_res_owner")
        owner.execute("SET statement_timeout='10s'")
        try:
            await asyncio.wait_for(read.wait(), 5)
            owner_action = asyncio.create_task(asyncio.to_thread(owner.execute, REVOKE_SQL, [profile]))
            await wait_blocked(world, owner.info.backend_pid, owner_action)
        finally:
            release.set()
            await asyncio.gather(action, *([owner_action] if owner_action else []))
    assert (await policy.decide(request)).effect is Effect.DENY


@pytest.mark.parametrize("identity_mode", ["IMMUTABLE", "FLASH_OBSERVED"])
@pytest.mark.parametrize("commit", [True, False])
async def test_policy_reads_current_profile_after_waiting_for_owner(world, engine_for, identity_mode, commit, monkeypatch):  # noqa: F811
    engine, policy, request, profile = await _fixture(world, engine_for, identity_mode)
    entered, backend_pid = asyncio.Event(), []
    original = policy._model_allowed

    async def observe_model_read(session, scope):
        backend_pid.append(await session.scalar(text("SELECT pg_backend_pid()")))
        entered.set()
        return await original(session, scope)

    monkeypatch.setattr(policy, "_model_allowed", observe_model_read)
    with world.connect("ai_res_migrator", autocommit=False) as owner:
        owner.execute("SET LOCAL ROLE ai_res_owner")
        owner.execute(REVOKE_SQL, [profile])
        action = asyncio.create_task(policy.decide(request))
        try:
            await asyncio.wait_for(entered.wait(), 5)
            await wait_blocked(world, backend_pid[0], action)
        finally:
            owner.commit() if commit else owner.rollback()
            result = await action
    assert result.effect is (Effect.DENY if commit else Effect.ALLOW)


def _assert_lock_privileges(connection):
    assert connection.execute("""
        SELECT pg_get_userbyid(proowner),prosecdef,provolatile,proisstrict,proconfig
        FROM pg_proc WHERE oid='platform.lock_model_profile_for_read(uuid)'::regprocedure
    """).fetchone() == ("ai_res_owner", True, "v", True, ["search_path=pg_catalog", "app.migration_mode=on"])
    for role in ("ai_res_api", "ai_res_platform_api", "ai_res_worker_platform_api", "ai_res_outbox_dispatcher",
                 "ai_res_event_consumer", "ai_res_auditor", "ai_res_backup"):
        assert connection.execute(
            "SELECT has_function_privilege(%s,'platform.lock_model_profile_for_read(uuid)','EXECUTE')", (role,),
        ).fetchone() == (role == "ai_res_api",)
    assert run_audit(connection, "grants_audit.sql") == []


def test_lock_helper_keeps_model_registry_read_only(world):  # noqa: F811
    with world.connect() as owner:
        profile = add_profile(owner, key="read-lock-privileges")
        _assert_lock_privileges(owner)
    with world.connect("ai_res_api") as api:
        api.execute("SELECT platform.lock_model_profile_for_read(%s)", (profile,))
        api.execute("SELECT platform.lock_model_profile_for_read(%s)", (uuid4(),))
        with pytest.raises(errors.InsufficientPrivilege):
            api.execute("SELECT id FROM platform.model_profiles WHERE id=%s FOR SHARE", (profile,))
        with pytest.raises(errors.InsufficientPrivilege):
            api.execute("UPDATE platform.model_profiles SET status='DEPRECATED' WHERE id=%s", (profile,))
    with world.connect() as owner:
        assert owner.execute("SELECT status FROM platform.model_profiles WHERE id=%s", (profile,)).fetchone() == ("CANDIDATE",)


def test_model_lock_upgrade_preserves_profiles(empty_db, upgrade):
    upgrade("17b6e2080118")
    with empty_db.connect() as owner:
        profile = add_profile(owner, key="before-read-lock")
        before = owner.execute("SELECT to_jsonb(p) FROM platform.model_profiles p WHERE id=%s", (profile,)).fetchone()
    upgrade()
    with empty_db.connect() as owner:
        assert owner.execute("SELECT to_jsonb(p) FROM platform.model_profiles p WHERE id=%s", (profile,)).fetchone() == before
        _assert_lock_privileges(owner)


@pytest.mark.parametrize("invalid", ["trigger", "isolation"])
async def test_primary_policy_never_allows_without_lifecycle_guard(world, engine_for, invalid):  # noqa: F811
    engine, policy, request, _ = await _fixture(world, engine_for, "IMMUTABLE")
    if invalid == "trigger":
        with world.connect() as owner:
            owner.execute("ALTER TABLE platform.model_profiles DISABLE TRIGGER trg_model_profiles_lifecycle_fence")
    async with tenant_uow(engine) as uow:
        if invalid == "isolation":
            await uow.session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
        await uow.with_tenant(ORG_A, PRJ_A)
        with pytest.raises(AdmissionDenied) as error:
            await policy.revalidate(uow.session, request)
    assert error.value.code == ("LIFECYCLE_FENCE_UNAVAILABLE" if invalid == "trigger" else "UNSUPPORTED_ISOLATION")
