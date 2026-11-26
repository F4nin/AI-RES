"""Compose version readers without coupling the context module to domain peers."""
from collections.abc import Mapping
from types import MappingProxyType

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.modules.artifacts.version_metadata import ArtifactVersionMetadataReader
from ai_res.modules.context.repository import ContextPackageSnapshot
from ai_res.modules.context.types import ContextItemKind
from ai_res.modules.requirements.version_metadata import RequirementVersionMetadataReader
from ai_res.modules.sources.version_metadata import SourceVersionMetadataReader
from ai_res.platform.version_metadata import VersionMetadataPort

_OWNER_TABLES = {
    ContextItemKind.REQUIREMENT_VERSION: "requirements.requirements",
    ContextItemKind.ARTIFACT_VERSION: "artifacts.artifacts",
    ContextItemKind.SOURCE_VERSION: "sources.sources",
}
_EVIDENCE_TYPES = {
    ContextItemKind.REQUIREMENT_VERSION: "RequirementVersion",
    ContextItemKind.SOURCE_VERSION: "SourceVersion",
    ContextItemKind.ARTIFACT_VERSION: "ArtifactVersion",
}


def context_evidence_refs(context: ContextPackageSnapshot) -> list[dict[str, str]]:
    """Project whole immutable versions without quoting their content."""
    return [
        {"objectType": _EVIDENCE_TYPES[item.ref.kind], "objectId": str(item.object_id),
         "versionId": str(item.ref.version_id), "checksum": item.content_digest}
        for item in context.manifest.items
    ]


def worker_context_resources(context: ContextPackageSnapshot) -> tuple[str, ...]:
    """Exact version refs for the approved resource list of a Worker grant."""
    return (
        f"v1:CONTEXT_PACKAGE_VERSION:{context.version_id}",
        *(f"v1:{item.ref.kind.value}:{item.ref.version_id}" for item in context.manifest.items),
    )


def context_resolvers(session: AsyncSession) -> Mapping[ContextItemKind, VersionMetadataPort]:
    """Readers share the caller's authorized UoW and never open transactions themselves."""
    return MappingProxyType({
        ContextItemKind.REQUIREMENT_VERSION: RequirementVersionMetadataReader(session),
        ContextItemKind.SOURCE_VERSION: SourceVersionMetadataReader(session),
        ContextItemKind.ARTIFACT_VERSION: ArtifactVersionMetadataReader(session),
    })


async def context_resources_current(session: AsyncSession, context: ContextPackageSnapshot, *, lock: bool = False) -> bool:
    """Check the owning objects and exact version metadata without yielding source content."""
    manifest = context.manifest
    readers = context_resolvers(session)
    for item in sorted(manifest.items, key=lambda entry: (entry.ref.kind, entry.object_id)):
        table = _OWNER_TABLES[item.ref.kind]
        locking = " FOR SHARE" if lock else ""
        active = await session.scalar(text(
            f"SELECT 1 FROM {table} WHERE id=:ref AND organization_id=:org AND project_id=:project AND status='ACTIVE'{locking}",  # noqa: S608 - fixed kind map
        ), {"ref": item.object_id, "org": manifest.organization_id, "project": manifest.project_id})
        if active is None:
            return False
        meta = await readers[item.ref.kind].resolve(item.ref.version_id, manifest.organization_id, manifest.project_id)
        if (meta.object_id, meta.version_number, meta.content_digest) != (item.object_id, item.version_number, item.content_digest):
            return False
    return True
