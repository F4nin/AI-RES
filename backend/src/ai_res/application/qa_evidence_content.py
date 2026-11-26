"""Bounded RequirementVersion content for a trusted Backend QA input builder.

The caller owns the authorized tenant UoW and supplies current Policy/grant
resources. This source does not authenticate a Runtime, determine classification,
authorize provider egress or disclose an author Result. The Worker listener has
no direct SELECT access: this reader belongs only in the trusted domain API pool.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.application.context import context_evidence_refs, context_resources_current, worker_context_resources
from ai_res.db.cas import canonical_json
from ai_res.modules.context.repository import ContextRepository
from ai_res.modules.context.types import ContextItemKind
from ai_res.modules.requirements.version_metadata import RequirementVersionMetadataReader
from ai_res.modules.rules.types import canonical_hash
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.platform.redaction import scan_secrets


@dataclass(frozen=True, slots=True, repr=False)
class QAEvidenceContentSnapshot:
    context_version_id: UUID
    context_manifest_hash: str
    source_excerpts: tuple[str, ...]
    snapshot_hash: str
    byte_count: int


def _denied() -> ProblemError:
    return ProblemError(ErrorCode.ACCESS_DENIED, "The authorized QA evidence content is unavailable.")


async def load_qa_requirement_content(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID,
    context_version_id: UUID, context_manifest_hash: str,
    expected_evidence_refs: tuple[Mapping[str, Any], ...], allowed_resources: frozenset[str], byte_limit: int,
) -> QAEvidenceContentSnapshot:
    """Read the complete exact Requirement-only Context without truncation.

    Every excerpt is canonical JSON containing its whole-version reference and
    immutable semantic text. Its checksum is the Context's full semantic digest,
    independently recomputed by the Requirement-owned metadata reader. The byte
    budget counts the serialized sourceExcerpts array, including JSON escaping.
    No caller-supplied content is projected into excerpts.
    """
    if type(byte_limit) is not int or byte_limit <= 0:
        raise ValueError("QA evidence requires an explicit positive byte budget.")
    if not isinstance(allowed_resources, frozenset) or not all(isinstance(resource, str) for resource in allowed_resources):
        raise _denied()
    context = await ContextRepository(session).load(organization_id, project_id, context_version_id)
    if context.content_hash != context_manifest_hash:
        raise _denied()
    if not set(worker_context_resources(context)) <= allowed_resources:
        raise _denied()
    if any(item.ref.kind is not ContextItemKind.REQUIREMENT_VERSION for item in context.manifest.items):
        raise _denied()
    expected = context_evidence_refs(context)
    try:
        matches = (
            isinstance(expected_evidence_refs, tuple)
            and len(expected_evidence_refs) == len(expected)
            and {canonical_json(dict(reference)) for reference in expected_evidence_refs}
            == {canonical_json(reference) for reference in expected}
        )
    except (ValueError, TypeError):
        raise _denied() from None
    if not matches:
        raise _denied()
    semantic_bytes = 0
    for item in sorted(context.manifest.items, key=lambda value: value.object_id):
        # Bound the full semantic fields read by the metadata reader before
        # materializing any text in this process, including non-exported fields.
        size = await session.scalar(text("""
            SELECT octet_length(v.statement)+coalesce(octet_length(v.rationale),0)
                +octet_length(v.requirement_type)+coalesce(octet_length(v.declared_type_text),0)
                +coalesce(octet_length(v.priority),0)+octet_length(v.acceptance_criteria::text)
                +octet_length(v.constraints_info::text)+octet_length(v.provenance_refs::text)
                +coalesce(octet_length(v.change_reason),0)
            FROM requirements.requirement_versions v
            JOIN requirements.requirements r ON (r.organization_id,r.project_id,r.id)=
                (v.organization_id,v.project_id,v.requirement_id)
            WHERE (v.organization_id,v.project_id,v.id,v.requirement_id)=(:org,:project,:version,:object)
              AND r.status='ACTIVE' FOR SHARE OF r
        """), {"org": organization_id, "project": project_id, "version": item.ref.version_id, "object": item.object_id})
        if size is None:
            raise _denied()
        semantic_bytes += size
        if semantic_bytes > byte_limit:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "QA evidence exceeds its authorized byte budget.")
    if not await context_resources_current(session, context, lock=True):
        raise _denied()
    reader = RequirementVersionMetadataReader(session)
    excerpts: list[str] = []
    for item, reference in zip(context.manifest.items, expected, strict=True):
        # context_resources_current retains a root SHARE lock until the caller's
        # commit, so archive/revocation cannot race this content projection.
        metadata = await reader.resolve(item.ref.version_id, organization_id, project_id)
        if (metadata.object_id, metadata.version_number, metadata.content_digest) != (
            item.object_id, item.version_number, item.content_digest,
        ):
            raise _denied()
        row = (await session.execute(text("""
            SELECT v.statement,v.rationale,v.acceptance_criteria
            FROM requirements.requirement_versions v
            JOIN requirements.requirements r ON (r.organization_id,r.project_id,r.id)=
                (v.organization_id,v.project_id,v.requirement_id)
            WHERE (v.organization_id,v.project_id,v.id,v.requirement_id)=(:org,:project,:version,:object)
              AND r.status='ACTIVE'
        """), {
            "org": organization_id, "project": project_id, "version": item.ref.version_id, "object": item.object_id,
        })).one_or_none()
        if row is None:
            raise _denied()
        content = {"statement": row.statement, "rationale": row.rationale, "acceptanceCriteria": row.acceptance_criteria}
        excerpt = canonical_json({"evidenceRef": reference, "content": content})
        excerpts.append(excerpt)
        # Refuse as soon as the growing complete snapshot exceeds its bound.
        # No partial snapshot is returned, even if earlier entries were safe.
        if len(canonical_json(excerpts).encode("utf-8")) > byte_limit:
            raise ProblemError(ErrorCode.VALIDATION_ERROR, "QA evidence exceeds its authorized byte budget.")
        # Scan decoded Unicode: canonical JSON's ASCII escapes must not hide
        # full-width or zero-width credential spellings from normalization.
        if scan_secrets(json.dumps(content, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)).found:
            raise _denied()
    snapshot_hash = canonical_hash({
        "version": "qa-requirement-content-v1", "organizationId": str(organization_id), "projectId": str(project_id),
        "contextVersionId": str(context.version_id), "contextManifestHash": context.content_hash, "sourceExcerpts": excerpts,
    })
    return QAEvidenceContentSnapshot(
        context.version_id, context.content_hash, tuple(excerpts), snapshot_hash, len(canonical_json(excerpts).encode("utf-8")),
    )
