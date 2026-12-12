"""Sealed references for the S28 lexical selection of one SourceVersion."""

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Self
from uuid import UUID

from ai_res.platform.source_fragment_metadata import SourceFragmentMetadata

LEXICAL_STRATEGY = "postgres-fts-simple-v1"
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_POLICY_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}\Z")
_EVIDENCE_KEYS = frozenset({"strategy", "querySha256", "selectionLimit", "policyVersion", "fragments"})
_FRAGMENT_KEYS = frozenset({
    "sourceId", "sourceVersionId", "generationId", "fragmentId", "startOffset", "endOffset", "fragmentSha256", "parserVersion", "indexProfile",
})


def _fragment(value: object) -> SourceFragmentMetadata:
    if not isinstance(value, dict) or value.keys() != _FRAGMENT_KEYS:
        raise ValueError("invalid lexical context fragment fields")
    if any(not isinstance(value[k], str) for k in ("sourceId", "sourceVersionId", "generationId", "fragmentId")):
        raise ValueError("invalid lexical context fragment reference")
    try:
        return SourceFragmentMetadata(
            UUID(value["sourceId"]), UUID(value["sourceVersionId"]), UUID(value["generationId"]), UUID(value["fragmentId"]),
            value["startOffset"], value["endOffset"], value["fragmentSha256"], value["parserVersion"], value["indexProfile"],
        )
    except (TypeError, ValueError):
        raise ValueError("invalid lexical context fragment") from None


@dataclass(frozen=True, slots=True)
class LexicalContextEvidence:
    query_sha256: str
    limit: int
    policy_version: str
    fragments: tuple[SourceFragmentMetadata, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.query_sha256, str) or not _SHA256.fullmatch(self.query_sha256):
            raise ValueError("invalid lexical query digest")
        if type(self.limit) is not int or not 1 <= self.limit <= 100:
            raise ValueError("invalid lexical selection limit")
        if not isinstance(self.policy_version, str) or not _POLICY_VERSION.fullmatch(self.policy_version):
            raise ValueError("invalid lexical policy version")
        if (not isinstance(self.fragments, tuple) or not 1 <= len(self.fragments) <= self.limit
                or any(not isinstance(item, SourceFragmentMetadata) for item in self.fragments)):
            raise ValueError("invalid lexical context fragment selection")
        if len({item.fragment_id for item in self.fragments}) != len(self.fragments):
            raise ValueError("fragment identifiers must be unique")
        if len({(f.source_id, f.source_version_id, f.generation_id, f.parser_version, f.index_profile) for f in self.fragments}) != 1:
            raise ValueError("the selection must use one lexical generation")

    @classmethod
    def capture(cls, query: str, *, limit: int, fragments: tuple[SourceFragmentMetadata, ...], policy_version: str) -> Self:
        """Bind the exact search input without persisting the input text."""
        return cls(hashlib.sha256(query.encode("utf-8")).hexdigest(), limit, policy_version, fragments)

    def selection_dict(self) -> dict[str, Any]:
        """Return the command input, excluding policy evaluated at sealing time."""
        return {
            "strategy": LEXICAL_STRATEGY,
            "querySha256": self.query_sha256,
            "selectionLimit": self.limit,
            "fragments": [{
                "sourceId": str(f.source_id), "sourceVersionId": str(f.source_version_id),
                "generationId": str(f.generation_id), "fragmentId": str(f.fragment_id),
                "startOffset": f.start_offset, "endOffset": f.end_offset, "fragmentSha256": f.fragment_sha256,
                "parserVersion": f.parser_version, "indexProfile": f.index_profile,
            } for f in self.fragments],
        }

    def to_dict(self) -> dict[str, Any]:
        return {**self.selection_dict(), "policyVersion": self.policy_version}

    @classmethod
    def from_dict(cls, value: object) -> Self:
        if (not isinstance(value, dict) or value.keys() != _EVIDENCE_KEYS or value["strategy"] != LEXICAL_STRATEGY
                or not isinstance(value["fragments"], list)):
            raise ValueError("invalid lexical context evidence")
        return cls(value["querySha256"], value["selectionLimit"], value["policyVersion"], tuple(_fragment(f) for f in value["fragments"]))
