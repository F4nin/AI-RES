"""Verify durable S29 commit sync on real scoped PostgreSQL roles."""

import asyncio
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.connectors.commit_store import PostgresCommitSyncStore, _scope_params
from ai_res.connectors.commit_sync import (
    Checkpoint,
    Commit,
    CommitPage,
    CommitSync,
    PageFailure,
    Provider,
    ProviderPageError,
    RepositorySync,
    SyncStatus,
)
from ai_res.connectors.hosted_commits import CommitRestLimits, HostedCommitPages
from ai_res.db.session import UnitOfWork
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.platform.ports import AuditRecord

from .conftest import IamWorld, Pg
from .test_openapi_inspection import ReadingPorts, WriteAuthority, completed_import, extractor
from .test_write_api import World

pytestmark = pytest.mark.postgres
HEAD, PARENT, OLDER, DIFFERENT = "a" * 40, "b" * 40, "c" * 40, "d" * 40


class FixtureAuthority:
    def __init__(self) -> None:
        self.allowed = True
        self.write_allowed = True

    async def authorize(self, scope: RepositorySync) -> bool:
        return self.allowed

    async def revalidate(self, session: AsyncSession, scope: RepositorySync) -> bool:
        assert await session.scalar(text("SELECT current_setting('app.project_id')")) == str(scope.project_id)
        return self.allowed and self.write_allowed


class FixtureReader:
    def __init__(self, pages: dict[int, CommitPage | ProviderPageError], *, barrier: asyncio.Barrier | None = None,
                 withdraw_write: FixtureAuthority | None = None) -> None:
        self.pages, self.barrier, self.withdraw_write = pages, barrier, withdraw_write
        self.ordinals: list[int] = []

    async def read_page(self, scope: RepositorySync, ordinal: int) -> CommitPage:
        self.ordinals.append(ordinal)
        if self.barrier is not None:
            await self.barrier.wait()
        if self.withdraw_write is not None:
            self.withdraw_write.write_allowed = False
        page = self.pages[ordinal]
        if isinstance(page, ProviderPageError):
            raise page
        return page


def selection(world: World) -> RepositorySync:
    return RepositorySync(world.iam.org_a, world.p1, uuid4(), Provider.GITLAB, uuid4(), 17, HEAD, "commits/1", 2, 2)


def make_service(world: World, authority: FixtureAuthority, reader: FixtureReader) -> CommitSync:
    store = PostgresCommitSyncStore(world.services.factory, authority)
    return CommitSync(authority=authority, reader=reader, store=store)


async def assert_membership_refused(world: World, scope: RepositorySync, ordinal: int) -> None:
    with pytest.raises(IntegrityError, match="invalid repository sync membership"):
        async with UnitOfWork(world.services.factory) as uow:
            await uow.with_tenant(scope.organization_id, scope.project_id)
            await uow.session.execute(text("""
                INSERT INTO sources.repository_commits (organization_id, project_id, repository_key, oid, parent_oids)
                SELECT organization_id, project_id, repository_key, :oid, ARRAY[]::text[]
                FROM sources.repository_sync_checkpoints
            """), {"oid": DIFFERENT})
            await uow.session.execute(text("""
                INSERT INTO sources.repository_sync_seen_commits (organization_id, project_id, repository_key, checkpoint_key, oid, page_ordinal)
                SELECT organization_id, project_id, repository_key, checkpoint_key, :oid, :ordinal
                FROM sources.repository_sync_checkpoints
            """), {"oid": DIFFERENT, "ordinal": ordinal})


async def test_restart_resumes_persisted_checkpoint_and_preserves_partial_state(iam_world: IamWorld, tmp_path: Path) -> None:
    world = World(iam_world, tmp_path)
    scope = selection(world)
    authority = FixtureAuthority()
    initial = FixtureReader({1: CommitPage(scope, 1, (Commit(HEAD, (PARENT,)), Commit(HEAD, (PARENT,))), True)})
    assert (await make_service(world, authority, initial).sync_next_page(scope)).checkpoint == Checkpoint(scope, 1, False)
    await assert_membership_refused(world, scope, ordinal=8)

    restart = FixtureReader({2: ProviderPageError(PageFailure.RATE_LIMITED, retry_after_seconds=60)})
    after_restart = make_service(world, authority, restart)
    retry = await after_restart.sync_next_page(scope)
    assert retry.status is SyncStatus.RETRY and retry.retry_after_seconds == 60 and retry.is_partial
    assert retry.checkpoint == Checkpoint(scope, 1, False)
    assert world.rows("SELECT applied_pages, complete FROM sources.repository_sync_checkpoints") == [(1, False)]
    restart.pages[2] = CommitPage(scope, 2, (Commit(PARENT, ()),), True)
    restart.pages[3] = CommitPage(scope, 3, (), False)
    assert (await after_restart.sync_next_page(scope)).checkpoint == Checkpoint(scope, 2, False)
    done = await after_restart.sync_next_page(scope)
    assert done.status is SyncStatus.COMPLETE and done.checkpoint == Checkpoint(scope, 3, True)
    assert await after_restart.sync_next_page(scope) == done
    await assert_membership_refused(world, scope, ordinal=4)
    assert initial.ordinals == [1] and restart.ordinals == [2, 2, 3]
    assert world.rows("SELECT oid, page_ordinal FROM sources.repository_sync_seen_commits ORDER BY page_ordinal") == [(HEAD, 1), (PARENT, 2)]
    assert world.count("sources.repository_commits") == 2
    assert world.count("audit.audit_events", "action='CONNECTOR_COMMIT_PAGE_APPLIED'") == 3

    async with UnitOfWork(world.services.factory) as uow:
        assert await uow.session.scalar(text("SELECT count(*) FROM sources.repository_commits")) == 0
    async with UnitOfWork(world.services.factory) as uow:
        await uow.with_tenant(scope.organization_id, world.p2)
        for table in ("repository_commits", "repository_sync_checkpoints", "repository_sync_seen_commits"):
            assert await uow.session.scalar(text(f"SELECT count(*) FROM sources.{table}")) == 0  # noqa: S608 - fixed table allowlist
    assert world.rows("""
        SELECT relrowsecurity, relforcerowsecurity, has_table_privilege('ai_res_platform_api', oid, 'SELECT'),
            has_table_privilege('ai_res_api', oid, 'DELETE,TRUNCATE')
        FROM pg_catalog.pg_class WHERE oid IN (
            'sources.repository_sync_checkpoints'::regclass, 'sources.repository_commits'::regclass, 'sources.repository_sync_seen_commits'::regclass
        )
    """) == [(True, True, False, False)] * 3
    with pytest.raises(IntegrityError, match="invalid repository sync checkpoint transition"):
        async with UnitOfWork(world.services.factory) as uow:
            await uow.with_tenant(scope.organization_id, scope.project_id)
            await uow.session.execute(text("UPDATE sources.repository_sync_checkpoints SET applied_pages=applied_pages+3"))


async def test_truncated_history_cannot_become_a_complete_snapshot(iam_world: IamWorld, tmp_path: Path) -> None:
    world = World(iam_world, tmp_path)
    scope = selection(world)
    authority = FixtureAuthority()
    # The only page claims to be final, yet its commit points at a parent that was never seen: for example a lost pagination link.
    reader = FixtureReader({1: CommitPage(scope, 1, (Commit(HEAD, (PARENT,)),), False)})
    result = await make_service(world, authority, reader).sync_next_page(scope)
    assert result.status is SyncStatus.BLOCKED and result.failure is PageFailure.CONFLICT
    assert world.rows("SELECT applied_pages, complete FROM sources.repository_sync_checkpoints") == []
    assert world.count("sources.repository_commits") == 0

    # The database refuses the same completion even when the application check is bypassed.
    ok = FixtureReader({1: CommitPage(scope, 1, (Commit(HEAD, (PARENT,)),), True)})
    assert (await make_service(world, authority, ok).sync_next_page(scope)).checkpoint == Checkpoint(scope, 1, False)
    with pytest.raises(IntegrityError, match="not closed under parents"):
        async with UnitOfWork(world.services.factory) as uow:
            await uow.with_tenant(scope.organization_id, scope.project_id)
            await uow.session.execute(text("UPDATE sources.repository_sync_checkpoints SET applied_pages=2, complete=true"))


async def test_concurrent_first_page_applies_once_and_immutable_commit_conflict_rolls_back(iam_world: IamWorld, tmp_path: Path) -> None:
    world = World(iam_world, tmp_path)
    scope = selection(world)
    first = CommitPage(scope, 1, (Commit(HEAD, (PARENT,)),), True)
    auth = FixtureAuthority()
    service = make_service(world, auth, FixtureReader({1: first}, barrier=asyncio.Barrier(2)))
    results = await asyncio.gather(service.sync_next_page(scope), service.sync_next_page(scope))
    assert {result.status for result in results} == {SyncStatus.MORE, SyncStatus.CONTENDED}

    # A different snapshot of the same stable repository overlaps HEAD with a different parent list.
    other_scope = replace(scope, head=DIFFERENT)
    different = CommitPage(other_scope, 1, (Commit(DIFFERENT, (HEAD,)), Commit(HEAD, (OLDER,))), False)
    conflict = await make_service(world, auth, FixtureReader({1: different})).sync_next_page(other_scope)
    assert conflict.status is SyncStatus.BLOCKED and conflict.failure is PageFailure.CONFLICT
    assert world.rows("SELECT oid, parent_oids FROM sources.repository_commits") == [(HEAD, [PARENT])]
    assert world.rows("SELECT applied_pages, complete FROM sources.repository_sync_checkpoints") == [(1, False)]
    assert world.count("sources.repository_sync_seen_commits") == 1
    assert world.count("audit.audit_events", "action='CONNECTOR_COMMIT_PAGE_APPLIED'") == 1


async def test_two_resumptions_serialize_and_observe_fresh_page_evidence(iam_world: IamWorld, tmp_path: Path) -> None:
    world = World(iam_world, tmp_path)
    scope = selection(world)
    auth = FixtureAuthority()
    initial = FixtureReader({1: CommitPage(scope, 1, (Commit(HEAD, (PARENT,)),), True)})
    assert (await make_service(world, auth, initial).sync_next_page(scope)).status is SyncStatus.MORE

    next_page = CommitPage(scope, 2, (Commit(PARENT, (OLDER,)),), True)
    service = make_service(world, auth, FixtureReader({2: next_page}, barrier=asyncio.Barrier(2)))
    results = await asyncio.gather(service.sync_next_page(scope), service.sync_next_page(scope))
    assert {result.status for result in results} == {SyncStatus.MORE, SyncStatus.CONTENDED}
    assert world.rows("SELECT applied_pages, complete FROM sources.repository_sync_checkpoints") == [(2, False)]
    assert world.count("audit.audit_events", "action='CONNECTOR_COMMIT_PAGE_APPLIED'") == 2


async def test_withdrawn_authority_and_audit_error_leave_no_page(iam_world: IamWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(iam_world, tmp_path)
    scope = selection(world)
    auth = FixtureAuthority()
    page = CommitPage(scope, 1, (Commit(HEAD, ()),), False)
    withdrawn = await make_service(world, auth, FixtureReader({1: page}, withdraw_write=auth)).sync_next_page(scope)
    assert withdrawn.status is SyncStatus.DENIED and withdrawn.checkpoint is None
    auth.write_allowed = True
    service = make_service(world, auth, FixtureReader({1: page}))

    async def audit_unavailable(writer: SqlAuditWriter, record: AuditRecord) -> None:
        raise RuntimeError("PRIVATE_AUDIT_DIAGNOSTIC")

    with monkeypatch.context() as patch:
        patch.setattr(SqlAuditWriter, "write", audit_unavailable)
        failed = await service.sync_next_page(scope)
    assert failed.status is SyncStatus.RETRY and failed.checkpoint is None
    assert failed.failure is PageFailure.STORE_UNAVAILABLE
    assert "PRIVATE_AUDIT_DIAGNOSTIC" not in repr(failed)
    assert world.count("sources.repository_commits") == 0
    assert world.count("sources.repository_sync_checkpoints") == 0
    assert world.count("sources.repository_sync_seen_commits") == 0
    assert (await service.sync_next_page(scope)).status is SyncStatus.COMPLETE


async def test_upgrade_from_previous_head_preserves_openapi_result(empty_db: Pg, upgrade: Callable[..., None], tmp_path: Path) -> None:
    upgrade("f4829bce5163")
    iam = IamWorld(empty_db, tmp_path)
    try:
        world = World(iam, tmp_path)
        ref, object_key, operation, _ = await completed_import(world)
        service = extractor(world, ReadingPorts(iam.engine(), object_key), WriteAuthority(ref, operation))
        existing = await service.extract(ref, operation_id=operation, attempt=1)

        upgrade()
        assert await service.extract(ref, operation_id=operation, attempt=1) == existing
        assert world.count("knowledge.openapi_inspection_results") == 1
        assert world.count("sources.repository_sync_checkpoints") == 0
    finally:
        await iam.dispose()


@pytest.mark.parametrize("wrong_scope", [False, True])
async def test_invalid_checkpoint_never_fetches_or_claims_completion(iam_world: IamWorld, tmp_path: Path, wrong_scope: bool) -> None:
    world = World(iam_world, tmp_path)
    scope = selection(world)
    params = _scope_params(scope)
    if wrong_scope:
        params["scope"] = "{}"
    async with UnitOfWork(world.services.factory) as uow:
        await uow.with_tenant(scope.organization_id, scope.project_id)
        await uow.session.execute(text("""
            INSERT INTO sources.repository_sync_checkpoints (organization_id, project_id, repository_key, checkpoint_key, scope_identity)
            VALUES (:org, :project, :repository, :checkpoint, CAST(:scope AS jsonb))
        """), params)
    with pytest.raises(IntegrityError, match="repository sync checkpoint lacks page evidence"):
        async with UnitOfWork(world.services.factory) as uow:
            await uow.with_tenant(scope.organization_id, scope.project_id)
            await uow.session.execute(text("UPDATE sources.repository_sync_checkpoints SET applied_pages=1, complete=true"))

    reader = FixtureReader({})
    result = await make_service(world, FixtureAuthority(), reader).sync_next_page(scope)
    assert result.status is SyncStatus.BLOCKED and result.failure is PageFailure.CHECKPOINT_INVALID
    assert result.checkpoint is None and not reader.ordinals


async def test_hosted_wire_page_resumes_from_postgres_after_throttling(iam_world: IamWorld, tmp_path: Path) -> None:
    world = World(iam_world, tmp_path)
    scope = selection(world)
    authority = FixtureAuthority()
    observed_pages: list[str] = []

    class Credentials:
        async def read_token(self, target: RepositorySync) -> str | None:
            assert target == scope
            return "test-only-read-credential"

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and request.url.host == "gitlab.com"
        assert request.url.path == "/api/v4/projects/17/repository/commits"
        assert request.url.params["ref_name"] == HEAD
        ordinal = request.url.params["page"]
        observed_pages.append(ordinal)
        if ordinal == "1":
            return httpx.Response(200, json=[{"id": HEAD, "parent_ids": [PARENT]}], headers={"X-Next-Page": "2"})
        if len(observed_pages) == 2:
            return httpx.Response(429, headers={"Retry-After": "75"})
        return httpx.Response(200, json=[{"id": PARENT, "parent_ids": []}], headers={"X-Next-Page": ""})

    reader = HostedCommitPages(scope, credentials=Credentials(), transport=httpx.MockTransport(handle), limits=CommitRestLimits(4096, 1))
    store = PostgresCommitSyncStore(world.services.factory, authority)
    sync = CommitSync(authority=authority, reader=reader, store=store)
    first = await sync.sync_next_page(scope)
    assert first.status is SyncStatus.MORE
    throttled = await sync.sync_next_page(scope)
    assert throttled.status is SyncStatus.RETRY and throttled.retry_after_seconds == 75
    assert throttled.checkpoint == first.checkpoint == Checkpoint(scope, 1, False)
    resumed = CommitSync(authority=authority, reader=reader, store=PostgresCommitSyncStore(world.services.factory, authority))
    assert (await resumed.sync_next_page(scope)).checkpoint == Checkpoint(scope, 2, True)
    assert observed_pages == ["1", "2", "2"]
    assert world.rows("SELECT oid FROM sources.repository_commits ORDER BY oid") == [(HEAD,), (PARENT,)]
