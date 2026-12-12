"""Backend-only execution of an admitted exact OpenAPI extraction attempt."""

import hashlib
import logging
from typing import Protocol
from uuid import UUID

from opentelemetry import metrics, trace
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.db.cas import canonical_json
from ai_res.db.session import UnitOfWork
from ai_res.modules.sources.ingestion import MalwareScanner, OriginalReader, SourceContentRejected, SourceScanUnavailable
from ai_res.modules.sources.object_store import ObjectStoreError
from ai_res.modules.sources.openapi_extractions import OpenApiExtractionKey, OpenApiExtractionRepository, PublishedOpenApiInspection
from ai_res.modules.sources.openapi_inspection import OpenApiInspectionLimits, inspect_stored_openapi
from ai_res.modules.sources.originals import SourceVersionRef, StoredOriginal, find_verified_original
from ai_res.modules.sources.rejection_audit import record_ingestion_rejection, rejection_reason
from ai_res.platform.problems import ErrorCode, ProblemError

_log = logging.getLogger(__name__)
_tracer = trace.get_tracer("ai_res.sources")
_extractions = metrics.get_meter("ai_res.sources").create_counter("ai_res.source.openapi.extractions", description="OpenAPI extraction outcomes")


class OpenApiExtractionAuthority(Protocol):
    """Trusted assignment authority for the exact operation, source, attempt and profile."""

    async def authorize(self, key: OpenApiExtractionKey) -> bool:
        """Verify current write admission before setting the tenant context."""
        ...

    async def revalidate(self, session: AsyncSession, key: OpenApiExtractionKey) -> bool:
        """Recheck current write admission and fence revocation with local SQL."""
        ...


class OpenApiExtraction:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], *, authority: OpenApiExtractionAuthority,
        reader: OriginalReader, scanner: MalwareScanner, limits: OpenApiInspectionLimits,
    ) -> None:
        self._factory, self._authority = factory, authority
        self._reader, self._scanner, self._limits = reader, scanner, limits
        profile = canonical_json({
            "maxBytes": limits.max_source_bytes, "maxDepth": limits.max_depth,
            "maxOperations": limits.max_operations, "scanTimeoutSeconds": float(limits.scan_timeout_seconds),
        })
        self._profile = f"1:{hashlib.sha256(profile.encode('utf-8')).hexdigest()}"

    async def extract(self, ref: SourceVersionRef, *, operation_id: UUID, attempt: int) -> PublishedOpenApiInspection:
        if type(attempt) is not int or not 1 <= attempt <= 2**31 - 1:
            raise ValueError("Invalid OpenAPI extraction attempt.")
        key = OpenApiExtractionKey(ref, operation_id, attempt, self._profile)
        with _tracer.start_as_current_span("sources.extract_openapi", record_exception=False, set_status_on_exception=False) as span:
            outcome = "error"
            try:
                result = await self._extract(key)
                outcome = "succeeded"
                return result
            finally:
                span.set_attribute("outcome", outcome)
                _extractions.add(1, {"outcome": outcome})

    async def _extract(self, key: OpenApiExtractionKey) -> PublishedOpenApiInspection:
        if await self._authority.authorize(key) is not True:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
        ref = key.ref
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(ref.organization_id, ref.project_id)
            if await self._authority.revalidate(uow.session, key) is not True:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
            repo = OpenApiExtractionRepository(uow.session)
            if await repo.accepted_operation_correlation(key) is None:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
            original = await find_verified_original(uow.session, ref, kind="OPENAPI_IMPORT", lock_source=True)
            if original is None:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
            completed = await repo.completed(key, original)
            if completed is not None:
                return completed

        try:
            summary = await inspect_stored_openapi(original.object_key, original.metadata, self._reader, self._scanner, self._limits)
        except (SourceContentRejected, SourceScanUnavailable, ObjectStoreError) as failed:
            try:
                await self._confirm_failed_attempt(key, original, None if isinstance(failed, ObjectStoreError) else rejection_reason(failed))
            except ProblemError:
                raise  # authority was withdrawn or the original changed: the caller learns nothing about the rejection
            except Exception as audit_failure:
                # The rejection stays the outcome and keeps its classification; only the audit fact is missing.
                _log.warning("openapi inspection rejection audit failed: %s", type(audit_failure).__name__)
            raise

        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(ref.organization_id, ref.project_id)
            if await self._authority.revalidate(uow.session, key) is not True:
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
            return await OpenApiExtractionRepository(uow.session).publish(key, original, summary)

    async def _confirm_failed_attempt(self, key: OpenApiExtractionKey, original: StoredOriginal, reason: str | None) -> None:
        ref = key.ref
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(ref.organization_id, ref.project_id)
            if (await self._authority.revalidate(uow.session, key) is not True
                    or await OpenApiExtractionRepository(uow.session).accepted_operation_correlation(key) is None
                    or await find_verified_original(uow.session, ref, kind="OPENAPI_IMPORT", lock_source=True) != original):
                raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
            if reason is not None:  # a storage outage concludes nothing about the content, so only rejections and uncleared scans are recorded
                await record_ingestion_rejection(uow.session, ref, pipeline="openapi-inspection", reason=reason, correlation_id=key.operation_id)
