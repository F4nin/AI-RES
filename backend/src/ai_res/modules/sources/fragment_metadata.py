"""Source-owned read of exact published fragment provenance."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.source_fragment_metadata import SourceFragmentMetadata


class SourceFragmentMetadataReader:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def resolve_all(
        self, fragment_ids: Sequence[UUID], organization_id: UUID, project_id: UUID, *,
        source_id: UUID, source_version_id: UUID, generation_id: UUID,
    ) -> tuple[SourceFragmentMetadata, ...]:
        if not fragment_ids:
            return ()
        rows = (await self._session.execute(text("""
            SELECT s.id AS source_id, f.source_version_id, f.extraction_record_id, f.id,
                   f.start_offset, f.end_offset, f.checksum_sha256, e.parser_version, e.pipeline_version
            FROM sources.source_fragments AS f
            JOIN sources.source_versions AS v
              ON (v.organization_id, v.project_id, v.id) = (f.organization_id, f.project_id, f.source_version_id)
            JOIN sources.sources AS s
              ON (s.organization_id, s.project_id, s.id) = (v.organization_id, v.project_id, v.source_id)
            JOIN knowledge.extraction_records AS e
              ON (e.organization_id, e.project_id, e.source_version_id, e.id) =
                 (f.organization_id, f.project_id, f.source_version_id, f.extraction_record_id)
            WHERE f.organization_id=:org AND f.project_id=:project AND f.id=ANY(:ids)
              AND s.id=:source AND f.source_version_id=:version AND f.extraction_record_id=:generation
              AND s.status='ACTIVE' AND e.status='SUCCEEDED' AND e.pipeline_name='source-lexical'
            FOR SHARE OF s
        """), {
            "org": organization_id, "project": project_id, "ids": list(set(fragment_ids)),
            "source": source_id, "version": source_version_id, "generation": generation_id,
        })).all()
        fragments = {row.id: SourceFragmentMetadata(
            row.source_id, row.source_version_id, row.extraction_record_id, row.id,
            row.start_offset, row.end_offset, bytes(row.checksum_sha256).hex(), row.parser_version, row.pipeline_version,
        ) for row in rows}
        try:
            return tuple(fragments[key] for key in fragment_ids)
        except KeyError:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.") from None
