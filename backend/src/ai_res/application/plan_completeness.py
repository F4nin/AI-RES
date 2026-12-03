"""Current registered gaps/conflicts for an exact Task and immutable inputs.

Project-level locks protect absence and phantom insertion, without treating
unrelated records in that project or Epic as dependencies. Missing association
or malformed typed references cannot serve as proof of completeness. This
reader does not create, resolve, approve or accept limitations on any record.
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_res.modules.context.repository import ContextPackageSnapshot
from ai_res.modules.rules.types import canonical_hash
from ai_res.platform.problems import ErrorCode, ProblemError

_VERSION_TYPES = {
    "SOURCE_VERSION": "SOURCE_VERSION", "SourceVersion": "SOURCE_VERSION",
    "REQUIREMENT_VERSION": "REQUIREMENT_VERSION", "RequirementVersion": "REQUIREMENT_VERSION",
    "ARTIFACT_VERSION": "ARTIFACT_VERSION", "ArtifactVersion": "ARTIFACT_VERSION",
}
_OBJECT_TYPES = {
    **_VERSION_TYPES, "Task": "TASK", "TASK": "TASK", "Epic": "EPIC", "EPIC": "EPIC",
    "Source": "SOURCE", "SOURCE": "SOURCE", "Requirement": "REQUIREMENT", "REQUIREMENT": "REQUIREMENT",
    "Artifact": "ARTIFACT", "ARTIFACT": "ARTIFACT", "ContextPackageVersion": "CONTEXT_PACKAGE_VERSION",
    "CONTEXT_PACKAGE_VERSION": "CONTEXT_PACKAGE_VERSION",
}
_REFERENCE_KEYS = frozenset({"objectType", "objectId", "versionId", "fragmentId", "locator", "quote", "checksum"})
_RESOLVED = {"UNKNOWN_ITEM": frozenset({"RESOLVED", "CLOSED"}), "CONFLICT": frozenset({"RESOLVED"})}


@dataclass(frozen=True, slots=True)
class CompletenessRecordRef:
    kind: str
    id: UUID


@dataclass(frozen=True, slots=True)
class PlanCompletenessFacts:
    snapshot_hash: str
    authority_available: bool
    blockers: tuple[CompletenessRecordRef, ...]

    @property
    def ready(self) -> bool:
        return self.authority_available and not self.blockers


def _references(value: Any) -> frozenset[tuple[str, UUID]] | None:
    if not isinstance(value, list):
        return None
    references: set[tuple[str, UUID]] = set()
    try:
        for item in value:
            if (not isinstance(item, dict) or not {"objectType", "objectId"} <= item.keys()
                    or not item.keys() <= _REFERENCE_KEYS or item["objectType"] not in _OBJECT_TYPES):
                return None
            kind = _OBJECT_TYPES[item["objectType"]]
            identifier = UUID(item["objectId"])
            version_id = item.get("versionId")
            if version_id is not None:
                if item["objectType"] not in _VERSION_TYPES:
                    return None
                identifier = UUID(version_id)
            references.add((kind, identifier))
    except (TypeError, ValueError, AttributeError):
        return None
    return frozenset(references)


async def _version_bindings_valid(
    session: AsyncSession, refs: list[dict[str, Any]], *, organization_id: UUID, project_id: UUID,
    cache: dict[tuple[str, UUID, UUID], bool],
) -> bool:
    """Immutable version IDs cannot replace their declared root association."""
    for ref in refs:
        if ref.get("versionId") is None:
            continue
        kind = _VERSION_TYPES[ref["objectType"]]
        object_id, version_id = UUID(ref["objectId"]), UUID(ref["versionId"])
        key = kind, object_id, version_id
        if key not in cache:
            cache[key] = await session.scalar(text("""
                SELECT EXISTS (
                    SELECT 1 FROM requirements.requirement_versions
                    WHERE :kind='REQUIREMENT_VERSION' AND (organization_id,project_id,id,requirement_id)=(:org,:project,:version,:object)
                    UNION ALL
                    SELECT 1 FROM sources.source_versions
                    WHERE :kind='SOURCE_VERSION' AND (organization_id,project_id,id,source_id)=(:org,:project,:version,:object)
                    UNION ALL
                    SELECT 1 FROM artifacts.artifact_versions
                    WHERE :kind='ARTIFACT_VERSION' AND (organization_id,project_id,id,artifact_id)=(:org,:project,:version,:object)
                )
            """), {"kind": kind, "org": organization_id, "project": project_id, "version": version_id, "object": object_id}) is True
        if not cache[key]:
            return False
    return True


async def _lock_completeness(session: AsyncSession, organization_id: UUID, project_id: UUID) -> None:
    guard = (await session.execute(text("""
        SELECT current_setting('transaction_isolation')='read committed' AS isolation_ok,
               current_setting('session_replication_role')='origin' AND count(*)=2 AS fence_ready
        FROM pg_catalog.pg_trigger t
        WHERE (t.tgrelid,t.tgname) IN (
            ('decisions.unknowns'::regclass,'trg_unknowns_plan_completeness'),
            ('decisions.conflicts'::regclass,'trg_conflicts_plan_completeness'))
          AND NOT t.tgisinternal AND t.tgenabled IN ('O','A') AND t.tgtype=31
          AND t.tgnargs=0 AND t.tgattr=''::pg_catalog.int2vector AND t.tgqual IS NULL
          AND t.tgfoid=pg_catalog.to_regprocedure('decisions.fence_plan_completeness()')
    """))).one()
    if not guard.isolation_ok or not guard.fence_ready:
        raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "The completeness authority is unavailable.")
    await session.execute(text("""
        SELECT pg_catalog.pg_advisory_xact_lock_shared(pg_catalog.hashtextextended(
            'ai_res.plan_completeness:' || CAST(:org AS uuid)::text || ':' || CAST(:project AS uuid)::text,0))
    """), {"org": organization_id, "project": project_id})


async def load_plan_completeness(
    session: AsyncSession, *, organization_id: UUID, project_id: UUID, task_id: UUID, context: ContextPackageSnapshot,
) -> PlanCompletenessFacts:
    """Read only under the caller's authorized tenant UoW; retain its fence until commit."""
    if (context.manifest.organization_id, context.manifest.project_id) != (organization_id, project_id):
        raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "The completeness scope is unavailable.")
    await _lock_completeness(session, organization_id, project_id)
    # READ COMMITTED takes a fresh statement snapshot after any writer wait.
    task = await session.scalar(text("""
        SELECT id FROM work.tasks WHERE (organization_id,project_id,id)=(:org,:project,:task)
    """), {"org": organization_id, "project": project_id, "task": task_id})
    if task is None:
        raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "The completeness scope is unavailable.")
    relevant = {("TASK", task_id), ("CONTEXT_PACKAGE_VERSION", context.version_id)}
    for item in context.manifest.items:
        kind = item.ref.kind.value
        relevant.update({(kind, item.ref.version_id), (kind, item.object_id), (kind.removesuffix("_VERSION"), item.object_id)})
    rows = (await session.execute(text("""
        SELECT 'UNKNOWN_ITEM' AS kind,id,task_id,row_version,status,affected_refs AS refs
        FROM decisions.unknowns WHERE (organization_id,project_id)=(:org,:project)
        UNION ALL
        SELECT 'CONFLICT' AS kind,id,task_id,row_version,status,conflicting_refs AS refs
        FROM decisions.conflicts WHERE (organization_id,project_id)=(:org,:project)
        ORDER BY kind,id
    """), {"org": organization_id, "project": project_id})).all()
    available = True
    blockers: list[CompletenessRecordRef] = []
    selected: list[dict[str, Any]] = []
    version_bindings: dict[tuple[str, UUID, UUID], bool] = {}
    for row in rows:
        refs = _references(row.refs)
        unresolved = row.status not in _RESOLVED[row.kind]
        if unresolved and refs is not None and not await _version_bindings_valid(
            session, row.refs, organization_id=organization_id, project_id=project_id, cache=version_bindings,
        ):
            refs = None
        directly_related = row.task_id == task_id or (refs is not None and not relevant.isdisjoint(refs))
        ambiguous = unresolved and (refs is None or (not refs and row.task_id is None))
        if not directly_related and not ambiguous:
            continue
        available = available and not ambiguous
        selected.append({
            "kind": row.kind, "id": str(row.id), "taskId": None if row.task_id is None else str(row.task_id),
            "rowVersion": row.row_version, "status": row.status, "refsHash": canonical_hash(row.refs),
        })
        if directly_related and unresolved:
            blockers.append(CompletenessRecordRef(row.kind, row.id))
    digest = canonical_hash({
        "version": "registered-completeness-v1", "organizationId": str(organization_id), "projectId": str(project_id),
        "taskId": str(task_id), "contextVersionId": str(context.version_id), "contextManifestHash": context.content_hash,
        "records": selected,
    })
    return PlanCompletenessFacts(digest, available, tuple(blockers))
