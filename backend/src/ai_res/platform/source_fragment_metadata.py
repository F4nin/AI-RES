"""Exact fragment metadata exported by Sources without source text."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True, slots=True)
class SourceFragmentMetadata:
    source_id: UUID
    source_version_id: UUID
    generation_id: UUID
    fragment_id: UUID
    start_offset: int
    end_offset: int
    fragment_sha256: str
    parser_version: str
    index_profile: str

    def __post_init__(self) -> None:
        if not all(isinstance(value, UUID) for value in (self.source_id, self.source_version_id, self.generation_id, self.fragment_id)):
            raise ValueError("invalid fragment reference")
        if type(self.start_offset) is not int or type(self.end_offset) is not int or not 0 <= self.start_offset < self.end_offset:
            raise ValueError("invalid fragment offsets")
        if not isinstance(self.fragment_sha256, str) or not _SHA256.fullmatch(self.fragment_sha256):
            raise ValueError("invalid fragment digest")
        if not all(isinstance(value, str) and 1 <= len(value) <= 100 for value in (self.parser_version, self.index_profile)):
            raise ValueError("invalid fragment parser or index profile")


class SourceFragmentMetadataPort(Protocol):
    async def resolve_all(
        self, fragment_ids: Sequence[UUID], organization_id: UUID, project_id: UUID, *,
        source_id: UUID, source_version_id: UUID, generation_id: UUID,
    ) -> tuple[SourceFragmentMetadata, ...]:
        """Resolve published fragments in input order under the authorized tenant transaction."""
        ...
