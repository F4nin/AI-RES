"""Persist a complete OpenAPI inspection in an authorized project transaction."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.db.cas import canonical_json
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.sources.openapi_inspection import OPENAPI_INSPECTION_VERSION, OpenApiSummary
from ai_res.modules.sources.openapi_result import decode_openapi_result, encode_openapi_result
from ai_res.modules.sources.originals import SourceVersionRef, StoredOriginal, find_verified_original
from ai_res.platform.concurrency import StateConflict
from ai_res.platform.ids import new_id
from ai_res.platform.ports import AuditOutcome, AuditRecord
from ai_res.platform.problems import ErrorCode, ProblemError

_PIPELINE = "source-openapi"


@dataclass(frozen=True, slots=True)
class PublishedOpenApiInspection:
    extraction_id: UUID
    ref: SourceVersionRef
    source_sha256: str
    result_sha256: str
    summary: OpenApiSummary


@dataclass(frozen=True, slots=True)
class OpenApiExtractionKey:
    ref: SourceVersionRef
    operation_id: UUID
    attempt: int
    profile: str

    def params(self) -> dict[str, UUID | str | int]:
        return {**self.ref.params(), "operation": self.operation_id, "attempt": self.attempt, "profile": self.profile,
                "pipeline": _PIPELINE, "parser": OPENAPI_INSPECTION_VERSION}


class OpenApiExtractionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def accepted_operation_correlation(self, key: OpenApiExtractionKey) -> UUID | None:
        """Bind to the immutable upload completion event and lock an open Operation."""
        return (await self._session.execute(text("""
            SELECT o.correlation_id
            FROM operations.operations AS o
            JOIN operations.operation_events AS accepted
              ON accepted.operation_id=o.id AND accepted.aggregate_sequence=1
              AND accepted.event_type='operation.accepted' AND accepted.schema_version=1
              AND accepted.data->>'sourceVersionId'=CAST(:version AS text)
            WHERE o.organization_id=:org AND o.project_id=:project AND o.id=:operation AND o.operation_type='SOURCE_INGESTION'
              AND o.status IN ('ACCEPTED', 'QUEUED', 'RUNNING')
            FOR SHARE OF o
        """), key.params())).scalar_one_or_none()

    async def completed(self, key: OpenApiExtractionKey, original: StoredOriginal) -> PublishedOpenApiInspection | None:
        row = (await self._session.execute(text("""
            SELECT e.id, e.operation_id, e.status, r.document, r.content_sha256
            FROM knowledge.extraction_records AS e
            LEFT JOIN knowledge.openapi_inspection_results AS r
              ON (r.organization_id, r.project_id, r.source_version_id, r.extraction_record_id)
                 = (e.organization_id, e.project_id, e.source_version_id, e.id)
              AND e.operation_id=:operation
            WHERE e.organization_id=:org AND e.project_id=:project AND e.source_version_id=:version
              AND e.pipeline_name=:pipeline AND e.pipeline_version=:profile AND e.parser_version=:parser AND e.attempt=:attempt
        """), key.params())).one_or_none()
        if row is None:
            return None
        if row.operation_id != key.operation_id or row.status != "SUCCEEDED" or row.document is None or row.content_sha256 is None:
            raise StateConflict
        return self._result(key.ref, original, row.id, row.document, bytes(row.content_sha256))

    async def read(self, ref: SourceVersionRef, original: StoredOriginal, extraction_id: UUID) -> PublishedOpenApiInspection | None:
        """Find a published result already authorized against its exact Source."""
        row = (await self._session.execute(text("""
            SELECT r.document, r.content_sha256
            FROM knowledge.openapi_inspection_results AS r
            JOIN knowledge.extraction_records AS e
              ON (r.organization_id, r.project_id, r.source_version_id, r.extraction_record_id)
                 = (e.organization_id, e.project_id, e.source_version_id, e.id)
            WHERE r.organization_id=:org AND r.project_id=:project AND r.source_version_id=:version AND r.extraction_record_id=:id
              AND e.pipeline_name=:pipeline AND e.parser_version=:parser AND e.status='SUCCEEDED'
        """), {**ref.params(), "id": extraction_id, "pipeline": _PIPELINE, "parser": OPENAPI_INSPECTION_VERSION})).one_or_none()
        if row is None:
            return None
        return self._result(ref, original, extraction_id, row.document, bytes(row.content_sha256))

    async def publish(self, key: OpenApiExtractionKey, original: StoredOriginal, summary: OpenApiSummary) -> PublishedOpenApiInspection:
        async with self._session.begin_nested():
            return await self._publish(key, original, summary)

    async def _publish(self, key: OpenApiExtractionKey, original: StoredOriginal, summary: OpenApiSummary) -> PublishedOpenApiInspection:
        ref = key.ref
        correlation_id = await self.accepted_operation_correlation(key)
        current = await find_verified_original(self._session, ref, kind="OPENAPI_IMPORT", lock_source=True)
        if correlation_id is None or current != original:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
        if original.metadata.media_type != "application/json":
            raise StateConflict
        candidate = new_id()
        params = {**key.params(), "id": candidate}
        inserted = (await self._session.execute(text("""
            INSERT INTO knowledge.extraction_records
                (id, organization_id, project_id, source_version_id, operation_id, pipeline_name, pipeline_version, parser_version, attempt)
            VALUES (:id, :org, :project, :version, :operation, :pipeline, :profile, :parser, :attempt)
            ON CONFLICT ON CONSTRAINT uq_extraction_records_run DO NOTHING
            RETURNING id
        """), params)).scalar_one_or_none()
        document, digest = encode_openapi_result(ref.version_id, original.metadata.sha256, summary)
        if inserted is None:
            # At READ COMMITTED, a fresh statement can see the successful concurrent writer.
            existing = await self.completed(key, original)
            if existing is None or existing.result_sha256 != digest.hex():
                raise StateConflict
            return existing
        result = self._result(ref, original, candidate, document, digest)
        try:
            await self._session.execute(text("""
                INSERT INTO knowledge.openapi_inspection_results
                    (extraction_record_id, organization_id, project_id, source_version_id, document, content_sha256)
                VALUES (:id, :org, :project, :version, CAST(:document AS jsonb), :digest)
            """), {**params, "document": canonical_json(document), "digest": digest})
        except DBAPIError:
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "OpenAPI result write failed.") from None
        updated = (await self._session.execute(text("""
            UPDATE knowledge.extraction_records SET status='SUCCEEDED', completed_at=pg_catalog.clock_timestamp()
            WHERE id=:id AND organization_id=:org AND project_id=:project AND status='STARTED'
            RETURNING id
        """), params)).scalar_one_or_none()
        if updated != candidate:
            raise StateConflict
        await SqlAuditWriter(self._session).write(AuditRecord(
            action="SOURCE_OPENAPI_EXTRACTION_PUBLISHED", outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
            resource_type="EXTRACTION_RECORD", resource_id=str(candidate),
            organization_id=str(ref.organization_id), project_id=str(ref.project_id), request_id=str(correlation_id),
            details={"sourceVersionId": str(ref.version_id), "operationId": str(key.operation_id), "operationCount": len(summary.operations)},
        ))
        return result

    @staticmethod
    def _result(ref: SourceVersionRef, original: StoredOriginal, extraction_id: UUID, document: object, digest: bytes) -> PublishedOpenApiInspection:
        source_hash = original.metadata.sha256
        summary = decode_openapi_result(document, digest, source_version_id=ref.version_id, source_sha256=source_hash)
        return PublishedOpenApiInspection(extraction_id, ref, source_hash.hex(), digest.hex(), summary)
