"""PostgreSQL checkpoint and immutable commit storage for an admitted connection."""

import hashlib
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.connectors.commit_sync import (
    Checkpoint,
    CheckpointAccessDenied,
    CheckpointInconsistent,
    CommitPage,
    CommitSyncAuthority,
    RepositorySync,
    StoreDecision,
    normalize_page,
)
from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.platform.correlation import current_request_id
from ai_res.platform.ports import AuditOutcome, AuditRecord

_SELECT = """
    SELECT checkpoint.applied_pages, checkpoint.complete, checkpoint.scope_identity=CAST(:scope AS jsonb) AS exact_scope,
        EXISTS (
            SELECT 1 FROM sources.repository_sync_seen_commits AS seen
            WHERE seen.organization_id=:org AND seen.project_id=:project AND seen.repository_key=:repository AND seen.checkpoint_key=:checkpoint
              AND seen.oid=:head AND seen.page_ordinal=1
        ) AS head_seen,
        checkpoint.complete OR EXISTS (
            SELECT 1 FROM sources.repository_sync_seen_commits AS seen
            WHERE seen.organization_id=:org AND seen.project_id=:project AND seen.repository_key=:repository AND seen.checkpoint_key=:checkpoint
              AND seen.page_ordinal=checkpoint.applied_pages
        ) AS has_progress
    FROM sources.repository_sync_checkpoints AS checkpoint
    WHERE checkpoint.organization_id=:org AND checkpoint.project_id=:project
      AND checkpoint.repository_key=:repository AND checkpoint.checkpoint_key=:checkpoint
"""

_LOCK = """
    SELECT checkpoint_key FROM sources.repository_sync_checkpoints
    WHERE organization_id=:org AND project_id=:project
      AND repository_key=:repository AND checkpoint_key=:checkpoint
    FOR UPDATE
"""


class CommitStoreAuthority(CommitSyncAuthority, Protocol):
    async def revalidate(self, session: AsyncSession, scope: RepositorySync) -> bool:
        """Check exact current scope using local SQL and hold its revocation fence through commit."""
        ...


class _PageRefused(Exception):
    def __init__(self, decision: StoreDecision) -> None:
        super().__init__(decision.value)
        self.decision = decision


def _scope_params(scope: RepositorySync) -> dict[str, Any]:
    repo = {
        "version": 1, "organizationId": str(scope.organization_id), "projectId": str(scope.project_id),
        "connectionId": str(scope.connection_id), "provider": scope.provider.value,
        "providerInstanceId": str(scope.provider_instance_id), "repositoryId": scope.repo_id,
    }
    snapshot = canonical_json({
        **repo, "head": scope.head, "adapterProfile": scope.adapter_profile,
        "pageSize": scope.page_size, "maxParentsPerCommit": scope.max_parents_per_commit,
    })
    return {
        "org": scope.organization_id, "project": scope.project_id,
        "repository": hashlib.sha256(canonical_json(repo).encode("utf-8")).digest(),
        "checkpoint": hashlib.sha256(snapshot.encode("utf-8")).digest(), "scope": snapshot, "head": scope.head,
    }


class PostgresCommitSyncStore:
    def __init__(self, factory: async_sessionmaker[AsyncSession], authority: CommitStoreAuthority) -> None:
        self._factory, self._authority = factory, authority

    async def load_checkpoint(self, scope: RepositorySync) -> Checkpoint | None:
        if await self._authority.authorize(scope) is not True:
            raise CheckpointAccessDenied
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(scope.organization_id, scope.project_id)
            if await self._authority.revalidate(uow.session, scope) is True:
                return await self._read_checkpoint(uow.session, scope, _scope_params(scope))
        raise CheckpointAccessDenied

    async def _read_checkpoint(self, session: AsyncSession, scope: RepositorySync, params: dict[str, Any], *,
                               lock: bool = False) -> Checkpoint | None:
        if lock and (await session.execute(text(_LOCK), params)).scalar_one_or_none() is None:
            return None
        # After waiting on the row, use a fresh READ COMMITTED snapshot for membership evidence.
        row = (await session.execute(text(_SELECT), params)).one_or_none()
        if row is None:
            return None
        if not row.exact_scope or row.applied_pages < 1 or not row.head_seen or not row.has_progress:
            raise CheckpointInconsistent
        return Checkpoint(scope, row.applied_pages, row.complete)

    async def commit_page(self, expected: Checkpoint | None, page: CommitPage, updated: Checkpoint) -> StoreDecision:
        scope = page.scope
        if expected is not None and (expected.scope != scope or expected.complete or type(expected.applied_pages) is not int or expected.applied_pages < 1):
            return StoreDecision.CONFLICT
        ordinal = 1 if expected is None else expected.applied_pages + 1
        if (type(updated.applied_pages) is not int or type(updated.complete) is not bool
                or updated != Checkpoint(scope, ordinal, not page.has_more) or normalize_page(scope, ordinal, page) != page):
            return StoreDecision.CONFLICT
        if await self._authority.authorize(scope) is not True:
            return StoreDecision.DENIED
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(scope.organization_id, scope.project_id)
            if await self._authority.revalidate(uow.session, scope) is not True:
                return StoreDecision.DENIED
            try:
                async with uow.session.begin_nested():
                    await self._write_page(uow.session, expected, page, updated)
            except _PageRefused as refusal:
                return refusal.decision
        return StoreDecision.APPLIED

    async def _write_page(self, session: AsyncSession, expected: Checkpoint | None, page: CommitPage, updated: Checkpoint) -> None:
        scope = page.scope
        params = _scope_params(scope)
        if expected is None:
            inserted = (await session.execute(text("""
                INSERT INTO sources.repository_sync_checkpoints (organization_id, project_id, repository_key, checkpoint_key, scope_identity)
                VALUES (:org, :project, :repository, :checkpoint, CAST(:scope AS jsonb))
                ON CONFLICT ON CONSTRAINT pk_repository_sync_checkpoints DO NOTHING
                RETURNING checkpoint_key
            """), params)).scalar_one_or_none()
            if inserted is None:
                if await self._read_checkpoint(session, scope, params, lock=True) is None:
                    raise CheckpointInconsistent
                raise _PageRefused(StoreDecision.STALE)
        else:
            if await self._read_checkpoint(session, scope, params, lock=True) != expected:
                raise _PageRefused(StoreDecision.STALE)

        seen = await self._record_commits(session, page, params)
        if updated.complete and await self._has_unseen_parent(session, params):
            # A truncated or rewritten history cannot become a complete snapshot; the database trigger is the backstop for this check.
            raise _PageRefused(StoreDecision.CONFLICT)
        advanced = (await session.execute(text("""
            UPDATE sources.repository_sync_checkpoints
            SET applied_pages=:ordinal, complete=:complete
            WHERE organization_id=:org AND project_id=:project AND repository_key=:repository AND checkpoint_key=:checkpoint
              AND applied_pages=:prior AND NOT complete
            RETURNING applied_pages
        """), {**params, "ordinal": updated.applied_pages, "prior": updated.applied_pages - 1, "complete": updated.complete})).scalar_one_or_none()
        if advanced != updated.applied_pages:
            raise _PageRefused(StoreDecision.STALE)
        await SqlAuditWriter(session).write(AuditRecord(
            action="CONNECTOR_COMMIT_PAGE_APPLIED", outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
            resource_type="CONNECTOR_CONNECTION", resource_id=str(scope.connection_id),
            organization_id=str(scope.organization_id), project_id=str(scope.project_id), request_id=current_request_id(),
            details={"checkpointSha256": params["checkpoint"].hex(), "provider": scope.provider.value,
                     "pageOrdinal": page.ordinal, "newCommits": seen, "complete": updated.complete},
        ))

    async def _has_unseen_parent(self, session: AsyncSession, params: dict[str, Any]) -> bool:
        return bool((await session.execute(text("""
            SELECT EXISTS (
                SELECT 1 FROM sources.repository_sync_seen_commits AS seen
                JOIN sources.repository_commits AS c
                  ON (c.organization_id, c.project_id, c.repository_key, c.oid) = (seen.organization_id, seen.project_id, seen.repository_key, seen.oid)
                CROSS JOIN LATERAL pg_catalog.unnest(c.parent_oids) AS parent(oid)
                WHERE seen.organization_id=:org AND seen.project_id=:project AND seen.repository_key=:repository AND seen.checkpoint_key=:checkpoint
                  AND NOT EXISTS (
                      SELECT 1 FROM sources.repository_sync_seen_commits AS known
                      WHERE known.organization_id=:org AND known.project_id=:project AND known.repository_key=:repository
                        AND known.checkpoint_key=:checkpoint AND known.oid = parent.oid
                  )
            )
        """), params)).scalar_one())

    async def _record_commits(self, session: AsyncSession, page: CommitPage, params: dict[str, Any]) -> int:
        if not page.commits:
            return 0
        # Lock new canonical commits in a common order across overlapping snapshots.
        commits = sorted(page.commits, key=lambda commit: commit.oid)
        await session.execute(text("""
            INSERT INTO sources.repository_commits (organization_id, project_id, repository_key, oid, parent_oids)
            VALUES (:org, :project, :repository, :oid, CAST(:parents AS text[]))
            ON CONFLICT ON CONSTRAINT pk_repository_commits DO NOTHING
        """), [{**params, "oid": commit.oid, "parents": list(commit.parents)} for commit in commits])
        ids = [commit.oid for commit in commits]
        rows = (await session.execute(text("""
            SELECT oid, parent_oids FROM sources.repository_commits
            WHERE organization_id=:org AND project_id=:project AND repository_key=:repository AND oid=ANY(CAST(:oids AS text[]))
        """), {**params, "oids": ids})).all()
        stored = {row.oid: tuple(row.parent_oids) for row in rows}
        if any(stored.get(commit.oid) != commit.parents for commit in commits):
            raise _PageRefused(StoreDecision.CONFLICT)

        seen = set((await session.execute(text("""
            SELECT oid FROM sources.repository_sync_seen_commits
            WHERE organization_id=:org AND project_id=:project AND repository_key=:repository AND checkpoint_key=:checkpoint
              AND oid=ANY(CAST(:oids AS text[]))
        """), {**params, "oids": ids})).scalars())
        fresh = [oid for oid in ids if oid not in seen]
        if not fresh:
            raise _PageRefused(StoreDecision.CONFLICT)
        await session.execute(text("""
            INSERT INTO sources.repository_sync_seen_commits (organization_id, project_id, repository_key, checkpoint_key, oid, page_ordinal)
            VALUES (:org, :project, :repository, :checkpoint, :oid, :ordinal)
        """), [{**params, "oid": oid, "ordinal": page.ordinal} for oid in fresh])
        return len(fresh)
