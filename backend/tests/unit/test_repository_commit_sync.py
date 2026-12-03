import asyncio
from dataclasses import replace
from uuid import uuid4

import pytest

from ai_res.connectors.commit_sync import (
    Checkpoint,
    Commit,
    CommitPage,
    CommitSync,
    PageFailure,
    Provider,
    ProviderPageError,
    RepositorySync,
    StoreDecision,
    SyncStatus,
)

HEAD, PARENT, OLDER = "a" * 40, "b" * 40, "c" * 40


@pytest.fixture
def scope() -> RepositorySync:
    return RepositorySync(uuid4(), uuid4(), uuid4(), Provider.GITHUB, uuid4(), 17, HEAD, "commits/1", 2, 2)


class FixturePorts:
    """Atomic sink behavior for coordinator-only scenarios."""

    def __init__(self) -> None:
        self.allowed = True
        self.revoke_on_load = False
        self.revoke_on_fetch = False
        self.checkpoint: Checkpoint | None = None
        self.commits: dict[str, Commit] = {}
        self.options: dict[int, CommitPage | ProviderPageError] = {}
        self.loaded = 0
        self.applied = 0
        self.lose_commit_reply = False
        self.revoke_after_conflict = False
        self.requests: list[tuple[RepositorySync, int]] = []
        self.barrier: asyncio.Barrier | None = None

    async def authorize(self, scope: RepositorySync) -> bool:
        return self.allowed

    async def load_checkpoint(self, scope: RepositorySync) -> Checkpoint | None:
        self.loaded += 1
        if self.revoke_on_load:
            self.allowed = False
        return self.checkpoint

    async def read_page(self, scope: RepositorySync, ordinal: int) -> CommitPage:
        self.requests.append((scope, ordinal))
        if self.barrier is not None:
            await self.barrier.wait()
        if self.revoke_on_fetch:
            self.allowed = False
        page = self.options[ordinal]
        if isinstance(page, ProviderPageError):
            raise page
        return page

    async def commit_page(self, expected: Checkpoint | None, page: CommitPage, updated: Checkpoint) -> StoreDecision:
        if not self.allowed:
            return StoreDecision.DENIED
        if self.checkpoint != expected:
            return StoreDecision.STALE
        if (any(self.commits.get(commit.oid, commit) != commit for commit in page.commits)
                or page.commits and all(commit.oid in self.commits for commit in page.commits)):
            if self.revoke_after_conflict:
                self.allowed = False
            return StoreDecision.CONFLICT
        self.commits.update((commit.oid, commit) for commit in page.commits)
        self.checkpoint = updated
        self.applied += 1
        if self.lose_commit_reply:
            raise RuntimeError("PRIVATE_STORAGE_DIAGNOSTIC")
        return StoreDecision.APPLIED

    def service(self) -> CommitSync:
        return CommitSync(authority=self, reader=self, store=self)


@pytest.mark.parametrize("provider", [Provider.GITHUB, Provider.GITLAB])
async def test_partial_rate_limit_preserves_exact_checkpoint_and_resume(scope: RepositorySync, provider: Provider) -> None:
    scope = replace(scope, provider=provider)
    ports = FixturePorts()
    ports.options = {
        1: CommitPage(scope, 1, (Commit(HEAD, (PARENT,)), Commit(HEAD, (PARENT,))), True),
        2: ProviderPageError(PageFailure.RATE_LIMITED, retry_after_seconds=120),
    }

    service = ports.service()
    first = await service.sync_next_page(scope)
    assert first.status is SyncStatus.MORE and first.checkpoint == Checkpoint(scope, 1, False)
    assert list(ports.commits) == [HEAD]
    blocked = await service.sync_next_page(scope)
    assert blocked.status is SyncStatus.RETRY and blocked.failure is PageFailure.RATE_LIMITED
    assert blocked.retry_after_seconds == 120 and blocked.is_partial
    assert ports.checkpoint == first.checkpoint and ports.applied == 1

    ports.options[2] = CommitPage(scope, 2, (Commit(PARENT, (OLDER,)),), False)
    done = await service.sync_next_page(scope)
    assert done.status is SyncStatus.COMPLETE and done.checkpoint == Checkpoint(scope, 2, True)
    assert await service.sync_next_page(scope) == done
    assert ports.requests == [(scope, 1), (scope, 2), (scope, 2)] and ports.applied == 2


async def test_stale_concurrent_request_cannot_advance_twice(scope: RepositorySync) -> None:
    ports = FixturePorts()
    ports.barrier = asyncio.Barrier(2)
    ports.options[1] = CommitPage(scope, 1, (Commit(HEAD, (PARENT,)),), True)
    service = ports.service()
    results = await asyncio.gather(service.sync_next_page(scope), service.sync_next_page(scope))
    assert {result.status for result in results} == {SyncStatus.MORE, SyncStatus.CONTENDED}
    assert ports.checkpoint == Checkpoint(scope, 1, False)
    assert ports.applied == 1


async def test_lost_commit_reply_resumes_from_store_without_duplicate_commit(scope: RepositorySync) -> None:
    ports = FixturePorts()
    ports.options = {
        1: CommitPage(scope, 1, (Commit(HEAD, (PARENT,)),), True),
        2: CommitPage(scope, 2, (Commit(PARENT, ()),), False),
    }
    ports.lose_commit_reply = True
    result = await ports.service().sync_next_page(scope)
    assert result.status is SyncStatus.RETRY and result.failure is PageFailure.STORE_UNAVAILABLE
    assert result.checkpoint is None and ports.applied == 1
    assert "PRIVATE_STORAGE_DIAGNOSTIC" not in repr(result)

    ports.lose_commit_reply = False
    complete = await ports.service().sync_next_page(scope)
    assert complete.status is SyncStatus.COMPLETE
    assert ports.requests == [(scope, 1), (scope, 2)] and ports.applied == 2
    assert list(ports.commits) == [HEAD, PARENT]


@pytest.mark.parametrize("revoke_on_fetch", [False, True])
async def test_revocation_discloses_no_checkpoint_and_writes_no_commits(scope: RepositorySync, revoke_on_fetch: bool) -> None:
    ports = FixturePorts()
    ports.options[1] = CommitPage(scope, 1, (Commit(HEAD, (PARENT,)),), True)
    ports.allowed = revoke_on_fetch
    ports.revoke_on_fetch = revoke_on_fetch
    result = await ports.service().sync_next_page(scope)
    assert result.status is SyncStatus.DENIED and result.checkpoint is None
    assert ports.applied == 0
    assert ports.requests == ([(scope, 1)] if revoke_on_fetch else [])
    assert ports.loaded == int(revoke_on_fetch)


@pytest.mark.parametrize("variant", [
    "other_repo", "other_head", "other_page", "no_progress", "too_many", "conflict", "wrong_hash_family", "too_many_parents",
])
async def test_mismatched_or_invalid_page_never_commits(scope: RepositorySync, variant: str) -> None:
    ports = FixturePorts()
    target, page, commits = scope, 1, (Commit(HEAD, (PARENT,)),)
    if variant == "other_repo":
        target = replace(scope, repo_id=42)
    elif variant == "other_head":
        target = replace(scope, head=PARENT)
    elif variant == "other_page":
        page = 2
    elif variant == "no_progress":
        commits = ()
    elif variant == "too_many":
        commits = (Commit(HEAD, ()), Commit(PARENT, ()), Commit(OLDER, ()))
    elif variant == "conflict":
        commits = (Commit(HEAD, (PARENT,)), Commit(HEAD, (OLDER,)))
    elif variant == "wrong_hash_family":
        commits = (Commit("a" * 64, ()),)
    elif variant == "too_many_parents":
        commits = (Commit(HEAD, (PARENT, OLDER, "d" * 40)),)
    ports.options[1] = CommitPage(target, page, commits, True)
    result = await ports.service().sync_next_page(scope)
    assert result.status is SyncStatus.BLOCKED and result.failure is PageFailure.INVALID_PAGE
    assert result.checkpoint is None and not result.is_partial
    assert ports.applied == 0 and not ports.commits


async def test_checkpoint_from_other_scope_fails_closed_before_fetch(scope: RepositorySync) -> None:
    ports = FixturePorts()
    ports.checkpoint = Checkpoint(replace(scope, project_id=uuid4()), 1, False)
    result = await ports.service().sync_next_page(scope)
    assert result.status is SyncStatus.BLOCKED and result.failure is PageFailure.CHECKPOINT_INVALID
    assert result.checkpoint is None and not ports.requests


async def test_revocation_after_checkpoint_load_prevents_provider_call(scope: RepositorySync) -> None:
    ports = FixturePorts()
    ports.revoke_on_load = True
    result = await ports.service().sync_next_page(scope)
    assert result.status is SyncStatus.DENIED and result.checkpoint is None
    assert not ports.requests and ports.applied == 0


async def test_failure_after_revocation_hides_retry_hint_and_checkpoint(scope: RepositorySync) -> None:
    ports = FixturePorts()
    ports.options[1] = CommitPage(scope, 1, (Commit(HEAD, (PARENT,)),), True)
    assert (await ports.service().sync_next_page(scope)).status is SyncStatus.MORE
    ports.revoke_on_fetch = True
    ports.options[2] = ProviderPageError(PageFailure.RATE_LIMITED, retry_after_seconds=60)
    denied = await ports.service().sync_next_page(scope)
    assert denied.status is SyncStatus.DENIED
    assert denied.checkpoint is denied.failure is denied.retry_after_seconds is None
    assert ports.checkpoint == Checkpoint(scope, 1, False)


async def test_duplicate_page_cannot_make_progress_in_same_snapshot(scope: RepositorySync) -> None:
    ports = FixturePorts()
    ports.options = {
        1: CommitPage(scope, 1, (Commit(HEAD, (PARENT,)),), True),
        2: CommitPage(scope, 2, (Commit(HEAD, (PARENT,)),), True),
    }
    service = ports.service()
    first = await service.sync_next_page(scope)
    stopped = await service.sync_next_page(scope)
    assert stopped.status is SyncStatus.BLOCKED and stopped.failure is PageFailure.CONFLICT and stopped.is_partial
    assert stopped.checkpoint == first.checkpoint == Checkpoint(scope, 1, False)
    assert ports.applied == 1


async def test_revocation_after_store_conflict_hides_previously_saved_checkpoint(scope: RepositorySync) -> None:
    ports = FixturePorts()
    ports.options = {
        1: CommitPage(scope, 1, (Commit(HEAD, (PARENT,)),), True),
        2: CommitPage(scope, 2, (Commit(HEAD, (PARENT,)),), True),
    }
    service = ports.service()
    assert (await service.sync_next_page(scope)).status is SyncStatus.MORE
    ports.revoke_after_conflict = True
    result = await service.sync_next_page(scope)
    assert result.status is SyncStatus.DENIED and result.checkpoint is result.failure is None
    assert ports.checkpoint == Checkpoint(scope, 1, False) and ports.applied == 1
