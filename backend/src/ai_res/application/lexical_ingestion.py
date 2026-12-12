"""Backend use case for lexical ingestion of one verified upload version."""

import logging
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.db.session import UnitOfWork
from ai_res.modules.sources.ingestion import (
    CHUNKER_VERSION,
    PARSER_VERSION,
    IngestionLimits,
    MalwareScanner,
    OriginalReader,
    SourceContentRejected,
    SourceScanUnavailable,
    prepare_stored_source,
)
from ai_res.modules.sources.lexical_index import LexicalIndexRepository, SourceVersionRef, StoredOriginal
from ai_res.modules.sources.rejection_audit import record_ingestion_rejection, rejection_reason
from ai_res.platform.problems import ErrorCode, ProblemError

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class LexicalIngestionRequest:
    ref: SourceVersionRef
    operation_id: UUID
    attempt: int
    correlation_id: UUID


class LexicalIngestionAuthority(Protocol):
    """Authority bound to the authenticated execution identity by Backend wiring.

    Both checks verify the complete request against the current assignment, including
    active Operation, exact SourceVersion and assigned attempt. Raise a safe error
    on an unavailable authority.
    """

    async def authorize(self, request: LexicalIngestionRequest) -> bool:
        """Check authority before setting the tenant context."""
        ...

    async def revalidate(self, session: AsyncSession, request: LexicalIngestionRequest) -> bool:
        """Recheck current authority and fence revocation in this transaction using local SQL."""
        ...


class LexicalIngestion:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], *, authority: LexicalIngestionAuthority,
        reader: OriginalReader, scanner: MalwareScanner, limits: IngestionLimits,
    ) -> None:
        self._factory, self._authority = factory, authority
        self._reader, self._scanner, self._limits = reader, scanner, limits

    async def ingest(self, request: LexicalIngestionRequest) -> UUID:
        """Read and scan the exact original, then commit the generation and audit."""
        if type(request.attempt) is not int or not 1 <= request.attempt <= 2**31 - 1:
            raise ValueError("Invalid extraction attempt.")
        if await self._authority.authorize(request) is not True:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")

        ref = request.ref
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(ref.organization_id, ref.project_id)
            if await self._authority.revalidate(uow.session, request) is not True:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
            repo = LexicalIndexRepository(uow.session)
            original = await repo.resolve_original(ref, lock_source=True)
            completed = await repo.completed_generation(
                ref, attempt=request.attempt, parser_version=PARSER_VERSION, chunker_version=CHUNKER_VERSION,
                fragment_char_limit=self._limits.max_fragment_chars,
            )
            if completed is not None:
                return completed

        try:
            prepared = await prepare_stored_source(original.object_key, original.metadata, self._reader, self._scanner, self._limits)
        except (SourceContentRejected, SourceScanUnavailable) as rejected:
            try:
                await self._audit_rejection(request, original, rejection_reason(rejected))
            except ProblemError:
                raise  # authority was withdrawn or the original changed: the caller learns nothing about the rejection
            except Exception as audit_failure:
                # The rejection stays the outcome and keeps its classification; only the audit fact is missing.
                _log.warning("source ingestion rejection audit failed: %s", type(audit_failure).__name__)
            raise

        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(ref.organization_id, ref.project_id)
            if await self._authority.revalidate(uow.session, request) is not True:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
            return await LexicalIndexRepository(uow.session).publish(
                ref, prepared, attempt=request.attempt, correlation_id=request.correlation_id,
            )

    async def _audit_rejection(self, request: LexicalIngestionRequest, original: StoredOriginal, reason: str) -> None:
        """A rejected or uncleared original leaves a durable fact; authority is revalidated first, so a revoked caller writes nothing."""
        ref = request.ref
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(ref.organization_id, ref.project_id)
            if await self._authority.revalidate(uow.session, request) is not True:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
            if await LexicalIndexRepository(uow.session).resolve_original(ref, lock_source=True) != original:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
            await record_ingestion_rejection(uow.session, ref, pipeline="source-lexical", reason=reason, correlation_id=request.correlation_id)
