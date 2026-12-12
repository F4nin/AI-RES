"""Synchronize one bounded page of commit metadata from an admitted repository."""

import re
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from opentelemetry import metrics, trace

_OID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_PROFILE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,99}")
_tracer = trace.get_tracer("ai_res.connectors")
_pages = metrics.get_meter("ai_res.connectors").create_counter("ai_res.connector.commit_sync.pages", description="Commit page synchronization outcomes")


class Provider(StrEnum):
    GITHUB = "github"
    GITLAB = "gitlab"


@dataclass(frozen=True, slots=True)
class RepositorySync:
    """Backend-owned selection and profile for one immutable snapshot."""

    organization_id: UUID
    project_id: UUID
    connection_id: UUID
    provider: Provider
    provider_instance_id: UUID
    repo_id: int = field(repr=False)
    head: str = field(repr=False)
    adapter_profile: str
    page_size: int
    max_parents_per_commit: int

    def __post_init__(self) -> None:
        if (not all(isinstance(value, UUID) for value in (self.organization_id, self.project_id, self.connection_id, self.provider_instance_id))
                or not isinstance(self.provider, Provider) or type(self.repo_id) is not int or self.repo_id < 1):
            raise ValueError("Invalid repository sync scope.")
        if not isinstance(self.head, str) or not _OID.fullmatch(self.head):
            raise ValueError("Repository sync requires a full immutable commit identifier.")
        if not isinstance(self.adapter_profile, str) or not _PROFILE.fullmatch(self.adapter_profile):
            raise ValueError("Invalid adapter profile.")
        if type(self.page_size) is not int or not 1 <= self.page_size <= 100:
            raise ValueError("Invalid commit page size.")
        if type(self.max_parents_per_commit) is not int or self.max_parents_per_commit < 1:
            raise ValueError("Invalid commit parent limit.")


@dataclass(frozen=True, slots=True)
class Commit:
    oid: str = field(repr=False)
    parents: tuple[str, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class CommitPage:
    scope: RepositorySync
    ordinal: int
    commits: tuple[Commit, ...] = field(repr=False)
    has_more: bool


@dataclass(frozen=True, slots=True)
class Checkpoint:
    scope: RepositorySync
    applied_pages: int
    complete: bool


class PageFailure(StrEnum):
    RATE_LIMITED = "rate_limited"
    TRANSIENT = "transient"
    UPSTREAM_DENIED = "upstream_denied"
    UPSTREAM_UNAVAILABLE = "upstream_unavailable"
    AUTHORITY_UNAVAILABLE = "authority_unavailable"
    STORE_UNAVAILABLE = "store_unavailable"
    CHECKPOINT_INVALID = "checkpoint_invalid"
    INVALID_PAGE = "invalid_page"
    CONFLICT = "conflict"


class ProviderPageError(Exception):
    """Closed adapter error taxonomy with an optional provider retry delay."""

    def __init__(self, failure: PageFailure, *, retry_after_seconds: int | None = None) -> None:
        if not isinstance(failure, PageFailure) or (retry_after_seconds is not None and (
            failure not in (PageFailure.RATE_LIMITED, PageFailure.TRANSIENT)
            or type(retry_after_seconds) is not int or retry_after_seconds < 0
        )):
            raise ValueError("Invalid connector failure disposition.")
        super().__init__(failure.value)
        self.failure = failure
        self.retry_after_seconds = retry_after_seconds


class StoreDecision(StrEnum):
    APPLIED = "applied"
    STALE = "stale"
    DENIED = "denied"
    CONFLICT = "conflict"


class CheckpointAccessDenied(Exception):
    """The checkpoint store refused current read authority."""


class CheckpointInconsistent(Exception):
    """Stored checkpoint identity or progress is inconsistent."""


class SyncStatus(StrEnum):
    MORE = "more"
    COMPLETE = "complete"
    RETRY = "retry"
    BLOCKED = "blocked"
    DENIED = "denied"
    CONTENDED = "contended"


@dataclass(frozen=True, slots=True)
class SyncResult:
    status: SyncStatus
    checkpoint: Checkpoint | None = None
    failure: PageFailure | None = None
    retry_after_seconds: int | None = None

    @property
    def is_partial(self) -> bool:
        return self.status in (SyncStatus.RETRY, SyncStatus.BLOCKED) and self.checkpoint is not None and not self.checkpoint.complete


class CommitSyncAuthority(Protocol):
    async def authorize(self, scope: RepositorySync) -> bool:
        """Check current permission for the exact connection, repository and snapshot."""
        ...


class ReadOnlyCommitPages(Protocol):
    async def read_page(self, scope: RepositorySync, ordinal: int) -> CommitPage:
        """Fetch an exact immutable snapshot using one fixed provider read operation.

        For every ordinal the adapter must verify the provider instance and stable
        repository ID and request the full scope.head object ID. Page ordering,
        page size, and filters are fixed by the admitted scope/profile. A missing
        commit or changed repository is an error. A branch, tag, default ref,
        or URL from a response cannot substitute the pinned selection.
        """
        ...


class CommitSyncStore(Protocol):
    async def load_checkpoint(self, scope: RepositorySync) -> Checkpoint | None:
        """Load the checkpoint for this exact selection and profile."""
        ...

    async def commit_page(self, expected: Checkpoint | None, page: CommitPage, updated: Checkpoint) -> StoreDecision:
        """Fence revocation, CAS the checkpoint, dedupe immutable commits and audit in one transaction.

        Compare stable commit identity in the repository and reject a different parent list.
        For cursor progress reject a non-empty page that repeats only previously applied commits
        in this snapshot. Record completion only when the successful page ends the snapshot.
        Refusal or comparison failure leaves the page and checkpoint unmodified.
        """
        ...


def normalize_page(scope: RepositorySync, ordinal: int, page: CommitPage) -> CommitPage | None:
    if (not isinstance(page, CommitPage) or page.scope != scope or type(page.ordinal) is not int or page.ordinal != ordinal
            or type(page.has_more) is not bool or not isinstance(page.commits, tuple) or len(page.commits) > scope.page_size
            or (page.has_more and not page.commits)):
        return None
    unique: dict[str, Commit] = {}
    for commit in page.commits:
        if (not isinstance(commit, Commit) or not isinstance(commit.oid, str) or len(commit.oid) != len(scope.head) or not _OID.fullmatch(commit.oid)
                or not isinstance(commit.parents, tuple) or len(commit.parents) > scope.max_parents_per_commit
                or any(not isinstance(parent, str) or len(parent) != len(scope.head) or not _OID.fullmatch(parent) or parent == commit.oid
                       for parent in commit.parents)
                or len(set(commit.parents)) != len(commit.parents) or unique.get(commit.oid, commit) != commit):
            return None
        unique[commit.oid] = commit
    if ordinal == 1 and (not page.commits or page.commits[0].oid != scope.head):
        return None
    return replace(page, commits=tuple(unique.values()))


class CommitSync:
    def __init__(self, *, authority: CommitSyncAuthority, reader: ReadOnlyCommitPages, store: CommitSyncStore) -> None:
        self._authority, self._reader, self._store = authority, reader, store

    async def sync_next_page(self, scope: RepositorySync) -> SyncResult:
        with _tracer.start_as_current_span("connectors.sync_commit_page", record_exception=False, set_status_on_exception=False) as span:
            result = await self._sync(scope)
            failure = result.failure.value if result.failure is not None else "none"
            span.set_attribute("outcome", result.status.value)
            span.set_attribute("failure", failure)
            _pages.add(1, {"provider": scope.provider.value, "outcome": result.status.value, "failure": failure})
            return result

    async def _authorize(self, scope: RepositorySync) -> SyncResult | None:
        try:
            allowed = await self._authority.authorize(scope)
        except Exception:
            return SyncResult(SyncStatus.BLOCKED, failure=PageFailure.AUTHORITY_UNAVAILABLE)
        return None if allowed is True else SyncResult(SyncStatus.DENIED)

    async def _confirm_access(self, scope: RepositorySync, result: SyncResult) -> SyncResult:
        # The store fences writes. Recheck access before exposing progress or errors.
        return await self._authorize(scope) or result

    async def _sync(self, scope: RepositorySync) -> SyncResult:
        refusal = await self._authorize(scope)
        if refusal is not None:
            return refusal
        try:
            saved = await self._store.load_checkpoint(scope)
        except CheckpointAccessDenied:
            return SyncResult(SyncStatus.DENIED)
        except CheckpointInconsistent:
            return await self._confirm_access(scope, SyncResult(SyncStatus.BLOCKED, failure=PageFailure.CHECKPOINT_INVALID))
        except Exception:
            return await self._confirm_access(scope, SyncResult(SyncStatus.RETRY, failure=PageFailure.STORE_UNAVAILABLE))
        if saved is not None and (
            not isinstance(saved, Checkpoint) or saved.scope != scope
            or type(saved.applied_pages) is not int or saved.applied_pages < 1 or type(saved.complete) is not bool
        ):
            return await self._confirm_access(scope, SyncResult(SyncStatus.BLOCKED, failure=PageFailure.CHECKPOINT_INVALID))
        if saved is not None and saved.complete:
            return await self._confirm_access(scope, SyncResult(SyncStatus.COMPLETE, saved))
        ordinal = 1 if saved is None else saved.applied_pages + 1
        refusal = await self._authorize(scope)
        if refusal is not None:
            return refusal

        # The reader holds no store transaction across provider I/O.
        try:
            received = await self._reader.read_page(scope, ordinal)
        except ProviderPageError as exc:
            if exc.failure is PageFailure.UPSTREAM_DENIED:
                return SyncResult(SyncStatus.DENIED)
            status = SyncStatus.RETRY if exc.failure in (PageFailure.RATE_LIMITED, PageFailure.TRANSIENT) else SyncStatus.BLOCKED
            return await self._confirm_access(scope, SyncResult(status, saved, exc.failure, exc.retry_after_seconds))
        except Exception:
            return await self._confirm_access(scope, SyncResult(SyncStatus.BLOCKED, saved, PageFailure.UPSTREAM_UNAVAILABLE))
        page = normalize_page(scope, ordinal, received)
        if page is None:
            return await self._confirm_access(scope, SyncResult(SyncStatus.BLOCKED, saved, PageFailure.INVALID_PAGE))

        updated = Checkpoint(scope, ordinal, complete=not page.has_more)
        try:
            decision = await self._store.commit_page(saved, page, updated)
        except CheckpointInconsistent:
            return await self._confirm_access(scope, SyncResult(SyncStatus.BLOCKED, failure=PageFailure.CHECKPOINT_INVALID))
        except Exception:
            # A caller retries by reading the checkpoint, including after a lost commit response.
            return await self._confirm_access(scope, SyncResult(SyncStatus.RETRY, failure=PageFailure.STORE_UNAVAILABLE))
        if decision is StoreDecision.APPLIED:
            status = SyncStatus.COMPLETE if updated.complete else SyncStatus.MORE
            return await self._confirm_access(scope, SyncResult(status, updated))
        if decision is StoreDecision.DENIED:
            return SyncResult(SyncStatus.DENIED)
        if decision is StoreDecision.STALE:
            return await self._confirm_access(scope, SyncResult(SyncStatus.CONTENDED))
        if decision is StoreDecision.CONFLICT:
            return await self._confirm_access(scope, SyncResult(SyncStatus.BLOCKED, saved, PageFailure.CONFLICT))
        return await self._confirm_access(scope, SyncResult(SyncStatus.BLOCKED, failure=PageFailure.STORE_UNAVAILABLE))
