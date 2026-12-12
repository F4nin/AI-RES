"""S27 transactional lexical publication for an exact, authorized SourceVersion."""

import hashlib
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.sources.ingestion import MAX_LEXICAL_FRAGMENT_CHARS, PreparedSource
from ai_res.modules.sources.originals import SourceVersionRef as SourceVersionRef
from ai_res.modules.sources.originals import StoredOriginal as StoredOriginal
from ai_res.modules.sources.originals import find_verified_original
from ai_res.platform.concurrency import StateConflict
from ai_res.platform.ids import new_id
from ai_res.platform.ports import AuditOutcome, AuditRecord
from ai_res.platform.problems import ErrorCode, ProblemError

_PIPELINE = "source-lexical"


class LexicalIndexWriteError(Exception):
    """Publication failed, with driver diagnostics withheld from the caller."""


def _generation_params(ref: SourceVersionRef, *, attempt: int, parser_version: str,
                       chunker_version: str, fragment_char_limit: int) -> dict[str, UUID | str | int]:
    return {
        **ref.params(), "pipeline": _PIPELINE, "profile": f"1:{chunker_version}:{fragment_char_limit}",
        "parser": parser_version, "attempt": attempt,
    }


def _validate_fragments(prepared: PreparedSource) -> None:
    if not prepared.fragments or not 1 <= prepared.fragment_char_limit <= MAX_LEXICAL_FRAGMENT_CHARS:
        raise StateConflict
    expected_offset = size_bytes = 0
    source_digest = hashlib.sha256()
    for ordinal, fragment in enumerate(prepared.fragments):
        length = len(fragment.content)
        if (fragment.ordinal != ordinal or fragment.start_offset != expected_offset
                or not 1 <= length <= prepared.fragment_char_limit or fragment.end_offset != expected_offset + length):
            raise StateConflict
        encoded = fragment.content.encode("utf-8")
        if hashlib.sha256(encoded).digest() != fragment.sha256:
            raise StateConflict
        source_digest.update(encoded)
        expected_offset = fragment.end_offset
        size_bytes += len(encoded)
    if size_bytes != prepared.original.size_bytes or source_digest.digest() != prepared.original.sha256:
        raise StateConflict


class LexicalIndexRepository:
    """Requires an authorized Backend caller and a project-scoped Unit of Work."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def resolve_original(self, ref: SourceVersionRef, *, lock_source: bool = False) -> StoredOriginal:
        original = await find_verified_original(self._session, ref, kind="FILE", lock_source=lock_source)
        if original is None:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
        return original

    async def completed_generation(self, ref: SourceVersionRef, *, attempt: int, parser_version: str, chunker_version: str,
                                   fragment_char_limit: int) -> UUID | None:
        """Resolve the successful generation of this exact version, profile and parser; a retry with a new attempt reuses it."""
        return await self._completed_generation(_generation_params(
            ref, attempt=attempt, parser_version=parser_version, chunker_version=chunker_version, fragment_char_limit=fragment_char_limit,
        ))

    async def _completed_generation(self, identity: dict[str, UUID | str | int]) -> UUID | None:
        found = (await self._session.execute(text("""
            SELECT e.id FROM knowledge.extraction_records AS e
            JOIN sources.source_versions AS v
              ON (v.organization_id, v.project_id, v.id) = (e.organization_id, e.project_id, e.source_version_id)
            WHERE e.organization_id=:org AND e.project_id=:project AND e.source_version_id=:version AND v.source_id=:source
              AND e.pipeline_name=:pipeline AND e.pipeline_version=:profile AND e.parser_version=:parser
              AND e.status='SUCCEEDED'
              AND EXISTS (SELECT 1 FROM sources.source_fragments AS f WHERE f.extraction_record_id=e.id)
        """), identity)).one_or_none()
        return None if found is None else UUID(str(found.id))

    async def publish(self, ref: SourceVersionRef, prepared: PreparedSource, *, attempt: int, correlation_id: UUID) -> UUID:
        """Insert a whole generation and its audit fact in the caller's transaction."""
        if attempt < 1:
            raise ValueError("Extraction attempt must be positive.")
        _validate_fragments(prepared)
        async with self._session.begin_nested():
            return await self._publish(ref, prepared, attempt=attempt, correlation_id=correlation_id)

    async def _publish(self, ref: SourceVersionRef, prepared: PreparedSource, *, attempt: int, correlation_id: UUID) -> UUID:
        original = await self.resolve_original(ref, lock_source=True)
        if original.metadata != prepared.original:
            raise StateConflict

        identity = _generation_params(
            ref, attempt=attempt, parser_version=prepared.parser_version, chunker_version=prepared.chunker_version,
            fragment_char_limit=prepared.fragment_char_limit,
        )
        # The Source row is locked above, so a concurrent publish of another attempt is already visible here (READ COMMITTED).
        already = await self._completed_generation(identity)
        if already is not None:
            return already
        candidate_id = new_id()
        inserted_id = (await self._session.execute(text("""
            INSERT INTO knowledge.extraction_records
                (id, organization_id, project_id, source_version_id, pipeline_name, pipeline_version, parser_version, attempt)
            VALUES (:id, :org, :project, :version, :pipeline, :profile, :parser, :attempt)
            ON CONFLICT ON CONSTRAINT uq_extraction_records_run DO NOTHING
            RETURNING id
        """), {**identity, "id": candidate_id})).scalar_one_or_none()
        if inserted_id is None:
            # At READ COMMITTED, a fresh statement can see the winner of a concurrent insert.
            existing = await self._completed_generation(identity)
            if existing is None:
                raise StateConflict
            return existing

        try:
            await self._session.execute(text("""
                INSERT INTO sources.source_fragments
                    (id, organization_id, project_id, source_version_id, extraction_record_id,
                     ordinal, start_offset, end_offset, checksum_sha256, content)
                VALUES (:id, :org, :project, :version, :extraction, :ordinal, :start, :end, :checksum, :content)
            """), [
                {"id": new_id(), "org": ref.organization_id, "project": ref.project_id, "version": ref.version_id, "extraction": candidate_id,
                 "ordinal": fragment.ordinal, "start": fragment.start_offset, "end": fragment.end_offset, "checksum": fragment.sha256,
                 "content": fragment.content}
                for fragment in prepared.fragments
            ])
        except DBAPIError:
            # PostgreSQL constraint details can include the original fragment.
            raise LexicalIndexWriteError("Lexical fragment write failed.") from None
        published = await self._session.execute(text("""
            UPDATE knowledge.extraction_records SET status='SUCCEEDED', completed_at=pg_catalog.clock_timestamp()
            WHERE id=:id AND organization_id=:org AND project_id=:project AND status='STARTED'
            RETURNING id
        """), {"id": candidate_id, **ref.params()})
        if published.scalar_one_or_none() != candidate_id:
            raise StateConflict
        await SqlAuditWriter(self._session).write(AuditRecord(
            action="SOURCE_LEXICAL_GENERATION_PUBLISHED", outcome=AuditOutcome.SUCCEEDED, actor_type="SYSTEM",
            resource_type="EXTRACTION_RECORD", resource_id=str(candidate_id),
            organization_id=str(ref.organization_id), project_id=str(ref.project_id), request_id=str(correlation_id),
            details={"sourceId": str(ref.source_id), "sourceVersionId": str(ref.version_id), "fragmentCount": len(prepared.fragments)},
        ))
        return candidate_id

    async def latest_generation(self, organization_id: UUID, project_id: UUID, source_id: UUID) -> UUID | None:
        """Latest successful lexical index of one authorized active Source."""
        generation = (await self._session.execute(text("""
            SELECT e.id FROM sources.sources AS s
            JOIN sources.source_versions AS v
              ON (v.organization_id, v.project_id, v.source_id) = (s.organization_id, s.project_id, s.id)
            JOIN knowledge.extraction_records AS e
              ON (e.organization_id, e.project_id, e.source_version_id) = (v.organization_id, v.project_id, v.id)
            WHERE s.organization_id=:org AND s.project_id=:project AND s.id=:source AND s.status='ACTIVE'
              AND e.pipeline_name=:pipeline AND e.status='SUCCEEDED'
              AND EXISTS (SELECT 1 FROM sources.source_fragments AS f WHERE f.extraction_record_id=e.id)
            ORDER BY v.version_number DESC, e.completed_at DESC, e.id DESC
            LIMIT 1
        """), {"org": organization_id, "project": project_id, "source": source_id, "pipeline": _PIPELINE})).scalar_one_or_none()
        return None if generation is None else UUID(str(generation))
