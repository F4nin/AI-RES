"""Verify durable request replay rejection through the narrow database identity."""
from asyncio import gather
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from time import monotonic, sleep
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege

from ai_res.db.session import create_session_factory
from ai_res.modules.iam.platform_credentials import VerifiedPlatformCredential
from ai_res.modules.iam.platform_nonces import PlatformRequestNonceStore
from ai_res.platform.clock import utc_now
from ai_res.platform.ports import ServiceName

from .conftest import Pg, run_audit
from .test_repositories import engine_for, world  # noqa: F401

pytestmark = pytest.mark.postgres


async def test_nonce_commits_once_under_competing_db_sessions(migrated: Pg, engine_for):  # noqa: F811
    credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, uuid4(), uuid4(), utc_now() + timedelta(seconds=45))
    first = PlatformRequestNonceStore(create_session_factory(engine_for("ai_res_platform_api")))
    second = PlatformRequestNonceStore(create_session_factory(engine_for("ai_res_platform_api")))
    assert sorted(await gather(first.consume(credential), second.consume(credential))) == [False, True]
    restarted = PlatformRequestNonceStore(create_session_factory(engine_for("ai_res_platform_api")))
    assert not await restarted.consume(credential)
    with migrated.connect() as connection:
        assert connection.execute("SELECT count(*) FROM platform.platform_request_nonces WHERE nonce=%s", [credential.nonce]).fetchone() == (1,)


async def test_expired_credential_and_platform_db_privilege_boundary(migrated: Pg, engine_for):  # noqa: F811
    expired = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, uuid4(), uuid4(), utc_now() - timedelta(seconds=1))
    platform = PlatformRequestNonceStore(create_session_factory(engine_for("ai_res_platform_api")))
    assert not await platform.consume(expired)
    with migrated.connect("ai_res_platform_api") as connection:
        assert connection.execute("SELECT pg_has_role(current_user, 'ai_res_api_group', 'MEMBER')").fetchone() == (False,)
        for statement in (
            "SELECT * FROM operations.operations",
            "SELECT * FROM platform.platform_request_nonces",
            "DELETE FROM platform.platform_request_nonces",
            "CREATE TABLE platform.fixture (id int)",
        ):
            with pytest.raises(InsufficientPrivilege):
                connection.execute(statement)
    with migrated.connect("ai_res_api") as public_api, pytest.raises(InsufficientPrivilege):
        public_api.execute(
            "INSERT INTO platform.platform_request_nonces (issuer,nonce,expires_at) VALUES ('MANAGER_RUNTIME',%s,now()+interval '1 min')",
            [uuid4()],
        )


async def test_worker_nonce_uses_its_own_backend_role_and_issuer_namespace(migrated: Pg, engine_for):  # noqa: F811
    worker_role = "ai_res_worker_platform_api"
    worker = PlatformRequestNonceStore(create_session_factory(engine_for(worker_role)))
    manager = PlatformRequestNonceStore(create_session_factory(engine_for("ai_res_platform_api")))
    nonce = uuid4()
    expires = utc_now() + timedelta(minutes=1)
    credential = VerifiedPlatformCredential(ServiceName.WORKER_RUNTIME, uuid4(), nonce, expires)
    manager_credential = VerifiedPlatformCredential(ServiceName.MANAGER_RUNTIME, uuid4(), nonce, expires)

    assert await manager.consume(manager_credential)
    assert sorted(await gather(worker.consume(credential), worker.consume(credential))) == [False, True]
    assert not await worker.consume(VerifiedPlatformCredential(
        ServiceName.WORKER_RUNTIME, uuid4(), uuid4(), utc_now() - timedelta(seconds=1),
    ))

    with migrated.connect() as owner:
        assert owner.execute(
            "SELECT issuer FROM platform.platform_request_nonces WHERE nonce=%s ORDER BY issuer", [nonce],
        ).fetchall() == [("MANAGER_RUNTIME",), ("WORKER_RUNTIME",)]
    with migrated.connect(worker_role) as connection:
        for query in (
            "SET ROLE ai_res_worker_platform_api_group",
            "SET ROLE ai_res_platform_api_group",
            "SELECT * FROM agents.worker_runs",
            "SELECT * FROM platform.platform_request_nonces",
            "INSERT INTO platform.platform_request_nonces (issuer,nonce,expires_at) VALUES ('WORKER_RUNTIME',gen_random_uuid(),now())",
            "CREATE TABLE platform.worker_nonce_fixture (id int)",
        ):
            with pytest.raises(InsufficientPrivilege):
                connection.execute(query)
    for role in ("ai_res_platform_api", "ai_res_api", "ai_res_event_consumer"):
        with migrated.connect(role) as connection, pytest.raises(InsufficientPrivilege):
            connection.execute("SELECT platform.consume_worker_platform_nonce(%s,%s)", [uuid4(), expires])
    with migrated.connect("ai_res_platform_api") as connection, pytest.raises(InsufficientPrivilege):
        connection.execute(
            "INSERT INTO platform.platform_request_nonces(issuer,nonce,expires_at) VALUES ('WORKER_RUNTIME',%s,%s)",
            [uuid4(), expires],
        )


def test_worker_nonce_migration_preserves_preexisting_receipts(empty_db: Pg, upgrade):
    upgrade("4d51e6c9839a")
    nonce = uuid4()
    expires = utc_now() + timedelta(minutes=5)
    with empty_db.connect("ai_res_platform_api") as connection:
        connection.execute(
            "INSERT INTO platform.platform_request_nonces(issuer,nonce,expires_at) VALUES ('TEMPORAL_AUTH_CONTROL',%s,%s)",
            [nonce, expires],
        )

    upgrade()
    with empty_db.connect("ai_res_worker_platform_api") as connection:
        assert connection.execute("SELECT platform.consume_worker_platform_nonce(%s,%s)", [nonce, expires]).fetchone() == (True,)
        assert connection.execute("SELECT platform.consume_worker_platform_nonce(%s,%s)", [nonce, expires]).fetchone() == (False,)
    with empty_db.connect() as connection:
        assert connection.execute(
            "SELECT issuer FROM platform.platform_request_nonces WHERE nonce=%s ORDER BY issuer", [nonce],
        ).fetchall() == [("TEMPORAL_AUTH_CONTROL",), ("WORKER_RUNTIME",)]
        assert run_audit(connection, "grants_audit.sql") == []
        assert run_audit(connection, "rls_coverage.sql") == []


def test_grants_audit_rejects_manager_inheriting_worker_commands(migrated: Pg):
    with migrated.connect() as connection, connection.transaction(force_rollback=True):
        connection.execute(
            "GRANT ai_res_worker_platform_api_group TO ai_res_platform_api WITH ADMIN FALSE, INHERIT TRUE, SET FALSE",
        )
        assert ("worker_unexpected_role_member", "ai_res_platform_api") in run_audit(connection, "grants_audit.sql")


def test_worker_backend_is_dormant_without_a_provisioned_credential(empty_db: Pg):
    empty_db.provision(worker_backend_enabled=False)
    try:
        with empty_db.connect() as connection:
            assert connection.execute("""
                SELECT rolcanlogin, has_database_privilege(oid, current_database(), 'CONNECT')
                FROM pg_roles WHERE rolname='ai_res_worker_platform_api'
            """).fetchone() == (False, False)
    finally:
        empty_db.provision()


def test_worker_nonce_that_expires_during_unique_index_wait_is_refused(migrated: Pg):
    nonce = uuid4()
    with migrated.connect() as holder, migrated.connect("ai_res_worker_platform_api") as worker, ThreadPoolExecutor(max_workers=1) as executor:
        worker.execute("SET lock_timeout='5s'")
        with holder.transaction(force_rollback=True):
            holder.execute(
                "INSERT INTO platform.platform_request_nonces(issuer,nonce,expires_at) VALUES ('WORKER_RUNTIME',%s,now()+interval '1 minute')",
                [nonce],
            )
            expires = holder.execute("SELECT clock_timestamp()+interval '3 seconds'").fetchone()[0]
            result = executor.submit(worker.execute, "SELECT platform.consume_worker_platform_nonce(%s,%s)", [nonce, expires])
            deadline = monotonic() + 2
            while not holder.execute("SELECT pg_blocking_pids(%s)", [worker.info.backend_pid]).fetchone()[0]:
                assert monotonic() < deadline, "Worker call did not reach the concurrent nonce insert"
                sleep(0.01)
            holder.execute("SELECT pg_sleep(greatest(0, extract(epoch FROM %s-clock_timestamp()))+0.02)", [expires])
        assert result.result(timeout=5).fetchone() == (False,)
