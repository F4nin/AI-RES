"""Exact fragment evidence is sealed without copying untrusted source/query text."""

import hashlib
from dataclasses import replace
from uuid import uuid4

import pytest

from ai_res.modules.context.manifest import ContextManifest
from ai_res.modules.context.retrieval_evidence import LexicalContextEvidence
from ai_res.modules.context.types import ContextItemKind, ContextRef, ResolvedRef
from ai_res.platform.source_fragment_metadata import SourceFragmentMetadata


def evidence():
    fragment = SourceFragmentMetadata(
        source_id=uuid4(), source_version_id=uuid4(), generation_id=uuid4(), fragment_id=uuid4(),
        start_offset=0, end_offset=4, fragment_sha256="ab" * 32, parser_version="utf8-text/1", index_profile="1:text-offset/1:100",
    )
    second = replace(fragment, fragment_id=uuid4(), start_offset=10, end_offset=14)
    return LexicalContextEvidence.capture("confidential query", limit=3, fragments=(second, fragment), policy_version="test-policy")


def package(selection: LexicalContextEvidence):
    return ContextManifest(
        uuid4(), uuid4(),
        (ResolvedRef(ContextRef(ContextItemKind.SOURCE_VERSION, selection.fragments[0].source_version_id), selection.fragments[0].source_id, 1, "10" * 32),),
        retrieval=selection,
    )


def test_ordered_fragment_evidence_is_sealed_inside_versioned_manifest() -> None:
    selection = evidence()
    manifest = package(selection)
    value = manifest.to_dict()
    assert value["schemaVersion"] == "1.1"
    assert value["retrieval"]["querySha256"] == hashlib.sha256(b"confidential query").hexdigest()
    assert "confidential query" not in repr(value)
    with pytest.raises(ValueError, match="unsupported"):
        ContextManifest.from_dict(value)
    assert ContextManifest.from_dict(value, allow_retrieval=True) == manifest
    reordered = replace(manifest, retrieval=replace(selection, fragments=tuple(reversed(selection.fragments))))
    assert reordered.content_hash != manifest.content_hash


def test_retrieval_manifest_rejects_plaintext_and_wrong_source_version() -> None:
    selection = evidence()
    manifest = package(selection)
    value = manifest.to_dict()
    value["retrieval"]["query"] = "confidential query"
    with pytest.raises(ValueError, match="invalid lexical context evidence"):
        ContextManifest.from_dict(value, allow_retrieval=True)
    with pytest.raises(ValueError, match="exact source version"):
        replace(manifest, items=(replace(manifest.items[0], ref=ContextRef(ContextItemKind.SOURCE_VERSION, uuid4())),))


def test_retrieval_evidence_validates_one_generation_and_unique_fragments() -> None:
    selection = evidence()
    first, second = selection.fragments
    with pytest.raises(ValueError, match="one lexical generation"):
        replace(selection, fragments=(first, replace(second, generation_id=uuid4())))
    with pytest.raises(ValueError, match="fragment identifiers must be unique"):
        replace(selection, fragments=(first, first))
