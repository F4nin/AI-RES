"""Resolve the stored original of an authorized, immutable upload version."""

from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.modules.sources.ingestion import VerifiedOriginal

_FIND_ORIGINAL = """
    SELECT v.object_key, v.media_type, v.size_bytes, v.checksum_sha256
    FROM sources.source_versions AS v
    JOIN sources.sources AS s
      ON (s.organization_id, s.project_id, s.id) = (v.organization_id, v.project_id, v.source_id)
    JOIN sources.uploads AS u
      ON (u.organization_id, u.project_id, u.source_id, u.id) = (v.organization_id, v.project_id, v.source_id, v.upload_id)
    WHERE v.organization_id=:org AND v.project_id=:project AND v.source_id=:source AND v.id=:version
      AND s.source_kind=:kind AND s.status='ACTIVE' AND u.status='VERIFIED'
      AND v.object_key=u.object_key AND v.size_bytes=u.actual_size_bytes AND v.checksum_sha256=u.verified_sha256
"""


@dataclass(frozen=True, slots=True)
class SourceVersionRef:
    organization_id: UUID
    project_id: UUID
    source_id: UUID
    version_id: UUID

    def params(self) -> dict[str, UUID]:
        return {"org": self.organization_id, "project": self.project_id, "source": self.source_id, "version": self.version_id}


@dataclass(frozen=True, slots=True)
class StoredOriginal:
    metadata: VerifiedOriginal
    object_key: str = field(repr=False)


async def find_verified_original(session: AsyncSession, ref: SourceVersionRef, *, kind: Literal["FILE", "OPENAPI_IMPORT"],
                                 lock_source: bool = False) -> StoredOriginal | None:
    """Resolve the authorized version under project scope and optionally fence Source archival."""
    statement = _FIND_ORIGINAL + (" FOR SHARE OF s" if lock_source else "")
    row = (await session.execute(text(statement), {**ref.params(), "kind": kind})).one_or_none()
    if row is None:
        return None
    return StoredOriginal(VerifiedOriginal(row.media_type, row.size_bytes, bytes(row.checksum_sha256)), row.object_key)
