"""Verify exact-version and access boundaries of internal S29 inspection and publication."""

import asyncio
import hashlib
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from ai_res.api.identity import build_identity_services
from ai_res.application.openapi_extraction import OpenApiExtraction
from ai_res.application.openapi_inspection import OpenApiInspection
from ai_res.db.session import UnitOfWork, create_session_factory
from ai_res.modules.audit.writer import SqlAuditWriter
from ai_res.modules.iam.sessions import AuthenticatedSession
from ai_res.modules.sources.completion import complete_verified_upload
from ai_res.modules.sources.ingestion import IngestionLimits, MalwareVerdict, prepare_source
from ai_res.modules.sources.lexical_index import LexicalIndexRepository
from ai_res.modules.sources.object_store import ObservedObject
from ai_res.modules.sources.openapi_extractions import OpenApiExtractionKey
from ai_res.modules.sources.openapi_inspection import OpenApiInspectionLimits
from ai_res.modules.sources.originals import SourceVersionRef, find_verified_original
from ai_res.modules.sources.repository import NewUpload, SourceRepository
from ai_res.platform.clock import utc_now
from ai_res.platform.concurrency import StateConflict
from ai_res.platform.ports import AuditRecord
from ai_res.platform.problems import ErrorCode, ProblemError

from .conftest import IamWorld, Pg
from .test_write_api import World

pytestmark = pytest.mark.postgres
SPEC = b'{"openapi":"3.1.1","info":{"title":"Private","version":"1"},"paths":{"/first":{"get":{"responses":{"200":{}}}}}}'


@pytest.fixture
async def one_connection(iam_world: IamWorld, tmp_path: Path) -> AsyncIterator[tuple[World, AsyncEngine, AuthenticatedSession]]:
    world = World(iam_world, tmp_path)
    engine = create_async_engine(iam_world.engine().url, pool_size=1, max_overflow=0, pool_timeout=0.1, hide_parameters=True)
    try:
        world.services = build_identity_services(world.settings, create_session_factory(engine))
        token = await world.services.sessions.create(iam_world.org_a, world.u["viewer"])
        auth = await world.services.sessions.authenticate(token.token)
        assert auth.session is not None
        yield world, engine, auth.session
    finally:
        await engine.dispose()


async def record_version(world: World, content: bytes, *, source_id: UUID | None = None,
                         kind: str = "OPENAPI_IMPORT", media_type: str = "application/json") -> tuple[SourceVersionRef, str]:
    org, project = world.iam.org_a, world.p1
    digest, key = hashlib.sha256(content).digest(), f"{org}/{project}/{uuid4()}"
    async with UnitOfWork(world.services.factory) as uow:
        await uow.with_tenant(org, project)
        repo = SourceRepository(uow.session)
        if source_id is None:
            source_id = await repo.create_source(org, project, kind, "spec.json")
        upload = await repo.register_upload(NewUpload(
            org, project, source_id, key, media_type, len(content), digest, utc_now() + timedelta(minutes=5),
        ))
        verified = await repo.verify_upload(await repo.mark_uploaded(upload), len(content), digest)
        finalized = await repo.finalize_version(org, project, verified, received_at=utc_now(), provenance={"via": "test"})
    return SourceVersionRef(org, project, source_id, finalized.id), key


class ReadingPorts:
    def __init__(self, engine: AsyncEngine, key: str, *, on_read: Callable[[], None] | None = None, on_scan: Callable[[], None] | None = None,
                 verdict: MalwareVerdict = MalwareVerdict.CLEAN) -> None:
        self.engine, self.key, self.on_read, self.on_scan, self.verdict = engine, key, on_read, on_scan, verdict
        self.calls: list[str] = []

    async def read(self, object_key: str, *, size_bytes: int) -> bytes:
        self.calls.append("read")
        assert (object_key, size_bytes) == (self.key, len(SPEC))
        async with self.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        if self.on_read is not None:
            self.on_read()
        return SPEC

    async def scan(self, content: bytes) -> MalwareVerdict:
        self.calls.append("scan")
        assert content == SPEC
        async with self.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        if self.on_scan is not None:
            self.on_scan()
        return self.verdict


def inspector(world: World, ports: ReadingPorts) -> OpenApiInspection:
    return OpenApiInspection(world.services.factory, world.services.enforcer, reader=ports, scanner=ports,
                             limits=OpenApiInspectionLimits(4096, 24, 10, 1))


async def test_exact_older_version_is_inspected_and_audited_without_raw_payload(one_connection: tuple[World, AsyncEngine, AuthenticatedSession]) -> None:
    world, engine, actor = one_connection
    ref, key = await record_version(world, SPEC)
    latest, _ = await record_version(world, SPEC.replace(b"/first", b"/later"), source_id=ref.source_id)
    ports = ReadingPorts(engine, key)
    result = await inspector(world, ports).inspect(actor, ref)

    assert result.ref == ref and result.sha256 == hashlib.sha256(SPEC).hexdigest()
    assert [(op.path, op.method) for op in result.summary.operations] == [("/first", "GET")]
    assert result.summary.content_trust == "UNTRUSTED_SOURCE"
    assert ports.calls == ["read", "scan"]
    assert world.rows("SELECT current_version_id FROM sources.sources WHERE id=%s", ref.source_id) == [(latest.version_id,)]
    assert world.rows("SELECT object_id, details FROM audit.audit_events WHERE action='SOURCE_OPENAPI_INSPECTED'") == [
        (ref.version_id, {"sourceId": str(ref.source_id), "inspectionVersion": "openapi-json/1", "operationCount": 1}),
    ]


async def test_unrelated_refs_and_file_kind_cannot_read_the_object(one_connection: tuple[World, AsyncEngine, AuthenticatedSession]) -> None:
    world, engine, actor = one_connection
    ref, key = await record_version(world, SPEC)
    file_ref, _ = await record_version(world, SPEC, kind="FILE")
    ports = ReadingPorts(engine, key)
    service = inspector(world, ports)

    for candidate in (file_ref, replace(ref, project_id=world.pb), replace(ref, organization_id=world.iam.org_b),
                      replace(ref, source_id=uuid4()), replace(ref, version_id=uuid4())):
        with pytest.raises(ProblemError) as error:
            await service.inspect(actor, candidate)
        assert error.value.code is ErrorCode.RESOURCE_NOT_FOUND
    assert not ports.calls


@pytest.mark.parametrize("scanner_verdict", [MalwareVerdict.CLEAN, MalwareVerdict.UNAVAILABLE])
async def test_archive_during_scan_hides_result_and_failure(one_connection: tuple[World, AsyncEngine, AuthenticatedSession],
                                                     scanner_verdict: MalwareVerdict) -> None:
    world, engine, actor = one_connection
    ref, key = await record_version(world, SPEC)

    def archive() -> None:
        with world.iam.pg.connect() as conn:
            conn.execute("UPDATE sources.sources SET status='ARCHIVED', row_version=row_version+1 WHERE id=%s", [ref.source_id])

    ports = ReadingPorts(engine, key, on_scan=archive, verdict=scanner_verdict)
    with pytest.raises(ProblemError) as error:
        await inspector(world, ports).inspect(actor, ref)
    assert error.value.code is ErrorCode.RESOURCE_NOT_FOUND
    assert ports.calls == ["read", "scan"]
    assert world.count("audit.audit_events", "action='SOURCE_OPENAPI_INSPECTED'") == 0


async def test_project_revocation_during_scan_commits_denial_only(one_connection: tuple[World, AsyncEngine, AuthenticatedSession]) -> None:
    world, engine, actor = one_connection
    ref, key = await record_version(world, SPEC)

    def revoke_project() -> None:
        with world.iam.pg.connect() as conn:
            conn.execute("UPDATE project.project_memberships SET status='REVOKED', row_version=row_version+1 WHERE user_id=%s AND project_id=%s",
                         [actor.user_id, ref.project_id])

    ports = ReadingPorts(engine, key, on_scan=revoke_project)
    with pytest.raises(ProblemError) as error:
        await inspector(world, ports).inspect(actor, ref)
    assert error.value.code is ErrorCode.RESOURCE_NOT_FOUND
    assert ports.calls == ["read", "scan"]
    assert world.count("audit.audit_events", "action='SOURCE_OPENAPI_INSPECTED'") == 0
    assert world.count("audit.audit_events", "action='POLICY_DECISION' AND result='DENIED' AND details->>'policyAction'='project.read'") == 1


@pytest.mark.parametrize("archive_during_read", [False, True])
async def test_unexpected_reader_error_is_safe_and_rechecks_authorization(one_connection: tuple[World, AsyncEngine, AuthenticatedSession],
                                                                         archive_during_read: bool) -> None:
    world, engine, actor = one_connection
    ref, key = await record_version(world, SPEC)

    def fail() -> None:
        if archive_during_read:
            with world.iam.pg.connect() as conn:
                conn.execute("UPDATE sources.sources SET status='ARCHIVED', row_version=row_version+1 WHERE id=%s", [ref.source_id])
        raise RuntimeError("PRIVATE_STORAGE_DIAGNOSTIC")

    ports = ReadingPorts(engine, key, on_read=fail)
    with pytest.raises(ProblemError) as error:
        await inspector(world, ports).inspect(actor, ref)
    assert error.value.code is (ErrorCode.RESOURCE_NOT_FOUND if archive_during_read else ErrorCode.DEPENDENCY_UNAVAILABLE)
    assert "PRIVATE_STORAGE_DIAGNOSTIC" not in repr(error.value)
    assert ports.calls == ["read"]
    assert world.count("audit.audit_events", "action='SOURCE_OPENAPI_INSPECTED'") == 0


async def completed_import(world: World, *, source_id: UUID | None = None) -> tuple[SourceVersionRef, str, UUID, UUID]:
    org, project = world.iam.org_a, world.p1
    object_key = f"{org}/{project}/{uuid4()}"
    digest, correlation = hashlib.sha256(SPEC).digest(), uuid4()
    async with UnitOfWork(world.services.factory) as uow:
        await uow.with_tenant(org, project)
        repo = SourceRepository(uow.session)
        if source_id is None:
            source_id = await repo.create_source(org, project, "OPENAPI_IMPORT", "spec.json")
        upload = await repo.register_upload(NewUpload(
            org, project, source_id, object_key, "application/json", len(SPEC), digest, utc_now() + timedelta(minutes=5),
        ))
        done = await complete_verified_upload(uow.session, organization_id=org, project_id=project, upload_id=upload.id,
                                              actor_id=world.u["analyst"], correlation_id=correlation, observed=ObservedObject(len(SPEC), digest))
    return SourceVersionRef(org, project, source_id, done.source_version_id), object_key, done.operation_id, correlation


class WriteAuthority:
    def __init__(self, ref: SourceVersionRef, operation_id: UUID) -> None:
        self.ref, self.operation_id = ref, operation_id
        self.allowed = True

    async def authorize(self, key: OpenApiExtractionKey) -> bool:
        return self.allowed and key.ref == self.ref and key.operation_id == self.operation_id and key.attempt == 1

    async def revalidate(self, session: AsyncSession, key: OpenApiExtractionKey) -> bool:
        assert session.in_transaction()
        assert await session.scalar(text("SELECT current_setting('app.project_id')")) == str(key.ref.project_id)
        return await self.authorize(key)


def extractor(world: World, ports: ReadingPorts, authority: WriteAuthority) -> OpenApiExtraction:
    return OpenApiExtraction(world.services.factory, authority=authority, reader=ports, scanner=ports,
                             limits=OpenApiInspectionLimits(4096, 24, 10, 1))


async def test_published_result_replays_on_one_connection_and_reads_by_exact_ref(one_connection: tuple[World, AsyncEngine, AuthenticatedSession]) -> None:
    world, engine, actor = one_connection
    ref, key, operation, correlation = await completed_import(world)
    ports = ReadingPorts(engine, key)
    authority = WriteAuthority(ref, operation)
    service = extractor(world, ports, authority)

    result = await service.extract(ref, operation_id=operation, attempt=1)
    ports.verdict = MalwareVerdict.UNAVAILABLE
    assert await service.extract(ref, operation_id=operation, attempt=1) == result
    assert await inspector(world, ports).read_published(actor, ref, result.extraction_id) == result
    assert ports.calls == ["read", "scan"]
    assert world.rows("SELECT id, operation_id, status FROM knowledge.extraction_records") == [(result.extraction_id, operation, "SUCCEEDED")]
    assert world.count("audit.audit_events", "action='SOURCE_OPENAPI_EXTRACTION_PUBLISHED'") == 1
    assert world.rows("SELECT correlation_id FROM audit.audit_events WHERE action='SOURCE_OPENAPI_EXTRACTION_PUBLISHED'") == [(correlation,)]
    assert world.rows("SELECT status FROM operations.operations WHERE id=%s", operation) == [("ACCEPTED",)]
    assert world.count("audit.outbox_events", "destination='orchestration.operation-start'") == 0

    with pytest.raises(ProblemError):
        await inspector(world, ports).read_published(actor, replace(ref, version_id=uuid4()), result.extraction_id)
    async with UnitOfWork(world.services.factory) as uow:
        await uow.with_tenant(ref.organization_id, world.p2)
        assert await uow.session.scalar(text("SELECT count(*) FROM knowledge.openapi_inspection_results")) == 0
    with world.iam.pg.connect() as conn:
        conn.execute("UPDATE sources.sources SET status='ARCHIVED', row_version=row_version+1 WHERE id=%s", [ref.source_id])
    with pytest.raises(ProblemError):
        await inspector(world, ports).read_published(actor, ref, result.extraction_id)
    assert ports.calls == ["read", "scan"]


async def test_revocation_and_audit_error_leave_no_result(one_connection: tuple[World, AsyncEngine, AuthenticatedSession],
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    world, engine, _ = one_connection
    ref, key, operation, _ = await completed_import(world)
    authority = WriteAuthority(ref, operation)
    ports = ReadingPorts(engine, key, on_scan=lambda: setattr(authority, "allowed", False), verdict=MalwareVerdict.UNAVAILABLE)
    service = extractor(world, ports, authority)
    with pytest.raises(ProblemError) as revoked:
        await service.extract(ref, operation_id=operation, attempt=1)
    assert revoked.value.code is ErrorCode.RESOURCE_NOT_FOUND
    assert world.count("knowledge.extraction_records") == world.count("knowledge.openapi_inspection_results") == 0

    authority.allowed = True
    ports.on_scan = None
    ports.verdict = MalwareVerdict.CLEAN
    with monkeypatch.context() as patch:
        write = SqlAuditWriter.write

        async def fail_publication_audit(writer: SqlAuditWriter, record: AuditRecord) -> None:
            if record.action == "SOURCE_OPENAPI_EXTRACTION_PUBLISHED":
                raise RuntimeError("simulated audit failure")
            await write(writer, record)

        patch.setattr(SqlAuditWriter, "write", fail_publication_audit)
        with pytest.raises(RuntimeError, match="simulated audit failure"):
            await service.extract(ref, operation_id=operation, attempt=1)
        assert world.count("knowledge.extraction_records") == world.count("knowledge.openapi_inspection_results") == 0
    assert await service.extract(ref, operation_id=operation, attempt=1)


async def test_concurrent_publication_is_unique_and_a_distinct_operation_cannot_claim_it(iam_world: IamWorld, tmp_path: Path) -> None:
    world = World(iam_world, tmp_path)
    ref, key, operation, _ = await completed_import(world)
    ports = ReadingPorts(iam_world.engine(), key)
    service = extractor(world, ports, WriteAuthority(ref, operation))
    results = await asyncio.gather(*(service.extract(ref, operation_id=operation, attempt=1) for _ in range(3)))
    assert results == [results[0]] * 3
    assert world.count("knowledge.extraction_records") == world.count("knowledge.openapi_inspection_results") == 1
    assert world.count("audit.audit_events", "action='SOURCE_OPENAPI_EXTRACTION_PUBLISHED'") == 1

    same_version, _, other_operation, _ = await completed_import(world, source_id=ref.source_id)
    assert same_version == ref and other_operation != operation
    ports.calls.clear()
    with pytest.raises(StateConflict):
        await extractor(world, ports, WriteAuthority(ref, other_operation)).extract(
            ref, operation_id=other_operation, attempt=1,
        )
    assert not ports.calls


async def test_exact_operation_version_precedes_io_and_cancel_fences_publication(one_connection: tuple[World, AsyncEngine, AuthenticatedSession]) -> None:
    world, engine, _ = one_connection
    ref, key, operation, _ = await completed_import(world)
    _, _, foreign_operation, _ = await completed_import(world)
    ports = ReadingPorts(engine, key)
    with pytest.raises(ProblemError) as wrong:
        await extractor(world, ports, WriteAuthority(ref, foreign_operation)).extract(ref, operation_id=foreign_operation, attempt=1)
    assert wrong.value.code is ErrorCode.RESOURCE_NOT_FOUND
    assert not ports.calls

    def cancel() -> None:
        with world.iam.pg.connect() as conn:
            conn.execute("UPDATE operations.operations SET status='CANCELLED', completed_at=now(), row_version=row_version+1 WHERE id=%s", [operation])

    ports.on_scan = cancel
    with pytest.raises(ProblemError) as cancelled:
        await extractor(world, ports, WriteAuthority(ref, operation)).extract(ref, operation_id=operation, attempt=1)
    assert cancelled.value.code is ErrorCode.RESOURCE_NOT_FOUND
    assert ports.calls == ["read", "scan"]
    assert world.count("knowledge.extraction_records") == world.count("knowledge.openapi_inspection_results") == 0


async def test_read_refuses_result_attached_to_a_different_parser(one_connection: tuple[World, AsyncEngine, AuthenticatedSession]) -> None:
    world, engine, actor = one_connection
    ref, key, operation, _ = await completed_import(world)
    ports = ReadingPorts(engine, key)
    result = await extractor(world, ports, WriteAuthority(ref, operation)).extract(ref, operation_id=operation, attempt=1)
    other_id = uuid4()
    with world.iam.pg.connect() as conn:
        conn.execute("""
            INSERT INTO knowledge.extraction_records
                (id, organization_id, project_id, source_version_id, operation_id, pipeline_name, pipeline_version, parser_version, attempt)
            VALUES (%s, %s, %s, %s, %s, 'source-openapi', 'older-profile', 'older-parser', 1)
        """, [other_id, ref.organization_id, ref.project_id, ref.version_id, operation])
        conn.execute("""
            INSERT INTO knowledge.openapi_inspection_results (extraction_record_id, organization_id, project_id, source_version_id, document, content_sha256)
            SELECT %s, organization_id, project_id, source_version_id, document, content_sha256
            FROM knowledge.openapi_inspection_results WHERE extraction_record_id=%s
        """, [other_id, result.extraction_id])
        conn.execute("UPDATE knowledge.extraction_records SET status='SUCCEEDED', completed_at=now() WHERE id=%s", [other_id])
    with pytest.raises(ProblemError) as other:
        await inspector(world, ports).read_published(actor, ref, other_id)
    assert other.value.code is ErrorCode.RESOURCE_NOT_FOUND


async def test_upgrade_previous_head_preserves_a_lexical_generation(empty_db: Pg, upgrade: Callable[..., None], tmp_path: Path) -> None:
    upgrade("e4aa59c2b9f1")
    iam = IamWorld(empty_db, tmp_path)
    try:
        world = World(iam, tmp_path)
        ref, key = await record_version(world, SPEC, kind="FILE", media_type="text/plain")
        async with UnitOfWork(world.services.factory) as uow:
            await uow.with_tenant(ref.organization_id, ref.project_id)
            original = await find_verified_original(uow.session, ref, kind="FILE")
            assert original is not None
        prepared = await prepare_source(original.metadata, SPEC, ReadingPorts(iam.engine(), key), IngestionLimits(4096, 128, 1))
        async with UnitOfWork(world.services.factory) as uow:
            await uow.with_tenant(ref.organization_id, ref.project_id)
            generation = await LexicalIndexRepository(uow.session).publish(ref, prepared, attempt=1, correlation_id=uuid4())
        upgrade()
        assert world.rows("SELECT id, status FROM knowledge.extraction_records") == [(generation, "SUCCEEDED")]
        assert world.count("sources.source_fragments", "extraction_record_id=%s", generation) > 0
        assert world.count("knowledge.openapi_inspection_results") == 0
        assert world.rows("""
            SELECT relrowsecurity, relforcerowsecurity, has_table_privilege('ai_res_api', oid, 'INSERT'),
                has_table_privilege('ai_res_api', oid, 'UPDATE,DELETE,TRUNCATE'), has_table_privilege('ai_res_platform_api', oid, 'SELECT')
            FROM pg_catalog.pg_class WHERE oid='knowledge.openapi_inspection_results'::regclass
        """) == [(True, True, True, False, False)]
    finally:
        await iam.dispose()
