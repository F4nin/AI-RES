"""Backend read use case for structural inspection of a verified OpenAPI upload."""

from dataclasses import dataclass, replace
from uuid import UUID

from opentelemetry import metrics, trace
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_res.db.session import UnitOfWork
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.iam.authority import lock_authenticated_session
from ai_res.modules.iam.sessions import AuthenticatedSession
from ai_res.modules.sources.ingestion import MalwareScanner, OriginalReader, SourceContentRejected, SourceScanUnavailable
from ai_res.modules.sources.object_store import ObjectStoreError
from ai_res.modules.sources.openapi_extractions import OpenApiExtractionRepository, PublishedOpenApiInspection
from ai_res.modules.sources.openapi_inspection import OpenApiInspectionLimits, OpenApiSummary, inspect_stored_openapi
from ai_res.modules.sources.originals import SourceVersionRef, StoredOriginal, find_verified_original
from ai_res.platform.correlation import current_request_id
from ai_res.platform.ports import AuditOutcome, AuditRecord, Effect, PolicyRequest
from ai_res.platform.problems import ErrorCode, ProblemError
from ai_res.policy.enforcer import PolicyEnforcer

_tracer = trace.get_tracer("ai_res.sources")
_inspections = metrics.get_meter("ai_res.sources").create_counter("ai_res.source.openapi.inspections", description="OpenAPI inspection outcomes")


@dataclass(frozen=True, slots=True)
class InspectedOpenApiVersion:
    ref: SourceVersionRef
    sha256: str
    summary: OpenApiSummary


class OpenApiInspection:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], enforcer: PolicyEnforcer, *, reader: OriginalReader,
        scanner: MalwareScanner, limits: OpenApiInspectionLimits,
    ) -> None:
        self._factory, self._policy = factory, enforcer
        self._reader, self._scanner, self._limits = reader, scanner, limits

    async def inspect(self, actor: AuthenticatedSession, ref: SourceVersionRef) -> InspectedOpenApiVersion:
        with _tracer.start_as_current_span("sources.inspect_openapi", record_exception=False, set_status_on_exception=False) as span:
            outcome = "error"
            try:
                result = await self._inspect(actor, ref)
                outcome = "inspected"
                return result
            except SourceContentRejected:
                outcome = "rejected"
                raise
            except SourceScanUnavailable:
                outcome = "scan_unavailable"
                raise
            finally:
                span.set_attribute("outcome", outcome)
                _inspections.add(1, {"outcome": outcome})

    async def _authorize_project(self, actor: AuthenticatedSession, ref: SourceVersionRef) -> PolicyRequest:
        if ref.organization_id != actor.organization_id:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
        project = PolicyRequest(
            actor_id=str(actor.user_id), organization_id=str(actor.organization_id), project_id=str(ref.project_id),
            action="project.read", resource_type="PROJECT", resource_id=str(ref.project_id),
            attributes={"actor_type": "USER", "mfa_verified": actor.mfa_verified_at is not None},
        )
        await self._policy.decide(project, conceal=True)
        return project

    async def read_published(self, actor: AuthenticatedSession, ref: SourceVersionRef, extraction_id: UUID) -> PublishedOpenApiInspection:
        project = await self._authorize_project(actor, ref)
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(ref.organization_id, ref.project_id)
            original = await self._resolve(uow.session, actor, ref, project)
            if original is not None:
                result = await OpenApiExtractionRepository(uow.session).read(ref, original, extraction_id)
                if result is not None:
                    return result
        raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")

    async def _inspect(self, actor: AuthenticatedSession, ref: SourceVersionRef) -> InspectedOpenApiVersion:
        project = await self._authorize_project(actor, ref)
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(ref.organization_id, ref.project_id)
            original = await self._resolve(uow.session, actor, ref, project)
        if original is None:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")

        try:
            summary = await inspect_stored_openapi(original.object_key, original.metadata, self._reader, self._scanner, self._limits)
        except (SourceContentRejected, SourceScanUnavailable):
            await self._confirm(actor, ref, project, original)
            raise
        except ObjectStoreError:
            await self._confirm(actor, ref, project, original)
            raise ProblemError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Source storage is unavailable.") from None

        await self._confirm(actor, ref, project, original, summary=summary)
        return InspectedOpenApiVersion(ref, original.metadata.sha256.hex(), summary)

    async def _resolve(self, session: AsyncSession, actor: AuthenticatedSession, ref: SourceVersionRef, project: PolicyRequest) -> StoredOriginal | None:
        await self._policy.lock_subject_grants(session, actor.user_id, ref.organization_id, ref.project_id)
        mfa = await lock_authenticated_session(session, actor)
        current_project = replace(project, attributes={"actor_type": "USER", "mfa_verified": mfa})
        if (await self._policy.evaluate_in_session(current_project, session=session)).effect is not Effect.ALLOW:
            return None
        source = replace(current_project, action="source.read", resource_type="SOURCE", resource_id=str(ref.source_id))
        if (await self._policy.evaluate_in_session(source, session=session)).effect is not Effect.ALLOW:
            return None
        return await find_verified_original(session, ref, kind="OPENAPI_IMPORT", lock_source=True)

    async def _confirm(self, actor: AuthenticatedSession, ref: SourceVersionRef, project: PolicyRequest, original: StoredOriginal,
                       *, summary: OpenApiSummary | None = None) -> None:
        async with UnitOfWork(self._factory) as uow:
            await uow.with_tenant(ref.organization_id, ref.project_id)
            current = await self._resolve(uow.session, actor, ref, project)
            if current == original and summary is not None:
                await SqlAuditWriter(uow.session).write(AuditRecord(
                    action="SOURCE_OPENAPI_INSPECTED", outcome=AuditOutcome.SUCCEEDED, actor_type="USER", actor_id=str(actor.user_id),
                    resource_type="SOURCE_VERSION", resource_id=str(ref.version_id), organization_id=str(ref.organization_id),
                    project_id=str(ref.project_id), request_id=current_request_id(),
                    details={"sourceId": str(ref.source_id), "inspectionVersion": summary.inspection_version, "operationCount": len(summary.operations)},
                ))
        if current != original:
            raise ProblemError(ErrorCode.RESOURCE_NOT_FOUND, "Resource not found.")
